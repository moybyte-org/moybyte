#!/usr/bin/env python3
"""Green preflight stamps, and the push guard that reads them.

`tools/preflight.sh` is the gate before every push of `dev` and `master`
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

A stamp is also said on GitHub, as a `preflight` success status on the
commit, when origin is a GitHub repository: best-effort, so no `gh`, no
network or a refusal is a warning, never a failure. GitHub takes a status only
for a commit it has, and preflight runs before the push, so the stamp tries
once and the pre-push hook leaves a detached `status SHA --wait` behind, which
posts it once the push has landed.

A step that fails is kept there too, a line each in `failed.jsonl`: {"sha",
"dirty" (tracked changes), "date", "step", "failed" (its tests' ids), "said"
(the last lines of one that named none), "output" (the file beside it with all
the step said, the newest OUTPUTS kept)}. `failed` prints the step's failed
tests ahead of the end of its output, which a long assertion fills, and that
file's path.

`tools/release.py` stamps its release commit: preflight passed the merge,
and the commit on top changes `device/moy_ota.py`'s version and name only.

    preflight_stamp.py write SHA [KEY=VALUE ...]   # preflight's green end
    preflight_stamp.py check SHA                   # 0 when stamped
    preflight_stamp.py failed STEP OUTPUT          # a failed step's names
    preflight_stamp.py status SHA [--wait]         # the GitHub status
    preflight_stamp.py pre-push REMOTE URL < refs  # the hook
"""

import argparse
import datetime
import glob
import json
import os
import re
import subprocess
import sys
import time

GUARDED_BRANCHES = ("dev", "master")
GUARDED_REMOTES = ("origin", "gitlab")
OVERRIDE = "MOYBYTE_PUSH_UNCHECKED"
# The remote whose GitHub repository a stamp is said on, as a commit status.
STATUS_REMOTE = "origin"
STATUS_CONTEXT = "preflight"
LATER = "later"
GITHUB_URL = re.compile(r"github\.com[:/]+([\w.-]+/[\w.-]+?)(?:\.git)?/*$")
ZERO = "0" * 40
# pytest's summary line of a test that failed or could not start: its id,
# whose parameters may hold spaces, up to the " - " ahead of the reason.
FAILED_TEST = re.compile(r"^(?:FAILED|ERROR) (tests/.+?)(?: - .*)?$")
FAILED_SHOWN = 40
TAIL = 25
OUTPUTS = 60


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


