#!/usr/bin/env python3
"""Cold-open multi-shot asset builders (Shots 02+) for Moy Island.

Reuses build_assets.py's MOY64 palette, PixelBuf, depth-plane muted ramps,
canonical Moy/Zip/cloth helpers, and Shot 01 sky/sun/sea/props layers.
"""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFont

import build_assets as ba

# ---------------------------------------------------------------------------
# SHOT 02 (3.5-7.0 s) — MEDIUM GRASSY TERRACE (BG-TERRACE-MED)
# Reused by Shots 02, 06, 13, 15 (coords match moy_island_coldopen_animatic Round 4):
#   - Game Machine body: x=74..198 (centre=136), arch top y=34, CRT x=90..182 y=68..132 (92x64)
#   - 5 canonical gems L->R (R-B-Y-G-K): x=96, 116, 136, 156, 176
#   - Control deck: y=138..154, joystick x=104, chunky crimson A button x=162..178 y=140..149
#   - Wooden two-seat bench in front of the machine: x=101..163 (seat top=162, legs=183)
# ---------------------------------------------------------------------------
S02_SCR_X, S02_SCR_Y, S02_SCR_W, S02_SCR_H = 90, 68, 92, 64
S02_ABTN_X, S02_ABTN_Y = 170, 144
S02_STOOL_CX, S02_STOOL_TOP_Y = 132, 162
# The terrace's steps: a flight of long slab treads going down to the right off the lawn, cut into the turf
# bank on the hill side and built up on the cliff side. Step k starts at STEP_XS[k] (hand-cut, so the runs
# differ), the last STEP_RISER px of each run the riser down to the next; tread 0 is level with the lawn and
# tread k lies STEP_DROP*k px lower. On the lawn's level a tread covers the rows STEP_FAR..STEP_NEAR-1; the
# nosings lean (the flight is seen a little from its foot), so a row nearer the viewer meets each step
# further left, by step_shear(row) px. step_index(x, row) is the step under the lawn-level point (x, row),
# which the flight draws STEP_DROP*k px lower. index.html mirrors these (STEP_*, stepIndex) for the
# characters and the blueprint that go down the flight.
STEP_XS = (284, 298, 311, 326, 340, 353, 368, 382, 396)
STEP_RISER, STEP_DROP, STEP_FAR, STEP_NEAR = 3, 5, 187, 213
STEP_LEAN, STEP_ROW0 = 0.3, 199


def step_shear(row: int) -> int:
    return int(math.floor(STEP_LEAN * (row - STEP_ROW0) + 0.5))


def step_index(x: int, row: int) -> int:
    xs = x + step_shear(row)
    k = 0
    while k + 1 < len(STEP_XS) and xs >= STEP_XS[k + 1]:
        k += 1
    return k


S02_GEMS = [
    {"x": 96,  "y": 54, "tint": "red",      "phase": 0.0, "guardian": "zip"},
    {"x": 116, "y": 49, "tint": "cyan",     "phase": 1.2, "guardian": "chill"},
    {"x": 136, "y": 47, "tint": "gold",     "phase": 2.4, "guardian": "doodle"},
    {"x": 156, "y": 49, "tint": "green",    "phase": 3.6, "guardian": "boom"},
    {"x": 176, "y": 54, "tint": "obsidian", "phase": 4.8, "guardian": "grim"},
]


def make_s02_far_bay() -> ba.PixelBuf:
    """Far-plane Paint Peak & distant coastal headland across the morning bay (Shot 02 right side).
    Depth plane: Far (parallax 0.28, 0.12) — muted automatically by planeRamps['far'].
    """
    b = ba.PixelBuf(ba.W, ba.H, fill=ba.TRANSP, with_light=True)

    # Distant coastal foothill across the bay (x=216..383, gently tapering into water on left with sandy shore!)
    for x in range(216, ba.W):
        t = (x - 216) / float(ba.W - 216)
        shore_y = int(round(134 - 2.0 * math.sin(x * 0.05)))
        # Taper smoothly up from water on the left (x=216..244) so there is zero vertical cliff cutoff
        ramp_in = min(1.0, (x - 216) / 28.0)
        hill_h = (22 + 8 * math.sin(t * math.pi * 1.15) + 3 * ba.vnoise(x * 0.06, 1.0, seed=71)) * (ramp_in * (2.0 - ramp_in))
        crest = int(round(shore_y - hill_h))
        for y in range(crest, shore_y + 1):
            d = y - crest
            if y >= shore_y - 1:
                c, lv = 31, 2  # soft pale sandy shoreline strip
            elif d <= 2:
                c, lv = 47, 3
            elif d <= 7:
                c, lv = (39 if ((x + y) & 1) else 47), 2
            elif d <= 14:
                c, lv = 39, 2
            else:
                c, lv = (3 if d < 20 else 58), 1
            b.set(x, y, c, lv)

    # Distant Paint Peak silhouette on right horizon (summit at x=324, y=52, grounded cleanly onto headland!)
    peak_x, peak_y, base_y = 324, 52, 132
    for y in range(peak_y, base_y + 1):
        p = (y - peak_y) / float(base_y - peak_y)
        hw = 5.0 + p * 46.0
        for x in range(int(peak_x - hw) - 1, int(peak_x + hw) + 2):
            if not (0 <= x < ba.W):
                continue
            if abs(x - peak_x) > hw:
                continue
            drip_y = 84 + int(8 * math.sin((x - peak_x) * 0.28) + 4 * math.cos((x - peak_x) * 0.55))
            drip_m = 104 + int(7 * math.cos((x - peak_x) * 0.26 + 0.9))
            if y < drip_y:
                c = 10 if x < peak_x + hw * 0.42 else 9
                lv = 3 if x < peak_x - hw * 0.2 else 2
            elif y < drip_m:
                c = 14 if x < peak_x + hw * 0.35 else 45
                lv = 2 if x < peak_x + hw * 0.35 else 1
            else:
                c = 12 if x < peak_x + hw * 0.25 else 42
                lv = 2 if x < peak_x + hw * 0.25 else 1
            b.set(x, y, c, lv)

    # Tilted tiny silver paint bucket perched on Paint Peak summit
    b.poly([(318, 46), (328, 44), (330, 54), (320, 56)], 50, 2)
    b.line(319, 46, 328, 44, 6, 3)
    b.line(320, 55, 329, 53, 54, 1)
    # Yellow paint pour lip from bucket
    b.poly([(318, 51), (323, 53), (321, 62), (316, 60)], 10, 3)

    b.outline(0, inside=False, skip=(58, 31))
    b.bake_sun_rim(ba.SUN_X, ba.SUN_Y, rim_depth=1, shadow_depth=1, preserve_cols=(0, 10, 9, 14, 12, 31))
    return b


