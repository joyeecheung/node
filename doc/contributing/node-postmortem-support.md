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

V8 includes a Python debugger plugin in `deps/v8/tools/debug_helper/plugins/`
that annotates JavaScript frames in backtraces and adds a `v8` command to
inspect heap objects, frame arguments, and function source on live processes
and core dumps. The plugin uses `libv8_debug_helper`, which must be built from
the same V8 sources as the `node` binary. See
`deps/v8/tools/debug_helper/plugins/README.md` for the full command reference.

### Building and loading manually

```bash
./configure --enable-v8debughelper
make -j4
```

This builds the `libv8_debug_helper` shared library (`.so` on Linux, `.dylib`
on macOS) in the output directory. The library is compiled from the V8 headers
and generated files only and does not link V8 itself, so enabling it does not
change how `node` is compiled.

To use it in GDB, set `V8_DEBUG_HELPER_LIB_PATH` to the built library and load
V8's `gdbinit` along with the plugin:

```bash
export V8_DEBUG_HELPER_LIB_PATH=$PWD/out/Release/lib/libv8_debug_helper.so
gdb -iex 'source deps/v8/tools/gdbinit' \
    -iex 'source deps/v8/tools/debug_helper/plugins/gdb_plugin.py' \
    --args out/Release/node script.js
```

`gdbinit` is needed for GDB to unwind V8 frames in backtraces correctly.
For LLDB, load `lldb_plugin.py` with `command script import` instead,
as described in the plugin README.

### Embedding the plugin in the binary

On Linux, the plugin and the library can be embedded in the `node` binary so
that GDB loads them automatically whenever it opens the binary, including when
it opens a core dump with it:

```bash
./configure --embed-v8-debug-helper
make -j4
```

This implies `--enable-v8debughelper` and adds three ELF sections to `node`.
They are not loaded into memory at runtime, though they increase the size of
the binary file by the size of the library, about 2 MB.

* `.debug_gdb_scripts`: a bootstrap script run by GDB on load.
  See ["Auto-loading extensions" in the GDB manual][auto-loading].
  This allows GDB to automatically load the embedded library from the binary,
  without needing to write anything to disk.
* `.debug_node_v8dbg_py`: a zip archive containing necessary files for the plugin to work.
* `.debug_node_v8dbg_lib`: `libv8_debug_helper.so` shared library.

Because all three section names start with `.debug`, `strip --strip-debug`
removes them together and `objcopy --only-keep-debug` moves them into the
separate debug file, where GDB also finds them.

GDB only auto-loads scripts from paths allowed by `auto-load safe-path`.
For a binary outside GDB's default trusted directories, to use it without
system-wide configuration, for example, from the project directory with
the built binary:

```
gdb -iex "add-auto-load-safe-path $PWD/out/Release" \
    --args out/Release/node --abort-on-uncaught-exception /tmp/throw.js
```

To configure GDB to trust the binary in the system, add the binary or its
directory in `~/.config/gdb/gdbinit`:

```text
add-auto-load-safe-path /path/to/node/binary
```

If the path is not trusted, GDB prints a warning and continues without
loading the plugin. Otherwise it should work automatically in GDB:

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

`gdb node core` should work similarly.

Setting `V8_DEBUG_HELPER_LIB_PATH` overrides the embedded library, which can
be used to debug a core dump from another architecture with a library built
for the debugger host.

Limitations:

* The `.debug_gdb_scripts` pathway only works for GDB. LLDB users still need to load the
  plugin manually.
* The library runs inside GDB, so the debugger host must have the same
  architecture as the binary unless `V8_DEBUG_HELPER_LIB_PATH` is set to point to a
  library built for the host architecture with matching
  V8 version and build configurations.
* The frame annotations need the V8 symbols in the binary. Release builds generally keep the
  symbol table, but some heap hints require DWARF type information and are
  skipped when it is missing.

## Tools and references

* [llnode](https://github.com/nodejs/llnode): LLDB plugin
* [`mdb_v8`](https://github.com/joyent/mdb_v8): mdb plugin
* [nodejs/post-mortem](https://github.com/nodejs/post-mortem): Node.js
  post-mortem working group

[auto-loading]: https://sourceware.org/gdb/current/onlinedocs/gdb.html/Auto_002dloading.html
