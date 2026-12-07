# Postmortem support

Postmortem metadata are constants present in the final build which can be used
by debuggers and other tools to navigate through internal structures of software
when analyzing its memory (either on a running process or a core dump). Node.js
provides this metadata in its builds for V8 and Node.js internal structures.

## V8 postmortem metadata

V8 prefixes all postmortem constants with `v8dbg_`, and they allow inspection of
objects on the heap as well as object properties and references. V8 generates
those symbols with a script (`deps/v8/tools/gen-postmortem-metadata.py`), and
Node.js always includes these constants in the final build.

## Node.js debug symbols

Node.js prefixes all postmortem constants with `nodedbg_`, and they complement
V8 constants by providing ways to inspect Node.js-specific structures, like
`node::Environment`, `node::BaseObject` and its descendants, classes from
`src/utils.h` and others. Those constants are declared in
`src/node_postmortem_metadata.cc`, and most of them are calculated at compile
time.

### Calculating offset of class members

Node.js constants referring to the offset of class members in memory
are calculated at compile time.
Because of that, those class members must be at a fixed offset
from the start of the class. That's not a problem in most cases, but it also
means that those members should always come after any templated member on the
class definition.

For example, if we want to add a constant with the offset for
`ReqWrap::req_wrap_queue_`, it should be defined after `ReqWrap::req_`, because
`sizeof(req_)` depends on the type of T, which means the class definition should
be like this:

```cpp
template <typename T>
class ReqWrap : public AsyncWrap {
 private:
  // req_wrap_queue_ comes before any templated member, which places it in a
  // fixed offset from the start of the class
  ListNode<ReqWrap> req_wrap_queue_;

  T req_;
};
```

instead of:

```cpp
template <typename T>
class ReqWrap : public AsyncWrap {
 private:
  T req_;

  // req_wrap_queue_ comes after a templated member, which means it won't be in
  // a fixed offset from the start of the class
  ListNode<ReqWrap> req_wrap_queue_;
};
```

There are also tests on `test/cctest/test_node_postmortem_metadata.cc` to make
sure all Node.js postmortem metadata are calculated correctly.

## V8 debug helper plugin for GDB and LLDB

V8 ships a debugger plugin in `deps/v8/tools/debug_helper/plugins/` that
annotates JavaScript frames in backtraces and adds a `v8` command to inspect
heap objects, frame arguments and function source. It works on live processes
and on core dumps. The plugin is written in Python and calls into
`libv8_debug_helper`, a library built from the same V8 sources as the `node`
binary, so the library has to match the binary exactly. See
`deps/v8/tools/debug_helper/plugins/README.md` for the full command reference.

### Building the library

```bash
./configure --enable-v8debughelper
make -j4
```

This builds `libv8_debug_helper.so` in the output directory.

To use it, point the plugin at the library and load V8's `gdbinit` and the
plugin:

```bash
export V8_DEBUG_HELPER_LIB_PATH=$PWD/out/Release/lib/libv8_debug_helper.so
gdb -iex 'source deps/v8/tools/gdbinit' \
    -iex 'source deps/v8/tools/debug_helper/plugins/gdb_plugin.py' \
    --args out/Release/node script.js
```

`gdbinit` is required for unwinding the backtraces correctly, not only for its
extra commands. For LLDB, use `command script import` with `lldb_plugin.py` instead, as
described in the plugin README.

### Embedding the plugin in the binary

On Linux, the plugin and the library can be embedded in the `node` binary so
that GDB loads them automatically whenever it opens the binary, including when
it opens a core dump with it:

```bash
./configure --embed-v8-debug-helper
make -j4
```

This implies `--enable-v8debughelper`. The build adds three sections to the
ELF file. None of them is loaded into memory at runtime, so the process image
is unchanged, but the file grows by the size of the library.

* `.debug_gdb_scripts` holds a small bootstrap script that GDB runs when it
  See ["Auto-loading extensions" in the GDB manual][auto-loading].
* `.debug_node_v8dbg_py` holds a zip of the plugin, `gdbinit` and the module
  that `gdbinit` imports.
* `.debug_node_v8dbg_lib` holds `libv8_debug_helper.so`.

The bootstrap script reads the two blobs from the file GDB is loading, puts
them in anonymous memory files, loads the library into the debugger process
through `ctypes`, sources `gdbinit` and imports the plugin. Nothing is written
to disk. If `V8_DEBUG_HELPER_LIB_PATH` is set, the bootstrap uses that library
instead of the embedded one, for example to debug a core from another
architecture with a library built for the host.

GDB only runs scripts from files covered by its `auto-load safe-path`. For a
binary outside the directories GDB trusts by default, add the binary or its
directory to the safe path once, for example in `~/.config/gdb/gdbinit`:

```text
add-auto-load-safe-path /path/to/node/binary
```

When the path is not trusted, GDB prints the exact line to add and otherwise
continues without the plugin. After that, no other setup is needed:

```console
$ gdb --args node --abort-on-uncaught-exception script.js
(gdb) run
(gdb) bt
...
#6  0x... in [outer @ script.js:1:15] (this=0x1b8ecf97021, [0]=<Smi: 42>, [1]=0x33987166a171 <SeqOneByteString: "hi">) ()
(gdb) frame 6
(gdb) v8 args
(gdb) v8 inspect [1]
(gdb) v8 source
```

The same works with `gdb node core`.

Because the section names start with `.debug`, `strip --strip-debug` removes
all three together and `objcopy --only-keep-debug` moves them into the
separate debug file, where GDB finds them as well. A fully stripped binary
loses the embedded plugin, but the plugin can still be loaded by hand as
described above.

Limitations:

* Only GDB reads `.debug_gdb_scripts`. LLDB users still load the plugin by
  hand.
* The library runs inside GDB, so the debugger host must have the same
  architecture as the binary.
* The frame annotations need the V8 symbols in the binary. Release builds
  keep the symbol table, but some heap hints need DWARF type information and
  are skipped when it is missing.

## Tools and references

* [llnode](https://github.com/nodejs/llnode): LLDB plugin
* [`mdb_v8`](https://github.com/joyent/mdb_v8): mdb plugin
* [nodejs/post-mortem](https://github.com/nodejs/post-mortem): Node.js
  post-mortem working group

[auto-loading]: https://sourceware.org/gdb/current/onlinedocs/gdb.html/Auto_002dloading.html
