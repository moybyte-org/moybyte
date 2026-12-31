"""`moybyte.socket` (native/moy_net/moy_sock.h): a WebSocket a program holds
open, against a real server (tests/ws_server.py) that keeps the rules, breaks
them, stalls and dies."""

import ctypes
import json
import re
import socket as sk
import subprocess
import threading
import time
from pathlib import Path

import pytest

from runtime import dev_socket, devices, moy_lease, moybyte
from runtime import moy_http as N
from runtime import moy_log as L
from runtime.host import net_binding as nb

from test_app_secrets import app, ws  # noqa: F401 -- fixtures
from ws_server import BINARY, CLOSE, PING, PONG, TEXT, WsServer, frame

TOKEN = 'not"a\\real one'


@pytest.fixture
def serve():
    made = []

    def go(talk):
        made.append(WsServer(talk))
        return made[-1]
    yield go
    N.sock_reset()
    for s in made:
        s.stop()
        assert s.errors == [], s.errors


@pytest.fixture
def one(app):  # noqa: F811
    run = app("t.one")
    yield run
    dev_socket.sweep(run.pid)


def _out():
    return ctypes.c_uint64.in_dll(nb._lib(), "moy_net_host_out").value


def _until(fn, s=10):
    end = time.time() + s
    while time.time() < end:
        got = fn()
        if got:
            return got
        time.sleep(0.002)
    raise AssertionError("nothing came")


def _closed(s):
    return _until(lambda: s.state()[0] == "closed" and s.state())


def _all(s):
    """Every message until the socket is closed and read out."""
    got = []
    while True:
        m = s.read()
        if m is not None:
            got.append(m)
        elif s.state()[0] == "closed":
            m = s.read()
            if m is None:
                return got
            got.append(m)
        else:
            time.sleep(0.001)


def test_messages_go_both_ways_and_the_first_goes_first(serve, one):
    heard = []

    def talk(c):
        c.text("welcome")
        while True:
            m = c.recv()
            if m is None:
                heard.append(c.closed)
                return
            heard.append(m[1].decode())
            c.text("you said " + m[1].decode())
    srv = serve(talk)
    s = one(moybyte.socket.open, srv.url + "/api/ws?x=1", "hello")
    assert one(s.send, "zwei \u00fc") is True
    assert [_until(s.read) for _ in range(3)] == ["welcome", "you said hello", "you said zwei \u00fc"]
    assert s.state() == ("open", "", 0) and s.read() is None
    head = srv.heads[0]
    assert head[0] == "GET /api/ws?x=1 HTTP/1.1" and "Host: 127.0.0.1:%d" % srv.port in head
    assert "Sec-WebSocket-Version: 13" in head and not [h for h in head if "Extensions" in h]
    s.close()
    s.close()
    assert s.state()[0] == "closed"
    assert _until(lambda: len(heard) == 3) and heard == ["hello", "zwei \u00fc", 1000]


HOME, LOGIN = "/api/websocket", "home-assistant"


def _keep(one, srv):
    one(moybyte.secret_set, "ha", "http://127.0.0.1:%d" % srv.port, "Authorization: Bearer " + TOKEN)


