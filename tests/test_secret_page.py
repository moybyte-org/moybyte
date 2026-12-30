"""A secret typed on the console's own page (runtime/system/secret_page.py): the app that asked is told
one was kept and never sees it, and an app that is not in front asks nobody."""
import pytest

from test_app_page_rest import _painted
from test_hidden_bar import SIZES, opened  # noqa: F401 -- the fixture

PY = '''import moybyte
s = ui.state(n=0)
ui.app("Wall", icon="home")
HEARD, UP = "", False


def heard(who, name):
    global HEARD
    HEARD += who + " " + name


moybyte.on("secret", heard)
NAME, HOME = "home", "http://192.168.1.5:8123"


def ask():
    global UP
    UP = moybyte.secret_ask(NAME, HOME, "Access token", "Authorization: Bearer ") and 1 or 0


ui.action("ask", "Ask", ask, keys=["r"])


def build():
    with ui.page("home"):
        ui.button("ask")
'''


LUA = '''ui.app("Wall", { icon = "home" })
s = ui.state { n = 0 }
HEARD, UP, NAME, HOME = "", false, "home", "http://192.168.1.5:8123"
moybyte.on("secret", function(who, name) HEARD = HEARD .. who .. " " .. name end)
ui.action("ask", "Ask", function()
  UP = moybyte.secret_ask(NAME, HOME, "Access token", "Authorization: Bearer ") and 1 or 0
end, { keys = { "r" } })
ui.page("home", function() ui.button("ask") end)
'''


def got(run, name):
    return run.lua.get_global(name) if run.lua is not None else run.ns[name]


@pytest.fixture
def app(opened):  # noqa: F811
    ws, drv = opened(*SIZES[1], py=PY, lua=LUA)
    yield ws, drv, ws.run.player
    from runtime import app_secrets
    app_secrets.forget(ws.secret_page.app)


def _type(ws, drv, text):
    for c in text:
        drv.type_char(ord(c))
        _painted(ws, drv, 2)


def test_the_console_keeps_it_and_the_app_hears_its_name(app):
    ws, drv, run = app
    _type(ws, drv, "r")
    page = ws.secret_page
    assert got(run, "UP") and ws.screen == "secret"
    _type(ws, drv, "tok3n")
    assert page._pg.s._v["typed"] == "tok3n" and not got(run, "HEARD")
    drv.type_char(13)
    _painted(ws, drv, 6)
    assert ws.screen == "desktop" and page._pg.s._v["typed"] == ""
    assert got(run, "HEARD") == "system home"
    from runtime import app_secrets
    assert app_secrets._N.vault_has(page.app, "home")


def test_back_keeps_none(app):
    ws, drv, run = app
    _type(ws, drv, "rtok3n")
    drv.type_char(27)
    _painted(ws, drv, 4)
    if ws.screen == "secret":           # the first step left the field
        drv.type_char(27)
        _painted(ws, drv, 4)
    assert ws.screen == "desktop" and ws.secret_page._pg.s._v["typed"] == ""
    from runtime import app_secrets
    assert not got(run, "HEARD") and not app_secrets._N.vault_has(ws.secret_page.app, "home")


def test_what_the_vault_refuses_is_said(app):
    ws, drv, run = app
    if run.lua is not None:
        assert run.lua.exec('HOME = "192.168.1.5"', "test") is None
    else:
        run.ns["HOME"] = "192.168.1.5"
    _type(ws, drv, "rtok3n")
    drv.type_char(13)
    _painted(ws, drv, 4)
    assert ws.screen == "secret" and "can't be used" in ws.secret_page._pg.s._v["note"] and not got(run, "HEARD")


def test_an_app_behind_another_asks_nobody(app):
    ws, drv, run = app
    ws.open_settings()
    _painted(ws, drv, 4)
    from runtime import secret_page
    assert secret_page.ask(run.pid, "home", "http://192.168.1.5:8123", "Access token", "") is False
    assert ws.screen == "settings"
