#!/usr/bin/env python3
"""Green preflight stamps, and the push guard that reads them.

`tools/preflight.sh` is the only gate for `dev`, `next` and `master`
(CLAUDE.md), so a push of one of them carries a commit preflight passed.
A green preflight on a tree with no tracked change writes a stamp for the
commit it checked, with the lanes it ran:

    <git common dir>/moybyte-preflight/<sha>     {"sha", "date", "flags"}

under the common dir so every worktree of the repository reads the same
stamps. The `pre-push` hook (tools/githooks/pre-push) refuses a push of a
guarded branch to a guarded remote unless the commit pushed has a stamp,
and names the command that writes one. `MOYBYTE_PUSH_UNCHECKED="why"` lets
one push through, said on the terminal and appended to `overrides.log`
beside the stamps.

`tools/release.py` stamps its release commit: preflight passed the merge,
and the commit on top changes `device/moy_ota.py`'s version and name only.

    preflight_stamp.py write SHA [KEY=VALUE ...]   # preflight's green end
    preflight_stamp.py check SHA                   # 0 when stamped
    preflight_stamp.py pre-push REMOTE URL < refs  # the hook
"""

import argparse
import datetime
import json
import os
import subprocess
import sys

GUARDED_BRANCHES = ("dev", "next", "master")
GUARDED_REMOTES = ("gitlab", "origin")
OVERRIDE = "MOYBYTE_PUSH_UNCHECKED"
ZERO = "0" * 40


def git(cwd, *args):
    p = subprocess.run(("git",) + args, cwd=cwd, capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else None


def stamp_dir(cwd="."):
    common = git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if not common:
        raise SystemExit("preflight_stamp: %s is no git checkout" % cwd)
    return os.path.join(common, "moybyte-preflight")


def write(sha, flags, cwd="."):
    """Stamp `sha` green with `flags` (the lanes that ran)."""
    folder = stamp_dir(cwd)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, sha)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"sha": sha, "flags": flags,
                   "date": datetime.datetime.now().isoformat(timespec="seconds")},
                  f, sort_keys=True)
        f.write("\n")
    os.replace(path + ".tmp", path)
    return path


def read(sha, cwd="."):
    """The stamp of `sha` (a full sha), or None."""
    try:
        with open(os.path.join(stamp_dir(cwd), sha), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def guarded_remote(remote, url, cwd="."):
    """Whether a push to `remote` (a name, or a URL given as one) is
    guarded: it is gitlab or origin, or names the same URL as one of them."""
    if remote in GUARDED_REMOTES:
        return True
    urls = {git(cwd, "remote", "get-url", r) for r in GUARDED_REMOTES}
    return bool({remote, url} & (urls - {None}))


def guarded_updates(lines):
    """[(branch, sha)] of the pre-push hook's stdin lines that move a
    guarded branch (a deletion moves nothing to check)."""
    out = []
    for line in lines:
        parts = line.split()
        if len(parts) != 4:
            continue
        _, sha, remote_ref, _ = parts
        if sha == ZERO or not remote_ref.startswith("refs/heads/"):
            continue
        branch = remote_ref[len("refs/heads/"):]
        if branch in GUARDED_BRANCHES:
            out.append((branch, sha))
    return out


def pre_push(remote, url, lines, environ, cwd=".", err=sys.stderr):
    """The hook's verdict: 0 lets the push go, 1 refuses it."""
    updates = guarded_updates(lines)
    if not updates or not guarded_remote(remote, url, cwd):
        return 0
    bare = [(b, sha) for b, sha in updates if read(sha, cwd) is None]
    if not bare:
        return 0
    reason = environ.get(OVERRIDE, "").strip()
    if reason:
        log = os.path.join(stamp_dir(cwd), "overrides.log")
        os.makedirs(os.path.dirname(log), exist_ok=True)
        with open(log, "a", encoding="utf-8") as f:
            for branch, sha in bare:
                f.write("%s\t%s\t%s\t%s\t%s\n" % (
                    datetime.datetime.now().isoformat(timespec="seconds"),
                    remote, branch, sha, reason))
        for branch, sha in bare:
            print("pre-push: %s %s goes to %s WITHOUT a green preflight (%s=%r, "
                  "logged in %s)" % (branch, sha[:9], remote, OVERRIDE, reason, log),
                  file=err)
        return 0
    for branch, sha in bare:
        print("pre-push: refused: %s %s has no green preflight stamp, and %s "
              "takes only checked commits." % (branch, sha[:9], remote), file=err)
    print("  Run the gate at that commit (a worktree whose HEAD is it, no tracked "
          "change):\n\n      tools/preflight.sh\n\n  then push again. In an "
          "emergency, %s=\"why\" git push ... lets it through, logged."
          % OVERRIDE, file=err)
    return 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__.split("\n\n", 1)[1])
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("write", help="stamp SHA green (preflight's green end)")
    w.add_argument("sha")
    w.add_argument("flags", nargs="*", metavar="KEY=VALUE")
    c = sub.add_parser("check", help="exit 0 when SHA has a stamp")
    c.add_argument("sha")
    p = sub.add_parser("pre-push", help="the hook: git's arguments, refs on stdin")
    p.add_argument("remote")
    p.add_argument("url")
    a = ap.parse_args(argv)
    if a.cmd == "write":
        flags = dict(kv.split("=", 1) for kv in a.flags)
        print("preflight: stamped %s green (%s)" % (a.sha[:9], write(a.sha, flags)))
        return 0
    if a.cmd == "check":
        sha = git(".", "rev-parse", "--verify", "--quiet", a.sha + "^{commit}") or a.sha
        stamp = read(sha)
        print(json.dumps(stamp) if stamp else "no stamp for %s" % sha)
        return 0 if stamp else 1
    return pre_push(a.remote, a.url, sys.stdin.read().splitlines(), os.environ)


if __name__ == "__main__":
    sys.exit(main())
