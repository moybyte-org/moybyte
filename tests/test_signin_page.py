"""The page a person signs an app in to their home on (runtime/system/signin.py),
over the kernel's own sign-in, a server of ours and a phone at its web server."""

import re
import time

import pytest

import test_web_signin as W
from runtime import devices, signin, signin_ui, ssh_service, uitree
from runtime.host import net_binding as nb
from runtime.scheduler import SCHED
from test_app_secrets import ws  # noqa: F401 -- a fixture
from test_moy_webhost import _store, free_port, wh
from test_signin import lib  # noqa: F401 -- a fixture
from test_signin_token import APP, KNOWN, NAME, SAYS, T, srv  # noqa: F401 -- fixtures
from test_signin_vault import ACTIVE, NONE, PENDING, _bad
from test_signin_web import _get


GOOD = (200, dict(SAYS, code_challenge_methods_supported=["S256"]))


class Page:
    def __init__(self, ws, T, srv, h):  # noqa: F811
        self.ws, self.T, self.srv, self.h = ws, T, srv, h
        self.p = ws.signin

    def open(self, **kw):
        return self.p.open(APP, "Test Home", NAME, self.srv.url, **kw)

    def go(self):
        for _ in range(3):
            self.p.poll()
            self.T.go()
        self.p.poll()
        self.ws.frame(1 / 30)

    def get(self, path, cookie=None):
        here = "127.0.0.1:%d" % self.h.port
        return _get(self.h.port, path, here + ("\r\nCookie: moy_s=%s" % cookie if cookie else ""))

    def phone(self):
        """A phone goes from the code to the home's page and back."""
        path = "/s/" + self.p.url().split("/s/")[1]
        got = self.get(path + "/go")
        cookie = re.search("moy_s=([0-9a-f]+)", got).group(1)
        self.said = re.search("&state=([0-9a-f]+)", got).group(1)
        self.path, self.cookie = path, cookie

    def back(self):
        return self.get("%s/back?code=abc&state=%s" % (self.path, self.said), self.cookie)

    def press(self, act):
        self.p.ui.page().run(getattr(signin_ui, act), action=act)
        self.ws.frame(1 / 30)


def shut():
    return ssh_service._state["shut"]


@pytest.fixture
def P(ws, T, srv, tmp_path):  # noqa: F811
    h = ws.webhost = wh.WebHost(str(_store(tmp_path / "w")), port=free_port())
    h.start(ip="127.0.0.1")
    page = Page(ws, T, srv, h)
    srv.pages[KNOWN] = GOOD
    yield page
    page.p.leave()
    signin.stop()
    if signin._radio[0] is not None:
        signin._let_go()
    h.stop()


def test_a_person_signs_an_app_in(P, T, srv):  # noqa: F811
    assert P.open() and P.ws.screen == "signin" and P.p.step == "look"
    P.go()
    assert P.p.step == "phone" and P.p.address == srv.url and "isn't encrypted" in P.p.note
    P.phone()
    P.go()
    assert P.p.claimed() and P.p.url() == ""
    assert " 200 " in P.back().split("\r\n")[0]
    P.go()
    assert P.p.step == "yes" and P.p.user == "Kitchen screen" and T.at(0)[0] == PENDING
    P.press("yes")
    assert P.p.step == "over" and P.p.good and "Kitchen screen" in P.p.why[1] and T.at(0)[0] == ACTIVE
    P.press("leave")
    assert P.ws.screen != "signin" and T.at(0)[0] == ACTIVE


def test_signing_in_again_takes_the_place_of_the_last_one(P, T, srv):  # noqa: F811
    """The one it has stands until the person is back with a new code, and
    Home Assistant is told that it is over."""
    for n in (1, 2):
        P.open()
        P.go()
        assert n == 1 or T.at(0)[0] == ACTIVE, "a look at the page changes nothing"
        P.phone()
        P.back()
        P.go()
        assert P.p.step == "yes"
        P.press("yes")
        assert P.p.good and [r[3] for r in signin.rows()] == [True]
        P.press("leave")
        T.go()
    assert [f for f in srv.asked if "/auth/revoke" in str(f)], srv.asked


def test_nobody_else_gets_in_from_the_code_to_the_answer(P, T, srv):  # noqa: F811
    P.open()
    assert not shut() and " 200 " in P.get("/sync").split("\r\n")[0], "nothing to answer yet"
    P.go()
    assert shut()
    P.phone()
    P.back()
    P.go()
    assert P.p.step == "yes" and " 404 " in P.get("/sync").split("\r\n")[0]
    ssh_service.boot(P.ws)
    assert shut() and not ssh_service.start(P.ws)
    P.press("no")
    assert not shut() and " 200 " in P.get("/sync").split("\r\n")[0]


