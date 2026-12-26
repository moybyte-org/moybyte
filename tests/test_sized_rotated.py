"""A game's sized frame on the rotated P4 compositor (native/moy_glass's
moy_present.h, THE SIZED FRAME), its engine and its CPU half on the host over
buffers a scaled turn really writes. The kernel's front (modmoy_glass.c's
front_rot_frame_sized) runs on a board alone; `Front` is its steps. What each
check watches for:

  * the picture is the largest of the PPA's sixteenth steps that fits the
    rectangle the module named, centred in it, each way its own scale;
  * every buffer the panel scans holds the picture at that place and black in
    the rest of the canvas's box, from the first frame on, at both angles,
    after a frame of the canvas's own size and after the place moves;
  * a frame whose place stands is one PPA op.
"""

import ctypes

import pytest

pytest.importorskip("runtime.host.glass_binding")
from runtime.host import glass_binding as gb  # noqa: E402
from runtime.host import moy_glass_face as face  # noqa: E402

PW, PH = 88, 128                    # the panel, portrait; the desk is 128 x 88
CW, CH, SCALE, OX, OY = 32, 24, 3, 16, 8
WALL, BLACK = 0x7BEF, 0


class Sized(ctypes.Structure):
    _fields_ = [(n, ctypes.c_int16) for n in ("x", "y", "w", "h", "sx", "sy")]


def _lib():
    lib = gb._rot_lib()
    lib.moy_sized_place.argtypes = [ctypes.POINTER(ctypes.c_int)] + [ctypes.c_int] * 3 + [
        ctypes.POINTER(Sized)]
    lib.moy_sized_place.restype = ctypes.c_bool
    lib.moy_sized_box.argtypes = [ctypes.c_void_p] + [ctypes.c_int] * 5 + [ctypes.POINTER(Sized)]
    lib.moy_sized_box.restype = None
    lib.moy_sized_paint.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_int,
                                    ctypes.c_int, ctypes.POINTER(Sized)]
    lib.moy_sized_paint.restype = None
    return lib


def place(g, scale=SCALE, ox=OX, oy=OY):
    p = Sized()
    ok = _lib().moy_sized_place((ctypes.c_int * 6)(*g), ox, oy, int(scale * 16), ctypes.byref(p))
    return p if ok else None


@pytest.mark.parametrize("g, want", [
    # Retro's on the 10.1 inch: the canvas 320 x 240, three times, at (160, 40)
    ((256, 224, 14, 8, 292, 224), (208, 64, 864, 672, 54, 48)),
    ((240, 160, 0, 13, 320, 213), (160, 83, 960, 630, 64, 63)),
    ((320, 224, 0, 8, 320, 224), (160, 64, 960, 672, 48, 48)),
    ((320, 240, 0, 0, 320, 240), (160, 40, 960, 720, 48, 48)),
    ((160, 120, 0, 0, 320, 240), (160, 40, 960, 720, 96, 96)),
])
def test_the_picture_is_the_largest_sixteenths_centred(g, want):
    p = place(g, 3, 160, 40)
    assert (p.x, p.y, p.w, p.h, p.sx, p.sy) == want


def test_a_picture_smaller_than_the_engines_step_is_refused():
    assert place((1024, 1024, 0, 0, 10, 10), scale=1) is None


