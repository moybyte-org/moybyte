# moy_kernel — the kernel below the app verb table

The native kernel (#224, closed 2026-11-01; its leftovers are #245): the
board's entry and the VM service (`moy_kernel.c`, over `moy_kernel_int.h`), the frame loop
(`moy_loop.h`), the crash record and the boot decision (`moy_crash.h`), the
recovery floor (`moy_recovery.h`, its serial words and screen in
`moy_recovery_floor.c`) and first light with the boot animation and its chime
(`moy_boot.h`; a browser page plays the animation from its own port,
`firmware/web_runner/boot_anim.js`), the task watchdog the
frame feeds (`moy_wd.c`), an OS image's trial (`moy_trial.h`), the idle
ladder (`moy_idle.h`), the PERF line (`moy_perf.h`), the dev channel
(`moy_devch.h`), the OS log (`moy_log.h`, the ring every writer shares and
the dev channel's `log` word reads), the scheduler's callback guard
(`modmoy_guard.c`, the VM abort), the lease table (`moy_lease.h`, the
resources a process holds raw, safe from any task under its one lock), a
compiled program's device handles over it (`moy_dev.h`, served on the
caller's own task, the buses they drive, `moy_devbus.h`, and the device APIs
whose drivers' verbs it reaches weakly, `moy_dev_kinds.h`), the lock the app ABI's seqlock writers and the tiers' service tables take
(`moy_lock.h`), the process table (`moy_proc.h`, a row per
Lua or compiled run the Player launches), the service model's three pieces
(`moy_evq.h`, every process's event queue and the one wait; `moy_super.h`,
the one supervisor of background callbacks; `moy_vmq.h`, the one queue of
calls into the VM's task; the module `moy_evq`, `modmoy_evq.c`), a compiled
app's or game's screen handed to the console (`moy_screen_slot.h`), the
bar's status items, which a compiled program writes on its own task and the
console reads to draw (`moy_status.h`), the queue in front of the
console's notifications and the achievements process, which a program's
`notify`, `award` and `progress` reach on its own task (`moy_notes.h`), the
items handed to processes, which a compiled program's `item_read` and
`item_write` read and write on its own task (`moy_items.h`), and the
kernel's I2C bus (`moy_bus.h`). Each header states how
its piece works; `moy_kernel.h` holds the rules every kernel module keeps
(handles, PSRAM, stopping the VM), and `native/moy_play/moy_play.h` the
memory shares and the running set: every run the console holds as a
process from its start to its end, the front run, the OS log's current
process derived from them, and a process's end sweep of what this kernel
holds for it (its leases, its queue and device handles, its VM calls, its
supervisor's wake), which the console's Python reads and never copies. The design record is `docs/history/native_kernel_2026-09.md`
and its sprint docs beside it.

## The threading model

Who runs where, and what each may touch. The platform layer every module
builds on is three headers: `moy_platform.h` (what a build is for, the
monotonic clock, the mutex), `moy_kmem.h` (every allocation, its placement in
its flags, each PSRAM block booked in the PSRAM ledger, `moy_mem.h`) and
`moy_tasks.h` (every task the native tier starts, one table);
`tests/test_native_platform.py` holds our C to them. A fourth sets a level:
`moy_cold.h`, the first include of a unit that waits on a card, a flash or a
network (native/moy_store's and native/moy_net's), builds it at -Os on a
board, where the images build -O2 (`tests/test_native_cold.py` holds the set).

**The tasks** are `moy_tasks.h`'s table, plus MicroPython's `mp_task` (the
VM: `moy_kernel.c` starts it on the core the port names, core 1 on the
dual-core chips), the panel's flush feeder (`native/moy_flush`) and the P4
C6 driver's transmit task (`native/p4/moy_c6`). On the S3s a service's task
stands behind a game in front (`moy_behind.h`). On the host the same code runs as threads
(`MOY_THREADS`); in the browser as stepped callbacks (`MOY_BROWSER`), where
every lock is empty and nothing blocks.

| task | may touch | through |
|---|---|---|
| `mp_task`, the VM | the VM's heap and every Python object, which no other task touches; the kernel's tables | the locks below |
| `moy_loop`, the frame while no VM runs | the frame loop's state, the glass and input stages | the VM's own: it exists only while the VM does not |
| `moy_input` | the input rings the ISRs fill, the event queue | the ISRs' spinlock (`moy_input.c`'s `ISR_LOCK`); `moy_sync.h`'s lock |
| `moy_cursor`, the pointer plane's follower (the P4s) | the scanned buffer's stamp, the pointer and the mice's untaken motion, read | the plane's lock, taken only by a trylock (`native/moy_glass/moy_cursor.h`); the input stage's sequence count (`moy_input_pointer_ahead`); woken by a task notification |
| `moy_audio`, `moy_mic`, `midi` | the mixer, the microphone's ring, a MIDI port's ring | the output's mixer lock (`moy_aud_out.c`), a critical section (`moy_mic.c`), one writer per ring (`moy_midi.c`) |
| `moy_media` | its stream's state and buffers | the stream's mutex (`moy_media.c`) |
| `moy_fetch`, `moy_lora`, `usbdisk` | their request rows | a critical section (`moy_fetch.c`), the radio's timed mutex (`moy_lora.c`), a binary semaphore (`moy_usbdisk.c`); each woken by a task notification |
| `moy_sock`, one an open WebSocket | its slot: the connection, the messages both ways | the lease lock, which its app's calls hold too; woken through a loopback socket its `select()` waits on (`moy_ota.h`, THE WAKE) |
| `moy_svc` (a Lua service), `moy_elf` (a compiled program's thread) | the kernel's tables through their APIs: status, notes, items, devices, leases | `moy_sync.h`'s lock, the lease lock; the VM only by a hop |
| `moy_sh` (a shell runner), a terminal's face (SSH, serial, web) | the store, the process table, their session | the store's lock (`moy_store_lock`); the VM only by a hop |
| `moy_web`, the webhost's server (a console's while it serves) | its sockets, its request buffers, the store | the store's lock and its bus gate; the hand-off to the VM (the parked request, its answer, the shelf) under the webhost's own lock, the VM's control calls between its passes (`moy_webhost.c`, THE SERVER'S TASK); the VM never |
| `moy_pake`, the web login's key job | its one job record | atomics, its handle under a critical section, and a task notification (`moy_webauth.c`) |
| `moy_radio`, the ESP-NOW link's service | the radio's two lanes and the frame it hands the radio | the ring's latch (`moy_link.c`, THE SERVICE); woken by a task notification; the VM never |
| `moy_live`, the live socket's bridge (one a page's socket) | that socket, the radio's link and ring | atomics on the socket it serves, the ring's latch (`moy_live.c`, `moy_link.c`); the VM never |
| `moy_save`, the saver | the store, a cart's queued pmem | the store's lock and the bus gate around each record it writes (`native/moy_store/moy_save.h`); its slots' mutex; woken by a task notification |
| `moy_boot`, the boot animation (a START boot's first seconds) | its band (on an S3 the panel's bus, a band at a time) or the panel's scan buffers, the panel lent to it, the mix's background stream | the flush's or the DSI's lend (`moy_flush.h`, `native/p4/moy_dsi`), the bus's turn around each band on a bus a card shares (`modmoy_lcd.c`) and the store's lock around an owed frame there, the mixer's lock; the VM never |

**The VM is reached from another task through `moy_vmq.h` only**: a hop
(`moy_vmq_hop`, the door a compiled program's file rows and a wasm row take:
the function runs on the VM's task while the caller waits) or a posted call
with a ticket (`moy_vmq_post`). The VM's stop (`moy_kernel.h`) ends the tasks
that hold VM state before it sweeps.

**One lock per kind of hold.**
- A few loads and stores: `moy_sync.h`'s lock, a critical section on a board
  and a spinlock elsewhere, never held across an allocation or a wait. The
  event queues, the VM queue, the supervisor, the notes, the items, the
  status items and the screen slot keep their tables under it; their waiters
  block in `moy_sync_wait`, never under the lock.
- A hold across a wait, an allocation or a copy: a `moy_mutex_t`
  (`moy_platform.h`). The lease table (recursive: a driver reached under it
  may lease again), the store's volume lock (`moy_store_lock`, recursive and
  per task), the PSRAM ledger's (`moy_mem.h`, a leaf: nothing is taken or
  allocated under it), the settings, the watch on a run, and `moy_lock.h`, which the
  app ABI's seqlock writers and the tiers' service tables take.
