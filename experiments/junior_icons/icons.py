"""Editor Junior's tile pictures, redesigned (the 2026-12-01 icon pass):
each picture is geometry in a 48-unit square, rasterised to a pixel grid of
the cart palette's 16 colours (and a few theme roles), drawn by the canvas's
own `spr` (the path the pixel icon set and Moy take), with the cart's
sprites drawn between its layers by `sspr` (Junior's `_sprite`).

Two families come out of one geometry:
  chunky   the grid 24 cells a side, each cell 2 px: an 8-bit item's look
  sticker  the grid 48 cells a side, 1 px each, and a light rim outside the
           dark outline: a sticker's look

A colour is a palette index (0-15) or a role resolved when the picture is
built: E the tile's edge, F the tile's fill, I the theme's ink, D its dim
ink, P/PE/PI the touch pad's cap (its fill, edge and letter: surface_alt,
border, ink), H the theme's accent.
"""

import math

from editors_sheet import _SheetSprite

KEY = 255                    # the clear pixel of every picture

# A 5x7 face for the letters a key cap carries.
FONT = {
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "W": ("10001", "10001", "10001", "10101", "10101", "10101", "01010"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "+": ("00000", "00100", "00100", "11111", "00100", "00100", "00000"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
}


class Px:
    """One picture's layers on an n-cell grid over the 48-unit square."""

    def __init__(self, n, sticker=False):
        self.n = n
        self.k = 48.0 / n
        self.sticker = sticker
        self.ops = []
        self.g = None
        self.layer()

    # -- layers ---------------------------------------------------------------
    def layer(self):
        self._flush()
        self.g = [[None] * self.n for _ in range(self.n)]

    def _flush(self):
        if self.g is not None and any(c is not None for row in self.g for c in row):
            self.ops.append(("img", self.g))
        self.g = None

    def sprite(self, tag, x, y, s):
        """Cart sprite `tag` (8x8) at (x, y) units, s px a pixel."""
        self._flush()
        k = 48 // self.n
        self.ops.append(("spr", tag, x // k * k, y // k * k, s))
        self.g = [[None] * self.n for _ in range(self.n)]

    def done(self):
        self._flush()
        return self.ops

    # -- cells ----------------------------------------------------------------
    def _fill(self, test, c, box=(0, 0, 48, 48)):
        n, k = self.n, self.k
        x0, y0, x1, y1 = box
        for j in range(max(0, int(y0 / k) - 1), min(n, int(y1 / k) + 2)):
            py = (j + 0.5) * k
            for i in range(max(0, int(x0 / k) - 1), min(n, int(x1 / k) + 2)):
                px = (i + 0.5) * k
                if test(px, py):
                    self.g[j][i] = c

    def rect(self, x0, y0, x1, y1, c):
        self._fill(lambda x, y: x0 <= x < x1 and y0 <= y < y1, c, (x0, y0, x1, y1))

    def rrect(self, x0, y0, x1, y1, r, c):
        def t(x, y):
            if not (x0 <= x < x1 and y0 <= y < y1):
                return False
            cx = min(max(x, x0 + r), x1 - r)
            cy = min(max(y, y0 + r), y1 - r)
            return (x - cx) ** 2 + (y - cy) ** 2 <= r * r
        self._fill(t, c, (x0, y0, x1, y1))

    def disc(self, cx, cy, r, c, ry=None):
        ry = r if ry is None else ry
        self._fill(lambda x, y: ((x - cx) / r) ** 2 + ((y - cy) / ry) ** 2 <= 1.0, c,
                   (cx - r, cy - ry, cx + r, cy + ry))

    def ring(self, cx, cy, r0, r1, c, a0=None, a1=None):
        def t(x, y):
            d = math.hypot(x - cx, y - cy)
            if not (r0 <= d <= r1):
                return False
            if a0 is None:
                return True
            a = math.degrees(math.atan2(y - cy, x - cx)) % 360
            return (a - a0) % 360 <= (a1 - a0) % 360
        self._fill(t, c, (cx - r1, cy - r1, cx + r1, cy + r1))

    def line(self, x0, y0, x1, y1, r, c):
        dx, dy = x1 - x0, y1 - y0
        ll = dx * dx + dy * dy or 1

        def t(x, y):
            u = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / ll))
            return (x - x0 - u * dx) ** 2 + (y - y0 - u * dy) ** 2 <= r * r
        self._fill(t, c, (min(x0, x1) - r, min(y0, y1) - r, max(x0, x1) + r, max(y0, y1) + r))

    def poly(self, pts, c):
        def t(x, y):
            inside = False
            m = len(pts)
            for a in range(m):
                (xa, ya), (xb, yb) = pts[a], pts[(a + 1) % m]
                if (ya > y) != (yb > y) and x < (xb - xa) * (y - ya) / (yb - ya) + xa:
                    inside = not inside
            return inside
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        self._fill(t, c, (min(xs), min(ys), max(xs), max(ys)))

    def text(self, s, x, y, c, unit=2):
        """Letters of FONT, their top left at (x, y), each dot `unit` units."""
        for ch in s:
            rows = FONT[ch]
            for j, row in enumerate(rows):
                for i, b in enumerate(row):
                    if b == "1":
                        self.rect(x + i * unit, y + j * unit, x + (i + 1) * unit,
                                  y + (j + 1) * unit, c)
            x += 6 * unit

    def dither(self, c):
        """Every other filled cell `c`: a picture half there (hide)."""
        for j in range(self.n):
            for i in range(self.n):
                if (i + j) & 1:
                    self.g[j][i] = c

    def outline(self, c, diag=True):
        """The clear cells touching the layer's ink, `c`; a sticker's light
        rim outside that."""
        self._ring(c, diag)
        if self.sticker:
            self._ring(7, diag)

    def _ring(self, c, diag):
        n, g = self.n, self.g
        add = []
        nb = ((1, 0), (-1, 0), (0, 1), (0, -1))
        if diag:
            nb += ((1, 1), (1, -1), (-1, 1), (-1, -1))
        for j in range(n):
            for i in range(n):
                if g[j][i] is not None:
                    continue
                for dx, dy in nb:
                    a, b = i + dx, j + dy
                    if 0 <= a < n and 0 <= b < n and g[b][a] is not None:
                        add.append((i, j))
                        break
        for i, j in add:
            g[j][i] = c


# -- shared parts --------------------------------------------------------------------

def finger(P, tx, ty):
    """A pointing finger coming from the top right, its tip on (tx, ty)."""
    P.layer()
    P.disc(tx + 12, ty - 15, 6.5, 15)
    P.line(tx + 1, ty - 1, tx + 8, ty - 11, 3.5, 15)
    P.line(tx + 1, ty - 1, tx + 3, ty - 4, 1.5, 7)
    P.outline(0, diag=False)


def press_lines(P, x, y, c=10):
    """A tap's lines fanning out above-left of (x, y)."""
    for ax, ay, bx, by in ((-5, 0, -11, 0), (-4, -4, -9, -9), (0, -5, 0, -11)):
        P.line(x + ax, y + ay, x + bx, y + by, 1.3, c)


def arrow(P, d, cx, cy, size, c, w=None):
    """A chunky arrow pointing `d` (left right up down), its middle at (cx, cy)."""
    w = size * 0.42 if w is None else w
    h = size / 2.0
    pts = [(-h, -w / 2), (0, -w / 2), (0, -h), (h, 0), (0, h), (0, w / 2), (-h, w / 2)]
    rot = {"right": (1, 0), "left": (-1, 0), "down": (0, 1), "up": (0, -1)}[d]
    out = []
    for x, y in pts:
        if rot == (1, 0):
            out.append((cx + x, cy + y))
        elif rot == (-1, 0):
            out.append((cx - x, cy + y))
        elif rot == (0, 1):
            out.append((cx - y, cy + x))
        else:
            out.append((cx + y, cy - x))
    P.poly(out, c)


def burst(P, cx, cy, r, c):
    """A small pop: one press."""
    pts = []
    for k in range(16):
        a = math.radians(k * 22.5 - 90)
        rr = r if k % 2 == 0 else r * 0.45
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    P.poly(pts, c)


def chevrons(P, d, cx, cy, c):
    """Two chevrons pointing `d`: it keeps going while held."""
    for k in (-5, 4):
        if d in ("left", "right"):
            s = 1 if d == "right" else -1
            x = cx + k * s
            P.line(x - 4 * s, cy - 5, x + 1 * s, cy, 1.6, c)
            P.line(x + 1 * s, cy, x - 4 * s, cy + 5, 1.6, c)
        else:
            s = 1 if d == "down" else -1
            y = cy + k * s
            P.line(cx - 5, y - 4 * s, cx, y + 1 * s, 1.6, c)
            P.line(cx, y + 1 * s, cx + 5, y - 4 * s, 1.6, c)


def touch_cap(P, cx, cy, r, letter, down=False):
    """The touch pad's button: a disc in its fill, its edge, its letter."""
    P.layer()
    P.disc(cx, cy, r, "PE")
    P.disc(cx, cy, r - 3, "P")
    P.text(letter, cx - 5, cy - 7, "PI")
    P.outline(0, diag=False)


def pad_cap(P, cx, cy, r, letter, top, side):
    """A gamepad's round button, raised: its side under its top."""
    P.layer()
    P.disc(cx, cy + 3, r, side)
    P.disc(cx, cy, r, top)
    P.text(letter, cx - 5, cy - 7, 7)
    P.outline(0)


def keycap(P, x, y, w, h, top, front, ink, letter=None, d=None):
    """A key cap: its top over its front, a letter or an arrow on it."""
    P.layer()
    P.rrect(x, y, x + w, y + h + 4, 3, front)
    P.rrect(x, y, x + w, y + h, 3, top)
    if letter is not None:
        P.text(letter, x + (w - 10) / 2, y + (h - 14) / 2, ink)
    if d is not None:
        arrow(P, d, x + w / 2, y + h / 2, min(w, h) - 8, ink)
    P.outline(0)


def dpad(P, cx, cy, s, lit, c=5, hi=10):
    """A d-pad, its arms `lit` pressed."""
    P.layer()
    a = s / 3.0
    P.rect(cx - a / 2, cy - s / 2, cx + a / 2, cy + s / 2, c)
    P.rect(cx - s / 2, cy - a / 2, cx + s / 2, cy + a / 2, c)
    for d in lit:
        if d == "left":
            P.rect(cx - s / 2, cy - a / 2, cx - a / 2, cy + a / 2, hi)
        if d == "right":
            P.rect(cx + a / 2, cy - a / 2, cx + s / 2, cy + a / 2, hi)
        if d == "up":
            P.rect(cx - a / 2, cy - s / 2, cx + a / 2, cy - a / 2, hi)
        if d == "down":
            P.rect(cx - a / 2, cy + a / 2, cx + a / 2, cy + s / 2, hi)
    P.disc(cx, cy, a / 3, 0)
    P.outline(0, diag=False)


def stick(P, cx, cy, r, d):
    """The touch pad's stick: its ring, the knob pushed towards `d`."""
    P.layer()
    P.disc(cx, cy, r, "PE")
    P.disc(cx, cy, r - 2.5, "P")
    ox, oy = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1),
              None: (0, 0)}[d]
    P.disc(cx + ox * r * 0.45, cy + oy * r * 0.45, r * 0.5, "H")
    P.outline(0, diag=False)


