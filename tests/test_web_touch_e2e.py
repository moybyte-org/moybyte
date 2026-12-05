"""Two fingers on a phone's page reach a cart's touch(0) and touch(1) in a
real browser (docs/multitouch_2026-12.md, the browser): Chrome emulates a
phone's touch screen (five points), two fingers go down on the canvas
through the DevTools protocol (`Input.dispatchTouchEvent`), and the cart,
which declares `"needs": {"touch": 2}`, writes each slot into its pmem,
which the page's state reads. The first finger is the primary, touch(0);
the second keeps touch(1) after the first lifts. A pen and fingers that
carry their size (the DevTools touch point's radius) meet a board's palm
rules (moy_touch.h, THE PAGE): beside a pen a palm is no contact, a
fingertip and a finger of no size are, and with no pen a palm is a finger
too. The same cart on a desktop page with a mouse, which reads one touch
at once, is refused with the notice. The decode is
tests/test_web_touches.py's.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_touch_e2e.py
"""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

import web_e2e  # noqa: E402
from web_e2e import DIST  # noqa: E402

pytestmark = pytest.mark.skipif(
    not os.environ.get("MOYBYTE_WEB_E2E"),
    reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome)")

CART = "touch_cart.moy"
# Each slot as pmem words: x, y, flags (tapped 1, held 2), -1s for nil.
MAIN = """\
function _update(dt)
  for i = 0, 2 do
    local x, y, t, h = touch(i)
    if x == nil then x, y, t, h = -1, -1, false, false end
    pmem(i * 3, x)
    pmem(i * 3 + 1, y)
    pmem(i * 3 + 2, (t and 1 or 0) + (h and 2 or 0))
  end
end
function _draw() cls(1) end
"""
PHONE = {"width": 390, "height": 844, "dpr": 3, "mobile": True}   # upright: the 320x240 glass is the game's


def _site(tmp_path):
    """dist/ as a static site whose shelf also carries the two-finger cart."""
    site = tmp_path / "site"
    site.mkdir()
    for name in os.listdir(DIST):
        if name != "carts.json":
            os.symlink(DIST / name, site / name)
    bundle = json.loads((DIST / "carts.json").read_text())
    bundle[CART + "/manifest.json"] = json.dumps({
        "format": "moy-2", "title": "Touch Cart", "id": "test.touch_cart", "runtime": "lua",
        "main": "main.lua", "canvas": "320x240", "input": ["touch"],
        "needs": {"touch": 2}, "moybyte": {"type": "game"}})
    bundle[CART + "/main.lua"] = MAIN
    (site / "carts.json").write_text(json.dumps(bundle))
    return site


_STATE = ("__moyState().then(s => JSON.stringify({cart: s.cart, err: s.cart_error,"
          " notice: s.notice, pmem: s.pmem}))")


def _slots(state):
    p = state["pmem"] or []
    return [None if len(p) < i * 3 + 3 or p[i * 3] == -1
            else (p[i * 3], p[i * 3 + 1], p[i * 3 + 2] & 2 != 0) for i in range(3)]


def _scenario(tmp_path, name, steps, device=None):
    web_e2e.require("store")
    site = _site(tmp_path)
    server, base = web_e2e.serve(site, web_e2e.free_port())
    try:
        out, js = web_e2e.run(tmp_path, name, "?handheld=1&size=320x240&dev=1&cart=" + CART, steps, base,
                              tmp_path / ("chrome_" + name), boot_ms=30000, device=device)
    finally:
        server.terminate()
        server.wait(timeout=10)
    return out, [json.loads(j) for j in js]


