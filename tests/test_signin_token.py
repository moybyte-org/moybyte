"""The console's half of a sign-in (native/moy_net/moy_token.h): the code made
into tokens, kept before anything else, made again before they end, and taken
back at the server."""

import base64
import ctypes
import hashlib
import http.server
import json
import threading
from urllib.parse import parse_qs

import pytest

from runtime.host import net_binding as nb

import test_signin as S
import ws_server
from test_app_secrets import ws  # noqa: F401 -- a fixture
from test_signin import lib  # noqa: F401 -- a fixture
from test_signin_vault import ACTIVE, NONE, PENDING, Vault, _bad

HAVE_NONE, CODE, WHO, ASK, DONE, FAILED = range(6)
NETWORK, REFUSED, ANSWER, KEEP, NO, ADMIN = range(1, 7)
GNONE, READY, SOON, LATER, OUT = range(5)
APP, NAME = "t.one", "home"


class Server:
    """/auth/token and /auth/revoke as developers.home-assistant.io's auth_api
    has them; `say` is the next answers, else a good one."""

    def __init__(self):
        me = self
        self.asked, self.say, self.n, self.more, self.pages = [], [], 0, {}, {}
        self.user = {"id": "u1", "name": "Kitchen screen", "is_owner": False, "is_admin": False, "credentials": [
            {"auth_provider_type": "homeassistant", "auth_provider_id": None}], "mfa_modules": []}
        self.line, self.lines = "good", []

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                if self.path == "/api/websocket":
                    return me.talk(self)
                me.asked.append((self.path, None))
                st, doc = me.pages.get(self.path, (404, b"404: Not Found"))
                if st is None:
                    return self.connection.close()
                out = doc if isinstance(doc, bytes) else json.dumps(doc).encode()
                self.send_response(st)
                if 300 <= st < 400:
                    self.send_header("Location", "https://elsewhere.example/")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def do_POST(self):  # noqa: N802
                body = self.rfile.read(int(self.headers["Content-Length"])).decode()
                assert self.headers["Content-Type"] == "application/x-www-form-urlencoded"
                assert "Authorization" not in self.headers
                form = {k: v[0] for k, v in parse_qs(body, strict_parsing=True).items()}
                me.asked.append((self.path, form))
                st, doc = me.say.pop(0) if me.say else me.good(self.path, form)
                if st is None:
                    return self.connection.close()
                out = doc if isinstance(doc, bytes) else json.dumps(doc).encode()
                self.send_response(st)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *a):
                pass

        self.s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = "http://127.0.0.1:%d" % self.s.server_address[1]
        threading.Thread(target=self.s.serve_forever, daemon=True).start()

    def talk(self, r):
        """/api/websocket, as far as a sign-in goes."""
        key = r.headers["Sec-WebSocket-Key"].encode()
        r.connection.sendall(b"HTTP/1.1 101 x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: "
                             + base64.b64encode(hashlib.sha1(key + ws_server.GUID).digest()) + b"\r\n\r\n")
        r.close_connection = True
        c = ws_server.Conn(self, r.connection, b"")
        c.text('{"type": "auth_required", "ha_version": "2026.12.3"}')
        self.lines.append(json.loads(c.recv()[1]))
        if self.line == "silent":
            return c.recv()
        if self.line == "refused":
            c.text(json.dumps({"type": "auth_invalid", "message": "no: %r" % self.lines[-1]}))
            return c.close(1000)
        c.text('{"type": "auth_ok"}')
        msg = json.loads(c.recv()[1])
        self.lines.append(msg)
        c.text(self.user if isinstance(self.user, str) else json.dumps(
            {"id": msg["id"], "type": "result", "success": True, "result": self.user}))
        c.recv()

    def good(self, path, form):
        if path == "/auth/revoke":
            return 200, b""
        self.n += 1
        doc = {"access_token": "access-%d" % self.n, "expires_in": 1800, "token_type": "Bearer"}
        if form["grant_type"] == "authorization_code":
            doc["refresh_token"] = "refresh/+&=1"
        return 200, dict(doc, **self.more)

    def close(self):
        self.s.shutdown()
        self.s.server_close()