def test_the_console_signs_in_and_nobody_reads_the_token(serve, one, app):  # noqa: F811
    """The console writes the whole sign-in, with the header line's value,
    `Bearer ` gone and escaped for JSON, and only to the address it was kept
    for. The app hears from the server once it is signed in."""
    got, may = [], threading.Event()

    def talk(c):
        c.text('{"type":"auth_required","ha_version":"2026.12.3"}')
        got.append(json.loads(c.recv()[1]))
        may.wait(10)
        c.text('{"type":"auth_ok","ha_version":"2026.12.3"}')
        got.append(c.recv()[1])
        c.text("hello")
        c.text("y" * 21)
        c.close(1000)
    srv, other = serve(talk), serve(talk)
    since = L.next()
    _keep(one, srv)
    s = one(moybyte.socket.open, srv.url + HOME, "", 20, "ha", LOGIN)
    assert one(s.send, "tell me")
    _until(lambda: s.state() and got)
    for _ in range(20):
        assert s.state() == ("opening", "", 0) and s.read() is None
        time.sleep(0.002)
    may.set()
    assert _until(s.read) == "hello"
    with pytest.raises(OSError):        # the app's own cap holds from there on
        _until(s.read)
    assert _closed(s) == ("closed", "server", 1000)
    assert got == [{"type": "auth", "access_token": TOKEN}, b"tell me"]
    for run, url, text, errno in (
            (one, other.url + HOME, "", 13), (one, "wss://127.0.0.1:%d" % srv.port + HOME, "", 93),
            (app("t.two"), srv.url + HOME, "", 13), (one, srv.url + HOME, "{secret}", 22),
            (one, srv.url, "", 22), (one, srv.url + "/echo", "", 22), (one, srv.url + HOME + "?a", "", 22)):
        with pytest.raises(OSError) as e:
            run(moybyte.socket.open, url, text, 1024, "ha", LOGIN)
        assert e.value.args[0] == errno and "real one" not in str(e.value), url
    assert len(srv.heads) == 1 and other.heads == [] and N.sock_count(0) == 1
    from runtime import os_log
    assert not [t for _s, _t, _l, _q, t in os_log.records(since, 512) if "real one" in t]


def test_a_secret_goes_with_the_handshake_to_any_server(serve, one):
    """The header line kept under it, as with an http request; the first message is the program's."""
    srv, other = serve(lambda c: c.text(c.recv()[1])), serve(lambda c: None)
    _keep(one, srv)
    s = one(moybyte.socket.open, srv.url + "/live", "hi", 1024, "ha")
    assert _until(s.read) == "hi"
    assert "Authorization: Bearer " + TOKEN in srv.heads[0]
    s.close()
    for url, secret, login, errno in ((other.url, "ha", "", 13), (srv.url + HOME, "", LOGIN, 22),
                                      (srv.url + HOME, "ha", "homeassistant", 22), (srv.url, "none", "", 13)):
        with pytest.raises(OSError) as e:
            one(moybyte.socket.open, url, "", 1024, secret, login)
        assert e.value.args[0] == errno, (url, secret, login)
    assert other.heads == []


def test_a_message_in_pieces_is_one_and_a_ping_between_them_is_answered(serve, one):
    pongs = []

    def talk(c):
        c.pieces("\u00fcber" * 5000, 7)
        c.frame(TEXT, b"ab", fin=False)
        c.frame(PING, b"are you there")
        c.frame(0, b"", fin=False)
        c.frame(0, b"cd")
        pongs.append(c.one())
        c.pieces(bytes(range(256)) * 300, 1000, BINARY)
        c.text("")
        c.close(4001, "bye")
    s = one(moybyte.socket.open, serve(talk).url, "", 100000)
    assert _all(s) == ["\u00fcber" * 5000, "abcd", bytes(range(256)) * 300, ""]
    assert pongs == [(PONG, b"are you there")] and s.state() == ("closed", "server", 4001)


@pytest.mark.parametrize("size", [None, 5000])
def test_a_message_past_the_cap_is_told_and_the_socket_lives(serve, one, size):
    def talk(c):
        for n in (1 << 20, 65537, 65536):
            c.pieces(b"x" * n, size or n)
        c.text("after")
        c.recv()
    s = one(moybyte.socket.open, serve(talk).url)
    told = []
    while len(told) < 4:
        try:
            m = s.read()
            if m is not None:
                told.append(len(m) if len(m) > 9 else m)
        except OSError as e:
            assert e.args[0] == 90
            told.append(e.args[1])
    assert told == ["a message of 1048576 bytes", "a message of 65537 bytes", 65536, "after"]
    assert s.state()[0] == "open" and _out() < 1 << 20


@pytest.mark.parametrize("say, code", [
    (frame(TEXT, b"hi", mask=b"abcd"), 1002), (frame(TEXT, b"hi", rsv=4), 1002), (frame(3, b"hi"), 1002),
    (frame(11, b""), 1002), (frame(0, b"hi"), 1002), (frame(PING, b"x" * 126), 1002),
    (frame(PING, b"x", fin=False), 1002), (frame(TEXT, b"a", fin=False) + frame(TEXT, b"b"), 1002),
    (frame(CLOSE, b"x"), 1002), (b"\x81\x7e\x00\x05hello", 1002), (b"\x81\x7f" + bytes(7) + b"\x05hello", 1002),
    (b"\x81\x7f\xff" + bytes(7), 1002), (frame(TEXT, b"\xff\xfe"), 1007),
    (frame(TEXT, b"\xc3", fin=False) + frame(0, b"x"), 1007)])
