"""touch(i) and `needs` (moy-spec SPEC.md 7.3, docs/moy_cart_api.md):

  * a cart's touch(1)..touch(4) read the other fingers on the game, through
    the input table's slots (moy_input.h, CART SLOTS), on the Python tier and
    on a Lua run alike; a finger off the game's picture is not the cart's;
  * a cart whose `needs` a console cannot meet is refused before any of its
    code runs, on the notice whose title Get Carts lists it with
    (moy_store_base.needs_why); the author's playtest runs it with the
    notice said as a warning;
  * the release's index carries `needs`, the install reads it, and Get Carts
    lists such a cart with the reason and no Get.
"""

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from runtime import cart_index as ci, host_app, moy_carts, moy_store_base, pkg, player_fit
from runtime import moy_input as mi
from ws_helpers import build_desktop_ws, make_drv, open_cart, select_on_home

ROOT = Path(__file__).resolve().parent.parent
DT = 1 / 30
TOUCH = (("touch", "touch"), ("ble", "keys"))

PY_SRC = """
T = []
def _update(dt=None):
    global T
    T = [touch(i) for i in range(6)]
def _draw():
    cls(1)
"""

# Each slot as pmem words: x, y, flags (tapped 1, held 2), -1s for nil.
LUA_SRC = """
function _update(dt)
  for i = 0, 5 do
    local x, y, t, h = touch(i)
    if x == nil then x, y, t, h = -1, -1, false, false end
    pmem(i * 3, x)
    pmem(i * 3 + 1, y)
    pmem(i * 3 + 2, (t and 1 or 0) + (h and 2 or 0))
  end
end
function _draw() cls(1) end
"""


class _Panel:
    """A touch driver as player_fit.touches reads it."""

    def __init__(self, n):
        self.max = n


def _cart(tmp_path, title, src, runtime="python", needs=None):
    carts = str(tmp_path / "carts")
    moy_carts.ensure_dirs(carts)
    main = "main.lua" if runtime == "lua" else "main.py"
    cart = moy_carts.create(title, carts, src=src, type="game", runtime=runtime, main=main,
                            format="moy-2")
    if needs is not None:
        man_path = os.path.join(cart["path"], "manifest.json")
        with open(man_path) as f:
            man = json.load(f)
        man["needs"] = needs
        with open(man_path, "w") as f:
            json.dump(man, f)
    return carts


def _need_lua():
    from runtime import lua_binding
    if not lua_binding.HostLuaRun.available():
        pytest.skip("host lua binding not built (needs a C compiler)")


def _frames(ws, drv, n=3):
    for _ in range(n):
        ws.mark_dirty()
        drv.frame(DT)


def _play(tmp_path, title, src, runtime="python", touches=5, needs=None):
    """A 7" desk console played by touch, reading `touches` at once, with
    `title` running full screen."""
    _cart(tmp_path, title, src, runtime, needs)
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0)
    ws.touch_panel = _Panel(touches)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    ws.wm.enter_console()
    _frames(ws, drv)
    open_cart(ws, title)
    _frames(ws, drv, 4)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    return ws, drv


def _glass(ws, gx, gy):
    """The glass point over canvas point (gx, gy)."""
    ox, oy, s = ws.wm.viewport()
    return ox + gx * s + s // 2, oy + gy * s + s // 2


def _fingers(ws, *pts):
    """Fingers beside the pointer, from a source of their own: (x, y, id,
    edge) each, in glass coordinates."""
    ws.input.source("fingers").contacts(
        [(x, y, cid, mi.C_EDGE if edge else 0) for x, y, cid, edge in pts])


# -- touch(i) -----------------------------------------------------------------------


def _slots_py(ws):
    return [None if t is None else (t[0], t[1], bool(t[2]), bool(t[3]))
            for t in ws.run.player.ns["T"]]


def _slots_lua(ws):
    run = ws.run.player.lua
    run.flush_pmem()
    p = list(ws.run.project.pmem.cells)
    return [None if p[i * 3] == -1 else (p[i * 3], p[i * 3 + 1], bool(p[i * 3 + 2] & 1),
                                          bool(p[i * 3 + 2] & 2)) for i in range(6)]


