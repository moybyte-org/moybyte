"""The touch controls beside a game (runtime/shell/touch_pad.py): on a
console played by finger alone the stick, A, B and pause stand beside the
game, never over it, press the buttons the game reads through the real
pointer path, open the pause card, and go away on a key press."""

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
    """The T-Deck's and the CoreS3's 320x240: no bands, no pad."""
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    ws.use_inputs([("kbd", "tdeck"), ("touch", "touch")])
    open_cart(ws, "Moy's Jump")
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
        tp._stick(dx, dy)
        assert tp.dirs == want, (dx, dy, tp.dirs)
    tp._stick(0, -t)
    assert tp.angle == 90 and tp.mag == 1000, "the angle and magnitude stay on the pad"
    tp.let_go()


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


def _front_beside_pad(tmp_path):
    """Bullet Storm (Lua, VM-free) in console mode on a touch console, in the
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
    buf = (ctypes.c_uint16 * (320 * 240))()
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    gc = ws.glass_canvas

    def bind():
        vp = ws.wm.play_viewport()
        return vp is not None and mp.front_ops(
            buf, 320, 240, glass=(gc._buf, gc._stride, gc._bh, vp[0], vp[1], vp[2]))

    ws.front_bind = bind
    ws.wm.enter_console()
    _frames(ws, drv)
    open_cart(ws, "Bullet Storm")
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
        tp._stick(tp.ring, 0)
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
    assert s["MOY_TPAD_STICK_OUT"] == 5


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


def _apart(ws, tp):
    """No pill meets another, a control or the game, and each is on the glass."""
    pills = list(_pills(tp).values())
    game = _game_rect(ws)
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
    """The Guition's 480x320: Select at the top of the left band, Start at
    the top of the right, a finger high, each pressing its button; Start's
    tap is the game's, and no pause card opens."""
    ws, drv = _listing(tmp_path, ("select", "start"), (480, 320))
    tp = ws.tpad
    pills = _pills(tp)
    assert sorted(pills) == ["select", "start"]
    _apart(ws, tp)
    game = _game_rect(ws)
    assert pills["select"][0] + pills["select"][2] <= game[0]
    assert pills["start"][0] >= game[0] + game[2]
    tap = int(T.MIN_TAP_MM * tp.per_mm() + 0.999)
    assert all(p[2] >= tap and p[3] >= tap for p in pills.values())
    for p in pills.values():
        assert p[1] + p[3] <= min(tp.cy - tp.ring, tp.pause[1]), "over the controls"
    n = ws.run.player.ns["n"]
    _tap(ws, drv, pills["start"])
    _tap(ws, drv, pills["select"])
    _tap(ws, drv, pills["start"])
    assert n["start"] == 2 and n["select"] == 1
    assert not ws.pause.open and not ws.input.held("start")


def test_under_a_game_select_and_start_stand_side_by_side_in_the_middle(tmp_path):
    """A glass held upright (the Guition's 320x480): one row under the
    game, L at the left, Select and Start side by side in the middle, X, Y
    and R at the right, the stick, A and B under them."""
    ws, drv = _listing(tmp_path, T.PILLS, (320, 480))
    tp = ws.tpad
    pills = _pills(tp)
    assert sorted(pills) == sorted(T.PILLS)
    _apart(ws, tp)
    game = _game_rect(ws)
    assert len(set(p[1] for p in pills.values())) == 1, "one row"
    assert all(p[1] >= game[1] + game[3] for p in pills.values())
    order = sorted(pills, key=lambda k: pills[k][0])
    assert order == ["l", "select", "start", "x", "y", "r"], order
    sel, start = pills["select"], pills["start"]
    assert start[0] - (sel[0] + sel[2]) == tp._gap
    mid = (sel[0] + start[0] + start[2]) // 2
    assert abs(mid - ws.sys_canvas.w // 2) <= ws.sys_canvas.w // 8, (mid, pills)
    n = ws.run.player.ns["n"]
    for name in T.PILLS:
        _tap(ws, drv, pills[name])
    assert all(n[k] == 1 for k in T.PILLS), n


def test_bands_that_cannot_hold_every_pill_keep_select_and_start(tmp_path):
    """A phone held sideways (520x240 at the Guition's density): the six
    pills' rows leave its 100 px bands no room for A and B at a finger's
    size, so Select and Start alone stand, with the stick, A and B."""
    size = (520, 240)
    ws, _drv = _listing(tmp_path, T.PILLS, size, 3.5 * (520 ** 2 + 240 ** 2) ** 0.5
                        / (320 ** 2 + 480 ** 2) ** 0.5)
    tp = ws.tpad
    assert tp.fits and tp.full
    assert sorted(_pills(tp)) == ["select", "start"]
    _apart(ws, tp)


def test_tall_bands_hold_every_pill_with_smaller_buttons(tmp_path):
    """The Guition's 480x320: its 80 px bands hold a pill a row, and A and
    B give way to the rows, never under a finger's size."""
    ws, _drv = _listing(tmp_path, T.PILLS, (480, 320))
    tp = ws.tpad
    assert sorted(_pills(tp)) == sorted(T.PILLS)
    _apart(ws, tp)
    tap = int(T.MIN_TAP_MM * tp.per_mm() + 0.999)
    assert tap <= tp.a[2] < int(T.BTN_MM * tp.per_mm())


def test_a_held_pill_is_the_consoles_frame(tmp_path):
    """The kernel's front takes no finger on a pill: while one is held the
    pad is not still, so the console keeps the frame, and takes it again
    once the pill is let go."""
    ws, drv = _listing(tmp_path, ("select", "start"), (480, 320))
    tp = ws.tpad
    _frames(ws, drv, 4)
    assert tp.still() and ws.wm.play_viewport() is not None
    assert T.tpad_at(*_centre(_pills(tp)["start"])) == T.G_NONE, "moy_tpad knows no pill"
    drv.touch(*_centre(_pills(tp)["start"]))
    _frames(ws, drv, 4)
    assert ws.input.held("start") and tp.holding()
    assert not tp.still() and ws.wm.play_viewport() is None
    drv.touch_up()
    _frames(ws, drv, 4)
    assert not ws.input.held("start") and tp.still() and ws.wm.play_viewport() is not None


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
