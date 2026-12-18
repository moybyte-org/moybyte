#!/usr/bin/env python3
"""Moy Island pixel characters: one parametric rig, seven Moys, three sizes.

Every frame is a pose description (a dict of rig parameters, `pose()`), and
each size is a renderer of that description:

  close  32x32 body grid (the canonical 16x16 body doubled): the master,
         with pupils that look, brows and the full mouth set
  wide   16x16, the canonical body of chrome.py's "moy" sprite
  far    8x8, silhouette, body colour and one accessory cue

`python3 pixel_rig.py` writes the indexed MOY64 sheets, `sheets.json` and the
RGB review sheets into `pixel/`. `build()` returns the same in memory.
"""

from __future__ import annotations

import json
import pathlib
from typing import Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw

HERE = pathlib.Path(__file__).resolve().parent
OUT_DIR = HERE / "pixel"

# The exact bytes of device/device_canvas.py's MOY64_RGB.
MOY64_HEX = (
    "0000001d2b537e2553008751ab52365f574fc2c3c7fff1e8"
    "ff004dffa300ffec2700e43629adff83769cff77a8ffccaa"
    "e6a1a1e6b9a1e6d2a1aee6a1a1e6d1a1d1e6a1b4e6b7a1e6"
    "d8a1e6e6a1cae6a1b1a1e6e68c6b4da88d7966502eccbf9f"
    "50734757382b857a6d9e936ae0582de0992dd2e02d30e02d"
    "2de08a2de0e02d8ae0512de0a72de0e02dc4e02d7871e02d"
    "dae1f2afb6c7828899585d6be6dcd38c857e393d47292929"
    "662e2e66492e2e66552e55662e3e66402e66662e60662e45"
)
_B = bytes.fromhex(MOY64_HEX)
MOY64_RGB = [(_B[i * 3], _B[i * 3 + 1], _B[i * 3 + 2]) for i in range(64)]
TRANSPARENT = 64          # the sheets' transparent index (slot 64, magenta key)
FPS = 12
CHARACTERS = ("moy", "zip", "chill", "doodle", "boom", "grim", "cog")


# --------------------------------------------------------------------------
# Pixel grid
# --------------------------------------------------------------------------

class Grid:
    """A palette-index raster; drawing outside it is counted, not ignored."""

    def __init__(self, w: int, h: int) -> None:
        self.w, self.h = w, h
        self.px = [TRANSPARENT] * (w * h)
        self.clipped = 0

    def get(self, x: int, y: int) -> int:
        if 0 <= x < self.w and 0 <= y < self.h:
            return self.px[y * self.w + x]
        return TRANSPARENT

    def put(self, x: int, y: int, c: int) -> None:
        if c == TRANSPARENT:
            return
        if 0 <= x < self.w and 0 <= y < self.h:
            self.px[y * self.w + x] = c
        else:
            self.clipped += 1

    def mirrored(self, axis2: int) -> "Grid":
        """Mirror about the column axis2/2 (x -> axis2 - x)."""
        g = Grid(self.w, self.h)
        for y in range(self.h):
            for x in range(self.w):
                c = self.px[y * self.w + x]
                if c != TRANSPARENT:
                    g.put(axis2 - x, y, c)
        g.clipped += self.clipped
        return g

    def bbox(self) -> Optional[Tuple[int, int, int, int]]:
        xs = [i % self.w for i, c in enumerate(self.px) if c != TRANSPARENT]
        ys = [i // self.w for i, c in enumerate(self.px) if c != TRANSPARENT]
        if not xs:
            return None
        return min(xs), min(ys), max(xs) + 1, max(ys) + 1


def edge_of(mask, ol: int, open_row=None, seeds=frozenset()):
    """The outline band of a mask: pixels within ol 4-steps of its outside.

    Neighbours on open_row count as inside (a shape that continues there).
    """
    edge = set(p for p in seeds if p in mask)
    for (x, y) in mask:
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if (nx, ny) not in mask and ny != open_row:
                edge.add((x, y))
                break
    cur = set(edge)
    for _ in range(ol - 1):
        nxt = set()
        for (x, y) in mask:
            if (x, y) in edge:
                continue
            for q in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if q in cur:
                    nxt.add((x, y))
                    break
        edge |= nxt
        cur = nxt
    return edge


def disk(cx: float, cy: float, r: float):
    """Pixels whose centres lie within r of (cx, cy)."""
    out = set()
    for y in range(int(cy - r) - 1, int(cy + r) + 2):
        for x in range(int(cx - r) - 1, int(cx + r) + 2):
            if (x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2 <= r * r:
                out.add((x, y))
    return out


def seg(p0, p1, r: float):
    """Pixels whose centres lie within r of the segment p0-p1."""
    (x0, y0), (x1, y1) = p0, p1
    dx, dy = x1 - x0, y1 - y0
    ll = dx * dx + dy * dy or 1.0
    out = set()
    for y in range(int(min(y0, y1) - r) - 1, int(max(y0, y1) + r) + 2):
        for x in range(int(min(x0, x1) - r) - 1, int(max(x0, x1) + r) + 2):
            px, py = x + 0.5, y + 0.5
            t = max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / ll))
            qx, qy = x0 + t * dx - px, y0 + t * dy - py
            if qx * qx + qy * qy <= r * r:
                out.add((x, y))
    return out


def poly(points):
    """Pixels whose centres lie inside the polygon (even-odd)."""
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    out = set()
    n = len(points)
    for y in range(int(min(ys)) - 1, int(max(ys)) + 2):
        for x in range(int(min(xs)) - 1, int(max(xs)) + 2):
            px, py = x + 0.5, y + 0.5
            inside = False
            for i in range(n):
                ax, ay = points[i]
                bx, by = points[(i + 1) % n]
                if (ay > py) != (by > py):
                    if px < ax + (py - ay) * (bx - ax) / (by - ay):
                        inside = not inside
            if inside:
                out.add((x, y))
    return out


