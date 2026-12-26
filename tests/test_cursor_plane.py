"""The pointer's compositor plane (native/moy_glass/moy_cursor.c) over the
host build of the glass: a stamp at a show, its put-back where a buffer is
claimed, the scrub of what a copy out of a stamped buffer carried, the
rotated compositor's portrait buffers addressed through the angle, and the
follower that moves the scanned stamp between frames: its looks, the place
ahead it stamps, and the lock it shares with the console's frame."""

import ctypes as C
import re
from pathlib import Path

import pytest

from runtime.host import glass_binding as G
from runtime.host.moy_glass_face import moy_cursor_t

LW, LH = 40, 30
U16P = C.POINTER(C.c_uint16)
OPAQUE = 0x1234
SPRITE = [  # 4 x 3, the hotspot at (1, 1): X covers, . is clear, h half covers black
    "X.X.",
    ".XhX",
    "X..X",
]


@pytest.fixture(scope="module")
def lib():
    d = G._lib()
    P = C.POINTER(moy_cursor_t)
    sigs = {
        "moy_cursor_init": [P, C.c_int, C.c_int],
        "moy_cursor_sprite": [P, U16P, U16P, C.c_int, C.c_int, C.c_int, C.c_int, C.c_int, C.c_bool],
        "moy_cursor_stamp": [P, C.c_int, U16P, C.c_int, C.c_int, C.c_int, C.c_bool],
        "moy_cursor_put_back": [P, C.c_int, U16P, C.c_int],
        "moy_cursor_stale": [P, C.c_int, C.c_int, C.c_int, C.c_bool],
        "moy_cursor_scrub": [P, C.c_int, U16P, C.c_int, C.c_int, C.POINTER(C.c_int)],
        "moy_cursor_scrub_carried": [P, C.c_int, U16P, C.c_int, C.POINTER(C.c_int16), C.c_int],
    }
    for name, args in sigs.items():
        getattr(d, name).argtypes = args
        getattr(d, name).restype = C.c_bool if name == "moy_cursor_stale" else None
    return d


@pytest.fixture
def plane(lib):
    c = moy_cursor_t()
    lib.moy_cursor_init(C.byref(c), LW, LH)
    w, h = len(SPRITE[0]), len(SPRITE)
    o0 = (C.c_uint16 * (w * h))()
    o1 = (C.c_uint16 * (w * h))()
    for y, row in enumerate(SPRITE):
        for x, ch in enumerate(row):
            o0[y * w + x], o1[y * w + x] = {"X": (OPAQUE, OPAQUE), ".": (0x0000, 0xFFFF),
                                            "h": (0x0000, 0x7BEF)}[ch]
    lib.moy_cursor_sprite(C.byref(c), o0, o1, w, w, h, 1, 1, False)
    return c


def ground(w=LW, h=LH):
    return (C.c_uint16 * (w * h))(*[(i * 7 + 3) & 0xFFFF for i in range(w * h)])


def test_a_stamp_draws_the_sprite_at_the_hotspot_and_goes_back_whole(lib, plane):
    fb = ground()
    before = list(fb)
    lib.moy_cursor_stamp(C.byref(plane), 0, fb, 0, 10, 10, True)
    assert fb[9 * LW + 9] == OPAQUE              # the sprite's (0, 0): the hotspot less (1, 1)
    assert fb[9 * LW + 10] == before[9 * LW + 10]    # clear: the ground
    assert fb[10 * LW + 10] == OPAQUE
    lib.moy_cursor_put_back(C.byref(plane), 0, fb, 0)
    assert list(fb) == before


def test_a_half_cover_blends_over_its_ground(lib, plane):
    fb = (C.c_uint16 * (LW * LH))(*([0xFFFF] * (LW * LH)))
    lib.moy_cursor_stamp(C.byref(plane), 0, fb, 0, 10, 10, True)
    assert fb[10 * LW + 11] == 0x7BEF            # over white: the render over white
    fb2 = (C.c_uint16 * (LW * LH))()
    lib.moy_cursor_stamp(C.byref(plane), 1, fb2, 0, 10, 10, True)
    assert fb2[10 * LW + 11] == 0x0000           # over black: the render over black


