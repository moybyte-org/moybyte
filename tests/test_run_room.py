"""A run's room is its own (`Player.place`): what an app asks for with `content_rect()` is its own
window less its own bar, whatever stands in front of it, closes over it or changes meanwhile."""

import pytest

from test_app_page_rest import _painted
from test_hidden_bar import opened  # noqa: F401

LUA = '''ui.app("Asks", { icon = "home" })
s = ui.state({ n = 0 })
ROOM = ""
ui.hook("look", function() local x, y, w, h = content_rect() ROOM = x .. " " .. y .. " " .. w .. " " .. h
  ui.after(1, "look") end)
ui.hook("opened", function() ui.post("look") end)
ui.page("asks", function() ui.label("asks") end, { title = "Asks" })
'''
PY = '''s = ui.state(n=0)
ui.app("Asks", icon="home")
ROOM = [""]


def look():
    ROOM[0] = "%d %d %d %d" % tuple(content_rect())
    ui.after(1, "look")


ui.hook("look", look)
ui.hook("opened", look)


def build():
    with ui.page("Asks"):
        ui.label("asks")
'''
SIZES = [((800, 1280), True), ((480, 320), False), ((320, 240), False)]


def _asked(pl):
    return pl.lua.get_global("ROOM") if pl.lua is not None else pl.ns["ROOM"][0]


def _own(ws):
    return "%d %d %d %d" % tuple(ws.app_content_rect())


@pytest.mark.parametrize("size,windowed", SIZES)
def test_what_an_app_behind_another_asks_is_still_its_own_room(opened, size, windowed):  # noqa: F811
    ws, drv = opened(size, windowed, py=PY, lua=LUA)
    _painted(ws, drv, 6)
    pl, room = ws.run.player, _own(ws)
    assert _asked(pl) == room
    calc = next(c for c in ws.carts.all if c.get("title") == "Calc")
    for _ in range(3):
        ws.notices.open_beside(calc)
        for _ in range(8):
            _painted(ws, drv, 1)
            assert _asked(pl) == room, "behind another app"
        assert ws.run.player is not pl
        if windowed:
            ws.wm.strip_run(ws.wm.windows["desktop"], "close", True)
        else:
            ws.spine.exit()
            ws.procs.switch(next(p for p in ws.procs.list if p.player is pl))
        for _ in range(8):
            _painted(ws, drv, 1)
            assert _asked(pl) == room, "back in front"
        assert ws.run.player is pl


@pytest.mark.parametrize("size,windowed", SIZES)
def test_the_shells_own_apps_write_none_of_a_run_s_room(opened, size, windowed):  # noqa: F811
    ws, drv = opened(size, windowed, py=PY, lua=LUA)
    _painted(ws, drv, 6)
    pl, room = ws.run.player, _own(ws)
    ws.app_abi.surface_write(ws.sys_canvas, 9, 9, 1, 1, False, (1, 2, 3, 4))
    assert tuple(pl.app_ctx.surface.content_rect()) == tuple(ws.app_content_rect())
    assert _asked(pl) == room
