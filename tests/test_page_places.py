"""An app's places (`ui.go`): the only page open, Back from one to the app's first page; and a page
over one opened once, closed wherever it lies (`ui.close`), and told (`ui.pages`)."""
import pytest

from test_app_page_rest import _painted
from test_hidden_bar import SIZES, opened  # noqa: F401 -- the fixture

PY = '''s = ui.state(said="")
ui.app("Wall", icon="home")
ALL = {}


def said():
    s.said = " ".join([k for f in ui.pages() for k in ALL if ALL[k] is f])


def page(name):
    def build():
        with ui.page(name, shown="shown"):
            ui.label("{said}")
            for a in ACTS:
                ui.button(a)
    ALL[name] = build
    return build


ui.hook("shown", said)
ACTS = ("home", "house", "apps", "more", "sub", "close")
house, apps, more, sub = page("house"), page("apps"), page("more"), page("sub")


def close():
    global SHUT
    SHUT = 1 if ui.close(more) else 0
    said()


SHUT = -1
ui.action("home", "Home", lambda: ui.go(build), keys=["h"])
ui.action("house", "House", lambda: ui.go(house), keys=["o"])
ui.action("apps", "Apps", lambda: ui.go(apps), keys=["p"])
ui.action("more", "More", lambda: ui.push(more), keys=["r"])
ui.action("sub", "Sub", lambda: ui.push(sub), keys=["t"])
ui.action("close", "Close", close, keys=["c"])


def build():
    with ui.page("home", shown="shown"):
        ui.label("{said}")
        for a in ACTS:
            ui.button(a)


ALL["home"] = build
'''

LUA = '''ui.app("Wall", { icon = "home" })
s = ui.state({ said = "" })
SHUT = -1
local ACTS = { "home", "house", "apps", "more", "sub", "close" }
local function said() s.said = table.concat(ui.pages(), " ") end
ui.hook("shown", said)
for i, a in ipairs({ "home", "house", "apps" }) do
  ui.action(a, a, function() ui.go(a) end, { keys = { ({ "h", "o", "p" })[i] } })
end
ui.action("more", "More", function() ui.push("more") end, { keys = { "r" } })
ui.action("sub", "Sub", function() ui.push("sub") end, { keys = { "t" } })
ui.action("close", "Close", function() SHUT = ui.close("more") and 1 or 0 said() end, { keys = { "c" } })
for _, name in ipairs({ "home", "house", "apps", "more", "sub" }) do
  ui.page(name, function()
    ui.label("{said}")
    for _, a in ipairs(ACTS) do ui.button(a) end
  end, { title = name, shown = "shown" })
end
'''


def _go(ws, drv, keys):
    for k in keys:
        drv.type_char(ord(k))
        _painted(ws, drv, 5)
    run = ws.run.player
    assert run.cart_error is None, run.cart_error


def _title(ws):
    return ws.bar_layer.page_named("tool")


def _shut(ws):
    run = ws.run.player
    return run.lua.get_global("SHUT") if run.lua is not None else run.ns["SHUT"]


def _back(ws, drv):
    got = ws.run.player.face.back()
    _painted(ws, drv, 5)
    return got


@pytest.mark.parametrize("size,windowed", SIZES)
def test_a_place_is_the_only_page_and_back_leads_to_the_first(opened, size, windowed):
    ws, drv = opened(size, windowed, py=PY, lua=LUA)
    for keys, title, whole in (("o", "house", True), ("p", "apps", True), ("r", "more", False), ("o", "house", True)):
        _go(ws, drv, keys)
        assert (_title(ws), ws.run.whole) == (title, whole)
    assert ws.run.player.face.has_page()
    assert _back(ws, drv) and _title(ws) == "home" and ws.run.whole
    assert not ws.run.player.face.has_page()                    # from there, out
    _go(ws, drv, "prt")
    assert _title(ws) == "sub"
    assert _back(ws, drv) and _title(ws) == "more"
    assert _back(ws, drv) and _title(ws) == "apps"
    assert _back(ws, drv) and _title(ws) == "home"


@pytest.mark.parametrize("size,windowed", SIZES[1:2] + SIZES[3:])
def test_a_page_is_open_once_and_closes_wherever_it_lies(opened, size, windowed):
    ws, drv = opened(size, windowed, py=PY, lua=LUA)
    _go(ws, drv, "ortr")                                        # more, sub, and more again: on top, once
    assert _title(ws) == "more"
    assert _back(ws, drv) and _title(ws) == "sub"
    assert _back(ws, drv) and _title(ws) == "house"
    _go(ws, drv, "rtc")                                         # from under the page shown
    assert _title(ws) == "sub" and _shut(ws) == 1
    _go(ws, drv, "c")
    assert _shut(ws) == 0                                       # it is not open
    assert _back(ws, drv) and _title(ws) == "house"
    _go(ws, drv, "rc")                                          # the page shown itself
    assert _title(ws) == "house" and _shut(ws) == 1


@pytest.mark.parametrize("size,windowed", SIZES[1:2])
def test_another_theme_is_told_before_its_first_frame(opened, size, windowed):
    ws, drv = opened(size, windowed, py=PY + """
LOOKS = 0


def themed():
    global LOOKS
    LOOKS += 1


ui.hook("themed", themed)
""", lua=LUA + """
LOOKS = 0
ui.hook("themed", function() LOOKS = LOOKS + 1 end)
""")
    run = ws.run.player

    def told():
        return run.lua.get_global("LOOKS") if run.lua is not None else run.ns["LOOKS"]
    assert told() == 0
    ws.look.set_theme("printed", variant="light")
    drv.frame(1 / 30)
    assert told() == 1
    _painted(ws, drv, 5)
    assert told() == 1
