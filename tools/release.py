#!/usr/bin/env python3
"""Cut a release: merge `dev` into `master` and bump the firmware version.

The two branches are the two OTA channels (the `release` skill,
.claude/skills/release/SKILL.md). `dev` is where work lands and where the
beta is built from; `master` is what users get -- the site's flasher
and the stable OTA channel both read the release this publishes. The merge IS
the release event, so the version bump belongs to it and not to the commit
that happened to be last on dev.

    make release-notes NAME=0.7   # first, on dev: the draft becomes the release's notes
    make release NAME=0.7         # merge dev -> master, name it, bump, commit, tag, publish
    make release NAME=0.7 NOTES="..."   # ... and say why beside the constant (else the notes' lead)
    make release NAME=0.7 PUSH=1        # ... and push (master + the tag)

It runs in a `tools/worktree.py` worktree (`tools/worktree.py new rel`),
under that tree's `.venv` python (tools/venv_guard.py: another python runs
it again under the venv's, a tree with no venv is refused), and it releases
the REMOTE branches: GitHub's (`origin`, the source's home), never a local
`dev` or `master` -- the main checkout's dev lags,
and master is checked out in the site's checkout. What it does, in order,
stopping at the first thing that looks wrong:

    1. clean tree, not the main checkout; origin fetched (it must answer),
       gitlab fetched when it answers (else compared at its last fetch);
       neither branch on gitlab, nor a local master, has commits origin's
       lacks; dev has something master does not, and holds the release's
       notes, docs/releases/<NAME>.md (tools/release_notes.py), which the
       site's What's new reads
    2. HEAD detached at origin's master, `merge --no-ff -X theirs` origin's
       dev: where master carries a commit dev already has in a newer form,
       dev's side wins, and the merged tree must then equal dev's but for
       `device/moy_ota.py` (the last release's version and name) -- any
       other file that differs stops the release, named
    3. CI's host lane (`tools/preflight.sh --no-firmware`) on the merge --
       the gate the release is entitled to, and the one that catches a stale
       derived artifact; the images build in step 5, from the bumped tree.
       Its green run stamps the merge (tools/preflight_stamp.py)
    4. FIRMWARE_VERSION -> one past the higher of master's and the merge's,
       with NOTES (or the notes' lead) as its comment, and FIRMWARE_NAME
       set to NAME when one is given; commit "release: v<NAME>" + tag
       "v<NAME>", the commit stamped as its gated merge was (the push guard
       reads it)
    5. publish: every board's image built and published to the stable
       release (tools/release_publish.py --channel stable), which is the
       moment a device somewhere is offered this build
    6. push, only when asked (PUSH=1): `HEAD:refs/heads/master` and the tag
       to origin, then to gitlab, where a failure is a warning (GitLab holds
       a private backup)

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
import datetime
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import preflight_stamp  # noqa: E402
import release_notes  # noqa: E402
import venv_guard  # noqa: E402

MOY_OTA_REL = "device/moy_ota.py"
MOY_OTA = os.path.join(ROOT, MOY_OTA_REL)
DEV = "dev"
MAIN = "master"
# The source's home (GitHub, owner 2026-12-15), and the backups a release is
# pushed to after it, whose failure is a warning.
SOURCE = "origin"
MIRRORS = ("gitlab",)
# The one file a merged tree may differ from dev's in: the last release's
# FIRMWARE_VERSION and FIRMWARE_NAME, which only master carries.
MERGE_MAY_DIFFER = (MOY_OTA_REL,)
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


def bump_text(text, notes=None, floor=None):
    """FIRMWARE_VERSION -> one past the higher of its value and `floor` in
    moy_ota.py's source. Returns (new_text, the new version).

    Kept a pure string transform so it is testable without a git tree -- the
    constant's trailing comment is release notes, so a fresh one replaces it
    when given and the old one is dropped either way (it described the version
    that is no longer current). `floor` is master's version: a merge where
    dev's side of the constant won must still count up from master's."""
    m = VERSION_RE.search(text)
    if not m:
        raise Stop("FIRMWARE_VERSION not found in %s" % MOY_OTA)
    new = max(int(m.group(2)), floor or 0) + 1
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


def version_of(text):
    m = VERSION_RE.search(text)
    if not m:
        raise Stop("FIRMWARE_VERSION not found in %s" % MOY_OTA)
    return int(m.group(2))


def behind(ref, of):
    """How many commits `of` has that `ref` lacks."""
    return int(git("rev-list", "--count", "%s..%s" % (ref, of)))


def has(ref):
    return bool(git("rev-parse", "--verify", "--quiet", ref + "^{commit}", check=False))


def preconditions():
    """Step 1. Returns (dev sha, master sha): the source remote's tips."""
    if git("rev-parse", "--path-format=absolute", "--git-dir") == \
            git("rev-parse", "--path-format=absolute", "--git-common-dir"):
        raise Stop("this is the main checkout: cut from a worktree "
                   "(`tools/worktree.py new rel`, then `make release ...` there), "
                   "where the images build and no shared branch moves")
    if git("status", "--porcelain", "--untracked-files=no"):
        raise Stop("the working tree has changes -- commit or stash them first "
                   "(a release must be exactly what is on the branch)")
    if subprocess.run(("git", "fetch", "--quiet", SOURCE), cwd=ROOT,
                      capture_output=True).returncode:
        raise Stop("cannot fetch %s: the release merges %s's dev into its master"
                   % (SOURCE, SOURCE))
    for mirror in MIRRORS:
        if subprocess.run(("git", "fetch", "--quiet", mirror), cwd=ROOT,
                          capture_output=True).returncode:
            print("note: %s is unreachable -- compared with its last fetch" % mirror)
    tips = {}
    for branch in (DEV, MAIN):
        ref = "%s/%s" % (SOURCE, branch)
        if not has(ref):
            raise Stop("no %s on %s" % (branch, SOURCE))
        tips[branch] = git("rev-parse", ref)
        for other in ["%s/%s" % (m, branch) for m in MIRRORS] + [branch]:
            if not has(other):
                continue
            extra = behind(ref, other)
            if not extra:
                continue
            if other == DEV:
                print("note: the local %s has %d commit(s) %s lacks; they are not "
                      "in this release" % (DEV, extra, ref))
                continue
            raise Stop("%s has %d commit(s) %s lacks -- bring them to %s first "
                       "(an earlier release not pushed, or work pushed only there)"
                       % (other, extra, ref, SOURCE))
    pending = behind(tips[MAIN], tips[DEV])
    if not pending:
        raise Stop("%s/%s has nothing %s/%s does not -- nothing to release"
                   % (SOURCE, DEV, SOURCE, MAIN))
    print("%d commit(s) to release: %s/%s %s into %s/%s %s"
          % (pending, SOURCE, DEV, tips[DEV][:9], SOURCE, MAIN, tips[MAIN][:9]))
    return tips[DEV], tips[MAIN]


