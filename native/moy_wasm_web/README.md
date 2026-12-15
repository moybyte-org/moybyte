# moy_wasm_web — the browser's compiled-cart engine

The browser console's twin of `native/moy_wasm`: the session surface
moycore drives a compiled cart through (`native/moy_wasm/moy_wasm_session.h`),
implemented over the browser's own WebAssembly engine instead of WAMR. The
cart's `main.wasm` is compiled and instantiated by the page's worker as a
SIBLING of the MicroPython module, never an engine inside it, and everything
above the session is the boards': moycore's compiled-cart half, libmoy's
import table (`native/moycore/libmoy/moy_wasm.c`, built for a JavaScript
embedder under `MOY_WASM_JS`), `device/moycore_glue.WasmRun`, the Player, its
fit check and the canvas. It is moy-spec's web player's design (its
`libmoy/port/wasm` README, "Compiled carts") on this console.

| piece | where |
|---|---|
| the session, and the `moy_wasm` module | `modmoy_wasm_web.c` |
| what the binding asks of a page in C | `libmoy/embed.c`: VENDORED from moy-spec (`make vendor-libmoy`, stamped in `native/libmoy_vendor.json`) — the reaches into the cart's memory, the run of a `par` item, and the table's exports for the adapters |
| the instance and its adapters | `firmware/web_runner/worker.js`'s cart engine (`installCartEngine`): one import per row of the table, generated from the row's signature string |
| the build | `micropython.mk`, staged by `firmware/web_runner/build.sh` with the session header beside it; it defines `MOY_WASM_JS` for the whole build |

The boards never see this directory (their native scan takes directories
with a `micropython.cmake`), and the unix build names its modules.

## A cart's session here

