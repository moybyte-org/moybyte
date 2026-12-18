#!/usr/bin/env python3
"""Ship a work branch: push it to origin, then gitlab, and open its pull
request to dev with a description that says something.

    tools/ship.py --body FILE [--force]      # from the worktree it ships
    tools/ship.py --body - < report.md
    ship.py pre-push REMOTE URL < refs       # the hook's half

It refuses master, dev, next and deploy-* (their pushes have their own
rules: tools/preflight_stamp.py), a detached HEAD, a tree with tracked
changes, and a branch with no commit off origin/dev and origin/next. The
description is the worker's report, in the shape of #387 or #388: what
changed, why, and how it was tested. It is refused when it has fewer than
MIN_WORDS words once the branch's commit subjects are taken out of it (a
list of the commits says nothing they do not), or names no test. Then:

  * it pushes the branch to origin (`--force` pushes with a lease), then to
    gitlab, where a failure is a warning;
  * it opens the branch's pull request to dev, titled with its first commit's
    subject, or puts the description on the open one it has;
  * it prints the pull request's URL.

GitHub marks the pull request merged when its commits reach dev, and
deletes the branch then; `tools/prune_branches.py` deletes the rest.

The `pre-push` hook (tools/githooks/pre-push) refuses an AGENT's push to
origin of any branch but those four unless ship.py is the one pushing (it
sets SHIPPING for its pushes), and names this command. An agent is a shell
Claude Code started: Claude Code sets CLAUDECODE=1 in every shell it runs. A
person's own terminal has no such variable, and the hook never refuses it.
A deletion goes through. `MOYBYTE_PUSH_UNSHIPPED="why"` lets one push
through, said on the terminal and logged in `overrides.log` beside the
preflight stamps.
"""

import argparse
import datetime
import fnmatch
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from preflight_stamp import ZERO, stamp_dir                      # noqa: E402
from prune_branches import PROTECTED                             # noqa: E402
from worktree import WorktreeError, dirty, fetch, git, has       # noqa: E402

REPO = "moybyte-org/moybyte"
BASE = "dev"
SOURCE, MIRROR = "origin", "gitlab"
# Branches ship.py does not push: their pushes have their own rules.
OWN_RULES = PROTECTED + ("deploy-*",)
# Branches whose commits count as someone else's work.
LANDED = ("origin/dev", "origin/next")
MIN_WORDS = 40
TESTED = re.compile(r"\b(test\w*|pytest|preflight|glass|board pass)\b", re.I)
AGENT = "CLAUDECODE"
SHIPPING = "MOYBYTE_SHIP"
OVERRIDE = "MOYBYTE_PUSH_UNSHIPPED"


class ShipError(RuntimeError):
    """A refusal, in words a person can act on."""


def own_rules(branch):
    return any(fnmatch.fnmatchcase(branch, p) for p in OWN_RULES)


def subjects(tree, landed):
    """The subjects of the branch's commits on none of `landed`, oldest first."""
    out = git("log", "--reverse", "--no-merges", "--format=%s", "HEAD", "--not",
              *landed, cwd=tree)
    return [s for s in out.splitlines() if s.strip()]


def said(body, titles):
    """Why `body` is no description, or None when it is one."""
    rest = body
    for title in sorted(titles, key=len, reverse=True):
        rest = re.sub(re.escape(title), " ", rest, flags=re.I)
    words = re.findall(r"[A-Za-z]\w*", rest)
    if len(words) < MIN_WORDS:
        return ("%d word(s) beyond the commit subjects; it takes %d: say what "
                "changed, why, and how it was tested" % (len(words), MIN_WORDS))
    if not TESTED.search(rest):
        return "it names no test: say how the change was tested"
    return None


def read_body(path):
    if path == "-":
        return sys.stdin.read()
    with open(path, encoding="utf-8") as f:
        return f.read()


def gh(*args):
    p = subprocess.run(("gh", "-R", REPO) + args, capture_output=True, text=True)
    if p.returncode:
        raise ShipError("gh %s: %s" % (" ".join(args[:2]), (p.stderr or p.stdout).strip()))
    return p.stdout.strip()


