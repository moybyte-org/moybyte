"""The touch pad's stick on top of a game (runtime/shell/touch_pad.py, ON TOP;
Settings' Touch controls): the largest game with a band beside it, the knob
alone in the band at rest, the ring over the picture under a thumb and gone
after it, and who gets it."""

import json

import pytest

from runtime import host_app
from runtime import moy_input as mi
from runtime import touch_pad as T
from pictures import apart
from ws_helpers import build_desktop_ws, make_drv, open_cart

DT = 1 / 30
TOUCH = (("touch", "touch"), ("ble", "keys"))
GLASS = [((1024, 600), 7.0, True), ((1280, 800), 10.1, True), ((1024, 600), 10.1, True),
         ((480, 320), 3.5, False)]


def _up(tmp_path, size, diag, s16, title="Brick Siege", top=True, hint=("buttons",)):
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=size, panel_diagonal_in=diag,
                                    first_variant="dark", pad=True)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    ws.input_used("touch")
    ws.pointer.visible = False
    if ws.wm.has_desk:
        ws.wm.enter_console()
    if s16:
        ws.sys_canvas.SCALE_16THS = True
    if top is not None:
        ws.toggles.set_pad_top(top)
    open_cart(ws, title)
    ws.cart["input"] = list(hint) if hint else None
    for _ in range(70):
        drv.frame(DT)
    return ws, drv


def _glass(ws):
    sc = ws.sys_canvas
    return bytes(memoryview(sc._buf).cast("B")[:sc.w * sc.h * 2])


def _off(ws, a, b, box):
    """The pixels of `box` (x0, y0, x1, y1) that differ between two glasses."""
    w = ws.sys_canvas.w
    pa, pb = memoryview(a).cast("H"), memoryview(b).cast("H")
    return [(x, y) for y in range(box[1], box[3]) for x in range(box[0], box[2])
            if pa[y * w + x] != pb[y * w + x]]


@pytest.mark.parametrize("size, diag, s16", GLASS)
def test_the_stick_is_full_size_over_the_game_and_leaves_no_trail(tmp_path, size, diag, s16):
    ws, drv = _up(tmp_path, size, diag, s16)
    tp = ws.tpad
    ox, oy, s = ws.wm.viewport()
    w = size[0]
    assert s == {(1024, 600): 2, (1280, 800): 3}.get(size, 1)
    assert tp.top and tp.shows() and 2 * tp.ring >= int(T.STICK_MM * tp.per_mm()) - 1
    gx1 = ox + int(320 * s)
    for r in (tp.a, tp.b, tp.pause):        # in the band, whole
        assert gx1 <= r[0] and r[0] + r[2] <= w, r
    assert tp.cx + tp.knob <= ox, "at rest the knob stands in the band"
    ws.run.player.pause() if hasattr(ws.run.player, "pause") else None
    ns = ws.run.player.ns
    ns["_update"] = lambda *a: None
    for _ in range(4):
        drv.frame(DT)
    rest = _glass(ws)
    game = (ox, oy, gx1, oy + int(240 * s))
    # a thumb on the picture, in the glass's left half
    x, y = w * 2 // 5, size[1] // 2
    drv.touch(x, y)
    drv.frame(DT)
    for i in range(4):
        drv.touch_drag(x + i * 9, y - i * 4)
        drv.frame(DT)
        assert _off(ws, rest, _glass(ws), (x - tp.knob, y - tp.ring - 9, x + tp.ring, y)), "the ring shows"
    assert tp.dirs & T.D_RIGHT and ws.input.held("right")
    held = _off(ws, rest, _glass(ws), game)
    assert 0 < len(held) < (game[2] - game[0]) * (game[3] - game[1]) // 20, "outlines alone"
    drv.touch_up()
    for _ in range(4):
        drv.frame(DT)
        assert not _off(ws, rest, _glass(ws), game), "nothing left on the picture"
    assert not apart(_glass(ws), rest, ws.sys_canvas.w, 2) and tp.still()


FINGER = """
log = []
turns = []
def _update(dt=None):
    log.append(touch())
    turns.append((btn("left"), btn("right"), btn("up"), btn("down")))
def _draw():
    cls(1)
    rect(20, 20, 60, 60, 8)
"""


def _make_finger(tmp_path):
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    host_app.moy_carts.create("Finger", carts, src=FINGER, type="game")


def _finger(tmp_path, size, diag, s16, hint):
    """A game that logs its touch and its directions, the stick on top."""
    _make_finger(tmp_path)
    ws, drv = _up(tmp_path, size, diag, s16, title="Finger", hint=hint)
    assert ws.run.player.cart_error is None
    return ws, drv, ws.run.player.ns


