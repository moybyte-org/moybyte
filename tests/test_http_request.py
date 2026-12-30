"""`moybyte.http.request` (native/moy_net/moy_fetch.h's moy_fetch_request,
native/moy_net/moy_ota.h's moy_httpc_request): a request of any method with
the program's own headers and body, its reply whole or an error, over a raw
socket server that records every byte it is sent. What it holds back matters
as much as what it sends: no header reaches another address by a redirect, no
value starts a header of its own, and nothing but a GET is ever sent twice."""

import ctypes
import socket
import threading

import pytest

from runtime import dev_http, devices, moybyte
from runtime import moy_http as N
from runtime import moy_log as L
from runtime.host import net_binding as nb

TOKEN = "Authorization: Bearer abc.def-123"


class Wire:
    """A server that keeps each request's bytes and answers `replies` in
    turn, the last for good: bytes, or None to hang up unanswered. A
    connection is kept for the next request where `keep` says so."""

    def __init__(self):
        self.asked, self.connections = [], 0
        self.replies, self.keep = [ok(b"")], False
        self.s = socket.create_server(("127.0.0.1", 0))
        self.url = "http://127.0.0.1:%d" % self.s.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            self.connections += 1
            threading.Thread(target=self._talk, args=(c,), daemon=True).start()

    def _talk(self, c):
        with c:
            while True:
                got = b""
                while b"\r\n\r\n" not in got:
                    more = c.recv(65536)
                    if not more:
                        return
                    got += more
                head, _, body = got.partition(b"\r\n\r\n")
                want = 0
                for line in head.split(b"\r\n"):
                    if line.lower().startswith(b"content-length:"):
                        want = int(line.split(b":")[1])
                while len(body) < want:
                    body += c.recv(65536)
                self.asked.append((head.decode().split("\r\n"), body))
                say = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
                if say is None:
                    return
                c.sendall(say)
                if not self.keep:
                    return


def ok(body, status="200 OK", more="", sized=True):
    size = "Content-Length: %d\r\n" % len(body) if sized else ""
    return ("HTTP/1.1 %s\r\n%s%s\r\n" % (status, size, more)).encode() + body


@pytest.fixture
def wire():
    w = Wire()
    yield w
    w.s.close()


@pytest.fixture
def ask(tmp_path):
    """moybyte.http.request as a process of its own."""
    from ws_helpers import build_ws
    ws = build_ws(tmp_path)
    devices.grants = None
    pid = L.spawn("t.request")

    def go(*args, **kw):
        was = L.current()
        L.current(pid)
        try:
            return moybyte.http.request(*args, **kw)
        finally:
            L.current(was)
    go.ws, go.pid = ws, pid
    yield go
    dev_http.sweep(pid)
    N.reset()


def test_the_method_the_headers_and_the_body_arrive_as_given(wire, ask):
    wire.replies = [ok(b'{"on": true}', "201 Created")]
    r = ask(wire.url + "/api/x?y=1", "POST", TOKEN + "\nContent-Type: application/json\n",
            '{"a": "\u017e"}')
    assert r.state() == (201, 12) and r.body() == b'{"on": true}'
    (head, body), = wire.asked
    assert head[0] == "POST /api/x?y=1 HTTP/1.0"
    assert head[1] == "Host: " + wire.url[7:]               # its port, which is not 80
    assert TOKEN in head and "Content-Type: application/json" in head
    assert "Content-Length: %d" % len(body) in head and body == '{"a": "\u017e"}'.encode()


@pytest.fixture
def own():
    """What ends at 127.0.0.1 is this console's."""
    v = ctypes.c_uint8.in_dll(nb._lib(), "moy_conn_host_mine")
    v.value = 1
    yield
    v.value = 0


def test_a_request_never_reaches_the_console_itself(wire, ask, own):
    for at in (wire.url, wire.url.replace("127.0.0.1", "localhost")):
        with pytest.raises(PermissionError):
            ask(at + "/api").state()
    assert wire.asked == []


def test_a_get_sends_no_length_and_another_method_says_it_has_no_body(wire, ask):
    ask(wire.url + "/", "GET", TOKEN)
    ask(wire.url + "/", "DELETE")
    get, delete = (head for head, _ in wire.asked)
    assert not [x for x in get if x.startswith("Content-Length")]
    assert "Content-Length: 0" in delete


