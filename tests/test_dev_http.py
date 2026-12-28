"""The `http` device API (runtime/system/dev_http.py over
native/moy_net/moy_fetch.h; docs/os_2026-11/hardware.md section 1): a GET
served off the VM's thread by the kernel's client against a local server, its
NET record waking the process, https refused where the console cannot verify
a certificate (the host; a redirect's hop too), the permission, the sweep, and the radio lease taken on every way in and let
go on every way out."""

import errno
import http.server
import socket
import threading

import pytest

from runtime import app_perms as P
from runtime import dev_http, devices, moybyte
from runtime import moy_http as N
from runtime import moy_input as mi
from runtime import moy_log as L


BIG = bytes(range(251)) * 2000             # past the cap and many windows


class _H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 -- the stdlib's name
        if self.path == "/hello":
            body = b"hello, moybyte"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path in ("/big", "/big-ranged"):
            ask = self.headers.get("Range") or ""
            body = BIG
            if self.path == "/big-ranged" and ask.startswith("bytes=") and ask.endswith("-"):
                start = int(ask[6:-1])
                body = BIG[start:]
                self.send_response(206)
                self.send_header("Content-Range", "bytes %d-%d/%d"
                                 % (start, len(BIG) - 1, len(BIG)))
            else:
                self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/tls":
            self.send_response(302)
            self.send_header("Location", "https://example.com/")
            self.end_headers()
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def server():
    s = http.server.HTTPServer(("127.0.0.1", 0), _H)
    t = threading.Thread(target=s.serve_forever, daemon=True)
    t.start()
    yield "http://127.0.0.1:%d" % s.server_address[1]
    s.shutdown()


@pytest.fixture
def ws(tmp_path):
    from ws_helpers import build_ws
    w = build_ws(tmp_path)
    devices.grants = None                   # a bare pid is not a run of this console
    yield w
    for pid in list({r.owner for r in dev_http._open.values()}):
        dev_http.sweep(pid)
    dev_http.auto_run = True
    devices.grants = None
    N.reset()


def _as(pid, fn):
    was = L.current()
    L.current(pid)
    try:
        return fn()
    finally:
        L.current(was)


def test_a_get_returns_the_body_and_holds_the_radio_while_it_runs(ws, server):
    pid = L.spawn("t.http")
    dev_http.auto_run = False
    r = _as(pid, lambda: moybyte.http.get(server + "/hello"))
    assert r.state() is None
    assert ws.leases.holders() == ["http:%d" % pid] and ws.wifi.radio is True
    N.run()
    assert r.state() == (200, 14)
    assert r.body() == b"hello, moybyte"
    assert ws.leases.holders() == [] and ws.wifi.radio is False
    r.close()
    assert N.count(0) == 0


def test_a_stream_brings_a_body_of_any_length_through_its_window(ws, server):
    """moy_fetch_stream: the body comes through a window the worker fills and
    the reader takes, never more of it held than the window, however long it
    is (here twice the cap of a whole get); the radio is held until it ends."""
    assert len(BIG) > N.CAP_MAX
    pid = L.spawn("t.http")
    r = _as(pid, lambda: dev_http.stream(server + "/big", 4096))
    got = bytearray()
    buf = bytearray(1500)
    while True:
        st = r.state()
        if st is None:
            continue
        assert st == (200, None)
        assert r.available() <= 4096
        n = r.readinto(buf)
        got += buf[:n]
        if not n and r.ended():
            break
    assert bytes(got) == BIG
    assert ws.leases.holders() == ["http:%d" % pid]
    r.close()
    assert ws.leases.holders() == [] and N.count(0) == 0


def _drain(r):
    got = bytearray()
    buf = bytearray(1500)
    while True:
        st = r.state()
        if st is None:
            continue
        n = r.readinto(buf)
        got += buf[:n]
        if not n and r.ended():
            return st, bytes(got)


