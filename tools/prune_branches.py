#!/usr/bin/env python3
"""Delete every branch whose work is on dev or master: on each remote, and here.

    tools/prune_branches.py [--dry-run] [--timeout S]

It fetches origin and gitlab (`--prune`, so a branch deleted there goes from
here too), then deletes, on each of them and in the local repository, every
branch whose tip is an ancestor of origin/dev or origin/master. It keeps:

  * master, dev and next;
  * a branch checked out in any worktree, the main checkout's among them, on
    every remote as well as here (a worker's tree still on it), as
    `tools/worktree.py prune` keeps a tree a process works in;
  * a branch with a commit on neither. `--dry-run` lists each with its count
    of such commits, how many of those are not landed by patch or subject
    either (`tools/worktree.py`'s reading of landed, which counts a
    cherry-pick or a rebase), whether origin/next holds it (queued for dev),
    and the date of its last commit.

A remote branch is deleted only at the commit fetched (`--force-with-lease`),
so one pushed again since is kept. A remote that does not answer in
`--timeout` seconds is warned of and skipped, and the run exits 0 whatever
happens: the push hook that runs it never fails for it.

`--dry-run` says what would go and what stays; a run prints what it deleted,
per remote. `.claude/settings.json`'s hook runs it after a `git push` that
names dev or master, after `tools/worktree.py prune` has removed the landed
worktrees, whose branches it then frees.
"""

import argparse
import os
import signal
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from worktree import WorktreeError, git, main_checkout, registered, unmerged  # noqa: E402

REMOTES = ("origin", "gitlab")
BASES = ("origin/dev", "origin/master")
PROTECTED = ("master", "dev", "next")
# Where a branch waits for dev: --dry-run says which kept branches it holds.
QUEUE = "origin/next"
LOCAL = "local"


def call(main, args, timeout):
    """(returncode, stdout, stderr) of git `args`, or None when it gave no
    answer in `timeout` seconds (its whole process group is killed: an ssh
    left behind would hold the pipes open)."""
    p = subprocess.Popen(["git"] + args, cwd=main, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         env=dict(os.environ, GIT_TERMINAL_PROMPT="0"),
                         start_new_session=True)
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.communicate()
        return None
    return p.returncode, out, err


def failed(r, timeout):
    """Why a `call` failed, or None when it did not."""
    if r is None:
        return "no answer in %d s" % timeout
    if r[0] != 0:
        said = (r[2] or r[1]).strip().splitlines()
        return said[-1] if said else "exit %d" % r[0]
    return None


def held(main):
    """Branches checked out in a worktree, the main checkout's among them."""
    names = {b for b in registered(main).values() if b}
    here = git("symbolic-ref", "--quiet", "--short", "HEAD", cwd=main, check=False)
    if here:
        names.add(here)
    return names


def refs(main, prefix, merged=None):
    """{branch: (sha, date)} under `prefix` (`refs/heads/`,
    `refs/remotes/origin/`), only those reachable from `merged` when given."""
    args = ["for-each-ref", "--format=%(refname)%00%(objectname)%00%(committerdate:short)"]
    if merged:
        args.append("--merged=" + merged)
    out = {}
    for line in git(*(args + [prefix]), cwd=main).splitlines():
        ref, sha, date = line.split("\0")
        name = ref[len(prefix):]
        if name != "HEAD":
            out[name] = (sha, date)
    return out


def plan(main, prefix, bases, keep):
    """(go, kept, open): the branches under `prefix` to delete as
    {name: sha}, the merged ones `keep` holds back, and the rest as
    {name: (sha, date)}."""
    every = refs(main, prefix)
    merged = set()
    for base in bases:
        merged |= set(refs(main, prefix, base))
    go = {n: every[n][0] for n in sorted(merged) if n not in keep}
    kept = sorted(merged & keep)
    rest = {n: every[n] for n in every if n not in merged}
    return go, kept, rest


def describe(main, bases, rest):
    """[(name, commits, not landed, on next, date)] of the unmerged branches,
    newest first: their commits on neither base, how many of those no commit
    on either carries the patch or subject of, and whether origin/next holds
    the branch (queued for dev)."""
    queue = QUEUE if git("rev-parse", "--verify", "--quiet", QUEUE + "^{commit}",
                         cwd=main, check=False) else None

    def one(item):
        name, (sha, date) = item
        count = int(git("rev-list", "--count", sha, "--not", *bases, cwd=main))
        queued = bool(queue) and subprocess.run(
            ["git", "merge-base", "--is-ancestor", sha, queue], cwd=main,
            capture_output=True).returncode == 0
        return name, count, len(unmerged(main, list(bases), sha)), queued, date
    with ThreadPoolExecutor(8) as pool:
        rows = list(pool.map(one, sorted(rest.items())))
    return sorted(rows, key=lambda r: (r[4], r[0]), reverse=True)


