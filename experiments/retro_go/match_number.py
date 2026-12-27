"""The number of each emulator module, which two consoles compare before they
play a match on it (runtime/system/cart_modules.py's `match`,
docs/netplay_v1.md section 2): equal numbers play the same game from the same
ROM and the same buttons.

    python3 experiments/retro_go/match_number.py            the numbers, and where the manifest's differ
    python3 experiments/retro_go/match_number.py --write    ...put in the manifest

A module's number is made of everything a build of it is made of: its core's
sources (the pins fetch.sh fetches, the patches it applies, the files
build.py compiles), the port's files with the headers they include, less
their comments, and the compiler's flags. It takes those of every chip and of
wasm together, so all the builds of a module have one number, and a change to
one chip's alone is a new number for them all. It needs nothing fetched.
build.py writes it as it builds.
"""

import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402

CHIPS = ("host", "esp32s3", "esp32p4", "wasm")
STEMS = sorted(build.CORES) + ["gba", "gen", "ps1", "snes"]
MANIFEST = os.path.join(build.CART, "manifest.json")

# What of a module's core is fetched and changed: fetch.sh's pins, the patches,
# and what else makes a source of it.
RETRO = (["PIN"], ["moybyte.patch"])
TREES = {
    "gbc": RETRO, "pce": RETRO,
    "nes": (["PIN", "NESTOPIA_PIN"], ["moybyte.patch", "nes_database.py"]),
    "sms": (["PIN", "MAME_PIN"], ["moybyte.patch", "mame.patch"]),
    "gba": (["GPSP_PIN"], ["gpsp.patch"]),
    "ps1": (["PCSX_PIN"], ["pcsx.patch"]),
    "gen": (["CLOWN_PIN", "MUSASHI_PIN", "MAME_PIN"], ["clownmdemu.patch", "musashi.patch", "mame.patch"]),
    "snes": (["FAUST_PIN"], ["faust.patch"]),
}
# The build's switches that play the same game: the state match_check.py
# reads, what a log says, the blocks room_check.py refuses, and the frames run ahead, which no match does.
SAME_GAME = ("-DMOY_RG_STATE", "-DMOY_RG_ROOM", "-DSTATS_FRAMES", "-DGEN_PROF", "-DGEN_PROOF", "-DGEN_AHEAD")

COMMENT = re.compile(r'("(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\')|//[^\n]*|/\*.*?\*/', re.S)
INCLUDE = re.compile(r'^\s*#\s*include\s*"([^"]+)"', re.M)


def read(path):
    with open(path) as f:
        return f.read()


def bare(text):
    """C without its comments, and with one space where it had any."""
    return " ".join(COMMENT.sub(lambda m: m.group(1) or " ", text).split())


def port_closure(files):
    """{name: its text} of the port's `files` and the port's headers they include."""
    out, todo = {}, list(files)
    while todo:
        name = todo.pop()
        if name in out:
            continue
        out[name] = read(os.path.join(build.PORT, name))
        for inc in INCLUDE.findall(out[name]):
            for at in (os.path.dirname(name), "", "mame"):
                if os.path.isfile(os.path.join(build.PORT, at, inc)):
                    todo.append(os.path.normpath(os.path.join(at, inc)))
                    break
    return out


def patch_of(stem, name):
    """The patch `name` as `stem`'s module sees it: Retro-Go's holds a part a
    file for four emulators, and another one's emulator is not in it."""
    text = read(os.path.join(HERE, name))
    if stem not in build.CORES:
        return text
    others = [d for core, row in build.CORES.items() if core != stem
              for d in row[1] if d != "main"] + ["main/main_%s." % c for c in build.CORES if c != stem]
    parts = re.split(r"(?m)^(?=diff --git )", text)
    return "".join(p for p in parts if not any("a/retro-core/" + d in p.split("\n", 1)[0] for d in others))


def flags(stem, chip):
    if stem in build.CORES:
        got = build.flags(stem)
    else:
        got = {"gba": build.gba_flags, "gen": build.gen_defs, "ps1": build.ps1_defs,
               "snes": build.snes_flags}[stem](chip)
    return [f for f in got if not f.startswith("-I") and not f.startswith(SAME_GAME)]


def core_files(stem):
    """The core's sources, as build.py names them."""
    if stem in build.CORES:
        return build.CORES[stem][0]
    return {"gba": build.GPSP_CORE + build.GPSP_JIT,
            "ps1": build.PCSX_CORE + build.PCSX_INTERP + build.PCSX_REC + build.PCSX_ASYNC + (
                [] if "polys" in build.PLAIN else build.PCSX_POLYS + build.PCSX_ROWS),
            "gen": build.CLOWN_CORE + ([build.CLOWN_Z80] if "z80" in build.PLAIN else []),
            "snes": build.FAUST_CORE}[stem]


def parts(stem):
    """{what: its text} of all that makes `stem`'s module."""
    pins, changes = TREES[stem]
    fetch = read(os.path.join(HERE, "fetch.sh"))
    out = {pin: re.search(r"(?m)^%s=(\w+)$" % pin, fetch).group(1) for pin in pins}
    out.update((name, patch_of(stem, name)) for name in changes)
    out["the core's files"] = "\n".join(core_files(stem))
    files = {f for chip in CHIPS for f in build.port_files(stem, chip)}
    # The headers of the port's that a core's own files ask for.
    asked = (["mame"] if "MAME_PIN" in pins else []) + (["SDL2"] if stem in build.CORES else [])
    asked += ["faust", "faust/mednafen", "faust/mednafen/sound"] if stem == "snes" else []
    if stem == "gba":
        with open(os.path.join(build.PORT, "gba_bios", "bios.bin"), "rb") as f:
            out["the BIOS"] = hashlib.sha256(f.read()).hexdigest()
    files |= {"ps1_zb.inc"} if stem == "ps1" else set()    # by build.py's revision_h
    files |= {d + "/" + f for d in asked for f in os.listdir(os.path.join(build.PORT, d))
              if f.endswith(".h")}
    out.update(("port/" + name, bare(text)) for name, text in port_closure(files).items())
    out.update(("the flags for " + chip, " ".join(flags(stem, chip))) for chip in CHIPS)
    return out


def number(stem):
    h = hashlib.sha256()
    for what, text in sorted(parts(stem).items()):
        h.update(("%s\0%s\0" % (what, text)).encode())
    return h.hexdigest()[:8]


def stated():
    with open(MANIFEST) as f:
        return {k: m.get("match") for k, m in json.load(f)["moybyte"]["modules"].items()}


def write(stems=STEMS):
    """The manifest's numbers for `stems`, as they are now."""
    with open(MANIFEST) as f:
        text = f.read()
    man = json.loads(text)
    for stem in stems:
        man["moybyte"]["modules"][stem]["match"] = number(stem)
    new = json.dumps(man, indent=2, ensure_ascii=False) + "\n"
    if new != text:
        with open(MANIFEST, "w") as f:
            f.write(new)


if __name__ == "__main__":
    if "--write" in sys.argv[1:]:
        write()
    had = stated()
    for s in STEMS:
        n = number(s)
        print(s, n, "" if had.get(s) == n else "the manifest says %s" % had.get(s))