@pytest.mark.parametrize("args", [
    ("HEAD",), ("post",), ("GET /x",), ("",),                       # a method there is none of
    ("GET", "Host: elsewhere"), ("GET", "content-length: 5"), ("GET", "Connection: close"),
    ("GET", "Transfer-Encoding: chunked"), ("GET", "User-Agent: me"),   # the client's own
    ("GET", "no colon"), ("GET", ": no name"), ("GET", "A b: c"), ("GET", " A: b"),
    ("GET", "A: b\r\nHost: x"), ("GET", "A: b\rc"), ("GET", "A: b\0c"), ("GET", "A: b\n\nC: d"),
    ("GET", "A: " + "x" * 2048), ("POST", "", b"x" * (64 * 1024 + 1)), ("GET", "", b"", 0),
    ("GET", "", b"", N.CAP_MAX + 1)])
def test_what_the_client_refuses_is_never_sent(wire, ask, args):
    with pytest.raises(OSError) as e:
        ask(wire.url + "/", *args)
    assert e.value.args[0] == 22                            # EINVAL
    assert wire.connections == 0 and N.count(0) == 0
    assert ask.ws.leases.holders() == []                    # and the radio is let go


def test_headers_and_a_body_at_their_limits_go(wire, ask):
    line = "A: " + "x" * 2045
    assert ask(wire.url + "/", "PUT", line, b"y" * (64 * 1024)).state() == (200, 0)
    head, body = wire.asked[0]
    assert line in head and body == b"y" * (64 * 1024)


@pytest.mark.parametrize("sized", [True, False])
def test_a_reply_past_the_cap_is_an_error_and_one_at_it_is_whole(wire, ask, sized):
    wire.replies = [ok(b"x" * 100, sized=sized)]
    assert ask(wire.url + "/", cap=100).body() == b"x" * 100
    r = ask(wire.url + "/", cap=99)
    with pytest.raises(OSError) as e:
        r.state()
    assert e.value.args[0] == 28                            # ENOSPC, FULL to the other tiers


def test_a_reply_cut_short_or_coded_is_an_error(wire, ask):
    for say in (ok(b"x" * 100)[:-1], ok(b"5\r\nhello\r\n0\r\n\r\n", more="Transfer-Encoding: chunked\r\n",
                                        sized=False)):
        wire.replies = [say]
        with pytest.raises(OSError) as e:
            ask(wire.url + "/").state()
        assert e.value.args[0] == 5                         # EIO


def test_the_body_of_an_error_is_read(wire, ask):
    wire.replies = [ok(b"401: Unauthorized", "401 Unauthorized")]
    r = ask(wire.url + "/", "POST")
    assert r.state() == (401, 17) and r.body() == b"401: Unauthorized"


def test_a_reply_with_no_body_is_not_waited_for(wire, ask):
    wire.keep = True
    wire.replies = [ok(b"", "204 No Content", "Connection: keep-alive\r\n", sized=False)]
    assert ask(wire.url + "/", "POST").state() == (204, 0)


def test_a_redirect_is_the_reply_and_no_header_follows_it(wire, ask):
    other = Wire()
    try:
        for status in ("301 Moved", "302 Found", "303 See Other", "307 Temporary", "308 Permanent"):
            wire.replies = [ok(b"", status, "Location: %s/take\r\n" % other.url)]
            r = ask(wire.url + "/", "GET", TOKEN)
            assert r.state()[0] == int(status[:3])
            r.close()
        assert other.connections == 0
    finally:
        other.s.close()


def test_only_a_get_is_ever_made_again(wire, ask):
    """A kept connection the server hangs up on: the GET goes again on a
    fresh one, a POST never rides a kept one and is asked once."""
    wire.keep = True
    alive = ok(b"hi", more="Connection: keep-alive\r\n")
    wire.replies = [alive, None, alive]
    assert ask(wire.url + "/1").state() == (200, 2)
    assert ask(wire.url + "/2").state() == (200, 2)         # the second reply hung up
    assert [h[0].split()[1] for h, _ in wire.asked] == ["/1", "/2", "/2"]
    wire.replies = [None]
    r = ask(wire.url + "/3", "POST", "", b"once")
    with pytest.raises(OSError):
        r.state()
    assert [h[0].split()[1] for h, _ in wire.asked][3:] == ["/3"]