def test_the_put_back_keeps_what_was_painted_over_the_stamp(lib, plane):
    fb = ground()
    before = list(fb)
    lib.moy_cursor_stamp(C.byref(plane), 0, fb, 0, 10, 10, True)
    fb[10 * LW + 10] = 0xBEEF                    # a paint over the stamp since
    lib.moy_cursor_put_back(C.byref(plane), 0, fb, 0)
    assert fb[10 * LW + 10] == 0xBEEF
    assert fb[9 * LW + 9] == before[9 * LW + 9]


def test_a_stamp_moves_by_putting_its_last_one_back(lib, plane):
    fb = ground()
    before = list(fb)
    lib.moy_cursor_stamp(C.byref(plane), 0, fb, 0, 10, 10, True)
    assert not lib.moy_cursor_stale(C.byref(plane), 0, 10, 10, True)
    assert lib.moy_cursor_stale(C.byref(plane), 0, 12, 10, True)
    assert lib.moy_cursor_stale(C.byref(plane), 0, 10, 10, False)
    lib.moy_cursor_stamp(C.byref(plane), 0, fb, 0, 20, 5, True)
    assert fb[9 * LW + 9] == before[9 * LW + 9]
    assert fb[4 * LW + 19] == OPAQUE
    lib.moy_cursor_stamp(C.byref(plane), 0, fb, 0, 20, 5, False)    # hidden: put back alone
    assert list(fb) == before
    assert not lib.moy_cursor_stale(C.byref(plane), 0, 20, 5, False)


def test_a_stamp_at_the_edge_is_cut_to_the_desk(lib, plane):
    fb = ground()
    before = list(fb)
    lib.moy_cursor_stamp(C.byref(plane), 0, fb, 0, 0, 0, True)     # its corner at (-1, -1)
    assert fb[0] == OPAQUE                       # the sprite's (1, 1)
    lib.moy_cursor_stamp(C.byref(plane), 0, fb, 0, LW - 1, LH - 1, True)
    assert fb[(LH - 2) * LW + LW - 2] == OPAQUE
    lib.moy_cursor_put_back(C.byref(plane), 0, fb, 0)
    assert list(fb) == before


def test_a_copy_out_of_a_stamped_buffer_is_scrubbed(lib, plane):
    src = ground()
    clean = list(src)
    lib.moy_cursor_stamp(C.byref(plane), 0, src, 0, 10, 10, True)
    dst = (C.c_uint16 * (LW * LH))()
    b = (C.c_int * 6)(2, 3, 5, 5, 20, 20)        # (5, 5) 20 x 20 to (2, 3)
    for y in range(20):
        for x in range(20):
            dst[(3 + y) * LW + 2 + x] = src[(5 + y) * LW + 5 + x]
    lib.moy_cursor_scrub(C.byref(plane), 0, dst, LW, LH, b)
    for y in range(20):
        for x in range(20):
            assert dst[(3 + y) * LW + 2 + x] == clean[(5 + y) * LW + 5 + x]


def test_a_rotated_buffer_takes_the_stamp_through_its_angle(lib, plane):
    # portrait: LH wide, LW tall; angle 90: desk (x, y) -> portrait (y, LW - 1 - x)
    fb = ground(LH, LW)
    before = list(fb)
    lib.moy_cursor_stamp(C.byref(plane), 0, fb, 90, 10, 10, True)
    assert fb[(LW - 1 - 9) * LH + 9] == OPAQUE
    assert fb[(LW - 1 - 10) * LH + 10] == OPAQUE
    lib.moy_cursor_put_back(C.byref(plane), 0, fb, 90)
    assert list(fb) == before
    lib.moy_cursor_stamp(C.byref(plane), 1, fb, 270, 10, 10, True)
    assert fb[9 * LH + (LH - 1 - 9)] == OPAQUE     # 270: (x, y) -> (LH - 1 - y, x)
    lib.moy_cursor_put_back(C.byref(plane), 1, fb, 270)
    assert list(fb) == before


def test_a_carried_copy_between_scan_buffers_is_scrubbed_in_its_rects(lib, plane):
    front = ground(LH, LW)
    clean = list(front)
    lib.moy_cursor_stamp(C.byref(plane), 0, front, 90, 10, 10, True)
    back = (C.c_uint16 * (LW * LH))(*front)      # the stale copy took all of it
    back[0] = 0xBEEF                             # ...and a rotate wrote here since
    r = (C.c_int16 * 4)(0, 0, LH, LW)
    lib.moy_cursor_scrub_carried(C.byref(plane), 0, back, 90, r, 1)
    assert list(back)[1:] == clean[1:] and back[0] == 0xBEEF
    back2 = (C.c_uint16 * (LW * LH))(*front)
    lib.moy_cursor_scrub_carried(C.byref(plane), 0, back2, 90,
                                 (C.c_int16 * 4)(0, 0, 1, 1), 1)   # a rect away from it
    assert list(back2) == list(front)