def test_a_browser_signed_in_before_is_signed_out_and_its_key_stays(P, T, srv, tmp_path):  # noqa: F811
    P.h.stop()
    P.h = P.ws.webhost = W._host(tmp_path, port=free_port())
    P.h.start(ip="127.0.0.1")
    page = W._paired(P.h)
    assert page.json("GET", "/carts.json")[0] == 200
    P.open()
    P.go()
    assert P.p.step == "phone" and nb.web_signout() == 0
    P.press("leave")
    page.sign_in()
    assert page.json("GET", "/carts.json")[0] == 200


@pytest.mark.parametrize("how", ["no", "leave", "home"])
def test_what_nobody_says_yes_to_is_given_back(P, T, srv, how):  # noqa: F811
    P.open()
    P.go()
    P.phone()
    P.back()
    P.go()
    assert P.p.step == "yes"
    if how == "home":
        P.ws.home.home_key()
        assert P.ws.screen != "signin"
        time.sleep(signin.PAGE_MS / 1000 + 0.05)
        SCHED.tick()
        P.ws.frame(1 / 30)
    else:
        P.press(how)
    T.go()
    assert T.at(0)[0] == NONE and srv.asked[-1][0] == "/auth/revoke"
    assert not shut()


@pytest.mark.parametrize("page,says", [(None, "isn't Home Assistant"), (301, "has moved")])
def test_an_address_that_is_none_shows_no_code(P, srv, page, says):  # noqa: F811
    srv.pages[KNOWN] = (page or 200, {"name": "Something"})
    P.open()
    P.go()
    assert P.p.step == "over" and not P.p.good and says in P.p.why[0] and P.p.url() == "" and not shut()
    srv.pages[KNOWN] = GOOD
    P.press("again")
    P.go()
    assert P.p.step == "phone"


def test_a_new_code_ends_the_phone_that_took_the_first(P, T, srv):  # noqa: F811
    P.open()
    P.go()
    P.phone()
    P.go()
    assert P.p.claimed()
    P.press("again")
    P.go()
    assert P.p.step == "phone" and not P.p.claimed() and " 404 " in P.back().split("\r\n")[0]


def test_an_administrator_is_told_why(P, T, srv):  # noqa: F811
    srv.user["is_admin"] = True
    P.open()
    P.go()
    P.phone()
    P.back()
    P.go()
    assert P.p.step == "over" and "admin account" in P.p.why[0] and T.at(0)[0] != ACTIVE


def _list(P):
    import perms_ui
    P.ws.open_settings()
    P.ws.settings_layer.open_page("permissions")
    P.ws.frame(1 / 30)
    page = P.ws.settings_layer._page("permits").page

    def press(act, row=None):
        page.run(getattr(perms_ui, act), *(() if row is None else (row,)), action=act)
        uitree.commit(page)
        P.ws.frame(1 / 30)
    return perms_ui.s, press


def test_settings_signs_an_app_out(P, T, srv):  # noqa: F811
    T.signed_in()
    s, press = _list(P)
    row, = s.homes
    assert (row.aid, row.address, row.stands) == (APP, srv.url, True)
    press("ask", row)
    assert s.asking == "out" and T.at(0)[0] == ACTIVE
    press("cancel")
    assert s.asking == "no" and T.at(0)[0] == ACTIVE
    press("ask", row)
    press("answer")
    assert T.at(0)[0] == PENDING and not s.homes[0].stands and T.used() == ""
    T.go()
    P.ws.mark_dirty()
    P.ws.frame(1 / 30)
    assert srv.asked[-1][0] == "/auth/revoke" and T.at(0)[0] == NONE and not s.homes


def test_a_home_that_never_answers_can_be_forgotten(P, T, srv):  # noqa: F811
    T.signed_in()
    s, press = _list(P)
    signin.forget(APP, NAME)
    assert T.at(0)[0] == ACTIVE, "only one signed out of"
    srv.close()
    press("ask", s.homes[0])
    press("answer")
    T.c.moy_token_tick()
    assert T.at(0)[0] == PENDING, "it is being asked"
    press("ask", s.homes[0])
    assert s.asking == "forget"
    press("answer")
    assert T.at(0)[0] == NONE and not s.homes
    T.go()
    assert T.at(0)[0] == NONE and T.begin() == -11


def test_the_one_asked_about_is_not_in_the_list(P, T, srv):  # noqa: F811
    T.phone()
    T.begin()
    T.go()
    assert T.at(0)[0] == PENDING and signin.rows() == [] and not signin.forget(APP, NAME)


def test_a_start_that_finds_one_gives_it_back(P, T, srv, monkeypatch):  # noqa: F811
    P.ws.boot_services()
    assert signin._timer[0] is None and signin._radio[0] is None
    T.signed_in()
    T.c.moy_token_out(APP.encode(), NAME.encode())
    P.ws.boot_services()
    assert signin._timer[0] is not None and signin._radio[0] is P.ws
    T.go()
    signin._tick()
    assert T.at(0)[0] == NONE and signin._timer[0] is None and signin._radio[0] is None


