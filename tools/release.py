#!/usr/bin/env python3
"""Cut a release: merge `dev` into `master` and bump the firmware version.

The two branches are the two OTA channels (the `release` skill,
.claude/skills/release/SKILL.md). `dev` is where work lands and where the
nightly beta is built from; `master` is what users get -- the site's flasher
and the stable OTA channel both read the release this publishes. The merge IS
the release event, so the version bump belongs to it and not to the commit
that happened to be last on dev.

    make release NAME=0.7         # merge dev -> master, name it, bump, commit, tag, publish
    make release NAME=0.7 NOTES="..."   # ... and record why, beside the constant
    make release NAME=0.7 PUSH=1        # ... and push (master + the tag)

What it does, in order, stopping at the first thing that looks wrong:

    1. clean tree, and `dev` and `master` not behind origin (origin may be
       unreachable: the branches are then compared with the last fetch)
    2. checkout master, `merge --no-ff dev`
    3. CI's host lane (`tools/preflight.sh --no-firmware`) on the merge --
       the gate the release is entitled to, and the one that catches a stale
       derived artifact; the images build in step 5, from the bumped tree
    4. FIRMWARE_VERSION N -> N+1 in moy_ota.py, with NOTES as its comment,
       and FIRMWARE_NAME set to NAME when one is given; commit
       "release: v<NAME>" + tag "v<NAME>"
    5. publish: every board's image built and published to the stable
       release (tools/release_publish.py --channel stable), which is the
       moment a device somewhere is offered this build
    6. push master and the tag, only when asked (PUSH=1): GitHub holds the
       source, not the release, so the push can wait for a reachable origin

Run it from a worktree on master (tools/worktree.py new rel): the images
build there.

Two numbers, and only one of them is for people. FIRMWARE_VERSION is a
monotonic int the device compares with `>` -- it is signed as an int, and betas
stamp a build epoch into it, so it can never carry a dotted name. FIRMWARE_NAME
is what a human calls the release ("0.6"): the tag, the update screen, the
manifest label. MAJOR.MINOR, a third component only for a pure fix release.

The tag is the NAME, not the counter, because that is what someone scanning the
repo's tags is looking for -- and it is why NAME is required whenever the
current one would collide: releasing twice under one name is the mistake this
catches.
"""

import argparse
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOY_OTA = os.path.join(ROOT, "device", "moy_ota.py")
DEV = "dev"
MAIN = "master"
VERSION_RE = re.compile(r"^(FIRMWARE_VERSION\s*=\s*)(\d+)(.*)$", re.MULTILINE)
NAME_RE = re.compile(r'^(FIRMWARE_NAME\s*=\s*)"([^"]*)"(.*)$', re.MULTILINE)
# MAJOR.MINOR[.PATCH] -- the shape the docs promise, checked here so a typo
# ("0,6", "v0.6") cannot become a tag and a manifest label.
NAME_SHAPE = re.compile(r"^\d+\.\d+(\.\d+)?$")


class Stop(Exception):
    """A precondition failed; the message is for the human, not a traceback."""


def git(*args, capture=True, check=True):
    p = subprocess.run(("git",) + args, cwd=ROOT, text=True,
                       capture_output=capture)
    if check and p.returncode != 0:
        raise Stop("git %s failed:\n%s" % (" ".join(args),
                                           (p.stderr or p.stdout or "").strip()))
    return (p.stdout or "").strip()


def bump_text(text, notes=None):
    """FIRMWARE_VERSION N -> N+1 in moy_ota.py's source. Returns (new_text, N+1).

    Kept a pure string transform so it is testable without a git tree -- the
    constant's trailing comment is release notes, so a fresh one replaces it
    when given and the old one is dropped either way (it described the version
    that is no longer current)."""
    m = VERSION_RE.search(text)
    if not m:
        raise Stop("FIRMWARE_VERSION not found in %s" % MOY_OTA)
    new = int(m.group(2)) + 1
    comment = "            # v%d" % new
    if notes:
        comment += ": " + notes.strip()
    line = "%s%d%s" % (m.group(1), new, comment)
    # The constant's comment can run over following lines (indented, code-free);
    # they describe the version that just stopped being current, so they go with
    # the comment they belong to. What must NOT be lost is standing guidance --
    # "bump on every release" and friends live in the block comment ABOVE the
    # constant, which this never touches.
    start, end = m.start(), m.end()
    tail = re.sub(r"\A(\n[ \t]+#[^\n]*)+", "", text[end:])
    return text[:start] + line + tail, new