def rdiv(a: int, b: int) -> int:
    """a / b rounded half away from zero (b > 0)."""
    if a >= 0:
        return (2 * a + b) // (2 * b)
    return -((-2 * a + b) // (2 * b))


# --------------------------------------------------------------------------
# Sizes: one renderer description per size
# --------------------------------------------------------------------------

SIZES = {
    "close": dict(
        div=1, cell=(56, 52), ground=48, ax=28,
        W=28, H=26, nw=8, nh=8, ol=2,
        tl=(4, 2, 1, 1), tr=(2, 1), sh=(2, 1), br=(4, 2, 1, 1), bl=(4, 2, 1, 1),
        open_bottom=False, band_h=3,
        shine=((4, 4), (5, 4), (6, 4), (7, 4), (4, 5), (5, 5), (6, 5), (7, 5)),
        foot_w=9, foot_xl=2, foot_xr=14, foot_style="boot", feet_front=False,
        foot_below=4, foot_overlap=2, sit_proud=2, sit_foot_h=6, sit_out=2,
        eye_w=4, eye_h=4, eye_xl=6, eye_xr=12, eye_y=10,
        mouth_cx=10, mouth_y=16, brow_dy=2,
    ),
    "wide": dict(
        div=2, cell=(28, 26), ground=24, ax=14,
        W=14, H=14, nw=4, nh=4, ol=1,
        tl=(2, 1), tr=(1,), sh=(1,), br=(2, 1), bl=(2, 1),
        open_bottom=False, band_h=1,
        shine=((2, 2), (3, 2)),
        foot_w=5, foot_xl=1, foot_xr=7, foot_style="boot", feet_front=True,
        foot_below=1, foot_overlap=0, sit_proud=1, sit_foot_h=3, sit_out=1,
        eye_w=2, eye_h=2, eye_xl=3, eye_xr=6, eye_y=5,
        mouth_cx=5, mouth_y=8, brow_dy=1,
    ),
    "far": dict(
        div=4, cell=(16, 16), ground=14, ax=8,
        W=8, H=7, nw=2, nh=2, ol=1,
        tl=(1,), tr=(), sh=(1,), br=(1,), bl=(1,),
        open_bottom=True, band_h=1,
        shine=(),
        foot_w=2, foot_xl=1, foot_xr=5, foot_style="nub", feet_front=True,
        foot_below=1, foot_overlap=0, sit_proud=0, sit_foot_h=0, sit_out=0,
        eye_w=1, eye_h=1, eye_xl=2, eye_xr=4, eye_y=3,
        mouth_cx=3, mouth_y=5, brow_dy=1,
    ),
}
SIZE_NAMES = ("close", "wide", "far")


def size_spec(name: str, size: str) -> dict:
    """A size's renderer description for one character: its headroom rows sit
    on top of the cell, so the ground line moves down by as many, and its margin
    columns pad both sides, so the anchor column moves right by one side's."""
    S = dict(SIZES[size])
    head = CHARS[name].get("headroom", {}).get(size, 0)
    side = CHARS[name].get("margin", {}).get(size, 0)
    S["cell"] = (S["cell"][0] + 2 * side, S["cell"][1] + head)
    S["ground"] += head
    S["ax"] += side
    return S


def sc(v: int, div: int) -> int:
    """A close-grid amount at a smaller size, rounded half away from zero."""
    return rdiv(v, div) if div > 1 else v


# --------------------------------------------------------------------------
# Pose description
# --------------------------------------------------------------------------

DEFAULT_POSE = dict(
    facing=1,          # +1 right (notch side), -1 left: the whole sprite mirrors
    view="front",      # "front" or "back" (no face, notch mirrored)
    sq=0,              # squash(-)/stretch(+) in close px: W-=sq, H+=sq
    lean=0,            # top-of-body shear toward the facing side, close px
    lift=0,            # hop height above the ground, close px
    planted=False,     # feet stay on the ground while the body lifts
    feet="stand",      # stand walk_a walk_b pass_l pass_r run_a run_b skid sit dangle tuck
    x=0,               # whole-sprite offset (shake, step), close px
    eyes="open",       # open blink half wide squint happy closed angry worried
    look=None,         # (dx, dy) in -1..1, screen space; None = the rest gaze
    look_r=None,       # right eye's own look (cross-eyed, twitch)
    brows="none",      # none flat raised angry worried skeptical
    mouth="smile",     # smile grin flat o O teeth frown tongue tremble smirk yell bellow none
    sweat=False,
    blush=False,
    hold=2,            # 12 fps ticks the frame holds
)


def pose(**kw) -> dict:
    p = dict(DEFAULT_POSE)
    for k in kw:
        if k not in DEFAULT_POSE and not k.startswith("x_"):
            raise KeyError(f"unknown pose parameter {k}")
    p.update(kw)
    return p


# Foot offsets (left foot, right foot) in close px, right-facing: (dx, dy).
FOOT_PHASES = {
    "stand": ((0, 0), (0, 0)),
    "walk_a": ((-2, 0), (2, 0)),
    "walk_b": ((2, 0), (-2, 0)),
    "pass_l": ((0, -2), (0, 0)),
    "pass_r": ((0, 0), (0, -2)),
    "run_a": ((-3, -1), (3, 0)),
    "run_b": ((3, 0), (-3, -2)),
    "skid": ((-1, 0), (4, 0)),
    "sit": ((3, 0), (5, 0)),
    "dangle": ((1, 0), (2, 0)),
    "tuck": ((1, -2), (-1, -2)),
}


# --------------------------------------------------------------------------
# Face kits, per size
# --------------------------------------------------------------------------

# Mouth patterns: k outline/ink, w white, r mouth interior, t tongue, b body.
MOUTHS = {
    "close": {
        "smile": ("kk......kk", ".kkk..kkk.", "..kkkkkk.."),
        "grin": ("kkkkkkkkkk", "kwwwwwwwwk", ".kwwwwwwk.", "..kkkkkk.."),
        "flat": ("kkkkkk",),
        "o": (".kk.", "krrk", "krrk", ".kk."),
        "O": (".kkkk.", "krrrrk", "krrrrk", "krttrk", ".kkkk."),
        "teeth": ("kkkkkkkk", "kwkwwkwk", "kkkkkkkk"),
        "frown": ("...kkkk...", ".kk....kk.", "k........k"),
        "tongue": ("k........k", ".kk....kk.", "...kkkkk..", "....kttk..", ".....kk..."),
        "tremble": (".kk..kk.", "k..kk..k"),
        "smirk": (".......k", "......k.", "kkkkkk.."),
        "yell": ("kkkkkkkk", "kwwwwwwk", "krrrrrrk", "krrttrrk", ".kkkkkk."),
        "bellow": (".kkkkkkkk.", "kwwwwwwwwk", "krrrrrrrrk", "krrrrrrrrk",
                   "krrrttrrrk", ".kkkkkkkk."),
        "none": (),
    },
    "wide": {
        "smile": ("k...k", ".kkk."),
        "grin": ("kkkkk", ".kwk."),
        "flat": (".kkk.",),
        "o": (".k.", "krk", ".k."),
        "O": (".kkk.", "krrrk", ".kkk."),
        "teeth": ("kkkkk", "kwkwk", "kkkkk"),
        "frown": (".kkk.", "k...k"),
        "tongue": ("k...k", ".kkkt"),
        "tremble": (".k.k.", "k.k.k"),
        "smirk": ("....k", "kkkk."),
        "yell": ("kkkkk", "krtrk", ".kkk."),
        "bellow": (".kkk.", "krrrk", "krtrk", ".kkk."),
        "none": (),
    },
    "far": {
        "o": ("k",), "O": ("krk",), "yell": ("krk",), "bellow": ("krk",),
        "none": (),
    },
}
FAR_MOUTH_DEFAULT = ("kkk",)
SWEAT_DROP = ("..k..", ".kwk.", "kwwck", "kwcck", ".kkk.")


def eye_pixels(size: str, state: str, look: Tuple[int, int], side: int):
    """Pixels (x, y, role) of one eye relative to its white's top-left.

    side is -1 for the left eye and +1 for the right one (inner = -side).
    Roles: E eye white, k ink, b body (lid fill).
    """
    dx, dy = look
    out = []
    if size == "close":
        def white(rows):
            for y in rows:
                for x in range(4):
                    out.append((x, y, "E"))

        def pupil(px, py, h=2):
            for y in range(py, py + h):
                for x in (px, px + 1):
                    out.append((x, y, "k"))
        px, py = 1 + dx, 1 + dy
        if state == "open":
            white(range(4)); pupil(px, py)
        elif state == "wide":
            white(range(-1, 4)); pupil(px, dy + 1 if dy >= 0 else -1)
        elif state == "half":
            out.extend((x, 1, "k") for x in range(4))
            white((2, 3)); pupil(px, 2)
        elif state == "squint":
            out.extend((x, 2, "k") for x in range(4))
            white((3,)); pupil(px, 3, 1)
        elif state == "blink":
            out.extend((x, 2, "k") for x in range(4))
        elif state == "happy":
            out.extend([(1, 1, "k"), (2, 1, "k"), (0, 2, "k"), (3, 2, "k")])
        elif state == "closed":
            out.extend([(0, 2, "k"), (3, 2, "k"), (1, 3, "k"), (2, 3, "k")])
        elif state in ("angry", "worried"):
            white(range(4)); pupil(px, max(py, 1) if state == "worried" else 2)
            # the lid cuts the corner the brow presses on
            inner = 3 if side < 0 else 0
            outer = 3 - inner
            if state == "angry":
                cut = [(inner, 0), (inner + (1 if inner == 0 else -1), 0), (inner, 1)]
            else:
                cut = [(outer, 0), (outer + (1 if outer == 0 else -1), 0), (outer, 1)]
            out = [(x, y, "b") if (x, y) in cut else (x, y, r) for x, y, r in out]
        else:
            raise KeyError(state)
        return out
    if size == "wide":
        px = 1 if dx >= 0 else 0
        py = 1 if dy >= 0 else 0
        if state == "open":
            out = [(x, y, "E") for y in (0, 1) for x in (0, 1)]
            out.append((px, py, "k"))
        elif state == "wide":
            out = [(x, y, "E") for y in (-1, 0, 1) for x in (0, 1)]
            out.append((px, 1 if dy > 0 else 0, "k"))
        elif state == "half":
            out = [(0, 0, "k"), (1, 0, "k"), (0, 1, "E"), (1, 1, "E"), (px, 1, "k")]
        elif state == "squint":
            out = [(0, 1, "E"), (1, 1, "E"), (px, 1, "k")]
        elif state in ("blink", "closed"):
            out = [(0, 1, "k"), (1, 1, "k")]
        elif state == "happy":
            out = [(0, 0, "k"), (1, 0, "k"), (-1, 1, "k"), (2, 1, "k")]
        elif state in ("angry", "worried"):
            inner = 1 if side < 0 else 0
            cut = inner if state == "angry" else 1 - inner
            out = [(x, y, "E") for y in (0, 1) for x in (0, 1)]
            out = [(x, y, "k" if (x, y) == (cut, 0) else r) for x, y, r in out]
            out.append((px, 1, "k"))
        else:
            raise KeyError(state)
        return out
    # far: one pixel
    if state in ("blink", "closed", "happy"):
        return [(0, 0, "k")]
    return [(min(0, dx), min(0, dy) if state != "wide" else 0, "E")]


def brow_pixels(size: str, state: str, side: int):
    if state == "none" or size == "far":
        return []
    if state == "skeptical":
        state = "flat" if side < 0 else "raised"
    if size == "close":
        rows = {
            "flat": [(0, -2), (1, -2), (2, -2), (3, -2)],
            "raised": [(0, -2), (1, -3), (2, -3), (3, -2)],
            "angry": [(0, -3), (1, -3), (2, -2), (3, -2)],
            "worried": [(0, -2), (1, -2), (2, -3), (3, -3)],
        }[state]
        w = 4
    else:
        rows = {
            "flat": [(0, -1), (1, -1)],
            "raised": [(0, -2), (1, -2)],
            "angry": [(0, -2), (1, -1)],
            "worried": [(0, -1), (1, -2)],
        }[state]
        w = 2
    if side > 0:
        rows = [(w - 1 - x, y) for x, y in rows]
    return rows


# --------------------------------------------------------------------------
# The rig: one frame of one character at one size
# --------------------------------------------------------------------------

def _ins(tab: Sequence[int], i: int) -> int:
    return tab[i] if 0 <= i < len(tab) else 0


class Frame:
    """Builds one cell. Drawing happens right-facing; facing -1 mirrors at the end."""

    def __init__(self, ch: dict, p: dict, size: str) -> None:
        S = size_spec(ch["name"], size)
        if p["facing"] < 0:
            p = dict(p)
            for k in ("look", "look_r"):
                if p[k] is not None:
                    p[k] = (-p[k][0], p[k][1])
        self.ch, self.p, self.size, self.S = ch, p, size, S
        d = self.d = S["div"]
        self.g = Grid(*S["cell"])
        self.colors = dict(ch["colors"])
        if p.get("x_grey"):
            self.colors.update(ch.get("grey", {}))
        sq = sc(p["sq"], d)
        self.W, self.H = S["W"] - sq, S["H"] + sq
        self.lean = sc(p["lean"], d)
        self.lift = sc(p["lift"], d)
        self.back = p["view"] == "back"
        ax = S["ax"] + sc(p["x"], d)
        self.ax = ax
        fc = (S["foot_xl"] + S["foot_xr"] + S["foot_w"] - 1) // 2
        self.nbx = ax - fc                       # the neutral body's left column
        self.bx = self.nbx + (S["W"] - self.W) // 2
        ground = S["ground"]
        if p["feet"] == "sit":
            self.by = ground - S["sit_proud"] - self.H - self.lift
        elif p["feet"] == "dangle":
            self.by = ground - self.H - self.lift
        else:
            self.by = ground - S["foot_below"] - self.H - self.lift
        self.ground = ground
        self.meta: Dict[str, object] = {}
        self._mask()

    # ---- geometry -------------------------------------------------------
    def shift(self, ly: int) -> int:
        """The lean of body row ly. The rows of the rounded corners carry the full
        lean (top) or none (bottom), and the rows between them step evenly, so a
        leaning edge never juts out beside a corner."""
        H, L = self.H, abs(self.lean)
        c = max(len(self.S["tl"]), len(self.S["bl"]))
        n = H - 2 * c
        if not L or H <= 1:
            return 0
        if n < 1:
            v = rdiv(L * (H - 1 - ly), H - 1)
        elif ly < c:
            v = L
        elif ly >= H - c:
            v = 0
        else:
            v = (L * (H - c - ly) + n - 1) // n
        return v if self.lean > 0 else -v

    def at(self, lx: int, ly: int) -> Tuple[int, int]:
        """Body-local point -> cell point, with the lean of that row."""
        return self.bx + lx + self.shift(ly), self.by + ly

    def head_right(self) -> int:
        return self.W - self.S["nw"] - 1

    def _span(self, ly: int) -> Tuple[int, int]:
        S, W, H = self.S, self.W, self.H
        x0 = max(_ins(S["tl"], ly), _ins(S["bl"], H - 1 - ly))
        if ly < S["nh"]:
            x1 = W - S["nw"] - 1 - _ins(S["tr"], ly)
        else:
            x1 = W - 1 - max(_ins(S["sh"], ly - S["nh"]), _ins(S["br"], H - 1 - ly))
        if self.back:
            x0, x1 = W - 1 - x1, W - 1 - x0
        return x0, x1

    def _mask(self) -> None:
        self.rows: Dict[int, Tuple[int, int]] = {}
        self.mask = set()
        for ly in range(self.H):
            x0, x1 = self._span(ly)
            cx0, cy = self.at(x0, ly)
            cx1 = cx0 + (x1 - x0)
            self.rows[ly] = (cx0, cx1)
            for x in range(cx0, cx1 + 1):
                self.mask.add((x, cy))

    def inside(self, x: int, y: int) -> bool:
        return (x, y) in self.mask

    # ---- drawing helpers -------------------------------------------------
    def color(self, role: str) -> int:
        if role in self.colors:
            return self.colors[role]
        if role == "k":
            return 0
        if role == "b":
            return self.colors["B"]
        if role == "w":
            return 7
        if len(role) == 1 and role in "0123456789":
            return int(role)
        raise KeyError(role)

    def put(self, x: int, y: int, role) -> None:
        self.g.put(x, y, role if isinstance(role, int) else self.color(role))

    def stamp(self, x0: int, y0: int, rows: Sequence[str], keys: Optional[dict] = None,
              only_inside: bool = False) -> None:
        """Pattern rows at a cell point; '.' skips. keys map chars to roles/indices."""
        for j, row in enumerate(rows):
            for i, ch in enumerate(row):
                if ch == ".":
                    continue
                x, y = x0 + i, y0 + j
                if only_inside and not self.inside(x, y):
                    continue
                role = keys[ch] if keys and ch in keys else ch
                self.put(x, y, role)

    def part(self, lx: int, ly: int, rows: Sequence[str], keys=None, rigid_row=None,
             only_inside=False) -> None:
        """A rigid pattern at a body-local point, riding the lean of rigid_row.

        In the back view the pattern mirrors with the body.
        """
        if not rows:
            return
        w = max(len(r) for r in rows)
        if self.back:
            lx = self.W - lx - w
            rows = [r.ljust(w, ".")[::-1] for r in rows]
        sh = self.shift(ly if rigid_row is None else rigid_row)
        self.stamp(self.bx + lx + sh, self.by + ly, rows, keys, only_inside)

    def to_cell(self, pts, rigid_row: int):
        """Body-local pixel set -> cell pixel set (lean of rigid_row, back mirror)."""
        sh = self.shift(rigid_row)
        out = set()
        for (x, y) in pts:
            if self.back:
                x = self.W - 1 - x
            out.add((self.bx + x + sh, self.by + y))
        return out

    def stamp_local(self, lx: int, ly: int, rows: Sequence[str], keys=None,
                    only_inside=False, row_shift=True) -> None:
        """Pattern at a body-local point, each row riding that row's lean."""
        for j, row in enumerate(rows):
            if row_shift:
                x0, y0 = self.at(lx, ly + j)
            else:
                x0, y0 = self.at(lx, ly)
                y0 += j
            self.stamp(x0, y0, (row,), keys, only_inside)

    # ---- parts -------------------------------------------------------------
    def draw_body(self) -> None:
        S, H = self.S, self.H
        ol = S["ol"]
        open_row = self.by + H if S["open_bottom"] else None
        band_top = H - S["band_h"] - (0 if S["open_bottom"] else ol)
        seeds = set()
        if S["nh"] > 0:
            wall = self.rows[S["nh"] - 1][0 if self.back else 1]
            seeds.add((wall, self.by + S["nh"]))
        edge = edge_of(self.mask, ol, open_row, seeds)
        for (x, y) in self.mask:
            ly = y - self.by
            if (x, y) in edge:
                self.put(x, y, 0)
            elif ly >= band_top:
                self.put(x, y, "N")
            else:
                self.put(x, y, "B")
        for (sx, sy) in S["shine"]:
            if self.back:
                sx = self.W - 1 - sx
            x, y = self.at(sx, sy)
            if self.g.get(x, y) == self.color("B"):
                self.put(x, y, "S")

    def foot_offsets(self) -> List[Tuple[int, int]]:
        offs = FOOT_PHASES[self.p["feet"]]
        spread = (self.W - self.S["W"]) // 4 if self.d == 1 else 0
        out = []
        for i, (dx, dy) in enumerate(offs):
            sdx = sc(dx, self.d) + (-spread if i == 0 else spread)
            out.append((sdx, sc(dy, self.d)))
        return out

    def feet_boxes(self) -> List[Tuple[int, int, int]]:
        """(x0, top, bottom_row) of each foot in cell space."""
        S, p = self.S, self.p
        base_bottom = self.by + self.H - 1       # body's last row
        out = []
        for i, (dx, dy) in enumerate(self.foot_offsets()):
            fx = S["foot_xl"] if i == 0 else S["foot_xr"]
            x0 = self.nbx + fx + dx
            if p["feet"] == "sit":
                x0 = self.nbx + fx + (-S["sit_out"] if i == 0 else S["sit_out"])
                bot = base_bottom + S["sit_proud"]
                top = bot - S["sit_foot_h"] + 1
            elif p["feet"] == "dangle":
                top = base_bottom - S["foot_overlap"]
                bot = base_bottom + S["foot_below"] + (2 if self.d == 1 else 1) + dy
            else:
                if p["planted"] or self.lift <= 0:
                    bot = self.ground - 1 + dy
                else:
                    bot = base_bottom + S["foot_below"] + dy
                top = min(base_bottom - S["foot_overlap"], bot - 1) if S["foot_style"] == "boot" else bot
                if S["foot_style"] == "boot" and dy < 0:
                    top = min(top, bot - 1)
            out.append((x0, top, bot))
        return out

    def draw_feet(self) -> None:
        draw_hook = self.ch.get("foot_draw")
        deco = self.ch.get("foot_deco")
        sit = self.p["feet"] == "sit"
        if sit and not self.S["sit_foot_h"]:
            return
        for i, (x0, top, bot) in enumerate(self.feet_boxes()):
            if draw_hook and draw_hook(self, i, x0, top, bot):
                continue
            if sit:
                self._sit_foot(x0, top, bot)
            else:
                self._plain_foot(x0, top, bot)
            if deco:
                deco(self, i, x0, top, bot)

    def _plain_foot(self, x0, top, bot) -> None:
        S = self.S
        w = S["foot_w"]
        if S["foot_style"] == "nub":
            for x in range(x0, x0 + w):
                self.put(x, bot, 0)
            return
        mask = set()
        for y in range(top, bot + 1):
            inset = 1 if y == bot else 0
            for x in range(x0 + inset, x0 + w - inset):
                mask.add((x, y))
        self.fill_shape(mask, "F", open_row=top - 1)

    def _sit_foot(self, x0, top, bot) -> None:
        """A seated foot: a closed, rounded boot poking out in front of the body's
        bottom corner, its sole on the ground."""
        w = self.S["foot_w"]
        mask = set()
        for y in range(top, bot + 1):
            inset = 1 if y in (top, bot) and self.d == 1 else 0
            for x in range(x0 + inset, x0 + w - inset):
                mask.add((x, y))
        self.fill_shape(mask, "F")

    def fill_shape(self, mask, role, open_row=None, ol=None, seeds=()) -> None:
        """A filled shape with the size's outline width around it."""
        edge = edge_of(mask, self.S["ol"] if ol is None else ol, open_row, set(seeds))
        for (x, y) in mask:
            self.put(x, y, 0 if (x, y) in edge else role)

    def ring_shape(self, mask, role) -> None:
        """A thin shape filled with role and ringed by one outline pixel outside it."""
        ring = set()
        for (x, y) in mask:
            for q in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if q not in mask:
                    ring.add(q)
        for (x, y) in ring:
            self.put(x, y, 0)
        for (x, y) in mask:
            self.put(x, y, role(x, y) if callable(role) else role)

    def face_layout(self):
        S = self.S
        ey = rdiv(S["eye_y"] * self.H, S["H"])
        fx = (self.W - S["W"]) // 2
        return fx, ey

    def draw_face(self) -> None:
        if self.back:
            return
        S, p, size = self.S, self.p, self.size
        fx, ey = self.face_layout()
        ey += sc(p.get("x_face_dy", 0), self.d)
        rest = self.ch.get("rest_look", (1, 1))
        for side, ex in ((-1, S["eye_xl"]), (1, S["eye_xr"])):
            look = p["look"] if p["look"] is not None else rest
            if side > 0 and p["look_r"] is not None:
                look = p["look_r"]
            mid = ey + S["eye_h"] // 2
            x0, y0 = self.bx + ex + fx + self.shift(mid), self.by + ey
            for (x, y, role) in eye_pixels(size, p["eyes"], look, side):
                self.put(x0 + x, y0 + y, role)
            drop = self.ch.get("brow_drop", {}).get(size, 0)
            for (x, y) in brow_pixels(size, p["brows"], side):
                self.put(x0 + x, y0 + y + drop, 0)
        my = ey + (S["mouth_y"] - S["eye_y"])
        rows = self.ch.get("mouths", {}).get(size, {}).get(p["mouth"])
        if rows is None:
            rows = MOUTHS[size].get(p["mouth"])
        if rows is None:
            rows = FAR_MOUTH_DEFAULT if size == "far" else MOUTHS[size]["smile"]
        if rows:
            w = len(rows[0])
            lx = S["mouth_cx"] + fx - (w // 2) + (1 if size == "close" else 0)
            if size == "far":
                lx = S["mouth_cx"] + fx - (w // 2)
            x0 = self.bx + lx + self.shift(my + len(rows) // 2)
            keys = {"r": 2, "t": 14, "w": 7, "k": 0, "b": "B"}
            keys.update(self.ch.get("mouth_keys", {}))
            self.stamp(x0, self.by + my, rows, keys)
        if p["blush"] and size != "far":
            for ex in (S["eye_xl"] - 1, S["eye_xr"] + S["eye_w"] - (1 if size == "close" else 0)):
                bw = 2 if size == "close" else 1
                x0 = self.bx + ex + fx + self.shift(ey + S["eye_h"])
                for i in range(bw):
                    self.put(x0 + i, self.by + ey + S["eye_h"] + (1 if size == "close" else 0), 14)
        if p["sweat"] and size != "far":
            # A drop, never a block: a point on top, a white round belly with a blue shade; x_sweat_dy
            # slides it down the head (close px)
            lx = self.head_right() + (3 if size == "close" else 2)
            dy = sc(p.get("x_sweat_dy", 0), self.d)
            if size == "close":
                self.stamp_local(lx, 1 + dy, SWEAT_DROP, {"c": 12, "w": 7}, row_shift=False)
            else:
                self.stamp_local(lx, 1 + dy, ("w", "c"), {"c": 12, "w": 7}, row_shift=False)

    # ---- assembly ------------------------------------------------------
    def render(self) -> Tuple[Grid, dict]:
        ch = self.ch
        if self.p.get("x_only"):
            return self.render_prop()
        hooks = ch.get("parts", {})
        for fn in hooks.get("back", ()):
            fn(self)
        if not self.S["feet_front"] and self.p["feet"] != "sit":
            self.draw_feet()
        self.draw_body()
        for fn in hooks.get("body", ()):
            fn(self)
        if self.S["feet_front"] or self.p["feet"] == "sit":
            self.draw_feet()
        for fn in hooks.get("under_face", ()):
            fn(self)
        self.draw_face()
        for fn in hooks.get("outfit", ()):
            fn(self)
        for fn in hooks.get("front", ()):
            fn(self)
        g = self.g
        boxes = self.feet_boxes()
        foot_l = boxes[0][0]
        foot_r = boxes[1][0] + self.S["foot_w"] - 1
        grounded = self.p["feet"] in ("sit", "dangle") or self.lift <= 0 or self.p["planted"]
        anchor_y = self.ground if grounded else max(b[2] for b in boxes) + 1
        meta = dict(anchor=[(foot_l + foot_r) // 2, anchor_y], grounded=grounded,
                    body=[self.bx, self.by, self.W, self.H])
        if self.p.get("x_contact") == "corner":
            # The front corner a press lands with: the front-most body column, just
            # below the lowest row that reaches it (where a button's cap top meets it)
            front = max(x1 for _, x1 in self.rows.values())
            low = max(ly for ly, (_, x1) in self.rows.items() if x1 == front)
            meta["contact"] = [front, self.by + low + 1]
        elif self.p.get("x_contact"):
            mid = self.H // 2
            meta["contact"] = [self.rows[mid][0 if self.back else 1] + 1, self.by + mid]
        meta.update(self.meta)
        if self.p["facing"] < 0:
            axis2 = 2 * self.ax
            g = g.mirrored(axis2)
            meta = _mirror_meta(meta, axis2)
        if self.p.get("x_rot", 0) % 4:
            g, meta = self.rotated(g, meta, self.p["x_rot"] % 4)
        return g, meta

    @staticmethod
    def rotated(g: Grid, meta: dict, quarters: int) -> Tuple[Grid, dict]:
        """The drawn pixels turned a whole number of quarter turns counter-clockwise on the grid (a tumble's
        sideways and upside-down frames: the rig's own pixels, never resampled), centred on the same column
        and standing on the same bottom row, so a lift keeps its height."""
        x0, y0, x1, y1 = g.bbox()
        w, h = x1 - x0, y1 - y0
        nw, nh = (h, w) if quarters % 2 else (w, h)
        nx0, ny0 = (x0 + x1 - nw) // 2, y1 - nh
        out = Grid(g.w, g.h)
        for j in range(h):
            for i in range(w):
                c = g.px[(y0 + j) * g.w + x0 + i]
                if c == TRANSPARENT:
                    continue
                if quarters == 1:
                    ni, nj = j, w - 1 - i
                elif quarters == 2:
                    ni, nj = w - 1 - i, h - 1 - j
                else:
                    ni, nj = h - 1 - j, i
                out.put(nx0 + ni, ny0 + nj, c)
        meta = {k: v for k, v in meta.items() if k not in ("contact", "prop_tip")}
        meta["body"] = [nx0, ny0, nw, nh]
        return out, meta

    def render_prop(self) -> Tuple[Grid, dict]:
        """A detached prop alone in the cell, standing on the anchor."""
        name = self.p["x_only"]
        self.ch["props"][name](self, self.p.get("x_frame", 0))
        meta = dict(anchor=[self.ax, self.ground], grounded=True, prop=name)
        meta.update(self.meta)
        g = self.g
        if self.p["facing"] < 0:
            axis2 = 2 * self.ax
            g = g.mirrored(axis2)
            meta = _mirror_meta(meta, axis2)
        return g, meta


def _mirror_meta(meta: dict, axis2: int) -> dict:
    out = {}
    for k, v in meta.items():
        if k == "body":
            x, y, w, h = v
            out[k] = [axis2 - (x + w - 1), y, w, h]
        elif isinstance(v, list) and len(v) == 2 and all(isinstance(i, int) for i in v):
            out[k] = [axis2 - v[0], v[1]]
        else:
            out[k] = v
    return out


# --------------------------------------------------------------------------
# Named poses: every character's common set, built from rig parameters
# --------------------------------------------------------------------------

COMMON_POSES = ("idle", "blink", "hop", "walk", "run", "lean_left", "lean_right",
                "bump", "sit", "look_up", "happy", "surprised", "worried",
                "angry", "sad")


def common_rows(ch: dict) -> List[Tuple[str, List[dict]]]:
    base = ch.get("base", {})

    def P(**kw):
        return pose(**{**base, **kw})

    run_face = ch.get("run_face", {})
    return [
        ("idle", [P(hold=6), P(sq=-1, hold=6)]),
        ("blink", [P(eyes="half", hold=1), P(eyes="blink", hold=1), P(eyes="half", hold=1)]),
        ("hop", [P(sq=-3, hold=2),
                 P(sq=3, lift=3, feet="tuck", hold=1),
                 P(lift=7, feet="tuck", hold=2),
                 P(sq=-3, hold=1),
                 P(sq=1, hold=2)]),
        ("walk", [P(feet="walk_a", hold=2),
                  P(feet="pass_l", lift=1, planted=True, hold=2),
                  P(feet="walk_b", hold=2),
                  P(feet="pass_r", lift=1, planted=True, hold=2)]),
        ("run", [P(feet="run_a", lean=2, sq=-1, hold=1, **run_face),
                 P(feet="tuck", lean=2, lift=3, sq=1, hold=1, **run_face),
                 P(feet="run_b", lean=2, sq=-1, hold=1, **run_face),
                 P(feet="tuck", lean=2, lift=3, sq=1, hold=1, **run_face)]),
        ("lean_left", [P(lean=-2, look=(-1, 0), hold=2), P(lean=-4, look=(-1, 0), hold=4)]),
        ("lean_right", [P(lean=2, look=(1, 0), hold=2), P(lean=4, look=(1, 0), hold=4)]),
        ("bump", [P(lean=-1, sq=-1, hold=2),
                  P(lean=3, hold=1),
                  P(lean=3, sq=2, x=1, hold=1, x_contact=True),
                  P(lean=1, hold=2),
                  P(hold=2)]),
        ("sit", [P(feet="sit", sq=-1, hold=6)]),
        ("look_up", [P(look=(0, -1), brows="raised", lean=-1, hold=4),
                     P(look=(0, -1), brows="raised", lean=-1, sq=1, hold=6)]),
        ("happy", [P(eyes="happy", mouth="grin", sq=-2, hold=2),
                   P(eyes="happy", mouth="grin", sq=2, lift=2, feet="tuck", hold=2),
                   P(eyes="happy", mouth="grin", hold=3)]),
        ("surprised", [P(eyes="wide", brows="raised", mouth="o", sq=-2, hold=1),
                       P(eyes="wide", brows="raised", mouth="O", sq=3, lift=1, hold=4)]),
        ("worried", [P(eyes="worried", brows="worried", mouth="tremble", sweat=True, sq=-1, hold=2),
                     P(eyes="worried", brows="worried", mouth="tremble", sweat=True, sq=-1, x=1, hold=2)]),
        ("angry", [P(eyes="angry", brows="angry", mouth="teeth", sq=-2, lean=1, hold=2),
                   P(eyes="angry", brows="angry", mouth="teeth", sq=-2, lean=1, x=1, hold=2)]),
        ("sad", [P(eyes="half", look=(0, 1), brows="worried", mouth="frown", sq=-2, hold=6)]),
    ]


# --------------------------------------------------------------------------
# Characters: colours, outfit parts per size, props, signature poses
# --------------------------------------------------------------------------

def _fx_ey(f: Frame) -> Tuple[int, int]:
    return f.face_layout()


# ---- Moy: the game cartridge ------------------------------------------------

# The cartridge Moy carries on its head, lying on its side with its contacts toward the facing side (the end
# that goes into the Game Machine's slot): a chunky yellow shell with two grip ridges across its top end (the
# end that stays out of the slot), a framed picture label (sky, a lavender Moy, grass; no letters), and the
# narrower connector tab with its grey contacts. Close, wide and far.
MOY_CART = {
    "close": (".kkkkkkkkkkkk...",
              "kyyyyyyyyyyyyk..",
              "kyoyoykkkkkkykkk",
              "kyoyoykbbbbkycck",
              "kyoyoykbllbkykck",
              "kyoyoykbllbkycck",
              "kyoyoykggggkykck",
              "kyoyoykkkkkkykkk",
              "kooooooooooook..",
              ".kkkkkkkkkkkk..."),
    "wide": (".kkkkk.", "kyobbkk", "kyolgck", "kyoggkk", ".kkkkk."),
    "far": ("kkk", "kyc", "kkk"),
}
MOY_CART_KEYS = {"y": 10, "o": 9, "b": 12, "l": 13, "g": 11, "c": 6}


def moy_cart(f: Frame) -> None:
    """The cartridge riding on Moy's head (x_cart): it sits on the head's top row and moves only with the
    body; x_cart_dx slides it toward the facing side (the push into the slot), x_cart_dy lifts it (a hop)."""
    if not f.p.get("x_cart"):
        return
    rows = MOY_CART[f.size]
    w, h = len(rows[0]), len(rows)
    lx = (f.head_right() + 1 - w) // 2 + sc(f.p.get("x_cart_dx", 0), f.d)
    ly = -h + (f.S["ol"] if f.size != "far" else 0) + sc(f.p.get("x_cart_dy", 0), f.d)
    f.part(lx, ly, rows, MOY_CART_KEYS, rigid_row=0)
    x0, y0 = f.at(lx, 0)
    f.meta["prop_tip"] = [x0 + w - 1, f.by + ly + h // 2]


def moy_cart_prop(f: Frame, frame: int) -> None:
    """The cartridge alone, standing on the anchor with its contacts toward the facing side."""
    rows = MOY_CART[f.size]
    f.stamp(f.ax - len(rows[0]) // 2, f.ground - len(rows), rows, MOY_CART_KEYS)


SAD = dict(eyes="half", brows="worried", mouth="frown")


def moy_rows(ch) -> List[Tuple[str, List[dict]]]:
    P = pose
    return [
        # Shot 01: the cartridge on its head (a breath, a proud hop, the walk to the machine with its eyes on
        # the slot), then the push that slots it, eyes on the slot throughout: ready, rear back, the drive that
        # slides the cartridge forward off the head, the contact with the cartridge gone into the slot, the
        # recoil, the grin, and the smile at the cartridge in its slot
        ("carry", [P(x_cart=1, look=(0, -1), hold=6), P(x_cart=1, look=(0, -1), sq=-1, hold=6)]),
        ("carry_hop", [P(x_cart=1, sq=-3, hold=2),
                       P(x_cart=1, sq=3, lift=3, feet="tuck", eyes="happy", mouth="grin", hold=1),
                       P(x_cart=1, x_cart_dy=-2, lift=6, feet="tuck", eyes="happy", mouth="grin", hold=2),
                       P(x_cart=1, sq=-3, eyes="happy", mouth="grin", hold=1),
                       P(x_cart=1, sq=1, hold=2)]),
        ("carry_walk", [P(x_cart=1, look=(1, 0), feet="walk_a", hold=2),
                        P(x_cart=1, look=(1, 0), feet="pass_l", lift=1, planted=True, hold=2),
                        P(x_cart=1, look=(1, 0), feet="walk_b", hold=2),
                        P(x_cart=1, look=(1, 0), feet="pass_r", lift=1, planted=True, hold=2)]),
        ("slot", [P(x_cart=1, look=(1, 0), hold=4),
                  P(x_cart=1, look=(1, 0), brows="raised", lean=-4, sq=2, x=-2, hold=5),
                  P(x_cart=1, x_cart_dx=7, eyes="squint", look=(1, 0), mouth="flat", lean=5, sq=-1, x=1, hold=2),
                  P(eyes="squint", look=(1, 0), mouth="flat", lean=7, sq=-2, x=2, hold=2, x_contact=True),
                  P(eyes="wide", look=(1, 0), mouth="o", lean=-1, sq=2, hold=2),
                  P(eyes="happy", mouth="grin", sq=-1, hold=3),
                  P(look=(1, 0), mouth="smile", hold=6)]),
        ("cart", [P(x_only="cart", hold=6)]),
        # Shot 01: the look back over its shoulder at Zip's skid, the grin, then the smile kept, breathing
        ("glance", [P(look=(-1, 0), hold=4),
                    P(look=(-1, 0), eyes="happy", mouth="grin", sq=-1, hold=3),
                    P(look=(-1, 0), mouth="smile", hold=6),
                    P(look=(-1, 0), mouth="smile", sq=-1, hold=6)]),
        ("sleep", [P(eyes="closed", mouth="flat", sq=-2, hold=12), P(eyes="closed", mouth="flat", sq=-1, hold=12)]),
        ("tumble", [P(eyes="wide", brows="raised", mouth="o", sq=2, hold=1),
                    P(eyes="wide", brows="raised", mouth="O", lean=-3, lift=3, feet="tuck", hold=1),
                    P(eyes="closed", brows="worried", mouth="yell", lift=6, x=-2, feet="tuck", x_rot=1, hold=1),
                    P(eyes="closed", brows="worried", mouth="o", lift=4, x=-3, feet="tuck", x_rot=2, hold=1),
                    P(eyes="closed", brows="worried", mouth="o", lift=1, x=-4, feet="tuck", x_rot=3, hold=1),
                    P(eyes="blink", mouth="tremble", sq=-4, x=-4, feet="sit", hold=2),
                    P(eyes="open", look=(-1, -1), look_r=(1, -1), mouth="tremble", sq=-2, x=-4, feet="sit", hold=4)]),
        ("dazed_sit", [P(eyes="open", look=(-1, -1), look_r=(1, -1), mouth="tremble", sq=-2, feet="sit", hold=4),
                       P(eyes="open", look=(1, 1), look_r=(-1, 1), mouth="tremble", sq=-2, x=1, feet="sit", hold=4),
                       P(eyes="half", mouth="flat", sq=-1, feet="sit", hold=6)]),
        ("eye_contact", [P(look=(-1, -1), eyes="half", brows="worried", mouth="flat", hold=2),
                         P(look=(0, 0), brows="worried", mouth="flat", hold=2),
                         P(look=(0, 0), brows="flat", mouth="flat", hold=6)]),
        # Shot 15's arc: the sag on the grass, getting up and shuffling over still sad, the long look up at the
        # empty crown with one sag, the idea (a small brightening) and the body's shrug, the glance back
        ("sad_rise", [P(feet="sit", sq=-4, look=(0, 1), **SAD, hold=2),
                      P(sq=2, look=(0, 1), **SAD, hold=1),
                      P(sq=-1, look=(0, 1), **SAD, hold=3)]),
        ("sad_walk", [P(feet="walk_a", look=(0, 1), **SAD, hold=2),
                      P(feet="pass_l", lift=1, planted=True, look=(0, 1), **SAD, hold=2),
                      P(feet="walk_b", look=(0, 1), **SAD, hold=2),
                      P(feet="pass_r", lift=1, planted=True, look=(0, 1), **SAD, hold=2)]),
        ("sad_look_up", [P(look=(0, -1), brows="worried", mouth="flat", lean=-1, hold=4),
                         P(look=(0, -1), brows="worried", mouth="flat", lean=-1, sq=1, hold=2),
                         P(look=(0, -1), eyes="half", brows="worried", mouth="frown", lean=-1, sq=-2, hold=6)]),
        ("idea_shrug", [P(look=(0, 0), eyes="wide", brows="raised", mouth="o", sq=1, hold=2),
                        P(look=(0, 0), brows="raised", mouth="flat", sq=3, lift=1, planted=True, hold=3),
                        P(look=(0, 0), brows="raised", mouth="flat", sq=-2, hold=2)]),
        ("lens_smile", [P(look=(1, 1), mouth="smile", hold=4)]),
        # Shot 05's feral stage: a pop of terror a frame after each slam (eyes wide, flinching away), a shiver
        # between, the sweatdrop sliding down the head
        ("terror", [P(eyes="wide", brows="raised", mouth="O", sq=3, x=-1 - (i // 2) % 2, sweat=True,
                      x_sweat_dy=2 * i, hold=1) if i % 2 == 0 else
                    P(eyes="wide", brows="worried", mouth="tremble", sq=-2, x=(i // 2) % 2, sweat=True,
                      x_sweat_dy=2 * i, hold=1) for i in range(8)]),
        ("determined_nod", [P(brows="flat", mouth="flat", hold=3),
                            P(eyes="half", brows="flat", mouth="flat", sq=-2, lean=1, hold=1),
                            P(eyes="angry", brows="angry", mouth="smile", sq=1, hold=2),
                            P(eyes="angry", brows="angry", mouth="smile", hold=4)]),
        ("curious", [P(mouth="o", look=(1, -1), brows="raised", lean=1, hold=4)]),
        # Shot 03-04: the hopeful lean-in at each fake-out, wary still: brows up, a small mouth, no smile
        # (the first: the body stretched up under the picture; the second: a smaller stretch, the brows worried)
        ("hope_up", [P(look=(0, -1), brows="raised", mouth="o", lean=-1, x_face_dy=-1, sq=3, hold=4),
                     P(look=(0, -1), brows="worried", mouth="o", x_face_dy=-1, sq=2, hold=4)]),
        # Shot 04: the sag after the second fake-out, deeper than the first one's sad
        ("slump", [P(eyes="closed", brows="worried", mouth="frown", sq=-4, hold=2),
                   P(eyes="half", look=(0, 1), brows="worried", mouth="frown", sq=-4, hold=4)]),
        # Shot 06's first frames: Shot 05's last terror held across the cut, then its settle
        ("frozen", [P(eyes="wide", brows="raised", mouth="O", sq=1, sweat=True, x_sweat_dy=8, hold=6),
                    P(eyes="wide", brows="worried", mouth="tremble", sweat=True, x_sweat_dy=9, hold=2)]),
        # Shot 05's first stage: still watching Zip after the first tap, wary and polite, one blink
        ("wary", [P(look=(1, 1), brows="worried", mouth="flat", hold=4),
                  P(eyes="half", brows="worried", mouth="flat", hold=1),
                  P(eyes="blink", brows="worried", mouth="flat", hold=1),
                  P(eyes="half", brows="worried", mouth="flat", hold=1),
                  P(look=(1, 1), brows="worried", mouth="flat", sq=-1, hold=6)]),
        ("track", [P(eyes="wide", brows="raised", look=(1, -1), mouth="o", hold=3),
                   P(eyes="wide", brows="raised", look=(1, 0), mouth="o", hold=3),
                   P(eyes="wide", brows="raised", look=(1, 1), mouth="o", sq=-1, hold=6)]),
        # Shot 02: playing with the joystick behind it, eyes up on the game: a breath; the nudge (a lean
        # away, the body driven back into the stick and held, the release); the same nudge, puzzled, once
        # the game has frozen; the worried wait on the ring
        ("play", [P(look=(0, -1), x_face_dy=-1, hold=6), P(look=(0, -1), x_face_dy=-1, sq=-1, hold=6)]),
        ("nudge", [P(look=(0, -1), x_face_dy=-1, lean=2, sq=1, x=1, hold=2),
                   P(look=(0, -1), x_face_dy=-1, eyes="happy", mouth="grin", lean=-3, sq=-1, x=-3, hold=2),
                   P(look=(0, -1), x_face_dy=-1, lean=1, hold=1)]),
        ("wait_up", [P(look=(0, -1), x_face_dy=-1, brows="worried", mouth="flat", hold=6),
                     P(look=(0, -1), x_face_dy=-1, brows="worried", mouth="flat", sq=-1, hold=6)]),
        ("nudge_hm", [P(look=(0, -1), x_face_dy=-1, brows="raised", mouth="o", lean=2, sq=1, x=1, hold=2),
                      P(look=(0, -1), x_face_dy=-1, brows="worried", mouth="flat", lean=-3, sq=-1, x=-3, hold=2),
                      P(look=(0, -1), x_face_dy=-1, brows="worried", mouth="o", lean=1, hold=2)]),
        ("sit_watch", [P(feet="sit", sq=-3, eyes="wide", brows="raised", look=(1, 1), mouth="o", hold=2),
                       P(feet="sit", sq=-1, lift=2, eyes="wide", brows="raised", look=(0, 1), mouth="O", hold=2),
                       P(feet="sit", sq=-3, eyes="open", brows="raised", look=(-1, 1), mouth="o", hold=2),
                       P(feet="sit", sq=-3, eyes="open", brows="raised", look=(1, 1), mouth="o", hold=6)]),
        ("sit_track", [P(feet="sit", sq=-3, eyes="wide", brows="raised", look=(1, 1), mouth="o", hold=2),
                       P(feet="sit", sq=-3, eyes="wide", brows="raised", look=(1, 0), mouth="o", hold=3),
                       P(feet="sit", sq=-2, eyes="open", brows="raised", look=(1, 0), mouth="flat", hold=6)]),
        ("droop_sit", [P(eyes="half", look=(0, -1), brows="worried", mouth="frown", feet="sit", sq=-3, hold=8)]),
        ("droop_breathe", [P(eyes="half", look=(0, -1), brows="worried", mouth="frown", feet="sit", sq=-4, hold=6),
                           P(eyes="blink", brows="worried", mouth="frown", feet="sit", sq=-3, hold=2),
                           P(eyes="half", look=(0, -1), brows="worried", mouth="frown", feet="sit", sq=-3, hold=8)]),
    ]


# ---- Zip: sweatband, ties, sneakers, smoke puff --------------------------

def _zip_ties_state(f: Frame) -> str:
    st = f.p.get("x_ties")
    if st:
        return st
    if f.p["feet"].startswith("run") or f.p["lean"] >= 3:
        return "trail"
    return "rest"


# The sweatband's knot and its two ribbon ends, behind the head: a knot standing a row proud of the band
# above and below, and two strips of the band's own cloth trailing back from it, apart: white with the band's
# yellow stripe along the inner edge, two pixels thick at the knot and one at the tip, the upper the longer.
# Each state is (first row from the band's top, rows): w white, y the stripe, the right-most column the one
# next to the band. No state stands up over the head or hangs down the body, and each is far shorter than the
# head is tall. rest: the ends lying back, the lower one drooping; trail and flutter: streaming on a run;
# perk, taut, flick and droop are the short ends Zip keeps beside someone: perk level, taut pulled straight
# back by a lunge, flick the upper end thrown back up a frame after a slam, droop slack.
ZIP_TIES = {
    "rest": (0, ("wwwwwwwwww",
                 "....yyyyww",
                 "........yy",
                 ".....yyyww",
                 "...wwwwwww",
                 ".www......")),
    "trail": (0, ("wwwwwwwwwwww",
                  "....yyyyyyww",
                  "..........yy",
                  "......yyyyww",
                  "..wwwwwwwwww")),
    "flutter": (-1, ("www.........",
                     "..wwwwwwwwww",
                     ".....yyyyyww",
                     "..........yy",
                     "......yyyyww",
                     "....wwwwwwww",
                     "..www.......")),
    "perk": (0, ("wwwwww",
                 ".yyyww",
                 "....yy",
                 "..yyww",
                 ".wwwww",
                 "w.....")),
    "taut": (0, ("wwwwww",
                 ".yyyww",
                 "....yy",
                 ".yyyww",
                 "wwwwww")),
    "flick": (-1, ("ww....",
                   ".wwwww",
                   "..yyww",
                   "....yy",
                   "..yyww",
                   "wwwwww")),
    "droop": (0, ("..www",
                  ".wyww",
                  "w..yy",
                  "..yww",
                  "..www",
                  ".ww..",
                  ".w...")),
}

# Wide: the same ends as white pixels behind the band, the right-most column the one next to the head,
# ringed in outline; three pixels at the most, so the 16 px Zip never grows wings.
ZIP_TIES_WIDE = {
    "rest": (-1, ("ww.", "..w", "ww.")),
    "trail": (-1, ("ww.", "..w", "ww.")),
    "flutter": (-1, ("w..", ".ww", "ww.")),
    "perk": (-1, ("w.", ".w", "w.")),
    "taut": (0, ("www", "...", "ww.")),
    "flick": (-1, ("w.", ".w", "w.")),
    "droop": (0, (".w", "w.", "w.")),
}


def _ties_mask(table, st, x_right: int, r0: int):
    """A tie state's pixels as ({(x, y)}, {(x, y)} of them the stripe), body-local."""
    dy, rows = table[st]
    cloth, stripe = set(), set()
    for j, row in enumerate(rows):
        for i, ch in enumerate(row):
            if ch == ".":
                continue
            pt = (x_right - (len(row) - 1 - i), r0 + dy + j)
            cloth.add(pt)
            if ch == "y":
                stripe.add(pt)
    return cloth, stripe


def zip_band(f: Frame) -> None:
    fx, ey = _fx_ey(f)
    hr = f.head_right()
    if f.size == "close":
        r0 = ey - 6
        n = hr + 3
        rows = ("k" * n, "k" + "w" * (n - 2) + "k", "k" + "y" * (n - 2) + "k",
                "k" + "w" * (n - 2) + "k", "k" * n)
        for j, row in enumerate(rows):
            f.part(-1, r0 + j, (row,), {"y": 10})
        cloth, stripe = _ties_mask(ZIP_TIES, _zip_ties_state(f), -2, r0)
        gold = f.to_cell(stripe, r0 + 2)
        f.ring_shape(f.to_cell(cloth, r0 + 2), lambda x, y: 10 if (x, y) in gold else 7)
    elif f.size == "wide":
        r0 = ey - 3
        f.part(1, r0, ("w" * (hr - 1), "y" * (hr - 1)), {"y": 10})
        cloth, _ = _ties_mask(ZIP_TIES_WIDE, _zip_ties_state(f), -1, r0)
        f.ring_shape(f.to_cell(cloth, r0 + 1), 7)
    else:
        f.part(1, ey - 2, ("w" + "y" * (hr - 2),), {"y": 10})


def zip_foot(f: Frame, i: int, x0: int, top: int, bot: int) -> None:
    w = f.S["foot_w"]
    if f.size == "close":
        for x in range(x0 + 2, x0 + w - 2):
            f.put(x, bot - 2, 7)
        f.put(x0 + 3, bot - 3, 10)
        f.put(x0 + 4, bot - 3, 10)
    elif f.size == "wide":
        f.put(x0 + 2, bot - 1, 10)
        for x in range(x0 + 1, x0 + w - 1):
            f.put(x, bot, 7)
    else:
        f.put(x0, bot, 7)
        f.put(x0 + 1, bot, 7)
        f.put(x0 - 1, bot, 0)
        f.put(x0 + 2, bot, 0)


def zip_puff(f: Frame, frame: int) -> None:
    """The smoke puff Zip's sneakers leave behind: 0 burst, 1 drift, 2 fade."""
    ax, gy = f.ax, f.ground
    if f.size == "close":
        shapes = [((0.0, -4.0, 3.6, 7), (-6.5, -5.5, 2.6, 6), (-10.5, -3.0, 1.4, 7)),
                  ((-1.0, -6.0, 3.2, 6), (-7.5, -8.0, 2.2, 6), (-11.5, -6.0, 1.0, 6)),
                  ((-2.0, -8.5, 2.2, 6), (-8.5, -10.5, 1.4, 6))][frame]
        for (cx, cy, r, col) in shapes:
            m = disk(ax + cx, gy + cy, r + 1)
            f.fill_shape(m, col, ol=1)
    elif f.size == "wide":
        pats = [(".kk.....", "kwwk.kk.", "kwwkk66k", ".kk..kk."),
                (".kk.kk.", "k66kk6k", "k66k.k.", ".kk...."),
                ("kk.k", "k6k.", ".k..")][frame]
        f.stamp(ax - 3, gy - 2 - len(pats), pats, {"w": 7})
    else:
        f.put(ax - 1, gy - 2, (7, 6, 6)[frame])


PANIC = dict(eyes="wide", brows="worried", mouth="yell", sweat=True)


def zip_rows(ch) -> List[Tuple[str, List[dict]]]:
    b = ch["base"]

    def P(**kw):
        return pose(**{**b, **kw})
    return [
        ("skid", [P(feet="skid", lean=-3, sq=-2, eyes="wide", brows="raised", mouth="o", x_ties="trail", hold=1),
                  P(feet="skid", lean=-4, sq=-3, eyes="wide", brows="raised", mouth="O", x_ties="flutter", hold=2),
                  P(feet="skid", lean=-2, sq=-1, eyes="wide", mouth="O", x_ties="flutter", hold=2),
                  P(lean=-1, sq=1, eyes="open", mouth="o", x_ties="rest", hold=2),
                  P(sq=-1, hold=2)]),
        # Shots 03-04: the wait going sour in steps. 0 the flat squint; then a hop's airborne and landed frame
        # at each stage: 1-2 the flat squint, 3-4 furrowed brows and a tight mouth, 5-6 gritted teeth, 7-8 teeth,
        # crossed eyes, sweat and a shake
        ("impatient", [P(eyes="squint", brows="flat", mouth="flat", hold=6),
                       P(eyes="squint", brows="flat", mouth="flat", lift=1, feet="tuck", hold=2),
                       P(eyes="squint", brows="flat", mouth="flat", sq=-1, hold=2),
                       P(eyes="angry", brows="angry", mouth="flat", lift=1, feet="tuck", hold=2),
                       P(eyes="angry", brows="angry", mouth="flat", sq=-1, hold=2),
                       P(eyes="squint", brows="angry", mouth="teeth", lift=1, feet="tuck", hold=1),
                       P(eyes="squint", brows="angry", mouth="teeth", sq=-1, hold=1),
                       P(eyes="wide", look=(1, 1), look_r=(-1, 1), brows="angry", mouth="teeth", lift=2, feet="tuck", sweat=True, hold=1),
                       P(eyes="angry", brows="angry", mouth="teeth", sq=-2, sweat=True, x=1, hold=1)]),
        # Shot 03's fake-out: the grin back and the body stretched up under the picture. Shot 04's: no stretch,
        # a side-eye up at it with one brow raised, then the face hardening as it fails
        ("hope_up", [P(look=(1, -1), brows="raised", mouth="grin", x_face_dy=-1, sq=3, hold=4)]),
        ("side_eye", [P(eyes="half", look=(1, -1), brows="skeptical", mouth="flat", hold=2),
                      P(eyes="half", look=(1, -1), brows="skeptical", mouth="flat", sq=1, hold=4)]),
        ("harden", [P(eyes="squint", brows="angry", mouth="flat", sq=-1, hold=2),
                    P(eyes="angry", brows="angry", mouth="flat", sq=-2, hold=4)]),
        # The presses beside Moy keep the ties short and behind the head: level on the ready and the rear-back,
        # pulled straight back by the lunge, thrown back up a frame after the contact
        ("press", [P(eyes="squint", look=(1, 1), mouth="flat", x_ties="perk", hold=2),
                   P(eyes="squint", look=(1, 1), mouth="flat", lean=-3, sq=2, x=-1, x_ties="perk", hold=2),
                   P(eyes="angry", look=(1, 1), mouth="teeth", lean=5, sq=-1, x=1, x_ties="taut", hold=1),
                   P(eyes="closed", mouth="teeth", lean=9, sq=-1, x=2, hold=2, x_contact="corner", x_ties="taut"),
                   P(eyes="open", mouth="flat", lean=-1, sq=2, x_ties="flick", hold=1),
                   P(eyes="squint", look=(-1, 0), mouth="flat", sq=-1, x_ties="perk", hold=2)]),
        ("feral_press", [P(eyes="wide", look=(1, 1), look_r=(-1, -1), mouth="teeth", lean=-3, sq=2, x=-1,
                           x_ties="flick", hold=1),
                         P(eyes="angry", mouth="yell", lean=9, sq=-3, x=2, hold=1, x_contact="corner", x_ties="taut"),
                         P(eyes="wide", look=(1, 1), look_r=(1, -1), mouth="yell", lean=-1, sq=2, sweat=True,
                           x_ties="flick", hold=1),
                         P(eyes="closed", mouth="teeth", lean=10, sq=-4, x=2, sweat=True, hold=1, x_contact="corner",
                           x_ties="taut")]),
        ("tense", [P(eyes="wide", brows="raised", mouth="tremble", lean=4, look=(1, 0), sq=1, x_ties="perk", hold=6)]),
        ("relief", [P(eyes="closed", brows="flat", mouth="o", sq=-3, x_ties="droop", hold=3),
                    P(eyes="half", brows="flat", mouth="flat", sq=-3, x_ties="droop", hold=2)]),
        ("twitch", [P(eyes="wide", brows="raised", mouth="teeth", sq=2, hold=1),
                    P(eyes="squint", brows="angry", mouth="teeth", sq=-1, x=1, hold=1),
                    P(eyes="wide", look=(1, -1), look_r=(-1, 1), brows="raised", mouth="teeth", x=-1, hold=1)]),
        ("panic_lean", [P(lean=-2, eyes="wide", brows="raised", mouth="O", look=(-1, 0), sq=2, hold=1),
                        P(lean=-4, eyes="wide", brows="worried", mouth="yell", look=(-1, 0), sq=-1, sweat=True,
                          hold=4)]),
        ("run_panic", [P(feet="run_a", lean=2, sq=-1, hold=1, **PANIC),
                       P(feet="tuck", lean=2, lift=3, sq=1, hold=1, **PANIC),
                       P(feet="run_b", lean=2, sq=-1, hold=1, **PANIC),
                       P(feet="tuck", lean=2, lift=3, sq=1, hold=1, **PANIC)]),
        # Shot 06 after the burst: the recoil on the bench away from A, the shiver watching Moy tumble, the
        # panicked hop down off the bench (crouch, spring, tuck, land, settle), the stare at Moy and the gulp
        ("recoil", [P(eyes="wide", brows="raised", mouth="O", sq=3, lean=-3, x=-1, x_ties="droop", hold=1),
                    P(eyes="wide", brows="raised", mouth="o", sq=1, lean=-4, x=-2, x_ties="perk", hold=5)]),
        ("shiver_watch", [P(eyes="wide", look=(1, 1), brows="worried", mouth="tremble", lean=-2, x=-2, sweat=True,
                            x_ties="perk", hold=1),
                          P(eyes="wide", look=(1, 1), brows="worried", mouth="tremble", lean=-2, x=-1, sweat=True,
                            x_ties="perk", hold=1)]),
        ("hop_down", [P(sq=-3, eyes="wide", brows="worried", mouth="tremble", sweat=True, hold=2),
                      P(sq=3, lift=3, feet="tuck", **{**PANIC, "mouth": "tremble"}, hold=1),
                      P(lift=7, feet="tuck", **{**PANIC, "mouth": "o"}, hold=2),
                      P(sq=-3, eyes="wide", brows="worried", mouth="tremble", sweat=True, hold=1),
                      P(sq=1, eyes="wide", brows="worried", mouth="tremble", sweat=True, hold=1)]),
        ("gulp", [P(eyes="wide", look=(1, 0), brows="raised", mouth="flat", hold=3),
                  P(eyes="wide", look=(1, 0), brows="raised", mouth="flat", sq=2, hold=1),
                  P(eyes="wide", look=(1, 0), brows="worried", mouth="tremble", sq=-2, sweat=True, x_sweat_dy=2, hold=1),
                  P(eyes="wide", look=(1, 0), brows="worried", mouth="tremble", sweat=True, x_sweat_dy=4, hold=2)]),
        # Shot 08: a wary look up at the streak coming in
        ("wary_up", [P(eyes="wide", look=(0, -1), brows="worried", mouth="tremble", lean=-1, sweat=True, hold=4),
                     P(eyes="wide", look=(0, -1), brows="worried", mouth="tremble", lean=-1, sq=1, sweat=True, hold=6)]),
        ("guilty_dart", [P(look=(-1, 0), brows="worried", mouth="tremble", sweat=True, hold=3),
                         P(look=(1, 0), brows="worried", mouth="tremble", sweat=True, x_sweat_dy=3, hold=2),
                         P(eyes="half", look=(-1, 1), brows="worried", mouth="tremble", sweat=True, x_sweat_dy=6,
                           hold=3),
                         P(look=(1, 1), brows="worried", mouth="tremble", sweat=True, x_sweat_dy=9, hold=2)]),
        ("guilty", [P(eyes="wide", brows="raised", mouth="flat", sq=-2, hold=2),
                    P(eyes="open", look=(-1, 0), brows="worried", mouth="tremble", hold=2),
                    P(eyes="open", look=(1, 0), brows="worried", mouth="tremble", hold=2),
                    P(eyes="half", look=(-1, 1), brows="worried", mouth="tremble", sweat=True, hold=6)]),
        ("lock_on", [P(eyes="angry", brows="angry", look=(1, 1), mouth="teeth", sq=-1, x_ties="perk", hold=2),
                     P(eyes="angry", brows="angry", look=(1, 1), mouth="teeth", sq=-2, lean=1, x_ties="perk", hold=6)]),
        ("hyped", [P(eyes="open", look=(1, 0), mouth="grin", hold=3),
                   P(eyes="happy", mouth="grin", lift=2, feet="tuck", sq=2, hold=2)]),
        ("puff", [pose(x_only="puff", x_frame=0, hold=1), pose(x_only="puff", x_frame=1, hold=2),
                  pose(x_only="puff", x_frame=2, hold=2)]),
        # Shots 02-04: watching the game on the glass, up and toward Moy's side: a breath, the same with the
        # grin gone once it has frozen, the flat wait on the ring, and a bounce at each of the little Moy's jumps
        ("watch", [P(look=(1, -1), mouth="grin", x_face_dy=-1, hold=6),
                   P(look=(1, -1), mouth="grin", x_face_dy=-1, sq=-1, hold=6)]),
        ("watch_huh", [P(look=(1, -1), brows="raised", mouth="o", x_face_dy=-1, hold=6),
                       P(look=(1, -1), brows="raised", mouth="o", x_face_dy=-1, sq=-1, hold=6)]),
        ("wait_up", [P(look=(1, -1), brows="flat", mouth="flat", x_face_dy=-1, hold=6),
                     P(look=(1, -1), brows="flat", mouth="flat", x_face_dy=-1, sq=-1, hold=6)]),
        ("watch_hop", [P(look=(1, -1), mouth="grin", x_face_dy=-1, sq=-2, hold=2),
                       P(look=(1, -1), mouth="grin", x_face_dy=-1, sq=2, lift=3, feet="tuck", hold=1),
                       P(eyes="happy", mouth="grin", x_face_dy=-1, lift=6, feet="tuck", hold=2),
                       P(look=(1, -1), mouth="grin", x_face_dy=-1, sq=-2, hold=1),
                       P(look=(1, -1), mouth="grin", x_face_dy=-1, sq=1, hold=2)]),
    ]


# ---- Chill: shades, tapping foot ---------------------------------------------

CHILL_SHADES_CLOSE = (
    "kkkkkkkkkkkkkkkkkkkkkk",
    "kknnnnnnnnkknnnnnnnnkk",
    ".knnnnnnnnkknnnnnnnnk.",
    ".knnnnnnnnkknnnnnnnnk.",
    ".knnnnnnnnk.knnnnnnnk.",
    "..knnnnnnnk.knnnnnnk..",
    "...kkkkkkk...kkkkkkk..",
)
CHILL_GLINT_CLOSE = ((6, 1), (5, 2), (4, 3), (3, 4), (8, 2), (7, 3), (6, 4),
                     (16, 1), (15, 2), (14, 3), (13, 4))


def chill_shades(f: Frame) -> None:
    fx, ey = _fx_ey(f)
    glint = f.p.get("x_glint")
    gcol = 7 if glint else 27
    if f.back:
        if f.size == "close":
            f.part(0, ey - 1, ("k" * (f.W),))
        else:
            f.part(0, ey - 1, ("k" * f.W,))
        return
    if f.size == "close":
        rows = [list(r) for r in CHILL_SHADES_CLOSE]
        for (c, r) in CHILL_GLINT_CLOSE:
            rows[r][c] = "g"
        rows = ["".join(r) for r in rows]
        f.part(-1 + fx, ey - 1, rows, {"n": 1, "g": gcol}, rigid_row=ey + 2)
        if glint:
            x, y = f.at(8 + fx, ey - 3)
            for dx, dy in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)):
                f.put(x + dx, y + dy, 7)
    elif f.size == "wide":
        f.part(-1 + fx, ey - 1, ("kkkkkkkkkkkkkk", "kngnkkngnk", "kgnnkkgnnk", ".kkkkkkkkk"),
               {"n": 1, "g": gcol}, rigid_row=ey)
        if glint:
            x, y = f.at(3 + fx, ey - 2)
            f.put(x, y, 7)
    else:
        f.part(0, ey - 1, ("kkkkkkk", "kngkngk", "kkkkkk"), {"n": 1, "g": gcol}, rigid_row=ey)


# Chill's tapping foot at 32 px, heel on the ground: per row up from the sole,
# (heel x, toe x) from the foot's left. x_tap 1 rests the toe tipped up a little,
# 2 lifts it high; at 16 px, 1 is the plain foot and 2 the toe-up foot.
CHILL_TAP_CLOSE = {
    1: ((1, 5), (0, 7), (0, 9), (0, 10), (0, 10), (1, 10), (2, 9)),
    2: ((1, 3), (0, 5), (0, 7), (0, 9), (0, 11), (1, 12), (3, 12), (6, 11), (8, 10)),
}


CHILL_TAP_WIDE = ("....kk.", "..kkFFk", "kkFFFk.", ".kkkk..")


def chill_foot(f: Frame, i: int, x0: int, top: int, bot: int) -> bool:
    tap = f.p.get("x_tap", 0)
    if i != 1 or not tap or f.p["feet"] not in ("stand",) or f.lift > 0:
        return False
    if f.size == "close":
        rows = CHILL_TAP_CLOSE[tap]
        m = set()
        for j, (a_, b_) in enumerate(rows):
            for x in range(a_, b_ + 1):
                m.add((x0 + 3 + x, bot - j))
        f.fill_shape(m, "F", ol=2, open_row=bot - len(rows))
        return True
    if f.size == "wide":
        if tap == 1:
            f._plain_foot(x0 + 1, top, bot)
        else:
            f.stamp(x0 + 1, bot - 3, CHILL_TAP_WIDE, {"F": "F"})
        return True
    return False


def chill_rows(ch) -> List[Tuple[str, List[dict]]]:
    b = ch["base"]

    def P(**kw):
        return pose(**{**b, **kw})
    return [
        ("lounge", [P(feet="sit", lean=-3, sq=-2, mouth="smirk", hold=8),
                    P(feet="sit", lean=-3, sq=-1, mouth="smirk", x_glint=1, hold=2)]),
        ("foot_tap", [P(x_tap=1, hold=2), P(x_tap=2, hold=2), P(x_tap=1, hold=2), P(x_tap=2, sq=-1, hold=2)]),
        ("cool_nod", [P(hold=3), P(sq=-2, lean=1, hold=2), P(sq=1, hold=2), P(x_glint=1, hold=3)]),
        ("glint", [P(hold=4), P(x_glint=1, hold=2), P(hold=4)]),
        ("moved", [P(mouth="tremble", sq=-1, hold=4), P(mouth="smile", sq=1, hold=4)]),
    ]


# ---- Doodle: beret, brush, splatters, grey -------------------------------

# The beret: a soft pink dome overhanging the head on both sides over a narrower dark
# band, its stalk left of centre. Per close row from the top: (left inset, right inset)
# over local x -3 .. head_right + 3; the last row lies on the head's top outline.
DOODLE_BERET_CLOSE = ((7, 7), (4, 4), (2, 2), (1, 1), (0, 0), (0, 0), (0, 0), (0, 0),
                      (2, 2), (2, 2), (3, 3))
DOODLE_BERET_BAND = 7         # the first band row
DOODLE_BERET_WIDE = (
    "....k........",
    "..kkkkkkkkk..",
    ".kpppppppppk.",
    "kpppppppppppk",
    "kkkqqqqqqqkkk",
    "..kkkkkkkkk..",
)
DOODLE_BERET_FAR = ("..kkk..", ".kpppk.", "kpppppk")
# Paint dots: (body-local x, y, rows) per size; a row's letters are palette roles.
DOODLE_DOTS = {
    "close": ((20, 11, (".ccc.", "ccccc", "ccccc", "ccccc", ".ccc.")), (24, 17, ("cc", "cc")),
              (25, 10, ("e",)), (16, 16, (".rrr.", "rrrrr", "rrrrr", "rrrrr", ".rrr.")),
              (3, 17, ("gg", "gg"))),
    "wide": ((10, 6, ("cc", "cc")), (12, 8, ("c",)), (11, 5, ("e",)), (9, 9, ("r",)), (2, 10, ("g",))),
    "far": ((5, 4, ("r",)),),
}


def doodle_beret(f: Frame) -> None:
    fx, ey = _fx_ey(f)
    hr = f.head_right()
    up = f.p.get("x_beret_up", 0)       # close px the beret pops up off the head (a gasp)
    if f.size == "close":
        top = 2 - len(DOODLE_BERET_CLOSE) - up
        m = set()
        for j, (li, ri) in enumerate(DOODLE_BERET_CLOSE):
            for x in range(-3 + li, hr + 4 - ri):
                m.add((x, top + j))
        cm = f.to_cell(m, 0)
        edge = edge_of(cm, 2)
        for (x, y) in cm:
            ly = y - f.by
            f.put(x, y, 0 if (x, y) in edge else ("Q" if ly >= top + DOODLE_BERET_BAND else "P"))
        for (x, y) in f.to_cell({(7, top - 1), (7, top - 2), (8, top - 2)}, 0):
            f.put(x, y, 0)
    elif f.size == "wide":
        rows = DOODLE_BERET_WIDE
        if hr != 9:
            rows = [r[:6] + r[6] * (hr - 9) + r[6:] if hr > 9 else r[:6] + r[6 - hr + 9:] for r in rows]
        f.part(-1, 3 - len(rows) - sc(up, f.d), rows, {"p": "P", "q": "Q"}, rigid_row=0)
    else:
        f.part(-1, 1 - len(DOODLE_BERET_FAR) - sc(up, f.d), DOODLE_BERET_FAR, {"p": "P"}, rigid_row=0)


def doodle_splatters(f: Frame) -> None:
    if f.back:
        return
    fx = (f.W - f.S["W"]) // 2
    grey = f.p.get("x_grey")
    keys = {"c": 12, "e": 14, "r": 8, "g": 11} if not grey else dict.fromkeys("cerg", 5)
    for (lx, ly, rows) in DOODLE_DOTS[f.size]:
        for j, row in enumerate(rows):
            for i, ch in enumerate(row):
                if ch == ".":
                    continue
                for (x, y) in f.to_cell({(lx + fx + i, ly + j)}, ly + j):
                    if f.g.get(x, y) == f.color("B"):
                        f.put(x, y, keys[ch])


def doodle_brush(f: Frame) -> None:
    import math
    st = f.p.get("x_brush", "back")
    if st == "none":
        return
    grey = bool(f.p.get("x_grey"))
    angle = {"back": -66.0, "dab": -50.0}[st]
    a = math.radians(angle)
    u = (math.cos(a), math.sin(a))
    k = 1.0 / f.d
    base = (17.7 * k + (f.W - f.S["W"]), 23.3 * k)
    L = 30.0 * k
    tip = (base[0] + u[0] * L, base[1] + u[1] * L)
    rigid = int(base[1])
    if f.size == "far":
        x, y = int(tip[0]), int(tip[1]) + 1
        for (cx, cy) in f.to_cell({(x, y), (x - 1, y + 1)}, rigid):
            f.put(cx, cy, 12 if not grey else 6)
        f.meta["prop_tip"] = list(next(iter(f.to_cell({(x, y)}, rigid))))
        return
    at = lambda t: (base[0] + u[0] * t * L, base[1] + u[1] * t * L)
    if f.size == "close":
        handle = seg(base, at(0.6), 1.1)
        ferrule = seg(at(0.6), at(0.75), 1.7)
        bristle = seg(at(0.75), at(0.85), 2.1) | seg(at(0.85), at(0.97), 1.0)
    else:
        handle = seg(base, at(0.56), 0.75)
        ferrule = seg(at(0.56), at(0.72), 0.75)
        bristle = seg(at(0.72), at(0.95), 0.8)
    hc, fc_, bc = (f.to_cell(m, rigid) for m in (handle, ferrule, bristle))

    def col(x, y):
        if (x, y) in bc:
            return 12 if not grey else 6
        if (x, y) in fc_:
            return 6 if not grey else 5
        return 4 if not grey else 5
    f.ring_shape(hc | fc_ | bc, col)
    tx, ty = f.to_cell({(int(tip[0]), int(tip[1]))}, rigid).pop()
    f.meta["prop_tip"] = [tx, ty]


def doodle_rows(ch) -> List[Tuple[str, List[dict]]]:
    b = ch["base"]

    def P(**kw):
        return pose(**{**b, **kw})

    def G(**kw):
        return P(x_grey=1, **kw)
    # The front frames of a spin take the row's face; the grey spin keeps the grey rows' scowl to its end.
    # The edge-on frames are the back view squeezed narrow (no face shows side-on), so the turn reads as one
    # whip round: front, edge (the brush hidden behind the body), back (the brush riding up its back at
    # rest), edge the other way, front. Nothing juts from the body's side, so nothing reads as an arm.
    spin = lambda mk, **face: [mk(hold=1, **face), mk(view="back", sq=8, x_brush="none", hold=1),
                               mk(view="back", hold=1),
                               mk(facing=-1, view="back", sq=8, hold=1),
                               mk(hold=2, **face)]
    return [
        ("paint_dab", [P(eyes="happy", hold=2),
                       P(eyes="happy", lean=-2, sq=-1, hold=2),
                       P(eyes="happy", mouth="tongue", lean=3, sq=1, x_brush="dab", hold=1),
                       P(eyes="happy", mouth="tongue", lean=2, x_brush="dab", hold=3),
                       P(mouth="tongue", hold=2)]),
        ("gasp", [P(eyes="wide", brows="raised", mouth="o", sq=2, lift=1, hold=1),
                  P(eyes="wide", brows="raised", mouth="O", sq=3, lift=2, feet="tuck", hold=4)]),
        ("glare", [P(eyes="angry", brows="angry", mouth="frown", look=(1, 1), sq=-1, hold=6)]),
        ("spin", spin(P)),
        ("grey_idle", [G(mouth="frown", eyes="angry", brows="angry", hold=6),
                       G(mouth="frown", eyes="angry", brows="angry", sq=-1, hold=6)]),
        ("grey_check", [G(look=(0, 1), brows="raised", mouth="flat", sq=-1, lean=2, x_face_dy=2, hold=3),
                        G(look=(0, 1), brows="raised", mouth="o", sq=-2, lean=3, x_face_dy=2, hold=3)]),
        ("grey_gasp", [G(eyes="wide", brows="raised", mouth="o", sq=2, lift=1, x_beret_up=2, hold=1),
                       G(eyes="wide", brows="raised", mouth="O", sq=3, lift=2, feet="tuck", x_beret_up=6, hold=4)]),
        ("grey_glare", [G(eyes="angry", brows="angry", mouth="frown", look=(1, 1), sq=-1, hold=3),
                        G(eyes="angry", brows="angry", mouth="frown", look=(1, 1), sq=-3, hold=3)]),
        ("grey_spin", spin(G, mouth="frown", eyes="angry", brows="angry")),
        ("starry", [P(eyes="wide", look=(0, -1), mouth="grin", brows="raised", hold=6)]),
    ]


# ---- Boom: headphones ---------------------------------------------------------

_ARC_CACHE: Dict[tuple, Tuple[set, set]] = {}


def _boom_arc(W: int, ey: int, lift: int):
    key = (W, ey, lift)
    if key not in _ARC_CACHE:
        p0 = (-0.8, ey + 2.4 - lift)
        p1 = (-1.2, ey - 15.6 - lift)
        p2 = (W + 1.2, ey - 15.6 - lift)
        p3 = (W + 0.8, ey + 2.4 - lift)
        pts = []
        for i in range(161):
            t = i / 160
            mt = 1 - t
            x = mt ** 3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t ** 3 * p3[0]
            y = mt ** 3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t ** 3 * p3[1]
            pts.append((x, y))
        outer, inner = set(), set()
        for y in range(int(ey - 16 - lift), int(ey + 6)):
            for x in range(-4, W + 4):
                px, py = x + 0.5, y + 0.5
                dmin = min((px - a) ** 2 + (py - b) ** 2 for a, b in pts)
                if dmin <= 2.05 ** 2:
                    outer.add((x, y))
                if dmin <= 0.95 ** 2:
                    inner.add((x, y))
        _ARC_CACHE[key] = (outer, inner)
    return _ARC_CACHE[key]


def boom_phones(f: Frame) -> None:
    fx, ey = _fx_ey(f)
    flap = f.p.get("x_flap", 0)
    W = f.W
    if f.size == "close":
        up = (0, 2, 1)[flap]
        out = (0, 1, 2)[flap]
        outer, inner = _boom_arc(W, ey, up)
        oc = f.to_cell(outer, ey - 4)
        ic = f.to_cell(inner, ey - 4)
        for (x, y) in oc:
            f.put(x, y, 5 if (x, y) in ic else 0)
        for side in (-1, 1):
            x0 = -6 - out if side < 0 else W - 2 + out
            m = set()
            prof = (2, 1)
            for j in range(11):
                ins = max(_ins(prof, j), _ins(prof, 10 - j))
                for x in range(x0 + ins, x0 + 8 - ins):
                    m.add((x, ey - 1 - up + j))
            cm = f.to_cell(m, ey + 4)
            edge = edge_of(cm, 2)
            # highlight on the outer face, yellow strip against the head
            hx = x0 + 2 if side < 0 else x0 + 5
            yx = x0 + 5 if side < 0 else x0 + 2
            hl = f.to_cell({(hx, ey + 1 - up + j) for j in range(3)}, ey + 4)
            ys = f.to_cell({(yx, ey + 1 - up + j) for j in range(7)}, ey + 4)
            for (x, y) in cm:
                col = 0 if (x, y) in edge else (7 if (x, y) in hl else (10 if (x, y) in ys else 9))
                f.put(x, y, col)
    elif f.size == "wide":
        up = (0, 1, 1)[flap]
        out = (0, 0, 1)[flap]
        f.part(-1, -1 - up, ("....kkkkkkkk",), rigid_row=0)
        f.part(-1, 0 - up, ("..kkgggggggg",), {"g": 5}, rigid_row=0)
        f.part(-1, 1 - up, (".kgk",), {"g": 5}, rigid_row=1)
        f.part(-1, 2 - up, (".kk",), rigid_row=2)
        f.part(W - 5, -1 - up, ("kkk",), rigid_row=0)  # arc continues over the notch
        f.part(W - 5, 0 - up, ("ggkk",), {"g": 5}, rigid_row=0)
        f.part(W - 4, 1 - up, ("kggk",), {"g": 5}, rigid_row=1)
        f.part(W - 2, 2 - up, ("kgk",), {"g": 5}, rigid_row=2)
        f.part(W - 1, 3 - up, ("kk",), rigid_row=3)
        for x0 in (-1 - out, W - 2 + out):
            f.part(x0, ey - 1 - up, ("kkk", "kok", "kok", "kok", "kkk"), {"o": 9}, rigid_row=ey)
    else:
        f.part(1, 0 - (1 if flap else 0), ("kggggk",), {"g": 5}, rigid_row=0)
        for x0 in (-1 - (1 if flap else 0), W - 1 + (1 if flap else 0)):
            f.part(x0, 1, ("k", "o", "o", "k"), {"o": 9}, rigid_row=2)


def boom_rows(ch) -> List[Tuple[str, List[dict]]]:
    b = ch["base"]

    def P(**kw):
        return pose(**{**b, **kw})
    return [
        # The breath in (a stretch), then the cheeks puffed huge: the body swollen wide and short, blushing, the headphones
        # lifted off the head by the swell
        ("inhale", [P(eyes="closed", mouth="o", sq=2, lift=1, planted=True, hold=1),
                    P(eyes="closed", brows="raised", mouth="flat", sq=-5, blush=True, x_flap=1, hold=6)]),
        ("bellow", [P(eyes="happy", brows="angry", mouth="bellow", sq=-3, x_flap=1, hold=1),
                    P(eyes="happy", brows="angry", mouth="bellow", sq=-2, x_flap=2, x=1, hold=1),
                    P(eyes="happy", brows="angry", mouth="bellow", sq=-3, x_flap=1, hold=1),
                    P(eyes="happy", brows="angry", mouth="bellow", sq=-2, x_flap=2, x=-1, hold=1)]),
        ("look_up_hush", [P(look=(0, -1), eyes="wide", brows="raised", mouth="o", sq=1, x_face_dy=-2, hold=6)]),
        # Shot 11: out of the curtains puzzled at the silence, a frown up at the dead marquee, spent after the
        # roar, and a blink up at the cloud that keeps the hushed face
        ("walk_glum", [P(feet="walk_a", brows="skeptical", mouth="flat", hold=2),
                       P(feet="pass_l", lift=1, planted=True, brows="skeptical", mouth="flat", hold=2),
                       P(feet="walk_b", brows="skeptical", mouth="flat", hold=2),
                       P(feet="pass_r", lift=1, planted=True, brows="skeptical", mouth="flat", hold=2)]),
        ("frown_up", [P(look=(0, -1), brows="skeptical", mouth="flat", lean=-1, x_face_dy=-2, hold=2),
                      P(look=(0, -1), brows="angry", mouth="frown", lean=-1, sq=-1, x_face_dy=-2, hold=6)]),
        ("spent", [P(eyes="half", brows="flat", mouth="o", sq=-3, hold=1),
                   P(eyes="half", brows="flat", mouth="O", sq=-1, hold=1)]),
        ("hush_blink", [P(look=(0, -1), eyes="half", brows="raised", mouth="o", sq=1, x_face_dy=-2, hold=1),
                        P(eyes="blink", brows="raised", mouth="o", sq=1, x_face_dy=-2, hold=1),
                        P(look=(0, -1), eyes="half", brows="raised", mouth="o", sq=1, x_face_dy=-2, hold=1)]),
        ("whisper", [P(eyes="happy", mouth="o", sq=-1, hold=4)]),
    ]


# ---- Grim: black hat, straight hem, the bunny under the hat --------------------

# The hat in the vector rig's 160-unit space (grim.svg's), its tilt about (60, 20)
# eased from -7 to -4 degrees so the brim's slope reads at 32 px.
GRIM_HAT_CROWN = ((26, 20), (25, 0), (27, -28), (32, -37), (42, -40), (56, -40), (61, -38.5),
                  (66, -40), (80, -40), (90, -38), (95, -28), (97, 0), (96, 20))
GRIM_HAT_BAND = ((18, 4), (104, 4), (104, 18), (18, 18))
GRIM_HAT_BRIM = ((-14, 22), (-12, 17), (-4, 14.5), (10, 14), (110, 14), (130, 14.5), (136, 18),
                 (136, 22), (134, 28), (120, 32.5), (106, 34), (14, 34), (-2, 32.5), (-12, 28))
# x_hat: (dy, extra tilt in degrees). dy is in close px, halved or quartered at the
# smaller sizes, or per size (close, wide, far); "perch" balances the brim on the
# ear tips of the bunny sitting on Grim's head.
GRIM_HAT_STATE = {"on": (0, 0), "sink": (2, 0), "down": (10, -4), "pop": (-4, -8), "lift": (-8, -3),
                  "perch": ((-17, -9, -6), -3)}
GRIM_HAT_WIDE = (
    "....kkkkkk......",
    "...kcccccck.....",
    "...kcccccck.....",
    "...kbbbbbbk.....",
    ".kkkkkkkkkkkkkkk",
    "krrrrrrrrrrrrrrk",
    ".kkkkkkkkkkkkkk.",
)
GRIM_HAT_FAR = (
    "..kkk.....",
    ".kbbbk....",
    "kkkkkkkkkk",
)
# The plush bunny on Grim's head (x_bunny "reveal"): p pink, i inner ear, w muzzle.
GRIM_BUNNY = {
    "close": (
        "..kk...kk..",
        ".kpik.kipk.",
        ".kpik.kipk.",
        ".kpik.kipk.",
        "..kpkkkpk..",
        ".kpppppppk.",
        "kpppppppppk",
        "kppkpppkppk",
        "kppppkppppk",
        "kppwwwwwppk",
        ".kpwwwwwpk.",
    ),
    "wide": (
        ".kk.kk.",
        ".kikik.",
        ".kpkpk.",
        "kpppppk",
        "kpkpkpk",
        "kppwppk",
        ".kwwwk.",
    ),
    "far": ("p.p", "ppp", "ppp", "ppp"),
}
GRIM_BUNNY_X = {"close": 4, "wide": 1, "far": 1}


def _grim_hat_state(f: Frame) -> Tuple[int, int]:
    dy, tilt = GRIM_HAT_STATE[f.p.get("x_hat", "on")]
    if isinstance(dy, tuple):
        return dy[SIZE_NAMES.index(f.size)], tilt
    return sc(dy, f.d), tilt


def _grim_hat_masks(f: Frame):
    """Crown, band and brim of the close hat as body-local pixel sets."""
    import math
    dy, extra = _grim_hat_state(f)
    fx = (f.W - f.S["W"]) // 2
    a = math.radians(-4 + extra)
    ca, sa = math.cos(a), math.sin(a)

    def tr(pts, thick=1.0):
        out = []
        for (u, v) in pts:
            v = 24 + (v - 24) * thick
            ru = 60 + (u - 60) * ca - (v - 20) * sa
            rv = 20 + (u - 60) * sa + (v - 20) * ca
            out.append(((ru - 15) * 0.2154 + fx, (rv - 15) * 0.2167 + dy))
        return out
    return (poly(tr(GRIM_HAT_CROWN)), poly(tr(GRIM_HAT_BAND)),
            poly(tr(GRIM_HAT_BRIM, 1.45)))


def grim_ears(f: Frame) -> None:
    """The plush bunny's ears poking up through the hat's crown (x_bunny 1..3)."""
    lvl = f.p.get("x_bunny", 0)
    if not isinstance(lvl, int) or not lvl:
        return
    dy, _ = _grim_hat_state(f)
    if f.size == "close":
        crown, _, _ = _grim_hat_masks(f)
        h = (0, 2, 4, 6)[lvl]
        for (x0, lean) in ((7, -1), (11, 1)):
            top = min(y for (x, y) in crown if x in (x0, x0 + 1))
            m, inner = set(), set()
            for j in range(h + 2):
                y = top + 1 - j
                dx = lean if j >= 5 else 0
                m |= {(x0 + dx, y), (x0 + 1 + dx, y)}
                if 1 <= j < h:
                    inner.add((x0 + (1 if lean < 0 else 0) + dx, y))
            m |= {(x0, top + 2), (x0 + 1, top + 2)}
            ic = f.to_cell(inner, 0)
            f.ring_shape(f.to_cell(m, 0), lambda x, y: 15 if (x, y) in ic else 14)
    elif f.size == "wide":
        rows = (".kk..kk.",) + ("kiikkiik" if lvl == 3 else "kppkkppk",) + ("kppkkppk",) * (lvl - 1)
        f.part(0, -6 + dy - lvl, rows, {"p": 14, "i": 15}, rigid_row=0)
    else:
        f.part(0, -3 + dy - (lvl == 3), ("e.e",) * (1 + (lvl == 3)), {"e": 14}, rigid_row=0)


def grim_bunny(f: Frame) -> None:
    """The whole plush bunny sitting on Grim's head (x_bunny "reveal")."""
    if f.p.get("x_bunny") != "reveal":
        return
    fx = (f.W - f.S["W"]) // 2
    rows = GRIM_BUNNY[f.size]
    f.part(GRIM_BUNNY_X[f.size] + fx, -len(rows), rows, {"p": 14, "i": 15, "w": 7}, rigid_row=0)


def grim_hat(f: Frame) -> None:
    dy, _ = _grim_hat_state(f)
    if f.size == "close":
        crown, band, brim = _grim_hat_masks(f)
        cc = f.to_cell(crown, 0)
        edge = edge_of(cc, 2)
        bc = f.to_cell(band, 0)
        for (x, y) in cc:
            f.put(x, y, 0 if (x, y) in edge else (51 if (x, y) in bc else 55))
        f.fill_shape(f.to_cell(brim, 0), 54, ol=2)
        if f.p.get("x_hat") == "perch":
            fx = (f.W - f.S["W"]) // 2
            for (x, y) in ((-3, -24), (-2, -23), (5, -30), (5, -29), (23, -27), (22, -26)):
                f.part(x + fx, y, ("k",), rigid_row=0)
    elif f.size == "wide":
        fx = (f.W - f.S["W"]) // 2
        f.part(-3 + fx, -5 + dy, GRIM_HAT_WIDE, {"c": 55, "b": 51, "r": 54}, rigid_row=0)
    else:
        f.part(-2, -2 + dy, GRIM_HAT_FAR, {"b": 51}, rigid_row=0)


def grim_hem(f: Frame) -> None:
    """The straight hem band across the bottom of the body."""
    W, H = f.W, f.H
    if f.size == "close":
        m = set()
        for y in range(H - 7, H):
            ins = {H - 1: 3, H - 2: 1}.get(y, 0)
            for x in range(-1 + ins, W + 1 - ins):
                m.add((x, y))
        f.fill_shape(f.to_cell(m, H - 4), 54, ol=2)
    elif f.size == "wide":
        f.part(0, H - 3, ("k" * W, "k" + "h" * (W - 2) + "k"), {"h": 54}, rigid_row=H - 3)


def grim_rows(ch) -> List[Tuple[str, List[dict]]]:
    b = ch["base"]

    def P(**kw):
        return pose(**{**b, **kw})
    return [
        ("stare", [P(hold=6), P(eyes="squint", hold=6), P(eyes="squint", look=(0, 1), hold=6)]),
        ("glare", [P(eyes="angry", brows="angry", sq=-1, lean=1, hold=8)]),
        ("smirk", [P(eyes="squint", mouth="smirk", hold=4), P(eyes="squint", mouth="smirk", sq=-1, hold=3),
                   P(eyes="squint", mouth="smirk", sq=1, hold=6)]),
        ("turn_away", [P(eyes="squint", mouth="smirk", hold=2), P(facing=-1, eyes="squint", mouth="smirk", hold=2),
                       P(facing=-1, view="back", hold=2),
                       P(facing=-1, view="back", feet="walk_a", hold=2),
                       P(facing=-1, view="back", feet="pass_l", lift=1, planted=True, hold=2),
                       P(facing=-1, view="back", feet="walk_b", hold=2)]),
        ("away_ears", [P(facing=-1, view="back", feet="walk_a", x_bunny=1, hold=2),
                       P(facing=-1, view="back", feet="pass_l", lift=1, planted=True, x_bunny=2, hold=2),
                       P(facing=-1, view="back", feet="walk_b", x_bunny=3, hold=2),
                       P(facing=-1, view="back", feet="pass_r", lift=1, planted=True, x_bunny=3, hold=2)]),
        ("bunny_peek", [P(x_bunny=1, hold=3), P(x_bunny=2, hold=3), P(x_bunny=3, hold=4),
                        P(x_bunny=1, eyes="wide", look=(0, -1), hold=2)]),
        ("deep_sigh", [P(eyes="blink", mouth="frown", sq=1, hold=4),
                       P(eyes="blink", mouth="frown", sq=-2, x_hat="sink", hold=8)]),
        ("sulk", [P(x_hat="sink", mouth="frown", sq=-1, hold=2),
                  P(x_hat="down", mouth="frown", sq=-2, hold=8)]),
        ("hat_pop", [P(eyes="wide", brows="raised", mouth="o", sq=-2, hold=1),
                     P(x_hat="pop", eyes="wide", brows="raised", mouth="O", sq=1, hold=4),
                     P(eyes="wide", mouth="flat", hold=3)]),
        ("bunny", [P(x_hat="pop", x_bunny=2, eyes="wide", look=(0, -1), sq=-2, hold=2),
                   P(x_hat="perch", x_bunny="reveal", eyes="wide", brows="raised", look=(0, -1), mouth="o", hold=4),
                   P(x_hat="perch", x_bunny="reveal", eyes="wide", brows="none", mouth="tremble", blush=True, hold=8)]),
    ]


# ---- Cog: goggles, wrench ------------------------------------------------------------

# Cog's goggles: two round rims (k outline, g grey rim, an inner outline, c pale lens,
# w glint) sharing one outline column at the bridge; the strap's end (s) shows at the left.
COG_GOGGLES_CLOSE = (
    "....kkkkk...kkkkk..",
    "...kgggggk.kgggggk.",
    "..kggkkkggkggkkkggk",
    "kkkgkwcckgkgkwcckgk",
    "sskgkccckgkgkccckgk",
    "kkkgkccckgkgkccckgk",
    "..kggkkkggkggkkkggk",
    "...kgggggk.kgggggk.",
    "....kkkkk...kkkkk..",
)
COG_GOGGLES_WIDE = (
    ".kkkk.kkkk",
    "skwckkkwck",
    ".kcck.kcck",
    ".kkkk.kkkk",
)
# The wrench at 16 px and as the fallen prop: x marks steel, ringed in outline.
COG_WRENCH_WIDE = ("x..x", "xxxx", ".xx.", ".xx.", ".xx.")
COG_WRENCH_PROP_WIDE = (
    ("x..x", "xxxx", ".xx.", ".xx.", ".xx.", ".xx."),
    ("...x..x", "...xxxx", "...xx..", "..xx...", ".xx....", "xx....."),
    ("......x.x", "....xxxxx", "..xxxx...", "xxxx....."),
    ("......xx", "xxxxxxx.", "xxxxxxx.", "......xx"),
)


def cog_goggles(f: Frame) -> None:
    fx, ey = _fx_ey(f)
    down = f.p.get("x_goggles") == "down"
    if f.back:
        r = ey - 6 if not down else ey
        f.part(-1, r, ("k" * (f.W + 2), "s" * (f.W + 2), "k" * (f.W + 2)), {"s": 5}, rigid_row=r)
        return
    keys = {"g": 6, "c": 27, "w": 7, "s": 5}
    if f.size == "close":
        r = -1 if not down else ey - 3
        f.part(-2 + fx, r, COG_GOGGLES_CLOSE, keys, rigid_row=r + 4)
    elif f.size == "wide":
        r = -1 if not down else ey - 1
        f.part(-1 + fx, r, COG_GOGGLES_WIDE, keys, rigid_row=r + 1)
    else:
        r = 0 if not down else ey
        f.part(0, r, ("k6kk6k", "6r66r6"), {"r": 27}, rigid_row=r)


def _wrench_mask(base, angle_deg: float, scale: float):
    """An open-end wrench: handle from base, round head with its jaw slot opening outward."""
    import math
    a = math.radians(angle_deg)
    u = (math.cos(a), math.sin(a))
    v = (-u[1], u[0])
    L = 15.0 * scale
    hc = (base[0] + u[0] * 18.6 * scale, base[1] + u[1] * 18.6 * scale)
    handle = seg(base, (base[0] + u[0] * L, base[1] + u[1] * L), 1.25 * scale)
    head = disk(hc[0], hc[1], 4.3 * scale)
    jaw = set()
    for (x, y) in head:
        px, py = x + 0.5 - hc[0], y + 0.5 - hc[1]
        along = px * u[0] + py * u[1]
        across = px * v[0] + py * v[1]
        if along > -0.4 * scale and abs(across) < 1.45 * scale:
            jaw.add((x, y))
    tip = (hc[0] + u[0] * 3.2 * scale, hc[1] + u[1] * 3.2 * scale)
    return (handle | head) - jaw, tip


def _mask_of(rows, x0: int, y0: int):
    return {(x0 + i, y0 + j) for j, r in enumerate(rows) for i, c in enumerate(r) if c == "x"}


COG_WRENCH_ANGLE = {"back": -62.0, "tilt": -40.0, "reach": -15.0}


def cog_wrench(f: Frame) -> None:
    st = f.p.get("x_wrench", "back")
    if st == "none":
        return
    dW = f.W - f.S["W"]
    if f.size == "close":
        base = (18.1 + dW, 21.3)
        m, tip = _wrench_mask(base, COG_WRENCH_ANGLE[st], 1.0)
        cm = f.to_cell(m, 21)
        f.ring_shape(cm, 6)
        tx, ty = f.to_cell({(int(tip[0]), int(tip[1]))}, 21).pop()
        f.meta["prop_tip"] = [tx, ty]
    elif f.size == "wide":
        hr = f.head_right()
        off = {"back": (0, 0), "tilt": (1, -1), "reach": (2, -1)}[st]
        x0, y0 = hr + 1 + off[0], -2 + off[1]
        f.ring_shape(f.to_cell(_mask_of(COG_WRENCH_WIDE, x0, y0), 2), 6)
        tx, ty = f.to_cell({(x0 + 1, y0)}, 2).pop()
        f.meta["prop_tip"] = [tx, ty]
    else:
        hr = f.head_right()
        f.part(hr + 1, -1, ("6", "6"), rigid_row=0)
        tx, ty = f.to_cell({(hr + 1, -1)}, 0).pop()
        f.meta["prop_tip"] = [tx, ty]


def cog_wrench_prop(f: Frame, frame: int) -> None:
    """The wrench off Cog's back: 0 where it rides on the idle Cog's back (the same pixels, so a shot can swap
    the worn wrench for this one), 1 tipping, 2 falling, 3 flat; it turns about the end of its handle
    (prop_base, which moves left as it turns so the flat wrench stays in the cell)."""
    ang = (COG_WRENCH_ANGLE["back"], -40.0, -15.0, 0.0)[frame]
    ax, gy = f.ax, f.ground
    if f.size == "close":
        S = f.S
        nbx = ax - (S["foot_xl"] + S["foot_xr"] + S["foot_w"] - 1) // 2
        nby = gy - S["foot_below"] - S["H"]
        base = (nbx + 18.1 - 2 * frame, nby + 21.3)     # shifted left as it turns flat, to stay in the cell
        m, tip = _wrench_mask(base, ang, 1.0)
        f.ring_shape(m, 6)
        f.meta["prop_tip"] = [int(tip[0]), int(tip[1])]
        f.meta["prop_base"] = [int(base[0]), int(base[1])]
    elif f.size == "wide":
        rows = COG_WRENCH_PROP_WIDE[frame]
        f.ring_shape(_mask_of(rows, ax - 3, gy - 1 - len(rows)), 6)
    else:
        f.stamp(ax - 1, gy - (3, 2, 2, 1)[frame], (("6", "6", "6"), ("6.", "66"), ("66", "6."), ("666",))[frame])


def cog_rows(ch) -> List[Tuple[str, List[dict]]]:
    b = ch["base"]

    def P(**kw):
        return pose(**{**b, **kw})
    tap = []
    for i in range(3):
        tap += [P(sq=-2, eyes="squint", brows="flat", mouth="flat", hold=2),
                P(sq=2, lift=4, feet="tuck", lean=3, x_wrench="tilt", look=(1, -1), mouth="flat", hold=2)]
    return [
        ("march", [P(feet="walk_a", lean=1, brows="flat", hold=2),
                   P(feet="pass_l", lift=2, planted=True, lean=1, brows="flat", hold=2),
                   P(feet="walk_b", lean=1, brows="flat", hold=2),
                   P(feet="pass_r", lift=2, planted=True, lean=1, brows="flat", hold=2)]),
        ("freeze", [P(look=(0, -1), eyes="wide", brows="raised", mouth="o", sq=2, hold=1),
                    P(look=(0, -1), eyes="wide", brows="raised", mouth="o", sq=1, hold=5)]),
        ("tap_up", tap),
        # Shot 14's first hops, still wide-eyed from Shot 13's freeze
        ("tap_back_wide", [P(sq=-2, look=(0, -1), eyes="wide", brows="raised", mouth="o", hold=2),
                           P(sq=2, lift=6, feet="tuck", look=(0, -1), eyes="wide", brows="raised", mouth="o", hold=2)]),
        # Shot 13's bump of the roll: a real rear-back (stretch, then the wind-up squash), the drive into it
        # (contact), the follow-through and the settle
        ("bump_drive", [P(lean=-4, sq=2, x=-2, brows="flat", mouth="flat", hold=1),
                        P(lean=-3, sq=-3, x=-2, eyes="squint", brows="angry", mouth="flat", hold=1),
                        P(lean=6, sq=1, x=2, eyes="closed", brows="angry", mouth="teeth", x_contact=True, hold=1),
                        P(lean=4, sq=-1, x=3, hold=1),
                        P(lean=1, x=1, hold=1)]),
        ("tap_back", [P(sq=-2, look=(0, -1), brows="raised", mouth="flat", hold=2),
                      P(sq=2, lift=6, feet="tuck", look=(0, -1), brows="raised", mouth="flat", hold=2)]),
        ("shrug", [P(eyes="half", brows="worried", mouth="tremble", sq=-2, hold=2),
                   P(eyes="half", brows="worried", mouth="flat", sq=3, lift=1, planted=True, hold=3),
                   P(eyes="closed", brows="worried", mouth="frown", sq=-2, hold=6)]),
        ("watch_fall", [P(x_wrench="none", look=(1, 0), eyes="wide", brows="raised", mouth="o", hold=3),
                        P(x_wrench="none", look=(1, 1), eyes="wide", brows="raised", mouth="o", sq=-1, hold=6)]),
        ("shrug_bare", [P(x_wrench="none", brows="raised", mouth="flat", sq=-2, hold=2),
                        P(x_wrench="none", brows="raised", mouth="flat", sq=3, lift=1, planted=True, hold=3),
                        P(x_wrench="none", eyes="half", brows="raised", mouth="flat", sq=-2, hold=6)]),
        # Shot 15's first frames: the hop down off the machine after the shrug, landing in a squash
        ("bare_drop", [P(x_wrench="none", eyes="half", brows="raised", mouth="flat", sq=2, lift=4, feet="tuck", hold=2),
                       P(x_wrench="none", eyes="half", brows="raised", mouth="flat", sq=-3, hold=2)]),
        ("bare_look_up", [P(x_wrench="none", look=(0, -1), eyes="wide", brows="raised", mouth="flat", sq=1, hold=6),
                          P(x_wrench="none", look=(0, -1), eyes="wide", brows="worried", mouth="flat", sq=-1, hold=6),
                          P(x_wrench="none", eyes="blink", brows="worried", mouth="flat", sq=-1, hold=1)]),
        ("bare_watch", [P(x_wrench="none", look=(1, 0), brows="raised", mouth="flat", hold=8),
                        P(x_wrench="none", eyes="blink", brows="raised", mouth="flat", hold=1),
                        P(x_wrench="none", look=(1, 0), brows="raised", mouth="smile", hold=6)]),
        ("go_on", [P(x_wrench="none", look=(-1, 0), eyes="happy", mouth="smile", sq=-2, hold=2),
                   P(x_wrench="none", look=(-1, 0), eyes="happy", mouth="grin", sq=2, lift=4, feet="tuck", hold=2),
                   P(x_wrench="none", eyes="happy", mouth="smile", hold=4)]),
        # Shot 14: the look up at each empty socket, sinking a little more after each
        ("search_up", [P(look=(0, -1), brows="raised", mouth="flat", hold=4),
                       P(look=(0, -1), brows="worried", mouth="flat", sq=-1, hold=4),
                       P(look=(0, -1), brows="worried", mouth="frown", sq=-2, hold=4)]),
        ("stays_slump", [P(x_wrench="none", look=(0, -1), eyes="half", brows="worried", mouth="frown", sq=-3, hold=8)]),
        ("goggles_down", [P(x_goggles="down", mouth="grin", hold=6)]),
        ("thinking", [P(eyes="squint", brows="angry", mouth="flat", look=(1, -1), hold=6)]),
        ("track", [P(look=(1, 1), eyes="wide", brows="raised", mouth="o", hold=2),
                   P(look=(1, 0), eyes="wide", brows="raised", mouth="o", hold=3),
                   P(look=(1, 0), eyes="open", brows="raised", mouth="flat", hold=6)]),
        ("point", [P(lean=2, look=(1, 1), mouth="grin", sq=-1, hold=2),
                   P(lean=4, look=(1, 1), eyes="happy", mouth="grin", hold=6)]),
        ("wrench", [pose(x_only="wrench", x_frame=i, hold=2) for i in range(4)]),
    ]


CHARS: Dict[str, dict] = {
    "moy": dict(
        name="moy",
        title="Moy",
        colors=dict(B=13, N=2, S=6, F=2, E=7),
        mouths={"close": {"smile": ("k......k", ".kk..kk.", "..kkkk..")}},
        base={},
        parts=dict(front=(moy_cart,)),
        props=dict(cart=moy_cart_prop),
        signature=moy_rows,
    ),
    "zip": dict(
        name="zip",
        title="Zip",
        colors=dict(B=8, N=2, S=14, F=8, E=7),
        base=dict(mouth="grin", brows="angry"),
        brow_drop={"close": 1},
        margin={"close": 6, "wide": 2},
        parts=dict(outfit=(zip_band,)),
        foot_deco=zip_foot,
        props=dict(puff=zip_puff),
        signature=zip_rows,
    ),
    "chill": dict(
        name="chill",
        title="Chill",
        colors=dict(B=12, N=1, S=21, F=1, E=7),
        base=dict(mouth="smirk", x_tap=1),
        mouths={"wide": {"smirk": ("....k", "kkk..")}},
        parts=dict(outfit=(chill_shades,)),
        foot_draw=chill_foot,
        signature=chill_rows,
    ),
    "doodle": dict(
        name="doodle",
        title="Doodle",
        colors=dict(B=10, N=9, S=10, F=9, E=7, P=14, Q=2),
        grey=dict(B=6, N=5, S=6, F=5, P=6, Q=5),
        headroom={"close": 4},
        margin={"wide": 1},
        base=dict(mouth="tongue"),
        mouths={"close": {"tongue": ("k........k", ".kk....kk.", "...kkkkkk.", "....kttttk",
                                     ".....kttk.", "......kk..")},
                "wide": {"tongue": ("k...k", ".kkkt", "...tt")}},
        parts=dict(back=(doodle_brush,), body=(doodle_splatters,), outfit=(doodle_beret,)),
        signature=doodle_rows,
    ),
    "boom": dict(
        name="boom",
        title="Boom",
        colors=dict(B=11, N=3, S=19, F=3, E=7),
        base=dict(mouth="grin"),
        parts=dict(outfit=(boom_phones,)),
        signature=boom_rows,
    ),
    "grim": dict(
        name="grim",
        title="Grim",
        colors=dict(B=55, N=54, S=55, F=54, E=10),
        headroom={"close": 12, "wide": 6, "far": 2},
        base=dict(eyes="open", brows="flat", mouth="flat"),
        brow_drop={"close": 2, "wide": 1},
        mouths={"close": {"flat": ("kkkkkk",)}, "wide": {"flat": ("kkkk",)},
                "far": {"flat": ("kkk",)}},
        mouth_keys={"k": 7, "w": 0},
        parts=dict(body=(grim_hem,), outfit=(grim_ears, grim_bunny, grim_hat)),
        signature=grim_rows,
    ),
    "cog": dict(
        name="cog",
        title="Cog",
        colors=dict(B=9, N=4, S=15, F=4, E=7),
        base=dict(mouth="smirk"),
        parts=dict(back=(cog_wrench,), outfit=(cog_goggles,)),
        props=dict(wrench=cog_wrench_prop),
        signature=cog_rows,
    ),
}


def char_rows(name: str) -> List[Tuple[str, List[dict]]]:
    ch = CHARS[name]
    return common_rows(ch) + ch["signature"](ch)


# --------------------------------------------------------------------------
# Build: sheets, metadata, review
# --------------------------------------------------------------------------

def render(name: str, p: dict, size: str) -> Tuple[Grid, dict]:
    f = Frame(CHARS[name], p, size)
    g, meta = f.render()
    if g.clipped:
        raise ValueError(f"{name} {size} {p}: {g.clipped} pixels fall outside the cell")
    return g, meta


def build_sheet(name: str, size: str):
    rows = char_rows(name)
    cw, chh = size_spec(name, size)["cell"]
    ncol = max(len(fr) for _, fr in rows)
    sheet = Grid(cw * ncol, chh * len(rows))
    meta_rows = []
    for r, (pname, frames) in enumerate(rows):
        fmeta = []
        for c, p in enumerate(frames):
            g, m = render(name, p, size)
            for y in range(chh):
                for x in range(cw):
                    v = g.px[y * cw + x]
                    if v != TRANSPARENT:
                        sheet.px[(r * chh + y) * sheet.w + c * cw + x] = v
            m = dict(m)
            m["hold"] = p["hold"]
            fmeta.append(m)
        meta_rows.append(dict(pose=pname, frames=fmeta))
    return sheet, meta_rows


def indexed_image(g: Grid) -> Image.Image:
    im = Image.new("P", (g.w, g.h))
    pal: List[int] = []
    for rgb in MOY64_RGB:
        pal.extend(rgb)
    pal.extend((255, 0, 255))
    pal.extend([0, 0, 0] * (256 - 65))
    im.putpalette(pal)
    im.frombytes(bytes(g.px))
    im.info["transparency"] = TRANSPARENT
    return im


def build() -> Tuple[Dict[str, Image.Image], dict]:
    """Every indexed sheet (file name -> image) and the sheets.json document."""
    images: Dict[str, Image.Image] = {}
    doc = dict(
        fps=FPS, transparent_index=TRANSPARENT, palette="MOY64",
        sizes={s: dict(body_grid={"close": 32, "wide": 16, "far": 8}[s]) for s in SIZE_NAMES},
        characters={},
    )
    for name in CHARS:
        entry = {}
        for size in SIZE_NAMES:
            sheet, rows = build_sheet(name, size)
            fname = f"{name}_{size}.png"
            images[fname] = indexed_image(sheet)
            S = size_spec(name, size)
            entry[size] = dict(file=fname, cell=list(S["cell"]), ground_y=S["ground"], rows=rows)
        doc["characters"][name] = entry
    return images, doc


def sheets_json(doc: dict) -> str:
    """sheets.json: one line per frame, so a diff names the frame that moved."""
    def dump(v):
        return json.dumps(v, sort_keys=True, separators=(",", ":"))
    out = ["{"]
    head = {k: v for k, v in doc.items() if k != "characters"}
    for k in sorted(head):
        out.append(f' "{k}": {dump(head[k])},')
    out.append(' "characters": {')
    names = list(doc["characters"])
    for i, name in enumerate(names):
        out.append(f'  "{name}": {{')
        sizes = list(doc["characters"][name])
        for j, size in enumerate(sizes):
            e = doc["characters"][name][size]
            out.append(f'   "{size}": {{"file": {dump(e["file"])}, "cell": {dump(e["cell"])}, '
                       f'"ground_y": {dump(e["ground_y"])}, "rows": [')
            for r, row in enumerate(e["rows"]):
                out.append(f'    {{"pose": {dump(row["pose"])}, "frames": [')
                for c, fr in enumerate(row["frames"]):
                    out.append("     " + dump(fr) + ("," if c < len(row["frames"]) - 1 else ""))
                out.append("    ]}" + ("," if r < len(e["rows"]) - 1 else ""))
            out.append("   ]}" + ("," if j < len(sizes) - 1 else ""))
        out.append("  }" + ("," if i < len(names) - 1 else ""))
    out.append(" }")
    out.append("}")
    text = "\n".join(out) + "\n"
    assert json.loads(text) == json.loads(json.dumps(doc))
    return text


# --------------------------------------------------------------------------
# Review sheets (RGB, x6): for eyes, not for the film
# --------------------------------------------------------------------------

REVIEW_SCALE = 6
REVIEW_BG = (200, 198, 194)
REVIEW_GROUND = (150, 146, 140)
# The front-view panel of each <name>.png (char at translate(64,148) scale(1.12)).
VECTOR_FRONT_BOX = (30, 122, 292, 366)
VECTOR_BODY_PX = 163          # body + feet height of the front view in <name>.png
LINEUP_BOX = (28, 126, 1296, 284)
LINEUP_BODY_PX = 104          # a 1.0-scale body + feet in lineup.png


def _font(px: int):
    from PIL import ImageFont
    try:
        return ImageFont.load_default(size=px)
    except TypeError:
        return ImageFont.load_default()


def _cell_rgba(sheet: Image.Image, name: str, size: str, row: int, col: int) -> Image.Image:
    cw, chh = size_spec(name, size)["cell"]
    return sheet.crop((col * cw, row * chh, (col + 1) * cw, (row + 1) * chh)).convert("RGBA")


def _paste_cell(canvas: Image.Image, cell: Image.Image, x: int, y: int, ground: int,
                anchor=None) -> None:
    k = REVIEW_SCALE
    big = cell.resize((cell.width * k, cell.height * k), Image.NEAREST)
    d = ImageDraw.Draw(canvas)
    gy = y + ground * k
    d.line([(x, gy), (x + big.width - 1, gy)], fill=REVIEW_GROUND, width=2)
    d.rectangle([x, y, x + big.width - 1, y + big.height - 1], outline=(186, 183, 178))
    canvas.paste(big, (x, y), big)
    if anchor is not None:
        axp, ayp = x + anchor[0] * k, y + anchor[1] * k
        d.line([(axp, ayp), (axp, ayp + 8)], fill=(255, 0, 77), width=2)


def review_sheet(name: str, images: Dict[str, Image.Image], doc: dict) -> Image.Image:
    k = REVIEW_SCALE
    entry = doc["characters"][name]
    rows = entry["close"]["rows"]
    label_w, gap = 220, 36
    ncol = max(len(r["frames"]) for r in rows)
    specs = {s: size_spec(name, s) for s in SIZE_NAMES}
    widths = {s: specs[s]["cell"][0] * k for s in SIZE_NAMES}
    heights = {s: specs[s]["cell"][1] * k for s in SIZE_NAMES}
    col_x = {}
    x = label_w
    for s in SIZE_NAMES:
        col_x[s] = x
        x += ncol * widths[s] + gap
    total_w = x
    vec = Image.open(HERE / f"{name}.png").convert("RGB").crop(VECTOR_FRONT_BOX)
    f = (30 * k) / VECTOR_BODY_PX
    vec = vec.resize((round(vec.width * f), round(vec.height * f)), Image.LANCZOS)
    head_h = 90 + max(vec.height, heights["close"]) + 30
    row_h = heights["close"] + 40
    canvas = Image.new("RGB", (max(total_w, label_w + vec.width + 3 * widths["close"]),
                               head_h + row_h * len(rows)), REVIEW_BG)
    d = ImageDraw.Draw(canvas)
    big, small = _font(34), _font(22)
    d.text((16, 12), f"{CHARS[name]['title']}  pixel rig review (x{k})", fill=(0, 0, 0), font=big)
    d.text((16, 56), "vector front view", fill=(40, 40, 40), font=small)
    canvas.paste(vec, (16, 90))
    hx = 16 + vec.width + 40
    for s in SIZE_NAMES:
        sheet = images[entry[s]["file"]]
        cell = _cell_rgba(sheet, name, s, 0, 0)
        d.text((hx, 56), f"{s} idle", fill=(40, 40, 40), font=small)
        _paste_cell(canvas, cell, hx, 90, specs[s]["ground"], entry[s]["rows"][0]["frames"][0]["anchor"])
        hx += widths[s] + gap
    y = head_h
    for r, row in enumerate(rows):
        holds = " ".join(str(fr["hold"]) for fr in row["frames"])
        d.text((16, y + 20), row["pose"], fill=(0, 0, 0), font=big)
        d.text((16, y + 64), f"{len(row['frames'])} fr  hold {holds}", fill=(60, 60, 60), font=small)
        for s in SIZE_NAMES:
            sheet = images[entry[s]["file"]]
            for c, fr in enumerate(entry[s]["rows"][r]["frames"]):
                cell = _cell_rgba(sheet, name, s, r, c)
                _paste_cell(canvas, cell, col_x[s] + c * widths[s], y, specs[s]["ground"], fr["anchor"])
        y += row_h
    return canvas


def lineup_review(images: Dict[str, Image.Image], doc: dict) -> Image.Image:
    k = REVIEW_SCALE
    cw = SIZES["close"]["cell"][0] * k
    chh = SIZES["close"]["cell"][1] * k
    top = 60 + max(size_spec(n, "close")["ground"] for n in CHARS) * k - SIZES["close"]["ground"] * k
    vec = Image.open(HERE / "lineup.png").convert("RGB").crop(LINEUP_BOX)
    f = (30 * k) / LINEUP_BODY_PX
    vec = vec.resize((round(vec.width * f), round(vec.height * f)), Image.LANCZOS)
    w = max(cw * len(CHARS), vec.width) + 32
    canvas = Image.new("RGB", (w, top - 60 + chh + vec.height + 120), REVIEW_BG)
    d = ImageDraw.Draw(canvas)
    d.text((16, 12), f"Moy Island line-up: close idle x{k} over the vector line-up",
           fill=(0, 0, 0), font=_font(34))
    gy = top + SIZES["close"]["ground"] * k
    d.line([(0, gy), (w, gy)], fill=REVIEW_GROUND, width=2)
    for i, name in enumerate(CHARS):
        sheet = images[doc["characters"][name]["close"]["file"]]
        cell = _cell_rgba(sheet, name, "close", 0, 0)
        cell = cell.resize((cell.width * k, cell.height * k), Image.NEAREST)
        canvas.paste(cell, (16 + i * cw, gy - size_spec(name, "close")["ground"] * k), cell)
    canvas.paste(vec, (16, top + chh + 40))
    return canvas


def write_all(out_dir: pathlib.Path = OUT_DIR) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    images, doc = build()
    for fname, im in images.items():
        im.save(out_dir / fname, transparency=TRANSPARENT)
    (out_dir / "sheets.json").write_text(sheets_json(doc))
    for name in CHARS:
        review_sheet(name, images, doc).save(out_dir / f"{name}_review.png")
    lineup_review(images, doc).save(out_dir / "lineup_review.png")


if __name__ == "__main__":
    write_all()
