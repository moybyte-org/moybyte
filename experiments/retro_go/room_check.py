"""A core with no room to start (port/moy_rg_room.c): each block a system's
start asks for refused in turn, one run of the module a block, on the host
console.

    python3 experiments/retro_go/room_check.py [gb big nes sfc sms gba md iso | pce --rom FILE] [--png DIR]

It wants host modules of `build.py --room NAME`, and plays save_roms.py's ROM
of each system, or FILE. Every run must end its start at the block refused,
say on the screen what was wanted and what there was (moy_rg_room_draw), go on
taking frames, and close; the run past the last block must play.

`big` is a cartridge the core cannot hold whole, the Game Boy's and the Super
Nintendo's of 4 MB and the GBA's of 2, on a console whose heap has HEAP_KIB for it and nobody said how much is
the game's, an S3's way: the core must keep the banks there is room for, read
the others over them, and play. The last two are then played with their file
gone halfway, as with a card pulled out: the run must say so on the screen, go
on taking frames, and close.
"""

import argparse
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import save_roms  # noqa: E402

ROM = {"gb": ("gbc", "save.gb"), "nes": ("nes", "save.nes"),
       "sfc": ("snes", "save.sfc"), "sms": ("sms", "save.sms"),
       "gba": ("gba", "save.gba"), "md": ("gen", "save.md"), "iso": ("ps1", "save.iso"), "pce": ("pce", None)}
HEAP_KIB = 2048
BIG = {"gbc": ("big.gbc", save_roms.gb_big), "snes": ("big.sfc", save_roms.sfc_big), "gba": ("big.gba", save_roms.gba_big)}
AS = {".gb": ".gbc"}                    # the name a module's own ROM has, where not the file's


def play(module, rom, block, out, frames=40, *more):
    """(the exit status, the run's words) of `frames` frames of `rom` with the
    start's block `block` refused, the last frame out/last.png."""
    at = os.path.join(os.path.dirname(rom), "room.txt")
    with open(at, "w") as f:
        f.write(str(block))
    r = subprocess.run([sys.executable, os.path.join(HERE, "run_host.py"), rom, "--module", module,
                        "--beside", at, "--frames", str(frames), "--out", out, *more],
                       capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout + r.stderr


def said(png):
    """Whether the frame is the notice: its first line's text over black."""
    from PIL import Image
    im = Image.open(png).convert("L")
    words = im.crop((0, 4, 320, 12)).getbbox()
    return words is not None and im.crop((0, 60, 320, 240)).getbbox() is None


def big(keep, module):
    """How many of the cartridge's two runs do not go as they must."""
    from PIL import Image
    with tempfile.TemporaryDirectory(prefix="retro_room_") as tmp:
        rom = os.path.join(tmp, BIG[module][0])
        with open(rom, "wb") as f:
            f.write(BIG[module][1]())
        out = os.path.join(keep, "big_" + module) if keep else tmp
        room = "0 %d" % HEAP_KIB
        # A read waits for a frame of the console's, so they come unpaced.
        code, text = play(module, rom, room, out, 0, "--secs", "15")
        grey = Image.open(os.path.join(out, "last.png")).convert("L").getpixel((160, 100))
        ok = code == 0 and "no memory" not in text and 40 < grey < 220 and (
            module != "gbc" or "reclaiming bank" in text)
        print("big %s: on a heap of %d KB, screen %d: %s" % (
            module, HEAP_KIB, grey, "ok" if ok else "BAD (exit %d)\n%s" % (code, text[-1500:])))
        if module == "gbc":
            return 0 if ok else 1
        code, text = play(module, rom, room, out + "_pulled", 180, "--pull", "90")
        told = code == 0 and "the game's file can't be read" in text and said(os.path.join(out + "_pulled", "last.png"))
        print("big %s: its file gone while it plays: %s" % (
            module, "ok" if told else "BAD (exit %d)\n%s" % (code, text[-1500:])))
    return 2 - ok - told


def check(system, rom, keep):
    module, name = ROM[system]
    bad = 0
    with tempfile.TemporaryDirectory(prefix="retro_room_") as tmp:
        given, rom = rom, os.path.join(tmp, os.path.basename(rom or name))
        stem, ext = os.path.splitext(rom)
        rom = stem + AS.get(ext, ext)
        if given:
            os.symlink(os.path.abspath(given), rom)
        else:
            with open(rom, "wb") as f:
                f.write(save_roms.ROMS[name]())
        code, text = play(module, rom, 0, tmp)
        sizes = [int(n) for n in re.findall(r"retro: block \d+ of (\d+) bytes", text)]
        if code or not sizes or said(os.path.join(tmp, "last.png")):
            sys.exit("%s: the start with every block failed (%d):\n%s" % (system, code, text[-3000:]))
        for i, size in enumerate(sizes, 1):
            out = os.path.join(keep, "%s_%02d" % (system, i)) if keep else tmp
            code, text = play(module, rom, i, out)
            if code or "retro: no memory: %d bytes" % size not in text \
                    or not said(os.path.join(out, "last.png")):
                bad += 1
                print("%s: block %d of %d, %d bytes: BAD (exit %d)\n%s" % (
                    system, i, len(sizes), size, code, text[-1500:]))
    print("%s: %d blocks, %d KB, the largest %d KB: %s" % (
        system, len(sizes), sum(sizes) // 1024, max(sizes) // 1024, "%d BAD" % bad if bad else "ok"))
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("systems", nargs="*", metavar="|".join([*ROM, "big"]))
    ap.add_argument("--rom")
    ap.add_argument("--png", help="keep each run's last frame under this folder")
    args = ap.parse_args()
    names = args.systems or [s for s in ROM if ROM[s][1]] + ["big"]
    return 1 if sum(sum(big(args.png, m) for m in BIG) if s == "big" else check(s, args.rom, args.png) for s in names) else 0


if __name__ == "__main__":
    sys.exit(main())
