"""Build a Retro-Go core into a compiled cart's native module.

    python3 experiments/retro_go/build.py gbc [--chip host|esp32s3|esp32p4]

Retro-Go (.src/, fetch.sh) compiles unmodified as its SDL2 target, with
port/SDL2/SDL.h in front of SDL and port/moy_sdl.c the cart's hooks; the
core's entry is port/main_<core>.c. The module goes into <core>.moy/ as
main.<chip>.elf, which tools/elf_cart.py links with the SDK's adapter.
"""

import argparse
import glob
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(HERE, ".src")
RG = os.path.join(SRC, "components", "retro-go")
CORE = os.path.join(SRC, "retro-core")

# What each core compiles beside Retro-Go's system: its emulator's C and its
# front end, and its include folders.
CORES = {
    "gbc": (["components/gnuboy/*.c", "main/main_gbc.c"], ["components/gnuboy", "main"]),
}


def sources(core):
    files = []
    for pat in ("*.c", "drivers/audio/*.c", "fonts/*.c", "libs/cJSON/*.c",
                "libs/lodepng/*.c", "libs/miniz/*.c"):
        files += sorted(glob.glob(os.path.join(RG, pat)))
    # The port is the SDL2 sink (moy_sdl.c): Retro-Go's paces by the wall clock.
    files.remove(os.path.join(RG, "drivers", "audio", "sdl2.c"))
    for pat in CORES[core][0]:
        files += sorted(glob.glob(os.path.join(CORE, pat)))
    files += [os.path.join(HERE, "port", "moy_sdl.c"),
              os.path.join(HERE, "port", "moy_files.c"),
              os.path.join(HERE, "port", "moy_time.c"),
              os.path.join(HERE, "port", "main_%s.c" % core)]
    return files


def flags(core):
    inc = [os.path.join(HERE, "port"), RG] + [
        os.path.join(RG, "libs", lib) for lib in ("cJSON", "lodepng", "miniz")] + [
        os.path.join(CORE, d) for d in CORES[core][1]]
    return ["-DRG_TARGET_SDL2", "-DRETRO_GO", "-DCJSON_HIDE_SYMBOLS",
            '-DRG_BUILD_INFO="moybyte"', "-Dfreopen=moy_rg_freopen", "-DMINIZ_NO_TIME", "-include", "stdlib.h",
            "-Wl,--wrap=open,--wrap=read,--wrap=lseek,--wrap=close", "-Wno-error", "-w"] + ["-I" + d for d in inc]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("core", choices=sorted(CORES))
    ap.add_argument("--chip", default="host")
    args = ap.parse_args()
    if not os.path.isdir(SRC):
        sys.exit("no Retro-Go: run fetch.sh first")
    out = os.path.join(HERE, "%s.moy" % args.core, "main.%s.elf" % args.chip)
    cmd = [sys.executable, os.path.join(ROOT, "tools", "elf_cart.py"), "module",
           *sources(args.core), "--chip", args.chip, "--cart", "--unsigned", "-o", out]
    cmd += ["--cflag=" + f for f in flags(args.core)]
    # A compiled cart must carry its wasm twin, which Retro-Go's threads have
    # none of: an empty module stands in, and the console runs the native one.
    with open(os.path.join(HERE, "%s.moy" % args.core, "main.wasm"), "wb") as f:
        f.write(b"\0asm\1\0\0\0")
    sys.exit(subprocess.call(cmd, cwd=ROOT))


if __name__ == "__main__":
    main()