def merge(dev, tag):
    """Step 2: `dev` merged into HEAD, dev's side winning a conflict; Stop
    unless the merged tree is dev's but for MERGE_MAY_DIFFER."""
    p = subprocess.run(("git", "merge", "--no-ff", "-X", "theirs", dev, "-m",
                        "Merge dev into master for %s" % tag),
                       cwd=ROOT, capture_output=True, text=True)
    if p.returncode:
        stuck = git("diff", "--name-only", "--diff-filter=U", check=False)
        git("merge", "--abort", check=False)
        raise Stop("the merge stopped even with dev's side winning (a file one "
                   "side deleted?):\n    %s\n%s"
                   % ("\n    ".join(stuck.split()) or "(no file named)",
                      (p.stdout + p.stderr).strip()))
    differ = [f for f in git("diff", "--name-only", dev, "HEAD").split()
              if f not in MERGE_MAY_DIFFER]
    if differ:
        raise Stop("the merged tree differs from dev's in more than %s -- master "
                   "carries work dev does not have:\n    %s\nBring it to dev "
                   "(or drop it from master) and cut again"
                   % (", ".join(MERGE_MAY_DIFFER), "\n    ".join(differ)))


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
                   "HEAD is the merge, detached, so you can look at it; no "
                   "branch has moved")


def publish():
    """Step 5: every board's image from the released tree, published to the
    stable release, under the tree's venv python (the publish imports what
    only it carries)."""
    print("building every board's image and publishing the stable release ...")
    p = subprocess.run([venv_guard.python(ROOT),
                        os.path.join(ROOT, "tools", "release_publish.py"),
                        "--channel", "stable"], cwd=ROOT)
    if p.returncode != 0:
        raise Stop("the publish failed -- the release is cut and tagged but not "
                   "published; once it is fixed, `tools/release_publish.py "
                   "--channel stable` publishes it")


