"""A random child at Editor Junior (runtime/editors/junior.py, junior_small.py).

A run is a list of steps, each (name, a, b, c): the name one of `Child.do_*`,
the numbers what it picks by, taken modulo what there is to pick. So a run
with steps left out is a run still, and a failing one shrinks to its fewest
(`shrink`). After every step the game is held to five rules:

- **nothing breaks**: no error of the cart's, no exception;
- **one game**: what Junior's pages hold, what the full Editor would open and
  what a Junior with no memory would show are the same (`Child.agree`);
- **one step**: an edit is one step of Undo, and Undo gives back what was,
  past the journal's budget a game further back;
- **kept**: left by any way out and opened by a fresh console, or the power
  cut at any moment, the game is one the child had (`do_away`, `do_cut`);
- **the files are whole**: main.py is what blocks.json makes.

    .venv/bin/python tests/test_junior_random.py --runs 200 --steps 40
    .venv/bin/python tests/test_junior_random.py --seed 17 --body hand --steps 60
"""

import random
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]
    import conftest  # noqa: F401 -- the bare names every test imports by

import pytest

from junior_child import SIZES, Child, Wrong
from runtime import moy_journal


# -- a run ----------------------------------------------------------------------------------

def make(seed, n, steps=Child.STEPS):
    r = random.Random(seed)
    return [(r.choice(steps), r.randrange(1000), r.randrange(1000), r.randrange(1000)) for _ in range(n)]


def run(steps, body="desk", start="new", say=False, end=True, late=False):
    """`steps` made: None, or what went wrong, (rule, what, the log)."""
    top = tempfile.mkdtemp(prefix="junior-random-")
    c = None
    try:
        moy_journal._native._save_hold(late)
        c = Child(top, body, start, late)
        for s in steps:
            if say:
                print("  ", s, end=" ", flush=True)
            c.step(s)
            if say:
                print(c.log[-1][1])
        if end:
            c.home_again()
        return None
    except Exception as exc:  # noqa: BLE001 -- what broke is the finding
        rule = exc.rule if isinstance(exc, Wrong) else type(exc).__name__
        what = str(exc) if isinstance(exc, Wrong) else "".join(
            traceback.format_exception(type(exc), exc, exc.__traceback__)[-3:])
        return rule, what, c.log if c is not None else []
    finally:
        moy_journal._native._save_hold(False)
        from runtime import moybyte
        for wid in list(moybyte.WAKES.by_id):
            moybyte.WAKES.cancel(wid)
        moy_journal.save_steps()
        shutil.rmtree(top, ignore_errors=True)


def shrink(steps, bad, **kw):
    """The fewest of `steps` that break the same rule."""
    n = 2
    while len(steps) > 1:
        size = max(1, len(steps) // n)
        for i in range(0, len(steps), size):
            less = steps[:i] + steps[i + size:]
            got = run(less, **kw)
            if got is not None and got[0] == bad[0]:
                steps, bad, n = less, got, max(2, n - 1)
                break
        else:
            if size == 1:
                break
            n = min(len(steps), n * 2)
    return steps, bad


@pytest.mark.parametrize("body,seed,n,late", [(b, s, 25, False) for b in SIZES for s in range(4)]
                         + [("hand", 4, 130, False)]        # past the journal's budget
                         + [("desk", 5, 25, True), ("hand", 5, 50, True)])
def test_a_random_child_never_loses_a_game(body, seed, n, late):
    steps = make(seed, n)
    bad = run(steps, body, late=late)
    if bad is not None:
        steps, bad = shrink(steps, bad, body=body, late=late)
        raise AssertionError("%s: %s\n%s" % (bad[0], bad[1], "\n".join(map(str, steps))))


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs", type=int, default=20)
    ap.add_argument("--steps", type=int, default=30)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--body", choices=sorted(SIZES), default=None)
    ap.add_argument("--start", default="new", help="the game: new, or the title of a seeded one")
    ap.add_argument("--only", default=None, help="the steps to pick among, by commas")
    ap.add_argument("--without", default=None, help="steps left out, by commas")
    ap.add_argument("--late", action="store_true", help="the saver writes beside the frames, as on a board")
    ap.add_argument("--no-shrink", action="store_true")
    ap.add_argument("--say", action="store_true")
    a = ap.parse_args()
    names = tuple(a.only.split(",")) if a.only else Child.STEPS
    names = [n for n in names if n not in (a.without or "").split(",")]
    t0, seen, made = time.time(), {}, 0
    for seed in range(a.seed, a.seed + a.runs):
        for body in ([a.body] if a.body else SIZES):
            steps = make(seed, a.steps, names)
            bad = run(steps, body, a.start, a.say, late=a.late)
            made += len(steps) if bad is None else len(bad[2])
            if bad is None:
                continue
            kind = (bad[0], bad[1][:60])
            seen.setdefault(kind, []).append((seed, body))
            if len(seen[kind]) > 1:
                continue
            if not a.no_shrink:
                steps, bad = shrink(steps, bad, body=body, start=a.start, late=a.late)
            print("\nseed %d %s -- %s: %s" % (seed, body, bad[0], bad[1]))
            for s in steps:
                print("   ", s)
            print("    did:", bad[2], flush=True)
    print("\n%d runs, %d steps, %.0f s; %d kinds of wrong" % (
        a.runs * (1 if a.body else len(SIZES)), made, time.time() - t0, len(seen)))
    for kind, where in seen.items():
        print("   %4d  %s  (first: seed %d %s)" % (len(where), kind, where[0][0], where[0][1]))
    return 1 if seen else 0


if __name__ == "__main__":
    sys.exit(main())