# The faces of the cart's buttons per input (ui_draw.INPUTS): the key each
# input presses A, B and the directions with.
KEYCAP = {"keys": (6, 13, 0), "tdeck": (5, 0, 7)}   # (top, front, letter)
KEY_OF = {"keys": {"a": "Z", "b": "X"}, "tdeck": {"a": "L", "b": "K",
                                                  "left": "A", "right": "D",
                                                  "up": "W", "down": "S"}}
PAD_CAP = {"a": (8, 2), "b": (12, 1)}


def button_face(P, inp, btn):
    """Trigger `press:a` / `press:b` on input `inp`: a finger on that button."""
    letter = btn.upper()
    if inp == "touch":
        touch_cap(P, 20, 28, 16, letter, down=True)
        P.layer()
        press_lines(P, 31, 15)
        finger(P, 33, 17)
    elif inp == "pad":
        P.layer()
        P.rrect(0, 30, 48, 48, 8, 5)                     # the controller under it
        P.rect(4, 37, 14, 41, 0)
        P.rect(7, 34, 11, 44, 0)
        P.outline(0, diag=False)
        top, side = PAD_CAP[btn]
        pad_cap(P, 26, 28, 12, letter, top, side)
        P.layer()
        press_lines(P, 35, 16)
        finger(P, 37, 18)
    else:
        top, front, ink = KEYCAP[inp]
        keycap(P, 4, 16, 30, 26, top, front, ink, letter=KEY_OF[inp][btn])
        P.layer()
        press_lines(P, 31, 15)
        finger(P, 33, 17)