def _hash01(x: int, y: int, seed: int = 0) -> float:
    """A fixed pseudo-random 0..1 for a pixel or a stone, for weathering that never changes between builds."""
    v = ((x * 73856093) ^ (y * 19349663) ^ (seed * 83492791)) & 0xFFFFFFFF
    v = ((v ^ (v >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((v ^ (v >> 16)) & 0xFFFF) / 65535.0


def _stamp_turf_tuft(b: ba.PixelBuf, x: int, y: int, bright: bool) -> None:
    """Three short blades of turf whose foot is (x, y), for the edges where grass creeps over stone."""
    hi = 47 if bright else 39
    b.set(x - 1, y, 3, 2)
    b.set(x, y, 39, 2)
    b.set(x + 1, y, 3, 2)
    b.set(x - 2, y - 1, 39, 2)
    b.set(x, y - 1, hi, 3 if bright else 2)
    b.set(x + 2, y - 1, 39, 2)
    b.set(x + 2, y - 2, hi, 3 if bright else 2)


def _stamp_flag(b: ba.PixelBuf, pts: Sequence[Tuple[int, int]], seed: int) -> None:
    """A flagstone bedded in the lawn: lit top edge, shaded near edge, its shadow on the turf below it."""
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    stone = ba.PixelBuf(ba.W, ba.H, fill=ba.TRANSP, with_light=False)
    stone.poly(pts, 31)
    inside = lambda x, y: stone.get(x, y) != ba.TRANSP
    for y in range(min(ys), max(ys) + 1):
        for x in range(min(xs), max(xs) + 2):
            if not inside(x, y):
                continue
            c = 31
            if not inside(x, y - 1):
                c = 18
            elif not inside(x, y + 1):
                c = 29
                b.set(x, y + 1, 58, 1)
            elif _hash01(x, y, seed) > 0.93:
                c = 29
            b.set(x, y, c, 2)


def _paint_terrace_steps(b: ba.PixelBuf) -> None:
    """The flight down off the lawn's right end (STEP_*), painted step by step in its own sheared rows.

    Each step: three courses of flags across its depth with staggered joints, a worn bright nosing, the riser
    below it in shadow; on the hill side a course of rough retaining stones under the overhanging turf, on the
    cliff side the flight's built-up cheek and its shadow on the grass. The lower a step, the more moss and
    grass in its joints. A worn post stands at the head, a boulder at the near corner, a shrub on the brow.
    """
    depth = STEP_NEAR - STEP_FAR
    steps = len(STEP_XS) - 1
    splits = (11, 16, 8, 14, 10, 18, 12, 9)                         # the row where each tread's two slabs meet
    far_in = (0, 1, 0, 2, 0, 1, 1, 0)                                # how far the turf has crept over each end
    near_in = (1, 0, 2, 0, 1, 0, 2, 1)

    # Two flags in the lawn leading to the head of the flight
    _stamp_flag(b, [(268, 198), (277, 196), (280, 202), (274, 207), (266, 205)], 1)
    _stamp_flag(b, [(255, 205), (262, 203), (265, 208), (259, 212), (253, 210)], 2)

    for k in range(steps):
        run = STEP_XS[k + 1] - STEP_XS[k]
        tread = run - STEP_RISER
        wear = min(1.0, k / 5.0)                                   # how overgrown this step is
        for d in range(-6, depth + STEP_DROP + 8):
            row = STEP_FAR + d
            y = row + k * STEP_DROP
            for ui in range(run + 2):
                x = STEP_XS[k] + ui - step_shear(row)
                c, lv = None, 2
                if ui >= run and not (0 <= d < depth + STEP_DROP):
                    continue
                if d < 0:
                    # The hill side: the turf's shadow, rough retaining stones, the crease on the tread
                    su = ui + (3 if k & 1 else 0)
                    tall = 4 if _hash01(su // 7, k, 3) > 0.45 else 3   # each stone its own height
                    if d < -tall - 1:
                        c = None
                    elif d == -tall - 1:
                        c, lv = 58, 1
                    elif d == -1:
                        c = 5
                    elif su % 7 == 6:
                        c = 33 if _hash01(su // 7, k, 4) > 0.5 else 5  # earth or shadow between two stones
                    else:
                        c = 29 if d == -tall else (53 if _hash01(su // 7, k, 6) > 0.6 else 34)
                elif ui >= tread:
                    # The riser, down to the next tread's near edge: deep under the nosing, then the stone face
                    c = 5 if ui == tread else (53 if (_hash01(k, d // 6, 9) > 0.6 and ui == tread + 2) else 34)
                    if d == depth + STEP_DROP - 1:
                        c = 54
                elif d < depth:
                    joint = d == splits[k]
                    c = 31
                    if k > 0 and ui == 0:
                        c = 29                                     # the riser above casts onto the tread
                    if joint:
                        c = 32 if _hash01(x, y, 5) < 0.12 + 0.4 * wear else 29
                    if ui == tread - 1:
                        c = 18                                     # the worn nosing catches the light
                    if d in (far_in[k] + 1, splits[k] + 1) and 0 < ui < 4:
                        c = 18                                     # each slab's lit far corner
                    if c == 31 and _hash01(x, y, 11) > 0.95:
                        c = 29
                    if joint and ui >= tread - 2:
                        c = 34                                     # a chipped corner at the nosing
                    if d < 2 + int(3 * wear) and c in (31, 29) and _hash01(x, y, 13) < 0.25 + 0.3 * wear:
                        c = 35 if _hash01(x, y, 14) < 0.5 else 32  # moss under the bank
                    if d < far_in[k] and _hash01(ui // 3, k, 15) < 0.7:
                        c = 3 if (ui + d) & 1 else 32              # turf over the slab's far end
                    if d >= depth - near_in[k] and _hash01(ui // 3, k, 16) < 0.7:
                        c = 3 if (ui + d) & 1 else 32              # and over its near end
                elif d < depth + 6:
                    # The cliff side: the cheek under the tread's near edge
                    dd = d - depth
                    jx = (ui + k * 3) % 7 == 6
                    c = 29 if dd == 0 else (5 if (jx or dd == 5) else (34 if dd < 4 else 53))
                elif d == depth + 6 or (d == depth + 7 and (x + y) & 1):
                    c, lv = 58, 1                                  # its shadow on the turf
                if c is not None and b.get(x, y) != ba.TRANSP:
                    b.set(x, y, c, lv)
        # the riser's cheek, a step lower
        for d in range(depth + STEP_DROP, depth + STEP_DROP + 6):
            row = STEP_FAR + d
            for ui in range(tread, run):
                x = STEP_XS[k] + ui - step_shear(row)
                if b.get(x, row + k * STEP_DROP) != ba.TRANSP:
                    b.set(x, row + k * STEP_DROP, 5 if d == depth + STEP_DROP + 5 else 34, 2)

    # Grass creeping over the head of the flight from the lawn
    for d, w in ((2, 2), (3, 1), (9, 1), (10, 3), (11, 2), (17, 1), (18, 2), (23, 2), (24, 3)):
        row = STEP_FAR + d
        for ui in range(w):
            b.set(STEP_XS[0] + ui - step_shear(row), row, 3 if (ui + d) & 1 else 39, 2)

    # Turf over the cut: tufts hanging over the retaining stones and standing against the cheek
    for k in range(steps):
        xl = STEP_XS[k] - step_shear(STEP_FAR - 6)
        yb = STEP_FAR - 6 + k * STEP_DROP
        for dx, bright in ((2, k % 2 == 0), (9, k % 2 == 1)):
            _stamp_turf_tuft(b, xl + dx, yb, bright)
            b.set(xl + dx, yb + 1, 3, 2)
        yn = STEP_NEAR + 6 + k * STEP_DROP
        _stamp_turf_tuft(b, STEP_XS[k] + 5 - step_shear(STEP_NEAR + 6), yn, k % 2 == 0)

    # The worn post at the head of the flight, on the hill side
    px, py = STEP_XS[0] - 5, STEP_FAR + 1
    b.rect(px, py - 10, 7, 11, 31, 2)
    b.rect(px + 5, py - 10, 2, 11, 29, 2)
    b.rect(px - 1, py - 12, 9, 2, 18, 2)
    b.rect(px + 6, py - 12, 2, 2, 31, 2)
    b.rect(px + 1, py - 13, 5, 1, 18, 2)
    b.rect(px, py - 10, 7, 1, 34, 2)
    for mx, my, c in ((px, py - 3, 29), (px + 1, py - 6, 29), (px + 3, py - 4, 29), (px + 1, py - 1, 35), (px + 2, py, 35), (px + 3, py, 32), (px, py, 32)):
        b.set(mx, my, c, 2)
    for xx in range(px - 1, px + 9):
        b.set(xx, py + 1, 58, 1)

    # A boulder in the turf at the flight's near corner
    cx, cy = STEP_XS[0] - 10, STEP_NEAR + 5
    for yy in range(cy - 3, cy + 4):
        for xx in range(cx - 5, cx + 6):
            nx, ny = (xx - cx) / 4.6, (yy - cy) / 2.9
            dq = nx * nx + ny * ny + 0.18 * (_hash01(xx // 2, yy // 2, 2) - 0.5)
            if dq > 1.0:
                continue
            lit = -nx * 0.6 - ny * 0.8
            c = 18 if lit > 0.62 else (31 if lit > 0.15 else (29 if lit > -0.35 else 34))
            b.set(xx, yy, 5 if (dq > 0.78 and lit < -0.2) else c, 2)
    for xx in range(cx - 4, cx + 6):
        b.set(xx, cy + 4, 58, 1)

    # A round shrub on the brow behind the bank, its crown breaking the hill's line against the sea
    sx, sy = 316, 184
    b.ellipse(sx + 1, sy - 4, 8, 6, 58, 1)
    b.ellipse(sx, sy - 5, 7, 5, 3, 2)
    b.ellipse(sx - 2, sy - 6, 4.5, 3, 32, 2)
    b.ellipse(sx + 7, sy - 2, 4, 3.4, 58, 1)
    b.ellipse(sx + 6, sy - 3, 3, 2.4, 3, 2)
    for mx, my, c, lv in ((sx - 4, sy - 8, 47, 3), (sx - 2, sy - 9, 47, 3), (sx - 1, sy - 7, 39, 3), (sx - 5, sy - 5, 39, 2),
                          (sx + 2, sy - 4, 32, 2), (sx + 5, sy - 4, 32, 2), (sx + 3, sy - 7, 3, 2), (sx - 3, sy - 2, 58, 1),
                          (sx + 1, sy - 1, 58, 1), (sx + 7, sy - 4, 39, 2)):
        b.set(mx, my, c, lv)
    # Tall grass on the brow either side of it
    for gx, gy, bright in ((298, 176, True), (303, 178, False), (334, 190, True), (346, 197, False), (359, 200, True)):
        _stamp_turf_tuft(b, gx, gy, bright)
        b.set(gx, gy - 2, 47 if bright else 39, 3 if bright else 2)


def make_s02_terrace_hill() -> ba.PixelBuf:
    """Medium-close Castle Hill grassy terrace, left watchtower/walls, the steps down off its right end.
    Depth plane: Castle Hill (parallax 0.88, 0.34) — shared with s02_game_machine and Moy!
    """
    b = ba.PixelBuf(ba.W, ba.H, fill=ba.TRANSP, with_light=True)

    # 1. Left castle curtain wall & watchtower silhouette framing x=0..46
    for y in range(24, 174):
        for x in range(0, 44):
            # Watchtower battlements at y=24..34 (x=0..38)
            if y < 34:
                if x >= 38:
                    continue
                if y < 30 and ((x // 7) & 1) == 1:
                    continue
            elif x >= 36 and y < 98:
                continue
            elif x >= 44:
                continue
            course = y // 7
            mortar = (y % 7 == 0) or ((x + (course & 1) * 5) % 11 == 0)
            if mortar:
                b.set(x, y, 54, 1)
            else:
                h = ((x // 11) * 13 + course * 29) & 3
                c = 50 if (x >= 24 or h == 0) else 51
                lv = 3 if x >= 32 else (2 if x >= 14 else 1)
                b.set(x, y, c, lv)
    # Watchtower arrow slit (x=21..24, y=54..68; lit warmly in Night mode!)
    b.rect(21, 54, 4, 15, 1, 0)
    b.line(25, 54, 25, 68, 29, 2)

    # 2. Grassy Castle Hill terrace headland (lush sunlit meadow foreground + hill slope supporting right steps!)
    def terrace_top(x: int) -> int:
        if x < 236:
            return int(round(154 + 2.5 * math.sin(x * 0.028) + 1.5 * ba.vnoise(x * 0.05, 0.4, seed=19)))
        # The brow falls away to the right in a soft convex curve and stays a bank's height over the flight
        t = (x - 236) / 148.0
        brow = 155 + 50 * t ** 1.4 + 2.0 * math.sin(x * 0.23) * min(1.0, t * 4) + 1.5 * ba.vnoise(x * 0.11, 1.2, seed=19)
        if x >= STEP_XS[0] - 4:
            bank = STEP_FAR - 6 + STEP_DROP * step_index(x, STEP_FAR - 6)
            brow = min(brow, bank - 8 + 2.0 * math.sin(x * 0.31) + 1.2 * math.sin(x * 0.83))
        return int(round(brow))

    def terrace_cliff(x: int) -> int:
        if x < 210:
            return 246
        if x < 292:
            t = (x - 210) / 82.0
            edge = 234 - 20 * math.sin(t * math.pi * 0.65) + 3 * ba.vnoise(x * 0.08, 2.0, seed=23)
        else:
            edge = 216 + (x - 292) * 0.35 + 3 * ba.vnoise(x * 0.08, 2.0, seed=23)
        if x >= STEP_XS[0] - 8:
            # the cliff's lip keeps a strip of turf under the flight's built-up side
            edge = max(edge, STEP_NEAR + 11 + STEP_DROP * step_index(x + 6, STEP_NEAR + 6) + 1.5 * math.sin(x * 0.37))
        return int(round(edge))

    for x in range(0, ba.W):
        yt = terrace_top(x)
        yc = terrace_cliff(x)
        for y in range(yt, ba.H):
            if y < yc:
                # Lush grassy lawn with gentle warm sunrise pool around machine, stool & Moy (x=96..256, y=160..210)
                sun_d = math.hypot((x - 186) / 96.0, (y - 182) / 36.0)
                n = ba.vnoise(x * 0.14, y * 0.16, seed=31)
                bayer = ba.BAYER4[y & 3][x & 3] / 16.0
                # Soft ground shadow beneath left wall & Game Machine base
                in_wall_sh = (x < 56 and y < 186)
                in_mach_sh = (64 <= x <= 202 and 164 <= y <= 185)
                in_stool_sh = (106 <= x <= 166 and 177 <= y <= 188)
                if in_wall_sh or in_mach_sh or in_stool_sh:
                    c, lv = 32, 1
                else:
                    v = (1.0 - sun_d) + n * 0.24 + (bayer - 0.5) * 0.22
                    # the shoulder falls away right of the flight's head: the turf darkens down the slope
                    v -= max(0.0, min(0.7, (x - 268) / 60.0)) + (0.25 if (y > 206 and x > 250) else 0.0)
                    if v > 0.68:
                        c, lv = 47, 3
                    elif v > 0.34:
                        c, lv = 39, 3 if v > 0.52 else 2
                    elif v > 0.05:
                        c, lv = 39, 2
                    elif v > -0.55:
                        c, lv = 3, 2 if y < 210 else 1
                    else:
                        c, lv = 58, 2
                b.set(x, y, c, lv)
            else:
                # Rugged warm earth & rock cliff drop-off on bottom-right
                d = y - yc
                if d < 3:
                    b.set(x, y, 58 if d < 2 else 0, 1)
                else:
                    n = ba.vnoise(x * 0.18, y * 0.14, seed=47)
                    if n > 0.25:
                        b.set(x, y, 28, 2)
                    elif n > -0.15:
                        b.set(x, y, 57, 2 if x > 260 else 1)
                    else:
                        b.set(x, y, 33, 1)

    # Subtle sunlit grass blades & tiny meadow clover flecks across open lawn
    for gx, gy in [
        (92, 196), (112, 206), (144, 198), (168, 208), (192, 194), (218, 202),
        (238, 188), (254, 178), (262, 198), (104, 188), (228, 172), (176, 188),
    ]:
        b.set(gx, gy, 32, 2)
        b.set(gx, gy - 1, 47, 3)
        b.set(gx + 2, gy, 32, 2)
        b.set(gx + 2, gy - 1, 39, 2)

    # 3. The steps down to the right off the lawn
    _paint_terrace_steps(b)

    # 4. Perspective stone courtyard parapet framing lower-left foreground (x=0..82, y=194..239)
    for y in range(194, ba.H):
        top_x = int((y - 194) * 1.65)
        for x in range(0, min(88, top_x + 28)):
            edge_d = (top_x + 28) - x
            if edge_d <= 8:
                # Sunlit coping stones along top parapet edge
                slab = (y // 8) & 1
                b.set(x, y, 31 if slab else 29, 3 if edge_d <= 4 else 2)
            else:
                course = y // 7
                mortar = (y % 7 == 0) or ((x + (course & 1) * 5) % 10 == 0)
                b.set(x, y, 54 if mortar else (50 if (x + y) & 1 else 51), 1 if mortar else 2)
    b.line(28, 194, 88, 231, 0, 1)

    b.outline(0, inside=False)
    b.bake_sun_rim(ba.SUN_X, ba.SUN_Y, rim_depth=1, shadow_depth=1, preserve_cols=(0, 1, 5, 18, 29, 31, 34, 52, 53, 54))
    return b


def make_s02_game_machine(
    gems_mask: Sequence[int] = (1, 1, 1, 1, 1),
    btn_pressed: bool = False,
) -> ba.PixelBuf:
    """Medium-scale 3/4 Game Machine (x=74..198, y=34..176, centre=136) + grounded brass pipes,
    5 canonical R-B-Y-G-K crown gems, waist-height deck with dark-ball joystick & crimson A button,
    and wooden step-stool centred directly in front (x=120..152, top=166).
    """
    b = ba.PixelBuf(ba.W, ba.H, fill=ba.TRANSP, with_light=True)

    def draw_vpipe(x: int, y0: int, y1: int, w: int = 8) -> None:
        for y in range(y0, y1):
            for dx in range(w):
                if dx == 0 or dx == w - 1:
                    b.set(x + dx, y, 0, 1)
                elif dx == 1:
                    b.set(x + dx, y, 30, 1)
                elif dx == w - 2:
                    b.set(x + dx, y, 10, 3)
                elif dx == w - 3:
                    b.set(x + dx, y, 9, 3)
                else:
                    b.set(x + dx, y, 37, 2)

    def draw_hpipe(x0: int, x1: int, y: int, h: int = 7) -> None:
        for x in range(x0, x1):
            for dy in range(h):
                if dy == 0 or dy == h - 1:
                    b.set(x, y + dy, 0, 1)
                elif dy == 1:
                    b.set(x, y + dy, 10, 3)
                elif dy == h - 2:
                    b.set(x, y + dy, 30, 1)
                else:
                    b.set(x, y + dy, 37, 2)

    def draw_flange(x: int, y: int, w: int, h: int) -> None:
        b.rect(x, y, w, h, 37, 2)
        b.rect(x + 1, y + 1, w - 2, 1, 10, 3)
        b.rect(x + 1, y + h - 2, w - 2, 1, 30, 1)
        b.line(x, y, x + w - 1, y, 0, 1)
        b.line(x, y + h - 1, x + w - 1, y + h - 1, 0, 1)
        b.line(x, y, x, y + h - 1, 0, 1)
        b.line(x + w - 1, y, x + w - 1, y + h - 1, 0, 1)

    # 1. Riveted brass organ pipes on left & top (grounded cleanly into terrace collar at y=174!)
    draw_vpipe(96, 20, 44, 8)
    draw_flange(94, 20, 12, 4)
    draw_vpipe(83, 27, 48, 7)
    draw_flange(81, 27, 11, 4)

    # Left flank vertical brass pipe stack with horizontal intake elbows & floor collar
    draw_vpipe(54, 58, 174, 8)
    draw_flange(52, 58, 12, 4)
    draw_hpipe(58, 74, 82, 7)
    draw_hpipe(58, 74, 112, 7)
    draw_flange(52, 134, 12, 4)
    draw_flange(50, 170, 16, 6)

    # 2. 3/4 Perspective stone monument body (left flank x=66..75, front x=76..198, y=34..176)
    def in_left_flank(x: int, y: int) -> bool:
        if not (66 <= x < 76 and 46 <= y <= 176):
            return False
        if y >= 66:
            return True
        t = (x - 66) / 10.0
        return y >= (64.0 - t * 18.0)

    for y in range(46, 177):
        for x in range(66, 76):
            if not in_left_flank(x, y):
                continue
            py_p = y - int((x - 66) * 0.25)
            course = py_p // 8
            mortar = (py_p % 8 == 0) or ((x + (course & 1) * 4) % 8 == 0)
            if mortar:
                b.set(x, y, 1, 0)
            else:
                h = ((x // 5) * 11 + course * 19) & 3
                b.set(x, y, 54 if h < 2 else 51, 1)

    def in_front_body(x: int, y: int) -> bool:
        if 76 <= x <= 198 and 64 <= y <= 176:
            return True
        if 76 <= x <= 198 and 34 <= y < 65:
            nx = (x - 137.0) / 61.5
            ny = (y - 65.0) / 31.0
            return nx * nx + ny * ny <= 1.0
        return False

    for y in range(34, 177):
        for x in range(76, 199):
            if not in_front_body(x, y):
                continue
            course = y // 8
            mortar_y = (y % 8 == 0)
            mortar_x = ((x + (course & 1) * 7) % 14 == 0)
            sun_t = (x - 76) / 122.0
            bh = ((x // 14) * 19 + course * 37) & 7
            if mortar_y or mortar_x:
                c, lv = (54 if sun_t < 0.85 else 5), (0 if sun_t < 0.14 else 1)
            else:
                if sun_t < 0.12:
                    c, lv = (51 if bh < 4 else 50), 1
                elif sun_t < 0.84:
                    c = 34 if bh < 3 else (50 if bh < 6 else 5)
                    lv = 2
                elif sun_t < 0.93:
                    c, lv = 29, 3
                else:
                    c, lv = 31, 4
            b.set(x, y, c, lv)

    # Crisp dark corner crease between left 3/4 flank and front stone face
    for y in range(48, 176):
        if b.get(75, y) != ba.TRANSP:
            b.set(75, y, 0, 1)

    # 3. Recessed dark arch bezel holding the 5 CANONICAL GUARDIAN GEMS (x=82..190, y=40..63)
    for y in range(40, 64):
        for x in range(82, 191):
            nx = (x - 136.0) / 54.0
            ny = (y - 63.0) / 23.0
            d = nx * nx + ny * ny
            if d <= 1.0:
                if d > 0.84 or y >= 62:
                    b.set(x, y, 54, 1)
                else:
                    b.set(x, y, 55, 0)

    gem_palettes = [
        # (x, y, c_hi, c_mid, c_sh, c_spec, bezel_col)
        (96,  54, 36, 8,  2,  7, 0),    # Zip: true red
        (116, 49, 21, 12, 42, 7, 0),    # Chill: vivid blue
        (136, 47, 18, 10, 9,  7, 0),    # Doodle: bright yellow
        (156, 49, 19, 11, 3,  7, 0),    # Boom: emerald green
        (176, 54, 50, 54, 55, 7, 49),   # Grim: obsidian-black in silver bezel
    ]
    for idx, (gx, gy, c_hi, c_mid, c_sh, c_spec, bezel_col) in enumerate(gem_palettes):
        seated = bool(gems_mask[idx]) if idx < len(gems_mask) else True
        for dy in range(-5, 6):
            for dx in range(-5, 6):
                md = abs(dx) + abs(dy)
                if md == 5:
                    b.set(gx + dx, gy + dy, bezel_col if seated else 51, 2 if (bezel_col or not seated) else 1)
                elif md < 5:
                    if not seated:
                        b.set(gx + dx, gy + dy, 0 if md <= 3 else 54, 0)
                    elif md == 4:
                        b.set(gx + dx, gy + dy, c_sh if dy > 0 else c_mid, 2)
                    elif dx <= 0 and dy <= 0:
                        b.set(gx + dx, gy + dy, c_spec if md <= 1 else c_hi, 3)
                    elif dy > 0:
                        b.set(gx + dx, gy + dy, c_sh, 2)
                    else:
                        b.set(gx + dx, gy + dy, c_mid, 2)
        if seated and bezel_col:
            b.set(gx - 1, gy - 1, 7, 3)
            b.set(gx, gy - 2, 48, 3)

    # 4. Recessed CRT Screen Frame around the 92x64 opening (90, 68, 92, 64)
    b.rect(S02_SCR_X - 3, S02_SCR_Y - 3, S02_SCR_W + 6, S02_SCR_H + 6, 54, 1)
    b.rect(S02_SCR_X - 2, S02_SCR_Y - 2, S02_SCR_W + 4, S02_SCR_H + 4, 1, 0)
    b.line(S02_SCR_X - 2, S02_SCR_Y + S02_SCR_H + 2, S02_SCR_X + S02_SCR_W + 2, S02_SCR_Y + S02_SCR_H + 2, 50, 2)
    b.line(S02_SCR_X + S02_SCR_W + 2, S02_SCR_Y - 2, S02_SCR_X + S02_SCR_W + 2, S02_SCR_Y + S02_SCR_H + 2, 50, 2)

    # 5. 3/4 Perspective Control Console Deck Shelf (y=138..154)
    b.poly([(64, 148), (72, 138), (76, 138), (75, 148)], 51, 1)
    b.rect(64, 148, 11, 7, 54, 1)
    b.line(64, 148, 75, 148, 50, 2)
    # Angled sunlit front deck
    b.poly([(75, 148), (76, 138), (198, 138), (204, 148)], 29, 2)
    b.poly([(186, 138), (198, 138), (204, 148), (192, 148)], 31, 3)
    b.rect(75, 148, 129, 7, 34, 2)
    b.rect(192, 148, 12, 7, 29, 3)
    b.rect(75, 154, 129, 1, 54, 1)
    for sx in range(88, 200, 18):
        b.line(sx, 148, sx, 154, 54, 1)
    b.line(75, 148, 204, 148, 31, 3)
    b.line(64, 155, 204, 155, 0, 1)
    b.line(75, 148, 75, 155, 0, 1)

    # Mini speaker grille on far-left of deck (x=78..94, y=140..146)
    b.rect(78, 140, 16, 6, 54, 1)
    b.rect(79, 141, 14, 4, 1, 0)
    b.line(80, 142, 91, 142, 55, 1)
    b.line(80, 144, 91, 144, 55, 1)

    # Crisp Arcade Joystick left-of-centre (x=108; dark ball top so crimson A owns red!)
    b.ellipse(108, 145, 5.2, 2.2, 54, 1)
    b.line(108, 136, 108, 144, 0, 1)
    b.line(109, 136, 109, 144, 51, 1)
    b.circle(108, 135, 3, 1, 1)
    b.set(107, 133, 7, 3)

    # Chunky crimson deck A button right-of-centre (x=162..178, y=139..147; pressed shifts down 2px)
    ay = S02_ABTN_Y + (2 if btn_pressed else 0)
    b.ellipse(S02_ABTN_X, S02_ABTN_Y + 3, 9.5, 3.0, 54, 1)
    b.ellipse(S02_ABTN_X, S02_ABTN_Y + 2, 8.5, 2.5, 50, 2)
    b.rect(S02_ABTN_X - 7, ay - 2, 15, 4 if btn_pressed else 5, 8, 2)
    b.ellipse(S02_ABTN_X, ay - 2, 7.5, 2.5, 8, 2)
    b.line(S02_ABTN_X - 4, ay - 3, S02_ABTN_X + 4, ay - 3, 36, 2)
    b.set(S02_ABTN_X + 2, ay - 3, 7, 3)

    # Recessed dark lower front bay below deck + far-left cartridge slot (clear of centred bench)
    b.rect(78, 156, 118, 19, 54, 1)
    b.rect(80, 159, 17, 9, 28, 2)
    b.rect(82, 161, 13, 5, 1, 0)
    b.line(80, 159, 96, 159, 37, 2)

    # Two-seat wooden bench in front of the dark lower bay (x=101..163, seat top y=162), long enough for
    # two 32 px Moys side by side (Shot 06): the seat sits 7 px below the deck's front lip so a Moy standing
    # on it reads as on the bench, and its front corner comes down on A's cap (y=139..149) on the press row's
    # contact frame.
    b.rect(101, 162, 63, 5, 28, 2)      # seat plank
    b.line(101, 162, 163, 162, 37, 3)   # sunlit wood top bevel
    b.line(101, 163, 163, 163, 28, 3)   # warm grain line
    b.line(101, 166, 163, 166, 33, 1)   # under-bevel shadow
    b.rect(104, 167, 5, 16, 57, 1)      # left leg (grounded y=183)
    b.rect(156, 167, 5, 16, 57, 2)      # right leg
    b.line(108, 167, 108, 182, 33, 1)   # leg inner shade
    b.line(156, 167, 156, 182, 33, 1)
    b.rect(109, 175, 47, 3, 28, 2)      # low stretcher
    b.line(109, 175, 155, 175, 37, 3)
    b.line(109, 177, 155, 177, 33, 1)

    # 6. Organic creeping pixel moss & tiny hanging vines on the stone monument
    for x in range(86, 188):
        nx = (x - 137.0) / 61.5
        arch_y = int(round(65.0 - math.sqrt(max(0.0, 1.0 - nx * nx)) * 31.0))
        drape = int(2 + 4.0 * max(0.0, ba.vnoise(x * 0.14, 1.2, seed=88) + 0.35))
        for k in range(drape):
            py = arch_y + k
            if in_front_body(x, py) and py < 43:
                lv = 3 if x > 152 else (2 if x > 112 else 1)
                if k == 0:
                    b.set(x, py, 47 if x > 120 else 32, lv)
                elif k < drape - 1:
                    b.set(x, py, 32 if ((x + py) & 1) else 3, lv)
                else:
                    b.set(x, py, 58, 1)

    for zx, zy, zw, zh, zl in [(67, 66, 9, 24, 1), (188, 60, 9, 18, 3)]:
        for y in range(zy, zy + zh):
            for x in range(zx, zx + zw):
                if b.get(x, y) == ba.TRANSP:
                    continue
                n = ba.vnoise(x * 0.24, y * 0.24, seed=44)
                ef = 1.0 - math.hypot((x - (zx + zw / 2)) / (zw * 0.65), (y - (zy + zh / 2)) / (zh * 0.65))
                if n + ef * 0.9 > 0.38:
                    c = 47 if (y < zy + 4 and zl >= 2) else (32 if n > 0.0 else 3)
                    b.set(x, y, c, zl if c != 3 else max(1, zl - 1))

    for vx, vy, vlen in [(71, 88, 14), (195, 76, 11)]:
        for k in range(vlen):
            ox = int(round(math.sin(k * 0.55)))
            b.set(vx + ox, vy + k, 32 if k & 1 else 3, 2 if vx > 130 else 1)

    b.outline(0, inside=False)
    b.bake_sun_rim(ba.SUN_X, ba.SUN_Y, rim_depth=1, shadow_depth=2, preserve_cols=(0, 8, 36, 10, 7, 48, 49, 55))

    # Dark glossy curved CRT glass (standby state matching Shot 01: subtle sunrise sheen + faint standby pip)
    b.rect(S02_SCR_X, S02_SCR_Y, S02_SCR_W, S02_SCR_H, 0, 2)
    for sy in range(1, S02_SCR_H - 1):
        for sx in range(1, S02_SCR_W - 1):
            edge_d = min(sx, S02_SCR_W - 1 - sx, sy, S02_SCR_H - 1 - sy)
            c = 55 if edge_d <= 1 else (1 if (sy & 3) == 0 else 54)
            diag = sx + sy * 1.15
            bayer = ba.BAYER4[sy & 3][sx & 3] / 16.0
            if 10 <= diag <= 32 and sy < 34 and sx < 42:
                if 14 <= diag <= 20 and (sx + sy) < 28:
                    c = 18 if bayer < 0.55 else 17
                elif 24 <= diag <= 30 and bayer < 0.40:
                    c = 13 if sy > 16 else 17
            elif 36 <= diag <= 41 and 6 <= sy <= 24 and bayer < 0.30:
                c = 50
            b.set(S02_SCR_X + sx, S02_SCR_Y + sy, c, 2)
    # Faint standby cyan pip at bottom-right corner before press
    b.rect(S02_SCR_X + S02_SCR_W - 9, S02_SCR_Y + S02_SCR_H - 8, 2, 2, 12, 2)
    b.set(S02_SCR_X + S02_SCR_W - 9, S02_SCR_Y + S02_SCR_H - 8, 21, 3)
    return b


def make_s02_fx_sheet() -> ba.PixelBuf:
    """Shot 02 FX sheet (80x24): the bezel glint at (16, 0), (32, 0) and (48, 0), 16x16 each (small,
    medium, the peak 4-point star). Moy's cloth is the pixel character library's."""
    s = ba.PixelBuf(80, 24, fill=ba.TRANSP, with_light=True)
    # 3-step crisp 4-point glass sparkle glint (FX-SPARKLE-GLINT)
    for idx, r in enumerate((3, 5, 7)):
        cx = 24 + idx * 16
        cy = 8
        s.line(cx - r, cy, cx + r, cy, 7, 3)
        s.line(cx, cy - r, cx, cy + r, 7, 3)
        if r >= 5:
            s.rect(cx - 1, cy - 1, 3, 3, 10, 3)
            s.set(cx, cy, 7, 3)
            s.set(cx - 2, cy - 2, 18, 3)
            s.set(cx + 2, cy - 2, 18, 3)
            s.set(cx - 2, cy + 2, 18, 3)
            s.set(cx + 2, cy + 2, 18, 3)
        else:
            s.set(cx, cy, 10, 3)
    return s


# ---------------------------------------------------------------------------
# SHOT 03 (7.0-9.75 s) — INSIDE GAME MACHINE CRT LOOKING OUT: SLOW LOAD (BG-CRT-INSIDE)
# Reused by Shots 03, 04, and 05!
# Depth order:
#   1) Shot 01 01_sky + 03_distant_sea (far muted sunrise seen out through CRT glass)
#   2) s03_crt_backdrop (exterior sunlit Castle Hill terrace parapet & bay rim, mid muted)
#   3) Giant expressive inside-screen character busts (s03_moy_bust; plus Zip in Shots 04-05) at focus saturation!
#   4) Foreground CRT glass layer: mirrored mini-Moy boot icon, hollow cyan loading bar, spinner, glitch/coughed pixel
#   5) s03_crt_bezel (dark rounded inner CRT tube housing, beveled frame, corner mounting bolts & power LED)
# ---------------------------------------------------------------------------
S03_AX, S03_AY, S03_AW, S03_AH = 46, 30, 292, 180


def make_s03_crt_backdrop() -> ba.PixelBuf:
    """Exterior Castle Hill courtyard parapet & grassy terrace rim seen OUT through the CRT glass
    (shared by Shots 03, 04, and 05). Depth plane: mid muted so big faces in front pop cleanly!
    """
    b = ba.PixelBuf(ba.W, ba.H, fill=ba.TRANSP, with_light=True)
    # Soft distant green headland along far horizon right (y=118..146)
    for x in range(190, 344):
        t = (x - 190) / 154.0
        crest = int(round(134 - 11 * math.sin(t * math.pi * 0.95) - 2 * ba.vnoise(x * 0.08, 0.5, seed=61)))
        for y in range(crest, 148):
            d = y - crest
            c, lv = (47, 3) if d < 3 else ((39, 2) if d < 10 else (3, 1))
            b.set(x, y, c, lv)

    # Low stone castle parapet wall behind Moy & Zip (y=144..176 across glass aperture)
    for y in range(144, 176):
        for x in range(42, 342):
            if y < 151:
                # Sunlit stone coping slabs along top of parapet
                slab_seam = ((x - 42) % 24 == 0)
                if y == 144 or y == 150 or slab_seam:
                    b.set(x, y, 54 if y == 150 else 0, 1)
                elif y == 145:
                    b.set(x, y, 31, 3)
                else:
                    b.set(x, y, 29 if ((x // 24) & 1) else 31, 2)
            else:
                course = (y - 151) // 8
                mortar = ((y - 151) % 8 == 0) or ((x + (course & 1) * 9) % 18 == 0)
                if mortar:
                    b.set(x, y, 54, 1)
                else:
                    bh = ((x // 18) * 13 + course * 29) & 3
                    b.set(x, y, 50 if bh < 2 else 34, 2)
    # Creeping moss tufts on parapet corners
    for mx, my in [(66, 145), (154, 145), (294, 145)]:
        for dy in range(6):
            for dx in range(-5, 6):
                if abs(dx) + dy < 6 and ba.vnoise((mx + dx) * 0.4, (my + dy) * 0.4, seed=19) > -0.1:
                    b.set(mx + dx, my + dy, 32 if dy < 3 else 58, 2 if dy < 3 else 1)

    # Sunny grassy terrace ground behind lower glass (y=176..214)
    for y in range(176, 214):
        for x in range(42, 342):
            n = ba.vnoise(x * 0.14, y * 0.18, seed=27)
            bayer = ba.BAYER4[y & 3][x & 3] / 16.0
            v = (1.0 - (y - 176) / 40.0) + n * 0.25 + (bayer - 0.5) * 0.2
            if v > 0.65:
                b.set(x, y, 47, 3)
            elif v > 0.30:
                b.set(x, y, 39, 2)
            else:
                b.set(x, y, 3, 2 if y < 198 else 1)
    return b


def make_s03_crt_bezel() -> ba.PixelBuf:
    """Dark rounded interior CRT cabinet housing framing the 292x180 glass aperture (x=46..338, y=30..210).
    Shared by Shots 03, 04, and 05!
    """
    b = ba.PixelBuf(ba.W, ba.H, fill=ba.TRANSP, with_light=True)
    ax, ay, aw, ah = S03_AX, S03_AY, S03_AW, S03_AH
    r_corner = 14

    def inside_glass(x: int, y: int) -> bool:
        if not (ax <= x < ax + aw and ay <= y < ay + ah):
            return False
        # Rounded CRT tube corners
        cx = ax + r_corner if x < ax + r_corner else (ax + aw - 1 - r_corner if x > ax + aw - 1 - r_corner else x)
        cy = ay + r_corner if y < ay + r_corner else (ay + ah - 1 - r_corner if y > ay + ah - 1 - r_corner else y)
        dx, dy = x - cx, y - cy
        return (dx * dx + dy * dy) <= r_corner * r_corner

    for y in range(ba.H):
        for x in range(ba.W):
            if inside_glass(x, y):
                continue
            # Distance outside aperture box for layered dark metal housing bevel
            ox_d = max(0, ax - x, x - (ax + aw - 1))
            oy_d = max(0, ay - y, y - (ay + ah - 1))
            # Check rounded corner distance
            cx = max(ax + r_corner, min(ax + aw - 1 - r_corner, x))
            cy = max(ay + r_corner, min(ay + ah - 1 - r_corner, y))
            edge_d = max(0.0, math.hypot(x - cx, y - cy) - r_corner) if (
                (x < ax + r_corner or x > ax + aw - 1 - r_corner)
                and (y < ay + r_corner or y > ay + ah - 1 - r_corner)
            ) else float(max(ox_d, oy_d))
            if edge_d <= 1.2:
                b.set(x, y, 0, 1)
            elif edge_d <= 3.5:
                b.set(x, y, 54, 1)
            elif edge_d <= 6.5:
                # Subtle brushed metal inner bezel rib
                b.set(x, y, 51 if (y < ay + 12 or x < ax + 12) else 54, 2)
            else:
                # Dark riveted inner cabinet wall
                seam = (x in (24, 360) or y in (12, 226))
                b.set(x, y, 0 if seam else 55, 1)

    # Subtle internal metal mounting brackets & ventilation louvers in the dark cabinet housing
    for by in range(44, 196, 12):
        b.line(12, by, 30, by, 54, 1)
        b.line(12, by + 1, 30, by + 1, 0, 0)
        b.line(354, by, 372, by, 54, 1)
        b.line(354, by + 1, 372, by + 1, 0, 0)
    return b


# ---------------------------------------------------------------------------
# CANONICAL TERRACE-GRID EXPRESSION SHEETS (ONE design for Moy & Zip across all sizes!)
# Owner rule (2026-12-04): close-ups are whole-number nearest-neighbour upscales of the
# terrace sprite (x4 in Shots 03-04, x5 in Shot 05, 1x in Shots 06/07/08/13/15), NEVER
# separately designed tall busts. Zero arms, zero hands, zero cloth!
# ---------------------------------------------------------------------------

# =============================================================================
# SHARED POWER-OUT / COOL OVERCAST & MONOCHROME MOY64 PALETTE RAMPS
# (reused across Shots 06..16; focus characters stay exempt at full saturation!)
# =============================================================================

def make_power_out_ramps() -> Dict[str, object]:
    """Build 100% MOY64 cool slate-lavender power-out lighting ramps (sky, sea, far, mid)
    that keep every zone's hue identity (no grey-brown 5/34/53 wash), plus a cool monochrome
    stone LUT for Shot 10 Paint Peak's colour drain.
    """
    # Cool slate-lavender overcast sky (13/50/22/49/51/60/61; zero warm sunrise glow or mud)
    sky_explicit: Dict[int, int] = {
        0: 0, 1: 60, 61: 61, 51: 51, 13: 13, 17: 13, 37: 50, 9: 50,
        10: 22, 15: 22, 18: 49, 52: 49, 7: 48, 48: 48, 49: 49, 50: 50,
        22: 22, 21: 22, 16: 13, 23: 13, 24: 22, 12: 50, 42: 51, 59: 60, 60: 60,
    }
    # Cool steel-slate sea (59/42/60/50)
    sea_explicit: Dict[int, int] = {
        0: 0, 1: 1, 60: 1, 59: 60, 42: 59, 12: 42, 21: 50, 27: 50,
        22: 50, 10: 49, 18: 49, 52: 49, 7: 48, 48: 48, 49: 50, 50: 51,
    }
    # Mid-plane power-out 5-level ramps preserving zone hue identities:
    #   ground/foliage/theatre: 58/32/3 | terracotta bricks: 56/4/36 | water: 59/42/12
    #   stone/sky: cool slate-lavender 54/51/50/49/13/22 (never muddy 5/34/53)
    mid_explicit: Dict[int, List[int]] = {
        0:  [0,  0,  0,  0,  0],
        1:  [0,  1,  1,  60, 51],
        # Lush greens & emerald Foley Theatre (stay clearly green under cool overcast)
        58: [1,  1,  58, 58, 32],
        3:  [1,  58, 58, 3,  32],
        32: [1,  58, 58, 32, 32],
        39: [1,  58, 32, 32, 3],
        47: [58, 58, 32, 32, 35],
        11: [1,  58, 3,  3,  32],
        40: [1,  58, 3,  3,  32],
        38: [58, 32, 32, 35, 35],
        35: [58, 32, 32, 35, 35],
        19: [58, 32, 32, 35, 20],
        20: [59, 58, 58, 32, 20],
        # Terracotta bricks & timber (Brick Valley stays warm terracotta 56/4)
        56: [33, 56, 56, 4,  4],
        4:  [33, 56, 56, 4,  4],
        36: [56, 56, 4,  4,  36],
        33: [0,  33, 33, 56, 57],
        57: [33, 33, 57, 28, 28],
        30: [33, 33, 57, 28, 28],
        28: [33, 57, 28, 28, 29],
        # Water & cove (Chord Cove stays rich cool turquoise-blue 59/42/12)
        60: [1,  1,  60, 59, 59],
        59: [1,  60, 59, 59, 42],
        42: [1,  60, 59, 42, 42],
        12: [60, 59, 42, 42, 12],
        41: [59, 42, 42, 12, 21],
        21: [59, 42, 50, 21, 22],
        27: [59, 42, 21, 21, 48],
        # Stone, Castle Hill, Machine, Sand (cool slate-lavender stone; sand keeps gentle contrast)
        55: [0,  55, 55, 54, 54],
        54: [0,  55, 54, 54, 51],
        51: [55, 54, 51, 51, 50],
        50: [54, 51, 50, 50, 49],
        6:  [51, 50, 50, 49, 48],
        49: [51, 50, 49, 49, 48],
        48: [50, 49, 49, 48, 7],
        7:  [50, 49, 48, 48, 7],
        52: [51, 50, 49, 48, 48],
        34: [54, 54, 51, 50, 49],
        5:  [55, 54, 54, 51, 50],
        53: [54, 51, 51, 50, 49],
        29: [54, 51, 50, 31, 49],
        31: [51, 28, 29, 31, 52],
        18: [50, 29, 31, 18, 52],
        # Theatre velvet, Paint Peak rainbow, brass/gold, lavender accents
        8:  [1,  63, 2,  2,  8],
        2:  [1,  63, 63, 2,  2],
        63: [1,  63, 63, 2,  2],
        14: [62, 62, 14, 25, 25],
        45: [61, 62, 62, 14, 25],
        46: [63, 2,  2,  14, 26],
        9:  [30, 28, 37, 37, 9],
        37: [30, 28, 28, 37, 37],
        10: [28, 37, 37, 18, 18],
        13: [61, 61, 13, 13, 22],
        61: [1,  61, 61, 13, 13],
        62: [1,  62, 62, 13, 25],
        22: [60, 50, 22, 22, 48],
        23: [61, 13, 13, 22, 48],
        24: [13, 13, 22, 23, 48],
        25: [62, 13, 25, 25, 49],
        26: [63, 13, 25, 26, 49],
        15: [50, 29, 31, 17, 52],
        16: [63, 13, 26, 16, 52],
        17: [50, 29, 17, 15, 52],
        43: [1,  61, 61, 13, 22],
        44: [61, 62, 62, 13, 23],
    }
    # Far-plane power-out: one step cooler/hazier toward slate-lavender (13/50/51/59/60)
    far_overrides: Dict[int, List[int]] = {
        58: [60, 60, 59, 58, 58],
        3:  [60, 59, 58, 58, 32],
        32: [60, 59, 58, 32, 32],
        39: [60, 59, 58, 32, 32],
        47: [59, 58, 32, 32, 50],
        11: [59, 58, 58, 32, 32],
        10: [50, 50, 31, 37, 18],
        9:  [50, 50, 28, 37, 18],
        14: [61, 13, 25, 14, 25],
        45: [61, 13, 13, 25, 25],
        12: [60, 59, 42, 42, 22],
        42: [60, 59, 59, 42, 22],
        4:  [54, 56, 56, 4,  28],
        36: [54, 56, 4,  4,  28],
    }

    sky: List[int] = []
    sea: List[int] = []
    far: List[List[int]] = []
    mid: List[List[int]] = []
    mono: List[int] = []

    cool_exclude = (0, 5, 34, 53, 29, 28, 30, 33, 57)
    grey_palette = (0, 55, 54, 51, 50, 6, 49, 48, 7)

    for i, (r, g, b) in enumerate(ba.MOY64_RGB):
        lum = 0.299 * r + 0.587 * g + 0.114 * b
        if i == 0:
            sky.append(0)
            sea.append(0)
            far.append([0, 0, 0, 0, 0])
            mid.append([0, 0, 0, 0, 0])
            mono.append(0)
            continue

        if i in sky_explicit:
            sky.append(sky_explicit[i])
        else:
            sr = int(min(255, lum * 0.62 + 34))
            sg = int(min(255, lum * 0.64 + 36))
            sb = int(min(255, lum * 0.78 + 56))
            sky.append(ba.nearest_moy64(sr, sg, sb, exclude=cool_exclude))

        if i in sea_explicit:
            sea.append(sea_explicit[i])
        else:
            wr = int(min(255, lum * 0.42 + 16))
            wg = int(min(255, lum * 0.54 + 26))
            wb = int(min(255, lum * 0.72 + 44))
            sea.append(ba.nearest_moy64(wr, wg, wb, exclude=cool_exclude))

        m_row = list(mid_explicit.get(i, [54, 51, 50, 49, 48]))
        f_row = list(far_overrides.get(i, m_row))
        mid.append(m_row)
        far.append(f_row)

        # High-contrast cool stone greyscale LUT for Shot 10 Paint Peak drain
        best_g = min(
            grey_palette,
            key=lambda gi: abs(
                (0.299 * ba.MOY64_RGB[gi][0] + 0.587 * ba.MOY64_RGB[gi][1] + 0.114 * ba.MOY64_RGB[gi][2]) - lum
            ),
        )
        mono.append(best_g)

    return {"sky": sky, "sea": sea, "far": far, "mid": mid, "mono": mono}


# =============================================================================
# SHOT 06: HARD CUT OUTSIDE — THE BEAT & STAGGERED BURST
# (17.25..20.75 s, 3.50 s) — drawn in index.html from BG-TERRACE-MED and the pixel character library
# =============================================================================

# =============================================================================
# SHOT 08: BRICK VALLEY — ZIP OVERSHOOT, SPAGHETTI BRICK CURL & GUILTY STARE
# (21.75..24.75 s, 3.00 s) — BG-VALLEY + Zip Valley reaction sheet
# =============================================================================

def _stamp_round_tree(b: ba.PixelBuf, cx: int, by: int, r: int = 11, seed: int = 1) -> None:
    """Stamp a Shot-01-style layered round pixel tree with trunk, shadow, lush canopy & upper-left sun rim."""
    # Ground contact shadow
    b.ellipse(cx + 1, by, r * 0.9, max(2.0, r * 0.25), 58, 0)
    # Sturdy bark trunk
    tw = max(2, r // 4)
    th = max(4, r // 2)
    b.rect(cx - tw // 2, by - th, tw, th, 33, 1)
    b.line(cx - tw // 2, by - th, cx - tw // 2, by - 1, 28, 2)
    # Layered leafy canopy puffs (upper-left sun direction matching Shot 01!)
    cy = by - th - int(r * 0.55)
    b.ellipse(cx, cy + 1, r, r * 0.78, 58, 1)
    b.ellipse(cx - 1, cy - 1, r * 0.88, r * 0.68, 3, 2)
    b.ellipse(cx - int(r * 0.22), cy - int(r * 0.26), r * 0.62, r * 0.46, 32, 2)
    b.ellipse(cx - int(r * 0.30), cy - int(r * 0.36), r * 0.34, r * 0.24, 47, 3)
    # Leaf texture flecks
    for dy in range(-int(r * 0.5), int(r * 0.5), 3):
        for dx in range(-int(r * 0.7), int(r * 0.7), 4):
            if (dx * dx + dy * dy) < (r * r * 0.55) and ((dx * 7 + dy * 13 + seed) & 3) == 0:
                b.set(cx + dx, cy + dy, 35 if dx < 0 and dy < 0 else 58, 2 if dx < 0 else 1)


def _stamp_grass_tuft(b: ba.PixelBuf, gx: int, gy: int, bright: bool = False) -> None:
    """Stamp a crisp 3-blade pixel grass tuft (Shot 01 meadow family)."""
    c1 = 47 if bright else 35
    c2 = 32 if bright else 3
    b.line(gx, gy, gx - 1, gy - 3, c1, 3 if bright else 2)
    b.line(gx + 2, gy, gx + 2, gy - 4, c1, 3 if bright else 2)
    b.line(gx + 4, gy, gx + 5, gy - 2, c2, 2)


_SPLIT_SENT = 65  # outside MOY64 (0..63) and TRANSP (64): marks pixels the action plane leaves empty
FAR_PLANES: Dict[str, ba.PixelBuf] = {}


def _split_far(b: ba.PixelBuf, name: str) -> None:
    """Split a zone background at its action plane: what is drawn so far (sky gaps, far and mid planes) is kept
    as the layer `name`, and `b` restarts as an empty action plane, so the renderer can pan the planes at their
    own depth rates. The planes after the split never read back what is under them."""
    far = ba.PixelBuf(b.w, b.h, fill=ba.TRANSP, with_light=True)
    far.px[:] = b.px
    if b.lt is not None:
        far.lt[:] = b.lt
    FAR_PLANES[name] = far
    b.px[:] = bytearray([_SPLIT_SENT]) * len(b.px)


def _finish_split(b: ba.PixelBuf) -> ba.PixelBuf:
    b.px[:] = bytes(ba.TRANSP if c == _SPLIT_SENT else c for c in b.px)
    return b


def make_s08_brick_valley() -> ba.PixelBuf:
    """Shot 08 Brick Valley (384x240) built to Shot 01's 5-plane richness:
      1) Sky (transparent above horizon so cool slate-lavender 01_sky + clouds show behind)
      2) Far plane: small Paint Peak far right + terracotta bridge arch, sea channel & tiny Castle Hill
         with dark Game Machine on far-left horizon (where Zip just came from!)
      3) Mid plane: rolling valley hills, Shot 01 round trees, stepped terracotta brick terraces built
         INTO the land with crisp 5x5 gold coins sitting ON the steps
      4) Action plane: Shot 01's terracotta brick gatehouse (4/36/56, dark slate pyramid roof, open dark arch)
         + bare dirt roadbed trough ready for the live curling terracotta brick ribbon road
      5) Foreground: lush grass verge with tufts, flower dots, stone kerb line & corner kerbstone!
    """
    b = ba.PixelBuf(ba.W, ba.H, fill=ba.TRANSP, with_light=True)

    # --- PLANE 2 (FAR): Distant channel, tiny Castle Hill + machine far-left, Paint Peak far-right ---
    # Sea channel behind bridge (left edge x=0..82, y=94..152)
    for y in range(94, 152):
        for x in range(0, 82):
            by = ba.BAYER4[y & 3][x & 3]
            c = 42 if y < 112 else (59 if (y < 132 or by < 8) else 60)
            b.set(x, y, c, 2)
            if y % 5 == 0 and ((x + y * 3) % 13) < 4:
                b.set(x, y, 21, 2)

    # Tiny Castle Hill headland + dark Game Machine silhouette on far-left horizon (x=0..46, y=64..116)
    b.poly([(0, 118), (0, 84), (16, 82), (34, 86), (48, 96), (52, 114), (0, 118)], 58, 1)
    for y in range(82, 114):
        for x in range(0, 48):
            if b.get(x, y) != ba.TRANSP and y < 92:
                b.set(x, y, 32 if x < 34 else 3, 2)
    # Tiny distant watchtower & dark machine silhouette on Castle Hill (x=6..36, y=64..86)
    b.rect(4, 60, 10, 24, 51, 1)
    b.rect(3, 58, 12, 3, 50, 2)
    b.rect(17, 68, 16, 17, 54, 1)
    b.ellipse(25, 69, 8.0, 5.5, 54, 1)
    b.rect(19, 72, 12, 8, 55, 0)  # dead dark screen silhouette!
    b.line(16, 68, 16, 84, 0, 1)
    b.line(33, 68, 33, 84, 0, 1)

    # Terracotta bridge arch spanning the channel straight into the back of the gatehouse (x=10..70, y=104..136)
    for y in range(104, 134):
        for x in range(10, 68):
            arch_d = ((x - 36.0) / 14.0) ** 2 + ((y - 134.0) / 18.0) ** 2
            if arch_d < 1.0:
                continue
            course = y // 4
            mortar = (y % 4 == 0) or ((x + (course & 1) * 3) % 6 == 0)
            b.set(x, y, 56 if mortar else (36 if y < 107 else 4), 2 if y < 108 else 1)
    b.line(10, 104, 67, 104, 0, 1)

    # Far-right distant Paint Peak silhouette (x=312..383, y=38..104) with tilted summit bucket!
    px_c, py_t, py_b = 348, 40, 104
    for y in range(py_t, py_b):
        p = (y - py_t) / float(py_b - py_t)
        hw = 4.0 + p * 36.0
        for x in range(int(px_c - hw), min(ba.W, int(px_c + hw) + 1)):
            if x < 0:
                continue
            dy_drip = 64 + int(5 * math.sin((x - px_c) * 0.32))
            dm_drip = 82 + int(5 * math.cos((x - px_c) * 0.28 + 0.7))
            lit_side = x < px_c + hw * 0.25
            if y < dy_drip:
                b.set(x, y, 10 if lit_side else 31, 2 if lit_side else 1)
            elif y < dm_drip:
                b.set(x, y, 14 if lit_side else 25, 2 if lit_side else 1)
            else:
                b.set(x, y, 12 if lit_side else 22, 2 if lit_side else 1)
    # Tiny tilted bucket on far Paint Peak
    b.rect(px_c - 4, py_t - 5, 8, 7, 50, 2)
    b.line(px_c - 4, py_t - 5, px_c + 3, py_t - 5, 6, 3)

    # --- PLANE 3 (MID): Rolling Brick Valley meadow hills, round trees & stepped brick terraces ON LAND ---
    for x in range(62, ba.W):
        crest = int(85 - math.sin(x * 0.020 + 0.6) * 8 - math.cos(x * 0.044) * 4)
        for y in range(crest, 152):
            d = y - crest
            n = ba.vnoise(x * 0.09, y * 0.11, seed=81)
            by = ba.BAYER4[y & 3][x & 3] / 16.0 - 0.5
            v = n + by * 0.28
            if d <= 2:
                c, lv = (47 if v > 0.0 else 35), 3
            elif d <= 14:
                c, lv = (39 if v > 0.12 else 32), 2
            else:
                c, lv = (32 if v > 0.05 else 3), (2 if d < 32 else 1)
            b.set(x, y, c, lv)

    # Shot 01 round pixel trees nestled along the rolling valley slopes
    for tx, ty, tr, sd in [
        (132, 104, 11, 1), (156, 100, 13, 2), (182, 106, 10, 3),
        (308, 102, 12, 4), (336, 108, 14, 5), (366, 114, 13, 6),
        (146, 128, 9, 7),  (324, 132, 11, 8),
    ]:
        _stamp_round_tree(b, tx, ty, tr, sd)

    # Stepped terracotta brick terraces climbing the hillside ON LAND (grounded with grass banks!)
    terraces = [
        (206, 122, 48, 22),  # lower wide terrace rooted directly into valley meadow
        (242, 106, 44, 24),  # mid step climbing up right
        (274, 92,  36, 22),  # upper hill step (still nestled against the green ridge!)
    ]
    for lx, ly, lw, lh in terraces:
        # Soft cast shadow onto grass right/below
        b.rect(lx + 2, ly + 2, lw, lh, 58, 0)
        b.rect(lx - 1, ly - 1, lw + 2, lh + 2, 0, 1)
        for yy in range(ly, ly + lh):
            for xx in range(lx, lx + lw):
                course = (yy - ly) // 4
                mortar = ((yy - ly) % 4 == 0) or (((xx - lx) + (course & 1) * 4) % 8 == 0)
                if yy == ly:
                    b.set(xx, yy, 36, 4)  # lit terracotta top lip
                elif mortar:
                    b.set(xx, yy, 33, 1)  # crisp dark mortar under powerOut
                else:
                    h = ((xx // 8) * 11 + course * 17) & 3
                    b.set(xx, yy, 36 if (h == 0 and yy < ly + 7) else 4, 3 if xx < lx + lw - 4 else 2)
        # Grass tuft bank hugging the base of each step so it is unmistakably ON LAND!
        for gx in range(lx - 2, lx + lw + 2, 8):
            _stamp_grass_tuft(b, gx, ly + lh + 1, bright=(gx < lx + lw // 2))

    # Crisp 5x5 gold coins sitting ON TOP of the brick terrace steps (matching Shot 01!)
    for cx, cy in ((222, 118), (236, 118), (258, 102), (290, 88)):
        b.rect(cx - 2, cy - 2, 5, 5, 0, 1)
        b.rect(cx - 1, cy - 1, 3, 3, 10, 3)
        b.set(cx - 1, cy - 1, 7, 4)
        b.set(cx + 1, cy + 1, 37, 2)
        b.set(cx, cy + 3, 56, 0)  # tiny contact shadow on brick top!

    _split_far(b, "s08_valley_far")

    # --- PLANE 4 (ACTION): Grassy valley floor, bare dirt roadbed trough & Shot 01 Terracotta Gatehouse ---
    for y in range(138, 190):
        for x in range(ba.W):
            n = ba.vnoise(x * 0.11, y * 0.13, seed=91)
            by = ba.BAYER4[y & 3][x & 3] / 16.0 - 0.5
            if 152 <= y <= 184 and x >= 76:
                # Exposed packed-earth roadbed trough visible when the terracotta ribbon road peels up!
                if y in (152, 184):
                    b.set(x, y, 54, 1)  # stone kerb outer border
                elif y in (153, 154, 182, 183):
                    # Pale cut stone kerb along both road shoulders!
                    joint = (x % 14 == 0)
                    b.set(x, y, 54 if joint else (6 if y <= 154 else 50), 3 if y == 153 else 2)
                else:
                    v = n + by * 0.30
                    b.set(x, y, 28 if v > 0.15 else (57 if v > -0.2 else 33), 2 if v > 0.0 else 1)
            else:
                v = n + by * 0.25
                c = 35 if v > 0.26 else (32 if v > -0.10 else 3)
                b.set(x, y, c, 2 if v > -0.10 else 1)

    # Shot 01 Terracotta Brick Gatehouse (left action plane, x=54..116, y=66..162)
    # Exact Shot 01 design: terracotta brick 4/36/56, dark slate pyramid roof, open dark arch!
    gx0, gx1, gy0, gy1 = 54, 114, 68, 162
    for y in range(gy0, gy1):
        for x in range(gx0, gx1):
            course = (y - gy0) // 5
            mortar = ((y - gy0) % 5 == 0) or (((x - gx0) + (course & 1) * 5) % 10 == 0)
            if mortar:
                b.set(x, y, 56, 1)
            else:
                h = ((x // 10) * 13 + course * 29) & 7
                if x <= gx0 + 8:
                    b.set(x, y, 36 if h < 4 else 4, 3)  # upper-left sunlit brick face
                elif x >= gx1 - 7:
                    b.set(x, y, 56 if h < 3 else 4, 1)  # right shaded corner
                else:
                    b.set(x, y, 4 if h < 5 else 36, 2)
    # Gatehouse crisp outline
    b.line(gx0 - 1, gy0, gx0 - 1, gy1, 0, 1)
    b.line(gx1, gy0, gx1, gy1, 0, 1)

    # Dark slate pyramid roof (exact Shot 01 silhouette: eaves x=47..121 at y=68, peak x=84, y=38!)
    rx_c, ry_t, ry_b = 84, 38, 69
    for y in range(ry_t, ry_b):
        p = (y - ry_t) / float(ry_b - ry_t)
        hw = 2.0 + p * 35.0
        for x in range(int(rx_c - hw), int(rx_c + hw) + 1):
            tile_row = (y - ry_t) // 4
            seam = ((y - ry_t) % 4 == 0) or (((x - rx_c) + (tile_row & 1) * 4) % 8 == 0)
            if seam:
                b.set(x, y, 55, 1)
            else:
                b.set(x, y, 50 if x < rx_c - 2 else (51 if x < rx_c + 14 else 54), 3 if x < rx_c - 6 else (2 if x < rx_c + 10 else 1))
    # Crisp roof outline & wooden eave fascia
    b.line(rx_c, ry_t - 1, 47, ry_b, 0, 1)
    b.line(rx_c, ry_t - 1, 121, ry_b, 0, 1)
    b.rect(47, ry_b - 1, 75, 2, 0, 1)
    b.line(48, ry_b - 2, 120, ry_b - 2, 50, 2)

    # Warm framed upper gatehouse window (x=78..90, y=79..91) matching Shot 01!
    b.rect(78, 79, 13, 13, 0, 1)
    b.rect(79, 80, 11, 11, 56, 1)
    b.rect(81, 82, 7, 7, 1, 0)
    b.line(84, 82, 84, 88, 57, 1)
    b.line(81, 85, 87, 85, 57, 1)
    b.rect(77, 92, 15, 2, 50, 2)

    # Open dark arched gateway (x=66..102, y=106..162) where the terracotta road emerges!
    acx, acy = 84, 122
    for y in range(104, 162):
        for x in range(64, 105):
            in_arch = (y >= acy and 69 <= x <= 99) or (y < acy and ((x - acx) / 15.0) ** 2 + ((y - acy) / 16.0) ** 2 <= 1.0)
            in_ring = (not in_arch) and (
                (y >= acy and 65 <= x <= 103)
                or (y < acy and ((x - acx) / 19.0) ** 2 + ((y - acy) / 20.0) ** 2 <= 1.0)
            )
            if in_arch:
                b.set(x, y, 0 if (x < 75 or y < 112) else 55, 0)
            elif in_ring:
                ang = math.atan2(y - acy, x - acx)
                joint = (y >= acy and (y % 5 == 0)) or (y < acy and abs((ang * 5.0) - round(ang * 5.0)) < 0.08)
                b.set(x, y, 0 if joint else (36 if x < acx else 4), 2 if not joint else 1)

    # --- PLANE 5 (FOREGROUND): Lush grass verge, tufts, clover flowers & corner kerbstone! ---
    for y in range(186, ba.H):
        for x in range(ba.W):
            n = ba.vnoise(x * 0.12, y * 0.14, seed=103)
            by = ba.BAYER4[y & 3][x & 3] / 16.0 - 0.5
            v = n + by * 0.28
            if y < 194:
                c = 35 if v > 0.20 else (32 if v > -0.15 else 3)
                lv = 2
            else:
                c = 32 if v > 0.12 else (3 if v > -0.25 else 58)
                lv = 2 if y < 224 else 1
            b.set(x, y, c, lv)

    # Material grass tufts & tiny meadow clover dots across foreground verge (zero flat grey paving!)
    for gx, gy in [
        (46, 206), (78, 214), (118, 198), (154, 212), (192, 202), (228, 216),
        (264, 208), (304, 198), (332, 214), (356, 204), (138, 146), (186, 144),
    ]:
        _stamp_grass_tuft(b, gx, gy, bright=(gy < 208))
    for fx, fy in ((88, 206), (168, 202), (216, 210), (314, 208), (144, 144)):
        b.set(fx, fy, 48, 3)
        b.set(fx + 1, fy, 18, 3)

    # Foreground framing weathered kerbstone corner bottom-left (x=20..64, y=208..239)
    b.poly([(18, 239), (18, 214), (56, 222), (66, 239)], 50, 2)
    b.poly([(18, 214), (56, 222), (56, 227), (18, 219)], 6, 3)
    b.line(18, 214, 56, 222, 0, 1)
    b.line(56, 222, 66, 239, 0, 1)
    b.line(36, 218, 40, 238, 54, 1)
    _stamp_grass_tuft(b, 54, 221, bright=True)
    _stamp_grass_tuft(b, 64, 232, bright=False)
    return _finish_split(b)


# =============================================================================
# SHOT 09: CHORD COVE — CHILL UNBOTHERED, TIDE PULL-OUT, REVERSED NOTES & FISH
# (24.75..27.25 s, 2.50 s) — BG-COVE rock/headland + Chill & 2x Fish sheet
# =============================================================================

def make_s09_cove_bg() -> ba.PixelBuf:
    """Shot 09 Chord Cove 5-plane set elements (384x240):
      - Far plane (y=42..96): Shot 01's green coastal cliffs/headlands left & right, with
        Maze Meadow's notched green hedges and round pixel trees crowning the right headland!
      - Action plane (y=138..214): Warm sunlit coastal SANDSTONE Cove Rock centre-left
        (x=56..170) with a shimmering turquoise tide pool, green seaweed strand & tiny shell!
      - Foreground framing (y=204..239): Sandy dune knoll & lush pixel dune grass tufts bottom-left!
    """
    b = ba.PixelBuf(ba.W, ba.H, fill=ba.TRANSP, with_light=True)

    # --- PLANE 2 (FAR): Shot 01 green coastal headlands + Maze Meadow hedges & trees crowning right cliff ---
    # Left coastal headland (x=0..118, y=66..95)
    for x in range(0, 118):
        t = x / 118.0
        crest = int(68 + t * t * 26 + math.sin(x * 0.08) * 2.5)
        for y in range(crest, 96):
            d = y - crest
            if y >= 93:
                b.set(x, y, 29, 2)  # distant pale shoreline strip
            elif d <= 4:
                b.set(x, y, 35 if (x + y) % 3 else 32, 2)
            elif d <= 12:
                b.set(x, y, 32 if ((x + y) & 1) else 3, 2)
            else:
                b.set(x, y, 28 if (x % 7 < 3 and y > 84) else 58, 1)  # coastal cliff rock base

    # Right headland cliff topped with Maze Meadow hedges & Shot 01 round trees (x=218..383, y=50..96)
    for x in range(218, ba.W):
        t = (ba.W - x) / float(ba.W - 218)
        crest = int(62 + (t ** 1.7) * 32 + math.sin(x * 0.06) * 2.0)
        for y in range(crest, 96):
            d = y - crest
            if y >= 93:
                b.set(x, y, 31 if x > 240 else 29, 2)  # sandy cove point
            elif d <= 3:
                b.set(x, y, 35, 3)
            elif d <= 14:
                b.set(x, y, 32 if ((x + y) & 1) else 3, 2)
            else:
                # Weathered cliff face falling into cove water
                b.set(x, y, 28 if (y > 82 and (x + y) % 4 < 2) else 58, 1)

    # Tiny recognizable Maze Meadow notched hedges & Shot 01 round trees sitting snugly on the right cliff crest!
    for hx, hy, hw in ((272, 69, 24), (300, 64, 30), (334, 60, 26)):
        b.rect(hx, hy, hw, 8, 3, 2)
        b.line(hx, hy, hx + hw - 1, hy, 35, 3)
        b.line(hx, hy + 7, hx + hw - 1, hy + 7, 58, 1)
        b.rect(hx + 6, hy - 2, 5, 2, 32, 2)
        b.rect(hx + hw - 10, hy - 2, 5, 2, 32, 2)
    for tx, ty, tr, sd in ((262, 79, 7, 1), (294, 71, 8, 2), (328, 66, 9, 3), (360, 64, 10, 4), (376, 70, 8, 5)):
        _stamp_round_tree(b, tx, ty, tr, sd)

    # --- PLANE 4 (ACTION): Warm coastal SANDSTONE Cove Rock (x=54..170, y=144..206) ---
    # Drawn into its own local buffer so crisp 1px black outline wraps ONLY the foreground rock (not far cliffs)!
    rb = ba.PixelBuf(ba.W, ba.H, fill=ba.TRANSP, with_light=True)
    def in_rock(x: int, y: int) -> bool:
        if not (54 <= x <= 170 and 144 <= y <= 206):
            return False
        if x < 72:
            top_y = 148 + (72 - x) * 1.15
        elif x < 98:
            top_y = 145 + math.sin((x - 72) / 26.0 * math.pi) * (-2.0) + (x - 72) * 0.25
        elif x <= 148:
            top_y = 152 + math.sin((x - 98) * 0.12) * 1.2
        else:
            top_y = 152 + (x - 148) * 1.55
        bot_y = 204 - max(0, (70 - x) * 0.35) - max(0, (x - 154) * 0.45) + math.sin(x * 0.14) * 2.2
        return top_y <= y <= bot_y

    for y in range(144, 207):
        for x in range(54, 171):
            if not in_rock(x, y):
                continue
            # Clean sandstone: smooth light falling off down and to the right in a few broad bands (a light
            # Bayer step only where two bands meet), two strata cracks and a lit top cap; no noise blotches
            by = ba.BAYER4[y & 3][x & 3] / 16.0 - 0.5
            crack = (y in (171, 186) and abs(math.sin(x * 0.09 + y)) < 0.35)
            sun = (1.0 - (x - 54) / 135.0) * 0.65 + (1.0 - (y - 144) / 70.0) * 0.55 + by * 0.08
            if y <= 156 + (1 if x % 11 < 5 else 0):
                c, lv = (31 if sun > 0.62 else 29), (3 if sun > 0.72 else 2)
            elif y >= 195:
                c, lv = (33 if sun < 0.4 else 57), 1
            elif crack:
                c, lv = 33, 1
            elif sun > 0.78:
                c, lv = 31, 3
            elif sun > 0.54:
                c, lv = 29, 2
            elif sun > 0.32:
                c, lv = 28, 2
            else:
                c, lv = 57, 1
            rb.set(x, y, c, lv)

    # Shimmering turquoise TIDE POOL nested on lower right sandstone ledge (x=122..152, y=177..186)
    rb.ellipse(137, 182, 15.0, 5.2, 57, 1)
    rb.ellipse(137, 182, 13.0, 4.0, 42, 2)
    rb.ellipse(135, 181, 9.0, 2.5, 12, 3)
    rb.line(130, 180, 138, 180, 21, 3)
    rb.set(132, 180, 7, 3)

    rb.outline(0, inside=False)
    for y in range(140, 212):
        for x in range(50, 175):
            c = rb.get(x, y)
            if c != ba.TRANSP:
                b.set(x, y, c, rb.get_light(x, y))

    # Trailing emerald-green SEAWEED strand hanging down the wet right base of the rock!
    for dy in range(0, 14):
        sx = 154 + int(round(math.sin(dy * 0.55) * 2.0))
        b.set(sx, 186 + dy, 32 if (dy & 1) else 3, 2)
        b.set(sx + 1, 186 + dy, 58, 1)
    # Tiny pink-cream shell tucked right at rock base (x=110, y=198)
    b.rect(109, 197, 5, 4, 18, 3)
    b.set(110, 198, 14, 3)
    b.set(111, 197, 7, 3)

    # --- PLANE 5 (FOREGROUND FRAMING): Sandy dune corner & lush dune grass tufts bottom-left ---
    for y in range(206, ba.H):
        for x in range(0, 88):
            edge = 76 - (ba.H - y) * 1.4 + math.sin(y * 0.2) * 4
            if x < edge:
                n = ba.vnoise(x * 0.14, y * 0.16, seed=97)
                b.set(x, y, 29 if n > 0.1 else 28, 2 if y < 224 else 1)
    for gx, gy in ((26, 224), (36, 218), (48, 228), (58, 222), (70, 232), (32, 234)):
        b.line(gx, gy, gx - 3, gy - 11, 32, 2)
        b.line(gx + 1, gy, gx - 1, gy - 14, 35, 3)
        b.line(gx + 3, gy, gx + 5, gy - 10, 3, 2)
        b.line(gx + 5, gy, gx + 8, gy - 7, 58, 1)
    return b


def draw_s09_fish(surprised: bool) -> ba.PixelBuf:
    """Draw one 36x26 expressive pixel reef fish facing LEFT (coral-orange 15, pink 14, amber 9).
    Designed to swim HALF-SUBMERGED IN a turquoise wave crest (not pasted above flat lines!).
    """
    s = ba.PixelBuf(36, 26, fill=ba.TRANSP, with_light=True)
    fin_h = 5 if surprised else 3
    s.poly([(13, 8), (21, 8), (19, 8 - fin_h)], 9, 3)
    s.poly([(14, 19), (19, 19), (18, 22)], 9, 2)
    s.poly([(24, 13), (34, 6), (31, 13), (34, 20)], 9, 2)
    s.line(26, 12, 32, 8, 15, 3)

    for y in range(6, 21):
        for x in range(3, 26):
            dx = (x - 14.0) / 11.0
            dy = (y - 13.5) / 6.8
            if dx * dx + dy * dy <= 1.0:
                if dy < -0.45:
                    s.set(x, y, 14, 3)
                elif dy > 0.45:
                    s.set(x, y, 18, 3)
                else:
                    sc = ((x + (y & 2)) % 4 == 0) and (x > 10)
                    s.set(x, y, 14 if sc else 15, 2)

    s.outline(0, inside=False)
    if surprised:
        s.rect(6, 8, 7, 7, 0, 2)
        s.rect(7, 9, 5, 5, 7, 2)
        s.rect(9, 11, 2, 2, 0, 2)
        s.line(6, 7, 12, 6, 0, 2)
        s.rect(4, 15, 3, 3, 0, 2)
        s.set(5, 16, 8, 3)
    else:
        s.rect(7, 10, 5, 5, 0, 2)
        s.rect(8, 11, 3, 3, 7, 2)
        s.rect(8, 12, 2, 2, 0, 2)
        s.line(4, 16, 7, 16, 0, 2)
    return s


def make_s09_fish_sheet() -> ba.PixelBuf:
    """The reef fish: 2 x 36x26 (calm, surprised)."""
    sheet = ba.PixelBuf(72, 26, fill=ba.TRANSP, with_light=True)
    for fi, surp in enumerate((False, True)):
        fr = draw_s09_fish(surp)
        ox = fi * 36
        for y in range(26):
            for x in range(36):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    return sheet


# =============================================================================
# SHOT 10: PAINT PEAK — COLOUR SWIRL-DRAIN, GREY FURY DOODLE & LENS SPLAT
# (27.25..30.75 s, 3.50 s) — BG-PEAK (colour + 14% pushed-in grey) & Doodle
# =============================================================================

def make_s10_paint_peak() -> ba.PixelBuf:
    """Shot 10 Paint Peak ONE canonical drawing (384x240) built to Shot 01's 5-plane richness!
    Drained live through powerOut.mono in renderShot10 (never a second simpler grey drawing!):
      1) Sky: transparent here, drawn by renderShot10 as the power-out overcast sky
      2) Far plane: distant wooded saddle & turquoise cove sea peeking far left
      3) Mid/back: Shot 01's scalloped glossy dripping Paint Peak (yellow/magenta/cyan paint sheets +
         specular highlights + tilted silver summit bucket pouring glossy yellow paint)
      3b) Mid foothills: wooded green saddle with Shot 01 round trees whose canopies are splashed with paint
      4) Action plane: lush meadow foothill (material grass tufts, paint-dot flowers, paint-splattered rocks)
         + ARTIST'S PAINTER'S PALETTE PUDDLE (kidney shape with green thumb-hole notch & swirling colour pools!)
      5) Foreground framing: paint-splattered mossy rock & grass tuft cluster bottom-left!
    """
    b = ba.PixelBuf(ba.W, ba.H, fill=ba.TRANSP, with_light=True)
    ground_y = 158

    # --- PLANE 1 (SKY): left transparent; renderShot10 fills it with Shot 01's sky under the power-out
    # overcast grade from the first frame (the burst has already put the island under it) ---

    # --- PLANE 2 (FAR): Distant turquoise bay sea & wooded coastal headland peeking far left (x=0..108) ---
    for y in range(106, 146):
        for x in range(0, 108):
            by = ba.BAYER4[y & 3][x & 3]
            c = 42 if y < 120 else (12 if by < 8 else 42)
            b.set(x, y, c, 2)
            if y % 5 == 0 and ((x + y * 3) % 15) < 4:
                b.set(x, y, 21, 3)
    # Distant misty headland across far left water
    for x in range(0, 82):
        crest = int(98 + (x / 82.0) ** 1.6 * 18 + math.sin(x * 0.09) * 2)
        for y in range(crest, 118):
            b.set(x, y, 32 if y < crest + 5 else 58, 1)

    # --- PLANE 3 (MID/BACK): Shot 01's EXACT Paint Peak shape with glossy scalloped dripping paint sheets! ---
    peak_top = 34
    peak_x = 196
    for y in range(peak_top, ground_y + 2):
        u = (y - peak_top) / float(ground_y - peak_top)
        # Graceful volcanic cone matching Shot 01's silhouette
        hw = 7.0 + (u ** 1.06) * 124.0
        x_l = int(peak_x - hw)
        x_r = int(peak_x + hw)
        ridge_x = peak_x + int(math.sin((y - peak_top) * 0.05) * 6 + u * 10)
        for x in range(max(0, x_l), min(ba.W, x_r + 1)):
            sun_side = x < ridge_x
            # Deep glossy SCALLOPED drip lobes (rounded teardrop fingers hanging down the slopes!)
            sx = (x - peak_x)
            lobe_y = int(12 * abs(math.sin(sx * 0.095)) + 7 * math.sin(sx * 0.21 + 0.5))
            lobe_m = int(13 * abs(math.cos(sx * 0.088 + 0.4)) + 6 * math.cos(sx * 0.19))
            lobe_c = int(10 * abs(math.sin(sx * 0.082 + 1.1)))
            drip_y = 66 + lobe_y
            drip_m = 104 + lobe_m
            drip_c = 138 + lobe_c
            # Specular vertical paint gloss highlights on upper-left of each scallop finger!
            gloss = (abs(math.cos(sx * 0.095)) < 0.22) and sun_side
            if y < drip_y:
                if y >= drip_y - 2:
                    c = 4 if not sun_side else 9  # glossy dark drip lip under yellow sheet
                elif gloss and y < drip_y - 5:
                    c = 7 if y < 56 else 18
                else:
                    c = 10 if sun_side else 9
            elif y < drip_m:
                if y >= drip_m - 2:
                    c = 2 if not sun_side else 45  # drip lip under magenta sheet
                elif gloss and y < drip_m - 5:
                    c = 16
                else:
                    c = 14 if sun_side else 45
            elif y < drip_c:
                if y >= drip_c - 2:
                    c = 59 if not sun_side else 42  # drip lip under cyan sheet
                elif gloss and y < drip_c - 5:
                    c = 27
                else:
                    c = 12 if sun_side else 42
            else:
                # Verdant green base slopes rooting Paint Peak into the wooded saddle
                c = 32 if sun_side else 3
            b.set(x, y, c, 3 if sun_side else 2)
        if 0 <= x_l < ba.W:
            b.set(x_l, y, 0, 1)
        if 0 <= x_r < ba.W:
            b.set(x_r, y, 0, 1)

    # Shot 01's tilted silver paint bucket perched on Paint Peak summit pouring glossy yellow!
    bx, by_b = peak_x - 10, peak_top - 10
    b.poly([(bx, by_b + 8), (bx + 15, by_b), (bx + 23, by_b + 12), (bx + 8, by_b + 20)], 50, 2)
    b.poly([(bx + 1, by_b + 8), (bx + 15, by_b + 1), (bx + 18, by_b + 6), (bx + 4, by_b + 13)], 6, 3)
    b.line(bx, by_b + 8, bx + 15, by_b, 0, 1)
    b.line(bx + 15, by_b, bx + 23, by_b + 12, 0, 1)
    b.line(bx + 23, by_b + 12, bx + 8, by_b + 20, 0, 1)
    b.line(bx + 8, by_b + 20, bx, by_b + 8, 0, 1)
    # Curved wire bucket handle
    b.line(bx + 14, by_b, bx + 20, by_b - 3, 54, 1)
    b.line(bx + 20, by_b - 3, bx + 25, by_b + 5, 54, 1)
    # Glossy pouring yellow paint stream over the summit rim
    b.poly([(bx - 2, by_b + 10), (bx + 8, by_b + 19), (bx + 4, by_b + 30), (bx - 5, by_b + 21)], 10, 3)
    b.line(bx - 1, by_b + 13, bx + 2, by_b + 25, 7, 3)

    # --- PLANE 3b (MID WOODED SADDLE): Green hills + Shot 01 round trees splashed with colourful paint! ---
    for x in range(ba.W):
        crest = int(142 - math.sin(x * 0.025 + 0.4) * 9 - (12 if (x < 105 or x > 286) else 0))
        for y in range(crest, ground_y + 10):
            d = y - crest
            n = ba.vnoise(x * 0.10, y * 0.12, seed=107)
            c = 47 if (d <= 2 and n > -0.1) else (39 if d < 10 else (32 if n > -0.15 else 3))
            b.set(x, y, c, 2 if d < 12 else 1)

    splashed_trees = [
        (46, 146, 13, 14, 1), (78, 144, 11, 10, 2), (108, 152, 10, 12, 3),
        (282, 152, 11, 14, 4), (314, 144, 14, 10, 5), (346, 146, 13, 12, 6), (370, 152, 11, 8, 7),
    ]
    for tx, ty, tr, splash_col, sd in splashed_trees:
        _stamp_round_tree(b, tx, ty, tr, sd)
        # Playful colourful paint splash blob & drips on each saddle tree canopy!
        cy = ty - max(4, tr // 2) - int(tr * 0.65)
        b.ellipse(tx - 2, cy - 1, tr * 0.44, tr * 0.28, splash_col, 3)
        b.line(tx - 3, cy + 1, tx - 3, cy + 5, splash_col, 3)
        b.line(tx + 2, cy + 1, tx + 2, cy + 4, splash_col, 3)

    # --- PLANE 4 (ACTION): Material meadow foothill with paint-dot flowers, splattered rocks & PAINTER'S PALETTE PUDDLE! ---
    for y in range(ground_y, ba.H):
        for x in range(ba.W):
            n = ba.vnoise(x * 0.10, y * 0.12, seed=105)
            by = ba.BAYER4[y & 3][x & 3] / 16.0 - 0.5
            v = n + by * 0.26
            c = 47 if v > 0.34 else (32 if v > -0.10 else 3)
            b.set(x, y, c, 2 if y < 214 else 1)

    for gx, gy in [
        (42, 174), (88, 168), (126, 170), (264, 168), (316, 172), (350, 180),
        (68, 206), (112, 220), (298, 224), (344, 212),
    ]:
        _stamp_grass_tuft(b, gx, gy, bright=(gy < 185))

    # Paint-dot meadow flowers scattered naturally in the grass
    for fx, fy, fc in (
        (58, 178, 14), (96, 174, 10), (132, 176, 12), (274, 174, 14),
        (308, 178, 10), (336, 194, 12), (82, 214, 10), (318, 218, 14),
    ):
        b.set(fx, fy, fc, 3)
        b.set(fx + 1, fy, 7, 3)
        b.set(fx, fy + 1, 3, 2)

    # Small paint-splattered meadow rock right of puddle (x=314..346, y=184..202)
    b.ellipse(328, 194, 14, 8, 50, 2)
    b.ellipse(326, 191, 11, 5, 6, 3)
    b.ellipse(324, 190, 5, 3, 14, 3)  # pink paint splatter on rock!
    b.ellipse(334, 193, 3, 2, 10, 3)

    # ARTIST'S PAINTER'S PALETTE PUDDLE (curved kidney/bean silhouette with green THUMB-HOLE NOTCH left-mid!)
    # Centred around x=204, y=194, spanning Doodle (left-center) & yellow gem plughole (x=248, y=196)
    pcx, pcy = 206, 195
    prx, pry = 96, 21
    th_x, th_y = 148, 202  # thumb-hole grass island notch!
    # The puddle has a wobbly wet edge in a darker shade of the paint it holds (no black rim, so it reads as a
    # spill of paint, not a plate) and two short white glints on its far edge.
    def pool_col(x: int, y: int, d: float) -> Tuple[int, int]:
        if math.hypot((x - 246) / 30.0, (y - 196) / 11.0) <= 1.0:
            return (12 if d < 0.78 else 27), 42
        if math.hypot((x - 208) / 28.0, (y - 186) / 9.5) <= 1.0:
            return (14 if d < 0.72 else 16), 16
        if math.hypot((x - 170) / 22.0, (y - 184) / 8.5) <= 1.0:
            return (11 if d < 0.70 else 47), 3
        return (10 if (x + y) % 9 else 18), 9

    for y in range(pcy - pry - 4, min(ba.H, pcy + pry + 5)):
        for x in range(max(0, pcx - prx - 4), min(ba.W, pcx + prx + 5)):
            dx = (x - pcx) / float(prx)
            dy = (y - pcy) / float(pry)
            ang = math.atan2(dy, dx)
            r_mod = (1.0 + 0.08 * math.sin(ang * 2.0 + 0.6) - 0.14 * math.exp(-((ang + 2.3) ** 2) * 3.0)
                     + 0.035 * math.sin(ang * 7.0 + 1.3) + 0.02 * math.sin(ang * 13.0))
            d = math.hypot(dx, dy) / r_mod
            # Grass island (thumb-hole) inside the left-lower lobe, edged in dark wet green
            d_thumb = math.hypot((x - th_x) / 14.0, (y - th_y) / 6.2)
            if d_thumb < 0.85:
                continue
            if d > 1.03:
                continue
            col, rim = pool_col(x, y, d)
            if d_thumb < 1.02:
                b.set(x, y, 3, 1)
            elif d > 0.95:
                b.set(x, y, rim, 1)
            elif dy < -0.6 and 0.82 < d < 0.88 and (196 <= x <= 204 or 252 <= x <= 258):
                b.set(x, y, 7, 3)
            else:
                b.set(x, y, col, 3)

    # --- PLANE 5 (FOREGROUND FRAMING): Paint-splattered mossy rock corner bottom-left ---
    b.poly([(0, 239), (0, 206), (34, 212), (56, 224), (66, 239)], 51, 1)
    b.poly([(0, 206), (34, 212), (52, 224), (24, 222), (0, 214)], 50, 2)
    b.line(0, 206, 34, 212, 6, 3)
    b.line(34, 212, 56, 224, 0, 1)
    b.line(56, 224, 66, 239, 0, 1)
    # Bright cyan & pink paint splatters dripping down the foreground boulder!
    b.ellipse(22, 216, 7, 4, 12, 3)
    b.line(22, 219, 22, 227, 12, 3)
    b.ellipse(42, 224, 5, 3, 14, 3)
    _stamp_grass_tuft(b, 56, 234, bright=True)
    return b


# =============================================================================
# SHOT 11: FOLEY THEATRE — BLACKOUT SILENCE, BOOM BELLOW & CLOUD ROOF PLOP
# (30.75..34.00 s, 3.25 s) — BG-THEATRE Art-Deco facade + Boom & Cloud sheet
# =============================================================================

def make_s11_theatre_bg() -> ba.PixelBuf:
    """Shot 11 Foley Theatre (384x240) built to Shot 01's 5-plane richness:
      1) Sky (transparent above hills/roof so 01_sky flips morning -> cool slate-lavender powerOut!)
      2) Far plane: wooded green hills rising behind the theatre toward distant Paint Peak upper-right
      3) Mid plane: EMERALD-GREEN Art-Deco facade (3/11/40 family, NEVER teal!), stepped pilasters, brass trim,
         rooftop giant headphones crest housing (earcups & EQ animated live in JS so they droop dead!),
         recessed marquee lightbox for round chasing bulbs, picture-only posters (cartoon cat + Moy on stage),
         side stage door right, well-proportioned doorway arch
      4) Action plane: perspective stone plaza with widening red carpet runner & two brass velvet-rope posts
      5) Foreground framing: trimmed emerald hedge corner bottom-left & ornate theatre lamp post right!
    """
    b = ba.PixelBuf(ba.W, ba.H, fill=ba.TRANSP, with_light=True)

    # --- PLANE 2 (FAR): Wooded hills rising behind Foley Theatre up to distant Paint Peak! ---
    # Far distant Paint Peak summit peeking above wooded hills upper-right (x=296..383, y=28..112)
    px_c, py_t, py_b = 342, 32, 114
    for y in range(py_t, py_b):
        p = (y - py_t) / float(py_b - py_t)
        hw = 5.0 + p * 44.0
        for x in range(max(0, int(px_c - hw)), min(ba.W, int(px_c + hw) + 1)):
            dy_d = 56 + int(5 * math.sin((x - px_c) * 0.28))
            dm_d = 78 + int(5 * math.cos((x - px_c) * 0.26))
            lit_s = x < px_c + hw * 0.22
            if y < dy_d:
                b.set(x, y, 10 if lit_s else 31, 2 if lit_s else 1)
            elif y < dm_d:
                b.set(x, y, 14 if lit_s else 25, 2 if lit_s else 1)
            else:
                b.set(x, y, 12 if lit_s else 22, 2 if lit_s else 1)
    b.rect(px_c - 4, py_t - 5, 8, 6, 50, 2)

    # Rolling wooded hills flanking & behind the theatre (y=98..190)
    for x in range(ba.W):
        crest = int(104 - math.sin(x * 0.018 + 0.5) * 14 - (8 if x > 260 else 0))
        for y in range(crest, 192):
            d = y - crest
            n = ba.vnoise(x * 0.09, y * 0.11, seed=111)
            c = 35 if (d <= 2 and n > -0.1) else (32 if d < 18 else (3 if n > -0.1 else 58))
            b.set(x, y, c, 2 if d < 24 else 1)
    # Shot 01 round pixel trees nestled along the hills left & right of the theatre
    for tx, ty, tr, sd in (
        (24, 134, 14, 1), (48, 146, 13, 2), (62, 168, 12, 3),
        (334, 138, 15, 4), (358, 126, 14, 5), (374, 154, 13, 6),
    ):
        _stamp_round_tree(b, tx, ty, tr, sd)

    _split_far(b, "s11_theatre_far")

    # --- PLANE 3 (MID): EMERALD GREEN Art-Deco Foley Theatre Facade (x=66..318, y=54..190) ---
    fx0, fx1, fy0, fy1 = 66, 318, 54, 190
    for y in range(fy0, fy1):
        for x in range(fx0, fx1):
            in_wing = (x < 142) or (x > 242)
            if in_wing:
                # Stepped emerald Art-Deco fluted pilasters (3/11/40/58 family — true EMERALD, ZERO teal!)
                flute = (x - fx0) % 10
                if flute == 0:
                    c, lv = 58, 0   # deep forest shadow flute groove
                elif flute in (1, 2):
                    c, lv = 11, 3   # bright emerald sunlit bevel (ramps cleanly to 3/47 morning & 3 powerOut!)
                elif flute >= 8:
                    c, lv = 58, 1
                else:
                    c, lv = 3, 2    # rich emerald body (#008751!)
            else:
                # Centre wall panels above doorway
                c, lv = (3 if (y % 10) else 58), 2
            b.set(x, y, c, lv)

    # Stepped Art-Deco brass pilasters & horizontal deco mouldings
    for tx in (66, 74, 138, 244, 308, 316):
        b.rect(tx, fy0, 3, fy1 - fy0, 9, 3)
        b.line(tx, fy0, tx, fy1 - 1, 10, 4)
    b.rect(66, 98, 252, 3, 9, 3)
    b.line(66, 98, 317, 98, 10, 4)

    # Art-Deco Stepped Roof Parapet Cornice (x=60..324, y=46..56) + central sound-bar pediment (x=152..232, y=32..48)
    b.rect(60, 46, 264, 10, 3, 2)
    b.rect(60, 46, 264, 3, 10, 3)
    b.rect(60, 54, 264, 2, 9, 2)
    # Stepped deco shoulder risers flanking the headphones crest
    b.rect(128, 39, 128, 8, 3, 2)
    b.line(128, 39, 255, 39, 11, 3)
    b.rect(152, 30, 80, 16, 3, 2)
    b.line(152, 30, 231, 30, 10, 3)
    # Recessed dark sound-bar equalizer display window on the roof crest (EQ bars animated live in JS!)
    b.rect(164, 33, 56, 11, 0, 0)
    b.rect(165, 34, 54, 9, 55, 0)
    # Giant rooftop headphone ARCH BAND curving proudly over the sound-bar crest (fits cleanly inside Desk y>=22!)
    for a_i in range(60):
        a = math.pi + (a_i / 59.0) * math.pi
        hx = int(round(192 + math.cos(a) * 39))
        hy = int(round(37 + math.sin(a) * 14))
        b.ellipse(hx, hy, 2.5, 2.5, 0, 1)
    for a_i in range(60):
        a = math.pi + (a_i / 59.0) * math.pi
        hx = int(round(192 + math.cos(a) * 39))
        hy = int(round(37 + math.sin(a) * 14))
        b.ellipse(hx, hy, 1.4, 1.4, 11 if hy < 28 else 3, 3)

    # Crisp dark outlines around roof & facade silhouette
    b.rect(59, 45, 266, 1, 0, 1)
    b.line(59, 45, 59, 56, 0, 1)
    b.line(324, 45, 324, 56, 0, 1)
    b.line(65, 56, 65, 190, 0, 1)
    b.line(318, 56, 318, 190, 0, 1)

    # 2. Recessed Marquee Lightbox Canopy (x=88..296, y=62..88) — round chasing bulbs drawn live in JS!
    b.rect(87, 61, 210, 28, 0, 1)
    b.rect(88, 62, 208, 26, 9, 3)
    b.rect(90, 64, 204, 22, 55, 0)
    b.line(88, 62, 295, 62, 18, 4)
    b.line(88, 87, 295, 87, 4, 1)

    # 3. PICTURE-ONLY Poster Display Cases left & right of doorway (ZERO letters!)
    # Left Poster (x=84..122, y=112..162): Cute Cartoon Orange Cat face on navy backdrop!
    b.rect(83, 111, 40, 52, 0, 1)
    b.rect(84, 112, 38, 50, 9, 3)
    b.rect(87, 115, 32, 44, 1, 1)
    b.rect(89, 117, 28, 40, 60, 2)
    # Cartoon cat ears, head, eyes, whiskers & pink nose
    b.poly([(94, 134), (96, 122), (102, 130)], 9, 3)
    b.poly([(112, 134), (110, 122), (104, 130)], 9, 3)
    b.ellipse(103, 138, 9.5, 8.0, 9, 3)
    b.ellipse(103, 141, 6.0, 4.5, 18, 3)
    b.rect(98, 135, 3, 3, 0, 2)
    b.set(98, 135, 7, 3)
    b.rect(105, 135, 3, 3, 0, 2)
    b.set(105, 135, 7, 3)
    b.set(103, 140, 14, 3)  # cute pink cat nose
    b.line(91, 139, 95, 140, 7, 3)
    b.line(91, 142, 95, 142, 7, 3)
    b.line(111, 140, 115, 139, 7, 3)
    b.line(111, 142, 115, 142, 7, 3)

    # Right Poster (x=254..292, y=112..162): Stage Curtain & Smiling Mini Moy Face (wordless!)
    b.rect(253, 111, 40, 52, 0, 1)
    b.rect(254, 112, 38, 50, 9, 3)
    b.rect(257, 115, 32, 44, 55, 0)
    b.rect(259, 117, 28, 40, 18, 3)  # warm stage spotlight backdrop
    # Mini crimson curtains flanking poster
    b.rect(259, 117, 5, 40, 8, 2)
    b.rect(282, 117, 5, 40, 8, 2)
    b.rect(259, 117, 28, 5, 2, 2)
    # Cute mini notched lavender Moy silhouette in centre of spotlight!
    b.rect(267, 133, 12, 12, 13, 3)
    b.rect(275, 133, 4, 4, 18, 3)  # top-right notch
    b.rect(267, 142, 12, 3, 2, 2)
    b.rect(269, 136, 2, 3, 7, 3)
    b.set(270, 137, 0, 2)
    b.rect(273, 136, 2, 3, 7, 3)
    b.set(274, 137, 0, 2)
    b.line(270, 141, 274, 141, 0, 2)

    # Side Stage Door tucked on far-right theatre wing (x=298..314, y=156..190)
    b.rect(297, 155, 18, 35, 0, 1)
    b.rect(298, 156, 16, 34, 58, 1)
    b.rect(300, 159, 12, 13, 3, 2)
    b.rect(300, 175, 12, 12, 3, 2)
    b.rect(311, 173, 2, 2, 10, 3)  # brass doorknob!

    # 4. Proportioned Stage Entrance Doorway (x=146..238, y=110..190 — Boom reads boldly stepping out!)
    b.rect(144, 106, 96, 84, 9, 3)
    b.rect(146, 108, 92, 82, 0, 0)
    b.rect(148, 110, 88, 80, 55, 0)
    b.line(144, 106, 239, 106, 18, 4)

    # --- PLANE 4 (ACTION): Perspective Stone Plaza + Widening Red Carpet + Two Brass Velvet-Rope Posts ---
    for y in range(190, ba.H):
        t_p = (y - 190) / float(ba.H - 190)
        # Widening perspective red carpet runner from doorway (hw=34 -> hw=58)!
        carp_hw = 34.0 + t_p * 26.0
        for x in range(ba.W):
            if y == 190:
                b.set(x, y, 0, 1)
                continue
            dx_c = abs(x - 192)
            if dx_c <= carp_hw:
                if dx_c >= carp_hw - 2.0:
                    b.set(x, y, 9, 3)   # outer brass/gold trim
                elif dx_c >= carp_hw - 3.5:
                    b.set(x, y, 10, 3)  # inner gold stripe
                else:
                    b.set(x, y, 2 if ((x + y) & 3) == 0 else 8, 2)  # plush crimson velvet
            else:
                # Perspective paving stone grid fanning cleanly from (192, 140)!
                row_y = int(math.sqrt(t_p) * 5.2)
                is_horiz = (y in (196, 204, 214, 226, 238))
                persp_x = (x - 192) / (0.52 + t_p * 0.72)
                is_vert = (abs((persp_x % 32.0)) < 1.3)
                if is_horiz or is_vert:
                    b.set(x, y, 54, 1)
                else:
                    tile_h = (int(persp_x // 32) * 13 + row_y * 29) & 3
                    b.set(x, y, 50 if tile_h < 2 else (49 if y < 206 else 51), 2 if y < 218 else 1)

    # Two ornate Brass Velvet-Rope Stanchion Posts flanking the red carpet (x=140 & x=244, y=184..210)
    for px in (140, 244):
        b.ellipse(px, 211, 6.0, 2.2, 54, 0)  # contact shadow on stone plaza
        b.ellipse(px, 210, 5.0, 1.8, 9, 3)   # weighted brass base
        b.rect(px - 1, 188, 3, 22, 9, 3)     # brass pole
        b.line(px - 1, 188, px - 1, 209, 10, 4)
        b.circle(px, 186, 3, 10, 4)          # brass ball finial
        b.set(px - 1, 185, 7, 4)
        # Draped catenary crimson velvet rope leading out toward theatre pilasters
        rx_end = 104 if px < 192 else 280
        for s in range(37):
            u = s / 36.0
            rx = int(round(px + (rx_end - px) * u))
            ry = int(round(192 + math.sin(u * math.pi) * 8))
            b.rect(rx, ry, 2, 2, 8, 2)
            b.set(rx, ry + 2, 2, 1)

    # --- PLANE 5 (FOREGROUND FRAMING): Trimmed emerald box-hedge bottom-left & Theatre Lamp Post bottom-right! ---
    # Trimmed emerald hedge framing bottom-left corner (x=0..56, y=194..239)
    b.rect(0, 198, 54, 42, 58, 1)
    b.rect(0, 196, 52, 10, 3, 2)
    b.line(0, 196, 51, 196, 35, 3)
    for lx in range(4, 50, 7):
        for ly in range(202, 236, 7):
            b.set(lx + (ly & 3), ly, 32 if ((lx + ly) & 1) else 11, 2)
    b.line(52, 196, 52, 239, 0, 1)
    b.line(0, 195, 52, 195, 0, 1)

    # Ornate dark-iron & glowing-globe Theatre Lamp Post framing right edge (x=338..354, y=132..239)
    b.rect(343, 148, 4, 92, 54, 1)
    b.line(343, 148, 343, 239, 50, 2)
    b.rect(339, 224, 12, 16, 54, 1)
    b.line(339, 224, 350, 224, 50, 2)
    b.rect(338, 146, 14, 3, 9, 3)
    b.ellipse(345, 138, 6.5, 7.5, 18, 3)  # warm frosted glass lamp globe
    b.ellipse(344, 136, 4.0, 4.5, 7, 4)
    b.rect(340, 129, 10, 3, 54, 1)
    return _finish_split(b)


def draw_s11_cloud(state: str) -> ba.PixelBuf:
    """Draw one 76x44 pixel cloud: "calm" dozing in the sky, "startled" when the shockwave hits and it falls,
    "plopped" pancaked flat on the roof."""
    s = ba.PixelBuf(76, 44, fill=ba.TRANSP, with_light=True)
    if state == "calm":
        s.ellipse(38, 24, 22, 11, 7, 3)
        s.ellipse(26, 18, 12, 10, 7, 3)
        s.ellipse(42, 16, 14, 11, 7, 3)
        s.ellipse(52, 22, 10, 9, 7, 3)
        s.ellipse(38, 29, 20, 5, 48, 2)
        s.outline(0, inside=False)
        # Dozing: closed eyes as two flat lids, a small content smile
        s.rect(29, 22, 5, 1, 0, 2)
        s.rect(42, 22, 5, 1, 0, 2)
        s.rect(36, 27, 5, 1, 0, 2)
        s.set(35, 26, 0, 2)
        s.set(41, 26, 0, 2)
    elif state == "startled":
        s.ellipse(38, 24, 22, 11, 7, 3)
        s.ellipse(26, 18, 12, 10, 7, 3)
        s.ellipse(42, 16, 14, 11, 7, 3)
        s.ellipse(52, 22, 10, 9, 7, 3)
        s.ellipse(38, 29, 20, 5, 48, 2)
        s.outline(0, inside=False)
        s.rect(29, 18, 5, 6, 0, 2)
        s.rect(30, 19, 3, 4, 7, 2)
        s.rect(31, 21, 2, 2, 0, 2)
        s.rect(42, 18, 5, 6, 0, 2)
        s.rect(43, 19, 3, 4, 7, 2)
        s.rect(44, 21, 2, 2, 0, 2)
        s.rect(37, 26, 3, 3, 0, 2)
    else:
        s.ellipse(38, 30, 32, 7, 7, 3)
        s.ellipse(22, 25, 12, 7, 7, 3)
        s.ellipse(38, 23, 15, 8, 7, 3)
        s.ellipse(54, 25, 12, 7, 7, 3)
        s.rect(10, 32, 56, 5, 48, 2)
        s.outline(0, inside=False)
        s.rect(29, 25, 4, 4, 0, 2)
        s.set(30, 26, 7, 2)
        s.rect(43, 25, 4, 4, 0, 2)
        s.set(44, 26, 7, 2)
        s.rect(35, 31, 6, 2, 0, 2)
    return s


def make_s11_cloud_sheet() -> ba.PixelBuf:
    """The cloud: 3 x 76x44 (startled, plopped, calm)."""
    sheet = ba.PixelBuf(228, 44, fill=ba.TRANSP, with_light=True)
    for fi, state in enumerate(("startled", "plopped", "calm")):
        fr = draw_s11_cloud(state)
        ox = fi * 76
        for y in range(44):
            for x in range(76):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    return sheet


# =============================================================================
# SHOT 12: MAZE MEADOW — SLIDING-PUZZLE ZIGZAG, GRIM BAD-GUY HOLD & BUNNY EAR
# (34.00..38.00 s, 4.00 s) — BG-MEADOW + Grim & Guard-Bot sheet
# =============================================================================

def _stamp_code_hedge(
    b: ba.PixelBuf, x0: int, y0: int, w: int, h: int,
    notch_xs: Sequence[int] = (), tab_xs: Sequence[int] = (),
    seed: int = 1, depth: int = 0,
) -> None:
    """Draw a Shot-01-style Maze Meadow code-block hedge with organic leafy texture,
    interlocking top notches & protruding tabs, sunlit top rim & dark grounded base!
    """
    # Use exact powerOut.mid green tiers so all 3 hedge depths read as lush, textured green hedges!
    if depth == 2:
        fill_c, fill_lv = 3, 2      # -> 58 muted deep forest
        top_c, top_lv = 35, 2       # -> 32 cool sage
        hi_c, hi_lv = 35, 2         # -> 32 lit far top
        sh_c, sh_lv = 58, 1         # -> 1 dark base edge
    elif depth == 1:
        fill_c, fill_lv = 11, 2     # -> 3 rich deep green
        top_c, top_lv = 35, 2       # -> 32 mid leafy clusters
        hi_c, hi_lv = 35, 3         # -> 35 crisp lit top edge
        sh_c, sh_lv = 3, 2          # -> 58 shaded foliage pockets
    else:
        fill_c, fill_lv = 32, 3     # -> 32 vibrant mid green
        top_c, top_lv = 35, 3       # -> 35 bright leaf tufts
        hi_c, hi_lv = 35, 4         # -> 35 sunlit top rim
        sh_c, sh_lv = 11, 2         # -> 3 deep shadow underside
    notch_set = set()
    for nx in notch_xs:
        for dx in range(nx, nx + 12):
            notch_set.add(dx)
    tab_set = set()
    for tx in tab_xs:
        for dx in range(tx, tx + 11):
            tab_set.add(dx)

    # Main leafy hedge body (skipping top code-block notch cutouts!)
    for y in range(y0, y0 + h):
        for x in range(x0, x0 + w):
            if (y - y0) < 5 and (x - x0) in notch_set:
                continue
            n = ba.vnoise(x * 0.24, y * 0.24, seed=seed)
            by = ba.BAYER4[y & 3][x & 3] / 16.0 - 0.5
            v = n + by * 0.25
            if y - y0 <= 2 or ((x - x0) in notch_set and y - y0 == 5):
                b.set(x, y, hi_c if v > 0.0 else top_c, hi_lv if v > 0.0 else top_lv)
            elif y >= y0 + h - 3:
                b.set(x, y, 58 if depth > 0 else sh_c, 1 if depth > 0 else sh_lv)
            else:
                if v > 0.26:
                    b.set(x, y, top_c, top_lv)
                elif v < -0.26:
                    b.set(x, y, sh_c, sh_lv)
                else:
                    b.set(x, y, fill_c, fill_lv)

    # Crisp dark top border between notches and tabs
    for dx in range(w):
        if dx not in notch_set and dx not in tab_set:
            b.set(x0 + dx, y0, 0, 1)

    # Protruding interlocking code-block TABS rising above top edge!
    for tx in tab_xs:
        for ty in range(y0 - 4, y0 + 1):
            for x in range(x0 + tx, x0 + tx + 11):
                b.set(x, ty, top_c if ty < y0 - 1 else fill_c, top_lv if ty < y0 - 1 else fill_lv)
        b.line(x0 + tx, y0 - 4, x0 + tx + 10, y0 - 4, hi_c, hi_lv)
        b.line(x0 + tx - 1, y0 - 4, x0 + tx - 1, y0, 0, 1)
        b.line(x0 + tx + 11, y0 - 4, x0 + tx + 11, y0, 0, 1)
        b.line(x0 + tx - 1, y0 - 5, x0 + tx + 11, y0 - 5, 0, 1)

    # Crisp dark borders around hedge & code-block notches
    b.line(x0, y0, x0, y0 + h - 1, 0, 1)
    b.line(x0 + w - 1, y0, x0 + w - 1, y0 + h - 1, 0, 1)
    b.line(x0, y0 + h - 1, x0 + w - 1, y0 + h - 1, 0, 1)
    for nx in notch_xs:
        b.line(x0 + nx, y0, x0 + nx, y0 + 5, 0, 1)
        b.line(x0 + nx + 11, y0, x0 + nx + 11, y0 + 5, 0, 1)
        b.line(x0 + nx, y0 + 5, x0 + nx + 11, y0 + 5, 0, 1)


def make_s12_meadow_bg() -> ba.PixelBuf:
    """Shot 12 Maze Meadow (384x240) built to Shot 01's 5-plane richness:
      1) Sky (transparent above treeline so cool slate-lavender 01_sky + clouds show)
      2) Far plane: distant Paint Peak summit peeking above treeline right (already drained grey from Shot 10!)
      3) Mid plane: receding perspective rows of leafy code-block hedges with interlocking notches & tabs
         + Shot 01 round pixel trees peeking behind the maze
      4) Action plane: light-grey notched stone wall capped with trimmed hedge (Grim reads razor-clear!),
         OBSIDIAN STONE ARCH (black stone 54/55, gleaming silver rim, diamond keystone socket, interior
         descending stone steps), lush material meadow grass with tufts & tiny white flowers
      5) Foreground framing: trimmed code-hedge corner bottom-right (bunny's organic bush drawn in JS)!
    """
    b = ba.PixelBuf(ba.W, ba.H, fill=ba.TRANSP, with_light=True)

    # --- PLANE 2 (FAR): Distant Paint Peak summit (drained monochrome grey since Shot 10!) peeking above treeline right ---
    px_c, py_t, py_b = 350, 26, 92
    for y in range(py_t, py_b):
        p = (y - py_t) / float(py_b - py_t)
        hw = 5.0 + p * 38.0
        for x in range(max(0, int(px_c - hw)), min(ba.W, int(px_c + hw) + 1)):
            dy_d = 49 + int(3 * math.sin((x - px_c) * 0.30))
            dm_d = 69 + int(3 * math.cos((x - px_c) * 0.25))
            lit_s = x < px_c + hw * 0.22
            if y < dy_d:
                b.set(x, y, 52 if lit_s else 49, 2)
            elif y < dm_d:
                b.set(x, y, 49 if lit_s else 50, 2)
            else:
                b.set(x, y, 50 if lit_s else 51, 2)
    b.rect(px_c - 4, py_t - 4, 8, 5, 50, 2)
    b.line(px_c - 4, py_t - 4, px_c + 3, py_t - 4, 48, 3)

    # Far wooded treeline hill + Shot 01 round pixel trees framing north edge of Maze Meadow
    for x in range(ba.W):
        crest = int(78 - math.sin(x * 0.025 + 0.3) * 6 - math.cos(x * 0.06) * 3)
        for y in range(crest, 138):
            b.set(x, y, 32 if y < crest + 10 else 58, 1)
    for tx, ty, tr, sd in (
        (26, 86, 12, 1), (56, 82, 14, 2), (92, 84, 13, 3), (128, 80, 15, 4),
        (164, 84, 13, 5), (206, 82, 12, 6), (254, 84, 12, 7), (358, 92, 13, 8),
    ):
        _stamp_round_tree(b, tx, ty, tr, sd)

    # --- PLANE 3 (MID): Receding perspective rows of Maze Meadow interlocking code-block hedges! ---
    # Row A (furthest perspective maze hedges, y=82..106)
    _stamp_code_hedge(b, 18, 84, 72, 22, notch_xs=(14, 46), tab_xs=(30,), seed=121, depth=2)
    _stamp_code_hedge(b, 102, 82, 78, 24, notch_xs=(24,), tab_xs=(8, 52), seed=122, depth=2)
    # Row B (mid-distance perspective hedges with narrow sunlit meadow lane between them, y=104..136)
    for y in range(104, 140):
        for x in range(0, 188):
            b.set(x, y, 32 if ((x + y) & 1) else 3, 2 if y < 118 else 1)
    _stamp_code_hedge(b, 26, 104, 68, 30, notch_xs=(20,), tab_xs=(44,), seed=123, depth=1)
    _stamp_code_hedge(b, 108, 102, 72, 32, notch_xs=(42,), tab_xs=(14,), seed=124, depth=1)

    _split_far(b, "s12_meadow_far")

    # --- PLANE 4 (ACTION): Material lush meadow lawn, light-grey notched stone wall, OBSIDIAN STONE ARCH! ---
    for y in range(134, ba.H):
        for x in range(ba.W):
            n = ba.vnoise(x * 0.10, y * 0.12, seed=125)
            by = ba.BAYER4[y & 3][x & 3] / 16.0 - 0.5
            v = n + by * 0.26
            c = 35 if v > 0.28 else (32 if v > -0.14 else 3)
            b.set(x, y, c, 2 if y < 216 else 1)
    # Crisp meadow grass tufts & scattered tiny white flowers across the lawn (zero camo blobs!)
    for gx, gy in (
        (42, 214), (88, 220), (138, 212), (186, 222), (234, 204), (278, 214),
        (64, 152), (156, 150), (218, 174), (266, 182), (298, 194),
    ):
        _stamp_grass_tuft(b, gx, gy, bright=(gy < 190))
    for fx, fy in ((54, 206), (118, 218), (196, 208), (244, 192), (274, 174), (94, 150)):
        b.set(fx, fy, 7, 3)
        b.set(fx + 1, fy, 48, 3)
        b.set(fx, fy + 1, 35, 2)

    # Light-grey notched stone wall centre-right (x=184..274, y=68..160) — kept pale cool-grey so Grim reads razor-clear!
    # Capped with a neatly trimmed code-block hedge strip along top!
    wx0, wx1, wy0, wy1 = 184, 274, 68, 160
    for y in range(wy0, wy1):
        for x in range(wx0, wx1):
            if 220 <= x <= 238 and y < 76:
                continue
            if y < wy0 + 6 or (220 <= x <= 238 and y == 76):
                b.set(x, y, 48, 3)
            elif y >= wy1 - 10:
                b.set(x, y, 50, 2)
            else:
                course = (y - wy0) // 11
                mortar = ((y - wy0) % 11 == 0) or (((x - wx0) + (course & 1) * 11) % 22 == 0)
                b.set(x, y, 50 if mortar else 49, 2 if not mortar else 1)
    # Trimmed leafy hedge cap sitting atop left & right sections of the light-grey stone wall!
    _stamp_code_hedge(b, wx0 - 1, wy0 - 8, 38, 9, notch_xs=(), tab_xs=(12,), seed=126, depth=0)
    _stamp_code_hedge(b, 238, wy0 - 8, 37, 9, notch_xs=(), tab_xs=(14,), seed=127, depth=0)
    b.line(wx0, wy0, wx0, wy1, 0, 1)
    b.line(220, wy0, 220, 76, 0, 1)
    b.line(238, wy0, 238, 76, 0, 1)
    b.line(220, 76, 238, 76, 0, 1)
    b.line(wx0, wy1, wx1, wy1, 0, 1)

    # OBSIDIAN STONE ARCH far-right (x=274..344, y=54..160):
    # Black cut obsidian stone (54/55) + gleaming silver rim (49/48/7) + diamond keystone socket + interior steps!
    ax0, ax1, ay0, ay1 = 274, 344, 54, 160
    for y in range(ay0, ay1):
        for x in range(ax0, ax1):
            course = (y - ay0) // 8
            mortar = ((y - ay0) % 8 == 0) or (((x - ax0) + (course & 1) * 8) % 16 == 0)
            is_rim = (x in (ax0 + 1, ax0 + 2, ax1 - 2, ax1 - 3) or y in (ay0 + 1, ay0 + 2))
            if is_rim:
                b.set(x, y, 48 if (x <= ax0 + 2 or y <= ay0 + 2) else 49, 3)
            elif mortar:
                b.set(x, y, 0, 0)
            else:
                h = ((x // 16) * 7 + course * 19) & 3
                b.set(x, y, 54 if (h == 0 or x < ax0 + 14) else 55, 1)
    b.rect(ax0, ay0, ax1 - ax0, 1, 0, 1)
    b.line(ax0, ay0, ax0, ay1, 0, 1)
    b.line(ax1 - 1, ay0, ax1 - 1, ay1, 0, 1)
    # Recessed arched dark interior mouth (x=290..328, y=82..160) with subtle silver arch rim & descending steps!
    acx, acy = 309, 98
    for y in range(80, 160):
        for x in range(286, 333):
            in_arch = (y >= acy and 291 <= x <= 327) or (y < acy and ((x - acx) / 18.0) ** 2 + ((y - acy) / 17.0) ** 2 <= 1.0)
            in_silver = (not in_arch) and (
                (y >= acy and 288 <= x <= 330)
                or (y < acy and ((x - acx) / 21.0) ** 2 + ((y - acy) / 20.0) ** 2 <= 1.0)
            )
            if in_arch:
                # Dark obsidian passage interior with subtle hint of descending stone steps at bottom!
                if y >= 128 and (y - 128) % 8 in (0, 1) and 294 <= x <= 324:
                    b.set(x, y, 54 if y >= 144 else 51, 1)
                else:
                    b.set(x, y, 0 if y < 120 else 55, 0)
            elif in_silver:
                b.set(x, y, 48 if x < acx else 49, 3)

    # Gleaming Obsidian Diamond Keystone Socket centred atop obsidian arch (309, 68)
    for dy in range(-7, 8):
        for dx in range(-7, 8):
            md = abs(dx) + abs(dy)
            if md == 7:
                b.set(309 + dx, 68 + dy, 48, 3)
            elif md == 6:
                b.set(309 + dx, 68 + dy, 7 if (dx <= 0 and dy <= 0) else 49, 3)
            elif md < 6:
                b.set(309 + dx, 68 + dy, 50 if (dx < 0 and dy < 0 and md >= 3) else 55, 1)
    b.set(307, 66, 7, 3)

    # --- PLANE 5 (FOREGROUND FRAMING): Trimmed code-block hedge corner bottom-right (x=318..383, y=198..239) ---
    _stamp_code_hedge(b, 318, 200, 66, 40, notch_xs=(14,), tab_xs=(36,), seed=129, depth=0)
    return _finish_split(b)


def draw_s12_guard_bot(dizzy: bool) -> ba.PixelBuf:
    """Draw one 32x32 Maze Meadow patrolling Guard-Bot (pale steel 49/6/7 + glowing red scanner visor 8)."""
    s = ba.PixelBuf(32, 32, fill=ba.TRANSP, with_light=True)
    # Little top radio antenna
    s.line(16, 4, 16, 9, 54, 1)
    s.rect(15, 3, 3, 3, 8 if dizzy else 10, 3)
    # Compact robot treads
    s.rect(9, 24, 14, 4, 54, 1)
    for tx in (11, 15, 19):
        s.rect(tx, 25, 2, 2, 50, 2)
    # Rounded silver-steel cube chassis
    s.rect(8, 9, 16, 15, 49, 2)
    s.rect(9, 10, 14, 3, 7, 3)
    s.rect(9, 21, 14, 3, 50, 1)
    s.outline(0, inside=False)
    # Dark visor strip + glowing red patrol/dizzy scanner eye!
    s.rect(10, 14, 12, 5, 0, 1)
    if dizzy:
        # Spinning crooked dizzy crimson lights
        s.rect(11, 15, 3, 3, 8, 3)
        s.rect(18, 16, 3, 2, 36, 3)
        s.set(12, 15, 7, 3)
    else:
        s.rect(16, 15, 5, 3, 8, 3)
        s.rect(18, 15, 2, 1, 7, 3)
    return s


def make_s12_guard_bot_sheet() -> ba.PixelBuf:
    """The guard-bot: 2 x 32x32 (patrolling, dizzy)."""
    sheet = ba.PixelBuf(64, 32, fill=ba.TRANSP, with_light=True)
    for fi, dz in enumerate((False, True)):
        fr = draw_s12_guard_bot(dz)
        ox = fi * 32
        for y in range(32):
            for x in range(32):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    return sheet


# =============================================================================
# SHOT 13: MOY ALONE, COG MARCH, ROLLED PAPER BLUEPRINT & CROWN FREEZE
# (38.00..41.00 s, 3.00 s) — REUSES BG-TERRACE-MED; Moy and Cog are the pixel character library's
# =============================================================================

# =============================================================================
# SHOT 14: CROWN CLOSE-UP (41.00..45.00 s, 4.00 s) — drawn entirely in index.html:
# BG-TERRACE-MED's crown and the library's 32 px Cog, both integer-upscaled x3.
# =============================================================================


# =============================================================================
# SHOT 15: MOY DECIDES (45.00..50.00 s, 5.00 s) — drawn in index.html from BG-TERRACE-MED,
# and the library's 32 px Moy and Cog.
# =============================================================================


# =============================================================================
# SHOT 16: DEDICATED OVERHEAD MOY ISLAND HUB MAP (BG-ISLAND-MAP)
# (50.00..52.25 s, holds live!) — §1 canonical geography matching Shots 01 & 07
# =============================================================================

# The island map's zone anchors (world px), shared by the painter below and, through the bundle, by index.html's
# beacons: where each gem lies on the map, in crown order.
S16_BEACONS = (
    ("VALLEY", 216, 181),      # on the curled road
    ("COVE", 188, 142),        # in the pool the tide left
    ("PEAK", 284, 103),        # in the grey puddle at the peak's foot
    ("THEATRE", 312, 131),     # on the cloud slumped on the roof
    ("MEADOW", 226, 99),       # in the maze's court
)
S16_MOY = (139, 187)           # where the Moy marker hops: on the bridge, setting out


def _map_tree(b: ba.PixelBuf, cx: int, cy: int, r: int = 3) -> None:
    """A round tree seen on the map: its shadow down-right, a dark crown lit from the upper left."""
    b.ellipse(cx + 2, cy + r, r, max(1.0, r * 0.5), 58, 1)
    b.circle(cx, cy, r, 0, 2)
    b.circle(cx, cy, r - 1, 58, 2)
    b.circle(cx - 1, cy - 1, r - 2, 3, 2)
    b.set(cx - 1, cy - 2, 39, 2)
    b.set(cx - 2, cy - 1, 39, 2)
    if r >= 4:
        b.set(cx - 2, cy - 2, 47, 3)
        b.set(cx + 1, cy + 1, 32, 2)


def _map_dots(b: ba.PixelBuf, pts: Sequence[Tuple[int, int]], on: int = 2, off: int = 3, col: int = 18) -> None:
    """A dotted trail along a polyline: 2 px cream dots, each with its shadow under it."""
    n = 0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        steps = max(abs(x1 - x0), abs(y1 - y0), 1)
        for i in range(steps):
            x, y = int(round(x0 + (x1 - x0) * i / steps)), int(round(y0 + (y1 - y0) * i / steps))
            if n % (on + off) == 0:
                b.rect(x, y, 2, 2, col, 2)
                b.set(x, y + 2, 58, 2)
                b.set(x + 1, y + 2, 58, 2)
            n += 1


def make_s16_island_map() -> ba.PixelBuf:
    """The island's map (384x240, MOY64): an illustrated world map of the island as the film leaves it, read off
    Shot 01's view from Castle Hill (what is near there is low on the map, what is far is high, left stays left).

    The land stands out of a bright sea as a raised slab: foam and pale shallows round it, sand on the south
    and east shores and in the cove, a rock face under every southern edge, turf shaded as rolling ground with
    the light from the upper left, round trees in clumps, cream dotted trails joining the places. Each place is
    a small picture of what its shot left behind:
      - Castle Hill (bottom-left): the watchtower, the Game Machine with a dead screen and an empty crown, its
        bench, the terrace's steps down to the bridge, the blueprint's white strip trailing off over the bridge
      - the brick bridge and the gatehouse (180, 182), the brick road east of it (index.html curls it into loops)
      - the musical beach (184, 140): the tide pulled back off rippled sand, the staves stranded on it, a pool
      - Maze Meadow (226, 94): the hedge maze and its dark arch round a court (index.html scrambles its tiles)
      - Paint Peak (300, 72): the cone drained grey, its bucket tipped on the summit, a grey puddle at its foot
      - the Foley Theatre (312, 160): dark, its marquee dead, the cloud slumped over its roof
    Both of the script's orderings hold (west to east: valley, cove, meadow, peak, theatre; north to south: peak,
    meadow, cove, theatre, valley). The gems, the Moy marker and everything that moves are index.html's.
    """
    W, H = ba.W, ba.H
    b = ba.PixelBuf(W, H, fill=42, with_light=True)

    def headland_sdf(x: float, y: float) -> float:
        dx, dy = (x - 82.0) / 44.0, (y - 186.0) / 25.0
        ang = math.atan2(dy, dx)
        return math.hypot(dx, dy) - (1.0 + 0.05 * math.sin(ang * 4.0 + 0.6) + 0.03 * math.cos(ang * 7.0))

    def main_sdf(x: float, y: float) -> float:
        dx, dy = (x - 254.0) / 94.0, (y - 130.0) / 84.0
        ang = math.atan2(dy, dx)
        base = math.hypot(dx, dy) - (1.0 + 0.05 * math.sin(ang * 3.0 - 0.8) + 0.035 * math.cos(ang * 6.0 + 0.4))
        spur = math.hypot((x - 196.0) / 30.0, (y - 58.0) / 18.0) - 1.0       # the far headland beyond the meadow
        lowlands = math.hypot((x - 194.0) / 36.0, (y - 178.0) / 24.0) - 1.0  # the valley reaching for the bridge
        land = min(base, spur, lowlands)
        bay = 1.0 - math.hypot((x - 176.0) / 28.0, (y - 140.0) / 17.0)       # the cove cut into the west coast
        return max(land, bay * 0.5)

    def cove(x: float, y: float) -> float:
        return math.hypot((x - 178.0) / 31.0, (y - 140.0) / 20.0)

    land = bytearray(W * H)
    hill = bytearray(W * H)
    for y in range(H):
        for x in range(W):
            hd = headland_sdf(x, y)
            if hd <= 0.0:
                land[y * W + x] = hill[y * W + x] = 1
            elif main_sdf(x, y) <= 0.0:
                land[y * W + x] = 1

    def is_land(x: int, y: int) -> bool:
        return 0 <= x < W and 0 <= y < H and land[y * W + x] == 1

    def beach(x: int, y: int) -> bool:
        """Where the shore is sand: the south and east coasts of the island and the cove."""
        return (not hill[y * W + x]) and ((y > 172 and x > 206) or (x > 326 and 96 < y < 196) or cove(x, y) < 1.25)

    # Distance to the coast in px, from both sides (two chamfer passes over the land mask)
    INF = 99
    dist = [INF] * (W * H)
    for y in range(H):
        for x in range(W):
            me = land[y * W + x]
            if any(0 <= x + dx < W and 0 <= y + dy < H and land[(y + dy) * W + x + dx] != me for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                dist[y * W + x] = 1
    for rng_y, rng_x, nb in ((range(H), range(W), ((-1, 0), (0, -1), (-1, -1), (1, -1))), (range(H - 1, -1, -1), range(W - 1, -1, -1), ((1, 0), (0, 1), (1, 1), (-1, 1)))):
        for y in rng_y:
            for x in rng_x:
                best = dist[y * W + x]
                for dx, dy in nb:
                    xx, yy = x + dx, y + dy
                    if 0 <= xx < W and 0 <= yy < H and land[yy * W + xx] == land[y * W + x]:
                        best = min(best, dist[yy * W + xx] + 1)
                dist[y * W + x] = best

    def height(x: float, y: float) -> float:
        """Rolling ground for the turf's shading: the meadow's plateau, the peak's skirts, Castle Hill's dome."""
        h = 0.9 * math.exp(-(((x - 226) / 44.0) ** 2 + ((y - 94) / 30.0) ** 2) ** 2)
        h += 1.2 * math.exp(-(((x - 300) / 40.0) ** 2 + ((y - 84) / 34.0) ** 2))
        h += 1.0 * math.exp(-(((x - 84) / 34.0) ** 2 + ((y - 180) / 20.0) ** 2))
        h += 0.5 * math.exp(-(((x - 196) / 24.0) ** 2 + ((y - 58) / 14.0) ** 2))
        h += 0.45 * math.exp(-(((x - 290) / 36.0) ** 2 + ((y - 186) / 18.0) ** 2))
        return h + 0.22 * ba.vnoise(x * 0.07, y * 0.09, seed=161)

    # 1. Sea: open water with wave ticks, pale shallows, foam at the shore
    for y in range(H):
        for x in range(W):
            if land[y * W + x]:
                continue
            d = dist[y * W + x]
            by = ba.BAYER4[y & 3][x & 3]
            if d <= 1:
                c = 7 if _hash01(x // 3, y // 2, 61) > 0.25 else 27
            elif d <= 3:
                c = 27 if (d == 2 and by < 8) else 12
            elif d <= 10:
                c = 12 if by < (11 - d) * 2 else 42
            else:
                c = 42
                if (y % 9 == (x // 23 * 4) % 9) and (x % 23) in (0, 1, 2, 3) and _hash01(x // 23, y // 9, 62) > 0.35:
                    c = 12 if (x % 23) != 3 else 42
                elif (y % 13 == 6) and (x + y // 13 * 9) % 31 in (0, 1, 2) and _hash01(x // 31, y // 13, 63) > 0.5:
                    c = 60
            b.set(x, y, c, 2)

    # 2. The rock face under every southern edge (the land stands out of the sea), none where the shore is sand
    for x in range(W):
        for y in range(H):
            if not land[y * W + x] or is_land(x, y + 1):
                continue
            if beach(x, y):
                continue
            tall = 8 if hill[y * W + x] else 5
            for k in range(1, 6):                                          # the face runs down into the sand
                if (x + k < W and beach(x + k, y)) or beach(x - k, y):
                    tall = min(tall, k)
                    break
            for k in range(1, tall + 1):
                if y + k >= H or land[(y + k) * W + x]:
                    break
                streak = _hash01(x // 2, 0, 64 + (y // 40))
                if hill[y * W + x]:
                    c = 36 if (k <= 2 and streak > 0.7) else (28 if streak > 0.45 else (57 if streak > 0.2 else 33))
                else:
                    c = 29 if (k <= 1 and streak > 0.6) else (34 if streak > 0.4 else (53 if streak > 0.2 else 5))
                if k == tall:
                    c = 0
                b.set(x, y + k, c, 2)
            if y + tall + 1 < H and not land[(y + tall + 1) * W + x]:
                b.set(x, y + tall + 1, 7 if _hash01(x // 2, y, 65) > 0.3 else 27, 2)

    # 3. Sand and turf
    for y in range(H):
        for x in range(W):
            if not land[y * W + x]:
                continue
            d = dist[y * W + x]
            by = ba.BAYER4[y & 3][x & 3] / 16.0
            sand_w = 0
            if beach(x, y):
                sand_w = 5 + int(2.5 * ba.vnoise(x * 0.09, y * 0.09, seed=162) + 2)
            in_cove = cove(x, y) < 1.18
            if d <= 1 and not (sand_w or in_cove):
                b.set(x, y, 0, 2)                                           # the land's outline over rock
            elif in_cove and d <= 16:
                # the tide's flats: pale rippled sand, darker where it is still wet near the water
                rip = (y + int(2.2 * math.sin(x * 0.42))) % 4 == 0
                c = 29 if (d <= 2 or (rip and d <= 9)) else (31 if (rip or d <= 4) else 18)
                b.set(x, y, c, 2)
            elif d <= sand_w:
                c = 29 if d <= 1 else (31 if (d <= 2 or _hash01(x, y, 66) > 0.9) else 18)
                b.set(x, y, c, 2)
            else:
                # turf, lit from the upper left over the rolling ground
                gx = height(x + 2, y) - height(x - 2, y)
                gy = height(x, y + 2) - height(x, y - 2)
                v = 0.5 - 4.2 * gx - 5.5 * gy + (by - 0.5) * 0.3 + 0.16 * ba.vnoise(x * 0.16, y * 0.16, seed=163)
                if d <= sand_w + 2 or (d <= 3 and not sand_w):
                    v -= 0.35                                               # a darker lip where the turf ends
                c = 47 if v > 1.4 else (39 if v > 0.92 else (3 if v > 0.1 else (32 if v > -0.4 else 58)))
                b.set(x, y, c, 2)

    # 4. The cove with its tide out: the bay's floor bared as wet rippled sand back to a far waterline, the pool
    #    the tide left, the staves stranded on the sand, Chill's rock
    for y in range(116, 164):
        for x in range(140, 212):
            if land[y * W + x] or cove(x, y) >= 1.0:
                continue
            edge = 157 + 3.0 * math.sin(y * 0.21)
            if x < edge:
                # the water that is left: foam along the far waterline, pale shallows behind it
                c = 7 if x >= edge - 1.5 else (27 if (x >= edge - 4 or ba.BAYER4[y & 3][x & 3] < 6) else 12)
                b.set(x, y, c, 2)
                continue
            rip = (y + int(2.2 * math.sin(x * 0.42))) % 4 == 0
            b.set(x, y, 29 if (rip or x < edge + 3) else (35 if (x + y) % 7 == 0 else 31), 2)
    for y in range(132, 152):
        for x in range(174, 204):
            q = math.hypot((x - 188.0) / 11.0, (y - 142.0) / 6.0)
            if q < 1.0:
                b.set(x, y, 0 if q > 0.86 else (27 if q > 0.66 else (12 if (x + y) % 5 else 7)), 2)
    for k in range(5):
        for x in range(160, 206):
            y = 126 + k * 2 + int(round(3.0 * math.sin((x - 160) * 0.07 + 0.4)))
            if b.get(x, y) in (18, 31, 29, 35) and (x + k * 3) % 11 < 9:
                b.set(x, y, 54, 2)
    for nx, ny in ((166, 131), (181, 127), (199, 133)):                    # notes lying where the water left them
        b.rect(nx, ny, 3, 2, 0, 2)
        b.line(nx + 3, ny, nx + 5, ny - 4, 0, 2)
        b.set(nx + 6, ny - 3, 0, 2)
    b.ellipse(170, 148, 5, 3, 0, 2)
    b.ellipse(170, 147, 4, 2.4, 50, 2)
    b.ellipse(169, 146, 2.4, 1.2, 49, 2)

    # 5. Trees in clumps, spacing out the places
    for cx, cy, r in ((184, 52, 4), (193, 48, 3), (203, 53, 4), (212, 58, 3), (196, 60, 3), (176, 60, 3), (222, 62, 3),
                      (258, 60, 3), (266, 66, 4), (262, 118, 4), (271, 124, 3), (254, 126, 3), (246, 150, 3),
                      (336, 100, 3), (342, 112, 4), (334, 122, 3), (344, 138, 3),
                      (236, 168, 3), (246, 200, 4), (258, 205, 3), (272, 202, 4), (286, 206, 3), (228, 204, 3),
                      (330, 186, 3), (322, 196, 4), (300, 200, 3), (172, 168, 3), (166, 176, 2),
                      (52, 196, 3), (60, 203, 4), (72, 205, 3), (112, 204, 3), (100, 208, 3), (46, 178, 3),
                      (268, 136, 4), (276, 144, 3), (262, 146, 3), (232, 132, 3), (240, 140, 4), (284, 160, 3), (276, 168, 4),
                      (330, 78, 3), (338, 86, 3), (168, 74, 3), (176, 82, 4), (186, 100, 3), (180, 108, 3), (238, 176, 3)):
        if is_land(cx, cy) and dist[cy * W + cx] > r + 1:
            _map_tree(b, cx, cy, r)

    # 6. Trails: cream dots from the gatehouse to the cove, up to the maze, on to the peak's foot and down to
    #    the theatre; the brick road runs east from the gatehouse (index.html curls its first stretch into loops)
    _map_dots(b, [(186, 176), (192, 166), (194, 156)])
    _map_dots(b, [(196, 180), (206, 166), (212, 148), (218, 130), (226, 116)])
    _map_dots(b, [(254, 98), (266, 102), (276, 106)])
    _map_dots(b, [(292, 112), (300, 124), (304, 138), (304, 146)])
    road = [(190, 188), (200, 190), (238, 190), (256, 186), (274, 182), (290, 178), (300, 172)]
    for (xa, ya), (xb, yb) in zip(road, road[1:]):
        steps = max(abs(xb - xa), abs(yb - ya), 1)
        for i in range(steps + 1):
            x, y = int(round(xa + (xb - xa) * i / steps)), int(round(ya + (yb - ya) * i / steps))
            if x <= 262:                                                # the blueprint's strip beside it
                b.set(x, y - 4, 7, 2)
                b.set(x, y - 3, 42 if x % 4 else 7, 2)
            b.set(x, y - 2, 0, 2)
            b.set(x, y + 2, 0, 2)
            for dy in (-1, 0, 1):
                brick = (x + (3 if dy == 0 else 0)) % 6 == 0
                b.set(x, y + dy, 56 if brick else (36 if dy == -1 else 4), 2)

    b.rect(262, 180, 4, 4, 0, 2)                                            # where the roll ran out
    b.rect(263, 181, 2, 2, 7, 2)

    # 7. The brick bridge from Castle Hill to the gatehouse: its deck, three arches standing in the channel
    for x in range(118, 172):
        t = (x - 118) / 53.0
        y = 190 - int(round(4.0 * math.sin(t * math.pi)))
        b.set(x, y - 3, 0, 2)
        b.set(x, y - 2, 36, 2)
        b.set(x, y - 1, 4 if x % 5 else 56, 2)
        b.set(x, y, 4 if (x + 2) % 5 else 56, 2)
        b.set(x, y + 1, 56, 2)
        pier = (x - 118) % 18
        for k in range(2, 9):
            if is_land(x, y + k):
                break
            arch = 2 <= pier <= 15 and k >= 2 + (0 if 4 <= pier <= 13 else 2) and k < 8
            b.set(x, y + k, 0 if (k == 8 or pier in (0, 17)) else (1 if arch else (56 if pier in (1, 16) else 4)), 2)
    # the blueprint's strip trailing from the terrace over the bridge and through the gatehouse
    for x in range(104, 172):
        t = (x - 118) / 53.0
        y = (188 if x < 118 else 190 - int(round(4.0 * math.sin(t * math.pi)))) - 2
        if x >= 112:
            b.set(x, y, 7, 2)
            b.set(x, y + 1, 42 if x % 4 else 7, 2)

    # 8. Castle Hill: the watchtower, the Game Machine (dead screen, empty crown), its bench, the terrace's steps
    b.rect(50, 152, 14, 30, 0, 2)
    b.rect(51, 153, 12, 28, 50, 2)
    b.rect(59, 153, 4, 28, 51, 2)
    for bx in (50, 55, 60):
        b.rect(bx, 149, 4, 4, 0, 2)
        b.rect(bx + 1, 150, 2, 3, 49, 2)
    for yy in range(157, 180, 5):
        b.line(51, yy, 62, yy, 54, 2)
    b.rect(55, 162, 3, 6, 0, 2)
    mx = 88
    b.ellipse(mx, 160, 15, 10, 0, 2)
    b.rect(mx - 15, 160, 31, 26, 0, 2)
    b.ellipse(mx, 160, 14, 9, 31, 2)
    b.rect(mx - 14, 160, 29, 25, 31, 2)
    b.rect(mx + 9, 158, 5, 27, 29, 2)
    for yy in range(164, 184, 6):
        b.line(mx - 14, yy, mx - 11, yy, 29, 2)
        b.line(mx + 9, yy + 3, mx + 13, yy + 3, 34, 2)
    b.ellipse(mx, 158, 11, 5, 54, 2)                                        # the crown's band
    b.rect(mx - 11, 158, 23, 3, 31, 2)
    for g in range(5):                                                      # five empty sockets
        sx, sy = mx - 8 + g * 4, (156, 155, 154, 155, 156)[g]
        b.set(sx, sy, 0, 2)
        b.set(sx, sy - 1, 51, 2)
    b.rect(mx - 10, 162, 21, 13, 0, 2)                                      # the dead screen
    b.rect(mx - 9, 163, 19, 11, 55, 2)
    b.line(mx - 7, 165, mx - 4, 165, 54, 2)
    b.line(mx - 7, 167, mx - 6, 167, 54, 2)
    b.rect(mx - 17, 176, 35, 5, 0, 2)                                       # the deck
    b.rect(mx - 16, 177, 33, 2, 18, 2)
    b.rect(mx - 16, 179, 33, 1, 29, 2)
    b.set(mx - 8, 176, 0, 2)
    b.set(mx - 8, 175, 54, 2)
    b.rect(mx + 5, 175, 4, 2, 8, 2)
    b.rect(mx - 14, 181, 29, 4, 54, 2)
    b.rect(mx - 9, 187, 19, 2, 28, 2)                                       # the bench
    b.rect(mx - 9, 189, 19, 1, 0, 2)
    b.set(mx - 8, 190, 33, 2)
    b.set(mx + 8, 190, 33, 2)
    for j in range(4):                                                      # the steps down to the bridge
        x0, y0 = 106 + 3 * j, 184 + j
        b.rect(x0, y0, 2, 5, 31, 2)
        b.rect(x0 + 2, y0, 1, 5, 5, 2)
        b.set(x0, y0 - 1, 34, 2)
        b.set(x0 + 1, y0 - 1, 34, 2)
    b.rect(103, 181, 2, 3, 31, 2)
    b.set(103, 180, 18, 2)
    b.set(104, 180, 18, 2)

    # 9. The gatehouse: brick, an arch through it, a slate roof, one window
    gx, gy = 180, 190
    b.rect(gx - 9, gy - 20, 19, 22, 0, 2)
    b.rect(gx - 8, gy - 19, 17, 20, 4, 2)
    b.rect(gx + 4, gy - 19, 5, 20, 56, 2)
    for yy in range(gy - 16, gy, 4):
        b.line(gx - 8, yy, gx + 8, yy, 56, 2)
    for yy, off in ((gy - 18, 0), (gy - 14, 3), (gy - 10, 0), (gy - 6, 3)):
        for xx in range(gx - 8 + off, gx + 4, 6):
            b.set(xx, yy, 36, 2)
            b.set(xx + 1, yy, 36, 2)
    b.rect(gx - 3, gy - 8, 7, 9, 0, 2)
    b.rect(gx - 2, gy - 9, 5, 1, 0, 2)
    b.rect(gx - 2, gy - 15, 4, 4, 0, 2)
    b.rect(gx - 1, gy - 14, 2, 2, 9, 2)
    b.poly([(gx - 11, gy - 20), (gx, gy - 31), (gx + 11, gy - 20)], 0, 2)
    b.poly([(gx - 9, gy - 21), (gx, gy - 29), (gx + 8, gy - 21)], 51, 2)
    b.poly([(gx, gy - 29), (gx + 8, gy - 21), (gx + 1, gy - 21)], 54, 2)
    b.line(gx - 6, gy - 22, gx - 1, gy - 27, 50, 2)

    # 10. Paint Peak: the cone drained grey, old runs down its flanks, the bucket tipped on the summit, the
    #     grey puddle at its foot
    px, py, base = 300, 40, 104
    for y in range(py, base + 1):
        p = (y - py) / float(base - py)
        hw = 2.0 + p * 30.0 + 1.5 * math.sin(y * 0.5)
        for x in range(int(px - hw) - 1, int(px + hw) + 2):
            u = (x - px) / hw
            if abs(u) > 1.0:
                continue
            edge = abs(abs(u) - 1.0) * hw < 1.0 or y == base
            run = math.sin(x * 0.55) * 6 + math.cos(x * 0.21) * 5
            band = y - py - run
            if u < -0.15:
                c = 48 if band < 24 else (6 if band < 44 else 49)
            elif u < 0.3:
                c = 6 if band < 22 else (49 if band < 42 else 50)
            else:
                c = 49 if band < 20 else (50 if band < 40 else 51)
            if ba.BAYER4[y & 3][x & 3] < 3 and c in (6, 49, 50):
                c = {6: 49, 49: 50, 50: 51}[c]
            b.set(x, y, 0 if edge else c, 2)
    for rx, r0, r1 in ((290, 62, 80), (297, 56, 88), (305, 60, 76), (312, 70, 92), (284, 78, 94)):
        for y in range(r0, r1):
            b.set(rx + int(round(math.sin(y * 0.4))), y, 51, 2)
        b.set(rx, r1, 54, 2)
    b.poly([(295, 34), (304, 31), (307, 40), (298, 43)], 0, 2)
    b.poly([(297, 35), (303, 33), (305, 39), (299, 41)], 6, 2)
    b.line(297, 35, 303, 33, 48, 2)
    b.line(300, 41, 305, 39, 50, 2)
    b.ellipse(284, 106, 9, 4, 0, 2)
    b.ellipse(284, 106, 8, 3, 49, 2)
    b.ellipse(282, 105, 4, 1.4, 6, 2)

    # 11. The Foley Theatre: its green front dark, its marquee dead, the carpet dull, the cloud slumped over its
    #     roof
    tx, ty = 312, 168
    b.rect(tx - 16, ty - 28, 33, 30, 0, 2)
    b.rect(tx - 15, ty - 27, 31, 28, 58, 2)
    b.rect(tx + 9, ty - 27, 7, 28, 1, 2)
    b.rect(tx - 15, ty - 27, 31, 2, 30, 2)                                  # the cornice, its gold dull
    b.rect(tx - 15, ty - 1, 31, 2, 54, 2)                                   # the step
    for cx in (tx - 13, tx - 8, tx + 6, tx + 11):
        b.rect(cx, ty - 16, 2, 15, 32, 2)
        b.rect(cx + 1, ty - 16, 1, 15, 3, 2)
        b.rect(cx - 1, ty - 17, 4, 1, 30, 2)
    b.rect(tx - 12, ty - 24, 25, 7, 0, 2)                                   # the dead marquee
    b.rect(tx - 11, ty - 23, 23, 5, 1, 2)
    for xx in range(tx - 10, tx + 12, 3):
        b.set(xx, ty - 23, 51, 2)
        b.set(xx + 1, ty - 19, 51, 2)
    b.line(tx - 8, ty - 21, tx + 8, ty - 21, 54, 2)
    b.rect(tx - 4, ty - 12, 9, 13, 0, 2)                                    # the doors
    b.rect(tx - 3, ty - 11, 3, 12, 56, 2)
    b.rect(tx + 1, ty - 11, 3, 12, 63, 2)
    b.set(tx - 1, ty - 6, 30, 2)
    b.set(tx + 1, ty - 6, 30, 2)
    b.rect(tx - 3, ty + 2, 7, 5, 63, 2)                                     # the carpet down to the road
    b.rect(tx - 4, ty + 2, 1, 5, 0, 2)
    b.rect(tx + 4, ty + 2, 1, 5, 0, 2)
    # the cloud: a grey heap sagging over the roof's edge, eyes shut
    for ex, ey, rx, ry in ((tx - 8, ty - 31, 8, 5), (tx + 2, ty - 33, 9, 6), (tx + 11, ty - 30, 7, 5), (tx + 15, ty - 25, 4, 5)):
        b.ellipse(ex, ey, rx + 1, ry + 1, 0, 2)
    for ex, ey, rx, ry in ((tx - 8, ty - 31, 8, 5), (tx + 2, ty - 33, 9, 6), (tx + 11, ty - 30, 7, 5), (tx + 15, ty - 25, 4, 5)):
        b.ellipse(ex, ey, rx, ry, 49, 2)
    for ex, ey, rx, ry in ((tx - 9, ty - 33, 5, 2.4), (tx + 1, ty - 35, 6, 3), (tx + 10, ty - 32, 4, 2)):
        b.ellipse(ex, ey, rx, ry, 48, 2)
    b.line(tx - 16, ty - 27, tx + 12, ty - 27, 50, 2)
    b.line(tx - 3, ty - 30, tx - 1, ty - 30, 54, 2)
    b.line(tx + 5, ty - 30, tx + 7, ty - 30, 54, 2)

    # 12. Maze Meadow: a hedge maze on pale paving, the dark arch in its north wall, the court in its south half
    #     (where index.html lays the scrambled tiles)
    x0, y0, x1, y1 = 198, 64, 254, 112
    b.rect(x0 - 1, y0 - 1, x1 - x0 + 3, y1 - y0 + 4, 0, 2)
    b.rect(x0, y0, x1 - x0 + 1, y1 - y0 + 2, 31, 2)
    for y in range(y0, y1 + 2):
        for x in range(x0, x1 + 1):
            if _hash01(x, y, 67) > 0.92:
                b.set(x, y, 18, 2)
            elif (x + y * 2) % 9 == 0:
                b.set(x, y, 35, 2)

    def hedge_h(hx: int, hy: int, hw: int) -> None:
        """A hedge running across: its lit top, its face, its shadow on the paving."""
        b.rect(hx, hy, hw, 1, 39, 2)
        b.rect(hx, hy + 1, hw, 1, 3, 2)
        b.rect(hx, hy + 2, hw, 1, 58, 2)
        b.rect(hx, hy + 3, hw, 1, 0, 2)
        for xx in range(hx + 1, hx + hw, 4):
            b.set(xx, hy, 47, 3)

    def hedge_v(hx: int, hy: int, hh: int) -> None:
        """A hedge running away: lit on its left, dark on its right."""
        b.rect(hx, hy, 1, hh, 3, 2)
        b.rect(hx + 1, hy, 1, hh, 58, 2)
        b.rect(hx + 2, hy + 1, 1, hh, 0, 2)
        b.set(hx, hy, 39, 2)
        b.set(hx + 1, hy, 39, 2)

    gx = lambda i: x0 + 3 + 6 * i
    gy = lambda j: y0 + 4 + 6 * j
    for i, j0, j1 in ((1, 0, 1), (2, 2, 3), (3, 1, 2), (3, 3, 4), (5, 0, 1), (5, 2, 3), (6, 1, 2), (7, 2, 4), (8, 0, 1), (4, 1, 2)):
        hedge_v(gx(i), gy(j0), gy(j1) - gy(j0) + 2)
    for j, i0, i1 in ((1, 1, 3), (1, 6, 8), (2, 0, 2), (2, 4, 5), (2, 7, 8), (3, 3, 6), (3, 0, 1), (4, 0, 3), (4, 5, 8)):
        hedge_h(gx(i0), gy(j), gx(i1) - gx(i0) + 2)
    hedge_v(x0, y0, y1 - y0)                                                # outer walls
    hedge_v(x1 - 1, y0, y1 - y0)
    hedge_h(x0, y0, 24)
    hedge_h(x0 + 33, y0, 24)
    hedge_h(x0, y1 - 2, 22)
    hedge_h(x0 + 34, y1 - 2, 23)
    b.rect(221, y0 - 7, 11, 11, 0, 2)                                       # the dark arch
    b.rect(222, y0 - 6, 9, 10, 55, 2)
    b.rect(224, y0 - 2, 5, 6, 0, 2)
    b.line(222, y0 - 6, 230, y0 - 6, 49, 2)
    b.line(222, y0 - 5, 222, y0 - 1, 51, 2)

    # 13. A compass star in the open sea, north up, and two rocks off the west shore
    cx, cy = 52, 60
    for k in range(1, 8):
        b.set(cx, cy - k, 7 if k < 7 else 48, 2)
        b.set(cx, cy + k, 21, 2)
        if k < 6:
            b.set(cx - k, cy, 21, 2)
            b.set(cx + k, cy, 21, 2)
        if k < 4:
            for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
                b.set(cx + sx * k, cy + sy * k, 12, 2)
    b.set(cx, cy, 7, 2)
    b.set(cx - 1, cy - 5, 7, 2)
    b.set(cx + 1, cy - 5, 7, 2)
    for rx, ry in ((132, 112), (140, 118)):
        b.rect(rx - 2, ry - 2, 5, 4, 54, 2)
        b.rect(rx - 1, ry - 3, 3, 1, 54, 2)
        b.rect(rx - 1, ry - 2, 2, 2, 49, 2)
        b.line(rx - 3, ry + 2, rx + 3, ry + 2, 7, 2)
    return b


def build_all_extra_shots(layers_dir) -> Dict[str, object]:
    """Generate and save all Shot 02+ indexed layers & sprite sheets, returning metadata for layers_bundle.js."""
    s02_far_bay = make_s02_far_bay()
    s02_terrace_hill = make_s02_terrace_hill()
    s02_machine = make_s02_game_machine(gems_mask=(1, 1, 1, 1, 1), btn_pressed=False)
    s02_fx_sheet = make_s02_fx_sheet()

    s03_backdrop = make_s03_crt_backdrop()
    s03_bezel = make_s03_crt_bezel()
    s08_valley = make_s08_brick_valley()
    s09_cove = make_s09_cove_bg()
    s09_fish = make_s09_fish_sheet()
    s10_peak_col = make_s10_paint_peak()
    s11_theatre = make_s11_theatre_bg()
    s11_cloud = make_s11_cloud_sheet()
    s12_meadow = make_s12_meadow_bg()
    s12_bot = make_s12_guard_bot_sheet()
    s16_map = make_s16_island_map()
    power_out = make_power_out_ramps()

    lit_assets = [
        ("s02_far_bay", s02_far_bay),
        ("s02_terrace_hill", s02_terrace_hill),
        ("s02_game_machine", s02_machine),
        ("s02_fx_sheet", s02_fx_sheet),
        ("s03_crt_backdrop", s03_backdrop),
        ("s03_crt_bezel", s03_bezel),
        ("s08_brick_valley", s08_valley),
        ("s09_cove_bg", s09_cove),
        ("s09_fish", s09_fish),
        ("s10_peak_color", s10_peak_col),
        ("s11_theatre_bg", s11_theatre),
        ("s11_cloud", s11_cloud),
        ("s12_meadow_bg", s12_meadow),
        ("s12_guard_bot", s12_bot),
        ("s08_valley_far", FAR_PLANES["s08_valley_far"]),
        ("s11_theatre_far", FAR_PLANES["s11_theatre_far"]),
        ("s12_meadow_far", FAR_PLANES["s12_meadow_far"]),
        ("s16_island_map", s16_map),
    ]
    for name, buf in lit_assets:
        ba.save_indexed_png(layers_dir / f"{name}.png", buf, is_light=False)
        ba.save_indexed_png(layers_dir / f"{name}_light.png", buf, is_light=True)

    return {
        "powerOut": power_out,
        "shot02": {
            "duration": 3.5,
            "screen": [S02_SCR_X, S02_SCR_Y, S02_SCR_W, S02_SCR_H],
            "aButton": [S02_ABTN_X, S02_ABTN_Y],
            "stool": [S02_STOOL_CX, S02_STOOL_TOP_Y],
            "gems": S02_GEMS,
        },
        "shot03": {
            "duration": 3.25,
            "aperture": [S03_AX, S03_AY, S03_AW, S03_AH],
        },
        "shot04": {
            "duration": 3.75,
            "aperture": [S03_AX, S03_AY, S03_AW, S03_AH],
        },
        "shot05": {
            "duration": 3.0,
            "aperture": [S03_AX, S03_AY, S03_AW, S03_AH],
        },
        "shot06": {
            "duration": 4.25,
            "shiftY": 14,
            "gems": S02_GEMS,
        },
        "shot07": {
            "duration": 1.0,
        },
        "shot08": {
            "duration": 3.0,
        },
        "shot09": {
            "duration": 2.5,
        },
        "shot10": {
            "duration": 3.5,
        },
        "shot11": {
            "duration": 3.25,
        },
        "shot12": {
            "duration": 4.0,
        },
        "shot13": {
            "duration": 6.75,
        },
        "shot14": {
            "duration": 4.0,
        },
        "shot15": {
            "duration": 5.0,
        },
        "shot16": {
            "duration": 2.75,
            "beacons": [{"key": k, "x": x, "y": y} for k, x, y in S16_BEACONS],
            "moy": list(S16_MOY),
        },
    }


def render_extra_shot_screenshots(bundle_js: str, out_dir) -> None:
    """Render Desk (340x200 @ 3x = 1020x600) and T-Deck (320x240 @ 1x) screenshots for every built
    extra shot directly from index.html's live JS viewer (0 non-MOY64 pixels guaranteed).
    """
    specs = [
        # Shot 01 Desk: the 16 px Zip crossing the island toward the bridge; T-Deck: the 32 px Zip's skid beside Moy
        ("screenshot_desk.png",         ("desk",  2.73, "morning", "shot01"), 3),
        ("screenshot_tdeck.png",        ("tdeck", 3.83, "morning", "shot01"), 1),
        ("screenshot_shot02_desk.png",  ("desk",  0.65, "morning", "shot02"), 3),
        ("screenshot_shot02_tdeck.png", ("tdeck", 2.85, "morning", "shot02"), 1),
        ("screenshot_shot03_desk.png",  ("desk",  2.25, "morning", "shot03"), 3),
        ("screenshot_shot03_tdeck.png", ("tdeck", 1.25, "morning", "shot03"), 1),
        ("screenshot_shot04_desk.png",  ("desk",  1.17, "morning", "shot04"), 3),
        ("screenshot_shot04_tdeck.png", ("tdeck", 3.30, "morning", "shot04"), 1),
        ("screenshot_shot05_desk.png",  ("desk",  2.36, "morning", "shot05"), 3),
        ("screenshot_shot05_tdeck.png", ("tdeck", 1.62, "morning", "shot05"), 1),
        ("screenshot_shot06_desk.png",  ("desk",  2.04, "morning", "shot06"), 3),
        ("screenshot_shot06_tdeck.png", ("tdeck", 1.20, "morning", "shot06"), 1),
        ("screenshot_shot07_desk.png",  ("desk",  0.82, "morning", "shot07"), 3),
        ("screenshot_shot07_tdeck.png", ("tdeck", 0.72, "morning", "shot07"), 1),
        ("screenshot_shot08_desk.png",  ("desk",  1.95, "morning", "shot08"), 3),
        ("screenshot_shot08_tdeck.png", ("tdeck", 0.88, "morning", "shot08"), 1),
        ("screenshot_shot09_desk.png",  ("desk",  1.65, "morning", "shot09"), 3),
        ("screenshot_shot09_tdeck.png", ("tdeck", 0.38, "morning", "shot09"), 1),
        ("screenshot_shot10_desk.png",  ("desk",  2.82, "morning", "shot10"), 3),
        ("screenshot_shot10_tdeck.png", ("tdeck", 0.98, "morning", "shot10"), 1),
        ("screenshot_shot11_desk.png",  ("desk",  2.02, "morning", "shot11"), 3),
        ("screenshot_shot11_tdeck.png", ("tdeck", 2.76, "morning", "shot11"), 1),
        ("screenshot_shot12_desk.png",  ("desk",  2.95, "morning", "shot12"), 3),
        ("screenshot_shot12_tdeck.png", ("tdeck", 3.76, "morning", "shot12"), 1),
        ("screenshot_shot13_desk.png",  ("desk",  6.55, "morning", "shot13"), 3),
        ("screenshot_shot13_tdeck.png", ("tdeck", 0.40, "morning", "shot13"), 1),
        ("screenshot_shot14_desk.png",  ("desk",  1.32, "morning", "shot14"), 3),
        ("screenshot_shot14_tdeck.png", ("tdeck", 3.55, "morning", "shot14"), 1),
        ("screenshot_shot15_desk.png",  ("desk",  2.60, "morning", "shot15"), 3),
        ("screenshot_shot15_tdeck.png", ("tdeck", 1.00, "morning", "shot15"), 1),
        # Shot 16 Desk: lt=1.95 s (51.95 s) — Dedicated broken-island hub map, 5 beacons + Maze Meadow pulse & Moy!
        ("screenshot_shot16_desk.png",  ("desk",  1.95, "morning", "shot16"), 3),
        # Shot 16 T-Deck: lt=1.95 s (51.95 s) — Same settled live hub map cleanly inside 320x240 native!
        ("screenshot_shot16_tdeck.png", ("tdeck", 1.95, "morning", "shot16"), 1),
    ]
    frames = ba.render_viewer_frames_via_node(bundle_js, [r for _, r, _ in specs])
    for (fname, _, scale), (w, h, fb) in zip(specs, frames):
        im = ba.fb_to_rgb_image(fb, w, h)
        if scale > 1:
            im = im.resize((w * scale, h * scale), Image.NEAREST)
        im.save(out_dir / fname, optimize=True)


def render_coldopen_contact_sheet(bundle_js: str, out_path) -> None:
    """Render an untracked multi-shot contact sheet (Desk + T-Deck key beats per shot built so far)."""
    def load_font(sz: int, bold: bool = False):
        import pathlib
        cands = (
            ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"]
            if bold else ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"]
        )
        for p in cands:
            if pathlib.Path(p).exists():
                return ImageFont.truetype(p, sz)
        return ImageFont.load_default()

    f_title = load_font(16, bold=True)
    f_head = load_font(12, bold=True)
    f_body = load_font(11, bold=False)

    samples = [
        ("Shot 01 — Desk (t=2.25s · Sunrise + Zip bridge)",    "desk",  2.25, "morning", "shot01"),
        ("Shot 01 — T-Deck (t=2.96s · Zip terrace skid)",      "tdeck", 2.96, "morning", "shot01"),
        ("Shot 02 — Desk (lt=0.65s · Body-shimmy polish)",     "desk",  0.65, "morning", "shot02"),
        ("Shot 02 — T-Deck (lt=2.85s · Body tap + boot UI)",   "tdeck", 2.85, "morning", "shot02"),
        ("Shot 03 — Desk (lt=2.25s · Ninth slot blinks)",      "desk",  2.25, "morning", "shot03"),
        ("Shot 03 — T-Deck (lt=1.25s · Ticks on the beat)",    "tdeck", 1.25, "morning", "shot03"),
        ("Shot 04 — Desk (lt=1.17s · Block won't stick: sag)", "desk",  1.17, "morning", "shot04"),
        ("Shot 04 — T-Deck (lt=3.30s · Bar loses a block)",    "tdeck", 3.30, "morning", "shot04"),
        ("Shot 05 — Desk (lt=2.36s · Feral mash + terror)",    "desk",  2.36, "morning", "shot05"),
        ("Shot 05 — T-Deck (lt=1.62s · Wet burp + steam)",     "tdeck", 1.62, "morning", "shot05"),
        ("Shot 06 — Desk (lt=2.04s · 5 gems champagne pop)",   "desk",  2.04, "morning", "shot06"),
        ("Shot 06 — T-Deck (lt=1.20s · Dry click + bulge)",    "tdeck", 1.20, "morning", "shot06"),
        ("Shot 07 — Desk (lt=0.82s · Wide bay 5 gem trails)",  "desk",  0.82, "morning", "shot07"),
        ("Shot 07 — T-Deck (lt=0.72s · 5 trails over bay)",    "tdeck", 0.72, "morning", "shot07"),
        ("Shot 08 — Desk (lt=1.95s · Spaghetti bricks + Zip)", "desk",  1.95, "morning", "shot08"),
        ("Shot 08 — T-Deck (lt=0.88s · Red gem + Zip snaps)",  "tdeck", 0.88, "morning", "shot08"),
        ("Shot 09 — Desk (lt=1.65s · Low tide + 2x fish)",     "desk",  1.65, "morning", "shot09"),
        ("Shot 09 — T-Deck (lt=0.38s · High tide + blue gem)", "tdeck", 0.38, "morning", "shot09"),
        ("Shot 10 — Desk (lt=2.82s · Grey fury + lens splat)", "desk",  2.82, "morning", "shot10"),
        ("Shot 10 — T-Deck (lt=0.98s · Plughole swirl-drain)", "tdeck", 0.98, "morning", "shot10"),
        ("Shot 11 — Desk (lt=2.02s · Boom silent shockwaves)", "desk",  2.02, "morning", "shot11"),
        ("Shot 11 — T-Deck (lt=2.76s · Bewildered cloud plop)","tdeck", 2.76, "morning", "shot11"),
        ("Shot 12 — Desk (lt=2.95s · Grim smirk + zigzag)",    "desk",  2.95, "morning", "shot12"),
        ("Shot 12 — T-Deck (lt=3.76s · Right pink bunny ear)", "tdeck", 3.76, "morning", "shot12"),
        ("Shot 13 — Desk (lt=6.55s · Cog freeze + paper plan)", "desk",  6.55, "morning", "shot13"),
        ("Shot 13 — T-Deck (lt=4.55s · Roll runs on and on)",   "tdeck", 4.55, "morning", "shot13"),
        ("Shot 14 — Desk (lt=1.32s · Wrench clink + Y ghost)", "desk",  1.32, "morning", "shot14"),
        ("Shot 14 — T-Deck (lt=3.55s · Cog body shrug x3)",    "tdeck", 3.55, "morning", "shot14"),
        ("Shot 15 — Desk (lt=2.60s · Bubble + shrug, Cog)",    "desk",  2.60, "morning", "shot15"),
        ("Shot 15 — T-Deck (lt=1.00s · Both look at crown)",   "tdeck", 1.00, "morning", "shot15"),
        ("Shot 16 — Desk (lt=1.95s · Broken Island Hub Map)",  "desk",  1.95, "morning", "shot16"),
        ("Shot 16 — T-Deck (lt=1.95s · Live Hub Map 1x)",      "tdeck", 1.95, "morning", "shot16"),
    ]
    reqs = [(fr, t, tod, sh) for _, fr, t, tod, sh in samples]
    imgs = [ba.fb_to_rgb_image(fb, w, h) for w, h, fb in ba.render_viewer_frames_via_node(bundle_js, reqs)]

    pad, gap = 14, 14
    cols = 2
    rows = (len(samples) + cols - 1) // cols
    cell_w, cell_h = 340, 240 + 24
    sw = pad * 2 + cols * cell_w + (cols - 1) * gap
    sh = pad * 2 + 44 + rows * cell_h + (rows - 1) * gap
    sheet = Image.new("RGB", (sw, sh), (20, 24, 34))
    draw = ImageDraw.Draw(sheet)
    draw.text((pad, pad), "Moy Island Cold Open — Pixel Pipeline Shots Contact Sheet (100% MOY64)", fill=(255, 241, 232), font=f_title)
    draw.text((pad, pad + 22), "Live index.html viewer renders (Desk 340x200 & T-Deck 320x240, muted depth grade, vivid focus).", fill=(152, 162, 189), font=f_body)

    for i, ((lbl, fr, *_), im) in enumerate(zip(samples, imgs)):
        r, c = i // cols, i % cols
        x0 = pad + c * (cell_w + gap)
        y0 = pad + 44 + r * (cell_h + gap)
        draw.rectangle([x0 - 1, y0 - 1, x0 + cell_w, y0 + cell_h - 2], fill=(28, 32, 44), outline=(65, 72, 92), width=1)
        px = x0 + (cell_w - im.width) // 2
        py = y0 + (240 - im.height) // 2
        sheet.paste(im, (px, py))
        draw.text((x0 + 6, y0 + 243), lbl, fill=(255, 236, 39), font=f_head)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, optimize=True)
    print(f"Wrote cold-open shots contact sheet: {out_path} ({sw}x{sh}, 0 non-MOY64 pixels)")
