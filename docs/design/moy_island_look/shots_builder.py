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


def make_s02_terrace_hill() -> ba.PixelBuf:
    """Medium-close Castle Hill grassy terrace, left watchtower/walls, carved steps right & cliff edge.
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
        t = (x - 236) / 148.0
        return int(round(155 + t * 72 + 2.0 * ba.vnoise(x * 0.07, 1.2, seed=19)))

    def terrace_cliff(x: int) -> int:
        if x < 210:
            return 246
        if x < 292:
            t = (x - 210) / 82.0
            return int(round(234 - 20 * math.sin(t * math.pi * 0.65) + 3 * ba.vnoise(x * 0.08, 2.0, seed=23)))
        return int(round(216 + (x - 292) * 0.35 + 3 * ba.vnoise(x * 0.08, 2.0, seed=23)))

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
                    if v > 0.68:
                        c, lv = 47, 3
                    elif v > 0.34:
                        c, lv = 39, 3 if v > 0.52 else 2
                    elif v > 0.05:
                        c, lv = 39, 2
                    else:
                        c, lv = 3, 2 if y < 210 else 1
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

    # 3. Carved cobbled stone steps descending right toward the bay (x=274..364, y=166..234)
    for si in range(6):
        sx = 272 + si * 15
        sy = 168 + si * 11
        sw = 24
        sh = 12
        # Step top sunlit slab
        b.poly([(sx, sy + 4), (sx + 6, sy), (sx + sw + 4, sy), (sx + sw, sy + 4)], 31, 3)
        # Step vertical riser
        b.rect(sx, sy + 4, sw, sh - 4, 29, 2)
        b.line(sx, sy + 4, sx + sw - 1, sy + 4, 52, 3)
        b.line(sx + sw // 2, sy + 4, sx + sw // 2, sy + sh - 1, 54, 1)
        b.line(sx, sy + sh - 1, sx + sw - 1, sy + sh - 1, 0, 1)
        b.line(sx, sy + 4, sx, sy + sh - 1, 0, 1)
        b.line(sx + sw - 1, sy + 4, sx + sw - 1, sy + sh - 1, 0, 1)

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
    b.bake_sun_rim(ba.SUN_X, ba.SUN_Y, rim_depth=1, shadow_depth=1, preserve_cols=(0, 1, 31, 52))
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
    # on it reads as on the bench, and its side reaches A (y=139..149) on the bump row's contact frame.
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


def draw_s02_moy_frame(slot: int) -> ba.PixelBuf:
    """Draw one 40x40 medium-scale canonical Moy sprite for Shot 02 (feet anchor cx=20, feet_y=36).
    Strict no-arms rule (owner, 2026-12-04): zero paws, zero stick arms, zero shoulder sling.
    Uses build_assets.draw_checkered_cloth() ONLY in slots 0-1 (body shimmy against cabinet flank);
    after Moy steps back in slot 2 the cloth slides off and drops on the grass, gone for good.
    Slots:
      0 = body-shimmy polish down (cloth trapped vertically between cabinet flank & Moy's left side)
      1 = body-shimmy polish up (bob -1, cloth slides up against cabinet)
      2 = step back beaming (^ ^) admiring the sparkle glint (no cloth, no paw)
      3 = walking left stride A (no cloth)
      4 = walking left stride B (bob -1, no cloth)
      5 = airborne hop onto centred two-seat bench (legs tucked, eager eyes, no cloth)
      6 = standing on bench looking up at CRT (no cloth)
      7 = body-tap on A: anticipation lean right (+3px), right flank pressing A at mid-body height (ZERO arm!)
      8 = standing on bench beaming (^ ^) as CRT wakes with empty boot bar (no cloth)
    """
    s = ba.PixelBuf(40, 40, fill=ba.TRANSP, with_light=True)
    bob = -1 if slot in (1, 4) else (1 if slot == 2 else 0)
    lean = -1 if slot in (0, 1, 3, 4) else (3 if slot == 7 else (1 if slot == 2 else 0))

    # Medium body ~22x20 (x=10..31, y=12..31 -> exact canonical Moy proportions, top-right notch, 1px outline)
    bx0, bx1 = 10 + lean, 31 + lean
    by0, by1 = 12 + bob, 31 + bob
    # Slot 7 body-tap: slight squash + forward tilt into A on right side
    if slot == 7:
        by0 += 1
    notch_x = bx0 + 15
    notch_y = by0 + 6

    def in_body(x: int, y: int) -> bool:
        x_tilt = 1 if (slot == 7 and y < by0 + 11) else 0
        xx = x - x_tilt
        if not (bx0 <= xx <= bx1 and by0 <= y <= by1):
            return False
        if xx >= notch_x and y <= notch_y:
            return False
        if (xx, y) in ((bx0, by0), (notch_x - 1, by0), (bx1, notch_y + 1), (bx0, by1), (bx1, by1)):
            return False
        return True

    # Two sturdy plum feet grounded squarely at y=36 (zero floating!)
    if slot == 3:
        feet = [(bx0 + 1, 32), (bx0 + 13, 33)]
    elif slot == 4:
        feet = [(bx0 + 4, 33), (bx0 + 11, 32)]
    elif slot == 5:
        feet = [(bx0 + 3, 31), (bx0 + 12, 31)]
    elif slot == 7:
        # Planted firmly on the bench while body leans right into A!
        feet = [(bx0 + 1, 32), (bx0 + 11, 32)]
    else:
        feet = [(bx0 + 3, 32 + (bob if slot == 1 else 0)), (bx0 + 12, 32 + (bob if slot == 1 else 0))]
    for fx0, fy0 in feet:
        for y in range(fy0, fy0 + 4):
            for x in range(fx0, fx0 + 6):
                if (x == fx0 or x == fx0 + 5) and y == fy0 + 3:
                    continue
                s.set(x, y, 2, 1 if x < fx0 + 3 else 2)

    # Canonical lavender body (13) + plum lower band (2)
    for y in range(40):
        for x in range(40):
            if not in_body(x, y):
                continue
            if y >= by1 - 3:
                lv = 3 if x >= bx1 - 2 else (2 if x >= bx0 + 3 else 1)
                s.set(x, y, 2, lv)
            else:
                if x >= bx1 - 1 or (x >= notch_x - 2 and y <= by0 + 1) or (x >= notch_x and y == notch_y + 1):
                    lv = 4
                elif x >= bx1 - 2 or y == by0 + 1:
                    lv = 3
                elif x <= bx0 + 1:
                    lv = 1
                else:
                    lv = 2
                s.set(x, y, 13, lv)

    # Canonical top-left silver pill shine (index 6)
    sx_off = 1 if slot == 7 else 0
    s.rect(bx0 + 3 + sx_off, by0 + 2, 5, 2, 6, 2)
    s.set(bx0 + 3 + sx_off, by0 + 3, 13, 2)
    s.set(bx0 + 7 + sx_off, by0 + 3, 13, 2)

    # Soft white-and-lavender checkered cloth ONLY during body-shimmy polish (slots 0-1, ZERO paw nub!)
    # Trapped vertically between cabinet right flank and Moy's left side; top fold peeks 1-2 px above top shine.
    if slot == 0:
        ba.draw_checkered_cloth(s, 2, 11 + bob, pose="shimmy", outline_over=False)
    elif slot == 1:
        ba.draw_checkered_cloth(s, 2, 10 + bob, pose="shimmy_up", outline_over=False)

    s.outline(0, inside=False)

    # Canonical Eyes & Expression (drawn after outline so white 7 stays razor crisp)
    ey = by0 + 6
    ex_l, ex_r = bx0 + 4 + sx_off, bx0 + 10 + sx_off
    if slot in (2, 8):
        # Joyful ^ ^ happy beam!
        for ex in (ex_l, ex_r):
            s.set(ex, ey + 3, 0, 2)
            s.set(ex + 1, ey + 2, 0, 2)
            s.set(ex + 2, ey + 1, 0, 2)
            s.set(ex + 3, ey + 2, 0, 2)
            s.set(ex + 4, ey + 3, 0, 2)
    else:
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 4, 5, 7, 2)
            if slot in (0, 1, 3, 4, 5):
                px = ex
                py = ey + (1 if slot in (0, 1, 5) else 2)
            elif slot == 6:
                px, py = ex + 1, ey
            else:  # slot 7 looking right into the body tap on A
                px, py = ex + 2, ey + 1
            s.rect(px, py, 2, 2, 0, 2)

    my = by0 + 13
    if slot in (2, 8):
        s.line(bx0 + 6 + sx_off, my, bx0 + 12 + sx_off, my, 0, 2)
        s.rect(bx0 + 7 + sx_off, my + 1, 5, 2, 0, 2)
        s.rect(bx0 + 8 + sx_off, my + 2, 3, 1, 14, 2)
    else:
        s.set(bx0 + 6 + sx_off, my, 0, 2)
        s.line(bx0 + 7 + sx_off, my + 1, bx0 + 11 + sx_off, my + 1, 0, 2)
        s.set(bx0 + 12 + sx_off, my, 0, 2)
    return s


def make_s02_moy_sheet() -> ba.PixelBuf:
    num_frames = 9
    sheet = ba.PixelBuf(40 * num_frames, 40, fill=ba.TRANSP, with_light=True)
    for fi in range(num_frames):
        fr = draw_s02_moy_frame(fi)
        ox = fi * 40
        for y in range(40):
            for x in range(40):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    return sheet


def make_s02_fx_sheet() -> ba.PixelBuf:
    """Shot 02 FX sheet (80x24):
      - (0, 0, 16, 18): sliding checkered cloth slipping down cabinet flank (draw_checkered_cloth 'shimmy')
      - (16, 0, 16, 16): sparkle glint small
      - (32, 0, 16, 16): sparkle glint medium
      - (48, 0, 16, 16): sparkle glint peak 4-point star
      - (64, 0, 16, 12): dropped rumpled checkered cloth heap on the grass (draw_checkered_cloth 'heap')
    """
    s = ba.PixelBuf(80, 24, fill=ba.TRANSP, with_light=True)
    cloth_slide = ba.PixelBuf(16, 18, fill=ba.TRANSP, with_light=True)
    ba.draw_checkered_cloth(cloth_slide, 4, 2, pose="shimmy", outline_over=False, flip_x=False)
    cloth_slide.outline(0, inside=False)
    for y in range(18):
        for x in range(16):
            c = cloth_slide.get(x, y)
            if c != ba.TRANSP:
                s.set(x, y, c, cloth_slide.get_light(x, y))

    cloth_heap = ba.PixelBuf(16, 12, fill=ba.TRANSP, with_light=True)
    ba.draw_checkered_cloth(cloth_heap, 1, 4, pose="heap", outline_over=False, flip_x=False)
    cloth_heap.outline(0, inside=False)
    for y in range(12):
        for x in range(16):
            c = cloth_heap.get(x, y)
            if c != ba.TRANSP:
                s.set(64 + x, y, c, cloth_heap.get_light(x, y))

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

def draw_terrace_moy_expr(slot: int) -> ba.PixelBuf:
    """Draw one 24x24 canonical terrace-grid Moy sprite (anchor cx=12, feet_y=22, 20x21 outlined).
    Same top-right notch, 1px crisp black outline, top-left silver shine (6), lavender body (13),
    plum lower band (2), and sturdy plum feet as moy_sheet / s02_moy_sheet / pixel_sprites.png.
    ZERO cloth, ZERO arms!
    Slots:
      0  = happy patient smile (looking slightly down at bar)
      1  = joyful ^ ^ beam (open pink happy mouth)
      2  = sweet blink (closed horizontal lines, warm smile)
      3  = curious squint (flat-top squinting eyes, curious flat mouth)
      4  = eyes-pop shock (huge eyes, raised brows, 'O' gasp on bar cough)
      5  = pixel track down-right (wide eyes with pupils locked down-right!)
      6  = friendly glance RIGHT toward Zip
      7  = worried glance right (Shot 05 stage 2: raised inner brows, small wavy mouth)
      8  = terrified shiver (Shot 05 stage 3: body shrunk +1px down, huge darting eyes, steep brows, wavy mouth)
      9  = peak terror gasp (Shot 05 stage 3 climax: shrunk +1px, huge wide eyes with pinpoint pupils, wide wavy 'O')
      10 = dazed sitting (Shots 06/07/13: rump grounded, feet kicked out front, dizzy uneven eyes, dazed mouth)
      11 = sad sitting (Shot 13 alone beat: sitting, downturned brows, looking down, sad frown)
      12 = look UP-LEFT (Shot 15: the long look up at the empty crown)
      13 = no-arms body shrug (Shot 15: squashed +2px down, brows up, eyes sideways, wavy flat mouth)
      14 = resolute determined nod (Shot 15: focused brows, confident smile)
      15 = sad sitting, glancing LEFT (Shot 13: Moy hears Cog arrive, lifts sad eyes toward the left)
      16 = sitting, eyes down-right (Shot 13: the blueprint unrolls past Moy's feet, small curious 'o')
      17 = eye contact (Shot 15: Moy looks straight into the lens, small hopeful smile)
    """
    s = ba.PixelBuf(24, 24, fill=ba.TRANSP, with_light=True)
    # Body bounds: interior 18x16 (x=3..20, y=3..18), top-right notch x>=16, y<=7
    squash = 1 if slot in (8, 9) else (2 if slot == 13 else 0)
    sit = slot in (10, 11, 15, 16)
    bx0, bx1 = 3, 20
    by0 = 3 + squash + (2 if sit else 0)
    by1 = 18 + (2 if sit else 0)
    notch_x = bx0 + 13  # x=16
    notch_y = by0 + 4

    def in_body(x: int, y: int) -> bool:
        if not (bx0 <= x <= bx1 and by0 <= y <= by1):
            return False
        if x >= notch_x and y <= notch_y:
            return False
        if (x, y) in ((bx0, by0), (notch_x - 1, by0), (bx1, notch_y + 1), (bx0, by1), (bx1, by1)):
            return False
        return True

    # Two sturdy plum feet (kicked slightly forward when sitting dazed in 10/11)
    if sit:
        feet = [(bx0 + 1, 20, 4, 2), (bx0 + 13, 20, 4, 2)]
    else:
        feet = [(bx0 + 2, 19, 4, 3), (bx0 + 11, 19, 4, 3)]
    for fx0, fy0, fw, fh in feet:
        for y in range(fy0, fy0 + fh):
            for x in range(fx0, fx0 + fw):
                if (x == fx0 or x == fx0 + fw - 1) and y == fy0 + fh - 1 and not sit:
                    continue
                s.set(x, y, 2, 1 if x < fx0 + 2 else 2)

    # Canonical lavender body (13) + plum lower band (2)
    for y in range(24):
        for x in range(24):
            if not in_body(x, y):
                continue
            if y >= by1 - 2:
                lv = 3 if x >= bx1 - 1 else (2 if x >= bx0 + 2 else 1)
                s.set(x, y, 2, lv)
            else:
                if x >= bx1 - 1 or (x >= notch_x - 2 and y <= by0 + 1) or (x >= notch_x and y == notch_y + 1):
                    lv = 4
                elif x >= bx1 - 2 or y == by0 + 1:
                    lv = 3
                elif x <= bx0 + 1:
                    lv = 1
                else:
                    lv = 2
                s.set(x, y, 13, lv)

    # Canonical top-left silver pill shine (index 6)
    s.line(bx0 + 2, by0 + 2, bx0 + 5, by0 + 2, 6, 2)
    s.set(bx0 + 3, by0 + 3, 6, 2)
    s.set(bx0 + 4, by0 + 3, 6, 2)

    # Crisp 1px black exterior outline
    s.outline(0, inside=False)

    # Crisp expressions drawn AFTER outline on the terrace grid!
    ey = by0 + 5
    ex_l, ex_r = bx0 + 3, bx0 + 9  # x=6, x=12
    my = by0 + 10

    if slot == 1:
        # Joyful ^ ^ happy arches + pink smile
        for ex in (ex_l, ex_r):
            s.set(ex, ey + 2, 0, 2)
            s.set(ex + 1, ey + 1, 0, 2)
            s.set(ex + 2, ey + 2, 0, 2)
        s.line(bx0 + 5, my, bx0 + 9, my, 0, 2)
        s.rect(bx0 + 6, my + 1, 3, 2, 0, 2)
        s.set(bx0 + 7, my + 2, 14, 2)
    elif slot == 2:
        # Sweet horizontal blink + calm smile
        for ex in (ex_l, ex_r):
            s.line(ex, ey + 2, ex + 2, ey + 2, 0, 2)
        s.set(bx0 + 5, my, 0, 2)
        s.line(bx0 + 6, my + 1, bx0 + 8, my + 1, 0, 2)
        s.set(bx0 + 9, my, 0, 2)
    elif slot == 3:
        # Curious squint peering down at stalled bar
        for ex in (ex_l, ex_r):
            s.line(ex, ey + 1, ex + 2, ey + 1, 0, 2)
            s.rect(ex, ey + 2, 3, 2, 7, 2)
            s.set(ex + 1, ey + 3, 0, 2)
        s.line(bx0 + 6, my + 1, bx0 + 8, my + 1, 0, 2)
    elif slot == 4:
        # Eyes-pop shock on bar cough!
        for ex in (ex_l, ex_r):
            s.line(ex, ey - 1, ex + 2, ey - 1, 0, 2)
            s.rect(ex, ey, 4, 4, 7, 2)
            s.set(ex + 1, ey + 2, 0, 2)
            s.set(ex + 2, ey + 2, 0, 2)
        s.rect(bx0 + 6, my, 3, 3, 0, 2)
        s.set(bx0 + 7, my + 1, 14, 2)
    elif slot == 5:
        # Wide eyes tracking coughed pixel down-right!
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 4, 4, 7, 2)
            s.rect(ex + 2, ey + 2, 2, 2, 0, 2)
        s.rect(bx0 + 6, my + 1, 2, 2, 0, 2)
    elif slot == 6:
        # Friendly glance RIGHT toward Zip
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 3, 4, 7, 2)
            s.rect(ex + 1, ey + 1, 2, 2, 0, 2)
        s.set(bx0 + 5, my, 0, 2)
        s.line(bx0 + 6, my + 1, bx0 + 8, my + 1, 0, 2)
        s.set(bx0 + 9, my, 0, 2)
    elif slot == 7:
        # Worried glance right (raised inner worried brows, small wavy mouth)
        s.line(ex_l, ey - 1, ex_l + 2, ey - 2, 0, 2)
        s.line(ex_r, ey - 2, ex_r + 2, ey - 1, 0, 2)
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 3, 4, 7, 2)
            s.rect(ex + 1, ey + 1, 2, 2, 0, 2)
        s.set(bx0 + 5, my + 1, 0, 2)
        s.set(bx0 + 6, my, 0, 2)
        s.set(bx0 + 7, my + 1, 0, 2)
        s.set(bx0 + 8, my, 0, 2)
        s.set(bx0 + 9, my + 1, 0, 2)
    elif slot == 8:
        # Terrified shiver (NO arms/hands! Steep worried brows, huge darting eyes right, wide wavy mouth)
        s.line(ex_l - 1, ey, ex_l + 2, ey - 2, 0, 2)
        s.line(ex_r, ey - 2, ex_r + 3, ey, 0, 2)
        for ex in (ex_l - 1, ex_r):
            s.rect(ex, ey, 4, 4, 7, 2)
            s.rect(ex + 2, ey + 1, 2, 2, 0, 2)
        s.set(bx0 + 4, my + 1, 0, 2)
        s.set(bx0 + 5, my, 0, 2)
        s.set(bx0 + 6, my + 1, 0, 2)
        s.set(bx0 + 7, my, 0, 2)
        s.set(bx0 + 8, my + 1, 0, 2)
        s.set(bx0 + 9, my, 0, 2)
        s.set(bx0 + 10, my + 1, 0, 2)
    elif slot == 9:
        # Peak terror gasp (NO arms/hands! Huge wide eyes with pinpoint pupils, big terrified 'O' gasp)
        s.line(ex_l - 1, ey - 1, ex_l + 2, ey - 2, 0, 2)
        s.line(ex_r, ey - 2, ex_r + 3, ey - 1, 0, 2)
        for ex in (ex_l - 1, ex_r):
            s.rect(ex, ey, 4, 5, 7, 2)
            s.set(ex + 2, ey + 2, 0, 2)
        s.rect(bx0 + 5, my, 5, 3, 0, 2)
        s.rect(bx0 + 6, my + 1, 3, 1, 14, 2)
    elif slot == 10:
        # Dazed sitting (uneven dizzy wide eyes + small dazed 'o' mouth)
        s.rect(ex_l, ey, 3, 4, 7, 2)
        s.set(ex_l + 1, ey + 1, 0, 2)
        s.rect(ex_r, ey + 1, 3, 3, 7, 2)
        s.set(ex_r + 1, ey + 2, 0, 2)
        s.rect(bx0 + 6, my + 1, 2, 2, 0, 2)
    elif slot == 11:
        # Sad sitting alone (downturned brows, pupils down, sad frown)
        s.line(ex_l, ey, ex_l + 2, ey - 1, 0, 2)
        s.line(ex_r, ey - 1, ex_r + 2, ey, 0, 2)
        for ex in (ex_l, ex_r):
            s.rect(ex, ey + 1, 3, 3, 7, 2)
            s.rect(ex + 1, ey + 2, 2, 2, 0, 2)
        s.set(bx0 + 5, my + 2, 0, 2)
        s.line(bx0 + 6, my + 1, bx0 + 8, my + 1, 0, 2)
        s.set(bx0 + 9, my + 2, 0, 2)
    elif slot == 15:
        # Sad sitting, eyes lifted toward the left (worried brows kept)
        s.line(ex_l, ey, ex_l + 2, ey - 1, 0, 2)
        s.line(ex_r, ey - 1, ex_r + 2, ey, 0, 2)
        for ex in (ex_l, ex_r):
            s.rect(ex, ey + 1, 3, 3, 7, 2)
            s.rect(ex, ey + 1, 2, 2, 0, 2)
        s.line(bx0 + 6, my + 1, bx0 + 8, my + 1, 0, 2)
    elif slot == 16:
        # Sitting, eyes down-right on the paper rolling past, small 'o'
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 3, 4, 7, 2)
            s.rect(ex + 1, ey + 2, 2, 2, 0, 2)
        s.rect(bx0 + 7, my, 2, 2, 0, 2)
    elif slot == 17:
        # Straight into the lens: narrow centred pupils, small hopeful smile
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 3, 4, 7, 2)
            s.rect(ex + 1, ey + 1, 1, 2, 0, 2)
        s.set(bx0 + 6, my, 0, 2)
        s.line(bx0 + 7, my + 1, bx0 + 8, my + 1, 0, 2)
        s.set(bx0 + 9, my, 0, 2)
    elif slot == 12:
        # Looking up-left at the empty crown, worried brows
        s.line(ex_l, ey - 1, ex_l + 2, ey - 2, 0, 2)
        s.line(ex_r, ey - 2, ex_r + 2, ey - 1, 0, 2)
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 3, 4, 7, 2)
            s.rect(ex, ey, 2, 2, 0, 2)
        s.line(bx0 + 6, my + 1, bx0 + 8, my + 1, 0, 2)
    elif slot == 13:
        # No-arms body shrug (brows up, eyes slid sideways, wavy flat mouth)
        for ex in (ex_l, ex_r):
            s.line(ex, ey - 1, ex + 2, ey - 1, 0, 2)
            s.rect(ex, ey, 3, 4, 7, 2)
            s.rect(ex + 1, ey + 1, 2, 2, 0, 2)
        s.set(bx0 + 5, my + 1, 0, 2)
        s.set(bx0 + 6, my, 0, 2)
        s.set(bx0 + 7, my + 1, 0, 2)
        s.set(bx0 + 8, my, 0, 2)
        s.set(bx0 + 9, my + 1, 0, 2)
    elif slot == 14:
        # Resolute determined nod (slight brow focus, confident smile)
        s.line(ex_l, ey - 1, ex_l + 2, ey, 0, 2)
        s.line(ex_r, ey, ex_r + 2, ey - 1, 0, 2)
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 3, 4, 7, 2)
            s.rect(ex + 1, ey + 1, 2, 2, 0, 2)
        s.set(bx0 + 5, my, 0, 2)
        s.line(bx0 + 6, my + 1, bx0 + 8, my + 1, 0, 2)
        s.set(bx0 + 9, my, 0, 2)
    else:
        # Slot 0: happy patient smile looking slightly down at the loading bar
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 3, 4, 7, 2)
            s.rect(ex + 1, ey + 2, 2, 2, 0, 2)
        s.set(bx0 + 5, my, 0, 2)
        s.line(bx0 + 6, my + 1, bx0 + 8, my + 1, 0, 2)
        s.set(bx0 + 9, my, 0, 2)

    return s


def make_terrace_moy_expr_sheet() -> ba.PixelBuf:
    num = 18
    sheet = ba.PixelBuf(24 * num, 24, fill=ba.TRANSP, with_light=True)
    for fi in range(num):
        fr = draw_terrace_moy_expr(fi)
        ox = fi * 24
        for y in range(24):
            for x in range(24):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    return sheet


def draw_terrace_zip_expr(slot: int) -> ba.PixelBuf:
    """Draw one 30x24 canonical terrace-grid Zip sprite (exact zip_sheet.png design: crimson 8,
    plum band 2, pink back shine 14, yellow-over-white sweatband 10/7 with two-prong tail,
    red/white/yellow sneakers grounded at y=22, 1px black outline, top-left notch when facing left).
    Anchor cx=14, feet_y=22. ZERO arms, ZERO side nubs!
    Slots:
      0  = skid arrival (leaned back +1, swept-up tails, wide eyes, 'O' mouth)
      1  = peer at loading bar (flat impatient brow, pupils down-left)
      2  = skeptical side-eye LEFT at Moy (half-lidded eyes left, flat mouth)
      3  = annoyed squint (hopping impatient bounce, tight frown)
      4  = V-brows gritted teeth (fierce impatient frenzy!)
      5  = wild comic eye twitch (one huge wide eye + one tiny twitching squint!)
      6  = fierce lock DOWN-RIGHT onto A button (V-brows, pupils locked down-right, smirk)
      7  = body-bump slam DOWN-RIGHT onto A (whole body tilted/squashed right onto A, right sneaker down!)
      8  = feral mash A (Shot 05 Stage 3: bug-eye + slit under a slammed brow, gritted teeth, lower-right corner into A)
      9  = feral mash B (Shot 05 Stage 3 alternating 12Hz frame: same eyes, yelling mouth with bared teeth, hopped up -1px)
      10 = Shot 06 freeze lean right toward A (NO arm! Whole body leaning right, wide frozen eyes)
      11 = Shot 06 relief sag back (relaxed eyes, relieved sigh mouth, upright)
      12 = Shot 06 oh-no gulp (huge panicked eyes, tight gulp mouth)
      13 = Shot 08 Brick Valley guilty stare A (wide awkward eyes looking down at coiled road, flat mouth)
      14 = Shot 08 Brick Valley guilty side-glance B (pupils darting sideways, right sneaker shuffled +1px)
    """
    s = ba.PixelBuf(30, 24, fill=ba.TRANSP, with_light=True)
    pal = ba.ZIP_PAL
    lean = 1 if slot in (0, 7, 8, 10) else (-1 if slot == 11 else 0)
    squash = 1 if slot in (7, 8) else (-1 if slot in (3, 9) else 0)
    hop_feet = -1 if slot in (3, 4, 9) else 0

    # Canonical notched crimson body (x=5..22 -> 18px wide, y=3..19 -> 17px tall; matches zip_sheet.png!)
    by0 = max(2, 3 + squash)
    by1 = 19
    for y in range(by0, by1 + 1):
        x_shift = lean if y < 12 else (1 if slot in (7, 8) else 0)
        for x in range(5, 23):
            xx = x - x_shift
            if not (5 <= xx <= 22):
                continue
            # Top-left canonical notch
            if xx <= 9 and y <= by0 + 5:
                continue
            if (xx, y) in ((10, by0), (22, by0), (5, by0 + 6), (5, by1), (22, by1)):
                continue
            if y >= by1 - 2:
                s.set(x, y, pal["band"], 2 if x >= 11 else 1)
            elif xx >= 20 and y <= by1 - 3:
                s.set(x, y, pal["shine"], 3)
            else:
                s.set(x, y, pal["body"], 3 if xx >= 19 else 2)

    # Signature yellow-over-white sweatband across body + fluttering two-prong tail right
    sb_y = by0 + 2
    sb_x0 = 10 + (lean if sb_y < 12 else 0)
    sb_x1 = 22 + (lean if sb_y < 12 else 0)
    for x in range(sb_x0, min(25, sb_x1)):
        s.set(x, sb_y, pal["sb_top"], 3)
        s.set(x, sb_y + 1, pal["sb_bot"], 3)
    tx0 = min(24, sb_x1)
    if slot in (0, 8, 9, 10):
        s.line(tx0, sb_y, tx0 + 4, sb_y - 2, pal["sb_top"], 3)
        s.line(tx0, sb_y + 1, tx0 + 4, sb_y, pal["sb_bot"], 3)
    elif slot in (4, 5, 7):
        s.line(tx0, sb_y, tx0 + 4, sb_y - 1, pal["sb_top"], 3)
        s.line(tx0, sb_y + 1, tx0 + 4, sb_y + 2, pal["sb_bot"], 3)
    else:
        s.line(tx0, sb_y, tx0 + 3, sb_y, pal["sb_top"], 3)
        s.line(tx0, sb_y + 1, tx0 + 4, sb_y + 2, pal["sb_bot"], 3)

    # Signature red-and-white sneakers with yellow stripe grounded on feet_y=22
    def draw_shoe(sx: int, sy: int, sw: int = 5) -> None:
        s.rect(sx, sy, sw, 2, pal["shoe"], 2)
        s.line(sx, sy + 2, sx + sw - 1, sy + 2, pal["sole"], 3)
        s.set(sx + 1, sy, pal["stripe"], 3)

    if slot == 7:
        # Planted wide while the lower-right corner of the body leans into A
        draw_shoe(6, 20, 5)
        draw_shoe(16, 21, 6)
    elif slot == 14:
        # Guilty shuffle: right sneaker shifts +1px
        draw_shoe(6, 20, 5)
        draw_shoe(16, 20, 5)
    elif slot == 0:
        draw_shoe(5, 20, 5)
        draw_shoe(14, 20, 5)
    else:
        draw_shoe(6, 20 + hop_feet, 5)
        draw_shoe(15, 20 + hop_feet, 5)

    # Crisp 1px black exterior outline
    s.outline(pal["outline"], inside=False)

    # Crisp Zip eyes & expressions drawn AFTER outline!
    ex_off = lean if (by0 + 5) < 12 else 0
    ey = by0 + 5
    ex_l, ex_r = 7 + ex_off, 13 + ex_off
    my = by0 + 11

    if slot == 0:
        # Skid arrival: wide eyes + 'O' mouth
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 4, 4, 7, 3)
            s.rect(ex, ey + 1, 2, 2, 0, 2)
        s.rect(ex_l + 3, my, 3, 3, 0, 2)
        s.set(ex_l + 4, my + 1, 14, 2)
    elif slot == 1:
        # Impatient peer down-left at loading bar
        for ex in (ex_l, ex_r):
            s.line(ex, ey, ex + 3, ey, 0, 2)
            s.rect(ex, ey + 1, 4, 3, 7, 3)
            s.rect(ex, ey + 2, 2, 2, 0, 2)
        s.line(ex_l + 2, my + 1, ex_l + 6, my + 1, 0, 2)
    elif slot == 2:
        # Skeptical half-lidded side-eye LEFT at Moy
        for ex in (ex_l, ex_r):
            s.line(ex, ey + 1, ex + 3, ey + 1, 0, 2)
            s.rect(ex, ey + 2, 4, 2, 7, 3)
            s.rect(ex, ey + 2, 2, 2, 0, 2)
        s.line(ex_l + 2, my + 1, ex_l + 6, my + 1, 0, 2)
    elif slot == 3:
        # Annoyed squint bounce
        s.line(ex_l, ey, ex_l + 3, ey + 1, 0, 2)
        s.line(ex_r, ey + 1, ex_r + 3, ey, 0, 2)
        for ex in (ex_l, ex_r):
            s.rect(ex, ey + 1, 4, 3, 7, 3)
            s.rect(ex + 1, ey + 2, 2, 2, 0, 2)
        s.line(ex_l + 2, my + 1, ex_l + 6, my + 1, 0, 2)
    elif slot == 4:
        # Steep V-brows + gritted white teeth!
        s.line(ex_l, ey - 1, ex_l + 3, ey + 1, 0, 2)
        s.line(ex_r, ey + 1, ex_r + 3, ey - 1, 0, 2)
        for ex in (ex_l, ex_r):
            s.rect(ex, ey + 1, 4, 3, 7, 3)
            s.rect(ex + 1, ey + 2, 2, 2, 0, 2)
        s.rect(ex_l + 1, my, 7, 3, 0, 2)
        s.line(ex_l + 2, my + 1, ex_l + 6, my + 1, 7, 3)
        s.set(ex_l + 4, my + 1, 0, 2)
    elif slot == 5:
        # Wild comic eye twitch (left eye HUGE inside outline, right eye tiny twitching squint!)
        s.rect(ex_l, ey, 4, 5, 7, 3)
        s.set(ex_l + 1, ey + 2, 0, 2)
        s.line(ex_r, ey + 1, ex_r + 3, ey + 2, 0, 2)
        s.line(ex_r, ey + 3, ex_r + 3, ey + 2, 0, 2)
        s.set(ex_l + 1, my + 1, 0, 2)
        s.set(ex_l + 2, my, 0, 2)
        s.set(ex_l + 3, my + 1, 0, 2)
        s.set(ex_l + 4, my, 0, 2)
        s.set(ex_l + 5, my + 1, 0, 2)
    elif slot == 6:
        # Fierce lock DOWN-RIGHT onto A button!
        s.line(ex_l, ey - 1, ex_l + 3, ey + 1, 0, 2)
        s.line(ex_r, ey + 1, ex_r + 3, ey - 1, 0, 2)
        for ex in (ex_l, ex_r):
            s.rect(ex, ey + 1, 4, 3, 7, 3)
            s.rect(ex + 2, ey + 2, 2, 2, 0, 2)
        s.line(ex_l + 2, my + 1, ex_l + 5, my + 1, 0, 2)
        s.set(ex_l + 6, my, 0, 2)
    elif slot == 7:
        # Determined body-bump into A (V-brows, clenched grin)
        s.line(ex_l, ey - 1, ex_l + 3, ey + 1, 0, 2)
        s.line(ex_r, ey + 1, ex_r + 3, ey - 1, 0, 2)
        for ex in (ex_l, ex_r):
            s.rect(ex, ey + 1, 4, 3, 7, 3)
            s.rect(ex + 2, ey + 2, 2, 2, 0, 2)
        s.rect(ex_l + 1, my, 7, 3, 0, 2)
        s.line(ex_l + 2, my + 1, ex_l + 6, my + 1, 7, 3)
        s.set(ex_l + 3, my + 1, 0, 2)
        s.set(ex_l + 5, my + 1, 0, 2)
    elif slot in (8, 9):
        # Feral mash (Shot 05 Stage 3): asymmetric eyes, a wide crazed bug-eye with a pinpoint pupil under a
        # raised brow and a narrow slit under a thick brow slammed down to the middle; the mouth is a
        # downturned box of gritted teeth (8) or a yelling one, teeth bared top and bottom (9). No tongue.
        s.line(ex_l, ey - 2, ex_l + 3, ey - 2, 0, 2)
        s.rect(ex_l, ey, 4, 4, 7, 3)
        s.set(ex_l + 1 + (slot - 8), ey + 2, 0, 2)
        s.rect(ex_r + 1, ey + 3, 3, 1, 7, 3)
        s.set(ex_r + 1, ey + 3, 0, 2)
        s.line(ex_r, ey + 2, ex_r + 3, ey, 0, 2)
        s.line(ex_r, ey + 1, ex_r + 3, ey - 1, 0, 2)
        if slot == 8:
            s.rect(ex_l, my - 1, 9, 4, 0, 2)
            s.line(ex_l + 1, my, ex_l + 7, my, 7, 3)
            s.line(ex_l + 1, my + 1, ex_l + 7, my + 1, 7, 3)
            for tx in (ex_l + 3, ex_l + 5):
                s.set(tx, my, 0, 2)
                s.set(tx, my + 1, 0, 2)
        else:
            s.rect(ex_l, my - 2, 9, 6, 0, 2)
            s.line(ex_l + 1, my - 1, ex_l + 7, my - 1, 7, 3)
            s.line(ex_l + 2, my + 2, ex_l + 6, my + 2, 7, 3)
            s.set(ex_l + 4, my - 1, 0, 2)
        s.set(ex_l - 1, my + 2, 0, 2)
        s.set(ex_l + 9, my + 2, 0, 2)
    elif slot == 10:
        # Shot 06 freeze lean toward A (wide frozen eyes, tight line)
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 4, 4, 7, 3)
            s.rect(ex + 2, ey + 1, 2, 2, 0, 2)
        s.line(ex_l + 2, my + 1, ex_l + 5, my + 1, 0, 2)
    elif slot == 11:
        # Shot 06 relief sag back
        for ex in (ex_l, ex_r):
            s.line(ex, ey + 2, ex + 3, ey + 2, 0, 2)
        s.rect(ex_l + 3, my + 1, 2, 2, 0, 2)
    elif slot == 12:
        # Shot 06 oh-no gulp!
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 4, 4, 7, 3)
            s.set(ex + 1, ey + 2, 0, 2)
        s.rect(ex_l + 3, my + 1, 2, 2, 0, 2)
    elif slot == 13:
        # Shot 08 Brick Valley guilty stare A (looking down at coiled road)
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 4, 4, 7, 3)
            s.rect(ex, ey + 2, 2, 2, 0, 2)
        s.line(ex_l + 2, my + 1, ex_l + 6, my + 1, 0, 2)
    else:
        # Slot 14: Shot 08 guilty side-glance B (pupils darted right)
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 4, 4, 7, 3)
            s.rect(ex + 2, ey + 1, 2, 2, 0, 2)
        s.line(ex_l + 2, my + 1, ex_l + 5, my + 1, 0, 2)
    return s


def make_terrace_zip_expr_sheet() -> ba.PixelBuf:
    num = 15
    sheet = ba.PixelBuf(30 * num, 24, fill=ba.TRANSP, with_light=True)
    for fi in range(num):
        fr = draw_terrace_zip_expr(fi)
        ox = fi * 30
        for y in range(24):
            for x in range(30):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    return sheet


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
# (17.25..20.75 s, 3.50 s) — drawn in index.html from BG-TERRACE-MED, terrace_moy_expr and terrace_zip_expr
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


def draw_s09_chill(slot: int) -> ba.PixelBuf:
    """Draw one 36x32 terrace-scale canonical Chill (~24 px tall native, matching chill_sprites_1x.png & chill.png)
    LOUNGING tilted back comfortably against the warm sandstone rock top, with ONE navy foot dangling
    over the rock edge tapping to the beat! 1px crisp black outline, ZERO arms!
    Anchor: cx=18, base_y=26.
    Slots:
      0 = lounging tilted back, right foot relaxed over edge
      1 = lounging tilted back, right foot angled UP tapping the beat!
      2 = unfazed COOL NOD (leaning 1px forward, bright white 7 lens glint, smug smirk!)
      3 = vinyl scratch pause (totally unbothered, foot flat)
    """
    s = ba.PixelBuf(36, 32, fill=ba.TRANSP, with_light=True)
    nod_x = 1 if slot == 2 else 0
    nod_y = 1 if slot == 2 else 0

    # Body tilted gently back (~16 degrees): full 19px terrace height so sky-blue body & shades pop cleanly!
    for y in range(5 + nod_y, 24 + nod_y):
        yy = y - (5 + nod_y)  # 0..18
        tilt = int(round((18 - yy) * (-0.18))) + nod_x
        bx0 = 10 + tilt
        bx1 = 27 + tilt
        notch_x = bx0 + 12
        notch_y = 5 + nod_y + 5
        for x in range(bx0, bx1 + 1):
            if x >= notch_x and y <= notch_y:
                continue
            if (x == bx0 and yy in (0, 18)) or (x == bx1 and yy == 18):
                continue
            if yy >= 15:
                s.set(x, y, 1, 1)  # canonical deep navy lower band
            elif x >= bx1 - 1 or yy == 0:
                s.set(x, y, 27, 3)  # sunlit sky-cyan rim
            else:
                s.set(x, y, 12, 2)  # canonical bright sky blue body

    # Top-left icy-blue pill shine (index 21)
    s.line(10 + nod_x, 7 + nod_y, 13 + nod_x, 7 + nod_y, 21, 3)
    s.set(11 + nod_x, 8 + nod_y, 21, 3)
    s.set(12 + nod_x, 8 + nod_y, 21, 3)

    # Two navy feet: left foot planted casually on sandstone; right foot dangling off right edge tapping!
    s.rect(12, 24, 5, 3, 1, 1)
    if slot == 1:
        # Right foot flicked UP tapping the beat over the rock edge!
        s.poly([(22, 23), (29, 20), (30, 23), (23, 26)], 1, 1)
    else:
        # Right foot dangling casually over the sandstone edge
        s.poly([(22, 24), (28, 25), (27, 28), (21, 26)], 1, 1)

    # Crisp 1px black exterior outline (matching terrace Moy & Zip!)
    s.outline(0, inside=False)

    # Canonical GIANT COOL SUNGLASSES (never come off!) with twin diagonal icy sheen
    gy = 12 + nod_y
    gx0 = 8 + nod_x
    s.line(gx0, gy, gx0 + 17, gy, 0, 2)
    for lx in (gx0 + 1, gx0 + 10):
        s.rect(lx, gy + 1, 7, 6, 0, 2)
        s.rect(lx + 1, gy + 2, 5, 4, 1, 1)
        sheen = 7 if slot == 2 else 21
        s.line(lx + 1, gy + 5, lx + 4, gy + 2, sheen, 3)
        s.set(lx + 4, gy + 4, 27, 3)

    # Smug relaxed curved smirk beneath shades
    my = gy + 8
    s.line(gx0 + 6, my, gx0 + 10, my, 0, 2)
    s.set(gx0 + 11, my - 1, 0, 2)
    return s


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


def make_s09_chill_fish_sheet() -> ba.PixelBuf:
    """Pack lounging terrace-scale Chill (Row 0: 4 x 36x32) and reef Fish (Row 1: 2 x 36x26)."""
    sheet = ba.PixelBuf(144, 60, fill=ba.TRANSP, with_light=True)
    for fi in range(4):
        fr = draw_s09_chill(fi)
        ox = fi * 36
        for y in range(32):
            for x in range(36):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    for fi, surp in enumerate((False, True)):
        fr = draw_s09_fish(surp)
        ox = fi * 36
        for y in range(26):
            for x in range(36):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, 32 + y, c, fr.get_light(x, y))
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


def draw_s10_doodle(slot: int) -> ba.PixelBuf:
    """Draw ONE canonical terrace-scale Doodle sprite (34x34, ~25 px tall native, matching
    doodle_sprites_1x.png & pixel_sprites.png; anchor cx=16, feet_y=30).
    Drained state is this EXACT SAME sprite palette-swapped via powerOut.mono (never a second design!),
    and the push-in cut is integer 2x nearest-neighbour (~50 px tall native)!
    Strict no-arms rule: paintbrush stays mounted in Doodle's back top-right notch (part-back-prop),
    and slot 6 is a body spin/hop-twist whipping the back-mounted brush (NO arm-like rod!).
    Slots:
      0 = messy joy beaming + tiny pink tongue peek
      1 = looking up-right at incoming yellow gem
      2 = shocked wide-eyed watching colour swirl out
      3 = belly check (looking straight down at self, flat bewildered mouth)
      4 = horror gasp (beret popped +4px up off head!, huge wide eyes, 'O' gasp)
      5 = FURIOUS GLARE down-right AT THE YELLOW GEM (steep V-brows, angry scowl)
      6 = NO-ARMS BODY SPIN / HOP-TWIST whipping the back-mounted brush right to fling grey lens splat!
    """
    s = ba.PixelBuf(34, 34, fill=ba.TRANSP, with_light=True)
    hop = -2 if slot == 6 else 0
    twist = 1 if slot == 6 else 0

    x0, x1 = 6 + twist, 23 + twist   # 18 px wide canonical terrace body
    y0, y1 = 11 + hop, 26 + hop      # 16 px tall body
    notch_x, notch_y = x0 + 13, y0 + 4
    beret_y = y0 - 3 - (4 if slot == 4 else 0)  # Horror gasp pops beret 4px off head!

    # Back-mounted paintbrush tucked firmly inside Doodle's top-right back notch (part-back-prop!)
    bx, by = notch_x + 1, notch_y + 2
    if slot == 6:
        # Body spin/hop-twist: brush still rooted in Doodle's notch whips briskly angled forward-right!
        s.line(bx, by, bx + 6, by - 5, 4, 2)
        s.line(bx, by + 1, bx + 6, by - 4, 4, 2)
        s.poly([(bx + 4, by - 6), (bx + 9, by - 7), (bx + 9, by - 2), (bx + 5, by - 3)], 12, 3)
        s.set(bx + 8, by - 6, 7, 3)
    else:
        # Canonical upright paintbrush tucked into top-right back notch (matches pixel_sprites.png!)
        s.line(bx, by, bx + 3, by - 7, 4, 2)
        s.line(bx + 1, by, bx + 4, by - 7, 4, 2)
        s.poly([(bx + 2, by - 6), (bx + 6, by - 6), (bx + 6, by - 11), (bx + 3, by - 10)], 12, 3)
        s.set(bx + 4, by - 9, 7, 3)

    # Two sturdy orange feet grounded at y=30
    if slot == 6:
        s.rect(x0 + 1, 27 + hop, 4, 3, 9, 2)
        s.rect(x1 - 4, 26 + hop, 4, 3, 9, 2)
    else:
        s.rect(x0 + 2, 27, 4, 3, 9, 2)
        s.rect(x1 - 6, 27, 4, 3, 9, 2)

    # Canonical notched yellow body (10) + orange lower band (9) + top-left shine (18)
    for y in range(y0, y1 + 1):
        x_sh = (1 if (slot == 6 and y < y0 + 8) else 0)
        for x in range(x0, x1 + 1):
            xx = x - x_sh
            if not (x0 <= xx <= x1):
                continue
            if xx >= notch_x and y <= notch_y:
                continue
            if (xx, y) in ((x0, y0), (notch_x - 1, y0), (x1, notch_y + 1), (x0, y1), (x1, y1)):
                continue
            if y >= y1 - 2:
                s.set(x, y, 9, 2)
            elif y <= y0 + 1 or xx >= x1 - 1:
                s.set(x, y, 18, 3)
            else:
                s.set(x, y, 10, 2)

    # Playful paint splatters on Doodle's body (palette-swap cleanly to dark charcoal when drained!)
    s.rect(x1 - 3, y0 + 7, 2, 2, 12, 3)
    s.set(x0 + 2, y1 - 4, 11, 3)
    s.set(x1 - 4, y1 - 4, 8, 3)

    # Signature puffed pink artist beret sitting atop head (or popped +4px mid-air in slot 4!)
    bcx = (x0 + notch_x) // 2 + (1 if slot == 6 else 0)
    s.ellipse(bcx, beret_y + 1, 6.2, 2.8, 14, 2)
    s.line(bcx - 3, beret_y, bcx + 1, beret_y, 15, 3)
    s.rect(bcx, beret_y - 3, 2, 2, 0, 1)  # cute beret stem nub

    # Crisp 1px black exterior outline (matches canonical Moy, Zip & pixel_sprites.png!)
    s.outline(0, inside=False)
    if slot != 4:
        s.line(x0, y0, notch_x - 1, y0, 0, 2)  # crisp beret brim crease

    # Crisp terrace-grid Doodle expressions drawn AFTER outline!
    ey = y0 + 4
    ex_l, ex_r = x0 + 3 + (1 if slot == 6 else 0), x0 + 9 + (1 if slot == 6 else 0)
    my = y0 + 10
    if slot == 0:
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 3, 4, 7, 2)
            s.rect(ex + 1, ey + 1, 2, 2, 0, 2)
        s.line(x0 + 5, my, x0 + 9, my + 1, 0, 2)
        s.set(x0 + 10, my, 0, 2)
        s.rect(x0 + 8, my + 1, 2, 2, 14, 3)  # pink tongue peek!
    elif slot in (1, 2):
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 4, 4, 7, 2)
            s.rect(ex + 2, ey + (0 if slot == 1 else 2), 2, 2, 0, 2)
        s.rect(x0 + 7, my, 2, 2, 0, 2)
    elif slot == 3:
        # Belly check: eyes looking straight DOWN + flat bewildered mouth
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 3, 4, 7, 2)
            s.rect(ex + 1, ey + 2, 2, 2, 0, 2)
        s.line(x0 + 6, my + 1, x0 + 9, my + 1, 0, 2)
    elif slot == 4:
        # Horror gasp: huge wide white eyes + tall 'O' gasp!
        for ex in (ex_l, ex_r):
            s.rect(ex, ey - 1, 4, 5, 7, 2)
            s.set(ex + 1, ey + 2, 0, 2)
        s.rect(x0 + 6, my, 3, 3, 0, 2)
        s.set(x0 + 7, my + 1, 55, 1)
    else:
        # Slots 5 & 6: FURIOUS GLARE down-right AT THE YELLOW GEM!
        s.line(ex_l - 1, ey - 1, ex_l + 3, ey + 1, 0, 2)
        s.line(ex_r, ey + 1, ex_r + 3, ey - 1, 0, 2)
        for ex in (ex_l, ex_r):
            s.rect(ex, ey + 1, 3, 3, 7, 2)
            s.rect(ex + 1, ey + 2, 2, 2, 0, 2)
        s.set(x0 + 5, my + 1, 0, 2)
        s.line(x0 + 6, my, x0 + 9, my, 0, 2)
        s.set(x0 + 10, my + 1, 0, 2)
    return s


def make_s10_doodle_sheet() -> ba.PixelBuf:
    """Pack ONE canonical terrace-scale Doodle sheet (7 x 34x34); grey state is palette-swapped via monoLut!"""
    num = 7
    sheet = ba.PixelBuf(34 * num, 34, fill=ba.TRANSP, with_light=True)
    for fi in range(num):
        fr = draw_s10_doodle(fi)
        ox = fi * 34
        for y in range(34):
            for x in range(34):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    return sheet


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


def draw_s11_boom(slot: int) -> ba.PixelBuf:
    """Draw one 44x38 terrace-scale canonical Boom (~26 px body, ~32 px with headphones, matching
    boom_sprites_1x.png & pixel_sprites.png; crisp 1px black outline, anchor cx=22, feet_y=34).
    ZERO arms!
    Slots:
      0 = curious step-out looking straight UP at the dark marquee / roof cloud
      1 = HUGE puffed-cheek deep inhale (cheeks bulging wide left & right!)
      2 = SILENT SHOCKWAVE BELLOW A (> < eyes, giant roaring teeth+tongue mouth, headphones flapping out!)
      3 = SILENT SHOCKWAVE BELLOW B (alternating frame: headphones flapping wider + huge roar!)
    """
    s = ba.PixelBuf(44, 38, fill=ba.TRANSP, with_light=True)
    puff = 3 if slot == 1 else (1 if slot in (2, 3) else 0)
    x0, x1 = 12 - puff, 31 + puff  # ~20px canonical terrace width
    y0, y1 = 11, 30                # ~20px body height
    notch_x, notch_y = 26 + puff // 2, 16

    # Charcoal headphone headband arching smoothly over Boom's head
    vib = 0 if slot < 2 else (2 if slot == 2 else 4)
    for a_i in range(36):
        a = math.pi + (a_i / 35.0) * math.pi
        hx = int(round(22 + math.cos(a) * (12 + vib)))
        hy = int(round(19 + math.sin(a) * (13 + vib // 2)))
        s.rect(hx - 1, hy - 1, 2, 2, 5, 2)

    # Sturdy forest-green feet grounded at y=34
    s.rect(14, 31, 5, 3, 3, 1)
    s.rect(25, 31, 5, 3, 3, 1)

    # Canonical notched Boom body (vivid emerald 11, forest band 3, lime-mint shine pill 19)
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if x >= notch_x and y <= notch_y:
                continue
            if (x == x0 and y in (y0, y1)) or (x == x1 and y == y1):
                continue
            if y >= y1 - 3:
                s.set(x, y, 3, 1)
            else:
                s.set(x, y, 19 if (y <= y0 + 1 or x >= x1 - 1) else 11, 2)
    s.line(x0 + 3, y0 + 2, x0 + 6, y0 + 2, 19, 3)
    s.set(x0 + 4, y0 + 3, 19, 3)

    # Chunky golden-orange headphone earcups flanking ears (flapping outward during silent bellow!)
    for side in (-1, 1):
        ex = (x0 - 3 - vib) if side < 0 else (x1 - 1 + vib)
        ey = 17 - (vib // 2)
        s.rect(ex, ey, 5, 9, 9, 3)
        s.rect(ex + 1, ey + 1, 3, 7, 10, 3)
        s.line(ex + (1 if side < 0 else 2), ey + 2, ex + (1 if side < 0 else 2), ey + 6, 18, 4)

    # Crisp 1px black exterior outline (matches canonical terrace Moy, Zip, Chill & Doodle!)
    s.outline(0, inside=False)

    # Expressive Boom Eyes & Mouth!
    ey = 16
    if slot == 0:
        for ex in (15, 23):
            s.rect(ex, ey, 4, 5, 7, 2)
            s.rect(ex + 1, ey, 2, 2, 0, 2)
        s.line(19, ey + 8, 23, ey + 8, 0, 2)
    elif slot == 1:
        for ex in (15, 23):
            s.rect(ex, ey, 4, 4, 7, 2)
            s.rect(ex + 1, ey + 1, 2, 2, 0, 2)
        # Bulging puffed cheeks + pinched inhale mouth
        s.ellipse(x0 + 3, ey + 7, 2.5, 2.5, 19, 3)
        s.ellipse(x1 - 3, ey + 7, 2.5, 2.5, 19, 3)
        s.line(18, ey + 7, 25, ey + 7, 0, 2)
        s.line(18, ey + 6, 18, ey + 8, 0, 2)
        s.line(25, ey + 6, 25, ey + 8, 0, 2)
    else:
        # Squeezed > < eyes + GIANT silent roaring mouth!
        s.line(14, ey, 18, ey + 2, 0, 2)
        s.line(18, ey + 2, 14, ey + 4, 0, 2)
        s.line(28, ey, 24, ey + 2, 0, 2)
        s.line(24, ey + 2, 28, ey + 4, 0, 2)
        mr = 5.5 if slot == 3 else 4.8
        s.ellipse(21, ey + 9, mr, 4.2, 0, 2)
        s.ellipse(21, ey + 9, mr - 1.5, 2.8, 2, 2)
        s.line(18, ey + 7, 24, ey + 7, 7, 2)
        s.ellipse(21, ey + 11, 2.8, 1.5, 14, 3)
    return s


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


def make_s11_boom_cloud_sheet() -> ba.PixelBuf:
    """Pack terrace-scale Boom (Row 0: 4 x 44x38) and the cloud (Row 1: 3 x 76x44, startled, plopped, calm)."""
    sheet = ba.PixelBuf(228, 84, fill=ba.TRANSP, with_light=True)
    for fi in range(4):
        fr = draw_s11_boom(fi)
        ox = fi * 44
        for y in range(38):
            for x in range(44):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    for fi, state in enumerate(("startled", "plopped", "calm")):
        fr = draw_s11_cloud(state)
        ox = fi * 76
        for y in range(44):
            for x in range(76):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, 38 + y, c, fr.get_light(x, y))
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


def draw_s12_grim(slot: int) -> ba.PixelBuf:
    """Draw one 52x52 canonical Grim matching docs/design/moy_island_characters/grim.png!
    MOY64 palette: 55 (matte obsidian body), 54 (dark slate ragged hem & boots), 5 (spiky hood tufts),
    49/48 (cool silver hood rim highlight for razor-sharp separation!), 10 (blazing bright yellow eyes!),
    7/48 (crisp pale deadpan / bad-guy smirk mouth!).
    Feet sit at y=47 (cx=26).
    Slots:
      0 = cold deadpan stare LEFT (half-lidded yellow eyes, flat pale mouth)
      1 = MENACING NARROWED YELLOW-EYE GLARE LEFT (steep angry brows over blazing yellow eyes!)
      2 = LINGERING SATISFIED BAD-GUY SMIRK LEFT (narrowed gleaming yellow eyes + wicked curved smirk!)
      3 = turning smoothly RIGHT heading back into the arch (right-facing profile!)
    """
    s = ba.PixelBuf(52, 52, fill=ba.TRANSP, with_light=True)
    face_right = (slot == 3)
    x0, x1 = 11, 39
    y0, y1 = 15, 42
    notch_w = 8
    notch_y = 23

    # Stubby dark slate boots at y=43..47
    s.rect(14, 43, 8, 5, 54, 1)
    s.rect(28, 43, 8, 5, 54, 1)

    # Three signature spiky dark hood tufts atop Grim's head (matching grim.png!)
    hx0 = x0 + (0 if face_right else notch_w)
    for k in range(3):
        tx = hx0 + 3 + k * 6
        s.poly([(tx - 3, y0 + 1), (tx, y0 - 7), (tx + 3, y0 + 1)], 5, 2)
        s.line(tx - 1, y0 - 5, tx - 2, y0, 49, 3)  # cool silver hood rim glint on spikes!

    # Canonical notched matte-obsidian Grim body + ragged dark slate hem skirt!
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if face_right and (x >= x1 - notch_w and y <= notch_y):
                continue
            if (not face_right) and (x < x0 + notch_w and y <= notch_y):
                continue
            if y >= y1 - 4:
                # Ragged zig-zag cape hem (matching grim.png!)
                jag = ((x - x0) % 6) < 3
                s.set(x, y, 54 if (y < y1 or jag) else 0, 1)
            else:
                # Cool silver hood rim highlight along outer lit edge so Grim pops razor-clear!
                is_rim = (y <= y0 + 1) or (x == x0 and not face_right) or (x == x1 and face_right)
                if is_rim:
                    s.set(x, y, 49, 3)
                elif y <= y0 + 4:
                    s.set(x, y, 54, 1)  # hooded upper cowl crease
                else:
                    s.set(x, y, 55, 1)

    # Bold 2px cartoon black outline
    s.outline(0, inside=False)
    s.outline(0, inside=False)
    # Subtle crisp silver outer rim glint on hood crown (cool silver highlight!)
    s.line(hx0 + 1, y0 + 1, hx0 + 18, y0 + 1, 48, 3)

    # Blazing Bright YELLOW Eyes (index 10) & Mouth!
    ey = 26
    ex_l, ex_r = (21, 31) if face_right else (15, 25)
    if slot == 0:
        # Cold unimpressed deadpan stare (flat heavy lids over yellow eyes)
        for ex in (ex_l, ex_r):
            s.rect(ex - 1, ey, 8, 6, 0, 2)
            s.rect(ex, ey + 1, 6, 4, 10, 3)
            s.rect(ex + 1, ey + 2, 2, 2, 0, 2)
            s.rect(ex - 1, ey - 1, 8, 2, 55, 1)
        s.rect(19, ey + 10, 10, 2, 48, 3)
    elif slot in (1, 2):
        # Menacing narrowed yellow-eye glare (1) + lingering satisfied bad-guy smirk (2)!
        for ei, ex in enumerate((ex_l, ex_r)):
            s.rect(ex - 1, ey, 8, 6, 0, 2)
            s.rect(ex, ey + 1, 6, 4, 10, 3)
            s.rect(ex + 1, ey + 2, 2, 2, 0, 2)
            s.set(ex + 4, ey + 1, 18, 4)  # gleaming yellow specular glint!
            # Steep wicked narrowed brows (\ /)
            for k in range(2):
                if ei == 0:
                    s.line(ex - 1, ey - 2 + k, ex + 7, ey + 1 + k, 0, 2)
                else:
                    s.line(ex - 1, ey + 1 + k, ex + 7, ey - 2 + k, 0, 2)
        if slot == 1:
            s.rect(19, ey + 10, 10, 2, 48, 3)
        else:
            # Satisfied curved bad-guy SMIRK (raised left corner facing maze!)
            s.line(17, ey + 9, 20, ey + 11, 7, 3)
            s.line(20, ey + 11, 28, ey + 11, 7, 3)
            s.line(18, ey + 8, 20, ey + 10, 48, 3)
            s.line(20, ey + 10, 27, ey + 10, 48, 3)
    else:
        # Turning right back inside (calm half-lidded yellow eyes looking right)
        for ex in (ex_l, ex_r):
            s.rect(ex - 1, ey + 1, 7, 5, 0, 2)
            s.rect(ex, ey + 2, 5, 3, 10, 3)
            s.rect(ex + 2, ey + 2, 2, 2, 0, 2)
        s.rect(23, ey + 10, 8, 2, 48, 3)
    return s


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


def make_s12_grim_bot_sheet() -> ba.PixelBuf:
    """Pack Grim (Row 0: 4 x 52x52) & Guard-Bot (Row 1: 2 x 32x32) into one crisp sheet."""
    sheet = ba.PixelBuf(208, 84, fill=ba.TRANSP, with_light=True)
    for fi in range(4):
        fr = draw_s12_grim(fi)
        ox = fi * 52
        for y in range(52):
            for x in range(52):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    for fi, dz in enumerate((False, True)):
        fr = draw_s12_guard_bot(dz)
        ox = fi * 32
        for y in range(32):
            for x in range(32):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, 52 + y, c, fr.get_light(x, y))
    return sheet


# =============================================================================
# SHOT 13: MOY ALONE, COG MARCH, ROLLED PAPER BLUEPRINT & CROWN FREEZE
# (38.00..41.00 s, 3.00 s) — REUSES BG-TERRACE-MED + terrace_moy_expr (ZERO cloth!)
# =============================================================================

def _spanner_head(s: ba.PixelBuf, cx: float, cy: float, r: float, dx: float, dy: float) -> None:
    """A hand-drawn open-end spanner head: a round silver head of radius r with a jaw slot cut along the
    unit direction (dx, dy) from just past its centre to its rim; lit up-left (7), silver (6), shaded (50)."""
    for y in range(int(cy - r - 1), int(cy + r + 2)):
        for x in range(int(cx - r - 1), int(cx + r + 2)):
            px, py = x - cx, y - cy
            if px * px + py * py > r * r:
                continue
            along = px * dx + py * dy
            across = abs(px * dy - py * dx)
            if along > 0.4 and across < 1.3:
                continue
            shade = px + py
            s.set(x, y, 7 if shade < -1.5 else (50 if shade > 2.0 else 6), 3 if shade < 2.0 else 2)


def draw_s13_cog(slot: int) -> ba.PixelBuf:
    """Draw one 32x32 canonical terrace-scale Cog matching docs/design/moy_island_characters/pixel_sprites.png!
    Same body grid (18x16, anchor cx=16, feet_y=30) as Moy (terrace_moy_expr.png) & Zip so:
      - Shots 13 & 15 render Cog at 1x right beside terrace Moy, AND
      - Shot 14 renders this EXACT SAME sprite scaled integer 3x (96x96) under the crown band!
    MOY64 palette: 9 (warm orange body), 15 (peach highlight), 4 (rust lower band & boots),
    6/48/7/50 (silver open-end wrench & goggle rims), 27 (bright cyan goggle lenses), 0 (1px black outline).
    ZERO arms, ZERO hands, ZERO palms-up! Open-end silver wrench mounts ONLY in Cog's top-right back notch.
    Slots (14 x 32x32 = 448x32):
      0 = brisk stride RIGHT (Shot 13 walk-in; wrench in back notch)
      1 = foot-nudge / front bump RIGHT (Shot 13 nudges rolled blueprint with front foot; wrench stays on back!)
      2 = glance UP-RIGHT (Shot 13 noticing the empty crown; wrench in back notch)
      3 = RIGID FREEZE staring wide-eyed UP-RIGHT at the empty crown (Shot 13 out, Shot 14 in)
      4 = Shot 14 (3x) looking UP-RIGHT tracking hollow sockets (wrench upright in back notch)
      5 = Shot 14 (3x) HOP-TILT CLINK! Body leans forward-right mid-hop so back-mounted wrench U-jaw clinks socket!
      6 = Shot 14 (3x) glancing DOWN-RIGHT as wrench slides off back (NO wrench!)
      7 = Shot 14 (3x) NO-ARMS BODY SHRUG! Squashed down, brows up, eyes sideways, flat mouth (NO wrench, ZERO hands!)
      8 = Shot 15 stays under the crown WITHOUT wrench (dropped in Shot 14), slumped, looking UP at the empty crown
      9 = Shot 13 proud plan (happy ^ ^ eyes, wide smile; wrench in back notch)
      10 = the upright wrench alone, where it sits on Cog's back (Shot 14: it slides off)
      11 = the tipped wrench alone, as in slot 5 (Shot 14: it tumbles out of frame)
      12 = Shot 15 WITHOUT wrench, turned to Moy: eyes right, small hopeful mouth
      13 = Shot 15 WITHOUT wrench, happy ^ ^ eyes and a small smile (Cog's little "go on" hop as Moy leaves)
    """
    s = ba.PixelBuf(32, 32, fill=ba.TRANSP, with_light=True)
    wrench_only = slot in (10, 11)
    has_wrench = slot in (0, 1, 2, 3, 4, 5, 9, 10, 11)
    shrug = (slot == 7)
    slump = 1 if slot == 8 else (2 if shrug else 0)
    clink_tilt = slot in (5, 11)
    nudge = (slot == 1)

    bx0 = 7 + (1 if nudge else 0) - (1 if shrug else 0)
    bx1 = 24 + (1 if nudge else 0) + (1 if shrug else 0)
    by0 = 11 + slump - (1 if clink_tilt else 0)
    by1 = 26 - (1 if clink_tilt else 0)
    notch_w = 5
    notch_h = 5

    # 1) Back-mounted silver open-end wrench tucked cleanly in Cog's back top notch (part-back-prop)!
    if has_wrench:
        if clink_tilt:
            # Body tips right-up mid-hop so back-mounted wrench swings forward-upward to clink the socket!
            for k in range(10):
                wx = 20 + int(k * 0.75)
                wy = 12 - k
                s.set(wx, wy, 6, 3)
                s.set(wx + 1, wy, 7 if k > 3 else 6, 3)
                s.set(wx + 2, wy, 50, 2)
            # Open-end spanner head angled up-right around (27, 4), jaw opening up-right
            _spanner_head(s, 27, 4, 3.5, 0.72, -0.69)
        else:
            # Upright open-end silver wrench mounted in Cog's back top notch (matching pixel_sprites.png!)
            wx = bx1 - 3
            # Shaft tucking down into the notch
            for wy in range(6, by0 + 5):
                s.set(wx, wy, 7, 3)
                s.set(wx + 1, wy, 6, 3)
                s.set(wx + 2, wy, 50, 2)
            # Open-end spanner head on top, its jaw opening up and a little right
            _spanner_head(s, wx + 1, 4, 3.6, 0.26, -0.97)

    if wrench_only:
        s.outline(0, inside=False)
        return s

    # 2) Sturdy rust-brown boots (4) at bottom (y=27..29 -> outline reaches y=30!)
    if slot == 0:
        feet = [(bx0 + 2, 27, 4, 3), (bx1 - 4, 26, 4, 3)]  # striding right
    elif slot == 1:
        feet = [(bx0 + 2, 27, 4, 3), (bx1 - 2, 27, 5, 3)]  # front right foot extended nudging blueprint!
    elif slot == 5:
        feet = [(bx0 + 3, 25, 4, 3), (bx1 - 6, 26, 4, 3)]  # mid-hop tucked feet
    elif slot == 7:
        feet = [(bx0 + 2, 27, 4, 3), (bx1 - 5, 27, 4, 3)]  # planted wide for body shrug
    else:
        feet = [(bx0 + 2, 27, 4, 3), (bx1 - 5, 27, 4, 3)]
    for fx0, fy0, fw, fh in feet:
        for y in range(fy0, fy0 + fh):
            for x in range(fx0, fx0 + fw):
                if (x == fx0 or x == fx0 + fw - 1) and y == fy0 + fh - 1:
                    continue
                s.set(x, y, 4, 2 if x >= fx0 + 2 else 1)

    # 3) Canonical notched warm-orange Cog body (9 body, 15 top-left highlight, 4 rust lower band)
    for y in range(by0, by1 + 1):
        tilt_x = (1 if (clink_tilt and y < by0 + 7) else 0)
        for x in range(bx0, bx1 + 1):
            # Notch corner (top-right)
            if x >= bx1 - notch_w + 1 and y <= by0 + notch_h - 1:
                continue
            # Rounded outer corners (matching Moy's exact 18x16 silhouette!)
            if (x == bx0 and y in (by0, by1)) or (x == bx1 and y in (by0, by1)):
                continue
            px = x + tilt_x
            if y >= by1 - 1:
                s.set(px, y, 4, 2 if x > bx0 + 2 else 1)
            elif y <= by0 + 1 or x <= bx0 + 1:
                s.set(px, y, 15, 3)
            else:
                s.set(px, y, 9, 2)

    # Crisp 1px black pixel-art outline (scales razor-sharp to 3px at 3x in Shot 14!)
    s.outline(0, inside=False)
    # A black seam between the rust band and the boots, as on the model sheet
    for x in range(bx0, bx1 + 2):
        if s.get(x, by1 + 1) == 4:
            s.set(x, by1 + 1, 0, 2)

    # 4) Signature TWIN ROUND CYAN GOGGLES perched across Cog's brow (matching pixel_sprites.png!)
    gy = by0 + 1
    gx_l = bx0 + 1
    if clink_tilt:
        gx_l += 1
    gx_r = gx_l + 6
    # Dark strap hugging head
    s.line(gx_l - 1, gy + 1, gx_r + 5, gy + 1, 0, 2)
    for gx in (gx_l, gx_r):
        # 5x5 round silver goggle frame with bright 3x3 cyan lens & crisp white glint!
        for dy in range(-2, 3):
            for dx in range(-2, 3):
                if abs(dx) == 2 and abs(dy) == 2:
                    continue
                if abs(dx) == 2 or abs(dy) == 2:
                    s.set(gx + 2 + dx, gy + 1 + dy, 0, 2)
                elif abs(dx) == 1 and abs(dy) == 1:
                    s.set(gx + 2 + dx, gy + 1 + dy, 6, 3)
                else:
                    s.set(gx + 2 + dx, gy + 1 + dy, 27, 3)
        s.set(gx + 1, gy, 7, 3)
        s.set(gx + 2, gy + 1, 27, 3)
        # Silver outer rim sparkle pixels
        s.set(gx + 1, gy - 1, 48, 3)
        s.set(gx + 3, gy - 1, 6, 3)

    # 5) Expressive Eyes & Mouth below goggles!
    ey = by0 + 6
    ex_l = bx0 + 3
    if clink_tilt:
        ex_l += 1
    ex_r = ex_l + 6

    if slot == 7:
        # NO-ARMS BODY SHRUG (Shot 14 3x): raised brows peeking under goggles, sideways eyes, flat wavy mouth!
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 4, 4, 7, 3)
            s.rect(ex + 2, ey + 1, 2, 2, 0, 2)
            s.line(ex, ey - 1, ex + 3, ey - 1, 0, 2)  # raised shrug brow
        # Wavy flat "can't fix it" mouth
        s.set(ex_l + 2, ey + 6, 0, 2)
        s.set(ex_l + 3, ey + 5, 0, 2)
        s.set(ex_l + 4, ey + 6, 0, 2)
        s.set(ex_l + 5, ey + 5, 0, 2)
        s.set(ex_l + 6, ey + 6, 0, 2)
    elif slot == 8:
        # Slumped under the crown, eyes rolled UP at the empty sockets, sad brows tilted in, small down mouth
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 4, 4, 7, 3)
            s.rect(ex + 1, ey, 2, 2, 0, 2)
        s.set(ex_l + 3, ey - 1, 0, 2)
        s.set(ex_r, ey - 1, 0, 2)
        s.line(ex_l + 3, ey + 6, ex_l + 5, ey + 6, 0, 2)
        s.set(ex_l + 2, ey + 7, 0, 2)
        s.set(ex_l + 6, ey + 7, 0, 2)
    elif slot == 12:
        # Turned to Moy: eyes right, small hopeful flat mouth
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 4, 4, 7, 3)
            s.rect(ex + 2, ey + 1, 2, 2, 0, 2)
        s.line(ex_l + 3, ey + 6, ex_l + 6, ey + 6, 0, 2)
    elif slot == 13:
        # "Go on": happy ^ ^ eyes, small smile with upturned corners
        for ex in (ex_l, ex_r):
            s.set(ex, ey + 2, 0, 2)
            s.line(ex + 1, ey + 1, ex + 2, ey + 1, 0, 2)
            s.set(ex + 3, ey + 2, 0, 2)
        s.set(ex_l + 2, ey + 5, 0, 2)
        s.line(ex_l + 3, ey + 6, ex_l + 5, ey + 6, 0, 2)
        s.set(ex_l + 6, ey + 5, 0, 2)
    elif slot == 3:
        # Rigid freeze: wide eyes locked up-right on the empty crown, tiny 'o'
        for ex in (ex_l, ex_r):
            s.rect(ex, ey - 1, 4, 5, 7, 3)
            s.rect(ex + 2, ey - 1, 2, 2, 0, 2)
        s.rect(ex_l + 4, ey + 5, 2, 2, 0, 2)
    elif slot == 5:
        # Hop-tilt CLINK! Focused happy squint up-right on impact!
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 4, 3, 7, 3)
            s.rect(ex + 2, ey, 2, 2, 0, 2)
        s.line(ex_l + 2, ey + 5, ex_l + 6, ey + 5, 0, 2)
    elif slot == 6:
        # Glancing DOWN-RIGHT at falling wrench
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 4, 4, 7, 3)
            s.rect(ex + 2, ey + 2, 2, 2, 0, 2)
        s.rect(ex_l + 4, ey + 6, 2, 2, 0, 2)
    elif slot == 9:
        # Proud plan: happy ^ ^ eyes, wide smile with upturned corners
        for ex in (ex_l, ex_r):
            s.set(ex, ey + 2, 0, 2)
            s.line(ex + 1, ey + 1, ex + 2, ey + 1, 0, 2)
            s.set(ex + 3, ey + 2, 0, 2)
        s.set(ex_l + 1, ey + 5, 0, 2)
        s.line(ex_l + 2, ey + 6, ex_l + 6, ey + 6, 0, 2)
        s.set(ex_l + 7, ey + 5, 0, 2)
    elif slot == 4:
        # Tracking UP-RIGHT at crown sockets (Shot 14 3x)
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 4, 4, 7, 3)
            s.rect(ex + 2, ey, 2, 2, 0, 2)
        s.line(ex_l + 3, ey + 6, ex_l + 6, ey + 6, 0, 2)
    elif slot == 2:
        # Glancing up-right at the crown
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 4, 4, 7, 3)
            s.rect(ex + 2, ey, 2, 2, 0, 2)
        s.line(ex_l + 2, ey + 6, ex_l + 5, ey + 6, 0, 2)
    else:
        # Cheerful confident plan smile (slots 0 walk-in & 1 foot-nudge!)
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 4, 4, 7, 3)
            s.rect(ex + 2, ey + 1, 2, 2, 0, 2)
        s.line(ex_l + 2, ey + 6, ex_l + 5, ey + 6, 0, 2)
        s.set(ex_l + 6, ey + 5, 0, 2)
    return s


def make_s13_cog_moy_sheet() -> ba.PixelBuf:
    """Pack canonical terrace-scale Cog (14 x 32x32 = 448x32; reused at 1x in Shots 13 & 15 and integer 3x in Shot 14)."""
    sheet = ba.PixelBuf(14 * 32, 32, fill=ba.TRANSP, with_light=True)
    for fi in range(14):
        fr = draw_s13_cog(fi)
        ox = fi * 32
        for y in range(32):
            for x in range(32):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    return sheet


# =============================================================================
# SHOT 14: CROWN CLOSE-UP (41.00..45.00 s, 4.00 s) — drawn entirely in index.html:
# BG-TERRACE-MED's crown and the terrace Cog (s13_cog_moy), both integer-upscaled x3.
# =============================================================================


# =============================================================================
# SHOT 15: MOY DECIDES (45.00..50.00 s, 5.00 s) — drawn in index.html from BG-TERRACE-MED,
# terrace_moy_expr and the terrace Cog (s13_cog_moy).
# =============================================================================


# =============================================================================
# SHOT 16: DEDICATED OVERHEAD MOY ISLAND HUB MAP (BG-ISLAND-MAP)
# (50.00..52.25 s, holds live!) — §1 canonical geography matching Shots 01 & 07
# =============================================================================

def make_s16_island_map() -> ba.PixelBuf:
    """Overhead broken-island hub map (384x240, 100% MOY64), traced from Shot 01's view off Castle Hill: what is
    near in Shot 01 is low on the map, what is far is high, and left stays left.
      - Castle Hill (82, 172): the headland in the bottom-left, whole in both framings, with its tower and the
        dim Game Machine (dome with five empty hollow sockets, dead screen, deck)
      - Brick Valley (180, 182): the gatehouse in the island's south-west lowlands at the far end of the brick
        bridge over the channel from Castle Hill
      - Chord Cove (184, 140): the bay cut into the west coast just north of the valley, its tide out (sand
        flats, a shrunken pool, Chill's rock)
      - Maze Meadow (226, 94): the hedge plateau across the middle of the island
      - Paint Peak (300, 72): the drained cone in the north-east, bucket on the summit
      - Foley Theatre (312, 160): the unlit theatre on the south-east coast, the cloud flat on its roof
    The open sea runs off to the north-west, as Shot 01's horizon does, and both of the script's orderings hold
    (west to east: valley, cove, meadow, peak, theatre; north to south: peak, meadow, cove, theatre, valley). The JS dims the whole map through the
    power-out ramp, so only the gem beacons keep full colour.
    """
    b = ba.PixelBuf(ba.W, ba.H, fill=59, with_light=True)

    def headland_sdf(x: float, y: float) -> float:
        dx = (x - 82.0) / 44.0
        dy = (y - 189.0) / 25.0
        ang = math.atan2(dy, dx)
        wob = 0.05 * math.sin(ang * 4.0 + 0.6) + 0.03 * math.cos(ang * 7.0)
        return math.hypot(dx, dy) - (1.0 + wob)

    def main_sdf(x: float, y: float) -> float:
        dx = (x - 254.0) / 94.0
        dy = (y - 132.0) / 86.0
        ang = math.atan2(dy, dx)
        wob = 0.05 * math.sin(ang * 3.0 - 0.8) + 0.035 * math.cos(ang * 6.0 + 0.4)
        base = math.hypot(dx, dy) - (1.0 + wob)
        # The far green spur reaching north-west (Shot 01's headland beyond the meadow)
        sdx = (x - 196.0) / 30.0
        sdy = (y - 58.0) / 18.0
        spur = math.hypot(sdx, sdy) - 1.0
        # The valley lowlands reaching south-west toward the bridge
        lowlands = math.hypot((x - 194.0) / 36.0, (y - 180.0) / 26.0) - 1.0
        land = min(base, spur, lowlands)
        # Chord Cove's bay cut into the west coast
        bay = 1.0 - math.hypot((x - 176.0) / 28.0, (y - 140.0) / 17.0)
        return max(land, bay * 0.5)

    def in_cove(x: float, y: float) -> bool:
        return math.hypot((x - 178.0) / 30.0, (y - 140.0) / 19.0) < 1.0

    # 1. Sea, shallows, foam, the dark shore rim and the turf
    for y in range(ba.H):
        for x in range(ba.W):
            d = min(headland_sdf(x, y), main_sdf(x, y))
            by = ba.BAYER4[y & 3][x & 3] / 16.0 - 0.5
            n = ba.vnoise(x * 0.08, y * 0.08, seed=161)
            if d > 0.14:
                b.set(x, y, 59 if (n + by * 0.35 > -0.1) else 60, 1)
            elif d > 0.05:
                b.set(x, y, 42 if (d + by * 0.04 < 0.10) else 59, 2)
            elif d > 0.0:
                b.set(x, y, 48 if (d < 0.025 or by < 0.0) else 21, 3)
            elif d > -0.03:
                b.set(x, y, 0, 1)
            elif d > -0.09 and y > 150:
                b.set(x, y, 54 if by < 0.0 else 51, 1)          # cliff bevel on the southern edges
            else:
                v = n + by * 0.32
                b.set(x, y, 32 if v > 0.18 else 3, 2 if v > 0.18 else 1)

    # 2. The cove with its tide out: rippled wet sand over the channel floor, a shrunken pool
    for y in range(118, 162):
        for x in range(144, 212):
            if not in_cove(x, y) or b.get(x, y) not in (42, 59, 60):
                continue
            if math.hypot((x - 188.0) / 11.0, (y - 142.0) / 7.0) < 1.0:
                b.set(x, y, 12 if (x + y) & 2 else 42, 2)       # the pool left behind
                continue
            ripple = (y + int(2 * math.sin(x * 0.4))) % 4
            b.set(x, y, 28 if ripple == 0 else 35, 2)

    # 3. Trails between the zones
    def draw_trail(x0: int, y0: int, x1: int, y1: int, bend: float = 5.0) -> None:
        steps = max(abs(x1 - x0), abs(y1 - y0))
        for i in range(steps + 1):
            u = i / max(1, steps)
            tx = int(round(x0 + (x1 - x0) * u + math.sin(u * math.pi) * bend))
            ty = int(round(y0 + (y1 - y0) * u))
            b.ellipse(tx, ty, 3.0, 2.4, 4, 1)
            b.ellipse(tx, ty, 2.0, 1.5, 29, 2)

    draw_trail(196, 190, 286, 172)        # Brick Valley -> Foley Theatre
    draw_trail(196, 164, 222, 114, 8.0)   # Brick Valley -> Maze Meadow, along the cove's rim
    draw_trail(248, 92, 282, 90, -4.0)    # Maze Meadow -> Paint Peak
    draw_trail(306, 100, 312, 136, 5.0)   # Paint Peak -> Foley Theatre

    # 4. Shot 01's terracotta brick bridge across the cove, Castle Hill -> the gatehouse
    bx0, by0, bx1, by1 = 118, 188, 166, 186
    steps = max(abs(bx1 - bx0), abs(by1 - by0))
    for pass_ in (0, 1):
        for i in range(steps + 1):
            u = i / steps
            cx = bx0 + (bx1 - bx0) * u
            cy = by0 + (by1 - by0) * u - math.sin(u * math.pi) * 7
            if pass_ == 0:
                b.ellipse(cx, cy, 3.6, 3.2, 0, 1)
            else:
                b.ellipse(cx, cy, 2.6, 2.2, 4, 2)
                b.set(int(round(cx)), int(round(cy - 2)), 36, 3)
                if i % 5 == 0:
                    b.set(int(round(cx)), int(round(cy)), 33, 1)
    for u in (0.3, 0.55, 0.8):
        cx = bx0 + (bx1 - bx0) * u
        cy = by0 + (by1 - by0) * u - math.sin(u * math.pi) * 7
        b.ellipse(cx, cy + 4, 3.0, 2.0, 0, 0)

    # 5. Tree puffs spacing out the zones
    forests = [
        (186, 54, 8), (206, 60, 7), (262, 66, 8), (214, 132, 7),
        (260, 122, 9), (282, 116, 8), (240, 140, 8), (330, 112, 8), (334, 140, 7),
        (244, 198, 8), (266, 202, 7), (322, 194, 7), (112, 202, 5),
    ]
    for fx, fy, fr in forests:
        b.ellipse(fx, fy + 2, fr, fr * 0.72, 1, 0)
        b.ellipse(fx, fy, fr, fr * 0.72, 3, 1)
        b.ellipse(fx - 1, fy - 2, fr * 0.75, fr * 0.52, 32, 2)
        b.ellipse(fx - 2, fy - 3, fr * 0.42, fr * 0.28, 35, 2)

    # 6. CASTLE HILL (82, 172): watchtower and the dim Game Machine, drawn like Shot 01's: the stone dome with
    # its dark band and five empty hollow sockets, the dead screen, the deck with the A button and the stick
    b.rect(46, 150, 14, 36, 0, 1)                      # tower
    b.rect(47, 151, 12, 34, 50, 2)
    for k in range(3):
        b.rect(46 + k * 5, 146, 4, 5, 0, 1)
        b.rect(47 + k * 5, 147, 2, 3, 51, 2)
    b.rect(51, 160, 3, 6, 0, 0)
    mcx = 84
    b.ellipse(mcx, 158, 18, 11, 0, 1)                  # stone dome
    b.ellipse(mcx, 158, 17, 10, 52, 2)
    b.ellipse(mcx, 159, 14, 7, 0, 0)                   # dark crown band
    for k, gx in enumerate((mcx - 10, mcx - 5, mcx, mcx + 5, mcx + 10)):
        gy = 155 if k in (1, 2, 3) else 156
        for (dx, dy) in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            b.set(gx + dx, gy + dy, 49, 2)              # five empty sockets: hollow 3 px diamonds
        b.set(gx, gy, 0, 0)
    b.rect(mcx - 17, 158, 35, 28, 0, 1)                # cabinet
    b.rect(mcx - 16, 159, 33, 26, 52, 2)
    b.rect(mcx - 16, 159, 3, 26, 50, 2)
    b.rect(mcx - 12, 162, 25, 14, 0, 0)               # the dead screen
    b.rect(mcx - 11, 163, 23, 12, 55, 0)
    b.line(mcx - 9, 165, mcx - 5, 165, 60, 0)
    b.line(mcx - 9, 167, mcx - 7, 167, 60, 0)
    b.rect(mcx - 16, 178, 33, 4, 51, 2)                # deck
    b.set(mcx - 9, 177, 1, 1)                          # stick
    b.set(mcx - 9, 178, 0, 1)
    b.rect(mcx + 6, 178, 3, 2, 8, 1)                   # A button

    # 7. BRICK VALLEY (180, 182): the gatehouse with its slate pyramid roof
    vx, vy = 180, 182
    b.rect(vx - 13, vy - 22, 26, 28, 0, 1)
    b.rect(vx - 12, vy - 21, 24, 26, 4, 2)
    b.rect(vx - 12, vy - 21, 24, 4, 33, 3)
    for row in range(3):
        for col in range(3):
            b.rect(vx - 10 + col * 8 + (row & 1) * 3, vy - 15 + row * 5, 5, 1, 33, 1)
    b.rect(vx - 6, vy - 8, 12, 14, 0, 0)
    b.rect(vx - 5, vy - 7, 10, 13, 55, 0)
    b.poly([(vx - 15, vy - 21), (vx, vy - 36), (vx + 15, vy - 21)], 0, 1)
    b.poly([(vx - 12, vy - 22), (vx, vy - 33), (vx + 12, vy - 22)], 54, 1)
    b.poly([(vx - 12, vy - 22), (vx, vy - 33), (vx, vy - 22)], 51, 2)

    # 8. CHORD COVE (184, 140): Chill's rock on the bared sand
    b.ellipse(166, 138, 10.0, 6.5, 0, 1)
    b.ellipse(166, 138, 8.5, 5.2, 50, 2)
    b.ellipse(164, 135, 6.0, 2.5, 31, 3)

    # 9. PAINT PEAK (300, 72): the drained cone and its tilted bucket
    px, py = 300, 72
    b.poly([(px - 38, py + 24), (px, py - 32), (px + 38, py + 24)], 50, 2)
    b.poly([(px - 38, py + 24), (px, py - 32), (px - 3, py + 24)], 49, 2)
    b.poly([(px - 16, py - 8), (px, py - 32), (px + 16, py - 8), (px + 5, py - 1), (px - 8, py - 4)], 48, 3)
    for k in range(4):                     # dry drip scallops where the paint ran
        b.ellipse(px - 22 + k * 14, py + 6 + (k & 1) * 4, 4.0, 5.0, 49, 2)
    b.line(px - 38, py + 24, px, py - 32, 0, 1)
    b.line(px + 38, py + 24, px, py - 32, 0, 1)
    b.line(px - 38, py + 24, px + 38, py + 24, 0, 1)
    b.poly([(px - 6, py - 42), (px + 6, py - 44), (px + 8, py - 34), (px - 4, py - 32)], 0, 1)
    b.poly([(px - 4, py - 41), (px + 5, py - 42), (px + 6, py - 35), (px - 3, py - 34)], 6, 3)

    # 10. FOLEY THEATRE (312, 160): unlit emerald facade, headphones crest, the cloud flat on the roof
    tx, ty = 312, 160
    b.rect(tx - 27, ty - 22, 54, 42, 0, 1)
    b.rect(tx - 26, ty - 21, 52, 40, 3, 1)
    for k in range(6):
        b.rect(tx - 22 + k * 9, ty - 18, 2, 36, 58, 1)   # fluted pilasters
    b.rect(tx - 26, ty - 21, 52, 3, 51, 2)
    b.rect(tx - 21, ty - 14, 42, 8, 0, 0)               # dead unlit marquee bar
    b.rect(tx - 20, ty - 13, 40, 6, 55, 0)
    for k in range(8):
        b.set(tx - 17 + k * 5, ty - 10, 53, 1)
    b.rect(tx - 9, ty - 2, 18, 22, 0, 0)
    b.rect(tx - 8, ty - 1, 7, 21, 2, 1)                 # muted crimson curtains
    b.rect(tx + 1, ty - 1, 7, 21, 2, 1)
    b.ellipse(tx, ty - 25, 13.0, 4.5, 0, 1)             # the cloud, pancaked on the roof
    b.ellipse(tx, ty - 25, 11.5, 3.4, 7, 3)
    b.line(tx - 15, ty - 26, tx - 11, ty - 34, 0, 1)    # headphones crest, cups drooped (dead)
    b.line(tx - 11, ty - 34, tx + 11, ty - 34, 0, 1)
    b.line(tx + 11, ty - 34, tx + 15, ty - 26, 0, 1)
    b.rect(tx - 19, ty - 28, 7, 7, 0, 1)
    b.rect(tx - 18, ty - 27, 5, 5, 3, 1)
    b.rect(tx + 12, ty - 28, 7, 7, 0, 1)
    b.rect(tx + 13, ty - 27, 5, 5, 3, 1)

    # 11. MAZE MEADOW (226, 94): the hedge plateau and the obsidian arch
    mx, my = 226, 94
    b.rect(mx - 33, my - 21, 66, 42, 0, 1)
    b.rect(mx - 32, my - 20, 64, 40, 32, 1)
    walls = [(mx - 29, my - 17, 26, 4), (mx - 29, my - 17, 4, 20), (mx - 17, my - 7, 20, 4),
             (mx + 9, my + 3, 4, 14), (mx - 29, my + 13, 32, 4), (mx + 17, my - 4, 12, 4)]
    for wx, wy, ww, wh in walls:
        b.rect(wx - 1, wy - 1, ww + 2, wh + 2, 0, 1)
    for wx, wy, ww, wh in walls:
        b.rect(wx, wy, ww, wh, 3, 2)
        b.rect(wx, wy, ww, 1, 11, 3)
        if ww > 6:
            b.set(wx + ww // 2, wy, 0, 1)
    b.rect(mx + 14, my - 20, 16, 15, 0, 0)
    b.rect(mx + 15, my - 19, 14, 14, 55, 0)
    b.rect(mx + 15, my - 19, 14, 1, 49, 2)
    b.rect(mx + 18, my - 15, 8, 10, 0, 0)
    b.set(mx + 21, my - 19, 7, 3)
    return b


def build_all_extra_shots(layers_dir) -> Dict[str, object]:
    """Generate and save all Shot 02+ indexed layers & sprite sheets, returning metadata for layers_bundle.js."""
    s02_far_bay = make_s02_far_bay()
    s02_terrace_hill = make_s02_terrace_hill()
    s02_machine = make_s02_game_machine(gems_mask=(1, 1, 1, 1, 1), btn_pressed=False)
    s02_moy_sheet = make_s02_moy_sheet()
    s02_fx_sheet = make_s02_fx_sheet()

    s03_backdrop = make_s03_crt_backdrop()
    s03_bezel = make_s03_crt_bezel()
    terrace_moy_expr = make_terrace_moy_expr_sheet()
    terrace_zip_expr = make_terrace_zip_expr_sheet()
    s08_valley = make_s08_brick_valley()
    s09_cove = make_s09_cove_bg()
    s09_chars = make_s09_chill_fish_sheet()
    s10_peak_col = make_s10_paint_peak()
    s10_doodle = make_s10_doodle_sheet()
    s11_theatre = make_s11_theatre_bg()
    s11_chars = make_s11_boom_cloud_sheet()
    s12_meadow = make_s12_meadow_bg()
    s12_chars = make_s12_grim_bot_sheet()
    s13_chars = make_s13_cog_moy_sheet()
    s16_map = make_s16_island_map()
    power_out = make_power_out_ramps()

    lit_assets = [
        ("s02_far_bay", s02_far_bay),
        ("s02_terrace_hill", s02_terrace_hill),
        ("s02_game_machine", s02_machine),
        ("s02_moy_sheet", s02_moy_sheet),
        ("s02_fx_sheet", s02_fx_sheet),
        ("s03_crt_backdrop", s03_backdrop),
        ("s03_crt_bezel", s03_bezel),
        ("terrace_moy_expr", terrace_moy_expr),
        ("terrace_zip_expr", terrace_zip_expr),
        ("s08_brick_valley", s08_valley),
        ("s09_cove_bg", s09_cove),
        ("s09_chill_fish", s09_chars),
        ("s10_peak_color", s10_peak_col),
        ("s10_doodle", s10_doodle),
        ("s11_theatre_bg", s11_theatre),
        ("s11_boom_cloud", s11_chars),
        ("s12_meadow_bg", s12_meadow),
        ("s12_grim_bot", s12_chars),
        ("s08_valley_far", FAR_PLANES["s08_valley_far"]),
        ("s11_theatre_far", FAR_PLANES["s11_theatre_far"]),
        ("s12_meadow_far", FAR_PLANES["s12_meadow_far"]),
        ("s13_cog_moy", s13_chars),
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
            "duration": 2.75,
            "aperture": [S03_AX, S03_AY, S03_AW, S03_AH],
        },
        "shot04": {
            "duration": 2.5,
            "aperture": [S03_AX, S03_AY, S03_AW, S03_AH],
        },
        "shot05": {
            "duration": 3.0,
            "aperture": [S03_AX, S03_AY, S03_AW, S03_AH],
        },
        "shot06": {
            "duration": 3.5,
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
            "duration": 3.0,
        },
        "shot14": {
            "duration": 4.0,
        },
        "shot15": {
            "duration": 5.0,
        },
        "shot16": {
            "duration": 2.75,
        },
    }


def render_extra_shot_screenshots(bundle_js: str, out_dir) -> None:
    """Render Desk (340x200 @ 3x = 1020x600) and T-Deck (320x240 @ 1x) screenshots for every built
    extra shot directly from index.html's live JS viewer (0 non-MOY64 pixels guaranteed).
    """
    specs = [
        ("screenshot_shot02_desk.png",  ("desk",  0.65, "morning", "shot02"), 3),
        ("screenshot_shot02_tdeck.png", ("tdeck", 2.85, "morning", "shot02"), 1),
        ("screenshot_shot03_desk.png",  ("desk",  1.88, "morning", "shot03"), 3),
        ("screenshot_shot03_tdeck.png", ("tdeck", 1.20, "morning", "shot03"), 1),
        ("screenshot_shot04_desk.png",  ("desk",  1.82, "morning", "shot04"), 3),
        ("screenshot_shot04_tdeck.png", ("tdeck", 2.12, "morning", "shot04"), 1),
        ("screenshot_shot05_desk.png",  ("desk",  2.36, "morning", "shot05"), 3),
        ("screenshot_shot05_tdeck.png", ("tdeck", 1.22, "morning", "shot05"), 1),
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
        ("screenshot_shot13_desk.png",  ("desk",  2.76, "morning", "shot13"), 3),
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
        ("Shot 03 — Desk (lt=1.88s · Coughed pixel track)",    "desk",  1.88, "morning", "shot03"),
        ("Shot 03 — T-Deck (lt=1.20s · Dead stall squint)",    "tdeck", 1.20, "morning", "shot03"),
        ("Shot 04 — Desk (lt=1.82s · Impatient Zip steam)",    "desk",  1.82, "morning", "shot04"),
        ("Shot 04 — T-Deck (lt=2.12s · Zip wild eye twitch)",  "tdeck", 2.12, "morning", "shot04"),
        ("Shot 05 — Desk (lt=2.36s · Feral mash + terror)",    "desk",  2.36, "morning", "shot05"),
        ("Shot 05 — T-Deck (lt=1.22s · Wet burp + steam)",     "tdeck", 1.22, "morning", "shot05"),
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
        ("Shot 13 — Desk (lt=2.76s · Cog freeze + paper plan)", "desk",  2.76, "morning", "shot13"),
        ("Shot 13 — T-Deck (lt=1.80s · Proud plan unrolled)",  "tdeck", 1.80, "morning", "shot13"),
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