def direction_face(P, inp, dirs, held):
    """Trigger held:/press: a direction (or left and right) on input `inp`:
    the stick, the d-pad or the keys, an arrow the way it goes; chevrons
    while held, the finger's tap when pressed."""
    one = dirs[0] if len(dirs) == 1 else None
    side = held and one in ("up", "down")         # chevrons beside it, not under
    cx = 19 if side else 24
    if inp == "touch":
        stick(P, cx, 24, 14, one)
        P.layer()
        for d in dirs:
            pos = {"left": (6, 24), "right": (42, 24), "up": (cx, 5), "down": (cx, 43)}[d]
            arrow(P, d, pos[0], pos[1], 12, "E")
        P.outline(0, diag=False)
    elif inp == "pad":
        dpad(P, cx, 22 if not side else 24, 36, dirs)
    elif inp in ("keys", "tdeck"):
        top, front, ink = KEYCAP[inp]
        if one is None:
            two = (dict(d="left"), dict(d="right")) if inp == "keys" else \
                (dict(letter="A"), dict(letter="D"))
            keycap(P, 1, 10, 21, 22, top, front, ink, **two[0])
            keycap(P, 26, 10, 21, 22, top, front, ink, **two[1])
        else:
            face = dict(d=one) if inp == "keys" else dict(letter=KEY_OF["tdeck"][one])
            keycap(P, cx - 15, 8, 30, 28, top, front, ink, **face)
    P.layer()
    if held:
        if one is None:
            chevrons(P, "left", 12, 43, "E")
            chevrons(P, "right", 36, 43, "E")
        elif side:
            chevrons(P, one, 42, 24, "E")
        else:
            chevrons(P, one, 24, 43, "E")
    else:
        press_lines(P, 33, 13)
        finger(P, 35, 15)


