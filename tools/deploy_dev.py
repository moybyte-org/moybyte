#!/usr/bin/env python3
"""Deploy os.moybyte.com/dev/ and the beta firmware from one dev commit.

Dev is published as the beta (channel `unstable`, the release
`firmware-beta`), and the dev site's flasher and browser console are dev's
too, so the two go out together, from the commit just pushed to dev:

    tools/deploy_dev.py --from TREE [--dry-run]

TREE is a worktree (never the main checkout) at the tip of the remote's
dev (asked of the remote: `git ls-remote`) with no tracked change. In order, stopping at the first failure:

    1. the checks, before anything is built or touched: TREE is clean at
       the remote's dev, the stable checkout holds the site's
       tools, its `_dev` tree has no tracked change, the signing key, the
       carts shelf and the tools the site build needs are there
    2. `make publish-beta COMMIT=<sha>` in TREE: every board's image built
       with the beta's stamp and published to `firmware-beta`, refused unless
       every image's build names <sha> with nothing on top
    3. the stable checkout's `_dev` moved to <sha>, and its
       tools/site_local.sh run with that tree as /dev/ (no --pull)
    4. dev's official carts' index into the site (`web_pack.py dev-index`)
    5. the check that every beta image the dev site's flasher carries names
       <sha>, the commit its browser console was built from
    6. the stable checkout's tools/site_deploy_cf.sh

The images preflight's firmware lane or a board pass left in TREE are not
published as they are: a build with no MOYBYTE_OTA_CHANNEL is a dev build
(channel stable, FIRMWARE_VERSION, `dev: true`), which the publisher refuses,
and the beta's stamp (its channel, its epoch version, its label) is frozen
into the image. Step 2 rebuilds them in TREE with that stamp, which is
incremental there: the frozen identity changes and the rest is reused.

--dry-run does all of it but the upload and the deploy: the publish stages
and says what it would upload, and the site is assembled (by default into
the stable checkout's _site, or --out), so step 5 reports the release's
images as they stand. --skip-build then publishes the images that dry run
built, with the same refusals: a run that builds nothing publishes exactly
the bits the dry run staged.

The stable checkout is the one the site deploys from (master's tree:
$MOYBYTE_MASTER, else moybyte-master beside the main checkout). Publishing
takes $MOYBYTE_OTA_SIGNING_KEY and the logins tools/release_store.py and
tools/site_deploy_cf.sh name.
"""

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEY_ENV = "MOYBYTE_OTA_SIGNING_KEY"
SITE_TOOLS = ("cf", "node", "npx", "google-chrome", "make")


class Refused(Exception):
    pass


