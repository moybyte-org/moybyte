#!/usr/bin/env python3
"""What dev's nightly runs: the beta, the tests alone, or nothing.

A push to dev runs no workflow (owner, 2026-11-28). Once a day
firmware-build.yml's `nightly` job runs this over a checkout of dev and acts
on the line it prints (`plan`):

  run=beta   dev moved a file an image is built from since the beta's last
             publish: dispatch firmware-build.yml on dev, whose run calls
             the host suite (ci.yml, under 3.10 too) and the browser suites
             (web-e2e.yml) and publishes `firmware-beta` only when they and
             the builds pass;
  run=tests  dev moved, but no image would change: dispatch ci.yml and
             web-e2e.yml on dev;
  run=none   dev's head is the beta's commit, or a dispatched run already
             tested it (a red beta waits for the next commit or a dispatch
             by hand rather than repeat every night).

"Moved" for the beta (`due`):

  * the beta's commit is the `commit` of the newest `<board>-source.json` on
    the release (tools/publish_firmware_release.py's `stage` writes one
    beside each board's image), so a board that failed its last build does
    not make every night publish again;
  * "a file an image is built from" is the firmware workflow's own push
    filter (`push_paths`), the one list of those trees;
  * a release with no stamp, or a commit dev's history no longer holds,
    counts as moved.

    tools/nightly.py             # prints run=beta|tests|none, why on stderr
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "firmware-build.yml")
RELEASE = "firmware-beta"


def push_paths(text):
    """The `on: push: paths:` globs of a workflow's text, in order."""
    lines = text.split("\n")
    at = lines.index("    paths:", lines.index("  push:"))
    globs = []
    for line in lines[at + 1:]:
        if not line.strip() or line.strip().startswith("#"):
            continue
        m = re.match(r'      - "([^"]+)"', line)
        if not m:
            break
        globs.append(m.group(1))
    return globs


def _pattern(glob):
    """A push filter glob as a regex: `**` crosses `/`, `*` and `?` do not."""
    out = []
    for part in re.split(r"(\*\*|\*|\?)", glob):
        out.append({"**": ".*", "*": "[^/]*", "?": "[^/]"}.get(part, re.escape(part)))
    return re.compile("".join(out))


def built_from(path, globs):
    return any(_pattern(g).fullmatch(path) for g in globs)


def last_published(stamps):
    """The commit of the newest source stamp, or None."""
    dated = [s for s in stamps if s.get("commit")]
    if not dated:
        return None
    return max(dated, key=lambda s: s.get("built", ""))["commit"]


def due(head, last, changed, globs):
    """(publish?, why). `changed` is None when `last` is not in the history."""
    if not last:
        return True, "the beta records no commit"
    if last == head:
        return False, "dev is at the beta's commit %s" % last[:9]
    if changed is None:
        return True, "the beta's commit %s is not in dev's history" % last[:9]
    hits = [p for p in changed if built_from(p, globs)]
    if not hits:
        return False, ("dev moved %s..%s by %d file(s), none an image is built from"
                       % (last[:9], head[:9], len(changed)))
    return True, ("dev moved %s..%s: %s%s" % (last[:9], head[:9], ", ".join(hits[:5]),
                                            " and %d more" % (len(hits) - 5)
                                            if len(hits) > 5 else ""))


def plan(head, last, changed, globs, ran):
    """(run, why): "beta", "tests" or "none". `ran` is the workflow names of
    the dispatched runs on dev at `head` (CI, Firmware build, ...)."""
    yes, why = due(head, last, changed, globs)
    if yes:
        if "Firmware build" in ran:
            return "none", "the beta's run of %s already ran" % head[:9]
        return "beta", why
    if last == head:
        return "none", why
    if ran & {"CI", "Firmware build"}:
        return "none", "%s; a dispatched run already tested %s" % (why, head[:9])
    return "tests", why


def _ran(head):
    """The names of the workflows a dispatch ran on dev at `head`."""
    p = subprocess.run(["gh", "run", "list", "--branch", "dev", "--event",
                        "workflow_dispatch", "--limit", "100",
                        "--json", "headSha,workflowName"],
                       capture_output=True, text=True, check=True)
    return {r["workflowName"] for r in json.loads(p.stdout) if r["headSha"] == head}


def _stamps(release):
    """Every `<board>-source.json` on the release; none if it has none."""
    with tempfile.TemporaryDirectory(prefix="nightly-") as d:
        p = subprocess.run(["gh", "release", "download", release,
                            "-p", "*-source.json", "-D", d],
                           capture_output=True, text=True)
        if p.returncode != 0:
            print("no stamps on %s: %s" % (release, p.stderr.strip()), file=sys.stderr)
            return []
        out = []
        for name in sorted(os.listdir(d)):
            try:
                with open(os.path.join(d, name), encoding="utf-8") as f:
                    out.append(json.load(f))
            except ValueError:
                pass
        return out


def _git(*args):
    return subprocess.run(["git", "-C", ROOT] + list(args), capture_output=True, text=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--release", default=RELEASE)
    args = ap.parse_args()
    head = _git("rev-parse", "HEAD").stdout.strip()
    last = last_published(_stamps(args.release))
    changed = None
    if last and _git("cat-file", "-e", last + "^{commit}").returncode == 0:
        changed = _git("diff", "--name-only", last, head).stdout.splitlines()
    with open(WORKFLOW, encoding="utf-8") as f:
        globs = push_paths(f.read())
    run, why = plan(head, last, changed, globs, _ran(head))
    print(why, file=sys.stderr)
    print("run=%s" % run)
    return 0

if __name__ == "__main__":
    sys.exit(main())
