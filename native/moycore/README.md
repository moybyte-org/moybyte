# moycore — the cart's whole frame in C (moycore plan stage 2)

`run_begin()` builds a libmoy console over buffers the console already owns;
`tick(dt)` runs the cart's `_update` and `_draw` end to end. One upcall per
frame instead of hundreds.

**The engine is not written here.** `libmoy/moy_lua.c` is moy-spec's own Lua
binding — all 38 SPEC.md verbs as C functions against a `moy_console` — and
`moy.h` exports `moy_lua_open`/`init`/`update`/`draw`. This module is the HOST
half: what a *moybyte* console is made of. The console itself -- the pieces
below but the canvas, with libmoy's host callbacks -- is `moycore_run.c`,
and the cart's Lua VM -- its allocator and pool, open, load, frame and close
-- is `moycore_lua.c`; neither includes anything of MicroPython.
`modmoycore.c` binds them to buffers Python owns (its profilers, hardware
performance counters and compiled cart are `moycore_prof.c`, `moycore_pmu.c`
and `moycore_wasm.c` beside it, sharing `modmoycore_int.h`), and the host's two ctypes
shims (`runtime/host/moyhost_lua.c`, `runtime/host/moyhost_wasm.c`) run the console's
file. On a VM tier a run's frame is the kernel's Player's
(`native/moy_play/moy_play.c`): it fills the snapshot, runs the frame and
plays the queue.

**Several runs are open at once, each a row** (`moycore_lua.h`, THE RUNS ARE
ROWS): its VM, console, layers, paint images and scenes, p8 machine and
OWNER. `run_begin` answers the run's handle and makes its row current;
its sheet is the caller's, or with `SHEET_OWN` a blank one of the run's own
in PSRAM, which `sheet_file` fills from the cart's sprite file in C and
`sheet_adopt` swaps for the caller's once the project's sheet is built (a
run in C builds none in Python, `ProjectStore.defer_sheet`);
`use(h)` makes it current again, and every other verb acts on the current
row, so the glue (`device/moycore_glue.py`) calls `use` before each call into
its run. A row is held only while its run is, internal SRAM first on a
board (the verbs read its console every call), and the current row while no
run is open is an idle one in PSRAM, so the S3s' idle desk holds the
pointers alone. What a row keeps against the gc -- its registered
callables, its layer restore state, its last `view()`, its p8 buffers -- is
one rooted list, a stretch per row. `runs()` counts the open runs and
`heap(h)` reads a run's Lua heap, Lua's own count. The pool's chunks are
every state's, given back at the last VM's close. The kernel's Player holds a
row per run too (`native/moy_play/moy_play.h`) and makes its run's row
current before each frame, so Lua games run side by side in the shell's
running set (`docs/os_2026-11/processes.md` §6). A compiled run's state
hangs off its row too (`moycore_wasm.c`'s `wr`, with its engine session), so
compiled games run side by side the same way; the speaker's `snd` stream and
the timed lanes, which a board holds one of, are the newest compiled run's.

**A Lua service is a state of its own** (`moycore_svc.h`, the `svc_*`
verbs): no console, no row of the runs, the `moybyte` table a Lua app's
run holds too (`moycore_moybyte.h`: its timers the kernel's, its message
wakes on its event queue) over the tier's one sandbox
(`moycore_lua_sandbox`), its own counting allocator in PSRAM. Its start runs the
scripts it is handed in order, each its own chunk (`moycore_svc_chunk_t`),
sharing through globals as a window's scripts do. On a board each runs on
its own task (pinned to the P4s' core 0, or to the S3s' core 1 with its stack
in PSRAM); the host and the desktop MicroPython step them at the
scheduler's poll (`runtime/system/scheduler.py`).
It is the Lua face of the one service model
(`docs/os_2026-11/processes.md` §1): its messages are its process's event
queue (`native/moy_kernel/moy_evq.h`), its task blocks in that queue's wait,
its rungs are the one supervisor's (`moy_super.h`), and its console calls
(`moybyte.notify`, `award`, `progress`, the functions the console hands it) go through
the VM's queue (`moy_vmq.h`) for the VM's task to answer; their JSON is the
prefs names' (`native/moy_app/moy_app_lua.h`). Its state opens its app's role
names over the run its start was handed (`moy_app_lua_open_hop`), a row the
table answers here (the store's and the settings') run on its own task, and
each other row on a P4 a hop on the VM's queue.

| piece | how |
|---|---|
| canvas | the DeviceCanvas framebuffer itself (libmoy takes a caller-owned `pix` and a caller-supplied wire table, so the panel's byte order stays out of the cart contract) |
| input, time, pointer | a SNAPSHOT array filled before each tick -- by the Player from the input table and the pointer the console publishes, by the host's shim from its own input -- so `btn()` sixty times a frame costs zero crossings |
| audio | a command QUEUE (int32) played after each tick in its order -- by the Player straight into the run's audio session |
| pmem | a C array read from the cart's `pmem.bin` at the run's begin, with a dirty flag for a reader and an unsaved flag for the run's own save, in play (`moycore_run_pmem_tick`, `native/moy_store/moy_save.h`) and at its end (`moycore_run_pmem_flush`) |
| config | a C table of `key\0value\0` pairs COPIED in at `run_begin` (`lua_ext.cfg_blob`), so a compiled cart's session reads it on its own thread with no VM asked |
| tile flags | 512 bytes COPIED in at `run_begin` (SPEC.md 3.5) -- the one buffer here that is not the caller's, because C writes it (`fset`, a poke to `0x3000`, the p8 shim's `__moy_map_flags`) and the caller may hand over a plain `bytes` |
| the world | `run_begin`'s `WORLD_OWN` in place of the map's cells: the run reads its map (cells of its own), its tile flags and its scenes from the cart's folder (`moycore_files.h`, THE RUN'S WORLD), where nothing of the console has read the Editor's (`ProjectStore.own_world`); a run the kernel opens with no VM always does |