def test_a_server_that_breaks_the_rules_is_told_which(serve, one, say, code):
    told = []

    def talk(c):
        c.raw(frame(TEXT, b"fine") + say)
        while c.recv() is not None:
            pass
        told.append(c.closed)
    s = one(moybyte.socket.open, serve(talk).url)
    assert _all(s) == ["fine"] and s.state() == ("closed", "protocol", code)
    assert _until(lambda: told) == [code]


def test_a_slow_reader_makes_the_server_wait_and_loses_nothing(serve, one):
    sent = [0]

    def talk(c):
        for i in range(12000):
            c.text("%05d" % i + "x" * 1000)
            sent[0] = i + 1
        c.close(1000)
    s = one(moybyte.socket.open, serve(talk).url)
    before = _out()
    _until(lambda: s.state()[0] == "open")
    for _ in range(200):
        s.state()
        time.sleep(0.002)
    assert _out() - before < 200000, "the queue is held to its size"
    assert sent[0] < 12000, "the server waits"
    assert [m[:5] for m in _all(s)] == ["%05d" % i for i in range(12000)]


def test_a_server_that_dies_in_a_message(serve, one):
    def talk(c):
        c.text("whole")
        c.raw(frame(TEXT, b"half", size=4000))
    s = one(moybyte.socket.open, serve(talk).url)
    assert _all(s) == ["whole"] and s.state() == ("closed", "lost", 0)
    with pytest.raises(OSError) as e:
        s.send("too late")
    assert e.value.args[0] == 107


def test_a_silent_server_is_asked_and_then_given_up(serve, one):
    seen = []

    def talk(c):
        while True:
            m = c.one()
            seen.append(m)
            if m is None:
                return
            if len(seen) == 1:
                c.frame(PONG, m[1])
    s = one(moybyte.socket.open, serve(talk).url)
    _until(lambda: s.state()[0] == "open")
    for want in (1, 2):
        nb._skew_clock(14000)
        s.state()
        time.sleep(0.05)
        assert len(seen) == want - 1
        nb._skew_clock(1100)
        s.state()
        _until(lambda: len(seen) == want)
        time.sleep(0.05)                # the first one's answer is on its way
        s.state()
    nb._skew_clock(9000)
    assert s.state()[0] == "open"
    nb._skew_clock(1100)
    assert s.state() == ("closed", "lost", 0) and seen[:2] == [(PING, b"")] * 2


def test_a_socket_never_reaches_the_console_itself(serve, one):
    srv = serve(lambda c: None)
    mine = ctypes.c_uint8.in_dll(nb._lib(), "moy_conn_host_mine")
    mine.value = 1
    try:
        assert _closed(one(moybyte.socket.open, srv.url))[1:] == ("network", 13)
    finally:
        mine.value = 0
    assert srv.heads == []


