#!/usr/bin/env python3
"""The machine-wide store of browser console packs, and the always-on server
that answers a local build's mirror from it (README.md beside this file).

A board built on this machine names `http://<LAN address>:8321/console/`
first among its mirrors (tools/gen_web_blob.py, THE MIRRORS). Every local
board build drops its pack here, named by its body digest (`put`), and this
server answers `/console/<body digest>.pack` from the store on that port
whether or not any worktree still exists, so a board keeps its console after
the tree that built it is gone. firmware/web_runner/serve.py takes the port
when it is run (it asks this server to YIELD, and this server binds again
once the port is free) and answers the same path from the same store.

    packsrv.py serve [--port P] [--repo DIR]   # the server (the unit runs it)
    packsrv.py seed PACK...                    # put existing packs in the store
    packsrv.py install [--repo DIR]            # copy this file, enable the unit

Stdlib only, one file: `install` copies it to ~/.local/share/moybyte/ so the
unit outlives the worktree that installed it.
"""

from __future__ import annotations

import argparse
import errno
import glob
import http.server
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

PORT = 8321                        # gen_web_blob.DEV_PORT, serve.py's default
KEEP = 40                          # packs the store keeps, newest first
HEAD_DIGEST = slice(16, 48)        # moy_page.h's head: magic, count, size, digest
YIELD_PATH = "/.moybyte-packs/yield"
YIELD_S = 10                       # how long a yield leaves the port free
RETRY_S = 2                        # how often a held port is tried again
UNIT = "moybyte-packs.service"
HERE = os.path.dirname(os.path.abspath(__file__))
_NAME = re.compile(r"/console/([0-9a-f]{64})\.pack")


def store_dir():
    """The store: $MOYBYTE_CONSOLE_STORE, else ~/.cache/moybyte/console."""
    return (os.environ.get("MOYBYTE_CONSOLE_STORE")
            or os.path.join(os.path.expanduser("~"), ".cache", "moybyte", "console"))


def digest_of(data):
    """The body digest a pack's head names (hex), or None for no pack."""
    if len(data) < HEAD_DIGEST.stop or not data.startswith(b"MOYWEB01"):
        return None
    return data[HEAD_DIGEST].hex()


def put(data, digest, store=None, keep=KEEP):
    """Write pack `data` into the store as `<digest>.pack` (digest: its body
    sha256, bytes or hex, which its head must name), atomically, then prune
    the store to its `keep` newest. A pack already there is only touched.
    Returns its path."""
    digest = digest if isinstance(digest, str) else digest.hex()
    if digest_of(data) != digest:
        raise ValueError("the pack's head does not name digest %s" % digest[:12])
    store = store or store_dir()
    os.makedirs(store, exist_ok=True)
    path = os.path.join(store, digest + ".pack")
    if os.path.isfile(path) and os.path.getsize(path) == len(data):
        os.utime(path)
    else:
        fd, tmp = tempfile.mkstemp(dir=store, prefix=".put-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.chmod(tmp, 0o644)
            os.replace(tmp, path)
        except BaseException:
            os.unlink(tmp)
            raise
    prune(store, keep)
    return path


def prune(store, keep=KEEP):
    """Remove all but the `keep` most recently put packs; returns the removed."""
    packs = sorted(glob.glob(os.path.join(store, "*.pack")),
                   key=os.path.getmtime, reverse=True)
    for p in packs[keep:]:
        try:
            os.unlink(p)
        except OSError:
            pass
    return packs[keep:]


def lookup(path, store=None, repo=None):
    """The file answering request path `path` (its query dropped), or None.
    Only `/console/<64 hex>.pack` names one, so no request reaches a path
    outside the store. A pack missing from the store but built by a tree of
    `repo` (one built before its builds put packs here) is put there first."""
    m = _NAME.fullmatch(path.split("?", 1)[0])
    if m is None:
        return None
    store = store or store_dir()
    hit = os.path.join(store, m.group(1) + ".pack")
    if os.path.isfile(hit):
        return hit
    if repo:
        for p in built_packs(repo):
            try:
                with open(p, "rb") as f:
                    if digest_of(f.read(HEAD_DIGEST.stop)) != m.group(1):
                        continue
                    f.seek(0)
                    return put(f.read(), m.group(1), store)
            except (OSError, ValueError):
                continue
    return None


def built_packs(repo):
    """Every board build's pack in `repo` and its worktrees."""
    return sorted(glob.glob(os.path.join(repo, "dist", "*", "moybyte_web.pack"))
                  + glob.glob(os.path.join(repo, ".claude", "worktrees", "*",
                                           "dist", "*", "moybyte_web.pack")))


def answer(h, path, store=None, repo=None):
    """Answer GET/HEAD `path` on handler `h` from the store: True when it is
    a pack path (answered 200 or 404), False for any other path."""
    if not path.split("?", 1)[0].startswith("/console/"):
        return False
    hit = lookup(path, store, repo)
    body = None if hit else b"not found\n"
    h.send_response(200 if hit else 404)
    h.send_header("Content-Type", "application/octet-stream" if hit else "text/plain")
    h.send_header("Content-Length", str(os.path.getsize(hit) if hit else len(body)))
    h.send_header("Access-Control-Allow-Origin", "*")
    h.send_header("Cache-Control", "public, max-age=31536000, immutable" if hit
                  else "no-store")
    h.end_headers()
    if h.command != "HEAD":
        if hit:
            with open(hit, "rb") as f:
                shutil.copyfileobj(f, h.wfile)
        else:
            h.wfile.write(body)
    return True


def ask_yield(port, timeout=1.0):
    """Ask the store's server on `port` of this machine to free the port:
    True when it agreed (firmware/web_runner/serve.py's first move when the
    port is held)."""
    import urllib.request
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, YIELD_PATH),
                                 method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status == 200
    except OSError:
        return False