@pytest.fixture
def srv():
    s = Server()
    yield s
    s.close()


@pytest.fixture
def T(ws, lib, srv):  # noqa: F811
    lib.moy_token_reset()
    nb._lib().moy_vault_grant_at.restype = ctypes.c_int
    yield Token(lib, srv)
    lib.moy_token_reset()
    _bad(0)


class Token(Vault):
    def __init__(self, c, srv):
        self.c, self.srv = c, srv

    def phone(self, code="abc", **kw):
        """A phone comes back with a code."""
        url = S.start(self.c, self.srv.url, **kw)
        cookie, to = S.claim(self.c, url)
        S.ask(self.c, S.urlsplit(url).path + "/back?code=%s&state=%s" % (code, to.split("&state=")[1].split("&")[0]),
              cookie=cookie)

    def begin(self, app=APP, name=NAME):
        return self.c.moy_token_begin(app.encode(), name.encode())

    def go(self, times=6):
        for _ in range(times):
            self.c.moy_token_tick()
            self.c.moy_fetch_run()
        while self.signin()[0] == WHO and self.srv.line != "silent":
            self.c.moy_token_tick()
            self.c.moy_sock_run()

    def signin(self):
        why = ctypes.c_int()
        return self.c.moy_token_signin(ctypes.byref(why)), why.value

    def want(self, on=1, app=APP):
        return self.c.moy_token_want(app.encode(), NAME.encode(), on)

    def state(self, app=APP):
        return self.c.moy_token_state(app.encode(), NAME.encode())

    def used(self, app=APP):
        return self.line(app, NAME, self.srv.url + "/api/").strip().rpartition(" ")[2]

    def signed_in(self, app=APP):
        self.phone()
        assert self.begin(app) == 0
        self.go()
        assert self.signin() == (ASK, 0) and self.c.moy_token_yes() == 0

    def look(self, typed):
        """(how it stands, the address, S256)"""
        if self.c.moy_token_look(typed.encode()):
            return "no address"
        self.go()
        home, s256 = ctypes.create_string_buffer(144), ctypes.c_int()
        st = self.c.moy_token_looked(home, ctypes.byref(s256))
        return st, home.value.decode(), s256.value

    def left(self):
        out = ctypes.create_string_buffer(144)
        return out.value.decode() if self.c.moy_token_left(out, 144) else ""


def _later(ms):
    nb._skew_clock(ms)


def test_a_code_becomes_a_sign_in_only_with_a_yes(T, srv):
    assert T.begin() == -11 and T.signin() == (HAVE_NONE, 0)
    T.phone("co-x")
    assert T.begin() == 0 and T.signin() == (CODE, 0)
    T.go()
    path, form = srv.asked[0]
    assert path == "/auth/token" and form.pop("code_verifier")
    assert form == {"grant_type": "authorization_code", "code": "co-x", "client_id": "http://192.168.1.7/"}
    assert T.signin() == (ASK, 0) and T.state() == GNONE and T.used() == ""
    assert T.at(0) == (PENDING, APP, NAME, srv.url, "http://192.168.1.7/", "refresh/+&=1")
    T.go()
    assert len(srv.asked) == 1, "it is asked about, so not taken back"
    assert T.c.moy_token_yes() == 0 and T.signin() == (DONE, 0)
    assert T.at(0)[0] == ACTIVE and T.state() == READY and T.used() == "access-1"
    assert T.c.moy_token_yes() < 0
    T.go()
    assert len(srv.asked) == 1


def test_a_server_without_s256_is_sent_no_verifier(T, srv):
    T.phone(s256=0)
    T.begin()
    T.go()
    assert "code_verifier" not in srv.asked[0][1] and T.signin() == (ASK, 0)


@pytest.mark.parametrize("how", ["no", "nothing", "the power", "another"])
def test_without_a_yes_it_is_taken_back(T, srv, how):
    T.phone()
    T.begin()
    T.go()
    if how == "no":
        T.c.moy_token_no()
    elif how == "nothing":
        _later(299000)
        T.go()
        assert T.signin() == (ASK, 0)
        _later(2000)
    elif how == "the power":
        T.c.moy_token_reset()               # what the next boot knows: the vault's row
    else:
        T.phone("two")
        assert T.begin() == 0
    T.go(10)
    if how == "another":
        assert T.signin() == (ASK, 0) and T.at(0)[0] == PENDING and T.c.moy_token_yes() == 0
        return
    assert T.signin() == ((HAVE_NONE, 0) if how == "the power" else (FAILED, NO))
    assert srv.asked[1:] == [("/auth/revoke", {"token": "refresh/+&=1"})] and T.at(0)[0] == NONE and T.used() == ""