`moy_wasm_session_open` reads `main.wasm` through the VFS as a board reads its
module, has moycore check its shape against the manifest
(`moy_wasm_check_bytes`), hands the bytes to the worker, which compiles and
instantiates them with its adapters, and has moycore bind the instance: the
binding the adapters call the table with is what `bound` names. A hook is
moycore's `ops->call` as on a board, which brackets the call with the
binding's `moy_wasm_begin`/`moy_wasm_end` and has the session run the export
(`moy_wasm_session_export`). Everything runs on the page's one thread, the
VM's: `moy_wasm_on_vm` runs its request at once, which is how the cart's
`read`, `write`, `erase` and `list` reach moycore's C over the VFS
(`native/moy_store/moy_files.h`, as on a board), whose log of writes and
erases the worker drains to make each durable in OPFS, with an install's
crash-safety (`moy_store.mjs`'s `commitWritten`) -- and there are
no lanes, so a cart's `par` items run in order through the binding, each with
its own stack pointer (SPEC.md §16.10's one-core host).

The adapters copy a `*~` span in and out of the VM's memory around the call,
bounds-checked against the cart's; a pointer the table carries as a plain
`i32` is the binding's to reach through `Module.moyCart`. A trap the binding
raises is thrown back through the cart as an exception, and whatever the cart
throws (an `unreachable`, an access outside its memory) is the trap's
message on the console's error panel. Only an `Error` is the cart's: anything
else passing through a hook is the VM's own unwinding, and is rethrown.
A compiled app's canvas draw (`moycore_ui_draw_call`, which the UI tree
engine's face calls inside the frame, `native/moy_uitree/moy_uitree_wasm.c`)
is the worker's `draw`, which calls the module's `_uitree_draw` on the same
terms.

A frame reaches the canvas as every non-board frame does: `blit` and
`blit565` write moycore's canvas, which the worker ships to the page. A
cart's `snd` goes to its run's own stream in `moy_audio` (`moy_audio_snd.h`),
which the web runner's per-frame `render()` mixes after the synth beside
every other open run's, so the samples ride the
same finished PCM the page's sink plays (page_core.html, THE SINK).

## A WASI command here

The site's console (`firmware/web_runner/build.sh --site`) runs the shell
itself, and a WASI command typed in its Terminal runs here too: the boards'
adapter, `native/moy_wasm/moy_wasi.c`, compiled for this build
(`MOY_WASI_WEB`, under `MOY_WEB_SHELL=1` only) over `moy_wasi_web.h`, the
names of WAMR's API it calls answered by the page's engine. So stdio, args,
the session's exported variables, exit codes, the files its permissions
reach, the clocks and random (the page's, through emscripten's libc), Ctrl-C
and the budget are one copy of C on every tier; the shell door
(`runtime/shell/sh_door.py`) and `moycore_glue.WasmRuntime` are the boards'.

| piece | where |
|---|---|
| `command_start`, `command_step`, `command_stop` | `modmoy_wasm_web.c`, the boards' surface in shape |
| WAMR's names over the page's engine, the rows' registry | `moy_wasi_web.c` |
| the module, its imports, `_start` | `firmware/web_runner/worker.js`'s command engine (`installCommandEngine`) |

The start reads the module through the VFS, has the page compile it and list
its imports and exports, checks it as a board does (`moy_wasi_check`) and has
the page instantiate it, one import per registered row, called by its table
index with the module's own arguments. A pointer is an offset in the
module's memory, which is what a native's pointer is here; a row's body
reaches the bytes behind one by copy (`moy_wasi_web_reach`), and the page
writes the bytes the body changed back when the row returns, then throws
through the module where the C says it unwinds (`proc_exit`, Ctrl-C, the
budget). The first step runs `_start` to its end inside the door's crossing:
the page has one thread and the line's run holds it already
(`MOY_SH_RUN_BUDGET_S`), so stdin from the Terminal's grid is end of file
(a pipe or a redirection is not) and a run past 3 s is stopped at its next
import. A command that asks before its first run (a cart that arrived as
files, `app_perms.asks_first`) asks at the shell's prompt before its run
starts, and the next line typed answers (`moy_sh_ask`, native/moy_sh/moy_sh.h),
so the question needs no keys during a run.

`moybyte.os`'s rows take pointers into the engine's memory, so a row served
here is handed each pointer and length its signature marks `*~` as a copy in
this VM, whose changed bytes go back after it (the C hands the page the
row's signature: `moy_web_cmd_row`). Served are the rows served where they
are called, `how` "here" or "seq" in `native/os_calls.json`
(`MOY_WASI_OS_HERE`, generated): the files, prefs and clipboard rows, the
timers, `on` and `at`, `send` and `log`, the notifications, badges and status
items, the items a program was handed, `service_stop`, the device handles and
the crypto rows, in place, the page's one thread being the VM's. The rows
that hop (the console calls, the door's Python half's, the screen) go
through the VM's queue (`moy_vmq.h`), which a run holding that thread cannot
wait on: each answers NOSYS, and a module importing them still runs.

## What does not apply here

A board's compiled module is NATIVE code, trusted by provenance: a key naming
its chip and format, and its admission (`moy_ota_admit_module`: a signature,
or the cart's consent to `full_access` for an unsigned one). The browser never
loads one. `main.wasm` is validated by the browser and runs bounds-checked in
its own memory, the sandbox SPEC.md §16 assumes, so it needs no key, no
signature and no admission: `CHIP` and `FORMAT`
are None, Get Carts installs no module (`cart_index.plan` with no chip), and
WasmRun opens `main.wasm` itself and is never "slow" for it — the slow-play
notice is about a board missing ITS module. A cart's `full_access` consent has
nothing to govern here.

A compiled SERVICE does not run here either: a board's runs on a task of its
own, and the page's one thread is the VM's. The engine exports no
`service_start`, and `WasmRuntime.service` (`device/moycore_glue.py`)
answers the scheduler's refusal, "a wasm service does not run on this
console", which ends the service's row.

The fit check is the browser's own: a cart's load takes its declared memory,
one block of its own (the module's `WebAssembly.Memory`), and its module
file, as moy-spec's web player sizes it; what the browser can give is the
largest memory it allocates for one module, found once by allocating it
(`mem()`). A load whose memory the browser still will not give reads
"out of memory", which the Player turns into the same notice.
