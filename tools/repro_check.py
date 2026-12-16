#!/usr/bin/env python3
"""Is a board's image reproducible? Build it twice and compare, byte for byte.

    tools/repro_check.py tdeck guition_p4      # HEAD, in two fresh worktrees
    tools/repro_check.py p4 --rev gitlab/dev   # another commit
    tools/repro_check.py tdeck --keep          # leave both trees for a look
    tools/repro_check.py p4 --c6               # and the P4's C6 slave after it

Two worktrees (`tools/worktree.py new`) at one commit, each built from clean
in the board image (each build.sh enters it), each board with an empty
compiler cache of its own (MOYBYTE_CCACHE_DIR), so the second build compiles
what the first compiled instead of fetching its objects. Every file the board's build writes to its dist/ folder is compared:
the cable image, the OTA payload (the app partition image), the installer and
the stamps. Each board's build trees go once compared, and both worktrees at
the end, unless --keep.

Exit 0 when every file of every board is identical, 1 when one differs.
"""

import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import board_caps  # noqa: E402
import board_config  # noqa: E402


def git(*args, cwd=ROOT):
    return subprocess.run(("git",) + args, cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def diff(a, b):
    """'' when the two files are identical, else what differs."""
    if not os.path.exists(a) or not os.path.exists(b):
        return "only in %s" % ("A" if os.path.exists(a) else "B")
    x, y = open(a, "rb").read(), open(b, "rb").read()
    if x == y:
        return ""
    n = sum(1 for i, j in zip(x, y) if i != j) + abs(len(x) - len(y))
    first = next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))
    return "%d of %d bytes differ, the first at 0x%x" % (n, max(len(x), len(y)), first)


def build(tree, script, cache, log):
    env = dict(os.environ, MOYBYTE_CCACHE_DIR=cache)
    env.pop("MOYBYTE_OTA_CHANNEL", None)
    with open(log, "a") as f:
        return subprocess.call(["bash", os.path.join(tree, script)],
                               cwd=tree, env=env, stdout=f, stderr=subprocess.STDOUT)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("boards", nargs="+", metavar="BOARD", help="a board's [board] ota id")
    ap.add_argument("--rev", default="HEAD", help="the commit to build (default HEAD)")
    ap.add_argument("--keep", action="store_true", help="leave both worktrees")
    ap.add_argument("--c6", action="store_true",
                    help="build the P4's C6 slave after the p4 board (its image lands in dist/p4)")
    args = ap.parse_args(argv)

    dirs = {ota: os.path.relpath(d, ROOT) for ota, d in board_caps.board_dirs().items()}
    unknown = [b for b in args.boards if b not in dirs]
    if unknown:
        raise SystemExit("repro_check: no board %s (boards: %s)"
                         % (", ".join(unknown), ", ".join(sorted(dirs))))
    sha = git("rev-parse", args.rev)
    main_root = os.path.dirname(git("rev-parse", "--path-format=absolute", "--git-common-dir"))
    names = ["repro-%s-%s" % (sha[:9], side) for side in "ab"]
    trees = [os.path.join(main_root, ".claude", "worktrees", n) for n in names]
    wt = [sys.executable, os.path.join(ROOT, "tools", "worktree.py")]
    failed = False
    try:
        for name in names:
            subprocess.run(wt + ["new", name, "--from", sha], check=True,
                           stdout=subprocess.DEVNULL)
        for ota in args.boards:
            board_dir = dirs[ota]
            image = board_config.load(os.path.join(ROOT, board_dir))["flash"]["image"]
            dist = os.path.dirname(str(image))
            scripts = [os.path.join(board_dir, "build.sh")]
            if args.c6 and ota == "p4":
                scripts.append(os.path.join(board_dir, "c6_slave", "build.sh"))
            for tree, side in zip(trees, "AB"):
                log = os.path.join(tree, ".build", "repro_%s.log" % ota)
                os.makedirs(os.path.dirname(log), exist_ok=True)
                cache = os.path.join(tree, board_dir, ".build", "repro_ccache")
                for script in scripts:
                    if build(tree, script, cache, log) != 0:
                        raise SystemExit("repro_check: %s's build %s failed, see %s"
                                         % (script, side, log))
            files = sorted(set(os.listdir(os.path.join(trees[0], dist)))
                           | set(os.listdir(os.path.join(trees[1], dist))))
            print("%s (%s at %s)" % (ota, dist, sha[:9]))
            for name in files:
                why = diff(*(os.path.join(t, dist, name) for t in trees))
                failed |= bool(why)
                print("  %-40s %s" % (name, why or "identical"))
            if not args.keep:
                for tree in trees:
                    shutil.rmtree(os.path.join(tree, board_dir, ".build"), ignore_errors=True)
    finally:
        if not args.keep:
            for name in names:
                subprocess.run(wt + ["rm", name, "--force"], stdout=subprocess.DEVNULL)
                subprocess.run(["git", "-C", main_root, "branch", "-q", "-D", name],
                               stderr=subprocess.DEVNULL)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
