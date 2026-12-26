#!/usr/bin/env python3
"""Build every board's image from THIS tree and publish them as a channel's
release (tools/publish_firmware_release.py, into tools/release_store.py's
bucket, which os.moybyte.com serves under /releases/):

    tools/release_publish.py --channel stable      # what `make release` runs on master
    tools/release_publish.py --channel unstable    # the beta, off dev (tools/deploy_dev.py)
    tools/release_publish.py ... --commit SHA      # only if this tree is SHA, clean
    tools/release_publish.py ... --r2-local DIR    # into wrangler's local bucket
    tools/release_publish.py ... --base URL        # manifests naming the host at URL
    tools/release_publish.py ... --skip-build      # the images already in dist/
    tools/release_publish.py ... --dry-run         # stage and say, publish nothing

In order, stopping at the first failure:

    1. every board's image, stamped with the channel (MOYBYTE_OTA_CHANNEL),
       the browser console first: `tools/board.py pass --all --build-only`,
       preflight's firmware lane, whose builds hold each board's headroom floor
    2. the P4's C6 co-processor image (its c6_slave/build.sh)
    3. each board's website install (tools/store_image.py) and the official
       compiled carts' native modules for its chip (`tools/web_pack.py
       modules`)
    4. the artifacts, a folder per board (`moybyte-firmware-<board>/`): the
       images under its dist/, its ota_build.json and moybyte_web.pack, the
       P4's C6 stamp, and its modules (`collect`)
    5. the publish, signed by $MOYBYTE_OTA_SIGNING_KEY (tools/ota_sign.py)

The official Lua carts' chunks are signed by the Lua signing key
(tools/lua_sign.py: $MOYBYTE_LUA_SIGNING_KEY names it) in each image's seed and in the index; a run without it is refused.

A build needs a worktree (the board pass refuses a main checkout worktrees
hang off). The channel's stamp is a build fact: a beta's version is its build's epoch, its
commit's time (tools/esp32_build_lib.sh, moybyte_build_epoch).
"""

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import bench_keys  # noqa: E402
import board_caps  # noqa: E402
import board_config  # noqa: E402

C6_BUILD = os.path.join(ROOT, "firmware", "esp32_p4_wifi6_touch_lcd_7b", "c6_slave", "build.sh")
STAMPS = ("ota_build.json", "moybyte_web.pack", "c6_build.json")


def dist_dir(board_dir):
    """The folder a board's build writes its images to: its [flash] image's."""
    image = board_config.load(board_dir)["flash"]["image"]
    return os.path.join(ROOT, os.path.dirname(str(image)))


def bench_images(root):
    """The board folders of `root`'s dist/ whose image trusts the bench keys
    (tools/bench_keys.py), by its ota_build.json's mark: never published."""
    out = []
    for path in sorted(glob.glob(os.path.join(root, "dist", "*", "ota_build.json"))):
        with open(path, encoding="utf-8") as f:
            if json.load(f).get("bench"):
                out.append(os.path.basename(os.path.dirname(path)))
    return out


def collect(boards, out):
    """Each board's artifact folder in `out`, as the publisher reads it, from
    its build's dist/ (and the P4's C6 image). -> the boards collected."""
    got = []
    for ota, board_dir in sorted(boards.items()):
        dist = dist_dir(board_dir)
        if not os.path.isdir(dist):
            print("%-10s no %s -- not built, not collected" % (ota, os.path.relpath(dist, ROOT)))
            continue
        folder = os.path.join(out, "moybyte-firmware-%s" % ota)
        os.makedirs(folder, exist_ok=True)
        names = [n for n in os.listdir(dist) if n.endswith(".bin") or n in STAMPS]
        for name in sorted(names):
            shutil.copyfile(os.path.join(dist, name), os.path.join(folder, name))
        got.append(ota)
        print("%-10s %s" % (ota, ", ".join(sorted(names))))
    return got