@pytest.mark.parametrize("answer, why", [
    (b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n", ("refused", 404)),
    (b"HTTP/1.1 302 Found\r\nLocation: ws://127.0.0.1:1/\r\n\r\n", ("refused", 302)),
    (b"HTTP/1.1 200 OK\r\n\r\nhello", ("refused", 200)), (b"SSH-2.0-x\r\n\r\n", ("protocol", 1002)),
    (b"HTTP/1.1 101 Switching Protocols\r\nSec-WebSocket-Accept: bm8=\r\n\r\n", ("protocol", 1002)),
    (b"HTTP/1.1 101 x", ("network", 104)), (b"", ("network", 104))])
def test_a_server_that_is_no_websocket(serve, one, answer, why):
    srv = serve(None)
    srv.answer = answer
    assert _closed(one(moybyte.socket.open, srv.url))[1:] == why


def test_an_extension_nobody_asked_for_ends_it(serve, one):
    srv = serve(lambda c: c.recv())
    srv.edit = lambda h: h[:-2] + "Sec-WebSocket-Extensions: permessage-deflate\r\n\r\n"
    assert _closed(one(moybyte.socket.open, srv.url))[1:] == ("protocol", 1002)


def test_no_server_and_what_is_refused_at_once(one):
    s = sk.create_server(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    assert _closed(one(moybyte.socket.open, "ws://127.0.0.1:%d" % port))[1:] == ("network", 111)
    for url, first, cap in (("http://a", "", 1), ("ws://", "", 1), ("ws://a/b c", "", 1), ("ws://a", "", 0),
                            ("ws://a", "", (256 << 10) + 1), ("ws://a", "x" * 65537, 1), ("ws://a", b"\xff", 1),
                            ("ws://a/" + "x" * 510, "", 1)):
        with pytest.raises(OSError) as e:
            one(moybyte.socket.open, url, first, cap)
        assert e.value.args[0] == 22, url
    assert N.sock_count(0) == 1


def test_what_may_be_sent(serve, one):
    got = []

    def talk(c):
        while len(got) < 4:
            got.append(c.recv()[1])
    s = one(moybyte.socket.open, serve(talk).url)
    for t in ("", "a" * 125, "b" * 126, "c" * 65536):
        s.send(t)
    assert _until(lambda: len(got) == 4) and [len(g) for g in got] == [0, 125, 126, 65536]
    assert got[3] == b"c" * 65536
    for bad, errno in (("d" * 65537, 90), (b"\xc3(", 22)):
        with pytest.raises(OSError) as e:
            s.send(bad)
        assert e.value.args[0] == errno


def test_it_goes_with_its_program_and_leaves_nothing(serve, one, app):  # noqa: F811
    """The radio held while a socket has a connection, let go when the last is
    closed; a program's end closes what it left, with every byte given back."""
    codes = []

    def talk(c):
        c.text("x" * 50000)
        while c.recv() is not None:
            pass
        codes.append(c.closed)
    srv, tag = serve(talk), "socket:%d" % one.pid
    held = moy_lease.Wifi().holders
    one(moybyte.socket.open, srv.url, "hi").close()     # what the first one makes is kept
    before = _out()
    a = one(moybyte.socket.open, srv.url, "hi")
    b = one(moybyte.socket.open, srv.url, "hi")
    assert N.sock_count(one.pid) == 2 and tag in held()
    b.close()
    assert tag in held()
    _until(lambda: N.sock_next(a.h)[1])
    one(moybyte.end, one.pid)
    assert N.sock_count(0) == 0 and tag not in held() and _out() == before
    two = app("t.two")
    c = two(moybyte.socket.open, serve(lambda c: c.close(1000)).url)
    _closed(c)
    assert "socket:%d" % two.pid not in held() and N.sock_count(two.pid) == 1
    two(moybyte.end, two.pid)
    assert N.sock_count(0) == 0


@pytest.fixture
def bye():
    """The host's socket waits for the goodbye's answer, as a board's task."""
    ms = ctypes.c_uint32.in_dll(nb._lib(), "moy_sock_host_bye")
    ms.value = 1000
    yield
    ms.value = 0


@pytest.mark.parametrize("how, least, most", (("late", 0.3, 0.9), ("never", 1.0, 1.3), ("drops", 0.1, 0.9)))
def test_a_goodbye_waits_for_its_answer_a_second_at_most(serve, one, bye, how, least, most):
    """What the server still sends is read past, and nothing of it is kept."""
    heard, done = [], threading.Event()

    def talk(c):
        heard.append(c.recv())
        while c.recv() is not None:
            pass
        heard.append(c.closed)
        if how == "never":
            done.wait(5)
            return
        for _ in range(3):
            c.text("z" * 30000)
            time.sleep(0.1 if how == "late" else 0.05)
        if how == "drops":
            return c.drop()
        c.close(1000)
    srv = serve(talk)
    one(moybyte.socket.open, serve(lambda c: c.close(1000)).url).close()
    before = _out()
    s = one(moybyte.socket.open, srv.url, "hi")
    _until(lambda: heard)
    t = time.monotonic()
    s.close()
    took = time.monotonic() - t
    done.set()
    assert heard[-1] == 1000 and least <= took < most, (heard, took)
    assert N.sock_count(0) == 0 and _out() == before


def test_a_goodbye_waits_for_nobody_with_no_link_or_no_need(serve, one, bye):
    """A close the server began, and one with the link gone."""
    ended = one(moybyte.socket.open, serve(lambda c: c.close(1000)).url)
    _closed(ended)
    done = threading.Event()

    def silent(c):
        c.recv()
        done.wait(5)
    s = one(moybyte.socket.open, serve(silent).url)
    lib = nb._lib()
    station = ctypes.c_int.in_dll(lib, "moy_net_host_station")
    ip = ctypes.c_uint32.in_dll(lib, "moy_net_host_link_ip")
    was = station.value, ip.value
    t = time.monotonic()
    ended.close()
    try:
        station.value, ip.value = 1, 0
        s.close()
    finally:
        station.value, ip.value = was
    done.set()
    assert time.monotonic() - t < 0.2


def test_four_at_once_and_no_more(serve, one):
    srv = serve(lambda c: c.recv())
    held = [one(moybyte.socket.open, srv.url) for _ in range(4)]
    with pytest.raises(OSError) as e:
        one(moybyte.socket.open, srv.url)
    assert e.value.args[0] == 28
    held[1].close()
    old = held[1]
    held[1] = one(moybyte.socket.open, srv.url)
    assert old.state()[0] == "closed" and held[1].state()[0] == "open"


def _echo(c, how):
    said = c.recv()[1].decode()
    quoted = json.dumps({"type": "auth_invalid", "message": "Auth message incorrectly formatted: Got '%s'" % said})
    if how == "refused":
        c.text(quoted)
    elif how == "plain":
        c.text(said)
    elif how == "nested":
        c.text('{"message":%s,"a":{"type":"auth_ok"},"b":[{"type":"auth_ok"}]}' % json.dumps(said + '"type":"auth_ok"'))
    elif how == "binary":
        c.frame(BINARY, said.encode())
    elif how == "long":
        c.text(quoted + " " * 5000)
    elif how == "pieces":
        c.frame(TEXT, quoted[:80].encode(), fin=False)
        c.drop()
    elif how == "reason":
        c.frame(CLOSE, b"\x03\xe8" + said.encode()[:100])


@pytest.mark.parametrize("how, why", [
    ("refused", "signin"), ("plain", "protocol"), ("nested", "protocol"), ("binary", "protocol"),
    ("long", "protocol"), ("pieces", "lost"), ("reason", "server")])
def test_a_server_that_quotes_the_sign_in_tells_the_app_nothing(serve, one, how, why):
    """Home Assistant quotes a sign-in it does not like, token and all."""
    srv = serve(lambda c: _echo(c, how))
    since = L.next()
    _keep(one, srv)
    s = one(moybyte.socket.open, srv.url + HOME, "", 65536, "ha", LOGIN)
    assert _all(s) == [] and s.state()[1] == why and "real one" not in str(s.state())
    from runtime import os_log
    assert not [t for _s, _t, _l, _q, t in os_log.records(since, 512) if "real one" in t]


def test_it_needs_the_http_permission(one, monkeypatch):
    monkeypatch.setattr(devices, "grants", lambda pid: ("prefs",))
    with pytest.raises(OSError) as e:
        one(moybyte.socket.open, "ws://127.0.0.1:1")
    assert e.value.args[0] == 1 and "socket" not in devices.apis()


def test_python_s_words_are_the_driver_s():
    why = nb._lib().moy_sock_why
    why.restype = ctypes.c_char_p
    assert tuple(why(i).decode() for i in range(10)) == dev_socket.WHY + ("",)


# -- a Lua program, and a handle -----------------------------------------------------------

from test_device_objects import _run, _start, stand_ins  # noqa: E402,F401
from test_dev_handles import HTTP, H, _end, _kclose, _kget, _kopen, _kread, _kwrite  # noqa: E402

LUA = """
SAID = {}
local function say(...) SAID[#SAID + 1] = table.concat({...}, ",") end
function _init()
  moybyte.secret_set("ha", "http://127.0.0.1:%(port)d", "Authorization: Bearer abc")
  S, WHY = moybyte.socket.open("%(url)s", "abc!", 1000)
  S:on(function()
    local m, how, n = S:read()
    while m or how == "long" do
      say(m or "-", how or "", n or "")
      m, how, n = S:read()
    end
    local st, why, k = S:state()
    if st == "closed" and not DONE then DONE = true; say(st, why, k) end
  end)
  S:send("more")
  _, BAD = moybyte.socket.open("http://x")
  _, NONE = moybyte.socket.open("ws://127.0.0.1:1/api/websocket", "", 9, "ha", "home-assistant")
end
function _update() ALL = table.concat(SAID, ";") end
function _draw() end
function late() local r, why = S:send("x"); S:close(); local a, b = S:read(); return tostring(r) .. tostring(why) .. tostring(a) .. tostring(b) .. S:state() end
"""


def test_a_lua_app_hears_of_its_messages_and_need_not_ask(tmp_path, stand_ins, serve):  # noqa: F811
    got = []

    def talk(c):
        c.text("welcome")
        got.extend([c.recv()[1], c.recv()[1]])
        c.text("y" * 1001)
        c.frame(BINARY, b"\x00\x01")
        c.text("last")
        c.close(4000)
    srv = serve(talk)
    ws, p, drv, _since = _start(tmp_path, "lua", "http", LUA % {"port": srv.port, "url": srv.url})
    _until(lambda: _run(ws, p, drv, []) or "closed" in (p.lua.get_global("ALL") or ""))
    assert got == [b"abc!", b"more"]
    assert p.lua.get_global("ALL") == "welcome,,;-,long,1001;\x00\x01,binary,;last,,;closed,server,4000"
    assert p.lua.get_global("BAD") and p.lua.get_global("NONE")
    print(p.lua.get_global("BAD"), p.lua.get_global("NONE"))


def test_a_compiled_program_s_handle(serve):
    def talk(c):
        c.text(c.recv()[1])
        c.text("z" * 40)
        c.frame(BINARY, b"\x01")
        c.close(4002)
    pid = L.spawn("t.sock")
    try:
        h = _kopen(pid, "socket", "url=%s first=5 cap=20" % serve(talk).url, HTTP)
        assert h > 0 and _kget(pid, h, "state") == 1 and _kget(pid, h, "next") == -1
        assert _kwrite(pid, h, b"he") == 2 and _kwrite(pid, h, b"llo") == 3
        _until(lambda: _kget(pid, h, "state") == 3)
        assert _kget(pid, h, "next") == 5 and _kread(pid, h, 4) == H.FULL and _kread(pid, h, 5) == b"hello"
        assert _kget(pid, h, "next") == 40 and _kget(pid, h, "long") == 1 and _kread(pid, h, 9) == b""
        assert _kget(pid, h, "binary") == 1 and _kread(pid, h, 9) == b"\x01" and _kget(pid, h, "next") == -1
        assert (_kget(pid, h, "why"), _kget(pid, h, "number")) == (4, 4002)
        assert _kwrite(pid, h, b"x") == H.ABSENT and _kget(pid, h, "what") == H.BAD
        for bad in ("", "url=ws://a first=x", "url=ws://a warp=1", "url=http://a", "url=ws://a cap=0"):
            assert _kopen(pid, "socket", bad, HTTP) == H.BAD, bad
        assert _kopen(pid, "socket", "url=ws://a", 0) == H.DENIED
        assert _kclose(pid, h) == 0
    finally:
        _end(pid)


def test_the_reference_s_way_to_connect_again(tmp_path, stand_ins, serve):  # noqa: F811
    """docs/api_reference.md's program as it stands: taken, lost, connected
    again after its pause, refused, and quiet from then on."""
    import os
    with open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "docs", "api_reference.md")) as f:
        text = f.read().split("### `moybyte.socket`")[1].split("```lua\n")[1].split("```")[0]
    asked = []

    def talk(c):
        asked.append((time.time(), c.recv()[1]))
        if len(asked) == 1:
            c.text('{"type":"auth_ok"}')
            c.recv()
            c.text("hello")
            c.drop()
        elif len(asked) == 3:
            c.text('{"type":"auth_invalid"}')
            c.recv()
        else:
            c.drop()
    srv = serve(talk)
    text = text.replace("192.168.1.5:8123", "127.0.0.1:%d" % srv.port).replace("wait = 1000 ", "wait = 200 ").replace(
        "wait = true, 1000", "wait = true, 100")
    ws, p, drv, _since = _start(tmp_path, "lua", "http", """
HEARD, SUBS = 0, 0
function heard(m) HEARD = HEARD + 1 end
function subscribe() SUBS = SUBS + 1; s:send("tell me") end
moybyte.secret_set("home", "http://127.0.0.1:%d", "Authorization: Bearer abc")
%s
function _init() connect() end
function _update() W = wait; GONE = s == nil and 1 or 0 end
function _draw() end
""" % (srv.port, text))
    _until(lambda: _run(ws, p, drv, []) or len(asked) == 3 and p.lua.get_global("GONE"))
    end = time.time() + 1
    while time.time() < end:
        _run(ws, p, drv, [])
    assert [a[1] for a in asked] == [b'{"type":"auth","access_token":"abc"}'] * 3
    assert p.lua.get_global("W") == 400 and (p.lua.get_global("HEARD"), p.lua.get_global("SUBS")) == (1, 1)
    assert N.sock_count(0) == 0


