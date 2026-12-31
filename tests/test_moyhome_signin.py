"""Moy Home signs in to a pretend home (tests/fake_home.py): from its Setup over
the console's own page, with a phone of ours, to what it found, and what it says
when the sign-in ends. And whose token was typed."""

import hashlib
import re
import socket
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin

import pytest

from runtime import app_perms, moy_http, signin, signin_ui
from runtime.host import net_binding as nb
from test_moy_webhost import _store, free_port, wh
from test_moyhome_pages import GEAR, SETUP, W_, Hand, _make_home, _title, _until, type_token
from ws_helpers import no_unlock_banner  # noqa: F401 -- a fixture

CART = Path(__file__).parent / "fixtures" / "apps" / "moyhome.moy"
ADDRESS = (W_ // 2, 379)


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


class Phone:
    """A phone's browser: it keeps the console's cookie and goes where it is sent."""

    def __init__(self):
        self.go = urllib.request.build_opener(_Stay, urllib.request.HTTPCookieProcessor())

    def get(self, url):
        try:
            with self.go.open(url, timeout=5) as r:
                return r.status, r.headers.get("Location"), r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Location"), e.read().decode()

    def sign_in(self, url):
        """From the code on the glass to the page that sends the person back to it."""
        first = self.get(url)
        assert "Admin accounts don't work" in first[2]
        first = self.get(urljoin(url, re.search('href="([^"]+)"', first[2]).group(1)))
        assert first[0] == 302, first
        page = self.get(first[1])
        assert "A pretend home" in page[2]
        return self.get(re.search('id="in" href="([^"]+)"', page[2]).group(1).replace("&amp;", "&"))


class Signing(Hand):
    def __init__(self, tmp_path):
        super().__init__(tmp_path, setup=True)
        self.app = app_perms.app_id(next(c for c in self.ws.carts.all if c["title"] == "Moy Home"))
        signin.vouch(self.app, {f.relative_to(CART).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
                                for f in CART.rglob("*") if f.is_file()})
        self.host = self.ws.webhost = wh.WebHost(str(_store(tmp_path / "w")), port=free_port())
        self.host.start(ip="127.0.0.1")
        self.says = lambda: self.value("setup_now()")

    def close(self):
        self.ws.signin.leave()
        signin.stop()
        if signin._radio[0] is not None:
            signin._let_go()
        self.ws.spine.exit()
        self.home.close()
        self.host.stop()

    def typed(self, at, text):
        self.tap(*at)
        for c in text:
            self.drv.type_char(ord(c))
            self.frames(2)
        self.drv.type_char(13)
        self.frames(4)

    def step(self, name):
        _until(self, lambda: self.ws.signin.step == name)

    def press(self, act):
        self.ws.signin.ui.page().run(getattr(signin_ui, act), action=act)
        self.frames(3)

    def beside(self, fn, *a, **kw):
        """`fn` on a thread of its own, the console's frames and its web server going on."""
        with ThreadPoolExecutor(1) as other:
            job = other.submit(fn, *a, **kw)
            _until(self, lambda: (self.host.poll(), job.done())[1], 120)
            return job.result()

    def to_the_code(self):
        self.typed(ADDRESS, self.home.url[len("http://"):])
        self.tap(W_ // 2, 536)              # Sign in to Home Assistant
        self.step("phone")

    def by_phone(self, yes=True):
        self.to_the_code()
        got = self.beside(Phone().sign_in, self.ws.signin.url())
        assert got[0] == 200, got
        self.step("yes")
        self.press("yes" if yes else "no")
        self.step("over")

    def by_token(self):
        self.typed(ADDRESS, self.home.url[len("http://"):])
        self.tap(W_ // 2, 620)              # I have an access token
        type_token(self)


@pytest.fixture
def a(tmp_path):
    moy_http.vault_reset()
    nb._lib().moy_token_reset()
    signin._left.clear()
    signin._wants.clear()
    a = Signing(tmp_path)
    yield a
    a.close()
    moy_http.vault_reset()
    nb._lib().moy_token_reset()


def _kept(a):
    return moy_http.vault_has(a.app, "home")


def _asked(a, path):
    return [x for x in a.home.asked if x[1].startswith(path)]


def test_a_person_signs_in_with_their_phone(a):
    assert a.says().endswith("sign") and not _asked(a, "/api")
    a.by_phone()
    assert a.ws.signin.good and len(a.home.kept) == 1
    a.press("leave")
    _until(a, lambda: _title() == "Your home")
    _make_home(a)
    _until(a, lambda: a.says().startswith("ok"))
    assert a.where()[0] == "home" and a.home.lines[-1:]
    assert a.says().endswith("signed") and not _kept(a)
    assert not a.home.asked_in_vain


def test_a_no_on_the_glass_leaves_the_setup_as_it_was(a):
    a.by_phone(yes=False)
    a.press("leave")
    _until(a, lambda: not a.home.kept)      # taken back
    a.frames(60)
    assert _title() == "Moy Home" and a.says().endswith("sign") and not _asked(a, "/api")
    a.tap(W_ // 2, 347)                     # again at once
    a.frames(5)
    assert "can't sign you in right now" in a.says()


def _home_by_phone(a):
    a.by_phone()
    a.press("leave")
    _until(a, lambda: _title() == "Your home")
    _make_home(a)
    _until(a, lambda: a.says().startswith("ok") and a.home.lines)


def _cut(a):
    for c in list(a.home.lines):
        try:
            c.s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


def test_an_access_the_home_forgot_is_made_new_by_itself(a):
    _home_by_phone(a)
    a.home.given.clear()                    # it was started anew
    _cut(a)
    _until(a, lambda: not a.says().startswith("ok"))
    _until(a, lambda: a.says().startswith("ok"), 30)
    assert a.home.given and a.home.asked_in_vain <= 3


def test_a_sign_in_ended_at_the_home_is_said_and_taken_up_again(a):
    _home_by_phone(a)
    a.home.kept.clear()
    a.home.given.clear()
    _cut(a)
    _until(a, lambda: a.says().startswith("out"), 30)
    was = a.home.asked_in_vain
    a.frames(300)
    assert a.says().startswith("out") and a.home.asked_in_vain == was
    a.tap(*GEAR)
    a.tap(*SETUP)
    assert _title() == "Moy Home" and a.says().endswith("sign")


def test_an_administrators_token_is_refused_with_the_reason(a):
    a.home.user["is_admin"] = True
    a.by_token()
    _until(a, lambda: "admin account" in a.says())
    assert _title() == "Moy Home" and a.says().endswith("sign") and not _kept(a)
    assert "still works in Home Assistant" in a.value("home_now().shown.behind")
    a.home.user["is_admin"] = False
    a.frames(200)                           # a badge stands over it
    a.tap(W_ // 2, 712)                     # I have an access token, below what it was told
    type_token(a)
    _until(a, lambda: _title() == "Your home")
    assert _kept(a) and a.value("home_now().shown.behind") == ""


def test_an_administrators_token_is_refused_once_the_home_can_be_asked(a):
    """The line never came up while Setup waited, so the token went on, unasked."""
    a.home.user["is_admin"] = True
    a.home.line = None
    a.by_token()
    _until(a, lambda: _title() == "Your home", 40)
    _make_home(a)
    _until(a, lambda: a.says().startswith("ok"), 30)
    a.frames(60)
    assert _title() == "Home" and _kept(a)
    a.home.line = "whole"
    _until(a, lambda: _title() == "Moy Home", 90)
    assert "admin account" in a.says() and not _kept(a)


def test_an_administrators_token_is_asked_about_after_the_app_was_left(a):
    a.home.user["is_admin"] = True
    a.home.slow = 1
    a.by_token()
    a.ws.spine.exit_to_caller()
    a.home.slow = 0
    a.frames(5)
    a.ws.home.launch_named("Moy Home")
    _until(a, lambda: a.says().endswith("typed"))
    a.frames(5)                             # (the bar comes over its page)
    a.tap(W_ // 2, 269)                     # Connect
    _until(a, lambda: "admin account" in a.says(), 30)
    assert _title() == "Moy Home" and not _kept(a)


def test_a_token_the_console_cannot_forget_is_said(a, monkeypatch):
    a.home.user["is_admin"] = True
    put = moy_http.vault_set
    monkeypatch.setattr(moy_http, "vault_set", lambda *w: put(*w) if w[-1] else -28)
    a.by_token()
    _until(a, lambda: "admin account" in a.says())
    assert "couldn't forget" in a.value("home_now().shown.behind") and _kept(a)


def test_a_sign_in_over_a_typed_token_says_the_token_still_works(a):
    a.by_token()
    _until(a, lambda: _title() == "Your home")
    a.ws.run.player.face.back()
    a.frames(10)
    a.tap(W_ // 2, 353)                     # Sign in with your phone instead
    a.step("phone")
    a.beside(Phone().sign_in, a.ws.signin.url())
    a.step("yes")
    a.press("yes")
    a.step("over")
    a.press("leave")
    _until(a, lambda: _title() == "Your home")
    assert "still works in Home Assistant" in a.value("home_now().shown.behind")
    _make_home(a)
    assert a.value("home_now().shown.behind") == ""


def test_a_no_after_sign_in_again_says_this_screen_is_not_signed_in(a):
    _home_by_phone(a)
    a.tap(*GEAR)
    a.tap(*SETUP)
    assert a.says().endswith("signed")
    a.tap(W_ // 2, 353)                     # Sign in again
    a.step("phone")
    a.beside(Phone().sign_in, a.ws.signin.url())
    a.step("yes")
    a.press("no")
    a.step("over")
    a.press("leave")
    _until(a, lambda: a.says().endswith("sign"))
    assert "This screen isn't signed in. Sign in again." in a.says() and _title() == "Moy Home"


def test_a_typed_token_that_works_already_goes_on_and_is_told_once(tmp_path, monkeypatch):
    import try_moyhome

    class Home(try_moyhome.Home):
        def __init__(self):
            super().__init__()
            self.user["is_admin"] = True
    monkeypatch.setattr(try_moyhome, "Home", Home)
    a = Hand(tmp_path)
    try:
        _until(a, lambda: _title() == "Your account")
        assert a.value("setup_now()").startswith("ok") and a.value("setup_now()").endswith("typed")
        a.ws.spine.exit_to_caller()
        a.frames(3)
        a.ws.home.launch_named("Moy Home")
        _until(a, lambda: a.value("setup_now()").startswith("ok"))
        a.frames(90)
        assert _title() == "Home"
    finally:
        a.ws.spine.exit()
        a.home.close()


def test_a_search_whose_service_was_paused_does_not_blame_the_home(a):
    err = a.ws.run.player.lua.exec("ui.hook('ends', function() looked(nil, 'lost') end) ui.post('ends')", "ask")
    assert err is None, err
    _until(a, lambda: "stopped while it was looking" in a.says())
    assert "No answer from" not in a.says()