@pytest.mark.parametrize("start", [1, 4096, len(BIG) - 1])
def test_a_stream_from_a_byte_asks_for_the_rest(ws, server, start):
    """moy_fetch_stream_from: a Range from `start` on, which a server that
    honours it answers 206 with the rest of the body, and one that does not
    200 with all of it (how an install goes on with a download that broke
    off, runtime/carts/cart_index.py's _Fetched)."""
    pid = L.spawn("t.http")
    r = _as(pid, lambda: dev_http.stream(server + "/big-ranged", 4096, start))
    assert _drain(r) == ((206, None), BIG[start:])
    r.close()
    r = _as(pid, lambda: dev_http.stream(server + "/big", 4096, start))
    assert _drain(r) == ((200, None), BIG)
    r.close()
    assert N.count(0) == 0 and ws.leases.holders() == []


def test_a_stream_ends_with_its_length_where_the_server_leaves_the_connection_open(ws):
    """An HTTP/1.1 server that says nothing of the connection keeps it, and need not close it to
    end a body whose length it gave."""
    done = threading.Event()
    with socket.create_server(("127.0.0.1", 0)) as at:
        def serve():
            c, _ = at.accept()
            c.recv(4096)
            c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(BIG) + BIG)
            left.append(not done.wait(10))
            c.close()
        left, t = [], threading.Thread(target=serve, daemon=True)
        t.start()
        pid = L.spawn("t.http")
        r = _as(pid, lambda: dev_http.stream("http://127.0.0.1:%d/big" % at.getsockname()[1], 4096))
        assert _drain(r) == ((200, None), BIG)
        done.set()
        t.join()
        r.close()
        assert left == [False]


def test_a_stream_that_brings_nothing_more_fails_and_one_nobody_reads_waits(ws):
    """A server gone quiet part way ends the stream with ETIMEDOUT after 15 seconds of room for
    more; the same silence while the window is full is its reader's."""
    from runtime.host import net_binding as nb
    done = threading.Event()
    with socket.create_server(("127.0.0.1", 0)) as at:
        def serve():
            c, _ = at.accept()
            c.recv(4096)
            c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(BIG) + BIG[:6000])
            done.wait(20)
            c.close()
        t = threading.Thread(target=serve, daemon=True)
        t.start()
        pid = L.spawn("t.http")
        r = _as(pid, lambda: dev_http.stream("http://127.0.0.1:%d/big" % at.getsockname()[1], 4096))
        try:
            while r.state() is None or r.available() < 4096:
                pass
            nb._skew_clock(16000)
            assert r.state() == (200, None) and r.available() == 4096
            got, buf = 0, bytearray(1500)
            while got < 6000:
                assert r.state() == (200, None)
                got += r.readinto(buf)
            assert r.state() == (200, None) and not r.ended()
            nb._skew_clock(16000)
            with pytest.raises(OSError) as e:
                r.state()
                r.state()
            assert e.value.errno == errno.ETIMEDOUT
        finally:
            done.set()
            t.join()
            r.close()


def test_a_stream_closed_part_way_gives_its_slot_and_the_radio_back(ws, server):
    pid = L.spawn("t.http")
    r = _as(pid, lambda: dev_http.stream(server + "/big", 4096))
    while r.state() is None:
        pass
    assert r.readinto(bytearray(100)) == 100
    r.close()
    assert N.count(0) == 0 and ws.leases.holders() == []


def test_a_404_is_a_response_and_a_refused_connection_an_errno(ws, server):
    pid = L.spawn("t.http")
    r = _as(pid, lambda: moybyte.http.get(server + "/nope"))
    assert r.state() == (404, 0)
    r2 = _as(pid, lambda: moybyte.http.get("http://127.0.0.1:1/"))
    with pytest.raises(OSError) as e:
        r2.state()
    assert e.value.errno == errno.ECONNREFUSED
    assert ws.leases.holders() == []


def test_https_is_refused_where_nothing_verifies_and_so_is_a_redirect_to_it(ws, server):
    assert moybyte.http.tls() is False and N.tls() == 0      # the host's client is plain TCP
    pid = L.spawn("t.http")
    with pytest.raises(OSError) as e:
        _as(pid, lambda: moybyte.http.get("https://example.com/"))
    assert e.value.errno == errno.EPROTONOSUPPORT
    assert ws.leases.holders() == []
    r = _as(pid, lambda: moybyte.http.get(server + "/tls"))
    with pytest.raises(OSError) as e:
        r.state()
    assert e.value.errno == errno.EPROTONOSUPPORT
    assert ws.leases.holders() == []


