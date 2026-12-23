"""Check the Master System module's Z80 (port/moy_z80.cpp, over MAME's).

    python3 experiments/retro_go/z80_check.py
    python3 experiments/retro_go/z80_check.py --against DIR [ROM...] [--frames N] [--seed N]

Builds port/z80_check.c with SMS Plus (.src/, fetch.sh) for this machine, with
no console. With no DIR it plays ZEXALL (roms/zexall.sms, fetch.sh), which
runs each kind of instruction over its operands and compares every register
and flag with a real Z80's: every test must pass.
--against compares the core with another in DIR, a z80.c and the z80.h SMS
Plus includes (the files of a folder in cpu/'s place): both play each ROM over
the same presses, and both run the same random code. For each it says how
many frames' picture, sound and CPU differ, and from which on.
"""

import argparse
import glob
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402

SMS = os.path.join(build.CORE, "components", "smsplus")


def compile_with(folder, core):
    """z80_check in `folder`, SMS Plus on the Z80 in `core`, or on ours."""
    cc, cxx = os.environ.get("CC", "cc"), os.environ.get("CXX", "c++")
    if core:
        os.symlink(os.path.abspath(core), os.path.join(folder, "cpu"))
        z80, head = os.path.join(folder, "cpu", "z80.c"), folder
    else:
        z80, head = os.path.join(build.PORT, "moy_z80.cpp"), build.PORT
    jobs, objects = [], []
    inc = ["-I" + d for d in (head, SMS, os.path.join(SMS, "sound"),
                              os.path.join(build.PORT, "mame"), build.MAME)]
    for i, src in enumerate([z80, os.path.join(build.PORT, "z80_check.c")] + sorted(
            glob.glob(os.path.join(SMS, "*.c")) + glob.glob(os.path.join(SMS, "sound", "*.c")))):
        obj = os.path.join(folder, "%d.o" % i)
        cmd = [cxx] if src.endswith(".cpp") else [cc, "-include", "stdbool.h", "-include", "stdint.h"]
        jobs.append(subprocess.Popen(cmd + ["-O2", "-w", *inc, "-c", src, "-o", obj]))
        objects.append(obj)
    if any([j.wait() for j in jobs]):
        sys.exit("z80_check did not compile")
    exe = os.path.join(folder, "z80_check")
    subprocess.check_call([cc, "-o", exe, *objects, "-lm"])
    return exe


def zexall(exe):
    out = subprocess.run([exe, "text", os.path.join(HERE, "roms", "zexall.sms"), "Tests complete"],
                         capture_output=True, text=True, check=True).stdout
    lines = [ln.strip() for ln in out.splitlines()]
    passed = [ln for ln in lines if ln.endswith(" OK")]
    failed = [lines[i - 1] for i, ln in enumerate(lines) if ln.startswith("CRC ")]
    if failed or not passed or "Tests complete" not in out:
        sys.exit("ZEXALL: %d pass, %d fail: %s" % (
            len(passed), len(failed), ", ".join(failed) or "it did not end"))
    print("ZEXALL: all %d pass" % len(passed))


def compare(name, exes, args):
    runs = [subprocess.Popen([e, *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            for e in exes]
    a, b = ([ln.split()[2:] for ln in r.communicate()[0].splitlines() if ln.startswith("frame ")]
            for r in runs)
    if not a or len(a) != len(b):
        sys.exit("%s: %d and %d frames" % (name, len(a), len(b)))
    said = []
    for k, what in enumerate(("picture", "sound", "CPU") if len(a[0]) > 1 else ("CPU",)):
        differ = [i for i in range(len(a)) if a[i][k] != b[i][k]]
        said.append("%s %s" % (what, "differs in %d from %d on" % (len(differ), differ[0])
                               if differ else "the same"))
    print("%s, %d: %s" % (name, len(a), ", ".join(said)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("roms", nargs="*")
    ap.add_argument("--against", metavar="DIR")
    ap.add_argument("--frames", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=5)
    args = ap.parse_args()
    if not os.path.isfile(os.path.join(build.MAME, "z80.cpp")):
        sys.exit("experiments/retro_go/.mame is missing: run fetch.sh")
    with tempfile.TemporaryDirectory(prefix="z80_check_") as tmp:
        folders = [os.path.join(tmp, n) for n in ("ours", "other")]
        for f in folders:
            os.mkdir(f)
        ours = compile_with(folders[0], None)
        if not args.against:
            zexall(ours)
            return
        exes = [ours, compile_with(folders[1], args.against)]
        for rom in args.roms or [os.path.join(HERE, "roms", "2048.sms")]:
            compare(os.path.basename(rom), exes, ["play", rom, str(args.frames), str(args.seed)])
        compare("random code", exes, ["fuzz", str(args.frames * 1000), str(args.seed)])


if __name__ == "__main__":
    main()
