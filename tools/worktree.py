#!/usr/bin/env python3
"""A worktree that tests and builds with no further setup, and its removal.

    tools/worktree.py new NAME [--from dev]   .claude/worktrees/NAME on branch NAME
    tools/worktree.py rm NAME [--force]       remove it and its build trees
    tools/worktree.py prune [--dry-run]       remove every worktree whose work is landed
    tools/worktree.py furthest BRANCH         print the ref BRANCH names (below)

`new` gives the worktree, beside the checkout git makes:

  * LINKED to the main checkout's (read-only toolchains, and caches whose
    entries are keyed by their inputs, so two trees cannot disagree in one):
    `.venv` (its editable install maps `runtime` to the MAIN checkout, so a
    script that does not put its own tree's root first on `sys.path` imports
    the main checkout's `runtime`); the wasm toolchain (`experiments/wasm_aot/toolchain/{dist,
    wasi-sdk}`) and the WAMR fork clone (`experiments/wasm_aot/wamr`); every
    ESP-IDF and emsdk under `firmware/*/.build/` (the web runner's build moves
    a linked emsdk to its pinned version, for every tree that shares it); the
    host caches in `.build/` named in SHARED_CACHES; the perf carts in
    `ports/p8perf`.
  * ITS OWN: every MicroPython tree the main checkout has
    (`firmware/*/.build/micropython`, `.build/unix_micropython/micropython`),
    each a local clone of the main checkout's at the same commit -- hardlinked
    objects, its submodules cloned from the main checkout's the same way, and
    the stock sources checked out. A build patches its own tree (every patcher
    is idempotent from stock) and writes its own build output, `dist/` and the
    browser bundle: nothing a build here does reaches the main checkout.
  * BUILT: the browser console (`firmware/web_runner/build.sh`, `--no-web`
    skips it), because every board image bakes the tree's own bundle; and the
    host mpy-cross (`make host-mpy-cross`, a few seconds), which compiles
    carts for the code area and which the host tests that check them need.
  * HOOKED: the repository's git hooks (`make hooks`, `core.hooksPath`
    tools/githooks) are installed when no hooks path is set, so the push
    guard and the checked-out-branch guard run in every tree.

A branch NAME means, for starting, the furthest of the local
NAME and every remote's NAME/NAME: each remote's is fetched first (quietly;
one that fails keeps its last fetch), and the one that contains all the
others is it. No remote is trusted to be current (a worktree pushes dev
without moving the main checkout's dev; a remote can stop being pushed);
when they have diverged, the local branch is it. `new` starts at dev read
that way, and `furthest` prints the ref so read (`origin/dev`, or `dev`) for
the tools that take a base from it: tools/preflight.sh diffs against it,
tools/site_local.sh builds the site's /dev/ from it.

`rm` refuses a worktree with uncommitted changes to tracked files, or with
commits landed on no copy, local or on a remote, of `--into` (default
dev) or master, unless `--force`: a tree at a release on master is landed. A commit
is landed when its patch is there (`git cherry`, so a cherry-picked landing
counts) or a commit with its subject is (a landing rebased through a
conflict). It unlinks the
links first, removes the tree with every build output in it, deletes the
branch when nothing on it is unmerged, drops the CI container's volumes for
it (tools/ci_image/run.sh), and prints the space freed.

`prune` removes every worktree `rm` would remove without `--force`, but one in
use: a running process works in it, or names it on its command line or in the
script it runs (`in_use`); or it was used in the last hours (`last_used`),
since a worker between two commands holds no process.

Run either from the main checkout or from any worktree: the main checkout is
found through git.
"""

import argparse
import glob
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))

# Linked whole: toolchains a build only reads.
TOOLCHAINS = (
    ".venv",
    "experiments/wasm_aot/toolchain/dist",
    "experiments/wasm_aot/toolchain/wasi-sdk",
    "experiments/wasm_aot/wamr",
    "ports/p8perf",
)
TOOLCHAIN_GLOBS = ("firmware/*/.build/esp-idf", "firmware/*/.build/emsdk")
# Host build caches under .build/ whose entries are keyed by what built them
# (native_build's content hash, the WAMR pin, jet_cart's key) and taken under
# a lock, so a worktree with other sources adds entries instead of
# overwriting the main checkout's.
SHARED_CACHES = ("host", "host_audio", "host_wamr", "jet", "jet_cart")
# Every board image names the digest of the tree's own browser console bundle.
WEB_BUILD = "firmware/web_runner/build.sh"
MPY_GLOBS = ("firmware/*/.build/micropython", ".build/unix_micropython/micropython")