def test_an_image_without_a_station_links_the_socket():
    """The unix port has the socket and neither the station nor the host's
    twin of it: a call to what only those define fails its link, and a build
    older than moy_sock.c says so here (StaleBuild)."""
    from unix_mp import require_unix_mp
    exe = require_unix_mp("moy_http", why="the socket in an image with no station")
    got = subprocess.run([str(exe), "-c", "import moy_http; print(moy_http.sock_count(0))"],
                         capture_output=True, text=True, timeout=30)
    assert got.stdout == "0\n", got.stderr


def test_the_station_s_gate_is_asked_through_the_port():
    """moy_net_online is the station's (or the host twin's): any other file
    asks moy_net_open, which an image with neither answers too."""
    net = Path(__file__).resolve().parent.parent / "native"
    asks = {p.name for p in net.glob("*/*.c") if re.search(r"\bmoy_net_online\b", p.read_text(encoding="utf-8"))}
    assert asks == {"moy_net_port.c", "moy_wifi.c", "moy_net_host.c"}


def test_a_service_s_handler_may_ask_the_console(tmp_path, monkeypatch, serve):
    """Each handler of a device is called so that a console call in it may wait (moy_app_lua_dev.c's
    `told`): a socket's, and two requests' of one message."""
    from runtime import scheduler
    from test_lua_services import _cart, _frames, _texts, boot_on_fixture, build_desktop_ws, make_drv
    scheduler.SCHED.reset()
    boot_on_fixture(monkeypatch)
    ws = build_desktop_ws(tmp_path)
    drv = make_drv(ws)

    def talk(c):
        c.text("one")
        c.recv()
    srv = serve(talk)
    web = serve(None)
    web.answer = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nhi"
    since = L.next()
    cart = dict(_cart("""
local said = 0
local function tell(what)
  print(what .. " " .. type(moybyte.notify(what, "came")) .. " " .. type(moybyte.installed()))
  said = said + 1
end
local s = moybyte.socket.open("%s")
s:on(function() if s:read() then tell("socket") end end)     -- (its message is here by now)
local function done(r) tell("http " .. r:body()) end
moybyte.http.get("%s", 1024, done)
moybyte.http.get("%s", 1024, done)
moybyte.every(1000, function() end)
""" % (srv.url, web.url.replace("ws:", "http:"), web.url.replace("ws:", "http:"))),
                permissions=["http", "notifications", "installed"])
    ws.consent.record(cart["id"], cart["permissions"])
    pid = scheduler.SCHED.start(cart, have=("wifi",), ws=ws)
    try:
        for _ in range(100):
            _frames(drv, 30)
            if len(_texts(since, pid)) >= 4:
                break
        assert sorted(_texts(since, pid)[1:]) == ["http hi number table"] * 2 + ["socket number table"]
    finally:
        scheduler.SCHED.reset()