def name_text(text, name):
    """FIRMWARE_NAME -> `name` in moy_ota.py's source. A pure transform, like
    bump_text, so the rename is testable without a git tree."""
    m = NAME_RE.search(text)
    if not m:
        raise Stop("FIRMWARE_NAME not found in %s" % MOY_OTA)
    return text[:m.start()] + '%s"%s"%s' % (m.group(1), name, m.group(3)) + text[m.end():]


def read_version():
    with open(MOY_OTA, encoding="utf-8") as f:
        text = f.read()
    m = VERSION_RE.search(text)
    if not m:
        raise Stop("FIRMWARE_VERSION not found in %s" % MOY_OTA)
    return int(m.group(2))


def read_name():
    with open(MOY_OTA, encoding="utf-8") as f:
        m = NAME_RE.search(f.read())
    if not m:
        raise Stop("FIRMWARE_NAME not found in %s" % MOY_OTA)
    return m.group(2)


def preconditions(skip_tests):
    if git("status", "--porcelain"):
        raise Stop("the working tree has changes -- commit or stash them first "
                   "(a release must be exactly what is on the branch)")
    if subprocess.run(("git", "fetch", "origin"), cwd=ROOT, capture_output=True).returncode:
        print("note: origin is unreachable -- the branches are compared with its last fetch")
    for branch in (DEV, MAIN):
        if not git("rev-parse", "--verify", "--quiet", branch, check=False):
            raise Stop("no local `%s` branch" % branch)
        remote = "origin/" + branch
        if not git("rev-parse", "--verify", "--quiet", remote, check=False):
            print("note: %s has no upstream yet" % branch)
            continue
        ahead, behind = git("rev-list", "--left-right", "--count",
                            "%s...%s" % (branch, remote)).split()
        if int(behind):
            raise Stop("%s is %s commit(s) behind %s -- pull first"
                       % (branch, behind, remote))
        if branch == MAIN and int(ahead):
            print("note: %s is %s commit(s) ahead of origin -- an earlier release "
                  "not pushed yet; PUSH=1 pushes them with this one" % (branch, ahead))
    pending = git("rev-list", "--count", "%s..%s" % (MAIN, DEV))
    if pending == "0":
        raise Stop("%s has nothing %s does not -- nothing to release"
                   % (DEV, MAIN))
    print("%s commit(s) to release" % pending)


def gate(skip_tests):
    """CI's host lane, run on the MERGED tree -- the thing being released.

    `tools/preflight.sh`, not `make test`. The steps preflight adds over the
    suite are the ones that compare a DERIVED ARTIFACT against the sources it
    was built from -- the browser console's pack, the desktop MicroPython, the docs'
    paths -- and a release is precisely the moment a stale artifact escapes
    onto a device. Its own header carries the argument and the ORDER.

    It runs on the merge because the merge is the tree being released. The
    checks used to run in preconditions(), before it, which tested whichever
    branch you happened to be standing on and never the combination. That was
    harmless while master only ever moved by being merged into; it stopped
    being harmless the first time master carried commits of its own (a
    pyproject change, as it happens -- exactly the kind that can only break in
    combination)."""
    if skip_tests:
        print("SKIPPING the release gate (--no-tests)")
        return
    print("running CI's host lane on the merged tree (tools/preflight.sh --no-firmware) ...")
    p = subprocess.run([os.path.join(ROOT, "tools", "preflight.sh"), "--no-firmware"], cwd=ROOT)
    if p.returncode != 0:
        raise Stop("preflight failed ON THE MERGE -- that is the release gate. "
                   "The merge commit is still there so you can look at it; "
                   "`git reset --hard origin/master` undoes it")