def git(tree, *args):
    p = subprocess.run(("git", "-C", tree) + args, capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else None


def main_checkout(tree):
    """The main checkout of the repository `tree` belongs to."""
    common = git(tree, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return os.path.dirname(common) if common else None


def remote_tip(tree, remote):
    """The commit `remote`'s dev is at, asked of the remote itself."""
    listed = git(tree, "ls-remote", remote, "refs/heads/dev")
    if not listed:
        raise Refused("cannot read %s's dev" % remote)
    return listed.split()[0]


def check_tree(tree, tip):
    """The commit `tree` is at, when it is a worktree (not the main
    checkout) at `tip` (a full sha) with no tracked change; else Refused."""
    top = git(tree, "rev-parse", "--show-toplevel")
    if not top:
        raise Refused("%s is no git checkout" % tree)
    if os.path.realpath(top) == os.path.realpath(main_checkout(tree) or ""):
        raise Refused("%s is the main checkout: publish from a worktree at dev's tip, "
                      "never the main checkout's dist/" % top)
    head = git(tree, "rev-parse", "HEAD")
    if head != tip:
        raise Refused("%s is at %s, not dev's tip %s" % (top, (head or "?")[:9], tip[:9]))
    if git(tree, "status", "--porcelain", "--untracked-files=no"):
        raise Refused("%s has tracked changes on top of %s" % (top, tip[:9]))
    return head


def check_dev_tree(dev):
    """The stable checkout's `_dev`, which step 3 moves: absent, or a
    checkout with no tracked change."""
    if not os.path.exists(dev):
        return
    if not git(dev, "rev-parse", "--show-toplevel"):
        raise Refused("%s is no git checkout" % dev)
    if git(dev, "status", "--porcelain", "--untracked-files=no"):
        raise Refused("%s has local changes: moving it would drop them" % dev)


def check_key(environ):
    raw = environ.get(KEY_ENV, "")
    if not raw:
        raise Refused("$%s is not set: the manifests and the dev index are signed" % KEY_ENV)
    if "-----BEGIN" not in raw and not os.path.isfile(os.path.expanduser(raw)):
        raise Refused("$%s names no file" % KEY_ENV)


def beta_commits(fetched):
    """{board: commit} of the beta images site_local.sh fetched into
    `fetched` (<dev tree>/dist/ci-firmware/beta), from each one's source.json."""
    out = {}
    for path in sorted(glob.glob(os.path.join(fetched, "*", "source.json"))):
        try:
            with open(path, encoding="utf-8") as f:
                out[os.path.basename(os.path.dirname(path))] = json.load(f).get("commit") or ""
        except (OSError, ValueError):
            out[os.path.basename(os.path.dirname(path))] = ""
    return out


def stale_images(commits, sha):
    """The boards of beta_commits' answer whose image is not `sha`'s; every
    board when there is none."""
    if not commits:
        return ["(no beta image fetched)"]
    return sorted(b for b, c in commits.items() if c != sha)


def default_master():
    if os.environ.get("MOYBYTE_MASTER"):
        return os.environ["MOYBYTE_MASTER"]
    main = main_checkout(ROOT) or ROOT
    return os.path.join(os.path.dirname(main), "moybyte-master")


def run(cmd, cwd, env=None):
    print("== %s   (in %s)" % (" ".join(cmd), cwd), flush=True)
    if subprocess.call(cmd, cwd=cwd, env=env) != 0:
        raise Refused("this failed: %s" % " ".join(cmd))


def deploy(args):
    tree = os.path.realpath(args.tree)
    master = os.path.realpath(args.master)
    dev = os.path.join(master, "_dev")
    out = os.path.realpath(args.out or os.path.join(master, "_site"))
    carts = os.path.realpath(args.carts or os.path.join(master, "..", "carts", "_site"))

    # 1. the checks, before anything is built or touched
    tip = remote_tip(tree, args.remote)
    if args.commit and git(tree, "rev-parse", args.commit) != tip:
        raise Refused("%s is not dev's tip %s" % (args.commit, tip[:9]))
    sha = check_tree(tree, tip)
    for name in ("tools/site_local.sh", "tools/site_deploy_cf.sh"):
        if not os.path.isfile(os.path.join(master, name)):
            raise Refused("%s has no %s: --master names the checkout the site deploys from"
                          % (master, name))
    if os.path.realpath(master) == tree:
        raise Refused("--master and --from are one tree")
    check_dev_tree(dev)
    check_key(os.environ)
    if not os.path.isfile(os.path.join(carts, "index.json")):
        raise Refused("no index.json in %s: --carts names moybyte-org/carts' assembled site"
                      % carts)
    missing = [t for t in SITE_TOOLS if not shutil.which(t)]
    if missing:
        raise Refused("not on PATH: %s" % ", ".join(missing))
    print("== dev %s %s" % (sha[:9], git(tree, "log", "-1", "--format=%cs %s", sha)[:80]))
    print("== from %s, the site from %s%s" % (tree, master,
                                              " (dry run: nothing uploaded or deployed)"
                                              if args.dry_run else ""))

    # 2. the beta, built and published from the tree
    make = ["make", "publish-beta", "COMMIT=%s" % sha]
    make += ["DRY_RUN=1"] if args.dry_run else []
    make += ["SKIP_BUILD=1"] if args.skip_build else []
    run(make, tree)

    # 3. the site, /dev/ from the same commit
    if os.path.exists(dev):
        run(["git", "-C", dev, "checkout", "-q", "--detach", sha], master)
    else:
        run(["git", "-C", master, "worktree", "add", "-q", "--detach", dev, sha], master)
    site = [os.path.join(master, "tools", "site_local.sh"), "--dev", dev,
            "--carts", carts, "--out", out]
    run(site, master)

    # 4. dev's official carts' index
    py = os.path.join(master, ".venv", "bin", "python")
    py = py if os.path.exists(py) else sys.executable
    run([py, "tools/web_pack.py", "dev-index", os.path.join(out, "dev", "official")], dev)

    # 5. the flasher's beta images and the browser console: one commit
    if git(dev, "rev-parse", "HEAD") != sha:
        raise Refused("%s moved off %s during the site build" % (dev, sha[:9]))
    commits = beta_commits(os.path.join(dev, "dist", "ci-firmware", "beta"))
    stale = stale_images(commits, sha)
    if stale and not args.dry_run:
        raise Refused("the dev site's beta images are not all %s's: %s -- not deployed"
                      % (sha[:9], ", ".join("%s %s" % (b, commits.get(b, "")[:9])
                                             for b in stale)))
    for board in sorted(commits):
        print("== beta %-10s %s%s" % (board, commits[board][:9],
                                       "" if commits[board] == sha else
                                       "  (not %s: the release as it stands)" % sha[:9]))

    # 6. the deploy
    cmd = [os.path.join(master, "tools", "site_deploy_cf.sh"), "--dir", out]
    if args.dry_run:
        print("== would run: %s   (in %s)" % (" ".join(cmd), master))
        return 0
    run(cmd, master)
    print("== /dev/ and firmware-beta are %s" % sha[:9])
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from", dest="tree", required=True, metavar="TREE",
                    help="the worktree at dev's tip that builds and publishes the beta")
    ap.add_argument("--commit", metavar="SHA",
                    help="refuse unless dev's tip is SHA (default: whatever the tip is)")
    ap.add_argument("--remote", default="gitlab",
                    help="the remote (a name or a URL) whose dev was pushed "
                         "(default: %(default)s)")
    ap.add_argument("--master", default=default_master(), metavar="DIR",
                    help="the checkout the site deploys from (default: %(default)s)")
    ap.add_argument("--carts", metavar="DIR",
                    help="moybyte-org/carts' assembled site (default: carts/_site "
                         "beside the master checkout)")
    ap.add_argument("--out", metavar="DIR",
                    help="where the site is assembled (default: _site in the master checkout)")
    ap.add_argument("--dry-run", action="store_true",
                    help="everything but the upload and the deploy")
    ap.add_argument("--skip-build", action="store_true",
                    help="publish the beta images already in the tree (a dry run's), "
                         "still refused unless every board's names the commit")
    args = ap.parse_args(argv)
    try:
        return deploy(args)
    except Refused as exc:
        print("!! deploy_dev: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
