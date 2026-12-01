#!/usr/bin/env python3
"""Accept a perf move a change meant to make: the metric's baseline restarts
from the runs after it.

    python3 tools/perf_accept.py tdeck "Brick Siege fps" --why "#66: the
        batched blit"                     one metric of one board
    python3 tools/perf_accept.py p4 '*' --why "#58: the new panel timing"
                                          every metric of the board

The pass gates each number against the median of the board's last runs
(tools/perf_pass.py, THE GATE). A change that moves a number on purpose would
fail every pass after it until ten runs had forgotten the old value, so its
author appends an accept record to the board's history
(`~/.cache/moybyte-perf/<board>.jsonl`), naming the issue that holds the
decision; the gate then reads only runs after it, and the board warms again
for that metric. A metric that keeps flapping on one board is demoted the
same way, with its issue, never by a band widened in code
(docs/testing_2026-12.md section 8).
"""

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import perf_pass  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("board", help="the board id (the [board] ota id)")
    ap.add_argument("metric", help="the metric's name as the record holds it, "
                                   "or '*' for every metric of the board")
    ap.add_argument("--why", required=True,
                    help="the issue that holds the decision (\"#N: ...\")")
    a = ap.parse_args(argv)
    if "#" not in a.why:
        print("perf_accept: --why names the issue that holds the decision (#N)",
              file=sys.stderr)
        return 2
    records = perf_pass.history(a.board)
    if a.metric != "*" and not any(a.metric in (r.get("metrics") or {})
                                   for r in records):
        print("perf_accept: no record of %s holds %r" % (a.board, a.metric),
              file=sys.stderr)
        return 2
    path = perf_pass.append(perf_pass.accept_record(a.board, a.metric, a.why))
    print("perf_accept: %s %s accepted in %s; its baseline restarts from the "
          "next run" % (a.board, a.metric, path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