def publish():
    """Step 5: every board's image from the released tree, published to the
    stable release."""
    print("building every board's image and publishing the stable release ...")
    p = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "release_publish.py"),
                        "--channel", "stable"], cwd=ROOT)
    if p.returncode != 0:
        raise Stop("the publish failed -- the release is cut and tagged but not "
                   "published; once it is fixed, `tools/release_publish.py "
                   "--channel stable` publishes it")


def cut(name, notes, push, skip_tests, skip_publish=False):
    started = git("rev-parse", "--abbrev-ref", "HEAD")
    if name is not None and not NAME_SHAPE.match(name):
        raise Stop("NAME must be MAJOR.MINOR or MAJOR.MINOR.PATCH (got %r) -- it "
                   "becomes the tag and the label a kid reads" % name)
    preconditions(skip_tests)

    # The tag is checked BEFORE touching master (a name collision should cost
    # nothing), but the version and the fallback name are read AFTER the merge --
    # they are properties of the tree being released, not of master as it stands.
    if name is not None:
        tag = "v%s" % name
        if git("tag", "--list", tag):
            raise Stop("tag %s already exists -- this release needs its own name "
                       "(a pure fix release is %s.1)" % (tag, name))

    git("checkout", MAIN)
    try:
        git("merge", "--no-ff", DEV, "-m", "Merge dev into master for %s" % tag)
        gate(skip_tests)

        version = read_version() + 1
        name = name or read_name()
        tag = "v%s" % name
        if git("tag", "--list", tag):
            raise Stop("tag %s already exists -- this release needs its own name, "
                       "so pass NAME= (a pure fix release is %s.1)" % (tag, name))

        with open(MOY_OTA, encoding="utf-8") as f:
            text = f.read()
        new_text, bumped = bump_text(text, notes)
        assert bumped == version
        new_text = name_text(new_text, name)
        with open(MOY_OTA, "w", encoding="utf-8") as f:
            f.write(new_text)

        git("add", MOY_OTA)
        msg = "release: %s" % tag
        if notes:
            msg += "\n\n%s" % notes.strip()
        git("commit", "-m", msg)
        git("tag", "-a", tag, "-m", msg)
    except Exception:
        print("\nsomething went wrong mid-release. `master` is left as it is so "
              "you can look; `git merge --abort` or `git reset --hard "
              "origin/master` undoes it.", file=sys.stderr)
        raise

    print("\n%s cut on %s (was on %s) -- build %d" % (tag, MAIN, started, version))
    if skip_publish:
        print("NOT published (--no-publish): `tools/release_publish.py --channel "
              "stable` publishes it")
    else:
        publish()
        print("published to firmware-latest: the stable OTA offers %s now; "
              "tools/site_local.sh and tools/site_deploy_cf.sh put it on the "
              "site's flasher" % tag)
    if push:
        git("push", "origin", MAIN, capture=False)
        git("push", "origin", tag, capture=False)
        print("pushed %s and %s" % (MAIN, tag))
        return 0
    print("\nNothing has been pushed. When origin is reachable:\n\n"
          "    git push origin %s %s\n" % (MAIN, tag))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--name", default=os.environ.get("NAME") or None,
                    help="the release name humans read (\"0.7\"): the tag, the "
                         "update screen, the manifest label. Omit only to re-cut "
                         "under the current name, which the tag check will refuse")
    ap.add_argument("--notes", default=os.environ.get("NOTES") or None,
                    help="one line recorded beside FIRMWARE_VERSION and in the "
                         "commit -- what changed for a device owner")
    ap.add_argument("--push", action="store_true",
                    default=bool(os.environ.get("PUSH")),
                    help="push master + the tag when it all worked")
    ap.add_argument("--no-tests", action="store_true",
                    help="skip `tools/preflight.sh` (you have just run it)")
    ap.add_argument("--no-publish", action="store_true",
                    default=bool(os.environ.get("NO_PUBLISH")),
                    help="cut and tag, and build and publish nothing")
    args = ap.parse_args(argv)
    try:
        return cut(args.name, args.notes, args.push, args.no_tests, args.no_publish)
    except Stop as exc:
        print("\nrelease stopped: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