def test_two_fingers_on_a_phones_page_are_touch_0_and_touch_1(tmp_path):
    out, got = _scenario(tmp_path, "touch2", [
        {"note": "the cart up", "wait": 2500},
        {"js": _STATE},
        {"touch": "touchStart", "points": [[60, 80, 1]]},
        {"touch": "touchStart", "points": [[250, 160, 2]], "settle": 600},
        {"js": _STATE},
        {"touch": "touchMove", "points": [[240, 150, 2]], "settle": 300},
        {"touch": "touchEnd", "points": [[60, 80, 1]], "settle": 600},
        {"js": _STATE},
        {"touch": "touchEnd", "points": [[240, 150, 2]], "settle": 600},
        {"js": _STATE},
    ], device=PHONE)
    assert len(got) == 4, "the scenario did not run to its end:\n%s" % out[-4000:]
    start, two, one, none = got
    assert start["cart"] == "Touch Cart" and start["err"] is None and not start["notice"], \
        (start, out[-3000:])
    s0, s1, s2 = _slots(two)
    assert s0 is not None and s0[2] and abs(s0[0] - 60) <= 2 and abs(s0[1] - 80) <= 2, two
    assert s1 is not None and s1[2] and abs(s1[0] - 250) <= 2 and abs(s1[1] - 160) <= 2, two
    assert s2 is None, two
    s0, s1, _ = _slots(one)
    assert s0 is None or not s0[2], "the primary lifted: %r" % one
    assert s1 is not None and s1[2] and abs(s1[0] - 240) <= 2 and abs(s1[1] - 150) <= 2, \
        "the second finger keeps touch(1) to its lift: %r" % one
    assert _slots(none)[1] is None, none


PALM_R = 100     # CSS px: a 200 px wide contact, past TOUCH_PAGE_LARGE
FINGER_R = 15


def _near(slot, x, y):
    return slot is not None and slot[2] and abs(slot[0] - x) <= 2 and abs(slot[1] - y) <= 2


def test_a_palm_beside_a_pen_is_no_finger_on_a_phones_page(tmp_path):
    out, got = _scenario(tmp_path, "palm", [
        {"note": "the cart up", "wait": 2500},
        {"pen": "mousePressed", "at": [60, 80]},
        {"touch": "touchStart", "points": [[250, 160, 2, PALM_R]], "settle": 600},
        {"js": _STATE},
        {"touch": "touchStart", "points": [[200, 60, 3, FINGER_R]]},
        {"touch": "touchStart", "points": [[120, 200, 4]], "settle": 600},
        {"js": _STATE},
        {"touch": "touchEnd", "points": [[250, 160, 2], [200, 60, 3], [120, 200, 4]]},
        {"pen": "mouseReleased", "at": [60, 80], "settle": 2500},
        {"touch": "touchStart", "points": [[250, 160, 5, PALM_R]], "settle": 600},
        {"js": _STATE},
        {"touch": "touchEnd", "points": [[250, 160, 5]], "settle": 300},
    ], device=PHONE)
    assert len(got) == 3, "the scenario did not run to its end:\n%s" % out[-4000:]
    palm, fingers, alone = got
    assert palm["err"] is None, (palm, out[-3000:])
    s0, s1, s2 = _slots(palm)
    assert _near(s0, 60, 80), "the pen is the pointer, touch(0): %r" % palm
    assert s1 is None and s2 is None, "the palm is in no slot: %r" % palm
    s0, s1, s2 = _slots(fingers)
    assert _near(s0, 60, 80), fingers
    assert _near(s1, 200, 60), "a fingertip beside the pen is a contact: %r" % fingers
    assert _near(s2, 120, 200), "a finger the browser gives no radius is a contact: %r" % fingers
    assert _near(_slots(alone)[0], 250, 160), "with no pen a palm is a finger: %r" % alone


def test_a_mouse_page_refuses_a_cart_that_needs_two_fingers(tmp_path):
    out, got = _scenario(tmp_path, "touch_mouse", [
        {"note": "the cart refused", "wait": 2500},
        {"js": _STATE},
    ])
    assert len(got) == 1, out[-4000:]
    st = got[0]
    assert st["notice"] and "2 fingers" in st["notice"], (st, out[-3000:])
