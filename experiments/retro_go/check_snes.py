"""The Super Nintendo module's core against Supafaust as it is published.

    python3 experiments/retro_go/check_snes.py ROM... [--frames 3400]

Builds the core for this machine with no console, once as the module has it
(faust.patch, port/faust/) and once at its pin as its own libretro library, and
plays each ROM on both over the same buttons. Every tenth frame the pictures
and the sound are to be the same, and the whole machine and the picture the
same again with every second frame undrawn, with the drawing on a thread, and
with the cartridge in pages of which only a few are held.

The library is built with the two things the module does otherwise. Where a
window cuts a layer from the main screen, the core's own way also took from
that layer's dots on the other screen that they may be halved. And a DSP-1
game's sines and arctangents are the module's, not the C library's, whose last
bit differs from machine to machine.
"""

import argparse
import glob
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402

OUT = os.path.join(HERE, "build", "snes_check")
CHECK = os.path.join(build.PORT, "faust", "check.c")
DSP1 = os.path.join("mednafen", "snes_faust", "cart", "dsp1chip.h")
# The cartridge in pages of 8 KB (port/faust/pages.h): the fewest a pool may
# have, where nearly every read elsewhere lets another go, a few more, and an
# ESP32-S3's megabyte.
PAGES = (2, 5, 128)
CUT = ("masker[1] &= ~0x00FF;", "masker[1] &= ~0x00FD;")


def library():
    """The core at its pin, as it builds itself: its folder."""
    out = os.path.join(OUT, "published")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    tar = subprocess.run(["git", "-C", os.path.dirname(build.FAUST), "archive", "HEAD"], check=True, capture_output=True)
    subprocess.run(["tar", "x", "-C", out], input=tar.stdout, check=True)
    path = os.path.join(out, "mednafen", "snes_faust", "ppu_render_common.inc")
    with open(path) as f:
        s = f.read()
    if s.count(CUT[0]) != 1:
        sys.exit("check_snes.py: the core's window is not where it was")
    with open(path, "w") as f:
        f.write(s.replace(*CUT))
    with open(os.path.join(os.path.dirname(build.FAUST), DSP1)) as f:
        ours = f.read()
    with open(os.path.join(out, DSP1)) as f:
        s = f.read()
    end = "NO_INLINE void DSP1Chip::Run"
    with open(os.path.join(out, DSP1), "w") as f:
        f.write(s[:s.index("static float Cos(")] + ours[ours.index("static float SinCos("):ours.index(end)] + s[s.index(end):])
    subprocess.run(["make", "-j8", "-C", out], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out


def programs():
    os.makedirs(OUT, exist_ok=True)
    cc = os.environ.get("CC", "cc")
    lib = library()
    theirs, ours = os.path.join(OUT, "theirs"), os.path.join(OUT, "ours")
    so = glob.glob(os.path.join(lib, "*.so"))[0]
    subprocess.run([cc, "-O2", "-w", "-DFAUST_LIBRARY", "-I" + lib, "-o", theirs, CHECK, so, "-Wl,-rpath," + lib],
                   check=True)
    paged = os.path.join(OUT, "paged")
    # A log of a few lines' writes, so the emulator often waits for the drawer's room.
    for out, more in ((ours, ["-DFAUST_LOG=2048"]), (paged, ["-DFAUST_PAGED"])):
        flags = build.snes_flags("host") + more
        objs = [subprocess.Popen([cc, "-O2", *flags, "-c", "-o", "%s_%s.o" % (out, os.path.basename(s)), s])
                for s in [CHECK] + [s for s in build.snes_sources("host") if s.endswith(".cpp")]]
        if any([p.wait() for p in objs]):
            sys.exit("check_snes.py: the core did not build")
        subprocess.run(["c++", "-o", out, *[p.args[-2] for p in objs], "-lpthread"], check=True)
    return theirs, ours, paged


def play(args):
    rom, frames, theirs, ours, paged = args
    def run(*cmd):
        out = subprocess.run([*cmd], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True).stdout
        return [ln.split() for ln in out.splitlines() if ln[:1].isdigit()]
    core = run(theirs, rom, str(frames))
    drawn, *others = [run(ours, rom, str(frames), how) for how in ("", "skip", "thread")]
    others += [run(paged, rom, str(frames), str(n)) for n in PAGES]
    wrong = []
    if not core or len(core) != len(drawn):
        return rom, ["did not play: %d frames of %d" % (len(drawn), len(core))]
    for what, bad in (("sound", [o[0] for c, o in zip(core, drawn) if c[1:3] != o[1:3]]),
                      ("picture", [o[0] for c, o in zip(core, drawn) if o[3] not in c[3:]]),
                      ("skipping", [o[0] for d, o in zip(drawn, others[0]) if d != o]),
                      ("thread", [o[0] for d, o in zip(drawn, others[1]) if d != o]),
                      *[("%d pages held" % n, [o[0] for d, o in zip(drawn, at) if d != o])
                        for n, at in zip(PAGES, others[2:])]):
        if bad or any(len(o) != len(drawn) for o in others):
            wrong.append("%s: %d, from frame %s" % (what, len(bad), bad[0] if bad else "?"))
    return rom, wrong


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("roms", nargs="+")
    ap.add_argument("--frames", type=int, default=3400)
    args = ap.parse_args()
    if not os.path.isdir(build.FAUST):
        sys.exit("no Supafaust: run fetch.sh first")
    built = programs()
    bad = 0
    with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as pool:
        for rom, wrong in pool.map(play, [(r, args.frames, *built) for r in args.roms]):
            bad += bool(wrong)
            if wrong:
                print("%s: %s" % (os.path.basename(rom), "; ".join(wrong)))
    print("%d of %d the same, %d frames each" % (len(args.roms) - bad, len(args.roms), args.frames))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
