"""A core with no room to start (port/moy_rg_room.c): each block a system's
start asks for refused in turn, one run of the module a block, on the host
console.

    python3 experiments/retro_go/room_check.py [gb nes sms gba md iso | pce --rom FILE] [--png DIR]

It wants host modules of `build.py --room NAME`, and plays save_roms.py's ROM
of each system, or FILE. Every run must end its start at the block refused,
say on the screen what was wanted and what there was (moy_rg_room_draw), go on
taking frames, and close; the run past the last block must play.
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

ROM = {"gb": ("gbc", "save.gb"), "nes": ("nes", "save.nes"), "sms": ("sms", "save.sms"),
       "gba": ("gba", "save.gba"), "md": ("gen", "save.md"), "iso": ("ps1", "save.iso"), "pce": ("pce", None)}
AS = {".gb": ".gbc"}                    # the name a module's own ROM has, where not the file's


def play(module, rom, block, out):
    """(the exit status, the run's words) of 40 frames of `rom` with the
    start's block `block` refused, the last frame out/last.png."""
    at = os.path.join(os.path.dirname(rom), "room.txt")
    with open(at, "w") as f:
        f.write(str(block))
    r = subprocess.run([sys.executable, os.path.join(HERE, "run_host.py"), rom, "--module", module,
                        "--beside", at, "--frames", "40", "--out", out],
                       capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout + r.stderr


def said(png):
    """Whether the frame is the notice: its first line's text over black."""
    from PIL import Image
    im = Image.open(png).convert("L")
    words = im.crop((0, 4, 320, 12)).getbbox()
    return words is not None and im.crop((0, 60, 320, 240)).getbbox() is None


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
    ap.add_argument("systems", nargs="*", metavar="|".join(ROM))
    ap.add_argument("--rom")
    ap.add_argument("--png", help="keep each run's last frame under this folder")
    args = ap.parse_args()
    return 1 if sum(check(s, args.rom, args.png) for s in args.systems or [s for s in ROM if ROM[s][1]]) else 0


if __name__ == "__main__":
    sys.exit(main())
