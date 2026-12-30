"""The touch controls beside a game (runtime/shell/touch_pad.py): on a
console played by finger alone the stick, A, B and pause stand beside the
game, never over it, press the buttons the game reads through the real
pointer path, open the pause card, and go away on a key press."""

import collections
import ctypes
import json
import os

import pytest

from runtime import host_app, layout_base, ui_draw
from runtime import moy_input as mi
from runtime import touch_pad as T
from ws_helpers import build_desktop_ws, build_ws, make_drv, open_cart

DT = 1 / 30
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOUCH = (("touch", "touch"), ("ble", "keys"))

# A game that counts the presses it reads.
COUNTER = """
a = 0
b = 0
right = 0
def _update(dt=None):
    global a, b, right
    if btnp("a"):
        a += 1
    if btnp("b"):
        b += 1
    if btn("right"):
        right += 1
def _draw():
    cls(1)
"""


@pytest.fixture(autouse=True)
def _keys_after():
    yield
    ui_draw.input_kind("keys")
    ui_draw.hint_kind("keys")
    layout_base.dock_keys(0)


def _frames(ws, drv, n=3):
    for _ in range(n):
        ws.mark_dirty()
        drv.frame(DT)


def _play(tmp_path, title="Moy's Jump", src=None, console=True, inputs=TOUCH):
    """A 7" 1024x600 desk console played by touch, `title` running: in
    console mode full screen, or on the desk."""
    if src is not None:
        carts = str(tmp_path / "carts")
        host_app.moy_carts.ensure_dirs(carts)
        host_app.moy_carts.create(title, carts, src=src, type="game")
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0)
    drv = make_drv(ws)
    ws.use_inputs(list(inputs))
    if console:
        ws.wm.enter_console()
    else:
        ws.home.open_desk()
    _frames(ws, drv)
    open_cart(ws, title)
    _frames(ws, drv, 4)
    assert ws.screen == "desktop" and ws.run.player.cart_error is None
    return ws, drv


def _centre(r):
    return r[0] + r[2] // 2, r[1] + r[3] // 2


def _tap(ws, drv, r):
    x, y = _centre(r)
    drv.touch(x, y)
    drv.frame(DT)
    drv.touch_up()
    _frames(ws, drv, 2)


def _stick(ws, drv, dx, dy, n=8):
    """A finger down on the stick's ring, moved (dx, dy), held `n` frames."""
    tp = ws.tpad
    drv.touch(tp.cx, tp.cy)
    drv.frame(DT)
    drv.touch_drag(tp.cx + dx, tp.cy + dy)
    for _ in range(n):
        drv.frame(DT)


def _game_rect(ws):
    ox, oy, s = ws.wm.viewport()
    gc = ws.run.canvas
    return ox, oy, gc.w * s, gc.h * s


def _meets(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


# -- when and where it shows -------------------------------------------------------------


def test_it_stands_beside_a_full_screen_game_never_over_it(tmp_path):
    ws, drv = _play(tmp_path)
    tp = ws.tpad
    assert tp.on and tp.shows()
    g = _game_rect(ws)
    r = tp.ring
    for part in ((tp.cx - r, tp.cy - r, 2 * r, 2 * r), tp.a, tp.b, tp.pause):
        assert not _meets(part, g), (part, g)
    assert tp.cx < g[0] and tp.a[0] >= g[0] + g[2], "the stick left, A right"
    per_mm = tp.per_mm()
    for part in (tp.a, tp.b, tp.pause):
        assert part[2] >= T.MIN_TAP_MM * per_mm


def _faces_held(ws):
    """Whether moy_tpad holds its faces' block: a face filled into the
    system canvas answers -1 without one."""
    cv = ws.sys_canvas
    return mi.tpad_face(T.F_GROUND, 0, cv._buf, cv._stride, 0, 0) == 0


# A game that quits from its own update: its exit runs inside the game
# layer, as the end of a run in the kernel's front does.
QUITTER = """
n = 0
def _update(dt=None):
    global n
    n += 1
    if n > 12:
        quit()
def _draw():
    cls(1)
"""


def test_a_game_quitting_from_its_frame_keeps_its_faces_given_back(tmp_path):
    """The run ends inside the frame whose layers it stacked: the dead game
    composites once more, and that composite lays the pad out again for no
    game (TouchPad.release)."""
    ws, drv = _play(tmp_path, title="Quitter", src=QUITTER)
    tp = ws.tpad
    assert tp.shows() and _faces_held(ws)
    _frames(ws, drv, 12)
    assert ws.cart is None, "the game quit"
    assert not tp.shows() and not _faces_held(ws), "the faces went with the game"
    assert tp.fits, "fits keeps whether it stood beside the game"


def test_the_games_end_gives_its_faces_back_and_the_next_game_lays_it_again(tmp_path):
    ws, drv = _play(tmp_path)
    tp = ws.tpad
    assert tp.shows() and _faces_held(ws)
    ws.home.go_home()
    _frames(ws, drv)
    assert not tp.shows() and not _faces_held(ws), "the faces went with the game"
    open_cart(ws, "Moy's Jump")
    _frames(ws, drv, 4)
    assert tp.shows() and _faces_held(ws), "laid out and faced again"


@pytest.mark.parametrize("top", [False, True])
def test_a_key_takes_it_off_the_glass_of_a_desk_console_s_full_screen_game(tmp_path, top):
    """The game stands where it stood, so the border alone is the pad's to leave."""
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0, pad=True)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    ws.pointer.visible = False
    ws.toggles.set_pad_top(top)
    ws.wm.enter_console()
    open_cart(ws, "Moy's Jump")
    _frames(ws, drv, 4)
    tp, sc = ws.tpad, ws.sys_canvas
    assert tp.shows()
    x0, _y, side, _h = tp.pause
    where = ws.wm.viewport()
    ws.input_used("ble")
    _frames(ws, drv, 4)
    assert not tp.on and ws.wm.viewport() == where
    px = memoryview(sc._buf).cast("B").cast("H")
    for x in (*range(where[0]), *range(x0, sc.w)):
        assert all(px[y * sc.w + x] == px[0] for y in range(sc.h)), x


