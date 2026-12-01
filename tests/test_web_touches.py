"""Every finger on a phone's page is a contact (docs/multitouch_2026-12.md,
the browser): the page sends each touch or pen pointer on its canvas as
tdown/tmove/tup by its pointerId, web_input.PageContacts writes them as the
page's contact set, and a cart reads the primary as touch(0) and the others
in the lowest free slot from press to lift; the page's `navigator.
maxTouchPoints` is the count a cart's `needs` is held to. The decode runs
here as the worker runs it (web_boot._apply's callbacks); the browser half
is tests/test_web_touch_e2e.py's."""

import os
import sys

import pytest

from runtime import player_fit, ui_draw, web_input
from test_cart_needs import PY_SRC, _cart, _frames, _glass, _slots_py
from ws_helpers import build_desktop_ws, make_drv, open_cart

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def web_boot():
    """web_boot imported for its pointer sink -- no VM, no canvas."""
    for p in ("firmware/web_runner", "device", "runtime"):
        d = os.path.join(ROOT, p)
        if d not in sys.path:
            sys.path.insert(0, d)
    try:
        import web_boot
    except Exception as exc:  # noqa: BLE001 -- a wasm-only dep would skip, not fail
        pytest.skip("web_boot not importable on the host: %s" % exc)
    yield web_boot
    ui_draw.input_kind("keys")


def _page(tmp_path, web_boot, touches, needs=None):
    """A 7-inch desk console as a phone's page boots it, reading `touches`
    at once, with the Slots cart playing full screen."""
    _cart(tmp_path, "Slots", PY_SRC, needs=needs)
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0)
    drv = make_drv(ws)
    ws.use_inputs(web_boot.WEB_TOUCH_INPUTS)
    ws.touch_panel = web_input.PageContacts(ws.input.source("touch"), touches)
    sink = web_boot._PointerSink(drv)
    ws.wm.enter_console()
    _frames(ws, drv)
    open_cart(ws, "Slots")
    _frames(ws, drv, 4)

    def send(*events):
        web_input.apply_events(list(events), drv.input, sink, on_touch=ws.touch_panel.heard)
    return ws, drv, send


def _at(t, ws, gx, gy, pid, **kw):
    x, y = _glass(ws, gx, gy)
    ev = {"type": t, "id": pid, "x": x, "y": y}
    ev.update(kw)
    return ev


def test_each_finger_on_the_page_is_its_own_slot_from_press_to_lift(tmp_path, web_boot):
    ws, drv, send = _page(tmp_path, web_boot, 5)
    assert player_fit.touches(ws) == 5
    x, y = _glass(ws, 40, 50)
    send({"type": "down", "x": x, "y": y}, _at("tdown", ws, 40, 50, 7, p=1))
    _frames(ws, drv, 1)
    send(_at("tdown", ws, 200, 120, 9, p=0))
    _frames(ws, drv, 2)
    got = _slots_py(ws)
    assert got[0][:2] == (40, 50) and got[0][3], "the primary is touch(0)"
    assert got[1] == (200, 120, False, True), got
    assert got[2:] == [None] * 4

    send(_at("tmove", ws, 210, 130, 9))
    _frames(ws, drv, 2)
    assert _slots_py(ws)[1] == (210, 130, False, True)

    send({"type": "up"}, {"type": "tup", "id": 7})
    _frames(ws, drv, 2)
    send(_at("tdown", ws, 100, 100, 11, p=0))
    _frames(ws, drv, 2)
    got = _slots_py(ws)
    assert not got[0][3], "the primary lifted"
    assert got[1] == (210, 130, False, True), "a finger keeps its slot to its lift"
    assert got[2] == (100, 100, False, True), "a new finger takes the lowest free slot"

    send({"type": "tup", "id": 9}, {"type": "tup", "id": 11})
    _frames(ws, drv, 2)
    assert _slots_py(ws)[1:] == [None] * 5


def test_a_cancelled_or_unknown_pointer_holds_nothing(tmp_path, web_boot):
    ws, drv, send = _page(tmp_path, web_boot, 5)
    send({"type": "tmove", "id": 3, "x": 1, "y": 1}, {"type": "tup", "id": 3})
    send(_at("tdown", ws, 60, 60, 4, p=0), _at("tdown", ws, 70, 70, 4, p=0))
    _frames(ws, drv, 2)
    got = _slots_py(ws)
    assert got[1] == (60, 60, False, True) and got[2] is None, "one contact a pointerId"
    send({"type": "tup", "id": 4})
    _frames(ws, drv, 2)
    assert _slots_py(ws)[1] is None


def test_a_second_fingers_quick_tap_is_held_for_a_frame():
    down = {"type": "tdown", "id": 2, "x": 1, "y": 1, "p": 0}
    up = {"type": "tup", "id": 2}
    assert web_input.frame_cut([down, up]) == 1
    assert web_input.frame_cut([up, down]) == 2, "a lift alone is no cut"
    assert web_input.frame_cut([down, {"type": "tup", "id": 5}]) == 2, "another finger's lift"


@pytest.mark.parametrize("touches,plays", [(0, False), (1, False), (5, True)])
def test_the_pages_touches_are_what_needs_is_held_to(tmp_path, web_boot, touches, plays):
    ws, drv, send = _page(tmp_path, web_boot, touches, needs={"touch": 2})
    assert player_fit.touches(ws) == max(touches, 1), "a mouse's page reads one"
    p = ws.run.player
    if plays:
        assert p.cart_error is None and p.notice_title is None
    else:
        assert p.notice_title == "Needs a multi-touch screen.", p.cart_error
