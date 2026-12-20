# Retro-Go on Moybyte (spike)

Retro-Go's emulators (https://github.com/ducalex/retro-go, GPL-2.0) as
compiled carts: a native module per chip, built with the SDK, and a wasm
module for the browser and the wasm tier. Retro-Go compiles UNMODIFIED as its
own desktop target (`RG_TARGET_SDL2`) on both: the port stands in for SDL2,
so a core is one entry file and a row in `build.py`'s `CORES`.

| file | what it is |
|---|---|
| `fetch.sh` | Retro-Go at its pin into `.src/` with `moybyte.patch` applied, and the homebrew ROMs into `roms/` (cgb-acid2, MIT; µCity, GPLv3+) |
| `moybyte.patch` | three fixes to Retro-Go's SDL2 target: its task messages spin on a plain int (hung at any `-O` above 0), its peek and receive never answer success (the display task ended at its first frame), and `rg_display_sync` spins without yielding (a coroutine never lets the display task run) |
| `port/SDL2/SDL.h`, `port/moy_sdl.c` | SDL2 as Retro-Go calls it, over the cart: the window as the cart's 320x240 `blit565` frame, the keyboard as the console's buttons; an audio driver of its own into the cart's stream (22050 Hz mono); and the cart's hooks |
| `port/moy_rg.h` | the step: Retro-Go's threads, and one emulated frame an update |
| `port/step_pthread.c` | the step on a chip: pthreads, the lockstep on the SDK's mutexes |
| `port/step_coro.c`, `port/sp.s` | the step in wasm: coroutines under Binaryen's Asyncify, each on a C stack of its own |
| `port/moy_files.c` | on a chip, the cart's own files as read-only POSIX files over `moy_read`, linked with `--wrap` (a compiled game has no file root) |
| `port/moy_wasi.c` | in wasm, WASI preview1 defined inside the module over the cart's verbs, so it imports none (the cart's folder preopened read-only, the cart's clock) |
| `port/moy_time.c` | on a chip, `localtime`, `strftime`, `asctime` and `difftime`, which the SDK's C library lacks (UTC) |
| `port/main_gbc.c` | the Game Boy (Color) core's entry: Retro-Go's system up, then its `gbc_main` |
| `build.py` | a core into `<core>.moy/`: `main.<chip>.elf` through `tools/elf_cart.py module --cart` (`--chip host`, `esp32s3` or `esp32p4`), or `main.wasm` (`--chip wasm`) by wasi-sdk's clang and `wasm-opt --asyncify` (the browser build's emsdk, or `WASM_OPT`) |
| `run_host.py` | plays a built cart on the host console with a ROM, headless, in real time, and saves frames; `--wasm` runs its wasm module |
| `node_host.mjs` | runs the wasm module under node over a stand-in for its verbs, and times its frames |

```
sh experiments/retro_go/fetch.sh
python3 experiments/retro_go/build.py gbc
python3 experiments/retro_go/build.py gbc --chip wasm
python3 experiments/retro_go/run_host.py gbc experiments/retro_go/roms/ucity.gbc \
    --frames 900 --every 150 --press 300:run --press 500:a
```

**The lockstep.** The core runs Retro-Go's own loop on a thread; the cart's
`update()` lets it run one frame, every `SDL_PumpEvents` of the emulator
thread (the gamepad read at the top of each core's loop) waiting for the next
update, so the console paces the emulator and a paused cart pauses it. The
SDK has no condition variables, so the wait is a mutex held empty, which the
kernel's binary semaphore lets any thread give (as `sdk/src/moycart.c`'s par
lanes do).
`draw()` blits the last frame Retro-Go's display task finished.

**In wasm** a cart has one thread (moy-spec's profile makes none), so the
step's threads are coroutines: a yield unwinds the thread's calls into its
own buffer and a resume rewinds them (Asyncify, in the module itself, through
its `asyncify.*` imports, which `wasm-opt` answers). Two rules hold it up:
the function that calls `start_unwind` is Asyncify's runtime and is left as it
is, so `yield` stays out of line (inlined into `SDL_PumpEvents`, its loop spun
for ever); and the scheduler is kept out of the transform
(`asyncify-removelist`), so an unwind stops where it was resumed. A busy wait
that never yields is a hang here, which is the patch's third fix.

**Where the console falls short**, each worked round here:
- a compiled game has no file root: its `fopen` answers EACCES
  (`port/moy_files.c` reads the cart's folder instead; saves are not kept);
- the buttons have no Select (`moy_key('\t')` stands in);
- the SDK has no `pthread_cond_*` and no calendar calls (`port/moy_time.c`).
