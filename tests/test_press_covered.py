"""A press belongs to the layer it began on until the finger lifts (`InputRouter._route_taps`). A
card, a menu or a question that opens over it ends it there: the page under it is let go at once
and taps nothing, then or when what covered it closes. A notification's banner and an on-screen
keyboard that was up lie beside a page: a press that began on the page passes under them."""

import pytest

from runtime import host_app, layout_base, ui_draw
from runtime.system import notifications as N
from test_app_page_rest import _painted
from test_hidden_bar import opened  # noqa: F401
from test_osk import _name_field
from test_press_owner import SIZES, _hold, wall  # noqa: F401
from ws_helpers import no_unlock_banner, quiesce, select_on_home


@pytest.fixture(autouse=True)
def _as_before():
    yield
    ui_draw.input_kind("keys")
    ui_draw.keys_docked(False)
    layout_base.dock_keys(0)
    del N.NOTES.list[:]


def _cover(ws, how):
    """Open `how` over the page; what closes it again."""
    if how == "stop":
        ws.cart_error = "boom"
        return lambda: ws.pause.close()
    if how == "pause":
        ws.pause.show()
        return ws.pause.close
    if how == "menu":
        ws.toggle_sysmenu()
        return ws.toggle_sysmenu
    ws.confirm.ask_close("Close it?", "It is open.", lambda: None)
    return ws.confirm.cancel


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


def _settings(tmp_path, desk, game):
    """Settings on a page of rows, beside a game on a desk: (ws, drv, a row that opens a page)."""
    ws, drv = _beside_a_game(tmp_path) if game else _desk(tmp_path, desk)
    ws.open_settings()
    _painted(ws, drv, 10)
    x, y, w, h = _place(ws, drv, "settings") if desk else (0, 40, 480, 280)
    sl = ws.settings_layer
    for at in range(y + 20, y + h - 10, 12):
        _hold(ws, drv, x + w // 3, at)
        if sl.page:
            drv.press("b")
            _painted(ws, drv, 20)
            assert not sl.page
            return ws, drv, (x + w // 3, at)
    raise AssertionError("no row opened a page")


@pytest.mark.parametrize("desk,how", [(True, "stop"), (True, "pause"), (True, "menu"), (True, "question"),
                                      (False, "menu"), (False, "question")])
def test_settings_lets_go_of_a_row_something_opened_over(tmp_path, desk, how):
    ws, drv, at = _settings(tmp_path, desk, how in ("stop", "pause"))
    sl = ws.settings_layer
    drv.touch(*at)
    _painted(ws, drv, 6)
    assert sl._host.hold and sl._host.tap_armed()
    close = _cover(ws, how)
    _painted(ws, drv, 6)
    assert ws.modal_layer() is not None
    assert not sl._host.hold and not sl._host.tap_armed(), "the row is held under it"
    drv.touch_up()
    _painted(ws, drv, 6)
    assert not sl.page
    close()
    _painted(ws, drv, 20)
    assert not sl.page, "the row opened its page by itself"
    if desk:
        assert not ws.wm._content_gesture
    _hold(ws, drv, *at)
    assert sl.page, "its next tap does nothing"


@pytest.mark.parametrize("size,windowed", SIZES)
@pytest.mark.parametrize("how", ["pause", "menu", "question"])
def test_an_apps_button_is_not_pressed_by_what_opens_over_it(wall, size, windowed, how):  # noqa: F811
    ws, drv = wall(size, windowed)
    at = size[0] // 2, size[1] // 2 + 20
    drv.touch(*at)
    _painted(ws, drv, 6)
    close = _cover(ws, how)
    _painted(ws, drv, 6)
    assert not ws.run.page_over, "%s opening pressed the button" % how
    drv.touch_up()
    _painted(ws, drv, 6)
    close()
    _painted(ws, drv, 10)
    assert not ws.run.page_over, "%s closing pressed the button" % how
    _hold(ws, drv, *at)
    assert ws.run.page_over, "its next tap does nothing"


@pytest.mark.parametrize("size,windowed", SIZES)
def test_a_banner_that_comes_in_under_a_finger_leaves_the_press_its_pages(wall, size, windowed):  # noqa: F811
    ws, drv = wall(size, windowed)
    N.NOTES.post(N.SHELL, "Ana", "are you coming?")
    _painted(ws, drv, 4)
    x, y, w, h = ws._note_rect
    N.NOTES.dismiss()
    _painted(ws, drv, 10)
    at = x + w // 2, y + h // 2
    drv.touch(*at)
    _painted(ws, drv, 6)
    acted, act = [], N.NOTES.act
    N.NOTES.act = lambda *a: acted.append(a)
    try:
        N.NOTES.post(N.SHELL, "Ana", "are you there?")
        _painted(ws, drv, 6)
        assert ws._note_rect is not None and N.NOTES.up() is not None
        drv.touch_up()
        _painted(ws, drv, 10)
    finally:
        N.NOTES.act = act
    assert not acted, "the finger's lift opened the notification"
    assert ws.run.page_over, "the page lost its tap"


def test_a_drag_let_go_over_the_keyboard_ends_on_its_page(tmp_path):
    ws, drv = _name_field(tmp_path)
    assert ws.osk.shown
    x, y, w, h = ws.osk.rect
    host = ws.settings_layer._host
    drv.touch(x + w // 2, y - 40)
    _painted(ws, drv, 2)
    assert host.hold
    for d in (30, 15, -10, -30):
        drv.touch_drag(x + w // 2, y - d)
        _painted(ws, drv, 1)
    assert host.hold and host.py > y - 5, "the page's drag stopped at the keyboard's edge"
    drv.touch_up()
    _painted(ws, drv, 4)
    assert not host.hold and host.tap == 0 and ws.osk.down < 0


def test_a_mouse_over_settings_marks_no_whole_frame(tmp_path):
    """The rows a mouse passes light up in the pointer's own redraw: the desk is not marked, whose
    every window would paint for it."""
    ws, drv = _desk(tmp_path)
    ws.open_settings()
    _painted(ws, drv, 6)
    x, y, w, h = ws.wm.windows["settings"].content_rect()
    drv.hover(x + w // 3, y + 20)
    _painted(ws, drv, 3)
    marked, mark = [], ws.mark_dirty
    ws.mark_dirty = lambda *a: (marked.append(1), mark(*a))[1]
    for dy in range(30, h - 20, 12):
        drv.hover(x + w // 3, y + dy)
        drv.frame(1 / 30)
    assert not marked, "%d of the moves marked the desk" % len(marked)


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