## The compiled cart (`run_begin(..., vm=False)` + `wasm_open`)

A `"runtime": "wasm"` cart (native/moy_wasm/README.md) runs on the SAME
console -- canvas, snapshot, audio queue, pmem, flags, `tick`, `view`,
`pmem_image`, `retarget`, `close` -- with libmoy's wasm import table
(`libmoy/moy_wasm.c`, vendored) in place of a Lua state. `run_begin`'s last
argument says which: False builds the console alone, and `wasm_open(cart_dir,
main, pages, chip, format, wire_swapped, allow_unsigned, ...)` reads the cart's
module, main.wasm's head and its sha256 from its folder
(`moycore_wasm_cart`, over `native/moy_play/moy_play_cart.c`) and hands it to
the ENGINE, `native/moy_wasm`, which owns the runtime, the
admission (`allow_unsigned` is the cart's consent to `full_access`,
`app_perms.run_admits_unsigned`), the
load, the provenance key and the thread everything WAMR does runs on. This half binds
and nothing else: it registers the table, checks the module's shape against
the manifest's pages before its memory exists, binds the instance to the
console and calls the three hooks, each on the engine's thread through its
session callbacks
(`native/moy_wasm/moy_wasm_session.h`). `tick` then runs `_update` and `_draw`
there and times the halves for `tick_split`. `wasm_table()` is the table,
each name's signature by its name, and `wasm_missing(folder, main)` holds a
module's imports to it, by name and type, in C (`moycore_imports.h`), which the
Player asks before it opens one.

Every host callback the table reaches from that thread is C, and none calls
Python. The cart's files -- `read` on its own folder and its written files
(moy-spec SPEC.md §16.12: `write`, `erase`, `list` and `read`'s written copy)
-- are `native/moy_store/moy_files.h` over the kernel's volume, run on the
MicroPython task through `moy_wasm_on_vm` while it waits on the call, each op
inside the board's bus gate (`moy_vol_gate_enter`; on the T-Deck the panel's
`sd_guard`). In the browser a write and an erase are logged for the page's
keeper, which `files_kept` drains into the worker's OPFS commits.

A Lua run's files (SPEC.md §9.1, the same four verbs and `read`) are the
same store, `moycore_files.c`: the glue binds them into the run's console
after `run_begin` (`lua_files(path, writable)`), the row holds them, and the
run's close lets them go. Each op runs where the Lua run calls it, inside the
bus gate, and is logged for the browser's keeper as a compiled run's are
(`moycore_keep_refuses`, `moycore_keep_log`). A Python cart's are the same
store opened on its own: `CartFiles(path, writable)` (`moycore_files_open`
and its verbs, which hold each path to libmoy's rules as libmoy's Lua verbs
do), on the host by ctypes (`runtime/host/moycore.py`).

A cart's `par` items run on the engine's lanes: moycore hands the binding
`moy_wasm_session_lanes()` of them and their `lane_go`/`lane_wait`, and the
binding runs a sibling instance of the cart on each (the engine's README
says where they run). An item reaches no console state -- an import from one
traps -- so nothing here is touched from another core.