class Handler(http.server.BaseHTTPRequestHandler):
    """Read-only: GET and HEAD of a pack, POST of the yield from this
    machine, 404 for every other path (no listing), 501 for other methods."""

    server_version = "moybyte-packs"
    store = None
    repo = None

    def do_GET(self):
        if not answer(self, self.path, self.store, self.repo):
            self.send_error(404)

    do_HEAD = do_GET

    def do_POST(self):
        local = self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")
        if self.path != YIELD_PATH or not local:
            self.send_error(404)
            return
        self.server.yielded = True     # before the 200: the answer says it is done
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_port = False       # never two listeners sharing the port
    timeout = 1.0                  # how soon a yield is noticed
    request_queue_size = 32
    yielded = False


def serve(port=PORT, store=None, repo=None, host="0.0.0.0"):
    """Serve the store on `port` for ever: bind it whenever it is free, give
    it up for YIELD_S when asked (serve.py wants it), take it back after."""
    handler = type("StoreHandler", (Handler,), {"store": store, "repo": repo})
    held = False
    while True:
        try:
            srv = Server((host, port), handler)
        except OSError as e:
            if e.errno != errno.EADDRINUSE:
                raise
            if not held:
                print("port %d is held; trying again every %d s" % (port, RETRY_S),
                      flush=True)
                held = True
            time.sleep(RETRY_S)
            continue
        held = False
        print("serving %s at :%d/console/" % (store or store_dir(), port), flush=True)
        with srv:
            while not srv.yielded:
                srv.handle_request()
        print("yielded port %d" % port, flush=True)
        time.sleep(YIELD_S)


def install(repo):
    """Copy this file beside the store's unit and enable it (user units)."""
    share = os.path.join(os.path.expanduser("~"), ".local", "share", "moybyte")
    units = os.path.join(os.path.expanduser("~"), ".config", "systemd", "user")
    os.makedirs(share, exist_ok=True)
    os.makedirs(units, exist_ok=True)
    shutil.copy2(os.path.abspath(__file__), os.path.join(share, "packsrv.py"))
    with open(os.path.join(HERE, UNIT)) as f:
        unit = f.read().replace("@REPO@", os.path.abspath(repo))
    with open(os.path.join(units, UNIT), "w") as f:
        f.write(unit)
    for cmd in (["daemon-reload"], ["enable", UNIT], ["restart", UNIT]):
        subprocess.run(["systemctl", "--user"] + cmd, check=True)
    print("installed %s; systemctl --user status %s" % (UNIT, UNIT))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=PORT)
    s.add_argument("--repo", help="a checkout whose trees' builds a miss is "
                                  "looked up in")
    d = sub.add_parser("seed")
    d.add_argument("packs", nargs="+")
    i = sub.add_parser("install")
    i.add_argument("--repo", default=os.path.dirname(os.path.dirname(HERE)))
    a = ap.parse_args(argv)
    if a.cmd == "serve":
        serve(a.port, repo=a.repo)
    elif a.cmd == "seed":
        for p in a.packs:
            with open(p, "rb") as f:
                data = f.read()
            got = digest_of(data)
            if got is None:
                print("not a pack: %s" % p, file=sys.stderr)
                continue
            print("%s  %s" % (put(data, got), p))
    else:
        install(a.repo)
    return 0


if __name__ == "__main__":
    sys.exit(main())
