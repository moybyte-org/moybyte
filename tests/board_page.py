"""A page's live socket to a console on the network, the browser worker's job
done by hand: the glass suite's checks ride one (`BoardPage`), and
tools/match_bench.py runs one a console beside a match, each in a process of
its own (the page's seal keeps its session in one library's state).

    python tests/board_page.py URL TOKEN --seconds 60 --work open|read|save
        signed in by the QR's token (hex), then a page until the time is up:
        `open` one nobody touches, a beat a second; `read` also the carts
        read every 3 s; `save` instead a cart of four 8 KB files saved every
        3 s, taken back at the end. Prints UP once
        its socket is up, then its counts and its longest request as JSON.
"""

import argparse
import json
import os
import socket
import sys
import threading
import time
import types
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import seal_client
import test_live_link


def http(base):
    """One plain request to the console at `base`: its whole answer."""
    at = urllib.parse.urlsplit(base)

    def send(method, target, body=b""):
        c = socket.create_connection((at.hostname, at.port or 80), timeout=60)
        try:
            c.sendall(b"%s %s HTTP/1.1\r\nHost: %s\r\nContent-Length: %d\r\n\r\n%s" % (
                method.encode(), target.encode(), at.hostname.encode(), len(body), body))
            got = b""
            while True:
                k = c.recv(65536)
                if not k:
                    return got
                got += k
        finally:
            c.close()

    return send


class BoardPage(test_live_link.Page):
    """`browser` signs in on the socket and asks its sealed requests there.
    It beats on a thread of its own, as a page does while its bench does
    something else; the seal has one buffer, so every use of it is under the
    lock."""

    def __init__(self, base, name):
        at = urllib.parse.urlsplit(base)
        host = test_live_link.live_host(types.SimpleNamespace(
            addr=at.hostname, port=at.port or 80, send=http(base)))
        super().__init__(host, None, True)
        self.lock = threading.RLock()
        self.browser = b = seal_client.Browser(host.ask, name)
        b.seal, b.open = self._locked(b.seal), self._locked(b.open)

    def _locked(self, fn):
        def run(*a, **k):
            with self.lock:
                return fn(*a, **k)

        return run

    def send(self, pl, op=2):
        with self.lock:
            super().send(pl, op)

    def pump(self):
        with self.lock:
            return super().pump()

    def sign_in(self, how):
        how(self.browser)
        self.send(b"cS")
        seal_client.lib().moy_sw_ws(1, 0)
        self.on = True
        self.host.page = self.browser

    def answer(self, timeout=60.0):
        """The page waits as long as bytes come (worker.js, LIVE_REQ_MS), and
        a board that plays a match answers slowly."""
        return super().answer(timeout)

    def signed(self, how):
        """A socket opened anew and signed in on by `how` (a call of the
        browser)."""
        if self.c is not None:
            self.drop()
        c = self.open(signin=how).c

        def beat():
            while self.c is c and not self.closed:
                try:
                    self.send(b"cb")
                except OSError:
                    return
                time.sleep(1.0)

        threading.Thread(target=beat, daemon=True).start()
        return self.browser


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("url")
    ap.add_argument("token")
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--work", choices=("open", "read", "save"), default="save")
    a = ap.parse_args(argv)
    sock = BoardPage(a.url, "zbench")
    page = sock.signed(lambda b: b.pair_token(a.token))
    sock.pump()
    print("UP", flush=True)
    said = {"pulls": 0, "saves": 0, "longest_ms": 0}

    def ask(*req):
        t = time.monotonic()
        status, doc = page.json(*req)
        said["longest_ms"] = max(said["longest_ms"], int((time.monotonic() - t) * 1000))
        assert status == 200 and not (doc or {}).get("err"), (req[:2], status, str(doc)[:200])

    def save(ops):
        ask("POST", "/sync", {"v": 1, "ops": ops})

    names = ["f%d.lua" % i for i in range(4)]
    end = time.monotonic() + a.seconds
    try:
        while time.monotonic() < end:
            if a.work == "read":
                ask("GET", "/carts.json")
                said["pulls"] += 1
            elif a.work == "save":
                save([{"p": "zpage.moy/" + n, "t": "-- save %d\n" % said["saves"] * 700}
                      for n in names])
                said["saves"] += 1
            for _ in range(30):
                time.sleep(0.1)
                sock.pump()
                assert sock.closed is None, "the socket closed: %r" % (sock.closed,)
    finally:
        if a.work == "save":
            save([{"p": "zpage.moy", "dc": 1}])
        said["kid"] = page.keys[page.board][0]
        sock.drop()
    print(json.dumps(said))
    return 0


if __name__ == "__main__":
    sys.exit(main())