**A compiled cart's samples go to the speaker's mixer.** `snd` (22,050 Hz
mono, a queue of 2,048 frames unless the manifest's `"moybyte":
{"audio_ring": n}` asks otherwise; moy-spec SPEC.md §16.9) is libmoy's
`moy_stream`, and where the image carries `moy_audio` (its cmake defines
`MOY_AUDIO_SND`) and the feeder runs, each run opens a stream of its own
and moycore points the binding's `snd` at it
(`native/moy_audio/moy_audio_snd.h`): the feeder adds every open run's
queue into every chunk after the synth, saturating, at the console's level,
focused or not, so two compiled runs open at once are both heard, the
cart's §8 verbs, the console's sounds and Settings' volume all still apply
and the I2S channel never changes hands. While a stream plays the feeder
runs a shallow pipeline, 128-frame blocks into a 4 x 128 ring
(`moy_aud_out.c`'s header), so a cart's samples reach the speaker about
29 ms after it takes them. `close()` drops what its own stream queued and
leaves every other run's playing. A board without a speaker leaves `snd` to
the binding, which drains the queue by the console's clock and drops the
samples, so the cart meets the same backpressure.
`moy_audio.snd_counts(s)` is stream `s` from both ends -- frames the cart
queued, frames the feeder played, frames it found none -- and with no `s`
every open stream summed, which the AUDIORATE line's `snd=` field prints. Each
`read` runs inside `gate(fn)`, the store's own gate (`ws.with_sd`), as every
other store access does: on the T-Deck that drains the panel's flush before
the card, which shares its SPI bus, is touched. The run's own state (libmoy's
per-run struct, about 4 KB), the table's
registration storage -- libmoy's table is a read-only template that
`moy_wasm_register` copies into storage the host keeps until the runtime is
destroyed -- and a layer's pixels come from PSRAM and go back at `close()`, so
an idle desk carries a pointer, not the struct or the table. A trap clears the
canvas before the console paints its report, so the frame it interrupted is
never presented; `quit()` ends the cart where it stands (`wasm_quit()` says so).

**A frame can go to the glass from the cart's own memory.** libmoy's
binding offers every `blit`/`blit565` frame to the host (`moy_wasm.h`'s
`frame`), and while the board's system canvas `presents_frames` --
`take_frames(True, palette)`, set by `WasmRun` for its run -- moycore takes
it: the canvas is not written, and the frame is owed. `palette` is the
canvas's `presents_palette_frames`: a banded S3 board takes both layouts, a
P4 blit565's alone (ESP-IDF disables the PPA's palette mode), so a palette
frame there is written by the blit as ever. `frame(lut)` hands the owed frame
to Python as a view into the cart's memory (a palette frame's 256 wire
colours copied into `lut`); the console's composite point passes it to the
system canvas (`present_frame`), which snapshots it by DMA into the run's
scratch and shows it -- a banded flush resolves it band by band
(`native/moy_flush/moy_fold.h`), a P4's PPA scales it
(`device/p4_canvas.py`) -- and `frame_presented(copy, off)` tells the binding
where that snapshot keeps it. Everything that would read or draw over a frame
the canvas lacks gets it first, in the binding's one conversion body: a verb
over it, `frame_settle()` (the console's own painters, the fallback when the
board declines, and the run's close -- the owed frame or the snapshot's), and
the cart's next hook when nothing showed it; a cart that draws on the screen
before its next blit has the screen written from the snapshot, and a trap
drops the snapshot with the frame it interrupted. The FPS chip and the perf
HUD line are opaque rects, so they are declared (`ws.patch_cart_frame`) and
taken from the game canvas instead. The proposal's rule is what makes the
late read legal: a frame stays as blitted until `_draw` returns.

It compiles only when an engine is in the image: `native/moy_wasm`'s cmake
defines `MOY_WASM` on the boards, and in the web runner `native/moy_wasm_web`'s
fragment defines `MOY_WASM_JS` -- the browser's own WebAssembly engine behind
the same session surface, whose binding is libmoy's JavaScript-embedder build.
Where libmoy's API differs by engine (registering the table, checking a loaded
module, binding, calling a hook, `par`'s lanes, the frame hand-off) so do the
session callbacks, and nothing else does. `moycore.WASM` is 1 in both and 0 on
the unix build, where `libmoy/moy_wasm.c` is an empty translation unit. The
MicroPython surface is unconditional, because qstr scanning does not see those
defines. `device/moycore_glue.py`'s `WasmRun` is the glue on every tier but the
host, whose twin is `runtime/host/moyhost_wasm.c`.

## What it does NOT compile

Neither the raster nor a Lua VM: the binary already has one of each
(`moy_gfx`'s vendored libmoy, `moy_lua`'s vendored Lua 5.4). A second copy of
either would be a duplicate-symbol link error, so the include path points at
the siblings — the same shape `moy_lua` already uses to reach `moy_gfx`'s C
API. **moycore therefore requires both siblings in the build.**

`libmoy_binding.c` exists because the pragma silencing the two diagnostics a
32-bit Lua necessarily trips cannot live in the vendored file (editing it is a
red test) and cannot live in the build fragment either (the ports append their
own `-Wall` after `CFLAGS_USERMOD`).

## The VM's allocator

`l_alloc` is the cart's Lua heap, and it is the **system** heap rather than
MicroPython's gc heap, so cart churn can never lengthen a shell collect. Two
halves, one switch each:

| request | where it comes from |
|---|---|
| 1–256 bytes | the **small-object pool**: eight size classes (16/32/48/64/96/128/192/256), each carved out of 8KB PSRAM chunks that serve one class apiece |
| anything larger | `heap_caps_realloc`, **internal SRAM first** down to the `set_sram_floor` headroom and up to the run's bound (`MOYCORE_SRAM_CAP` for a game, none for an app, a tool or a script: `sram_cap_next`), PSRAM when either says no |

The pool exists because on the S3 the IDF allocator costs about **9 µs per
malloc and 2 µs per free** with its control structures in PSRAM — a Lua `{}` is
9.7 µs, a two-field constructor 21 µs — and a PICO-8 port builds a table per
vector operation, every tick, against a 33 ms frame.

Five things about it are load-bearing:

- **No per-block header.** Lua's realloc contract hands back the true old size
  whenever `ptr` is non-NULL, so a block's class is a function of `osize`
  alone. Which makes one invariant absolute: **a request of 1–256 bytes is
  always a pool block and never anything else**, because the free path has
  nothing but the size to decide with. Pool exhaustion therefore returns NULL
  and lets Lua run its emergency GC and retry, rather than falling back to the
  heap — one heap pointer on a free list would be handed out later as a pool
  block and leaked past close.
- **One class per chunk, which is what lets a chunk go back.** A chunk is
  aligned to its own size, so `p & ~(chunk - 1)` is the chunk a block came from
  in a single AND; the header there holds that class's free list, its bump
  cursor and a **live count**, so the free that empties a chunk is the free
  that returns it to its slab — **O(1) worst case**, with no free list to walk,
  because every entry that could point into the chunk *is* the chunk's own
  list. Shared chunks cannot do it at any price: one survivor pins the whole
  chunk, and a cart's parse burst can leave most of a megabyte held for a third
  of it live, on a board with kilobytes of free PSRAM. The cost is a floor — a
  class touched at all holds a chunk, so eight classes hold eight — which is
  why a chunk is **8KB**: 64KB of floor, and 512 blocks of the commonest class
  have to die together to give one back.
- **One chunk size per run, and one empty chunk kept back.** The halving retry
  (to 4KB) still runs, but only for the *first* chunk of a run: the mask is
  what makes the lookup a single AND, and a second size would need a second
  mask. A later chunk that cannot be had returns NULL, and Lua's emergency GC
  now genuinely frees chunks before the retry. The one empty chunk the pool
  keeps — retyped to whatever class asks next — is what stops a loop that
  allocates and frees one block of an otherwise-full class from paying a malloc
  *and* a free every iteration.
- **Chunks come in slabs.** A slab is one heap block of 4 to 16 chunks side by
  side, a quarter of what the pool holds already. A block of a chunk's size
  *and* alignment cannot stand beside the next one, because the heap keeps a
  word between two blocks: asked for one by one, every chunk left an 8KB hole
  that holds no chunk, and the 177 chunks of Moy Home left PSRAM's largest free
  block at 23KB with 1.3MB free. A chunk that empties is its slab's again, the
  next one comes from the oldest slab with one idle, and a slab with every
  chunk idle goes back to the heap. Where the heap has no room for a slab it is
  halved, to one chunk at last, which alone has the ledger drop caches for it.
- **Blocks live in PSRAM; the per-class current chunk is a static, i.e.
  internal SRAM.** The free-list heads moved into the chunk header when chunks
  became per-class, so alloc and free each write one PSRAM word more than a
  static free list would; the header's hot fields are its first 32 bytes on
  purpose, one cache line per active chunk. The blocks stay out of SRAM because
  giving the VM more internal SRAM measured *slower* — the rest of the board
  starves for it. The large path's SRAM-first
  policy is untouched, and that is where the structures the policy was written
  for actually live — the Lua stack is one array well over a kilobyte, and so
  is a big table's node array.

**Every chunk goes back at `close()`** as well, after `lua_close` and never
before: nothing survives a run, and a cart that churned its way to a hundred
chunks must not hold them while the launcher is up. `alloc_stats()`'s seven
fields read all-zero afterwards except the peak.

`alloc_stats()` → `(sram_live, psram_live, peak, sram_denied, pool_live,
pool_cap, pool_chunks)`. The first four count the bytes **Lua asked for**, pool
blocks included and charged to PSRAM. The last three are the pool itself:
`pool_live` is the *class* bytes of the live blocks, `pool_cap` the usable
bytes across every chunk (the kept-back spare included, because it is memory
the pool holds), and the difference is slack — free lists, un-carved tails, and
the remainder each chunk's class size leaves. So the PSRAM the VM actually
holds is `(psram_live - pool_live) + pool_cap`, and its slabs' idle chunks. **`pool_cap` falls when chunks
go back**, and that is the number to watch — `tests/test_moycore_pool.py`'s
burst scenario is where that fall is asserted.

`sram_report()` → `(sram_free_min, psram_fallback, floor)`, or **`None`** on a
tier whose allocator has one region to choose from (the host, the wasm head).
This is the SAME switch above, reported per RUN rather than per session:
`run_begin` resets both meters and `close()` does not, so the console reads them
at the exit boundary, after the VM is gone (`Player.release_world`, #211).
`psram_fallback` is the field that matters — a **boolean about a regime
change**, because a cart that outgrows the floor does not fail and does not
warn, it starts allocating from PSRAM and runs about twice as slow. Both are
read where the large path already knows the free figure, so the accounting adds
one compare and no syscall; the consequence is that the low-water mark is
sampled at the VM's large allocations, which is where the floor decision is
actually made, and not between them. `sram_free_min` is `None` until a run
reaches that test at all.

## The per-verb profiler (`profile` / `verb_stats` / `verb_reset`)

A Lua/p8 cart draws through libmoy's C verbs straight into the framebuffer — for
a p8 cart literally so, since `moy_p8.c` makes the canvas the screen region — so
**every meter `DeviceCanvas` owns reads zero on this tier**. `DRAW2` says
`layer=0 batch=0 map=0 text=0 fill=0` and `BATCH` says 0 sprites while the frame
spends 40 ms somewhere. That is why every pass that asked where a slow port's
render went ended at "the cart's own code": there was no instrument that could
say otherwise.

These three open it. `profile(1)` replaces every C-function global with a
closure that times the original; `verb_stats()` returns `(hz, frames, ((name,
calls, self, inclusive), ...))` and `verb_reset()` zeroes it. The serial face is
`verbs on|off|reset` and a bare `verbs`, which prints one `VERBS` line of
**per-frame** calls and milliseconds (`runtime/boot/dev_channel.verbs_line`).

Four things about it are load-bearing:

- **It gates at INSTALL, not per call.** Disarmed, a cart's globals ARE the
  vendored C functions — there is no wrapper in the hot path, so there is no
  gate to test in it and nothing to measure. An `if (prof)` inside a verb
  reached three thousand times a frame is a tax the shipping frame would pay
  forever to answer a question asked twice a year. It is also its own switch
  rather than a rider on `diag`, for the same reason: a measurement session
  arms it, an ordinary diag session does not.
- **The clock is the CPU cycle counter** (`esp_cpu_get_cycle_count`, one
  instruction), not `mp_hal_ticks_us`. That clock is `esp_timer_get_time` on
  both S3 boards and costs about what the verbs being measured cost — at three
  thousand calls a frame it would not perturb the measurement so much as become
  it. The rate is MEASURED at install against the millisecond clock and handed
  back as `hz`, because the boards do not share one frequency and the host has
  no cycle counter at all.
- **Self and inclusive are both kept.** `foreach` is why: five calls a frame and
  ten milliseconds on moss moss, every bit of it the Lua function foreach was
  handed. Charged inclusively it reads as the slowest thing in the cart and
  aims a fix at the wrong file. A verb is charged what it spent minus what its
  callees spent, and non-verb Lua lands on the nearest verb enclosing it — so
  `t` is C cost for a leaf verb, and for one carrying an `in` it is C cost plus
  the Lua underneath.
- **The wrapper carries the original's upvalue and calls it DIRECTLY.** libmoy's
  p8 verbs keep the machine pointer in upvalue 1 and `register()`'s trampolines
  keep their index there, so the wrapper's upvalue 1 is the original's and
  `fn(L)` — never `lua_call` — leaves `lua_upvalueindex(1)` resolving correctly
  with no extra Lua frame. A closure with two upvalues would be mis-wrapped, so
  one is skipped rather than guessed at.

Install happens at `load()` when armed, before the chunk runs, because a cart
captures its globals as it loads — the p8 shim RESOLVES its verbs there
(`spr = __moy_p8_spr or spr`), so the name a cart calls is not the name libmoy
registered. Arming and then launching is the reading that misses nothing;
arming into a running cart still catches every verb it calls by global name.

## The per-FUNCTION Lua profiler (`lua_profile` / `lua_stats` / `lua_reset`)

The per-verb profiler above closes half the box: it says how much of a p8
frame is C. The rest is "the interpreter", and on a ported cart that is not one
body of Lua but **two** — the cart's own code, and the 1,348 lines defining 128
functions that `tools/p8_lua_port.py` emits into every cart it converts. Which
half the time is in decides whether there is anything to fix: the shim is
GENERATED, so a fix there lands on every ported cart at once.

`lua_profile(on, interval, shim_lo, shim_hi)` sets a Lua count+call hook;
`lua_stats(top)` returns `(hz, frames, interval, totals, rows, srcs)` and
`lua_reset()` zeroes it. The serial face is `luaprof on|off|reset [interval]`
and a bare `luaprof`, which prints one `LUAPROF` line
(`runtime/boot/dev_channel.luaprof_line`).

Five things about it are load-bearing:

- **It SAMPLES, and that is the whole design.** A call/return profiler pays its
  overhead per CALL, so it inflates exactly the functions that are small and
  called often — which is what the shim is made of, and what the question is
  about. It would find the shim expensive whether or not it is. A count hook
  fires every N VM instructions whoever is running, so what it weighs is
  instructions executed. `tests/test_moycore_loop.py` pins this with a fixture
  built to a KNOWN 3:1 split across a fake shim boundary, where a
  call-weighted profiler would answer 50%.
- **It perturbs, and the honest claim is narrower than "it doesn't".** Lua 5.4
  gates hooks per CallInfo through `trap`, so an unarmed VM pays nothing — but
  with `LUA_MASKCOUNT` set, EVERY instruction detours through `luaG_traceexec`.
  That tax is per-instruction and does not fall as the interval rises; only the
  per-sample work does, which is why the frame rate is the same at interval 256
  and 4096. What can be claimed is that the tax is the same for every Lua
  function and therefore CANCELS OUT OF A SHARE — and that is testable, not
  asserted: run one cart at two rates and the shares agree if it holds. Read
  the sample share, not the wall-clock one.
- **It cannot see the COLLECTOR**, and that is the one gap worth knowing.
  Collection runs inside the allocator at a `checkGC` point, not as counted VM
  instructions, so it generates no samples however long it takes. It lands in
  the wall-clock column, charged to whoever tripped it. A row whose `t` share
  badly exceeds its sample share is ALLOCATING, not computing. `lua_gc_mode`
  below is the lever for that, and the two shipped together.
- **The shim's line range is read from the cart that is loaded**, never baked
  in. The emitted block is a fixed 1,348 lines but it starts wherever that
  cart's data tables ended — line 26 in one port, line 163 in one that needs
  the raw sheet. `dev_channel.shim_line_range` finds the generator's two marker
  comments by streaming the file in blocks with a carry, because the board
  being asked has that same cart resident and a reader that pulled it into
  `splitlines()` would OOM the cart it was about to measure.
  **From `p8.lua`** on a cart the current importer wrote: a port is two scripts
  now (SPEC.md 4) and the shim is that one, so those are the line numbers the
  VM reports. `dev_channel.cart_shim_range` picks the file; a single-file port
  still answers from `main.lua`.
- **The range is CHECKED against the cart, not believed.** The shim owns
  `_draw` (the porter renames a p8 cart's own to `p8_draw`), so its
  `linedefined` must land inside the range the host passed. If it does not, the
  two are looking at different files and the pin is REFUSED: nothing is charged
  as shim and `lua_stats` says `pinned` is false, rather than reporting a
  confident split of the wrong cart. Pinning also keeps the prelude chunk
  (`moycore.exec`, whose lines also start at 1) out of the shim's bucket.

Disarmed there is no hook, no table and no allocation. Rows are identified by
`source` + `linedefined` rather than by name, because most of these functions
are local or anonymous and a name would be a guess; C functions are counted in
`c_calls` but given no row, since every one of them reports `"=[C]"` and would
collide into a single meaningless line.

## The cart VM's collector (`lua_gc_mode`)

`lua_gc_mode(mode, a, b, c)` reads and sets the Lua heap's collector — stop,
restart, incremental with its pause/stepmul/stepsize, or **generational** — and
returns `(heap_kb, running, generational)`. Serial: `luagc [stop|run|inc [pause
step size]|gen [minor major]]`.

It is a knob here rather than upstream because moycore OPENS the VM: libmoy and
the p8 shim are both vendored, but the collector's schedule is this file's. It
ARMS as well as sets, so it survives the relaunch every A/B tool performs, and
an armed mode is applied AFTER `load()`'s settling collect so a `stop` never
applies to the parse burst — the run's high-water mark, and the one thing that
must still be collected.

**A run is GENERATIONAL, and Lua's own default is not.** `load()` sets the mode
itself, because the default INCREMENTAL collector is not incremental at a
frame's scale: `incstep` paces itself against the ALLOCATION RATE — about a
hundred bytes of traversal per byte the cart allocates, at the default
`stepmul` — so once a cycle starts it walks a heap several times over inside
one frame's worth of churn, and the cart pays the whole cycle as ONE
stop-the-world pause. `gcstepsize` does not divide that: it says how often a
step runs, never how much of the cycle is left to do, and lowering it measured
NULL on glass. A minor collection traverses only what was allocated since the
last one, which is a frame's worth by construction. #107 is where the numbers
live, and `luagc inc` is how a run goes back on Lua's schedule for an A/B.

**An app's garbage goes sooner than a game's.** What outlives two minor
collections waits for a major one, and by default that is when the heap has
doubled: Moy Home, which builds a page's tables anew at each change, grew from
1.2MB to 2.5MB and left a console with 8MB no room for a download. So an app's
major collections come at half as much again (`MOYCORE_APP_GC_MAJOR`), and an
app whose page stands still is collected whole once it has grown by 128KB
(`MoycoreRun.tidy`, from the console's idle branch): 34 to 40 ms for Home's heap on
the Guition S3, while nobody waits.

**Stopping it is the direct measurement of what it costs**, which is why the
verb exists at all: the difference between a window with the collector running
and one with it stopped is collection, on the live cart with nothing else
changed. That measurement is worth taking before tuning, because a big heap is
not the same thing as a busy collector — an incremental collector's cost tracks
the ALLOCATION RATE, and a cart can hold a megabyte of long-lived data and give
its collector almost nothing to do.

Two verbs serve the pool and nothing else:

- **`gc()`** → the VM's heap in KB after a full, stop-the-world collect
  (`gc(kb)`: only where it is `kb` past what the last one left, else `None`). A
  diagnostic and a test verb, not a frame-loop one — but `load()` runs the same
  collect itself once `_init` returns, because the parse burst is the run's
  high-water mark and Lua's incremental collector would otherwise walk it out
  one step at a time while the frame loop needed the memory. It exists as a
  verb because SPEC.md 4.1 takes `collectgarbage` away from a cart, so nothing
  else can ask the VM to settle.
- **`pool_check()`** → `0`, or a negative code. The invariant the design rests
  on — a block masks back to the chunk it came from — is invisible from Python
  and does not fault when it breaks; it decrements a *neighbour's* live count
  and frees a chunk that is still in use. So the checker walks every chunk,
  every free list and both sets of links: `-1` no chunk size, `-2` a chunk off
  its own alignment, `-3` the global list's back-link, `-4` a class out of
  range, `-5` a live or linked spare, `-6` a free block that masks to another
  chunk, `-7` one off its class's stride, `-8` a free list longer than the
  chunk was carved (a cycle, or a double free), `-9` live + free ≠ carved,
  `-10` room-list membership disagreeing with whether the chunk has room,
  `-11` a spare that kept its class, `-12` the chunk count, `-13` `pool_cap`,
  `-14` `pool_live`, `-15` a room list holding another class's chunk, `-16` a
  chunk in use its slab calls idle, `-17` a slab kept with every chunk idle,
  `-18` slabs that hold other than the chunks in use and the idle ones.

`-DMOYCORE_POOL=0` compiles the pool out, which is the A/B: the P4 has abundant
internal SRAM and a different allocator profile, and per-board verdicts do not
transfer.

## Superset verbs, and which of them are C

`make_layer`/`image` and scenes are moybyte's, not the spec's. On the boards
and in the browser a layer's pixels and a paint image are the run's own C
(`moycore_lua.c`); the host still makes them through registered trampolines
and the int-handle prelude in `runtime/run/lua_ext.py`. Scenes are C on both Lua
hosts (`moycore_scene.h`): the cart's `.moyscene` texts go to the run before
the load (`scene_put`), are parsed there into Lua row tables, so no scene verb crosses. A paint image
keeps its text for the run, and its indices are a cache the run may drop
and decode again (moycore_lua.c's THE INDICES ARE A CACHE).

A cart that requires `moybyte.world` has the 2D event world over those rows
(`moycore_world.h`), opened after the preludes (`world2d`), stepped
inside `moycore_lua_tick` and in C whole, in a build that takes `moy_world`.

A compiled cart reaches the same tables through
four import modules named for the extensions its manifest declares
(`moycore_wasm_ext.h`: `moybyte.scenes`, `moybyte.images`,
`moybyte.prefs`, the game's prefs from its run's
grant, native/moy_app/moy_app_wasm.h, and `moybyte.world`, the event world the
run opens before its module, `moycore_world_wasm.h`), one body `moycore_wasm.c` and the host's
`runtime/host/moyhost_wasm.c` both include; the glue hands a declaring run
its texts with `image_put` and `scene_put` before `wasm_open`
(`lua_ext.put_wasm_media`), and the run's close frees them as a Lua run's.

What a frame calls is C (native/moy_play/moy_play.h), so a frame makes
no crossing: `col` (`moycore_superset.h`, which the registration
loops skip by `lua_ext.NATIVE_NAMES`), and `draw_layer`, the prelude's wrapper
over `__layer_blit`, which copies through the screen canvas's layer restore
(`moycore.layer_restore`, moy_gfx's `mg_lr_*`, whose predicted copy rides the
GDMA engine) or through libmoy's `moy_blit_window` where a host has none.

What a cart draws INTO a layer is the exception, and it is libmoy's verb table
again rather than a copy of it (#225): `moycore_layers.h` gives the prelude
`__layer_canvas`, a `moy_canvas` over the layer's buffer (which `layer_bind`
hands over from the `__layer_new` trampoline), and `__layer_verb`, which wraps
a screen verb into a layer method that points `con->canvas` at that canvas for
one protected call. The host's Lua shim (`runtime/host/moyhost_lua.c`) includes the
same header, so both Lua hosts draw into a layer through one body.

## A Lua app's role names

A Lua app or script's state opens with its role names: `moycore_lua_open`
calls `native/moy_app/moy_app_lua.h`'s opener (weak, so an image without
`native/moy_app` opens none) with the app's run the open was handed
(`run_begin`'s `app`, the Player's `moy_app.run`), which the state copies,
and installs `files`, `prefs`, `set_theme`,
`open_app`, `clipboard`, `io` and `os` as its permissions grant, and the
theme's reads (`theme.token`, `gen`, `light`, `name`, `variant`) where its
grant holds the theme, which every app's does, before the prelude and the
cart. The register loop never makes a trampoline over them
(`lua_ext.ROLE_NAMES`); `themes()` and `files.badge` answer from the Python
face's tables through two gated trampolines (`lua_ext.PRELUDE_APP`). A game
has no run and opens none of them. A compiled app's run holds its app run
the same way (`wasm_open`'s `app`, `moycore_open_c_t.app` for a run opened
with no VM), and the adapter's natives find it by the instance their call
comes from (`moy_app_wasm_run_of`).

## Testing

`tests/test_moycore_loop.py`, `tests/test_moycore_pool.py` and
`tests/test_semantic_traces.py` drive this module through a real MicroPython VM
on the desktop. That binary is a `make`
target now:

    make unix-micropython

It clones a pinned micropython, symlinks every native module that ships a
Makefile fragment (`moy_gfx`, `moy_lua`, `moycore`, `moy_audio`) into one
usermods tree, and builds `ports/unix` — about fifteen seconds cold, under a
second warm, into `.build/unix_micropython/…/build-moybyte/micropython`. Every
preflight builds it.

The target exists because the recipe used to live HERE, as prose, and prose is
not a build: the compiled-vs-compiled parity check
(`tests/test_gfx_binding.py::test_matches_the_native_moy_gfx`, the only place
two independently compiled rasters are compared) pointed at a hand-built
artifact nothing produced, so it passed on one machine and silently skipped
everywhere else. Tests that need the binary say so loudly when it is absent
rather than vanishing from the run.

`MOYBYTE_MICROPYTHON=/path/to/micropython` points them at a different build.

One verb exists only there: **`sram_sim(bytes)`** arms a simulated internal-SRAM
region on a build with no `esp_heap_caps.h`, supplying the free figure a board
reads from its heap. It is how the floor arithmetic and `sram_report`'s fallback
flag are driven where the tests run, and it is compiled out of every firmware
build — like `pool_check`, a test verb rather than a knob.
