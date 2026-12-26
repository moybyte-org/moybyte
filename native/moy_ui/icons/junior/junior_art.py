"""Editor Junior's pictures (the chunky family, owner's pick 2026-12-01):
geometry in a 48-unit square, rasterised onto a grid of 24 cells a side,
which Junior draws 2 px a cell at 48 px and 1 px a cell for its 24 px marks.
tools/make_icons.py bakes them into `junior.moyjr`, and
runtime/editors/junior_pics.py draws them.

A cell is a MOY64 index (the art uses the cart palette's 16), a ROLE, which
the draw resolves to a colour index each time (the tile's edge and fill, the
theme's ink and dim ink, the touch pad's fill, edge and letter, the accent,
a legend's ink), or clear. A picture is a list of steps:

  ("img", grid)                a grid of cells
  ("spr", who, x, y, s)        the cart's sprite of `who` ("me": the page's
                               thing, "other": the trigger's) at (x, y)
                               units, s px a pixel at 48 px
  ("key", button, cx, cy, ink) the legend of the key the input in use
                               presses `button` with (`ui_draw.game_key`),
                               centred on cell (cx, cy), in `ink`

A button trigger's picture is the control of one input (`ui_draw.INPUTS`):
the touch pad's flat round button and its stick, a gamepad's raised button
and d-pad, a key cap. A press is a finger from below on the control; a hold
is the control pushed, two chevrons the way it goes. The arrow or the
chevrons stand on the side the direction points, the control opposite, so
up and down read apart at a glance.
"""

import math

N = 24                       # cells a side
K = 48.0 / N                 # units a cell
ROLES = ("E", "F", "I", "D", "P", "PE", "PI", "H", "L")
INPUTS = ("keys", "tdeck", "pad", "touch")
DIRS = ("left", "right", "up", "down")