@pytest.mark.parametrize("runtime", ["python", "lua"])
def test_every_finger_on_the_game_is_a_slot_from_press_to_lift(tmp_path, runtime):
    if runtime == "lua":
        _need_lua()
    ws, drv = _play(tmp_path, "Slots", PY_SRC if runtime == "python" else LUA_SRC, runtime)
    read = _slots_py if runtime == "python" else _slots_lua
    assert read(ws) == [None] * 6
    a, b = mi.contact_id(), mi.contact_id()
    _fingers(ws, _glass(ws, 40, 50) + (a, True))
    _frames(ws, drv, 1)
    _fingers(ws, _glass(ws, 40, 50) + (a, False), _glass(ws, 200, 120) + (b, True))
    _frames(ws, drv, 2)
    got = read(ws)
    assert got[0] is None, "no pointer: the fingers are slots 1.., never touch(0)"
    assert got[1] == (40, 50, False, True) and got[2] == (200, 120, False, True), got
    assert got[3:] == [None, None, None]
    _fingers(ws, _glass(ws, 200, 121) + (b, False))           # a lifts: b keeps slot 2
    _frames(ws, drv, 2)
    got = read(ws)
    assert got[1] is None and got[2] == (200, 121, False, True), got
    _fingers(ws)
    _frames(ws, drv, 2)
    assert read(ws) == [None] * 6


