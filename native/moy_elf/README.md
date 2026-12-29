# moy_elf — the native tier

A native app or command is an ELF module per chip, built with the SDK
(`sdk/README.md`) against the OS table and installed on the user's consent to
`full_access` ("Full access to the console" on an S3, "Run its own machine
code" on a P4, where it runs isolated). The design and the owner's decisions are
`docs/os_2026-11/tiers.md` §1; this file is the map of the code and the
decisions the code rests on.

| file | what it is |
|---|---|
| `../os_calls.json` | the ONE SOURCE of Moybyte's calls: a row with an `elf` ordinal is a row of this table, appended, never changed |
| `moy_os_table.h`, `moy_os_rows.h`, `moy_os_table.c` | generated from it (`tools/gen_os_table.py`): the row enum, the kernel's prototypes, the table, and the body of each app call (below) |
| `moy_os.h`, `moy_os.c` | the process model: its platform, records, threads and handles, and the rows not below |
| `moy_os_files.c`, `moy_os_net.c`, `moy_os_proc.c` | the file and stream rows, the socket rows, and a process from its start to its reaping (THE WATCHDOG) |
| `moy_os_int.h` | what those four files share, and nothing else includes |
| `moy_elf.h`, `moy_elf_check.c` | the verdict a module passes before it is relocated |
| `moy_umode.h`, `moy_umode.c`, `moy_umode.S` | the P4s' isolation: the boot PMP layout, the trap side, the windows |
| `../moy_exec/` | the P4s' and the S3 consoles' take: a module's published code made visible to instruction fetch (Code a module makes) |
| `moy_os_check.c` | generated from `os_table.json`'s `u`: each row's argument rule, checked before a U-mode call runs |
| `modmoy_elf.c` | the boards' binding (`moy_elf`): store file to PSRAM, signature, verdict, relocation, or a P4's start in place |
| `moy_xip.h`, `moy_xip.c`, `modmoy_xip.c` | a module run in place (`moy_xip`): its table, its block, its admission into the code area; the C3's part, the unix port's, and the P4s' table and admission |
| `elf_loader/` | Espressif's loader, vendored and patched (`UPSTREAM.md`) |
| `runtime/host/moyhost_elf.c` | the host's loader: a host module through the dynamic loader, under the same C |
| `runtime/run/elf_run.py` | `ws.runtimes["elf"]` on every tier: commands, services, and a game in the Player |
| `../../sdk/include/moybyte/game.h` | a game's frame loop and screen over the two screen rows and libmoy's raster |

## The module ABI

- **A module imports nothing by name.** The SDK's archive (`sdk/src/`) holds
  the entry (`_moy_entry`, the one address the loader calls) and one stub a
  row, which calls the table's slot by ordinal and records that ordinal in
  the module's `.moy.rows` section. The entry writes `.moy.table` ("MOYT" and
  the table version it was built against). The boards' resolver refuses every
  name, so a module that links a symbol it does not define fails the load.
- **The verdict** (`moy_elf_check`) reads the file before anything is
  relocated: the chip's machine, `.moy.table` present, every row in
  `.moy.rows` below this console's row count (else "needs a console update",
  naming the row), and on a board no undefined dynamic symbol.
- **The entry's ops** are `moy_os.h`'s `MOY_ELF_OP_*`: BIND hands the table
  and answers whether the module defines `main` (a hidden weak reference the
  link resolves to 0 where it lacks it); MAIN calls it, a command's run and a
  service's loop alike. Ops 2 to 5, a service's dispatched hooks, were
  retired with the one service model (2026-11-08) and are never reused. The
  loader's own call (no table) runs the constructors.
- **errno is a row** (`__errno`, the glibc name `__errno_location` on the
  host): a slot per thread in the kernel, so a module's C library and the
  rows agree on one errno.

## The table's rules

