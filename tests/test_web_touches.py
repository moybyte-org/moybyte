"""Every finger on a phone's page is a contact (docs/multitouch_2026-12.md,
the browser): the page sends each touch or pen pointer on its canvas as
tdown/tmove/tup by its pointerId, with its size, web_input.PageContacts
runs them through a board's palm rules (moy_touch.h, THE PAGE) and writes
the page's contact set, the set's primary is the pointer and a cart's
touch(0), and the others are in the lowest free slot from press to lift;
the page's `navigator.maxTouchPoints` is the count a cart's `needs` is
held to. The decode runs here as the worker runs it (web_boot._apply's
callbacks); the browser half is tests/test_web_touch_e2e.py's."""

import os
import sys

import pytest

from web_host import import_web_boot

import moy_input as mi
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
        web_boot = import_web_boot()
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
    send(_at("tdown", ws, 40, 50, 7))
    _frames(ws, drv, 1)
    send(_at("tdown", ws, 200, 120, 9))
    _frames(ws, drv, 2)
    got = _slots_py(ws)
    assert got[0][:2] == (40, 50) and got[0][3], "the primary is touch(0)"
    assert got[1] == (200, 120, False, True), got
    assert got[2:] == [None] * 4

    send(_at("tmove", ws, 210, 130, 9))
    _frames(ws, drv, 2)
    assert _slots_py(ws)[1] == (210, 130, False, True)

    send({"type": "tup", "id": 7})
    _frames(ws, drv, 2)
    got = _slots_py(ws)
    assert not got[0][3], "the primary lifted"
    assert got[1] == (210, 130, False, True), "a finger keeps its slot to its lift"
    send(_at("tdown", ws, 100, 100, 11))
    _frames(ws, drv, 2)
    got = _slots_py(ws)
    assert got[0][:2] == (100, 100) and got[0][3], \
        "a press while the pointer is free is the pointer, as on a board"
    assert got[1] == (210, 130, False, True), got

    send({"type": "tup", "id": 9}, {"type": "tup", "id": 11})
    _frames(ws, drv, 2)
    assert _slots_py(ws)[1:] == [None] * 5


def test_a_cancelled_or_unknown_pointer_holds_nothing(tmp_path, web_boot):
    ws, drv, send = _page(tmp_path, web_boot, 5)
    send(_at("tdown", ws, 20, 20, 1))
    _frames(ws, drv, 2)
    send({"type": "tmove", "id": 3, "x": 1, "y": 1}, {"type": "tup", "id": 3})
    send(_at("tdown", ws, 60, 60, 4), _at("tdown", ws, 70, 70, 4))
    _frames(ws, drv, 2)
    got = _slots_py(ws)
    assert got[1] == (60, 60, False, True) and got[2] is None, "one contact a pointerId"
    send({"type": "tup", "id": 4})
    _frames(ws, drv, 2)
    assert _slots_py(ws)[1] is None


def test_a_fingers_press_move_and_lift_are_each_a_frames():
    down = {"type": "tdown", "id": 2, "x": 1, "y": 1, "s": 0}
    move = {"type": "tmove", "id": 2, "x": 5, "y": 5, "s": 0}
    up = {"type": "tup", "id": 2}
    assert web_input.frame_cut([down, up]) == 1, "a quick tap is held for a frame"
    assert web_input.frame_cut([up, down]) == 2, "a lift alone is no cut"
    assert web_input.frame_cut([down, {"type": "tup", "id": 5}]) == 2, "another finger's lift"
    assert web_input.frame_cut([down, move]) == 1, "the press keeps its own place"
    assert web_input.frame_cut([move, up]) == 1, "the last place is seen held"
    assert web_input.frame_cut([move, dict(move, x=9), {"type": "tup", "id": 5}]) == 3


# -- palm rejection: the page's sizes through a board's rules ---------------------


class _Src:
    def __init__(self):
        self.sets = []

    def contacts(self, rows):
        self.sets.append(list(rows))

    @property
    def last(self):
        return [(x, y) for x, y, _cid, _f in self.sets[-1]]


FINGER = 40                         # CSS px: a fingertip's width
PALM = mi.TOUCH_PAGE_LARGE + 60     # a palm's


@pytest.fixture
def page(monkeypatch):
    """A PageContacts on a clock the test moves (`page.ms`)."""
    clock = [1000]
    monkeypatch.setattr(web_input, "_ticks_ms", lambda: clock[0])
    pc = web_input.PageContacts(_Src(), 5)
    pc.clock = clock
    return pc


def _ev(t, pid, x=0, y=0, s=None, pen=False):
    ev = {"type": t, "id": pid}
    if t != "tup":
        ev.update(x=x, y=y)
        if s is not None:
            ev["s"] = s
    if pen:
        ev["pen"] = 1
    return ev


def test_a_finger_with_a_size_is_a_contact_and_the_pointer(page):
    assert page.heard(_ev("tdown", 5, 10, 20, FINGER)) == (10, 20, True)
    assert page._src.last == [(10, 20)]
    assert page.heard(_ev("tmove", 5, 12, 22, FINGER)) == (12, 22, False)
    assert page.heard(_ev("tup", 5)) is False