- The locks a module makes itself (a radio's timed lock, a runner's binary
  semaphores, the audio output's start-and-stop pair) are the guard's
  allowlist, each with its reason.

## A game's start

A P4 can restart into one compiled game with no Python VM: the L2 cache at 512
KB with 128-byte lines (`moy_l2.c`), which the console's own start gives back
to the heap as 256 KB. A module asks for it with `"start": "own"` in its cart's
manifest. Where the start can't be made (its launch file isn't written, or an
update has not proved itself yet) the game plays beside the console.

- **In.** `runtime/run/game_boot.py` says once what it does, names a held game
  the restart ends, saves everything (what cannot be saved keeps the game from
  starting), and writes one launch file (`moy_game_file.h`): the module's path
  and what `moy_elf.game` is handed, the resume record, the cover for the quiet
  screen, and the pictures of the pause card and the touch pad, drawn by the
  console. `moy_game_go` leaves a record in LP memory (`moy_game_back.h`) and
  restarts.
- **Meanwhile.** `moy_game_boot.c`'s task stands in the VM's place. The module
  is admitted by its signature or the cart's consent, as under the console. USB
  and Bluetooth pads and the glass play it; its saves are written each second,
  at a pause and at its end. Wi-Fi, services and the dev channel are not there.
  `moy_game_in.c` says what an input is there, by the console's rules:
  the letters are the game's buttons, and so is Start (the touch pad's pill, a
  pad's, a keyboard's Enter) for a game that lists it, with Select or held
  alone the pause card; `tests/test_game_buttons.py` holds every button from
  every input to one table, beside the console and here.
  The pause card (`moy_game_card.h`) holds it: Resume, Restart, Volume,
  Brightness, where the stick stands, Quit.
  The PPA scales a picture from the game's own memory (`moy_game_view.h`), so
  no picture is copied and a present returns once the PPA has read it; what
  stands under the pause card is the panel buffer shown last. The panel is
  refreshed 60 times a second at most (`moy_dsi_line_more`,
  `native/p4/moy_dsi/moy_dsi_panel.h`), as each refresh reads a frame of the
  PSRAM the game runs from; the console's start has the panel's own rate again.
