"""Build the Retro-Go cart, retro_go.moy: its library (main.wasm) and a
module for each core, native per chip or wasm.

    python3 experiments/retro_go/build.py [library|gbc|nes ...] [--chip host|esp32s3|esp32p4|wasm]

With no name it builds the library and every core for the chip. Retro-Go
(.src/, fetch.sh) compiles unmodified as its SDL2 target, with
port/SDL2/SDL.h in front of SDL and port/moy_sdl.c the cart's hooks; a core's
entry is port/main_core.c. A chip's module is <core>.<chip>.elf, which
tools/elf_cart.py links with the SDK's adapter; the wasm module is
<core>.wasm, built by wasi-sdk's clang as a compiled cart's is
(tools/wasm_cart.py) and then run through Binaryen's Asyncify, which the
port's coroutines are made of (port/step_coro.c). The library, port/library.c,
is wasm alone, and every chip runs it.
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
    "nes": (["components/nofrendo/*.c", "components/nofrendo/nes/*.c",
             "components/nofrendo/mappers/*.c", "main/main_nes.c"],
            ["components/nofrendo", "main"]),
    "sms": (["components/smsplus/*.c", "components/smsplus/cpu/*.c",
             "components/smsplus/sound/*.c", "main/main_sms.c"],
            ["components/smsplus", "components/smsplus/cpu", "components/smsplus/sound", "main"]),
    "pce": (["components/pce-go/*.c", "main/main_pce.c"], ["components/pce-go", "main"]),
}
CART = os.path.join(HERE, "retro_go.moy")

# The port's own files beside moy_sdl.c and the core's entry, per target
# (README.md).
NATIVE = ["step_pthread.c", "moy_task.c", "moy_files.c", "moy_time.c"]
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
    # rg_display.c, rg_input.c, rg_system.c and rg_utils.c come in through
    # the port's moy_rg_display.c, moy_rg_input.c, moy_rg_system.c and
    # moy_rg_utils.c.
    for f in ("rg_display.c", "rg_input.c", "rg_system.c", "rg_utils.c"):
        files.remove(os.path.join(RG, f))
    for pat in CORES[core][0]:
        files += sorted(glob.glob(os.path.join(CORE, pat)))
    own = ["moy_sdl.c", "moy_rg_display.c", "moy_rg_input.c", "moy_rg_system.c",
           "moy_rg_utils.c", "moy_rg_state.c", "main_core.c"] + (
        WASM if wasm else NATIVE)
    return files + [os.path.join(PORT, f) for f in own]


STATE = []     # --state: ["-DMOY_RG_STATE"], each update's state in pmem (moy_rg_state.c)


def flags(core):
    inc = [PORT, RG] + [os.path.join(RG, "libs", lib) for lib in ("cJSON", "lodepng", "miniz")] + [
        os.path.join(CORE, d) for d in CORES[core][1]]
    return ["-DRG_TARGET_SDL2", "-DRETRO_GO", "-DCJSON_HIDE_SYMBOLS",
            '-DRG_BUILD_INFO="moybyte"', "-Dfreopen=moy_rg_freopen", "-DMINIZ_NO_TIME",
            '-DMOY_RG_CORE="%s"' % core, "-DMOY_RG_CORE_%s" % core.upper(),
            "-DMOY_RG_ENTRY=%s_main" % core] + STATE + [
            "-include", "stdlib.h", "-Wno-error", "-w"] + ["-I" + d for d in inc]


def build_native(core, chip, out):
    cmd = [sys.executable, os.path.join(ROOT, "tools", "elf_cart.py"), "module",
           *sources(core, False), "--chip", chip, "--cart", "--unsigned", "-o", out]
    cmd += ["--cflag=" + f for f in flags(core)]
    cmd += ["--cflag=-Wl,--wrap=open,--wrap=read,--wrap=lseek,--wrap=close,--wrap=time,--wrap=malloc"]
    return subprocess.call(cmd, cwd=ROOT)


def clang(out, more, module=None):
    """wasi-sdk's clang into `out`, the memory the manifest gives `module`
    (its `modules` entry's, else the cart's)."""
    from tools import jet_cart
    sdk = jet_cart.wasi_sdk()
    with open(os.path.join(CART, "manifest.json")) as f:
        man = json.load(f)
    pages = (man["moybyte"]["modules"].get(module) or {}).get("memory") or man["memory"]
    mem = "%d" % (int(pages) * 65536)
    cmd = [os.path.join(sdk, "bin", "clang"), "--target=wasm32-wasip1",
           "--sysroot=" + os.path.join(sdk, "share", "wasi-sysroot"), "-O2",
           "-mexec-model=reactor", "-Wl,--initial-memory=" + mem, "-Wl,--max-memory=" + mem,
           "-I", os.path.join(ROOT, "sdk", "include"), "-o", out, *more]
    return subprocess.call(cmd)


def strip(out):
    from tools import wasm_cart
    with open(out, "rb") as f:
        blob = wasm_cart.strip_debug(f.read())
    with open(out, "wb") as f:
        f.write(blob)


def build_library(out):
    if clang(out, ["-Wl,--allow-undefined", os.path.join(PORT, "library.c")]) != 0:
        return 1
    strip(out)
    return 0


def build_wasm(core, out):
    raw = out + ".raw"
    if clang(raw, ["-Wl,--export=__stack_pointer", *flags(core), *sources(core, True)],
             core) != 0:
        return 1
    # The scheduler stays as it is (port/step_coro.c): an unwind stops at it.
    keep = "asyncify-removelist@moy_rg_resume,step_frame,step_frames,update,step_start,init,draw"
    if subprocess.call([WASM_OPT, raw, "--asyncify", "--pass-arg=" + keep, "-O2",
                        "-o", out]) != 0:
        return 1
    os.remove(raw)
    strip(out)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="*", choices=["library"] + sorted(CORES))
    ap.add_argument("--chip", default="host")
    ap.add_argument("--state", action="store_true",
                    help="each update's emulator state into pmem (match_check.py)")
    args = ap.parse_args()
    if args.state:
        STATE.append("-DMOY_RG_STATE")
    if not os.path.isdir(SRC):
        sys.exit("no Retro-Go: run fetch.sh first")
    names = args.names or ["library"] + sorted(CORES)
    for name in names:
        if name == "library":
            r = build_library(os.path.join(CART, "main.wasm"))
        elif args.chip == "wasm":
            r = build_wasm(name, os.path.join(CART, "%s.wasm" % name))
        else:
            r = build_native(name, args.chip, os.path.join(CART, "%s.%s.elf" % (name, args.chip)))
        if r != 0:
            sys.exit("%s: failed" % name)


if __name__ == "__main__":
    main()
