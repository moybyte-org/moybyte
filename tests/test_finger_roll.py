"""A fingertip rolls a millimetre or two as it presses (moy_ui.h's moy_ui_slop): the press is a
tap all the same, on a page that slides, and with nothing under it to scroll however far it goes
inside what it pressed. A mouse's stays the 4 pixels it was."""

import pytest

from test_page_slide import LUA, _count_at, _n, _page, _rooms


@pytest.fixture
def app(tmp_path):
    yield from _rooms(tmp_path, "lua", LUA)


def _roll(ws, drv, dx, dy, frames):
    """How often a press that travels so far counts."""
    import ui_draw
    ui_draw.input_kind("touch")
    x, y = _count_at(ws, drv)           # (found by tapping, from its foot up)
    y -= 12
    n = _n(ws)
    drv.touch(x, y)
    drv.frame(1 / 30)
    for i in range(1, frames + 1):
        drv.touch_drag(x + dx * i // frames, y + dy * i // frames)
        drv.frame(1 / 30)
    drv.touch_up()
    for _ in range(60):
        drv.frame(1 / 30)
    ws.pointer.touched = False
    return _n(ws) - n


@pytest.mark.parametrize("frames", [1, 3, 20])
@pytest.mark.parametrize("dx,dy", [(3, 2), (6, -4), (9, 5), (-12, 8), (0, 12), (0, -9)])
def test_a_finger_that_rolls_taps(app, dx, dy, frames):
    ws, drv = app
    assert _roll(ws, drv, dx, dy, frames) == 1 and _page(ws) == "Home"


def test_past_the_roll_a_finger_takes_the_page_along(app):
    ws, drv = app
    assert _roll(ws, drv, -40, 0, 4) == 0


LIST = LUA.replace('ui.link("over") ui.link("count")', 'ui.link("count") ui.slider("lv", { label = "Level", lo = 0, hi = 1000 }) '
                   'for i = 1, 40 do ui.label("Row " .. i) end ui.link("over")').replace("n = 0,", "n = 0, lv = 0,")


def test_the_roll_a_drag_begins_with_is_made_up_for(tmp_path):
    """A list that scrolls comes to stand under the finger, and a slider's knob goes with the first pixels."""
    from test_app_field_typing import _value
    for ws, drv in _rooms(tmp_path, "lua", LIST):
        x, y, w, h = ws.wm.page_rect()
        lit = _glass_rows(drv, x + w // 2)
        drv.touch(x + w // 2, y + h - 60)
        drv.frame(1 / 30)
        for dy in (5, 10, 20, 30):
            drv.touch_drag(x + w // 2, y + h - 60 - dy)
            drv.frame(1 / 30)
        now = _glass_rows(drv, x + w // 2)
        a, b = y + h // 2, y + h - 100
        assert now[a - 30:b - 30] == lit[a:b]


def _glass_rows(drv, x):
    """Column `x` and the 60 beside it, a row each."""
    px, w = drv.rgb888(), drv.ws.glass_canvas.w
    return [bytes(px[3 * (r * w + x - 200):3 * (r * w + x - 140)]) for r in range(len(px) // (3 * w))]


@pytest.mark.parametrize("frames", [1, 6])
def test_a_tap_looks_pressed_until_what_it_did_shows(app, frames):
    """The frame that acts on a tap still draws it pressed: what a tile opens may take half a second, in
    which the glass stands. The frame after it lets go."""
    import ui_draw
    from test_page_slide import _glass
    ws, drv = app
    ui_draw.input_kind("touch")
    x, y = _count_at(ws, drv)
    for _ in range(60):
        drv.frame(1 / 30)
    drv.touch(x, y - 12)
    for _ in range(frames):
        drv.frame(1 / 30)
    pressed = _bit(drv, x, y)
    drv.touch_up()
    n = _n(ws)
    drv.frame(1 / 30)
    assert _n(ws) == n + 1 and _bit(drv, x, y) == pressed
    for _ in range(3):
        drv.frame(1 / 30)
    assert _bit(drv, x, y) != pressed


def _bit(drv, x, y):
    w = drv.ws.glass_canvas.w
    at = 3 * ((y - 12) * w + x + 200)
    return bytes(drv.rgb888()[at:at + 30])


def test_the_roll_is_a_length_on_the_glass_and_touch_s_alone():
    import chrome
    import ui_draw
    was, kind = ui_draw.finger_slop(1), ui_draw.input_kind()
    try:
        ui_draw.input_kind("touch")
        for w, h, inch in ((800, 1280, 10.1), (320, 480, 3.5), (320, 240, 2.8)):
            px = ui_draw.finger_slop(1, chrome.finger_px(w, h, inch, chrome.SLOP_MM))
            assert 1.9 < px * inch * 25.4 / (w * w + h * h) ** 0.5 < 2.4
        assert ui_draw.finger_slop(4) == 16
        ui_draw.input_kind("keys")
        assert ui_draw.finger_slop(1) == 4
    finally:
        ui_draw.input_kind("touch")
        ui_draw.finger_slop(1, was)
        ui_draw.input_kind(kind)


def test_a_pressed_key_is_told_across_a_room(app):
    """A plain key under a finger is a sixth darker, not a shade."""
    import ui_draw
    ws, drv = app
    ui_draw.input_kind("touch")
    x, y = _count_at(ws, drv)
    for _ in range(60):
        drv.frame(1 / 30)
    rest = _bit(drv, x, y)
    drv.touch(x, y - 12)
    for _ in range(4):
        drv.frame(1 / 30)
    pressed = _bit(drv, x, y)
    drv.touch_up()
    assert abs(sum(rest[:3]) - sum(pressed[:3])) > 60, (rest[:3], pressed[:3])


@pytest.mark.parametrize("theme,least", [("moy:light", 90), ("moy:dark", 90), ("window:light", 90)])
def test_a_pressed_key_is_no_key_at_rest(tmp_path, theme, least):
    """Moy Home's Paint under a finger is a sixth darker, and not the ground another key rests on."""
    import time
    from test_moyhome_pages import Hand
    a = Hand(tmp_path, size="800x1280", theme=theme, font_scale=1, desk=True)
    a.ws.wm.full_key()
    end = time.monotonic() + 6
    while time.monotonic() < end:
        a.frames()
        time.sleep(.01)

    def at(x, y=1150):
        i = 3 * (y * 800 + x)
        return tuple(a.drv.rgb888()[i:i + 3])
    ask, rest = at(80), at(600)
    a.drv.touch(659, 1186)
    a.frames(3)
    held = at(600)
    a.drv.touch_up()
    assert sum(abs(p - q) for p, q in zip(rest, held)) >= least, (rest, held)
    assert sum(abs(p - q) for p, q in zip(ask, held)) >= 60, (ask, held)


def test_a_finger_that_leaves_what_it_pressed_lets_go_of_it(app):
    """Past the roll outside the key, on a page with nothing to scroll: the way back taps nothing."""
    ws, drv = app
    import ui_draw
    ui_draw.input_kind("touch")
    x, y = _count_at(ws, drv)
    n, far = _n(ws), 200
    drv.touch(x, y)
    drv.frame(1 / 30)
    for dy in (far // 2, far, far // 2, 0):
        drv.touch_drag(x, y + dy)
        drv.frame(1 / 30)
    drv.touch_up()
    for _ in range(3):
        drv.frame(1 / 30)
    assert _n(ws) == n


# -- a press that went past the slop: a thumb's roll or a drag, told as it lifts -------------

MM = (1024 ** 2 + 600 ** 2) ** 0.5 / (7.0 * 25.4)       # its pixels


def _gesture(ws, drv, x, y, path):
    """A touch at (x, y) that stands `path`'s millimetres (dx, dy) from it, a frame of 1/60 s each."""
    import ui_draw
    ui_draw.input_kind("touch")
    drv.touch(x, y)
    drv.frame(1 / 60)
    for dx, dy in path:
        drv.touch_drag(int(x + dx * MM), int(y + dy * MM))
        drv.frame(1 / 60)
    drv.touch_up()
    for _ in range(70):
        drv.frame(1 / 60)
    ws.pointer.touched = False


def _hand(kind, rnd):
    """(the way, mm; the angle) of a hand's tap, flick, slide or slow drag. A tap rolls and stands as it
    lifts; a flick and a slide lift under way."""
    import math
    turn = rnd.choice((0, math.pi)) + rnd.uniform(-.4, .4)
    if kind == "tap":
        n, far = rnd.randint(4, 27), rnd.uniform(0, 4.6)
        way = [far * (1 - (1 - (i + 1) / n) ** 3) for i in range(n)]
    elif kind == "flick":
        n, far = rnd.randint(3, 9), rnd.uniform(9, 30)
        way = [far * ((i + 1) / n) ** 1.5 for i in range(n)]
    elif kind == "short flick":
        n, far = rnd.randint(2, 3), rnd.uniform(6, 9)
        way = [far * (i + 1) / n for i in range(n)]
    elif kind == "slide":
        n, far = rnd.randint(12, 30), rnd.uniform(20, 60)
        way = [far * (i + 1) / n for i in range(n)]
    else:
        n, far = rnd.randint(20, 60), rnd.uniform(6, 20)
        way = [far * (i + 1) / n for i in range(n)]
    return way, turn


KINDS = ("tap", "flick", "short flick", "slide", "slow drag")


@pytest.fixture
def slop():
    import chrome
    import ui_draw
    was = ui_draw.finger_slop(1)
    ui_draw.finger_slop(1, chrome.finger_px(1024, 600, 7.0, chrome.SLOP_MM))
    yield
    ui_draw.finger_slop(1, was)


@pytest.mark.parametrize("kind", KINDS)
def test_a_hand_s_tap_opens_and_no_drag_does(app, slop, kind):
    """On a page with others beside it: a tap that rolled leaves it where it stood."""
    import math
    import random
    ws, drv = app
    rnd = random.Random(kind)
    x, y = _count_at(ws, drv)
    for i in range(12):
        way, turn = _hand(kind, rnd)
        n = _n(ws)
        _gesture(ws, drv, x, y - 12, [(d * math.cos(turn), d * math.sin(turn)) for d in way])
        assert _n(ws) - n == (kind == "tap"), (i, way, turn)
        if kind == "tap":
            assert _page(ws) == "Home", (i, way, turn)
        elif _page(ws) != "Home":
            break                           # (it turned the page, as it should)


@pytest.mark.parametrize("kind", KINDS)
def test_on_a_list_that_scrolls_a_hand_s_tap_opens_and_no_drag_does(tmp_path, slop, kind):
    import math
    import random
    rnd = random.Random(kind)
    for ws, drv in _rooms(tmp_path, "lua", LIST):
        x, y = _count_at(ws, drv)
        _gesture(ws, drv, x, y - 12, [(0, 0)] * 4)     # (the keys' hints go with the first touch)
        px, py, pw, ph = ws.wm.page_rect()
        rest = _glass_rows(drv, px + pw // 2)[y + 60:py + ph - 10]
        for i in range(6):
            way, turn = _hand(kind, rnd)
            n = _n(ws)
            turn = -math.pi / 2 + (turn % math.pi if turn % math.pi < 1 else turn % math.pi - math.pi)   # upward
            _gesture(ws, drv, x, y - 12, [(d * math.cos(turn), d * math.sin(turn)) for d in way])
            assert _n(ws) - n == (kind == "tap"), (i, way, turn)
            stands = _glass_rows(drv, px + pw // 2)[y + 60:py + ph - 10] == rest
            assert stands or kind != "tap", (i, way)
            if kind != "tap":
                assert not stands, "it scrolled"
                break


@pytest.mark.parametrize("frames,opens", [(27, 1), (36, 0)])
def test_a_heavy_press_that_rolls_opens_until_a_held_one_begins(app, slop, frames, opens):
    ws, drv = app
    x, y = _count_at(ws, drv)
    n = _n(ws)
    _gesture(ws, drv, x, y - 12, [(-3.9 * (i + 1) / frames, 1) for i in range(frames)])
    assert _n(ws) - n == opens and _page(ws) == "Home"


def test_the_shell_s_lists_tell_them_apart_too(slop):
    """ui_scroll.DragTap, which the launcher and the system's lists ride."""
    import random
    import ui_draw
    from ui_scroll import DragTap, ScrollRegion
    was = ui_draw.input_kind()
    try:
        for touch in (True, False):
            ui_draw.input_kind("touch" if touch else "keys")
            for kind in KINDS:
                rnd = random.Random(kind)
                for i in range(40):
                    r = ScrollRegion()
                    r.set((0, 0, 300, 400), 4000)
                    r.offset = 700
                    t = DragTap(r)
                    way, _turn = _hand(kind, rnd)
                    t.frame(100, 300, True, True, dt_ms=16.7)
                    for d in way:
                        assert t.frame(100, int(300 - d * MM), False, True, dt_ms=16.7) is None
                    got = t.frame(100, int(300 - way[-1] * MM), False, False, dt_ms=16.7)
                    if kind != "tap":
                        assert got is None, (kind, i, way)
                    elif touch:
                        assert got == (100, 300) and r.offset == 700 and not r.animating, (i, way)
    finally:
        ui_draw.input_kind(was)