def test_a_palm_is_a_contact_while_no_stylus_draws(page):
    """The page sets no `always` (moy_touch.h, THE PAGE): with no pen in the
    session nothing fires, and a flat hand plays."""
    assert page.heard(_ev("tdown", 1, 50, 50, PALM)) == (50, 50, True)
    assert page._src.last == [(50, 50)]


def test_a_palm_beside_a_drawing_pen_is_no_contact_and_never_the_pointer(page):
    assert page.heard(_ev("tdown", 1, 10, 10, pen=True)) == (10, 10, True)
    assert page.heard(_ev("tdown", 2, 300, 200, PALM)) is None, "the pointer is the pen's"
    assert page._src.last == [(10, 10)], "the palm is in no slot"
    assert page.heard(_ev("tmove", 1, 14, 12)) == (14, 12, False)
    assert page.heard(_ev("tmove", 2, 310, 205, 40)) is None, "rejected to its lift"
    assert page._src.last == [(14, 12)]
    assert page.heard(_ev("tup", 2)) is None


def test_a_palm_that_spreads_under_a_pen_is_dropped_from_that_move(page):
    page.heard(_ev("tdown", 1, 10, 10, pen=True))
    assert page.heard(_ev("tdown", 2, 300, 200, FINGER)) is None, "a finger beside the pen"
    assert page._src.last == [(10, 10), (300, 200)]
    page.heard(_ev("tmove", 2, 302, 200, PALM))
    assert page._src.last == [(10, 10)]


def test_the_drawing_lasts_past_the_pens_lift(page):
    page.heard(_ev("tdown", 1, 10, 10, pen=True))
    assert page.heard(_ev("tup", 1)) is False
    page.clock[0] += 1000
    assert page.heard(_ev("tdown", 2, 300, 200, PALM)) is None, "between two strokes"
    page.heard(_ev("tup", 2))
    page.clock[0] += 2000
    assert page.heard(_ev("tdown", 3, 300, 200, PALM)) == (300, 200, True), "the drawing ended"


def test_a_palm_that_had_the_pointer_lets_it_go_to_the_pen(page):
    assert page.heard(_ev("tdown", 2, 300, 200, PALM)) == (300, 200, True)
    assert page.heard(_ev("tdown", 1, 10, 10, pen=True)) == (10, 10, True), \
        "the palm's pointer cancelled, the pen's at once"
    assert page._src.last == [(10, 10)]
    assert page.heard(_ev("tup", 1)) is False


def test_a_pen_is_always_a_contact_even_on_a_palm(page):
    page.heard(_ev("tdown", 1, 10, 10, pen=True))
    page.heard(_ev("tdown", 2, 300, 200, PALM))
    near = mi.TOUCH_PAGE_NEAR // 2
    assert page.heard(_ev("tdown", 3, 300 + near, 200, FINGER)) is None
    assert page._src.last == [(10, 10)], "a finger beside the palm goes with it"
    page.heard(_ev("tup", 1))
    page.heard(_ev("tdown", 4, 300 - near, 200, pen=True))
    assert (300 - near, 200) in page._src.last, "a pen beside a palm is a contact"


@pytest.mark.parametrize("s", [None, 0, 1])
def test_a_page_that_measures_no_size_rejects_nothing(page, s):
    page.heard(_ev("tdown", 1, 10, 10, pen=True))
    page.heard(_ev("tdown", 2, 300, 200, s))
    page.heard(_ev("tmove", 2, 304, 200, s))
    assert page._src.last == [(10, 10), (304, 200)]


def test_a_pages_touch_moves_the_pointer_through_apply_events(page):
    class P:
        down = click = False
        at = None

        def place(self, x, y):
            self.at = (x, y)

    p, mods = P(), []
    web_input.apply_events([dict(_ev("tdown", 1, 30, 40, FINGER), mods=2)], None, p,
                           on_touch=page.heard, on_mods=mods.append)
    assert (p.at, p.down, p.click, mods) == ((30, 40), True, True, [2])
    p.click = False
    web_input.apply_events([_ev("tdown", 2, 300, 200, FINGER), _ev("tmove", 2, 310, 200)],
                           None, p, on_touch=page.heard)
    assert (p.at, p.click) == ((30, 40), False), "a second finger is no pointer"
    web_input.apply_events([_ev("tup", 1)], None, p, on_touch=page.heard)
    assert not p.down


@pytest.mark.parametrize("touches,plays", [(0, False), (1, False), (5, True)])
def test_the_pages_touches_are_what_needs_is_held_to(tmp_path, web_boot, touches, plays):
    ws, drv, send = _page(tmp_path, web_boot, touches, needs={"touch": 2})
    assert player_fit.touches(ws) == max(touches, 1), "a mouse's page reads one"
    p = ws.run.player
    if plays:
        assert p.cart_error is None and p.notice_title is None
    else:
        assert p.notice_title == "Needs a multi-touch screen.", p.cart_error
