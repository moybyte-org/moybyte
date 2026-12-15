"""A text field where nothing can type (owner call 2026-10-18): a field says
"Pair a keyboard to type" instead of a hint that promises a keystroke. A
keyboard types (the desk's, the T-Deck's), so does a page with a soft
keyboard of its own (the browser's), and so does a console that takes touch
or a pad, through the on-screen keyboard (#239, tests/test_osk.py). What is
left with nothing to type is a console that declares no inputs, with touch
or a pad the input in use, which offers no on-screen keyboard:
`_nothing_types`."""

import pytest

from runtime import ui_draw
from ws_helpers import build_ws, build_ws_with_shelf, make_drv


@pytest.fixture(autouse=True)
def _keys_after():
    yield
    ui_draw.input_kind("keys")


def _nothing_types(ws, kind):
    """`ws` a console that declares no inputs, with input `kind` in use:
    nothing types there."""
    ws.use_inputs(None)
    ui_draw.input_kind(kind)


@pytest.mark.parametrize("kind", ["keys", "tdeck", "pad", "touch"])
def test_a_keyboard_or_the_on_screen_one_types(tmp_path, kind):
    ws = build_ws(tmp_path)
    ws.use_inputs([("local", kind)])
    assert ws.text.can_type()


@pytest.mark.parametrize("kind", ["pad", "touch"])
def test_nothing_types_without_a_keyboard_or_the_on_screen_one(tmp_path, kind):
    ws = build_ws(tmp_path)
    _nothing_types(ws, kind)
    assert not ws.text.can_type()
    ws.soft_keyboard = True
    assert ws.text.can_type(), "a page's soft keyboard types under any input"


def test_a_tap_leaves_the_t_decks_keyboard_typing(tmp_path):
    """The T-Deck Plus has a keyboard and a touch panel: a tap makes touch
    the input in use (its hints hide) and the keyboard can still type (R4-07)."""
    ws = build_ws(tmp_path)
    ws.use_inputs([("kbd", "tdeck"), ("ble", "keys"), ("touch", "touch")])
    ws.input_used("touch")
    assert ui_draw.input_kind() == "touch"
    assert ws.text.can_type()


class _Ble:
    settings_capable = True

    def __init__(self, state):
        self.state = state

    def settings_status(self):
        return True, self.state, "Pocket Keys", None, None


def test_a_bluetooth_keyboard_types_while_it_is_connected(tmp_path):
    """A touch board declares its Bluetooth keyboard from boot: it types
    once one is connected, whatever was touched last."""
    ws = build_ws(tmp_path)
    ws.use_inputs([("ble", "keys")])
    ws.keyboard = kbd = _Ble("scanning")
    assert not ws.text.can_type()
    kbd.state = "ready"
    assert ws.text.can_type()
    ws.input_used("touch")
    assert ws.text.can_type()


def _printed(ws, drv):
    """The text one repaint of the home prints."""
    out = []
    cv = ws.sys_canvas
    real = cv.print

    def spy(text, *a, **kw):
        out.append(str(text))
        return real(text, *a, **kw)
    cv.print = spy
    try:
        ws.mark_dirty()
        drv.frame(1 / 30)
    finally:
        cv.print = real
    return " | ".join(out)


@pytest.mark.parametrize("kind,field", [("keys", True), ("tdeck", True), ("pad", True),
                                        ("touch", True), ("nothing", False)])
def test_settings_name_is_a_field_only_where_something_types(tmp_path, kind, field):
    """Where nothing types the Name row shows the saved name, read-only,
    and says to pair a keyboard to change it (an info row, no stop to type
    into, no Done hint)."""
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    ws.system.set("name", "Moy")
    ws.open_settings()
    if kind == "nothing":
        _nothing_types(ws, "touch")
    else:
        ws.use_inputs([("local", kind)])
    ws.settings_layer.show_row("name")
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(1 / 30)
    page = ws.settings_layer.rows
    assert (page.drawn("name") == "field") is field
    drawn = page.engine.stop_kinds()
    infos = [k for k, kind in drawn.items() if kind == "info" and k.startswith("info#")]
    # the read-only Name row (an info row reading the saved name) only where
    # nothing types; the note's group is shown on the same `!can_type`, and
    # where it lies is test_settings_layer_pixels' (under the General card)
    assert len(infos) == (0 if field else 1), drawn
    assert page.engine.s.name_shown == "Moy" and page.engine.s.can_type is field


@pytest.mark.parametrize("kind,hints", [("keys", ("confirm", "Connect", "cancel", "Cancel")),
                                        ("pad", ("back", "Cancel")),
                                        ("touch", ("back", "Cancel"))])
def test_the_wifi_prompt_promises_connect_only_where_something_types(tmp_path, kind, hints):
    """The password prompt's strip names Connect only where a field is there
    to type into; elsewhere it is Cancel alone (R4-08). In the focused field
    Cancel names the key that never types."""
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    ws.open_settings()
    if kind == "keys":
        ws.use_inputs([("local", kind)])
    else:
        _nothing_types(ws, kind)
    sl = ws.settings_layer
    sl.open_page("wifi")
    sl.wifi_pick = "Cafe"
    got = []
    for _ in range(2):
        ws.mark_dirty()
        drv.frame(1 / 30)
        got.append(sl.wifi.engine.hints())          # what the prompt's band names after the frame
    assert got[-1] == hints, got
    assert all(("Connect" in h) == ("Connect" in hints) for h in got if "Cancel" in h), got


@pytest.mark.parametrize("kind", ["pad", "touch"])
def test_the_home_search_says_to_pair_a_keyboard_where_nothing_types(tmp_path, kind):
    ws = build_ws_with_shelf(tmp_path, 4)
    drv = make_drv(ws)
    drv.frame(1 / 30)
    import home_strip_ui
    ws.home.open_search()
    _nothing_types(ws, kind)
    _printed(ws, drv)
    # (the strip's search field says it empty: its page's state)
    assert home_strip_ui.s.searching and home_strip_ui.s.search_hint == ws.no_keyboard_text
    ws.use_inputs([("local", "keys")])
    _printed(ws, drv)
    assert home_strip_ui.s.searching and home_strip_ui.s.search_hint == ""
