"""An app's secrets (`moybyte.secret_set`, `secret_has`, and the `secret` of
`moybyte.http.request`; native/moy_net/moy_vault.h, runtime/system/
app_secrets.py): a header line kept under the app and one address, put on the
wire by the console and handed back to nobody."""

import os

import pytest

from runtime import app_perms, app_secrets, moy_evq, scheduler as S
from runtime import dev_http, devices, moybyte
from runtime import moy_http as N
from runtime import moy_log as L

from test_http_request import Wire, ok
from ws_helpers import build_ws

LINE = "Authorization: Bearer not-a-real-one"


@pytest.fixture
def wire():
    w = Wire()
    yield w
    w.s.close()


@pytest.fixture
def ws(tmp_path):
    w = build_ws(tmp_path)
    devices.grants = None
    N.vault_reset()
    yield w
    for pid in list({r.owner for r in dev_http._open.values()}):
        dev_http.sweep(pid)
    N.vault_reset()
    N.reset()


@pytest.fixture
def app(ws, monkeypatch):
    """`app("t.one")` runs `fn(*args)` as a process of that app."""
    pids = {}

    def as_(name):
        if name not in pids:
            pids[name] = L.spawn(name)
            assert moy_evq.open(pids[name], name, "", False) == moy_evq.OK

        def run(fn, *args, **kw):
            was = L.current()
            L.current(pids[name])
            try:
                return fn(*args, **kw)
            finally:
                L.current(was)
        run.pid = pids[name]
        return run
    was = S.SCHED.app_of
    S.SCHED.app_of = lambda pid: next((n for n, p in pids.items() if p == pid), None)
    yield as_
    S.SCHED.app_of = was
    for pid in pids.values():
        moy_evq.close(pid)


def _asks(run, url, secret="ha"):
    r = run(moybyte.http.request, url, "GET", "X-Own: 1", b"", 1024, secret)
    try:
        return r.state()
    finally:
        r.close()


def test_the_console_puts_the_line_on_the_request_it_was_given_for(app, wire):
    one = app("t.one")
    assert one(moybyte.secret_has, "ha") == 0
    assert one(moybyte.secret_set, "ha", wire.url, LINE) == 1
    assert one(moybyte.secret_has, "ha") == 1
    assert _asks(one, wire.url + "/api/")[0] == 200
    assert _asks(one, wire.url + "/api/", "")[0] == 200
    with_it, without = (head for head, _ in wire.asked)
    assert with_it.count(LINE) == 1 and "X-Own: 1" in with_it
    assert LINE not in without


def test_a_secret_goes_to_its_own_scheme_host_and_port_alone(app, wire):
    one, other = app("t.one"), Wire()
    try:
        port = wire.url.rsplit(":", 1)[1]
        one(moybyte.secret_set, "ha", wire.url, LINE)
        for url in (other.url, "http://localhost:" + port, "http://127.0.0.1", "http://127.0.0.1.x:" + port):
            with pytest.raises(OSError) as e:
                _asks(one, url + "/")
            assert e.value.args[0] == 13                    # EACCES, DENIED to the other tiers
        assert other.connections == wire.connections == 0 and N.count(0) == 0
    finally:
        other.s.close()


def test_a_stream_carries_one_too_and_goes_nowhere_else(app, wire):
    """`moybyte.http.stream`'s `secret`: the list of a whole house is longer
    than any reply a request keeps."""
    import time
    one, other = app("t.one"), Wire()
    wire.replies = [ok(b"0123456789" * 9000)]
    try:
        one(moybyte.secret_set, "ha", wire.url, LINE)
        r = one(moybyte.http.stream, wire.url + "/all", 4096, 0, "ha")
        got, until = b"", time.time() + 10
        while not r.ended() and time.time() < until:
            r.state()
            got += r.read()
        r.close()
        assert got == b"0123456789" * 9000 and wire.asked[0][0].count(LINE) == 1
        with pytest.raises(OSError) as e:
            one(moybyte.http.stream, other.url + "/", 4096, 0, "ha")
        assert e.value.args[0] == 13
        wire.replies = [ok(b"", "302 Found", "Location: %s/x\r\n" % other.url)]
        r = one(moybyte.http.stream, wire.url + "/moved", 4096, 0, "ha")
        until = time.time() + 5
        while not r.state()[0] and time.time() < until:
            pass
        assert r.state()[0] == 302 and other.connections == 0
        r.close()
    finally:
        other.s.close()


def test_a_secret_is_its_app_s_alone(app, wire):
    one, two = app("t.one"), app("t.two")
    one(moybyte.secret_set, "ha", wire.url, LINE)
    assert two(moybyte.secret_has, "ha") == 0
    with pytest.raises(OSError):
        _asks(two, wire.url + "/")
    two(moybyte.secret_set, "ha", wire.url, "X-Two: 2")
    assert _asks(one, wire.url + "/")[0] == _asks(two, wire.url + "/")[0] == 200
    assert LINE in wire.asked[0][0] and LINE not in wire.asked[1][0]
    app_secrets.forget("t.one")
    assert one(moybyte.secret_has, "ha") == 0 and two(moybyte.secret_has, "ha") == 1


