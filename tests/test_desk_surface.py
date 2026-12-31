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
from ws_helpers import build_desktop_ws, make_drv, open_cart, quiesce

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GORGE = os.path.join(ROOT, "system_carts", "moybyte.emerald_gorge.moy")
MEADOW = os.path.join(ROOT, "system_carts", "moybyte.firefly_meadow.moy")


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
    assert s.n == at                    # ...and for a moment after
    _later(ws, drv, 200, 5)
    assert s.n > at
    got = _off(_glass(ws), _whole(ws, drv))
    assert got[0] < 30 and got[1] < 40, got


class _Ring:
    """A glass of three buffers, as a Waveshare P4's turns through them, over `desk`: `frame`
    paints into the next one and reads which picture each row of the desk shows. No row ever
    shows an older one than the frame before, whichever buffer went out."""

    def __init__(self, ws, drv):
        self.ws, self.drv = ws, drv
        self.root = root = ws.wm.root_canvas
        root.RETAINED_FRAMES = 3
        root._comp._fbs, root._comp._back = [0, 1, 2], 0
        self.ring = [bytes(root._buf)] * 3
        ws.wm.surface.lv = None         # it takes the glass as it is now, in a live desk
        self.words, self.rows, self.frames = {}, {}, 0
        self.held = []                  # the picture of each frame that laid
        self.washed = None
        make = ws.wallpaper.living.make

        def made(gfx):
            out = make(gfx)
            self.words[ws.wm.surface.n + 1] = array("I", out)
            return out
        ws.wallpaper.living.make = made
        self.words[0] = array("I", ws.wallpaper.living.words)
        root._comp._pend3 = []
        root.strokes_idle, root.strokes_fence = (lambda: True), (lambda: None)
        root.strokes_into = self._into

    def _into(self, i, *a):
        a = a[:-1]                      # (whether the colours are fresh: the engine's)
        from moy_gfx import strokes
        root = self.root
        buf = root._buf if i == root._comp._back else bytearray(self.ring[i])
        assert strokes(buf, root.w, root.h, *a)
        if buf is not root._buf:
            self.ring[i] = bytes(buf)
        return True

    def _bare(self):
        """{row: the places on it nothing lies over}, every 7th."""
        ws, wm = self.ws, self.ws.wm
        x0, y0, w, h = wm.desk_rect()
        boxes = [tuple(wm._win_extent(v)) for v in wm.windows.values() if not v.minimized]
        boxes.append((0, 0, 420, 600))          # the column, and a menu over it
        return {y: [y * self.root.w + x for x in range(x0, x0 + w, 7)
                    if not any(b[0] <= x < b[0] + b[2] and b[1] <= y < b[1] + b[3]
                               for b in boxes)] for y in range(y0, y0 + h, 7)}

    def frame(self, ms=20, n=1):
        from moy_gfx import strokes
        ws, root, s = self.ws, self.root, self.ws.wm.surface
        for _ in range(n):
            self.drv.clock.ms += ms
            k, laid = ws.frame_state.frames_drawn, s.laid
            self.drv.frame(1 / 30)
            if ws.frame_state.frames_drawn == k:
                continue
            buf = memoryview(root._buf).cast("H")
            pix = memoryview(ws.wallpaper.picture_pixels(root))
            last = {}
            for p in sorted(self.words)[-4:]:
                want = bytearray(2 * root.w * root.h)
                strokes(want, root.w, root.h, pix, self.words[p],
                        array("h", [0, 0, 0, root.w, root.h]), 1, None, None)
                last[p] = memoryview(want).cast("H")
            bare = self._bare()
            if ws.wm._scrim_up():           # washed: the same from every buffer
                under = [buf[i] for at in bare.values() for i in at]
                assert self.washed in (None, under), (self.frames, s.n)
                self.washed, bare = under, {}
            else:
                self.washed = None
            for y, at in bare.items():
                shows = [p for p in last if all(buf[i] == last[p][i] for i in at)]
                assert shows, (self.frames, y, s.n, s.held)
                was = self.rows.get(y, 0)
                assert shows[-1] >= was, (self.frames, y, shows, was, s.n, s.held)
                self.rows[y] = max([p for p in shows if p <= s.n] or [shows[0]]) if at else was
            self.frames += 1
            if s.laid != laid:
                self.held.append(s.n)
            b = root._comp._back
            self.ring[b] = root._comp.last = bytes(root._buf)
            root._comp._back = b = (b + 1) % 3
            root._buf[:] = self.ring[b]


