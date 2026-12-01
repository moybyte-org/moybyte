"""The on-screen keyboard (#58, runtime/shell/console_osk.py): a console
that takes touch or a pad and has no keyboard of its own docks it under the
field being typed into, the field stays in view above it, its keys type
through the console's input as any keyboard's, and a physical keyboard used
once puts it away for the session."""

import pytest

from runtime import layout_base, ui_draw
from runtime.console_osk import (ABC, K_BACK, K_CHAR, K_ENTER, K_HIDE, K_PAGE, K_SHIFT,
                                 K_SHOW, NUM)
from ws_helpers import build_desktop_ws, build_ws, make_drv

DT = 1 / 30
TOUCH = (("touch", "touch"), ("ble", "keys"))
PAD = (("pad", "pad"), ("touch", "touch"), ("ble", "keys"))


@pytest.fixture(autouse=True)
def _keys_after():
    yield
    ui_draw.input_kind("keys")
    ui_draw.keys_docked(False)
    layout_base.dock_keys(0)


def _frames(ws, drv, n=3):
    for _ in range(n):
        ws.mark_dirty()
        drv.frame(DT)


def _key(ws, kind, label=None):
    for i, k in enumerate(ws.osk.keys):
        if k[4] == kind and (label is None or k[5] == label):
            return i
    raise KeyError((kind, label))


def _tap(ws, drv, kind=K_CHAR, label=None):
    x, y, w, h = ws.osk.keys[_key(ws, kind, label)][:4]
    drv.click(x + w // 2, y + h // 2)
    _frames(ws, drv, 2)


def _name_field(tmp_path, inputs=TOUCH, desk=False):
    """Settings' Name with its edit open, on a console of `inputs`."""
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0) if desk else build_ws(tmp_path)
    drv = make_drv(ws)
    ws.use_inputs(list(inputs))
    ws.system.set("name", "")
    if desk:
        ws.home.open_desk()
        _frames(ws, drv)
    ws.open_settings()
    ws.settings_layer.show_row("name")
    _frames(ws, drv)
    drv.press("a")
    _frames(ws, drv, 4)
    return ws, drv


@pytest.mark.parametrize("inputs,offers", [
    (TOUCH, True), (PAD, True), ((("local", "keys"),), False),
    ((("kbd", "tdeck"), ("ball", "tdeck"), ("ble", "keys"), ("touch", "touch")), False)])
def test_offered_where_touch_or_a_pad_and_no_keyboard_of_its_own(tmp_path, inputs, offers):
    """A T-Deck's keyboard is in hand (its trackball is no pad), so it never
    offers one; a touch or pad console does, and then it types."""
    ws = build_ws(tmp_path)
    ws.use_inputs(list(inputs))
    assert ws.osk.available() is offers
    assert ws.text.can_type()
    ws.soft_keyboard = True
    assert not ws.osk.available(), "a page's soft keyboard is its own"


def test_a_field_types_through_it_and_stays_in_view(tmp_path):
    ws, drv = _name_field(tmp_path)
    osk = ws.osk
    assert osk.shown and ws.input_policy.typing()
    top = osk.rect[1]
    assert osk.rect[1] + osk.rect[3] == ws.sys_canvas.h
    assert ws.layout.cy + ws.layout.ch <= top, "the surface lays out above it"
    _tap(ws, drv, K_SHIFT)
    for c in "moy":
        _tap(ws, drv, K_CHAR, c)
    _tap(ws, drv, K_BACK)
    _tap(ws, drv, K_PAGE, "123")
    assert osk.page == NUM
    _tap(ws, drv, K_CHAR, "7")
    _tap(ws, drv, K_ENTER)
    _frames(ws, drv, 3)
    assert ws.system.get("name") == "Mo7"
    assert not osk.shown and not ws.input_policy.typing()
    assert ws.layout.cy + ws.layout.ch == ws.sys_canvas.h, "the surface has its foot back"


