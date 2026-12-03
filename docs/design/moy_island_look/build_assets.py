#!/usr/bin/env python3
"""Generate indexed MOY64 pixel-art layers, baked sun light maps, sprite sheets,
real Moy's Jump assets, and the offline fallback bundle for Moy Island Shot A.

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

# Sun position in master 384x240 world space
SUN_X, SUN_Y = 192, 85
HORIZON_Y = 87


def build_ramp_table() -> List[List[int]]:
    """Return 64 x 5 sunrise material colour ramps:
    [0: deep indigo shadow, 1: cool shadow, 2: base midtone, 3: warm sunlit, 4: hot sunrise rim].
    Designed so level 2 stays true to base art, levels 0-1 deepen richly into cool shadow,
    and level 3-4 add warm golden sunrise illumination WITHOUT bleaching saturated colours.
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
        8: [2, 56, 8, 8, 14],      # red button & bricks stay rich crimson!
        9: [28, 37, 9, 9, 10],     # bright orange/brass stays saturated!
        10: [37, 9, 10, 10, 18],   # gold stays gold, only hottest rim warms to cream-gold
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
        50: [1, 51, 50, 29, 18],   # cool castle stone warms to golden sandstone on sun rim!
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
                # Probe toward sun for exposed silhouette rim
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
    """Save a PixelBuf as a genuine 8-bit indexed PNG with MOY64 palette (or light-level ramp)."""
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
# ---------------------------------------------------------------------------
def make_sky() -> PixelBuf:
    b = PixelBuf(W, H, fill=1, with_light=False)
    # Warm golden-cream sunrise sky matching style2_pixel_diorama.jpg, transitioning to twilight slate-violet at upper-right
    bands = [7, 18, 15, 10, 9, 37, 17, 13, 51, 61, 1]
    for y in range(HORIZON_Y + 6):
        for x in range(W):
            dx = (x - SUN_X) * 0.66
            dy = (y - SUN_Y) * 1.45
            cool_bias = max(0.0, (x - 255) / 115.0) ** 1.35 * 2.6
            dist = math.hypot(dx, dy) / 28.0 + cool_bias
            hor_warm = max(0.0, 1.0 - (HORIZON_Y - y) / 42.0) * 1.85
            val = max(0.0, min(len(bands) - 1.001, dist - hor_warm + 0.65))
            idx = int(val)
            frac = val - idx
            c0 = bands[idx]
            c1 = bands[min(len(bands) - 1, idx + 1)]
            thresh = BAYER4[y & 3][x & 3] / 16.0
            b.set(x, y, c1 if frac > thresh else c0)

    # Layered dusk clouds behind Paint Peak on the upper right (catching golden undersides!)
    cloud_specs = [
        (344, 24, 42, 7, 51, 61, 18),
        (360, 40, 34, 6, 1, 51, 15),
        (316, 36, 22, 4, 61, 13, 18),
        (368, 56, 22, 5, 1, 61, 9),
        (28, 16, 30, 5, 17, 15, 7),
        (72, 10, 26, 4, 15, 18, 7),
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
# LAYER 2: RISING SUN (Luminous disc + colour-cycling corona rings)
# ---------------------------------------------------------------------------
def make_sun() -> PixelBuf:
    b = PixelBuf(W, H, fill=TRANSP, with_light=False)
    for y in range(max(0, SUN_Y - 46), HORIZON_Y + 1):
        for x in range(max(0, SUN_X - 46), min(W, SUN_X + 47)):
            d = math.hypot(x - SUN_X, y - SUN_Y)
            by = BAYER4[y & 3][x & 3] / 16.0
            if d <= 19.0:
                b.set(x, y, 7)
            elif d <= 22.5:
                b.set(x, y, 7 if (d - 19.0) / 3.5 < by else 10)
            elif d <= 29.0:
                if (d - 22.5) / 6.5 < by:
                    b.set(x, y, 10)
                elif (d - 22.5) / 9.5 < by:
                    b.set(x, y, 18)
            elif d <= 40.0:
                if (d - 29.0) / 14.0 < (1.0 - by) * 0.50:
                    b.set(x, y, 15)
    return b


# ---------------------------------------------------------------------------
# LAYER 3: DISTANT SEA (Azure horizon + delicate colour-cycling sunrise glitter)
# ---------------------------------------------------------------------------
def make_sea() -> PixelBuf:
    b = PixelBuf(W, H, fill=TRANSP, with_light=False)
    rng = random.Random(42)
    for y in range(HORIZON_Y, H):
        t = (y - HORIZON_Y) / float(H - HORIZON_Y)
        for x in range(W):
            by = BAYER4[y & 3][x & 3] / 16.0
            if t < 0.12:
                f = t / 0.12
                c = 12 if f > by else 21
            elif t < 0.42:
                f = (t - 0.12) / 0.30
                c = 42 if f > by else 12
            elif t < 0.78:
                f = (t - 0.42) / 0.36
                c = 59 if f > by else 42
            else:
                f = (t - 0.78) / 0.22
                c = 60 if f > by else 59
            b.set(x, y, c)

    # Subtle horizontal ocean wave glints
    for y in range(HORIZON_Y + 3, H, 2):
        t = (y - HORIZON_Y) / float(H - HORIZON_Y)
        for _ in range(int(10 + t * 14)):
            wx = rng.randint(0, W - 12)
            wlen = rng.randint(3, int(7 + t * 10))
            rc = 21 if rng.random() < 0.42 else 60
            for dx in range(wlen):
                b.set(wx + dx, y, rc)

    # Delicate sunrise glitter track tapering gracefully from (SUN_X, HORIZON_Y)
    # Uses indices 7, 10, 18, 27 which colour-cycle smoothly in the shader!
    for y in range(HORIZON_Y, H - 16):
        dy = y - HORIZON_Y
        spread = 24.0 * math.exp(-dy / 16.0) + 7.5 + dy * 0.03
        # Skip every 3rd scanline farther down for airy pixel-art sparkle lines
        row_phase = math.sin(y * 1.15)
        for x in range(int(SUN_X - spread - 6), int(SUN_X + spread + 6)):
            if not (0 <= x < W):
                continue
            dx = abs(x - SUN_X)
            norm = dx / max(1.0, spread)
            shimmer = math.sin(y * 0.85 + math.sin(x * 0.18) * 1.6) * 0.65 + row_phase * 0.35
            if dy < 3 and norm < 0.80:
                b.set(x, y, 7 if norm < 0.52 else 18)
            elif norm < 0.90 and shimmer > (norm * 1.10 - 0.18):
                if norm < 0.25 and shimmer > 0.42:
                    b.set(x, y, 7)
                elif norm < 0.48 and shimmer > 0.20:
                    b.set(x, y, 10)
                elif norm < 0.72:
                    b.set(x, y, 18)
                else:
                    b.set(x, y, 27)
    return b


# ---------------------------------------------------------------------------
# LAYER 4: FAR ISLAND & PAINT PEAK (Sculpted tiered peak in chunky pixel brushstrokes!)
# ---------------------------------------------------------------------------
def make_far_island() -> PixelBuf:
    b = PixelBuf(W, H, fill=TRANSP, with_light=True)

    # 1. Atmospheric misty ridge across the sunrise bay (x=206..296)
    ridge = [
        (206, 88), (218, 84), (232, 79), (246, 73), (259, 65),
        (267, 62), (276, 68), (290, 74), (304, 88), (206, 88),
    ]
    b.poly(ridge, 50, 2)
    # Soft atmospheric shading on ridge: sunlit left shoulder, cool slate right slope
    for y in range(62, 89):
        for x in range(206, 304):
            if b.get(x, y) == TRANSP:
                continue
            by = BAYER4[y & 3][x & 3] / 16.0
            if x < 266:
                b.set(x, y, 29 if (y < 76 or by > 0.45) else 50, 3 if x < 252 else 2)
            else:
                b.set(x, y, 51 if by > 0.35 else 50, 1)
            # Mist softening near water
            if y > 79 and (y - 79) / 10.0 > by * 1.2:
                b.set(x, y, 13, 2)
    # Golden sunrise rim on ridge left silhouette
    for i in range(5):
        b.line(ridge[i][0], ridge[i][1], ridge[i + 1][0], ridge[i + 1][1], 18, 4)

    # 2. PAINT PEAK — sculpted storybook mountain (stepped terraces like style2 + swirling pixel brushstrokes like style6!)
    # Sculpted curved silhouette with tiered shoulders (NOT a rigid straight triangle!)
    peak_poly = [
        (244, 118), (252, 108), (264, 102), (272, 92), (284, 84),
        (289, 73), (298, 63), (305, 49), (313, 35), (319, 25),
        (326, 28), (333, 39), (340, 54), (350, 62), (359, 75),
        (372, 86), (383, 102), (383, 128), (244, 128),
    ]
    b.poly(peak_poly, 4, 2)

    # Curved mountain ridge spine separating sunlit left slope from shadowed right slope!
    def ridge_x(y: int) -> float:
        return 320.0 + math.sin((y - 25) * 0.065) * 7.0 + (y - 25) * 0.16

    def slope_light(x: int, y: int) -> int:
        # Smoothly dithered transition across the sculpted mountain ridge
        rx = ridge_x(y)
        d = (rx - x) / 18.0  # positive on sunlit left side, negative on shadowed right
        by = BAYER4[y & 3][x & 3] / 16.0 - 0.5
        v = d + by * 0.45
        if v > 1.35:
            return 3
        if v > 0.15:
            return 2
        if v > -0.75:
            return 1
        return 0

    def paint_brush_ribbon(pts: Sequence[Tuple[float, float]], rad_start: float, rad_end: float, c_base: int, c_hi: int, c_sh: int):
        """Draw a curved impasto pixel brushstroke with bristle ridges and directional light."""
        segs = len(pts) - 1
        for s in range(segs):
            x0, y0 = pts[s]
            x1, y1 = pts[s + 1]
            steps = max(8, int(math.hypot(x1 - x0, y1 - y0) * 1.5))
            for k in range(steps + 1):
                t = (s + k / steps) / segs
                u = k / steps
                mx = x0 + (x1 - x0) * u
                my = y0 + (y1 - y0) * u
                rad = rad_start + (rad_end - rad_start) * t
                ir = int(math.ceil(rad))
                for dy in range(-ir, ir + 1):
                    for dx in range(-ir, ir + 1):
                        px, py = int(mx + dx), int(my + dy)
                        if b.get(px, py) == TRANSP:
                            continue
                        if dx * dx + dy * dy <= rad * rad:
                            bristle = math.sin((dy * 1.55 - dx * 0.5) + t * 7.0)
                            if dy < -rad * 0.38 or bristle > 0.58:
                                c = c_hi
                            elif dy > rad * 0.42 or bristle < -0.58:
                                c = c_sh
                            else:
                                c = c_base
                            b.set(px, py, c, slope_light(px, py))

    # Stepped painted foothills (terracotta -> warm ochre -> vivid emerald -> magenta -> golden swirl -> cyan -> snow!)
    paint_brush_ribbon([(246, 115), (305, 112), (378, 108)], 11, 10, 4, 36, 56)
    paint_brush_ribbon([(262, 101), (318, 97), (370, 92)], 9, 9, 37, 9, 28)
    paint_brush_ribbon([(274, 89), (320, 84), (362, 80)], 8, 8, 11, 47, 3)
    # Chunky swirling pink-magenta impasto ribbon arcing across the left-mid terrace!
    paint_brush_ribbon([(274, 86), (302, 74), (334, 65), (356, 70)], 6.5, 6.5, 14, 25, 45)
    # Bold golden-yellow dripping brushstroke pouring down the sunny left shoulder!
    paint_brush_ribbon([(316, 46), (298, 64), (282, 82), (264, 96)], 5.5, 7.5, 10, 18, 9)
    # Sweeping cyan-blue brushstroke curving down the right summit flank!
    paint_brush_ribbon([(320, 34), (332, 52), (346, 68), (358, 76)], 6.5, 7.5, 12, 27, 42)
    paint_brush_ribbon([(308, 48), (324, 58), (342, 64)], 5.0, 5.5, 41, 27, 12)

    # Snow-white painted summit crest with jagged impasto ridges
    for y in range(24, 54):
        for x in range(300, 342):
            if b.get(x, y) == TRANSP:
                continue
            drip = 5.0 * math.sin((x - 320) * 0.42) + 2.5 * math.cos((x - 320) * 0.85)
            if y < 39 + drip:
                sl = slope_light(x, y)
                if sl >= 2:
                    b.set(x, y, 7, 3 if x < 318 else 2)
                else:
                    b.set(x, y, 48 if sl == 1 else 22, 1)

    # Crisp hanging pixel paint drips along the Paint Peak terraces
    for dx, dy, dlen, dc in [
        (268, 98, 6, 10), (277, 94, 5, 14), (288, 90, 6, 14),
        (301, 86, 5, 11), (316, 85, 6, 12), (332, 84, 5, 41),
        (345, 86, 5, 45), (357, 90, 5, 9),
    ]:
        sl = slope_light(dx, dy)
        for k in range(dlen):
            b.set(dx, dy + k, dc, max(1, sl))
            if k == dlen - 1:
                b.set(dx - 1, dy + k - 1, dc, max(1, sl))
                b.set(dx + 1, dy + k - 1, dc, max(1, sl))

    # Crisp dark indigo silhouette outline around upper Paint Peak
    snap = bytes(b.px)
    for y in range(22, 114):
        for x in range(244, W):
            if snap[y * W + x] == TRANSP:
                continue
            for ox, oy in ((0, -1), (-1, 0), (1, 0)):
                nx, ny = x + ox, y + oy
                if 0 <= nx < W and 0 <= ny < H and snap[ny * W + nx] == TRANSP:
                    b.set(x, y, 1, 1)
                    break

    b.bake_sun_rim(SUN_X, SUN_Y, rim_depth=2, shadow_depth=2, preserve_cols=(0, 1))
    return b


# ---------------------------------------------------------------------------
# LAYER 5: NEAR ISLAND ZONES (Maze Meadow, Chord Cove, Brick Valley, Foley Theatre)
# ---------------------------------------------------------------------------
def make_near_island(moys_jump_tiles: Dict[int, List[List[int]]]) -> PixelBuf:
    b = PixelBuf(W, H, fill=TRANSP, with_light=True)

    # 1. Base island landmass peninsulas
    meadow_land = [
        (214, 106), (232, 98), (258, 94), (308, 96), (360, 104), (383, 114),
        (383, 174), (342, 166), (308, 154), (274, 146), (242, 142),
        (220, 134), (206, 122), (206, 114),
    ]
    shore_poly = [(x - 3, y + 3) for (x, y) in meadow_land]
    b.poly(shore_poly, 18, 2)
    b.poly(meadow_land, 39, 2)

    cape = [
        (308, 152), (383, 158), (383, 239), (326, 239),
        (294, 222), (276, 206), (284, 188), (298, 170),
    ]
    cape_shore = [(x - 3, y + 3) for (x, y) in cape]
    b.poly(cape_shore, 18, 2)
    b.poly(cape, 3, 2)

    # Organic dappled meadow grass texture (smooth value noise — no stripes!)
    for y in range(94, H):
        for x in range(204, W):
            c = b.get(x, y)
            if c in (39, 3):
                n = vnoise(x * 0.14, y * 0.18, seed=11)
                if y < 146:
                    if n > 0.35:
                        b.set(x, y, 47, 2 if x > 290 else 3)
                    elif n < -0.35:
                        b.set(x, y, 3, 2 if x < 310 else 1)
                    else:
                        b.set(x, y, 39, 2)
                else:
                    if n > 0.25:
                        b.set(x, y, 32, 2)
                    elif n < -0.35:
                        b.set(x, y, 58, 1)
                    else:
                        b.set(x, y, 3, 1 if x > 340 else 2)

    # Coastal cliff undercut + golden beach sand + frothy white pixel surf
    for x in range(208, 306):
        for y in range(148, 108, -1):
            if b.get(x, y) in (39, 47, 3):
                b.set(x, y + 1, 4, 2)
                b.set(x, y + 2, 33, 1)
                b.set(x, y + 3, 18, 2)
                b.set(x, y + 4, 31, 2)
                b.set(x, y + 5, 7, 3)
                break

    # ------------------------------------------------------------------
    # ZONE A: MAZE MEADOW (Interlocking Junior code-block hedges + loop arch!)
    # ------------------------------------------------------------------
    b.rect(236, 114, 78, 26, 18, 2)
    b.rect(240, 118, 70, 18, 31, 2)

    def draw_code_hedge(x: int, y: int, w: int, h: int, notch_top: bool = True, notch_right: bool = False):
        # Soft dark cast shadow on meadow path
        for sy in range(y + 2, y + h + 3):
            for sx in range(x + 2, x + w + 2):
                if b.get(sx, sy) != TRANSP:
                    b.set(sx, sy, 58, 1)
        # Side dark foliage wall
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
        if notch_top and w >= 12:
            tx = x + 4
            b.rect(tx, y, 5, 2, 18, 2)
            b.rect(tx + 1, y + 2, 3, 1, 58, 1)
        if notch_right and h >= 6:
            b.rect(x + w, y + 1, 3, 4, 47, 2)
            b.set(x + w + 2, y + 4, 58, 1)
        for xx in range(x, x + w):
            b.set(xx, y + h, 1, 1)

    # Interlocking C-block ("REPEAT") hedge formation!
    draw_code_hedge(232, 108, 30, 7, notch_top=True, notch_right=True)
    draw_code_hedge(232, 115, 8, 22, notch_top=False, notch_right=False)
    draw_code_hedge(232, 134, 34, 7, notch_top=True, notch_right=True)
    draw_code_hedge(244, 119, 16, 6, notch_top=True, notch_right=True)
    draw_code_hedge(265, 119, 18, 6, notch_top=True, notch_right=False)
    draw_code_hedge(248, 127, 22, 5, notch_top=True, notch_right=True)
    draw_code_hedge(286, 112, 26, 7, notch_top=True, notch_right=False)
    draw_code_hedge(296, 126, 24, 7, notch_top=True, notch_right=False)

    # Iconic pixel hedge loop archway
    for a in range(0, 181, 3):
        rad = math.radians(a)
        ax = int(286 + math.cos(rad) * 8)
        ay = int(131 - math.sin(rad) * 9)
        b.circle(ax, ay, 2, 39, 2 if ay < 126 else 1)
    b.rect(281, 125, 10, 8, 18, 2)
    for a in range(0, 181, 6):
        rad = math.radians(a)
        ax = int(286 + math.cos(rad) * 7)
        ay = int(129 - math.sin(rad) * 7)
        b.set(ax, ay, 38, 3)

    # Organic clustered pixel forest canopies (overlapping multi-puff foliage, NOT uniform balls!)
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
        (218, 105, 5), (228, 100, 6), (241, 98, 6), (255, 97, 5),
        (271, 99, 6), (288, 102, 6), (306, 105, 7), (323, 111, 7),
        (338, 117, 7), (354, 122, 8), (368, 130, 7), (325, 137, 6),
        (343, 142, 7), (359, 145, 6), (374, 151, 7), (314, 150, 5),
    ]:
        draw_tree_cluster(tx, ty, tr)

    # ------------------------------------------------------------------
    # ZONE B: CHORD COVE (Curving 5-line musical-staff waves + crisp notes + foam curls!)
    # ------------------------------------------------------------------
    for y in range(144, H):
        x_left = int(196 + (y - 144) * 0.34 + math.sin(y * 0.08) * 8)
        x_right = int(284 + math.sin((y - 144) * 0.055) * 24 + (y - 144) * 0.12)
        for x in range(max(185, x_left), min(326, x_right)):
            if b.get(x, y) == TRANSP:
                d_edge = min(x - x_left, x_right - x)
                if d_edge < 2:
                    b.set(x, y, 7, 3)
                elif d_edge < 5:
                    b.set(x, y, 27, 2)
                else:
                    n = vnoise(x * 0.18, y * 0.25, seed=31)
                    b.set(x, y, 12 if n > -0.1 else 42, 2)

    def draw_staff_wave(y_base: float, amp: float, freq: float, phase: float, x0: int, x1: int):
        for x in range(x0, x1):
            cy = y_base + math.sin(x * freq + phase) * amp
            for dy in range(-7, 8):
                yy = int(round(cy + dy))
                if b.get(x, yy) in (12, 42, 27, 21, 7, TRANSP):
                    if abs(dy) <= 5:
                        b.set(x, yy, 21 if abs(dy) <= 3 else 12, 2)
                    elif dy == -6:
                        b.set(x, yy, 7, 3)  # white wave crest
        for line_off in (-4, -2, 0, 2, 4):
            for x in range(x0 + 2, x1 - 2):
                yy = int(round(y_base + math.sin(x * freq + phase) * amp + line_off))
                b.set(x, yy, 1, 2)
        # Curled pixel foam crest at the right end of the wave (echoing style6!)
        ex = x1 - 2
        ey = int(round(y_base + math.sin(ex * freq + phase) * amp - 5))
        for dx, dy in [(0, 0), (1, -1), (2, -2), (3, -2), (4, -1), (4, 0), (3, 1), (1, 0)]:
            b.set(ex + dx, ey + dy, 7, 3)

    draw_staff_wave(156.0, 5.5, 0.065, 0.2, 206, 284)
    draw_staff_wave(204.0, 7.0, 0.055, 1.4, 224, 310)

    def draw_note(nx: int, ny: int, stem_up: bool = True, flag: bool = True):
        for dx in (0, 1, 2):
            b.set(nx + dx, ny, 0, 1)
            b.set(nx + dx, ny + 1, 0, 1)
        if stem_up:
            for k in range(1, 8):
                b.set(nx + 2, ny - k, 0, 1)
            if flag:
                b.set(nx + 3, ny - 7, 0, 1)
                b.set(nx + 4, ny - 6, 0, 1)
                b.set(nx + 4, ny - 5, 0, 1)

    def draw_beamed_pair(nx: int, ny: int, dx: int = 8, dy: int = -2):
        draw_note(nx, ny, stem_up=True, flag=False)
        draw_note(nx + dx, ny + dy, stem_up=True, flag=False)
        b.line(nx + 2, ny - 7, nx + dx + 2, ny + dy - 7, 0, 1)
        b.line(nx + 2, ny - 6, nx + dx + 2, ny + dy - 6, 0, 1)

    draw_beamed_pair(220, 155, 8, -2)
    draw_note(248, 157, stem_up=True, flag=True)
    draw_beamed_pair(262, 154, 7, 2)

    # Pixel treble clef on the lower staff
    clef_pts = [
        (235, 211), (234, 210), (235, 209), (236, 208), (236, 206),
        (236, 204), (236, 202), (236, 200), (236, 198), (237, 197),
        (238, 198), (238, 200), (237, 201), (235, 203), (234, 205),
        (234, 207), (235, 208), (237, 208), (238, 207), (238, 205), (237, 204),
    ]
    for cx, cy in clef_pts:
        b.set(cx, cy, 0, 1)
    draw_beamed_pair(249, 204, 9, -3)
    draw_note(273, 199, stem_up=True, flag=True)
    draw_beamed_pair(286, 203, 8, 2)

    # ------------------------------------------------------------------
    # ZONE C: BRICK VALLEY (Literal Moy's Jump red-brick bridge, tower & floating bricks/coins!)
    # ------------------------------------------------------------------
    brick_tile = moys_jump_tiles[18]
    coin_tile = moys_jump_tiles[5]

    def stamp_tile(tile: List[List[int]], dx: int, dy: int, light: int = 2, skip0: bool = True):
        for ty in range(8):
            for tx in range(8):
                c = tile[ty][tx]
                if skip0 and c == 0:
                    continue
                b.set(dx + tx, dy + ty, c, light)

    for bx in range(226, 298):
        top_y = 171 - int(max(0, (bx - 270) * 0.14))
        arch_dx = (bx - 256) / 11.0
        if abs(arch_dx) < 1.0:
            bot_y = int(186 - math.sqrt(1.0 - arch_dx * arch_dx) * 9.0)
        else:
            bot_y = 190
        for by in range(top_y, bot_y):
            tc = brick_tile[(by - 170) & 7][(bx - 226) & 7]
            l = 2 if bx < 276 else 1
            b.set(bx, by, tc, l)
        b.set(bx, top_y - 1, 14, 3)
        b.set(bx, top_y - 2, 0, 1)
        if abs(arch_dx) < 1.0:
            b.set(bx, bot_y, 1, 0)
            b.set(bx, bot_y + 1, 1, 0)

    # Brick Valley watchtower
    for ty in range(152, 188):
        for tx in range(295, 313):
            tc = brick_tile[(ty - 152) & 7][(tx - 295) & 7]
            l = 2 if tx < 306 else 1
            b.set(tx, ty, tc, l)
    b.poly([(292, 153), (304, 145), (316, 153)], 51, 2)
    b.line(292, 153, 304, 145, 49, 3)
    b.line(304, 145, 316, 153, 1, 1)
    b.rect(301, 160, 5, 7, 1, 0)
    b.rect(302, 161, 3, 5, 10, 3)
    for ty in range(152, 188):
        b.set(294, ty, 0, 1)
        b.set(313, ty, 0, 1)

    # Floating Moy's Jump brick platform + spinning coins (level 2 so gold stays vibrant!)
    stamp_tile(brick_tile, 260, 154, light=2, skip0=False)
    stamp_tile(brick_tile, 268, 154, light=2, skip0=False)
    b.rect(260, 153, 16, 1, 0, 1)
    b.rect(260, 162, 16, 1, 0, 1)
    stamp_tile(coin_tile, 264, 144, light=2, skip0=True)
    stamp_tile(coin_tile, 276, 148, light=2, skip0=True)

    # ------------------------------------------------------------------
    # ZONE D: FOLEY THEATRE (Warm handcrafted brick & timber stagehouse + glowing marquee!)
    # ------------------------------------------------------------------
    # Side wall in rich terracotta shadow
    b.poly([(346, 168), (370, 158), (370, 198), (346, 208)], 4, 1)
    for ty in range(166, 204, 5):
        b.line(347, ty, 369, ty - 8, 56, 1)
    # Pitched roof (warm terracotta tiles with dark ridge)
    b.poly([(315, 171), (346, 166), (372, 157), (350, 151), (324, 158)], 36, 2)
    for rx in range(324, 368, 4):
        b.line(rx, 156, rx - 6, 168, 4, 1)
    b.line(324, 158, 350, 151, 9, 3)  # sunlit roof crest
    # Front timber/sandstone facade (warm midtone 28/29 — NOT bleached!)
    b.rect(318, 170, 29, 36, 28, 2)
    b.ellipse(332, 170, 14, 9, 28, 2)
    b.ellipse(332, 170, 11, 6, 29, 2)
    # Corner timber pilasters
    b.rect(318, 172, 3, 34, 4, 2)
    b.rect(344, 172, 3, 34, 56, 1)
    # Striped red-and-cream awning above marquee
    for ax in range(316, 348):
        b.set(ax, 180, 8 if ((ax // 3) & 1) else 18, 2)
        b.set(ax, 181, 4 if ((ax // 3) & 1) else 31, 2)
    # Illuminated golden marquee sign with tiny bulb dots!
    b.rect(316, 182, 32, 9, 33, 1)
    b.rect(318, 183, 28, 7, 9, 2)
    b.rect(319, 184, 26, 5, 10, 2)
    for mx in range(320, 344, 3):
        b.set(mx, 186, 4, 2)
        b.set(mx + 1, 184, 7, 3)
    # Upper arched theatre window with warm lamp glow
    b.rect(329, 166, 7, 8, 1, 0)
    b.rect(330, 167, 5, 6, 9, 2)
    b.rect(331, 168, 3, 4, 10, 3)
    # Dark stage entrance doors + warm threshold
    b.rect(325, 193, 14, 13, 1, 0)
    b.rect(327, 195, 4, 10, 33, 1)
    b.rect(333, 195, 4, 10, 33, 1)
    b.set(330, 199, 10, 3)
    b.set(334, 199, 10, 3)
    # Warm courtyard path & picket fence
    b.poly([(308, 206), (342, 206), (332, 218), (302, 212)], 31, 2)
    for fx in range(304, 320, 3):
        b.line(fx, 203, fx, 208, 28, 2)
    b.line(304, 205, 319, 205, 31, 2)

    # Crisp dark outlines on Foley Theatre
    b.line(317, 170, 317, 206, 0, 1)
    b.line(347, 168, 347, 206, 0, 1)
    b.line(370, 158, 370, 198, 0, 1)
    b.line(317, 206, 347, 206, 0, 1)
    b.line(347, 206, 370, 198, 0, 1)

    b.bake_sun_rim(SUN_X, SUN_Y, rim_depth=1, shadow_depth=2, preserve_cols=(0, 1, 10))
    return b


# ---------------------------------------------------------------------------
# LAYER 6: CASTLE HILL (Stone turret, battlements, velvety grassy terrace, cliff)
# ---------------------------------------------------------------------------
def make_castle_hill() -> PixelBuf:
    b = PixelBuf(W, H, fill=TRANSP, with_light=True)
    rng = random.Random(77)

    # 1. Left Castle Watchtower Turret (x=14..58, y=26..170)
    for y in range(44, 168):
        for x in range(18, 56):
            t = (x - 18) / 38.0
            course = y // 7
            mortar_y = (y % 7 == 0)
            mortar_x = ((x + (course & 1) * 5) % 10 == 0)
            if mortar_y or mortar_x:
                c, l = (54 if t < 0.78 else 51), 1
            else:
                v = ((x // 10) * 17 + course * 31) & 3
                if t < 0.35:
                    c, l = (51 if v else 54), 1
                elif t < 0.78:
                    c, l = (50 if v < 2 else 34), 2
                elif t < 0.92:
                    c, l = 29, 3
                else:
                    c, l = 31, 4  # crisp 3px sunrise rim on right side!
            b.set(x, y, c, l)

    b.rect(14, 34, 46, 10, 50, 2)
    b.rect(14, 34, 18, 10, 51, 1)
    b.rect(56, 34, 4, 10, 31, 4)
    for cx in (14, 26, 38, 50):
        b.rect(cx, 25, 9, 10, 50, 2 if cx > 20 else 1)
        b.rect(cx + 7, 25, 2, 10, 31, 4)
        b.rect(cx, 25, 9, 1, 0, 1)
    b.rect(16, 44, 42, 3, 54, 0)
    b.rect(35, 62, 4, 14, 1, 0)
    b.rect(34, 67, 6, 3, 1, 0)
    b.line(17, 44, 17, 168, 0, 1)
    b.line(56, 44, 56, 168, 0, 1)

    # 2. Stepped Castle Battlement Wall (x=0..88, y=115..178)
    b.poly([(0, 124), (88, 124), (88, 178), (0, 178)], 51, 1)
    for cx in range(4, 86, 16):
        b.rect(cx, 115, 10, 10, 50, 2)
        b.rect(cx + 8, 115, 2, 10, 31, 3)
        b.rect(cx, 115, 10, 1, 0, 1)
        b.line(cx, 115, cx, 124, 0, 1)
        b.line(cx + 10, 115, cx + 10, 124, 0, 1)
    for y in range(124, 176):
        for x in range(0, 88):
            if y % 8 == 0 or ((x + ((y // 8) & 1) * 6) % 12 == 0):
                b.set(x, y, 54, 0)
            elif y > 136 and x > 50:
                b.set(x, y, 54, 0)  # deep cast shadow from Game Machine
    # Organic creeping moss on battlement top (irregular clusters, not circles)
    for mx, my in [(18, 124), (44, 123), (64, 125)]:
        for dy in range(-2, 5):
            for dx in range(-4, 6):
                if vnoise((mx + dx) * 0.5, (my + dy) * 0.5, 5) > -0.15 and dy <= 3 - abs(dx) // 2:
                    b.set(mx + dx, my + dy, 32 if dy > 0 else 47, 2 if dy <= 0 else 1)

    # 3. Grassy Castle Hilltop Terrace & Overhanging Sandstone Cliff
    def hill_top_y(x: int) -> int:
        if x < 90:
            return int(162 - (90 - x) * 0.04)
        if x < 175:
            return int(160 - (x - 90) * 0.05)
        if x < 236:
            return int(156 + ((x - 175) / 61.0) ** 1.65 * 44)
        return 240

    hill_pts: List[Tuple[float, float]] = [(0, 158)]
    for x in range(0, 238, 6):
        hill_pts.append((x, hill_top_y(x)))
    hill_pts.extend([(240, 206), (246, 224), (252, 240), (0, 240)])
    b.poly(hill_pts, 39, 2)

    def overhang_y(x: int) -> int:
        if x < 146:
            return 245
        if x < 238:
            t = (x - 146) / 92.0
            return int(242 - t * 44 + math.sin(x * 0.35) * 3.5)
        return 198

    for y in range(150, H):
        for x in range(0, 254):
            if b.get(x, y) == TRANSP:
                continue
            oy = overhang_y(x)
            if y > oy:
                # Layered terracotta cliff rock face with directional lighting
                ridge = vnoise(x * 0.16, y * 0.09, seed=91)
                strata = math.sin(y * 0.32 + x * 0.06)
                if y <= oy + 5:
                    b.set(x, y, 33, 0)  # deep shadow under grass overhang
                elif x > 228 and ridge > -0.1:
                    b.set(x, y, 37 if ridge > 0.35 else 36, 4 if x > 235 else 3)
                elif ridge > 0.28:
                    b.set(x, y, 4 if strata > 0 else 28, 2)
                elif ridge < -0.28:
                    b.set(x, y, 33 if strata < 0 else 57, 1)
                else:
                    b.set(x, y, 57 if strata < -0.2 else 4, 2)
            else:
                # Velvety pixel-art grass terrace (smooth noise + Bayer dither, ZERO stripe artifacts!)
                in_gm_shadow = (66 < x < 176 and 166 < y < 204)
                in_btn_shadow = (172 < x < 207 and 170 < y < 194)
                in_moy_shadow = ((x - 144) ** 2 / 144.0 + (y - 196) ** 2 / 25.0) < 1.0
                n = vnoise(x * 0.14, y * 0.18, seed=64)
                by = BAYER4[y & 3][x & 3] / 16.0 - 0.5
                rim_dist = oy - y
                if in_moy_shadow:
                    b.set(x, y, 1, 0)
                elif in_gm_shadow or in_btn_shadow:
                    c = 58 if (n + by * 0.4) < 0.15 else 32
                    b.set(x, y, c, 1)
                elif rim_dist < 7:
                    c = 38 if (rim_dist < 3 and n > -0.2) else 47
                    b.set(x, y, c, 4 if rim_dist < 3 else 3)
                elif x > 184:
                    c = 47 if (n + by * 0.35) > 0.0 else 39
                    b.set(x, y, c, 3 if x > 202 else 2)
                elif x > 112:
                    c = 39 if (n + by * 0.35) > -0.1 else 3
                    b.set(x, y, c, 2)
                else:
                    c = 3 if (n + by * 0.35) > 0.0 else 32
                    b.set(x, y, c, 1)

    # Jagged pixel grass blades hanging over the cliff rim
    for x in range(148, 240, 3):
        oy = overhang_y(x)
        blen = 3 + ((x * 7) % 5)
        for k in range(blen):
            b.set(x, oy + k, 47 if k < 2 else 3, 3 if k < 2 else 2)
            b.set(x + 1, oy + k, 38 if k == 0 else 39, 3 if k == 0 else 2)
        b.set(x, oy + blen, 0, 1)
        b.set(x + 1, oy + blen, 0, 1)

    # Delicate hand-placed grass blades & tiny pixel flowers across terrace
    for _ in range(38):
        gx = rng.randint(24, 224)
        gy = rng.randint(172, 228)
        if b.get(gx, gy) in (39, 47, 3, 32):
            b.set(gx, gy - 1, 47 if gx > 150 else 39, 3 if gx > 175 else 2)
            b.set(gx - 1, gy, 3, 2)
            if rng.random() < 0.18:
                b.set(gx, gy - 2, rng.choice((10, 7, 14)), 2)

    snap = bytes(b.px)
    for y in range(150, H):
        for x in range(160, 256):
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
# LAYER 7: GAME MACHINE + BRASS PIPES + 5 GEMS + BIG RED BUTTON ON PEDESTAL
# ---------------------------------------------------------------------------
SCREEN_X, SCREEN_Y, SCREEN_W, SCREEN_H = 82, 78, 80, 60


def make_game_machine() -> PixelBuf:
    b = PixelBuf(W, H, fill=TRANSP, with_light=True)

    def draw_vpipe(x: int, y0: int, y1: int, w: int = 8):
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

    def draw_hpipe(x0: int, x1: int, y: int, h: int = 8):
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

    # 1. Riveted Brass Organ Pipes with curved elbows!
    draw_vpipe(96, 12, 46, 9)
    draw_flange(94, 24, 13, 4)
    draw_flange(94, 12, 13, 4)
    draw_vpipe(78, 22, 52, 8)
    draw_flange(76, 22, 12, 4)
    draw_hpipe(80, 92, 48, 8)
    draw_elbow(81, 51, 4)

    draw_vpipe(62, 58, 92, 8)
    draw_flange(60, 58, 12, 4)
    draw_hpipe(65, 82, 88, 8)
    draw_elbow(65, 91, 4)

    draw_hpipe(65, 82, 108, 8)
    draw_vpipe(62, 111, 174, 8)
    draw_elbow(65, 111, 4)
    draw_flange(60, 134, 12, 4)
    draw_flange(60, 170, 12, 4)

    draw_hpipe(73, 86, 150, 8)
    draw_vpipe(70, 153, 186, 8)
    draw_elbow(73, 153, 4)
    draw_flange(68, 182, 12, 4)

    # Right golden brass pipe curving over to the Red Button pedestal
    draw_hpipe(166, 180, 112, 8)
    draw_vpipe(176, 115, 154, 8)
    draw_elbow(179, 115, 4)
    draw_flange(174, 132, 12, 4)

    # 2. Main Weathered Stone Monument Body (domed arch x=72..172, y=38..196)
    def in_machine_body(x: int, y: int) -> bool:
        if 72 <= x <= 172 and 68 <= y <= 194:
            return True
        if 72 <= x <= 172 and 36 <= y < 70:
            nx = (x - 122.0) / 50.0
            ny = (y - 70.0) / 33.0
            return nx * nx + ny * ny <= 1.0
        return False

    for y in range(36, 196):
        for x in range(72, 173):
            if not in_machine_body(x, y):
                continue
            course = y // 8
            mortar_y = (y % 8 == 0)
            mortar_x = ((x + (course & 1) * 7) % 14 == 0)
            sun_t = (x - 72) / 100.0
            brick_hash = ((x // 14) * 19 + course * 37) & 7
            # Subtle 3/4 dark side shadow on the left 14px, warm stone center, sunlit golden rim on far right!
            if mortar_y or mortar_x:
                c, l = (54 if sun_t < 0.85 else 5), (0 if sun_t < 0.22 else 1)
            else:
                if sun_t < 0.16:
                    c, l = (54 if brick_hash < 3 else 51), 1
                elif sun_t < 0.86:
                    c = 34 if brick_hash < 3 else (50 if brick_hash < 6 else 5)
                    l = 1 if sun_t < 0.30 else 2
                elif sun_t < 0.94:
                    c, l = 29, 3
                else:
                    c, l = 31, 4  # crisp 5px golden sunrise rim facing sun!
            b.set(x, y, c, l)

    # Recessed dark arch panel holding the 5 GLOWING GEMS (y=44..72)
    for y in range(44, 73):
        for x in range(82, 163):
            nx = (x - 122.0) / 40.0
            ny = (y - 71.0) / 26.0
            d = nx * nx + ny * ny
            if d <= 1.0 and y <= 71:
                if d > 0.85 or y >= 70:
                    b.set(x, y, 54, 1)
                else:
                    b.set(x, y, 55, 0)
    b.ellipse(122, 74, 24, 9, 50, 2)
    b.ellipse(122, 75, 22, 7, 34, 2)

    # 3. THE 5 GLOWING FACETED GEMS (Yellow, Pink, Cyan, Green, Orange)
    gems = [
        (94, 62, 10, 9, 37, 7),
        (106, 55, 14, 45, 2, 7),
        (122, 52, 41, 12, 42, 7),
        (138, 55, 11, 39, 3, 7),
        (150, 62, 9, 36, 4, 7),
    ]
    for gx, gy, c_hi, c_mid, c_sh, c_spec in gems:
        for dy in range(-5, 6):
            for dx in range(-5, 6):
                md = abs(dx) + abs(dy)
                if md == 5:
                    b.set(gx + dx, gy + dy, 0, 1)
                elif md == 4:
                    b.set(gx + dx, gy + dy, c_sh if dy > 0 else c_mid, 2)
                elif md <= 3:
                    if dx <= 0 and dy <= 0:
                        b.set(gx + dx, gy + dy, c_spec if md <= 1 else c_hi, 3)
                    elif dy > 1:
                        b.set(gx + dx, gy + dy, c_sh, 2)
                    else:
                        b.set(gx + dx, gy + dy, c_mid, 2)

    # 4. Recessed CRT Screen Frame around the LIVE Moy's Jump opening (82, 78, 80, 60)
    b.rect(SCREEN_X - 4, SCREEN_Y - 4, SCREEN_W + 8, SCREEN_H + 8, 54, 1)
    b.rect(SCREEN_X - 2, SCREEN_Y - 2, SCREEN_W + 4, SCREEN_H + 4, 1, 0)
    b.line(SCREEN_X - 2, SCREEN_Y + SCREEN_H + 2, SCREEN_X + SCREEN_W + 2, SCREEN_Y + SCREEN_H + 2, 50, 2)
    b.line(SCREEN_X + SCREEN_W + 2, SCREEN_Y - 2, SCREEN_X + SCREEN_W + 2, SCREEN_Y + SCREEN_H + 2, 50, 2)

    # 5. Control Console Deck ledge (y=142..166)
    deck_top = [(68, 158), (74, 144), (170, 144), (176, 158)]
    b.poly(deck_top, 29, 2)
    # Sunlit right strip of deck
    b.poly([(158, 144), (170, 144), (176, 158), (164, 158)], 31, 3)
    b.rect(68, 158, 108, 9, 34, 2)
    b.rect(68, 158, 22, 9, 51, 1)
    b.rect(164, 158, 12, 9, 29, 3)
    b.rect(68, 165, 108, 3, 54, 1)
    for sx in range(78, 174, 14):
        b.line(sx, 158, sx, 166, 54, 1)
    b.line(68, 158, 176, 158, 31, 3)
    b.line(68, 167, 176, 167, 0, 1)

    # Dark recessed speaker/cartridge vent grille
    b.rect(82, 147, 28, 8, 54, 1)
    b.rect(84, 148, 24, 6, 1, 0)
    for vy in (149, 151, 153):
        b.line(85, vy, 106, vy, 55, 1)

    # Crisp Arcade Joystick (vibrant crimson ball top — stays red under lighting!)
    b.ellipse(122, 153, 5, 2, 54, 1)
    b.line(122, 146, 122, 152, 6, 2)
    b.circle(122, 144, 3, 8, 2)
    b.set(121, 143, 14, 2)
    b.set(121, 142, 7, 3)

    # Green & Yellow Arcade Action Buttons
    for bx, by, bc, bhi in [(142, 151, 11, 19), (156, 150, 10, 7)]:
        b.ellipse(bx, by + 2, 6, 3, 54, 1)
        b.ellipse(bx, by, 5, 2, bc, 2)
        b.line(bx - 2, by - 1, bx + 1, by - 1, bhi, 2)

    # Lower carved stone base with brass cartridge slot + cute little wooden step-stool for tiny Moy!
    b.rect(104, 176, 36, 11, 28, 2)
    b.rect(106, 178, 32, 7, 1, 0)
    b.line(104, 176, 139, 176, 37, 2)
    b.line(104, 187, 139, 187, 0, 1)

    # Cozy little wooden step-stool right in front of the controls (so smallest Moy reaches!)
    b.rect(126, 182, 34, 4, 28, 2)     # stool top plank
    b.line(126, 182, 159, 182, 37, 3)  # sunlit top bevel
    b.rect(129, 186, 5, 10, 57, 1)     # left wooden leg
    b.rect(152, 186, 5, 10, 57, 2)     # right wooden leg
    b.rect(134, 188, 18, 3, 33, 1)     # cross brace

    # 6. ORGANIC CREEPING PIXEL MOSS & HANGING VINES (no polka dots — jagged organic draping!)
    # Top arch moss blanket draped smoothly along the upper curve
    for x in range(86, 158):
        nx = (x - 122.0) / 50.0
        arch_y = int(round(70.0 - math.sqrt(max(0.0, 1.0 - nx * nx)) * 33.0))
        drape = int(4 + 4.5 * max(0.0, vnoise(x * 0.16, 1.2, seed=88) + 0.35))
        for k in range(drape):
            py = arch_y + k
            if in_machine_body(x, py) and py < 48:
                l = 3 if x > 136 else (2 if x > 98 else 1)
                if k == 0:
                    b.set(x, py, 47 if x > 110 else 32, l)
                elif k < drape - 1:
                    b.set(x, py, 32 if ((x + py) & 1) else 3, l)
                else:
                    b.set(x, py, 58, 1)
    # Organic moss creeping down the left stone shoulder & right deck corner
    moss_zones = [
        (73, 62, 12, 34, 1),   # left upper stone shoulder
        (164, 62, 9, 22, 3),   # right upper edge
        (72, 153, 18, 12, 1),  # deck left corner
        (152, 152, 20, 11, 3), # deck right corner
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
    # Delicate hanging vine tendrils
    for vx, vy, vlen in [(78, 92, 14), (75, 100, 10), (168, 82, 11), (164, 160, 9)]:
        for k in range(vlen):
            ox = int(round(math.sin(k * 0.55)))
            b.set(vx + ox, vy + k, 32 if k & 1 else 3, 2 if vx > 120 else 1)

    # 7. BIG RED BUTTON on its Carved Mossy Stone Pedestal (x=174..206, y=132..188)
    for y in range(152, 186):
        for x in range(174, 206):
            course = y // 7
            if y % 7 == 0 or ((x + (course & 1) * 5) % 10 == 0):
                b.set(x, y, 54, 1)
            else:
                l = 4 if x > 202 else (3 if x > 195 else (1 if x < 180 else 2))
                b.set(x, y, 31 if x > 200 else (29 if x > 188 else 34), l)
    b.rect(172, 149, 36, 5, 29, 2)
    b.rect(198, 149, 10, 5, 31, 3)
    b.line(172, 149, 207, 149, 31, 3)
    b.line(172, 154, 207, 154, 54, 1)
    # Metallic grey collar
    b.ellipse(190, 148, 13, 5, 54, 1)
    b.ellipse(190, 146, 12, 4, 50, 2)
    b.ellipse(190, 145, 11, 3, 6, 2)
    # Gleaming BIG RED BUTTON dome (rich vivid crimson 8 + ruby shadow 2 + pink/white highlight!)
    b.ellipse(190, 144, 10, 4, 2, 1)
    b.rect(180, 138, 21, 6, 8, 2)
    b.ellipse(190, 138, 10, 4, 8, 2)
    b.ellipse(190, 137, 7.5, 2.5, 14, 2)
    b.ellipse(192, 136, 3.5, 1.3, 7, 3)  # crisp glossy reflection
    for a in range(360):
        rad = math.radians(a)
        ox = int(round(190 + math.cos(rad) * 11))
        oy = int(round(140 + math.sin(rad) * 6.5))
        if oy <= 145 and b.get(ox, oy) not in (8, 14, 7):
            b.set(ox, oy, 0, 1)

    b.outline(0, inside=False)
    b.bake_sun_rim(SUN_X, SUN_Y, rim_depth=2, shadow_depth=2, preserve_cols=(0, 8, 10, 14, 7))
    # Clean screen cutout
    b.rect(SCREEN_X, SCREEN_Y, SCREEN_W, SCREEN_H, 1, 2)
    return b


# ---------------------------------------------------------------------------
# LAYER 8: CANONICAL MOY (~32x32 pixel sprite sheet matching moy.svg & moy_sprites_1x.png!)
# Pure canonical notched body silhouette + cute rounded hands reaching up to the controls!
# ---------------------------------------------------------------------------
MOY_WORLD_X, MOY_WORLD_Y = 127, 153


def draw_moy_frame(frame: int) -> PixelBuf:
    """Draw one 32x32 canonical Moy sprite matching docs/design/moy_island_characters/moy.svg."""
    s = PixelBuf(32, 32, fill=TRANSP, with_light=True)
    bob = -1 if frame in (2, 3) else 0

    def in_moy_body(x: int, y: int) -> bool:
        yy = y - bob
        if not (4 <= x <= 28 and 4 <= yy <= 26):
            return False
        # Canonical top-right rectangular notch!
        if x >= 21 and yy <= 11:
            return False
        if (x, yy) in (
            (4, 4), (5, 4), (4, 5),
            (19, 4), (20, 4), (20, 5),
            (27, 12), (28, 12), (28, 13),
            (4, 25), (4, 26), (5, 26),
            (28, 25), (28, 26), (27, 26),
        ):
            return False
        return True

    # Two sturdy plum feet
    for fx0 in (7, 18):
        fy0 = 26 + (bob if frame == 3 else 0)
        for y in range(fy0, fy0 + 4):
            for x in range(fx0, fx0 + 6):
                if (x == fx0 or x == fx0 + 5) and y == fy0 + 3:
                    continue
                s.set(x, y, 2, 1 if x < fx0 + 4 else 2)

    # Canonical lavender body (index 13) + plum bottom band (index 2)
    for y in range(32):
        for x in range(32):
            if not in_moy_body(x, y):
                continue
            yy = y - bob
            if yy >= 23:
                l = 3 if x >= 26 else (2 if x >= 9 else 1)
                s.set(x, y, 2, l)
            else:
                # Crisp 2px sunrise rim on right & notch top; soft shadow on far left; neutral midtone body!
                if x >= 27 or (x >= 19 and yy <= 5) or (x >= 21 and yy == 12):
                    l = 4
                elif x >= 25 or yy == 5:
                    l = 3
                elif x <= 6:
                    l = 1
                else:
                    l = 2
                s.set(x, y, 13, l)

    # Canonical top-left silver pill shine (index 6)
    for x in range(7, 12):
        s.set(x, 6 + bob, 6, 2)
        if 8 <= x <= 10:
            s.set(x, 7 + bob, 6, 2)

    # Crisp 1px black outline around the pure canonical Moy silhouette!
    s.outline(0, inside=False)

    # Canonical Eyes & Smile (drawn after outline so white stays pure index 7!)
    ey = 12 + bob
    if frame == 1:
        for ex in (9, 16):
            s.line(ex, ey + 2, ex + 3, ey + 2, 0, 2)
    elif frame == 3:
        for ex in (9, 16):
            s.set(ex, ey + 2, 0, 2)
            s.set(ex + 1, ey + 1, 0, 2)
            s.set(ex + 2, ey + 1, 0, 2)
            s.set(ex + 3, ey + 2, 0, 2)
    else:
        for ex in (9, 16):
            s.rect(ex, ey, 4, 5, 7, 2)
            s.set(ex, ey, 13, 2)
            s.set(ex + 3, ey, 13, 2)
            # Pupils look up-left toward the Game Machine screen (and shift slightly when playing!)
            px = ex if frame == 0 else ex + 1
            py = ey + 1 if frame == 0 else ey + 2
            s.rect(px, py, 2, 2, 0, 2)

    my = 19 + bob
    if frame == 3:
        s.line(11, my, 17, my, 0, 2)
        s.rect(12, my + 1, 5, 2, 0, 2)
        s.set(14, my + 2, 14, 2)
    else:
        s.set(11, my, 0, 2)
        s.line(12, my + 1, 16, my + 1, 0, 2)
        s.set(17, my, 0, 2)

    return s


def make_moy_layer_and_sheet() -> Tuple[PixelBuf, PixelBuf, PixelBuf]:
    sheet = PixelBuf(128, 32, fill=TRANSP, with_light=True)
    frames = [draw_moy_frame(i) for i in range(4)]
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
# LAYER 9: FOREGROUND (Bottom-left stone parapet corner + cliff rim grass/flowers)
# ---------------------------------------------------------------------------
def make_foreground() -> PixelBuf:
    b = PixelBuf(W, H, fill=TRANSP, with_light=True)

    blocks = [
        (0, 176, 36, 64),
        (28, 192, 42, 48),
        (58, 206, 46, 34),
    ]
    for bx, by, bw, bh in blocks:
        b.rect(bx, by, bw, 5, 29, 3)
        b.line(bx, by, bx + bw - 1, by, 31, 4)
        for y in range(by + 5, min(H, by + bh)):
            for x in range(bx, min(W, bx + bw)):
                course = y // 8
                if y % 8 == 0 or ((x + (course & 1) * 6) % 12 == 0):
                    b.set(x, y, 54, 0)
                else:
                    l = 3 if x > bx + bw - 5 else (2 if x > bx + 12 else 1)
                    b.set(x, y, 50 if l >= 2 else 51, l)
        # Organic moss tufts draping over parapet edge
        for mx in range(bx + 5, bx + bw - 5, 13):
            for dy in range(-1, 4):
                for dx in range(-3, 4):
                    if abs(dx) + dy <= 3:
                        b.set(mx + dx, by + 2 + dy, 47 if dy < 1 else 32, 3 if dy < 1 else 1)

    # Foreground grass tufts along cliff rim (matching hill foliage cleanly)
    tufts = [
        (96, 224, 5), (108, 232, 6), (124, 228, 5),
        (206, 214, 5), (218, 206, 5), (230, 216, 4),
    ]
    for tx, ty, th in tufts:
        for dx, h_off in ((-3, 1), (-1, 0), (1, 0), (3, 1)):
            for k in range(th - h_off):
                b.set(tx + dx, ty - k, 38 if k == th - h_off - 1 else (47 if k >= 2 else 3), 3 if k >= 3 else 2)
        if tx > 100:
            b.set(tx, ty - th, 10 if tx & 1 else 7, 2)

    b.outline(0, inside=False)
    b.bake_sun_rim(SUN_X, SUN_Y, rim_depth=2, shadow_depth=2, preserve_cols=(0, 1))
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
    # Time of day as pure MOY64 ramp shifts (zero extra bitmaps!)
    tod_ramps: Dict[str, List[List[int]]] = {
        "sunrise": ramps,
        "midday": [
            [ramps[i][1], ramps[i][2], ramps[i][2], ramps[i][3], ramps[i][3]] if i != 0 else [0, 0, 0, 0, 0]
            for i in range(64)
        ],
        "sunset": [],
        "night": [],
    }
    for i in range(64):
        if i == 0:
            tod_ramps["sunset"].append([0, 0, 0, 0, 0])
            tod_ramps["night"].append([0, 0, 0, 0, 0])
            continue
        srow, nrow = [], []
        for lv in range(5):
            r, g, b = MOY64_RGB[ramps[i][lv]]
            if lv <= 1:
                srow.append(nearest_moy64(int(r * 0.86 + 20), int(g * 0.64), int(b * 1.06 + 18), exclude=(0,)))
            elif lv >= 3:
                srow.append(nearest_moy64(min(255, int(r * 1.15 + 26)), int(g * 0.84 + 4), int(b * 0.68), exclude=(0,)))
            else:
                srow.append(nearest_moy64(min(255, int(r * 1.08 + 12)), int(g * 0.90), int(b * 0.86), exclude=(0,)))
            # Night shifts everything cool indigo-blue (never neon violet) so local lights pop!
            nrow.append(
                nearest_moy64(
                    int(r * 0.24 + 8),
                    int(g * 0.36 + 14),
                    int(b * 0.62 + 28),
                    exclude=(0, 43, 44, 45),
                )
            )
        tod_ramps["sunset"].append(srow)
        tod_ramps["night"].append(nrow)

    sky_tod = {
        "sunrise": list(range(64)),
        "midday": list(range(64)),
        "sunset": [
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
        sky_tod["midday"][src] = dst

    tints = {
        "cyan": build_tint_lut((41, 210, 255), 0.50),
        "red": build_tint_lut((255, 24, 82), 0.52),
        "gold": build_tint_lut((255, 224, 96), 0.44),
        "pink": build_tint_lut((255, 110, 185), 0.48),
        "green": build_tint_lut((40, 235, 95), 0.48),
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
        },
        "moy64": MOY64_RGB,
        "todRamps": tod_ramps,
        "skyTod": sky_tod,
        "tints": tints,
        "moysJump": moys_data,
        "pngs": {p.name: encode_png_b64(p) for p in png_files},
    }
    (HERE / "layers_bundle.js").write_text(
        "// Auto-generated by build_assets.py from layers/*.png and system_carts/moybyte.moys_jump.moy.\n"
        "window.MOY_ISLAND_BUNDLE = " + json.dumps(bundle, separators=(",", ":")) + ";\n"
    )
    print(f"Generated {len(png_files)} indexed MOY64 PNGs in {LAYERS_DIR}")


if __name__ == "__main__":
    main()
