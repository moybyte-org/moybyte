# Retro-Go on Moybyte (spike)

Retro-Go's emulators (https://github.com/ducalex/retro-go, GPL-2.0) as
compiled carts' native modules, built with the SDK. Retro-Go compiles
UNMODIFIED as its own desktop target (`RG_TARGET_SDL2`): the port stands in
for SDL2, so a core is one entry file and a row in `build.py`'s `CORES`.

| file | what it is |
|---|---|
| `fetch.sh` | Retro-Go at its pin into `.src/` with `moybyte.patch` applied, and the homebrew ROMs into `roms/` (cgb-acid2, MIT; µCity, GPLv3+) |
| `moybyte.patch` | two bugs of Retro-Go's SDL2 target, fixed: its task messages spin on a plain int (hung at any `-O` above 0) and its peek and receive never answer success (the display task ended at its first frame) |
| `port/SDL2/SDL.h`, `port/moy_sdl.c` | SDL2 as Retro-Go calls it, over the cart: pthreads, the window as the cart's 320x240 `blit565` frame, the keyboard as the console's buttons; an audio driver of its own into the cart's stream (22050 Hz mono); and the cart's hooks |
| `port/moy_files.c` | the cart's own files as read-only POSIX files over `moy_read`, linked with `--wrap` (a compiled game has no file root) |
| `port/moy_time.c` | `localtime`, `strftime`, `asctime` and `difftime`, which the SDK's C library lacks on a board (UTC) |
| `port/main_gbc.c` | the Game Boy (Color) core's entry: Retro-Go's system up, then its `gbc_main` |
| `build.py` | a core into `<core>.moy/main.<chip>.elf` through `tools/elf_cart.py module --cart`, for `host`, `esp32s3` or `esp32p4` (`--chip`) |
| `run_host.py` | plays a built cart on the host console with a ROM, headless, in real time, and saves frames |

```
sh experiments/retro_go/fetch.sh
python3 experiments/retro_go/build.py gbc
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

**Where the console falls short**, each worked round here:
- a compiled game has no file root: its `fopen` answers EACCES
  (`port/moy_files.c` reads the cart's folder instead; saves are not kept);
- a compiled cart must carry `main.wasm` (`build.py` writes an empty one);
- the buttons have no Select (`moy_key('\t')` stands in);
- the SDK has no `pthread_cond_*` and no calendar calls (`port/moy_time.c`).