@pytest.mark.parametrize("answer, why", [
    ((400, {"error": "invalid_request"}), REFUSED), ((403, {"error": "access_denied"}), REFUSED),
    ((None, b""), NETWORK), ((200, b"<html>"), ANSWER), ((500, b"oops"), ANSWER), ((200, {"access_token": "a"}), ANSWER),
    ((200, {"access_token": "a b", "refresh_token": "r", "expires_in": 9}), ANSWER),
    ((200, {"access_token": "a" * 400, "refresh_token": "r", "expires_in": 9}), ANSWER),
    ((200, {"access_token": "a", "refresh_token": "r", "expires_in": "soon"}), ANSWER), ((200, b"x" * 5000), NETWORK)])
def test_an_answer_that_is_none_signs_nobody_in(T, srv, answer, why):
    srv.say = [answer]
    T.phone()
    T.begin()
    T.go()
    assert T.signin() == (FAILED, why) and T.at(0)[0] == NONE
    got = isinstance(answer[1], dict) and "refresh_token" in answer[1]
    assert srv.asked[1:] == ([("/auth/revoke", {"token": "r"})] if got else []), "one it gave is given back"


def test_a_sign_in_that_can_t_be_kept_is_given_back(T, srv):
    T.phone()
    T.begin()
    _bad(1)
    srv.say = [srv.good("", {"grant_type": "authorization_code"}), (None, b""), (503, b"")]
    T.go()
    assert T.signin() == (FAILED, KEEP) and T.at(0)[0] == NONE
    assert [p for p, _ in srv.asked[1:]] == ["/auth/revoke"]
    _later(6000)
    T.go()
    assert len(srv.asked) == 3
    _later(16000)
    T.go()
    assert len(srv.asked) == 3 or srv.asked[-1][0] == "/auth/revoke"


def test_the_access_token_is_made_again_before_it_ends_and_only_while_wanted(T, srv):
    T.signed_in()
    _later(1700000)
    T.go()
    assert len(srv.asked) == 1 and T.state() == READY
    assert T.want() == READY
    T.go()
    assert srv.asked[1] == ("/auth/token", {"grant_type": "refresh_token", "refresh_token": "refresh/+&=1",
                                            "client_id": "http://192.168.1.7/"})
    assert T.used() == "access-2" and T.state() == READY
    T.go()
    assert len(srv.asked) == 2
    T.want(0)
    _later(1801000)
    T.go()
    assert len(srv.asked) == 2 and T.used() == "" and T.state() == SOON
    T.want()
    T.go()
    assert T.used() == "access-3"
    was = T.lent
    T.c.moy_vault_refused(T.lent)
    assert T.want() == LATER and T.used() == "", "the server refused it"
    T.go()
    assert len(srv.asked) == 3
    _later(5100)
    T.go()
    assert T.used() == "access-4" and T.lent != was
    T.c.moy_vault_refused(was)
    assert T.want() == READY, "a word about the last one says nothing of this one"


def test_a_home_that_refuses_each_new_access_is_asked_ever_more_seldom(T, srv):
    T.signed_in()
    T.want()
    T.go()

    def waits():
        """The seconds until another comes, after a refusal."""
        T.used()
        T.c.moy_vault_refused(T.lent)
        T.want()
        n = len(srv.asked)
        for s in range(0, 700, 5):
            T.go()
            if len(srv.asked) > n:
                assert T.want() == READY
                return s
            _later(5000)
        raise AssertionError("never")
    assert [waits() for _ in range(5)] == [5, 15, 60, 300, 300]
    _later(301000)                      # one that stood: the next refusal is a first
    assert T.want() == READY and waits() == 5