def failed(step, output, cwd=".", out=None):
    """Say why `step` failed, from its `output`: its failed tests, then the
    end of the rest; and keep the tests' ids with the commit and the whole
    output in a file of its own. Returns the record."""
    out = out or sys.stdout
    lines = output.splitlines()
    named = [ln for ln in lines if FAILED_TEST.match(ln)]
    rest = [ln for ln in lines if ln not in set(named)]
    shown = named[:FAILED_SHOWN]
    if len(named) > len(shown):
        shown.append("... and %d more" % (len(named) - len(shown)))
    for ln in shown + rest[-TAIL:]:
        print("   | " + ln, file=out)
    now, sha = datetime.datetime.now(), git(cwd, "rev-parse", "HEAD")
    folder = stamp_dir(cwd)
    os.makedirs(folder, exist_ok=True)
    whole = os.path.join(folder, "failed-%s-%s-%s.txt" % (
        now.strftime("%Y%m%d-%H%M%S"), (sha or "none")[:9],
        re.sub(r"[^a-z0-9]+", "-", step.lower()).strip("-")))
    with open(whole, "w", encoding="utf-8") as f:
        f.write(output)
    for old in sorted(glob.glob(os.path.join(glob.escape(folder), "failed-*.txt")))[:-OUTPUTS]:
        os.remove(old)
    print("   all of it: " + whole, file=out)
    out.flush()
    rec = {"sha": sha,
           "dirty": bool(git(cwd, "status", "--porcelain", "--untracked-files=no")),
           "date": now.isoformat(timespec="seconds"), "step": step,
           "failed": [FAILED_TEST.match(ln).group(1) for ln in named],
           "output": os.path.basename(whole)}
    if not named:
        rec["said"] = rest[-5:]
    with open(os.path.join(folder, "failed.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")
    return rec


def github_repo(url):
    """`owner/name` of a GitHub remote URL, or None for any other."""
    m = GITHUB_URL.search(url or "")
    return m.group(1) if m else None


def post_status(sha, cwd=".", run=subprocess.run, err=None):
    """Say `sha`'s stamp on GitHub: a `preflight` success status on the
    commit in origin's repository. True when GitHub took it; LATER when
    GitHub has no such commit yet; None when origin is no GitHub repository;
    False, with a warning, when `gh` or the network failed."""
    err = err or sys.stderr
    repo = github_repo(git(cwd, "remote", "get-url", STATUS_REMOTE))
    if repo is None:
        return None
    cmd = ["gh", "api", "-X", "POST", "repos/%s/statuses/%s" % (repo, sha),
           "-f", "state=success", "-f", "context=" + STATUS_CONTEXT,
           "-f", "description=tools/preflight.sh passed"]
    try:
        p = run(cmd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print("preflight: WARNING: no `%s` status on GitHub for %s (%s)"
              % (STATUS_CONTEXT, sha[:9], exc), file=err)
        return False
    if p.returncode == 0:
        print("preflight: GitHub shows %s `%s` green" % (sha[:9], STATUS_CONTEXT), file=err)
        return True
    why = (p.stderr or p.stdout or "").strip().splitlines()
    if any("No commit found" in line for line in why):
        return LATER
    print("preflight: WARNING: no `%s` status on GitHub for %s (%s)"
          % (STATUS_CONTEXT, sha[:9], why[-1] if why else "gh failed"), file=err)
    return False


def post_status_when_pushed(sha, cwd=".", tries=20, pause=6, run=subprocess.run,
                            sleep=time.sleep, err=None):
    """post_status, again every `pause` seconds while GitHub has no such
    commit yet: what the pre-push hook leaves behind, since the push it
    precedes is what gives GitHub the commit."""
    for _ in range(tries):
        got = post_status(sha, cwd, run, err)
        if got != LATER:
            return got
        sleep(pause)
    print("preflight: WARNING: GitHub never showed %s; no `%s` status posted"
          % (sha[:9], STATUS_CONTEXT), file=err or sys.stderr)
    return False


def spawn_status(sha, cwd="."):
    """Leave `status SHA --wait` running past the hook, detached."""
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "status", sha, "--wait"],
                     cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def stamped_pushes(lines, cwd="."):
    """The shas of the hook's branch updates that carry a stamp."""
    out = []
    for line in lines:
        parts = line.split()
        if (len(parts) == 4 and parts[1] != ZERO and parts[2].startswith("refs/heads/")
                and read(parts[1], cwd) is not None and parts[1] not in out):
            out.append(parts[1])
    return out


def guarded_remote(remote, url, cwd="."):
    """Whether a push to `remote` (a name, or a URL given as one) is
    guarded: it is origin or gitlab, or names the same URL as one of them."""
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


def pre_push(remote, url, lines, environ, cwd=".", err=sys.stderr, spawn=spawn_status):
    """The hook's verdict: 0 lets the push go, 1 refuses it. A push that goes
    to origin's GitHub repository leaves a status poster behind for each
    stamped commit it carries."""
    verdict = _verdict(remote, url, lines, environ, cwd, err)
    if verdict == 0 and github_repo(url) is not None and \
            github_repo(url) == github_repo(git(cwd, "remote", "get-url", STATUS_REMOTE)):
        for sha in stamped_pushes(lines, cwd):
            spawn(sha, cwd)
    return verdict


def _verdict(remote, url, lines, environ, cwd, err):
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
    x = sub.add_parser("failed", help="say and keep what a failed step's output names")
    x.add_argument("step")
    x.add_argument("output", help="the file its output is in")
    t = sub.add_parser("status", help="say SHA's stamp on GitHub (best-effort)")
    t.add_argument("sha")
    t.add_argument("--wait", action="store_true",
                   help="retry while GitHub has no such commit yet (after a push)")
    p = sub.add_parser("pre-push", help="the hook: git's arguments, refs on stdin")
    p.add_argument("remote")
    p.add_argument("url")
    a = ap.parse_args(argv)
    if a.cmd == "write":
        flags = dict(kv.split("=", 1) for kv in a.flags)
        print("preflight: stamped %s green (%s)" % (a.sha[:9], write(a.sha, flags)))
        if post_status(a.sha) == LATER:
            print("preflight: the push to origin posts its GitHub status")
        return 0
    if a.cmd == "failed":
        with open(a.output, encoding="utf-8", errors="replace") as f:
            failed(a.step, f.read())
        return 0
    if a.cmd == "status":
        if read(a.sha) is None:
            print("no stamp for %s" % a.sha, file=sys.stderr)
            return 1
        (post_status_when_pushed if a.wait else post_status)(a.sha)
        return 0
    if a.cmd == "check":
        sha = git(".", "rev-parse", "--verify", "--quiet", a.sha + "^{commit}") or a.sha
        stamp = read(sha)
        print(json.dumps(stamp) if stamp else "no stamp for %s" % sha)
        return 0 if stamp else 1
    return pre_push(a.remote, a.url, sys.stdin.read().splitlines(), os.environ)


if __name__ == "__main__":
    sys.exit(main())
