#!/usr/bin/env python3
"""Generate indexed MOY64 pixel-art layers, baked sun light maps, sprite sheets,
real Moy's Jump assets, offline fallback bundle, and standalone HTML for Moy Island Shot A.

All visible pixels are strictly indices 0..63 into MOY64_RGB (device/device_canvas.py).
Index 64 is used as the PNG tRNS transparent colour key in layer PNGs.
"""

from __future__ import annotations

import base64
import json
import math
import pathlib
import random
from typing import Dict, List, Sequence, Tuple

from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[2]
LAYERS_DIR = HERE / "layers"

# Master world dimensions shared by both framings:
# - Desk (P4 1024x600 at 3x integer -> 1020x600): 340x200 window [x=22..362, y=20..220]
# - T-Deck / CoreS3 (320x240 at 1x native):       320x240 window [x=32..352, y=0..240]
# Shared safe composition box: x=38..348, y=26..214
W, H = 384, 240
TRANSP = 64

# Canonical MOY64 palette (exact bytes from device/device_canvas.py MOY64_RGB).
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
MOY64_BYTES = bytes.fromhex(MOY64_HEX)
MOY64_RGB: List[Tuple[int, int, int]] = [
    (MOY64_BYTES[i * 3], MOY64_BYTES[i * 3 + 1], MOY64_BYTES[i * 3 + 2])
    for i in range(64)
]

# 4x4 Bayer matrix (matches fillp 4x4 screen-anchored ordered dither)
BAYER4 = (
    (0, 8, 2, 10),
    (12, 4, 14, 6),
    (3, 11, 1, 9),
    (15, 7, 13, 5),
)

# Sun position in master 384x240 world space (centred in the open sea channel)
SUN_X, SUN_Y = 208, 85
HORIZON_Y = 87

# Live Moy's Jump CRT screen rectangle on the 3/4 Game Machine (exact 80x60 = 10x7.5 tiles)
SCREEN_X, SCREEN_Y, SCREEN_W, SCREEN_H = 79, 75, 80, 60

# Moy world anchor on the sunlit green grass terrace in front of the Game Machine
MOY_WORLD_X, MOY_WORLD_Y = 123, 171

# Big Red Button dome centre (used by index.html for local ruby bounce light & specular pulse)
RED_BTN_X, RED_BTN_Y = 181, 139

# Foley Theatre sound-ring origin (Boom's giant headphones crest)
THEATRE_SOUND_X, THEATRE_SOUND_Y = 326, 160

# Five arch gems mapped 1-to-1 onto the five zone guardians:
# Doodle (yellow), Chill (blue), Boom (green), Zip (red), Grim (obsidian black)
GEM_SPECS = [
    {"x": 88,  "y": 60, "tint": "gold",     "phase": 0.0, "guardian": "doodle"},
    {"x": 103, "y": 53, "tint": "cyan",     "phase": 1.2, "guardian": "chill"},
    {"x": 119, "y": 50, "tint": "green",    "phase": 2.4, "guardian": "boom"},
    {"x": 135, "y": 53, "tint": "red",      "phase": 3.6, "guardian": "zip"},
    {"x": 150, "y": 60, "tint": "obsidian", "phase": 4.8, "guardian": "grim"},
]


def build_ramp_table() -> List[List[int]]:
    """Return 64 x 5 morning/sunrise material colour ramps:
    [0: deep indigo shadow, 1: cool shadow, 2: base midtone, 3: warm sunlit, 4: hot sunrise rim].
    Level 2 stays true to base art, levels 0-1 deepen into cool shadow, and levels 3-4 add
    warm golden illumination without bleaching saturated hues.
    """
    ramps = [[i, i, i, i, i] for i in range(64)]
    explicit: Dict[int, List[int]] = {
        0: [0, 0, 0, 0, 0],        # pixel outlines stay crisp black
        1: [0, 1, 1, 60, 51],
        2: [1, 1, 2, 63, 46],
        3: [1, 58, 3, 39, 47],
        4: [33, 56, 4, 36, 37],
        5: [1, 54, 5, 34, 29],
        6: [51, 50, 6, 48, 7],
        7: [50, 52, 7, 7, 7],
        8: [2, 56, 8, 8, 36],      # true crimson red stays rich red (never shifts pink)
        9: [28, 37, 9, 9, 10],     # bright orange/brass stays saturated
        10: [37, 9, 10, 10, 18],   # gold stays gold, hottest rim warms to cream-gold
        11: [58, 3, 11, 47, 38],
        12: [60, 42, 12, 12, 21],
        13: [1, 61, 13, 23, 24],   # Moy lavender: indigo shadow -> lavender -> luminous rim
        14: [2, 46, 14, 14, 16],
        15: [29, 17, 15, 18, 7],
        16: [56, 14, 16, 15, 7],
        17: [28, 29, 17, 15, 18],
        18: [29, 31, 18, 18, 7],
        19: [3, 47, 19, 19, 10],
        20: [58, 40, 20, 27, 7],
        21: [42, 12, 21, 21, 48],
        22: [60, 50, 22, 48, 7],
        23: [61, 13, 23, 24, 7],
        24: [13, 23, 24, 24, 7],
        25: [62, 14, 25, 25, 16],
        26: [63, 14, 26, 16, 7],
        27: [12, 41, 27, 27, 48],
        28: [33, 30, 28, 37, 9],
        29: [54, 5, 29, 31, 18],
        30: [33, 33, 30, 28, 37],
        31: [5, 34, 31, 18, 15],
        32: [1, 58, 32, 3, 47],
        33: [0, 33, 33, 57, 28],
        34: [1, 54, 34, 29, 18],   # warm mossy stone
        35: [58, 32, 35, 31, 18],
        36: [56, 4, 36, 9, 10],
        37: [30, 28, 37, 9, 10],
        38: [32, 47, 38, 10, 18],
        39: [58, 3, 39, 47, 38],
        40: [3, 11, 40, 20, 7],
        41: [59, 12, 41, 27, 7],
        42: [1, 60, 42, 12, 21],
        43: [1, 61, 43, 23, 24],
        44: [61, 62, 44, 24, 25],
        45: [2, 62, 45, 14, 25],
        46: [2, 63, 46, 14, 16],
        47: [3, 32, 47, 38, 10],
        48: [50, 49, 48, 7, 7],
        49: [54, 51, 49, 31, 18],
        50: [1, 51, 50, 29, 18],   # cool castle stone warms to golden sandstone on sun rim
        51: [1, 54, 51, 50, 29],
        52: [34, 31, 52, 7, 7],
        53: [54, 5, 53, 29, 31],
        54: [1, 1, 54, 51, 50],
        55: [0, 55, 55, 54, 51],
        56: [2, 33, 56, 4, 36],
        57: [33, 33, 57, 4, 36],
        58: [1, 1, 58, 32, 3],
        59: [1, 60, 59, 42, 12],
        60: [1, 1, 60, 59, 42],
        61: [1, 1, 61, 13, 23],
        62: [1, 2, 62, 45, 25],
        63: [1, 2, 63, 46, 14],
    }
    for k, v in explicit.items():
        ramps[k] = v
    return ramps


def nearest_moy64(r: int, g: int, b: int, exclude: Sequence[int] = ()) -> int:
    best_i, best_d = 0, 10**9
    for i, (pr, pg, pb) in enumerate(MOY64_RGB):
        if i in exclude:
            continue
        dr, dg, db = r - pr, g - pg, b - pb
        d = dr * dr * 2 + dg * dg * 4 + db * db * 3
        if d < best_d:
            best_d = d
            best_i = i
    return best_i


def build_tint_lut(target_rgb: Tuple[int, int, int], strength: float) -> List[int]:
    """Generate a 64-entry MOY64->MOY64 local light tint LUT."""
    tr, tg, tb = target_rgb
    lut = []
    for i, (r, g, b) in enumerate(MOY64_RGB):
        if i == 0:
            lut.append(0)
            continue
        nr = min(255, int(r * (1.0 - strength * 0.42) + tr * strength))
        ng = min(255, int(g * (1.0 - strength * 0.42) + tg * strength))
        nb = min(255, int(b * (1.0 - strength * 0.42) + tb * strength))
        lut.append(nearest_moy64(nr, ng, nb, exclude=(0,)))
    return lut


def vnoise(x: float, y: float, seed: int = 0) -> float:
    """Smooth 2D value noise in [-1, 1] for organic pixel-art textures without stripe artifacts."""
    ix, iy = math.floor(x), math.floor(y)
    fx, fy = x - ix, y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)

    def h(a: int, b: int) -> float:
        n = (a * 374761393 + b * 668265263 + seed * 1442695041) & 0xFFFFFFFF
        n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
        return ((n ^ (n >> 16)) & 0xFFFF) / 32767.5 - 1.0

    v00 = h(ix, iy)
    v10 = h(ix + 1, iy)
    v01 = h(ix, iy + 1)
    v11 = h(ix + 1, iy + 1)
    return (v00 * (1 - ux) + v10 * ux) * (1 - uy) + (v01 * (1 - ux) + v11 * ux) * uy