def me(P, x, y, s, ctx):
    P.sprite(ctx.get("me", "moy"), x, y, s)


def pic_always(P, ctx):
    P.layer()
    P.ring(24, 24, 15, 21, 11, 300, 230)                 # the loop, its arrowhead at 230
    P.poly([(4, 16), (16, 8), (16, 24)], 11)
    P.outline(0)
    P.layer()
    P.disc(24, 24, 11, 7)
    P.line(24, 24, 24, 16, 1.2, 0)
    P.line(24, 24, 30, 26, 1.2, 0)
    P.disc(24, 24, 1.6, 8)
    P.outline(0, diag=False)


def pic_start(P, ctx):
    P.layer()
    P.rrect(15, 2, 33, 44, 5, 5)
    P.rect(22, 44, 26, 48, 5)
    P.disc(24, 11, 5, 2)
    P.disc(24, 23, 5, 4)
    P.disc(24, 35, 6, 11)
    P.disc(22, 33, 2, 7)
    P.outline(0)
    P.layer()
    for a in (200, 240, 300, 340):
        r = math.radians(a)
        P.line(24 + 11 * math.cos(r) * 1.4, 35 + 9 * math.sin(r), 24 + 17 * math.cos(r) * 1.3,
               35 + 13 * math.sin(r), 1.1, 11)