def test_a_home_that_starts_after_the_console_is_found_within_a_minute(T, srv):
    T.signed_in()
    T.c.moy_token_reset()
    T.want()
    srv.say = [(None, None)] * 99
    for _ in range(60):                 # five minutes of a home that isn't there
        T.go()
        _later(5000)
    assert T.want() == LATER
    srv.say = []
    for _ in range(12):
        T.go()
        _later(5000)
    assert T.want() == READY


def test_a_restarted_console_makes_its_own_from_the_kept_one(T, srv):
    T.signed_in()
    T.c.moy_token_reset()
    assert T.want() == SOON
    T.go()
    assert T.state() == READY and T.used() == "access-2"


def test_only_invalid_grant_is_the_end(T, srv):
    T.signed_in()
    T.c.moy_token_reset()
    T.want()
    waits = []
    for say in ((None, b""), (503, b"no"), (200, b"<html>"), (403, {"error": "access_denied"}),
                (400, {"error": "invalid_request"}), (400, b"invalid_grant"), (400, {"error": "invalid_grant"})):
        srv.say, n, waited = [say], len(srv.asked), 0
        while len(srv.asked) == n:
            T.go(3)
            if len(srv.asked) == n:
                _later(5000)
                waited += 5
        waits.append(waited)
        assert T.at(0)[0] == ACTIVE and T.state() == (OUT if say[1] == {"error": "invalid_grant"} else LATER)
    assert waits[:4] == [0, 5, 15, 60] and all(300 <= w <= 3600 for w in waits[4:]) and waits[-1] == 3600
    _later(7200000)
    T.go()
    assert len(srv.asked) == 8, "and never again"


def test_a_refresh_token_given_anew_is_kept_before_its_access_token_is_used(T, srv):
    T.signed_in()
    T.c.moy_token_reset()
    T.want()
    srv.more = {"refresh_token": "second"}
    _bad(1)
    T.go()
    assert T.used() != "access-2" and T.state() == LATER and T.at(0)[-1] == "refresh/+&=1"
    srv.more = {}
    _later(5100)
    T.go()
    assert T.at(0)[-1] == "second" and srv.asked[-1][1]["refresh_token"] == "second" and T.state() == READY


def test_a_removed_app_s_sign_in_is_taken_back_and_waits_for_its_server(T, srv):
    T.signed_in()
    T.want()
    assert T.forget(APP) == 1 and T.used() == ""
    srv.say = [(None, b""), (502, b"")]
    T.go()
    assert len(srv.asked) == 2 and T.at(0)[0] == PENDING
    _later(5100)
    T.go()
    assert len(srv.asked) == 3 and T.at(0)[0] == PENDING
    _later(15100)
    T.go()
    assert T.at(0)[0] == NONE and srv.asked[-1] == ("/auth/revoke", {"token": "refresh/+&=1"})
    assert T.c.moy_token_tick() == 0


def _revoked(srv):
    return [f["token"] for p, f in srv.asked if p == "/auth/revoke"]


@pytest.mark.parametrize("looked", [True, False])
def test_a_new_sign_in_loses_none_that_waits(T, srv, looked):
    """Signed out while the home was away, and in again: the token that
    waited goes back, as soon as the home is looked at, or from RAM where its
    row is needed first."""
    T.signed_in()
    srv.say = [(None, b"")] * 2
    assert T.c.moy_token_out(APP.encode(), NAME.encode()) == 0
    T.go()
    _later(6000)
    T.go()
    assert not srv.say and T.at(0)[0] == PENDING
    srv.asked.clear()
    if looked:
        srv.pages[KNOWN] = (200, dict(SAYS))
        assert T.look(srv.url)[0] == HOME
        T.go()
        assert _revoked(srv) == ["refresh/+&=1"] and T.at(0)[0] == NONE
    srv.more = {"refresh_token": "second"}
    T.signed_in()
    T.go()
    assert _revoked(srv) == ["refresh/+&=1"] and T.at(0)[0] == ACTIVE and T.at(0)[-1] == "second" and T.left() == ""


