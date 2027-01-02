"""A response that stops short of what its server promised is a failure to
every reader of the kernel's client (native/moy_net/moy_ota.c's body_read),
never a body: one short of its Content-Length, and a chunked one with no last
chunk. One that promised nothing ends with its connection."""

import errno
import time

import pytest
from test_dev_handles import HTTP, _kclose, _kget, _kopen, _kread
from test_http_request import Wire, ok

from runtime import cart_index as ci
from runtime import dev_handles as H
from runtime import dev_http, devices, moybyte
from runtime import moy_http as N
from runtime import moy_log as L
from runtime.host import net_binding as nb

BODY = bytes(range(251)) * 40
CHUNKED = "Transfer-Encoding: chunked\r\n"


def chunks(body, k=3000):
    parts = [body[i:i + k] for i in range(0, len(body), k)]
    return b"".join(b"%x;a=b\r\n%s\r\n" % (len(p), p) for p in parts)


LAST = b"0\r\nA-Trailer: 1\r\n\r\n"
FRAMED = chunks(BODY)
# what the server sends, and what of it is the body, or None for a body cut short
SAYS = {
    "whole": (ok(BODY), BODY),
    "more than promised": (ok(BODY) + b"more", BODY),
    "no length": (ok(BODY, sized=False), BODY),
    "chunked": (ok(FRAMED + LAST, more=CHUNKED, sized=False), FRAMED + LAST),
    "empty": (ok(b""), b""),
    "a byte short": (ok(BODY)[:-1], None),
    "only its head": (ok(BODY)[:-len(BODY)], None),
    "half": (ok(BODY)[:-len(BODY) // 2], None),
    "no last chunk": (ok(FRAMED, more=CHUNKED, sized=False), None),
    "half a chunk": (ok(FRAMED[:-1000], more=CHUNKED, sized=False), None),
    "half the last chunk": (ok(FRAMED + LAST[:-2], more=CHUNKED, sized=False), None),
}


@pytest.fixture
def wire():
    w = Wire()
    yield w
    w.s.close()


@pytest.fixture
def app(tmp_path):
    """moybyte.http as a process of its own."""
    from ws_helpers import build_ws
    ws = build_ws(tmp_path)
    devices.grants = None
    pid = L.spawn("t.cut")
    was = L.current()
    L.current(pid)
    yield moybyte.http
    L.current(was)
    dev_http.sweep(pid)
    N.reset()
    assert ws is not None


def kept(app, url):
    return app.get(url, cap=65536).body()


def asked(app, url):
    return app.request(url, cap=65536).body()


def streamed(app, url, window=700, nap=0.0, start=0):
    r = app.stream(url, window=window, start=start)
    got = bytearray()
    t0 = time.monotonic()
    while True:
        r.state()
        piece = r.read(333)
        got += piece
        if not piece and r.ended():
            return bytes(got)
        assert time.monotonic() - t0 < 20
        time.sleep(nap)


def slowly(app, url):
    return streamed(app, url, window=4096, nap=0.005)


def from_a_byte(app, url):
    return streamed(app, url, window=65536, start=100)


def blocking(app, url, *span):
    h, _, _ = nb.http_open(url, "t", *span)
    try:
        got = bytearray()
        buf = bytearray(1000)
        while True:
            try:
                n = nb.http_readinto(h, buf)
            except OSError:
                with pytest.raises(OSError):        # asked again, it is no end either
                    nb.http_readinto(h, buf)
                raise
            if not n:
                return bytes(got)
            got += buf[:n]
    finally:
        nb.http_close(h)


def ranged(app, url):
    return blocking(app, url, 100, len(BODY))


@pytest.mark.parametrize("read", [kept, asked, streamed, slowly, from_a_byte, blocking, ranged])
@pytest.mark.parametrize("say", SAYS)
def test_a_body_is_whole_or_a_failure(wire, app, read, say):
    wire.replies = [SAYS[say][0]]
    body = SAYS[say][1]
    if read is asked and "chunked" == say:
        body = None                                 # a request's reply is never transfer-coded
    if body is not None:
        assert read(app, wire.url + "/") == body
        return
    with pytest.raises(OSError) as e:
        read(app, wire.url + "/")
    assert e.value.args[0] == errno.EIO


def test_what_came_of_a_stream_cut_short_is_still_there_to_take(wire, app):
    wire.replies = [ok(b"x" * 100)[:-40]]
    r = app.stream(wire.url + "/")
    t0 = time.monotonic()
    while r._st()[0] != N.FAILED:
        N.run()
        assert time.monotonic() - t0 < 10
    assert not r.ended() and r.available() == 60
    buf = bytearray(100)
    assert r.readinto(buf) == 60 and buf[:60] == b"x" * 60 and r.available() == 0


@pytest.mark.parametrize("cfg", ["cap=65536", "window=65536"])
def test_a_handle_s_body_cut_short_reads_io(wire, app, cfg):
    """The compiled tiers' and Lua's handle."""
    wire.replies = [ok(BODY)[:-10]]
    pid = L.spawn("t.handle")
    h = _kopen(pid, "http", "url=%s/ %s" % (wire.url, cfg), HTTP)
    t0 = time.monotonic()
    while _kget(pid, h, "errno") == 0:
        N.run()
        assert time.monotonic() - t0 < 10
    assert _kget(pid, h, "errno") == errno.EIO and _kget(pid, h, "status") == H.IO
    assert _kget(pid, h, "ended") == 0 and _kread(pid, h, 64) == b""
    assert _kclose(pid, h) == 0


def test_a_connection_whose_body_was_cut_is_not_kept(wire, app):
    wire.replies = [ok(BODY, more="Connection: keep-alive\r\n")[:-10],
                    ok(BODY, more="Connection: keep-alive\r\n")]
    with pytest.raises(OSError):
        kept(app, wire.url + "/")
    assert kept(app, wire.url + "/") == BODY and wire.connections == 2


def test_a_download_cut_short_goes_on_from_the_byte_it_reached(app):
    """Get Carts' over the http worker: what a cut one still held is asked for
    again, and the whole hashes as the index says."""
    import hashlib
    from types import SimpleNamespace

    from test_ota_goes_on import Script, part

    srv = Script(BODY, part(6000), part(1500), part())
    job = SimpleNamespace(net=ci.Worker(None, app), scratch=bytearray(1000), t_net=0, done=0)
    url = srv.url
    f = ci._Fetched(job, ci._request(job.net, url), len(BODY), hashlib.sha256(BODY).hexdigest(), "it", url)
    f.again = True                                  # its first head is waited for as a later one's is
    t0 = time.monotonic()
    while f.left:
        if f.ready():
            f.readinto(job.scratch)
        assert time.monotonic() - t0 < 20
    f.finish()
    srv.end()
    assert f.checked and len(srv.starts) == 3 and srv.starts[0] == 0