def test_no_frame_shows_an_older_picture(desk):
    """...beside a window that opens, scrolls and is dragged."""
    ws, drv = desk
    wm = ws.wm
    ring = _Ring(ws, drv)
    frame = ring.frame
    frame(70, 9)
    ws.open_settings()
    ws.settings_layer.open_page("tz")       # a page that scrolls
    quiesce(ws)
    frame(20, 8)
    if wm._focus_win().full():
        wm.full_key()
    frame(20, 30)
    win = wm._focus_win()
    x, y, w, h = win.content_rect()
    drv.touch(x + w // 2, y + h - 40)
    while wm.surface.held != [wm.surface.n] * 3:
        frame(1)                        # (idle ones brought every buffer level)
    ring.held = []
    frame()
    for k in range(1, 9):
        drv.touch_drag(x + w // 2, y + h - 40 - 14 * k)
        frame()
    assert ring.held == []              # the scroll owes the glass nothing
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
    assert wm.surface.n > 12 and ring.frames > 60


def test_a_finger_that_lands_as_a_picture_comes_finds_its_buffer_ready(desk):
    """At any moment of a picture's coming, a scroll's first frame lays nothing: the next
    picture went into the buffer after the one it is shown in first."""
    ws, drv = desk
    wm, s = ws.wm, ws.wm.surface
    ring = _Ring(ws, drv)
    ring.frame(70, 5)
    ws.open_settings()
    quiesce(ws)
    ring.frame(20, 8)
    if wm._focus_win().full():
        wm.full_key()
    ring.frame(20, 40)
    x, y, w, h = wm._focus_win().content_rect()
    ahead = 0
    for idle in range(1, 14):           # (13 frames of 16 ms: longer than a picture stands)
        ring.frame(200, 3)
        ring.frame(16, idle)
        ahead += s.n != s.shown
        n, ring.held = s.n, []
        drv.touch(x + w // 2, y + h - 40)
        for k in range(1, 7):
            drv.touch_drag(x + w // 2, y + h - 40 - 14 * k)
            ring.frame(24)
            assert k > 1 or ring.held == [], idle
        assert s.n == n and len(ring.held) <= 2
        drv.touch_up()
        ring.frame(20, 20)
    assert ahead                        # (one landed between the two)


def test_beside_a_running_game_the_picture_stands(desk):
    """...once every buffer holds it, through the system menu too, and it goes on when the game
    has gone."""
    ws, drv = desk
    wm, s = ws.wm, ws.wm.surface
    ring = _Ring(ws, drv)
    ring.frame(70, 5)
    open_cart(ws, "Star Catcher")
    ring.frame(20, 6)
    if wm._focus_win().full():
        wm.full_key()
    ring.frame(20, 20)
    assert wm.quiet_paint
    n, ring.held = s.n, []
    ring.frame(20, 45)
    assert s.n == n and ring.held == []
    x, y, w, h = ws.bar_layer.bar_rects("desk")[0]
    for _ in range(2):                  # the menu opened and closed
        drv.touch(12, y + h // 2)
        ring.frame()
        drv.touch_up()
        ring.frame(20, 7)
    assert s.n == n
    wm.close_window_kind("desktop")
    quiesce(ws)
    ring.frame(20, 40)
    assert s.n > n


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


def test_a_setting_that_names_a_colour_dyes_its_ranges(desk):
    """...each colour of them as light or dark as it was, a name's or one written "#rrggbb",
    faded there and back; the rest of the picture keeps its own."""
    ws, drv = desk
    cart = ws.look.wp_cart_by_id("moybyte.emerald_gorge")
    p = ws.run.project
    p.cart, p.config = cart, dict(cart["cfg"], light="noon", speed=0)
    lv = ws.wallpaper.living
    _later(ws, drv, 1000, 8)
    own = list(lv.words)

    def rgb(c):
        return c >> 16 & 255, c >> 8 & 255, c & 255

    def light(c):
        r, g, b = rgb(c)
        return 77 * r + 150 * g + 29 * b
    p.config["river"] = "pink"
    _later(ws, drv, 200)
    part = lv.words[190]
    _later(ws, drv, 1000, 3)
    pink = list(lv.words)
    assert part not in (own[190], pink[190])            # on its way
    # (the beams, the fireflies and the lanterns move by themselves)
    still = [i for i in range(256) if not (220 <= i < 232 or i >= 244)]
    dyed = [i for i in still if pink[i] != own[i]]
    assert dyed and all(124 <= i < 164 or 180 <= i < 220 or 232 <= i < 244 for i in dyed)
    assert all(rgb(pink[i])[0] >= rgb(pink[i])[1] for i in dyed)
    dark, bright = min(range(180, 204), key=lambda i: light(own[i])), \
        max(range(180, 204), key=lambda i: light(own[i]))
    assert light(pink[dark]) < light(pink[bright])
    p.config["river"] = "#00ff00"
    _later(ws, drv, 1000, 3)
    assert all(rgb(lv.words[i])[1] >= rgb(lv.words[i])[0] for i in dyed)
    p.config["river"] = "water"
    _later(ws, drv, 1000, 3)
    assert [lv.words[i] for i in still] == [own[i] for i in still]


def test_the_file_says_what_is_wrong_with_it():
    with open(os.path.join(GORGE, "living.json")) as f:
        good = json.load(f)
    living.read_living(json.dumps(good))
    for change in ({"day": [[0, 3], [20, 1]]}, {"day": [[0, 3], [24, 9]]},
                   {"lights": ["AAAA"]}, {"moves": {"m": {"at": 250, "count": 9, "rate": 1}}},
                   {"tints": {"t": {"ranges": [[250, 9]], "colors": {}}}},
                   {"tints": {"t": {"ranges": [[0, 9]], "colors": {"red": "f00"}}}}):
        with pytest.raises(ValueError):
            living.read_living(json.dumps(dict(good, **change)))


@pytest.fixture(params=[(1024, 600), (600, 1024), (800, 1280)], ids=["side", "up", "tall"])
def meadow(tmp_path, monkeypatch, request):
    """The desk over Firefly Meadow, whose pictures are a few small places each."""
    clock = _Clock()
    monkeypatch.setattr(desk_surface, "_ticks_ms", clock)
    ws = build_desktop_ws(tmp_path, sys_size=request.param)
    drv = make_drv(ws)
    dst = tmp_path / "moybyte.firefly_meadow.moy"
    shutil.copytree(MEADOW, dst)
    ws.carts.all.append(moy_carts.load(str(dst)))
    quiesce(ws)
    ws.look.select_wallpaper("moybyte.firefly_meadow", persist=False)
    for _ in range(6):
        drv.frame(1 / 30)
    drv.clock = clock
    _later(ws, drv, 200, 3)
    return ws, drv


@pytest.mark.parametrize("window", [False, True])
def test_a_swarm_lays_its_few_places_and_the_glass_is_whole(meadow, window):
    """No picture of it is laid whole, and what the places leave is the desk drawn whole: the
    lights where they are, the picture where they were, the icons and the window over both."""
    ws, drv = meadow
    if window:
        _settings(ws, drv)
        _later(ws, drv, 200, 4)
    whole = []
    rc = ws.sys_canvas
    strokes = rc.strokes
    rc.strokes = lambda *a: whole.append(a[4]) or strokes(*a)
    n = ws.wm.surface.n
    _later(ws, drv, 200, 60)
    del rc.strokes
    sw = ws.wallpaper.living.swarm
    assert ws.wm.surface.n == n + 60 and not whole
    assert 0 < sw.count[sw.at] < 600
    got = _off(_glass(ws), _whole(ws, drv))
    assert got[0] < 30 and got[1] < 40, got


def test_a_new_light_lays_the_whole_picture_once_a_buffer(meadow):
    """The hour that moves the colours is owed by every buffer, and then the places alone again."""
    ws, drv = meadow
    ws.wallpaper._wp_cart["cfg"] = {"light": "night"}   # (whatever the clock says)
    _later(ws, drv, 200, 40)
    ws.wallpaper._wp_cart["cfg"] = {"light": "noon"}
    _later(ws, drv, 66, 1)
    dark = _glass(ws)
    whole = []
    rc = ws.sys_canvas
    strokes = rc.strokes
    rc.strokes = lambda *a: whole.append(a[4]) or strokes(*a)
    _later(ws, drv, 200, 40)
    n = len(whole)
    assert n and _glass(ws) != dark
    _later(ws, drv, 200, 10)
    del rc.strokes
    assert len(whole) == n
    got = _off(_glass(ws), _whole(ws, drv))
    assert got[0] < 30 and got[1] < 40, got


def test_a_light_leaves_the_picture_as_it_was(meadow):
    """A step changes the places it names and no other, and lights that go leave nothing."""
    ws, drv = meadow
    sw = ws.wallpaper.living.swarm
    pix, gfx = sw.pix, ws.sys_canvas._gfx
    w, h = ws.sys_canvas.w, ws.sys_canvas.h
    art = bytes(24 * 24)
    for _ in range(40):
        was = bytes(pix)
        assert sw.step(gfx, pix, w, h, art, 24, 0.066)
        named = bytearray(w * h)
        for i in range(sw.count[sw.at]):
            x, y, rw, rh = (v * sw.scale for v in memoryview(sw.lists[sw.at]).cast("h")[4 * i:4 * i + 4])
            for j in range(y, y + rh):
                named[j * w + x:j * w + x + rw] = b"\1" * rw
        assert all(n or a == b for n, a, b in zip(named, was, bytes(pix)))
    clean = bytes(ws.wallpaper._make_picture(w, h)[2])
    sw.nums[0] = 1
    sw.step(gfx, pix, w, h, art, 24, 0.066)
    assert sum(1 for a, b in zip(clean, bytes(pix)) if a != b) <= 32 * sw.scale ** 2


def test_the_swarm_gathers_into_the_drawing_and_follows_it(meadow):
    """The lights hold a dot for each of the drawing's; one more in the sheet is filled while
    they hold it, and the numbers are the ones main.py starts with."""
    ws, drv = meadow
    sw = ws.wallpaper.living.swarm
    assert list(sw.nums) == [240, 6, 8, 8]
    sheet = ws.wallpaper._wp_sheet
    x0, y0, step = sw.places[(ws.sys_canvas.w // 2, ws.sys_canvas.h // 2)][4:]
    core = {i for i in range(256) if sw.glow[3 * 256] == i or any(
        sw.glow[(4 * k + lv) * 256] == i for k in range(6) for lv in (2, 3))}

    def lit(i, j):
        x, y = x0 + i * step + step // 2 - 1, y0 + j * step + step // 2 - 1
        return sw.pix[y * 2 * ws.sys_canvas.w + x * 2] in core

    dots = [(i, j) for j in range(24) for i in range(24) if sheet.pget(i, j)]
    assert len(dots) > 60
    _later(ws, drv, 200, 0)
    for _ in range(400):
        _later(ws, drv, 66)
        if all(lit(*d) for d in dots):
            break
    assert all(lit(*d) for d in dots)
    free = next((i, j) for j in range(12, 24) for i in range(24)
                if not sheet.pget(i, j) and not lit(i, j))
    sheet.pset(free[0], free[1], 12)
    for _ in range(80):
        _later(ws, drv, 66)
        if lit(*free):
            break
    assert lit(*free) and all(lit(*d) for d in dots)


def test_a_script_says_its_numbers():
    got = living.numbers("# no\nHOW_MANY = 12   # twelve\nHOW_MANY = 3\n  HOW_FAST = 9\nA = b\nB=-4\n")
    assert got == {"HOW_MANY": 12, "B": -4}


@pytest.fixture(params=["refused", "full"])
def tight(request):
    """A ledger with no room for a cache: refused every one, or a PSRAM nearly full."""
    mm = desk_surface._mem

    def on():
        if request.param == "refused":
            mm.chaos(mm.CHAOS_REFUSE)
        else:
            mm.fake(800 << 10, 4096)        # (the picture is 600 KB)

    def off():
        mm.chaos(mm.CHAOS_OFF)
        mm.fake(0)
    yield on, off
    off()


@pytest.mark.parametrize("cart", ["moybyte.emerald_gorge", "moybyte.firefly_meadow"])
def test_a_wallpaper_started_on_a_full_heap_stands_still(tmp_path, monkeypatch, tight, cart):
    """...its picture whole on the glass, the icons and a window over it, and nothing raised; it
    moves once there is room."""
    clock = _Clock()
    monkeypatch.setattr(desk_surface, "_ticks_ms", clock)
    ws = build_desktop_ws(tmp_path, sys_size=(1024, 600))
    drv = make_drv(ws)
    dst = tmp_path / (cart + ".moy")
    shutil.copytree(os.path.join(os.path.dirname(MEADOW), cart + ".moy"), dst)
    ws.carts.all.append(moy_carts.load(str(dst)))
    quiesce(ws)
    drv.clock = clock
    on, off = tight
    on()
    ws.look.select_wallpaper(cart, persist=False)
    s = ws.wm.surface
    _later(ws, drv, 200, 6)
    assert s.standing() and s._col is None and s._edge is None
    n = s.n
    _settings(ws, drv)
    _later(ws, drv, 200, 6)
    assert s.n == n and ws.wallpaper.living is not None
    seen = _glass(ws)
    off()
    drawn = ws.frame_state.frames_drawn
    _later(ws, drv, 200, 5)
    assert ws.frame_state.frames_drawn - drawn < 3      # (asked again now and then, not each frame)
    _later(ws, drv, 6000, 2)
    _later(ws, drv, 200, 8)
    assert s.n > n and s._col is not None and s._edge is not None
    assert _off(seen, _glass(ws))[1] < 256              # (the same desk, a few pictures on)
    got = _off(_glass(ws), _whole(ws, drv))
    assert got[0] < 30 and got[1] < 40, got


def test_a_picture_there_is_no_room_for_leaves_the_fill_and_asks_no_frames(tmp_path, monkeypatch):
    clock = _Clock()
    monkeypatch.setattr(desk_surface, "_ticks_ms", clock)
    ws = build_desktop_ws(tmp_path, sys_size=(1024, 600))
    drv = make_drv(ws)
    dst = tmp_path / "moybyte.emerald_gorge.moy"
    shutil.copytree(GORGE, dst)
    ws.carts.all.append(moy_carts.load(str(dst)))
    quiesce(ws)
    drv.clock = clock
    desk_surface._mem.fake(300 << 10, 4096)
    try:
        ws.look.select_wallpaper("moybyte.emerald_gorge", persist=False)
        _later(ws, drv, 200, 4)
        drawn, n = ws.frame_state.frames_drawn, ws.wm.surface.n
        _later(ws, drv, 200, 20)
        assert ws.frame_state.frames_drawn - drawn < 3 and ws.wm.surface.n == n
    finally:
        desk_surface._mem.fake(0)


def test_a_plane_the_ledger_drops_is_made_again(desk):
    """Between two pictures, never while one is laid; the next frame's glass is whole."""
    ws, drv = desk
    mm = desk_surface._mem
    _settings(ws, drv)
    _later(ws, drv, 200, 6)
    s = ws.wm.surface
    held = []
    strokes = ws.sys_canvas.strokes
    ws.sys_canvas.strokes = lambda *a: held.append(s._held) or strokes(*a)
    _later(ws, drv, 200, 3)
    assert held and all(held)
    del ws.sys_canvas.strokes
    s.due()
    assert not s._held
    n = s.n
    while mm.drop_next():
        pass
    assert not s._col[0].live and not s._edge[0].live
    _later(ws, drv, 200, 8)
    assert s.n > n and s._col[0].live and s._edge[0].live
    got = _off(_glass(ws), _whole(ws, drv))
    assert got[0] < 30 and got[1] < 40, got


@pytest.mark.parametrize("cart", ["moybyte.firefly_meadow", "moybyte.harbour_town"])
def test_a_wallpaper_picked_again_has_nothing_left_of_the_last_time(tmp_path, monkeypatch, cart):
    """What stood over the picture is in its pixels, so the same picture is read anew."""
    clock = _Clock()
    monkeypatch.setattr(desk_surface, "_ticks_ms", clock)
    ws = build_desktop_ws(tmp_path, sys_size=(1024, 600))
    drv = make_drv(ws)
    dst = tmp_path / (cart + ".moy")
    shutil.copytree(os.path.join(os.path.dirname(MEADOW), cart + ".moy"), dst)
    ws.carts.all.append(moy_carts.load(str(dst)))
    quiesce(ws)
    drv.clock = clock
    ws.look.select_wallpaper(cart, persist=False)
    _later(ws, drv, 200, 20)
    w = ws.wallpaper
    over = w.living.over
    clean = bytes(over.pix)
    ws.look.select_wallpaper(None, persist=False)
    _later(ws, drv, 200, 2)
    monkeypatch.setattr(type(over), "step" if cart.endswith("meadow") else "lay", lambda *a: True)
    ws.look.select_wallpaper(cart, persist=False)
    _later(ws, drv, 200, 2)
    now = bytes(w.picture_pixels(ws.sys_canvas, False))
    assert now != clean                                     # (it stood there)
    made = w._pic_pix
    assert now == bytes(w._make_picture(1024, 600)[2])
    w._pic_pix = made
