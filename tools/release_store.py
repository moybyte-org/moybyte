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
                login`, R2 scopes), and read, written and deleted by
                `wrangler r2 object ... --remote` under wrangler's
                (`wrangler login`, or CLOUDFLARE_API_TOKEN in the
                environment). cf sends an object's key with its slashes
                percent-encoded, which the R2 API says it must not be;
                wrangler sends them as they are.
  a local one   wrangler's simulation of the bucket in a state folder
                (`--r2-local DIR`, or $MOYBYTE_R2_LOCAL), through
                tools/r2_local.mjs, which `wrangler pages dev --persist-to
                DIR` serves the same function from:

    npx -y wrangler@4.160.1 pages dev _site --persist-to DIR --ip 0.0.0.0

    tools/release_store.py ls TAG [--r2-local DIR]    a folder's objects
    tools/release_store.py get TAG NAME OUT [--r2-local DIR]
"""

import argparse
import datetime
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUCKET = "moybyte-releases"
BASE = "https://os.moybyte.com/releases/"
WRANGLER = "wrangler@4.160.1"
ENV_LOCAL = "MOYBYTE_R2_LOCAL"
PAGE = 1000                      # objects a listing asks for at once
# What wrangler says of a key the bucket does not hold (R2's NoSuchKey).
MISSING = ("does not exist", "nosuchkey", "not found")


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

    def download(self, name, path, when=None):
        """The object `name` into `path`, dated `when` (a timestamp) when
        given. -> False when there is no such object."""
        if self.local:
            p = self._run(["get", self._key(name), path], check=False)
            if p.returncode == 3:
                return False
            if p.returncode != 0:
                raise StoreError("r2_local get %s: %s" % (name, p.stderr.decode(errors="replace")))
        else:
            p = self._run(["get", self._key(name), "--file", path], check=False)
            if p.returncode != 0:
                said = (p.stderr + p.stdout).decode(errors="replace")
                if any(w in said.lower() for w in MISSING):
                    return False
                raise StoreError("wrangler get %s: %s" % (name, said.strip()))
        if when is not None:
            os.utime(path, (when, when))
        return True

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


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    ls = sub.add_parser("ls", help="a folder's objects")
    ls.add_argument("tag")
    get = sub.add_parser("get", help="one object into a file")
    get.add_argument("tag")
    get.add_argument("name")
    get.add_argument("out")
    for p in (ls, get):
        p.add_argument("--r2-local", metavar="DIR", help="wrangler's local bucket in DIR")
    args = ap.parse_args(argv)
    store = Release(args.tag, args.r2_local)
    try:
        if args.cmd == "ls":
            for name, (size, when) in sorted(store.listing().items()):
                print("%10d  %s  %s" % (size, datetime.datetime.fromtimestamp(
                    when, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M"), name))
        elif not store.download(args.name, args.out):
            print("no %s in %s" % (args.name, args.tag), file=sys.stderr)
            return 1
    except StoreError as exc:
        print("release_store: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
