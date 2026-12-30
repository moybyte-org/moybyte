"""A press belongs to the run it began on (`InputRouter._route_taps`): where a tap ends what lies
over a page -- a window's cross, a question, a menu, an app's way back -- the finger that is still
down presses nothing of the page that shows then."""

import pytest

from test_app_page_rest import _painted
from test_hidden_bar import _paint, opened  # noqa: F401

ALL = '''s = ui.state(n=0)
ui.app("Wall", icon="home")


def on():
    s.n += 1
    ui.push(more)


ui.action("on", "On", on)


def more():
    with ui.page("More"):
        ui.label("more")


def build():
    with ui.page("Wall"):
        with ui.split("col", sizes=("1*",), gap=0, pad=0):
            ui.button("on")
'''
LUA_ALL = '''ui.app("Wall", { icon = "home" })
s = ui.state({ n = 0 })
ui.action("on", "On", function() s.n = s.n + 1; ui.push("more") end)
ui.page("wall", function()
  ui.split({ dir = "col", sizes = { "1*" }, gap = 0, pad = 0 }, function() ui.button("on") end)
end, { title = "Wall" })
ui.page("more", function() ui.label("more") end, { title = "More" })
'''
SIZES = [((800, 1280), True), ((480, 320), False), ((320, 240), False)]


def _hold(ws, drv, x, y):
    """A slow tap, as a person's: down for some frames, then let go."""
    drv.touch(x, y)
    _painted(ws, drv, 6)
    drv.touch_up()
    _painted(ws, drv, 10)


def _hold_over(ws, drv, x, y):
    """`_hold` on what lies over the page: no frame of it reaches a run, which a game's `touch()`
    would read, though what lay there may be gone while the finger is still down."""
    drv.touch(x, y)
    for i in range(6):
        _painted(ws, drv, 1)
        gp = ws.input.game_pointer
        assert not (gp and gp[3]), "frame %d: the finger is the run's" % i
    drv.touch_up()
    _painted(ws, drv, 10)


def _mid(r):
    return r[0] + r[2] // 2, r[1] + r[3] // 2


@pytest.fixture
def wall(opened):  # noqa: F811
    def go(size, windowed):
        ws, drv = opened(size, windowed, py=ALL, lua=LUA_ALL)
        assert ws.run.whole
        return ws, drv
    return go


def _own(ws, drv, w, h):
    """The page took nothing, and a tap of its own still reaches it."""
    assert not ws.run.page_over
    _hold(ws, drv, w // 2, h // 2)
    assert ws.run.page_over


@pytest.mark.parametrize("size,windowed", SIZES)
@pytest.mark.parametrize("yes", [True, False])
def test_a_question_answered(wall, size, windowed, yes):
    ws, drv = wall(size, windowed)
    said = []
    ws.confirm.ask_close("Close it?", "It is open.", lambda: said.append(1))
    _painted(ws, drv, 6)
    c = ws.confirm
    assert c.open
    r = c._host.box("Close" if yes else "Cancel")
    _hold_over(ws, drv, *_mid(r))
    assert not c.open and bool(said) == yes
    _own(ws, drv, *size)


def test_a_windows_cross(wall):
    ws, drv = wall((800, 1280), True)
    assert ws.spine.open_app(ws.app("files"))
    _painted(ws, drv, 20)
    win = ws.wm.windows["files"]
    if win.full():
        ws.wm.toggle_max(win)
        _painted(ws, drv, 10)
    _hold_over(ws, drv, *_mid(dict(ws.wm._strip_buttons(win))["close"]))
    assert "files" not in ws.wm.windows and ws.wm.top_kind() == "desktop"
    _own(ws, drv, 800, 1280)


def test_the_way_back_on_lent_glass(wall):
    ws, drv = wall((800, 1280), True)
    ws.run.player.granted = ("launch",)
    win = _paint(ws, drv)
    _hold_over(ws, drv, *_mid(dict(ws.wm._strip_buttons(win))["back"]))
    assert ws.wm.top_kind() == "desktop"
    _own(ws, drv, 800, 1280)


@pytest.mark.parametrize("size", [(480, 320), (320, 240)])
def test_settings_left_by_its_bar(wall, size):
    ws, drv = wall(size, False)
    ws.open_settings()
    _painted(ws, drv, 10)
    _hold_over(ws, drv, 40, 14)
    assert ws.wm.top_kind() == "desktop"
    _own(ws, drv, *size)


@pytest.mark.parametrize("size,windowed", SIZES)
def test_a_notices_tap(wall, size, windowed):
    ws, drv = wall(size, windowed)
    ws.notices.notice("A notice", "over the page", "warn", ms=60000)
    _painted(ws, drv, 6)
    r = ws.notices.notice_rect
    _hold(ws, drv, *_mid(r))
    if ws.notices.notice_rect is not None:        # (a notice takes no tap: the page under it does)
        return
    _own(ws, drv, *size)


@pytest.mark.parametrize("size,windowed", SIZES)
def test_the_pause_cards_resume(wall, size, windowed):
    ws, drv = wall(size, windowed)
    ws.pause.show()
    _painted(ws, drv, 6)
    assert ws.pause.open
    _hold_over(ws, drv, *_mid(ws.pause._host.box("Resume")))
    assert not ws.pause.open
    _own(ws, drv, *size)


@pytest.mark.parametrize("size,windowed", SIZES)
def test_a_menus_row(wall, size, windowed):
    """(A menu acts as the finger lifts: nothing of the press is left for the page.)"""
    ws, drv = wall(size, windowed)
    did = []
    ws.menu_ui.open_at([("item", "HELLO", lambda: did.append(1), "app", "Hello")], (size[0] // 2, size[1] // 2))
    _painted(ws, drv, 6)
    _hold_over(ws, drv, *_mid(ws.menu_ui.panel_rect()))
    assert did and not ws.sysmenu.open
    _own(ws, drv, *size)


@pytest.mark.parametrize("size", [(480, 320), (320, 240)])
def test_an_app_opened_from_the_launcher(wall, size):
    ws, drv = wall(size, False)
    title = ws.cart["title"]
    ws.home.go_home()
    _painted(ws, drv, 20)
    g = ws.launcher
    g.sel = [c.get("title") for c in g.items].index(title)
    _painted(ws, drv, 20)
    _hold_over(ws, drv, *_mid(g.tile_rect(g.sel)))
    assert ws.wm.top_kind() == "desktop"
    _own(ws, drv, *size)


def test_another_apps_window_closed_by_its_cross(wall):
    """The run under it comes to the front after the press was routed, in the same frame."""
    ws, drv = wall((1280, 800), True)
    mine = ws.run.player
    ws.notices.open_beside(next(c for c in ws.carts.all if c["title"] == "Calc"))
    _painted(ws, drv, 20)
    win = ws.wm.windows["desktop"]
    assert ws.run.player is not mine
    seen = []
    at = _mid(dict(ws.wm._strip_buttons(win))["close"])
    drv.touch(*at)
    for _ in range(6):
        _painted(ws, drv, 1)
        gp = ws.input.game_pointer
        seen.append((ws.run.player is mine, bool(gp and (gp[2] or gp[3]))))
    drv.touch_up()
    _painted(ws, drv, 10)
    assert seen[-1][0] and (True, True) not in seen, seen
    assert not ws.run.page_over
