"""The desk's moving wallpaper as a surface of its own (runtime/wm/desk_surface.py): the frame's
last write lays the picture that stands where the desk shows it, and leaves the glass as a desk
drawn whole would."""
import json
import os
import shutil
from array import array

import pytest

from runtime import desk_surface, living, moy_carts
from runtime import widgets
from ws_helpers import build_desktop_ws, make_drv, quiesce

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GORGE = os.path.join(ROOT, "system_carts", "moybyte.emerald_gorge.moy")


class _Clock:
    """The surface's milliseconds, moved by hand."""

    def __init__(self):
        self.ms = 1000

    def __call__(self):
        return self.ms


@pytest.fixture
def desk(tmp_path, monkeypatch):
    clock = _Clock()
    monkeypatch.setattr(desk_surface, "_ticks_ms", clock)
    ws = build_desktop_ws(tmp_path, sys_size=(1024, 600))
    drv = make_drv(ws)
    dst = tmp_path / "moybyte.emerald_gorge.moy"
    shutil.copytree(GORGE, dst)
    ws.carts.all.append(moy_carts.load(str(dst)))
    quiesce(ws)
    ws.look.select_wallpaper("moybyte.emerald_gorge", persist=False)
    ws.wallpaper.picture_now(0)
    for _ in range(6):
        drv.frame(1 / 30)
    drv.clock = clock
    return ws, drv


def _later(ws, drv, ms=200, frames=1):
    for _ in range(frames):
        drv.clock.ms += ms
        drv.frame(1 / 30)


def _settings(ws, drv):
    ws.open_settings()
    quiesce(ws)
    _later(ws, drv, 20, 6)
    if ws.wm._focus_win().full():
        ws.wm.full_key()
    _later(ws, drv, 20, 6)


def _glass(ws):
    return bytes(ws.sys_canvas.to_rgb888())


def _whole(ws, drv):
    """The same moment drawn whole: the desk live, and every window over it."""
    wm = ws.wm
    s = wm.surface
    was = s.frame
    s.frame = lambda: None
    try:
        wm.drop_backdrop()
        wm._backdrop_valid = False
        wm._desk_streak = 0
        wm.glass_void()
        ws.mark_dirty()
        drv.frame(1 / 30)
    finally:
        s.frame = was
    return _glass(ws)


def _off(a, b):
    """(channels more than two of an RGB565 one's 32 levels apart, the most one is) of two
    pictures: a plane holds a blend's share in 64ths."""
    d = [abs(p - q) for p, q in zip(a, b) if p != q]
    return sum(1 for v in d if v > 17), max(d, default=0)


def test_a_new_picture_draws_nothing_of_the_desk(desk):
    ws, drv = desk
    s = ws.wm.surface
    _later(ws, drv, 200, 3)
    n, before = s.n, _glass(ws)
    _later(ws, drv)
    assert s.n == n + 1 and not ws.wm._desk_painted
    assert _glass(ws) != before
    _later(ws, drv, 10)
    assert s.n == n + 1                 # its time has not come


@pytest.mark.parametrize("window", [False, True])
def test_the_glass_is_the_desk_drawn_whole(desk, window):
    """The picture, the icons over it, the window with its shadow and its round corners: as a
    frame that drew all of it leaves them, to a level of a blended pixel."""
    ws, drv = desk
    if window:
        _settings(ws, drv)
    _later(ws, drv, 200, 5)
    laid = _glass(ws)
    n, worst = _off(laid, _whole(ws, drv))
    assert n < 30 and worst < 40, (n, worst)        # (a few pixels of two corners' edge)


def test_the_picture_stands_while_a_window_moves(desk):
    """...the drag's restores show the picture that stood at its start."""
    ws, drv = desk
    _settings(ws, drv)
    _later(ws, drv, 200, 5)
    s = ws.wm.surface
    n = s.n
    win = ws.wm._focus_win()
    x, y = win.x + win.w // 3, win.y + 6
    drv.touch(x, y)
    drv.frame(1 / 30)
    for k in range(1, 6):
        drv.touch_drag(x + 9 * k, y + 7 * k)
        _later(ws, drv)
    assert ws.wm._drag is not None and s.n <= n + 1 and s.cached == s.n
    at = s.n
    drv.touch_up()
    _later(ws, drv, 10, 3)
    assert s.n == at + 1                # its time had long come: at once, the drag over
    got = _off(_glass(ws), _whole(ws, drv))
    assert got[0] < 30 and got[1] < 40, got


def _bare(ws):
    """Every 7th pixel of the desk nothing lies over: (x, y)s."""
    wm = ws.wm
    x0, y0, w, h = wm.desk_rect()
    boxes = [tuple(wm._win_extent(v)) for v in wm.windows.values() if not v.minimized]
    boxes.append(tuple(wm.surface._col[1:]))
    return [(x, y) for y in range(y0, y0 + h, 7) for x in range(x0, x0 + w, 7)
            if not any(b[0] <= x < b[0] + b[2] and b[1] <= y < b[1] + b[3] for b in boxes)]


