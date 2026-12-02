"""The pointer's compositor plane (native/moy_glass/moy_cursor.c) over the
host build of the glass: a stamp at a show, its put-back where a buffer is
claimed, the scrub of what a copy out of a stamped buffer carried, and the
rotated compositor's portrait buffers addressed through the angle."""

import ctypes as C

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
    next frame's or into a layer, carries none of it. The plane's block is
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
                                   "into", "True", "state", "True", "True", "True",
                                   "del", "False", "False"], proc.stdout