def test_an_empty_line_forgets_it_and_another_takes_its_place(app, wire):
    one = app("t.one")
    one(moybyte.secret_set, "ha", wire.url, LINE)
    one(moybyte.secret_set, "ha", wire.url, "X-New: 1")
    assert _asks(one, wire.url + "/")[0] == 200
    assert "X-New: 1" in wire.asked[0][0] and LINE not in wire.asked[0][0]
    assert one(moybyte.secret_set, "ha", "", "") == 1 and one(moybyte.secret_has, "ha") == 0


@pytest.mark.parametrize("name, address, line", [
    ("", "http://a", LINE), ("Ha", "http://a", LINE), ("-", "http://a", LINE), ("a/b", "http://a", LINE),
    ("x" * 33, "http://a", LINE), ("ha", "a", LINE), ("ha", "ftp://a", LINE),
    ("ha", "http://a/path", LINE), ("ha", "http://a:0", LINE), ("ha", "http://a", "no colon"),
    ("ha", "http://a", "A: b\nB: c"), ("ha", "http://a", "Host: b"), ("ha", "http://a", "A: b\r"),
    ("ha", "http://a", "A: " + "x" * 510), ("ha", "http://a", None), ("ha\0", "http://a", LINE)])
def test_what_is_no_secret_is_refused(app, name, address, line):
    one = app("t.one")
    with pytest.raises(ValueError):
        one(moybyte.secret_set, name, address, line)


def test_an_address_is_one_whatever_its_letters_and_its_plain_port(app):
    one = app("t.one")
    one(moybyte.secret_set, "ha", "http://Home.Local/", LINE)
    dev_http.auto_run = False
    try:
        for url in ("http://home.local/api", "http://HOME.local:80/api"):
            one(moybyte.http.request, url, "GET", "", b"", 1024, "ha").close()
        with pytest.raises(OSError):
            one(moybyte.http.request, "https://home.local/api", "GET", "", b"", 1024, "ha")
    finally:
        dev_http.auto_run = True


def test_the_console_keeps_eight_and_says_when_it_is_full(app):
    one, two = app("t.one"), app("t.two")
    for i in range(8):
        assert (one if i % 2 else two)(moybyte.secret_set, "k%d" % i, "http://a", LINE) == 1
    with pytest.raises(OSError) as e:
        one(moybyte.secret_set, "more", "http://a", LINE)
    assert e.value.args[0] == 28
    assert one(moybyte.secret_set, "k1", "http://a", "A: new") == 1     # one it has it still changes


def test_no_call_hands_a_secret_back(app, wire, ws):
    """The module's rows are the whole of its face: set, has, forget, reset;
    and the settings, the sync's files, the log and the app's prefs never
    held it."""
    assert sorted(n for n in dir(N) if n.startswith("vault_")) == [
        "vault_forget", "vault_has", "vault_reset", "vault_set"]
    one = app("t.one")
    since = L.next()
    one(moybyte.secret_set, "ha", wire.url, LINE)
    _asks(one, wire.url + "/")
    from runtime import os_log
    assert not [t for _s, _t, _l, _q, t in os_log.records(since, 512) if "not-a-real-one" in t]
    for folder, _dirs, files in os.walk(os.path.dirname(str(ws.carts_root))):
        for f in files:
            with open(os.path.join(folder, f), "rb") as h:
                assert b"not-a-real-one" not in h.read(), f


def test_a_process_of_no_app_keeps_none(ws):
    pid = L.spawn("nobody")
    was = L.current()
    L.current(pid)
    try:
        assert moybyte.secret_set("ha", "http://a", LINE) is None
    finally:
        L.current(was)


def test_removing_the_cart_forgets_its_secrets(ws, monkeypatch):
    """pkg.removed, the one way a cart is taken off the shelf."""
    import json
    d = os.path.join(ws.carts_root, "secret.moy")
    os.mkdir(d)
    with open(os.path.join(d, "manifest.json"), "w") as f:
        json.dump({"title": "Secret", "id": "t.secret", "runtime": "lua", "main": "main.lua",
                   "moybyte": {"type": "app"}}, f)
    with open(os.path.join(d, "main.lua"), "w") as f:
        f.write("function _draw() end\n")
    ws.carts.rescan()
    cart = next(c for c in ws.carts.all if c["title"] == "Secret")
    aid = app_perms.app_id(cart)
    app_secrets.call(aid, "set", "ha", "http://a", LINE)
    app_secrets.call("t.other", "set", "ha", "http://a", LINE)
    ws.carts.delete(cart)
    assert app_secrets.call(aid, "has", "ha") == 0
    assert app_secrets.call("t.other", "has", "ha") == 1


def test_a_zero_keeps_none(monkeypatch):
    """No window there asks a person for one (moy_vault.h, WHERE): a service hears None, as in the browser."""
    monkeypatch.syspath_prepend(os.path.join(os.path.dirname(os.path.dirname(__file__)), "device"))
    import zero_svc
    ask = lambda name, *args: zero_svc.Services.call(None, 1, name, args)       # noqa: E731
    assert ask("moybyte.secret_set", "ha", "http://a", LINE) is None
    assert ask("moybyte.secret_has", "ha") is None