def test_a_finger_pressed_off_the_games_picture_is_not_the_carts(tmp_path):
    ws, drv = _play(tmp_path, "Slots", PY_SRC)
    ox, oy, _s = ws.wm.viewport()
    assert ox > 0 or oy > 0, "the 7-inch glass letterboxes the 4:3 game"
    _fingers(ws, (max(ox, oy) // 2 if ox else 4, oy // 2 if oy else 4, mi.contact_id(), True))
    _frames(ws, drv, 2)
    assert _slots_py(ws) == [None] * 6
    _fingers(ws)
    _frames(ws, drv)


def test_a_one_pointer_console_has_no_slots(tmp_path):
    ws, drv = _play(tmp_path, "Slots", PY_SRC, touches=None)
    drv.touch(*_glass(ws, 30, 30))
    _frames(ws, drv, 2)
    got = _slots_py(ws)
    assert got[0] is not None and got[1:] == [None] * 5
    drv.touch_up()
    _frames(ws, drv)


# -- needs --------------------------------------------------------------------------


def test_the_words_live_in_one_place():
    c = {"needs": {"touch": 2}}
    assert moy_store_base.needs_touch(c) == 2
    assert moy_store_base.needs_why(c, 5) is None
    assert moy_store_base.needs_why(c, 1) == "Needs a multi-touch screen"
    assert moy_store_base.needs_why({"needs": {"touch": 1}}, None) == "Needs a touch screen"
    assert moy_store_base.needs_why({}, None) is None
    text, title = player_fit.needs_notice(c, 1)
    assert title == "Needs a multi-touch screen." and "2 fingers" in text and "reads 1" in text


def test_the_consoles_touches_are_its_panels_or_one_for_a_mouse():
    class Ws:
        touch_panel = None
        pointer = None
    ws = Ws()
    assert player_fit.touches(ws) is None
    ws.pointer = object()
    assert player_fit.touches(ws) == 1
    ws.touch_panel = _Panel(0)                  # not probed yet
    assert player_fit.touches(ws) == 1
    ws.touch_panel = _Panel(5)
    assert player_fit.touches(ws) == 5


@pytest.mark.parametrize("runtime", ["python", "lua"])
def test_a_cart_this_console_cannot_play_is_refused_before_it_runs(tmp_path, runtime):
    if runtime == "lua":
        _need_lua()
    src = "raise RuntimeError('ran')\n" if runtime == "python" else "error('ran')\n"
    carts = _cart(tmp_path, "Two Hands", src, runtime, needs={"touch": 2})
    ws = host_app.build_workstation(carts)
    assert player_fit.touches(ws) == 1                 # the host's mouse
    open_cart(ws, "Two Hands")
    p = ws.run.player
    assert p.notice_title == "Needs a multi-touch screen.", p.cart_error
    assert "ran" not in (p.cart_error or "")
    assert p.update is None and p.draw is None and p.lua is None
    ws.frame(DT)
    assert p.notice_title == "Needs a multi-touch screen."


def test_a_console_with_the_touches_plays_it(tmp_path):
    carts = _cart(tmp_path, "Two Hands", PY_SRC, needs={"touch": 2})
    ws = host_app.build_workstation(carts)
    ws.touch_panel = _Panel(2)
    open_cart(ws, "Two Hands")
    ws.frame(DT)
    assert ws.run.player.cart_error is None and ws.run.player.notice_title is None


def test_the_shelf_says_why_it_cannot_play_a_cart(tmp_path):
    """The card of a cart this console cannot play says why, Get Carts'
    words, in the home's metadata line (each card's on the shelf, the desk's
    details); a console that can play it says what it always did."""
    carts = _cart(tmp_path, "Two Hands", PY_SRC, needs={"touch": 2})
    ws = host_app.build_workstation(carts)
    cart = next(c for c in ws.carts.all if c["title"] == "Two Hands")
    assert select_on_home(ws, "Two Hands") is not None
    g = ws.launcher

    def sub():
        s = SimpleNamespace()
        g.band_put(s)
        return next(r["sub"] for r in s.cards if r["name"] == "Two Hands").split("\t")
    assert g._meta(cart)[-1] == "Needs a multi-touch screen"
    assert sub()[-1] == "Needs a multi-touch screen"
    ws.touch_panel = _Panel(2)
    assert "Needs a multi-touch screen" not in sub()


def test_the_authors_playtest_runs_it_and_says_so(tmp_path):
    carts = _cart(tmp_path, "Two Hands", PY_SRC, needs={"touch": 2})
    ws = host_app.build_workstation(carts)
    cart = next(c for c in ws.carts.all if c["title"] == "Two Hands")
    ws.launcher.items.append(cart)
    ws.launcher.sel = len(ws.launcher.items) - 1
    ws.open_in_editor(cart)
    ws.text.set_menu_view("code")
    ws.saves.run_code()
    ws.frame(DT)
    p = ws.run.player
    assert p.cart_error is None and p.notice is None and p.update is not None
    assert ws.notice_up is not None and ws.notice_up[0] == "Needs a multi-touch screen."
    assert ws.notice_up[2] == "warn"


# -- the index and Get Carts -----------------------------------------------------------


def test_the_release_index_carries_needs_and_the_install_keeps_it(tmp_path):
    sys.path.insert(0, str(ROOT / "tools"))
    import web_pack
    (tmp_path / web_pack.LICENCE_NAME).write_text("licence")
    e = web_pack.seed_entry(str(ROOT / "system_carts" / "moybyte.two_paddles.moy"), str(tmp_path))
    assert e["needs"] == {"touch": 2}
    assert b"needs" in ci.INSTALL_KEEPS
    assert ci.needs_why(e, 1) == "Needs a multi-touch screen"


def test_install_refuses_a_cart_this_console_cannot_play(tmp_path):
    from test_pkg import Inst
    e = {"id": "two", "name": "Two", "version": 1, "folder": "two.moy", "runtime": "lua",
         "needs": {"touch": 2}}
    assert pkg.blocker(Inst(str(tmp_path)), e, None, None, True) == "Needs a multi-touch screen."
    assert pkg.blocker(Inst(str(tmp_path), touches=5), e, None, None, True) is None


# -- the example ------------------------------------------------------------------------


def test_two_paddles_follows_a_finger_on_each_half(tmp_path):
    """system_carts/moybyte.two_paddles.moy, end to end on a 7" touch console:
    a finger low on the left half and one high on the right half bring each
    paddle (colour 12 left, 8 right) to its finger."""
    import shutil
    _need_lua()
    carts = tmp_path / "carts"
    moy_carts.ensure_dirs(str(carts))
    shutil.copytree(ROOT / "system_carts" / "moybyte.two_paddles.moy",
                    carts / "moybyte.two_paddles.moy")
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0)
    ws.touch_panel = _Panel(5)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    ws.wm.enter_console()
    _frames(ws, drv)
    open_cart(ws, "Two Paddles")
    _frames(ws, drv, 2)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    cv = ws.run.canvas

    def column(x):
        return [y for y in range(cv.h) if cv.pix(x, y) in (8, 12)]

    a, b = mi.contact_id(), mi.contact_id()
    _fingers(ws, _glass(ws, 60, 200) + (a, True), _glass(ws, 260, 40) + (b, True))
    _frames(ws, drv, 1)
    _fingers(ws, _glass(ws, 60, 200) + (a, False), _glass(ws, 260, 40) + (b, False))
    _frames(ws, drv, 30)
    left, right = column(14), column(cv.w - 15)
    assert left and min(left) <= 180 <= max(left), left
    assert right and min(right) <= 20 <= max(right), right
    _fingers(ws)
    _frames(ws, drv)