def test_one_that_waits_and_is_not_answered_is_named(T, srv):
    T.signed_in()
    assert T.c.moy_token_out(APP.encode(), NAME.encode()) == 0
    srv.more = {"refresh_token": "second"}
    T.phone()
    srv.say = [srv.good("/auth/token", {"grant_type": "authorization_code"}), (None, b"")]
    assert T.begin() == 0
    T.go()
    assert T.signin() == (ASK, 0) and T.c.moy_token_yes() == 0
    assert not srv.say and T.left() == srv.url and T.at(0)[-1] == "second"


def test_left_while_the_code_is_exchanged(T, srv):
    T.phone()
    assert T.begin() == 0 and T.signin()[0] == CODE
    T.c.moy_token_no()
    assert T.signin() == (FAILED, NO) and T.c.moy_token_yes() < 0
    T.go()
    assert T.signin() == (FAILED, NO) and T.c.moy_token_yes() < 0
    assert _revoked(srv) == ["refresh/+&=1"] and T.at(0)[0] == NONE and not srv.lines, "nobody asked who it was"
    T.signed_in()
    assert T.at(0)[0] == ACTIVE


def test_signing_out_takes_it_back(T, srv):
    T.signed_in()
    assert T.c.moy_token_out(APP.encode(), NAME.encode()) == 0
    assert T.state() == GNONE and T.used() == ""
    T.go()
    assert srv.asked[-1][0] == "/auth/revoke" and T.at(0)[0] == NONE
    assert T.c.moy_token_out(APP.encode(), NAME.encode()) == -2


def test_a_server_gone_for_good_makes_room_and_is_named(T, srv):
    gone = Server()
    T.srv = gone
    T.signed_in("t.a")
    T.signed_in("t.b")
    gone.close()
    T.srv = srv
    T.forget("t.a"), T.forget("t.b")
    T.go()
    assert T.at(0)[0] == T.at(1)[0] == PENDING
    T.phone()
    assert T.begin() == 0
    T.go()
    assert T.signin() == (ASK, 0) and T.c.moy_token_yes() == 0 and T.used() == "access-1"
    assert T.left() == gone.url and T.left() == ""



# -- the address ---------------------------------------------------------------------

BUSY, HOME, SILENT, CERT, TLS, MOVED, OTHER, NEW = range(1, 9)
KNOWN = "/.well-known/oauth-authorization-server"
SAYS = {"authorization_endpoint": "/auth/authorize", "token_endpoint": "/auth/token",
        "revocation_endpoint": "/auth/revoke", "response_types_supported": ["code"]}
OLD = {"providers": [{"name": "Home Assistant Local", "id": None, "type": "homeassistant"}], "preselect_remember_me": True}


def test_a_home_assistant_is_known_by_what_it_says_it_takes(T, srv):
    srv.pages[KNOWN] = (200, dict(SAYS, code_challenge_methods_supported=["plain", "S256"]))
    port = srv.url.rpartition(":")[2]
    for typed in (srv.url, srv.url + "/", "  127.0.0.1:%s  " % port, "127.0.0.1:%s/lovelace/0?x=http://y" % port,
                  "HTTP://127.0.0.1:%s/config" % port):
        assert T.look(typed) == (HOME, srv.url, 1), typed
    assert {p for p, _ in srv.asked} == {KNOWN}
    srv.pages[KNOWN] = (200, dict(SAYS, token_endpoint="https://ha.example/auth/token",
                                  authorization_endpoint="https://ha.example/auth/authorize"))
    assert T.look(srv.url) == (HOME, srv.url, 0), "one before 2026.10 has no S256"


def test_an_older_one_is_known_by_its_providers(T, srv):
    srv.pages["/auth/providers"] = (200, OLD)
    assert T.look(srv.url) == (HOME, srv.url, 0) and [p for p, _ in srv.asked] == [KNOWN, "/auth/providers"]
    srv.pages["/auth/providers"] = (400, {"message": "Onboarding not finished", "code": "onboarding_required"})
    assert T.look(srv.url)[0] == NEW


@pytest.mark.parametrize("page, says", [
    ((200, b"<html>a router</html>"), OTHER), ((200, b"x" * 9000), OTHER), ((404, b""), OTHER), ((500, b""), OTHER),
    ((200, {"token_endpoint": "/token", "authorization_endpoint": "/auth/authorize"}), OTHER), ((200, []), OTHER),
    ((302, b""), MOVED), ((None, b""), SILENT)])
