# GDB bootstrap for the V8 debug helper plugin embedded in the node binary.
#
# tools/gen_v8_debug_helper_section.py stores this script as inlined Python
# text in the .debug_gdb_scripts section of the node binary, next to two
# more sections that hold a zip of deps/v8/tools/debug_helper/plugins and
# the libv8_debug_helper shared library. GDB runs this script when it loads
# the binary, if the binary is covered by `auto-load safe-path`.
#
# The script copies the library and the zip into memfds, points the plugin
# at them through V8_DEBUG_HELPER_LIB_PATH and sys.path, and imports the
# upstream gdb_plugin module unchanged.

import importlib
import os
import struct
import sys
import zipfile

# The gdb module only exists inside GDB's embedded Python.
import gdb  # pyright: ignore[reportMissingModuleSource]

_LIB_SECTION = b".debug_node_v8dbg_lib"
_PLUGIN_SECTION = b".debug_node_v8dbg_py"
_LIB_PATH_ENV = "V8_DEBUG_HELPER_LIB_PATH"


def _read_elf_section(path, wanted):
  """Return the contents of the ELF64 section named `wanted`, or None."""
  with open(path, "rb") as f:
    data = f.read()
  if data[:4] != b"\x7fELF" or data[4] != 2:
    return None
  endian = "<" if data[5] == 1 else ">"
  e_shoff, = struct.unpack_from(endian + "Q", data, 0x28)
  e_shentsize, e_shnum, e_shstrndx = struct.unpack_from(
      endian + "HHH", data, 0x3a)

  def section_header(index):
    # sh_name, sh_type, sh_flags, sh_addr, sh_offset, sh_size, ...
    return struct.unpack_from(endian + "IIQQQQIIQQ", data,
                              e_shoff + index * e_shentsize)

  strtab = section_header(e_shstrndx)
  names = data[strtab[4]:strtab[4] + strtab[5]]
  for index in range(e_shnum):
    header = section_header(index)
    name = names[header[0]:names.index(b"\0", header[0])]
    if name == wanted:
      return data[header[4]:header[4] + header[5]]
  return None


def _memfd_path(name, blob):
  """Store `blob` in an anonymous memory file and return a path to it."""
  fd = os.memfd_create(name, 0)
  os.write(fd, blob)
  return "/proc/self/fd/%d" % fd


def _load():
  objfile = gdb.current_objfile()
  if objfile is None or objfile.filename is None:
    return
  # A library path set by the user wins over the embedded one, for example
  # to debug a core from another architecture with a host build.
  if _LIB_PATH_ENV not in os.environ:
    lib = _read_elf_section(objfile.filename, _LIB_SECTION)
    if lib is None:
      return
    os.environ[_LIB_PATH_ENV] = _memfd_path("v8_debug_helper.so", lib)
  if "gdb_plugin" in sys.modules:
    return
  plugin_zip = _read_elf_section(objfile.filename, _PLUGIN_SECTION)
  if plugin_zip is None:
    return
  zip_path = _memfd_path("v8dbg_plugin.zip", plugin_zip)
  # The zip holds the plugin package and the module that gdbinit imports.
  sys.path.insert(0, zip_path)
  # V8's tools/gdbinit registers the unwinder for JIT and builtin frames.
  # Without it, gdb cannot walk past the first V8 frame in a backtrace, so
  # the plugin never sees the JS frames.
  with zipfile.ZipFile(zip_path) as archive:
    gdbinit = archive.read("gdbinit")
  gdb.execute("source %s" % _memfd_path("v8_gdbinit", gdbinit))
  # Registers the frame filter and the `v8` command.
  importlib.import_module("gdb_plugin")


_load()