def _slide(drv, ns, path):
    """A finger along `path` and up: what the game read of it meanwhile."""
    del ns["log"][:], ns["turns"][:]
    drv.touch(*path[0])
    drv.frame(DT)
    for x, y in path[1:]:
        drv.touch_drag(x, y)
        drv.frame(DT)
    log, turns = list(ns["log"]), list(ns["turns"])
    drv.touch_up()
    for _ in range(4):
        drv.frame(DT)
    return log, turns


@pytest.mark.parametrize("hint", [None, ("buttons", "touch")])
@pytest.mark.parametrize("size, diag, s16", GLASS)
def test_a_game_that_takes_touch_keeps_its_picture_and_has_the_whole_stick(tmp_path, size, diag,
                                                                           s16, hint):
    """A press belongs to where it lands, the picture's to the game and the
    border's to the stick, to its lift, whichever way it slides."""
    ws, drv, ns = _finger(tmp_path, size, diag, s16, hint)
    tp = ws.tpad
    ox, oy, s = ws.wm.viewport()
    gw, gh = int(320 * s), int(240 * s)
    assert tp.top and tp.shows() and 2 * tp.ring >= int(T.STICK_MM * tp.per_mm()) - 1
    for y in range(oy, oy + gh, 5):
        for x in (*range(ox, ox + gw, 5), ox + gw - 1):
            assert tp._control_at(x, y) == T.G_NONE, "the picture is the game's"
    for y in range(oy, oy + gh, 5):
        assert tp._control_at(ox - 1, y) == T.G_STICK, "the border is the stick's up to the picture"
    y = size[1] // 2
    rest = _glass(ws)
    # from the picture into the border and back
    log, turns = _slide(drv, ns, [(ox + 30, y), (ox + 10, y), (ox - 20, y), (4, y), (ox + 40, y)])
    assert log[0][2] and log[0][3] and log[0][0] == int(30 / s), "the press is the game's"
    assert log[2][3] and log[-1][3] and log[-1][0] == int(40 / s), "and so is its slide back"
    assert not any(any(t) for t in turns), "no direction pressed"
    assert not apart(_glass(ws), rest, ws.sys_canvas.w, 2)
    # from the border over the picture
    path = [(ox - 6, y)] + [(ox - 6 + i * tp.ring, y) for i in range(1, 5)] + 2 * [(ox - 20, y)]
    log, turns = _slide(drv, ns, path)
    assert not any(t[2] or t[3] for t in log), "the game never sees the stick's thumb"
    assert turns[3] == (False, True, False, False) and turns[-1] == (True, False, False, False)
    assert not apart(_glass(ws), rest, ws.sys_canvas.w, 2) and tp.still(), "nothing left on the picture"


def test_the_thumb_on_the_stick_and_a_finger_on_the_picture(tmp_path):
    """Either first: the thumb over the picture walks, the finger is the game's."""
    ws, drv, ns = _finger(tmp_path, *GLASS[0], None)
    tp = ws.tpad
    ox, oy, s = ws.wm.viewport()
    gx, y = ox + int(200 * s), 300
    other = ws.input.source("finger2")
    for thumb_first in (True, False):
        del ns["log"][:], ns["turns"][:]
        cid = mi.contact_id()
        a, b = ((ox - 6, y), (gx, y)) if thumb_first else ((gx, y), (ox - 6, y))
        drv.touch(*a)
        drv.frame(DT)
        other.contacts([(*b, cid, mi.C_EDGE)])
        drv.frame(DT)
        if thumb_first:
            drv.touch_drag(ox + tp.ring, y)
        else:
            other.contacts([(ox + tp.ring, y, cid, 0)])
        for _ in range(3):
            drv.frame(DT)
        assert ws.input.held("right") and tp.bx > ox - 6, "the thumb walks over the picture"
        assert tp.holds(cid) != thumb_first, "the finger on the picture is none of the pad's"
        assert thumb_first or ns["log"][-1] == (200, 120, False, True)
        other.contacts([])
        drv.touch_up()
        for _ in range(4):
            drv.frame(DT)
        assert not ws.input.held("right") and not tp.holding()


def test_a_touch_game_has_no_stick_and_beside_is_the_band_s_size(tmp_path):
    ws, drv = _up(tmp_path, (480, 320), 3.5, False)
    tp = ws.tpad
    big = tp.ring
    assert tp._control_at(ws.wm.viewport()[0] + 40, 200) == T.G_STICK
    ws.cart["input"] = ["touch"]
    for _ in range(3):
        drv.frame(DT)
    assert not tp.top and not tp.full
    for hint in (["buttons"], None):
        ws.cart["input"] = hint
        ws.toggles.set_pad_top(False)
        for _ in range(3):
            drv.frame(DT)
        assert not tp.top and tp.fits and tp.ring < big, "beside, as large as the band holds"