def pic_bump(P, ctx, other):
    me(P, 0, 14, 3, ctx)
    P.sprite(other, 24, 14, 3)
    P.layer()
    P.poly([(24, 8), (27, 18), (36, 14), (30, 23), (36, 32), (27, 28), (24, 38), (21, 28),
            (12, 32), (18, 23), (12, 14), (21, 18)], 10)
    P.disc(24, 23, 3.5, 7)
    P.outline(0, diag=False)


def pic_touching(P, ctx, other):
    me(P, 2, 14, 3, ctx)
    P.sprite(other, 22, 14, 3)


def pic_walk(P, ctx):
    P.layer()
    P.rect(0, 40, 48, 43, "E")
    for yy in (14, 21, 28):
        P.line(2, yy, 11, yy, 1.1, "I")
    P.disc(13, 38, 3, 6)
    P.disc(8, 39, 2, 6)
    me(P, 16, 16, 3, ctx)


def pic_jump(P, ctx):
    P.layer()
    P.rect(0, 42, 48, 45, "E")
    for k in range(6):
        t = k / 5.0
        x = 4 + 16 * t
        y = 40 - 30 * math.sin(t * math.pi / 2)
        P.disc(x, y, 1.6, "I")
    me(P, 20, 2, 3, ctx)
    P.layer()
    P.line(22, 30, 24, 34, 1, "I")
    P.line(40, 30, 38, 34, 1, "I")


def pic_fall(P, ctx):
    P.layer()
    P.rect(0, 44, 48, 47, "E")
    arrow(P, "down", 42, 24, 12, "E")
    P.outline(0, diag=False)
    me(P, 6, 10, 3, ctx)


def pic_sfx(P, ctx):
    P.layer()
    P.rect(4, 18, 13, 31, 6)
    P.poly([(12, 18), (24, 8), (24, 41), (12, 31)], 6)
    P.rect(4, 18, 7, 31, 13)
    P.outline(0)
    P.layer()
    P.ring(24, 24, 8, 11, 14, 300, 60)
    P.ring(24, 24, 15, 18, 14, 300, 60)
    P.ring(24, 24, 22, 25, 14, 305, 55)


def pic_music(P, ctx):
    P.layer()
    P.disc(12, 38, 7, 7, 5.5)
    P.disc(34, 34, 7, 7, 5.5)
    P.rect(16, 10, 20, 38, 7)
    P.rect(38, 6, 42, 34, 7)
    P.poly([(16, 10), (42, 4), (42, 12), (16, 18)], 7)
    P.outline(0)


def pic_gone(P, ctx):
    me(P, 4, 12, 3, ctx)
    P.layer()
    for cx, cy, r in ((32, 24, 11), (22, 32, 8), (38, 36, 8), (36, 12, 7), (24, 14, 6)):
        P.disc(cx, cy, r, 6)
    for cx, cy, r in ((30, 20, 4), (36, 33, 3)):
        P.disc(cx, cy, r, 7)
    P.outline(5)
    P.layer()
    P.text("+", 6, 0, 10, 1)
    P.text("+", 40, 40, 10, 1)


