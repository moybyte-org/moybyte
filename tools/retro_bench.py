#!/usr/bin/env python3
"""The board pass's Retro bench: one homebrew ROM a system, played natively.

    python3 tools/retro_bench.py [--chip esp32s3]   list the bench and what
                                                    this checkout holds for it
    python3 tools/retro_bench.py --fetch            the emulators' sources and
                                                    the ROMs, into the cache
    python3 tools/retro_bench.py --build --chip C   the bench's modules for C

Retro (experiments/retro_go/) is Retro-Go's emulators as one compiled cart, a
module a system. Its modules and ROMs are not in the repository. `--fetch`
runs fetch.sh in the cache ($MOYBYTE_RETRO_CACHE, else ~/.cache/moybyte/retro),
in a folder named by fetch.sh and its patches, so each version of them has its
own; a checkout whose own fetch.sh ran uses that. Beside them are the modules
`--build` made, by what they are built of. The fetch is the one step that
downloads: a board pass builds the modules its boards run, once, from what is
there (tools/board_pass.py), and says so in a line where nothing is. A system
whose module for the board's chip, or whose ROM, is missing is ABSENT: it has
no metrics, and the condition `retro_absent` names it.

THE RUN. The pass pushes the cart once with the modules the board's chip
runs, consents its full access (the modules are unsigned, which a console
admits under that consent, runtime/shell/app_perms.py) and its Roms grant,
and for each system puts the ROM in the console's `Roms/<system>/`, opens it
as Files does (the intents' route to Retro, which runs that system's module
with the ROM), presses the entry's `press` to leave its title, and measures
the run as a roster cart on the native tier. The ROMs go and the cart goes
after; the memory the console holds at the idle desk is read before the push
and after (the condition `retro_memory`, what moved).
"""

import argparse
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RETRO = os.path.join(ROOT, "experiments", "retro_go")
CART = os.path.join(RETRO, "retro_go.moy")
CHIPS = ("esp32s3", "esp32p4")

# The cart's title (its manifest's), which its runs' PERF lines name.
TITLE = "Retro"
# The folder the pass pushes it to.
FOLDER = "retro_go.moy"

# The last ROM fetch.sh gets: there, its run ended.
LAST = "dragons-castle.md"
# One ROM a system: the module it runs, its file in `roms/`, the folder of
# `Roms/` it goes in, the buttons pressed once it runs, and why it is here.
BENCH = [
    {"system": "gbc", "rom": "ucity.gbc", "folder": "GBC", "press": ("run",),
     "why": "Game Boy Color: µCity, a city builder whose map scrolls the "
            "whole background (GPLv3+)"},
    {"system": "nes", "rom": "thwaite.nes", "folder": "NES", "press": ("run",),
     "why": "NES: Thwaite, missiles and explosions over a full screen (GPL-3.0)"},
    {"system": "snes", "rom": "snes_hammer.sfc", "folder": "SNES", "press": (),
     "why": "Super Nintendo: a hardware test ROM, its picture standing still while "
            "it writes the brightness register ten thousand times a frame, "
            "native (MIT); no game's load, and more than most to emulate"},
    {"system": "sms", "rom": "2048.sms", "folder": "SMS", "press": ("run",),
     "why": "Master System: 2048 (BSD-3-Clause)"},
    {"system": "pce", "rom": "pce_mouse.pce", "folder": "PCE", "press": (),
     "why": "PC Engine: PCE Mouse Test, the one homebrew PC Engine ROM the "
            "bench has (MIT); light, a floor rather than a load"},
    {"system": "gba", "rom": "ucity-advance.gba", "folder": "GBA", "press": ("run",),
     "why": "Game Boy Advance: uCity Advance, native on a P4's JIT (GPL-3.0-only)"},
    {"system": "gen", "rom": "dragons-castle.md", "folder": "MD", "press": ("run",),
     "why": "Mega Drive: Dragon's Castle, a platformer whose music plays the "
            "FM chip and the Z80 (zlib)"},
    {"system": "ps1", "rom": "ps1-triangle.iso", "folder": "PS1", "press": (),
     "why": "PlayStation: ps1-tests' animated triangle, native on a P4's "
            "recompiler (MIT)"},
]


def fetch_files():
    """What fetch.sh reads beside itself: its patches and the NES table's maker."""
    return sorted([os.path.join(RETRO, n) for n in ("fetch.sh", "nes_database.py")]
                  + glob.glob(os.path.join(RETRO, "*.patch")))


def cache_dir():
    """The cache's folder for this checkout's fetch.sh and patches."""
    h = hashlib.sha256()
    for p in fetch_files():
        with open(p, "rb") as f:
            h.update(os.path.basename(p).encode() + b"\0" + f.read())
    root = os.environ.get("MOYBYTE_RETRO_CACHE") or os.path.join(
        os.path.expanduser("~"), ".cache", "moybyte", "retro")
    return os.path.join(root, h.hexdigest()[:16])


def trees():
    """Where the sources and the ROMs are: beside fetch.sh where it ran in
    this checkout, else the cache's folder; None where neither holds the last
    thing fetch.sh gets."""
    for where in (lambda: RETRO, cache_dir):
        if os.path.isfile(os.path.join(where(), "roms", LAST)):
            return where()
    return None