# A 5x7 face for a key cap's letter, and the arrows a keyboard's caps wear.
LETTERS = {
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01111", "10000", "10000", "10000", "10000", "10000", "01111"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01111", "10000", "10000", "10011", "10001", "10001", "01111"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("11111", "00100", "00100", "00100", "00100", "00100", "11111"),
    "J": ("00111", "00001", "00001", "00001", "10001", "10001", "01110"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "Q": ("01110", "10001", "10001", "10001", "10101", "10010", "01101"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "10101", "01010"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
}
ARROWS = {
    "left": ("0001000", "0011000", "0111111", "1111111", "0111111", "0011000", "0001000"),
}


def _turn(rows):
    """`rows` turned a quarter clockwise."""
    h, w = len(rows), len(rows[0])
    return tuple("".join(rows[h - 1 - y][x] for y in range(h)) for x in range(w))


ARROWS["up"] = _turn(ARROWS["left"])
ARROWS["right"] = _turn(ARROWS["up"])
ARROWS["down"] = _turn(ARROWS["right"])
LEGENDS = dict(LETTERS, **ARROWS)


class Px:
    """One picture's steps, its cells drawn a layer at a time."""

    def __init__(self):
        self.steps = []
        self.g = None
        self.layer()

    def layer(self):
        self._flush()
        self.g = [[None] * N for _ in range(N)]

    def _flush(self):
        if self.g is not None and any(c is not None for row in self.g for c in row):
            if self.steps and self.steps[-1][0] == "img":
                # a layer over the last one: one grid, the later cells on top
                last = self.steps[-1][1]
                for j in range(N):
                    for i in range(N):
                        if self.g[j][i] is not None:
                            last[j][i] = self.g[j][i]
            else:
                self.steps.append(("img", self.g))
        self.g = None

    def sprite(self, who, x, y, s):
        self._flush()
        k = int(K)
        self.steps.append(("spr", who, x // k * k, y // k * k, s))
        self.g = [[None] * N for _ in range(N)]

    def key(self, button, cx, cy, ink):
        self._flush()
        self.steps.append(("key", button, cx, cy, ink))
        self.g = [[None] * N for _ in range(N)]

    def done(self):
        self._flush()
        return self.steps

    # -- cells ----------------------------------------------------------------
    def _fill(self, test, c, box=(0, 0, 48, 48)):
        x0, y0, x1, y1 = box
        for j in range(max(0, int(y0 / K) - 1), min(N, int(y1 / K) + 2)):
            py = (j + 0.5) * K
            for i in range(max(0, int(x0 / K) - 1), min(N, int(x1 / K) + 2)):
                if test((i + 0.5) * K, py):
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

    def outline(self, c, diag=True):
        """The clear cells touching the layer's ink, `c`."""
        g = self.g
        nb = ((1, 0), (-1, 0), (0, 1), (0, -1))
        if diag:
            nb += ((1, 1), (1, -1), (-1, 1), (-1, -1))
        add = [(i, j) for j in range(N) for i in range(N) if g[j][i] is None and any(
            0 <= i + dx < N and 0 <= j + dy < N and g[j + dy][i + dx] is not None
            for dx, dy in nb)]
        for i, j in add:
            g[j][i] = c


def cell(u):
    """The cell a unit coordinate falls in."""
    return int(u // K)


# -- shared parts ------------------------------------------------------------------

def finger(P, tx, ty, fx, fy):
    """A finger from (fx, fy), off the picture's edge, its tip pressing on
    (tx, ty): skin, a nail at the tip, a dark outline."""
    P.layer()
    d = math.hypot(fx - tx, fy - ty)
    ux, uy = (fx - tx) / d, (fy - ty) / d
    P.line(tx + ux * 3, ty + uy * 3, fx, fy, 4.5, 15)
    P.line(tx + ux * 4, ty + uy * 4, tx + ux * 7, ty + uy * 7, 1.6, 7)
    P.outline(0, diag=False)


def taps(P, x, y, c="E"):
    """A press's three short lines fanning out from (x, y), up and right of
    it, clear of the control and of the finger from below."""
    for a in (280, 325, 10):
        r = math.radians(a)
        P.line(x + 7 * math.cos(r), y + 7 * math.sin(r), x + 12 * math.cos(r),
               y + 12 * math.sin(r), 1.3, c)


def arrow(P, d, cx, cy, size, c, w=None):
    """A chunky arrow pointing `d`, its middle at (cx, cy)."""
    w = size * 0.42 if w is None else w
    h = size / 2.0
    pts = [(-h, -w / 2), (0, -w / 2), (0, -h), (h, 0), (0, h), (0, w / 2), (-h, w / 2)]
    out = []
    for x, y in pts:
        if d == "right":
            out.append((cx + x, cy + y))
        elif d == "left":
            out.append((cx - x, cy + y))
        elif d == "down":
            out.append((cx - y, cy + x))
        else:
            out.append((cx + y, cy - x))
    P.poly(out, c)


def chevrons(P, d, cx, cy, c, size=9):
    """Two chunky chevrons pointing `d` round (cx, cy): keep going."""
    s = 1 if d in ("right", "down") else -1
    for k in (-size * 0.55, size * 0.55):
        if d in ("left", "right"):
            x = cx + k * s
            P.line(x - size * 0.5 * s, cy - size, x + size * 0.4 * s, cy, 2.2, c)
            P.line(x + size * 0.4 * s, cy, x - size * 0.5 * s, cy + size, 2.2, c)
        else:
            y = cy + k * s
            P.line(cx - size, y - size * 0.5 * s, cx, y + size * 0.4 * s, 2.2, c)
            P.line(cx, y + size * 0.4 * s, cx + size, y - size * 0.5 * s, 2.2, c)


# The controls. Each draws its layer and outline, and its legend's place.

def touch_button(P, cx, cy, r, button):
    """The touch pad's button as it shows while pressed: a flat disc, the
    pad's edge round its fill in the accent, its letter."""
    P.layer()
    P.disc(cx, cy, r, "PE")
    P.disc(cx, cy, r - 3, "H")
    P.outline(0, diag=False)
    P.key(button, cell(cx), cell(cy), "PI")


def pad_button(P, cx, cy, r, button):
    """A gamepad's round button, raised (its side under its top), on the
    pad's body."""
    P.layer()
    P.rrect(0, cy + 2, 48, 48, 8, 5)
    P.rect(4, cy + 10, 14, cy + 14, 0)
    P.rect(7, cy + 7, 11, cy + 17, 0)
    P.outline(0, diag=False)
    P.layer()
    P.disc(cx, cy + 3, r, 13)
    P.disc(cx, cy, r, 6)
    P.outline(0)
    P.key(button, cell(cx), cell(cy), 0)


# A key cap's (top, front, legend) per keyboard: a desk keyboard's light
# caps, the T-Deck's dark ones.
KEYCAP = {"keys": (6, 13, 0), "tdeck": (5, 0, 7)}


def keycap(P, inp, x, y, w, h, button):
    top, front, ink = KEYCAP[inp]
    P.layer()
    P.rrect(x, y, x + w, y + h + 4, 3, front)
    P.rrect(x, y, x + w, y + h, 3, top)
    P.outline(0)
    P.key(button, cell(x + w / 2), cell(y + h / 2), ink)


def stick(P, cx, cy, r, d):
    """The touch pad's stick: its ring, the knob pushed towards `d`."""
    P.layer()
    P.disc(cx, cy, r, "PE")
    P.disc(cx, cy, r - 2.5, "P")
    ox, oy = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1),
              None: (0, 0)}[d]
    P.disc(cx + ox * r * 0.42, cy + oy * r * 0.42, r * 0.5, "H")
    P.outline(0, diag=False)


def dpad(P, cx, cy, s, lit):
    """A d-pad, its arms in `lit` pressed (lit yellow)."""
    P.layer()
    a = s / 3.0
    P.rect(cx - a / 2, cy - s / 2, cx + a / 2, cy + s / 2, 5)
    P.rect(cx - s / 2, cy - a / 2, cx + s / 2, cy + a / 2, 5)
    for d in lit:
        if d == "left":
            P.rect(cx - s / 2, cy - a / 2, cx - a / 2, cy + a / 2, 10)
        elif d == "right":
            P.rect(cx + a / 2, cy - a / 2, cx + s / 2, cy + a / 2, 10)
        elif d == "up":
            P.rect(cx - a / 2, cy - s / 2, cx + a / 2, cy - a / 2, 10)
        else:
            P.rect(cx - a / 2, cy + a / 2, cx + a / 2, cy + s / 2, 10)
    P.disc(cx, cy, a / 3, 0)
    P.outline(0, diag=False)


def control(P, inp, cx, cy, d):
    """Input `inp`'s control for direction `d`, centred on (cx, cy)."""
    if inp == "touch":
        stick(P, cx, cy, 11, d)
    elif inp == "pad":
        dpad(P, cx, cy, 22, (d,))
    else:
        keycap(P, inp, cx - 11, cy - 11, 22, 19, d)


def button_face(P, inp, button):
    """Trigger press:a / press:b: a finger from below on the button."""
    if inp == "touch":
        touch_button(P, 21, 20, 16, button)
    elif inp == "pad":
        pad_button(P, 25, 17, 13, button)
    else:
        keycap(P, inp, 5, 6, 32, 26, button)
    P.layer()
    taps(P, 31, 33)
    finger(P, 31, 33, 40, 50)


# Where a direction's control and its arrow stand: (control, arrow) centres,
# the arrow on the side it points. A press keeps the finger's corner free.
HELD_AT = {"up": ((24, 34), (24, 11)), "down": ((24, 14), (24, 37)),
           "left": ((34, 24), (11, 24)), "right": ((14, 24), (37, 24))}
PRESS_AT = {"up": ((19, 33), (19, 10)), "down": ((19, 14), (17, 37)),
            "left": ((31, 18), (10, 18)), "right": ((14, 18), (37, 18))}


def direction_face(P, inp, d, held):
    """Trigger held:<d> / press:<d>: the control pushed `d`; held, two big
    chevrons the way it goes; pressed, one arrow and a finger tapping it."""
    (cx, cy), (ax, ay) = (HELD_AT if held else PRESS_AT)[d]
    control(P, inp, cx, cy, d)
    P.layer()
    if held:
        chevrons(P, d, ax, ay, "E")
    else:
        arrow(P, d, ax, ay, 18, "E")
    P.outline(0, diag=False)
    if not held:
        tx, ty = cx + 9, cy + 9
        P.layer()
        taps(P, tx, ty)
        finger(P, tx, ty, tx + 9, 52)


def lr_face(P, inp):
    """Trigger held:lr: the control both ways, chevrons each way under it."""
    if inp in ("keys", "tdeck"):
        keycap(P, inp, 1, 5, 21, 20, "left")
        keycap(P, inp, 26, 5, 21, 20, "right")
    elif inp == "touch":
        stick(P, 24, 17, 13, None)
        P.layer()
        arrow(P, "left", 5, 17, 10, "E")
        arrow(P, "right", 43, 17, 10, "E")
        P.outline(0, diag=False)
    else:
        dpad(P, 24, 17, 28, ("left", "right"))
    P.layer()
    chevrons(P, "left", 13, 39, "E", 7)
    chevrons(P, "right", 35, 39, "E", 7)
    P.outline(0, diag=False)


def me(P, x, y, s):
    P.sprite("me", x, y, s)


def pic_always(P):
    P.layer()
    P.ring(24, 24, 15, 21, 11, 300, 230)
    P.poly([(4, 16), (16, 8), (16, 24)], 11)
    P.outline(0)
    P.layer()
    P.disc(24, 24, 11, 7)
    P.line(24, 24, 24, 16, 1.2, 0)
    P.line(24, 24, 30, 26, 1.2, 0)
    P.disc(24, 24, 1.6, 8)
    P.outline(0, diag=False)


def pic_start(P):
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


def pic_bump(P):
    me(P, 0, 14, 3)
    P.sprite("other", 24, 14, 3)
    P.layer()
    P.poly([(24, 8), (27, 18), (36, 14), (30, 23), (36, 32), (27, 28), (24, 38), (21, 28),
            (12, 32), (18, 23), (12, 14), (21, 18)], 10)
    P.disc(24, 23, 3.5, 7)
    P.outline(0, diag=False)


def pic_touching(P):
    me(P, 2, 14, 3)
    P.sprite("other", 22, 14, 3)


def pic_walk(P):
    P.layer()
    P.rect(0, 40, 48, 43, "E")
    for yy in (14, 21, 28):
        P.line(2, yy, 11, yy, 1.1, "I")
    P.disc(13, 38, 3, 6)
    P.disc(8, 39, 2, 6)
    me(P, 16, 16, 3)


def pic_jump(P):
    P.layer()
    P.rect(0, 42, 48, 45, "E")
    for k in range(6):
        t = k / 5.0
        P.disc(4 + 16 * t, 40 - 30 * math.sin(t * math.pi / 2), 1.6, "I")
    me(P, 20, 2, 3)
    P.layer()
    P.line(22, 30, 24, 34, 1, "I")
    P.line(40, 30, 38, 34, 1, "I")


def pic_fall(P):
    P.layer()
    P.rect(0, 44, 48, 47, "E")
    arrow(P, "down", 42, 24, 12, "E")
    P.outline(0, diag=False)
    me(P, 6, 10, 3)


def pic_sfx(P):
    P.layer()
    P.rect(4, 18, 13, 31, 6)
    P.poly([(12, 18), (24, 8), (24, 41), (12, 31)], 6)
    P.rect(4, 18, 7, 31, 13)
    P.outline(0)
    P.layer()
    P.ring(24, 24, 8, 11, "I", 300, 60)
    P.ring(24, 24, 15, 18, "I", 300, 60)
    P.ring(24, 24, 22, 25, "I", 305, 55)


def pic_music(P):
    P.layer()
    P.disc(12, 38, 7, 7, 5.5)
    P.disc(34, 34, 7, 7, 5.5)
    P.rect(16, 10, 20, 38, 7)
    P.rect(38, 6, 42, 34, 7)
    P.poly([(16, 10), (42, 4), (42, 12), (16, 18)], 7)
    P.outline(0)


def pic_gone(P):
    me(P, 4, 12, 3)
    P.layer()
    for cx, cy, r in ((32, 24, 11), (22, 32, 8), (38, 36, 8), (36, 12, 7), (24, 14, 6)):
        P.disc(cx, cy, r, 6)
    for cx, cy, r in ((30, 20, 4), (36, 33, 3)):
        P.disc(cx, cy, r, 7)
    P.outline(5)
    P.layer()
    for x, y in ((8, 4), (42, 42)):
        P.rect(x - 1, y - 3, x + 1, y + 3, 10)
        P.rect(x - 3, y - 1, x + 3, y + 1, 10)


def pic_hide(P):
    me(P, 6, 14, 3)
    P.layer()
    P.rect(22, 2, 48, 6, 4)
    P.poly([(24, 6), (46, 6), (46, 46), (20, 46), (26, 26)], 2)
    for x in (31, 38):
        P.line(x, 8, x - 1, 44, 1, 14)
    P.outline(0, diag=False)


def pic_show(P):
    me(P, 12, 12, 3)
    P.layer()
    for cx, cy, s in ((6, 8, 5), (42, 6, 4), (43, 38, 5), (5, 40, 4)):
        P.poly([(cx, cy - s), (cx + 1.5, cy - 1.5), (cx + s, cy), (cx + 1.5, cy + 1.5),
                (cx, cy + s), (cx - 1.5, cy + 1.5), (cx - s, cy), (cx - 1.5, cy - 1.5)], 10)


def pic_score(P):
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


def pic_next(P):
    P.layer()
    P.rect(4, 4, 26, 46, 4)
    P.rect(8, 8, 26, 46, 0)
    P.poly([(8, 8), (18, 12), (18, 46), (8, 46)], 2)
    P.disc(16, 28, 1.5, 9)
    P.outline(0)
    P.layer()
    arrow(P, "right", 33, 27, 26, 11)
    P.outline(0)


def pic_again(P):
    P.layer()
    P.ring(24, 24, 17, 22, 11, 320, 250)
    P.poly([(30, 0), (40, 6), (30, 14)], 11)
    P.outline(0)
    me(P, 16, 16, 2)


def pic_ground(P):
    P.layer()
    P.rect(2, 26, 46, 46, 4)
    P.rect(2, 26, 46, 31, 11)
    for x in (2, 24):
        P.rect(x, 36, x + 1, 46, 2)
    P.rect(2, 36, 46, 37, 2)
    P.outline(0)
    P.layer()
    P.poly([(24, 2), (27, 11), (36, 8), (30, 15), (36, 22), (27, 20), (24, 28), (21, 20),
            (12, 22), (18, 15), (12, 8), (21, 11)], 10)
    P.disc(24, 15, 3, 7)
    P.outline(0, diag=False)


def pic_home(P):
    for k in range(0, 24, 6):
        P.layer()
        P.rect(24 + k, 18, 27 + k, 20, "I")
        P.rect(24 + k, 42, 27 + k, 44, "I")
        P.rect(24, 18 + k, 26, 21 + k, "I")
        P.rect(45, 18 + k, 47, 21 + k, "I")
    me(P, 0, 2, 3)
    P.layer()
    P.ring(30, 14, 8, 13, 9, 270, 90)
    P.poly([(30, 22), (42, 26), (35, 34)], 9)
    P.outline(0)


def pic_dice(P):
    P.layer()
    P.rrect(6, 6, 42, 42, 7, 7)
    P.outline(0)
    P.layer()
    for cx, cy in ((15, 15), (33, 15), (24, 24), (15, 33), (33, 33)):
        P.disc(cx, cy, 3.5, 8)


def pic_wait(P):
    P.layer()
    P.rect(10, 4, 38, 9, 4)
    P.rect(10, 39, 38, 44, 4)
    P.poly([(13, 9), (35, 9), (26, 24), (35, 39), (13, 39), (22, 24)], 12)
    P.poly([(16, 12), (32, 12), (24, 21)], 15)
    P.poly([(24, 29), (33, 38), (15, 38)], 15)
    P.outline(0)


def pic_repeat(P):
    P.layer()
    P.rrect(2, 34, 18, 46, 3, "I")
    P.rrect(30, 34, 46, 46, 3, "I")
    P.outline(0)
    P.layer()
    P.ring(24, 26, 9, 15, 9, 180, 360)
    P.poly([(2, 24), (18, 24), (10, 33)], 9)
    P.outline(0)


def pic_then(P):
    P.layer()
    arrow(P, "right", 24, 24, 40, "I", w=18)


def pic_plus(P):
    P.layer()
    P.rect(21, 12, 27, 36, "I")
    P.rect(12, 21, 36, 27, "I")


def pic_trash(P):
    P.layer()
    P.rect(19, 3, 29, 7, 8)
    P.rect(8, 7, 40, 12, 8)
    P.poly([(11, 14), (37, 14), (34, 45), (14, 45)], 8)
    for x in (17, 23, 29):
        P.rect(x, 18, x + 2, 41, 2)
    P.outline(0)


def pic_rules(P):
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


def pic_paint(P):
    P.layer()
    P.line(40, 4, 22, 24, 3.2, 4)
    P.poly([(17, 23), (23, 29), (19, 33), (13, 29)], 6)
    P.poly([(13, 29), (19, 33), (12, 42), (6, 42), (6, 36)], 8)
    P.disc(36, 40, 3.5, 8)
    P.poly([(33, 39), (36, 32), (39, 39)], 8)
    P.outline(0)


# Moy at a cell a pixel: the system menu's Moy (runtime/shell/chrome.py's
# "moy") at the size of the starters' 8x8 sprite of him, inside his outline
# (`moy` draws it): the notch, the sheen, two eyes, the smile, the feet.
MOY = ("6ddd..",
       "d7d7..",
       "dddddd",
       "d0dd0d",
       "dd00dd",
       "222222",
       "22..22")


def moy(P, i0, j0):
    """Moy, his top-left inner cell at cell (i0, j0), outlined in black."""
    P.layer()
    for j, row in enumerate(MOY):
        for i, c in enumerate(row):
            if c != ".":
                P.g[j0 + j][i0 + i] = int(c, 16)
    P.outline(0, diag=False)


def pic_level(P):
    """A level's page: sky, ground, a platform, the flag, Moy."""
    P.layer()
    P.rect(2, 4, 46, 44, 12)
    P.rect(2, 34, 46, 44, 4)
    P.rect(2, 32, 46, 36, 11)
    P.rect(24, 20, 40, 24, 8)
    P.rect(34, 8, 36, 32, 7)
    P.poly([(36, 8), (44, 12), (36, 16)], 8)
    P.outline(0)
    moy(P, 4, 9)


def pic_undo(P, redo=False):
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


def pic_leave(P):
    """The way out: a house, its door."""
    P.layer()
    P.poly([(24, 3), (46, 24), (2, 24)], "I")
    P.rect(8, 24, 40, 44, "I")
    P.rect(34, 6, 39, 16, "I")
    P.rect(19, 28, 29, 44, None)


def pic_eye(P):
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


# -- a small tile's: drawn at 24 px, Moy at 16 px of it (a small screen's strips) ------

def small_walk(P):
    P.layer()
    P.rect(0, 40, 48, 43, "E")
    for yy, x in ((12, 0), (20, 4), (28, 0)):
        P.rect(x, yy, 12, yy + 2, "I")
    me(P, 14, 8, 4)


def small_jump(P):
    P.layer()
    P.rect(0, 44, 48, 47, "E")
    for x, y in ((2, 38), (2, 28), (4, 18), (8, 10)):
        P.rect(x, y, x + 4, y + 4, "I")
    P.rect(22, 34, 24, 40, "I")
    P.rect(38, 34, 40, 40, "I")
    me(P, 16, 0, 4)


def small_fall(P):
    P.layer()
    P.rect(0, 44, 48, 47, "E")
    arrow(P, "down", 41, 22, 14, "E")
    P.outline(0, diag=False)
    me(P, 0, 8, 4)


def small_gone(P):
    me(P, 0, 6, 4)
    P.layer()
    for cx, cy, r in ((37, 28, 9), (28, 38, 6), (42, 14, 6)):
        P.disc(cx, cy, r, 6)
    P.disc(36, 26, 3, 7)
    P.outline(5)


def small_hide(P):
    me(P, 0, 12, 4)
    P.layer()
    P.rect(24, 2, 48, 6, 4)
    P.poly([(28, 6), (46, 6), (46, 46), (24, 46), (30, 26)], 2)
    P.line(38, 8, 37, 44, 1, 14)
    P.outline(0, diag=False)


def small_show(P):
    me(P, 8, 8, 4)
    P.layer()
    for cx, cy in ((5, 7), (43, 5), (43, 41), (5, 43)):
        P.rect(cx - 1, cy - 5, cx + 1, cy + 5, 10)
        P.rect(cx - 5, cy - 1, cx + 5, cy + 1, 10)


def small_home(P):
    P.layer()
    for k in range(0, 24, 8):
        P.rect(22 + k, 44, 26 + k, 46, "I")
        P.rect(44, 22 + k, 46, 26 + k, "I")
    arrow(P, "down", 40, 10, 16, 9)
    P.outline(0)
    me(P, 0, 6, 4)


def small_again(P):
    P.layer()
    P.ring(24, 24, 19, 23.5, 11, 320, 250)
    P.poly([(30, 0), (42, 6), (30, 14)], 11)
    P.outline(0)
    me(P, 8, 10, 4)


def small_hand(P):
    """Moy's hand, pointing up and left, in the caller's ink."""
    P.layer()
    P.rect(12, 4, 18, 26, "I")
    P.rect(18, 16, 24, 26, "I")
    P.rect(24, 18, 30, 28, "I")
    P.rrect(10, 22, 34, 42, 6, "I")
    P.poly([(4, 22), (8, 20), (14, 28), (14, 36)], "I")
    P.outline(0)


def small_eye(P):
    """An open eye."""
    P.layer()
    P.poly([(2, 24), (12, 12), (24, 8), (36, 12), (46, 24), (36, 36), (24, 40), (12, 36)], "I")
    P.poly([(8, 24), (15, 16), (24, 13), (33, 16), (40, 24), (33, 32), (24, 35), (15, 32)], 7)
    P.disc(24, 24, 9, 12)
    P.disc(24, 24, 4, 0)


# A picture of these names drawn at 24 px is this one: "<name>@".
SMALL = {"walk": small_walk, "jump": small_jump, "fall": small_fall, "gone": small_gone,
         "hide": small_hide, "show": small_show, "home": small_home, "again": small_again,
         "hand": small_hand, "eye": small_eye}

PLAIN = {
    "always": pic_always, "start": pic_start, "bump": pic_bump, "touch": pic_touching,
    "walk": pic_walk, "jump": pic_jump, "fall": pic_fall, "sfx": pic_sfx, "music": pic_music,
    "gone": pic_gone, "hide": pic_hide, "show": pic_show, "score": pic_score,
    "next": pic_next, "again": pic_again, "then": pic_then, "plus": pic_plus,
    "wait": pic_wait, "repeat": pic_repeat, "ground": pic_ground, "home": pic_home,
    "dice": pic_dice,
    "trash": pic_trash, "rules": pic_rules, "paint": pic_paint, "level": pic_level,
    "undo": pic_undo, "redo": lambda P: pic_undo(P, True), "eye": pic_eye,
    "leave": pic_leave,
}


def pictures():
    """{name: steps}: every plain picture by its name, and each button
    trigger's per input as `<trigger>/<input>`; a small tile's own
    `<name>@`."""
    out = {}
    for name, fn in list(PLAIN.items()) + [(n + "@", f) for n, f in SMALL.items()]:
        P = Px()
        fn(P)
        out[name] = P.done()
    for inp in INPUTS:
        for b in ("a", "b"):
            P = Px()
            button_face(P, inp, b)
            out["press:%s/%s" % (b, inp)] = P.done()
        P = Px()
        lr_face(P, inp)
        out["held:lr/%s" % inp] = P.done()
        for d in DIRS:
            # no trigger offers a press of left or right (junior_rules.triggers)
            for held in (True, False) if d in ("up", "down") else (True,):
                P = Px()
                direction_face(P, inp, d, held)
                out["%s:%s/%s" % ("held" if held else "press", d, inp)] = P.done()
    return out


def legend_rows(name):
    """Legend `name`'s rows of "0"/"1"."""
    return LEGENDS[name]