def stamp_release(merged, head):
    """The release commit carries its gated merge's stamp: the commit on top
    changes MOY_OTA alone. False when the merge has none (no gate ran)."""
    gated = preflight_stamp.read(merged, cwd=ROOT)
    if gated is None:
        return False
    changed = git("diff", "--name-only", merged, head).split()
    if changed != [MOY_OTA_REL]:
        raise Stop("the release commit changes %s, not %s alone"
                   % (", ".join(changed), MOY_OTA_REL))
    flags = dict(gated.get("flags") or {}, via="release", merge=merged)
    preflight_stamp.write(head, flags, cwd=ROOT)
    return True


def push_release(tag):
    """Step 6: master and the tag to SOURCE, which must take them, then to
    each mirror, whose failure is a warning."""
    refs = ("HEAD:refs/heads/%s" % MAIN, "refs/tags/%s" % tag)
    p = subprocess.run(("git", "push", SOURCE) + refs, cwd=ROOT)
    if p.returncode:
        raise Stop("%s refused the push -- the release is cut; push it with\n\n"
                   "    git push %s %s\n" % (SOURCE, SOURCE, " ".join(refs)))
    print("pushed %s and %s to %s" % (MAIN, tag, SOURCE))
    for mirror in MIRRORS:
        if subprocess.run(("git", "push", mirror) + refs, cwd=ROOT).returncode:
            print("WARNING: %s did not take the push; when it answers:\n\n"
                  "    git push %s %s\n" % (mirror, mirror, " ".join(refs)))
        else:
            print("pushed %s and %s to %s" % (MAIN, tag, mirror))


def notes_lead(rev, name):
    """The lead of release `name`'s notes as `rev` holds them
    (tools/release_notes.py): a release has its notes before it is cut, and
    without NOTES their lead is the version constant's comment."""
    rel = "docs/releases/%s.md" % name
    p = subprocess.run(("git", "show", "%s:%s" % (rev, rel)), cwd=ROOT, text=True,
                       capture_output=True)
    if p.returncode:
        raise Stop("%s has no %s: `make release-notes NAME=%s` on dev makes it of "
                   "the draft (tools/release_notes.py)" % (rev, rel, name))
    try:
        return release_notes.parse(p.stdout, name)["lead"]
    except release_notes.NotesError as e:
        raise Stop("%s's %s" % (rev, e))


def take_draft(name, notes_dir=release_notes.NOTES_DIR):
    """docs/releases/next.md made release `name`'s notes, and an empty draft
    left: two files to read and commit on dev."""
    if not NAME_SHAPE.match(name or ""):
        raise Stop("NAME must be MAJOR.MINOR or MAJOR.MINOR.PATCH (got %r)" % name)
    draft, notes = (release_notes.path_of(n, notes_dir) for n in (release_notes.DRAFT, name))
    if os.path.exists(notes):
        raise Stop("%s is there already: move what the draft adds into it" % notes)
    try:
        with open(draft, encoding="utf-8") as f:
            text = release_notes.from_draft(f.read(), name, datetime.date.today().isoformat())
    except (OSError, release_notes.NotesError) as e:
        raise Stop("the draft makes no notes: %s" % e)
    media = [os.path.join(notes_dir, "media", n) for n in (release_notes.DRAFT, name)]
    if os.path.isdir(media[0]):
        os.rename(*media)
    for path, body in ((notes, text), (draft, release_notes.EMPTY_DRAFT)):
        with open(path, "w", encoding="utf-8") as f:
            f.write(body)
    print("%s is made of the draft, which is empty now: read it, then commit both on dev" % notes)
    return 0