def pic_hide(P, ctx):
    me(P, 6, 14, 3, ctx)
    P.layer()
    P.rect(22, 2, 48, 6, 4)                              # the rail
    P.poly([(24, 6), (46, 6), (46, 46), (20, 46), (26, 26)], 2)
    for x in (31, 38):
        P.line(x, 8, x - 1, 44, 1, 14)
    P.outline(0, diag=False)


def pic_show(P, ctx):
    me(P, 12, 12, 3, ctx)
    P.layer()
    for cx, cy, s in ((6, 8, 5), (42, 6, 4), (43, 38, 5), (5, 40, 4)):
        P.poly([(cx, cy - s), (cx + 1.5, cy - 1.5), (cx + s, cy), (cx + 1.5, cy + 1.5),
                (cx, cy + s), (cx - 1.5, cy + 1.5), (cx - s, cy), (cx - 1.5, cy - 1.5)], 10)


def pic_score(P, ctx):
    P.layer()
    P.disc(20, 22, 15, 9)
    P.disc(20, 22, 11, 10)
    P.rect(18, 14, 22, 30, 9)
    P.disc(15, 16, 2.5, 7)
    P.outline(0)
    P.layer()
    P.disc(36, 36, 10, 11)
    P.rect(34, 30, 38, 42, 7)
    P.rect(30, 34, 42, 38, 7)
    P.outline(0)


def pic_next(P, ctx):
    P.layer()
    P.rect(4, 4, 26, 46, 4)
    P.rect(8, 8, 26, 46, 0)
    P.poly([(8, 8), (18, 12), (18, 46), (8, 46)], 2)     # the door, swung open
    P.disc(16, 28, 1.5, 9)
    P.outline(0)
    P.layer()
    arrow(P, "right", 33, 27, 26, 11)
    P.outline(0)


def pic_again(P, ctx):
    P.layer()
    P.ring(24, 24, 17, 22, 11, 320, 250)
    P.poly([(30, 0), (40, 6), (30, 14)], 11)
    P.outline(0)
    me(P, 16, 16, 2, ctx)


def pic_then(P, ctx):
    P.layer()
    arrow(P, "right", 24, 24, 40, "D", w=18)


def pic_plus(P, ctx):
    P.layer()
    P.rect(21, 12, 27, 36, "D")
    P.rect(12, 21, 36, 27, "D")


def pic_trash(P, ctx):
    P.layer()
    P.rect(19, 3, 29, 7, 8)
    P.rect(8, 7, 40, 12, 8)
    P.poly([(11, 14), (37, 14), (34, 45), (14, 45)], 8)
    for x in (17, 23, 29):
        P.rect(x, 18, x + 2, 41, 2)
    P.outline(0)


def pic_rules(P, ctx):
    """The rail's Rules: two strips, a when tile, an arrow, a do tile."""
    for y, a, b in ((4, 10, 12), (26, 10, 11)):
        P.layer()
        P.rrect(1, y, 19, y + 18, 4, a)
        P.rrect(29, y, 47, y + 18, 4, b)
        P.outline(0, diag=False)
        P.layer()
        arrow(P, "right", 24, y + 9, 9, "I", w=4)
    P.layer()
    P.disc(10, 13, 4, 7)
    arrow(P, "up", 38, 13, 11, 7, w=4)
    P.disc(10, 35, 4, 7)
    arrow(P, "right", 38, 35, 11, 7, w=4)


def pic_paint(P, ctx):
    P.layer()
    P.line(40, 4, 22, 24, 3.2, 4)
    P.poly([(17, 23), (23, 29), (19, 33), (13, 29)], 6)
    P.poly([(13, 29), (19, 33), (12, 42), (6, 42), (6, 36)], 8)
    P.disc(36, 40, 3.5, 8)
    P.poly([(33, 39), (36, 32), (39, 39)], 8)
    P.outline(0)