- **Out.** The game's end, a crash, a hang (the watchdog) or a power cut: each
  next start is the console's. It reads how the game ended, takes over what the
  pause card set (`game_boot.settle`), and lands where a run the VM stopped for
  lands. The request is cleared as the start reads it, so no crash comes back
  to the game.

`game_boot.test` asks a start to leave, crash, hang or press its pause card for
the on-glass checks (`tests/glass/test_game_start.py`).

## The float functions

A float that a match's two sides compute must be the same bits on both
(`docs/netplay_v1.md` §5), and a Python cart's `math` module (and float `**`)
reaches the C library's single-precision functions, as a Lua cart's `math`
library and `^` do (`LUA_32BITS`: its `l_mathop` names the float functions,
linked into the same image). The C libraries part: the boards
link newlib's, the browser's wasm musl's, the host's R32 build glibc's, and
each rounds `sin`, `exp`, `atan2` and the rest a little differently. So every
tier links one set in their place, the kernel's: MicroPython's own `lib/libm`
(fdlibm's float functions by way of newlib-nano, and musl's), the files
`micropython.mk` and `micropython.cmake` both list. The trigonometric,
inverse trigonometric, exponential, logarithmic, power, hyperbolic, error and
gamma functions are taken; `log2` is the math module's own, `log` times
1/ln 2 (`MP_NEED_LOG2`, which both build files define); `sqrt`, `fmod`,
`floor` and the other exact functions are the C library's, since IEEE
rounding leaves them one answer.

A Lua cart's numerals and `tonumber` are read alike too: newlib's `strtof`
rounds through a double, so a numeral near a float's halfway point read a bit
apart on a board, and the Lua VM reads numbers with its own correctly rounded
parser on every tier (`native/moy_lua/moy_strtof.c`, wired in `luaconf.h`).
A Python cart's numerals are MicroPython's own parser on every tier already.

The set is compiled with `-ffp-contract=off`: the S3's and the P4's FPUs
have a fused multiply-add, which rounds once where the source rounds twice,
and the wasm has none. On a board the set is a static library of its own
(`moy_libm`), because a usermod's sources are compiled by a target no source
property reaches. `tests/test_web_lockstep_floats.py` holds the R32 build and
the wasm to one answer, bit for bit, over every function and each one's
domain and over Lua numerals that a double's rounding reads wrong, and every console's suite (`tests/glass/test_carts.py`) holds its
`atan2` to the wasm's.