def test_what_the_pad_asks_of_a_game_follows_the_game(tmp_path):
    """`asks` keeps its answer while the manifest's words are the ones it
    read: other words, or another input in use, are another answer."""
    tp = T
    ws, _drv = _up(tmp_path, *GLASS[0])
    pad = ws.tpad
    for hint, pills, want in ((["buttons"], 0, tp.ASK_BUTTONS), (["touch"], 0, tp.ASK_TOUCH),
                              (None, 0, tp.ASK_BUTTONS | tp.ASK_TOUCH),
                              (["buttons"], 5 << tp._PILL_BIT, tp.ASK_BUTTONS | 5 * tp.ASK_PILLS)):
        ws.cart["input"] = hint
        ws.cart["buttons"] = pills
        assert pad.asks() == want and pad.asks() == want
        assert pad.buttons() == bool(want & tp.ASK_BUTTONS)
        assert pad.listed() == pills >> tp._PILL_BIT
    pad.mouse = True
    assert pad.buttons()                # (touch is the input in use)
    ws.use_inputs(list(TOUCH) + [("usb", "keys")])
    ws.input_used("usb")
    pad.mouse = True
    assert not pad.buttons() and pad.listed() == 5


@pytest.mark.parametrize("place", ["console", "full", "window"])
def test_the_desk_console_s_stick_shows_wherever_the_game_is(tmp_path, place):
    """Over the picture where the game has the whole glass, and in a window
    beside it."""
    _make_finger(tmp_path)
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0, pad=True)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    ws.input_used("touch")
    ws.pointer.visible = False
    ws.toggles.set_pad_top(True)
    if place == "console":
        ws.wm.enter_console()
    else:
        ws.home.open_desk()
    drv.frame(DT)
    open_cart(ws, "Finger")
    ws.cart["input"] = ["buttons"]
    drv.frame(DT)
    if place != "console":
        win = ws.wm.windows["desktop"]
        if (win.saved is not None) != (place == "full"):
            ws.wm.toggle_max(win)
    for _ in range(70):
        drv.frame(DT)
    tp = ws.tpad
    assert tp.shows() and tp.full and tp.top == (place != "window")
    rest = _glass(ws)
    r = tp.ring
    x, y = (tp.cx, tp.cy) if place == "window" else (400, 300)
    drv.touch(x, y)
    drv.frame(DT)
    drv.touch_drag(x + r, y)
    for _ in range(3):
        drv.frame(DT)
        assert _off(ws, rest, _glass(ws), (tp.bx, tp.by - r, tp.bx + r, tp.by + r))
    drv.touch_up()
    for _ in range(4):
        drv.frame(DT)
    box = (tp.zone[0], tp.zone[1], tp.zone[0] + tp.zone[2], tp.zone[1] + tp.zone[3])
    assert not _off(ws, rest, _glass(ws), box)


def test_the_board_s_own_place_until_settings_says(tmp_path):
    ws, _drv = _up(tmp_path, (1024, 600), 7.0, True, top=None)
    assert ws.pad_top is False
    ws.toggles.pad_top_default(True)
    assert ws.pad_top is True
    ws.toggles.set_pad_top(False)
    ws.toggles.pad_top_default(True)
    assert ws.pad_top is False, "a stored word stands"


@pytest.mark.parametrize("size, diag, view", [((1024, 600), 7.0, (192, 60, 2)),
                                              ((1280, 800), 10.1, (160, 40, 3))])
def test_a_wide_glass_plays_at_a_whole_step_unless_large(tmp_path, size, diag, view):
    ws, _drv = _up(tmp_path, size, diag, True)
    for top in (True, False):
        ws.toggles.set_pad_top(top)
        for crisp in (False, True):
            ws.toggles.set_crisp_pixels(crisp, persist=False)
            assert ws.wm.viewport() == view


