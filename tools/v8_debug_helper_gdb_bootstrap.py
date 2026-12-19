# GDB bootstrap for the V8 debug helper plugin embedded in the node binary.
#
# Inlined into the .debug_gdb_scripts section of the node binary by
# tools/gen_v8_debug_helper_section.py. GDB runs this script on load when the
# binary is covered by `auto-load safe-path`.
#
# This script works by copying the library and the zip into memfds, pointing the plugin
# at them through V8_DEBUG_HELPER_LIB_PATH and sys.path, and importing the
# gdb_plugin module.

import importlib
import os
import struct
import sys
import zipfile

import gdb


def _read_elf_section(path, section_name):
  with open(path, 'rb') as f:
    ehdr = f.read(64)
    if len(ehdr) < 64 or ehdr[:4] != b'\x7fELF' or ehdr[4] != 2:
      return None
    endian = '<' if ehdr[5] == 1 else '>'
    (e_shoff,) = struct.unpack_from(endian + 'Q', ehdr, 0x28)
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from(
        endian + 'HHH', ehdr, 0x3a)
    if e_shoff == 0 or e_shnum == 0 or e_shstrndx >= e_shnum:
      return None
    f.seek(e_shoff)
    shdrs = f.read(e_shnum * e_shentsize)

    def section_header(index):
      # sh_name, sh_type, sh_flags, sh_addr, sh_offset, sh_size
      return struct.unpack_from(endian + 'IIQQQQ', shdrs, index * e_shentsize)

    _, _, _, _, strtab_off, strtab_size = section_header(e_shstrndx)
    f.seek(strtab_off)
    names = f.read(strtab_size)
    for index in range(e_shnum):
      sh_name, _, _, _, sh_off, sh_size = section_header(index)
      if names[sh_name:names.index(b'\0', sh_name)] == section_name:
        f.seek(sh_off)
        return f.read(sh_size)
  return None


def _memfd_path(name, data):
  fd = os.memfd_create(name, 0)
  view = memoryview(data)
  while view:
    view = view[os.write(fd, view):]
  return f'/proc/self/fd/{fd}'


def _load():
  objfile = gdb.current_objfile()
  if objfile is None or objfile.filename is None:
    return
  # Respect a user-specified library path, e.g. when debugging a core dump
  # from another architecture with a host-built library.
  if 'V8_DEBUG_HELPER_LIB_PATH' not in os.environ:
    lib = _read_elf_section(objfile.filename, b'.debug_node_v8dbg_lib')
    if lib is None:
      return
    os.environ['V8_DEBUG_HELPER_LIB_PATH'] = _memfd_path(
        'v8_debug_helper.so', lib)
  if 'gdb_plugin' in sys.modules:
    return
  plugin_zip = _read_elf_section(objfile.filename, b'.debug_node_v8dbg_py')
  if plugin_zip is None:
    return
  zip_path = _memfd_path('v8dbg_plugin.zip', plugin_zip)
  # Add the zip to sys.path before sourcing gdbinit, which imports
  # turboshaft_type_formatter from it.
  sys.path.insert(0, zip_path)
  # V8's tools/gdbinit registers the unwinder for JIT and builtin frames.
  # Without it, gdb cannot walk past the first V8 frame in a backtrace.
  with zipfile.ZipFile(zip_path) as archive:
    gdbinit = archive.read('gdbinit')
  gdbinit_path = _memfd_path('v8_gdbinit', gdbinit)
  gdb.execute(f'source {gdbinit_path}')
  importlib.import_module('gdb_plugin')


_load()
