"""Check that the GBA module's line thread draws the picture the emulator draws.

    python3 experiments/retro_go/check_lines.py [ROM] [--updates N] [--lag US]
        [--press FROM-TO:BUTTON ...]

Builds port/lines_check.c with port/gba.c and the core (.gpsp/, fetch.sh) for
this machine, with no console, and plays ROM (uCity Advance, with presses
that start a city and scroll it) twice over the same presses: once with the
emulator drawing every line in place, and once with the thread drawing them,
each of its draws held up by up to --lag microseconds, so the thread trails
the emulator and the game's writes to video memory meet lines not yet drawn.
Every picture and the sound must be the same in both (port/gba.c, THE LINES).
A frontend that let a write to video memory pass a line still to draw fails
here on some fifty pictures.
"""

import argparse
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402

PRESSES = ["200-210:a", "400-410:down", "500-510:a", "700-710:a", "900-910:a", "1100-1110:a",
           "1300-1310:a", "1500-1700:right", "1700-1900:down", "2000-2010:a", "2200-2400:left",
           "2500-2510:b", "2600-2610:start"]


def compile_all(out_dir):
    """The program at out_dir/lines_check, its objects compiled side by side."""
    flags = build.gba_flags("host") + ["-O2", "-I" + os.path.join(build.ROOT, "sdk", "include")]
    sources = [s for s in build.gba_sources("host")
               if os.path.basename(s) not in ("moy_files.c", "moy_time.c")]
    sources += [os.path.join(build.PORT, f) for f in ("lines_check.c", "check_none.c")]
    jobs, objects = [], []
    for i, src in enumerate(sources):
        obj = os.path.join(out_dir, "%d.o" % i)
        cxx = src.endswith(".cc")
        cmd = [os.environ.get("CXX", "c++"), "-std=c++17"] if cxx else [os.environ.get("CC", "cc")]
        jobs.append(subprocess.Popen(cmd + flags + ["-c", src, "-o", obj]))
        objects.append(obj)
    if any(j.wait() for j in jobs):
        sys.exit("lines_check did not compile")
    exe = os.path.join(out_dir, "lines_check")
    subprocess.check_call([os.environ.get("CXX", "c++"), "-o", exe, *objects, "-pthread",
                           "-Wl,--wrap=pthread_create,--wrap=video_line_draw,--wrap=malloc,--wrap=calloc"])
    return exe


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rom", nargs="?", default=os.path.join(HERE, "roms", "ucity-advance.gba"))
    ap.add_argument("--updates", type=int, default=3000)
    ap.add_argument("--lag", type=int, default=100)
    ap.add_argument("--press", action="append")
    args = ap.parse_args()
    if not os.path.isdir(build.GPSP):
        sys.exit("experiments/retro_go/.gpsp is missing: run fetch.sh")
    with tempfile.TemporaryDirectory(prefix="lines_check_") as tmp:
        exe = compile_all(tmp)
        # The frontend's name for its ROM is short, and the core keeps a
        # game's save beside it: a link in the program's folder.
        os.symlink(os.path.abspath(args.rom), os.path.join(tmp, "rom.gba"))
        cmd = [exe, "rom.gba", str(args.updates)] + (args.press or PRESSES)

        def play(**env):
            return subprocess.run(cmd, cwd=tmp, env=dict(os.environ, **env), check=True,
                                  capture_output=True, text=True).stdout.splitlines()

        inline = play(LINES_INLINE="1")
        thread = play(LINES_LAG=str(args.lag))
    differ = [a.split()[0] for a, b in zip(inline, thread) if a != b]
    if len(inline) < 2:
        sys.exit("%s drew no picture" % args.rom)
    if len(inline) != len(thread) or differ:
        sys.exit("the thread's pictures differ from the emulator's own: %d of %d (%s)" % (
            len(differ), len(inline) - 1, " ".join(differ[:12])))
    print("%d pictures and the sound: the thread's are the emulator's own" % (len(inline) - 1))


if __name__ == "__main__":
    main()