def tree_at(root, commit):
    """None when `root`'s checkout is `commit` with no tracked file changed,
    else why not."""
    def git(*args):
        p = subprocess.run(("git", "-C", root) + args, capture_output=True, text=True)
        return p.stdout.strip() if p.returncode == 0 else None
    want = git("rev-parse", "--verify", "--quiet", commit + "^{commit}")
    if not want:
        return "%s is no commit here" % commit
    head = git("rev-parse", "HEAD")
    if head != want:
        return "this tree is at %s, not %s" % ((head or "?")[:9], want[:9])
    if git("status", "--porcelain", "--untracked-files=no"):
        return "this tree has tracked changes on top of %s" % want[:9]
    return None


def run(cmd, env=None):
    said = " ".join(os.path.relpath(c, ROOT) if c.startswith(ROOT + os.sep) else c for c in cmd)
    print("== %s" % said, flush=True)
    if subprocess.call(cmd, cwd=ROOT, env=env) != 0:
        raise SystemExit("release_publish: this failed: %s" % said)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--channel", required=True, choices=("stable", "unstable"))
    ap.add_argument("--r2-local", metavar="DIR", help="publish into wrangler's local bucket in DIR")
    ap.add_argument("--skip-build", action="store_true", help="publish the images already in dist/")
    ap.add_argument("--dry-run", action="store_true", help="stage and say, publish nothing")
    ap.add_argument("--base", metavar="URL",
                    help="the host the manifests name, serving the bucket's folders "
                         "(a local bucket's `wrangler pages dev`: http://<lan ip>:8788/releases/)")
    ap.add_argument("--commit", metavar="SHA",
                    help="refuse unless this tree is SHA with no tracked change, and "
                         "publish only images whose build says so")
    args = ap.parse_args(argv)

    if args.commit:
        why = tree_at(ROOT, args.commit)
        if why:
            raise SystemExit("release_publish: %s -- nothing built or published" % why)
        args.commit = subprocess.run(["git", "-C", ROOT, "rev-parse", args.commit],
                                     capture_output=True, text=True).stdout.strip()
    if os.environ.get(bench_keys.ENV):
        raise SystemExit("release_publish: %s" % bench_keys.NAMED)
    import lua_sign
    if lua_sign.signing_key() is None and not args.dry_run:
        raise SystemExit("release_publish: %s: the official Lua carts would ship "
                         "unsigned -- nothing built or published" % lua_sign.NO_KEY)
    py = sys.executable
    boards = board_caps.board_dirs()
    env = dict(os.environ, MOYBYTE_OTA_CHANNEL=args.channel, MOYBYTE_REQUIRE_WEB_BUNDLE="1")
    if not args.skip_build:
        run([py, os.path.join(ROOT, "tools", "board.py"), "pass", "--all", "--build-only"], env)
        run(["bash", C6_BUILD], env)
    bench = bench_images(ROOT)
    if bench:
        raise SystemExit("release_publish: built with $%s, which no published image is: %s -- "
                         "nothing published" % (bench_keys.ENV, ", ".join(bench)))
    for ota, board_dir in sorted(boards.items()):
        if os.path.isdir(dist_dir(board_dir)):
            run([py, os.path.join(ROOT, "tools", "store_image.py"), board_dir], env)
    work = tempfile.mkdtemp(prefix="moy-artifacts-")
    try:
        got = collect(boards, work)
        if not got:
            raise SystemExit("release_publish: no board's images to publish")
        if args.commit and set(got) != set(boards):
            raise SystemExit("release_publish: no images of %s -- nothing published"
                             % ", ".join(sorted(set(boards) - set(got))))
        for ota, board_dir in sorted(boards.items()):
            folder = os.path.join(work, "moybyte-firmware-%s" % ota)
            if os.path.isdir(folder):
                # A board whose chip builds no module publishes its carts with
                # none, as CI's step did; its consoles run the wasm one.
                subprocess.call([py, os.path.join(ROOT, "tools", "web_pack.py"), "modules",
                                 board_dir, folder], cwd=ROOT)
        cmd = [py, os.path.join(ROOT, "tools", "publish_firmware_release.py"),
               "--artifacts", work, "--channel", args.channel]
        cmd += ["--r2-local", args.r2_local] if args.r2_local else []
        cmd += ["--dry-run"] if args.dry_run else []
        cmd += ["--base", args.base] if args.base else []
        cmd += ["--commit", args.commit] if args.commit else []
        run(cmd, env)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