class WorktreeError(RuntimeError):
    """A refusal, in words a person can act on."""


def git(*args, cwd=None, check=True):
    r = subprocess.run(["git"] + list(args), cwd=cwd, capture_output=True,
                       text=True)
    if check and r.returncode != 0:
        raise WorktreeError("git %s: %s" % (" ".join(args),
                                            (r.stderr or r.stdout).strip()))
    return r.stdout.strip()


def main_checkout(start=HERE):
    """The main checkout of the repository `start` is in."""
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir",
                 cwd=start)
    return os.path.dirname(os.path.realpath(common))


def worktrees_dir(main):
    return os.path.join(main, ".claude", "worktrees")


def du(path):
    """Bytes under `path`, symlinks not followed."""
    r = subprocess.run(["du", "-s", "--block-size=1", path],
                       capture_output=True, text=True)
    try:
        return int(r.stdout.split()[0])
    except (IndexError, ValueError):
        return 0


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if abs(n) < 1024 or unit == "GB":
            return "%.1f %s" % (n, unit) if unit != "B" else "%d B" % n
        n /= 1024.0


# -- what a new worktree gets --------------------------------------------------


def links(main):
    """[(relative path)] of everything a worktree links to the main checkout,
    for what the main checkout actually has."""
    out = [p for p in TOOLCHAINS if os.path.lexists(os.path.join(main, p))]
    for pat in TOOLCHAIN_GLOBS:
        out += sorted(os.path.relpath(p, main)
                      for p in glob.glob(os.path.join(main, pat)))
    out += [os.path.join(".build", c) for c in SHARED_CACHES
            if os.path.isdir(os.path.join(main, ".build", c))]
    return out


def mpy_trees(main):
    out = []
    for pat in MPY_GLOBS:
        out += sorted(os.path.relpath(p, main)
                      for p in glob.glob(os.path.join(main, pat))
                      if os.path.isdir(os.path.join(p, ".git")))
    return out


def link(main, wt, rel):
    dst = os.path.join(wt, rel)
    if os.path.lexists(dst):
        return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    os.symlink(os.path.join(main, rel), dst)


