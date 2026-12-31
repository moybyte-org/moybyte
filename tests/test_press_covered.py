"""A press belongs to the layer it began on until the finger lifts (`InputRouter._route_taps`), and
what the lift does is drawn, a game running beside the page or not."""

import pytest

from runtime import host_app
from test_app_page_rest import _painted
from ws_helpers import no_unlock_banner, quiesce, select_on_home


def _beside_a_game(tmp_path):
    """A desk with a game playing in a small window: (ws, drv)."""
    ws, drv = _desk(tmp_path)
    assert select_on_home(ws, "Star Catcher") is not None
    ws.open()
    _painted(ws, drv, 10)
    win = ws.wm.windows["desktop"]
    if win.saved is not None:
        ws.wm.toggle_max(win)
    ws.wm.resize_window(win, 320, 240)
    win.x, win.y = 0, 60
    return ws, drv


def _desk(tmp_path, desk=True):
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600) if desk else (480, 320),
                                    windowed=desk)
    no_unlock_banner(ws)
    quiesce(ws)
    drv = host_app.ConsoleDriver(ws)
    if desk:
        ws.home.open_desk()
    _painted(ws, drv, 5)
    return ws, drv


def _place(ws, drv, kind):
    """App window `kind` clear of the game's; its content's rect."""
    win = ws.wm.windows[kind]
    if win.saved is not None:
        ws.wm.toggle_max(win)
    ws.wm.resize_window(win, 409, 360)
    win.x, win.y = 500, 100
    _painted(ws, drv, 10)
    return win.content_rect()


@pytest.mark.parametrize("app", ["settings", "tasks", "files", "getcarts", "myart", "storybook", "handbook",
                                 "terminal"])
def test_a_tap_in_a_window_beside_a_running_game_is_drawn(tmp_path, app):
    """A game's frame paints its own window alone while nothing else changed: a finger's lift in
    the window beside it is a change, which that window's next frame acts on."""
    ws, drv = _beside_a_game(tmp_path)
    if app == "settings":
        ws.open_settings()
    elif app == "tasks":
        ws.open_tasks()
    else:
        assert ws.spine.open_app(ws.app(app)) is not False
    _painted(ws, drv, 5)
    kind = next(k for k in ws.wm.windows if k != "desktop")
    x, y, w, h = _place(ws, drv, kind)
    layer, drawn = ws.wm.content_for(kind), []
    draw = layer.draw
    layer.draw = lambda *a: (drawn.append(1), draw(*a))[1]
    for at in (y + 44, y + 90, y + h - 30):
        drv.touch(x + w // 3, at)
        _painted(ws, drv, 6)
        del drawn[:]
        drv.touch_up()
        _painted(ws, drv, 20)
        assert drawn, "the lift at %d was never drawn" % at
