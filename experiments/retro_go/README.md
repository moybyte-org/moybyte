# Retro-Go on Moybyte (spike)

Retro-Go's emulators (https://github.com/ducalex/retro-go, GPL-2.0) as ONE
compiled cart, `retro_go.moy`: its main a library of the ROMs in the
console's `Roms` folder, and a module for each system (Game Boy and Game Boy
Color by gnuboy, NES by nofrendo, Master System and Game Gear by SMS Plus
on MAME's Z80, PC Engine by PCE-GO), native per chip, built with the SDK, and
wasm for the browser and the wasm tier. Its Game Boy Advance module is
midworld's gpSP (https://github.com/midworld/gpsp), a libretro core, under
`port/gba.c`: the RV32 JIT on the P4s, whose code is the console's
published code mappings (`native/moy_elf/README.md`, Code a module makes),
and the core's interpreter on the host and in wasm. Its PlayStation module
is PCSX ReARMed as midworld/pcsx-esp32 carries it
(https://github.com/midworld/pcsx-esp32), under `port/ps1.c`, booting a
disc with the core's HLE BIOS (no BIOS file), on its RV32
recompiler on a P4 and its interpreter on the host and in wasm, its GPU
drawn on a thread of the module's own where a module has threads. Its Mega
Drive module is Clownacy's clownmdemu
(https://github.com/Clownacy/clownmdemu-core), a core with no frontend of
its own, under `port/gen.c`, its 68000 Karl Stenerud's Musashi
(https://github.com/kstenerud/Musashi) and its Z80 the Master System's. Its
Super Nintendo module is Supafaust (https://github.com/libretro/supafaust),
under `port/faust/`, native on the P4s and the host, and in wasm. Retro-Go compiles UNMODIFIED as its
own desktop target (`RG_TARGET_SDL2`) on both: the port stands in for SDL2,
so a core is a row in `build.py`'s `CORES` and one in the manifest's
`modules`.

**What it plays.** The manifest's `modules` is the authority, and
`port/library.c`'s SYSTEMS what the library lists.

| system | files | emulator | the module's licence | plays on |
|---|---|---|---|---|
| Game Boy, Game Boy Color | `.gb` `.gbc` | gnuboy (Retro-Go) | GPL-2.0 | every board with a screen, the browser |
| NES | `.nes` | nofrendo (Retro-Go) | GPL-2.0 | the same |
| Master System, Game Gear | `.sms` `.gg` | SMS Plus (Retro-Go), MAME's Z80 | GPL-2.0 | the same |
| PC Engine | `.pce` | PCE-GO (Retro-Go) | GPL-2.0 | the same |
| Super Nintendo | `.sfc` `.smc` | Supafaust | GPL-2.0 | every board with a screen, the browser |
| Mega Drive | `.md` `.gen` `.smd` `.bin` | clownmdemu, Musashi, MAME's Z80 | AGPL-3.0 | every board with a screen (an S3 draws as many frames as its console takes), the browser |
| Game Boy Advance | `.gba` | gpSP | GPL-3.0 | every board with a screen (an S3 slows in heavy scenes), the browser |
| PlayStation | `.cue` `.iso` `.pbp` | PCSX ReARMed | GPL-3.0 | the P4s, the browser |

A Super Nintendo game whose cartridge has a Super FX or an SA-1 chip is
refused in the library, on every console in the same words
(`port/snes_chip.h`).

**How a ROM plays.** The manifest asks for `files:roms`, which reads the
console's `Roms/` folder as the cart's own `Roms/` files
(`native/moy_store/moy_files.h`, A FOLDER GRANT), and lists the ROMs' types
in `handles` and under each module in `modules`
(`runtime/system/cart_modules.py`). The library is a module of its own the
same way (the manifest's `native`), so the list is native where its systems
are: on a P4, and on an S3 where Moybyte signed every module of the cart for
it or the user turned its native code on (`runtime/shell/app_perms.py`'s
`native_on`). It opens a pick with
`moybyte.open_with`; the console routes it back to this cart, which re-runs
with that system's module as its main, on the chips the module names, the
ROM readable as `open.<ext>`. Opening a ROM from Files goes the same way.
A Mega Drive ROM is a `.gen` or `.smd` file anywhere, and in the Roms folder
a `.md` or `.bin` one too (`runtime/system/intents.py`'s `ROM_NAMES`: those
are a note's name and any raw file's); the library lists a `.md` or `.bin`
that has a cartridge's header. PlayStation
games run natively on the P4s alone, and an S3 says it needs a faster console:
the manifest names no `esp32s3` module for them. A Super Nintendo cartridge is
held whole, but on an S3 one of more than 2 MB: as much of it as there is room
for, a megabyte at least, and the rest read from its file as the game comes to
it (`port/faust/pages.h`). A Mega Drive one is held in the same way on an S3
that has no room for all of it, 1408 KB at least by its manifest (`port/gen_pages.h`).

A game the library opened ends at the library (the pause card's Quit, the
stop card's Home, the lobby's Quit, on a desk board in the game's window;
`Spine.end_run`), the library run again, its list on the ROM last picked
(`port/library.c`'s PICK_CELL); a ROM Files opened ends at Files, and
one opened while the library or another game is minimised ends that run
first (its save written as its module ends). A game
has a row of its own on the pause card, Choose another game
(`moybyte.menuitem`; `port/moy_rg_match.c`'s `moy_rg_update`, which every
module's update calls), which ends the run the same way; a match's card has
no such row. `leave_check.py` plays it on the host console.

**Saves.** A game's battery memory (a cartridge's RAM, EEPROM or flash, the
PlayStation's memory card 1) is one written file of the cart's, through the
cart's own `write`, `read` and `list` over the `saves/` its manifest names
writable (`docs/moy_cart_api.md`, Files): the console keeps it in Retro's
private folder, `apps/<Retro's folder>/` beside the carts on the console's
storage, writes it whole or not at all, carries it in a backup and to the
page a board serves, and removes it when Retro is removed. Deleting a ROM
leaves its save, which the ROM put back finds. `port/moy_rg_save.c` is the
one body every core uses, and its header the rules: the file is
`saves/<name>.<id>.sav`, <id> the ROM's content (its size and sixteen blocks
of it) and <name> its file's name as the console hands the run
(`cfg("opened")`, `runtime/system/cart_modules.py`), found by <id> alone, so
it follows a ROM that moved or was renamed and two ROMs of one name keep one
each; its bytes are the memory as other emulators keep it (a Game Boy's
clock after its RAM as VBA does, a GBA's cut to its backup chip's size).
The memory is looked at every half second of play and written a second
after a change came to rest (in wasm within a quarter of a second), every
five where it never rests; a write the
storage refuses is said over the game ("Save not kept: storage is full")
and tried again. A native module writes from a thread of its own, a copy
the look took, and the console puts a native game's write on a card on the
thread that made it, below every frame's priority
(`native/moy_elf/moy_os.c`, THE WRITE OFF THE FRAME), so
neither the emulator nor the console's frame waits for the bytes (a write to
a board's internal flash is made in the frame); that thread looks while a
paused game's emulator stands, and what is unwritten is written as the console closes the game. Where that
last write fails there is no picture left to say it on, so it leaves an empty
file, `saves/unkept`, and the library says "Last save not kept" the next time
it opens. That needs no permission (a console runs a native game without
Python only where its cart asks for none that it does not know:
`tests/test_retro_front.py`). Storage that takes no file at all, a card pulled
out, is the console's to say, in a notification as the game closes
(`moy_os_unsaved`). A save the storage
fails to read whole is said ("Save not read") and nothing of that run goes
over it. A wasm module hears of no end but its own quit, Choose another
game, which writes first (a compiled cart exports `_init`,
`_update` and `_draw` alone), so a change made in the last quarter of a
second before it is closed any other way or paused for good is lost there.
The Game Boy's clock is its save's: a load moves it on by the time the console's clock has
run since the write, where the console's was set at both ends, and a wasm
module's, whose clock is its run's own, goes on from where it stood. PC
Engine keeps none: its core emulates a HuCard, which has no such memory. A
Mega Drive cartridge's RAM is a save where its header says a battery keeps
it; its core has no EEPROM, so a game that saves to one keeps nothing. A
disc keeps a card of its own, so a game of several discs starts each on an
empty one. `save_check.py` plays all of it through the host console, a ROM
of `save_roms.py` for each system, and `tests/test_retro_save.py` holds
`moy_rg_save.c` alone to it.

**Memory.** An emulator takes a good part of the console's memory once it
runs, far past its file, so every module states it in the manifest (`heap`,
`runtime/system/cart_modules.py`), one figure for both chips, the larger of
what each takes, but two S3 builds' own (`heaps`): the GBA's, with no JIT and
1 MB of a cartridge held, and the Super Nintendo's, which pages a large one.
The console holds a start to it before anything loads, drops
its picture caches to make the room, no more of them than the figure asks, so
the figure holds what the start takes beside the module too: its threads, the
copy of a save. Where there is no room it says so with what the game needs and
what is free. A change to what a core allocates changes
that figure: `build.py --room NAME` makes a module that writes its start's
blocks in the console's log, and `tools/board.py BOARD psram` counts what the
run holds. Behind the figure stands `port/moy_rg_room.c`, on every chip: a
block the console refuses while a core starts ends the start on a screen that
names both amounts, so no core runs on with an address of 0 (`room_check.py`).
A console keeps what a running game unmaps until the game ends
(`native/moy_elf/moy_os.c`), so a core that lets a large block go has not made
room for another. What a core needs whatever the game does it takes before the
opened file fills the rest: gpSP's JIT its code and its tables of a game's ROM
code (`gpsp.patch`), whose growth in play a full console refused.
`tools/retro_speed.py` fails a play whose module holds more than the manifest
states, or that left its game to the interpreter.

**A file that goes.** A core that reads its cartridge as it plays (the Super
Nintendo's on an S3, the GBA's past what it holds) does so through
`moy_rg_fetch` and runs its frames in `moy_rg_play` (`port/moy_rg.h`). Where a
card is pulled out or fails, and a second try too, the game stops there and
the screen says why; its save is written as at any end, and it closes as any
game does (`room_check.py big`).

**Bad files.** A Roms folder holds files cut short by a full card, padded,
renamed and never a ROM. On an S3 a module's stray read restarts the console
(a P4 ends that run alone), so each module checks a file's size and header
before it trusts them, and a core reaches no memory but its own whatever the
file's program does: a bank the file does not have reads as an empty chip's.
A file that is no ROM of its system ends the start with a line on the screen
(`moy_rg_refuse`, the other frontends' `g_why`), and one that only might be
none is played: a PC Engine ROM is known by where it starts, a Game Boy's by
its header's sum, its logo or its first jump, a NES ROM holds every bank its
header names, a Master System's is not one byte over and over, a GBA ROM
has one of its header's three marks, a Super Nintendo's starts in the
cartridge. `check_bad.py` makes such files and plays them under the address
sanitizer.

| file | what it is |
|---|---|
| `fetch.sh` | what the modules are built of (`--sources`: that alone), a tree made with another patch than today's refused: Retro-Go at its pin into `.src/` with `moybyte.patch` applied, its fonts taken out, SMS Plus's ColecoVision BIOS taken out (not its to license; the cart plays no ColecoVision) and its Z80 too (freeware "for non-commercial purposes"), MAME's `z80.cpp` as MAME 0.172 has it (the same author's, BSD-3-Clause) into `.mame/`, nofrendo's table of games made anew by `nes_database.py` (from Nestopia UE's, GPL-2.0-or-later; its own was Mesen's, GPL-3.0), nofrendo's notices under the GPL, as the Library GPL's section 3 lets a copy be, a line in each file changed that says so, gpSP at its pin into `.gpsp/` with `gpsp.patch` applied, its open BIOS's built copy and logo taken out (`gba_bios.py`), and the homebrew ROMs into `roms/` (cgb-acid2, MIT; µCity, GPLv3+; Thwaite, GPL-3.0; 2048, BSD-3-Clause; ZEXALL for the Master System, GPL-2.0-or-later; PCE Mouse Test, MIT; jsmolka's arm, thumb and memory GBA tests, MIT; uCity Advance, GPL-3.0-only; JaCzekanski's PS1 tests, MIT, each on a disc of its own made with genisoimage: animated-triangle, cop, gte-fuzz, the GTE's test-all and the GPU's benchmark), and pcsx-esp32 at its pin into `.pcsx/` with the two submodules its core builds with; clownmdemu at its pin into `.clownmdemu/` with its submodules, `clownmdemu.patch` applied and its Mega CD boot ROM taken out (a built program with no source beside it; the cart plays no Mega CD), Musashi at its pin into `.musashi/` with `musashi.patch` applied and its FPU, MMU and SoftFloat taken out, and Dragon's Castle (zlib), a homebrew Mega Drive game |
| `port/gen.c` | the Mega Drive module: clownmdemu's frontend over the cart (the cartridge as the 68000's words, a copier's `.smd` un-interleaved; the console the game's header asks for, Europe's at 50 frames a second; each line turned to RGB565 as the core draws it, into a picture of the game's own size, 256 or 320 by 224 or 240, handed to the console with `moy_cart_blit565_sized` or scaled to the canvas's width here; the two sound chips averaged down to the stream; a six-button pad for each of two players), the lines of a frame that is not shown never drawn (its call to draw one comes to the frontend, `port/gen_core.c`); an update runs its frames itself, or with `build.py gen --ahead` a thread of the emulator's own does on a chip, out of a match (`port/ahead.h`), a frame drawn once the console has the last picture and none waited for; a `--prof` build logs where a frame's time goes, part by part, and a `--proof` one what it played (memory, picture and sound as numbers), to hold a board's to this machine's |
| `port/gen_core.c` | clownmdemu's three files that call its video chip's drawing, its FM chip and its Z80, compiled with those calls the frontend's |
| `port/gen_z80.cpp`, `port/gen_z80.h` | the Mega Drive module's Z80: MAME's, between `port/mame/` and `port/gen_core.c`, in the place of clownmdemu's, which leaves out HALT and the port instructions and times some others wrong (`--plain z80`: the core's own) |
| `port/gen_lines.c`, `port/gen_lines.h` | the Mega Drive's video chip: the core's `vdp.c`, and a line drawn from a record of its registers and the drawer's video memory, four pixels at a time, to the core's own pixels (`--plain vdp`: the core's way); what it does not draw, the 128 KB mode and the debug register, the core does |
| `port/gen_fm.c` | the Mega Drive's FM chip: the core's `fm-operator.c`, and its samples made a run at a time, one operator after another, what is too quiet to hear not worked out, to the core's own samples (`--plain fm`: the core's way) |
| `port/gen_psg.c`, `port/gen_psg.h` | the Mega Drive's PSG: the core's `psg.c`, and its samples made a level at a time, each as long as the chip's output stands, to the core's own samples (`--plain psg`: the core's way) |
| `port/gen_beside.c`, `port/gen_beside.h` | the Mega Drive module's second thread: a drawn frame's lines, from a video memory of its own that the emulator's writes come to in a list, and the FM chip's sound from a second chip that takes the first's writes with the samples between them, while the emulator's own keeps the timers and the busy flag a game reads (`--plain fm`, `--plain beside`) |
| `port/gen_bus.h` | the cartridge and the work RAM as the 68000 and the Z80 read them with no call into the core's bus, and when a half megabyte of the cartridge may be (`build.py --plain 68k`: the 68000 on the bus alone) |
| `clownmdemu.patch` | what `fetch.sh` applies to clownmdemu, each part under a define of its own, which `build.py` sets: its Mega CD's memory not kept, and the frontend called with each byte written to video memory and to the chip's copy of the sprite table |
| `port/gen_pages.c`, `port/gen_pages.h` | a cartridge the console has no room for, in pages of 8 KB read from its file as the CPUs come to them, the next ones ahead of them on a thread of its own |
| `port/gen_m68k.c`, `port/gen_m68kconf.h` | the Mega Drive module's 68000: Musashi behind the interface clownmdemu asks its own CPU for (`clown68000.h`), which is not compiled: it leaves a faulting instruction by `longjmp`, and a module has no `setjmp` |
| `mame.patch` | what `fetch.sh` applies to MAME's Z80: the flags of an addition and a subtraction worked out and not read from two tables of 128 KB, under a define `port/gen_z80.cpp` sets (`port/moy_z80.cpp` keeps the tables) |
| `musashi.patch` | what `fetch.sh` applies to Musashi: its FPU, its MMU and the SoftFloat they are made of out (a 68000 has neither, and SoftFloat's terms are its own), its bus error's `setjmp` with the registers it saved every instruction, and the table of an instruction's cycles kept for as many CPUs as a build asks for; and, each under a define `port/gen_m68kconf.h` sets, an instruction's words read in place, its handler and its cycles in one table, and the turns of a loop that only waits run at once, to the same machine (`build.py --plain 68k`: none of them; `check_gen.py`'s `waits`); and an interrupt taken with no instruction run (`m68k_take_irq`), so the core's acknowledgement is always of the level taken (`check_gen.py`'s `interrupts`) |
| `port/ps1.c` | the PlayStation module: PCSX ReARMed's libretro frontend over the cart (the HLE BIOS, each other option's default, the frame at its own size where the console scales it (`wide_frames`), else stretched to the canvas, the sound to the stream, a digital pad), its memory the heap's; a disc read a sector at a time through the port's file layer; and, but in wasm, the core's GPU drawn on a thread beside the emulator (its THE RENDERER): the core's own queue of GPU commands (gpulib's `gpu_async.c`), its locks and waits made of the SDK's mutexes, a frame's picture converted by the console's `moy_rows_convert` where it has its own size and stretched by that thread where not, in its place in the queue, and an update showing the newest whole one; the console's frames on another (`port/ahead.h`), so the emulator, on the first, waits for neither, and a picture skipped only where the renderer has two to draw, never two in a row; its sound mixed by the emulator and made longer while it runs behind (`port/longer.h`); memory card 1 the disc's save (Saves) |
| `port/ps1_regs.S` | on a P4, the PS1's registers with the memory its recompiler takes on both sides of them |
| `port/ps1_zb.inc` | on a P4, the Zba and Zbb instructions of the core's polygon rows in assembly, as macros of base ones |
| `pcsx.patch` | what `fetch.sh` applies to pcsx-esp32: the recompiler's Zba and Zbb instructions in base ones (a P4 before v3 has neither), its vector instructions in that chip's encodings, used where the console keeps the unit for a module (`cfg("vectors")`): the GTE's, and the sound's mixing, which its first mix checks against the C, its publications held until the next entry of generated code, a load still pending at a block's entry landed before the block where its first instruction leaves the register (a jump with a load in its delay slot enters its target's code, one through a register without leaving generated code), a switch for generated code with no compressed instruction (qemu's CPU has no Zcb), the GPU's queue for a thread held to what the emulator's own drawing does in a skipped frame (a copy within video memory is still copied, and the same frames are shown), a sprite's and a quad's cycles the same whether it is drawn, queued or skipped, the polygon rows' assembly where a macro cannot stand in for a Zba, Zbb or Zbs instruction, the picture's buffer at RGB565's size, and a disc's sheet, index or GPU command longer than the core's room refused or cut |
| `rec_check.py`, `rec_known.txt` | pcsx-esp32's own host suite for its recompiler (`.pcsx/tools/tests/test_rv32rec.py`) run over the patched tree and held to the list of the tests the patch fails on purpose, each under its reason: a failure not listed, or a listed test that passes, fails the check |
| `check_ps1.py`, `port/ps1_check.c` | the PlayStation frontend and core built with no console and a disc played over the same presses: the GPU's thread, and pcsx-esp32's polygon spans it draws with, against the emulator's own drawing with the core's, every picture and the sound, on this machine; with `--rec`, the module as a P4 has it, a RISC-V program under qemu's user mode, its recompiler against the interpreter; with `--flips`, the list of a run's presses and pictures a console's check build plays |
| `port/ps1_vram.h` | a picture's halfwords in the core's video memory, whatever its rows' distance, for the check builds' hashes |
| `port/ps1_script.c` | a check or measuring build's half of the PlayStation module (`build.py ps1 --script`, `--budget`, `--flips`, `--inline`): the pad played from the cart's `flips.ref` by the emulated frame, a line of the log every 600 frames saying how long they took (in a `--budget` build, where in the core the time went), and in a `--flips` build each picture held to the list's |
| `gpsp.patch` | gpSP's RV32 assembly made PC-relative: a module is a shared object, which takes no absolute address in its text; and its renderer drawing a line from the line's record (its `video_line.h`: the video registers and affine latches of that line's hblank), compiled twice so two lines are drawn at once, with every write to video memory a line taken may read, the JIT's inline stores among them, waiting for that line; and the JIT's tables of a game's ROM code taken whole at the start, the one a block cannot do without flushed with the code when it is full; and the console maker's logo, which it held a ROM to, taken out; and an address past the bus's 28 bits unmapped to the interpreter; and, where there is no JIT, the processor `port/gba_cpu.cc` and a cartridge paged by 4 KB, in blocks of 64 KB on an ESP32-S3; and its reads of the file the port's to make |
| `port/moy_wait.h` | the frames an update runs: its time's worth, a match's tick the same on a native module and a wasm one, and a native module's wait for one not yet due |
| `port/gba_cpu.cc` | the GBA's processor where there is no JIT: gpSP's interpreter with a small function for each form of an instruction, its flags packed only where they are read, its code read by a pointer that holds over a page, and the turns of a loop that only waits for an interrupt taken off the cycles at once, and the turns of the BIOS's division, copy and fill and of the mixer most cartridges share run many at a time |
| `port/gba.c` | the GBA module: gpSP's libretro frontend over the cart (the environment, the picture handed to the console at its own 240x160 for the canvas's rows 13 to 226 with `moy_cart_blit565_sized`, or scaled to the canvas's width here where the console takes none, and on an ESP32-S3 each line widened as it is drawn into a picture of the canvas's size that the console shows from where it lies (its THE PICTURE), the sound to the stream, the pad), a thread that draws a frame's lines beside the emulator (its THE LINES), an update that waits for a frame not yet due, and on a P4 the JIT's code caches carved from one code mapping it publishes with `moy_code_publish`; the cartridge's backup memory the game's save (Saves) |
| `port/faust/snes.c` | the Super Nintendo module: Supafaust, libretro's port of Mednafen's SNES core, over the cart (its header says how it is paced). In wasm each frame draws its own picture, on the cart's one thread; on an S3 the emulator has a thread beside the console's calls, and a frame has a picture once the console has the last one (`port/ahead.h`). `--bench` builds one that plays a script of buttons from the frame in its cart's `warm.txt` and logs what frames take, undrawn, drawn, and drawn beside the emulator, with each part's share (`port/faust/parts.h`); `--play` one that plays the script at the game's pace |
| `port/faust/lines.h`, `port/faust/objs.h` | the picture a line at a time: a line of each background's tiles and of the sprites, laid over one another four dots at a time, to the core's own dots; the tiles a background's eight lines share found once, and what colour math makes of two colours kept until the palette or the math changes; on an S3 a line is widened as it is drawn, so the picture is the console's whole frame, shown from where it lies; modes 5 and 6, the half dots and direct colour the core draws. Which sprites a line has is found once after a change to them |
| `port/faust/voices.h` | the sound chips run late: the DSP and the timers catch up when the sound CPU looks at them and at a frame's end, the DSP then a voice at a time over a run of whole samples, to the core's own samples; what the sound CPU or the main one wrote meanwhile is made again at the sample that first reads it, one voice's writes in that voice's run alone, and a voice's end and envelope are told without the DSP run |
| `port/faust/pages.h`, `port/faust/pages.cpp` | the cartridge in pages of 8 KB, as many held as fit, on an S3; the core's plain reads stay a pointer a block |
| `port/faust/drawer.h`, `port/faust/entry.h`, `port/faust/faust.h` | the thread that draws from the core's log of what the picture needs, woken every 64 lines and at a frame's end; the core's calls |
| `port/ahead.h` | the emulator and the console's frames on a thread each, where the two take more than a frame: an update says how many frames are due and shows the newest picture. On an S3 (the Super Nintendo's and the GBA's) the thread is the emulator's, and the Super Nintendo's update waits for the picture being made; on a P4 (the PlayStation's), whose first thread has a core before a game's others, it is the console's frames' |
| `port/longer.h` | the sound of a game behind its clock made longer by a repeat of its own last wave, so it is heard slower and not with gaps; a game that keeps up is given to the sample |
| `port/cores.h` | an emulator's thread on an S3's core 1 for its whole run, before it computes in float (its header says why) |
| `port/bell.h` | one thread's sleep and another's wake, on the SDK's mutexes |
| `port/faust/mednafen/`, `port/faust/rt.c` | what the core takes from Mednafen (its types, states, surfaces) and from a C++ runtime, as little of each as it needs |
| `port/snes_chip.h` | the chips in Super Nintendo cartridges, by a ROM's header: the DSP-1, DSP-2, S-DD1 and Cx4 play; a Super FX or SA-1 game, whose chip is a computer of its own, is refused by the library and by the module, which leaves it out, as is a chip the core does not have |
| `faust.patch` | what `fetch.sh` applies to Supafaust: the core without Mednafen's settings, cheats, run-ahead, MSU-1 and resampler; an address looked up by its bank and page in a few rows that like banks share, where the published table is 16 MB; the cartridge held once, as long as it is, mirrored by its banks' numbers; the one renderer that reads a log, with our lines; whether a frame is drawn decided before its first line's sprites are fetched; and a layer that a window cuts from the main screen still halved where the other screen shows it; and either CPU's waiting loops skipped to what can end them; each CPU's instructions small functions of their own, the code read by a pointer and the flags kept as the values they are of, with ROM and work RAM read and written in place, by the DMA too; and the DSP-1's sines and arctangents worked out the same on every machine |
| `check_snes.py`, `port/faust/check.c` | that core against the published one (which gets those sines) with no console, on the ROMs it is given: pictures and sound the same, and the whole machine and the pictures the same again with every second frame undrawn, with the drawing on its thread, and with the cartridge in pages of which two, five or 128 are held |
| `port/moy_z80.cpp` | the Master System module's Z80: MAME's `z80.cpp`, its tables kept (`mame.patch`), included between `port/mame/` (what it takes from MAME: `emu.h`, `z80.h`, `z80daisy.h`, `debugger.h`) and `port/cpu/z80.h` (what SMS Plus calls); its header says what SMS Plus counts on beside the instructions |
| `z80_check.py`, `port/z80_check.c` | the Z80 with no console: every ZEXALL test passes; `--against DIR` plays ROMs and random code on this core and another and says where they part |
| `retro_go.moy/manifest.json` | the cart, Retro: its library, its modules and the ROM types each opens, and `saves/`, the folder it writes |
| `retro_go.moy/SOURCE.txt` | whose each part of each module is, its licence, and where the complete source is |
| the cart's LICENSES.txt | the licences' texts, which a copy of the cart carries (`licences.py --texts`, run with the library's build; ignored by git) |
| `licences.py` | every file each module is made of, with its licence as the file or its project says it; judges each module alone: fails on a licence that does not go with its module's, on a file for non-commercial use in a module with a GPL one, on a newlib function in a board's module that `newlib.txt` does not speak for, and on a project or pin `SOURCE.txt` leaves out |
| `newlib.txt` | the notices of the C library functions a board's module takes from the ESP-IDF's toolchain, a part of LICENSES.txt |
| `wasi-libc.txt` | the same for a browser's module and the WASI SDK's C library |
| `nes_database.py` | nofrendo's `database.h` from Nestopia UE's database |
| `port/library.c` | the cart's main: the ROMs in `Roms/`, each opened with `moybyte.open_with`, its Multiplayer row (below), and its last row, Licences and source, which reads the cart's `SOURCE.txt` and `LICENSES.txt` on the screen (`port/reader.h`) |
| `gba_bios.py`, `port/gba_bios/` | the GBA module's BIOS, `bios.bin`, built from gpSP's own source of it less the logo, by the one Arm compiler the script names; `--check` holds the file to it |
| `console_font.py` | writes `port/console_font.c`, the console's text face as Retro-Go's GUI reads one: the only face in its modules |
| `moybyte.patch` | fixes to Retro-Go: in its SDL2 target, its task messages spin on a plain int (hung at any `-O` above 0), its peek and receive never answer success (the display task ended at its first frame), and `rg_display_sync` spins without yielding (a coroutine never lets the display task run); in the Game Boy core's bank cache, a bank past the first two, which every game starts in, is read in only while the heap keeps room beside it (256 KB of a wasm module's memory at the preload; 1 MB of a chip's heap always, which is the console's own, for its radio and the screens it draws over a game; asked for in eight pieces, since a heap in use has it but not in one block; on a P4, which keeps what a running game gives back, nothing is asked for: the bank is held to the room the console made for the game's file, `opened_kib`), an eviction draws from the whole ROM, never bank 0 or the bank being loaded, and a bank with no memory and none to take the place of ends the module; SMS Plus's 32-bit types 32 bits on a 64-bit host (its tables overran their buffers there); PC Engine's sound made each frame on the emulator's thread, where its own task made it as fast as a sink took it; each core draws the frame its batch shows and no other; a NES game's row that names no mirroring leaves its header's; the Game Boy, NES and Master System front ends open the game's save once the ROM is in (`port/save_core.c`), and the Game Boy's clock is no longer set from the console's date at each start; a Game Boy palette written while a line is drawn colours the rest of that line, not the whole of the next (`tests/test_retro_gb_line.py`), and while a game does that the core's counters advance after every instruction; and what a bad file made a core read or write outside its memory (Bad files), which some good games did too: a Master System game's picture of 224 or 240 lines, a Game Boy window left of the screen, a PC Engine's direct sound |
| `port/SDL2/SDL.h`, `port/moy_sdl.c` | SDL2 as Retro-Go calls it, over the cart: the window as the cart's 320x240 `blit565` frame, the keyboard as the console's buttons; an audio driver of its own into the cart's stream (22050 Hz mono); and the cart's hooks |
| `port/moy_rg.h` | the step: Retro-Go's threads, and an update's frames |
| `port/step_pthread.c` | the step on a chip: pthreads, a batch ahead, on the SDK's mutexes; Retro-Go's yield a sleep (a spinning thread starves the one it waits for); on an S3 the emulator's thread on the core the cart's first thread is not |
| `port/moy_rg_match.c` | what every module shares: the pause card's row (`moy_rg_update`), and for a match whether the run is one, `malloc` zeroed on a chip (`port/moy_rg_room.c`; the cores do not all clear a console's RAM, which a match needs the same on both), and the emulator's state told to the console every 32 updates (`moybyte_match_digest`) |
| `port/moy_rg_room.c` | the room a core starts in, on a chip: every block a module takes, zeroed; one the console cannot give ends the start and is said on the screen with what there was |
| `port/moy_rg_display.c` | Retro-Go's `rg_display.c` with its frame submit replaced: the emulator only names its finished picture, and `draw()` scales it to fit (nearest, aspect kept) and converts it to RGB565 in one pass, in place of its display task's pixel-at-a-time path through the SDL2 driver and a whole-canvas copy |
| `port/moy_rg_input.c` | Retro-Go's `rg_input.c` with its gamepad read the buttons the update took, in place of what its input task last polled |
| `port/moy_rg_system.c` | Retro-Go's `rg_system.c` with its timer the emulator's clock (the frames it has run), and on a chip its task messages renamed for `port/moy_task.c`'s |
| `port/moy_task.c` | on a chip, Retro-Go's task messages blocking on the SDK's mutexes, in place of its SDL2 target's, which poll with `SDL_Delay(1)`: a board's sleep is whole scheduler ticks, and the polls held each frame tens of milliseconds |
| `port/step_coro.c`, `port/sp.s` | the step in wasm: coroutines under Binaryen's Asyncify, each on a C stack of its own |
| `port/moy_files.c` | on a chip, the cart's own files as read-only POSIX files over `moy_read`, linked with `--wrap` (a compiled game has no file root) |
| `port/moy_rg_save.c` | a game's save, for every core: its name, its load, and when it is written (Saves) |
| `port/save_core.c` | where each Retro-Go core's battery memory is, and the Game Boy cartridge's clock in its save |
| `save_roms.py` | makes a ROM for each system that saves (Game Boy on an MBC1 and on an MBC3 with its clock, NES, Super Nintendo, Master System, GBA on SRAM and on 128 KB flash, Mega Drive, PlayStation on a disc of its own): a few instructions that count in the cartridge's save memory, at each start, at a press of A and while B is held |
| `save_check.py` | those ROMs through Retro on the host console, a process a run: killed, closed, the ROM moved, renamed and replaced by another of its name, a write torn by a power cut, storage that refuses, and the Game Boy's clock from one run to the next; `--wasm` the wasm modules |
| `browser_check.py` | a ROM dropped on the hosted console's page in headless Chrome, opened from the library and played, its sound counted at the console's stream and at the page's own, and the page opened again on its storage, where the game's save goes on; `--phone` a phone's page |
| `room_check.py` | each block a system's start asks for refused in turn, on the host console, over modules of `build.py --room`; and a Game Boy, a Super Nintendo and a GBA cartridge played on a heap that holds only part of it, an S3's way, the last two with their file gone halfway too |
| `port/moy_wasi.c` | in wasm, WASI preview1 defined inside the module over the cart's verbs, so it imports none (the cart's folder preopened read-only, the cart's clock) |
| `port/moy_time.c` | on a chip, `localtime`, `strftime`, `asctime` and `difftime`, which the SDK's C library lacks (UTC), and `time` as a match has it |
| `port/main_core.c` | a core's entry: Retro-Go's system up on `open.<ext>`, then the core's front end (`gbc_main`, `nes_main`) |
| `build.py` | the cart's modules into `retro_go.moy/`: the library's `main.wasm` (with `--chip host` or `wasm`) and `main.<chip>.elf`, and each core's `<core>.<chip>.elf` through `tools/elf_cart.py module --cart` (`--chip host`, `esp32s3` or `esp32p4`) or `<core>.wasm` (`--chip wasm`) by wasi-sdk's clang and `wasm-opt --asyncify` (the browser build's emsdk, or `WASM_OPT`) |
| `tools/retro_speed.py` | how fast each system plays on a board: the modules built and signed as a published cart's are, each system's homebrew and the games a file of one's own names, from flash (`--psram`: and from PSRAM), the frames run and drawn from the line each module logs, its period cut by `build.py --stats`; and Retro put on a board from the same build |
| `run_host.py` | plays the cart on the host console, the ROMs given in its `Roms` folder, headless, in real time, and saves frames; `--wasm` runs the wasm modules |
| `node_host.mjs` | runs the wasm module under node over a stand-in for its verbs, and times its frames; with a match's tick, two players, scripted buttons and a jumping clock, hashes each frame it shows |
| `match_number.py` | the number the manifest gives each module (`"match"`), over everything that decides its emulated game: a match's two consoles compare it, and one that differs is refused. The build writes it, `tests/test_retro_match_number.py` holds the manifest to it |
| `match_check.py` | two host consoles in a match over Retro's native module, the guest beamed the ROM: their emulators' state update by update, the frames they present, and no file written by either |
| `port/moy_rg_utils.c` | Retro-Go's `rg_utils.c` with its sleep a yield: it waits on the frames the emulator has run, which a frame never moves (PC Engine paces itself by it) |
| `port/moy_rg_state.c` | a Retro-Go core's memory and registers as one number, which a match's consoles compare (the other modules' is in their own file) |
| `leave_check.py` | the library, a game, its pause card's row and Quit back to the library on the ROM picked, on the host console, native or `--wasm`, over the two ROMs `--roms` names |
| `lockstep_check.py` | each homebrew ROM's frames under `node_host.mjs` as a match plays it, at 60 and 30 Hz, the same whatever the clock |
| `gen_z80_check.py`, `port/gen_z80_check.cpp` | the Mega Drive's two Z80s, MAME's and the core's own, every opcode from random registers and memory: what they do not agree on is a list with names, and which side the Z80's papers are on; and random loops with the turns of those that only wait gone over |
| `check_gen.py`, `port/gen_check.c` | the Mega Drive frontend and core built for this machine with no console, once with every fast way off and once with each, over the core's own Z80 and over MAME's: a homebrew game and cartridges it writes itself (video memory, bank switches, save RAM, the Z80's bus, a DMA that stops the 68000, the FM chip's timer and reset; and random pictures in every mode, changed mid-frame) play the same, memory, pictures and sound, the second thread held up or not, the cartridge whole or in pages, and built to run ahead, in a match or out of one, where the picture the console shows stands while the emulator runs |
| `check_lines.py`, `port/lines_check.c` | the GBA frontend and core built for this machine with no console, a homebrew game played twice over the same presses, the emulator drawing every line and the thread drawing them late, from the game's video memory and, a frame late, from the renderer's own: every picture and the sound the same |
| `check_gba_cpu.py`, `port/gba_cpu_check.cc` | random instructions one at a time on gpSP's own interpreter and on `port/gba_cpu.cc`, from the same random machine: the registers, cycles and memories the same after each; and the loops it runs many turns of at once, from random places in them for random cycles (the mixer's from a cartridge named with `--rom`) |
| `check_jit.py` | the GBA module's P4 build, its JIT among it, run by qemu's user mode, a homebrew game played with memory to spare, with none left once it is open, and with tables it fills: never left to the interpreter, every picture and the sound the same |
| `check_bad.py`, `port/bad_check.c` | every module built for this machine with no console under the address sanitizer and given files the check makes itself: cut, padded, zeros, noise, headers that say more than the file holds, NES mappers and Game Boy cartridges of every number, disc sheets and EBOOTs, and programs that write noise all over their console; each plays or is refused with a line on the screen. `tests/test_retro_bad_files.py` plays some of them where `.src/` is fetched |
| `port/check_none.c` | the cart's verbs a match's run never calls, a match keeping no save, which `check_lines.py`, `check_jit.py` and `check_gen.py` link so a frontend builds with no console: each ends the check, but the settings' own, which has none to give |

```
sh experiments/retro_go/fetch.sh
python3 experiments/retro_go/build.py
python3 experiments/retro_go/build.py gbc nes gba --chip wasm
python3 experiments/retro_go/build.py snes --chip wasm
python3 experiments/retro_go/build.py gba --chip esp32p4
python3 experiments/retro_go/build.py gen --chip esp32p4
python3 experiments/retro_go/run_host.py experiments/retro_go/roms/ps1-triangle.iso --press 30:a
python3 experiments/retro_go/check_lines.py
python3 experiments/retro_go/check_gba_cpu.py
python3 experiments/retro_go/check_jit.py
python3 experiments/retro_go/check_gen.py
python3 experiments/retro_go/check_bad.py
python3 experiments/retro_go/check_ps1.py
python3 experiments/retro_go/check_ps1.py --rec
python3 experiments/retro_go/rec_check.py
python3 experiments/retro_go/z80_check.py
python3 experiments/retro_go/licences.py
python3 experiments/retro_go/save_roms.py && python3 experiments/retro_go/save_check.py
python3 experiments/retro_go/run_host.py experiments/retro_go/roms/{thwaite.nes,ucity.gbc} \
    --frames 600 --every 150 --press 10:down --press 30:a --press 200:run
```

**The step.** The core runs Retro-Go's own loop on a thread. The cart is
paced free (`"fps": "free"`), so `update(dt)` comes once a drawn frame and
lets the emulator run the frames `dt` is worth at 60 a second (a few at
most, `port/moy_wait.h`), as the Doom cart runs the tics due (`experiments/wasm_aot/doom/`);
the core draws only the last of them (`moy_rg_draws`, the patch). A board that draws 30
emulates 60 and renders 30, and the game keeps its speed. A console that
comes round faster than 60 times a second finds updates with no frame due: a
native module's waits for the frame, a match's never, so
each picture is shown once. Every gamepad
read of the emulator thread (the top of each core's loop, and of Retro-Go's
menus) ends a frame (`step_boundary`), the batch's last waiting for the next
update, so the console paces the emulator and a paused cart pauses it;
Retro-Go's other waits end none. On a chip the batch runs ahead: an update
takes the batch that ended, and the last frame it finished to show, and
lets the next one run while `draw()` scales that frame. A core draws into
two surfaces in turn and once a batch, so the frame stands until the batch
after the next; its palette is copied where the batch ends. On an S3 the two
run on a core each (`port/cores.h`). The SDK has no condition variables, so each wait
is a mutex held empty, which the kernel's binary semaphore lets any thread
give (as `sdk/src/moycart.c`'s par lanes do).
In wasm `draw()` shows the update's last frame.

**Two consoles, one game.** A match (`docs/netplay_v1.md`) carries the
buttons alone, so what the emulator does is a function of the ROM and each
update's buttons, on every target (`port/moy_rg.h`). The step takes an
update's buttons only once the batch before has ended, the emulator parked
(player two's too, which the NES core reads as its second controller), and
the emulator reads them as it asks (`port/moy_rg_input.c`), not what
Retro-Go's input task last polled; the
frames an update runs are its `dt` counted in whole millionths of a frame,
so a match's tick (exactly 1/60 or 1/30 s) is one frame or two on every
console, the second where a 60 Hz match stepped down to 30; the emulator's
clock (`rg_system_timer`) is the frames it has run, and which frame of an
update is drawn is its last alone, whatever a frame took (nofrendo's
sprite-0 hit differs between a drawn frame and a skipped one); in wasm the emulator
boots to its first frame at `init`, as a chip's thread does beside the
console, and a delay on its thread yields once instead of waiting on the
cart's clock; a boot takes the same frames however its threads meet, only
the gamepad read ending one. The Mega Drive module's pads are the
buttons its update took, whenever in a frame the game reads them, and a
match's update never waits for a frame to come due: a 50 Hz game plays five
frames in six ticks on every console. A native module's match is the console's
(`docs/netplay_v1.md`: one tick a message, every player's buttons in it).
`lockstep_check.py` holds the wasm module to it under node, and
`match_check.py` the native one on two host consoles in a match (a build
with `--state` hands each update's emulator state over, `port/moy_rg_state.c`,
and the two must agree update by update). Two consoles with different builds of
a module may still not play one game, so each module has a number over its
sources, patches, port and switches (`match_number.py`), the same for a
chip's build and the wasm one, and the console refuses a match between two
(`docs/netplay_v1.md`). In a match each module also says its emulator's state
every 32 updates (`port/moy_rg_match.c`), and where the two differ both
consoles say Out of sync; a RAM over 128 KB goes a part at a time. A run that starts with two players (a match's launch, or a shared
screen) reads its ROM and no other file (no save, state, settings or BIOS
a console happens to hold), writes none, and its wall clock stands at
`MOY_RG_MATCH_TIME`; the Game Boy's clock starts at zero and counts frames. The match starts
on the host's ROM: the console's lobby names it, the guest finds its own
copy of the same bytes or is beamed them (`runtime/run/link_file.py`; a
disc's `.cue` is hashed and beamed with every track it names), and
START re-runs the cart's module on both from a fresh boot.

**Multiplayer.** The library's first row turns its list to a match's: Join a
game nearby opens the console's Multiplayer screen (`moybyte.lobby()`), and
a ROM picked there opens with the pmem cell `LOBBY_CELL` set, so its module
opens that screen over the game it booted and hosts a lobby for its ROM.

**In wasm** a cart has one thread (moy-spec's profile makes none). The Super
Nintendo, Mega Drive, Game Boy Advance and PlayStation modules run on it as
they are; in the Retro-Go cores' the step's threads are coroutines: a yield unwinds the thread's calls into its
own buffer and a resume rewinds them (Asyncify, in the module itself, through
its `asyncify.*` imports, which `wasm-opt` answers). Two rules hold it up:
the function that calls `start_unwind` is Asyncify's runtime and is left as it
is, so `yield` stays out of line (inlined into `SDL_PumpEvents`, its loop spun
for ever); and the scheduler is kept out of the transform
(`asyncify-removelist`), so an unwind stops where it was resumed. A busy wait
that never yields is a hang here, which is the patch's third fix, and a
delay yields until the console's clock passes it (Retro-Go's monitor task
waits a second between its lines).

**Where the console falls short**, each worked round here:
- a compiled game has no file root: its `fopen` answers EACCES
  (`port/moy_files.c` reads the cart's files instead, its grants among them,
  and a save is the cart's `write`, Saves);
- a compiled cart is not told that it is closing: a native module's `main`
  returns, which `atexit` hears, and a wasm one has no such moment;
- the SDK has no `pthread_cond_*` and no calendar calls (`port/moy_time.c`).