class Front:
    """The compositor's engine over plain buffers, driven as the front does."""

    def __init__(self, angle):
        self.lib, self.angle = _lib(), angle
        self.bufs = [(ctypes.c_uint16 * (PW * PH))(*([WALL] * (PW * PH))) for _ in range(5)]
        self.bufs += [None, None]
        self.boxed, self.at, self.loud, self.ops, self.shown, self.n = 0, None, False, 0, 0, 0
        t = dict(face.moy_rot_ops_t._fields_)

        def show(_c, n):
            self.shown = n

        def rotate(_c, nb, wb, dst, dw, dh, dx, dy, src, sw, sh, sx, sy, w, h, a):
            self.ops += 1
            self.turn(dst, dw, dx, dy, src, sw, sx, sy, w, h, a, w, h, lambda x: x, lambda y: y)
            return 0

        def sized(_c, nb, fb, pw, ph, px, py, src, sw, sh, kx, ky, a):
            self.ops += 1
            self.turn(fb, pw, px, py, src, sw, 0, 0, sw, sh, a, sw * kx // 16, sh * ky // 16,
                      lambda x: x * 16 // kx, lambda y: y * 16 // ky)
            return 0

        self.cb = dict(
            show=t["show"](show),
            # a panel slower than the game, so all three buffers take their turn
            refreshes=t["refreshes"](lambda _c: self.n // 2), ppa_sync=t["ppa_sync"](lambda _c: None),
            ppa_done=t["ppa_done"](lambda _c: True), ppa_wait=t["ppa_wait"](lambda _c, k: None),
            snap_wait=t["snap_wait"](lambda _c: None), rotate=t["rotate"](rotate),
            rotate_sized=t["rotate_sized"](sized), paint=t["paint"](lambda _c: self.paint()),
            quiet=t["quiet"](lambda _c: not self.loud), scratch=t["scratch"](lambda _c, n: None),
            ticks_us=t["ticks_us"](lambda _c: 0))
        self.o = face.moy_rot_ops_t(**self.cb)
        self.r = face.moy_rot_t()
        self.lib.moy_rot_init(ctypes.byref(self.r), ctypes.byref(self.o), PW, PH, angle, True, False)
        self.r.stale_full[1] = self.r.stale_full[2] = False      # the bind fills every buffer

    def turn(self, dst, dw, dx, dy, src, sw, sx, sy, w, h, angle, ow, oh, atx, aty):
        """Block (sx, sy, w, h) of `src` as ow x oh, turned, at (dx, dy)."""
        d, s = self.bufs[dst], self.bufs[src]
        for y in range(oh):
            row = (sy + aty(y)) * sw + sx
            for x in range(ow):
                px, py = (x, y) if not angle else (y, ow - 1 - x) if angle == 90 else (oh - 1 - y, x)
                d[(dy + py) * dw + dx + px] = s[row + atx(x)]

    def paint(self):
        g, p = self.r.game, self.at
        if g.sx:
            self.lib.moy_sized_paint(self.bufs[3 + self.r.pi], PH, self.bufs[6], g.sw, g.sh,
                                     ctypes.byref(p))
            return
        for y in range(CH * SCALE):
            for x in range(CW * SCALE):
                self.bufs[3 + self.r.pi][(OY + y) * PH + OX + x] = self.bufs[6][
                    y // SCALE * CW + x // SCALE]

    def flush(self, sw, sh, ox, oy, scale, sx, sy, direct):
        g = self.r.game
        g.sw, g.sh, g.ox, g.oy, g.scale, g.sx, g.sy = sw, sh, ox, oy, scale, sx, sy
        g.direct = g.frame = direct
        g.bx = g.by = g.rows = g.npatch = 0
        g.bw, g.bh = CW, CH
        self.r.has_game = True
        self.ops = 0
        self.n += 1
        self.lib.moy_rot_flush(ctypes.byref(self.r))
        self.lib.moy_rot_present_pending(ctypes.byref(self.r))

    def sized(self, g, px):
        p = place(g)
        self.bufs[6] = (ctypes.c_uint16 * len(px))(*px)
        if self.at is None or bytes(p) != bytes(self.at):
            self.at, self.boxed = p, 0
        bit = 1 << self.r.pi
        self.loud = not self.boxed & bit
        if self.loud:
            self.lib.moy_sized_box(self.bufs[3 + self.r.pi], PH, OX, OY, CW * SCALE, CH * SCALE,
                                   ctypes.byref(p))
            self.boxed |= bit
        self.flush(g[0], g[1], p.x, p.y, SCALE, p.sx, p.sy, True)
        self.loud = False

    def canvas(self, colour):
        """A frame of the canvas's own size, over the whole box."""
        self.boxed = 0
        self.bufs[6] = (ctypes.c_uint16 * (CW * CH))(*([colour] * (CW * CH)))
        self.o.rotate_scale = self.cb.setdefault("rotate_scale", dict(
            face.moy_rot_ops_t._fields_)["rotate_scale"](self._whole))
        self.flush(CW, CH, OX, OY, SCALE, 0, 0, True)

    def _whole(self, _c, nb, wb, dst, dw, dh, dx, dy, src, sw, sh, scale, angle, blk):
        self.ops += 1
        self.turn(dst, dw, dx, dy, src, sw, 0, 0, sw, sh, angle, sw * scale, sh * scale,
                  lambda x: x // scale, lambda y: y // scale)
        return 0

    def glass(self):
        """The buffer on the glass as the landscape desk's rows."""
        fb = self.bufs[self.shown]
        out = []
        for y in range(PW):
            out.append([fb[(PH - 1 - x) * PW + y] if self.angle == 90 else fb[x * PW + PW - 1 - y]
                        for x in range(PH)])
        return out


def _want(g, px):
    p = place(g)
    out = [[WALL] * PH for _ in range(PW)]
    for y in range(CH * SCALE):
        for x in range(CW * SCALE):
            out[OY + y][OX + x] = BLACK
    for y in range(p.h):
        for x in range(p.w):
            out[p.y + y][p.x + x] = px[y * 16 // p.sy * g[0] + x * 16 // p.sx]
    return out


def _pixels(g, n):
    return [1 + (n * 997 + i * 31) % 65535 for i in range(g[0] * g[1])]


@pytest.mark.parametrize("angle", [90, 270])
def test_every_scan_buffer_holds_the_picture_in_a_black_box(angle):
    f = Front(angle)
    a, b = (26, 20, 1, 1, 29, 21), (20, 14, 3, 0, 26, 24)
    n, scanned = 0, set()
    for g, frames in ((a, 7), ("canvas", 4), (a, 7), (b, 7), ("canvas", 1), (b, 7)):
        ops = []
        for _ in range(frames):
            n += 1
            if g == "canvas":
                f.canvas(0x0F0F)
                assert f.glass()[OY][OX] == f.glass()[OY + CH * SCALE - 1][OX + 1] == 0x0F0F
                continue
            px = _pixels(g, n)
            f.sized(g, px)
            assert f.glass() == _want(g, px), (g, n, f.shown)
            scanned.add(f.shown)
            ops.append(f.ops)
        if ops:
            assert ops[-3:] == [1, 1, 1], ops    # its place stands: the picture alone
    assert scanned == {0, 1, 2}


@pytest.mark.parametrize("angle", [90, 270])
@pytest.mark.parametrize("direct", [True, False])
def test_a_game_a_fraction_big_is_on_the_glass_at_its_place(angle, direct):
    """A game canvas on a glass too narrow for it twice (WM.viewport's
    sixteenths): `direct`, copied then scaled and turned in two PPA ops; under
    CRISP PIXELS composited into the paint buffer and turned from there."""
    f = Front(angle)
    s16, gx, gy = 30, 14, 20
    w, h = CW * s16 // 16, CH * s16 // 16
    f.at = Sized(gx, gy, w, h, s16, s16)
    f.bufs[5] = (ctypes.c_uint16 * (CW * CH))()        # the copy (MOY_ROT_SCRATCH)
    f.o.paint = f.cb["paint"]
    for n in range(8):
        px = _pixels((CW, CH), n)
        f.bufs[6] = (ctypes.c_uint16 * len(px))(*px)
        f.lib.moy_rot_place(ctypes.byref(f.r), CW, CH, gx, gy, s16, direct)
        g = f.r.game
        assert (g.sx, g.sy, bool(g.direct)) == (s16, s16, direct)
        g.frame, g.npatch = False, 0
        f.r.has_game = True
        f.ops = 0
        f.n += 1
        f.lib.moy_rot_flush(ctypes.byref(f.r))
        f.lib.moy_rot_present_pending(ctypes.byref(f.r))
        want = [[WALL] * PH for _ in range(PW)]
        for y in range(h):
            for x in range(w):
                want[gy + y][gx + x] = px[y * 16 // s16 * CW + x * 16 // s16]
        assert f.glass() == want, n
    assert f.ops == (2 if direct else 1)


def test_a_fraction_goes_straight_only_from_rows_of_whole_lines():
    f = Front(90)
    f.lib.moy_rot_place(ctypes.byref(f.r), 30, 24, 0, 0, 30, True)
    assert not f.r.game.direct
    f.lib.moy_rot_place(ctypes.byref(f.r), 30, 24, 0, 0, 32, True)
    assert f.r.game.direct and f.r.game.scale == 2 and f.r.game.sx == 0
