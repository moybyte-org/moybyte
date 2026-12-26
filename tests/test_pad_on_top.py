"""The touch pad's stick on top of a game (runtime/shell/touch_pad.py, ON TOP;
Settings' Touch controls): the largest game with a band beside it, the knob
alone in the band at rest, the ring over the picture under a thumb and gone
after it, and who gets it."""

import pytest

from runtime import host_app
from runtime import touch_pad as T
from ws_helpers import make_drv, open_cart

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
    assert s == {(1024, 600): 2.5, (1280, 800): 3.3125}.get(size, 1)
    assert ox >= T.BAND_MM * tp.per_mm() * (1 if s16 else .8)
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
    assert not tp.still(), "the console draws a held stick"
    held = _off(ws, rest, _glass(ws), game)
    assert 0 < len(held) < (game[2] - game[0]) * (game[3] - game[1]) // 20, "outlines alone"
    drv.touch_up()
    for _ in range(4):
        drv.frame(DT)
        assert not _off(ws, rest, _glass(ws), game), "nothing left on the picture"
    assert _glass(ws) == rest and tp.still()


def test_a_game_that_takes_touch_or_says_nothing_keeps_its_picture(tmp_path):
    ws, drv = _up(tmp_path, (480, 320), 3.5, False)
    tp = ws.tpad
    big = tp.ring
    for hint in (None, ["buttons", "touch"], ["touch"]):
        ws.cart["input"] = hint
        for _ in range(3):
            drv.frame(DT)
        assert not tp.top, hint
        ox = ws.wm.viewport()[0]
        assert tp._control_at(ox + 40, 200) == T.G_NONE, "a press on the picture is the game's"
    ws.cart["input"] = ["buttons"]
    ws.toggles.set_pad_top(False)
    for _ in range(3):
        drv.frame(DT)
    assert not tp.top and tp.fits and tp.ring < big, "beside, as large as the band holds"


def test_the_board_s_own_place_until_settings_says(tmp_path):
    ws, _drv = _up(tmp_path, (1024, 600), 7.0, True, top=None)
    assert ws.pad_top is False
    ws.toggles.pad_top_default(True)
    assert ws.pad_top is True
    ws.toggles.set_pad_top(False)
    ws.toggles.pad_top_default(True)
    assert ws.pad_top is False, "a stored word stands"


def test_crisp_pixels_keeps_the_whole_scale(tmp_path):
    ws, _drv = _up(tmp_path, (1280, 800), 10.1, True)
    ws.toggles.set_crisp_pixels(True, persist=False)
    assert ws.wm.viewport() == (160, 40, 3)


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