def delete_remote(main, remote, go, timeout):
    """Delete `go` ({name: sha}) on `remote`, each only at its sha:
    ([deleted], {name: why refused}), or a string saying why nothing was."""
    r = call(main, ["push", "--porcelain"]
             + ["--force-with-lease=refs/heads/%s:%s" % (n, sha) for n, sha in go.items()]
             + [remote] + [":refs/heads/%s" % n for n in go], timeout)
    if r is None:
        return failed(r, timeout)
    deleted, refused = [], {}
    for line in r[1].splitlines():
        parts = line.split("\t")
        if len(parts) < 3 or ":refs/heads/" not in parts[1]:
            continue
        name = parts[1].split(":refs/heads/", 1)[1]
        if parts[0] == "-":
            deleted.append(name)
        else:
            refused[name] = parts[2]
    if not deleted and not refused:
        return failed(r, timeout) or "no answer"
    return sorted(deleted), refused


def delete_local(main, go):
    git("branch", "-D", *go, cwd=main, check=False)
    left = set(refs(main, "refs/heads/"))
    return [n for n in go if n not in left], {n: "still here" for n in go if n in left}


def listing(title, names):
    print(title)
    for n in names:
        print("  " + n)


def prune(main, a):
    remotes = [r for r in REMOTES if r in git("remote", cwd=main).split()]
    with ThreadPoolExecutor(max(1, len(remotes))) as pool:
        fetched = dict(zip(remotes, pool.map(
            lambda r: failed(call(main, ["fetch", "--prune", "--quiet", r], a.timeout),
                             a.timeout), remotes)))
    for remote, why in fetched.items():
        if why:
            print("%s: WARNING: fetch failed (%s); skipped" % (remote, why))
    bases = [b for b in BASES
             if git("rev-parse", "--verify", "--quiet", b + "^{commit}",
                    cwd=main, check=False)]
    if not bases:
        print("WARNING: none of %s exists here; nothing pruned" % ", ".join(BASES))
        return 0
    keep = set(PROTECTED) | held(main)
    scopes = [(r, "refs/remotes/%s/" % r) for r in remotes if not fetched[r]]
    scopes.append((LOCAL, "refs/heads/"))
    neither = "commits on neither %s" % " nor ".join(bases)
    kept_open = 0
    for scope, prefix in scopes:
        go, kept, rest = plan(main, prefix, bases, keep)
        kept_open += len(rest)
        if a.dry_run:
            listing("%s: would delete %d" % (scope, len(go)), go)
            if kept:
                print("%s: keeps %d merged, protected or checked out: %s"
                      % (scope, len(kept), ", ".join(kept)))
            print("%s: keeps %d with %s" % (scope, len(rest), neither))
            rows = describe(main, bases, rest)
            if rows:
                width = max(len(r[0]) for r in rows)
                print("  %-*s  commits  not landed  on next  last" % (width, "branch"))
                for name, count, left, queued, date in rows:
                    print("  %-*s  %7d  %10d  %7s  %s" % (width, name, count, left,
                                                          "yes" if queued else "", date))
            continue
        if not go:
            print("%s: deleted none" % scope)
            continue
        got = delete_local(main, go) if scope == LOCAL else \
            delete_remote(main, scope, go, a.timeout)
        if isinstance(got, str):
            print("%s: WARNING: delete failed (%s); skipped" % (scope, got))
            continue
        deleted, refused = got
        listing("%s: deleted %d" % (scope, len(deleted)), deleted)
        for name, why in sorted(refused.items()):
            print("%s: kept %s (%s)" % (scope, name, why))
    if not a.dry_run and kept_open:
        print("kept %d branch(es) with %s (--dry-run lists them)" % (kept_open, neither))
    return 0


def parser():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true",
                    help="say what would go and what stays, delete nothing")
    ap.add_argument("--timeout", type=int, default=60, metavar="S",
                    help="skip a remote that gives no answer in S seconds (60)")
    return ap


def main(argv=None, start=HERE):
    a = parser().parse_args(argv)
    try:
        return prune(main_checkout(start), a)
    except (WorktreeError, OSError, ValueError) as exc:
        print("prune_branches: WARNING: %s" % exc, file=sys.stderr)
        return 0


if __name__ == "__main__":
    sys.exit(main())
