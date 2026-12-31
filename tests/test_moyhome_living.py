"""Moy Home's picture that lives (tests/fixtures/apps/moyhome.moy/scene.lua, main.lua's `drift`):
what drifts goes on by itself and a step moves one thing more, each drawn in its place alone; it
stands under a finger, on every other page, where it is switched off and where the screen is dimmed;
and it leaves a page's kept picture."""

import time

import pytest

from pictures import apart
from test_app_page_rest import _is_whole
from test_moyhome_pages import Hand
from test_picture_spot import _owes, _spot


@pytest.fixture
def home(tmp_path):
    a = Hand(tmp_path, size="800x1280", theme="window:light", font_scale=1, desk=True)
    a.ws.wm.full_key()
    a.ws.pointer.visible = False
    a.lua("NOON = moybyte.clock(1) // 86400 * 86400 + 43200; NOW = NOON; "
          "local c = moybyte.clock; moybyte.clock = function(z) if z then return NOW end return c() end; "
          "LIT = true; moybyte.lit = function() return LIT end")
    a.frames(10)
    # the rooms have come: a page compared with a whole repaint changes for nothing else
    assert until(a, lambda: a.value("setup_now()").startswith("ok, ; no request")), a.value("setup_now()")
    comes(a)
    a.lua("LIT = true")
    yield a
    a.ws.spine.exit()
    a.home.close()


def comes(a):
    """The scene stopped, and frames until the picture has stood for three seconds: a card's
    values and the cover come later, and the badge its opening found goes."""
    a.lua("LIT = false")
    was, shown = None, bytes(a.drv.rgb888())
    while was != shown or a.ws.wm.cache_sig & 32:
        t = time.time()
        while time.time() - t < 3:
            a.frames()
            time.sleep(0.01)
        was, shown = shown, bytes(a.drv.rgb888())


def drawn(home):
    """The scene stopped, and the frames the page still owes: a cloud that moved on as a slow
    frame ended (uitree_engine.lua's `live`) and a step under decode show in the next."""
    home.lua("LIT = false")
    t = time.time()
    while _owes(home.ws):
        assert time.time() - t < 10, "the page owes a frame without end"
        home.frames()
        time.sleep(0.004)


def steps(home):
    """The frames so far: a page at rest draws for its picture alone."""
    return home.ws.frame_state.frames_drawn


def until(home, true, most=6.0):
    t = time.time()
    while time.time() - t < most and not true():
        home.frames()
        time.sleep(0.005)
    return true()


def stands(home, secs=2.0):
    """Whether nothing of the picture moves for `secs`, what was under way done."""
    home.frames(12)
    moved, t = 0, time.time()
    while time.time() - t < secs:
        n = steps(home)
        home.frames()
        moved += steps(home) > n and _spot(home.ws) is not None
        time.sleep(0.01)
    return moved == 0


def test_a_step_draws_a_small_place_and_the_glass_holds_the_page(home):
    assert until(home, lambda: steps(home) >= 2)
    spots, t = [], time.time()
    cv = home.ws.run.canvas
    while len(spots) < 8 and time.time() - t < 60:
        home.frames()
        time.sleep(0.004)
        got = _spot(home.ws)
        if got:
            drawn(home)
            if got[2] - got[0] < cv.w:      # (else the scene of the weather that came)
                spots.append(got)
            _is_whole(home.ws, home.drv)
            home.lua("LIT = true")
    assert len(spots) == 8
    for x0, y0, x1, y1 in spots:
        assert (x1 - x0) * (y1 - y0) < cv.w * cv.h // 18, spots


@pytest.mark.parametrize("bufs", (1, 2, 3))
def test_a_step_is_one_frame_whichever_buffer_is_shown(home, bufs):
    """Buffers presented in turn, as a board's: each step is one frame of its window, and a buffer
    that was away for the steps between shows them all, with nothing else of the glass touched."""
    ws, root = home.ws, home.ws.sys_canvas
    root.RETAINED_FRAMES = bufs
    ws.mark_dirty()
    held, spots, top, t = [bytes(root._buf)] * bufs, 0, root.h - ws.run.canvas.h, time.time()
    calm, more = 0, []
    while spots < 9 and time.time() - t < 15:
        k = ws.frame_state.frames_drawn
        home.frames()
        time.sleep(0.004)
        if ws.frame_state.frames_drawn == k:
            calm += 1
            continue
        shot, was, got = bytes(root._buf), held[-1], _spot(ws)
        if got and got[2] - got[0] < ws.run.canvas.w and calm > 3:
            x0, y0, x1, y1 = got
            for y in range(root.h):
                a, b = y * root.w * 2, (y + 1) * root.w * 2
                if y0 + top <= y < y1 + top:
                    assert shot[a:a + x0 * 2] == was[a:a + x0 * 2] and shot[a + x1 * 2:b] == was[a + x1 * 2:b], y
                else:
                    assert shot[a:b] == was[a:b], y
            assert shot != was
            spots += 1
        elif spots:
            more.append((spots, tuple(ws.run.player.face.change)))
        held = (held + [shot])[-bufs:]
        if bufs > 1:
            root._comp.last = shot
            root._buf[:] = held[0]
    assert spots == 9 and not more
    root._buf[:] = held[-1]
    root.RETAINED_FRAMES = 1
    drawn(home)
    _is_whole(ws, home.drv)


