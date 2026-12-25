# Map (grep -n a name to jump there):
#   PaintDocument                 an indexed drawing: its marks, its undo by tiles
#   PaintDocument.flood           a region of one colour filled, recorded as it was
#   PaintDocument.seed_desktop    the starter garden a desk's first drawing begins as
"""Paint's document model: an indexed drawing, the marks that change it and
their undo by tiles. Paint and My Art (runtime/apps/artwork.py) and Editor
Junior's backdrop picture (runtime/editors/junior_paint.py) paint through
it, so it sits below both."""

try:
    import moy_gfx as _gfx
except ImportError:  # pragma: no cover - host: the kernel through its binding
    from runtime import gfx_binding as _gfx

import moy_mem as _mem
from file_widgets import Bitmap
# The drawings' sizes and paper (picture_copies.py, which the desk's artwork
# service reads without loading this model).
from picture_copies import DESK_W, DESK_H, GAME_W, GAME_H, PAPER as _PAPER


def _invalidate_bitmap(img):
    """Drop every bake a canvas keeps on `img`: its pixels all changed."""
    if img is None:
        return
    try:
        img._rgb_i = None
    except Exception:  # noqa: BLE001 -- host bitmap has no device cache
        pass


class PaintDocument:
    """An indexed drawing: its pixels, the marks that change them, and their
    undo. A mark records the TILES it is about to change before it changes
    them (`_touch`), so an undo step holds the parts a stroke reached, never
    the whole drawing -- on a 1024 x 600 desk drawing a whole copy is 600 KB a
    step. `dirty` is the rect the marks changed since the canvas last mended
    its bake (`take_dirty`).

    Its pixels are a BUFS block off the gc heap (`moy_mem.buf`): a desk drawing is 600 KB
    every collect would scan, in one run the heap must find whole. The
    document is their one owner: `release` gives them back when its app
    replaces it, `rest` while its app is closed."""

    PAPER = _PAPER
    # The off-heap loan key for this document's bake (#186). The app id, so a
    # reader of moy_alloc's ledger can name what is holding the memory.
    # Released by PaintAppLayer._return_bakes.
    OWNER = "artwork"
    TILE = 32
    UNDO_STEPS = 24
    UNDO_BYTES = 384 * 1024          # the tiles every step holds, together
    _MARKER = 255                    # a flood's region while it is found: no colour
    _FLOOD_STACK = 4096              # the flood's (x, y) scratch, pairs

    def __init__(self, width=GAME_W, height=GAME_H, seed=False):
        self.W = int(width)
        self.H = int(height)
        self.image = Bitmap(self.W, self.H, None, self.OWNER)
        self.wake()
        self.tiles_x = (self.W + self.TILE - 1) // self.TILE
        self.history = []
        self.future = []
        self._act = None              # the mark in hand: {tile: its pixels before}
        self._held = 0                # the bytes it holds
        self._lost = False            # it outgrew UNDO_BYTES: it records nothing more
        self.dirty = None             # [x0, y0, x1, y1) the marks changed
        if seed and self.W * 300 == self.H * 512:
            self.seed_desktop()

    @property
    def action_live(self):
        return self._act is not None

    def load(self, data):
        if data is None or data[0] < 1 or data[1] < 1:
            return False
        if data[0] != self.W or data[1] != self.H:
            self.release()
            self.__init__(data[0], data[1])
        if data[2] is not self.pix:       # else read straight in (ArtworkService.load)
            self.pix[:] = data[2]
        self.history = []
        self.future = []
        self.invalidate()
        return True

    def wake(self):
        """Its pixels, a clean sheet of paper."""
        self.pix = self.image.pix = _mem.buf(self.W * self.H)
        _gfx.ifill(self.pix, self.W, self.H, 0, 0, self.W, self.H, self.PAPER)

    def rest(self):
        """Its pixels given back in place, its drawing saved and its bakes
        gone back first: `wake` or `load` makes them again."""
        pix = self.pix
        self.pix = self.image.pix = None
        if pix is not None:
            _mem.free(pix)

    def forget_undo(self):
        """Its undo and redo let go, in place: the drawing is left, and the
        next open reads it afresh (`load`)."""
        self.history.clear()
        self.future.clear()
        self._act = None
        self._held = 0
        self._lost = False

    def release(self):
        """Give the pixels back: the document is replaced and its bakes went
        back first. Idempotent; the image goes with them."""
        pix = self.pix
        self.pix = None
        self.image = None
        if pix is not None:
            _mem.free(pix)

    def invalidate(self):
        """Every pixel changed: the whole bake goes."""
        _invalidate_bitmap(self.image)
        self.dirty = None

    def take_dirty(self):
        """The rect the marks changed since the last call, (x, y, w, h), or
        None; the next call starts afresh."""
        d = self.dirty
        self.dirty = None
        if d is None:
            return None
        return (d[0], d[1], d[2] - d[0], d[3] - d[1])

    # -- undo by tiles --------------------------------------------------------

    def snapshot(self):
        """A mark begins: what it changes is recorded until `finish`."""
        if self._act is None:
            self._act = {}
            self._held = 0
            self._lost = False

    def finish(self):
        """The mark ends: the tiles it changed are one undo step. A step
        larger than every step may hold together leaves no undo at all, as
        trimming it would."""
        act = self._act
        self._act = None
        if self._lost:
            self._lost = False
            self.history = []
            self.future = []
            return
        if not act:
            return
        self.history.append(tuple(act.items()))
        self.future = []
        self._trim(self.history)

    def _trim(self, steps):
        size = 0
        for st in steps:
            for _t, data in st:
                size += len(data)
        while steps and (len(steps) > self.UNDO_STEPS or size > self.UNDO_BYTES):
            for _t, data in steps.pop(0):
                size -= len(data)

    def _tile_rect(self, t):
        T = self.TILE
        x = (t % self.tiles_x) * T
        y = (t // self.tiles_x) * T
        return x, y, min(T, self.W - x), min(T, self.H - y)

    def _tile(self, t):
        x, y, w, h = self._tile_rect(t)
        out = bytearray(w * h)
        _gfx.icopy(out, w, h, 0, 0, self.pix, self.W, self.H, x, y, w, h, -1, 0)
        return out

    def _put_tile(self, t, data):
        x, y, w, h = self._tile_rect(t)
        _gfx.icopy(self.pix, self.W, self.H, x, y, data, w, h, 0, 0, w, h, -1, 0)
        self._grow(x, y, x + w, y + h)

    def _swap(self, src, dst):
        if not src:
            return False
        step = src.pop()
        back = []
        for t, data in step:
            back.append((t, self._tile(t)))
            self._put_tile(t, data)
        dst.append(tuple(back))
        self._trim(dst)
        return True

    def undo(self):
        return self._swap(self.history, self.future)

    def redo(self):
        return self._swap(self.future, self.history)

    def _grow(self, x0, y0, x1, y1):
        d = self.dirty
        if d is None:
            self.dirty = [x0, y0, x1, y1]
            return
        if x0 < d[0]:
            d[0] = x0
        if y0 < d[1]:
            d[1] = y0
        if x1 > d[2]:
            d[2] = x1
        if y1 > d[3]:
            d[3] = y1

    def _touch(self, x0, y0, x1, y1):
        """Pixels x0..x1, y0..y1 (inclusive) are about to change: the mark in
        hand records the tiles they lie in, and the dirty rect grows. False
        where none of them is on the drawing."""
        if x0 < 0:
            x0 = 0
        if y0 < 0:
            y0 = 0
        if x1 >= self.W:
            x1 = self.W - 1
        if y1 >= self.H:
            y1 = self.H - 1
        if x1 < x0 or y1 < y0:
            return False
        self._grow(x0, y0, x1 + 1, y1 + 1)
        if self._act is not None:
            self._keep(x0 // self.TILE, y0 // self.TILE, x1 // self.TILE, y1 // self.TILE)
        return True

    def _keep(self, tx0, ty0, tx1, ty1):
        """The mark in hand records tiles tx0..tx1 by ty0..ty1 it has not."""
        act = self._act
        tx = self.tiles_x
        ts = None
        for ty in range(ty0, ty1 + 1):
            for t in range(ty * tx + tx0, ty * tx + tx1 + 1):
                if t not in act:
                    if ts is None:
                        ts = []
                    ts.append(t)
        if ts is not None:
            self._hold(ts)

    def _hold(self, ts, frm=-1, to=0):
        """The mark in hand records tiles `ts` as they are (a value `frm` read
        as `to`), into one buffer: an allocation a call, not one a tile."""
        if self._lost:
            return
        n = 0
        for t in ts:
            _x, _y, w, h = self._tile_rect(t)
            n += w * h
        if self._held + n > self.UNDO_BYTES:
            self._lost = True
            self._act.clear()
            return
        self._held += n
        buf = memoryview(bytearray(n))
        act = self._act
        W, H, pix = self.W, self.H, self.pix
        o = 0
        for t in ts:
            x, y, w, h = self._tile_rect(t)
            k = buf[o:o + w * h]
            _gfx.icopy(k, w, h, 0, 0, pix, W, H, x, y, w, h, frm, to)
            act[t] = k
            o += w * h

    def _reach(self, x0, y0, x1, y1, d):
        """A line of dots `d` across, top lefts (x0, y0) to (x1, y1), is about
        to be drawn: the dirty rect grows over it, and the mark in hand records
        the tiles each dot on the drawing lies in, walked as the line steps --
        a long diagonal's undo holds the strip it crossed, never its box."""
        W = self.W
        H = self.H
        lx = x0 if x0 < x1 else x1
        ly = y0 if y0 < y1 else y1
        hx = (x1 if x0 < x1 else x0) + d - 1
        hy = (y1 if y0 < y1 else y0) + d - 1
        if hx < 0 or hy < 0 or lx >= W or ly >= H:
            return
        self._grow(max(0, lx), max(0, ly), min(W, hx + 1), min(H, hy + 1))
        if self._act is None:
            return
        T = self.TILE
        dx = abs(x1 - x0)
        dy = abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        last = -1
        while True:
            ax = x0 if x0 > 0 else 0
            ay = y0 if y0 > 0 else 0
            bx = x0 + d - 1
            by = y0 + d - 1
            if bx >= W:
                bx = W - 1
            if by >= H:
                by = H - 1
            if bx >= ax and by >= ay:
                k = ax // T | (ay // T) << 7 | (bx // T) << 14 | (by // T) << 21
                if k != last:
                    last = k
                    self._keep(ax // T, ay // T, bx // T, by // T)
            if x0 == x1 and y0 == y1:
                return
            e2 = err + err
            if e2 > -dy:
                err -= dy
                x0 += sx
            if e2 < dx:
                err += dx
                y0 += sy

    # -- marks ------------------------------------------------------------------

    def get(self, x, y):
        return self.pix[int(y) * self.W + int(x)]

    def put(self, x, y, color):
        x = int(x)
        y = int(y)
        if x < 0 or y < 0 or x >= self.W or y >= self.H:
            return
        if self._touch(x, y, x, y):
            self.pix[y * self.W + x] = int(color) & 63

    def _span(self, x0, x1, y, c):
        """Row y from x0 to x1 inclusive in colour `c`, clipped; the caller
        has touched it."""
        _gfx.ifill(self.pix, self.W, self.H, x0, y, x1 - x0 + 1, 1, c)

    def stamp(self, x, y, color, d=1, round_=True):
        self.line(x, y, x, y, color, d, round_)

    def line(self, x0, y0, x1, y1, color, d=1, round_=True):
        d = max(1, int(d))
        a = d // 2
        x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
        self._reach(x0 - a, y0 - a, x1 - a, y1 - a, d)
        _gfx.iline(self.pix, self.W, self.H, x0, y0, x1, y1, d, round_, int(color) & 63)

    def box(self, a, b, color, filled=False, d=1):
        x0, x1 = min(a[0], b[0]), max(a[0], b[0])
        y0, y1 = min(a[1], b[1]), max(a[1], b[1])
        d = max(1, int(d))
        if not self._touch(x0, y0, x1, y1):
            return
        c = int(color) & 63
        W, H, pix = self.W, self.H, self.pix
        w = x1 - x0 + 1
        h = y1 - y0 + 1
        if filled or 2 * d >= min(x1 - x0, y1 - y0) + 1:
            _gfx.ifill(pix, W, H, x0, y0, w, h, c)
            return
        _gfx.ifill(pix, W, H, x0, y0, w, d, c)
        _gfx.ifill(pix, W, H, x0, y1 - d + 1, w, d, c)
        _gfx.ifill(pix, W, H, x0, y0 + d, d, h - 2 * d, c)
        _gfx.ifill(pix, W, H, x1 - d + 1, y0 + d, d, h - 2 * d, c)

    def oval(self, a, b, color, filled=False, d=1):
        """The ellipse inscribed in the box from `a` to `b`: filled, or its
        rim `d` pixels thick."""
        x0, x1 = min(a[0], b[0]), max(a[0], b[0])
        y0, y1 = min(a[1], b[1]), max(a[1], b[1])
        if not self._touch(x0, y0, x1, y1):
            return
        c = int(color) & 63
        cx = (x0 + x1 + 1) / 2
        cy = (y0 + y1 + 1) / 2
        rx = (x1 - x0 + 1) / 2
        ry = (y1 - y0 + 1) / 2
        d = max(1, int(d))
        ix = rx - d
        iy = ry - d
        for y in range(y0, y1 + 1):
            t = (y + 0.5 - cy) / ry
            k = 1 - t * t
            if k < 0:
                continue
            half = rx * k ** 0.5
            l = int(cx - half + 0.5)
            r = int(cx + half - 0.5)
            if filled or ix <= 0 or iy <= 0:
                self._span(l, r, y, c)
                continue
            t = (y + 0.5 - cy) / iy
            k = 1 - t * t
            if k <= 0:
                self._span(l, r, y, c)
                continue
            inner = ix * k ** 0.5
            il = int(cx - inner + 0.5)
            ir = int(cx + inner - 0.5)
            self._span(l, max(l, il - 1), y, c)
            self._span(min(r, ir + 1), r, y, c)

    def circle(self, center, edge, color, filled=False, d=1):
        """The circle about `center` through `edge` (the starter garden's)."""
        cx, cy = center
        dx, dy = edge[0] - cx, edge[1] - cy
        r = int((dx * dx + dy * dy) ** 0.5)
        self.oval((cx - r, cy - r), (cx + r, cy + r), color, filled, d)

    def spray(self, x, y, color, d, seed):
        """A puff of dots about (x, y), wider with the size; `seed` is the
        caller's generator state, returned moved on."""
        spread = 2 * d + 2
        if not self._touch(x - spread, y - spread, x + spread, y + spread):
            return seed
        c = int(color) & 63
        W = self.W
        for _i in range(4 + 2 * d):
            seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
            ox = seed % (spread * 2 + 1) - spread
            seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
            oy = seed % (spread * 2 + 1) - spread
            px, py = x + ox, y + oy
            if ox * ox + oy * oy <= spread * spread and 0 <= px < W and 0 <= py < self.H:
                self.pix[py * W + px] = c
        return seed

    def flood(self, x, y, color):
        """The region of (x, y)'s colour around it, in `color`: filled with a
        marker first, so the tiles it reached are recorded as they were (the
        marker read as the old colour), then the marker becomes the colour."""
        old = self.get(x, y)
        color = int(color) & 63
        if old == color:
            return
        W, H, T = self.W, self.H, self.TILE
        tx = self.tiles_x
        marks = bytearray(tx * ((H + T - 1) // T))
        n, x0, y0, x1, y1 = _gfx.iflood(self.pix, W, H, x, y, self._MARKER, marks, T, tx,
                                        bytearray(self._FLOOD_STACK * 4))
        if not n:
            return
        act = self._act
        if act is not None:
            self._hold([t for t in range(len(marks)) if marks[t] and t not in act],
                       self._MARKER, old)
        _gfx.icopy(self.pix, W, H, x0, y0, self.pix, W, H, x0, y0, x1 - x0, y1 - y0,
                   self._MARKER, color)
        self._grow(x0, y0, x1, y1)

    def seed_desktop(self):
        """Editable starter art: a designed retro garden wallpaper, drawn at
        512 x 300 and at twice that on a desk board's 1024 x 600."""
        k = self.W // 512
        W = self.W
        H = self.H
        pix = self.pix

        def s(v):
            return v * k

        bands = ((0, 70, 22), (70, 138, 21), (138, 202, 20), (202, 240, 19))
        for y0, y1, c in bands:
            _gfx.ifill(pix, W, H, 0, s(y0), W, s(y1) - s(y0), c)
        self.circle((s(423), s(70)), (s(463), s(70)), 18, True)
        for x in range(W):
            xs = x // k
            ridge = 186 - abs((xs % 210) - 105) // 3
            top = s(max(145, ridge))
            _gfx.ifill(pix, W, H, x, top, 1, s(220) - top, 23 if xs < 300 else 13)
        for y in range(s(205), s(260)):
            self._span(0, W - 1, y, 22 if (y // k) & 4 else 21)
        for y in range(s(255), self.H):
            self._span(0, W - 1, y, 32 if y // k < 278 else 3)
        self.line(s(102), s(274), s(126), s(128), 28, s(14))
        self.line(s(116), s(185), s(67), s(115), 28, s(8))
        self.line(s(119), s(176), s(180), s(104), 28, s(8))
        self.line(s(105), s(205), s(54), s(176), 33, s(6))
        clusters = ((48, 96, 32), (82, 80, 38), (122, 89, 42),
                    (166, 78, 34), (202, 105, 30), (73, 130, 36),
                    (132, 132, 40), (178, 132, 34))
        shades = (25, 14, 16, 15)
        for i in range(len(clusters)):
            cx, cy, r = clusters[i]
            self.circle((s(cx), s(cy)), (s(cx + r), s(cy)), shades[i & 3], True)
            self.circle((s(cx - r // 3), s(cy - r // 4)),
                        (s(cx - r // 3 + r // 2), s(cy - r // 4)), 7 if i & 1 else 15, True)
        for x in range(260, 500, 12):
            self._span(s(x), s(min(511, x + 7)), s(232 + (x % 5)), 48)
        for i in range(38):
            x = (i * 73 + 41) % 512
            y = 34 + ((i * 47) % 210)
            self.stamp(s(x), s(y), 14 if i % 3 else 7, k, False)
            if i % 5 == 0:
                self.stamp(s(x + 1), s(y), 15, k, False)
        self.dirty = None
