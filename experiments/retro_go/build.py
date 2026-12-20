"""Build a Retro-Go core into a compiled cart: its native module per chip, or
its wasm module.

    python3 experiments/retro_go/build.py gbc [--chip host|esp32s3|esp32p4|wasm]

Retro-Go (.src/, fetch.sh) compiles unmodified as its SDL2 target, with
port/SDL2/SDL.h in front of SDL and port/moy_sdl.c the cart's hooks; the
core's entry is port/main_<core>.c. A chip's module goes into <core>.moy/ as
main.<chip>.elf, which tools/elf_cart.py links with the SDK's adapter; the
wasm module is main.wasm, built by wasi-sdk's clang as a compiled cart's is
(tools/wasm_cart.py) and then run through Binaryen's Asyncify, which the
port's coroutines are made of (port/step_coro.c).
"""

import argparse
import glob
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(HERE, ".src")
RG = os.path.join(SRC, "components", "retro-go")
CORE = os.path.join(SRC, "retro-core")
PORT = os.path.join(HERE, "port")
sys.path.insert(0, ROOT)

# What each core compiles beside Retro-Go's system: its emulator's C and its
# front end, and its include folders.
CORES = {
    "gbc": (["components/gnuboy/*.c", "main/main_gbc.c"], ["components/gnuboy", "main"]),
}

# The port's own files beside moy_sdl.c and the core's entry, per target
# (README.md).
NATIVE = ["step_pthread.c", "moy_files.c", "moy_time.c"]
WASM = ["step_coro.c", "sp.s", "moy_wasi.c"]

# Binaryen's wasm-opt: WASM_OPT, else the browser build's emsdk.
WASM_OPT = os.environ.get("WASM_OPT") or os.path.join(
    ROOT, "firmware", "web_runner", ".build", "emsdk", "upstream", "bin", "wasm-opt")


def sources(core, wasm):
    files = []
    for pat in ("*.c", "drivers/audio/*.c", "fonts/*.c", "libs/cJSON/*.c",
                "libs/lodepng/*.c", "libs/miniz/*.c"):
        files += sorted(glob.glob(os.path.join(RG, pat)))
    # The port is the SDL2 sink (moy_sdl.c): Retro-Go's paces by the wall clock.
    files.remove(os.path.join(RG, "drivers", "audio", "sdl2.c"))
    for pat in CORES[core][0]:
        files += sorted(glob.glob(os.path.join(CORE, pat)))
    own = ["moy_sdl.c", "main_%s.c" % core] + (WASM if wasm else NATIVE)
    return files + [os.path.join(PORT, f) for f in own]


def flags(core):
    inc = [PORT, RG] + [os.path.join(RG, "libs", lib) for lib in ("cJSON", "lodepng", "miniz")] + [
        os.path.join(CORE, d) for d in CORES[core][1]]
    return ["-DRG_TARGET_SDL2", "-DRETRO_GO", "-DCJSON_HIDE_SYMBOLS",
            '-DRG_BUILD_INFO="moybyte"', "-Dfreopen=moy_rg_freopen", "-DMINIZ_NO_TIME",
            "-include", "stdlib.h", "-Wno-error", "-w"] + ["-I" + d for d in inc]


def build_native(core, chip, out):
    cmd = [sys.executable, os.path.join(ROOT, "tools", "elf_cart.py"), "module",
           *sources(core, False), "--chip", chip, "--cart", "--unsigned", "-o", out]
    cmd += ["--cflag=" + f for f in flags(core)]
    cmd += ["--cflag=-Wl,--wrap=open,--wrap=read,--wrap=lseek,--wrap=close"]
    return subprocess.call(cmd, cwd=ROOT)


def build_wasm(core, out):
    from tools import jet_cart, wasm_cart
    sdk = jet_cart.wasi_sdk()
    with open(os.path.join(HERE, "%s.moy" % core, "manifest.json")) as f:
        mem = "%d" % (int(json.load(f)["memory"]) * 65536)
    raw = out + ".raw"
    cmd = [os.path.join(sdk, "bin", "clang"), "--target=wasm32-wasip1",
           "--sysroot=" + os.path.join(sdk, "share", "wasi-sysroot"), "-O2",
           "-mexec-model=reactor", "-Wl,--initial-memory=" + mem, "-Wl,--max-memory=" + mem,
           "-Wl,--export=__stack_pointer", "-I", os.path.join(ROOT, "sdk", "include"),
           *flags(core), "-o", raw, *sources(core, True)]
    if subprocess.call(cmd) != 0:
        return 1
    # The scheduler stays as it is (port/step_coro.c): an unwind stops at it.
    keep = "asyncify-removelist@moy_rg_resume,step_frame,update,step_start,init,draw"
    if subprocess.call([WASM_OPT, raw, "--asyncify", "--pass-arg=" + keep, "-O2",
                        "-o", out]) != 0:
        return 1
    os.remove(raw)
    with open(out, "rb") as f:
        blob = wasm_cart.strip_debug(f.read())
    with open(out, "wb") as f:
        f.write(blob)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("core", choices=sorted(CORES))
    ap.add_argument("--chip", default="host")
    args = ap.parse_args()
    if not os.path.isdir(SRC):
        sys.exit("no Retro-Go: run fetch.sh first")
    cart = os.path.join(HERE, "%s.moy" % args.core)
    if args.chip == "wasm":
        sys.exit(build_wasm(args.core, os.path.join(cart, "main.wasm")))
    sys.exit(build_native(args.core, args.chip, os.path.join(cart, "main.%s.elf" % args.chip)))


if __name__ == "__main__":
    main()