def pic_level(P, ctx):
    """A level's page: sky, ground, a platform, the flag."""
    P.layer()
    P.rect(2, 4, 46, 44, 12)
    P.rect(2, 34, 46, 44, 4)
    P.rect(2, 32, 46, 36, 11)
    P.rect(24, 20, 40, 24, 8)
    P.rect(34, 8, 36, 32, 7)
    P.poly([(36, 8), (44, 12), (36, 16)], 8)
    P.rect(8, 26, 14, 32, 13)
    P.rect(9, 27, 10, 29, 7)
    P.rect(12, 27, 13, 29, 7)
    P.outline(0)


def pic_tunes(P, ctx):
    pic_music(P, ctx)


def pic_undo(P, ctx, redo=False):
    """A U-turn arrow: back (undo) or on again (redo)."""
    def mx(x):
        return 48 - x if redo else x
    P.layer()
    P.ring(mx(28), 27, 7, 14, "I", 90 if redo else 270, 270 if redo else 90)
    a, b = sorted((mx(16), mx(28)))
    P.rect(a, 13, b + 1, 20, "I")
    a, b = sorted((mx(8), mx(28)))
    P.rect(a, 34, b + 1, 41, "I")
    arrow(P, "right" if redo else "left", mx(11), 16.5, 22, "I", w=7)


def pic_eye(P, ctx):
    P.layer()
    P.line(30, 30, 43, 43, 3.5, 4)
    P.outline(0)
    P.layer()
    P.disc(20, 20, 17, 6)
    P.disc(20, 20, 13, 7)
    P.disc(20, 20, 11, 6)
    P.disc(20, 20, 6.5, 12)
    P.disc(20, 20, 3.2, 0)
    P.disc(18, 18, 1.5, 7)
    P.outline(0)


PICTURES = {
    "always": pic_always, "start": pic_start, "walk": pic_walk, "jump": pic_jump,
    "fall": pic_fall, "sfx": pic_sfx, "music": pic_music, "gone": pic_gone, "hide": pic_hide,
    "show": pic_show, "score": pic_score, "next": pic_next, "again": pic_again,
    "then": pic_then, "plus": pic_plus, "trash": pic_trash, "rules": pic_rules,
    "paint": pic_paint, "map": pic_level, "level": pic_level, "tunes": pic_tunes,
    "undo": pic_undo, "redo": lambda P, c: pic_undo(P, c, True), "eye": pic_eye,
}


def build(family, name, ctx):
    """Picture `name`'s ops for `family` ("chunky", "sticker") in context
    `ctx` (input, me, other): [("img", grid) | ("spr", tag, x, y, s)]."""
    n = 24 if family == "chunky" else 48
    P = Px(n, sticker=family == "sticker")
    kind, _c, arg = name.partition(":")
    inp = ctx.get("input", "touch")
    if kind == "press" and arg in ("a", "b"):
        button_face(P, inp, arg)
    elif kind in ("press", "held") and arg in ("left", "right", "up", "down"):
        direction_face(P, inp, [arg], kind == "held")
    elif name == "held:lr":
        direction_face(P, inp, ["left", "right"], True)
    elif kind == "bump":
        pic_bump(P, ctx, arg)
    elif kind == "touch":
        pic_touching(P, ctx, arg)
    else:
        PICTURES[name](P, ctx)
    return P.done()


def sprite_of(grid, n, resolve):
    """The grid as a keyed sprite of its MOY64 cells, each cell 1 px, and
    the runs (i, j, length, ink) of its cells in a theme role's ink (64 and
    up), which `spr` cannot carry: a build draws those as a mask in the
    role's ink (`iconsets.junior`'s path)."""
    pix = []
    runs = []
    for j, row in enumerate(grid):
        run = None
        for i, c in enumerate(row):
            v = KEY if c is None else resolve(c)
            if v != KEY and v >= 64:
                if run is not None and run[3] == v and run[0] + run[2] == i:
                    run[2] += 1
                else:
                    run = [i, j, 1, v]
                    runs.append(run)
                v = KEY
            pix.append(v)
    return _SheetSprite(n, n, pix, KEY), runs
