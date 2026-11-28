#!/usr/bin/env python3
"""Whether the nightly beta has anything to publish: has dev moved?

The beta (`firmware-beta`) publishes once a day, not on every push to dev
(owner, 2026-11-28): firmware-build.yml's `nightly` job runs this over a
checkout of dev and, when it prints `due=true`, dispatches the workflow on
dev, which builds and publishes. Dev has moved when a file an image is built
from differs between dev's head and the commit the beta last published:

  * that commit is the `commit` of the newest `<board>-source.json` on the
    release (tools/publish_firmware_release.py's `stage` writes one beside
    each board's image), so a board that failed its last build does not make
    every night publish again;
  * "a file an image is built from" is the firmware workflow's own push
    filter (`push_paths`), the one list of those trees, so a docs-only day
    publishes nothing, as a docs-only push builds nothing;
  * a release with no stamp, or a commit dev's history no longer holds,
    counts as moved.

    tools/beta_due.py            # prints due=true|false, the reason on stderr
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


def _stamps(release):
    """Every `<board>-source.json` on the release; none if it has none."""
    with tempfile.TemporaryDirectory(prefix="beta-due-") as d:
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
    yes, why = due(head, last, changed, globs)
    print(why, file=sys.stderr)
    print("due=%s" % ("true" if yes else "false"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