def clone_mpy(src, dst):
    """A local clone of `src` at its HEAD, stock sources checked out, its
    initialised submodules cloned from `src`'s own."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    head = git("rev-parse", "HEAD", cwd=src)
    git("clone", "-q", "--no-checkout", src, dst)
    git("checkout", "-q", "--detach", head, cwd=dst)
    for line in git("submodule", "status", cwd=src).splitlines():
        if line.startswith("-"):
            continue
        path = line.split()[1]
        names = git("config", "-f", ".gitmodules", "--get-regexp",
                    r"submodule\..*\.path", cwd=dst).splitlines()
        name = next((k[len("submodule."):-len(".path")]
                     for k, v in (n.split(None, 1) for n in names) if v == path),
                    None)
        if name is None:
            continue
        gitdir = git("rev-parse", "--absolute-git-dir",
                     cwd=os.path.join(src, path))
        git("config", "submodule.%s.url" % name, gitdir, cwd=dst)
        git("-c", "protocol.file.allow=always", "submodule", "update", "-q",
            "--init", path, cwd=dst)


UNIX_MPY = ".build/unix_micropython/micropython"


def host_mpy_cross(wt):
    """Build the tree's host mpy-cross (`make host-mpy-cross`) where its
    Makefile has the target: what was done, or None."""
    mk = os.path.join(wt, "Makefile")
    try:
        with open(mk, encoding="utf-8") as f:
            if not re.search(r"^host-mpy-cross:", f.read(), re.M):
                return None
    except OSError:
        return None
    os.makedirs(os.path.join(wt, ".build"), exist_ok=True)
    with open(os.path.join(wt, ".build", "mpy_cross_build.log"), "w") as log:
        rc = subprocess.call(["make", "-C", wt, "host-mpy-cross"], stdout=log,
                             stderr=subprocess.STDOUT)
    return "built" if rc == 0 else "BUILD FAILED, see .build/mpy_cross_build.log"


HOOKS = "tools/githooks"


def install_hooks(main, wt):
    """Point the repository's hooks at HOOKS (`make hooks`) when the tree
    has them and no hooks path is set; what was done, or None."""
    if not os.path.isdir(os.path.join(wt, HOOKS)):
        return None
    if git("config", "--get", "core.hooksPath", cwd=main, check=False):
        return None
    git("config", "core.hooksPath", HOOKS, cwd=main)
    return "core.hooksPath set to %s" % HOOKS


def cmd_new(a, main):
    wt = os.path.join(worktrees_dir(main), a.name)
    if os.path.lexists(wt):
        raise WorktreeError("%s already exists" % wt)
    if git("branch", "--list", a.name, cwd=main):
        raise WorktreeError("branch %s already exists -- pick another name, "
                            "or `git worktree add` it by hand" % a.name)
    base = furthest(main, a.base) if a.base == "dev" else a.base
    # --no-track: the branch must not push to dev by default.
    git("worktree", "add", "-q", "--no-track", "-b", a.name, wt, base,
        cwd=main)
    for rel in links(main):
        link(main, wt, rel)
    hooks = install_hooks(main, wt)
    trees = mpy_trees(main)
    for rel in trees:
        clone_mpy(os.path.join(main, rel), os.path.join(wt, rel))
    mpy_note = host_mpy_cross(wt) if UNIX_MPY in trees else None
    web = os.path.join(wt, WEB_BUILD)
    web_note = "not built (--no-web)"
    if os.path.isfile(web) and not a.no_web:
        os.makedirs(os.path.join(wt, ".build"), exist_ok=True)
        with open(os.path.join(wt, ".build", "web_build.log"), "w") as log:
            rc = subprocess.call(["bash", web], cwd=wt, stdout=log,
                                 stderr=subprocess.STDOUT)
        web_note = ("built" if rc == 0 else
                    "BUILD FAILED, see .build/web_build.log")
    sha = git("rev-parse", "--short=8", "HEAD", cwd=wt)
    print("%s  branch %s at %s (%s)" % (wt, a.name, sha, base))
    print("linked: %s" % ", ".join(links(main)))
    print("own MicroPython trees: %s" % ", ".join(
        t.split("/")[1] if t.startswith("firmware/") else "unix" for t in trees))
    if mpy_note:
        print("host mpy-cross: %s" % mpy_note)
    if os.path.isfile(web):
        print("browser console: %s" % web_note)
    if hooks:
        print("git hooks: %s" % hooks)
    print("size: %s; a board build adds its own output beside it" % human(du(wt)))
    return 0


# -- removing one --------------------------------------------------------------


def registered(main):
    """{path: branch} of every worktree git knows, the main checkout aside."""
    out, path = {}, None
    for line in git("worktree", "list", "--porcelain", cwd=main).splitlines():
        if line.startswith("worktree "):
            path = os.path.realpath(line[len("worktree "):])
            out[path] = None
        elif line.startswith("branch ") and path:
            out[path] = line[len("branch refs/heads/"):]
    out.pop(os.path.realpath(main), None)
    return out


def dirty(wt):
    """Tracked files that differ from HEAD."""
    return git("status", "--porcelain", "--untracked-files=no", cwd=wt).splitlines()


def untracked(wt):
    """Files in `wt` that git neither tracks nor ignores: a worker's scripts
    and notes, which no commit would bring back."""
    out = git("status", "--porcelain", "--untracked-files=normal", cwd=wt)
    return [l for l in out.splitlines() if l.startswith("??")]


def fetch(main, branches):
    """Fetch `branches` from every remote, all at once and quietly: a remote
    without one, or out of reach, keeps its last fetch."""
    runs = [subprocess.Popen(["git", "fetch", "--quiet", remote, b], cwd=main,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for remote in git("remote", cwd=main).split() for b in branches]
    for r in runs:
        r.wait()


def has(main, ref):
    return bool(git("rev-parse", "--verify", "--quiet", ref + "^{commit}",
                    cwd=main, check=False))


def furthest(main, branch, fetched=False):
    """The ref `branch` names (the module header): of the local branch and
    every remote's, the one that contains the others; the local branch when
    they have diverged; None when no such branch exists."""
    if not fetched:
        fetch(main, [branch])
    refs = [r for r in [branch] + ["%s/%s" % (remote, branch) for remote in
                                   git("remote", cwd=main).split()]
            if has(main, r)]
    for ref in refs:
        if all(subprocess.run(["git", "merge-base", "--is-ancestor", other, ref],
                              cwd=main, capture_output=True).returncode == 0
               for other in refs if other != ref):
            return ref
    return branch if branch in refs else (refs[0] if refs else None)


def cmd_furthest(a, main):
    ref = furthest(main, a.branch)
    if not ref:
        raise WorktreeError("no branch %s, local or on a remote" % a.branch)
    print(ref)
    return 0


def landings(main, into):
    """The refs a commit counts as landed on: every copy, local and on each
    remote, of `into` and of master, fetched together. A commit on any copy
    has landed: a local dev that diverged from the remotes' (a commit kept
    there that reached dev as a cherry-pick) must not hold back every tree
    landed since."""
    names = [into] + (["master"] if into != "master" else [])
    fetch(main, names)
    remotes = git("remote", cwd=main).split()
    return [r for n in names
            for r in [n] + ["%s/%s" % (remote, n) for remote in remotes]
            if has(main, r)]


def unmerged(wt, refs, head="HEAD"):
    """Commits at `head` (the worktree's HEAD) that are landed on none of
    `refs`: no commit on any of them carries their patch or their subject."""
    out = None
    for ref in refs:
        ahead = [ln[2:] for ln in git("cherry", ref, head, cwd=wt).splitlines()
                 if ln.startswith("+ ")]
        if ahead:
            landed = set(git("log", "--format=%s", "-n", "5000", ref,
                             cwd=wt).splitlines())
            ahead = [sha for sha in ahead
                     if git("log", "-1", "--format=%s", sha, cwd=wt) not in landed]
        out = ahead if out is None else [sha for sha in out if sha in ahead]
        if not out:
            return []
    return out or []


def named(refs):
    return " or ".join(refs)


def _script(cwd, word):
    """What a script named on a command line says, b"" for any other word."""
    path = os.path.join(cwd, os.fsdecode(word))
    try:
        if path.endswith((".sh", ".py")) and os.path.getsize(path) < 1 << 20:
            with open(path, "rb") as f:
                return f.read()
    except (OSError, ValueError):
        pass
    return b""


def in_use(wt, proc="/proc"):
    """Pids of running processes working in `wt`: their working directory is
    inside it, or their command line, or a script it names, has a path inside
    it (a measurement run from another tree with this tree's tools)."""
    pids = []
    roots = {os.path.abspath(wt).rstrip(os.sep), os.path.realpath(wt)}
    names = re.compile(b"(?:%s)(?![\\w.-])" % b"|".join(re.escape(r.encode()) for r in roots))
    for pid in os.listdir(proc) if os.path.isdir(proc) else ():
        if not pid.isdigit():
            continue
        try:
            cwd = os.path.realpath(os.readlink(os.path.join(proc, pid, "cwd")))
        except OSError:
            cwd = ""
        try:
            with open(os.path.join(proc, pid, "cmdline"), "rb") as f:
                argv = f.read().split(b"\0")
        except OSError:
            argv = []
        if any((cwd + os.sep).startswith(r + os.sep) for r in roots) or \
                any(names.search(w) or names.search(_script(cwd, w)) for w in argv):
            pids.append(int(pid))
    return pids


def last_used(wt):
    """When `wt` was last worked in, as far as it says: made, committed to or
    moved (its HEAD reflog's last entry), an image built (the build's stamp in
    dist/), a board driven or flashed (tools/board_session.py's USED)."""
    times = [0.0]
    log = os.path.join(git("rev-parse", "--absolute-git-dir", cwd=wt),
                       "logs", "HEAD")
    try:
        with open(log) as f:
            times.append(float(f.readlines()[-1].split(">", 1)[1].split()[0]))
    except (OSError, IndexError, ValueError):
        pass
    for path in glob.glob(os.path.join(wt, "dist", "*", "ota_build.json")) + [
            os.path.join(wt, ".build", "board_used")]:
        try:
            times.append(os.path.getmtime(path))
        except OSError:
            pass
    return max(times)


def blockers(wt, into):
    """Why `wt` cannot go without --force: [] when nothing holds it.
    `into` is the refs a commit counts as landed on (`landings`)."""
    why = []
    changed = dirty(wt)
    if changed:
        why.append("%d tracked file(s) changed" % len(changed))
    loose = untracked(wt)
    if loose:
        why.append("%d untracked file(s)" % len(loose))
    ahead = unmerged(wt, into)
    if ahead:
        why.append("%d commit(s) not on %s" % (len(ahead), named(into)))
    return why


def cmd_rm(a, main):
    wt = os.path.realpath(os.path.join(worktrees_dir(main), a.name))
    known = registered(main)
    if wt not in known:
        raise WorktreeError("%s is not a worktree of %s" % (wt, main))
    into = landings(main, a.into)
    why = blockers(wt, into)
    if why and not a.force:
        raise WorktreeError("%s has %s -- commit and land them, or --force"
                            % (a.name, " and ".join(why)))
    remove(main, wt, known[wt], unmerged(wt, into), into, a.name)
    return 0


def remove(main, wt, branch, ahead, into, name):
    before = du(wt)
    ci = os.path.join(wt, "tools", "ci_image", "run.sh")
    if os.path.isfile(ci) and shutil.which("docker"):
        subprocess.run([ci, "--rm-volumes"], capture_output=True)
    for rel in links(main):
        p = os.path.join(wt, rel)
        if os.path.islink(p):
            os.unlink(p)
    git("worktree", "remove", "--force", "--force", wt, cwd=main)
    if os.path.lexists(wt):
        shutil.rmtree(wt)
    note = ""
    if branch and not ahead:
        git("branch", "-D", branch, cwd=main)
        note = "; branch %s deleted" % branch
    elif branch:
        note = "; branch %s kept (%d commit(s) not on %s)" % (
            branch, len(ahead), named(into))
    print("removed %s: %s freed%s" % (name, human(before), note))


def cmd_prune(a, main):
    into = landings(main, a.into)
    home = os.path.realpath(worktrees_dir(main)) + os.sep
    kept = 0
    for wt, branch in sorted(registered(main).items()):
        if not wt.startswith(home):
            continue
        name = os.path.basename(wt)
        # The cheapest question first, and one reason is enough: comparing a
        # branch's patches with every landing takes seconds a tree, and the
        # push hook gives the whole prune 300.
        age = time.time() - last_used(wt)
        pids = [] if age < a.min_age * 60 else in_use(wt)
        if age < a.min_age * 60:
            why = ["used %d min ago" % (age // 60)]
        elif pids:
            why = ["in use by pid %s" % ", ".join(map(str, pids[:3]))]
        else:
            why = blockers(wt, into)
        if why:
            kept += 1
            print("kept %s: %s" % (name, " and ".join(why)))
        elif a.dry_run:
            print("would remove %s" % name)
        else:
            remove(main, wt, branch, [], into, name)
    if not kept and not registered(main):
        print("no worktrees")
    return 0


def parser():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("new", help="a worktree ready to test and build")
    p.add_argument("name")
    p.add_argument("--from", dest="base", default="dev",
                   help="the commit or branch it starts at (default dev, the furthest of "
                        "the local and the remotes' dev)")
    p.add_argument("--no-web", action="store_true",
                   help="skip building the browser console")
    p = sub.add_parser("rm", help="remove a worktree and its build trees")
    p.add_argument("name")
    p.add_argument("--force", action="store_true",
                   help="remove it with uncommitted or unmerged work")
    p.add_argument("--into", default="dev",
                   help="the branch its commits count as merged into, beside master")
    p = sub.add_parser("prune", help="remove every worktree whose work is landed")
    p.add_argument("--dry-run", action="store_true", help="say, remove nothing")
    p.add_argument("--into", default="dev",
                   help="the branch its commits count as merged into, beside master")
    p.add_argument("--min-age", type=int, default=240, metavar="MIN",
                   help="keep a tree last used fewer than MIN minutes ago: a "
                        "worker between commands holds no process (240)")
    p = sub.add_parser("furthest", help="print the furthest copy of a branch")
    p.add_argument("branch")
    return ap


def main(argv=None, start=HERE):
    a = parser().parse_args(argv)
    name = getattr(a, "name", "")
    if "/" in name or name.startswith("."):
        print("a worktree name is one path component", file=sys.stderr)
        return 2
    try:
        m = main_checkout(start)
        return {"new": cmd_new, "rm": cmd_rm, "prune": cmd_prune,
                "furthest": cmd_furthest}[a.cmd](a, m)
    except WorktreeError as exc:
        print(exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