# -- the touch pad's stick on top of a game (moy_cursor.h, THE STICK) --------------------

LIGHT, DARK = 0x7BDE, 0x4321


@pytest.fixture
def stick(plane):
    plane.ring_on = True
    plane.ring.parts = 3                        # the ring and the knob
    plane.ring.x, plane.ring.y, plane.ring.kx, plane.ring.ky = 18, 14, 5, 0
    plane.ring.r, plane.ring.k, plane.ring.w = 10, 5, 1
    plane.ring.light, plane.ring.dark = LIGHT, DARK
    return plane


def test_the_stick_is_two_outlines_under_the_pointer_and_goes_back_whole(lib, stick):
    fb = ground()
    before = list(fb)
    lib.moy_cursor_stamp(C.byref(stick), 0, fb, 0, 28, 14, True)
    assert [fb[14 * LW + x] for x in (8, 9, 10)] == [DARK, LIGHT, DARK]     # the ring's left
    assert fb[14 * LW + 11] == before[14 * LW + 11], "open between the outlines"
    assert [fb[14 * LW + x] for x in (18, 19, 20)] == [DARK, LIGHT, DARK]   # the knob over it
    assert fb[13 * LW + 27] == OPAQUE, "the pointer over both"
    lib.moy_cursor_put_back(C.byref(stick), 0, fb, 0)
    assert list(fb) == before


@pytest.mark.parametrize("at", [(18, 14, 5, 0), (3, 2, -5, 0), (38, 28, 0, 5), (18, 14, 0, 0)])
@pytest.mark.parametrize("angle", [0, 90, 270])
def test_the_stick_moves_and_is_cut_at_the_edge(lib, stick, at, angle):
    fb = ground() if angle == 0 else ground(LH, LW)
    before = list(fb)
    lib.moy_cursor_stamp(C.byref(stick), 0, fb, angle, 0, 0, False)
    stick.ring.x, stick.ring.y, stick.ring.kx, stick.ring.ky = at
    lib.moy_cursor_stamp(C.byref(stick), 0, fb, angle, 0, 0, False)
    drawn = [i for i in range(LW * LH) if fb[i] != before[i]]
    assert drawn and {fb[i] for i in drawn} == {LIGHT, DARK}
    stick.ring_on = False
    lib.moy_cursor_stamp(C.byref(stick), 0, fb, angle, 0, 0, False)
    assert list(fb) == before


def test_a_whole_pad_s_outlines_go_back_and_a_held_one_is_hot(lib, stick):
    fb = ground()
    before = list(fb)
    r = stick.ring
    r.parts, r.lit, r.hot = 31, 4, 0x5555
    r.ax, r.ay, r.bx, r.by, r.br = 26, 16, 26, 42, 13       # B but for its top off the glass
    r.px, r.py, r.pw, r.ph = 2, 2, 9, 6
    lib.moy_cursor_stamp(C.byref(stick), 0, fb, 0, 20, 12, True)
    assert fb[16 * LW + 14] == 0x5555, "A is held"
    assert [fb[4 * LW + x] for x in (2, 3, 4)] == [DARK, LIGHT, DARK]       # pause's left bar
    assert fb[4 * LW + 6] == before[4 * LW + 6], "open between the bars"
    for i in range(3):                          # it moves, and leaves nothing
        r.kx = i - 2
        lib.moy_cursor_stamp(C.byref(stick), 0, fb, 0, 20, 12, True)
    lib.moy_cursor_put_back(C.byref(stick), 0, fb, 0)
    assert list(fb) == before