def test_a_physical_key_puts_it_away_for_the_session(tmp_path):
    ws, drv = _name_field(tmp_path)
    assert ws.osk.shown
    ws.input_used("ble")                # a Bluetooth keyboard typed
    _frames(ws, drv, 2)
    assert not ws.osk.shown
    ws.input_used("touch")              # a finger again: the keyboard is in hand
    _frames(ws, drv, 2)
    assert not ws.osk.shown and ws.input_policy.typing()


def test_hide_holds_it_hidden_until_a_tap(tmp_path):
    ws, drv = _name_field(tmp_path)
    _tap(ws, drv, K_HIDE)
    assert not ws.osk.shown and ws.osk.hidden and ws.input_policy.typing()
    assert ws.layout.cy + ws.layout.ch == ws.sys_canvas.h
    drv.click(ws.sys_canvas.w // 2, ws.sys_canvas.h - 4)
    _frames(ws, drv, 2)
    assert not ws.osk.hidden


class _Pad:
    """One frame of a gamepad's presses, as the router reads them."""

    def __init__(self, *names):
        self.names = set(names)
        self.spent = False

    def pressed(self, name):
        return name in self.names

    def steps(self, name):
        return int(name in self.names)

    def spend_edges(self):
        self.spent = True


def test_a_pad_drives_it_as_a_grid(tmp_path):
    ws, drv = _name_field(tmp_path, PAD)
    osk = ws.osk
    assert ui_draw.input_kind() == "pad" and osk.shown and osk.pad_strip()
    assert osk.keys[osk.focus][5] == "q"
    for names in (("down",), ("right",), ("a",)):
        i = _Pad(*names)
        assert osk.handle_keys(i) and i.spent
    _frames(ws, drv, 2)
    assert osk.keys[osk.focus][5] == "s"
    assert osk.handle_keys(_Pad("x")) and osk.page == NUM
    assert osk.handle_keys(_Pad("x")) and osk.page == ABC
    assert osk.handle_keys(_Pad("y"))
    _frames(ws, drv, 2)
    assert osk.handle_keys(_Pad("b"))
    _frames(ws, drv, 2)
    assert osk.handle_keys(_Pad("start"))
    _frames(ws, drv, 3)
    assert ws.system.get("name") == "s"
    assert not osk.shown


def test_select_hides_and_a_brings_it_back(tmp_path):
    ws, drv = _name_field(tmp_path, PAD)
    osk = ws.osk
    assert osk.handle_keys(_Pad("select")) and not osk.shown
    assert osk.handle_keys(_Pad("a")) and osk.shown


def test_a_password_shows_dots_and_its_show_key_draws_it(tmp_path):
    """Under the keyboard the Wi-Fi password is a secret; Show draws it."""
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    ws.open_settings()
    sl = ws.settings_layer
    sl.open_page("wifi")
    sl.wifi_pick = "Cafe"
    _frames(ws, drv, 4)
    osk = ws.osk
    assert osk.shown and osk.secret
    for c in "pw":
        _tap(ws, drv, K_CHAR, c)
    assert sl.wifi_pw == "pw"
    dots = bytes(ws.glass_canvas._buf)
    _tap(ws, drv, K_SHOW)
    assert osk.show_secret
    _frames(ws, drv, 2)
    assert bytes(ws.glass_canvas._buf) != dots
    _tap(ws, drv, K_SHOW)
    _frames(ws, drv, 2)
    assert not osk.show_secret


def test_a_keyboard_in_hand_types_the_password_in_the_clear(tmp_path):
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    ws.use_inputs([("local", "keys")])
    ws.open_settings()
    sl = ws.settings_layer
    sl.open_page("wifi")
    sl.wifi_pick = "Cafe"
    _frames(ws, drv, 4)
    assert not ws.osk.shown
    assert not ui_draw.app_secret(sl.typing_ctx())


def test_the_desk_moves_the_focused_window_above_it_and_back(tmp_path):
    ws, drv = _name_field(tmp_path, desk=True)
    osk = ws.osk
    assert osk.shown and ws.windowed_chrome
    win = ws.wm._focus_win()
    before = ws.wm._keys_fit[1]
    assert win.y + win.h <= osk.rect[1]
    _tap(ws, drv, K_HIDE)
    assert (win.x, win.y, win.w, win.h) == before