def cut(name, notes, push, skip_tests, skip_publish=False):
    started = git("rev-parse", "--abbrev-ref", "HEAD")
    if started == "HEAD":
        started = git("rev-parse", "--short", "HEAD")
    if name is not None and not NAME_SHAPE.match(name):
        raise Stop("NAME must be MAJOR.MINOR or MAJOR.MINOR.PATCH (got %r) -- it "
                   "becomes the tag and the label a kid reads" % name)
    dev, master = preconditions()

    # The tag is checked BEFORE the merge (a name collision should cost
    # nothing), but the version and the fallback name are read AFTER it --
    # they are properties of the tree being released, not of master as it stands.
    tag = "v%s" % (name or "?")
    if name is not None:
        check_tag(tag, name)
        lead = notes_lead(dev, name)
        notes = notes or lead

    git("checkout", "-q", "--detach", master)
    try:
        merge(dev, tag)
        merged = git("rev-parse", "HEAD")
        gate(skip_tests)

        if name is None:
            name = read_name()
            tag = "v%s" % name
            check_tag(tag, name, "so pass NAME= ")
            lead = notes_lead("HEAD", name)
            notes = notes or lead

        floor = version_of(git("show", "%s:%s" % (master, MOY_OTA_REL)))
        with open(MOY_OTA, encoding="utf-8") as f:
            text = f.read()
        new_text, version = bump_text(text, notes, floor)
        new_text = name_text(new_text, name)
        with open(MOY_OTA, "w", encoding="utf-8") as f:
            f.write(new_text)

        git("add", MOY_OTA)
        msg = "release: %s" % tag
        if notes:
            msg += "\n\n%s" % notes.strip()
        git("commit", "-q", "-m", msg)
        git("tag", "-a", tag, "-m", msg)
        head = git("rev-parse", "HEAD")
        stamped = stamp_release(merged, head)
    except Exception:
        print("\nsomething went wrong mid-release. HEAD is left detached where it "
              "stopped so you can look; nothing is pushed, and `git checkout %s` "
              "returns to where you were." % started, file=sys.stderr)
        raise

    print("\n%s cut on %s/%s's tip %s, HEAD detached -- build %d"
          % (tag, SOURCE, MAIN, master[:9], version))
    if not stamped:
        print("note: the merge has no green preflight stamp (--no-tests), so the "
              "push guard refuses master until one is written")
    if skip_publish:
        print("NOT published (--no-publish): `tools/release_publish.py --channel "
              "stable` publishes it")
    else:
        publish()
        print("published to firmware-latest: the stable OTA offers %s now; "
              "tools/site_local.sh and tools/site_deploy_cf.sh put it on the "
              "site's flasher" % tag)
    if push:
        push_release(tag)
        return 0
    print("\nNothing has been pushed. From this tree:\n")
    for remote in (SOURCE,) + MIRRORS:
        print("    git push %s HEAD:refs/heads/%s refs/tags/%s" % (remote, MAIN, tag))
    print()
    return 0


def check_tag(tag, name, hint=""):
    """Stop when `tag` exists here or on SOURCE."""
    if git("tag", "--list", tag) or git("ls-remote", "--tags", SOURCE,
                                        "refs/tags/%s" % tag, check=False):
        raise Stop("tag %s already exists -- this release needs its own name, %s"
                   "(a pure fix release is %s.1)" % (tag, hint, name))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--name", default=os.environ.get("NAME") or None,
                    help="the release name humans read (\"0.7\"): the tag, the "
                         "update screen, the manifest label. Omit only to re-cut "
                         "under the current name, which the tag check will refuse")
    ap.add_argument("--notes", default=os.environ.get("NOTES") or None,
                    help="one line recorded beside FIRMWARE_VERSION and in the "
                         "commit -- what changed for a device owner")
    ap.add_argument("--take-notes", action="store_true",
                    help="make docs/releases/<NAME>.md of the draft, and nothing else")
    ap.add_argument("--push", action="store_true",
                    default=bool(os.environ.get("PUSH")),
                    help="push master + the tag when it all worked: to %s, "
                         "then to %s (a warning when it fails)"
                         % (SOURCE, ", ".join(MIRRORS)))
    ap.add_argument("--no-tests", action="store_true",
                    help="skip `tools/preflight.sh` (you have just run it)")
    ap.add_argument("--no-publish", action="store_true",
                    default=bool(os.environ.get("NO_PUBLISH")),
                    help="cut and tag, and build and publish nothing")
    args = ap.parse_args(argv)
    if args.take_notes:
        try:
            return take_draft(args.name)
        except Stop as exc:
            print("release-notes stopped: %s" % exc, file=sys.stderr)
            return 1
    try:
        venv_guard.ensure(ROOT, os.path.abspath(__file__),
                          sys.argv[1:] if argv is None else argv)
    except venv_guard.NoVenv as exc:
        print("\nrelease stopped: %s" % exc, file=sys.stderr)
        return 1
    try:
        return cut(args.name, args.notes, args.push, args.no_tests, args.no_publish)
    except Stop as exc:
        print("\nrelease stopped: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
