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

Then the same over two frames an update, the first drawn and its picture taken
after the second, once by the emulator and once by the thread from the video
memory an ESP32-S3's renderer has of its own (.gpsp/video_line.h). And as an
ESP32-S3 plays, the emulator on a thread too and four frames an update: the
pictures of the canvas's size that its lines are widened into are the
emulator's own, scaled.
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


def compile_all(out_dir, more=()):
    """The program at out_dir/lines_check, its objects compiled side by side."""
    os.makedirs(out_dir, exist_ok=True)
    flags = build.gba_flags("host") + list(more) + ["-O2", "-I" + os.path.join(build.ROOT, "sdk", "include")]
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
    ap.add_argument("rom", nargs="?", default=os.path.join(build.TREES, "roms", "ucity-advance.gba"))
    ap.add_argument("--updates", type=int, default=3000)
    ap.add_argument("--lag", type=int, default=100)
    ap.add_argument("--press", action="append")
    args = ap.parse_args()
    if not os.path.isdir(build.GPSP):
        sys.exit("experiments/retro_go/.gpsp is missing: run fetch.sh")
    with tempfile.TemporaryDirectory(prefix="lines_check_") as tmp:
        exe = compile_all(tmp)
        late = compile_all(os.path.join(tmp, "late"), ["-DGBA_LATE"])
        own = compile_all(os.path.join(tmp, "own"), ["-DGBA_LATE", "-DGPSP_VIDEO_OWN"])
        ahead = compile_all(os.path.join(tmp, "ahead"), ["-DGBA_LATE", "-DGPSP_VIDEO_OWN", "-DGBA_AHEAD"])
        # The frontend's name for its ROM is short, and the core keeps a
        # game's save beside it: a link in the program's folder.
        os.symlink(os.path.abspath(args.rom), os.path.join(tmp, "rom.gba"))
        cmd = ["rom.gba", str(args.updates)] + (args.press or PRESSES)

        def play(exe=exe, **env):
            return subprocess.run([exe] + cmd, cwd=tmp, env=dict(os.environ, **env), check=True,
                                  capture_output=True, text=True).stdout.splitlines()

        inline = play(LINES_INLINE="1")
        thread = play(LINES_LAG=str(args.lag))
        late_inline = play(late, LINES_INLINE="1", LINES_FRAMES="2")
        late_own = play(own, LINES_LAG=str(args.lag), LINES_FRAMES="2")
        # The emulator's thread draws every second frame at most: from the
        # second update on the first of each. Its sound is evened (sound()).
        wide_inline = play(late, LINES_INLINE="1", LINES_FRAMES="4", LINES_WIDE="1")[1:-1]
        wide = [x for x in play(ahead, LINES_LAG=str(args.lag), LINES_FRAMES="4")[:-1] if not x.startswith("0 ")]
    for want, got, what in ((inline, thread, "the thread's"),
                            (late_inline, late_own, "those of the renderer's own video memory, a frame late,"),
                            (wide_inline + ["-"], wide + ["-"], "those widened as an ESP32-S3 draws them,")):
        differ = [a.split()[0] for a, b in zip(want, got) if a != b]
        if len(want) < 2:
            sys.exit("%s drew no picture" % args.rom)
        if len(want) != len(got) or differ:
            sys.exit("%s pictures differ from the emulator's own: %d of %d (%s)" % (
                what, len(differ), len(want) - 1, " ".join(differ[:12])))
        print("%d pictures%s: %s are the emulator's own" % (
            len(want) - 1, " and the sound" if want[-1].startswith("sound") else "", what))


if __name__ == "__main__":
    main()