The table is the rows of `native/os_calls.json` that carry an ordinal: the
POSIX rows and the kernel's own (`moy_log`, `moy_term_size`, the service
model's `moy_send` and `moy_on`, which a WASI program imports too, and a
game's screen, `moy_screen` and `moy_present`, 117 and 118,
`moy_present_lut`, 137, `moy_present_size`, 140, and `moy_present_hold`, 148) with
their C prototypes as written there, and the app calls, whose prototypes
the generator writes from the row's neutral types. `tools/gen_os_table.py`
checks the source: a row keeps its slot and its prototype, a row no published
module calls may go (`gone`, the ordinals whose slots answer ENOSYS: a
service's timers and input readers and the immediate ui's pulls, 38 to 40,
119, 120 and 126), and the version is the slot count, so it moves on an
append and on nothing else. `tests/test_os_table.py` pins the generated files
to the source and the source to `tests/fixtures/os_table_frozen.txt`: a row
renamed, reordered or retyped fails it.

A row's body is a C function the shell and WASI already serve: files and
streams through the spawned program's session calls (`native/moy_sh/moy_sh.h`)
under the policy WASI uses (`native/moy_sh/moy_sh_prog.h`: the folders the
permissions grant, the OS log for a background run's streams, Ctrl-C and the
budget). No row is a second implementation of a shell or WASI call.

