#!/usr/bin/env python3
"""The firmware releases' store: the R2 bucket `moybyte-releases`, one folder
of objects per channel (`firmware-latest/`, `firmware-beta/`), which
os.moybyte.com serves at https://os.moybyte.com/releases/<folder>/<name>
(functions/releases/[[path]].js, the bucket bound as wrangler.toml's
RELEASES). The publisher (tools/publish_firmware_release.py) writes a
folder; the site's firmware (tools/fetch_ci_firmware.py) and the pack store
(tools/pack_store.py) read one.

Two ways in, one interface (Release):

  the bucket    listed by the `cf` CLI under its owner's login (`cf auth
                login`, R2 scopes): one call a folder, as no public address
                lists one. Read over plain HTTPS from where os.moybyte.com
                serves it (BASE), PARALLEL files at once (`fetch_all`),
                each written whole or not at all, held to its size and,
                where an index or manifest names it, its sha256, and fetched
                again (FETCH_WAITS) when an answer fails or disagrees.
                Written and deleted by `wrangler r2 object ... --remote`
                under wrangler's login (`wrangler login`, or
                CLOUDFLARE_API_TOKEN in the environment). cf sends an
                object's key with its slashes percent-encoded, which the R2
                API says it must not be; wrangler sends them as they are.
  a local one   wrangler's simulation of the bucket in a state folder
                (`--r2-local DIR`, or $MOYBYTE_R2_LOCAL), through
                tools/r2_local.mjs, which `wrangler pages dev --persist-to
                DIR` serves the same function from:

    npx -y wrangler@4.160.1 pages dev _site --persist-to DIR --ip 0.0.0.0

    tools/release_store.py ls TAG [--r2-local DIR]    a folder's objects
    tools/release_store.py get TAG NAME OUT [--r2-local DIR]
    tools/release_store.py seed TAG --dir DL [--repo OWNER/REPO] [--r2-local DIR]

`seed` copies a GitHub release into the folder of its tag, unchanged: every
asset, downloaded by the `gh` login into DL and checked against the digest
GitHub lists, and the release's body as `notes.md`. It uploads only what the
folder lacks at its size, so a run cut short resumes, and refuses a folder
holding a name the release does not. It is how the bucket took GitHub's
releases when GitHub flagged the org (2026-11-28).
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUCKET = "moybyte-releases"
BASE = "https://os.moybyte.com/releases/"
WRANGLER = "wrangler@4.160.1"
ENV_LOCAL = "MOYBYTE_R2_LOCAL"
PAGE = 1000                      # objects a listing asks for at once
SEED_BATCH = 20                  # files a seed puts between two progress lines
# What wrangler says of a key the bucket does not hold (R2's NoSuchKey).
MISSING = ("does not exist", "nosuchkey", "not found")
# The bucket's API answers a request now and then with a 5xx ("503: Service
# Unavailable"), which a publish of a few hundred objects meets: such a
# command is run again after each of these waits (seconds) before it fails.
TRANSIENT = re.compile(r"\b5\d\d: |service unavailable|internal error", re.I)
RETRY_WAITS = (2, 5, 15)
# The HTTPS reads: how many at once, the waits (seconds) before each fetch
# again, and the agent they name (os.moybyte.com refuses Python's default).
PARALLEL = 8
FETCH_WAITS = (1, 3, 8)
AGENT = "moybyte-release-store"


class StoreError(Exception):
    """The store could not be read or written, said so a person can act."""


def url(tag, name, base=None):
    """Where os.moybyte.com (or the host serving the bucket at `base`)
    serves the object `name` of the folder `tag`."""
    return (base or BASE) + tag + "/" + name


def _when(stamp):
    return datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


class Release:
    """One channel's folder of the bucket (`tag`), or of the local one in
    `local` (default $MOYBYTE_R2_LOCAL)."""

    def __init__(self, tag, local=None, bucket=BUCKET):
        self.tag = tag
        self.bucket = bucket
        self.local = local if local is not None else os.environ.get(ENV_LOCAL) or None

    def _key(self, name):
        return self.tag + "/" + name

    def _run(self, args, check=True):
        """r2_local.mjs's `args` on the local bucket; on the real one a cf
        listing (`list`) or a wrangler object command (get, put, delete)."""
        env = dict(os.environ, WRANGLER_SEND_METRICS="false")
        if self.local:
            cmd = ["npx", "-y", "-p", WRANGLER, "node",
                   os.path.join(ROOT, "tools", "r2_local.mjs"), self.local] + args
        elif args[0] == "list":
            cmd = ["cf", "-q", "r2", "buckets", "objects"] + args + ["--bucket-name", self.bucket]
        else:
            cmd = ["npx", "-y", WRANGLER, "r2", "object", args[0],
                   self.bucket + "/" + args[1]] + args[2:] + ["--remote"]
        p = subprocess.run(cmd, capture_output=True, env=env)
        for wait in () if self.local else RETRY_WAITS:
            if p.returncode == 0 or not TRANSIENT.search(
                    (p.stderr + p.stdout).decode(errors="replace")):
                break
            print("%s %s %s: the bucket answered 5xx, again in %ds"
                  % (cmd[0], args[0], args[1] if len(args) > 1 else "", wait), flush=True)
            time.sleep(wait)
            p = subprocess.run(cmd, capture_output=True, env=env)
        if check and p.returncode != 0:
            raise StoreError("%s %s: %s" % (cmd[0], args[0],
                                            (p.stderr or p.stdout).decode(errors="replace").strip()))
        return p

    def listing(self):
        """{name: (size, publication time as a timestamp)} of the folder."""
        prefix = self._key("")
        if self.local:
            got = json.loads(self._run(["list", prefix]).stdout)
        else:
            got, after = [], None
            while True:
                more = ["--start-after", after] if after else []
                page = json.loads(self._run(["list", "--prefix", prefix, "--per-page",
                                             str(PAGE)] + more).stdout)
                got += page
                if len(page) < PAGE:
                    break
                after = page[-1]["key"]
        return {o["key"][len(prefix):]: (o["size"], _when(o["last_modified"]))
                for o in got if o["key"].startswith(prefix)}

    def download(self, name, path, when=None, size=None, sha256=None):
        """The object `name` into `path`, dated `when` (a timestamp) when
        given, and held to `size` and `sha256` when given. -> False when
        there is no such object."""
        if self.local:
            p = self._run(["get", self._key(name), path], check=False)
            if p.returncode == 3:
                return False
            if p.returncode != 0:
                raise StoreError("r2_local get %s: %s" % (name, p.stderr.decode(errors="replace")))
            with open(path, "rb") as f:
                wrong = _mismatch(f.read(), size, sha256)
            if wrong:
                raise StoreError("%s/%s %s" % (self.tag, name, wrong))
        elif not self._fetch(name, path, size, sha256):
            return False
        if when is not None:
            os.utime(path, (when, when))
        return True

    def _fetch(self, name, path, size, sha256):
        """`name` over HTTPS into `path` (whole, through a `.part`), again
        after each of FETCH_WAITS while it fails. -> False on a 404."""
        req = urllib.request.Request(url(self.tag, name), headers={"User-Agent": AGENT})
        said = ""
        for wait in FETCH_WAITS + (None,):
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    data = r.read()
                said = _mismatch(data, size, sha256)
                if not said:
                    with open(path + ".part", "wb") as f:
                        f.write(data)
                    os.replace(path + ".part", path)
                    return True
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return False
                if e.code < 500 and e.code != 429:
                    raise StoreError("GET %s: %s" % (req.full_url, e))
                said = str(e)
            except (urllib.error.URLError, OSError) as e:
                said = str(e)
            if wait is None:
                break
            time.sleep(wait)
        raise StoreError("GET %s: %s" % (req.full_url, said))

    def read(self, name):
        """The bytes of the object `name`, or None."""
        with tempfile.TemporaryDirectory(prefix="moy-r2-") as d:
            path = os.path.join(d, "object")
            if not self.download(name, path):
                return None
            with open(path, "rb") as f:
                return f.read()

    def put(self, paths):
        """Each file of `paths` as the object named by its file name."""
        if self.local:
            args = []
            for path in paths:
                args += [self._key(os.path.basename(path)), path]
            if args:
                self._run(["put"] + args)
            return
        for path in paths:
            self._run(["put", self._key(os.path.basename(path)), "--file", path])

    def delete(self, names):
        if self.local:
            if names:
                self._run(["delete"] + [self._key(n) for n in names])
            return
        for name in names:
            self._run(["delete", self._key(name)])


def _mismatch(data, size, sha256):
    """What is wrong with `data` against the `size` and `sha256` it should
    have (either may be None), or ""."""
    if size is not None and len(data) != size:
        return "is %d bytes, not %d" % (len(data), size)
    if sha256 and hashlib.sha256(data).hexdigest() != sha256:
        return "does not hash to %s" % sha256[:12]
    return ""


def fetch_all(store, wants, parallel=PARALLEL):
    """Every (name, path, when, size, sha256) of `wants` through
    `store.download`, `parallel` at once (one at a time from a local
    bucket). -> the names the store does not hold. Raises the first
    StoreError once every fetch has ended."""
    wants = list(wants)
    if getattr(store, "local", None):
        parallel = 1
    with ThreadPoolExecutor(max(1, min(parallel, len(wants) or 1))) as pool:
        jobs = [(w[0], pool.submit(store.download, w[0], w[1], w[2],
                                   size=w[3], sha256=w[4])) for w in wants]
    absent, failed = [], None
    for name, job in jobs:
        try:
            if not job.result():
                absent.append(name)
        except StoreError as exc:
            failed = failed or exc
    if failed:
        raise failed
    return sorted(absent)


def upload_order(names):
    """`names` in the order a folder takes them: the indexes and then the
    manifests last, so none names a file the folder does not hold yet."""
    return sorted(names, key=lambda n: (n.endswith(".json") and n.startswith(("carts-", "latest-")),
                                        n.startswith("latest-"), n))


def _gh_release(tag, repo):
    """{name: (size, sha256 hex or None)} of a GitHub release's assets, and
    its body."""
    p = subprocess.run(["gh", "release", "view", tag, "-R", repo, "--json", "assets,body"],
                       capture_output=True, text=True)
    if p.returncode != 0:
        raise StoreError("gh release view %s: %s" % (tag, p.stderr.strip()))
    got = json.loads(p.stdout)
    assets = {}
    for a in got["assets"]:
        digest = a.get("digest") or ""
        assets[a["name"]] = (a["size"], digest[len("sha256:"):] if digest.startswith("sha256:") else None)
    return assets, got.get("body") or ""


def _gh_download(tag, repo, out):
    p = subprocess.run(["gh", "release", "download", tag, "-R", repo, "-D", out,
                        "--skip-existing"], capture_output=True, text=True)
    if p.returncode != 0:
        raise StoreError("gh release download %s: %s" % (tag, p.stderr.strip()))


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def seed(store, repo, out, log=print):
    """GitHub's release `store.tag` of `repo` into `store`, unchanged, by way
    of the folder `out`. -> {name: size} the folder must now hold."""
    assets, body = _gh_release(store.tag, repo)
    if not assets:
        raise StoreError("%s on %s has no assets" % (store.tag, repo))
    if "notes.md" in assets:
        raise StoreError("%s has an asset named notes.md, where its body goes" % store.tag)
    os.makedirs(out, exist_ok=True)
    _gh_download(store.tag, repo, out)
    for name, (size, digest) in sorted(assets.items()):
        path = os.path.join(out, name)
        if not os.path.isfile(path) or os.path.getsize(path) != size:
            raise StoreError("%s downloaded as %s bytes, listed as %d" % (
                name, os.path.getsize(path) if os.path.isfile(path) else "no", size))
        if digest and _sha256(path) != digest:
            raise StoreError("%s does not hash to the digest GitHub lists" % name)
    notes = os.path.join(out, "notes.md")
    with open(notes, "w", encoding="utf-8") as f:
        f.write(body if body.endswith("\n") or not body else body + "\n")
    want = {n: s for n, (s, _d) in assets.items()}
    want["notes.md"] = os.path.getsize(notes)
    held = store.listing()
    stray = sorted(set(held) - set(want))
    if stray:
        raise StoreError("%s already holds what the release does not: %s" % (
            store.tag, ", ".join(stray[:10])))
    todo = upload_order(n for n in want if held.get(n, (None,))[0] != want[n])
    log("%s: %d of %d files to upload, %d already held" % (
        store.tag, len(todo), len(want), len(want) - len(todo)))
    for i in range(0, len(todo), SEED_BATCH):
        batch = todo[i:i + SEED_BATCH]
        store.put([os.path.join(out, n) for n in batch])
        log("  put %d/%d" % (i + len(batch), len(todo)))
    held = {n: size for n, (size, _when) in store.listing().items()}
    if held != want:
        wrong = sorted(n for n in set(held) | set(want) if held.get(n) != want.get(n))
        raise StoreError("%s does not hold the release after the upload: %s" % (
            store.tag, ", ".join(wrong[:10])))
    log("%s holds the release's %d assets and notes.md" % (store.tag, len(assets)))
    return want


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    ls = sub.add_parser("ls", help="a folder's objects")
    ls.add_argument("tag")
    get = sub.add_parser("get", help="one object into a file")
    get.add_argument("tag")
    get.add_argument("name")
    get.add_argument("out")
    sd = sub.add_parser("seed", help="a GitHub release's assets and notes into its folder")
    sd.add_argument("tag")
    sd.add_argument("--repo", default="moybyte-org/moybyte", help="the GitHub repository")
    sd.add_argument("--dir", required=True, help="where the assets download (kept, so a rerun resumes)")
    for p in (ls, get, sd):
        p.add_argument("--r2-local", metavar="DIR", help="wrangler's local bucket in DIR")
    args = ap.parse_args(argv)
    store = Release(args.tag, args.r2_local)
    try:
        if args.cmd == "ls":
            for name, (size, when) in sorted(store.listing().items()):
                print("%10d  %s  %s" % (size, datetime.datetime.fromtimestamp(
                    when, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M"), name))
        elif args.cmd == "seed":
            seed(store, args.repo, args.dir)
        elif not store.download(args.name, args.out):
            print("no %s in %s" % (args.name, args.tag), file=sys.stderr)
            return 1
    except StoreError as exc:
        print("release_store: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