def test_what_is_no_home_assistant_is_said(T, srv, page, says):
    srv.pages[KNOWN] = page
    assert T.look(srv.url) == (says, "", 0)


def test_an_https_address_is_never_asked_as_http(T, srv, monkeypatch):
    before = len(srv.asked)
    says = T.look(srv.url.replace("http:", "https:"))
    assert says[0] in (TLS, SILENT, CERT) and len(srv.asked) == before


@pytest.mark.parametrize("typed", ["", "   ", "ftp://x", "http://", "a b", "u:p@h", "http://u@h:1", "h:0", "h:99999", "h:x",
                                   "h\\x", "x" * 140, "http://%s" % ("x" * 137)])
def test_what_is_no_address_is_not_asked(T, srv, typed):
    assert T.look(typed) == "no address"


def test_a_new_address_takes_the_place_of_one_still_asked(T, srv):
    srv.pages[KNOWN] = (200, SAYS)
    assert T.c.moy_token_look(b"192.0.2.1") == 0
    T.c.moy_token_tick()
    assert T.look(srv.url) == (HOME, srv.url, 0)
    assert T.look("not an address!") == "no address"
    assert T.c.moy_token_looked(ctypes.create_string_buffer(144), ctypes.byref(ctypes.c_int())) == 0


# -- who it is ----------------------------------------------------------------------


def _user(T):
    out = ctypes.create_string_buffer(97)
    return out.value.decode() if T.c.moy_token_user(out) else None


def test_the_console_asks_who_it_is_itself(T, srv):
    T.phone()
    T.begin()
    assert _user(T) is None
    T.go()
    assert srv.lines == [{"type": "auth", "access_token": "access-1"}, {"id": 1, "type": "auth/current_user"}]
    assert T.signin() == (ASK, 0) and _user(T) == "Kitchen screen" and T.used() == ""
    assert T.c.moy_sock_count(0) == 0, "its socket goes with the answer"


@pytest.mark.parametrize("more", [{"is_admin": True}, {"is_owner": True}, {"is_admin": 0}, {"is_admin": None}, {"is_admin": "false"}])
def test_an_administrator_is_taken_back(T, srv, more):
    srv.user.update(more)
    T.phone()
    T.begin()
    T.go()
    assert T.signin() == (FAILED, ADMIN) and T.c.moy_token_yes() < 0
    T.go()
    assert srv.asked[1:] == [("/auth/revoke", {"token": "refresh/+&=1"})] and T.at(0)[0] == NONE


@pytest.mark.parametrize("user", ["null", "[]", "{", '{"id": 1, "type": "result", "success": false, "error": {}}',
                                  '{"id": 1, "result": {"name": "x"}}', '{"id": 1, "result": {"is_admin": false}}' + " " * 5000])
def test_an_answer_that_says_nobody_is_taken_back(T, srv, user):
    srv.user = user
    T.phone()
    T.begin()
    T.go()
    assert T.signin() == (FAILED, ANSWER)
    T.go()
    assert T.at(0)[0] == NONE


@pytest.mark.parametrize("line, why", [("refused", ANSWER), ("silent", NETWORK)])
def test_a_server_that_does_not_say_who_it_is(T, srv, line, why):
    srv.line = line
    T.phone()
    T.begin()
    T.go()
    if line == "silent":
        T.c.moy_sock_run()
        assert T.signin() == (WHO, 0)
        _later(20001)
        T.go(2)
    assert T.signin() == (FAILED, why)
    T.go()
    assert T.at(0)[0] == NONE and T.c.moy_sock_count(0) == 0


@pytest.mark.parametrize("name, shown", [("K\u00fcche \u2615", "K\u00fcche \u2615"), ("a\nb\x1b[0m\x7f", "ab[0m"), ("", None), (7, None),
                                         ("\u2615" * 60, "\u2615" * 32)])
def test_the_name_is_text_for_the_glass(T, srv, name, shown):
    srv.user["name"] = name
    T.phone()
    T.begin()
    T.go()
    assert T.signin() == (ASK, 0) and _user(T) == shown
