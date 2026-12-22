# Retro-Go on Moybyte (spike)

Retro-Go's emulators (https://github.com/ducalex/retro-go, GPL-2.0) as ONE
compiled cart, `retro_go.moy`: its main a library of the ROMs in the
console's `Roms` folder, and a module for each system (Game Boy and Game Boy
Color by gnuboy, NES by nofrendo), native per chip, built with the SDK, and
wasm for the browser and the wasm tier. Its Game Boy Advance module is
midworld's gpSP (https://github.com/midworld/gpsp), a libretro core, under
`port/gba.c`: the RV32 JIT on the P4s, whose code is the console's
published code mappings (`native/moy_elf/README.md`, Code a module makes),
and the core's interpreter on the host and in wasm. Its PlayStation module
is PCSX ReARMed as midworld/pcsx-esp32 carries it
(https://github.com/midworld/pcsx-esp32), under `port/ps1.c`, booting a
disc with the core's HLE BIOS (no BIOS file), on its RV32
recompiler on a P4 and its interpreter on the host and in wasm. Retro-Go compiles UNMODIFIED as its
own desktop target (`RG_TARGET_SDL2`) on both: the port stands in for SDL2,
so a core is a row in `build.py`'s `CORES` and one in the manifest's
`modules`.

**How a ROM plays.** The manifest asks for `files:roms`, which reads the
console's `Roms/` folder as the cart's own `Roms/` files
(`native/moy_store/moy_files.h`, A FOLDER GRANT), and lists the ROMs' types
in `handles` and under each module in `modules`
(`runtime/system/cart_modules.py`). The library opens a pick with
`moybyte.open_with`; the console routes it back to this cart, which re-runs
with that system's module as its main, on the chips the module names, the
ROM readable as `open.<ext>`. Opening a ROM from Files goes the same way.

| file | what it is |
|---|---|
| `fetch.sh` | Retro-Go at its pin into `.src/` with `moybyte.patch` applied, gpSP at its pin into `.gpsp/` with `gpsp.patch` applied, and the homebrew ROMs into `roms/` (cgb-acid2, MIT; µCity, GPLv3+; Thwaite, GPL-3.0; jsmolka's arm, thumb and memory GBA tests, MIT; uCity Advance, GPL-3.0-only; JaCzekanski's PS1 animated-triangle, MIT, on a disc of its own made with genisoimage), and pcsx-esp32 at its pin into `.pcsx/` with the two submodules its core builds with |
| `port/ps1.c` | the PlayStation module: PCSX ReARMed's libretro frontend over the cart (the HLE BIOS, each other option's default, the frame stretched to the canvas, the sound to the stream, a digital pad), its memory the heap's; a disc read a sector at a time through the port's file layer |
| `port/ps1_regs.S` | on a P4, the PS1's registers with the memory its recompiler takes on both sides of them |
| `pcsx.patch` | what `fetch.sh` applies to pcsx-esp32: the recompiler's Zba and Zbb instructions in base ones and its GTE without the vector unit (a P4 before v3 has neither of the first, a module no second), its publications held until the next entry of generated code, and the picture's buffer at RGB565's size |
| `gpsp.patch` | gpSP's RV32 assembly made PC-relative: a module is a shared object, which takes no absolute address in its text; and its renderer drawing a line from the line's record (its `video_line.h`: the video registers and affine latches of that line's hblank), compiled twice so two lines are drawn at once, with every write to video memory a line taken may read, the JIT's inline stores among them, waiting for that line |
| `port/gba.c` | the GBA module: gpSP's libretro frontend over the cart (the environment, the picture handed to the console at its own 240x160 for the canvas's rows 13 to 226 with `moy_cart_blit565_sized`, or scaled to the canvas's width here where the console takes none, the sound to the stream, the pad), a thread that draws a frame's lines beside the emulator (its THE LINES), an update that waits for a frame not yet due, and on a P4 the JIT's code caches carved from one code mapping it publishes with `moy_code_publish` |
| `retro_go.moy/manifest.json` | the cart, Retro: its library, its modules and the ROM types each opens |
| `retro_go.moy/SOURCE.txt` | each module's licence (Retro-Go's GPL-2.0, the GBA module's GPL-3.0) and where its source is |
| `port/library.c` | the cart's main: the ROMs in `Roms/`, each opened with `moybyte.open_with` |
| `moybyte.patch` | fixes to Retro-Go: in its SDL2 target, its task messages spin on a plain int (hung at any `-O` above 0), its peek and receive never answer success (the display task ended at its first frame), and `rg_display_sync` spins without yielding (a coroutine never lets the display task run); in the Game Boy core's bank cache, the preload stops while the heap keeps 256 KB, and an eviction draws from the whole ROM, never bank 0 or the bank being loaded |
| `port/SDL2/SDL.h`, `port/moy_sdl.c` | SDL2 as Retro-Go calls it, over the cart: the window as the cart's 320x240 `blit565` frame, the keyboard as the console's buttons; an audio driver of its own into the cart's stream (22050 Hz mono); and the cart's hooks |
| `port/moy_rg.h` | the step: Retro-Go's threads, and an update's frames |
| `port/step_pthread.c` | the step on a chip: pthreads, a batch ahead, on the SDK's mutexes |
| `port/moy_rg_display.c` | Retro-Go's `rg_display.c` with its frame submit replaced: the frame scaled to fit (nearest, aspect kept) and converted to RGB565 in one pass on the emulator's thread, straight into the window surface, in place of its display task's pixel-at-a-time path through the SDL2 driver and a whole-canvas copy |
| `port/moy_task.c`, `port/moy_rg_system.c` | on a chip, Retro-Go's task messages blocking on the SDK's mutexes, in place of its SDL2 target's, which poll with `SDL_Delay(1)`: a board's sleep is whole scheduler ticks, and the polls held each frame tens of milliseconds |
| `port/step_coro.c`, `port/sp.s` | the step in wasm: coroutines under Binaryen's Asyncify, each on a C stack of its own |
| `port/moy_files.c` | on a chip, the cart's own files as read-only POSIX files over `moy_read`, linked with `--wrap` (a compiled game has no file root) |
| `port/moy_wasi.c` | in wasm, WASI preview1 defined inside the module over the cart's verbs, so it imports none (the cart's folder preopened read-only, the cart's clock) |
| `port/moy_time.c` | on a chip, `localtime`, `strftime`, `asctime` and `difftime`, which the SDK's C library lacks (UTC) |
| `port/main_core.c` | a core's entry: Retro-Go's system up on `open.<ext>`, then the core's front end (`gbc_main`, `nes_main`) |
| `build.py` | the cart's modules into `retro_go.moy/`: the library's `main.wasm`, and each core's `<core>.<chip>.elf` through `tools/elf_cart.py module --cart` (`--chip host`, `esp32s3` or `esp32p4`) or `<core>.wasm` (`--chip wasm`) by wasi-sdk's clang and `wasm-opt --asyncify` (the browser build's emsdk, or `WASM_OPT`) |
| `run_host.py` | plays the cart on the host console, the ROMs given in its `Roms` folder, headless, in real time, and saves frames; `--wasm` runs the wasm modules |
| `node_host.mjs` | runs the wasm module under node over a stand-in for its verbs, and times its frames |
| `check_lines.py`, `port/lines_check.c` | the GBA frontend and core built for this machine with no console, a homebrew game played twice over the same presses, the emulator drawing every line and the thread drawing them late: every picture and the sound the same |

```
sh experiments/retro_go/fetch.sh
python3 experiments/retro_go/build.py
python3 experiments/retro_go/build.py gbc nes gba --chip wasm
python3 experiments/retro_go/build.py gba --chip esp32p4
python3 experiments/retro_go/run_host.py experiments/retro_go/roms/ps1-triangle.iso --press 30:a
python3 experiments/retro_go/check_lines.py
python3 experiments/retro_go/run_host.py experiments/retro_go/roms/{thwaite.nes,ucity.gbc} \
    --frames 600 --every 150 --press 30:a --press 200:run
```

**The step.** The core runs Retro-Go's own loop on a thread. The cart is
paced free (`"fps": "free"`), so `update(dt)` comes once a drawn frame and
lets the emulator run the frames `dt` is worth at 60 a second (a few at
most), as the Doom cart runs the tics due (`experiments/wasm_aot/doom/`);
Retro-Go's frameskip renders only the last of them. A board that draws 30
emulates 60 and renders 30, and the game keeps its speed. Every
`SDL_PumpEvents` of the emulator thread (the gamepad read at the top of each
core's loop) ends a frame, the batch's last waiting for the next update, so
the console paces the emulator and a paused cart pauses it. On a chip the
batch runs ahead: an update takes the batch that ended and lets the next one
run while the console draws. The SDK has no condition variables, so each wait
is a mutex held empty, which the kernel's binary semaphore lets any thread
give (as `sdk/src/moycart.c`'s par lanes do).
`draw()` blits the last frame Retro-Go's display task finished.

**In wasm** a cart has one thread (moy-spec's profile makes none), so the
step's threads are coroutines: a yield unwinds the thread's calls into its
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
  (`port/moy_files.c` reads the cart's files instead, its grants among them;
  saves are not kept);
- the buttons have no Select (`moy_key('\t')` stands in);
- the SDK has no `pthread_cond_*` and no calendar calls (`port/moy_time.c`).
