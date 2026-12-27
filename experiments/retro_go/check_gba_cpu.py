"""Check the GBA module's ARM7TDMI (port/gba_cpu.cc) against gpSP's own.

    python3 experiments/retro_go/check_gba_cpu.py [--count 1000000] [--seeds 8] [--rom FILE]

Builds port/gba_cpu_check.cc with the core (.gpsp/, fetch.sh) for this machine
and runs random instructions one at a time on gpSP's interpreter
(.gpsp/cpu.cc) and on the port's, from the same random registers, flags,
modes, memory and wait states. The registers, every mode's own, the cycles,
the memories, the I/O registers, the timers, the DMA channels and the
cartridge's save must be the same after each; what differs is printed, the
two values beside each other, and the check fails. A seed is a process of its
own, and the same instructions every time.

Then the loops the port runs many turns of at once, each from random places
and for random cycles, a hundredth as many: the BIOS's divide, copy and fill,
and, where --rom names a cartridge that has it, the sound library's mixer.
"""

import argparse
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402


def compile_all(out_dir):
    """The program at out_dir/gba_cpu_check: the core, with cpu.cc in the checker."""
    flags = build.gba_flags("host") + ["-O1", "-I" + os.path.join(build.ROOT, "sdk", "include"), "-I" + build.PORT]
    sources = [s for s in build.gba_sources("host")
               if (s.startswith(build.GPSP) and os.path.basename(s) != "cpu.cc") or os.path.basename(s) == "gba_bios.c"]
    sources.append(os.path.join(build.PORT, "gba_cpu_check.cc"))
    jobs, objects = [], []
    for i, src in enumerate(sources):
        obj = os.path.join(out_dir, "%d.o" % i)
        cxx = src.endswith(".cc")
        cmd = [os.environ.get("CXX", "c++"), "-std=c++17"] if cxx else [os.environ.get("CC", "cc")]
        jobs.append(subprocess.Popen(cmd + flags + ["-c", src, "-o", obj], cwd=HERE))
        objects.append(obj)
    if any([j.wait() for j in jobs]):
        sys.exit("gba_cpu_check did not compile")
    exe = os.path.join(out_dir, "gba_cpu_check")
    subprocess.check_call([os.environ.get("CXX", "c++"), "-o", exe, *objects, "-pthread"])
    return exe


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=1000000, help="instructions of a seed")
    ap.add_argument("--seeds", type=int, default=8)
    ap.add_argument("--first", type=int, default=1, help="the first seed")
    ap.add_argument("--rom", help="a cartridge to take the mixer's loop from")
    args = ap.parse_args()
    if not os.path.isdir(build.GPSP):
        sys.exit("experiments/retro_go/.gpsp is missing: run fetch.sh")
    with tempfile.TemporaryDirectory(prefix="gba_cpu_check_") as tmp:
        exe = compile_all(tmp)
        seeds = range(args.first, args.first + args.seeds)
        bad = 0
        loops = [str(max(args.count // 100, 1)), "loops"] + ([os.path.abspath(args.rom)] if args.rom else [])
        for what, first, rest in ("instructions", str(args.count), []), ("loops", loops[0], loops[1:]):
            runs = [(s, subprocess.Popen([exe, first, str(s)] + rest, stdout=subprocess.PIPE, text=True)) for s in seeds]
            ran = 0
            for seed, run in runs:
                said = run.communicate()[0].splitlines()
                # its last line counts what ran: a program that died has none
                last = said[-1].split() if said else []
                if run.returncode != 0 or last[1:] != [what + ",", "0", "differ"]:
                    bad += 1
                    print("seed %d (exit %d):\n  %s" % (seed, run.returncode, "\n  ".join(said[-12:]) or "nothing said"))
                else:
                    ran += int(last[0])
            print("%d %s the same on both" % (ran, what))
    if bad:
        sys.exit("the port's processor differs from gpSP's in %d of %d runs" % (bad, 2 * args.seeds))


if __name__ == "__main__":
    main()
