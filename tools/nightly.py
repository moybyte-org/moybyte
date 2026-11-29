#!/usr/bin/env python3
"""Whether dev's nightly runs the suites: once for each head of dev.

A push to dev runs no workflow (owner, 2026-11-28), and GitHub publishes
nothing: the channels publish from this machine (the `release` skill). Once a
day nightly.yml runs this over a checkout of dev and acts on the line it
prints:

  run=tests  no dispatched run of ci.yml has tested dev's head: dispatch
             ci.yml (under Python 3.10 too) and web-e2e.yml on dev, a test
             signal and nothing more;
  run=none   one has (the nightly's, or one by hand), so a red head waits for
             the next commit rather than repeat every night.

    tools/nightly.py             # prints run=tests|none, why on stderr
"""

import argparse
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def plan(head, ran):
    """(run, why): "tests" or "none". `ran` is the workflow names of the
    dispatched runs on dev at `head` (CI, Web console E2E, ...)."""
    if "CI" in ran:
        return "none", "a dispatched run already tested %s" % head[:9]
    return "tests", "dev's head %s is untested" % head[:9]


def _ran(head):
    """The names of the workflows a dispatch ran on dev at `head`."""
    p = subprocess.run(["gh", "run", "list", "--branch", "dev", "--event",
                        "workflow_dispatch", "--limit", "100",
                        "--json", "headSha,workflowName"],
                       capture_output=True, text=True, check=True)
    return {r["workflowName"] for r in json.loads(p.stdout) if r["headSha"] == head}


def main():
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args()
    head = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"],
                          capture_output=True, text=True, check=True).stdout.strip()
    run, why = plan(head, _ran(head))
    print(why, file=sys.stderr)
    print("run=%s" % run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