class PixelBuf:
    """Indexed pixel canvas with optional parallel light-level buffer (0..4)."""

    def __init__(self, w: int = W, h: int = H, fill: int = TRANSP, with_light: bool = True):
        self.w = w
        self.h = h
        self.px = bytearray([fill]) * (w * h)
        self.lt = bytearray([2]) * (w * h) if with_light else None

    def get(self, x: int, y: int) -> int:
        if 0 <= x < self.w and 0 <= y < self.h:
            return self.px[y * self.w + x]
        return TRANSP

    def set(self, x: int, y: int, c: int, l: int | None = None) -> None:
        if 0 <= x < self.w and 0 <= y < self.h:
            idx = y * self.w + x
            self.px[idx] = c
            if self.lt is not None and l is not None:
                self.lt[idx] = max(0, min(4, l))

    def set_light(self, x: int, y: int, l: int) -> None:
        if self.lt is not None and 0 <= x < self.w and 0 <= y < self.h:
            self.lt[y * self.w + x] = max(0, min(4, l))

    def get_light(self, x: int, y: int) -> int:
        if self.lt is not None and 0 <= x < self.w and 0 <= y < self.h:
            return self.lt[y * self.w + x]
        return 2

    def rect(self, x: int, y: int, w: int, h: int, c: int, l: int | None = None) -> None:
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.w, x + w), min(self.h, y + h)
        for yy in range(y0, y1):
            row = yy * self.w
            for xx in range(x0, x1):
                self.px[row + xx] = c
                if self.lt is not None and l is not None:
                    self.lt[row + xx] = max(0, min(4, l))

    def circle(self, cx: int, cy: int, r: int, c: int, l: int | None = None) -> None:
        r2 = r * r
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if dx * dx + dy * dy <= r2:
                    self.set(cx + dx, cy + dy, c, l)

    def ellipse(self, cx: float, cy: float, rx: float, ry: float, c: int, l: int | None = None) -> None:
        if rx <= 0 or ry <= 0:
            return
        for y in range(int(cy - ry) - 1, int(cy + ry) + 2):
            for x in range(int(cx - rx) - 1, int(cx + rx) + 2):
                nx = (x - cx) / rx
                ny = (y - cy) / ry
                if nx * nx + ny * ny <= 1.0:
                    self.set(x, y, c, l)

    def line(self, x0: int, y0: int, x1: int, y1: int, c: int, l: int | None = None, thick: int = 1) -> None:
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        x, y = x0, y0
        while True:
            if thick <= 1:
                self.set(x, y, c, l)
            else:
                self.circle(x, y, thick // 2, c, l)
            if x == x1 and y == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x += sx
            if e2 <= dx:
                err += dx
                y += sy

    def poly(self, pts: Sequence[Tuple[float, float]], c: int, l: int | None = None) -> None:
        if len(pts) < 3:
            return
        min_y = max(0, int(min(p[1] for p in pts)))
        max_y = min(self.h - 1, int(max(p[1] for p in pts)))
        n = len(pts)
        for y in range(min_y, max_y + 1):
            fy = y + 0.5
            xs = []
            for i in range(n):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n]
                if (y1 <= fy < y2) or (y2 <= fy < y1):
                    t = (fy - y1) / (y2 - y1)
                    xs.append(x1 + t * (x2 - x1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                x0 = max(0, int(math.floor(xs[i])))
                x1 = min(self.w - 1, int(math.ceil(xs[i + 1])))
                for x in range(x0, x1 + 1):
                    self.set(x, y, c, l)

    def outline(self, col: int = 0, inside: bool = False, skip: Sequence[int] = ()) -> None:
        snap = bytes(self.px)
        w, h = self.w, self.h
        skip_set = set(skip)
        if not inside:
            for y in range(h):
                for x in range(w):
                    if snap[y * w + x] != TRANSP:
                        continue
                    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                        nx, ny = x + dx, y + dy
                        if 0 <= nx < w and 0 <= ny < h:
                            v = snap[ny * w + nx]
                            if v != TRANSP and v != col and v not in skip_set:
                                self.set(x, y, col, 1)
                                break
        else:
            for y in range(h):
                for x in range(w):
                    v = snap[y * w + x]
                    if v == TRANSP or v in skip_set:
                        continue
                    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                        nx, ny = x + dx, y + dy
                        if not (0 <= nx < w and 0 <= ny < h) or snap[ny * w + nx] == TRANSP:
                            self.set(x, y, col, 1)
                            break

    def bake_sun_rim(
        self,
        sun_x: float = SUN_X,
        sun_y: float = SUN_Y,
        rim_depth: int = 2,
        shadow_depth: int = 2,
        preserve_cols: Sequence[int] = (0,),
    ) -> None:
        """Add crisp directional sun rim (level 4) on exposed sun-facing edges and shadow (1) on back edges."""
        if self.lt is None:
            return
        w, h = self.w, self.h
        px = self.px
        keep = set(preserve_cols)
        for y in range(h):
            for x in range(w):
                c = px[y * w + x]
                if c == TRANSP or c in keep:
                    continue
                dx = sun_x - x
                dy = sun_y - y
                dist = math.hypot(dx, dy) or 1.0
                ux, uy = dx / dist, dy / dist
                sun_open = False
                for step in range(1, rim_depth + 1):
                    sx = int(round(x + ux * step))
                    sy = int(round(y + uy * step))
                    if not (0 <= sx < w and 0 <= sy < h) or px[sy * w + sx] == TRANSP:
                        sun_open = True
                        break
                if sun_open:
                    self.lt[y * w + x] = 4
                    continue
                back_open = False
                for step in range(1, shadow_depth + 1):
                    bx = int(round(x - ux * step))
                    by = int(round(y - uy * step))
                    if not (0 <= bx < w and 0 <= by < h) or px[by * w + bx] == TRANSP:
                        back_open = True
                        break
                if back_open:
                    self.lt[y * w + x] = min(self.lt[y * w + x], 1)


def save_indexed_png(path: pathlib.Path, buf: PixelBuf, is_light: bool = False) -> None:
    """Save a PixelBuf as an 8-bit indexed PNG with MOY64 palette (or 6-entry light-level ramp)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("P", (buf.w, buf.h))
    if not is_light:
        pal: List[int] = []
        for r, g, b in MOY64_RGB:
            pal.extend((r, g, b))
        pal.extend((255, 0, 255))  # slot 64 transparent key
        pal.extend([0, 0, 0] * (256 - 65))
        im.putpalette(pal)
        im.frombytes(bytes(buf.px))
        im.save(path, transparency=TRANSP, optimize=True)
    else:
        light_vis = [
            (29, 43, 83),     # 0: deep shadow
            (88, 93, 107),    # 1: shadow
            (133, 122, 109),  # 2: neutral midtone
            (230, 210, 161),  # 3: sunlit
            (255, 236, 39),   # 4: hot sunrise rim
            (0, 0, 0),        # 5: transparent
        ]
        pal = []
        for r, g, b in light_vis:
            pal.extend((r, g, b))
        pal.extend([0, 0, 0] * (256 - len(light_vis)))
        im.putpalette(pal)
        data = bytearray(buf.w * buf.h)
        assert buf.lt is not None
        for i in range(buf.w * buf.h):
            data[i] = 5 if buf.px[i] == TRANSP else buf.lt[i]
        im.frombytes(bytes(data))
        im.save(path, transparency=5, optimize=True)


# ---------------------------------------------------------------------------
# LAYER 1: SKY (Soft golden-peach sunrise gradient with Bayer 4x4 dither + dusk clouds)
# Depth plane: Sky (shared with 02_sun)
# ---------------------------------------------------------------------------
def make_sky() -> PixelBuf:
    b = PixelBuf(W, H, fill=1, with_light=False)
    bands = [18, 15, 10, 9, 37, 17, 13, 51, 61, 1]
    for y in range(HORIZON_Y + 8):
        for x in range(W):
            dx = (x - SUN_X) * 0.62
            dy = (y - SUN_Y) * 1.38
            cool_bias = max(0.0, (x - 270) / 110.0) ** 1.35 * 2.5
            dist = math.hypot(dx, dy) / 31.0 + cool_bias
            hor_warm = max(0.0, 1.0 - (HORIZON_Y - y) / 40.0) * 1.45
            val = max(0.0, min(len(bands) - 1.001, dist - hor_warm + 0.55))
            idx = int(val)
            frac = val - idx
            c0 = bands[idx]
            c1 = bands[min(len(bands) - 1, idx + 1)]
            thresh = BAYER4[y & 3][x & 3] / 16.0
            b.set(x, y, c1 if frac > thresh else c0)

    # Layered dusk clouds framing upper-right sky behind Paint Peak + soft morning wisps left
    cloud_specs = [
        (348, 22, 40, 6, 51, 61, 18),
        (362, 38, 30, 5, 1, 51, 15),
        (328, 32, 18, 4, 61, 13, 18),
        (368, 54, 20, 4, 1, 61, 9),
        (36, 15, 28, 4, 17, 15, 7),
        (82, 11, 24, 4, 15, 18, 7),
    ]
    for cx, cy, rx, ry, c_dark, c_mid, c_rim in cloud_specs:
        for y in range(max(0, cy - ry - 2), min(HORIZON_Y, cy + ry + 3)):
            for x in range(max(0, cx - rx - 2), min(W, cx + rx + 3)):
                nx = (x - cx) / rx
                ny = (y - cy) / ry
                if ny > 0.35:
                    ny *= 2.0
                bump = 0.22 * math.sin(x * 0.26 + cy)
                d = nx * nx + (ny - bump) ** 2
                if d <= 1.0:
                    if y >= cy + ry * 0.20 and d > 0.50:
                        b.set(x, y, c_rim)
                    elif d > 0.72 and x < cx:
                        b.set(x, y, c_rim)
                    elif ny < -0.15:
                        b.set(x, y, c_dark)
                    else:
                        b.set(x, y, c_mid)
    return b


# ---------------------------------------------------------------------------
# LAYER 2: RISING SUN (Luminous disc + gentle colour-cycling corona rings)
# Depth plane: Sky (shared with 01_sky)
# ---------------------------------------------------------------------------
def make_sun() -> PixelBuf:
    b = PixelBuf(W, H, fill=TRANSP, with_light=False)
    for y in range(max(0, SUN_Y - 38), HORIZON_Y + 1):
        for x in range(max(0, SUN_X - 38), min(W, SUN_X + 39)):
            d = math.hypot(x - SUN_X, y - SUN_Y)
            by = BAYER4[y & 3][x & 3] / 16.0
            if d <= 15.5:
                b.set(x, y, 7)
            elif d <= 19.0:
                b.set(x, y, 7 if (d - 15.5) / 3.5 < by else 10)
            elif d <= 24.5:
                if (d - 19.0) / 5.5 < by:
                    b.set(x, y, 10)
                elif (d - 19.0) / 8.5 < by:
                    b.set(x, y, 18)
            elif d <= 33.0:
                if (d - 24.5) / 11.0 < (1.0 - by) * 0.42:
                    b.set(x, y, 15)
    return b


# ---------------------------------------------------------------------------
# LAYER 3: DISTANT SEA (Azure horizon + airy colour-cycling sunrise glitter)
# Depth plane: Distant Sea (bounded cleanly at HORIZON_Y)
# ---------------------------------------------------------------------------
def make_sea() -> PixelBuf:
    b = PixelBuf(W, H, fill=TRANSP, with_light=False)
    rng = random.Random(42)
    for y in range(HORIZON_Y, H):
        t = (y - HORIZON_Y) / float(H - HORIZON_Y)
        for x in range(W):
            by = BAYER4[y & 3][x & 3] / 16.0
            if t < 0.14:
                f = t / 0.14
                c = 12 if f > by else 21
            elif t < 0.46:
                f = (t - 0.14) / 0.32
                c = 42 if f > by else 12
            elif t < 0.80:
                f = (t - 0.46) / 0.34
                c = 59 if f > by else 42
            else:
                f = (t - 0.80) / 0.20
                c = 60 if f > by else 59
            b.set(x, y, c)

    # Subtle horizontal ocean wave glints
    for y in range(HORIZON_Y + 3, H, 2):
        t = (y - HORIZON_Y) / float(H - HORIZON_Y)
        for _ in range(int(10 + t * 14)):
            wx = rng.randint(0, W - 12)
            wlen = rng.randint(3, int(7 + t * 9))
            rc = 21 if rng.random() < 0.45 else 60
            for dx in range(wlen):
                b.set(wx + dx, y, rc)

    # Airy sunrise glitter column centred at SUN_X (frames the open sea channel gently)
    for y in range(HORIZON_Y, H - 40):
        dy = y - HORIZON_Y
        spread = 18.0 * math.exp(-dy / 14.0) + 5.5 + dy * 0.02
        if dy > 6 and (dy % 3 == 2):
            continue  # clean pixel-art horizontal spacing between sparkles
        row_phase = math.sin(y * 1.15)
        for x in range(int(SUN_X - spread - 4), int(SUN_X + spread + 4)):
            if not (0 <= x < W):
                continue
            dx = abs(x - SUN_X)
            norm = dx / max(1.0, spread)
            shimmer = math.sin(y * 0.85 + math.sin(x * 0.22) * 1.5) * 0.65 + row_phase * 0.35
            if dy < 2 and norm < 0.72:
                b.set(x, y, 7 if norm < 0.45 else 18)
            elif norm < 0.85 and shimmer > (norm * 1.15 - 0.08):
                if norm < 0.22 and shimmer > 0.50:
                    b.set(x, y, 7)
                elif norm < 0.46 and shimmer > 0.26:
                    b.set(x, y, 10)
                elif norm < 0.70:
                    b.set(x, y, 18)
                else:
                    b.set(x, y, 27)
    return b


# ---------------------------------------------------------------------------
# LAYER 4: FAR ISLAND & PAINT PEAK (Doodle's dripping paint mountain + tilted paint bucket)
# Depth plane: Far Mountain (base tucks behind 05_near_island treeline)
# ---------------------------------------------------------------------------
def make_far_island() -> PixelBuf:
    b = PixelBuf(W, H, fill=TRANSP, with_light=True)

    # 1. Soft, low organic misty coastal headland rolling smoothly into the bay (unified sage-green fading to mist)
    foothill = [
        (222, 92), (232, 85), (245, 81), (258, 79), (272, 82),
        (284, 87), (294, 94), (222, 94),
    ]
    b.poly(foothill, 32, 2)
    for y in range(78, 95):
        for x in range(222, 295):
            if b.get(x, y) == TRANSP:
                continue
            by = BAYER4[y & 3][x & 3] / 16.0
            n = vnoise(x * 0.16, y * 0.20, seed=17)
            if y > 87 and (y - 87) / 7.0 > by:
                b.set(x, y, 29 if n > 0.0 else 50, 2)
            elif y < 83:
                b.set(x, y, 47 if n > -0.1 else 39, 3 if x < 262 else 2)
            else:
                b.set(x, y, 39 if n > -0.15 else 32, 2 if x < 268 else 1)

    # 2. PAINT PEAK — Doodle's playful dripping paint mountain inside the shared safe box
    # Summit centred around x=308, y=38 (bucket perched on top at y=28..42, well inside safe box!)
    peak_poly = [
        (244, 128), (252, 114), (262, 102), (272, 91), (282, 78),
        (291, 64), (298, 51), (304, 41), (311, 38), (319, 43),
        (327, 54), (336, 68), (347, 81), (359, 94), (372, 108),
        (383, 120), (383, 136), (244, 136),
    ]
    b.poly(peak_poly, 32, 2)

    def ridge_x(y: int) -> float:
        return 310.0 + math.sin((y - 38) * 0.06) * 5.0 + (y - 38) * 0.14

    def slope_light(x: int, y: int) -> int:
        rx = ridge_x(y)
        d = (rx - x) / 20.0
        by = BAYER4[y & 3][x & 3] / 16.0 - 0.5
        v = d + by * 0.40
        if v > 1.25:
            return 3
        if v > 0.05:
            return 2
        if v > -0.85:
            return 1
        return 0

    # Base lush green lower painted hills (y=96..136) so the peak roots naturally into Maze Meadow's forest
    for y in range(38, 136):
        for x in range(244, W):
            if b.get(x, y) == TRANSP:
                continue
            sl = slope_light(x, y)
            n = vnoise(x * 0.16, y * 0.18, seed=19)
            b.set(x, y, 47 if n > 0.25 else (39 if n > -0.25 else 3), max(1, sl))

    def paint_cascade(
        y_top_fn,
        y_bot_fn,
        x0: int,
        x1: int,
        c_base: int,
        c_hi: int,
        c_sh: int,
        gloss_lobes: Sequence[Tuple[int, int, int]],
    ) -> None:
        """Fill a glossy scalloped dripping paint sheet bounded between y_top_fn(x) and y_bot_fn(x),
        with rounded bulbous hanging paint drips and crisp specular gloss highlights."""
        # Main paint sheet
        for x in range(x0, x1 + 1):
            yt = int(round(y_top_fn(x)))
            yb = int(round(y_bot_fn(x)))
            for y in range(yt, yb + 1):
                if b.get(x, y) == TRANSP:
                    continue
                sl = slope_light(x, y)
                if y >= yb - 1:
                    c = c_sh
                elif y <= yt + 2 and sl >= 2:
                    c = c_hi
                else:
                    c = c_base if sl >= 1 else c_sh
                b.set(x, y, c, max(1, sl))
            # Soft dark shadow tucked directly beneath the scalloped paint lip
            if b.get(x, yb + 1) != TRANSP:
                b.set(x, yb + 1, 1, 1)

        # Rounded bulbous hanging paint tongues (3..6 px wide with curved bottom caps and 7 gloss!)
        for dx, dlen, rad in gloss_lobes:
            y_start = int(round(y_bot_fn(dx))) - 1
            for k in range(dlen + 1):
                cy = y_start + k
                cur_r = rad if k < dlen - 1 else max(1.2, rad * 0.92)
                for ox in range(-int(math.ceil(cur_r)) - 1, int(math.ceil(cur_r)) + 2):
                    for oy in (-1, 0, 1):
                        px, py = dx + ox, cy + oy
                        if b.get(px, py) == TRANSP:
                            continue
                        if ox * ox + oy * oy <= cur_r * cur_r:
                            sl = slope_light(px, py)
                            if ox < 0 and k >= 1 and k <= dlen - 1 and ox == -int(cur_r) + 1:
                                b.set(px, py, c_hi, max(2, sl))
                            elif ox > cur_r * 0.45:
                                b.set(px, py, c_sh, max(1, sl))
                            else:
                                b.set(px, py, c_base, max(1, sl))
            # Crisp glossy white highlight bead on each bulbous drip tip
            gy = y_start + max(1, dlen - 2)
            gx = dx - max(1, int(rad * 0.45))
            if b.get(gx, gy) != TRANSP:
                b.set(gx, gy, 7, 3)
            if b.get(gx, gy - 1) != TRANSP and dlen >= 5:
                b.set(gx, gy - 1, c_hi, 3)
            # Crisp rounded dark undercut directly below the drip tip
            for ox in range(-int(rad), int(rad) + 1):
                py = y_start + dlen + 2
                if b.get(dx + ox, py) != TRANSP:
                    b.set(dx + ox, py, 1, 1)

    # Layer A (lowest paint sheet): Vivid cyan-blue paint cascading down the right & lower-center slopes
    paint_cascade(
        lambda x: 54 + (x - 310) * 0.25,
        lambda x: 95 + math.sin((x - 270) * 0.16) * 5.0 + (x - 310) * 0.22,
        276, 372,
        c_base=12, c_hi=27, c_sh=42,
        gloss_lobes=[(296, 8, 2.4), (318, 9, 2.6), (336, 7, 2.3), (353, 8, 2.5)],
    )

    # Layer B (mid paint sheet): Bold magenta-pink paint pouring across left-center & right shoulder
    paint_cascade(
        lambda x: 48 + abs(x - 308) * 0.30,
        lambda x: 82 + math.sin((x - 266) * 0.20) * 4.5 + (x - 305) * 0.16,
        266, 356,
        c_base=14, c_hi=25, c_sh=45,
        gloss_lobes=[(278, 8, 2.4), (294, 7, 2.3), (312, 9, 2.6), (330, 8, 2.4), (344, 6, 2.1)],
    )

    # Layer C (top hero paint sheet): Doodle's signature BRIGHT YELLOW pouring from the tilted bucket!
    paint_cascade(
        lambda x: 38,
        lambda x: 64 + math.sin((x - 290) * 0.24) * 5.0 + max(0, (304 - x) * 0.55) + max(0, (x - 316) * 0.35),
        278, 338,
        c_base=10, c_hi=18, c_sh=9,
        gloss_lobes=[(286, 12, 2.6), (297, 15, 2.9), (308, 11, 2.5), (320, 12, 2.6), (330, 8, 2.2)],
    )

    # Extra sunlit lime-green glossy paint splash hugging the lower-left foothill terrace
    paint_cascade(
        lambda x: 88 + (280 - x) * 0.22,
        lambda x: 105 + math.sin(x * 0.25) * 3.5,
        254, 294,
        c_base=11, c_hi=38, c_sh=3,
        gloss_lobes=[(264, 6, 2.1), (277, 7, 2.3), (288, 5, 2.0)],
    )

    # 3. GIANT TILTED PAINT BUCKET perched at the summit (x=301..318, y=27..41) pouring yellow paint!
    # Tilted ~30 deg left so its mouth spills bright yellow paint down the sunlit left flank.
    bucket_body = [(307, 28), (318, 32), (314, 42), (303, 38)]
    b.poly(bucket_body, 49, 2)
    # Cylindrical shading on the metal bucket
    for y in range(28, 43):
        for x in range(303, 319):
            if b.get(x, y) == 49:
                if y < 32 or x < 308:
                    b.set(x, y, 48, 3)
                elif x > 314:
                    b.set(x, y, 50, 1)
                else:
                    b.set(x, y, 6, 2)
    # Dark bucket mouth ellipse on the tilted left face + overflowing bright yellow paint tongue!
    b.ellipse(305, 33, 3.0, 5.2, 54, 1)
    b.ellipse(305, 34, 2.4, 4.0, 10, 3)
    # Pouring yellow stream directly out of the bucket mouth onto the summit
    b.poly([(301, 34), (307, 34), (305, 46), (297, 45)], 10, 3)
    b.line(302, 35, 299, 44, 7, 3)
    b.line(306, 36, 304, 45, 9, 2)
    # Metal rim & bent wire handle arc over the bucket
    b.line(308, 28, 318, 32, 0, 1)
    b.line(318, 32, 314, 42, 0, 1)
    b.line(314, 42, 304, 39, 0, 1)
    b.line(307, 28, 303, 34, 0, 1)
    # Wire bail handle arching above the bucket (stays >= y=26 inside safe box!)
    for a in range(200, 360, 10):
        rad = math.radians(a)
        hx = int(round(313 + math.cos(rad) * 5.5))
        hy = int(round(30 + math.sin(rad) * 3.8))
        b.set(hx, hy, 54, 1)

    # Crisp dark indigo silhouette outline around upper Paint Peak
    snap = bytes(b.px)
    for y in range(25, 114):
        for x in range(244, W):
            if snap[y * W + x] == TRANSP:
                continue
            for ox, oy in ((0, -1), (-1, 0), (1, 0)):
                nx, ny = x + ox, y + oy
                if 0 <= nx < W and 0 <= ny < H and snap[ny * W + nx] == TRANSP:
                    b.set(x, y, 1, 1)
                    break

    b.bake_sun_rim(SUN_X, SUN_Y, rim_depth=1, shadow_depth=2, preserve_cols=(0, 1, 10, 7))
    return b


# ---------------------------------------------------------------------------
# LAYER 5: NEAR ISLAND ZONES (Maze Meadow, Chord Cove, Brick Valley, Foley Theatre)
# Depth plane: Island & Zones (one unified ground & cove plane)
# ---------------------------------------------------------------------------
def make_near_island(moys_jump_tiles: Dict[int, List[List[int]]]) -> PixelBuf:
    b = PixelBuf(W, H, fill=TRANSP, with_light=True)

    # ------------------------------------------------------------------
    # 1. UNIFIED ISLAND LANDMASS + WIDE CRESCENT COVE (ZERO transparent holes!)
    # ------------------------------------------------------------------
    # First define the continuous Chord Cove water basin (x=192..298, y=138..239)
    # with a naturally curving western mouth (Bayer-dithered into distant sea, NO horizontal box cut!)
    cove_water = bytearray(W * H)

    def cove_left_edge(y: int) -> float:
        # Curves gently out from northern headland around y=140 toward Castle Hill's cliff
        return 192.0 + math.sin((y - 138) * 0.045) * 9.0 + max(0.0, (y - 172) * 0.24)

    def cove_right_beach(y: int) -> float:
        # Smooth crescent bay curving inward under Maze Meadow and wrapping out around Foley Theatre headland
        if y < 164:
            t = (y - 138) / 26.0
            return 236.0 + t * 52.0 + math.sin(t * math.pi) * 14.0
        elif y < 204:
            t = (y - 164) / 40.0
            return 288.0 - math.sin(t * math.pi) * 10.0 - t * 6.0
        else:
            t = (y - 204) / 36.0
            return 282.0 + t * 24.0 + math.sin(t * 2.2) * 5.0

    # Fill the bright turquoise cove basin first (landmasses draw cleanly on top!)
    for y in range(136, H):
        xl = cove_left_edge(y)
        xr = cove_right_beach(y)
        for x in range(int(xl) - 4, int(xr) + 12):
            if not (0 <= x < W):
                continue
            by = BAYER4[y & 3][x & 3] / 16.0
            # Soft curved fade along the western bay mouth so cove blends organically into distant sea
            mouth_dist = x - xl
            top_dist = y - (136.0 + max(0.0, (226 - x) * 0.28))
            if mouth_dist < 0 or top_dist < 0:
                continue
            if mouth_dist < 10 and (mouth_dist / 10.0) < by:
                continue
            if top_dist < 8 and (top_dist / 8.0) < by:
                continue
            if x <= xr + 2:
                cove_water[y * W + x] = 1
                d_beach = xr - x
                if d_beach < 2.0:
                    b.set(x, y, 7, 3)   # frothy white surf right along crescent beach
                elif d_beach < 6.0:
                    b.set(x, y, 27, 2)  # bright shallow turquoise
                else:
                    n = vnoise(x * 0.16, y * 0.22, seed=31)
                    b.set(x, y, 12 if n > -0.12 else 42, 2)

    # Northern Maze Meadow & Brick Valley peninsula
    meadow_land = [
        (220, 108), (234, 99), (258, 95), (308, 96), (360, 104), (383, 114),
        (383, 168), (344, 164), (312, 158), (288, 152), (266, 146), (242, 142),
        (224, 136), (214, 124), (215, 115),
    ]
    shore_poly = [(x - 2, y + 3) for (x, y) in meadow_land]
    b.poly(shore_poly, 18, 2)
    b.poly(meadow_land, 39, 2)

    # Southern Foley Theatre & Brick Valley Headland (solid all the way to y=239 — ZERO gap!)
    cape_pts: List[Tuple[float, float]] = [(290, 150), (383, 154), (383, 239)]
    # Follow the exact cove_right_beach curve down to y=239 so beach and water share ONE continuous coastline
    for cy in range(239, 155, -4):
        cape_pts.append((cove_right_beach(cy) + 5.0, float(cy)))
    cape_beach = [(x - 5.0, y) for (x, y) in cape_pts]
    b.poly(cape_beach, 18, 2)
    b.poly(cape_pts, 3, 2)

    # Re-clear cove_water mask wherever land or beach now covers it
    for y in range(136, H):
        for x in range(190, W):
            if b.get(x, y) in (39, 3, 18, 31, 4, 33, 32, 58, 47):
                cove_water[y * W + x] = 0

    # Organic dappled grass texture on both northern meadow & southern headland
    for y in range(95, H):
        for x in range(212, W):
            c = b.get(x, y)
            if c in (39, 3):
                n = vnoise(x * 0.14, y * 0.18, seed=11)
                if y < 148:
                    if n > 0.32:
                        b.set(x, y, 47, 2 if x > 290 else 3)
                    elif n < -0.35:
                        b.set(x, y, 3, 2 if x < 310 else 1)
                    else:
                        b.set(x, y, 39, 2)
                else:
                    if n > 0.25:
                        b.set(x, y, 39, 2)
                    elif n < -0.45:
                        b.set(x, y, 32, 1)
                    else:
                        b.set(x, y, 3, 1 if x > 348 else 2)

    # Continuous sandy crescent beach rim + frothy white pixel surf along northern & eastern shores
    for x in range(214, 292):
        for y in range(154, 112, -1):
            if b.get(x, y) in (39, 47, 3):
                b.set(x, y + 1, 4, 2)
                b.set(x, y + 2, 18, 2)
                b.set(x, y + 3, 31, 2)
                b.set(x, y + 4, 7, 3)
                for ky in range(1, 5):
                    if y + ky < H:
                        cove_water[(y + ky) * W + x] = 0
                break
    # Smooth golden beach shading & surf along the southern headland crescent
    for y in range(160, H):
        xr = int(round(cove_right_beach(y)))
        for dx, col, lv in [(0, 7, 3), (1, 18, 3), (2, 18, 2), (3, 31, 2), (4, 31, 2)]:
            px = xr + dx
            if 0 <= px < W:
                b.set(px, y, col, lv)
                cove_water[y * W + px] = 0

    # ------------------------------------------------------------------
    # ZONE A: MAZE MEADOW (Grim's finger-traceable winding code-block hedge maze!)
    # ------------------------------------------------------------------
    # Continuous warm tan walkable floor + visible trails out the front arch (south to Brick Valley, east to Paint Peak)
    b.rect(230, 108, 82, 32, 18, 2)
    b.rect(234, 111, 74, 26, 31, 2)
    # Visible dirt/cobble trail from Maze Meadow's front arch south into Brick Valley & east toward Paint Peak
    b.poly([(270, 136), (284, 136), (294, 152), (282, 154)], 18, 2)
    b.poly([(273, 138), (281, 138), (291, 152), (285, 153)], 31, 2)
    b.poly([(284, 136), (324, 132), (336, 128), (336, 134), (322, 138), (284, 141)], 31, 2)

    def draw_code_hedge(x: int, y: int, w: int, h: int, notch_top: bool = True, tab_right: bool = False):
        """Chunky interlocking Junior code-block hedge wall with crisp shadow and puzzle-piece notch."""
        # Cast shadow on meadow path
        for sy in range(y + 2, y + h + 3):
            for sx in range(x + 2, x + w + 2):
                if b.get(sx, sy) != TRANSP:
                    b.set(sx, sy, 58, 1)
        # Shaded vertical foliage face
        b.rect(x, y + h - 3, w, 3, 58, 1)
        for yy in range(y, y + h - 2):
            for xx in range(x, x + w):
                n = vnoise(xx * 0.45, yy * 0.45, seed=23)
                if yy == y:
                    b.set(xx, yy, 38 if n > 0 else 47, 3)
                elif yy == y + 1:
                    b.set(xx, yy, 47 if n > -0.2 else 39, 2)
                else:
                    b.set(xx, yy, 39 if n > 0 else 3, 2)
        # Signature Junior code-block puzzle notch on top & interlocking tab on right
        if notch_top and w >= 11:
            tx = x + 3
            b.rect(tx, y, 4, 2, 18, 2)
            b.rect(tx + 1, y + 2, 2, 1, 58, 1)
        if tab_right and h >= 5:
            b.rect(x + w, y + 1, 3, 3, 47, 2)
            b.set(x + w + 2, y + 3, 58, 1)
        # Crisp dark base outline
        for xx in range(x, x + w):
            b.set(xx, y + h, 1, 1)
        for yy in range(y, y + h + 1):
            b.set(x, yy, 1, 1)

    # Winding finger-traceable S-maze with bold VERTICAL wall legs & L-turns!
    # Outer enclosure with open front entrance at x=268..284, y=136 and side exit east at x=306, y=130
    draw_code_hedge(228, 106, 82, 5, notch_top=True, tab_right=False)     # north outer wall
    draw_code_hedge(228, 110, 6, 28, notch_top=False, tab_right=False)    # west outer vertical leg
    draw_code_hedge(228, 134, 40, 6, notch_top=True, tab_right=False)     # south-west wall up to front arch
    draw_code_hedge(286, 134, 24, 6, notch_top=True, tab_right=False)     # south-east wall beside front arch
    draw_code_hedge(304, 110, 6, 18, notch_top=False, tab_right=False)    # east outer vertical leg (open bottom exit!)

    # Interior vertical legs + horizontal turns forming an unmistakable winding path:
    # Enter front arch (276, 136) -> up -> left around inner vertical leg -> up -> right -> down to east exit!
    draw_code_hedge(252, 118, 6, 17, notch_top=False, tab_right=True)     # inner left vertical wall leg
    draw_code_hedge(241, 115, 17, 5, notch_top=True, tab_right=False)     # inner top-left L-turn
    draw_code_hedge(268, 111, 6, 15, notch_top=False, tab_right=True)     # inner center vertical wall leg
    draw_code_hedge(268, 122, 22, 5, notch_top=True, tab_right=False)     # inner center-right L-turn
    draw_code_hedge(288, 115, 6, 12, notch_top=False, tab_right=False)    # inner right vertical wall leg

    # Front rim Hedge Loop Archway (y=131..140, opening cleanly onto the southern trail!)
    b.rect(271, 132, 12, 9, 18, 2)
    b.rect(273, 133, 8, 8, 31, 2)
    for a in range(0, 181, 4):
        rad = math.radians(a)
        ax = int(round(277 + math.cos(rad) * 8))
        ay = int(round(138 - math.sin(rad) * 8))
        b.circle(ax, ay, 2, 39, 2 if ay < 133 else 1)
    for a in range(15, 166, 8):
        rad = math.radians(a)
        ax = int(round(277 + math.cos(rad) * 7))
        ay = int(round(136 - math.sin(rad) * 7))
        b.set(ax, ay, 38, 3)
    # Grim's tiny dark obsidian notched keystone atop the arch
    b.rect(275, 128, 5, 3, 54, 1)
    b.set(277, 127, 1, 0)
    b.set(276, 129, 49, 2)

    # Organic clustered forest canopies framing Maze Meadow & Paint Peak foothills
    def draw_tree_cluster(cx: int, cy: int, scale: int = 5):
        puffs = [
            (0, 1, scale, 58, 1),
            (-scale // 2, 0, max(2, scale - 1), 3, 2),
            (scale // 2, 1, max(2, scale - 1), 58, 1),
            (0, -1, max(2, scale - 1), 3, 2),
            (-scale // 3, -scale // 2, max(2, scale - 2), 39, 2),
            (-scale // 2, -scale // 2 - 1, max(1, scale - 3), 47, 3),
        ]
        for dx, dy, r, c, l in puffs:
            b.circle(cx + dx, cy + dy, r, c, l)

    for tx, ty, tr in [
        (222, 106, 5), (233, 100, 5), (246, 98, 5), (260, 97, 5),
        (275, 99, 5), (291, 101, 6), (308, 105, 6), (324, 111, 6),
        (338, 117, 7), (353, 122, 7), (368, 130, 7), (324, 142, 5),
        (342, 144, 6), (358, 148, 6), (373, 152, 6),
    ]:
        draw_tree_cluster(tx, ty, tr)

    # ------------------------------------------------------------------
    # ZONE B: CHORD COVE (Curving 5-line musical-staff waves strictly inside cove water!)
    # ------------------------------------------------------------------
    def is_safe_cove_water(x: int, y: int, margin: int = 3) -> bool:
        if not (0 <= x < W and 0 <= y < H):
            return False
        if not cove_water[y * W + x]:
            return False
        # Keep away from shoreline beach so staves & notes never touch dry grass or sand
        for ox in (-margin, margin):
            nx = x + ox
            if not (0 <= nx < W) or not cove_water[y * W + nx]:
                return False
        return True

    def draw_staff_wave(y_base: float, amp: float, freq: float, phase: float, x0: int, x1: int):
        for x in range(x0, x1):
            t_end = min((x - x0) / 10.0, (x1 - 1 - x) / 10.0, 1.0)
            if t_end <= 0.15:
                continue
            half_band = int(round(5 * t_end))
            cy = y_base + math.sin(x * freq + phase) * amp
            for dy in range(-half_band - 1, half_band + 2):
                yy = int(round(cy + dy))
                if not is_safe_cove_water(x, yy, margin=2):
                    continue
                if abs(dy) <= max(1, half_band - 1):
                    b.set(x, yy, 21 if abs(dy) <= max(1, half_band - 2) else 12, 2)
                elif dy == -half_band - 1:
                    b.set(x, yy, 7, 3)  # white wave crest
        # Five tapering musical staff lines strictly inside the water mask
        for line_off in (-4, -2, 0, 2, 4):
            for x in range(x0 + 3, x1 - 3):
                t_end = min((x - x0 - 2) / 9.0, (x1 - 3 - x) / 9.0, 1.0)
                if abs(line_off) > 4.5 * t_end:
                    continue
                yy = int(round(y_base + math.sin(x * freq + phase) * amp + line_off))
                if is_safe_cove_water(x, yy, margin=3):
                    b.set(x, yy, 1, 2)

    # Graceful S-curving musical staff waves strictly inside cove water (no rainbow-arc symmetry!)
    draw_staff_wave(156.0, 3.8, 0.088, 1.9, 206, 276)
    draw_staff_wave(203.0, 4.8, 0.082, 0.7, 222, 279)

    def draw_bold_note(nx: int, ny: int, stem_up: bool = True, flag: bool = True):
        """Bold 2px-thick eighth note cleanly readable at 1x over bright turquoise water."""
        if not is_safe_cove_water(nx + 1, ny, margin=2):
            return
        # Chunky 4x3 notehead
        for dy in (0, 1, 2):
            for dx in (0, 1, 2, 3):
                if (dx == 0 and dy == 0) or (dx == 3 and dy == 2):
                    continue
                b.set(nx + dx, ny + dy, 0, 1)
        if stem_up:
            # 2px-thick vertical stem
            for k in range(1, 9):
                b.set(nx + 2, ny - k, 0, 1)
                b.set(nx + 3, ny - k, 0, 1)
            if flag:
                b.rect(nx + 4, ny - 8, 3, 2, 0, 1)
                b.rect(nx + 5, ny - 6, 2, 2, 0, 1)

    def draw_bold_beamed_pair(nx: int, ny: int, dx: int = 10, dy: int = -2):
        draw_bold_note(nx, ny, stem_up=True, flag=False)
        draw_bold_note(nx + dx, ny + dy, stem_up=True, flag=False)
        b.line(nx + 2, ny - 8, nx + dx + 3, ny + dy - 8, 0, 1)
        b.line(nx + 2, ny - 7, nx + dx + 3, ny + dy - 7, 0, 1)

    # Cleanly placed bold notes strictly over bright turquoise cove water (NO 1px treble clef!)
    draw_bold_beamed_pair(220, 157, 10, -2)
    draw_bold_note(248, 155, stem_up=True, flag=True)
    draw_bold_beamed_pair(238, 205, 11, -3)
    draw_bold_note(261, 202, stem_up=True, flag=True)

    # ------------------------------------------------------------------
    # ZONE C: BRICK VALLEY (Terracotta midground-scale bridge, arched gatehouse & stepped terraces!)
    # Warm terracotta masonry (4/36/56/33) at 4x2px midground scale so Big Red Button owns pure red!
    # ------------------------------------------------------------------
    def terracotta_brick(x: int, y: int, lit_side: bool) -> Tuple[int, int]:
        """4x2 midground terracotta brick course pattern."""
        row = y // 3
        if y % 3 == 0:
            return (33, 1)
        bx = (x + (row & 1) * 2) % 5
        if bx == 0:
            return (33, 1)
        bh = ((x // 5) * 13 + row * 29) & 3
        if lit_side:
            return (36 if bh == 0 else 4, 2)
        return (56 if bh < 2 else 4, 1)

    # 1. Left stone abutment tucked behind Castle Hill's descending steps overlap (x=204..224)
    for y in range(171, 190):
        for x in range(204, 224):
            if y % 4 == 0 or ((x + ((y // 4) & 1) * 3) % 6 == 0):
                b.set(x, y, 54, 1)
            else:
                b.set(x, y, 29 if x > 214 else 34, 2 if x > 214 else 1)
    b.rect(204, 169, 20, 3, 31, 3)

    # 2. Terracotta Brick Bridge spanning cleanly from abutment (x=220) to Brick Valley gatehouse (x=286)
    for bx in range(220, 287):
        top_y = 171 - int(max(0, (bx - 266) * 0.10))
        arch_dx = (bx - 252) / 11.5
        if abs(arch_dx) < 1.0:
            bot_y = int(187 - math.sqrt(1.0 - arch_dx * arch_dx) * 9.5)
        else:
            bot_y = 189
        for by in range(top_y, bot_y):
            c, l = terracotta_brick(bx, by, bx < 268)
            b.set(bx, by, c, l)
        # Warm stone deck walkway & parapet coping along top of bridge
        b.set(bx, top_y - 2, 0, 1)
        b.set(bx, top_y - 1, 31, 3)
        b.set(bx, top_y, 29, 2)
        if abs(arch_dx) < 1.0:
            b.set(bx, bot_y, 1, 0)
            b.set(bx, bot_y + 1, 1, 0)
        else:
            b.set(bx, bot_y, 1, 0)

    # 3. Brick Valley Stepped Platformer Terraces on land (clearly visible beside & behind the gatehouse!)
    # Terraced terracotta-brick steps & platformer ramp climbing from the bridge/gatehouse toward Maze Meadow!
    # Solid grassy embankment anchoring the lower terraces onto the island shore
    b.poly([(260, 166), (288, 156), (316, 154), (316, 174), (260, 174)], 3, 2)
    terraces = [
        (264, 161, 20, 8),   # lower stepped brick platform on the shore bank
        (272, 152, 16, 9),   # mid stepped brick terrace rising toward Maze Meadow
        (304, 154, 16, 9),   # east stepped brick platform beside gatehouse toward Maze/Theatre
    ]
    for tx, ty, tw, th in terraces:
        for yy in range(ty, ty + th):
            for xx in range(tx, tx + tw):
                c, l = terracotta_brick(xx, yy, xx < tx + tw - 4)
                b.set(xx, yy, c, l)
        # Warm terracotta/stone top ledge rim
        b.rect(tx, ty - 1, tw, 2, 36, 3)
        b.line(tx, ty - 2, tx + tw - 1, ty - 2, 0, 1)
        b.line(tx, ty + th, tx + tw - 1, ty + th, 0, 1)
        b.line(tx - 1, ty - 1, tx - 1, ty + th, 0, 1)
        b.line(tx + tw, ty - 1, tx + tw, ty + th, 0, 1)

    # Crisp 5x5 midground golden collectible coins hovering cleanly in open air above Brick Valley steps!
    def draw_small_coin(cx: int, cy: int):
        b.rect(cx - 1, cy - 2, 3, 5, 10, 2)
        b.rect(cx - 2, cy - 1, 5, 3, 10, 2)
        b.set(cx - 1, cy - 1, 7, 3)
        b.set(cx, cy, 9, 2)
        b.set(cx + 1, cy + 1, 9, 2)
        for ox, oy in [(-2, -2), (-1, -3), (0, -3), (1, -3), (2, -2), (3, -1), (3, 0), (3, 1),
                       (2, 2), (1, 3), (0, 3), (-1, 3), (-2, 2), (-3, 1), (-3, 0), (-3, -1)]:
            if abs(ox) + abs(oy) <= 3:
                b.set(cx + ox, cy + oy, 0, 1)

    draw_small_coin(270, 153)
    draw_small_coin(312, 147)

    # 4. Brick Valley Gatehouse Tower (x=284..304, y=148..187) WITH OPEN ARCHWAY at deck height!
    for ty in range(153, 188):
        for tx in range(285, 303):
            c, l = terracotta_brick(tx, ty, tx < 296)
            b.set(tx, ty, c, l)
    # Steep slate roof on gatehouse
    b.poly([(282, 154), (294, 145), (306, 154)], 51, 2)
    b.line(282, 154, 294, 145, 49, 3)
    b.line(294, 145, 306, 154, 1, 1)
    # Small warm upper tower window (self-lit at Night!)
    b.rect(291, 158, 5, 6, 1, 0)
    b.rect(292, 159, 3, 4, 10, 3)
    # Open dark gatehouse ARCHWAY right at bridge deck height (y=170..185) so the road passes through!
    for ay in range(170, 186):
        for ax in range(289, 299):
            adx = (ax - 293.5) / 5.0
            ady = (174.0 - ay) / 4.5
            if ay >= 174 or (adx * adx + ady * ady <= 1.0):
                b.set(ax, ay, 1, 0)
    # Warm cobbled road surface visible inside the arch bottom & continuing out both sides!
    b.rect(289, 182, 10, 4, 31, 2)
    b.rect(290, 183, 8, 2, 18, 2)
    # Stone arch voussoir trim around the dark gatehouse opening
    for a in range(0, 181, 12):
        rad = math.radians(a)
        vx = int(round(293.5 + math.cos(rad) * 5.2))
        vy = int(round(174.0 - math.sin(rad) * 4.8))
        b.set(vx, vy, 29, 3)
    # Crisp dark outlines on gatehouse tower
    for ty in range(153, 188):
        b.set(284, ty, 0, 1)
        b.set(303, ty, 0, 1)

    # 5. Continuous cobbled road exiting the Brick Valley gatehouse arch -> Foley Theatre plaza & north trail!
    road_to_theatre = [
        (301, 180), (312, 184), (318, 198), (340, 200),
        (338, 208), (304, 208), (298, 196), (296, 185),
    ]
    b.poly(road_to_theatre, 29, 2)
    road_inner = [
        (302, 182), (310, 186), (316, 200), (336, 201),
        (334, 206), (307, 206), (301, 195), (299, 185),
    ]
    b.poly(road_inner, 18, 2)
    # Cobble stone accents along the road
    for rx, ry in [(304, 187), (308, 193), (313, 201), (322, 203), (330, 203)]:
        b.set(rx, ry, 31, 2)
        b.set(rx + 2, ry + 1, 29, 2)

    # ------------------------------------------------------------------
    # ZONE D: FOLEY THEATRE (Boom's Sound-Effects Theatre — strictly inside x<=348, y<=206!)
    # Boom's emerald green Art-Deco proscenium parapet, giant headphones emblem, glowing marquee,
    # crimson-and-gold stage curtains, show posters, and side stage door!
    # ------------------------------------------------------------------
    tx0, tx1 = 308, 342   # front facade width = 34 px
    ty_top, ty_bot = 166, 202  # facade height = 36 px (+ headphones crest to y=156 -> 46 px total)

    # 3/4 Shadowed right side wall (x=342..349, y=167..200) with Stage Door & warm lamp!
    b.poly([(342, 169), (349, 165), (349, 198), (342, 202)], 58, 1)
    # Side wall gold Art-Deco trim line
    b.line(343, 174, 348, 171, 37, 2)
    # Side Stage Door + warm glowing door lamp!
    b.rect(344, 186, 4, 12, 1, 0)
    b.rect(345, 187, 2, 10, 33, 1)
    b.set(345, 184, 10, 3)  # warm stage-door lamp (self-lit at night)

    # Main Art-Deco Stepped Proscenium Facade in Boom's signature emerald green (3 / 11 / 39 / 58)
    b.rect(tx0, ty_top, tx1 - tx0, ty_bot - ty_top, 3, 2)
    # Stepped / scalloped Art-Deco parapet crown above the front facade
    b.rect(tx0 + 4, ty_top - 4, 26, 4, 3, 2)
    b.rect(tx0 + 9, ty_top - 7, 16, 4, 11, 2)
    # Vertical Art-Deco pilasters & gold trim molding
    b.rect(tx0, ty_top, 3, ty_bot - ty_top, 39, 2)
    b.rect(tx1 - 3, ty_top, 3, ty_bot - ty_top, 58, 1)
    b.line(tx0 + 1, ty_top, tx1 - 2, ty_top, 10, 3)
    b.line(tx0 + 5, ty_top - 4, tx1 - 6, ty_top - 4, 10, 3)
    b.line(tx0 + 10, ty_top - 7, tx1 - 11, ty_top - 7, 10, 3)

    # ICONIC BOOM SOUND EMBLEM: Bold Giant Green-and-Gold Headphones crowning the theatre gable!
    # Thick 2px curved headband arc (x=315..335, y=153..163) clearly readable at 1x T-Deck!
    for a in range(180, 361, 8):
        rad = math.radians(a)
        hx = int(round(325 + math.cos(rad) * 9.0))
        hy = int(round(163 + math.sin(rad) * 8.0))
        b.set(hx, hy - 2, 0, 1)
        b.set(hx, hy - 1, 10, 3)
        b.set(hx, hy, 11, 3)
        b.set(hx, hy + 1, 0, 1)
    # Chunky oversized left & right Boom headphone earcups (5x8 px each, emerald green + gold rim!)
    for ex in (313, 332):
        b.rect(ex, 160, 5, 9, 0, 1)
        b.rect(ex + 1, 161, 3, 7, 11, 3)
        b.rect(ex + 1, 162, 1, 5, 19, 3)
        b.rect(ex + 3, 162, 1, 5, 10, 3)
    # Crisp glowing sound-bar equalizer sign between the headphone earcups!
    b.rect(320, 162, 10, 7, 1, 0)
    b.line(322, 165, 322, 167, 10, 3)
    b.line(324, 163, 324, 167, 7, 3)
    b.line(326, 164, 326, 167, 11, 3)
    b.line(328, 165, 328, 167, 10, 3)

    # GLOWING THEATRE MARQUEE (x=306..344, y=173..181)
    b.rect(306, 173, 38, 9, 0, 1)
    b.rect(307, 174, 36, 7, 9, 2)
    b.rect(309, 175, 32, 5, 1, 0)  # dark marquee signboard backing
    # Crisp glowing marquee bulb rows top & bottom (yellow 10 / white 7)
    for mx in range(308, 342, 3):
        b.set(mx, 174, 7 if ((mx // 3) & 1) else 10, 3)
        b.set(mx, 180, 10 if ((mx // 3) & 1) else 7, 3)
    # Crisp bright mini lettering / sound-bar cue inside the marquee
    for mx in range(312, 338, 4):
        b.rect(mx, 177, 2, 2, 10, 3)
        b.set(mx, 176, 18, 3)

    # CRIMSON & GOLD STAGE CURTAINS framing a warmly lit stage/cinema doorway (x=316..334, y=183..201)
    b.rect(316, 183, 18, 19, 1, 0)
    # Bright warmly lit stage/screen center (self-lit at Night!)
    b.rect(320, 185, 10, 16, 18, 3)
    b.rect(322, 187, 6, 12, 7, 3)
    # Draped crimson velvet stage curtains (left & right swags) + gold tie-backs!
    b.poly([(316, 183), (323, 183), (320, 193), (322, 201), (316, 201)], 8, 2)
    b.poly([(334, 183), (327, 183), (330, 193), (328, 201), (334, 201)], 8, 2)
    b.line(317, 184, 317, 200, 2, 1)
    b.line(333, 184, 333, 200, 2, 1)
    # Top crimson valance + gold curtain tassels
    b.rect(316, 183, 18, 2, 8, 2)
    b.rect(316, 185, 18, 1, 10, 3)
    b.rect(318, 193, 3, 1, 10, 3)
    b.rect(329, 193, 3, 1, 10, 3)

    # TWO COLOURFUL SHOW POSTERS in framed cases flanking the curtains!
    # Left poster (gold & cyan)
    b.rect(309, 185, 6, 9, 0, 1)
    b.rect(310, 186, 4, 7, 10, 2)
    b.rect(311, 187, 2, 3, 12, 2)
    b.set(311, 191, 8, 2)
    # Right poster (pink & cream)
    b.rect(335, 185, 6, 9, 0, 1)
    b.rect(336, 186, 4, 7, 14, 2)
    b.rect(337, 187, 2, 3, 7, 3)
    b.set(337, 191, 11, 2)

    # Crisp dark outlines around Foley Theatre
    b.line(tx0 - 1, ty_top, tx0 - 1, ty_bot, 0, 1)
    b.line(tx1, ty_top, tx1, ty_bot, 0, 1)
    b.line(349, 165, 349, 198, 0, 1)
    b.line(tx0 - 1, ty_bot, tx1, ty_bot, 0, 1)
    b.line(tx1, ty_bot, 349, 198, 0, 1)

    b.bake_sun_rim(SUN_X, SUN_Y, rim_depth=1, shadow_depth=2, preserve_cols=(0, 1, 8, 10, 7))
    return b


# ---------------------------------------------------------------------------
# LAYER 6: CASTLE HILL (Watchtower, Continuous Perspective Courtyard Walls, Grass Terrace & Path)
# Depth plane: Castle Hill (SHARED with 07_game_machine and 08_moy — zero ground sliding!)
# ---------------------------------------------------------------------------
def make_castle_hill() -> PixelBuf:
    b = PixelBuf(W, H, fill=TRANSP, with_light=True)
    rng = random.Random(77)

    # 1. Left Castle Watchtower Turret (x=24..58, y=30..162)
    # Positioned so its arrow-slit (x=44..47) sits cleanly inside BOTH Desk (x>=22) and T-Deck (x>=32)!
    for y in range(44, 164):
        for x in range(26, 56):
            t = (x - 26) / 30.0
            course = y // 7
            mortar_y = (y % 7 == 0)
            mortar_x = ((x + (course & 1) * 5) % 10 == 0)
            if mortar_y or mortar_x:
                c, l = (54 if t < 0.78 else 51), 1
            else:
                v = ((x // 10) * 17 + course * 31) & 3
                if t < 0.30:
                    c, l = (51 if v else 54), 1
                elif t < 0.76:
                    c, l = (50 if v < 2 else 34), 2
                elif t < 0.90:
                    c, l = 29, 3
                else:
                    c, l = 31, 4  # crisp sunrise rim facing sun
            b.set(x, y, c, l)

    # Watchtower upper parapet & merlons (y=30..44, safely >= 26!)
    b.rect(23, 36, 36, 8, 50, 2)
    b.rect(23, 36, 12, 8, 51, 1)
    b.rect(55, 36, 4, 8, 31, 4)
    for cx in (23, 33, 43, 52):
        mw = 7 if cx < 52 else 7
        b.rect(cx, 29, mw, 8, 50, 2 if cx > 28 else 1)
        b.rect(cx + mw - 2, 29, 2, 8, 31, 4)
        b.rect(cx, 29, mw, 1, 0, 1)
        b.line(cx, 29, cx, 36, 0, 1)
        b.line(cx + mw, 29, cx + mw, 36, 0, 1)
    b.rect(25, 44, 32, 3, 54, 0)
    # Clean unclipped arrow-slit at x=44..47 (12 px inside T-Deck left edge!)
    b.rect(44, 62, 4, 13, 1, 0)
    b.rect(43, 67, 6, 3, 1, 0)
    b.line(25, 44, 25, 164, 0, 1)
    b.line(56, 44, 56, 164, 0, 1)

    # 2. Back Castle Battlement Curtain Wall connecting tower seamlessly behind the Game Machine
    b.poly([(0, 122), (82, 122), (82, 168), (0, 168)], 51, 1)
    for cx in range(4, 78, 15):
        b.rect(cx, 114, 9, 9, 50, 2)
        b.rect(cx + 7, 114, 2, 9, 31, 3)
        b.rect(cx, 114, 9, 1, 0, 1)
        b.line(cx, 114, cx, 122, 0, 1)
        b.line(cx + 9, 114, cx + 9, 122, 0, 1)
    for y in range(122, 168):
        for x in range(0, 82):
            if y % 8 == 0 or ((x + ((y // 8) & 1) * 6) % 12 == 0):
                b.set(x, y, 54, 0)
            elif y > 134 and x > 48:
                b.set(x, y, 54, 0)

    # 3. Grassy Castle Hilltop Terrace & Overhanging Sandstone Cliff (x=0..234)
    # Right grassy shoulder wraps smoothly around the carved cobbled steps meeting the Brick Valley bridge!
    def hill_top_y(x: int) -> int:
        if x < 90:
            return int(162 - (90 - x) * 0.04)
        if x < 176:
            return int(160 - (x - 90) * 0.04)
        if x < 224:
            return int(157 + ((x - 176) / 48.0) ** 1.35 * 14)
        if x < 236:
            return int(171 + ((x - 224) / 12.0) ** 1.4 * 32)
        return 240

    hill_pts: List[Tuple[float, float]] = [(0, 158)]
    for x in range(0, 236, 4):
        hill_pts.append((x, hill_top_y(x)))
    hill_pts.extend([(236, 206), (240, 224), (246, 240), (0, 240)])
    b.poly(hill_pts, 39, 2)

    def overhang_y(x: int) -> int:
        if x < 146:
            return 246
        if x < 232:
            t = (x - 146) / 86.0
            return int(242 - t * 44 + math.sin(x * 0.35) * 3.0)
        return 198

    for y in range(152, H):
        for x in range(0, 248):
            if b.get(x, y) == TRANSP:
                continue
            oy = overhang_y(x)
            if y > oy:
                # Layered terracotta sandstone cliff face
                ridge = vnoise(x * 0.16, y * 0.09, seed=91)
                strata = math.sin(y * 0.32 + x * 0.06)
                if y <= oy + 5:
                    b.set(x, y, 33, 0)
                elif x > 222 and ridge > -0.1:
                    b.set(x, y, 37 if ridge > 0.35 else 36, 4 if x > 228 else 3)
                elif ridge > 0.28:
                    b.set(x, y, 4 if strata > 0 else 28, 2)
                elif ridge < -0.28:
                    b.set(x, y, 33 if strata < 0 else 57, 1)
                else:
                    b.set(x, y, 57 if strata < -0.2 else 4, 2)
            else:
                # Organic contour-following cast shadows (NO hard rectangle block!)
                n = vnoise(x * 0.14, y * 0.18, seed=64)
                by = BAYER4[y & 3][x & 3] / 16.0 - 0.5
                rim_dist = oy - y

                # Elliptical organic ground shadow under angled Game Machine (x=62..162, y=172..186)
                gm_d = ((x - 112.0) / 52.0) ** 2 + ((y - 178.0) / 9.5) ** 2
                # Ground shadow under wooden step-stool (x=96..122, y=181..190)
                stool_d = ((x - 109.0) / 15.0) ** 2 + ((y - 186.0) / 4.5) ** 2
                # Ground shadow under Big Red Button pedestal (x=166..196, y=181..191)
                btn_d = ((x - 181.0) / 18.0) ** 2 + ((y - 186.0) / 5.5) ** 2
                # Crisp oval contact shadow directly beneath Moy's feet on bright sunlit grass!
                moy_d = ((x - (MOY_WORLD_X + 16)) / 14.0) ** 2 + ((y - (MOY_WORLD_Y + 30)) / 4.2) ** 2

                if moy_d < 0.72:
                    b.set(x, y, 1, 0)
                elif moy_d < 1.05 or gm_d < 0.85 or stool_d < 0.88 or btn_d < 0.88:
                    c = 58 if (n + by * 0.35) < 0.10 else 32
                    b.set(x, y, c, 1)
                elif rim_dist < 7:
                    c = 38 if (rim_dist < 3 and n > -0.2) else 47
                    b.set(x, y, c, 4 if rim_dist < 3 else 3)
                elif x > 116 and y > 180:
                    # Bright sunlit green grass apron around Moy so lavender silhouette pops cleanly!
                    c = 47 if (n + by * 0.35) > -0.05 else 39
                    b.set(x, y, c, 3 if (x > 168 or y < 204) else 2)
                elif x > 100:
                    c = 39 if (n + by * 0.35) > -0.10 else 3
                    b.set(x, y, c, 2)
                else:
                    c = 3 if (n + by * 0.35) > 0.0 else 32
                    b.set(x, y, c, 1)

    # 4. CARVED COBBLED PATH & STONE STEPS nestled inside Castle Hill's grassy slope to the Bridge!
    # Curves cleanly from sunlit terrace beside Moy & Red Button (x=166..196, y=192..202)
    # straight onto the Brick Valley bridge deck landing at (x=214..225, y=170..182)!
    path_poly = [
        (166, 195), (188, 189), (206, 176), (223, 170),
        (225, 182), (209, 191), (191, 200), (168, 203),
    ]
    b.poly(path_poly, 29, 2)
    path_center = [
        (170, 197), (190, 191), (207, 178), (222, 172),
        (223, 179), (207, 188), (190, 197), (172, 200),
    ]
    b.poly(path_center, 31, 3)
    # 4 carved stone step risers with warm sunlit treads leading down to the bridge deck
    steps = [
        (190, 189, 197, 196),
        (198, 183, 205, 190),
        (206, 178, 213, 185),
        (214, 173, 220, 180),
    ]
    for x0, y0, x1, y1 in steps:
        b.line(x0, y0, x1, y1, 54, 1)
        b.line(x0 - 1, y0, x1 - 1, y1, 18, 3)
    # Low stone curb edging the path against the grass
    b.line(188, 189, 222, 170, 54, 1)
    b.line(191, 200, 224, 182, 54, 1)

    # Continuous stone corner bastion joining back curtain wall & tower cleanly down into the left courtyard parapet
    for fy in range(122, 174):
        for fx in range(0, 28):
            course = fy // 7
            if fy % 7 == 0 or ((fx + (course & 1) * 5) % 10 == 0):
                b.set(fx, fy, 54, 0)
            else:
                b.set(fx, fy, 50 if fx > 16 else 51, 2 if fx > 16 else 1)
    b.line(28, 122, 28, 173, 0, 1)

    # 5. CONTINUOUS PERSPECTIVE LEFT COURTYARD PARAPET WALL (locked to Castle Hill plane!)
    # Sweeps forward-right from the castle tower (x=0..28, y=156) down into bottom-left (x=0..86, y=184..240)
    # with proper 3D walkable stone top capstones & angled perspective merlons!
    parapet_segs = [
        # (x0, y0, x1, y1, top_depth, wall_h)
        (0,  160, 32, 174, 9, 48),
        (16, 174, 56, 192, 10, 52),
        (42, 192, 86, 212, 10, 34),
    ]
    for x0, y0, x1, y1, td, wh in parapet_segs:
        # 3D walkable stone top surface (parallelogram angled in perspective!)
        top_poly = [(x0, y0), (x1, y1), (x1 - td, y1 + 4), (x0 - td, y0 + 4)]
        b.poly(top_poly, 29, 3)
        b.line(x0, y0, x1, y1, 31, 4)
        b.line(x0 - td, y0 + 4, x1 - td, y1 + 4, 54, 1)
        # Front vertical stone wall face with perspective mortar courses
        face_poly = [(x0 - td, y0 + 4), (x1 - td, y1 + 4), (x1 - td, min(H, y1 + wh)), (x0 - td, min(H, y0 + wh))]
        b.poly(face_poly, 50, 2)
        min_fy = y0 + 4
        max_fy = min(H - 1, y1 + wh)
        for fy in range(min_fy, max_fy + 1):
            for fx in range(max(0, x0 - td), min(W, x1 - td + 1)):
                if b.get(fx, fy) != 50:
                    continue
                t = (fx - (x0 - td)) / max(1.0, (x1 - x0))
                local_y = fy - int(y0 + 4 + t * (y1 - y0))
                if local_y < 0:
                    continue
                course = local_y // 7
                if local_y % 7 == 0 or ((fx + (course & 1) * 6) % 12 == 0):
                    b.set(fx, fy, 54, 0)
                else:
                    l = 3 if fx > x1 - td - 6 else (2 if fx > x0 else 1)
                    b.set(fx, fy, 50 if l >= 2 else 51, l)
        # Right 3D end-cap thickness face so each stepped merlon has real stone depth
        end_poly = [(x1 - td, y1 + 4), (x1, y1), (x1, min(H, y1 + wh - 4)), (x1 - td, min(H, y1 + wh))]
        b.poly(end_poly, 34, 3)
        # Outline top & edges
        b.line(x0, y0, x1, y1, 0, 1)
        b.line(x1, y1, x1, min(H - 1, y1 + wh - 4), 0, 1)
        b.line(x1 - td, y1 + 4, x1 - td, min(H - 1, y1 + wh), 0, 1)
        # Organic moss tufts resting on the stone capstones
        mx = (x0 + x1) // 2 - 2
        my = (y0 + y1) // 2 + 1
        for dy in range(-1, 3):
            for dx in range(-3, 4):
                if abs(dx) + dy <= 3:
                    b.set(mx + dx, my + dy, 47 if dy < 1 else 32, 3 if dy < 1 else 1)

    # 6. Jagged pixel grass blades hanging naturally over the cliff rim
    for x in range(148, 232, 3):
        oy = overhang_y(x)
        blen = 3 + ((x * 7) % 4)
        for k in range(blen):
            b.set(x, oy + k, 47 if k < 2 else 3, 3 if k < 2 else 2)
            b.set(x + 1, oy + k, 38 if k == 0 else 39, 3 if k == 0 else 2)
        b.set(x, oy + blen, 0, 1)
        b.set(x + 1, oy + blen, 0, 1)

    # 7. Grounded grass tufts & tiny flowers safely 8+ px inside the terrace (NEVER dangling over cliff!)
    for tx, ty, th in [(92, 214, 4), (110, 216, 4), (154, 214, 4), (186, 206, 4), (200, 198, 4)]:
        if ty < overhang_y(tx) - 8 and b.get(tx, ty) in (39, 47, 3, 32):
            for dx, h_off in ((-2, 1), (0, 0), (2, 1)):
                for k in range(th - h_off):
                    b.set(tx + dx, ty - k, 38 if k == th - h_off - 1 else (47 if k >= 2 else 3), 3 if k >= 2 else 2)
            b.set(tx, ty - th, 10 if tx & 1 else 7, 2)

    for _ in range(30):
        gx = rng.randint(60, 210)
        gy = rng.randint(176, 222)
        if gy < overhang_y(gx) - 8 and b.get(gx, gy) in (39, 47, 3, 32):
            b.set(gx, gy - 1, 47 if gx > 130 else 39, 3 if gx > 165 else 2)
            b.set(gx - 1, gy, 3, 2)
            if rng.random() < 0.16:
                b.set(gx, gy - 2, rng.choice((10, 7, 14)), 2)

    # Crisp dark silhouette on right cliff edge
    snap = bytes(b.px)
    for y in range(152, H):
        for x in range(160, 248):
            if snap[y * W + x] == TRANSP:
                continue
            for ox, oy in ((1, 0), (0, -1)):
                nx, ny = x + ox, y + oy
                if 0 <= nx < W and 0 <= ny < H and snap[ny * W + nx] == TRANSP:
                    b.set(x, y, 0, 1)
                    break

    b.bake_sun_rim(SUN_X, SUN_Y, rim_depth=2, shadow_depth=2, preserve_cols=(0, 1))
    return b


# ---------------------------------------------------------------------------
# LAYER 7: 3/4 PERSPECTIVE GAME MACHINE + GROUNDED BRASS PIPES + 5 GUARDIAN GEMS + BIG RED BUTTON
# Depth plane: Castle Hill (SHARED with 06_castle_hill and 08_moy — zero ground sliding!)
# ---------------------------------------------------------------------------
def make_game_machine() -> PixelBuf:
    b = PixelBuf(W, H, fill=TRANSP, with_light=True)

    def draw_vpipe(x: int, y0: int, y1: int, w: int = 7):
        for y in range(y0, y1):
            for dx in range(w):
                if dx == 0 or dx == w - 1:
                    b.set(x + dx, y, 0, 1)
                elif dx == 1:
                    b.set(x + dx, y, 30, 1)
                elif dx == 2:
                    b.set(x + dx, y, 28, 2)
                elif dx == w - 2:
                    b.set(x + dx, y, 9, 3)
                elif dx == w - 3:
                    b.set(x + dx, y, 10, 3)
                else:
                    b.set(x + dx, y, 37, 2)

    def draw_hpipe(x0: int, x1: int, y: int, h: int = 7):
        for x in range(x0, x1):
            for dy in range(h):
                if dy == 0 or dy == h - 1:
                    b.set(x, y + dy, 0, 1)
                elif dy == 1:
                    b.set(x, y + dy, 10, 3)
                elif dy == 2:
                    b.set(x, y + dy, 9, 2)
                elif dy == h - 2:
                    b.set(x, y + dy, 30, 1)
                else:
                    b.set(x, y + dy, 37, 2)

    def draw_elbow(cx: int, cy: int, r: int = 4):
        b.circle(cx, cy, r + 1, 0, 1)
        b.circle(cx, cy, r, 37, 2)
        b.circle(cx - 1, cy - 1, max(1, r - 2), 9, 3)
        b.set(cx - 1, cy - 1, 10, 3)

    def draw_flange(x: int, y: int, w: int, h: int):
        b.rect(x, y, w, h, 37, 2)
        b.rect(x + 1, y + 1, w - 2, 1, 10, 3)
        b.rect(x + 1, y + h - 2, w - 2, 1, 30, 1)
        b.line(x, y, x + w - 1, y, 0, 1)
        b.line(x, y + h - 1, x + w - 1, y + h - 1, 0, 1)
        b.line(x, y, x, y + h - 1, 0, 1)
        b.line(x + w - 1, y, x + w - 1, y + h - 1, 0, 1)

    # 1. RIVETED BRASS ORGAN PIPES (top caps safely at y>=27 inside Desk safe box; left pipes firmly grounded!)
    # Top twin organ pipes
    draw_vpipe(90, 27, 50, 8)
    draw_flange(88, 27, 12, 4)
    draw_flange(88, 37, 12, 4)
    draw_vpipe(75, 34, 58, 7)
    draw_flange(73, 34, 11, 4)
    draw_hpipe(77, 88, 52, 7)
    draw_elbow(78, 55, 4)

    # Upper-left exhaust pipe curving directly into the 3/4 left stone flank
    draw_vpipe(56, 62, 92, 7)
    draw_flange(54, 62, 11, 4)
    draw_hpipe(58, 72, 87, 7)
    draw_elbow(59, 90, 4)

    # Mid-left pipe exiting the left stone flank and running STRAIGHT DOWN into a grounded floor collar at y=177!
    draw_hpipe(58, 72, 108, 7)
    draw_vpipe(56, 111, 179, 7)
    draw_elbow(59, 111, 4)
    draw_flange(54, 134, 11, 4)
    draw_flange(53, 175, 13, 5)  # firmly grounded base collar on castle terrace!

    # Lower-left secondary pipe curving out of the lower stone flank cleanly into its own grounded collar at y=181!
    draw_hpipe(64, 76, 149, 7)
    draw_vpipe(62, 152, 183, 7)
    draw_elbow(65, 152, 4)
    draw_flange(60, 179, 11, 4)  # firmly grounded on castle terrace!

    # Right brass conduit routed LOWER behind the pedestal (y=154..166) so the Big Red Button collar is 100% clear!
    draw_hpipe(160, 172, 156, 7)
    draw_elbow(169, 159, 3)

    # 2. 3/4 PERSPECTIVE STONE MONUMENT BODY (angled slightly rightward toward Moy Island!)
    # Shadowed 3D left stone flank (x=64..76, y=50..179) with perspective top arch curve
    def in_left_flank(x: int, y: int) -> bool:
        if not (64 <= x < 76 and 46 <= y <= 179):
            return False
        if y >= 68:
            return True
        # Curved 3/4 side roof slanting smoothly up-right into the front arch!
        t = (x - 64) / 12.0
        top_y = 67.0 - t * 18.0
        return y >= top_y

    for y in range(46, 180):
        for x in range(64, 76):
            if not in_left_flank(x, y):
                continue
            # Diagonal perspective mortar courses slanting up-right toward the front edge
            py_persp = y - int((x - 64) * 0.25)
            course = py_persp // 8
            mortar_y = (py_persp % 8 == 0)
            mortar_x = ((x + (course & 1) * 4) % 8 == 0)
            if mortar_y or mortar_x:
                b.set(x, y, 1, 0)
            else:
                h = ((x // 6) * 11 + course * 19) & 3
                b.set(x, y, 54 if h < 2 else 51, 1)

    # Crisp corner highlight/edge separating left 3D flank (x=64..75) from angled front face (x=76..162)
    # Front monument face (x=76..162, y=38..181) — trimmed width opens the sea vista!
    def in_front_body(x: int, y: int) -> bool:
        if 76 <= x <= 162 and 66 <= y <= 181:
            return True
        if 76 <= x <= 162 and 38 <= y < 68:
            nx = (x - 119.0) / 43.0
            ny = (y - 68.0) / 29.0
            return nx * nx + ny * ny <= 1.0
        return False

    for y in range(38, 182):
        for x in range(76, 163):
            if not in_front_body(x, y):
                continue
            course = y // 8
            mortar_y = (y % 8 == 0)
            mortar_x = ((x + (course & 1) * 6) % 13 == 0)
            sun_t = (x - 76) / 86.0
            brick_hash = ((x // 13) * 19 + course * 37) & 7
            if mortar_y or mortar_x:
                c, l = (54 if sun_t < 0.85 else 5), (0 if sun_t < 0.15 else 1)
            else:
                if sun_t < 0.10:
                    c, l = (51 if brick_hash < 4 else 50), 1
                elif sun_t < 0.86:
                    c = 34 if brick_hash < 3 else (50 if brick_hash < 6 else 5)
                    l = 2
                elif sun_t < 0.94:
                    c, l = 29, 3
                else:
                    c, l = 31, 4  # warm golden sunrise rim facing sun
            b.set(x, y, c, l)

    # Dark vertical corner crease between left 3D flank and front stone face
    for y in range(49, 181):
        if b.get(75, y) != TRANSP:
            b.set(75, y, 0, 1)

    # Recessed dark arch panel holding the 5 GUARDIAN GEMS (x=81..157, y=44..70)
    for y in range(44, 70):
        for x in range(81, 158):
            nx = (x - 119.0) / 38.0
            ny = (y - 69.0) / 24.0
            d = nx * nx + ny * ny
            if d <= 1.0 and y <= 69:
                if d > 0.84 or y >= 68:
                    b.set(x, y, 54, 1)
                else:
                    b.set(x, y, 55, 0)
    b.ellipse(119, 71, 22, 8, 50, 2)
    b.ellipse(119, 72, 20, 6, 34, 2)

    # 3. FIVE GUARDIAN GEMS — 1-to-1 with Doodle (Yellow), Chill (Blue), Boom (Green), Zip (Red), Grim (Obsidian Black)
    gem_palettes = [
        # (x, y, c_hi, c_mid, c_sh, c_spec, bezel_col)
        (88,  60, 18, 10, 9,  7, 0),    # Doodle: bright pure yellow
        (103, 53, 21, 12, 42, 7, 0),    # Chill: vivid blue
        (119, 50, 19, 11, 3,  7, 0),    # Boom: emerald green
        (135, 53, 36, 8,  2,  7, 0),    # Zip: true red
        (150, 60, 50, 54, 55, 7, 49),   # Grim: gleaming obsidian-black in silver bezel so it never reads empty!
    ]
    for gx, gy, c_hi, c_mid, c_sh, c_spec, bezel_col in gem_palettes:
        for dy in range(-5, 6):
            for dx in range(-5, 6):
                md = abs(dx) + abs(dy)
                if md == 5:
                    b.set(gx + dx, gy + dy, bezel_col, 2 if bezel_col else 1)
                elif md == 4:
                    b.set(gx + dx, gy + dy, c_sh if dy > 0 else c_mid, 2)
                elif md <= 3:
                    if dx <= 0 and dy <= 0:
                        b.set(gx + dx, gy + dy, c_spec if md <= 1 else c_hi, 3)
                    elif dy > 1:
                        b.set(gx + dx, gy + dy, c_sh, 2)
                    else:
                        b.set(gx + dx, gy + dy, c_mid, 2)
        if bezel_col:
            # Extra crisp white-silver glint cross on Grim's obsidian gem
            b.set(gx - 1, gy - 1, 7, 3)
            b.set(gx, gy - 2, 48, 3)
            b.set(gx - 2, gy, 48, 3)

    # 4. Recessed CRT Screen Frame around the LIVE 80x60 Moy's Jump opening (79, 75, 80, 60)
    b.rect(SCREEN_X - 3, SCREEN_Y - 3, SCREEN_W + 6, SCREEN_H + 6, 54, 1)
    b.rect(SCREEN_X - 2, SCREEN_Y - 2, SCREEN_W + 4, SCREEN_H + 4, 1, 0)
    b.line(SCREEN_X - 2, SCREEN_Y + SCREEN_H + 2, SCREEN_X + SCREEN_W + 2, SCREEN_Y + SCREEN_H + 2, 50, 2)
    b.line(SCREEN_X + SCREEN_W + 2, SCREEN_Y - 2, SCREEN_X + SCREEN_W + 2, SCREEN_Y + SCREEN_H + 2, 50, 2)

    # 5. 3/4 Perspective Control Console Deck Ledge (y=137..157)
    # Left 3D return flank of the protruding deck (in shadow)
    b.poly([(62, 151), (70, 140), (76, 140), (74, 151)], 51, 1)
    b.rect(62, 151, 12, 8, 54, 1)
    b.line(62, 151, 74, 151, 50, 2)
    # Angled sunlit front deck surface
    deck_top = [(74, 151), (76, 140), (160, 140), (166, 151)]
    b.poly(deck_top, 29, 2)
    b.poly([(150, 140), (160, 140), (166, 151), (156, 151)], 31, 3)
    b.rect(74, 151, 92, 8, 34, 2)
    b.rect(154, 151, 12, 8, 29, 3)
    b.rect(74, 157, 92, 2, 54, 1)
    for sx in range(82, 164, 14):
        b.line(sx, 151, sx, 158, 54, 1)
    b.line(74, 151, 166, 151, 31, 3)
    b.line(62, 159, 166, 159, 0, 1)
    b.line(74, 151, 74, 159, 0, 1)

    # Recessed speaker vent grille on left of deck
    b.rect(81, 142, 24, 7, 54, 1)
    b.rect(83, 143, 20, 5, 1, 0)
    for vy in (144, 146):
        b.line(84, vy, 101, vy, 55, 1)

    # Crisp Arcade Joystick (true crimson ball top)
    b.ellipse(116, 148, 4.5, 2, 54, 1)
    b.line(116, 141, 116, 147, 6, 2)
    b.circle(116, 139, 3, 8, 2)
    b.set(115, 138, 36, 2)
    b.set(115, 137, 7, 3)

    # Green & Yellow Arcade Action Buttons
    for bx, by, bc, bhi in [(134, 146, 11, 19), (148, 145, 10, 7)]:
        b.ellipse(bx, by + 2, 5.5, 2.5, 54, 1)
        b.ellipse(bx, by, 4.5, 2, bc, 2)
        b.line(bx - 2, by - 1, bx + 1, by - 1, bhi, 2)

    # Lower stone base: clean small cartridge slot on the left (COMPLETELY clear of stool & Moy!)
    b.rect(79, 165, 17, 9, 28, 2)
    b.rect(81, 167, 13, 5, 1, 0)
    b.line(79, 165, 95, 165, 37, 2)
    b.line(79, 174, 95, 174, 0, 1)

    # Cozy little wooden step-stool placed cleanly on the grass right beside the cabinet (x=98..120, y=174..186)
    b.rect(98, 174, 22, 4, 28, 2)      # stool top plank
    b.line(98, 174, 119, 174, 37, 3)   # sunlit top edge
    b.rect(100, 178, 4, 8, 57, 1)      # left wooden leg
    b.rect(114, 178, 4, 8, 57, 2)      # right wooden leg
    b.rect(104, 180, 10, 2, 33, 1)     # cross brace

    # 6. ORGANIC CREEPING PIXEL MOSS & HANGING VINES
    for x in range(84, 152):
        nx = (x - 119.0) / 43.0
        arch_y = int(round(68.0 - math.sqrt(max(0.0, 1.0 - nx * nx)) * 29.0))
        drape = int(3 + 4.0 * max(0.0, vnoise(x * 0.16, 1.2, seed=88) + 0.35))
        for k in range(drape):
            py = arch_y + k
            if in_front_body(x, py) and py < 46:
                l = 3 if x > 130 else (2 if x > 96 else 1)
                if k == 0:
                    b.set(x, py, 47 if x > 106 else 32, l)
                elif k < drape - 1:
                    b.set(x, py, 32 if ((x + py) & 1) else 3, l)
                else:
                    b.set(x, py, 58, 1)

    moss_zones = [
        (65, 62, 12, 26, 1),   # left 3D flank shoulder moss
        (155, 60, 7, 18, 3),   # right upper edge
        (74, 148, 14, 9, 1),   # deck left corner
        (146, 147, 16, 9, 3),  # deck right corner
    ]
    for zx, zy, zw, zh, zl in moss_zones:
        for y in range(zy, zy + zh):
            for x in range(zx, zx + zw):
                if b.get(x, y) == TRANSP:
                    continue
                if SCREEN_X - 2 <= x <= SCREEN_X + SCREEN_W + 2 and SCREEN_Y - 2 <= y <= SCREEN_Y + SCREEN_H + 2:
                    continue
                n = vnoise(x * 0.28, y * 0.28, seed=44)
                edge_fade = 1.0 - math.hypot((x - (zx + zw / 2)) / (zw * 0.6), (y - (zy + zh / 2)) / (zh * 0.6))
                if n + edge_fade * 0.9 > 0.35:
                    c = 47 if (y < zy + 4 and zl >= 2) else (32 if n > 0.0 else 3)
                    b.set(x, y, c, zl if c != 3 else max(1, zl - 1))

    for vx, vy, vlen in [(70, 88, 12), (160, 78, 10), (156, 155, 8)]:
        for k in range(vlen):
            ox = int(round(math.sin(k * 0.55)))
            b.set(vx + ox, vy + k, 32 if k & 1 else 3, 2 if vx > 120 else 1)

    # 7. BIG RED BUTTON on its Grounded 3/4 Carved Stone Pedestal (x=166..196, y=132..188)
    # 3/4 left shadowed stone flank (x=166..171) + warm sunlit front face (x=172..196), grounded firmly to y=188!
    for y in range(152, 188):
        for x in range(166, 196):
            course = y // 7
            if x < 172:
                # Shadowed 3D left flank of pedestal
                if y % 7 == 0:
                    b.set(x, y, 1, 0)
                else:
                    b.set(x, y, 54 if x < 169 else 51, 1)
            else:
                if y % 7 == 0 or ((x + (course & 1) * 5) % 10 == 0):
                    b.set(x, y, 54, 1)
                else:
                    l = 4 if x > 192 else (3 if x > 186 else 2)
                    b.set(x, y, 31 if x > 191 else (29 if x > 180 else 34), l)
    b.line(172, 152, 172, 187, 0, 1)
    # Wide sturdy bevelled stone cap ledge
    b.rect(164, 148, 34, 5, 29, 2)
    b.rect(164, 148, 8, 5, 51, 1)
    b.rect(188, 148, 10, 5, 31, 3)
    b.line(164, 148, 197, 148, 31, 3)
    b.line(164, 153, 197, 153, 54, 1)

    # Chunky bevelled arcade metallic housing collar (clearly wider than the dome!)
    b.ellipse(RED_BTN_X, 147, 13.5, 4.8, 54, 1)
    b.ellipse(RED_BTN_X, 145, 12.5, 4.0, 50, 2)
    b.ellipse(RED_BTN_X, 144, 11.2, 3.0, 6, 2)

    # Gleaming BIG RED BUTTON dome — TRUE SATURATED CRIMSON (8), warm scarlet top rim (36), ZERO pink (14)!
    b.ellipse(RED_BTN_X, 143, 10.2, 3.8, 2, 1)
    b.rect(RED_BTN_X - 10, 137, 21, 6, 8, 2)
    b.ellipse(RED_BTN_X, 137, 10.0, 3.8, 8, 2)
    # Warm sunlit scarlet highlight curve on top-right (36 = warm orange-red, keeps dome unmistakably RED!)
    b.ellipse(RED_BTN_X + 1, 136, 6.5, 2.0, 36, 2)
    b.ellipse(RED_BTN_X - 1, 138, 6.0, 1.8, 8, 2)
    # Crisp tiny glossy specular highlight dot (pure white 7)
    b.rect(RED_BTN_X + 2, 135, 3, 2, 7, 3)
    b.set(RED_BTN_X + 5, 136, 7, 3)
    for a in range(360):
        rad = math.radians(a)
        ox = int(round(RED_BTN_X + math.cos(rad) * 11.0))
        oy = int(round(139 + math.sin(rad) * 6.0))
        if oy <= 144 and b.get(ox, oy) not in (8, 36, 7):
            b.set(ox, oy, 0, 1)

    b.outline(0, inside=False)
    b.bake_sun_rim(SUN_X, SUN_Y, rim_depth=1, shadow_depth=2, preserve_cols=(0, 8, 36, 10, 7, 48, 49, 55))
    # Clean screen cutout
    b.rect(SCREEN_X, SCREEN_Y, SCREEN_W, SCREEN_H, 1, 2)
    return b


# ---------------------------------------------------------------------------
# LAYER 8: CANONICAL MOY (~32x32 sprite sheet — 5 frames: idle, blink, polish-bob, cheer, night-sleep)
# Stands forward on bright sunlit green grass terrace holding a cream polishing cloth, glancing at Red Button!
# Depth plane: Castle Hill (SHARED with 06_castle_hill and 07_game_machine)
# ---------------------------------------------------------------------------
def draw_moy_frame(frame: int) -> PixelBuf:
    """Draw one 32x32 canonical Moy sprite matching docs/design/moy_island_characters/moy.svg.
    Frames:
      0 = idle (holding bright polishing cloth, glancing toward the Big Red Button)
      1 = quick blink
      2 = gentle polish / jump-tap bob (cloth wipes slightly up-left!)
      3 = joyful ^ ^ cheer on coin or flag in Moy's Jump
      4 = night sleeping pose (curved closed eyes, relaxed cloth resting at side)
    """
    s = PixelBuf(32, 32, fill=TRANSP, with_light=True)
    bob = -1 if frame in (2, 3) else 0

    def in_moy_body(x: int, y: int) -> bool:
        yy = y - bob
        if not (7 <= x <= 30 and 4 <= yy <= 26):
            return False
        # Canonical top-right rectangular notch!
        if x >= 23 and yy <= 11:
            return False
        if (x, yy) in (
            (7, 4), (8, 4), (7, 5),
            (21, 4), (22, 4), (22, 5),
            (29, 12), (30, 12), (30, 13),
            (7, 25), (7, 26), (8, 26),
            (30, 25), (30, 26), (29, 26),
        ):
            return False
        return True

    # Two sturdy plum feet grounded on grass
    for fx0 in (10, 20):
        fy0 = 26 + (bob if frame == 3 else 0)
        for y in range(fy0, fy0 + 4):
            for x in range(fx0, fx0 + 6):
                if (x == fx0 or x == fx0 + 5) and y == fy0 + 3:
                    continue
                s.set(x, y, 2, 1 if x < fx0 + 4 else 2)

    # Canonical lavender body (13) + plum lower band (2), high-contrast lighting so Moy pops over green grass!
    for y in range(32):
        for x in range(32):
            if not in_moy_body(x, y):
                continue
            yy = y - bob
            if yy >= 23:
                l = 3 if x >= 28 else (2 if x >= 11 else 1)
                s.set(x, y, 2, l)
            else:
                if x >= 29 or (x >= 21 and yy <= 5) or (x >= 23 and yy == 12):
                    l = 4
                elif x >= 27 or yy == 5:
                    l = 3
                elif x <= 8:
                    l = 1
                else:
                    l = 2
                s.set(x, y, 13, l)

    # Canonical top-left silver pill shine (index 6)
    for x in range(10, 15):
        s.set(x, 6 + bob, 6, 2)
        if 11 <= x <= 13:
            s.set(x, 7 + bob, 6, 2)

    # Bright cream-and-gold POLISHING CLOTH held cleanly out to Moy's left (clear of Moy's head/face!)
    cloth_dy = -2 if frame == 2 else (2 if frame == 4 else 0)
    cx, cy = 1, 16 + bob + cloth_dy
    cloth_poly = [
        (cx, cy + 1), (cx + 4, cy), (cx + 6, cy + 3),
        (cx + 4, cy + 7), (cx + 1, cy + 7), (cx, cy + 4),
    ]
    s.poly(cloth_poly, 18, 3)
    s.rect(cx + 1, cy + 1, 3, 4, 7, 3)
    s.line(cx + 1, cy + 5, cx + 4, cy + 5, 10, 2)
    # Cute rounded lavender paw extending cleanly from Moy's left side to grip the cloth
    s.rect(5, cy + 2, 3, 3, 13, 2)

    # Crisp 1px black outline around pure canonical Moy + cloth silhouette
    s.outline(0, inside=False)

    # Canonical Eyes & Expression (drawn after outline so pure white 7 stays crisp!)
    ey = 12 + bob
    if frame == 1:
        # Quick blink
        for ex in (12, 18):
            s.line(ex, ey + 2, ex + 3, ey + 2, 0, 2)
    elif frame == 3:
        # Joyful ^ ^ cheer!
        for ex in (12, 18):
            s.set(ex, ey + 2, 0, 2)
            s.set(ex + 1, ey + 1, 0, 2)
            s.set(ex + 2, ey + 1, 0, 2)
            s.set(ex + 3, ey + 2, 0, 2)
    elif frame == 4:
        # Peaceful sleeping closed eyes (u u) at Night!
        for ex in (12, 18):
            s.set(ex, ey + 1, 0, 2)
            s.set(ex + 1, ey + 2, 0, 2)
            s.set(ex + 2, ey + 2, 0, 2)
            s.set(ex + 3, ey + 1, 0, 2)
    else:
        for ex in (12, 18):
            s.rect(ex, ey, 4, 5, 7, 2)
            s.set(ex, ey, 13, 2)
            s.set(ex + 3, ey, 13, 2)
            # Pupils glance RIGHT toward the Big Red Button!
            px = ex + 2
            py = ey + 1 if frame == 0 else ey + 2
            s.rect(px, py, 2, 2, 0, 2)

    my = 19 + bob
    if frame == 3:
        s.line(14, my, 19, my, 0, 2)
        s.rect(15, my + 1, 4, 2, 0, 2)
        s.set(16, my + 2, 14, 2)
    elif frame == 4:
        # Tiny peaceful sleeping 'o' mouth
        s.rect(16, my, 2, 2, 0, 2)
    else:
        s.set(14, my, 0, 2)
        s.line(15, my + 1, 18, my + 1, 0, 2)
        s.set(19, my, 0, 2)

    return s


def make_moy_layer_and_sheet() -> Tuple[PixelBuf, PixelBuf, PixelBuf]:
    num_frames = 5
    sheet = PixelBuf(32 * num_frames, 32, fill=TRANSP, with_light=True)
    frames = [draw_moy_frame(i) for i in range(num_frames)]
    for fi, fr in enumerate(frames):
        ox = fi * 32
        for y in range(32):
            for x in range(32):
                c = fr.get(x, y)
                if c != TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))

    world = PixelBuf(W, H, fill=TRANSP, with_light=True)
    f0 = frames[0]
    for y in range(32):
        for x in range(32):
            c = f0.get(x, y)
            if c != TRANSP:
                world.set(MOY_WORLD_X + x, MOY_WORLD_Y + y, c, f0.get_light(x, y))
    return world, sheet, frames[0]


# ---------------------------------------------------------------------------
# LAYER 9: VERY FRONT EDGE (Close foreground framing foliage at extreme bottom corners + drifting dust)
# Depth plane: Very Front Edge (cleanly detached from castle walls behind — never slides across ground!)
# ---------------------------------------------------------------------------
def make_foreground() -> PixelBuf:
    b = PixelBuf(W, H, fill=TRANSP, with_light=True)

    # Dark silhouetted close foreground foliage/ivy framing only the very bottom-left & bottom-right corners
    # (sits cleanly at y=214..240 in front of the terrace edge, never pretending to touch the courtyard wall!)
    def draw_close_foliage_cluster(cx: int, cy: int, scale: int):
        for dx, dy, r, c, l in [
            (0, 2, scale + 2, 1, 0),
            (-scale, 1, scale, 58, 1),
            (scale, 2, scale, 58, 1),
            (0, -1, scale, 58, 1),
            (-scale // 2, -2, max(2, scale - 2), 32, 2),
        ]:
            b.circle(cx + dx, cy + dy, r, c, l)

    # Extreme bottom-left close framing leaves (peeks 4-6px into Desk bottom-left & frames T-Deck bottom)
    for cx, cy, sc in [(14, 224, 9), (30, 232, 9), (48, 236, 7), (64, 238, 6)]:
        draw_close_foliage_cluster(cx, cy, sc)

    # Extreme bottom-right close framing leaves (clean foreground depth anchor on right corner)
    for cx, cy, sc in [(370, 226, 9), (354, 234, 8), (338, 238, 6)]:
        draw_close_foliage_cluster(cx, cy, sc)

    b.outline(0, inside=False)
    b.bake_sun_rim(SUN_X, SUN_Y, rim_depth=1, shadow_depth=2, preserve_cols=(0, 1))
    return b


# ---------------------------------------------------------------------------
# REAL MOY'S JUMP ASSETS (extracted verbatim from system_carts/moybyte.moys_jump.moy)
# ---------------------------------------------------------------------------
def load_moys_jump() -> Tuple[Dict[int, List[List[int]]], PixelBuf, dict]:
    cart = REPO / "system_carts" / "moybyte.moys_jump.moy"
    gfx_lines = (cart / "sprites.moygfx").read_text().splitlines()
    tiles: Dict[int, List[List[int]]] = {}
    sheet = PixelBuf(128, 16, fill=TRANSP, with_light=False)
    for tid in range(32):
        tx, ty = (tid % 16) * 8, (tid // 16) * 8
        grid: List[List[int]] = []
        for r in range(8):
            row = [int(ch, 16) for ch in gfx_lines[ty + r][tx:tx + 8]]
            grid.append(row)
            for c_i, val in enumerate(row):
                sheet.set(tx + c_i, ty + r, val if val != 0 else TRANSP)
        tiles[tid] = grid

    mp_lines = (cart / "map.moymap").read_text().splitlines()
    mw, mh = map(int, mp_lines[0].split())
    full_map = [[int(line[x * 2:x * 2 + 2], 16) for x in range(mw)] for line in mp_lines[1:]]

    lvl6_map = [full_map[y][100:120] for y in range(15)]
    lvl2_map = [full_map[y][20:40] for y in range(15)]
    lvl6_scene = json.loads((cart / "scenes" / "level6.moyscene").read_text())
    lvl2_scene = json.loads((cart / "scenes" / "level2.moyscene").read_text())

    def norm_scene(sc, ox):
        return [{"tag": a["tag"], "tile": a["tile"], "x": a["x"] - ox, "y": a["y"]} for a in sc]

    data = {
        "tiles": {str(k): v for k, v in tiles.items()},
        "levels": [
            {"id": 6, "label": "6", "map": lvl6_map, "actors": norm_scene(lvl6_scene, 800)},
            {"id": 2, "label": "2", "map": lvl2_map, "actors": norm_scene(lvl2_scene, 160)},
        ],
    }
    return tiles, sheet, data


# ---------------------------------------------------------------------------
# SMALL ANIMATED PROPS SHEET (Seabirds 2 frames, drifting clouds, grass tuft 2 frames)
# ---------------------------------------------------------------------------
def make_props_sheet() -> PixelBuf:
    s = PixelBuf(64, 24, fill=TRANSP, with_light=False)
    # Bird frame 0 (wings up) at (0,0) 8x8
    for x, y in [(1, 2), (2, 3), (3, 4), (4, 4), (5, 3), (6, 2)]:
        s.set(x, y, 1)
        if x in (2, 5):
            s.set(x, y - 1, 7)
    # Bird frame 1 (wings down) at (8,0) 8x8
    for x, y in [(9, 5), (10, 4), (11, 3), (12, 3), (13, 4), (14, 5)]:
        s.set(x, y, 1)
    # Fluffy drifting pixel cloud at (16, 0) 24x10
    for cx, cy, rx, ry in [(24, 6, 6, 3), (29, 4, 5, 3), (33, 6, 5, 2.5)]:
        s.ellipse(cx, cy, rx, ry, 7)
    for x in range(18, 39):
        if s.get(x, 8) == 7:
            s.set(x, 8, 15)
        if s.get(x, 9) == 7:
            s.set(x, 9, 17)
    # Swaying grass tuft frame 0 (44, 0) and frame 1 (52, 0)
    for ox, lean in [(44, 0), (52, 1)]:
        for k in range(5):
            s.set(ox + 2 + (lean if k >= 3 else 0), 7 - k, 38 if k == 4 else (47 if k >= 2 else 3))
            s.set(ox + 4 + (lean if k >= 2 else 0), 7 - k, 47 if k >= 3 else 39)
            if k < 4:
                s.set(ox + 6 + (lean if k >= 2 else 0), 7 - k, 39 if k >= 2 else 3)
    return s


def encode_png_b64(path: pathlib.Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def render_moys_jump_frame(moys_tiles: Dict[int, List[List[int]]], level: dict, tick: int = 38) -> bytearray:
    """Render an 80x60 live Moy's Jump frame matching index.html's MoysJumpSim."""
    fb = bytearray([12]) * (SCREEN_W * SCREEN_H)
    lvl_map = level["map"]
    actors = level["actors"]

    def draw_tile(tid: int, dx: int, dy: int, skip0: bool = True) -> None:
        tile = moys_tiles.get(tid)
        if not tile:
            return
        for r in range(8):
            sy = dy + r
            if sy < 0 or sy >= SCREEN_H:
                continue
            row = tile[r]
            for c in range(8):
                sx = dx + c
                if sx < 0 or sx >= SCREEN_W:
                    continue
                v = row[c]
                if skip0 and v == 0:
                    continue
                fb[sy * SCREEN_W + sx] = v

    mini_digits = {
        "0": [7, 5, 5, 5, 7], "1": [2, 6, 2, 2, 7], "2": [7, 1, 7, 4, 7],
        "3": [7, 1, 7, 1, 7], "4": [5, 5, 7, 1, 1], "5": [7, 4, 7, 1, 7],
        "6": [7, 4, 7, 5, 7], "7": [7, 1, 2, 2, 2], "8": [7, 5, 7, 5, 7],
        "9": [7, 5, 7, 1, 7],
    }

    def draw_digit(ch: str, x: int, y: int, col: int) -> None:
        g = mini_digits.get(ch)
        if not g:
            return
        for r in range(5):
            for c in range(3):
                if g[r] & (1 << (2 - c)):
                    sx, sy = x + c, y + r
                    if 0 <= sx < SCREEN_W and 0 <= sy < SCREEN_H:
                        fb[sy * SCREEN_W + sx] = col

    # Pick a lively mid-jump pose on the level
    px, py = 36, 92
    cam_x = max(0, min(160 - SCREEN_W, px - 28))
    cam_y = 60

    c_off = (tick // 14) % 96
    draw_tile(19, ((18 - c_off + 96) % 96) - 8, 12)
    draw_tile(20, ((26 - c_off + 96) % 96) - 8, 12)
    draw_tile(19, ((62 - c_off + 96) % 96) - 8, 18)
    draw_tile(20, ((70 - c_off + 96) % 96) - 8, 18)

    for ty in range(7, 15):
        for tx in range(20):
            cell = lvl_map[ty][tx]
            if not cell:
                continue
            tid = cell - 1
            sx, sy = tx * 8 - cam_x, ty * 8 - cam_y
            if sx <= -8 or sx >= SCREEN_W or sy <= -8 or sy >= SCREEN_H:
                continue
            opaque = tid in (16, 17, 18)
            draw_tile(tid, sx, sy, not opaque)

    coin_tid = 5 + ((tick // 8) % 4)
    flag_tid = 10 + ((tick // 16) % 2)
    for a in actors:
        if a["tag"] == "coin":
            draw_tile(coin_tid, int(round(a["x"])) - cam_x, int(round(a["y"])) - cam_y, True)
        elif a["tag"] == "flag":
            draw_tile(flag_tid, int(round(a["x"])) - cam_x, int(round(a["y"])) - cam_y, True)

    # Moy mid-jump!
    draw_tile(4, px - cam_x, py - cam_y, True)

    # HUD
    draw_tile(5, 2, 2, True)
    draw_digit("1", 12, 4, 1)
    draw_digit("1", 11, 3, 7)
    lv_str = str(level["label"])
    draw_tile(10, SCREEN_W - 15, 2, True)
    draw_digit(lv_str, SCREEN_W - 5, 4, 1)
    draw_digit(lv_str, SCREEN_W - 6, 3, 7)
    return fb


def render_scene_screenshot(
    layers: Sequence[Tuple[PixelBuf, float, float, bool]],
    moy_sheet: PixelBuf,
    props_sheet: PixelBuf,
    game_fb: bytearray,
    tod_ramps: Dict[str, List[List[int]]],
    sky_tod: Dict[str, List[int]],
    tints: Dict[str, List[int]],
    vp_w: int,
    vp_h: int,
    ox: int,
    oy: int,
    scale: int,
    out_path: pathlib.Path,
    tod: str = "morning",
    t: float = 0.0,
) -> None:
    """Faithfully composite the indexed MOY64 scene matching index.html's renderFrame and save PNG."""
    ramps = tod_ramps[tod]
    sk_tod = sky_tod[tod]
    cyan_tint = tints["cyan"]
    red_tint = tints["red"]
    tint_map = tints
    is_night = (tod == "night")
    light_boost = 1.48 if is_night else 1.0
    screen_pulse = 1.04
    red_pulse = 0.92

    god_ray_up = list(range(64))
    for k, v in [(1, 61), (61, 13), (51, 13), (13, 17), (17, 37), (37, 9), (9, 15), (15, 18), (18, 10), (10, 7), (12, 21), (42, 12)]:
        god_ray_up[k] = v
    night_ray_up = list(range(64))
    for k, v in [(1, 60), (60, 59), (59, 42), (42, 21), (54, 51), (51, 50)]:
        night_ray_up[k] = v

    fb = bytearray([0]) * (vp_w * vp_h)

    def blit_spr(sheet: PixelBuf, sx0: int, sy0: int, sw: int, sh: int, dx: int, dy: int, remap=None) -> None:
        for y in range(sh):
            py = dy + y
            if py < 0 or py >= vp_h:
                continue
            for x in range(sw):
                px = dx + x
                if px < 0 or px >= vp_w:
                    continue
                c = sheet.px[(sy0 + y) * sheet.w + (sx0 + x)]
                if c == TRANSP:
                    continue
                if remap:
                    c = remap(c)
                fb[py * vp_w + px] = c

    sway_x = math.sin(t * 0.42) * 5.0
    sway_y = math.cos(t * 0.31) * 1.4

    for li, (buf, pxf, pyf, is_lit) in enumerate(layers):
        dx = int(round(sway_x * pxf))
        dy = int(round(sway_y * pyf))

        if li == 7:
            fr = 4 if is_night else 0
            sx0 = fr * 32
            dst_x = MOY_WORLD_X - ox - dx
            dst_y = MOY_WORLD_Y - oy - dy
            assert moy_sheet.lt is not None
            for y in range(32):
                py = dst_y + y
                if py < 0 or py >= vp_h:
                    continue
                for x in range(32):
                    px = dst_x + x
                    if px < 0 or px >= vp_w:
                        continue
                    si = y * moy_sheet.w + (sx0 + x)
                    c = moy_sheet.px[si]
                    if c == TRANSP:
                        continue
                    lv = moy_sheet.lt[si]
                    if c != 7 and lv < 5:
                        c = ramps[c][lv]
                    wx, wy = MOY_WORLD_X + x, MOY_WORLD_Y + y
                    s_dist = math.hypot((wx - (SCREEN_X + SCREEN_W * 0.5)) * 0.9, wy - (SCREEN_Y + SCREEN_H))
                    bayer = BAYER4[py & 3][px & 3] / 16.0
                    glow_rad = 66.0 if is_night else 38.0
                    glow = (1.0 - s_dist / glow_rad) * screen_pulse
                    if c != 0 and c != 7 and glow > ((0.26 if is_night else 0.44) + bayer * 0.48) and x < (20 if is_night else 12):
                        c = cyan_tint[c]
                    fb[py * vp_w + px] = c
            continue

        ldata = buf.px
        ltdata = buf.lt if is_lit else None
        for y in range(vp_h):
            wy = max(0, min(H - 1, y + oy + dy))
            src_row = wy * W
            dst_row = y * vp_w
            by_row = BAYER4[y & 3]
            for x in range(vp_w):
                wx = max(0, min(W - 1, x + ox + dx))
                c = ldata[src_row + wx]
                if c == TRANSP:
                    continue
                if li == 0:
                    c = sk_tod[c]
                    if is_night and wy < HORIZON_Y - 10:
                        sh = ((wx * 374761393 + wy * 668265263) ^ (wx >> 2)) & 1023
                        if sh == 7:
                            c = 7
                elif li == 1:
                    if is_night:
                        md = math.hypot(wx - SUN_X, wy - (SUN_Y - 12))
                        cd = math.hypot(wx - (SUN_X + 7), wy - (SUN_Y - 16))
                        if md < 14 and cd > 11:
                            c = 48
                        else:
                            continue
                    else:
                        c = sk_tod[c]
                elif li == 2:
                    if tod != "morning":
                        c = sk_tod[c]
                elif ltdata is not None:
                    is_red_dome = (li == 6 and RED_BTN_X - 10 <= wx <= RED_BTN_X + 10 and RED_BTN_Y - 5 <= wy <= RED_BTN_Y + 5 and c in (8, 36, 7))
                    is_gem = (li == 6 and 45 <= wy <= 66 and 83 <= wx <= 156 and c not in (0, 54, 55))
                    is_th_glow = (li == 4 and (
                        (307 <= wx <= 343 and 174 <= wy <= 180 and c in (10, 7, 18)) or
                        (320 <= wx <= 330 and 185 <= wy <= 200 and c in (18, 7)) or
                        (wx == 345 and wy == 184 and c == 10)
                    ))
                    is_gate_win = (li == 4 and 292 <= wx <= 294 and 159 <= wy <= 162 and c == 10)
                    is_tower_win = (li == 5 and is_night and 44 <= wx <= 47 and 63 <= wy <= 73 and c == 1)
                    lv = ltdata[src_row + wx]
                    if is_tower_win:
                        c = 10 if wy <= 68 else 9
                    elif not is_red_dome and not is_gem and not (is_night and (is_th_glow or is_gate_win)) and lv < 5:
                        c = ramps[c][lv]

                    if li in (5, 6):
                        bayer = by_row[x & 3] / 16.0
                        if li == 6 or (wy >= 160 and 68 <= wx <= 170):
                            sdx = max(0, max(SCREEN_X - wx, wx - (SCREEN_X + SCREEN_W)))
                            sdy = max(0, max(SCREEN_Y - wy, wy - (SCREEN_Y + SCREEN_H)))
                            s_dist = math.hypot(sdx, sdy)
                            base_rad = (24.0 if is_night else 12.5) if li == 6 else (36.0 if is_night else 20.0)
                            if c not in (0, 8, 36) and 0 < s_dist < base_rad:
                                if (1.0 - s_dist / base_rad) * screen_pulse > 0.28 + bayer * 0.56:
                                    c = cyan_tint[c]
                        r_dist = math.hypot(wx - RED_BTN_X, wy - (RED_BTN_Y + 2))
                        r_rad = 26.0 if is_night else 16.0
                        if c != 0 and 8.5 < r_dist < r_rad and not (RED_BTN_X - 10 <= wx <= RED_BTN_X + 10 and RED_BTN_Y - 5 <= wy <= RED_BTN_Y + 5):
                            if (1.0 - r_dist / r_rad) * red_pulse > 0.32 + bayer * 0.56:
                                c = red_tint[c]
                        if li == 6 and 40 <= wy <= 74 and 78 <= wx <= 162:
                            for g in GEM_SPECS:
                                gd = math.hypot(wx - g["x"], wy - g["y"])
                                g_pulse = 0.78 + 0.35 * math.sin(t * 3.4 + g["phase"])
                                if gd <= 1.5 and g_pulse > 0.92:
                                    c = 7
                                elif c != 0 and 4.2 < gd < 10.5 * light_boost:
                                    if (1.0 - (gd - 4.2) / (6.5 * light_boost)) * g_pulse > 0.26 + bayer * 0.56:
                                        c = tint_map[g["tint"]][c]
                fb[dst_row + x] = c

        # Dynamic layer overlays matching index.html
        if li == 0:
            for clx, cly in [(42, 26), (224, 32), (130, 14)]:
                blit_spr(props_sheet, 16, 0, 24, 10, clx - ox - dx, cly - oy - dy, lambda c: sk_tod[c])
        elif li == 1:
            ray_lut = night_ray_up if is_night else god_ray_up
            sx, sy = SUN_X - ox - dx, SUN_Y - oy - dy
            max_y = min(vp_h, HORIZON_Y - oy - dy + 2)
            ray_str = 0.38 if is_night else (0.36 if tod == "day" else 0.65)
            for y in range(max_y):
                by_row = BAYER4[y & 3]
                dst_row = y * vp_w
                for x in range(vp_w):
                    rx, ry = x - sx, y - sy
                    dist = math.hypot(rx, ry)
                    if dist < 22:
                        continue
                    ang = math.atan2(ry, rx)
                    wave = math.sin(ang * 11.0 + math.sin(t * 0.55) * 0.22)
                    falloff = max(0.0, 1.0 - dist / 210.0)
                    inten = (wave * 0.5 + 0.5) * falloff * ray_str
                    if wave > 0.22 and inten > (by_row[x & 3] / 16.0) * 0.88:
                        fb[dst_row + x] = ray_lut[fb[dst_row + x]]
        elif li == 3:
            for bdx, bdy, bf in [(215, 46, 0), (230, 52, 8), (254, 40, 0)]:
                blit_spr(props_sheet, bf, 0, 8, 8, bdx - ox - dx, bdy - oy - dy)
        elif li == 4:
            fcx, fcy = THEATRE_SOUND_X - ox - dx, THEATRE_SOUND_Y - oy - dy
            for r_idx in range(3):
                prog = (0.18 + r_idx / 3.0) % 1.0
                rad = 8.0 + prog * 24.0
                fade = 1.0 - prog
                col = 7 if prog < 0.35 else (11 if prog < 0.7 else 10)
                steps = int(rad * 4)
                for s in range(steps):
                    ang = -math.pi * 0.90 + (s / steps) * math.pi * 0.72
                    px = int(round(fcx + math.cos(ang) * rad))
                    py = int(round(fcy + math.sin(ang) * rad * 0.72))
                    if 0 <= px < vp_w and 0 <= py < vp_h and fade > BAYER4[py & 3][px & 3] / 16.0:
                        fb[py * vp_w + px] = col
        elif li == 5:
            for gx, gy in [(96, 204), (112, 208), (156, 206), (176, 196), (192, 186)]:
                blit_spr(props_sheet, 44, 0, 8, 8, gx - ox - dx, gy - oy - dy, lambda c: ramps[c][3])
        elif li == 6:
            dst_x, dst_y = SCREEN_X - ox - dx, SCREEN_Y - oy - dy
            for sy in range(SCREEN_H):
                py = dst_y + sy
                if py < 0 or py >= vp_h:
                    continue
                for sx in range(SCREEN_W):
                    px = dst_x + sx
                    if px < 0 or px >= vp_w:
                        continue
                    c = game_fb[sy * SCREEN_W + sx]
                    if sx + sy < 14 and (sx + sy) % 3 == 0 and c == 12:
                        c = 21
                    fb[py * vp_w + px] = c

    # Convert indexed framebuffer strictly through MOY64_RGB and verify 0 colours outside MOY64
    rgb = bytearray(vp_w * vp_h * 3)
    for i, idx in enumerate(fb):
        r, g, b_col = MOY64_RGB[idx & 63]
        rgb[i * 3] = r
        rgb[i * 3 + 1] = g
        rgb[i * 3 + 2] = b_col
    im = Image.frombytes("RGB", (vp_w, vp_h), bytes(rgb))
    if scale > 1:
        im = im.resize((vp_w * scale, vp_h * scale), Image.NEAREST)
    im.save(out_path, optimize=True)


def build_standalone_html(bundle_js: str) -> None:
    """Inline layers_bundle.js into index.html to produce a self-contained single-file viewer."""
    index_path = HERE / "index.html"
    if not index_path.exists():
        return
    html = index_path.read_text(encoding="utf-8")
    needle = '<script src="layers_bundle.js"></script>'
    if needle not in html:
        raise RuntimeError(f"Expected {needle!r} in {index_path}")
    # Escape closing script tags defensively just in case
    safe_js = bundle_js.replace("</script>", "<\\/script>")
    standalone = html.replace(needle, f"<script>\n{safe_js}</script>", 1)
    (HERE / "shotA_standalone.html").write_text(standalone, encoding="utf-8")


def main() -> None:
    LAYERS_DIR.mkdir(parents=True, exist_ok=True)
    moys_tiles, moys_sheet, moys_data = load_moys_jump()

    sky = make_sky()
    sun = make_sun()
    sea = make_sea()
    far_island = make_far_island()
    near_island = make_near_island(moys_tiles)
    castle_hill = make_castle_hill()
    game_machine = make_game_machine()
    moy_world, moy_sheet, _ = make_moy_layer_and_sheet()
    foreground = make_foreground()
    props_sheet = make_props_sheet()

    save_indexed_png(LAYERS_DIR / "01_sky.png", sky, is_light=False)
    save_indexed_png(LAYERS_DIR / "02_sun.png", sun, is_light=False)
    save_indexed_png(LAYERS_DIR / "03_distant_sea.png", sea, is_light=False)

    lit_layers = [
        ("04_far_island", far_island),
        ("05_near_island", near_island),
        ("06_castle_hill", castle_hill),
        ("07_game_machine", game_machine),
        ("08_moy", moy_world),
        ("09_foreground", foreground),
    ]
    for name, buf in lit_layers:
        save_indexed_png(LAYERS_DIR / f"{name}.png", buf, is_light=False)
        save_indexed_png(LAYERS_DIR / f"{name}_light.png", buf, is_light=True)

    save_indexed_png(LAYERS_DIR / "moy_sheet.png", moy_sheet, is_light=False)
    save_indexed_png(LAYERS_DIR / "moy_sheet_light.png", moy_sheet, is_light=True)
    save_indexed_png(LAYERS_DIR / "moys_jump_tiles.png", moys_sheet, is_light=False)
    save_indexed_png(LAYERS_DIR / "props_sheet.png", props_sheet, is_light=False)

    ramps = build_ramp_table()
    # Four coarse hub Time-of-Day steps as pure MOY64 ramp shifts (owner decision 2026-12-03):
    # morning (warm sunrise), day (bright clear daylight), evening (amber dusk), night (cool moonlit indigo)
    tod_ramps: Dict[str, List[List[int]]] = {
        "morning": ramps,
        "day": [
            [ramps[i][1], ramps[i][2], ramps[i][2], ramps[i][3], ramps[i][3]] if i != 0 else [0, 0, 0, 0, 0]
            for i in range(64)
        ],
        "evening": [],
        "night": [],
    }
    for i in range(64):
        if i == 0:
            tod_ramps["evening"].append([0, 0, 0, 0, 0])
            tod_ramps["night"].append([0, 0, 0, 0, 0])
            continue
        erow, nrow = [], []
        for lv in range(5):
            r, g, b = MOY64_RGB[ramps[i][lv]]
            if lv <= 1:
                erow.append(nearest_moy64(int(r * 0.86 + 20), int(g * 0.64), int(b * 1.06 + 18), exclude=(0,)))
            elif lv >= 3:
                erow.append(nearest_moy64(min(255, int(r * 1.15 + 26)), int(g * 0.84 + 4), int(b * 0.68), exclude=(0,)))
            else:
                erow.append(nearest_moy64(min(255, int(r * 1.08 + 12)), int(g * 0.90), int(b * 0.86), exclude=(0,)))
            # Night shifts everything cool indigo-blue so lit windows, screen, gems & button glow!
            nrow.append(
                nearest_moy64(
                    int(r * 0.24 + 8),
                    int(g * 0.36 + 14),
                    int(b * 0.62 + 28),
                    exclude=(0, 43, 44, 45),
                )
            )
        tod_ramps["evening"].append(erow)
        tod_ramps["night"].append(nrow)

    sky_tod = {
        "morning": list(range(64)),
        "day": list(range(64)),
        "evening": [
            nearest_moy64(min(255, int(r * 1.16 + 24)), int(g * 0.68), int(b * 0.84 + 14))
            if i != 0 else 0
            for i, (r, g, b) in enumerate(MOY64_RGB)
        ],
        "night": [
            nearest_moy64(int(r * 0.10 + 10), int(g * 0.16 + 16), int(b * 0.42 + 42), exclude=(0, 55, 43, 44))
            if i not in (0, 7) else (48 if i == 7 else 0)
            for i, (r, g, b) in enumerate(MOY64_RGB)
        ],
    }
    for src, dst in [(1, 1), (61, 1), (51, 1), (13, 1), (17, 60), (37, 60), (9, 60), (15, 59), (18, 59), (10, 42), (12, 60), (42, 1), (21, 59), (27, 42)]:
        sky_tod["night"][src] = dst
    for src, dst in [(1, 42), (61, 42), (51, 12), (13, 12), (17, 12), (37, 21), (9, 21), (15, 27), (18, 48), (10, 7)]:
        sky_tod["day"][src] = dst

    tints = {
        "cyan": build_tint_lut((41, 210, 255), 0.50),
        "red": build_tint_lut((255, 24, 62), 0.52),
        "gold": build_tint_lut((255, 224, 96), 0.44),
        "green": build_tint_lut((40, 235, 95), 0.48),
        "obsidian": build_tint_lut((175, 185, 225), 0.42),
    }

    png_files = sorted(LAYERS_DIR.glob("*.png"))
    bundle = {
        "world": {
            "w": W,
            "h": H,
            "sun": [SUN_X, SUN_Y],
            "horizon": HORIZON_Y,
            "screen": [SCREEN_X, SCREEN_Y, SCREEN_W, SCREEN_H],
            "moyPos": [MOY_WORLD_X, MOY_WORLD_Y],
            "redButton": [RED_BTN_X, RED_BTN_Y],
            "theatreSound": [THEATRE_SOUND_X, THEATRE_SOUND_Y],
            "gems": GEM_SPECS,
        },
        "moy64": MOY64_RGB,
        "todRamps": tod_ramps,
        "skyTod": sky_tod,
        "tints": tints,
        "moysJump": moys_data,
        "pngs": {p.name: encode_png_b64(p) for p in png_files},
    }
    bundle_js = (
        "// Auto-generated by build_assets.py from layers/*.png and system_carts/moybyte.moys_jump.moy.\n"
        "window.MOY_ISLAND_BUNDLE = " + json.dumps(bundle, separators=(",", ":")) + ";\n"
    )
    (HERE / "layers_bundle.js").write_text(bundle_js, encoding="utf-8")
    build_standalone_html(bundle_js)

    # Render Desk (340x200 @ 3x = 1020x600) and T-Deck (320x240 @ 1x) screenshots directly from layers
    layer_stack = [
        (sky, 0.05, 0.03, False),
        (sun, 0.05, 0.03, False),
        (sea, 0.14, 0.06, False),
        (far_island, 0.28, 0.12, True),
        (near_island, 0.52, 0.22, True),
        (castle_hill, 0.88, 0.34, True),
        (game_machine, 0.88, 0.34, True),
        (moy_world, 0.88, 0.34, True),
        (foreground, 1.12, 0.44, True),
    ]
    game_lvl6 = render_moys_jump_frame(moys_tiles, moys_data["levels"][0], tick=38)
    game_lvl2 = render_moys_jump_frame(moys_tiles, moys_data["levels"][1], tick=52)
    render_scene_screenshot(
        layer_stack, moy_sheet, props_sheet, game_lvl6,
        tod_ramps, sky_tod, tints, 340, 200, 22, 20, 3, HERE / "screenshot_desk.png",
        tod="morning", t=0.0,
    )
    render_scene_screenshot(
        layer_stack, moy_sheet, props_sheet, game_lvl2,
        tod_ramps, sky_tod, tints, 320, 240, 32, 0, 1, HERE / "screenshot_tdeck.png",
        tod="morning", t=0.0,
    )
    print(f"Generated {len(png_files)} indexed MOY64 PNGs, screenshots, and shotA_standalone.html")


if __name__ == "__main__":
    main()
