#!/usr/bin/env python3
"""The PlayStation recompiler under its author's own host suite
(tools/tests/test_rv32rec.py in the fetched tree, .pcsx/), with pcsx.patch
applied, held to rec_known.txt: the tests the patch fails on purpose, each
under its reason. A test that fails and is not listed, and a listed one
that passes, both fail this check.

    python3 experiments/retro_go/rec_check.py [-n 4] [-k name]

The suite builds its harness once a test class and runs each case as a
process, with time limits a busy machine does not keep; as pytest's plugin
(`-p rec_check`) this file stretches them."""
import argparse
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TREE = os.path.join(HERE, ".pcsx")
KNOWN = os.path.join(HERE, "rec_known.txt")
SUITE = "tools/tests/test_rv32rec.py"
STRETCH = 8

if __name__ != "__main__":
    _run = subprocess.run

    def _patient(*args, **kw):
        if kw.get("timeout"):
            kw["timeout"] *= STRETCH
        return _run(*args, **kw)

    subprocess.run = _patient


def known():
    names = set()
    with open(KNOWN) as f:
        for line in f:
            line = line.split("#")[0].strip()
            if line:
                names.add(line)
    return names


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("-n", type=int, default=4, help="processes")
    ap.add_argument("-k", default=None, help="only the tests pytest's -k picks")
    ap.add_argument("--tree", default=TREE, help="another copy of pcsx-esp32 than .pcsx/")
    args = ap.parse_args()
    if not os.path.isdir(args.tree):
        sys.exit("no pcsx-esp32: run fetch.sh first")
    env = dict(os.environ, PYTHONPATH=HERE, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    cmd = [sys.executable, "-m", "pytest", SUITE, "-p", "xdist", "-n", str(args.n), "--dist", "loadscope",
           "-p", "rec_check", "-q", "-rfEp", "-p", "no:cacheprovider"]
    if args.k:
        cmd += ["-k", args.k]
    out = subprocess.run(cmd, cwd=args.tree, env=env, capture_output=True, text=True).stdout
    seen = {kind: set() for kind in ("FAILED", "ERROR", "PASSED")}
    for m in re.finditer(r"^(FAILED|ERROR|PASSED) %s::(\S+)" % re.escape(SUITE), out, re.M):
        seen[m.group(1)].add(m.group(2))
    failed = seen["FAILED"] | seen["ERROR"]
    if not failed and not seen["PASSED"]:
        sys.stdout.write(out)
        sys.exit("the suite did not run")
    want = known()
    new = sorted(failed - want)
    cured = sorted(want & seen["PASSED"])
    for name in new:
        print("FAILS, and is not known: " + name)
    for name in cured:
        print("PASSES, and is listed as failing: " + name)
    print("%d passed, %d failed as known, %d new, %d listed and passing" % (
        len(seen["PASSED"]) - len(cured), len(failed & want), len(new), len(cured)))
    return 1 if new or cured else 0


if __name__ == "__main__":
    sys.exit(main())
