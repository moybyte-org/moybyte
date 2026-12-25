#!/usr/bin/env python3
"""The board pass's Retro bench: one homebrew ROM a system, played natively.

    python3 tools/retro_bench.py [--chip esp32s3]   list the bench and what
                                                    this checkout holds for it

Retro (experiments/retro_go/) is Retro-Go's emulators as one compiled cart, a
module a system. Its modules and ROMs are not in the repository: build.py
compiles the modules from the Retro-Go source fetch.sh puts in `.src/`, and
fetch.sh fetches the homebrew into `roms/`. The pass reads what this checkout
holds: a system whose module for the board's chip, or whose ROM, is missing
is ABSENT (its metrics None, information only, the condition `retro_absent`
naming it), as a PICO-8 bench cart the corpus lacks is (tools/p8_bench.py).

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
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RETRO = os.path.join(ROOT, "experiments", "retro_go")
CART = os.path.join(RETRO, "retro_go.moy")
ROMS = os.path.join(RETRO, "roms")

# The cart's title (its manifest's), which its runs' PERF lines name.
TITLE = "Retro"
# The folder the pass pushes it to.
FOLDER = "retro_go.moy"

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


def label(entry):
    """The metrics' stem: `retro gbc` gives `retro gbc fps`, `retro gbc frame`."""
    return "retro %s" % entry["system"]


def module(entry, chip):
    """The built module `entry`'s system runs on `chip`, or None."""
    p = os.path.join(CART, "%s.%s.elf" % (entry["system"], chip))
    return p if os.path.isfile(p) else None


def rom(entry):
    """The ROM's path in `roms/`, or None where fetch.sh has not fetched it."""
    p = os.path.join(ROMS, entry["rom"])
    return p if os.path.isfile(p) else None


def absent(entry, chip):
    """Why `entry` cannot run on `chip` from this checkout, or None."""
    with open(os.path.join(CART, "manifest.json")) as f:
        native = json.load(f)["moybyte"]["modules"][entry["system"]]["native"]
    if chip not in native:
        return "its module is native on %s, not on %s" % (", ".join(native), chip)
    if module(entry, chip) is None:
        return "no %s module for %s (experiments/retro_go/build.py %s --chip %s)" % (
            entry["system"], chip, entry["system"], chip)
    if rom(entry) is None:
        return "no %s (experiments/retro_go/fetch.sh)" % entry["rom"]
    return None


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
    ap.add_argument("--chip", default="esp32s3")
    a = ap.parse_args(argv)
    if not os.path.isfile(os.path.join(CART, "main.wasm")):
        print("no library (experiments/retro_go/build.py library --chip wasm)")
    for e in BENCH:
        why = absent(e, a.chip)
        print("%-10s %-14s %s" % (label(e), e["rom"], why or "present"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