def test_no_frame_shows_an_older_picture(desk):
    """Three buffers, as a Waveshare P4's glass turns through them, over a desk that turns its
    picture beside a window that opens, scrolls and is dragged: every frame that goes out holds
    the picture that stands, whichever buffer it goes out in."""
    ws, drv = desk
    root, wm = ws.wm.root_canvas, ws.wm
    s = wm.surface
    root.RETAINED_FRAMES = 3
    root._comp._fbs, root._comp._back = [0, 1, 2], 0
    ring = [bytes(root._buf)] * 3
    s.lv = None                         # it takes the glass as it is now, in a live desk
    _later(ws, drv, 70, 3)
    seen, order = [0], []

    def frame(ms=20, n=1):
        for _ in range(n):
            drv.clock.ms += ms
            k = ws.frame_state.frames_drawn
            drv.frame(1 / 30)
            if ws.frame_state.frames_drawn == k:
                continue
            gfx, buf = root._gfx, memoryview(root._buf).cast("H")
            pix = memoryview(ws.wallpaper.picture_pixels(root))
            want = bytearray(2 * root.w * root.h)
            gfx.strokes(want, root.w, root.h, pix, s.lv.words,
                        array("h", [0, 0, 0, root.w, root.h]), 1, None, None)
            want = memoryview(want).cast("H")
            at = [y * root.w + x for x, y in _bare(ws)]
            off = sum(1 for i in at if buf[i] != want[i])
            seen[0] += 1
            order.append(s.n)
            assert off == 0, (seen[0], s.n, s.held, off, len(at))
            b = root._comp._back
            ring[b] = bytes(root._buf)
            root._comp._back = b = (b + 1) % 3
            root._buf[:] = ring[b]

    frame(70, 9)
    ws.open_settings()
    quiesce(ws)
    frame(20, 8)
    if wm._focus_win().full():
        wm.full_key()
    frame(20, 30)
    win = wm._focus_win()
    x, y, w, h = win.content_rect()
    drv.touch(x + w // 2, y + h - 40)
    frame()
    for k in range(1, 9):
        drv.touch_drag(x + w // 2, y + h - 40 - 14 * k)
        frame()
    drv.touch_up()
    frame(20, 20)
    gx, gy = win.x + win.w // 3, win.y + 6
    drv.touch(gx, gy)
    frame()
    for k in range(1, 15):
        drv.touch_drag(gx - 11 * k, gy + 5 * k)
        frame()
    assert wm._drag is not None
    drv.touch_up()
    frame(20, 30)
    assert order == sorted(order) and order[-1] > 12 and seen[0] > 60


def test_nothing_goes_over_a_menu(desk):
    ws, drv = desk
    s = ws.wm.surface
    _later(ws, drv, 200, 2)
    x, y, w, h = ws.bar_layer.bar_rects("desk")[0]
    drv.touch(12, y + h // 2)
    drv.frame(1 / 30)
    drv.touch_up()
    _later(ws, drv, 20, 3)
    assert ws.sysmenu.open
    n, glass = s.n, _glass(ws)
    _later(ws, drv, 200, 4)
    assert s.n == n and _glass(ws) == glass


def test_a_setting_changed_in_the_editor_shows_at_the_next_picture(desk):
    """...from the workspace's memory, before anything is saved."""
    ws, drv = desk
    cart = ws.look.wp_cart_by_id("moybyte.emerald_gorge")
    p = ws.run.project
    p.cart, p.config = cart, dict(cart["cfg"], light="night")
    lv = ws.wallpaper.living
    _later(ws, drv, 1000, 8)            # the light goes there, half a day at the most
    night = lv.words[40]
    p.config["light"] = "noon"
    _later(ws, drv, 1000, 8)
    assert lv.words[40] != night and lv.hour == 11
    p.config["river"] = "lava"
    was = list(lv.words[180:204])       # the river's colours
    _later(ws, drv, 1000, 3)
    assert list(lv.words[180:204]) != was and cart["cfg"]["light"] == "clock"
    p.config["speed"] = 0
    _later(ws, drv)
    still = list(lv.words[124:204])
    _later(ws, drv)
    assert list(lv.words[124:204]) == still


def test_the_file_says_what_is_wrong_with_it():
    with open(os.path.join(GORGE, "living.json")) as f:
        good = json.load(f)
    living.read_living(json.dumps(good))
    for change in ({"day": [[0, 3], [20, 1]]}, {"day": [[0, 3], [24, 9]]},
                   {"lights": ["AAAA"]}, {"moves": {"m": {"at": 250, "count": 9, "rate": 1}}}):
        with pytest.raises(ValueError):
            living.read_living(json.dumps(dict(good, **change)))