def push(tree, remote, branch, force):
    args = ["git", "push", "--set-upstream" if remote == SOURCE else "--quiet"]
    if force:
        args.append("--force-with-lease")
    return subprocess.run(args + [remote, branch], cwd=tree,
                          env=dict(os.environ, **{SHIPPING: "1"})).returncode


def ship(tree, body, force=False):
    branch = git("symbolic-ref", "--quiet", "--short", "HEAD", cwd=tree, check=False)
    if not branch:
        raise ShipError("HEAD is detached: ship a branch")
    if own_rules(branch):
        raise ShipError("%s is not shipped: %s keep their own push rules"
                        % (branch, ", ".join(OWN_RULES)))
    changed = dirty(tree)
    if changed:
        raise ShipError("%d tracked file(s) changed: commit them first" % len(changed))
    fetch(tree, [b.split("/", 1)[1] for b in LANDED])
    landed = [r for r in LANDED if has(tree, r)]
    titles = subjects(tree, landed)
    if not titles:
        raise ShipError("%s has no commit off %s: nothing to ship"
                        % (branch, " and ".join(landed)))
    why = said(body, titles)
    if why:
        raise ShipError("the description is refused: %s (#387 and #388 show "
                        "the shape)" % why)
    if push(tree, SOURCE, branch, force):
        raise ShipError("the push to %s failed" % SOURCE)
    if push(tree, MIRROR, branch, force):
        print("ship: WARNING: the push to %s failed; origin has it" % MIRROR, file=sys.stderr)
    url = gh("pr", "list", "--head", branch, "--state", "open",
             "--json", "url", "--jq", ".[0].url // empty")
    if url:
        gh("pr", "edit", url, "--body", body)
    else:
        url = gh("pr", "create", "--base", BASE, "--head", branch,
                 "--title", titles[0], "--body", body).splitlines()[-1]
    print(url)
    return 0


# -- the hook ------------------------------------------------------------------


def unshipped(lines):
    """The branches the hook's stdin lines push that ship.py pushes (a
    deletion pushes nothing)."""
    out = []
    for line in lines:
        parts = line.split()
        if len(parts) != 4 or parts[1] == ZERO or not parts[2].startswith("refs/heads/"):
            continue
        branch = parts[2][len("refs/heads/"):]
        if not own_rules(branch):
            out.append(branch)
    return out


def pre_push(remote, url, lines, environ, cwd=".", err=None):
    """The hook's verdict: 0 lets the push go, 1 refuses it."""
    err = err or sys.stderr
    if not environ.get(AGENT) or environ.get(SHIPPING):
        return 0
    if remote != SOURCE and url != git("remote", "get-url", SOURCE, cwd=cwd, check=False):
        return 0
    bare = unshipped(lines)
    if not bare:
        return 0
    reason = environ.get(OVERRIDE, "").strip()
    if reason:
        log = os.path.join(stamp_dir(cwd), "overrides.log")
        os.makedirs(os.path.dirname(log), exist_ok=True)
        with open(log, "a", encoding="utf-8") as f:
            for branch in bare:
                f.write("%s\t%s\t%s\tunshipped\t%s\n" % (
                    datetime.datetime.now().isoformat(timespec="seconds"),
                    remote, branch, reason))
        print("pre-push: %s goes to %s without tools/ship.py (%s=%r, logged in %s)"
              % (", ".join(bare), remote, OVERRIDE, reason, log), file=err)
        return 0
    print("pre-push: refused: an agent ships %s with tools/ship.py, which pushes "
          "it to origin and gitlab and opens its pull request:\n\n"
          "      tools/ship.py --body <your report>\n\n"
          "  In an emergency, %s=\"why\" git push ... lets it through, logged."
          % (", ".join(bare), OVERRIDE), file=err)
    return 1


def main(argv=None, start=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["pre-push"] and len(argv) == 3:
        return pre_push(argv[1], argv[2], sys.stdin.read().splitlines(), os.environ,
                        cwd=start or ".")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--body", required=True, metavar="FILE",
                    help="the pull request's description, `-` for stdin")
    ap.add_argument("--force", action="store_true",
                    help="push with --force-with-lease (a rebased branch)")
    a = ap.parse_args(argv)
    try:
        return ship(start or os.getcwd(), read_body(a.body), a.force)
    except (ShipError, WorktreeError, OSError) as exc:
        print("ship: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