## Decisions

- **The OS is native code below the app verb table; Python is an app runtime**
  (owner, accepted 2026-10-05). It reverses "MicroPython is the shell": a run
  that needs no VM gets the PSRAM the Python heap held.
- **The kernel's language is C (owner, 2026-10-06, #224).** Sprint 1a built
  the store's index in both C and Rust and measured both on every target
  (#224 holds the evidence). On Xtensa, Rust builds only with Espressif's
  forked nightly, which cannot use the S3's zero-overhead loop, so the hot path
  ran slower than C's, and forcing the loop crashed the fork. Rust's bundled
  runtime silently shadowed the board's libc and libm, and on the P4 failed to
  link at all on the float ABI. Rust doubled a small component's code size.
  And the kernel is mostly glue to C (ESP-IDF, libmoy, MicroPython, WAMR).
  What C gives up is memory safety by construction, so **containment is
  mandatory in any language**: the host builds under ASan and UBSan in CI,
  every parser of untrusted bytes is fuzzed, the kernel stays small and
  crash-only (it records its reason and reboots to the floor or the launcher),
  and runtimes hold handles, never pointers (`moy_kernel.h`).
  `tools/native_check.py` runs each component's suite and fuzz under both
  sanitizers.
- **Rust is revisited per subsystem, never assumed**: when upstream LLVM's
  Xtensa support lets the S3 build with a stock compiler, or for a
  self-contained core behind a narrow C interface. The bar is the spike's six:
  link into all five firmware targets; link into the web runner under the
  pinned emscripten; load on the host through ctypes and in the unix
  MicroPython build; report each image's delta against the C twin, the web
  bundle counted (it rides every board's image); bench unaligned loads and the
  instruction-cache miss rate on the S3's hottest path with no regression; run
  under CI in the time preflight allows. `experiments/rust_probe/` is the
  record of what a Rust build of each target needs.
- **Our own apps stay Python (2026-09-27).** Rewriting them frees no memory,
  because their memory goes when the VM stops; the editors and Paint change
  most, and a Python edit needs no firmware build; and our apps on the table a
  kid's app uses is the test that table gets. The launcher is an app too; its
  place was left to measurement (owner, 2026-10-05): it goes native only if a
  Python launcher's return misses its budget. The window managers and
  `console.py` stay Python: sprint 7, which would have moved them, is
  cancelled (owner, 2026-11-01, #246), its memory motive met by the VM stop.
- **The recovery floor is native**, because a kernel that reboots into a
  Python launcher has no floor when the VM cannot start (`moy_recovery.h`).
  Its screen is the recovery console (owner, #246: the terminal is mostly C,
  and the console is the same component): the Terminal's C face under the
  reason and the choices (`native/moy_sh/moy_sh_floor.h`), fed by the board's
  C input drivers through the kernel's input table, the card mounted from C
  as it opens.
- **PSRAM has one owner, a ledger in the kernel (owner, 2026-12-13,
  `native/moy_kernel/memory_budget.md`).** It reverses 2026-09-27's "no interim
  memory mechanism": the VM stop undoes such work only while a compiled game
  runs in front, and the shell and the Editor run with the VM up.
- **Internal SRAM has a floor and a check at each start, no split between the
  console and games (`native/moy_kernel/internal_memory_2026-12.md`).** Nothing
  is taken back from a running game.
- **Every kernel block states how long it lives (2026-12-20, #456,
  `native/moy_kernel/memory_lifetimes_2026-12.md`).** `moy_kalloc` takes a lifetime beside
  its placement; a block that lasts stays out of the general heap, and the
  on-glass suite names by call site a block that breaks the rule.
- **Not built, by decision (2026-09-27):** a retained widget tree, in any
  language (`docs/surface_model_v1.md` L7); a soft-reset backstop; raising
  the gc heap's reserve (declined 2026-09-26, #158; `MOYBYTE_GC_SPLIT_KEEP`). A fixed region for
  the Python heap stays unbuilt (`native/moy_kernel/memory_budget.md` §9). Module text runs
  in place from the code area instead of a partition of its own (owner,
  2026-12-04, `native/moy_store/code_area.md`). The kernel sprints moved no shipped app,
  editor or Layout class out of Python and changed no cart verb. One VM at a
  time was a non-goal of the sprints; the 2026-11-01 OS direction (#246)
  reopens it with a spike of one MicroPython instance per process.