def test_leaving_while_the_code_is_exchanged_takes_it_back(P, T, srv):  # noqa: F811
    P.open()
    P.go()
    P.phone()
    P.back()
    P.p.poll()
    assert P.p.step == "asking"
    P.press("leave")
    T.go()
    signin._tick()
    assert T.at(0)[0] == NONE and srv.asked[-1][0] == "/auth/revoke" and signin.rows() == []
    assert signin._timer[0] is None and signin._radio[0] is None


def test_no_code_is_shown_while_a_session_is_still_there(P, T, srv, monkeypatch):  # noqa: F811
    """A stop asked by a session's own command lets that session end first."""
    class Server:
        here = True

        def parked(self):
            return not self.here
    server = Server()
    monkeypatch.setattr(ssh_service, "_N", server)
    started = []
    monkeypatch.setattr(ssh_service, "boot", lambda ws: started.append(1))
    P.open()
    P.press("leave")
    assert not started, "nothing was shut yet, so nothing is let back in"
    P.open()
    P.go()
    assert P.p.step == "look" and shut() and P.p.url() == "" and " 200 " in P.get("/sync").split("\r\n")[0]
    server.here = False
    P.go()
    assert P.p.step == "phone"
    del started[:]                      # the console's own start, on its first frame
    P.press("leave")
    assert started == [1] and not shut()


def test_a_sign_out_the_flash_refuses_is_said(P, T, srv, monkeypatch):  # noqa: F811
    T.signed_in()
    s, press = _list(P)
    press("ask", s.homes[0])
    _bad(1)
    try:
        press("answer")
    finally:
        _bad(0)
    assert T.at(0)[0] == ACTIVE and s.asking == "out" and "didn't work" in s.says
    press("answer")
    assert T.at(0)[0] == PENDING and s.asking == "told" and "then Security" in s.says
    press("cancel")
    assert s.asking == "no"


def test_the_radio_stays_while_the_page_is_up(P, T, srv):  # noqa: F811
    P.open()
    P.press("leave")
    assert signin._timer[0] is not None
    P.open()
    P.go()
    assert P.p.step == "phone" and signin._timer[0] is None and signin._radio[0] is P.ws


class Net:
    """The console's network: how often it was asked to join."""
    def __init__(self, ws, monkeypatch):
        self.dials = 0
        monkeypatch.setattr(devices, "console", ws)
        monkeypatch.setattr(ws, "cart_net", self, raising=False)

    def dial(self):
        self.dials += 1


def test_the_page_joins_the_network(P, T, srv, monkeypatch):  # noqa: F811
    net = Net(P.ws, monkeypatch)
    P.open()
    assert net.dials == 1
    P.p.again()
    assert net.dials == 2, "a person at Try again waits for it"


def test_the_network_is_joined_for_an_app_that_waits_for_its_token(P, T, srv, monkeypatch):  # noqa: F811
    """A console just started has the sign-in and no access token, and the app
    opens no connection of its own before it has one."""
    net, stands = Net(P.ws, monkeypatch), [2]
    N = signin._N
    monkeypatch.setattr(signin, "_of", lambda pid: (P.ws, APP, None))
    monkeypatch.setattr(signin, "_unwant", lambda: None)
    monkeypatch.setattr(N, "proof_of", lambda pid: signin.P_CHECKED)
    monkeypatch.setattr(N, "signin_want", lambda app, name, on: stands[0])
    monkeypatch.setattr(N, "signin_tick", lambda: 1)
    assert signin.state(7, NAME) == 2 and net.dials == 1 and signin._radio[0] is P.ws
    for _ in range(signin.GIVE_BACK * 2):               # no network yet: asked for again, and held
        signin._tick()
        assert signin.state(7, NAME) == 2 and signin._radio[0] is P.ws
    assert net.dials == 3
    stands[0] = 1                                       # the app's own connection holds it from here
    for _ in range(signin.GIVE_BACK):
        assert signin.state(7, NAME) == 1
        signin._tick()
    assert signin._radio[0] is None
    signin._wants.clear()


def test_another_app_s_sign_in_ends_the_first(P, T, srv):  # noqa: F811
    P.open()
    P.go()
    P.phone()
    P.back()
    P.go()
    assert P.p.step == "yes"
    P.p.open("t.two", "Other", NAME, srv.url)
    P.press("yes")
    T.go()
    assert P.p.step != "over" and T.at(0)[0] == NONE


def test_what_is_no_address_opens_nothing(P):
    with pytest.raises(ValueError):
        P.p.open(APP, "Test Home", NAME, "http://user:pw@home")
    assert P.ws.screen != "signin" and not P.p.step