**An app call** (`moy_files_*`, `moy_prefs_*`, `moy_clipboard_*`,
`moy_nav_open_app`, `moy_notify`, `moy_open_with`, `moy_share`, `moy_award`,
`moy_progress`, the wakes `moy_every` to `moy_at`, and
`moy_service_start` to `moy_service_running`, and `moy_pick` with the
item rows `moy_item_read` and `moy_item_write`, a pick heard as the
system's message `moy_open`, the device handles `moy_dev_open` to
`moy_dev_get`, and the status item's rows; each is in
`docs/api_reference.md`) is a row of the app ABI's role table,
reached through the same door a compiled app's import is
(`native/moy_app/moy_app.h`'s `moy_app_role`): its generated body packs its
fields and calls `moy_os_call`, which runs it for the process's app run on the
task that serves its session (the VM's), or reads what the look and the
clipboard write where it is called, under the app ABI's seqlock, or runs a
row `how` "here" names (the clipboard's write, the device handles,
`moy_service_stop`, `moy_service_running`) where it
is called too, hopping only an answer of `MOY_APP_NEEDS_VM`. The run is a
grant of the command's own, owned by its pid, over the roles its granted
permissions name (`runtime/shell/sh_door.py`, as a service's is), handed to
`moy_os_command`; the console calls answer as that pid, under its
`notifications` and the front's gate. An answer is a number or a length, or
-1 with errno (EACCES a role or a folder the grant lacks, ERANGE a buffer too
small, EAGAIN the VM's queue full). A service has no session: its calls run
for a run grant the scheduler makes it the same way
(`scheduler.compiled_run`), a row the table answers here (the store's and the
settings' among them, `native/os_calls.json`) on its own thread, and the rest
as hops on the VM's queue (`native/moy_kernel/moy_vmq.h`) that the
scheduler's poll runs, its thread waiting meanwhile. Neither a hop's wait nor
a here row's time is its wake's cost. The
toolkit's `ui` rows are deferred for this tier (`"elf": "deferred"`).

## The process model

`moy_os.h`'s header is the authority. What it rests on:

- The OS makes every thread: a task at the process's caps (`moy_os_caps_t`),
  its stack in PSRAM (internal RAM on a C3, below). The defaults (`moy_os_default_caps`) are core 1 at the
  VM's priority on an S3 and core 0 on a P4, where core 1 is the frame's;
  an S3 game's first thread runs on core 0 at that priority, beside the
  flush feed, so its frames and the console's do not take turns on one CPU
  (`moy_os_game`).
  A game's threads besides its first (its par lane) have no core on a P4
  or an S3: FreeRTOS SMP runs them on whichever core is free, at the VM
  task's priority, under the compositor and present tasks
  (`moy_os_caps_t`'s lane; owner, 2026-11-19). On a P4 the VM is raised one
  above them while a game is live, so a lane that is busy takes what the VM
  leaves of its core and never a turn from it (`moy_os_proc.c`, THE VM OVER
  A GAME'S LANES).
  ESP-IDF pins a thread with no core to the core it first computes in float
  (or with the vector unit) on. On a P4 the first lane to is moved off the
  core of the game's first thread before that (`moy_umode.h`, THE LANE THAT
  COMPUTES). On an S3 it is pinned where it runs, so a lane that computes in
  float beside its game chooses its core itself, as Retro's emulator does
  (`experiments/retro_go/port/cores.h`).
  `pthread_create` is the one thread verb; the table has no task, timer or
  ISR primitive.
- A service is `main` on its own task, a loop blocked in `poll` on its
  event descriptor (`MOY_EVQ_FD`, its kernel event queue,
  `native/moy_kernel/moy_evq.h`) with its nearest deadline as the timeout:
  the one kernel wait (`moy_evq_wait`), so nothing is dispatched to it and
  nothing drains for it. Its stop hangs the descriptor up; its wakes are
  charged to the one supervisor (`moy_super.h`); a service that returns by
  itself is swept on the console's task (`moy_os_reap`), at the
  scheduler's poll (`runtime/system/sched_compiled.py`, COMPILED SERVICES),
  which starts, stops and restarts it as any service.
- Native code is not aborted where it stands by a timer. A wake that runs
  on without polling its descriptor again is struck at that poll by
  `moy_os_reap`'s watchdog (`moy_os_proc.c`, THE WATCHDOG), once for each
  `MOY_SUPER_ABORT_US` of its own time (a hop's wait and a here row's time
  are the console's), and killed (137) by the strike that suspends it; a
  kill deletes its threads where they stand, as a stop past its time does.
- A game is a service's loop with a screen (`moy_os.h`, A GAME), started by
  the Player for its run's pid (`moy_os_game`) and never the scheduler's: it
  hears the system's `frame` message ([held, pressed, ms], and an app's
  input words after them, `MOY_OS_FRAME_IN_*`, its layout words among
  them) once a frame while it has
  read since the last, so a slow game is never flooded and a paused one is
  sent nothing, and it presents a whole screen with `moy_present`: palette
  indices, or an app's RGB565 (the screen's depth, `moy_os_game`'s), which COPIES it into the process's frame
  (kernel memory, so a U-mode module is never handed a kernel pointer and
  its own buffer stays its own), or, while the kernel's front shows the
  game, LENDS it: the front shows it from where it lies and the present
  returns once nothing reads it (`moy_screen_slot.h`, THE LEND), so to the
  module it is a copy either way. A compiled cart's palette frame, whose
  colours lie apart from its indices, is `moy_present_lut`. A module whose
  picture is another size than its screen (an emulator's) names it with
  `moy_present_size` and presents frames of that size: the console scales
  each into the rectangle of the screen the module gave, with the PPA from
  the frame's own pixels where the board's front has that op and by nearest
  into the slot anywhere else (`moy_screen_slot.h`, A SIZED FRAME). A module
  that draws in turns into several pictures says with `moy_present_hold` that
  a frame stays as it is until its next present returns, and an S3's front then
  sends it to the panel from the module's memory, uncopied (THE HOLD). The frame has one writer at a time: a
  present waits while the frame is READY or TAKEN, and the console's frame
  call (`moy_os_game_frame`) lets the taken one go only at its next call,
  once it has drawn it. That call serves the game's hops while it waits, as
  a stop does. A game draws with libmoy's raster, linked into the module
  from the SDK (`sdk/README.md`), or writes its indices itself; the verbs
  are not rows (owner, 2026-11-09, #246).
- Every registration is a handle in the process's record, swept with its
  pid's leases however the process ends (`moy_os_stats`' `swept`).
- A command's rows that touch the session run on the task that serves it.
  In the foreground that is the shell door's, a step at a time: the door
  answers RUNNING and the session steps it as it steps a role command
  (`native/moy_sh/moy_sh_board.c`'s `b_spawn`), so the console's frame and
  its dev channel go on while the command runs and Ctrl-C stops the job. In
  the background the door waits out the whole run, feeding the task
  watchdog. A WASI command is the same job (`native/moy_wasm/moy_wasi.h`),
  and both serve their steps through `native/moy_sh/moy_sh_prog.h`'s one loop.
- Memory a module maps (`mmap`, the SDK's heap arenas) and its sockets are
  handles in the same record, so the end frees and closes them
  (`moy_os.h`'s MEMORY and SOCKETS). On a P4 a mapping, or a
  module's own block, of 256 KB or more needs no one free block of PSRAM: where
  none holds it, it is made of pages (`moy_os_u_take`, `native/moy_pages/moy_pages.h`),
  and `moy_elf.mem()`'s last number tells the Player so.
- The network is the radio's `native` lease tag
  (`native/moy_kernel/moy_lease.h`): a process's first socket calls the net
  hook (`moy_elf.on_net` on a board, `elf_binding.on_net` on the host) on
  the task that serves its session, and `runtime/run/elf_run.py` holds the
  WiFi for it until the last such process ends. The `network` permission
  reaches the kernel as the run's `MOY_OS_NET` flag (`runtime/shell/sh_door.py`).

## The C3

The C3 Zero takes the in-place part alone (board.toml's take `part = "xip"`,
`micropython.cmake`'s THE XIP PART): `moy_xip.h`'s loader, the native tier's
admission into the code area and the verdict, without Espressif's loader or
the process model, which its slot has no room for (#320 has the cost). A C3
module is built to run in place (`tools/elf_xip.py`, `-ffixed-s11`): its
text and rodata stay in its code-area extent, run through the instruction
bus's alias of the store's mapping, and its data, bss and GOT are one block
of internal RAM taken at its start, which its code reaches through s11.
`moy_xip.h`'s header is the authority on the register, the block, the table
and what the path trusts. The extent is committed only when the module's
signature verifies with no consent (`moy_code_admit_elf`); an unsigned module
has no way onto a C3. A module started here is bound to `modmoy_xip.c`'s
table (`write` to 1 and 2, `moy_log`, `__errno`; every other row ENOSYS) and
runs on the task that calls it, unisolated, as on an S3, so a module's fault
resets the board. A module that uses floats does not link for the C3: the
toolchain's soft-float `libgcc` for rv32imc is not position-independent; one
that calls the toolchain's `qsort` is refused in place (it calls the
comparator with s11 its own).

## In place on the S3s

**Decision (owner, 2026-12-15): an S3 module big enough runs in place from
flash; big modules are the reason for it.** Its text in flash runs at the
speed of its text in PSRAM (the prototype `s3native-xip-proto`, 3f1c6480e,
measured on the T-Deck and the CoreS3 on 2026-12-12 and again after
b538bc7dd and e17761bb7, #320): both go through one instruction cache, so in
place is a PSRAM lever, and a big game needs its PSRAM. It replaced
fba7f028b's every module relocated; built in 8b64791d5.

- **The literal pool is what moves.** Xtensa code reaches every address
  through `l32r`, a load at most 256 KB behind it. `tools/elf_cart.py` links
  an in-place module with all its literals in one run below its text and
  its text 256 bytes short of a 4 KB boundary (`XIP_LD`;
  `tools/elf_xip.py`, AN S3 MODULE), and the code area places its extent so
  that text starts a flash page (`moy_code_place`'s `page_at`). The start
  maps THE WINDOW (`modmoy_elf.c`): one 64 KB page of PSRAM holding the
  pool, its addresses moved for this run (`moy_xip.h`, THE POOL), then the
  text's and rodata's flash pages, which are never written. Data and bss
  are a PSRAM block.
- **The threshold is the PSRAM.** In place holds one 64 KB page per
  running module, where relocating copies the module's text, rodata and
  `.got.loc`; so a module whose three pass 64 KB is built to run in place
  (`elf_cart.CHIPS`' `xip_min`), and a smaller one stays relocated. The
  flash it costs is the extent's alignment: up to a page less a sector of
  the area below it stays free.
- **Relocated**, a module is two PSRAM blocks: its text, with its literal
  pool behind it, and its data sections at the spacing they were linked at
  (about a page more than their sizes: the gap the linker leaves before the
  writable ones). A block the heap cannot give fails the load, which the
  console's log says ("Failed to malloc") and the run answers.
- **An address below `.rodata`** (a table of constants read from `&tab[-1]`)
  would lie in the text, which moves apart from the data, so the build puts
  room for it in front (`elf_cart.before_rodata`).
- **Where it cannot**: a text whose last `l32r` cannot reach back to its
  pool (256 KB, less the pool), or one the pass refuses, links as an
  ordinary module;
  code and rodata past the window's 960 KB, a second module while one holds
  the window, an extent placed off a page, no area, area(False) or an
  unsigned module run from the file's copy in PSRAM, the pool written over
  its own place there. An S3 image from before 8b64791d5 relocates by section
  and finds no `.lit`: it refuses such a module ("would not relocate").

## In place on the P4s

A P4 module is built to run in place too where the rewrite takes it
(`tools/elf_cart.py`'s `CHIPS`: `-ffixed-s11`, `tools/elf_xip.py`), and one
it refuses, a module that calls the toolchain's `qsort`, is an ordinary
module the loader relocates as before (owner, 2026-12-09: in place on every
board). `modmoy_elf.c`'s IN PLACE starts one with no relocation, in U-mode
as any module:

- **Its text and rodata stay where they lie**: in its extent of the code
  area when its signature admits it there, written at its first run
  (`moy_code_place`, filed under the cart's folder and file name, the
  file's crc32 its identity; the writer admits it where it lands) and
  admitted again where it lies at every later start, since an update may
  change the image's keys; else in its file's copy in PSRAM (no area, no
  room, a module with no signature that runs on the cart's consent,
  `moy_elf.area(False)`), which the run keeps.
- **Its block** is the gate, RX, then `[GOT | data | bss]`, RW, in PSRAM;
  its text is a window of its own, RX and never W (`moy_umode.h`'s PMP
  entries 13 and 14), which leaves four slots for its other extents. A row
  may read its rodata where it lies (a string constant in flash).
- **s11 is its process's**, set on every way into U-mode (`moy_u_run`:
  BIND, the constructors, the entry, each thread's start). A trap saves and
  restores it and kernel code keeps it (callee-saved), so the module's code
  reads its data through it everywhere.
- `moy_elf.load()` says which way the last load took and what its run
  holds; `moy_elf.area()` counts the ways since the boot. The numbers are
  issue 81's.

## Isolation (the P4s)

How the P4s isolate a module (owner, 2026-11-07, `docs/os_2026-11/tiers.md`
section 1). `moy_umode.h`'s header is the authority on the PMP layout and the
traps; what the rest rests on:

- **One block a module.** The loader's one segment allocation is the block
  (`-Wl,--wrap=esp_elf_malloc` in `modmoy_elf.c`): 128-aligned, the gate
  first, then the module's text RX and its data RW, split at the first
  128-byte line of its data segment. A module whose text and data share a line
  is refused. A module in place has the gate and its data in its block, its
  text a window of its own (In place on the P4s). The gate is the U-mode table the SDK's stubs call through (the
  S3's layout, so one SDK serves both chips), each row a stub that makes the
  ecall with its ordinal in t0, and the stub a hook returns through.
- **Everything else the process has is an extent**: each thread's U stack
  (its errno, its last `readdir` entry and, on the first thread,
  argv and the environment at the top), each mapping (128-aligned, a block of
  its own: the SDK's heap arenas are mappings), `getaddrinfo`'s answer. A row
  hands back nothing in kernel memory.
- **A row's arguments are checked by the row's rule** (`os_table.json`'s `u`;
  `tools/gen_os_table.py` refuses a pointer parameter without one) against
  the calling thread's process before the row runs. A pointer outside it ends
  the process, as does an ecall past the table, or any ecall from BIND, which
  has no rows. The thread counts as in a row from before the check
  (`moy_os_u_row`), so memory the check passed is not freed under the row by
  another thread's `munmap` or end. What another thread could change after the
  check is read once: a length read through a pointer (`accept`, `recvfrom`,
  `getsockopt`, `getsockname`, `getpeername`) is copied and the buffer checked
  again by the copy, a path is copied before the session's task reads it
  (`fcall`), a door row's texts are measured once, a text a row reads in place
  (a log line, a message's names, an environment key) is read no further than
  the end of its region (`text_len`, `moy_u_room`), and `getaddrinfo`'s answer
  is the process's only once it is in the process's memory.
- **A handle names its own process's object, never a reused slot's next one.**
  A `pthread_t`, a `DIR` and a mutex's id carry their slot's 16-bit
  generation; a descriptor and a socket are the process's own numbers, reused
  lowest-first as POSIX says, and a number the process does not hold is
  `EBADF`. An object a row is using outlives another thread's end of it: a
  socket closed under a `recv` is shut down and closed by the row's end, a
  mutex waited on refuses its destroy (`EBUSY`), a `readdir` holds the table's
  lock against a `closedir`, and a join claims its thread against a second
  join, a detach and a reap.
- **What a dead process held is scrubbed.** The module's block, each thread's
  U stack and BIND's stack are zeroed when taken and when let go, and a
  mapping when made and when let go (`u_scrub_free`), so no process reads
  what the heap's last holder left, the console's or another process's.
- **The module's code runs on the process's threads in U-mode**, BIND alone
  on the loading task (its fault refuses the module); the constructors run on
  the first thread before `main`. A service's wait (`moy_evq_wait`, inside
  `poll`) is kernel code: a row, so its thread parks in M-mode on its kernel
  stack.
- **A fault ends the process where it stands**: the record (`moy_os_faults`,
  `moy_elf.faults()`) names the process, the cause and the module's own
  address, the log and a command's stderr say it, and the code is 128 + the
  signal a POSIX shell names (SIGSEGV for memory, SIGILL, SIGBUS, SIGTRAP,
  SIGSYS for no such row). Its other threads park at their next way into
  U-mode (a tick at most), and `proc_end` frees once every thread is parked or
  deleted. A thread is deleted where it stands only in the module's code:
  `proc_end` suspends it, looks again, and lets one that went into a row
  meanwhile leave at the row's end, so a kill never strands a lock. Memory an
  extent lets go while another thread may be in a row, or on another core, is
  freed at the process's end. Which task is which thread is a static table
  (`self_thr`), so no row reads another process's record as it is freed.
- **A U call's way back is sealed** (`moy_umode.c`, THE SEAL): its saved
  kernel context carries a canary over its address, its space, the caller's
  ra and sp and the task, checked once at the call's end. A context that is
  not the task's ends the board with that name, never a jump through it.
- **No ESP-IDF file is patched.** The vectors are ours per core once a module
  loads (`moy_u_ready`): a trap from M-mode goes on to IDF's handler for its
  line, one from U-mode reaches IDF as an interrupt of M-mode code on the
  thread's kernel stack, so FreeRTOS never switches a U-mode context. The
  stubs' targets are `vectors_clic.S`'s; a build whose `_mtvt_table` names
  others refuses every module.
- **The PMP is the kernel's from reset.** The P4 boards build with
  `CONFIG_BOOTLOADER_REGION_PROTECTION_ENABLE=n` (their `sdkconfig.board`;
  `moy_umode.c` refuses to build otherwise) and `moy_u_layout` writes each
  core's layout at start. With the option on, the bootloader locks IDF's
  layout on core 0, a P4 lock holds until reset (no Smepmp), and those entries
  would open the CPU's peripherals to U-mode; ESP-IDF 6.2 takes the same step
  for the same reason. A board whose bootloader predates the change (an OTA
  never rewrites it) refuses every module until a cable flash.
- **A trap is closed with `mret` before kernel code runs in it**
  (`moy_u_close`): the P4's core locks up, with no panic, on an exception
  taken before the one being handled has had its `mret`. A row, a fault's
  ending and the way back to the caller all run after one; the lazy FPU
  enable (IDF's illegal-instruction trap) is the exception that finds it.

## Code a module makes

A JIT (the Retro cart's GBA and PlayStation recompilers, #467) writes code and
runs it. The P4s and the S3 consoles let one (owner, 2026-12-29, for the S3s:
who wants a cart kept in bounds has wasm, and native C is for speed). Who may
start a native cart is the same on both: a signed one, or the person's yes.

- **A board TAKES it** (`native/moy_exec`, board.toml): the three P4 boards,
  the T-Deck, the Guition S3 and the CoreS3. The XIAO runs no native module
  and the C3 has no PSRAM to make code in. Its switch, `MOY_OS_EXEC`, turns
  on the rows and a P4's turn on a store; without it both rows answer
  ENOTSUP, as they do on the host.
- **Two rows.** `moy_code_publish(code, n)` makes a range of a mapping ready to
  run, and `moy_code_entry(code)` answers where it runs: at `code` on a P4, and
  on an S3 at the instruction bus's alias of the same PSRAM, since that chip
  reads and runs its memory at two addresses. A module calls what the second
  answers and works on both; one that calls `code` itself is a P4's.

**On an S3** a module is unconfined, so nothing keeps published code from being
written: a store changes the D-cache's copy alone, and what runs is the old
code, or part of each, until the range is published again. A publish writes the
range back and drops it from the I-cache, which the two cores share, through
`esp_cache_msync` and so under ESP-IDF's sync lock, then fences the calling
core's fetch: the thread that runs the code publishes it. A mapping that held
code leaves the I-cache before its memory is freed, by `munmap` or at the
process's end, a stop and a kill among them (`moy_os_map_free`). Code lies in
PSRAM alone, and none of this takes internal SRAM.

**On a P4** `moy_umode.h`'s THE CODE is the authority; what it rests on:

- **Code is a mapping the process published.** `mmap` hands out RW memory as
  ever; `moy_code_publish(code, n)` takes a range inside one mapping,
  writes it back from the D-cache, drops it from both cores' I-caches under
  ESP-IDF's sync lock, fences this core's fetch, and turns the WHOLE mapping
  RX (a mapping is one PMP extent; a JIT keeps its code cache in one
  mapping, or its windows take turns). The module's block, its stacks and
  anything not mapped are never code.
- **Never W and X at once, on either core.** A store into published code
  faults and turns the mapping RW, and it runs nothing until the next
  publish; a fetch from it then ends the process (SIGSEGV). So a JIT that
  patches its own code in place (gpSP's block links, self-modifying games)
  needs no call of its own to write: its store is the turn, and its publish
  the turn back. A publish of a mapping that is RX already syncs its range
  and is no turn (no window is reloaded), so a JIT that publishes every
  range it wrote before it runs them pays one turn for the lot, and it is
  found in the process's extents without the table's lock. Each turn reaches
  the other core before the call or the store goes on: when that core is in
  U-mode in the process (its mark, `moy_u_in`) with the mapping in one of its
  slots, an IPC interrupts it, and its way back in reloads its windows; when
  it is not, nothing is waited for, since its way in sees the turn, and a
  slot it takes later is judged after it. A game's drawing thread never has
  the code, so its JIT waits for nobody. The turning core sets the one window
  itself. A row's argument
  check sees the mapping as it stands, so a row never writes published code.
- **A trapped access is judged by the mapping as it is now**, whole, in one
  hold of the lock (`moy_u_access`): the other core may have turned it since
  the trap. Allowed now, it retries; the retry needs a turn this core had
  not seen, so an access no turn helps ends as a fault, never in a loop. The
  IPC waits with the lock let go and the trap closed.
  `tests/test_moy_umode_code.py` walks every interleaving of two cores.
- **What a turn costs** is a trap and, with a thread of the process on the
  other core, an IPC; `moy_u_proc_t`'s `turns` counts each way and the
  turns that waited on the other core (`moy_elf.info(pid)`'s three before the threads' cores).
  A command's threads all run on one core, a game's lanes on either: the
  glass check that both cores turn one mapping at once is a game's
  (`tests/fixtures/elf/elf_code_race.moy`).

## Signing

A signed module carries the AOT modules' trailer under its own scheme,
`moybyte-elf-sig 1`, so a signature for one chip's module never verifies
another kind. It is admitted by the call the AOT tier makes,
`moy_ota_admit_module` (`native/moy_net/moy_ota.h`): a signature that is
present must verify, and an unsigned module runs only with the loader's
UNSIGNED flag, which `runtime/run/elf_run.py` sets from the cart's consent to
`full_access` (`app_perms.run_admits_unsigned`).
`tools/elf_cart.py` signs as `tools/wasm_module.py` does.

**A signed module runs by default (owner, 2026-12-23).** A compiled cart whose
native modules for the chip all carry a trailer made with a key of the image
runs them on the S3s too, with no consent and so without the UNSIGNED flag
(`app_perms.native_on`; `docs/os_2026-11/tiers.md` §1 has the decision). The
console reads a file's last MOY_OTA_TAIL bytes for it
(`moy_ota_signed_tail`); the load's admission is what verifies the module, and
one it refuses does not run. On an S3 this module is unconfined: its fault
resets the board, and a file it parses reaches code at the kernel's trust.

## A crash's core dump

A module is relocated into PSRAM, or runs in place where it lies, so a pc
inside it means nothing to gdb without the module's file and its load
address. `moy_elf_maps.h`'s table
holds both for every module loaded now: the sha256 of the bytes the board
loaded (the signature trailer off) and the mapping of its code, the one
segment on a P4 (a module in place: its file from its first byte, where it
lies), the text at the instruction bus's alias on an S3. The table
sits in internal RAM the ESP-IDF core dump always carries
(`COREDUMP_DRAM_ATTR`), and each load also says it in the OS log.
`tools/elf_cart.py` keeps each module's unstripped twin (built with `-g`)
under `.build/sdk/symbols/<sha256>.elf`, and `tools/coredump.py` (`moy app
coredump BOARD`) finds the table in a board's dump, loads each twin's symbols
at its recorded address and hands the dump to the IDF's esp-coredump and gdb.
On a P4 a module's own fault is caught in U-mode and kills its process
(`moy_elf.faults()`) rather than panicking the board, so a dump there is a
kernel panic's, with any loaded module's frames named.

## The cart

A native cart's manifest names its chips, `"moybyte": {"native": ["esp32s3",
"esp32p4"], "permissions": ["full_access", ...]}`, and carries `main.<chip>.elf`
for each; a cart that does not ask for `full_access` is refused
(`runtime/shell/app_perms.py`). The shell runs a `command` as a command through the
door WASI commands use (`runtime/shell/sh_door.py`, `run_compiled`), the
scheduler a `service`, and the Player any other type as a game
(`runtime/run/elf_run.py`, `ElfGame`): its screen the run's canvas size,
what it presents drawn with the canvas class's `blit_indices`, the buttons
in its frame messages, and the app rows it calls answered under the
permissions its manifest asks and the user granted
(`docs/app_api_v1.md` §10, "A compiled game"). Its main returning 0 quits;
any other end is a stop whose card names the signal and, on a P4, the fault
record (`elf_run.stop_text`), with Restart and Home and no See why, as a
compiled cart's. Its data, its audio verbs, its stream, its pmem and its files
(`moy_os.h`, A GAME'S CHANNELS) are open to it where its module calls their
rows, which its `.moy.rows` lists (`elf_run.channels`), with a wasm module
beside it or not, and one that calls none of them takes no memory for them;
its screen takes frames of colours where it calls `moy_present_lut` or
`moy_present_size`. The Player checks its footprint (the module, the screen twice, its
stack) against free PSRAM first and gives the fit notice.

A compiled cart's C builds to a module a chip too (`sdk/README.md`, "A
compiled cart"): its manifest keeps `"runtime": "wasm"` and its `main.wasm`
and names its chips in `native`, and its module links the SDK's adapter
(`sdk/src/moycart.c`), a game whose data the console hands over at its start
(`moy_os_game`'s `data`, read by the `moy_game_data` row: the sprites, map,
flags, config, pmem, scenes and paint images, `elf_run.game_data`) and whose
frames carry the pointer and the key typed. What its wasm twin's binding hands
the console it hands over the rows `moy_game_sound` to `moy_game_list`, 128 to
134 (`moy_os.h`, A GAME'S CHANNELS): the audio verbs and the stream, the pmem
image, the cart's files (a hop to the VM's task, over
`native/moycore/moycore_files.h`, a write's work on the medium done by the
calling thread between two hops), and a frame on its MIXED screen
(`moy_screen_slot.h`): indices, a palette frame or little-endian RGB565, which
the console shows from the screen as a compiled cart's frame goes from the
cart's memory (`moycore_glue.SlotFrame`), and, played full screen, in the
kernel's front (`moy_play.h`, THE NATIVE GAME IN FRONT); its par items take a second
thread, on whichever core is free (`moy_os_caps_t`'s lane). Which module runs is
`runtime/shell/app_perms.py`'s `tier_of`; a module runs with `full_access`
consented, asked for only where it runs.