def test_the_finished_request_wakes_its_process(ws, server):
    was = moybyte.WAKES.table
    moybyte.bind(mi.kernel())
    try:
        pid = L.spawn("t.http")
        dev_http.auto_run = False
        seen = []
        r = _as(pid, lambda: moybyte.http.get(server + "/hello", on_done=seen.append))
        out = [0] * 8
        assert moybyte.WAKES.pending(out) == 0
        N.run()
        n = moybyte.WAKES.pending(out)
        for wid in out[:n]:
            _as(pid, lambda: moybyte.WAKES.call(wid))
        assert seen == [r] and r.body() == b"hello, moybyte"
        moybyte.end(pid)
        assert moybyte.WAKES.count(pid) == 0 and N.count(0) == 0
    finally:
        moybyte.WAKES.table = None
        if was is not None:
            moybyte.bind(was)


def test_a_process_ending_mid_request_closes_it_and_lets_the_radio_go(ws, server):
    pid = L.spawn("t.http")
    dev_http.auto_run = False
    r = _as(pid, lambda: moybyte.http.get(server + "/hello"))
    assert ws.leases.holders() == ["http:%d" % pid]
    moybyte.end(pid)
    assert N.count(pid) == 0 and ws.leases.holders() == [] and ws.wifi.radio is False
    with pytest.raises(OSError) as e:
        r.readinto(bytearray(4))
    assert e.value.errno == errno.EBADF


def test_a_process_killed_mid_request_lets_go_its_hold_and_no_other(ws, server):
    """Each process's requests hold the radio under its own pid: killing one
    mid-request lets exactly its hold go (the lease table's sweep of its
    rows), and the other process's request keeps the radio up."""
    a, b = L.spawn("t.http"), L.spawn("t.http")
    dev_http.auto_run = False
    ra = _as(a, lambda: moybyte.http.get(server + "/hello"))
    rb = _as(b, lambda: moybyte.http.get(server + "/hello"))
    assert sorted(ws.leases.holders()) == sorted(["http:%d" % a, "http:%d" % b])
    moybyte.end(a)
    assert ws.leases.holders() == ["http:%d" % b] and ws.wifi.radio is True
    assert N.count(a) == 0 and N.count(b) == 1
    N.run()
    assert rb.state() == (200, 14) and rb.body() == b"hello, moybyte"
    assert ws.leases.holders() == [] and ws.wifi.radio is False
    rb.close()
    with pytest.raises(OSError):
        ra.state()


def test_close_mid_request_lets_the_radio_go(ws, server):
    pid = L.spawn("t.http")
    dev_http.auto_run = False
    r = _as(pid, lambda: moybyte.http.get(server + "/hello"))
    r.close()
    assert ws.leases.holders() == [] and N.count(0) == 0
    N.run()
    assert N.count(0) == 0


def test_a_get_needs_the_permission(ws, server):
    pid = L.spawn("t.http")
    devices.grants = lambda p: ("network",) if p == pid else None
    with pytest.raises(OSError) as e:
        _as(pid, lambda: moybyte.http.get(server + "/hello"))
    assert e.value.errno == errno.EPERM and ws.leases.holders() == []
    devices.grants = lambda p: ("http",) if p == pid else None
    assert _as(pid, lambda: moybyte.http.get(server + "/hello")).state()[0] == 200


def test_the_permission_row_and_its_absence_without_wifi(ws):
    assert P.line("http") == "Fetch pages from the internet and your network"
    assert P.row("http")[P.NEEDS] == "wifi"
    cart = {"id": "t.h", "runtime": "python", "permissions": ["http"], "required": ["http"]}
    ok, _why = P.check(cart, None, P.services(ws))[:2]
    assert ok
    ws.wifi = None
    assert moybyte.http is None
    assert not P.check(cart, None, P.services(ws))[0]