@pytest.mark.parametrize("angle", [0, 90, 270])
def test_what_the_game_paints_next_is_not_put_back(lib, stick, angle):
    """The outlines' pixels in `whole` are left, the rest go back; and a ring
    all in it is let go."""
    for whole in ((12, 0, LW - 12, LH), (0, 0, LW, LH)):
        fb = ground() if angle == 0 else ground(LH, LW)
        before = list(fb)
        lib.moy_cursor_stamp(C.byref(stick), 0, fb, angle, 0, 0, False)
        stamped = list(fb)
        stick.whole[:] = whole
        lib.moy_cursor_put_back(C.byref(stick), 0, fb, angle)
        stick.whole[:] = (0, 0, 0, 0)
        for i in range(LW * LH):                # the desk's x of buffer pixel i
            x = {0: i % LW, 90: LW - 1 - i // LH, 270: i // LH}[angle]
            assert fb[i] == (stamped if whole[0] <= x else before)[i], (i, x)
        assert stick.slot[0].nring == 0


def test_a_game_composited_over_the_stick_stays(lib, stick):
    fb = ground()
    lib.moy_cursor_stamp(C.byref(stick), 0, fb, 0, 0, 0, False)
    for y in range(LH):
        for x in range(12, LW):
            fb[y * LW + x] = 0x0F0F
    lib.moy_cursor_put_back(C.byref(stick), 0, fb, 0)
    clean = ground()
    for y in range(LH):
        for x in range(LW):
            assert fb[y * LW + x] == (0x0F0F if x >= 12 else clean[y * LW + x])


def test_a_copy_out_of_a_buffer_with_the_stick_is_scrubbed(lib, stick):
    src = ground()
    clean = list(src)
    lib.moy_cursor_stamp(C.byref(stick), 0, src, 0, 20, 12, True)
    dst = (C.c_uint16 * (LW * LH))()
    b = (C.c_int * 6)(2, 3, 15, 5, 20, 20)
    for y in range(20):
        for x in range(20):
            dst[(3 + y) * LW + 2 + x] = src[(5 + y) * LW + 15 + x]
    lib.moy_cursor_scrub(C.byref(stick), 0, dst, LW, LH, b)
    for y in range(LH):
        for x in range(LW):
            inside = 3 <= y < 23 and 2 <= x < 22
            assert dst[y * LW + x] == (clean[(y + 2) * LW + x + 13] if inside else 0)
    front = ground(LH, LW)
    clean = list(front)
    lib.moy_cursor_stamp(C.byref(stick), 1, front, 90, 20, 12, True)
    back = (C.c_uint16 * (LW * LH))(*front)
    lib.moy_cursor_scrub_carried(C.byref(stick), 1, back, 90, None, 0)
    assert list(back) == clean


BINDING = r'''
import moy_glass, moy_input
W, H = 40, 24

class Dsi:
    def __init__(self):
        self.WIDTH, self.HEIGHT = W, H
        self._fbs = [bytearray(W * H * 2) for _ in range(3)]
        self.shown = None
    def init(self): pass
    def backlight(self, on): pass
    def nfbs(self): return 3
    def fb(self, i=0): return self._fbs[i]
    def show(self, i): self.shown = bytes(self._fbs[i])
    def flush(self): pass

def px(buf, x, y):
    return buf[2 * (y * W + x)] | buf[2 * (y * W + x) + 1] << 8

d = Dsi()
comp = moy_glass.DsiCompositor(d)
p = moy_input.Pointer(W, H)
assert comp.cursor_on(p)
o0 = bytes(b'\x34\x12' * 4 + b'\x00\x00' * 4)        # 4 x 2: covered row, then clear
o1 = bytes(b'\x34\x12' * 4 + b'\xff\xff' * 4)
assert comp.cursor_sprite(o0, o1, 4, 4, 2, 0, 0, False)
p.move(0, 0)                                          # shown, at the middle
x, y = p.x, p.y
fb = comp.framebuffer()
fb[:] = b'\x08\x84' * (W * H)
comp.flush()
print('show', px(d.shown, x, y) == 0x1234, px(d.shown, x, y + 1) == 0x8408,
      px(fb, x, y) == 0x1234)
comp.present_pending()                                # the next frame's buffer: clean
nxt = comp.framebuffer()
nxt[:] = b'\x08\x84' * (W * H)
assert comp.copy_last(0, 0, W, H)
print('scrub', px(nxt, x, y) == 0x8408, all(px(nxt, i, y) == 0x8408 for i in range(W)))
layer = bytearray(W * H * 2)
assert comp.copy_last_into(layer, W, 0, 0, W, H)
print('into', px(layer, x, y) == 0x8408)
from array import array
geo = array('h', [0] * moy_input.TPAD_GEO)            # moy_tpad.h's words
for i, v in ((0, 1), (1, 1), (7, 14), (8, 12), (9, 9), (10, 4), (22, 1)):
    geo[i] = v                                        # fits, full, centre, ring, knob, on top
moy_input.tpad_geo(geo)
moy_input.tpad_pen(1, 0x7bde, 0x4321, 0)
def play(on):                                         # a console frame: the game, then the show
    comp.present_pending()
    fb = comp.framebuffer()
    clean = bytes(fb) == b'\x08\x84' * (W * H)
    fb[:] = b'\x08\x84' * (W * H)
    moy_input.tpad_lay(3 * on, 0, 14, 12, 3, 0)
    comp.flush()
    return clean, [px(d.shown, i, 12) for i in (5, 6, 7, 9, 13, 14, 15)]
D, L, G = 0x4321, 0x7bde, 0x8408
got = [play(0), play(1), play(1), play(1), play(1), play(0), play(0), play(0), play(0)]
print('stick', [g[1] for g in got[1:5]] == [[D, L, D, G, D, L, D]] * 4,
      all(v == G for g in got[5:] for v in g[1]), all(g[0] for g in got[3:]))     # three buffers
for i, v in ((23, 10), (24, 0), (25, W - 10), (26, H)):
    geo[i] = v                                        # the game, a border at its left
moy_input.tpad_geo(geo)
def frame(on, c):                                     # the game alone is painted
    comp.present_pending()
    fb = comp.framebuffer()
    left, under = px(fb, 6, 12), px(fb, 14, 4)        # the ring's left and top: the border's, the game's
    for r in range(H):
        fb[2 * (r * W + 10):2 * (r + 1) * W] = c * (W - 10)
    moy_input.tpad_lay(3 * on, 0, 14, 12, 3, 0)
    comp.flush()
    return left, under, px(d.shown, 6, 12), px(d.shown, 14, 4)
got = [frame(i < 6, b'\x08\x84' if i & 1 else b'\x11\x11') for i in range(12)]
print('game', all(g[2:] == (L, L) for g in got[:6]), all(g[0] == G for g in got),
      all(g[1] == L for g in got[3:6]), all(g[3] == (0x8408 if i & 1 else 0x1111)
      and g[2] == G for i, g in enumerate(got) if i >= 6))
st = comp.cursor_state()
print('state', st[0], st[1], (st[2], st[3]) == (x, y))
assert comp.cursor_on(None) is False
assert comp.cursor_on(p)
comp.__del__()                                        # the finaliser a sweep runs
print('del', comp.cursor_state()[0], comp.cursor_sprite(o0, o1, 4, 4, 2, 0, 0, False))
'''


def test_the_dsi_binding_stamps_at_its_show_and_scrubs_its_copies(tmp_path):
    """The boards' C binding (native/moy_glass/modmoy_glass_dsi.c, compiled
    into the desktop MicroPython) over a scan-buffer double: the show takes
    the pointer at its place, and a copy out of the shown buffer, into the
    next frame's or into a layer, carries none of it. The touch pad's stick on
    top of a game is in the frames shown and in no buffer the console gets
    back, but where the game stands, which its next frame paints whole. The plane's block is
    off the VM's heap, so the compositor's finaliser gives it back, or every
    soft reset strands one (`kstop`, tests/glass/test_memory.py)."""
    import subprocess
    from unix_mp import require_unix_mp
    exe = require_unix_mp("moy_glass", "moy_input",
                          why="the boards' compositor binding (modmoy_glass_dsi.c)")
    script = tmp_path / "plane.py"
    script.write_text(BINDING)
    proc = subprocess.run([exe, str(script)], capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]
    assert proc.stdout.split() == ["show", "True", "True", "True", "scrub", "True", "True",
                                   "into", "True", "stick", "True", "True", "True",
                                   "game", "True", "True", "True", "True",
                                   "state", "True", "True", "True",
                                   "del", "False", "False"], proc.stdout


FOLLOW = r'''
import moy_glass, moy_input
W, H = 40, 24

class Dsi:
    def __init__(self):
        self.WIDTH, self.HEIGHT = W, H
        self._fbs = [bytearray(W * H * 2) for _ in range(3)]
        self.at = 0
    def init(self): pass
    def backlight(self, on): pass
    def nfbs(self): return 3
    def fb(self, i=0): return self._fbs[i]
    def show(self, i): self.at = i
    def flush(self): pass

def px(buf, x, y):
    return buf[2 * (y * W + x)] | buf[2 * (y * W + x) + 1] << 8

d = Dsi()
comp = moy_glass.DsiCompositor(d)
p = moy_input.Pointer(W, H)
assert comp.cursor_on(p)
o0 = bytes(b'\x34\x12' * 4 + b'\x00\x00' * 4)
o1 = bytes(b'\x34\x12' * 4 + b'\xff\xff' * 4)
assert comp.cursor_sprite(o0, o1, 4, 4, 2, 0, 0, False)
p.move(0, 0)
x, y = p.x, p.y
comp.framebuffer()[:] = b'\x08\x84' * (W * H)
comp.flush()
front = d._fbs[d.at]
print('still', comp.cursor_follow())
p.move(5, 3)                                          # no frame drew since
print('moved', comp.cursor_follow(), px(front, x + 5, y + 3) == 0x1234,
      px(front, x, y) == 0x8408)
print('again', comp.cursor_follow())
st = comp.cursor_state()
print('state', (st[2], st[3]) == (x + 5, y + 3), st[7])
comp.present_pending()
comp.framebuffer()[:] = b'\x08\x84' * (W * H)
comp._composite_pending = True                        # the next show waits on a composite
comp.flush()
p.move(-2, 0)
print('queued', comp.cursor_follow(), px(front, x + 5, y + 3) == 0x1234)
comp.present_pending()                                # shown: the stamp at the place ahead
front = d._fbs[d.at]
print('shown', px(front, x + 3, y + 3) == 0x1234, comp.cursor_follow())
assert comp.cursor_on(None) is False
print('off', comp.cursor_follow(), px(front, x + 3, y + 3) == 0x8408)
assert comp.cursor_on(p)
comp.__del__()
print('del', comp.cursor_follow())
'''


def test_the_follower_moves_the_scanned_stamp_between_frames(tmp_path):
    """FOLLOW (moy_cursor.h) in the boards' binding, one of its task's looks
    at a time (`cursor_follow`): the pointer moved with no frame drawn is
    stamped again in the buffer the panel scans, the old place put back; a
    look with nothing moved stamps nothing; while a show waits on its
    composite it leaves the buffer alone, and the show then stamps the place
    ahead; a pointer turned off is put back, and a swept compositor's plane is
    never looked at again."""
    import subprocess
    from unix_mp import require_unix_mp
    exe = require_unix_mp("moy_glass", "moy_input",
                          why="the boards' compositor binding (modmoy_glass_cursor.c)")
    script = tmp_path / "follow.py"
    script.write_text(FOLLOW)
    proc = subprocess.run([exe, str(script)], capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]
    assert proc.stdout.split() == ["still", "False", "moved", "True", "True", "True",
                                   "again", "False", "state", "True", "1",
                                   "queued", "False", "True", "shown", "True", "False",
                                   "off", "True", "True", "del", "False"], proc.stdout


# -- the place ahead: the mice's motion no frame took yet ---------------------

WAKE = C.CFUNCTYPE(None)


@pytest.fixture
def mice():
    from runtime import moy_input as mi
    from runtime import moy_usb as N
    from runtime.host import usb_sim
    from runtime.host.moy_usb import _lib as usb_lib
    usb_sim.install()
    mi.kernel()
    assert N.console(True) == 0
    d = usb_lib()
    d.moy_hidin_ahead.argtypes = [C.POINTER(C.c_void_p), C.c_int, C.c_void_p,
                                  C.POINTER(C.c_int32), C.POINTER(C.c_int32),
                                  C.POINTER(C.c_bool)]
    d.moy_hidin_ahead.restype = None
    d.moy_input_watch_motion.argtypes = [WAKE]
    d.moy_input_watch_motion.restype = None
    yield N, usb_sim, d
    d.moy_input_watch_motion(WAKE())                  # NULL: no watcher
    N.console(False)
    usb_sim.remove()


def _ahead(d, p):
    ins = (C.c_void_p * 2)(d.moy_usb_hidin(), None)
    x, y, shown = C.c_int32(), C.c_int32(), C.c_bool()
    d.moy_hidin_ahead(ins, 2, C.byref(p), C.byref(x), C.byref(y), C.byref(shown))
    return x.value, y.value, shown.value


def test_the_place_ahead_is_the_pointers_plus_the_motion_no_frame_took(mice):
    """moy_hidin_ahead: where the frame's pointer step will put the pointer --
    its place plus the mice's motion since the last take, clamped as a move
    is -- and shown once that motion moves it; the take leaves the place
    ahead where the pointer now is. Every mouse's motion calls the one
    watcher (the follower's wake), a report that moves nothing does not."""
    from runtime import moy_input as mi
    from test_usb_hid_input import HAS_MOUSE, MOUSE, MOUSE_KIND
    N, usb_sim, d = mice
    usb_sim.plug(2, N.HID, MOUSE_KIND)
    assert N.sim_hid(2, 0, MOUSE_KIND, MOUSE) == HAS_MOUSE
    woke = []
    cb = WAKE(lambda: woke.append(1))
    d.moy_input_watch_motion(cb)
    p = mi.Pointer(320, 240)
    p.place(50, 50)
    assert _ahead(d, p) == (50, 50, False)                   # placed by touch: hidden
    N.sim_hid_in(2, 0, bytes((0x00, 0x07, 0x00, 0xFE, 0xFF, 0x00, 0x00)))
    N.sim_hid_in(2, 0, bytes((0x00, 0x03, 0x00, 0x00, 0x00, 0x00, 0x00)))
    assert len(woke) == 2
    assert _ahead(d, p) == (60, 48, True)
    N.sim_hid_in(2, 0, bytes((0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00)))   # a press alone
    assert len(woke) == 2
    N.hidin_pointer(p)
    assert (p.x, p.y) == (60, 48) and _ahead(d, p) == (60, 48, True)
    N.sim_hid_in(2, 0, bytes((0x00, 0x00, 0xF8, 0x00, 0x10, 0x00, 0x00)))   # far past the edge
    assert _ahead(d, p) == (0, 239, True)
    N.hidin_pointer(p)


# -- the lock the follower shares with the console's frame --------------------

GLASS = Path(__file__).resolve().parent.parent / "native" / "moy_glass"


def _bodies(name):
    """Each function of moy_glass's `name`, its name to its body."""
    text = (GLASS / name).read_text(encoding="utf-8")
    out = {}
    for m in re.finditer(r"^(?:static )?[\w \*]+?\b(\w+)\([^;{}]*\)\s*\{\n(.*?)^\}\n",
                         text, re.M | re.S):
        out[m.group(1)] = m.group(2)
    return out


def test_the_follower_stamps_only_under_the_lock_every_copy_out_of_a_scan_buffer_holds():
    """THE LOCK (moy_cursor.h), as the bindings write it: every copy out of
    the last shown buffer (`moy_dsi_last`) takes the plane's lock before it
    names the buffer and lets it go after its scrub, so the follower never
    stamps a buffer a copy is reading; every plane step the engines call
    (show, claim, carry, scrub, a flying shift's deferral and landing) and
    every change of the plane (on, sprite, free) takes it; the follower's
    stamp is under it (`follow`, called by the loop's tick under it and by
    the task's trylock); and the rotated engine says a carry before the copy
    that reads the scanned buffer."""
    dsi = _bodies("modmoy_glass_dsi.c")
    copies = [n for n, b in dsi.items() if "moy_dsi_last(" in b]
    assert sorted(copies) == ["dsi_copy_last", "dsi_copy_last_into", "dsi_shift_last"], copies
    for n in copies:
        b = dsi[n]
        last = max(b.rfind("glass_plane_scrub("), b.rfind("glass_plane_defer("))
        assert b.find("glass_plane_lock();") < b.find("moy_dsi_last(") \
            and b.rfind("glass_plane_unlock();") > last > 0, n
    plane = _bodies("modmoy_glass_cursor.c")
    for n in ("glass_plane_show", "glass_plane_claim", "glass_plane_carry",
              "glass_plane_scrub", "glass_plane_defer", "glass_plane_landed",
              "glass_plane_free", "glass_plane_on", "glass_plane_sprite", "glass_plane_tick"):
        assert "glass_plane_lock();" in plane[n], n
    stamps = sorted(n for n, b in plane.items() if "moy_cursor_stamp(" in b)
    assert stamps == ["follow", "glass_plane_show"], stamps
    callers = sorted(n for n, b in plane.items() if re.search(r"\bfollow\(p\)", b))
    assert callers == ["follow_now", "glass_plane_tick"], callers
    assert "moy_mutex_trylock(&s_mu)" in plane["follow_now"]
    rot = (GLASS / "moy_present_rot.c").read_text(encoding="utf-8")
    said = rot.index("o->carried(o->ctx, fb, front")
    read = rot.index("rot(r, nb, false, fb, r->pw, r->ph, s->x, s->y, front")
    assert said < read