def test_a_key_hides_it_and_a_touch_brings_it_back(tmp_path):
    ws, drv = _play(tmp_path)
    tp = ws.tpad
    drv.hold("left", True, source="ble")
    _frames(ws, drv, 2)
    drv.hold("left", False, source="ble")
    _frames(ws, drv, 2)
    assert not tp.on and not tp.shows()
    assert ws.wm.play_viewport() is not None, "the kernel may take the run's frame again"
    g = _game_rect(ws)
    drv.touch(g[0] + 10, g[1] + 10)
    drv.frame(DT)
    drv.touch_up()
    _frames(ws, drv, 2)
    assert tp.on and tp.shows()
    _stick(ws, drv, tp.ring // 2, 0, n=0)
    drv.touch_drag(tp.cx + tp.ring, tp.cy)
    drv.frame(DT)
    assert ws.wm.play_viewport() is None, "a knob moving is painted by the console"
    _frames(ws, drv, 4)
    assert tp.holding() and tp.still() and ws.wm.play_viewport() is not None, \
        "a hold standing in every buffer goes to the kernel's front with the game"
    drv.touch_up()
    _frames(ws, drv, 4)
    assert tp.still() and ws.wm.play_viewport() is not None, \
        "the pad standing still in every buffer leaves the kernel the game"


def test_a_console_with_no_touch_input_has_none(tmp_path):
    ws, drv = _play(tmp_path, inputs=(("ble", "keys"),))
    assert not ws.tpad.on and not ws.tpad.shows()


def test_a_handhelds_bands_hold_it_at_a_fingers_size(tmp_path):
    """The Guition's 480x320 (3.5"): the full-screen tier, its game at 1x
    leaving 80 px at each side. The pad standing still in the bands is glass
    the fold's front keeps (moy_fold_keep), so the kernel may take the game,
    and a hold standing in every buffer goes to it with the game."""
    ws = build_ws(tmp_path, sys_size=(480, 320), panel_diagonal_in=3.5)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    open_cart(ws, "Moy's Jump")
    _frames(ws, drv, 4)
    tp = ws.tpad
    assert tp.shows() and tp.still() and tp.fronts()
    assert ws.wm.play_viewport() is not None, "the front keeps the pad's glass"
    ns = ws.run.player.ns
    x0 = ns["x"]
    _stick(ws, drv, tp.ring, 0)
    assert ns["x"] > x0
    _frames(ws, drv, 4)
    assert tp.holding() and tp.still() and ws.wm.play_viewport() is not None
    drv.touch_up()
    _frames(ws, drv)
    _tap(ws, drv, tp.pause)
    assert ws.pause.open


def test_a_folded_frame_keeps_the_bands_it_laid_in_every_buffer(tmp_path):
    """The Guition S3's console frame folds (moy_fold.h): the composite
    draws no bands, so the glass around the game is kept from the buffer
    drawn into (`keep_glass`). The bezel and the pad are laid into each of
    the root's two buffers once; then a still pad costs a frame nothing and
    ships the game's rect alone. An overlay that painted a buffer (a disarm)
    and a moved knob lay again, and the front keeps that glass only once
    every buffer holds it."""
    ws = build_ws(tmp_path, sys_size=(480, 320), panel_diagonal_in=3.5)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    sc = ws.sys_canvas
    keeps = []
    disarms = [0]
    lays = []

    def keep_glass(changed):
        keeps.append(changed)
        return disarms[0]
    sc.keep_glass = keep_glass
    sc.RETAINED_FRAMES = 2
    real_blit = sc.blit_game

    def blit_game(*a, **k):
        real_blit(*a, **k)
        return True                     # the fold took the frame
    sc.blit_game = blit_game
    real_cls = sc.cls

    def cls(c=0):
        lays.append(c)
        real_cls(c)
    open_cart(ws, "Moy's Jump")
    tp = ws.tpad
    paints = []
    real_paint = tp.paint

    def paint(cv, ox=0, oy=0):
        paints.append(1)
        real_paint(cv, ox, oy)
    tp.paint = paint
    _frames(ws, drv, 1)
    sc.cls = cls
    del keeps[:], paints[:]

    def frame():
        del keeps[:], lays[:], paints[:]
        ws.mark_dirty()
        drv.frame(DT)
        return list(keeps), len(lays), len(paints)
    # a play's first kept frames lay each buffer
    disarms[0] = 1
    assert frame() == ([False, True], 1, 1)
    assert ws.wm.play_viewport() is None, "one buffer holds the pad: the front waits"
    assert frame() == ([False, True], 1, 1)
    assert tp.still() and ws.wm.play_viewport() is not None
    for _ in range(3):
        assert frame() == ([False], 0, 0), "a still pad in kept glass costs nothing"
    # an overlay painted a buffer the fold had taken
    disarms[0] += 1
    assert frame() == ([False, True], 1, 1)
    assert frame() == ([False, True], 1, 1)
    assert frame() == ([False], 0, 0)
    # the knob moves: its changes ship, then a still pad again
    drv.touch(tp.cx, tp.cy)
    drv.frame(DT)
    drv.touch_drag(tp.cx + tp.ring, tp.cy)
    assert frame()[0] == [False, True]
    drv.touch_up()
    for _ in range(4):
        frame()
    assert frame() == ([False], 0, 0)
    sc.cls = real_cls


def test_a_game_that_fills_its_glass_leaves_no_room_and_keeps_the_front(tmp_path):
    """The T-Deck's and the CoreS3's 320x240: no bands, no pad (a game Junior
    opens gives half its size up: tests/test_junior_small.py)."""
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    ws.use_inputs([("kbd", "tdeck"), ("touch", "touch")])
    open_cart(ws, "Star Catcher")
    _frames(ws, drv, 4)
    assert ws.tpad.on and not ws.tpad.shows()
    assert ws.wm.play_viewport() is not None


def test_a_desk_game_window_opens_with_room_beside_the_game(tmp_path):
    ws, drv = _play(tmp_path, console=False)
    win = ws.wm.windows["desktop"]
    if win.saved is not None:            # the desk's Play opens it full screen
        ws.wm.toggle_max(win)
        _frames(ws, drv, 4)
    tp = ws.tpad
    assert tp.shows()
    cx, cy, cw, ch = win.content_rect()
    g = _game_rect(ws)
    assert g[0] - cx >= tp.band_w() - 2 and cx + cw - (g[0] + g[2]) >= tp.band_w() - 2
    assert cx <= tp.cx - tp.ring and tp.a[0] + tp.a[2] <= cx + cw


# -- what it presses, through the real pointer path --------------------------------------------


def test_the_stick_walks_moy_and_springs_back(tmp_path):
    ws, drv = _play(tmp_path)
    ns = ws.run.player.ns
    x0 = ns["x"]
    _stick(ws, drv, ws.tpad.ring, 0)
    tp = ws.tpad
    assert tp.dirs == T.D_RIGHT and ws.input.held("right") and not ws.input.held("up")
    assert tp.kx == tp.ring - tp.knob, "the knob clamped to the ring"
    assert ns["x"] > x0, "Moy walked right"
    drv.touch_up()
    _frames(ws, drv, 2)
    assert tp.dirs == 0 and tp.kx == 0 and not ws.input.held("right")


def test_the_dead_zone_and_the_sectors(tmp_path):
    ws, drv = _play(tmp_path)
    tp = ws.tpad
    t = tp.ring - tp.knob
    for dx, dy, want in ((t // 5, 0, 0), (t, 0, T.D_RIGHT), (-t, 0, T.D_LEFT),
                         (0, -t, T.D_UP), (0, t, T.D_DOWN), (t, t, T.D_RIGHT | T.D_DOWN),
                         (-t, -t, T.D_LEFT | T.D_UP), (t, -t // 3, T.D_RIGHT)):
        tp._ox, tp._oy = tp.cx, tp.cy
        tp._stick(tp.cx + dx, tp.cy + dy)
        assert tp.dirs == want, (dx, dy, tp.dirs)
    tp._ox, tp._oy = tp.cx, tp.cy
    tp._stick(tp.cx, tp.cy - t)
    assert tp.angle == 90 and tp.mag == 1000, "the angle and magnitude stay on the pad"
    tp.let_go()


def _zone_px(ws, tp):
    """The stick's zone on the glass, as rows of pixels."""
    gc = ws.sys_canvas
    mv, st = memoryview(gc._buf).cast("H"), gc._stride
    x, y, w, h = tp.zone
    return [bytes(mv[(y + j) * st + x:(y + j) * st + x + w]) for j in range(h)]


PAD_GLASS = [((800, 1280), 10.1), ((600, 1024), 7.0), ((320, 480), 3.5), ((480, 320), 3.5),
             ((1280, 800), 10.1), ((1024, 600), 7.0), ((1024, 600), 10.1)]


@pytest.mark.parametrize("size, diag", PAD_GLASS)
def test_the_stick_comes_to_the_thumb_and_goes_along(tmp_path, size, diag):
    """A thumb down anywhere in the zone presses nothing and has the ring
    under it, whole inside the zone; one past the ring's edge takes it along,
    so a turn back is felt a dead zone later; let go, the glass is what it
    was."""
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=size, panel_diagonal_in=diag,
                                    first_variant="dark", pad=True)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    ws.input_used("touch")
    if ws.wm.has_desk:
        ws.wm.enter_console()
    open_cart(ws, "Star Catcher")
    tp = ws.tpad
    _frames(ws, drv, 4)
    still = _zone_px(ws, tp)
    zx, zy, zw, zh = tp.zone
    t = tp.ring - tp.knob
    for x, y in ((zx + 1, zy + zh - 2), (zx + zw - 2, zy + 2), (zx + zw // 2, zy + zh // 2)):
        if tp._control_at(x, y) != T.G_STICK:
            continue
        drv.touch(x, y)
        drv.frame(DT)
        assert tp.grab == T.G_STICK and tp.dirs == 0 and (tp.kx, tp.ky) == (0, 0), "no jump"
        drv.touch_drag(x + 2, y - 1)
        drv.frame(DT)
        assert tp.dirs == 0, "a tap's roll presses no direction"
        assert zx <= tp.bx - tp.ring and tp.bx + tp.ring < zx + zw
        assert zy <= tp.by - tp.ring and tp.by + tp.ring < zy + zh
        assert abs(tp.bx - x) <= tp.ring and (abs(tp.by - y) <= tp.ring)
        # far right, past the ring: it holds, and comes along
        for i in range(1, 6):
            drv.touch_drag(x + i * t, y)
            drv.frame(DT)
        assert tp.dirs == T.D_RIGHT and tp.kx == t
        far = min(x + 5 * t, size[0] - 1)
        assert tp._ox == far - t, "one travel behind the thumb"
        drv.touch_drag(far - 2 * t, y)
        drv.frame(DT)
        assert tp.dirs == T.D_LEFT, "a turn back is felt at once"
        drv.touch_up()
        _frames(ws, drv, 4)
        assert tp.dirs == 0 and (tp.bx, tp.by) == (tp.cx, tp.cy)
        assert _zone_px(ws, tp) == still, "the ring left something behind"


def test_a_and_b_press_the_games_buttons(tmp_path):
    ws, drv = _play(tmp_path, title="Counter", src=COUNTER)
    ns = ws.run.player.ns
    _tap(ws, drv, ws.tpad.a)
    _tap(ws, drv, ws.tpad.b)
    _tap(ws, drv, ws.tpad.a)
    assert ns["a"] == 2 and ns["b"] == 1
    assert not ws.input.held("a") and not ws.input.held("b")


def test_a_press_on_the_pad_never_reaches_the_games_pointer(tmp_path):
    ws, drv = _play(tmp_path, title="Counter", src=COUNTER)
    x, y = _centre(ws.tpad.a)
    drv.touch(x, y)
    drv.frame(DT)
    gp = ws.input.game_pointer
    assert not gp[2] and not gp[3]
    drv.touch_up()
    _frames(ws, drv)


# -- a second finger (docs/multitouch_2026-12.md) ---------------------------------------


def _second(ws, x, y, cid, edge):
    """A second finger, from a source of its own: the contacts the pointer
    does not follow."""
    ws.input.source("finger2").contacts([(x, y, cid, mi.C_EDGE if edge else 0)])


def test_a_second_finger_holds_a_while_the_stick_walks(tmp_path):
    ws, drv = _play(tmp_path, title="Counter", src=COUNTER)
    ns = ws.run.player.ns
    tp = ws.tpad
    _stick(ws, drv, tp.ring, 0, n=2)
    cid = mi.contact_id()
    x, y = _centre(tp.a)
    _second(ws, x, y, cid, True)
    _frames(ws, drv, 2)
    assert ws.input.held("a") and ws.input.held("right")
    assert tp._sec[T.G_A] == cid and tp.grab == T.G_STICK
    ws.input.source("finger2").contacts([])
    _frames(ws, drv, 2)
    assert not ws.input.held("a") and ws.input.held("right")
    assert ns["a"] == 1
    drv.touch_up()
    _frames(ws, drv)
    assert not ws.input.held("right")


def test_a_second_finger_walks_the_stick_while_the_first_holds_b(tmp_path):
    ws, drv = _play(tmp_path, title="Counter", src=COUNTER)
    tp = ws.tpad
    x, y = _centre(tp.b)
    drv.touch(x, y)
    drv.frame(DT)
    cid = mi.contact_id()
    _second(ws, tp.cx, tp.cy, cid, True)
    _frames(ws, drv, 1)
    _second(ws, tp.cx + tp.ring, tp.cy, cid, False)
    _frames(ws, drv, 2)
    assert ws.input.held("b") and ws.input.held("right")
    ws.input.source("finger2").contacts([])
    _frames(ws, drv, 2)
    assert not ws.input.held("right") and tp.kx == 0
    drv.touch_up()
    _frames(ws, drv)


def test_a_control_one_finger_holds_ignores_a_second(tmp_path):
    ws, drv = _play(tmp_path, title="Counter", src=COUNTER)
    tp = ws.tpad
    _stick(ws, drv, tp.ring, 0, n=2)
    _second(ws, tp.cx, tp.cy + 2, mi.contact_id(), True)
    _frames(ws, drv, 2)
    assert tp._sec[T.G_STICK] == 0 and ws.input.held("right")
    ws.input.source("finger2").contacts([])
    drv.touch_up()
    _frames(ws, drv)


def test_a_second_finger_never_reaches_the_games_buttons_off_the_pad(tmp_path):
    ws, drv = _play(tmp_path, title="Counter", src=COUNTER)
    gx, gy, gw, gh = _game_rect(ws)
    _second(ws, gx + gw // 2, gy + gh // 2, mi.contact_id(), True)
    _frames(ws, drv, 2)
    assert tp_idle(ws.tpad) and not ws.input.held("a")
    ws.input.source("finger2").contacts([])
    _frames(ws, drv)


def tp_idle(tp):
    return tp.grab == T.G_NONE and not any(tp._sec)


def test_pause_opens_the_pause_card(tmp_path):
    ws, drv = _play(tmp_path)
    _tap(ws, drv, ws.tpad.pause)
    assert ws.pause.open and ws.run.player.pace.paused
    # under the card the pad takes nothing: a tap on A is the card's
    drv.system_key()
    _frames(ws, drv)
    assert not ws.pause.open


def _touch_only(tmp_path):
    """A game whose `input` hint is touch alone: no buttons to press."""
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    c = host_app.moy_carts.create("Fingers", carts, src=COUNTER, type="game")
    path = os.path.join(c["path"], "manifest.json")
    with open(path) as f:
        man = json.load(f)
    man["input"] = ["touch"]
    with open(path, "w") as f:
        json.dump(man, f)
    return "Fingers"


def test_a_game_without_buttons_gets_pause_alone(tmp_path):
    ws, drv = _play(tmp_path, _touch_only(tmp_path))
    tp = ws.tpad
    assert tp.shows() and not tp.full
    full_band = int((T.STICK_MM + 2 * T.GAP_MM) * tp.per_mm())
    assert tp.band_w() < full_band, "the room is the game's"
    # where the stick would stand, a press is the game's, never the pad's
    z = tp.zone
    x, y = z[0] + z[2] // 2, z[1] + z[3] * 3 // 5
    drv.touch(x, y)
    drv.frame(DT)
    assert tp.grab == T.G_NONE and not ws.input.held("right")
    drv.touch_up()
    _frames(ws, drv, 2)
    assert ws.run.player.ns["a"] == ws.run.player.ns["b"] == 0
    _tap(ws, drv, tp.pause)
    assert ws.pause.open, "the console key stays reachable"


def test_a_long_hold_on_the_stick_opens_no_menu(tmp_path):
    ws, drv = _play(tmp_path)
    _stick(ws, drv, 0, 0, n=40)
    assert not ws.sysmenu.open and not ws.pause.open
    assert ws.tpad.grab == T.G_STICK
    drv.touch_up()
    _frames(ws, drv)


# -- drawn retained ---------------------------------------------------------------------------


def test_a_still_frame_paints_nothing_and_a_change_paints_it_again(tmp_path):
    ws, drv = _play(tmp_path)
    tp = ws.tpad
    calls = []
    real = tp.paint

    def paint(cv, ox=0, oy=0):
        calls.append(1)
        real(cv, ox, oy)
    tp.paint = paint
    _frames(ws, drv, 6)
    assert not calls, "a still pad paints nothing"
    _stick(ws, drv, tp.ring, 0, n=1)
    assert calls, "the knob moved: it paints"
    n = len(calls)
    for _ in range(6):
        drv.frame(DT)
    assert len(calls) - n <= ws.wm.retained_n(), "held still, once per retained buffer"
    drv.touch_up()
    _frames(ws, drv)


# -- Junior --------------------------------------------------------------------------------


def test_junior_puts_it_in_the_pills_place_under_the_game(tmp_path):
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0, first_variant="dark")
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    ws.home.open_desk()
    cart = [c for c in ws.carts.all if c.get("title") == "Moy's Jump"][0]
    ws.open_in_editor(cart)
    _frames(ws, drv, 4)
    assert ws.editor_app.junior
    tp = ws.tpad
    assert tp.shows()
    j = ws.editor_desk.junior_view()
    ox, oy = ws.editor_desk._origin()
    (gx, gy, gw, gh), _t = next(t for t in j._targets if t[1] == ("game",))
    play = j._play_r
    assert tp.cy - tp.ring >= oy + gy + gh, "under the game"
    assert tp.a[1] + tp.a[3] <= oy + play[1], "above Play"
    assert ws.wm.input_holder() == "menu"
    x0 = ws.run.player.ns["x"]
    _stick(ws, drv, tp.ring, 0)
    assert ws.wm.input_holder() == "desktop", "a press on the pad gives the game the keys"
    assert ws.run.player.ns["x"] > x0
    drv.touch_up()
    _frames(ws, drv)


# -- the kernel's front beside it ------------------------------------------------------------


@pytest.mark.parametrize("console", (True, False))
def test_a_game_played_by_touch_from_boot_takes_the_front_beside_the_pad(tmp_path, console):
    """A touch-only P4 shows the pad from boot (no key pressed yet), so a
    pad that kept the console's frame kept every full-screen VM-free run
    out of the kernel's front: Brick Siege Lua's frame went 6.7 -> 19.4 ms
    on the Waveshare. The pad standing still in every buffer is glass the
    front keeps; a finger on it gives the console the frame, and the
    front comes back once the pad stands still again."""
    mp = pytest.importorskip("runtime.moy_play")
    try:
        mp._play()
    except RuntimeError as exc:
        pytest.skip(str(exc))
    import ctypes
    import shutil
    seed = os.path.join(ROOT, "system_carts", "moybyte.bullet_storm.moy")
    carts = tmp_path / "carts"
    carts.mkdir(parents=True, exist_ok=True)
    shutil.copytree(seed, str(carts / "moybyte.bullet_storm.moy"))
    buf = (ctypes.c_uint16 * (320 * 240))()
    try:
        ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0)
        drv = make_drv(ws)
        ws.use_inputs(list(TOUCH))
        # the device binder's gate (device/desktop_spine.py): the WM's rect
        ws.front_bind = lambda: (ws.wm.play_viewport() is not None
                                 and mp.front_ops(buf, 320, 240))
        if console:
            ws.wm.enter_console()
        else:
            ws.home.open_desk()
        _frames(ws, drv)
        open_cart(ws, "Bullet Storm")
        pl = ws.run.player
        for _ in range(6):
            if pl.front:
                break
            ws.mark_dirty()
            drv.frame(DT)
        tp = ws.tpad
        assert tp.on and tp.shows(), "the pad stands beside the game"
        assert pl.front and mp.front_live(), "the run did not take the front beside the pad"
        # Ended, the launcher drawn, the game again: the glass the last play
        # left is the launcher's now, so the front waits for this play's
        # bezel and pad in every buffer.
        mp.front_end(mp.END_MENU)
        _frames(ws, drv, 4)
        assert ws.run.player is None or not ws.run.player.front
        if not console:
            ws.home.open_desk()
            _frames(ws, drv)
        open_cart(ws, "Bullet Storm")
        pl = ws.run.player
        assert not pl.front, "the front took a glass this play has not painted"
        for _ in range(6):
            if pl.front:
                break
            ws.mark_dirty()
            drv.frame(DT)
        assert pl.front and mp.front_live(), "the second play did not take the front"
    finally:
        if mp.front_live():
            mp.front_end(mp.END_MENU)
        mp.front_ops(None, 0, 0)


# A game that reads a finger and buttons, and lists neither.
BOTH_LUA = """
x, y = 160, 120
function _update(dt)
  if btn("right") then x = x + 1 end
  local tx, ty, _, held = touch()
  if held then x, y = tx, ty end
end
function _draw()
  cls(1)
  rect(x - 4, y - 4, 8, 8, 7)
end
"""


def _front_beside_pad(tmp_path, top=False, src=None):
    """Bullet Storm (or the Lua game `src`; VM-free) in console mode on a touch console, in the
    kernel's front, whose stand-in compositor shows the game on the
    console's own glass and draws the pad's changes there (moy_tpad_paint):
    (ws, the run's input table, the glass canvas)."""
    import shutil
    mp = pytest.importorskip("runtime.moy_play")
    try:
        mp._play()
    except RuntimeError as exc:
        pytest.skip(str(exc))
    import ctypes
    seed = os.path.join(ROOT, "system_carts", "moybyte.bullet_storm.moy")
    carts = tmp_path / "carts"
    carts.mkdir(parents=True, exist_ok=True)
    shutil.copytree(seed, str(carts / "moybyte.bullet_storm.moy"))
    title = "Bullet Storm"
    if src is not None:
        title = "Both"
        at = carts / "both.moy"
        at.mkdir()
        (at / "main.lua").write_text(src)
        (at / "manifest.json").write_text(json.dumps({
            "format": "moy-1", "version": 1, "title": title, "id": "local.both", "runtime": "lua",
            "main": "main.lua", "fps": "free", "canvas": "320x240",
            "moybyte": {"type": "game", "permissions": ["graphics", "input"]}}))
    buf = (ctypes.c_uint16 * (320 * 240))()
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    ws.toggles.set_pad_top(top)
    gc = ws.glass_canvas

    def bind():
        vp = ws.wm.play_viewport()
        return vp is not None and mp.front_ops(
            buf, 320, 240, glass=(gc._buf, gc._stride, gc._bh, vp[0], vp[1], vp[2]))

    ws.front_bind = bind
    ws.wm.enter_console()
    _frames(ws, drv)
    open_cart(ws, title)
    pl = ws.run.player
    for _ in range(6):
        if pl.front:
            break
        ws.mark_dirty()
        drv.frame(DT)
    assert pl.front and mp.front_live(), "the run did not take the front beside the pad"
    return ws, mp._BOUND[0], gc, mp


def _pad_px(gc, tp):
    """The pad's stick, B and A squares on the glass, as rows of pixels."""
    mv = memoryview(gc._buf).cast("H")
    st = gc._stride
    out = []
    r = tp.ring
    for x, y, s in ((tp.cx - r, tp.cy - r, 2 * r + 1), tp.b[:3], tp.a[:3]):
        out.append([bytes(mv[(y + j) * st + x:(y + j) * st + x + s]) for j in range(s)])
    return out


def test_a_finger_on_the_pad_keeps_the_front_and_it_draws_what_the_console_draws(tmp_path):
    """A platformer is played with the stick held: on a P4 a held finger
    handed the console the frame, and Brick Siege Lua lost the front's speed
    exactly while a child played. The front takes the pad's fingers -- the
    stick's directions and A from a second finger reach the game -- and
    draws the knob and the lit button from the faces the console's toolkit
    drew, so its pixels are the console's paint of the same hold, which the
    console takes back with the frame (pinned pixel for pixel)."""
    ws, inp, gc, mp = _front_beside_pad(tmp_path)
    tp = ws.tpad
    try:
        finger = inp.source("glass")
        now = [5000]

        def step():
            inp.begin_frame()
            now[0] += 33
            return mp.front_frame(now[0], 33333)

        still = _pad_px(gc, tp)
        finger.point(tp.cx, tp.cy, True, edge=True)
        assert step() == 1, "a press on the stick keeps the front"
        for i in range(1, 5):
            finger.point(tp.cx + tp.ring * i // 4, tp.cy - 3, True)
            assert step() == 1
        cid = mi.contact_id()
        ax, ay = _centre(tp.a)
        finger.contacts([(ax, ay, cid, mi.C_EDGE)])
        assert step() == 1, "A pressed by a second finger keeps the front"
        finger.contacts([(ax, ay, cid, 0)])
        assert step() == 1
        inp.begin_frame()
        assert mp.front_live() and ws.run.player.front
        assert inp.held("right") and not inp.held("up") and inp.held("a"), \
            "the stick and A press the game's buttons from the front"
        drawn = _pad_px(gc, tp)
        assert drawn[0] != still[0] and drawn[2] != still[2] and drawn[1] == still[1], \
            "the front drew the knob and A, and left B"
        # the console's frame takes the holds back and paints the same pad
        tp.from_front()
        assert tp.grab == T.G_STICK and tp._sec[T.G_A] == cid and tp.dirs == T.D_RIGHT
        tp.paint(gc, 0, 0)
        assert _pad_px(gc, tp) == drawn, "the front's pad is the console's, pixel for pixel"
    finally:
        if mp.front_live():
            mp.front_end(mp.END_MENU)
        mp.front_ops(None, 0, 0)


def test_the_front_moves_the_ring_as_the_console_does(tmp_path):
    """The ring comes to a thumb and goes along with one past its edge in the
    kernel's front too, leaves nothing where it was, and is the console's
    pixel for pixel when the console takes the frame back mid-hold."""
    ws, inp, gc, mp = _front_beside_pad(tmp_path)
    tp = ws.tpad
    try:
        finger = inp.source("glass")
        now = [5000]

        def step(x, y, down=True, edge=False):
            finger.point(x, y, down, edge=edge)
            inp.begin_frame()
            now[0] += 33
            assert mp.front_frame(now[0], 33333) == 1

        still = _zone_px(ws, tp)
        zx, zy, zw, zh = tp.zone
        x, y, t = zx + zw // 2, zy + zh // 4, tp.ring - tp.knob
        step(x, y, edge=True)
        inp.begin_frame()
        assert not any(inp.held(d) for d in ("left", "right", "up", "down"))
        for i in range(1, 7):
            step(x, y + i * t)
        inp.begin_frame()
        assert inp.held("down") and not inp.held("up")
        for _ in range(3):
            step(x, y + 6 * t)
        drawn = _zone_px(ws, tp)
        assert drawn != still
        tp.from_front()
        assert tp.dirs == T.D_DOWN and tp.by > y + 3 * t
        tp.paint(gc, 0, 0)
        assert _zone_px(ws, tp) == drawn, "the front's ring is the console's, pixel for pixel"
        # and let go in front, from another place
        for _ in range(4):
            tp.paint(gc, 0, 0)
        tp._moved -= 10
        assert tp.arm_front()
        step(x, y + 6 * t, down=False)
        for _ in range(3):
            step(x, y, down=False)
        assert _zone_px(ws, tp) == still, "the ring left something behind"
    finally:
        if mp.front_live():
            mp.front_end(mp.END_MENU)
        mp.front_ops(None, 0, 0)


def test_the_front_lets_go_and_pause_is_the_consoles(tmp_path):
    """The stick lifted springs back and drops its direction in front; A
    tapped is read by one merge; a press on pause gives the console the
    frame (its pause card is the console's)."""
    ws, inp, gc, mp = _front_beside_pad(tmp_path)
    tp = ws.tpad
    try:
        finger = inp.source("glass")
        now = [5000]

        def step():
            inp.begin_frame()
            now[0] += 33
            return mp.front_frame(now[0], 33333)

        still = _pad_px(gc, tp)
        finger.point(tp.cx, tp.cy, True, edge=True)
        step()
        finger.point(tp.cx - tp.ring, tp.cy, True)
        step()
        inp.begin_frame()
        assert inp.held("left")
        finger.point(tp.cx - tp.ring, tp.cy, False)
        assert step() == 1
        inp.begin_frame()
        assert not inp.held("left") and _pad_px(gc, tp) == still, "the knob home, unlit"
        ax, ay = _centre(tp.a)
        finger.point(ax, ay, True, edge=True)
        assert step() == 1
        finger.point(ax, ay, False)
        assert step() == 1
        assert inp.held("a"), "a tap is read by a merge"
        inp.begin_frame()
        assert not inp.held("a")
        px, py = _centre(tp.pause)
        finger.point(px, py, True, edge=True)
        assert step() == -1, "a press on pause is the console's"
        assert not mp.front_live() and mp.info()[6] is False
    finally:
        if mp.front_live():
            mp.front_end(mp.END_MENU)
        mp.front_ops(None, 0, 0)


def _rings(gc):
    """The held stick as a canvas that is the glass takes it, or None."""
    buf = bytearray(len(gc._buf))
    return bytes(buf) if mi.tpad_over(buf, gc._stride) else None


def test_the_front_keeps_a_finger_on_the_picture_with_the_stick_on_top(tmp_path):
    """A game that takes touch, its stick on top (tests/test_pad_on_top.py):
    a press on the picture is the game's in front and stays so over the
    border; one that lands in the border is the stick's there too, wherever
    the thumb goes."""
    ws, inp, gc, mp = _front_beside_pad(tmp_path, top=True, src=BOTH_LUA)
    tp = ws.tpad
    ox, oy, s = ws.wm.viewport()
    assert tp.top and tp.zone[2] > ox
    try:
        finger = inp.source("glass")
        now = [5000]

        def step(x, down=True, edge=False):
            finger.point(x, 300, down, edge=edge)
            inp.begin_frame()
            now[0] += 33
            return mp.front_frame(now[0], 33333)

        assert step(ox, edge=True) == 1
        for x in (ox + 60, ox - 30, 5, ox + 20):
            assert step(x) == 1, "the game's finger keeps the front"
        at = ws.run.player.lua.get_global
        assert at("x") == int(20 / s) and at("y") == int((300 - oy) / s)
        inp.begin_frame()
        assert not any(inp.held(d) for d in ("left", "right", "up", "down"))
        assert step(ox + 20, down=False) == 1
        # and the border's is the stick's, in front too, over the picture
        x, y = at("x"), at("y")
        assert step(ox - 1, edge=True) == 1
        for i in range(1, 6):
            assert step(ox - 1 + i * tp.ring) == 1
        inp.begin_frame()
        assert inp.held("right") and at("x") > x and at("y") == y
        # where it is, for the compositor to draw: the front's word, then the console's
        def ring():
            return _rings(gc)

        tp.unlay()                      # what an earlier test's console laid last
        assert ring() and not tp.laid
        front = ring()
        tp.from_front()
        assert ring() is None, "the front's went with its hold"
        tp._placed = ws.frame_state.frames_drawn
        assert tp.lay() and ring() == front
        tp.unlay()
        assert ring() is None
    finally:
        if mp.front_live():
            mp.front_end(mp.END_MENU)
        mp.front_ops(None, 0, 0)


def test_a_hold_the_console_made_goes_to_the_front_with_the_game(tmp_path):
    """A finger already on the stick when the front takes the game (a hold
    from before a resume, or from the run's first frames): the front takes
    the hold with the pad (TouchPad.arm_front), so the direction stays held
    and the release, which only the front sees, lets it go."""
    ws, inp, gc, mp = _front_beside_pad(tmp_path)
    tp = ws.tpad
    try:
        still = _pad_px(gc, tp)
        # the console's hold, as its own frames left it
        tp.grab = T.G_STICK
        tp._ox, tp._oy = tp.cx, tp.cy
        tp._stick(tp.cx + tp.ring, tp.cy)
        tp._moved -= 10                 # painted into every buffer since
        assert tp.holding() and tp.still() and tp.arm_front(), \
            "a hold the console painted goes to the front"
        finger = inp.source("glass")
        finger.point(tp.cx + tp.ring, tp.cy, True)
        inp.begin_frame()
        assert mp.front_frame(9000, 33333) == 1
        inp.begin_frame()
        assert inp.held("right"), "the front keeps the console's hold"
        finger.point(tp.cx + tp.ring, tp.cy, False)
        inp.begin_frame()
        assert mp.front_frame(9033, 33333) == 1
        inp.begin_frame()
        assert not inp.held("right") and _pad_px(gc, tp) == still, \
            "its release in front lets it go and draws the knob home"
    finally:
        if mp.front_live():
            mp.front_end(mp.END_MENU)
        mp.front_ops(None, 0, 0)


def test_the_pads_numbers_are_moy_tpads():
    """The controls, the direction bits and the faces the Python pad names
    are native/moy_input/moy_tpad.h's, which the front reads them by."""
    import re
    with open(os.path.join(ROOT, "native", "moy_input", "moy_tpad.h")) as f:
        h = f.read()

    def enum(first):
        body = h[h.index(first):]
        body = body[:body.index("}")]
        out, v = {}, -1
        for name, val in re.findall(r"(MOY_TPAD_\w+)(?:\s*=\s*(\d+))?", body):
            v = int(val) if val else v + 1
            out[name] = v
        return out

    g = enum("MOY_TPAD_NONE")
    assert (T.G_NONE, T.G_STICK, T.G_A, T.G_B, T.G_PAUSE) == (
        g["MOY_TPAD_NONE"], g["MOY_TPAD_STICK"], g["MOY_TPAD_A"], g["MOY_TPAD_B"],
        g["MOY_TPAD_PAUSE"])
    d = enum("MOY_TPAD_LEFT")
    assert (T.D_LEFT, T.D_RIGHT, T.D_UP, T.D_DOWN) == (
        d["MOY_TPAD_LEFT"], d["MOY_TPAD_RIGHT"], d["MOY_TPAD_UP"], d["MOY_TPAD_DOWN"])
    f = enum("MOY_TPAD_F_GROUND")
    assert (T.F_GROUND, T.F_KNOB, T.F_KNOB + 1, T.F_B, T.F_B + 1, T.F_A, T.F_A + 1) == (
        f["MOY_TPAD_F_GROUND"], f["MOY_TPAD_F_KNOB"], f["MOY_TPAD_F_KNOB_HOT"],
        f["MOY_TPAD_F_B"], f["MOY_TPAD_F_B_HOT"], f["MOY_TPAD_F_A"], f["MOY_TPAD_F_A_HOT"])
    s = enum("MOY_TPAD_S_KX")
    assert (s["MOY_TPAD_S_OX"], s["MOY_TPAD_S_CX"], s["MOY_TPAD_STICK_OUT"]) == (5, 7, 9)


def test_a_mouse_keeps_pause_beside_a_full_screen_game(tmp_path):
    """With a mouse a fullscreen game keeps a drawn pause button, whatever
    keys come (docs/history/input_review_2026-12.md §5.1 rule 6): pause alone."""
    ws, drv = _play(tmp_path, inputs=(("touch", "touch"), ("local", "keys")))
    tp = ws.tpad
    drv.press("a")
    _frames(ws, drv, 3)
    assert not tp.on, "a key hid the touch pad"
    drv.hover(100, 100)
    drv.frame(DT)
    drv.hover(120, 110)
    _frames(ws, drv, 3)
    assert tp.on and tp.shows() and not tp.full, "pause alone"
    drv.press("a")
    _frames(ws, drv, 2)
    assert tp.shows() and tp.pause[2] > 0, "keys keep it"


# -- a pad's other buttons: a pill for each the cart lists -----------------------------

# A game that counts the presses of a pad's other buttons.
OTHERS = """
n = {"x": 0, "y": 0, "l": 0, "r": 0, "select": 0, "start": 0}
def _update(dt=None):
    for k in n:
        if btnp(k):
            n[k] += 1
def _draw():
    cls(1)
"""


def _listing(tmp_path, buttons, size, diagonal_in=3.5):
    """A full-screen console of `size` played by touch, running a game whose
    manifest's "buttons" lists `buttons`."""
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    host_app.moy_carts.create("Others", carts, src=OTHERS, type="game", edit=[])
    (man,) = [p for p in (tmp_path / "carts").glob("*/manifest.json")]
    m = json.loads(man.read_text())
    m["buttons"] = list(buttons)
    man.write_text(json.dumps(m))
    # the boards' table (pad=True): the simulator's eight names hold no Select
    ws = build_ws(tmp_path, sys_size=size, panel_diagonal_in=diagonal_in, pad=True)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    open_cart(ws, "Others")
    _frames(ws, drv, 4)
    assert ws.run.player.cart_error is None and ws.tpad.shows()
    return ws, drv


def _pills(tp):
    return {n: tuple(tp._pill[i]) for i, n in enumerate(T.PILLS) if tp.pills >> i & 1}


def _controls(tp):
    r = tp.ring
    return [(tp.cx - r, tp.cy - r, 2 * r, 2 * r), tuple(tp.a), tuple(tp.b), tuple(tp.pause)]


FOUR = ("a", "b", "x", "y")
SHAPES = T.NAMES[T._SHAPE:]


def _middle(r):
    return r[0] + r[2] / 2, r[1] + r[3] / 2


def _apart(ws, tp):
    """No pill meets another, a control or the game, and each is on the glass;
    A, B, X and Y as a group are discs, a gap apart."""
    pills = _pills(tp)
    game = _game_rect(ws)
    if tp.pills & 3:
        four = [r for r in (tuple(tp.a), tuple(tp.b), pills.pop("x", None), pills.pop("y", None))
                if r]
        for i, p in enumerate(four):
            assert not _meets(p, game) and p[2] == p[3] == tp.a[2], (p, game)
            assert p[0] >= 0 and p[1] >= 0 and p[0] + p[2] <= ws.sys_canvas.w \
                and p[1] + p[3] <= ws.sys_canvas.h, p
            for q in list(pills.values()) + _controls(tp)[:1] + _controls(tp)[3:]:
                assert not _meets(p, q), (p, q)
            for q in four[i + 1:]:
                (ax, ay), (bx, by) = _middle(p), _middle(q)
                assert ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5 > p[2], (p, q)
    pills = list(pills.values())
    for i, p in enumerate(pills):
        assert p[0] >= 0 and p[1] >= 0 and p[0] + p[2] <= ws.sys_canvas.w \
            and p[1] + p[3] <= ws.sys_canvas.h, p
        assert not _meets(p, game), (p, game)
        for q in pills[i + 1:] + _controls(tp):
            assert not _meets(p, q), (p, q)


def test_a_cart_with_no_other_buttons_gets_no_pill(tmp_path):
    ws, _drv = _listing(tmp_path, (), (480, 320))
    assert ws.tpad.pills == 0 and _pills(ws.tpad) == {}


def test_select_and_start_stand_over_the_stick_and_the_buttons_beside_a_game(tmp_path):
    """The Guition's 480x320: Select at the top of the left band and Start
    under it, the right one too narrow for it beside pause, a finger high, each
    pressing its button; Start's tap is the game's, and no pause card opens.
    The stick, A, B and pause stand where a game that lists neither has them."""
    ws, drv = _listing(tmp_path / "bare", (), (480, 320))
    bare = _controls(ws.tpad)
    ws, drv = _listing(tmp_path, ("select", "start"), (480, 320))
    assert [c[1:] for c in _controls(ws.tpad)] == [c[1:] for c in bare]
    tp = ws.tpad
    pills = _pills(tp)
    assert sorted(pills) == ["select", "start"]
    _apart(ws, tp)
    game = _game_rect(ws)
    assert pills["select"][0] + pills["select"][2] <= game[0]
    assert pills["start"][0] + pills["start"][2] <= game[0]
    tap = int(T.MIN_TAP_MM * tp.per_mm() + 0.999)
    assert all(p[2] >= tap and p[3] >= tap for p in pills.values())
    for p in pills.values():
        assert p[1] + p[3] <= tp.cy - tp.ring, "over the stick"
    n = ws.run.player.ns["n"]
    _tap(ws, drv, pills["start"])
    _tap(ws, drv, pills["select"])
    _tap(ws, drv, pills["start"])
    assert n["start"] == 2 and n["select"] == 1
    assert not ws.pause.open and not ws.input.held("start")


def test_on_a_wide_glass_start_stands_beside_pause(tmp_path):
    """The 7" 1024x600: Select at the top of the left band, Start beside pause
    at the right one's, and A and B where a game that lists neither has them."""
    ws, _drv = _listing(tmp_path / "bare", (), (1024, 600), 7.0)
    bare = tuple(ws.tpad.a), tuple(ws.tpad.b), ws.tpad.cx, ws.tpad.cy
    ws, _drv = _listing(tmp_path, ("select", "start"), (1024, 600), 7.0)
    tp = ws.tpad
    pills = _pills(tp)
    _apart(ws, tp)
    assert (tuple(tp.a), tuple(tp.b), tp.cx, tp.cy) == bare
    assert pills["start"][0] + pills["start"][2] < tp.pause[0]
    assert pills["start"][1] + pills["start"][3] <= tp.pause[1] + tp.pause[3]


SIZES = [((1024, 600), 7.0), ((1280, 800), 10.1), ((1024, 600), 10.1), ((800, 1280), 10.1),
         ((320, 480), 3.5)]


@pytest.mark.parametrize("size, diag", SIZES)
def test_a_game_that_lists_x_and_y_has_a_pad_s_four(tmp_path, size, diag):
    """A at the right, B below, X above and Y at the left, of one size, a
    finger's and more; L and R as high as each other over the stick and the
    four, where a thumb on them reaches, and Select, Start and pause at the
    top, away from the thumbs. Each presses its own button."""
    ws, drv = _listing(tmp_path, T.PILLS, size, diag)
    tp = ws.tpad
    pills = _pills(tp)
    assert sorted(pills) == sorted(T.PILLS)
    _apart(ws, tp)
    (ax, ay), (bx, by) = _middle(tp.a), _middle(tp.b)
    (xx, xy), (yx, yy) = _middle(pills["x"]), _middle(pills["y"])
    assert xy < ay == yy < by and yx < xx == bx < ax
    assert abs((ax - bx) - (by - ay)) <= 1 and ay - xy == by - ay, "a diamond"
    mm = tp.per_mm()
    assert tp.a[2] >= 8.5 * mm, tp.a[2] / mm
    left, right = pills["l"], pills["r"]
    assert left[1:] == right[1:] and left[1] + left[3] < tp.cy - tp.ring
    assert right[1] + right[3] < pills["x"][1]
    assert (ay - _middle(right)[1]) / mm < 42, "within a thumb's reach"
    if size[0] > size[1]:
        # a band `four_w` wide holds the four at A's own size
        lone = tp.four_w() / mm
        assert 30 < lone < 31.5
        bd, step = tp._diamond(tp.four_w() - 2 * int(T.GAP_MM * mm), 999, mm, int(T.GAP_MM * mm))
        assert bd == int(T.BTN_MM * mm) and step
    for n in ("select", "start"):
        assert pills[n][3] < tp.a[2] * 2 // 3 and pills[n][1] < left[1] + left[3]
    n = ws.run.player.ns["n"]
    for name in T.PILLS:
        _tap(ws, drv, pills[name])
    assert all(n[k] == 1 for k in T.PILLS), n


def test_a_narrow_band_has_the_four_down_a_column(tmp_path):
    """The Guition's 480x320 sideways: its 80 px bands are 12 mm wide, a
    diamond's buttons there would be 3.5, so X, Y, B and A stand in a column,
    the diamond's order, none smaller than pause's square."""
    ws, drv = _listing(tmp_path, T.PILLS, (480, 320))
    tp = ws.tpad
    pills = _pills(tp)
    assert sorted(pills) == sorted(T.PILLS)
    _apart(ws, tp)
    assert pills["x"][1] < pills["y"][1] < tp.b[1] < tp.a[1]
    assert pills["y"][0] < tp.b[0] < tp.a[0]
    assert tp.a[2] >= tp.pause[2]
    n = ws.run.player.ns["n"]
    for name in T.PILLS:
        _tap(ws, drv, pills[name])
    assert all(n[k] == 1 for k in T.PILLS), n


def test_bands_that_cannot_hold_the_four_keep_select_and_start(tmp_path):
    """A phone held sideways (520x240 on 3.2"): its 100 px bands hold neither
    a diamond nor a column at a finger's size, so Select and Start alone
    stand, with the stick, A and B."""
    ws, _drv = _listing(tmp_path, T.PILLS, (520, 240), 3.2)
    tp = ws.tpad
    assert tp.fits and tp.full
    assert sorted(_pills(tp)) == ["select", "start"]
    _apart(ws, tp)


def _held(ws):
    return {n for n in FOUR if ws.input.held(n)}


def _rects(tp):
    return dict(_pills(tp), a=tuple(tp.a), b=tuple(tp.b))


@pytest.mark.parametrize("size, diag, pairs", [
    ((1024, 600), 7.0, ("xy", "yb", "ba", "ax")), ((480, 320), 3.5, ("xy", "yb", "ba"))])
@pytest.mark.parametrize("second", [False, True])
def test_a_thumb_between_two_of_the_four_holds_both(tmp_path, size, diag, pairs, second):
    """One finger rolls from a button to the next: the first alone, both where
    it lies between them, the next alone, and off them all what it held, up to
    its lift. The primary finger, and one beside a thumb on the stick."""
    ws, drv = _listing(tmp_path, T.PILLS, size, diag)
    tp = ws.tpad
    if second:
        drv.touch(tp.cx, tp.cy)
        _frames(ws, drv, 1)
    cid = mi.contact_id()

    def at(x, y, edge=False):
        x, y = int(x), int(y)
        if second:
            _second(ws, x, y, cid, edge)
        elif edge:
            drv.touch(x, y)
        else:
            drv.touch_drag(x, y)
        _frames(ws, drv, 2)

    for one, two in pairs:
        r = _rects(tp)
        (x0, y0), (x1, y1) = _middle(r[one]), _middle(r[two])
        if second:
            cid = mi.contact_id()
        at(x0, y0, True)
        assert _held(ws) == {one}
        at((x0 + x1) / 2, (y0 + y1) / 2)
        assert _held(ws) == {one, two}, "between them"
        assert tp._lit(T.G_PILL) == ("x" in (one, two))
        at(x1, y1)
        assert _held(ws) == {two}, "rolled on"
        at(x1 + (300 if second else 0), 2)
        assert _held(ws) == {two}, "off them it keeps its button"
        if second:
            ws.input.source("finger2").contacts([])
        else:
            drv.touch_up()
        _frames(ws, drv, 2)
        assert _held(ws) == set()


@pytest.mark.parametrize("size, diag, mm", [((1024, 600), 7.0, 3.3), ((480, 320), 3.5, 2.8)])
def test_a_thumb_meant_for_one_of_the_four_holds_one(tmp_path, size, diag, mm):
    """A finger that lands `mm` millimetres off a button's middle, whichever
    way, holds that button alone."""
    import math
    ws, _drv = _listing(tmp_path, T.PILLS, size, diag)
    tp = ws.tpad
    ids = {"a": T.G_A, "b": T.G_B, "x": T.G_X, "y": T.G_Y}
    for name, r in _rects(tp).items():
        if name not in ids:
            continue
        cx, cy = _middle(r)
        for deg in range(0, 360, 5):
            x = int(cx + mm * tp.per_mm() * math.cos(math.radians(deg)))
            y = int(cy + mm * tp.per_mm() * math.sin(math.radians(deg)))
            assert (T.tpad_at(x, y), T.tpad_also(x, y)) == (ids[name], T.G_NONE), (name, deg)


def test_games_with_a_and_b_alone_hold_one_button_a_finger(tmp_path):
    ws, _drv = _listing(tmp_path, ("l", "r", "select", "start"), (1024, 600), 7.0)
    tp = ws.tpad
    (ax, ay), (bx, by) = _middle(tp.a), _middle(tp.b)
    for i in range(11):
        assert T.tpad_also(int(ax + (bx - ax) * i / 10), int(ay + (by - ay) * i / 10)) == T.G_NONE
    assert tp.four_w() == 0


def test_the_four_print_what_the_cart_s_module_names(tmp_path):
    """A module's `faces` (cart_modules.py) as the pad shows them, A, B, X and
    Y: shapes and letters; a character it has no picture for is the button's
    own letter, and so is each of a game that names none."""
    ws, drv = _listing(tmp_path, T.PILLS, (1024, 600), 7.0)
    tp = ws.tpad
    seen = {}
    for faces in (None, "ABXY", SHAPES, "CB\u2620A"):
        ws.cart["faces"] = faces
        tp.release()
        _frames(ws, drv, 4)
        assert ws.run.player.cart_error is None and tp.shows()
        seen[faces] = [_rect_px(ws.sys_canvas, r)
                       for r in (tp.a, tp.b, tp._pill[0], tp._pill[1])]
    letters, shapes, odd = seen["ABXY"], seen[SHAPES], seen["CB\u2620A"]
    assert seen[None] == letters
    assert all(a != b for a, b in zip(letters, shapes))
    assert odd[2] == letters[2] and odd[1] == letters[1], "X keeps its letter"
    assert odd[0] != letters[0] and odd[3] != letters[3]


def _over_the_edge(tmp_path, pad_top=True, hint=("buttons",)):
    """A 7" glass's density whose game leaves bands of 112 px, 17 mm, as a
    1024x600's does at 2.5 times: too narrow for a diamond."""
    ws, drv = _listing(tmp_path, T.PILLS, (864, 480), 5.83)
    ws.toggles.set_pad_top(pad_top)
    ws.cart["input"] = list(hint)
    ws.pointer.visible = False
    ws.tpad.release()
    _frames(ws, drv, 5)
    return ws, drv, ws.tpad


def test_on_top_of_a_large_game_the_four_lie_over_its_edge_as_outlines(tmp_path):
    """With the pad on top of a game whose band is too narrow, the diamond
    keeps its size and lies over the game's edge by an eighth of it at most,
    outlines alone, with everything else in the band; a finger there holds its
    button, whose line lights."""
    ws, drv, tp = _over_the_edge(tmp_path)
    game = _game_rect(ws)
    r = _rects(tp)
    four = [r[n] for n in FOUR]
    assert tp.lined and tp.shows() and tp.four_w() == 0, "no band is asked for"
    assert tp.a[2] >= 10 * tp.per_mm()
    edge = game[0] + game[2]
    assert edge - game[2] // 8 <= min(q[0] for q in four) < edge
    assert max(q[0] + q[2] for q in four) <= ws.sys_canvas.w
    for n in ("l", "r", "select", "start"):
        assert not _meets(r[n], game) and not any(_meets(r[n], q) for q in four), n
    # the game's own colour shows through a button, inside its line
    x, y, s, _h = r["y"]
    inside, line, beside = [_rect_px(ws.sys_canvas, q) for q in (
        (x + s // 4, y + s // 4, 1, 1), (x + s // 2, y + 2, 1, 1), (x - 6, y + s // 2, 1, 1))]
    assert inside == beside != line
    dim = _rect_px(ws.sys_canvas, r["y"])
    drv.touch(x + s // 2, y + s // 2)
    _frames(ws, drv, 2)
    assert _held(ws) == {"y"} and _rect_px(ws.sys_canvas, r["y"]) != dim
    (bx, by), (yx, yy) = _middle(r["b"]), _middle(r["y"])
    drv.touch_drag(int((bx + yx) / 2), int((by + yy) / 2))
    _frames(ws, drv, 2)
    assert _held(ws) == {"b", "y"}
    drv.touch_up()
    _frames(ws, drv, 2)
    assert _held(ws) == set() and _rect_px(ws.sys_canvas, r["y"]) == dim


@pytest.mark.parametrize("pills", [(), ("select", "start")])
def test_on_top_of_a_large_game_b_stays_beside_a_over_its_edge(tmp_path, pills):
    """A and B alone in that band are at their size, diagonal as anywhere, B
    partly over the game as an outline; a finger holds either."""
    ws, drv = _listing(tmp_path, pills, (864, 480), 5.83)
    ws.toggles.set_pad_top(True)
    ws.cart["input"] = ["buttons"]
    ws.pointer.visible = False
    ws.tpad.release()
    _frames(ws, drv, 5)
    tp = ws.tpad
    game = _game_rect(ws)
    edge = game[0] + game[2]
    assert tp.lined and tp.shows() and tp.a[2] == tp.b[2] >= 10 * tp.per_mm()
    assert tp.b[0] + tp.b[2] < tp.a[0] and tp.b[1] < tp.a[1]
    assert edge - game[2] // 8 <= tp.b[0] < edge <= tp.a[0]
    assert not _meets(tp.pause, game) and not _meets(tp.pause, tp.a)
    for name, p in (("a", tp.a), ("b", tp.b)):
        dim = _rect_px(ws.sys_canvas, p)
        drv.touch(p[0] + p[2] // 2, p[1] + p[3] // 2)
        _frames(ws, drv, 2)
        assert _held(ws) == {name} and _rect_px(ws.sys_canvas, p) != dim
        drv.touch_up()
        _frames(ws, drv, 2)
        assert _held(ws) == set() and _rect_px(ws.sys_canvas, p) == dim
    ws.toggles.set_pad_top(False)
    _frames(ws, drv, 5)
    assert not tp.lined and not _meets(tp.b, _game_rect(ws))


@pytest.mark.parametrize("top, hint", [(False, ("buttons",)), (True, ("buttons", "touch"))])
def test_beside_a_game_or_over_one_a_finger_plays_the_four_stay_in_the_band(tmp_path, top, hint):
    ws, _drv, tp = _over_the_edge(tmp_path, top, hint)
    assert tp.shows() and not tp.lined and sorted(_pills(tp)) == sorted(T.PILLS)
    assert not any(_meets(q, _game_rect(ws)) for q in _rects(tp).values())


def test_the_kernel_s_front_lines_the_four_as_the_console_does(tmp_path):
    """moy_tpad says the same outlines for the front as `lay` does for the
    console, at rest and with a button held, and packs no face of theirs."""
    from moy_glass_face import moy_ring_t
    from moy_input_face import _lib
    ws, drv, tp = _over_the_edge(tmp_path)
    lib = _lib()

    def ring():
        o = moy_ring_t()
        assert lib.moy_tpad_ring(ctypes.byref(o))
        assert o.parts == 0x6C          # A, B, X and Y (moy_ring.h)
        o.x = o.y = 0                   # the stick's, which rests
        return bytes(o)

    for held in (T.G_NONE, T.G_Y):
        tp.grab = held
        tp.lay()
        console = ring()
        assert tp.arm_front()
        assert ring() == console, held
        tp.from_front()
        tp.grab = T.G_NONE
        _frames(ws, drv, 4)             # every buffer painted again: the front may take it


def test_the_note_on_start_and_select_is_a_pad_s(tmp_path, monkeypatch):
    """With the touch pad's pause on the glass nothing is said of the way to
    the menu; a game without it says it (test_system_key.py)."""
    said = []
    from runtime import console_notices
    was = console_notices.Notices.notice
    monkeypatch.setattr(console_notices.Notices, "notice",
                        lambda self, t, *a, **k: said.append(t) or was(self, t, *a, **k))
    ws, _drv = _listing(tmp_path, T.PILLS, (1024, 600), 7.0)
    assert ws.run.buttons[-1] == "start" and "Start + Select: menu" not in said


def test_a_pill_s_press_lands_by_moy_tpad_and_only_start_s_is_the_consoles(tmp_path):
    """The pills' rects are in the geometry moy_tpad takes, so one C body
    says what a press lands on for the console and the kernel's front. A
    held L leaves the pad still, the front's to take with its hold; Start
    is the console's key, so its pill held keeps the console the frame
    until it is let go."""
    ws, drv = _listing(tmp_path, ("l", "select", "start"), (480, 320))
    tp = ws.tpad
    _frames(ws, drv, 4)
    assert tp.still() and ws.wm.play_viewport() is not None
    for name, r in _pills(tp).items():
        g = T.G_PILL + T.PILLS.index(name)
        for x, y in (_centre(r), (r[0], r[1]), (r[0] + r[2] - 1, r[1] + r[3] - 1)):
            assert T.tpad_at(x, y) == tp._control_at(x, y) == g, (name, x, y)
        assert T.tpad_at(r[0] - 1, r[1]) != g and T.tpad_at(r[0], r[1] + r[3]) != g
    drv.touch(*_centre(_pills(tp)["l"]))
    _frames(ws, drv, 4)
    assert ws.input.held("l") and tp.holding()
    assert tp.still() and ws.wm.play_viewport() is not None, "a held L goes to the front"
    drv.touch_up()
    _frames(ws, drv, 4)
    drv.touch(*_centre(_pills(tp)["start"]))
    _frames(ws, drv, 4)
    assert ws.input.held("start") and tp.holding()
    assert not tp.still() and ws.wm.play_viewport() is None
    drv.touch_up()
    _frames(ws, drv, 4)
    assert not ws.input.held("start") and tp.still() and ws.wm.play_viewport() is not None


# A game that fills its frame with a colour made of the buttons it reads: L 1,
# R 2, Select 4, Start 8, over 1. As a Lua cart, the kernel's own run, and as
# a compiled one (buttons by SPEC.md 7.3's index: l 9, r 10, select 11, start
# 12). The "module" tier is a compiled cart run on its native module
# (tests/fixtures/wasm/dual.moy, which blits a frame of its own).
_SHOULDERS_LUA = """
function _update(dt) end
function _draw()
  local c = 1
  if btn("l") then c = c + 1 end
  if btn("r") then c = c + 2 end
  if btn("select") then c = c + 4 end
  if btn("start") then c = c + 8 end
  cls(c)
end
"""
_SHOULDERS_WAT = """
(module
  (import "moy" "rect" (func $rect (param i32 i32 i32 i32 i32)))
  (import "moy" "btn" (func $btn (param i32 i32) (result i32)))
  (memory (export "memory") 1 1)
  (func (export "_init"))
  (func (export "_update") (param $dt f32))
  (func (export "_draw")
    (call $rect (i32.const 0) (i32.const 0) (i32.const 320) (i32.const 240)
      (i32.add (i32.const 1)
        (i32.add (call $btn (i32.const 9) (i32.const 0))
          (i32.add (i32.shl (call $btn (i32.const 10) (i32.const 0)) (i32.const 1))
            (i32.add (i32.shl (call $btn (i32.const 11) (i32.const 0)) (i32.const 2))
                     (i32.shl (call $btn (i32.const 12) (i32.const 0)) (i32.const 3)))))))))
"""
_SHOULDERS = '{"format": "moy-1", "title": "Shoulders", "id": "test.shoulders", %s, ' \
             '"fps": "free", "canvas": "320x240", "buttons": ["l", "r", "select", "start"], ' \
             '"moybyte": {"type": "game"}}'


def _shoulders(tmp_path, tier, lists=("l", "r", "select", "start"), desk=False):
    """Shoulders, a game that lists L, R, Select and Start, or `lists`, in the kernel's
    front beside the pad on a touch console (`desk`: opened from its desk): (ws, the run's input table,
    the glass canvas, the frame the front draws the game into, moy_play)."""
    import ctypes
    mp = pytest.importorskip("runtime.moy_play")
    try:
        mp._play()
    except RuntimeError as exc:
        pytest.skip(str(exc))
    carts = tmp_path / "carts"
    carts.mkdir(parents=True, exist_ok=True)
    if tier == "compiled":
        from runtime import moy_wasm
        from tools import wasm_cart
        if not moy_wasm.available():
            pytest.skip("no host wasm binding")
        src = tmp_path / "src"
        (src / "src").mkdir(parents=True)
        (src / "src" / "main.wat").write_text(_SHOULDERS_WAT)
        (src / "manifest.json").write_text(
            _SHOULDERS % '"runtime": "wasm", "main": "main.wasm", "memory": 1')
        wasm_cart.build(str(src), str(carts / "test.shoulders.moy"))
    elif tier == "module":
        import test_compiled_cart as cc
        man = os.path.join(cc._built(cc.DUAL, str(carts / "test.shoulders.moy")), "manifest.json")
        with open(man) as f:
            m = json.load(f)
        m.update(id="test.shoulders", title="Shoulders", buttons=["l", "r", "select", "start"])
        m["moybyte"]["config"]["mode"] = 6
        with open(man, "w") as f:
            json.dump(m, f)
    else:
        cart = carts / "test.shoulders.moy"
        cart.mkdir()
        (cart / "main.lua").write_text(_SHOULDERS_LUA)
        man = json.loads(_SHOULDERS % '"runtime": "lua", "main": "main.lua"')
        (cart / "manifest.json").write_text(json.dumps(dict(man, buttons=list(lists))))
    buf = (ctypes.c_uint16 * (320 * 240))()
    # the boards' table (pad=True): the simulator's eight names hold no shoulder
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0, pad=True)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    gc = ws.glass_canvas
    if tier == "module":
        cc._opt(ws, "test.shoulders", "Shoulders")

    def bind():
        vp = ws.wm.play_viewport()
        return vp is not None and mp.front_ops(
            buf, 320, 240, frames=[] if tier != "native" else None,
            glass=(gc._buf, gc._stride, gc._bh, vp[0], vp[1], vp[2]))

    ws.front_bind = bind
    if desk:
        ws.home.open_desk()
    else:
        ws.wm.enter_console()
    _frames(ws, drv)
    open_cart(ws, "Shoulders")
    pl = ws.run.player
    assert pl.cart_error is None, pl.cart_error
    for _ in range(8):
        if pl.front:
            break
        ws.mark_dirty()
        drv.frame(DT)
    assert pl.front and mp.front_live(), "the run did not take the front beside the pad"
    assert sorted(_pills(ws.tpad)) == sorted(lists)
    ws._test_drv = drv
    return ws, mp._BOUND[0], gc, buf, mp


def _rect_px(gc, r):
    mv = memoryview(gc._buf).cast("H")
    st = gc._stride
    return [bytes(mv[(r[1] + j) * st + r[0]:(r[1] + j) * st + r[0] + r[2]]) for j in range(r[3])]


@pytest.mark.parametrize("tier", ["native", "compiled"])
def test_a_held_pill_keeps_the_front_and_reaches_the_game(tmp_path, tier):
    """A game that reads the shoulders is played with one held (Retro's
    Game Boy Advance): the kernel's front takes a finger on a pill as it
    takes one on A, so the game keeps the front's speed, reads the button
    -- a Lua run and a compiled one alike -- and the front draws the pill
    lit from the face the console drew, pixel for pixel what the console
    paints for the same hold. A second finger holds another pill with it.
    Start's pill is the console's: its press gives the frame back."""
    ws, inp, gc, buf, mp = _shoulders(tmp_path, tier)
    tp = ws.tpad
    pills = _pills(tp)
    try:
        finger = inp.source("glass")
        now = [5000]

        def step():
            inp.begin_frame()
            now[0] += 33
            return mp.front_frame(now[0], 33333)

        def colour():
            assert step() == 1          # a frame drawn on what the last one's merge read
            return buf[0]

        plain = colour()
        dim = {n: _rect_px(gc, r) for n, r in pills.items()}
        lx, ly = _centre(pills["l"])
        finger.point(lx, ly, True, edge=True)
        assert step() == 1, "a press on L keeps the front"
        finger.point(lx, ly, True)
        assert step() == 1
        with_l = colour()
        assert mp.front_live() and ws.run.player.front
        assert inp.held("l") and with_l != plain, "the game reads L from the front"
        cid = mi.contact_id()
        sx, sy = _centre(pills["select"])
        finger.contacts([(sx, sy, cid, mi.C_EDGE)])
        assert step() == 1, "Select pressed by a second finger keeps the front"
        finger.contacts([(sx, sy, cid, 0)])
        assert step() == 1
        both = colour()
        assert inp.held("l") and inp.held("select") and both not in (plain, with_l)
        lit = {n: _rect_px(gc, r) for n, r in pills.items()}
        assert lit["l"] != dim["l"] and lit["select"] != dim["select"], "the front lit them"
        assert lit["r"] == dim["r"] and lit["start"] == dim["start"]
        # the second finger lifts: Select comes up in front, its pill dim
        finger.contacts([])
        assert step() == 1
        assert colour() == with_l and not inp.held("select")
        assert _rect_px(gc, pills["select"]) == dim["select"]
        # Start's pill, by another finger: the console's frame takes it
        cid = mi.contact_id()
        tx, ty = _centre(pills["start"])
        finger.contacts([(tx, ty, cid, mi.C_EDGE)])
        assert step() == -1, "a press on Start's pill is the console's"
        assert not mp.front_live()
        # ...which takes the front's hold of L back and paints the same pad
        tp.from_front()
        assert tp.grab == T.G_PILL + T.PILLS.index("l") and tp.holding()
        tp.paint(gc, 0, 0)
        assert _rect_px(gc, pills["l"]) == lit["l"], "the front's pill is the console's"
        assert _rect_px(gc, pills["r"]) == dim["r"]
    finally:
        if mp.front_live():
            mp.front_end(mp.END_MENU)
        mp.front_ops(None, 0, 0)


class _Loop:
    """The kernel's loop over a game beside the pad (moy_loop_step): the
    inputs merged once, then the front's frame while it has the game, and
    where that gives the frame back or the console has it, the console's
    three upcalls in the same frame. A finger is the glass's sample to the
    front and the pointer to the console, as a board's one touch driver is
    both."""

    def __init__(self, ws, inp, mp):
        self.ws, self.inp, self.mp = ws, inp, mp
        self.drv = ws._test_drv
        self.finger = inp.source("glass")
        self.now = 5000
        self.fronts = self.consoles = 0

    def frame(self, at=None, edge=False, second=None):
        """One loop frame, a finger down at `at` (its press this frame when
        `edge`), or none, and a second finger `second` ((x, y, contact id,
        whether it pressed this frame)) the pointer does not follow."""
        from runtime import moy_loop
        ws, drv, mp = self.ws, self.drv, self.mp
        self.now += 33
        down = at is not None
        if down:
            self.finger.point(at[0], at[1], True, edge=edge)
        else:
            self.finger.point(0, 0, False)
        self.finger.contacts([] if second is None else
                             [(second[0], second[1], second[2], mi.C_EDGE if second[3] else 0)])
        self.inp.begin_frame()
        if mp.front_live() and mp.front_frame(self.now, 33333) >= 0:
            self.fronts += 1
            return
        p = ws.pointer
        if down:
            p.place(int(at[0]), int(at[1]))
        p.down = down
        p.click = down and edge
        ws.mark_dirty()
        drv._dt = DT
        moy_loop.drive(ws.router.handle_input, ws.router.handle_pointer, drv._draw, DT)
        self.consoles += 1

    def run(self, n, at=None, second=None):
        for _ in range(n):
            self.frame(at, second=second)

    def done(self):
        if self.mp.front_live():
            self.mp.front_end(self.mp.END_MENU)
        self.mp.front_ops(None, 0, 0)
        self.ws.spine.exit()            # a module left running faults the next one's start


@pytest.mark.parametrize("tier", ["native", "compiled", "module"])
@pytest.mark.parametrize("frames_down", [1, 4])
def test_a_tap_on_start_s_pill_is_one_press_and_the_front_comes_back(tmp_path, tier, frames_down):
    """Start's pill is the console's press: the front gives the frame back
    at its edge, in the loop frame the console routes it in. ONE OWNER
    (touch_pad.py's `_mine`): the console takes the front's holds back
    before it takes that press, so the grab it makes is the one the lift
    finds, Start comes up, the front is taken again and nothing reads a
    held Super (the task manager). A Lua game, a compiled one and a
    compiled cart's native module alike."""
    ws, inp, _gc, _buf, mp = _shoulders(tmp_path, tier)
    tp = ws.tpad
    pl = ws.run.player
    loop = _Loop(ws, inp, mp)
    try:
        loop.run(3)
        assert loop.fronts == 3 and not inp.held("start")
        # the colour the game fills its frame with, which Start changes; the
        # module draws a frame of its own
        plain = _buf[0] if tier != "module" else None
        at = _centre(_pills(tp)["start"])
        loop.frame(at, edge=True)
        assert loop.consoles == 1 and not mp.front_live(), "Start's press is the console's"
        assert tp.grab == T.G_START, "the console's pad holds the press it routed"
        loop.run(frames_down - 1, at)
        assert mp.front_live() is False and tp.grab == T.G_START
        if frames_down > 1:
            assert inp.held("start")
            assert plain is None or _buf[0] != plain, "the game reads Start"
        loop.run(1)                     # the finger lifts
        assert tp.grab == T.G_NONE
        loop.run(6)
        assert not inp.held("start"), "Start came up with the finger"
        assert plain is None or _buf[0] == plain, "and the game reads it up"
        assert not tp.holding() and tp._owe == 0
        assert pl.front and mp.front_live(), "the front has the game again"
        assert not ws.pause.open and pl.paused_at == 0
        assert not ws.wm.top_is(ws.tasks_layer.id), "no held Super: no task manager"
        before = loop.consoles
        loop.run(4)
        assert loop.consoles == before, "and keeps it"
    finally:
        loop.done()


def test_start_s_pill_held_opens_the_task_manager_and_still_comes_up(tmp_path, monkeypatch):
    """Start held is the task manager, on the pill as on a key. The finger
    lifts under it and Start comes up all the same; the run goes on asking
    for the front, which the console gives it when the game shows again."""
    from runtime import console_input
    ws, inp, _gc, _buf, mp = _shoulders(tmp_path, "native")
    tp = ws.tpad
    loop = _Loop(ws, inp, mp)
    monkeypatch.setattr(console_input, "_ticks_ms", lambda: loop.now)
    try:
        loop.run(2)
        at = _centre(_pills(tp)["start"])
        loop.frame(at, edge=True)
        loop.run(console_input.START_HOLD_MS // 33 + 3, at)
        assert ws.wm.top_is(ws.tasks_layer.id), "Start held: the task manager"
        loop.run(3)                     # the finger lifts under it
        assert not inp.held("start") and not tp.holding() and tp._owe == 0
        assert not mp.front_live(), "the console keeps the frame under the task manager"
        loop.run(4)
        assert ws.run.player._front_want and not inp.held("start")
    finally:
        loop.done()


@pytest.mark.parametrize("first", ["l", "stick"])
def test_a_second_finger_s_start_leaves_the_first_finger_s_hold_with_its_owner(tmp_path, first):
    """One finger holds L, or the stick to the right, in the kernel's front;
    a second taps Start. The console takes the first finger's hold with the
    frame and Start's press for its own, each to its release: Start comes
    up with the second finger, the front takes the game and the first hold
    back, and that finger's lift is the front's to see."""
    ws, inp, _gc, _buf, mp = _shoulders(tmp_path, "native")
    tp = ws.tpad
    loop = _Loop(ws, inp, mp)
    try:
        loop.run(2)
        if first == "l":
            at = _centre(_pills(tp)["l"])
            loop.frame(at, edge=True)
            name, grab = "l", T.G_PILL + T.PILLS.index("l")
        else:
            loop.frame((tp.cx, tp.cy), edge=True)
            at = (tp.cx + tp.ring - 2, tp.cy)
            name, grab = "right", T.G_STICK
        loop.run(2, at)
        assert mp.front_live() and inp.held(name), "the front holds it"
        sx, sy = _centre(_pills(tp)["start"])
        cid = mi.contact_id()
        loop.frame(at, second=(sx, sy, cid, True))
        assert not mp.front_live(), "Start's press is the console's"
        assert tp.grab == grab and tp._sec[T.G_START] == cid, "each hold has its owner"
        loop.run(3, at, second=(sx, sy, cid, False))
        assert inp.held(name) and inp.held("start") and not mp.front_live()
        loop.run(6, at)                 # the second finger lifts
        assert not inp.held("start") and tp._sec[T.G_START] == 0
        assert mp.front_live() and inp.held(name), "the front has the game and the hold"
        loop.run(3)                     # the first lifts, in front
        assert mp.front_live() and not inp.held(name)
        assert not tp.holding() or tp._handed
    finally:
        loop.done()


def test_a_tap_on_pause_in_front_opens_the_pause_menu(tmp_path):
    """Pause is the console's press too: the pad holds it from the frame
    the front gave back to its lift, which opens the pause menu."""
    ws, inp, _gc, _buf, mp = _shoulders(tmp_path, "native")
    tp = ws.tpad
    loop = _Loop(ws, inp, mp)
    try:
        loop.run(2)
        at = _centre(tuple(tp.pause))
        loop.frame(at, edge=True)
        assert not mp.front_live() and tp.grab == T.G_PAUSE
        loop.run(2, at)
        assert not ws.pause.open
        loop.run(2)
        assert ws.pause.open and not tp.holding(), "the lift on pause opens the menu"
    finally:
        loop.done()


def test_the_front_draws_more_changes_than_a_present_carries_over_the_next(tmp_path):
    """A present carries three of the pad's rects (the compositors' room
    beside a game). Four controls pressed in one frame are all held at
    once, and the fourth is drawn lit by the next present."""
    ws, inp, gc, _buf, mp = _shoulders(tmp_path, "native")
    tp = ws.tpad
    pills = _pills(tp)
    try:
        finger = inp.source("glass")
        dim = {n: _rect_px(gc, pills[n]) for n in ("l", "r", "select")}
        a_dim = _rect_px(gc, tp.a)
        ax, ay = _centre(tp.a)
        finger.point(ax, ay, True, edge=True)
        ids = [mi.contact_id() for _ in range(3)]
        spots = [_centre(pills[n]) for n in ("l", "r", "select")]
        finger.contacts([(x, y, cid, mi.C_EDGE) for (x, y), cid in zip(spots, ids)])
        inp.begin_frame()
        assert mp.front_frame(5033, 33333) == 1
        finger.point(ax, ay, True)
        finger.contacts([(x, y, cid, 0) for (x, y), cid in zip(spots, ids)])
        inp.begin_frame()
        for n in ("a", "l", "r", "select"):
            assert inp.held(n), n
        lit = [_rect_px(gc, pills[n]) != dim[n] for n in ("l", "r", "select")]
        assert _rect_px(gc, tp.a) != a_dim and lit == [True, True, False], lit
        assert mp.front_frame(5066, 33333) == 1
        assert _rect_px(gc, pills["select"]) != dim["select"], "the next present drew it"
    finally:
        if mp.front_live():
            mp.front_end(mp.END_MENU)
        mp.front_ops(None, 0, 0)


def test_a_thumb_rolls_over_the_four_in_the_kernel_s_front(tmp_path):
    """The front holds what the console's pad holds for the same finger, two
    of the four between them, and draws each lit as the console does, its disc
    alone: the four's squares overlap. The console takes the pair over."""
    ws, inp, gc, _buf, mp = _shoulders(tmp_path, "native", T.PILLS)
    tp = ws.tpad
    r = _rects(tp)
    try:
        finger = inp.source("glass")
        rest = {n: _rect_px(gc, r[n]) for n in FOUR}
        (x0, y0), (x1, y1) = _middle(r["b"]), _middle(r["y"])
        clock = 5000

        def at(x, y, down=True, edge=False):
            nonlocal clock
            finger.point(int(x), int(y), down, edge=edge)
            inp.begin_frame()
            for _ in range(2):
                clock += 33
                assert mp.front_frame(clock, 33333) == 1
                finger.point(int(x), int(y), down)
                inp.begin_frame()
            return {n for n in FOUR if inp.held(n)}, {n for n in FOUR if _rect_px(gc, r[n]) != rest[n]}

        held, drawn = at(x0, y0, edge=True)
        assert held == {"b"} and "b" in drawn
        held, _d = at((x0 + x1) / 2, (y0 + y1) / 2)
        assert held == {"b", "y"}
        both = {n: _rect_px(gc, r[n]) for n in FOUR}
        held, _d = at(x1, y1)
        assert held == {"y"}
        held, drawn = at(x1, y1, down=False)
        assert held == set() and drawn == set(), "every pixel is back"
        # the console's own paint with the same two held
        tp.grab, tp.also = T.G_B, T.G_Y
        tp.paint(ws.glass_canvas)
        assert {n: _rect_px(gc, r[n]) for n in FOUR} == both
        tp.grab = tp.also = T.G_NONE
        tp.paint(ws.glass_canvas)
        at((x0 + x1) / 2, (y0 + y1) / 2, edge=True)
        tp.from_front()
        assert {tp.grab, tp.also} == {T.G_B, T.G_Y}
    finally:
        if mp.front_live():
            mp.front_end(mp.END_MENU)
        mp.front_ops(None, 0, 0)


def test_a_second_finger_holds_a_pill_while_the_stick_walks(tmp_path):
    ws, drv = _listing(tmp_path, ("select", "start"), (480, 320))
    tp = ws.tpad
    n = ws.run.player.ns["n"]
    _stick(ws, drv, tp.ring, 0, n=2)
    assert ws.input.held("right")
    cid = mi.contact_id()
    x, y = _centre(_pills(tp)["select"])
    _second(ws, x, y, cid, True)
    _frames(ws, drv, 2)
    assert ws.input.held("select") and ws.input.held("right")
    assert tp._sec[T.G_PILL + T.PILLS.index("select")] == cid and tp.grab == T.G_STICK
    ws.input.source("finger2").contacts([])
    _frames(ws, drv, 2)
    assert not ws.input.held("select") and ws.input.held("right") and n["select"] == 1
    drv.touch_up()
    _frames(ws, drv)
    assert not ws.input.held("right")


def test_start_with_select_on_the_pills_opens_the_pause_menu(tmp_path):
    """Start is the game's on the touch pad, as on a pad with a Select: held
    with Select it is the pause menu (`Workstation.game_takes_start`)."""
    ws, drv = _listing(tmp_path, ("select", "start"), (480, 320))
    tp = ws.tpad
    assert ws.run.buttons[-1] == "start" and ws.game_takes_start()
    sx, sy = _centre(_pills(tp)["select"])
    drv.touch(sx, sy)
    _frames(ws, drv, 2)
    assert ws.input.held("select") and not ws.pause.open
    x, y = _centre(_pills(tp)["start"])
    _second(ws, x, y, mi.contact_id(), True)
    _frames(ws, drv, 2)
    assert ws.pause.open


def test_the_pad_goes_into_a_block_and_comes_back_for_a_start_with_no_console(tmp_path):
    """`TouchPad.packed` (run/game_boot.py): the geometry, the pen and the
    faces as the front has them, the stick beside and on top, then pause; the
    kernel takes a whole block and no damaged one, and the console's pad
    stands again after."""
    from moy_input_face import _f, _lib, tpad_at, tpad_geo
    from wm_paint import bezel
    ws, drv = _play(tmp_path)
    tp = ws.tpad
    pause = tp.pause
    (beside, top), places = tp.packed(bezel(ws), 320, 240)
    assert places == [(192, 60, 2)] * 3
    assert beside and top and beside != top
    lib = _lib()
    side = pause[2]
    for block in (beside, top):
        whole = block[:len(block) - 2 * side * side]
        buf = _f.wbuf(bytearray(whole))
        assert lib.moy_tpad_load(buf, len(whole), 1024, 600) == 0
        assert tpad_at(pause[0] + side // 2, pause[1] + side // 2) == 4
        out = bytearray(len(whole))
        assert lib.moy_tpad_pack(_f.wbuf(out), len(out)) == len(whole)
        assert out == whole
        assert lib.moy_tpad_load(buf, len(whole) - 2, 1024, 600) == -1
        assert lib.moy_tpad_load(buf, len(whole), 800, 480) == -1
        assert tpad_at(pause[0] + side // 2, pause[1] + side // 2) == 0
    tpad_geo(bytearray(2 * len(tp._geo)))
    _frames(ws, drv, 4)
    assert tp.shows() and tp.pause == pause


@pytest.mark.parametrize("top", [False, True])
@pytest.mark.parametrize("variant", ["dark", "light"])
def test_a_held_button_is_lit_in_the_brightest_a_dark_theme_has(tmp_path, variant, top):
    """Its ink, the name in what the button was filled with; a light theme's
    accent, the name in its ink."""
    ws, drv = _listing(tmp_path, ["a", "b", "x", "y"], (1024, 600), 7.0)
    ws.look.set_theme_variant(variant, persist=False)
    ws.toggles.set_pad_top(top)
    _frames(ws, drv, 3)
    tp = ws.tpad
    assert not tp.whole and not tp.lined
    th, col = ws.theme_colors, ws.sys_canvas._col
    lit, name = (th["ink"], th["surface_alt"]) if variant == "dark" else (th["accent"], th["ink"])

    def colours():
        x, y, w, h = tp.a
        px = memoryview(ws.sys_canvas._buf).cast("B").cast("H")
        n = collections.Counter(px[j * ws.sys_canvas._stride + i] for j in range(y + h // 4, y + h * 3 // 4)
                                for i in range(x + w // 4, x + w * 3 // 4))
        return [c for c, _n in n.most_common(2)]    # the letter's edges are mixed
    assert colours() != [col(lit), col(name)]
    drv.touch(*_middle(tp.a))
    _frames(ws, drv, 3)
    assert _held(ws) == {"a"} and colours() == [col(lit), col(name)]


def test_a_start_of_its_own_packs_the_pad_in_the_shell_s_colours(tmp_path, monkeypatch):
    """A game starts under the cart's colour mask, which leaves the shell's
    colours (64 and up) their low six bits: the launch file is packed out of
    it, and the run has it back, also after a failure."""
    import types
    import game_boot
    import moy_loop
    ws, _drv = _play(tmp_path)
    monkeypatch.setattr(moy_loop, "light_top", lambda: 90, raising=False)
    monkeypatch.setattr(game_boot, "moy_kernel", types.SimpleNamespace(game=lambda *a: None))
    wrote = []
    monkeypatch.setattr(game_boot, "_written", lambda buf: wrote.append(bytes(buf)) or len(buf))

    def start():
        return game_boot.start(ws, {"title": "Pong"}, "/sd/x/main.esp32p4.elf", False, 128, 128,
                               None, None, "")
    th = ws.theme_colors
    assert max(th["surface_alt"], th["border"], th["ink"]) >= 64
    start()                             # the outlines' pen is set by the first that lays them
    wrote.clear()
    start()
    was = ui_draw.cart_text(True)
    try:
        start()
        assert ws.sys_canvas._col(64) == ws.sys_canvas._col(0), "the run's mask is back"
        monkeypatch.setattr(ws.tpad, "packed", lambda *a: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            start()
        assert ws.sys_canvas._col(64) == ws.sys_canvas._col(0)
    finally:
        ui_draw.cart_text(was)
    assert len(wrote) == 2 and wrote[0] == wrote[1]


@pytest.mark.parametrize("size,tops", [((1024, 600), True), ((800, 1280), False)])
def test_a_start_of_its_own_always_has_the_pad_it_asks_for(tmp_path, monkeypatch, size, tops):
    """On top of a game is for a glass held sideways; upright the console
    shows the pad under the game, and so does the start: a launch file that
    asked for a pad it does not hold left a game with no pause."""
    import types
    import game_boot
    import moy_loop
    ws = build_desktop_ws(tmp_path, sys_size=size, panel_diagonal_in=10.1)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    ws.wm.enter_console()
    _frames(ws, drv)
    open_cart(ws, "Moy's Jump")
    _frames(ws, drv, 4)
    ws.toggles.set_pad_top(True)
    monkeypatch.setattr(moy_loop, "light_top", lambda: 90, raising=False)
    monkeypatch.setattr(game_boot, "moy_kernel", types.SimpleNamespace(game=lambda *a: None))
    wrote = []
    monkeypatch.setattr(game_boot, "_written", lambda buf: wrote.append(bytes(buf)) or len(buf))
    pads = []
    packed = ws.tpad.packed
    monkeypatch.setattr(ws.tpad, "packed", lambda *a: pads.append(packed(*a)) or pads[-1])
    game_boot.start(ws, {"title": "Pong"}, "/sd/x/main.esp32p4.elf", False, 320, 240,
                    None, None, "")
    (beside, top), flags = pads[0][0], wrote[0][21]
    assert beside and bool(top) == tops
    assert bool(flags & game_boot.TOP) == tops


def test_a_console_nobody_touches_packs_no_pad(tmp_path):
    ws, _drv = _play(tmp_path, inputs=(("keyboard", "keys"),))
    assert ws.tpad.packed(0, 320, 240)[0] == [b"", b""]