@pytest.mark.parametrize("size, diag", [((1024, 600), 7.0), ((1024, 600), 10.1), ((1280, 800), 10.1)])
def test_a_large_game_fills_what_the_pad_leaves(tmp_path, size, diag):
    """Settings' Game picture, Large: the largest sixteenth in the glass, the
    pad's room kept, never less than the whole step; and a finger on it lands
    on the pixel it is drawn over."""
    ws, drv = _up(tmp_path, size, diag, True)
    wm, tp = ws.wm, ws.tpad
    w, h = size
    whole = wm.viewport()[2]
    ws.toggles.set_game_picture("large")
    got = {}
    for name, on, top in (("none", False, False), ("top", True, True), ("beside", True, False)):
        ws.toggles.set_pad_top(top)
        tp.on = on
        ox, oy, s = got[name] = wm.viewport()
        assert s * 16 == int(s * 16) and s >= whole
        gw, gh = int(320 * s), int(240 * s)
        assert 0 <= ox and ox + gw <= w and 0 <= oy and oy + gh <= h
        assert s == whole or not on or ox >= tp.beside_w()
        # one sixteenth more is off the glass, or in the pad's room
        n = int(s * 16) + 1
        assert 240 * n // 16 > h or 320 * n // 16 > w - (2 * tp.beside_w() if on else 0)
        n -= 1
        for px in range(ox, ox + gw):
            assert wm.game_xy(px, oy)[0] == (px - ox) * 16 // n
        for py in range(oy, oy + gh):
            assert wm.game_xy(ox, py)[1] == (py - oy) * 16 // n
        assert wm.game_has(ox + gw - 1, oy + gh - 1) and not wm.game_has(ox - 1, oy)
        assert not wm.game_has(ox + gw, oy)
    assert got["none"][2] == min(w * 16 // 320, h * 16 // 240) / 16
    assert got["none"][2] >= got["top"][2] >= got["beside"][2] > whole
    ws.toggles.set_game_picture("sharp")
    assert wm.viewport()[2] == whole


@pytest.mark.parametrize("size, diag", [((1024, 600), 7.0), ((1280, 800), 10.1)])
@pytest.mark.parametrize("top", [True, False])
def test_the_pad_stands_whole_beside_a_large_game(tmp_path, size, diag, top):
    ws, drv = _up(tmp_path, size, diag, True, top=top)
    ws.toggles.set_game_picture("large")
    for _ in range(4):
        drv.frame(DT)
    tp = ws.tpad
    ox, _oy, s = ws.wm.viewport()
    assert s != int(s) and tp.shows() and tp.full
    edge = ox + int(320 * s)
    assert tp.lined == top, "on top B is an outline, over the game's edge by an eighth of it at most"
    for r, least in ((tp.a, edge), (tp.pause, edge), (tp.b, edge - int(320 * s) // T.LINED_PART if top else edge)):
        assert least <= r[0] and r[0] + r[2] <= size[0]
    assert (tp.cx + (tp.knob if top else tp.ring)) <= ox
    assert 2 * tp.ring >= int(T.STICK_MM * tp.per_mm()) - 1, "the stick keeps its size"
    assert tp.b[0] + tp.b[2] <= tp.a[0], "B beside A, not over it"
    assert ws.wm.play_viewport() is not None, "the kernel's front takes it"


def test_a_board_whose_scaler_takes_whole_steps_keeps_them(tmp_path):
    ws, _drv = _up(tmp_path, (480, 320), 3.5, False)
    was = ws.wm.viewport()
    ws.toggles.set_game_picture("large")
    assert ws.wm.viewport() == was


@pytest.mark.parametrize("title", ["Brick Siege", "Brick Siege Lua"])
@pytest.mark.parametrize("size, diag, s16, top", [
    ((480, 320), 3.5, False, True), ((480, 320), 3.5, False, False), ((320, 480), 3.5, False, False)])
def test_brick_siege_s_menu_takes_the_stick_and_a(tmp_path, title, size, diag, s16, top):
    """The pad alone opens the menu, moves in it and starts the game."""
    ws, drv = _up(tmp_path, size, diag, s16, title=title, top=top)
    tp = ws.tpad
    run = ws.run.player.lua

    def mode(name):
        return run.get_global(name) if hasattr(run, "get_global") else ws.ns[name]

    def tap_a():
        drv.touch(tp.a[0] + tp.a[2] // 2, tp.a[1] + tp.a[2] // 2)
        drv.frame(DT)
        drv.touch_up()
        for _ in range(3):
            drv.frame(DT)

    assert mode("mode") == "title"
    tap_a()
    assert (mode("mode"), mode("choice")) == ("pick", 0)
    x, y = tp.cx, tp.cy
    for want in (1, 0):
        drv.touch(x, y)
        drv.frame(DT)
        drv.touch_drag(x, y + tp.ring)
        drv.frame(DT)
        drv.frame(DT)
        drv.touch_up()
        for _ in range(2):
            drv.frame(DT)
        assert mode("choice") == want, "the stick down moves one line"
    tap_a()
    assert mode("mode") == "play"


# -- the seeds that take buttons and no touch, by the pad alone ------------------------------

HELD = [((480, 320), 3.5, False), ((1024, 600), 7.0, True), ((320, 480), 3.5, False),
        ((600, 1024), 7.0, True)]


class _Thumbs:
    """The pad's two thumbs, and what the game makes of them."""

    def __init__(self, ws, drv):
        self.ws, self.drv, self.tp = ws, drv, ws.tpad

    def step(self, n=1):
        for _ in range(n):
            self.drv.frame(DT)

    def a(self):
        x, y, s = self.tp.a[:3]
        self.drv.touch(x + s // 2, y + s // 2)
        self.step()
        self.drv.touch_up()
        self.step(3)

    def b(self):
        x, y, s = self.tp.b[:3]
        self.drv.touch(x + s // 2, y + s // 2)
        self.step()
        self.drv.touch_up()
        self.step(3)

    def stick(self, dx, dy, n=3, up=True):
        """A thumb where the stick rests, slid a whole travel (dx, dy)."""
        tp = self.tp
        x, y, r = tp.cx, tp.cy, tp.ring
        self.drv.touch(x, y)
        self.step()
        self.drv.touch_drag(x + dx * r, y + dy * r)
        self.step(n)
        if up:
            self.drv.touch_up()
            self.step(2)


def _by_thumbs(tmp_path, title, size, diag, s16, top):
    import json
    import os
    import shutil
    folder = "moybyte.%s.moy" % title.lower().replace(" ", "_")
    seed = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "system_carts", folder)
    with open(os.path.join(seed, "manifest.json"), encoding="utf-8") as f:
        hint = json.load(f).get("input")
    assert hint == ["buttons"]
    shutil.copytree(seed, str(tmp_path / "carts" / folder), dirs_exist_ok=True)
    ws, drv = _up(tmp_path, size, diag, s16, title=title, top=top, hint=hint)
    assert ws.run.player.cart_error is None and ws.tpad.shows() and ws.tpad.full
    assert ws.tpad.top == (top and size[0] > size[1])
    return ws, _Thumbs(ws, drv)


@pytest.mark.parametrize("top", [True, False])
@pytest.mark.parametrize("size, diag, s16", HELD)
def test_harpoon_pop_by_the_pad_alone(tmp_path, monkeypatch, size, diag, s16, top):
    """Its title, its menu and its lobby's line, play and game over."""
    ws, thumb = _by_thumbs(tmp_path, "Harpoon Pop", size, diag, s16, top)
    ns, page = ws.ns, ws.run.player.game_ui
    lobbies = []
    monkeypatch.setattr(ns["moybyte"], "lobby", lambda *a: lobbies.append(1))
    st = ns["stage"]
    assert st.mode == "title"
    thumb.a()
    assert page.pausing()
    thumb.b()
    assert not page.pausing() and st.mode == "title", "B goes back"
    thumb.a()
    thumb.stick(0, 1)
    thumb.a()
    assert lobbies == [1] and page.pausing(), "the stick down, then A, is MULTIPLAYER"
    thumb.stick(0, -1)
    thumb.a()
    assert not page.pausing() and st.mode == "play"
    hunter = st.hunters[0]
    for way in (1, -1):
        x = hunter.x
        thumb.stick(way, 0, n=6)
        assert (hunter.x - x) * way > 0
    x = hunter.x
    bx, by, d = thumb.tp.b[:3]
    thumb.drv.touch(bx + d // 2, by + d // 2)
    thumb.step(6)
    assert ws.input.held("b") and hunter.x == x and hunter.harpoon is None, "B does nothing"
    assert st.mode == "play" and not page.pausing()
    thumb.drv.touch_up()
    thumb.step(2)
    thumb.a()
    assert hunter.harpoon is not None, "A shoots"
    hunter.lives = 1
    ns["hurt"](hunter)
    thumb.step(2)
    assert st.mode == "over"
    thumb.a()
    assert st.mode == "title"


@pytest.mark.parametrize("top", [True, False])
@pytest.mark.parametrize("size, diag, s16", HELD)
def test_bullet_storm_by_the_pad_alone(tmp_path, size, diag, s16, top):
    """It starts, flies all eight ways, ends and starts again."""
    ws, thumb = _by_thumbs(tmp_path, "Bullet Storm", size, diag, s16, top)
    run = ws.run.player.lua

    def lua(expr):
        assert run.exec("probe = " + expr) is None
        return run.get_global("probe")

    run.exec("fire = function() end")
    for dx, dy in ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)):
        run.exec("ship.x, ship.y = 160, 130")
        thumb.stick(dx, dy)
        x, y = lua("ship.x") - 160, lua("ship.y") - 130
        assert [(v > 0) - (v < 0) for v in (x, y)] == [dx, dy]
    thumb.a()
    assert lua("over and 1 or 0") == 0
    run.exec("ship.lives, points = 1, 50; hit_ship()")
    assert lua("over and 1 or 0") == 1
    thumb.step(3)
    thumb.stick(0, 1)
    assert lua("over and 1 or 0") == 1
    thumb.a()
    assert lua("over and 1 or 0") == 0 and lua("ship.lives") == 3


def test_a_page_of_the_game_s_own_takes_a_tap(tmp_path):
    """Its rows are the finger's while it stands, on the left half too, and
    the thumb that held the stick as it opened holds it still."""
    ws, thumb = _by_thumbs(tmp_path, "Harpoon Pop", *HELD[1], True)
    tp, page, st = ws.tpad, ws.run.player.game_ui, ws.ns["stage"]
    ox, oy, s = ws.wm.viewport()
    row = ox + int(80 * s), oy + int(137 * s)       # SINGLE PLAYER's left end
    assert tp._control_at(*row) == T.G_STICK
    thumb.stick(1, 0, up=False)
    cid = mi.contact_id()
    x, y, d = tp.a[:3]
    other = ws.input.source("finger2")
    other.contacts([(x + d // 2, y + d // 2, cid, mi.C_EDGE)])
    thumb.step(2)
    other.contacts([])
    thumb.step(3)
    assert page.pausing() and tp.grab == T.G_STICK and ws.input.held("right")
    thumb.drv.touch_up()
    thumb.step(3)
    assert tp._control_at(*row) == T.G_NONE
    thumb.drv.touch(*row)
    thumb.step()
    thumb.drv.touch_up()
    thumb.step(4)
    assert st.mode == "play" and tp._control_at(*row) == T.G_STICK


# -- a game that fills the glass (the CoreS3's) ------------------------------------------

def _whole(tmp_path, title="Brick Siege", hint=("buttons",), top=True):
    """320x240, a CoreS3's glass: the game draws on the canvas the panel is sent."""
    ws, drv = _up(tmp_path, None, 2.0, False, title=title, top=top, hint=hint)
    assert ws.sys_canvas.w == 320 and ws.sys_canvas.h == 240
    return ws, drv


def _flushed(ws):
    """The glass as the flush sends it (moy_fold_over over each band), and as
    the canvas holds it."""
    held = bytearray(_glass(ws))
    mi.tpad_over(held, ws.sys_canvas._stride)
    return bytes(held)


def _marked(ws, r):
    """Whether the flush draws in square `r` what the canvas does not hold."""
    return bool(_off(ws, _glass(ws), _flushed(ws), (r[0], r[1], min(320, r[0] + r[2]), r[1] + r[3])))


def test_a_game_that_fills_the_glass_has_the_whole_pad_as_outlines(tmp_path):
    ws, drv = _whole(tmp_path)
    tp = ws.tpad
    ws.input_used("ble")                # a key: the pad goes
    drv.frame(DT)
    drv.frame(DT)
    assert not tp.shows() and not apart(_glass(ws), _flushed(ws), ws.sys_canvas.w, 2)
    ws.input_used("touch")
    drv.frame(DT)
    drv.frame(DT)
    assert tp.shows() and tp.whole and tp.top
    mm = tp.per_mm()
    for r in (tp.a, tp.b, tp.pause):
        assert 0 <= r[0] and r[0] + r[2] <= 320 and 0 <= r[1] and r[1] + r[3] <= 240, r
        assert _marked(ws, r), r
    assert 15 <= (tp.a[1] + tp.a[3] - tp.b[1]) / mm <= 16, "A and B, a thumb's reach together"
    assert tp.pause[1] >= 2.5 * mm and tp.pause[1] + tp.pause[3] <= tp.b[1]
    assert not tp.owed(), "the console paints nothing of it"
    # the ring shows a while where it rests, then goes by itself
    rest = [0, 240 - 96, 96, 96]
    assert tp.cx + tp.ring <= 96 and tp.cy - tp.ring >= 240 - 97, "clear of a title card's lines"
    assert _marked(ws, rest) and not tp.still()
    tp._hint -= T.HINT_MS + 1
    drv.frame(DT)
    assert not _marked(ws, rest) and _marked(ws, tp.a)
    drv.frame(DT)
    assert tp.still(), "the kernel's front may have the frame"
    # a thumb anywhere in the left half, the other on A
    drv.touch(70, 60)
    drv.frame(DT)
    drv.touch_drag(110, 60)
    ws.input.source("finger2").contacts([(300, 210, mi.contact_id(), mi.C_EDGE)])
    drv.frame(DT)
    drv.frame(DT)
    assert ws.input.held("right") and ws.input.held("a")
    assert _marked(ws, [tp.bx - tp.ring, tp.by - tp.ring, 2 * tp.ring, 2 * tp.ring])
    drv.touch_up()
    ws.input.source("finger2").contacts([])
    for _ in range(3):
        drv.frame(DT)
    assert not ws.input.held("a") and not _marked(ws, [10, 20, 140, 100])
    # pause
    drv.touch(tp.pause[0] + 30, tp.pause[1] + 30)
    drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    drv.frame(DT)
    assert ws.pause.open and not apart(_glass(ws), _flushed(ws), ws.sys_canvas.w, 2), "nothing over the card"


def _says(ws, field):
    """The game's manifest names `moybyte.pause` `field`, read at its next place."""
    p = ws.cart["path"] + "/manifest.json"
    man = json.loads(open(p, encoding="utf-8").read())
    man.setdefault("moybyte", {})["pause"] = field
    with open(p, "w", encoding="utf-8") as f:
        json.dump(man, f)
    ws.tpad._corner_of = None
    ws.tpad.release()


@pytest.mark.parametrize("hint", [("buttons", "touch"), ("touch",), None])
@pytest.mark.parametrize("top", [False, True])
def test_what_a_finger_plays_has_pause_alone_over_it(tmp_path, hint, top):
    """A glass a game fills leaves no border: a game that takes touch, or
    says nothing, keeps the picture's touches but for a press begun and
    lifted on pause."""
    ws, drv = _whole(tmp_path, hint=hint, top=top)
    tp = ws.tpad
    assert tp.shows() and tp.whole and not tp.full and tp.still()
    x, y, d = tp.pause[:3]
    on, off = (x + d // 2, y + d // 2), (x - d, y + 2 * d)
    assert _marked(ws, tp.pause)
    assert not _off(ws, _glass(ws), _flushed(ws), (0, 0, x, 240)), "no stick, no ring"
    assert not _off(ws, _glass(ws), _flushed(ws), (0, y + d, 320, 240)), "no A or B"
    # a drag that crosses it is the game's
    drv.touch(*off)
    drv.frame(DT)
    drv.touch_drag(*on)
    drv.frame(DT)
    assert tp.grab == T.G_NONE and ws.input.game_pointer[3]
    drv.touch_up()
    drv.frame(DT)
    assert not ws.pause.open
    # one that leaves it is the game's from there
    drv.touch(*on)
    drv.frame(DT)
    assert tp.grab == T.G_PAUSE and not ws.input.game_pointer[3]
    drv.touch_drag(*off)
    drv.frame(DT)
    assert tp.grab == T.G_NONE and ws.input.game_pointer[3]
    drv.touch_drag(*on)
    drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    assert not ws.pause.open
    drv.touch(*on)
    drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    drv.frame(DT)
    assert ws.pause.open and not apart(_glass(ws), _flushed(ws), ws.sys_canvas.w, 2), "nothing over the card"
    ws.pause.close()
    ws.input_used("ble")
    for _ in range(2):
        drv.frame(DT)
    assert not tp.shows() and not apart(_glass(ws), _flushed(ws), ws.sys_canvas.w, 2), "a key puts it away"


def test_a_game_asked_for_no_pad_on_top_has_none(tmp_path):
    ws, _drv = _whole(tmp_path, top=False)
    assert not ws.tpad.shows() and not apart(_glass(ws), _flushed(ws), ws.sys_canvas.w, 2)


def test_the_front_takes_pause_alone(tmp_path):
    """The kernel's front plays such a game: it draws pause and gives the
    console the frame for a press on it alone."""
    ws, _drv = _whole(tmp_path, hint=("touch",))
    tp = ws.tpad
    assert tp.arm_front() is True
    assert _marked(ws, tp.pause)
    tp.arm_front(False)
    assert not tp.holding()


@pytest.mark.parametrize("field, left, low", [
    ("top_right", False, False), ("top_left", True, False), ("bottom_left", True, True),
    ("bottom_right", False, True), ("middle", False, False)])
def test_a_game_says_which_corner_pause_lies_in(tmp_path, field, left, low):
    """Where A, B and the stick lie over the game the bottom is theirs."""
    ws, drv = _whole(tmp_path, hint=("touch",))
    tp = ws.tpad
    _says(ws, field)
    for hint in (["touch"], ["buttons"]):
        ws.cart["input"] = hint
        for _ in range(3):
            drv.frame(DT)
        whole = hint == ["buttons"]
        lo = low and not whole
        lf = left and not (low and whole)
        x, y, d = tp.pause[:3]
        assert (x == 0, x + d == 320) == (lf, not lf), (field, hint)
        named = field != "middle" and not (low and whole)
        assert (0 <= y <= 240 - d, y < 0, y + d > 240) == (not named, named and not lo, lo)
        assert _marked(ws, [x, max(0, y), d, min(240, y + d) - max(0, y)]) and tp.full is whole
        marks = _off(ws, _glass(ws), _flushed(ws),
                     (x, 0 if y < 60 else 180, x + d, 60 if y < 60 else 240))
        sign = [q for q in marks if (q[0] < d // 2 if lf else q[0] >= 320 - d // 2)]
        assert sign, "at the glass's side"
        if named:
            row = min(q[1] for q in sign) if not lo else 239 - max(q[1] for q in sign)
            assert row in (T.CORNER, T.CORNER + 1), "...and against its top or foot"  # (its line is dark)
        assert T.tpad_at(x + d // 2, min(239, max(0, y + d // 2))) == T.G_PAUSE


def test_letter_blitz_has_no_tank_under_its_pause(tmp_path):
    """Its corner's press ends above the maze, and its sign above FIND's box."""
    ws, _drv = _whole(tmp_path, title="Letter Blitz", hint=("keyboard", "touch"))
    ns = ws.ns
    assert ws.tpad.shows() and ws.tpad.pause[1] < 0
    assert not [(x, y) for y in range(ns["TOP"], 240) for x in range(320)
                if T.tpad_at(x, y) == T.G_PAUSE]
    assert not _off(ws, _glass(ws), _flushed(ws), (0, ns["HUD_Y"], 320, 240))


def test_a_game_with_its_own_way_out_has_no_pause_over_it(tmp_path):
    ws, drv = _whole(tmp_path, hint=("touch",))
    tp = ws.tpad
    _says(ws, "own")
    for _ in range(3):
        drv.frame(DT)
    assert not tp.shows() and not apart(_glass(ws), _flushed(ws), ws.sys_canvas.w, 2)
    ws.cart["input"] = ["buttons"]
    for _ in range(3):
        drv.frame(DT)
    tp._hint = None
    drv.frame(DT)
    assert tp.shows() and tp.full and _marked(ws, tp.a) and not _marked(ws, (270, 0, 50, 60))
    assert T.tpad_at(300, 30) == T.G_NONE


def test_a_page_of_the_game_s_has_pause_alone_and_the_ring_shows_after_it(tmp_path):
    ws, drv = _whole(tmp_path, title="Harpoon Pop")
    tp = ws.tpad
    tp._hint = None
    drv.press("a")
    ws.input_used("touch")
    for _ in range(3):
        drv.frame(DT)
    assert ws.run.player.game_ui.holds() and tp.shows() and not tp.full and tp.pause[2]
    drv.press("a")
    for _ in range(3):
        drv.frame(DT)
    ws.input_used("touch")
    for _ in range(3):
        drv.frame(DT)
    assert not ws.run.player.game_ui.holds() and tp.shows() and tp._hint is not None


def test_a_game_made_in_junior_keeps_its_size_under_the_pad(tmp_path):
    """It gives half away only for a pad that needs the room."""
    ws, drv = _whole(tmp_path, title="Moy's Jump")
    assert ws.tpad.whole and not ws.wm.halved
    ws.toggles.set_pad_top(False)
    drv.frame(DT)
    drv.frame(DT)
    assert ws.wm.halved and not ws.tpad.whole and ws.tpad.shows()


@pytest.mark.parametrize("title", ["Moy's Jump", "Brick Siege", "Star Catcher"])
@pytest.mark.parametrize("hint", [None, ("touch",), ("buttons", "touch")])
def test_a_game_that_takes_touch_plays_there_as_it_does_without_the_pad_on_top(tmp_path, title,
                                                                              hint):
    """What a full glass showed before the pad went on top: one Junior opens
    at half its size with the pad beside it, any other by its own fingers, pause alone over it."""
    got = []
    for top in (False, True):
        ws, drv = _whole(tmp_path / str(top), title=title, hint=hint, top=top)
        tp = ws.tpad
        x, y = 60, 100                      # in the left half, on the picture
        drv.touch(x, y)
        drv.frame(DT)
        drv.touch_drag(x + 20, y)
        drv.frame(DT)
        held = [n for n in ("left", "right", "up", "down", "a", "b") if ws.input.held(n)]
        ours = tp.grab
        drv.touch_up()
        drv.frame(DT)
        got.append((ws.wm.viewport(), ws.wm.halved, tp.shows(), tp.full, held, ours,
                    [list(r) for r in (tp.a, tp.b, tp.pause)] if tp.shows() else None,
                    not [q for q in _off(ws, _glass(ws), _flushed(ws), (0, 0, 320, 240))
                         if not (tp.whole and q[0] >= tp.pause[0] and q[1] < 60)]))
    assert got[0] == got[1] and got[1][-1]
    if title == "Moy's Jump" and hint is None:
        assert got[1][1] and got[1][2], "a child's own game keeps its controls"


def test_settings_offers_off_where_nothing_stands_beside_a_game(tmp_path):
    from runtime import settings_rows as R
    for i, (size, diag, fills) in enumerate(((None, 2.0, True), ((480, 320), 3.5, False))):
        ws, drv = _up(tmp_path / str(i), size, diag, False)
        ws.spine.exit_to_caller()
        ws.open_settings()
        drv.frame(DT)
        assert R.s.has_pad_top and R.s.pad_fills is fills
        assert (R.s.pad_over, R.s.pad_side) == ("top", "top")
        ws.toggles.set_pad_top(False)
        drv.frame(DT)
        assert (R.s.pad_over, R.s.pad_side) == ("off", "beside")