def test_it_stands_under_a_finger_on_another_page_and_in_the_dark(home):
    assert until(home, lambda: steps(home) >= 3)
    drv = home.drv
    drv.touch(400, 700)
    home.frames(3)
    assert stands(home)
    drv.touch_up()
    assert until(home, lambda: not stands(home, 0.7))
    home.lua("LIT = false")
    home.frames(5)
    assert stands(home)
    home.lua("LIT = true")
    assert until(home, lambda: not stands(home, 0.7))
    home.swipe(700, 100, 700)
    home.until(lambda w: w[0] == "house")
    home.frames(5)
    assert stands(home)
    home.swipe(100, 700, 700)
    home.until(lambda w: w[0] == "home")
    assert until(home, lambda: not stands(home, 0.7))


def test_the_pages_kept_picture_follows_it(home, monkeypatch):
    monkeypatch.setattr(type(home.ws.glass_canvas), "PAGE_SLIDE", True, raising=False)
    slide, face = home.ws.screens.slide, home.ws.run.player.face
    slide.drew(False)
    assert until(home, lambda: len(slide.kept) == 3 and not slide.due), "the steps keep the page's picture from being taken"
    n = steps(home)
    assert until(home, lambda: steps(home) >= n + 6)
    home.lua("LIT = false")
    home.frames(6)
    assert slide.due == 0, "a step made the page's picture old"
    cv, lay = home.ws.run.canvas, slide.kept[face.page_key()][0]
    a, b = memoryview(cv._buf).cast("B"), memoryview(lay._buf).cast("B")
    for y in range(0, slide.rect[3], 3):
        row = slide.rect[2] * 2
        assert a[y * cv.w * 2:y * cv.w * 2 + row] == b[y * lay.w * 2:y * lay.w * 2 + row], y


def test_no_step_moves_more_than_one_thing(home):
    """Over ten minutes of steps by night the shapes that differ from the last are one star's or one window's."""
    home.lua("SKY = Scene(home_now().look); "
             "function N(a, b) local n = 0; for i = 7, #a do if a:byte(i) ~= b:byte(i) then n = n + 1 end end return n end")
    for hour, sky, dark in ((21, "partlycloudy", "true"), (23, "clear-night", "true")):
        home.lua("local a, go = SKY:at(800, 545, %d, '%s', %s); MOST, SAME = 0, 0; "
                 "for i = 1, 2400 do local b = go(); if b then assert(#a == #b); MOST = math.max(MOST, N(a, b)); a = b "
                 "else SAME = SAME + 1 end end" % (hour, sky, dark))
        assert 0 < int(home.value("MOST")) < 60, (hour, home.value("MOST"))


def test_the_switch_behind_the_gear_stops_it_and_is_kept(home):
    home.tap(760, 50)                   # the gear: Moving picture is the last row but one
    stands(home, 0.3)
    home.tap(400, 286)
    assert home.value("prefs.get('still')") == "true"
    home.tap(400, 462)                  # Close
    assert home.where()[:2] == ("home", 0)
    stands(home, 0.8)                   # (the scene whole, once)
    assert stands(home)


def test_nothing_on_home_scrolls_in_its_first_window(tmp_path):
    """The clock over its date, and a room's name on its card, have the room they need."""
    a = Hand(tmp_path, size="800x1280", theme="window:light", font_scale=1, desk=True)
    a.ws.pointer.visible = False
    a.lua("LIT = false; moybyte.lit = function() return LIT end; local c = moybyte.clock; moybyte.clock = function(z) return z and 43200 or c() end")
    try:
        assert until(a, lambda: a.value("setup_now()").startswith("ok, ; no request"))
        comes(a)
        x, y, w, h = a.ws.wm.windows["desktop"].content_rect()
        for at in (100, 378):                       # on the clock, and on the first card's head
            a.drv.touch(x + 120, y + at)
            a.frames(3)
            was = bytes(a.drv.rgb888())
            for k in range(1, 6):
                a.drv.touch_drag(x + 120, y + at - 8 * k)
                a.frames()
            assert not apart(bytes(a.drv.rgb888()), was, a.ws.sys_canvas.w), at
            a.drv.touch_up()
            a.frames(60)
    finally:
        a.ws.spine.exit()
        a.home.close()