def _keep(folder, n):
    """The newest `n` of the cache's folders in `folder`, the rest removed."""
    old = [d for d in glob.glob(os.path.join(folder, "?" * 16)) if os.path.isdir(d)]
    for d in sorted(old, key=os.path.getmtime)[:-n]:
        shutil.rmtree(d)


def fetch():
    """fetch.sh run in the cache's folder, which is kept beside the one
    before it; its exit code."""
    d = cache_dir()
    os.makedirs(d, exist_ok=True)
    for p in fetch_files():
        shutil.copy(p, d)
    rc = subprocess.call(["sh", os.path.join(d, "fetch.sh")])
    if rc == 0:
        os.utime(d)
        _keep(os.path.dirname(d), 2)
    return rc


def label(entry):
    """The metrics' stem: `retro gbc` gives `retro gbc fps`, `retro gbc frame`."""
    return "retro %s" % entry["system"]


def module(entry, chip):
    """The built module `entry`'s system runs on `chip`, or None."""
    p = os.path.join(CART, "%s.%s.elf" % (entry["system"], chip))
    return p if os.path.isfile(p) else None


def rom(entry):
    """The ROM's path, or None where it is not fetched."""
    p = os.path.join(trees() or RETRO, "roms", entry["rom"])
    return p if os.path.isfile(p) else None


def native_on(entry):
    """The chips the manifest gives `entry`'s module a native build for."""
    with open(os.path.join(CART, "manifest.json")) as f:
        return json.load(f)["moybyte"]["modules"][entry["system"]]["native"]


def absent(entry, chip):
    """Why `entry` cannot run on `chip` from this checkout, or None."""
    native = native_on(entry)
    if chip not in native:
        return "its module is native on %s, not on %s" % (", ".join(native), chip)
    if module(entry, chip) is None:
        return "no %s module for %s (tools/retro_bench.py --build --chip %s)" % (
            entry["system"], chip, chip)
    if rom(entry) is None:
        return "no %s (tools/retro_bench.py --fetch)" % entry["rom"]
    return None


# What a module is built of, beside the sources of `trees`: the port and its
# build, the SDK it links, and the tools and tables that link it.
MADE_OF = ("experiments/retro_go/build.py", "experiments/retro_go/port", "sdk",
           "native/moy_gfx/libmoy", "native/os_calls.json", "native/moy_elf/moy_elf.h",
           "tools/elf_cart.py", "tools/elf_xip.py", "tools/wasm_cart.py")


def built_dir():
    """The cache's folder for the modules built of what this checkout holds."""
    h = hashlib.sha256()
    for top in MADE_OF:
        top = os.path.join(ROOT, top)
        for p in [top] if os.path.isfile(top) else sorted(
                os.path.join(d, n) for d, _, names in os.walk(top) for n in names
                if not n.endswith(".pyc")):
            with open(p, "rb") as f:
                h.update(os.path.relpath(p, ROOT).encode() + b"\0" + f.read())
    for tools in sorted(glob.glob(os.path.expanduser("~/.espressif/tools/*-esp-elf/*"))):
        h.update(tools.encode())
    return os.path.join(cache_dir(), "built", h.hexdigest()[:16])


def build(chips):
    """The library and the modules the bench runs on `chips` into the cart,
    each from the cache where one is built of the same files, else by build.py
    from `trees` and kept there; its exit code. The systems build beside each
    other, a system's chips in turn (build.py's own files are a system's)."""
    env = dict(os.environ, MOYBYTE_RETRO_TREES=trees() or RETRO)
    kept = built_dir()
    os.makedirs(kept, exist_ok=True)
    os.utime(kept)
    _keep(os.path.dirname(kept), 4)

    def one(name, chip, out):
        have, dst = os.path.join(kept, out), os.path.join(CART, out)
        if not os.path.isfile(have):
            rc = subprocess.call([sys.executable, os.path.join(RETRO, "build.py"), name,
                                  "--chip", chip], env=env)
            if rc != 0:
                return rc
            new = "%s.%d" % (have, os.getpid())
            shutil.copy(dst, new)
            os.replace(new, have)
        shutil.copy(have, dst)
        return 0

    def system(e):
        return max([one(e["system"], c, "%s.%s.elf" % (e["system"], c))
                    for c in chips if c in native_on(e)] or [0])
    rc = one("library", "wasm", "main.wasm")
    with ThreadPoolExecutor(len(BENCH)) as pool:
        return max([rc, *pool.map(system, BENCH)])


def cart_files(chip, entries):
    """{name in the cart: local path}: the cart's manifest, licence and
    library, and the modules `entries` run on `chip`."""
    files = {n: os.path.join(CART, n) for n in ("manifest.json", "SOURCE.txt", "main.wasm")}
    for e in entries:
        name = "%s.%s.elf" % (e["system"], chip)
        files[name] = module(e, chip)
    return files


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--chip", action="append", choices=CHIPS)
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--build", action="store_true")
    a = ap.parse_args(argv)
    chips = a.chip or list(CHIPS)
    if a.fetch:
        return fetch()
    if a.build:
        return build(chips)
    print("sources and ROMs: %s" % (trees() or "none (--fetch)"))
    if not os.path.isfile(os.path.join(CART, "main.wasm")):
        print("no library (--build)")
    for chip in chips:
        for e in BENCH:
            print("%-8s %-10s %-20s %s" % (chip, label(e), e["rom"], absent(e, chip) or "present"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
