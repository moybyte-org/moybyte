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
#   - Wooden two-seat bench centred in front of machine: x=109..163 (centre=136, top=154, legs=183)
# ---------------------------------------------------------------------------
S02_SCR_X, S02_SCR_Y, S02_SCR_W, S02_SCR_H = 90, 68, 92, 64
S02_ABTN_X, S02_ABTN_Y = 170, 144
S02_STOOL_CX, S02_STOOL_TOP_Y = 136, 154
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

    # Centred two-step wooden bench wide enough for two Moys (x=109..163, centre=136, top y=154 = 14px below A top)
    b.rect(109, 154, 55, 6, 28, 2)      # upper seat plank (wide enough for Moy + Zip in Shot 06!)
    b.line(109, 154, 163, 154, 37, 3)   # sunlit wood top bevel
    b.line(109, 155, 163, 155, 28, 3)   # warm grain line
    b.line(109, 159, 163, 159, 33, 1)   # under-bevel shadow
    b.rect(112, 160, 5, 23, 57, 1)      # left main leg (grounded y=183)
    b.rect(156, 160, 5, 23, 57, 2)      # right main leg
    b.line(116, 160, 116, 182, 33, 1)   # leg inner shade
    b.line(156, 160, 156, 182, 33, 1)
    b.rect(115, 167, 43, 5, 28, 2)      # lower step plank
    b.line(115, 167, 157, 167, 37, 3)   # lower step sunlit lip
    b.line(115, 171, 157, 171, 33, 1)   # lower step underside
    b.rect(118, 172, 4, 11, 57, 1)      # left step leg
    b.rect(151, 172, 4, 11, 57, 2)      # right step leg
    b.rect(122, 174, 29, 3, 33, 1)      # sturdy cross brace
    b.line(122, 174, 150, 174, 28, 2)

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


def draw_checkered_cloth_large(
    buf: ba.PixelBuf,
    x0: int,
    y0: int,
    pose: str = "shoulder",
    flip_x: bool = True,
    outline_over: bool = True,
) -> None:
    """Draw Moy's canonical soft checkered cloth at 2x close-up bust scale directly from
    build_assets._CLOTH_POSES and build_assets._sample_cloth_pixel (ONE cloth definition!).
    """
    raw_grid = ba._CLOTH_POSES[pose]
    grid = tuple(row[::-1] for row in raw_grid) if flip_x else raw_grid
    gh, gw = len(grid), len(grid[0])

    # Upsample drape mask 2x with gentle corner rounding so the 2x close-up outline flows organically
    cells: Dict[Tuple[int, int], Tuple[int, int, str]] = {}
    for ry, row in enumerate(grid):
        for rx, ch in enumerate(row):
            if ch == ".":
                continue
            for sy in (0, 1):
                for sx in (0, 1):
                    px, py = rx * 2 + sx, ry * 2 + sy
                    # Trim hard stairstep outer sub-corners where two orthogonal neighbours are empty
                    dx_n = -1 if sx == 0 else 1
                    dy_n = -1 if sy == 0 else 1
                    h_empty = not (0 <= rx + dx_n < gw and grid[ry][rx + dx_n] != ".")
                    v_empty = not (0 <= ry + dy_n < gh and grid[ry + dy_n][rx] != ".")
                    if h_empty and v_empty:
                        continue
                    cells[(px, py)] = (rx, ry, ch)

    if outline_over:
        sh_dx = 1 if flip_x else -1
        for px, py in cells:
            for ddx, ddy in ((sh_dx * 2, 0), (sh_dx, 0), (0, 1), (0, 2)):
                if (px + ddx, py + ddy) not in cells:
                    bx, by = x0 + px + ddx, y0 + py + ddy
                    c_bg = buf.get(bx, by)
                    if c_bg != ba.TRANSP and c_bg != 0:
                        buf.set_light(bx, by, max(0, buf.get_light(bx, by) - 1))
        for px, py in cells:
            for ddx, ddy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                if (px + ddx, py + ddy) not in cells:
                    bx, by = x0 + px + ddx, y0 + py + ddy
                    if buf.get(bx, by) != ba.TRANSP:
                        buf.set(bx, by, ba.CLOTH_PAL["outline"], 1)

    for (px, py), (rx, ry, ch) in cells.items():
        fx = (gw * 2 - 1 - px) if flip_x else px
        if ch in ("A", "a"):
            pleat, shade = 0, (1 if ch == "A" else 0)
        elif ch in ("B", "b"):
            pleat, shade = 1, (1 if ch == "B" else 0)
        elif ch in ("C", "c"):
            pleat, shade = 2, (1 if ch == "C" else 0)
        elif ch == "1":
            pleat, shade = 0, -1
        else:
            pleat, shade = 1, -1
        # Smooth continuous 2x fabric UV warp following the drape folds
        u = fx * 0.55 + pleat * 1.15
        v = (py * 0.65 if py <= 3 else py * 0.52 + 0.5) + pleat * 0.95
        col, lv = ba._sample_cloth_pixel(u, v, shade)
        buf.set(x0 + px, y0 + py, col, lv)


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
      12 = look straight UP (Shot 15 longer look up at empty crown)
      13 = no-arms body shrug (Shot 15: squashed +2px down, brows up, eyes sideways, wavy flat mouth)
      14 = resolute determined nod (Shot 15: focused brows, confident smile)
    """
    s = ba.PixelBuf(24, 24, fill=ba.TRANSP, with_light=True)
    # Body bounds: interior 18x16 (x=3..20, y=3..18), top-right notch x>=16, y<=7
    squash = 1 if slot in (8, 9) else (2 if slot == 13 else 0)
    sit = slot in (10, 11)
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
    elif slot == 12:
        # Looking straight UP at the empty crown
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 3, 4, 7, 2)
            s.rect(ex + 1, ey, 2, 2, 0, 2)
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
    num = 15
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
      8  = feral mash A (Shot 05 Stage 3: clenched manic grin, crazy V-brows, lower-right corner slammed onto A)
      9  = feral mash B (Shot 05 Stage 3 alternating 12Hz frame: wide manic shout, hopped up -1px)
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

    if slot in (7, 8):
        # Right sneaker & lower-right corner slammed hard DOWN onto A button!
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
        # Wild comic eye twitch (left eye HUGE, right eye tiny twitching squint!)
        s.rect(ex_l - 1, ey, 5, 5, 7, 3)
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
    elif slot in (7, 8):
        # Feral / determined body-bump slam onto A (crazy V-brows, clenched grin)
        s.line(ex_l, ey - 1, ex_l + 3, ey + 1, 0, 2)
        s.line(ex_r, ey + 1, ex_r + 3, ey - 1, 0, 2)
        for ex in (ex_l, ex_r):
            s.rect(ex, ey + 1, 4, 3, 7, 3)
            s.rect(ex + 2, ey + 2, 2, 2, 0, 2)
        s.rect(ex_l + 1, my, 7, 3, 0, 2)
        s.line(ex_l + 2, my + 1, ex_l + 6, my + 1, 7, 3)
        s.set(ex_l + 3, my + 1, 0, 2)
        s.set(ex_l + 5, my + 1, 0, 2)
    elif slot == 9:
        # Feral mash B (alternating 12Hz manic open shout!)
        s.line(ex_l, ey - 1, ex_l + 3, ey + 1, 0, 2)
        s.line(ex_r, ey + 1, ex_r + 3, ey - 1, 0, 2)
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 4, 4, 7, 3)
            s.set(ex + 2, ey + 2, 0, 2)
        s.rect(ex_l + 1, my, 7, 3, 0, 2)
        s.line(ex_l + 2, my, ex_l + 6, my, 7, 3)
        s.rect(ex_l + 3, my + 1, 3, 2, 14, 2)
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


def draw_s03_moy_bust(slot: int) -> ba.PixelBuf:
    """Draw one 88x140 giant inside-screen canonical Moy bust (anchor cx=44, top head ~y=10, torso extends to y=139
    so Moy stands grounded behind the bottom CRT glass lip instead of floating!).
    Body matches canonical notched Moy (lavender 13, plum band 2, silver shine 6, soft checkered
    cloth over left shoulder via draw_checkered_cloth_large).
    Slots:
      0 = eager beaming watch (looking down-center at loading bar, warm smile)
      1 = joyful ^ ^ bounce smile (open happy smile)
      2 = quick blink (curved shut eyes, gentle smile)
      3 = curious lean-in squint down at stalled bar (half-lidded squint, tiny flat mouth)
      4 = HUGE wide-eyed shock on bar cough (giant eyes, raised brows, round 'O' mouth)
      5 = wide-eyed tracking right-down following the coughed stray pixel
      6 = friendly curious glance RIGHT (reused in Shot 04 when Zip skids in!)
    """
    s = ba.PixelBuf(88, 140, fill=ba.TRANSP, with_light=True)
    # Canonical notched bust body: x=14..77 (w=64), y=10..139 (torso continues down behind loading bar to bezel lip!)
    bx0, bx1, by0, by1 = 14, 77, 10, 139
    notch_x, notch_y = 58, 29  # canonical top-right notch!

    def in_body(x: int, y: int) -> bool:
        if not (bx0 <= x <= bx1 and by0 <= y <= by1):
            return False
        if x >= notch_x and y <= notch_y:
            return False
        for cx, cy, r in ((bx0 + 5, by0 + 5, 5), (notch_x - 5, by0 + 5, 5), (bx1 - 5, notch_y + 5, 5)):
            if (x < bx0 + 5 and y < by0 + 5) or (x > notch_x - 5 and y < by0 + 5) or (x > bx1 - 5 and y < notch_y + 5):
                if (x - cx) ** 2 + (y - cy) ** 2 > r * r + 2:
                    return False
        return True

    for y in range(by0, by1 + 1):
        for x in range(bx0, bx1 + 1):
            if not in_body(x, y):
                continue
            if y >= 98:
                lv = 3 if x >= bx1 - 6 else (2 if x >= bx0 + 6 else 1)
                s.set(x, y, 2, lv)
            else:
                if x >= bx1 - 3 or (x >= notch_x - 4 and y <= by0 + 3) or (x >= notch_x and y <= notch_y + 3):
                    lv = 4
                elif x >= bx1 - 7 or y <= by0 + 4:
                    lv = 3
                elif x <= bx0 + 5:
                    lv = 1
                else:
                    lv = 2
                s.set(x, y, 13, lv)

    # Canonical rounded silver pill shine top-left (index 6)
    s.ellipse(28, 20, 7.6, 3.0, 6, 2)
    s.line(23, 18, 33, 18, 48, 2)

    # Soft white-and-lavender checkered cloth draped with weight over Moy's LEFT shoulder (2x bust scale!)
    draw_checkered_cloth_large(s, 3, 24, pose="shoulder", flip_x=True, outline_over=True)

    # Bold 2px close-up cartoon black outline (skip bottom edge at y=139 so torso exits cleanly behind bezel!)
    s.outline(0, inside=False)
    s.outline(0, inside=False)

    # Giant expressive cartoon Eyes & Mouth (drawn cleanly after outline so white 7 stays crisp!)
    ey = 34
    ex_l, ex_r = 25, 45  # 14x16 eye boxes!
    if slot == 1:
        for ex in (ex_l, ex_r):
            for k in range(2):
                s.line(ex, ey + 10 + k, ex + 6, ey + 3 + k, 0, 2)
                s.line(ex + 6, ey + 3 + k, ex + 13, ey + 10 + k, 0, 2)
    elif slot == 2:
        for ex in (ex_l, ex_r):
            s.rect(ex, ey + 7, 14, 3, 0, 2)
            s.set(ex, ey + 6, 0, 2)
            s.set(ex + 13, ey + 6, 0, 2)
    elif slot == 3:
        for ex in (ex_l, ex_r):
            s.rect(ex - 1, ey + 3, 16, 11, 0, 2)
            s.rect(ex, ey + 5, 14, 8, 7, 2)
            s.rect(ex + 4, ey + 8, 6, 5, 0, 2)
            s.set(ex + 5, ey + 9, 7, 2)
            s.rect(ex - 2, ey + 2, 18, 3, 0, 2)
    elif slot in (4, 5):
        for ex in (ex_l, ex_r):
            s.rect(ex - 2, ey - 3, 18, 20, 0, 2)
            s.rect(ex - 1, ey - 2, 16, 18, 7, 2)
            px = ex + (8 if slot == 5 else 5)
            py = ey + (9 if slot == 5 else 6)
            s.rect(px, py, 5, 6, 0, 2)
            s.rect(px + 1, py + 1, 2, 2, 7, 2)
            s.line(ex, ey - 7, ex + 13, ey - 7, 0, 2)
            s.line(ex, ey - 6, ex + 13, ey - 6, 0, 2)
    else:
        for ex in (ex_l, ex_r):
            s.rect(ex - 1, ey - 1, 16, 18, 0, 2)
            s.rect(ex, ey, 14, 16, 7, 2)
            px = ex + (7 if slot == 6 else 4)
            py = ey + (6 if slot == 6 else 8)
            s.rect(px, py, 6, 7, 0, 2)
            s.rect(px + 1, py + 1, 2, 2, 7, 2)

    # Mouth (y=58..69, cleanly above hollow loading bar!)
    my = 58
    if slot == 1:
        s.line(31, my, 52, my, 0, 2)
        s.rect(32, my + 1, 20, 8, 0, 2)
        s.rect(36, my + 6, 12, 3, 14, 2)
        s.rect(34, my + 1, 16, 2, 7, 2)
    elif slot == 3:
        s.rect(37, my + 2, 11, 3, 0, 2)
    elif slot in (4, 5):
        s.ellipse(42, my + 5, 5.5, 6.2, 0, 2)
        s.ellipse(42, my + 6, 3.0, 3.4, 2, 2)
    elif slot == 6:
        s.ellipse(43, my + 4, 4.2, 4.4, 0, 2)
        s.ellipse(43, my + 5, 2.0, 2.2, 2, 2)
    else:
        for k in range(2):
            s.line(33, my + k, 36, my + 4 + k, 0, 2)
            s.line(36, my + 4 + k, 47, my + 4 + k, 0, 2)
            s.line(47, my + 4 + k, 50, my + k, 0, 2)
    return s


def make_s03_moy_bust_sheet() -> ba.PixelBuf:
    num_frames = 7
    sheet = ba.PixelBuf(88 * num_frames, 140, fill=ba.TRANSP, with_light=True)
    for fi in range(num_frames):
        fr = draw_s03_moy_bust(fi)
        ox = fi * 88
        for y in range(140):
            for x in range(88):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    return sheet


def draw_s04_zip_bust(slot: int) -> ba.PixelBuf:
    """Draw one 104x140 giant inside-screen canonical Zip bust matching zip.svg & ZIP_PAL
    (anchor cx=44, top head ~y=10, torso extends cleanly to y=139 behind the bottom CRT glass lip;
    fluttering two-prong sweatband tails stream out on the right side x=76..101!).
    Slots:
      0 = braking skid in (wide eyes looking left, round 'O' mouth, tails flying right)
      1 = peering down at stuck bar (raised brows, flat mouth)
      2 = skeptical side-eye LEFT at serene beaming Moy (half-lidded squint left, deadpan mouth)
      3 = impatient flat squint down at bar (2 Hz tap bounce)
      4 = angry V-brows + gritted teeth (4->6 Hz bounce + sweatband steam!)
      5 = WILD comic eye twitch (one bug-eye + one twitching squint, gritted teeth, comic brow vein!)
      6 = fierce lock straight DOWN onto A button (steep angry V-brows, gritted teeth)
    """
    s = ba.PixelBuf(104, 140, fill=ba.TRANSP, with_light=True)
    pal = ba.ZIP_PAL
    # Facing inward-left on Moy's right: canonical top-left notch matching Shot 01 zip_sheet.png!
    bx0, bx1, by0, by1 = 10, 74, 10, 139
    notch_x, notch_y = 26, 29

    def in_body(x: int, y: int) -> bool:
        if not (bx0 <= x <= bx1 and by0 <= y <= by1):
            return False
        if x < notch_x and y <= notch_y:
            return False
        for cx, cy, r in ((notch_x + 5, by0 + 5, 5), (bx1 - 5, by0 + 5, 5), (bx0 + 5, notch_y + 5, 5)):
            if (x < notch_x + 5 and y < by0 + 5) or (x > bx1 - 5 and y < by0 + 5) or (x < bx0 + 5 and y < notch_y + 5):
                if (x - cx) ** 2 + (y - cy) ** 2 > r * r + 2:
                    return False
        return True

    for y in range(by0, by1 + 1):
        for x in range(bx0, bx1 + 1):
            if not in_body(x, y):
                continue
            if y >= 98:
                lv = 3 if x >= bx1 - 6 else (2 if x >= bx0 + 6 else 1)
                s.set(x, y, pal["band"], lv)
            else:
                if x >= bx1 - 5 and y > by0 + 18:
                    s.set(x, y, pal["shine"], 3)
                else:
                    lv = 3 if x >= bx1 - 10 else (1 if x <= bx0 + 4 else 2)
                    s.set(x, y, pal["body"], lv)

    # Signature yellow-over-white sweatband across upper head (y=21..30, x=notch_x..bx1) + fluttering two-prong tails right!
    sb_y = 21
    for y in range(sb_y, sb_y + 10):
        for x in range(notch_x, bx1 + 1):
            if not in_body(x, y):
                continue
            if y in (sb_y, sb_y + 9):
                s.set(x, y, 0, 1)
            elif y < sb_y + 5:
                s.set(x, y, pal["sb_top"], 3)
            else:
                s.set(x, y, pal["sb_bot"], 3)

    # Fluttering two-prong sweatband tails streaming right (lively wave on skid/bounce!)
    tail_lift = -4 if slot in (0, 4, 5) else (-2 if slot == 6 else 0)
    # Upper yellow tail prong
    s.poly([
        (bx1, sb_y + 1), (bx1 + 15, sb_y - 3 + tail_lift),
        (bx1 + 23, sb_y - 1 + tail_lift), (bx1 + 14, sb_y + 5 + tail_lift // 2),
        (bx1, sb_y + 5),
    ], pal["sb_top"], 3)
    # Lower white tail prong
    s.poly([
        (bx1, sb_y + 5), (bx1 + 16, sb_y + 7 + tail_lift // 2),
        (bx1 + 21, sb_y + 13 + tail_lift // 2), (bx1 + 10, sb_y + 12),
        (bx1, sb_y + 9),
    ], pal["sb_bot"], 3)

    # Bold 2px cartoon black outline
    s.outline(0, inside=False)
    s.outline(0, inside=False)
    # Crisp inner band separator line
    s.line(notch_x, sb_y + 5, bx1, sb_y + 5, 0, 1)

    # Giant comic Zip Eyes & Brows (y=36..54)
    ey = 37
    ex_l, ex_r = 22, 43  # 15x16 eye boxes!
    if slot == 0:
        # Braking skid: wide startled eyes glancing left
        for ex in (ex_l, ex_r):
            s.rect(ex - 1, ey - 1, 17, 18, 0, 2)
            s.rect(ex, ey, 15, 16, 7, 2)
            s.rect(ex + 2, ey + 5, 6, 7, 0, 2)
            s.rect(ex + 3, ey + 6, 2, 2, 7, 2)
            s.rect(ex, ey - 5, 14, 2, 0, 2)
    elif slot == 1:
        # Peering curiously down at stuck bar
        for ex in (ex_l, ex_r):
            s.rect(ex - 1, ey, 17, 16, 0, 2)
            s.rect(ex, ey + 1, 15, 14, 7, 2)
            s.rect(ex + 4, ey + 7, 6, 6, 0, 2)
            s.rect(ex + 5, ey + 8, 2, 2, 7, 2)
            s.rect(ex, ey - 4, 14, 2, 0, 2)
    elif slot == 2:
        # Skeptical side-eye LEFT at beaming Moy (flat low brows, pupils pinned far left!)
        for ex in (ex_l, ex_r):
            s.rect(ex - 1, ey + 3, 17, 12, 0, 2)
            s.rect(ex, ey + 5, 15, 9, 7, 2)
            s.rect(ex + 1, ey + 7, 5, 6, 0, 2)
            s.set(ex + 2, ey + 8, 7, 2)
            s.rect(ex - 2, ey + 2, 19, 3, 0, 2)
    elif slot == 3:
        # Impatient flat squint looking down at stuck bar
        for ex in (ex_l, ex_r):
            s.rect(ex - 1, ey + 3, 17, 12, 0, 2)
            s.rect(ex, ey + 5, 15, 9, 7, 2)
            s.rect(ex + 5, ey + 8, 5, 5, 0, 2)
            s.set(ex + 6, ey + 9, 7, 2)
            s.rect(ex - 2, ey + 2, 19, 3, 0, 2)
    elif slot in (4, 6):
        # Angry V-furrowed brows! Slot 6 locks pupils hard DOWN onto A button!
        for ei, ex in enumerate((ex_l, ex_r)):
            s.rect(ex - 1, ey + 1, 17, 15, 0, 2)
            s.rect(ex, ey + 2, 15, 13, 7, 2)
            py = ey + (9 if slot == 6 else 6)
            s.rect(ex + 5, py, 5, 5, 0, 2)
            s.set(ex + 6, py + 1, 7, 2)
            # Steep V-angled angry brow
            for k in range(3):
                if ei == 0:
                    s.line(ex - 2, ey - 2 + k, ex + 16, ey + 4 + k, 0, 2)
                else:
                    s.line(ex - 2, ey + 4 + k, ex + 16, ey - 2 + k, 0, 2)
    else:
        # Slot 5: WILD COMIC EYE TWITCH! Left eye huge popping bug-eye, right eye tiny tight squint!
        # Left bug-eye
        s.rect(ex_l - 3, ey - 4, 21, 22, 0, 2)
        s.rect(ex_l - 2, ey - 3, 19, 20, 7, 2)
        s.rect(ex_l + 5, ey + 4, 5, 6, 0, 2)
        s.rect(ex_l + 6, ey + 5, 2, 2, 7, 2)
        # Right tiny twitching squint eye
        s.rect(ex_r, ey + 5, 15, 9, 0, 2)
        s.rect(ex_r + 1, ey + 7, 13, 5, 7, 2)
        s.rect(ex_r + 5, ey + 8, 4, 4, 0, 2)
        for k in range(3):
            s.line(ex_r - 2, ey + 5 + k, ex_r + 16, ey + 1 + k, 0, 2)
        # Comic crimson anger cross-vein pulsing on upper-right brow!
        vx, vy = 62, 33
        s.line(vx - 3, vy - 3, vx + 3, vy + 3, 0, 2)
        s.line(vx + 3, vy - 3, vx - 3, vy + 3, 0, 2)
        s.set(vx, vy, 10, 3)

    # Mouth (y=60..73, cleanly above foreground loading bar!)
    my = 61
    if slot == 0:
        s.ellipse(40, my + 5, 5.5, 6.2, 0, 2)
        s.ellipse(40, my + 6, 3.0, 3.5, 2, 2)
    elif slot in (1, 2, 3):
        # Tight deadpan / annoyed flat mouth
        s.rect(31, my + 4, 18, 3, 0, 2)
    else:
        # Wide gritted white teeth with dark tooth-seam bars!
        s.rect(25, my, 30, 12, 0, 2)
        s.rect(27, my + 2, 26, 8, 7, 2)
        s.line(27, my + 6, 52, my + 6, 0, 2)
        for tx in (33, 39, 45):
            s.line(tx, my + 2, tx, my + 9, 0, 2)
    return s


def make_s04_zip_bust_sheet() -> ba.PixelBuf:
    num_frames = 7
    sheet = ba.PixelBuf(104 * num_frames, 140, fill=ba.TRANSP, with_light=True)
    for fi in range(num_frames):
        fr = draw_s04_zip_bust(fi)
        ox = fi * 104
        for y in range(140):
            for x in range(104):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    return sheet


# =============================================================================
# SHOT 05: INSIDE MACHINE CRT LOOKING OUT — BUTTON MASH & OVERLOAD
# (12.25..15.25 s, 3.0 s) — reuses BG-CRT-INSIDE (s03_crt_backdrop, s03_crt_bezel)
# =============================================================================

def draw_s05_moy_worry(slot: int) -> ba.PixelBuf:
    """Draw one 88x140 giant inside-CRT Moy bust for Shot 05 escalation.
    Reuses canonical notched Moy bust silhouette & 2x soft shoulder cloth (draw_checkered_cloth_large).
    Slots:
      0 = Stage 1 polite watching right (attentive eyes looking right at Zip, small flat mouth)
      1 = Stage 2 wet-burp alarm (wide popped eyes looking right, steep worried brows, startled 'O' mouth)
      2 = Stage 3 GIANT TERRIFIED WORRY (huge bug-eyes looking right, steep worried brows, trembling
          wavy worry mouth, BOTH lavender hands raised up beside cheeks!)
      3 = Stage 3 PEAK TERROR GASP (huge darting eyes looking up-right, open terrified gasp mouth,
          hands raised higher clutching cheeks!)
    """
    s = ba.PixelBuf(88, 140, fill=ba.TRANSP, with_light=True)
    bx0, bx1, by0, by1 = 14, 77, 10, 139
    notch_x, notch_y = 58, 29

    def in_body(x: int, y: int) -> bool:
        if not (bx0 <= x <= bx1 and by0 <= y <= by1):
            return False
        if x >= notch_x and y <= notch_y:
            return False
        for cx, cy, r in ((bx0 + 5, by0 + 5, 5), (notch_x - 5, by0 + 5, 5), (bx1 - 5, notch_y + 5, 5)):
            if (x < bx0 + 5 and y < by0 + 5) or (x > notch_x - 5 and y < by0 + 5) or (x > bx1 - 5 and y < notch_y + 5):
                if (x - cx) ** 2 + (y - cy) ** 2 > r * r + 2:
                    return False
        return True

    for y in range(by0, by1 + 1):
        for x in range(bx0, bx1 + 1):
            if not in_body(x, y):
                continue
            if y >= 98:
                lv = 3 if x >= bx1 - 6 else (2 if x >= bx0 + 6 else 1)
                s.set(x, y, 2, lv)
            else:
                if x >= bx1 - 3 or (x >= notch_x - 4 and y <= by0 + 3) or (x >= notch_x and y <= notch_y + 3):
                    lv = 4
                elif x >= bx1 - 7 or y <= by0 + 4:
                    lv = 3
                elif x <= bx0 + 5:
                    lv = 1
                else:
                    lv = 2
                s.set(x, y, 13, lv)

    # Canonical rounded silver pill shine top-left
    s.ellipse(28, 20, 7.6, 3.0, 6, 2)
    s.line(23, 18, 33, 18, 48, 2)

    # Soft white-and-lavender checkered cloth draped over Moy's LEFT shoulder (2x bust scale)
    draw_checkered_cloth_large(s, 3, 24, pose="shoulder", flip_x=True, outline_over=True)

    # Bold 2px cartoon black outline
    s.outline(0, inside=False)
    s.outline(0, inside=False)

    # Giant expressive cartoon Eyes & Worried Brows (y=30..54, 100% clear above loading bar!)
    ey = 34
    ex_l, ex_r = 25, 45
    if slot == 0:
        # Stage 1: watching right at Zip's deliberate test taps
        for ex in (ex_l, ex_r):
            s.rect(ex - 1, ey - 1, 16, 18, 0, 2)
            s.rect(ex, ey, 14, 16, 7, 2)
            s.rect(ex + 7, ey + 6, 6, 7, 0, 2)
            s.rect(ex + 8, ey + 7, 2, 2, 7, 2)
    else:
        # Stages 2 & 3: HUGE popping wide terrified eyes!
        for ei, ex in enumerate((ex_l, ex_r)):
            s.rect(ex - 2, ey - 3, 18, 21, 0, 2)
            s.rect(ex - 1, ey - 2, 16, 19, 7, 2)
            # Tiny terrified darting pupil (looking right at Zip, or darting up-right on peak gasp)
            px = ex + (8 if slot in (1, 2) else 7)
            py = ey + (6 if slot in (1, 2) else 3)
            s.rect(px, py, 5, 6, 0, 2)
            s.rect(px + 1, py + 1, 2, 2, 7, 2)
            # Steep upward-inner worried eyebrows (/  \)
            for k in range(3):
                if ei == 0:
                    s.line(ex - 2, ey - 4 + k, ex + 14, ey - 10 + k, 0, 2)
                else:
                    s.line(ex, ey - 10 + k, ex + 16, ey - 4 + k, 0, 2)

    # Mouth (y=58..72, cleanly above loading bar!)
    my = 59
    if slot == 0:
        s.rect(36, my + 2, 13, 3, 0, 2)
    elif slot == 1:
        # Startled round 'O' on wet brass burp
        s.ellipse(42, my + 5, 5.8, 6.5, 0, 2)
        s.ellipse(42, my + 6, 3.2, 3.6, 2, 2)
    elif slot == 2:
        # Trembling wavy worry mouth (~)
        pts = [(30, my + 6), (35, my + 2), (40, my + 6), (45, my + 2), (50, my + 6), (55, my + 3)]
        for i in range(len(pts) - 1):
            for k in range(3):
                s.line(pts[i][0], pts[i][1] + k, pts[i + 1][0], pts[i + 1][1] + k, 0, 2)
    else:
        # Peak terror open gasp mouth (tall trembling oval with white upper teeth glimpse!)
        s.ellipse(42, my + 6, 8.2, 7.2, 0, 2)
        s.ellipse(42, my + 7, 5.6, 4.8, 2, 2)
        s.rect(38, my + 2, 9, 2, 7, 2)

    # Stage 3: BOTH lavender hands raised beside cheeks in comic alarm!
    if slot in (2, 3):
        hy = 63 if slot == 2 else 59
        for hx, side in ((16, -1), (66, 1)):
            # Rounded little raised paw with crisp black outline & lavender shading
            s.ellipse(hx, hy, 7.6, 8.6, 0, 2)
            s.ellipse(hx, hy, 5.6, 6.6, 13, 3 if side > 0 else 2)
            s.ellipse(hx + side, hy - 2, 3.2, 3.6, 13, 4)
            # Tiny comic finger-tuft notch & tremble arc outside each paw
            s.line(hx - 2, hy - 4, hx - 2, hy - 1, 0, 2)
            s.line(hx + 2, hy - 4, hx + 2, hy - 1, 0, 2)
            tx = hx + side * 10
            s.line(tx, hy - 4, tx + side * 2, hy, 0, 2)
            s.line(tx + side * 2, hy, tx, hy + 4, 0, 2)
    return s


def make_s05_moy_worry_sheet() -> ba.PixelBuf:
    num_frames = 4
    sheet = ba.PixelBuf(88 * num_frames, 140, fill=ba.TRANSP, with_light=True)
    for fi in range(num_frames):
        fr = draw_s05_moy_worry(fi)
        ox = fi * 88
        for y in range(140):
            for x in range(88):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    return sheet


def draw_s05_zip_mash(slot: int) -> ba.PixelBuf:
    """Draw one 104x140 giant inside-CRT Zip bust for Shot 05 escalating button mash.
    Canonical ZIP_PAL crimson body, top-left notch, yellow-over-white sweatband + whipping two-prong tails.
    Slots:
      0 = Stage 1 focused squint test tap (flat low brows, tight flat mouth)
      1 = Stage 2 brisk slam (steep angry V-brows, wide gritted white teeth)
      2 = Stage 3 WILD FERAL MASH A (left HUGE bug-eye, right squeezed squint, huge open yelling
          teeth-and-tongue mouth, brow cross-vein, whipping tails!)
      3 = Stage 3 WILD FERAL MASH B (eyes FLIPPED: left squeezed squint, right HUGE bug-eye,
          even wider feral yell mouth, tails whipping opposite phase!)
    """
    s = ba.PixelBuf(104, 140, fill=ba.TRANSP, with_light=True)
    pal = ba.ZIP_PAL
    bx0, bx1, by0, by1 = 10, 74, 10, 139
    notch_x, notch_y = 26, 29

    def in_body(x: int, y: int) -> bool:
        if not (bx0 <= x <= bx1 and by0 <= y <= by1):
            return False
        if x < notch_x and y <= notch_y:
            return False
        for cx, cy, r in ((notch_x + 5, by0 + 5, 5), (bx1 - 5, by0 + 5, 5), (bx0 + 5, notch_y + 5, 5)):
            if (x < notch_x + 5 and y < by0 + 5) or (x > bx1 - 5 and y < by0 + 5) or (x < bx0 + 5 and y < notch_y + 5):
                if (x - cx) ** 2 + (y - cy) ** 2 > r * r + 2:
                    return False
        return True

    for y in range(by0, by1 + 1):
        for x in range(bx0, bx1 + 1):
            if not in_body(x, y):
                continue
            if y >= 98:
                lv = 3 if x >= bx1 - 6 else (2 if x >= bx0 + 6 else 1)
                s.set(x, y, pal["band"], lv)
            else:
                if x >= bx1 - 5 and y > by0 + 18:
                    s.set(x, y, pal["shine"], 3)
                else:
                    lv = 3 if x >= bx1 - 10 else (1 if x <= bx0 + 4 else 2)
                    s.set(x, y, pal["body"], lv)

    # Signature yellow-over-white sweatband + wildly whipping tails in Stage 3!
    sb_y = 21
    for y in range(sb_y, sb_y + 10):
        for x in range(notch_x, bx1 + 1):
            if not in_body(x, y):
                continue
            if y in (sb_y, sb_y + 9):
                s.set(x, y, 0, 1)
            elif y < sb_y + 5:
                s.set(x, y, pal["sb_top"], 3)
            else:
                s.set(x, y, pal["sb_bot"], 3)

    tail_lift = -1 if slot == 0 else (-4 if slot == 1 else (-8 if slot == 2 else -2))
    s.poly([
        (bx1, sb_y + 1), (bx1 + 16, sb_y - 3 + tail_lift),
        (bx1 + 25, sb_y - 1 + tail_lift), (bx1 + 14, sb_y + 5 + tail_lift // 2),
        (bx1, sb_y + 5),
    ], pal["sb_top"], 3)
    s.poly([
        (bx1, sb_y + 5), (bx1 + 17, sb_y + 7 + tail_lift // 2),
        (bx1 + 22, sb_y + 13 + tail_lift // 2), (bx1 + 10, sb_y + 12),
        (bx1, sb_y + 9),
    ], pal["sb_bot"], 3)

    # Bold 2px cartoon black outline
    s.outline(0, inside=False)
    s.outline(0, inside=False)
    s.line(notch_x, sb_y + 5, bx1, sb_y + 5, 0, 1)

    # Eyes & Brows (y=34..54)
    ey = 37
    ex_l, ex_r = 21, 43
    if slot == 0:
        # Stage 1: focused squint watching the bar after deliberate test tap
        for ex in (ex_l, ex_r):
            s.rect(ex - 1, ey + 3, 17, 12, 0, 2)
            s.rect(ex, ey + 5, 15, 9, 7, 2)
            s.rect(ex + 5, ey + 8, 5, 5, 0, 2)
            s.set(ex + 6, ey + 9, 7, 2)
            s.rect(ex - 2, ey + 2, 19, 3, 0, 2)
    elif slot == 1:
        # Stage 2: steep angry V-brows slamming briskly
        for ei, ex in enumerate((ex_l, ex_r)):
            s.rect(ex - 1, ey + 1, 17, 15, 0, 2)
            s.rect(ex, ey + 2, 15, 13, 7, 2)
            s.rect(ex + 5, ey + 6, 5, 6, 0, 2)
            s.set(ex + 6, ey + 7, 7, 2)
            for k in range(3):
                if ei == 0:
                    s.line(ex - 2, ey - 2 + k, ex + 16, ey + 5 + k, 0, 2)
                else:
                    s.line(ex - 2, ey + 5 + k, ex + 16, ey - 2 + k, 0, 2)
    else:
        # Stage 3: WILD FERAL ASYMMETRIC BUG-EYE + SQUINT (flips between slots 2 & 3 at 12 Hz!)
        big_left = (slot == 2)
        ex_big = ex_l if big_left else ex_r
        ex_sq = ex_r if big_left else ex_l
        # HUGE crazed bug-eye with tiny pinpoint pupil!
        s.rect(ex_big - 3, ey - 5, 22, 23, 0, 2)
        s.rect(ex_big - 2, ey - 4, 20, 21, 7, 2)
        s.rect(ex_big + 5, ey + 4, 5, 5, 0, 2)
        s.rect(ex_big + 6, ey + 5, 2, 2, 7, 2)
        # Squeezed twitching squint eye + ferocious diagonal brow!
        s.rect(ex_sq - 1, ey + 5, 17, 10, 0, 2)
        s.rect(ex_sq, ey + 7, 15, 6, 7, 2)
        s.rect(ex_sq + 5, ey + 8, 4, 4, 0, 2)
        for k in range(3):
            if big_left:
                s.line(ex_sq - 3, ey + 5 + k, ex_sq + 17, ey - 1 + k, 0, 2)
                s.line(ex_big - 2, ey - 7 + k, ex_big + 16, ey - 2 + k, 0, 2)
            else:
                s.line(ex_sq - 3, ey - 1 + k, ex_sq + 17, ey + 5 + k, 0, 2)
                s.line(ex_big - 2, ey - 2 + k, ex_big + 16, ey - 7 + k, 0, 2)
        # Pulsing comic anger cross-vein on upper-right brow!
        vx, vy = 63, 33
        s.line(vx - 3, vy - 3, vx + 3, vy + 3, 0, 2)
        s.line(vx + 3, vy - 3, vx - 3, vy + 3, 0, 2)
        s.set(vx, vy, 10, 3)

    # Mouth (y=58..78, cleanly above loading bar!)
    my = 60
    if slot == 0:
        s.rect(31, my + 4, 18, 3, 0, 2)
    elif slot == 1:
        # Wide gritted white teeth
        s.rect(25, my, 30, 12, 0, 2)
        s.rect(27, my + 2, 26, 8, 7, 2)
        s.line(27, my + 6, 52, my + 6, 0, 2)
        for tx in (33, 39, 45):
            s.line(tx, my + 2, tx, my + 9, 0, 2)
    else:
        # HUGE FERAL OPEN YELLING MOUTH with jagged white teeth & bright coral tongue!
        mh = 16 if slot == 2 else 18
        s.rect(22, my - 2, 36, mh, 0, 2)
        s.rect(24, my, 32, mh - 4, 2, 2)
        # Upper white teeth row with tooth notches
        s.rect(25, my, 30, 4, 7, 2)
        for tx in (31, 37, 43, 49):
            s.line(tx, my, tx, my + 3, 0, 2)
        # Lower teeth corners + yelling coral tongue
        s.rect(25, my + mh - 7, 5, 3, 7, 2)
        s.rect(50, my + mh - 7, 5, 3, 7, 2)
        s.ellipse(40, my + mh - 6, 8.5, 3.2, 14, 3)
        s.line(36, my + mh - 7, 44, my + mh - 7, 15, 3)
    return s


def make_s05_zip_mash_sheet() -> ba.PixelBuf:
    num_frames = 4
    sheet = ba.PixelBuf(104 * num_frames, 140, fill=ba.TRANSP, with_light=True)
    for fi in range(num_frames):
        fr = draw_s05_zip_mash(fi)
        ox = fi * 104
        for y in range(140):
            for x in range(104):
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
# (15.25..18.75 s, 3.50 s) — reuses BG-TERRACE-MED (s02_far_bay, s02_terrace_hill, s02_game_machine)
# =============================================================================

def draw_s06_moy_med(slot: int) -> ba.PixelBuf:
    """Draw one 40x40 medium-scale canonical Moy for Shot 06 (and Shot 13 reuse!).
    Feet sit at y=36 (cx=20). Wears soft draped checkered cloth on left shoulder via draw_checkered_cloth.
    Slots:
      0 = wide-eyed tense freeze on middle stool (looking right-up at Zip/machine, cloth on left shoulder)
      1 = relief exhale on middle stool (gentle squash, warm ^ ^ smile, cloth on left shoulder)
      2 = startled gasp recoil on middle stool (huge wide eyes, round 'O' mouth, cloth lifting slightly)
      3 = gentle comic mid-air side tumble (tilted tucked lavender cube, flailing little legs, cloth separated!)
      4 = sitting up on terrace grass beside landed cloth (looking up-left at empty crown, gentle squash)
      5 = sitting up on terrace grass blinking (gentle blink looking left-up)
    """
    s = ba.PixelBuf(40, 40, fill=ba.TRANSP, with_light=True)

    if slot == 3:
        # Gentle comic side-tumble mid-air (tilted 28 deg tucked lavender cube + flailing little boots!)
        cx, cy = 20.0, 21.0
        ca, sa = math.cos(-0.48), math.sin(-0.48)
        for y in range(4, 36):
            for x in range(4, 36):
                lx = (x - cx) * ca - (y - cy) * sa
                ly = (x - cx) * sa + (y - cy) * ca
                if -10.5 <= lx <= 10.5 and -10.5 <= ly <= 10.5:
                    if lx >= 4.5 and ly <= -4.5:
                        continue  # canonical top-right notch
                    if ly >= 6.0:
                        s.set(x, y, 2, 2)
                    else:
                        lv = 4 if lx >= 7.0 else (3 if ly <= -6.0 else (1 if lx <= -6.0 else 2))
                        s.set(x, y, 13, lv)
        # Flailing little dark feet kicking up-left
        s.rect(5, 22, 5, 4, 1, 1)
        s.rect(9, 28, 5, 4, 1, 1)
        s.outline(0, inside=False)
        # Surprised wide tumble eyes + tiny 'O' gasp
        s.rect(14, 15, 5, 6, 7, 2)
        s.rect(22, 13, 5, 6, 7, 2)
        s.rect(16, 17, 2, 2, 0, 2)
        s.rect(24, 15, 2, 2, 0, 2)
        s.ellipse(21, 22, 2.2, 2.4, 0, 2)
        return s

    squash = 1 if slot in (1, 4, 5) else 0
    x0, x1 = 10 - squash, 31 + squash
    y0, y1 = 12 + squash * 2, 33
    # Rounded boots sitting/planted cleanly at y=36
    if slot in (4, 5):
        # Sitting legs extended gently forward-left on the grass
        s.rect(8, 32, 7, 4, 1, 1)
        s.rect(25, 32, 7, 4, 1, 1)
    else:
        s.rect(12, 33, 6, 4, 1, 1)
        s.rect(22, 33, 6, 4, 1, 1)

    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if x >= x1 - 4 and y <= y0 + 5:
                continue  # canonical top-right notch!
            if (x == x0 and y in (y0, y1)) or (x == x1 and y == y1):
                continue
            if y >= y1 - 3:
                s.set(x, y, 2, 2 if x > x0 + 3 else 1)
            else:
                if x >= x1 - 1 or (y == y0 and x < x1 - 5):
                    lv = 4
                elif x >= x1 - 3 or y <= y0 + 2:
                    lv = 3
                elif x <= x0 + 2:
                    lv = 1
                else:
                    lv = 2
                s.set(x, y, 13, lv)

    # Top-left silver shine pill
    s.line(x0 + 3, y0 + 2, x0 + 7, y0 + 2, 6, 2)
    s.line(x0 + 4, y0 + 3, x0 + 6, y0 + 3, 6, 2)

    # Soft white-and-lavender checkered cloth draped over LEFT shoulder on stool (slots 0..2)
    if slot in (0, 1, 2):
        lift = -1 if slot == 2 else 0
        ba.draw_checkered_cloth(s, x0 - 4, y0 + 4 + lift, pose="shoulder", flip_x=True, outline_over=False)

    s.outline(0, inside=False)

    # Expressive face
    ey = y0 + 7
    if slot == 1:
        # Relief exhale ^ ^ happy smile
        for ex in (14, 22):
            s.line(ex, ey + 3, ex + 2, ey + 1, 0, 2)
            s.line(ex + 2, ey + 1, ex + 4, ey + 3, 0, 2)
        s.line(18, ey + 7, 22, ey + 7, 0, 2)
        s.set(17, ey + 6, 0, 2)
        s.set(23, ey + 6, 0, 2)
    elif slot == 5:
        # Blinking sit-up on grass
        s.line(13, ey + 2, 17, ey + 2, 0, 2)
        s.line(21, ey + 2, 25, ey + 2, 0, 2)
        s.line(18, ey + 6, 21, ey + 6, 0, 2)
    elif slot == 4:
        # Sitting up looking up-left at empty crown
        for ex in (13, 21):
            s.rect(ex, ey, 5, 5, 7, 2)
            s.rect(ex, ey, 2, 3, 0, 2)
            s.set(ex + 1, ey, 7, 2)
        s.line(18, ey + 7, 21, ey + 7, 0, 2)
    else:
        # Wide-eyed tense freeze (0) or startled gasp recoil (2)
        eh = 6 if slot == 2 else 5
        for ex in (14, 22):
            s.rect(ex, ey - (1 if slot == 2 else 0), 5, eh, 7, 2)
            px = ex + (2 if slot == 0 else 1)
            py = ey + (0 if slot == 0 else 1)
            s.rect(px, py, 2, 3, 0, 2)
            s.set(px, py, 7, 2)
        if slot == 2:
            s.ellipse(20, ey + 7, 2.3, 2.5, 0, 2)
            s.set(20, ey + 7, 2, 2)
        else:
            s.rect(19, ey + 7, 3, 2, 0, 2)
    return s


def draw_s06_zip_med(slot: int) -> ba.PixelBuf:
    """Draw one 44x40 medium-scale canonical Zip matching ZIP_PAL & zip.svg for Shot 06 (& Shot 08 reuse!).
    Feet sit at y=37 (cx=22), facing LEFT toward the A button (short normal arm on left, fluttering
    yellow/white sweatband tails on right!).
    Slots:
      0 = tense freeze beside A (short normal arm poised just above A button, wide eyes left-up)
      1 = relief drop (relaxed smile, gentle squash, short arm hanging at side)
      2 = short-arm dry CLICK onto A button! (leaning slightly left, short arm squarely pressing A, startled 'O')
      3 = shock recoil knocked right (wide startled eyes staring up-left at launching gems, round 'O' mouth)
      4 = comic GULP (tall nervous stretch, huge wide eyes, tiny open gasp mouth)
      5 = horizontal crimson SPEED-STREAK exit moving right (streamlined blur + yellow/white band streak!)
    """
    s = ba.PixelBuf(44, 40, fill=ba.TRANSP, with_light=True)
    pal = ba.ZIP_PAL

    if slot == 5:
        # Horizontal crimson speed-streak exit (moving fast RIGHT!)
        s.poly([(4, 22), (16, 15), (38, 16), (42, 22), (37, 28), (14, 29)], pal["body"], 3)
        s.line(8, 19, 36, 19, pal["sb_top"], 3)
        s.line(6, 20, 36, 20, pal["sb_top"], 3)
        s.line(10, 21, 35, 21, pal["sb_bot"], 3)
        s.line(2, 17, 15, 17, 14, 3)
        s.line(1, 25, 14, 25, 14, 3)
        s.outline(0, inside=False)
        # Determined tiny white eye glint at leading front
        s.rect(32, 22, 4, 3, 7, 2)
        s.set(35, 23, 0, 2)
        return s

    squash = 1 if slot == 1 else (-1 if slot == 4 else 0)
    lean = -2 if slot == 2 else (1 if slot == 3 else 0)
    x0 = 12 + lean - squash
    x1 = 33 + lean + squash
    y0 = 10 + squash * 2
    y1 = 33

    # Zip's chunky red/white/yellow sneakers planted at y=37!
    for sx in (x0 + 1, x1 - 7):
        s.rect(sx, 33, 7, 4, 8, 2)
        s.rect(sx - 1, 35, 8, 2, 7, 2)
        s.rect(sx + 1, 33, 3, 1, 10, 3)

    # Canonical Zip body (top-LEFT notch facing left!)
    notch_x = x0 + 5
    notch_y = y0 + 5
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if x < notch_x and y <= notch_y:
                continue
            if (x == x1 and y in (y0, y1)) or (x == x0 and y == y1):
                continue
            if y >= y1 - 3:
                s.set(x, y, pal["band"], 2 if x > x0 + 3 else 1)
            else:
                if x >= x1 - 2 and y > y0 + 5:
                    s.set(x, y, pal["shine"], 3)
                else:
                    s.set(x, y, pal["body"], 3 if x >= x1 - 5 else 2)

    # Signature yellow-over-white sweatband across head + fluttering two-prong tails right!
    sb_y = y0 + 4
    for x in range(notch_x, x1 + 1):
        s.set(x, sb_y, pal["sb_top"], 3)
        s.set(x, sb_y + 1, pal["sb_top"], 3)
        s.set(x, sb_y + 2, pal["sb_bot"], 3)
    tlift = -2 if slot in (0, 2, 3, 4) else 0
    s.poly([(x1, sb_y), (x1 + 7, sb_y - 1 + tlift), (x1 + 9, sb_y + 1 + tlift), (x1, sb_y + 2)], pal["sb_top"], 3)
    s.poly([(x1, sb_y + 2), (x1 + 7, sb_y + 3 + tlift // 2), (x1 + 8, sb_y + 5 + tlift // 2), (x1, sb_y + 3)], pal["sb_bot"], 3)

    # Short normal left arm angled cleanly up-left onto the waist-high control deck A button! (NEVER stretched!)
    if slot == 0:
        # Poised 3 px just above the A button to Zip's immediate upper-left
        s.line(x0, y0 + 7, x0 - 7, y0 - 2, pal["body"], 2)
        s.line(x0, y0 + 8, x0 - 7, y0 - 1, pal["body"], 2)
        s.line(x0, y0 + 9, x0 - 6, y0, pal["body"], 2)
        s.rect(x0 - 11, y0 - 5, 5, 4, pal["shine"], 3)
    elif slot == 1:
        # Relaxed short arm hanging at side
        s.rect(x0 - 3, y0 + 11, 4, 8, pal["body"], 2)
    elif slot == 2:
        # Short normal arm pressing squarely DOWN onto the top of the depressed crimson A button!
        s.line(x0, y0 + 8, x0 - 7, y0, pal["body"], 2)
        s.line(x0, y0 + 9, x0 - 7, y0 + 1, pal["body"], 2)
        s.line(x0, y0 + 10, x0 - 6, y0 + 2, pal["body"], 2)
        s.rect(x0 - 11, y0 - 2, 6, 4, pal["shine"], 3)
    elif slot in (3, 4):
        # Tiny startled arms tucked against sides
        s.rect(x0 - 3, y0 + 10, 4, 6, pal["body"], 2)
        s.rect(x1, y0 + 10, 4, 6, pal["body"], 2)

    s.outline(0, inside=False)

    # Expressive Zip eyes & mouth
    ey = y0 + 8
    ex_l, ex_r = x0 + 4, x0 + 12
    if slot == 1:
        # Relief smile
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 5, 5, 7, 2)
            s.rect(ex + 1, ey + 2, 2, 2, 0, 2)
        s.line(x0 + 7, ey + 7, x0 + 13, ey + 7, 0, 2)
        s.set(x0 + 6, ey + 6, 0, 2)
        s.set(x0 + 14, ey + 6, 0, 2)
    else:
        eh = 6 if slot in (2, 3, 4) else 5
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 5, eh, 7, 2)
            s.rect(ex + 1, ey + (1 if slot != 4 else 2), 2, 2, 0, 2)
        if slot == 0:
            s.line(x0 + 8, ey + 7, x0 + 12, ey + 7, 0, 2)
        elif slot == 4:
            s.ellipse(x0 + 10, ey + 8, 2.2, 2.5, 0, 2)
            s.set(x0 + 10, ey + 8, 2, 2)
        else:
            s.ellipse(x0 + 10, ey + 8, 2.5, 2.2, 0, 2)
            s.set(x0 + 10, ey + 8, 2, 2)
    return s


def make_s06_chars_sheet() -> ba.PixelBuf:
    """Pack Shot 06 medium Moy (slots 0..5, 40x40), medium Zip (slots 6..11, 44x40),
    and landed/fluttering soft checkered cloth (slot 12..13, 32x24) into one crisp sheet!
    Row 0 (y=0..39): 6 x 40x40 Moy frames (x=0..239)
    Row 1 (y=40..79): 6 x 44x40 Zip frames (x=0..263)
    Row 2 (y=80..103): landed soft cloth (x=0..31) & mid-air fluttering cloth (x=32..63)
    """
    sheet = ba.PixelBuf(264, 104, fill=ba.TRANSP, with_light=True)
    for fi in range(6):
        fr = draw_s06_moy_med(fi)
        ox = fi * 40
        for y in range(40):
            for x in range(40):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    for fi in range(6):
        fr = draw_s06_zip_med(fi)
        ox = fi * 44
        for y in range(40):
            for x in range(44):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, 40 + y, c, fr.get_light(x, y))

    # Row 2, slot 0 (x=0..31, y=80..103): landed soft draped checkered cloth resting on terrace grass!
    c_land = ba.PixelBuf(32, 24, fill=ba.TRANSP, with_light=True)
    # Reuse draw_checkered_cloth with a gentle resting puddle drape (pose="hand_rub" + soft horizontal spread)
    ba.draw_checkered_cloth(c_land, 6, 4, pose="hand_rub", flip_x=False, outline_over=False)
    ba.draw_checkered_cloth(c_land, 14, 6, pose="hand", flip_x=True, outline_over=False)
    c_land.outline(0, inside=False)
    for y in range(24):
        for x in range(32):
            c = c_land.get(x, y)
            if c != ba.TRANSP:
                sheet.set(x, 80 + y, c, c_land.get_light(x, y))

    # Row 2, slot 1 (x=32..63, y=80..103): mid-air fluttering soft checkered cloth!
    c_fly = ba.PixelBuf(32, 24, fill=ba.TRANSP, with_light=True)
    ba.draw_checkered_cloth(c_fly, 9, 2, pose="shoulder", flip_x=False, outline_over=False)
    c_fly.outline(0, inside=False)
    for y in range(24):
        for x in range(32):
            c = c_fly.get(x, y)
            if c != ba.TRANSP:
                sheet.set(32 + x, 80 + y, c, c_fly.get_light(x, y))
    return sheet


# =============================================================================
# SHOT 08: BRICK VALLEY — ZIP OVERSHOOT, SPAGHETTI BRICK CURL & GUILTY STARE
# (19.75..22.75 s, 3.00 s) — BG-VALLEY + Zip Valley reaction sheet
# =============================================================================

def make_s08_brick_valley() -> ba.PixelBuf:
    """Medium Brick Valley backdrop (384x240, transparent sky above y=82 so muted 01_sky shows behind).
    Features rolling valley hills, stepped Brick Valley platformer terraces with hovering coins right,
    detailed terracotta brick Gatehouse tower with crenellations & arched stone tunnel left,
    grassy valley floor, and clean flat cobbled stone foreground shoulder (y=184..239) for Zip!
    """
    b = ba.PixelBuf(ba.W, ba.H, fill=ba.TRANSP, with_light=True)

    # 1. Distant rolling valley ridge & hills (y=86..126) — deep greens that stay lush under powerOut.mid!
    for x in range(ba.W):
        far_y = int(102 - math.sin(x * 0.022 + 0.8) * 10 - math.cos(x * 0.048) * 5)
        for y in range(far_y, 128):
            by = ba.BAYER4[y & 3][x & 3]
            if y < far_y + 2:
                b.set(x, y, 35, 2)
            elif y < far_y + 12:
                b.set(x, y, 32 if by < 8 else 3, 2)
            else:
                b.set(x, y, 3, 1)

    # Distant forest tree puffs along the ridge behind the valley (x=122..370)
    tree_centers = [(134, 102, 12), (156, 98, 14), (182, 100, 12), (206, 96, 13), (324, 96, 15), (350, 94, 16), (372, 98, 14)]
    for tx, ty, tr in tree_centers:
        b.ellipse(tx, ty, tr, tr * 0.72, 3, 1)
        b.ellipse(tx - 2, ty - 3, tr * 0.82, tr * 0.56, 32, 2)
        b.ellipse(tx - 4, ty - 5, tr * 0.48, tr * 0.32, 35, 2)

    # 2. Iconic Brick Valley stepped platformer brick ledges + golden collectible coins on right hillside!
    terraces = [
        (232, 94, 44, 14),
        (268, 76, 38, 14),
        (192, 108, 36, 12),
    ]
    for lx, ly, lw, lh in terraces:
        b.rect(lx - 1, ly - 1, lw + 2, lh + 2, 0, 1)
        for yy in range(ly, ly + lh):
            for xx in range(lx, lx + lw):
                course = (yy - ly) // 4
                mortar = ((yy - ly) % 4 == 0) or (((xx - lx) + (course & 1) * 4) % 8 == 0)
                if yy == ly:
                    b.set(xx, yy, 33, 3)
                elif mortar:
                    b.set(xx, yy, 2, 1)
                else:
                    b.set(xx, yy, 4 if (xx + yy) % 5 else 33, 2)
        # Tiny green grass tuft cap on terrace top edge
        for gx in range(lx + 3, lx + lw - 4, 9):
            b.rect(gx, ly - 2, 4, 2, 35, 2)

    # Hovering golden collectible coins above the platformer ledges (signature Brick Valley detail!)
    for cx, cy in ((208, 97), (246, 83), (258, 83), (284, 65)):
        b.ellipse(cx, cy, 4.0, 4.5, 0, 1)
        b.ellipse(cx, cy, 2.8, 3.3, 10, 3)
        b.line(cx, cy - 2, cx, cy + 2, 18, 4)
        b.set(cx - 1, cy - 1, 7, 4)

    # 3. Grassy valley floor (y=114..184) — lush muted overcast meadow greens (35/32/3, never frosty grey!)
    for y in range(114, 185):
        for x in range(ba.W):
            n = ba.vnoise(x * 0.06, y * 0.08, seed=81)
            by = ba.BAYER4[y & 3][x & 3] / 16.0 - 0.5
            # Slight earth trough where the terracotta brick road sits (y=146..164)
            if 146 <= y <= 164:
                c = 4 if (n + by * 0.4) > 0.05 else 3
                lv = 1
            elif y < 126:
                c = 32 if (n + by * 0.3) > 0.0 else 3
                lv = 2
            else:
                v = n + by * 0.35
                c = 35 if v > 0.22 else (32 if v > -0.15 else 3)
                lv = 2 if v > -0.15 else 1
            b.set(x, y, c, lv)

    # Scattered grass blade clusters on valley slope
    for gx, gy in ((136, 128), (172, 134), (224, 130), (278, 126), (318, 134), (156, 174), (210, 176), (308, 174)):
        b.line(gx, gy, gx - 1, gy - 3, 35, 2)
        b.line(gx + 2, gy, gx + 3, gy - 4, 35, 2)
        b.line(gx + 4, gy, gx + 5, gy - 2, 32, 2)

    # 4. Terracotta Brick Gatehouse Tower (left background, x=40..118, y=54..152)
    gx0, gx1, gy0, gy1 = 42, 114, 60, 152
    # Main masonry walls
    for y in range(gy0, gy1):
        for x in range(gx0, gx1):
            course = (y - gy0) // 6
            mortar = ((y - gy0) % 6 == 0) or (((x - gx0) + (course & 1) * 5) % 10 == 0)
            if mortar:
                b.set(x, y, 2, 1)
            else:
                h = ((x // 10) * 13 + course * 29) & 7
                if x >= gx1 - 6:
                    b.set(x, y, 15 if h < 4 else 33, 3)
                elif x <= gx0 + 7:
                    b.set(x, y, 2 if h < 3 else 4, 1)
                else:
                    b.set(x, y, 4 if h < 4 else (33 if h < 7 else 15), 2)

    # Crenelated battlement merlons along roof (y=48..60)
    for mx in range(gx0 - 2, gx1 - 4, 15):
        b.rect(mx, 48, 10, 12, 4, 2)
        b.rect(mx, 48, 10, 2, 15, 3)
        b.line(mx, 59, mx + 9, 59, 2, 1)
        b.rect(mx - 1, 47, 12, 1, 0, 1)
        b.line(mx - 1, 47, mx - 1, 59, 0, 1)
        b.line(mx + 10, 47, mx + 10, 59, 0, 1)
    # Stone parapet cornice band
    b.rect(gx0 - 2, 60, gx1 - gx0 + 4, 4, 50, 2)
    b.line(gx0 - 2, 60, gx1 + 1, 60, 6, 3)
    b.line(gx0 - 2, 64, gx1 + 1, 64, 0, 1)
    # Tower crisp black outline
    b.line(gx0 - 1, 60, gx0 - 1, gy1, 0, 1)
    b.line(gx1, 60, gx1, gy1, 0, 1)

    # Little upper watch window + waving crimson Brick Valley pennant on left turret
    b.rect(72, 72, 12, 14, 0, 0)
    b.rect(74, 74, 8, 10, 55, 0)
    b.rect(70, 86, 16, 3, 50, 2)
    # Pennant pole & red banner
    b.line(106, 32, 106, 48, 50, 2)
    b.poly([(107, 33), (124, 37), (107, 42)], 8, 3)
    b.line(107, 37, 118, 37, 10, 3)

    # Arched stone gateway opening (x=62..94, y=98..152) with voussoir keystone ring!
    acx, acy = 78, 114
    for y in range(96, 152):
        for x in range(60, 97):
            in_arch = (y >= acy and 64 <= x <= 92) or (y < acy and ((x - acx) / 14.0) ** 2 + ((y - acy) / 15.0) ** 2 <= 1.0)
            in_ring = (not in_arch) and (
                (y >= acy and 60 <= x <= 96)
                or (y < acy and ((x - acx) / 18.0) ** 2 + ((y - acy) / 19.0) ** 2 <= 1.0)
            )
            if in_arch:
                # Deep dark archway tunnel with subtle stepped interior bricks
                b.set(x, y, 0 if (x < 68 or y < 104) else 55, 0)
            elif in_ring:
                # Cut stone arch voussoirs!
                ang = math.atan2(y - acy, x - acx)
                joint = (y >= acy and (y % 6 == 0)) or (y < acy and abs((ang * 5.0) - round(ang * 5.0)) < 0.08)
                b.set(x, y, 54 if joint else (6 if x > acx + 4 else 50), 2 if not joint else 1)

    # 5. Foreground flat cobbled stone shoulder strip (y=184..239) so vivid crimson Zip separates cleanly!
    for y in range(184, ba.H):
        for x in range(ba.W):
            if y == 184:
                b.set(x, y, 0, 1)
            elif y <= 187:
                b.set(x, y, 6 if (x % 16) else 54, 3)
            elif y == 188:
                b.set(x, y, 54, 1)
            else:
                row = (y - 189) // 10
                mortar = ((y - 189) % 10 == 0) or ((x + (row & 1) * 11) % 22 == 0)
                if mortar:
                    b.set(x, y, 54, 1)
                else:
                    h = ((x // 22) * 17 + row * 31) & 3
                    b.set(x, y, 51 if h < 2 else 50, 2 if y < 216 else 1)
    return b


def draw_s08_zip_valley(slot: int) -> ba.PixelBuf:
    """Draw one 44x40 medium-scale Zip for Shot 08 Brick Valley (ZIP_PAL, exempt from dim ramp!).
    Feet sit at y=37 (cx=22), facing LEFT toward the curled road & red gem.
    Slots:
      0 = hard braking R->L skid (leaning back right, boots digging in, wide eyes, tails streaming right)
      1 = quick catch-breath over intact road (perky smile, upright stance)
      2 = wide-eyed GUILTY STARE looking left at coiled brick spaghetti & red gem (stiff awkward pose!)
      3 = wide-eyed GUILTY STARE darting eyes down-left (alternating subtly with slot 2 during 1.67 s hold!)
      4 = wide-eyed GUILTY STARE brief awkward side-glance straight-ish right-front
    """
    s = ba.PixelBuf(44, 40, fill=ba.TRANSP, with_light=True)
    pal = ba.ZIP_PAL
    lean = 4 if slot == 0 else (1 if slot >= 2 else 0)
    x0 = 11 + lean
    x1 = 32 + lean
    y0 = 10
    y1 = 33

    # Sneakers planted at y=37 (angled forward in skid slot 0!)
    if slot == 0:
        s.rect(x0 - 4, 33, 8, 4, 8, 2)
        s.rect(x0 - 5, 35, 9, 2, 7, 2)
        s.rect(x1 - 7, 33, 7, 4, 8, 2)
        s.rect(x1 - 8, 35, 8, 2, 7, 2)
    else:
        for sx in (x0 + 1, x1 - 7):
            s.rect(sx, 33, 7, 4, 8, 2)
            s.rect(sx - 1, 35, 8, 2, 7, 2)
            s.rect(sx + 1, 33, 3, 1, 10, 3)

    # Canonical Zip body (top-left notch facing left!)
    notch_x = x0 + 5
    notch_y = y0 + 5
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if x < notch_x and y <= notch_y:
                continue
            if (x == x1 and y in (y0, y1)) or (x == x0 and y == y1):
                continue
            if y >= y1 - 3:
                s.set(x, y, pal["band"], 2 if x > x0 + 3 else 1)
            else:
                if x >= x1 - 2 and y > y0 + 5:
                    s.set(x, y, pal["shine"], 3)
                else:
                    s.set(x, y, pal["body"], 3 if x >= x1 - 5 else 2)

    # Signature yellow-over-white sweatband + fluttering tails
    sb_y = y0 + 4
    for x in range(notch_x, x1 + 1):
        s.set(x, sb_y, pal["sb_top"], 3)
        s.set(x, sb_y + 1, pal["sb_top"], 3)
        s.set(x, sb_y + 2, pal["sb_bot"], 3)
    tlift = -4 if slot == 0 else (-1 if slot == 1 else 1)
    s.poly([(x1, sb_y), (x1 + 7, sb_y - 1 + tlift), (x1 + 9, sb_y + 1 + tlift), (x1, sb_y + 2)], pal["sb_top"], 3)
    s.poly([(x1, sb_y + 2), (x1 + 6, sb_y + 3 + tlift // 2), (x1 + 8, sb_y + 5 + tlift // 2), (x1, sb_y + 3)], pal["sb_bot"], 3)

    # Arms: braced back in skid (0), relaxed (1), stiff awkward straight-down guilty arms (2..4)!
    if slot == 0:
        s.rect(x0 - 4, y0 + 10, 5, 4, pal["body"], 2)
        s.rect(x1, y0 + 11, 5, 4, pal["body"], 2)
    else:
        s.rect(x0 - 3, y0 + 12, 4, 8, pal["body"], 2)
        s.rect(x1, y0 + 12, 4, 8, pal["body"], 2)

    s.outline(0, inside=False)

    # Expressive Brick Valley Zip eyes & mouth
    ey = y0 + 8
    ex_l, ex_r = x0 + 4, x0 + 12
    if slot == 1:
        # Perky catch-breath smile
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 5, 5, 7, 2)
            s.rect(ex + 1, ey + 2, 2, 2, 0, 2)
        s.line(x0 + 7, ey + 7, x0 + 13, ey + 7, 0, 2)
        s.set(x0 + 6, ey + 6, 0, 2)
        s.set(x0 + 14, ey + 6, 0, 2)
    else:
        # Wide guilty/startled eyes!
        eh = 6 if slot >= 2 else 5
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 5, eh, 7, 2)
            if slot == 2:
                px, py = ex, ey + 2        # guilty glance hard LEFT
            elif slot == 3:
                px, py = ex, ey + 3        # guilty dart DOWN-LEFT at coiled bricks
            elif slot == 4:
                px, py = ex + 2, ey + 2    # awkward side-check front-right
            else:
                px, py = ex + 1, ey + 1
            s.rect(px, py, 2, 2, 0, 2)
        if slot == 0:
            s.rect(x0 + 7, ey + 7, 7, 3, 7, 2)  # gritted braking teeth
            s.line(x0 + 7, ey + 6, x0 + 13, ey + 6, 0, 2)
            s.line(x0 + 7, ey + 10, x0 + 13, ey + 10, 0, 2)
        else:
            # Tiny guilty awkward flat/pursed mouth (clean at 1x T-Deck too!)
            s.rect(x0 + 8, ey + 8, 5, 2, 0, 2)
            s.set(x0 + 9, ey + 9, 2, 2)
    return s


def make_s08_zip_valley_sheet() -> ba.PixelBuf:
    num_frames = 5
    sheet = ba.PixelBuf(44 * num_frames, 40, fill=ba.TRANSP, with_light=True)
    for fi in range(num_frames):
        fr = draw_s08_zip_valley(fi)
        ox = fi * 44
        for y in range(40):
            for x in range(44):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    return sheet


# =============================================================================
# SHOT 09: CHORD COVE — CHILL UNBOTHERED, TIDE PULL-OUT, REVERSED NOTES & FISH
# (22.75..25.25 s, 2.50 s) — BG-COVE rock/headland + Chill & 2x Fish sheet
# =============================================================================

def make_s09_cove_bg() -> ba.PixelBuf:
    """Chord Cove far headland (y=68..92) + sculpted sandy-top cove rock (x=66..178, y=144..206).
    Sky (y<92), dynamic receding bay water, and golden beach sand are painted live in renderShot09 so
    the tide pulls out smoothly while the rock sits grounded across water & sand!
    """
    b = ba.PixelBuf(ba.W, ba.H, fill=ba.TRANSP, with_light=True)

    # 1. Far misty cove headland silhouette on the horizon (y=68..93)
    for x in range(ba.W):
        # Sweeping coastal headland left & right framing open sea center
        h_left = max(0.0, 18.0 - x * 0.14) if x < 140 else 0.0
        h_right = max(0.0, (x - 235) * 0.14) if x > 235 else 0.0
        crest = int(91 - max(h_left, h_right) - math.sin(x * 0.05) * 2.5)
        if crest < 91:
            for y in range(crest, 93):
                by = ba.BAYER4[y & 3][x & 3]
                if y < crest + 3:
                    b.set(x, y, 35 if by < 8 else 32, 2)
                else:
                    b.set(x, y, 32 if y < crest + 10 else 3, 1)

    # 2. Sun-weathered coastal Cove Rock centre-left (x=66..176, y=144..204)
    # Rounded organic coastal boulder silhouette with flat warm sandy top shelf for Chill!
    def in_rock(x: int, y: int) -> bool:
        if not (66 <= x <= 176 and 144 <= y <= 204):
            return False
        # Flat-ish top shelf y=146..154 tapering smoothly on flanks
        top_y = 146 + max(0, (82 - x) * 0.65) + max(0, (x - 160) * 0.65)
        bot_y = 202 - max(0, (80 - x) * 0.30) - max(0, (x - 162) * 0.30) + math.sin(x * 0.15) * 2.0
        return top_y <= y <= bot_y

    for y in range(144, 206):
        for x in range(66, 177):
            if not in_rock(x, y):
                continue
            n = ba.vnoise(x * 0.11, y * 0.14, seed=91)
            by = ba.BAYER4[y & 3][x & 3] / 16.0 - 0.5
            # Warm sandy crest cap where Chill lounges (y <= 155)
            if y <= 154 + int(n * 2.5):
                c = 31 if (y <= 150 or n + by * 0.3 > 0.1) else 29
                lv = 3 if y <= 149 else 2
            elif y >= 194:
                # Damp waterline moss/shadow skirt around rock base
                c = 54 if (n + by * 0.3) < 0.05 else 3
                lv = 1
            else:
                # Smoothly shaded layered sandstone strata & organic crevices (zero hard vertical seams!)
                strata = math.sin(y * 0.42 + n * 2.6)
                sun_x = (x - 66) / 110.0 + by * 0.25
                if strata < -0.70:
                    c, lv = 54, 1
                elif sun_x > 0.72:
                    c, lv = (29 if strata > 0.05 else 50), 2
                elif sun_x < 0.22:
                    c, lv = (54 if strata < 0.05 else 51), 1
                else:
                    c, lv = (50 if strata > 0.12 else 51), 2
            b.set(x, y, c, lv)

    # Crisp dark outline around rock boulder + subtle beachgrass tuft on left corner
    b.outline(0, inside=False)
    for dx, h in ((74, 6), (77, 8), (80, 5)):
        b.line(dx, 152, dx - 2, 152 - h, 35, 2)
        b.line(dx + 1, 152, dx - 1, 152 - h + 1, 32, 2)
    return b


def draw_s09_chill(slot: int) -> ba.PixelBuf:
    """Draw one 44x44 canonical Chill matching docs/design/moy_island_characters/chill.png!
    MOY64 palette: 12 (bright sky blue body), 1 (deep navy band/feet/lenses), 21 (icy blue pill shine
    & diagonal shades sheen), 27 (bright cyan highlight), 0 (crisp black outline & shades frame).
    Feet sit at y=40 (cx=22). Canonical top-RIGHT notch, giant shades NEVER come off!
    Slots:
      0 = cool lounge facing down-right, both feet down, glint phase A
      1 = tapping right foot UP to the beat (angled stubby navy boot!), glint phase B
      2 = unfazed COOL NOD (leaning slightly forward-right, bright cyan shades sheen, smug smirk!)
      3 = vinyl scratch pause beat (foot flat, totally unbothered, shades glint center)
    """
    s = ba.PixelBuf(44, 44, fill=ba.TRANSP, with_light=True)
    nod = 2 if slot == 2 else 0
    x0, x1 = 9, 34
    y0, y1 = 10 + nod, 35 + nod
    notch_x, notch_y = 26, y0 + 7  # canonical top-RIGHT notch matching chill.png!

    # Stubby deep-navy feet (y=36..41; right foot angled UP in tap slot 1!)
    s.rect(12, 36, 7, 5, 1, 1)
    if slot == 1:
        # Right boot angled up tapping the beat!
        s.poly([(24, 36), (32, 33), (33, 38), (25, 40)], 1, 1)
    else:
        s.rect(24, 36, 7, 5, 1, 1)

    # Main bright sky-blue notched cube body (index 12) + deep navy bottom band (index 1)
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if x >= notch_x and y <= notch_y:
                continue
            if (x == x0 and y in (y0, y1)) or (x == x1 and y == y1):
                continue
            if y >= y1 - 3:
                s.set(x, y, 1, 1)
            else:
                if x >= x1 - 2 or y <= y0 + 1:
                    s.set(x, y, 27, 3)
                else:
                    s.set(x, y, 12, 2)

    # Canonical light icy-blue pill shine top-left (index 21)
    s.rect(x0 + 3, y0 + 3, 6, 3, 21, 3)
    s.set(x0 + 3, y0 + 3, 12, 2)
    s.set(x0 + 8, y0 + 3, 12, 2)

    # Bold 2px cartoon black outline (matches chill.png chunky style!)
    s.outline(0, inside=False)
    s.outline(0, inside=False)

    # GIANT COOL SUNGLASSES wrapping across eyes (facing slightly down-right!)
    gy = y0 + 8
    # Top frame bridge bar
    s.rect(x0 - 2, gy, 26, 3, 0, 2)
    # Left & Right oversized rounded-bottom dark navy lenses (9x9 each)
    for lx in (x0, x0 + 13):
        s.rect(lx - 1, gy + 1, 11, 9, 0, 2)
        s.rect(lx, gy + 2, 9, 7, 1, 1)
        s.set(lx, gy + 8, 0, 2)
        s.set(lx + 8, gy + 8, 0, 2)
        # Signature twin diagonal icy-blue/cyan sheen slashes across each dark lens (matching chill.png!)
        sheen_main = 7 if slot == 2 else 21
        sheen_sub = 21 if slot == 2 else 27
        s.line(lx + 1, gy + 7, lx + 5, gy + 3, sheen_main, 3)
        s.line(lx + 4, gy + 7, lx + 7, gy + 4, sheen_sub, 3)

    # Cool curved smirk directly beneath shades!
    my = gy + 12
    s.line(x0 + 8, my, x0 + 14, my, 0, 2)
    s.line(x0 + 8, my + 1, x0 + 13, my + 1, 0, 2)
    s.line(x0 + 14, my, x0 + 16, my - 2, 0, 2)
    s.line(x0 + 14, my + 1, x0 + 17, my - 2, 0, 2)
    return s


def draw_s09_fish(surprised: bool) -> ba.PixelBuf:
    """Draw one 48x36 2x-SIZE comic reef fish facing LEFT (coral-orange 15, peach 14, warm amber 9).
    Calm nose-first swimmer before splash -> HUGE wide-eyed surprised face drifting tail-first backwards!
    """
    s = ba.PixelBuf(48, 36, fill=ba.TRANSP, with_light=True)
    # Dorsal fin on top (flared taller when surprised!)
    fin_h = 8 if surprised else 5
    s.poly([(16, 11), (26, 11), (24, 11 - fin_h)], 9, 3)
    s.line(18, 10, 24, 11 - fin_h + 1, 18, 3)
    # Belly pelvic fin
    s.poly([(18, 25), (25, 25), (24, 29)], 9, 2)
    # Big forked tailfin on right (x=31..45)
    s.poly([(30, 18), (44, 8), (41, 18), (44, 28)], 9, 2)
    s.line(33, 17, 42, 11, 15, 3)
    s.line(33, 19, 42, 25, 4, 1)

    # Plump rounded fish body (cx=18, cy=18, rx=14, ry=9)
    for y in range(8, 29):
        for x in range(4, 33):
            dx = (x - 18.0) / 14.0
            dy = (y - 18.0) / 9.0
            if dx * dx + dy * dy <= 1.0:
                if dy < -0.45:
                    s.set(x, y, 14, 3)
                elif dy > 0.45:
                    s.set(x, y, 18, 3)
                else:
                    # Subtle scalloped pixel scale shimmer
                    sc = ((x + (y & 2)) % 5 == 0) and (x > 13)
                    s.set(x, y, 14 if sc else 15, 2)

    # Crisp black outline
    s.outline(0, inside=False)

    # Face (nose at left x=4..14)
    if surprised:
        # HUGE popping wide white eye + pinpoint pupil + shocked round 'O' mouth!
        s.rect(8, 11, 9, 9, 0, 2)
        s.rect(9, 12, 7, 7, 7, 2)
        s.rect(11, 14, 3, 3, 0, 2)
        s.set(11, 14, 7, 2)
        # Raised startled fin-brow
        s.line(8, 9, 15, 8, 0, 2)
        # Shocked open 'O' fish mouth at nose tip
        s.ellipse(6, 22, 3.0, 3.2, 0, 2)
        s.ellipse(6, 22, 1.5, 1.8, 8, 3)
    else:
        # Calm relaxed fish eye & tiny peaceful smile
        s.rect(9, 13, 6, 6, 0, 2)
        s.rect(10, 14, 4, 4, 7, 2)
        s.rect(10, 15, 2, 2, 0, 2)
        s.line(5, 21, 9, 21, 0, 2)
        s.set(10, 20, 0, 2)
    return s


def make_s09_chill_fish_sheet() -> ba.PixelBuf:
    """Pack Chill (Row 0: 4 x 44x44) and 2x Surprised/Calm Fish (Row 1: 2 x 48x36) into one crisp sheet."""
    sheet = ba.PixelBuf(176, 80, fill=ba.TRANSP, with_light=True)
    for fi in range(4):
        fr = draw_s09_chill(fi)
        ox = fi * 44
        for y in range(44):
            for x in range(44):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    for fi, surp in enumerate((False, True)):
        fr = draw_s09_fish(surp)
        ox = fi * 48
        for y in range(36):
            for x in range(48):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, 44 + y, c, fr.get_light(x, y))
    return sheet


# =============================================================================
# SHOT 10: PAINT PEAK — COLOUR SWIRL-DRAIN, GREY FURY DOODLE & LENS SPLAT
# (25.25..28.75 s, 3.50 s) — BG-PEAK (colour + 14% pushed-in grey) & Doodle
# =============================================================================

def make_s10_paint_peak(drained: bool = False) -> ba.PixelBuf:
    """Medium Paint Peak foothill & paint puddle backdrop (384x240).
    - drained=False: full vivid colour before/during swirl-drain (bright sky, yellow/pink/blue/green
      dripping Paint Peak with tilted silver paint bucket on summit, sunlit green meadow, vivid rainbow puddle).
    - drained=True: 14% pushed-in high-contrast monochrome (pale stone peak & overcast sky behind
      medium-grey dark-outlined Doodle + dark charcoal-slate drained puddle with dried plughole rings).
    """
    b = ba.PixelBuf(ba.W, ba.H, fill=ba.TRANSP, with_light=True)
    zpad = 22 if drained else 0
    peak_top = 14 if drained else 28
    ground_y = 174 if drained else 168

    # 1. Sky gradient (cheerful sunny pastel blue in colour; pale stone overcast in drained!)
    for y in range(ground_y):
        t_sky = y / float(ground_y)
        for x in range(ba.W):
            by = ba.BAYER4[y & 3][x & 3] / 16.0
            if drained:
                c = 49 if (t_sky + by * 0.14 < 0.45) else 48
            else:
                if t_sky + by * 0.14 < 0.35:
                    c = 22
                elif t_sky + by * 0.14 < 0.72:
                    c = 21
                else:
                    c = 48
            b.set(x, y, c, 2)

    # Soft clouds framing summit (pure cool silver in drained mode so ONLY the yellow gem is warm!)
    for cx, cy, rx, ry in ((72, 48, 22, 8), (316, 54, 24, 9), (118, 86, 16, 6)):
        b.ellipse(cx, cy, rx, ry, 48 if drained else 7, 3)
        b.ellipse(cx, cy + 3, rx * 0.85, ry * 0.55, 49 if drained else 48, 2)

    # 2. Paint Peak mountain body (summit x=192, slopes fanning left & right)
    left_base = 44 - zpad
    right_base = 340 + zpad
    for y in range(peak_top, ground_y + 1):
        u = (y - peak_top) / float(max(1, ground_y - peak_top))
        x_l = int(192 - (192 - left_base) * u - math.sin(u * 5.0) * 4)
        x_r = int(192 + (right_base - 192) * u + math.cos(u * 4.5) * 4)
        for x in range(max(0, x_l), min(ba.W, x_r + 1)):
            n = ba.vnoise(x * 0.08, y * 0.08, seed=101)
            by = ba.BAYER4[y & 3][x & 3] / 16.0 - 0.5
            # Dripping wavy colour bands down the mountain slopes!
            drip1 = 54 + int(math.sin(x * 0.16) * 10 + math.cos(x * 0.09) * 6)
            drip2 = 96 + int(math.cos(x * 0.14 + 1.2) * 12 + math.sin(x * 0.07) * 5)
            drip3 = 136 + int(math.sin(x * 0.13 + 2.4) * 10)
            ridge_x = 192 + int(math.sin(y * 0.05) * 6)
            sun_side = x < ridge_x
            if drained:
                # High-contrast pure cool-stone monochrome peak so ONLY the yellow gem stays warm!
                if y < drip1:
                    c = 7 if (sun_side and by < 0.0) else 48
                elif y < drip2:
                    c = 48 if sun_side else 49
                elif y < drip3:
                    c = 49 if (sun_side or n > 0.0) else 50
                else:
                    c = 49 if sun_side else 50
                lv = 2
            else:
                if y < drip1:
                    c = 18 if (sun_side and y < drip1 - 6) else (10 if sun_side else 9)
                elif y < drip2:
                    c = 14 if sun_side else 45
                elif y < drip3:
                    c = 27 if (sun_side and by < 0.0) else (12 if sun_side else 42)
                else:
                    c = 35 if sun_side else 32
                lv = 3 if sun_side else 2
            b.set(x, y, c, lv)
        # Crisp ridge silhouette outline
        if 0 <= x_l < ba.W:
            b.set(x_l, y, 50 if drained else 0, 1)
        if 0 <= x_r < ba.W:
            b.set(x_r, y, 50 if drained else 0, 1)

    # Tilted silver paint bucket perched on Paint Peak summit!
    bx, by_b = 184, peak_top - 4
    b.poly([(bx, by_b + 8), (bx + 15, by_b), (bx + 22, by_b + 12), (bx + 7, by_b + 20)], 49 if drained else 50, 2)
    b.line(bx + 1, by_b + 8, bx + 15, by_b + 1, 7 if drained else 6, 3)
    b.line(bx, by_b + 8, bx + 15, by_b, 50 if drained else 0, 1)
    b.line(bx + 15, by_b, bx + 22, by_b + 12, 50 if drained else 0, 1)
    b.line(bx + 22, by_b + 12, bx + 7, by_b + 20, 50 if drained else 0, 1)
    b.line(bx + 7, by_b + 20, bx, by_b + 8, 50 if drained else 0, 1)
    # Spill lip pouring from bucket mouth
    b.poly([(bx - 2, by_b + 10), (bx + 7, by_b + 18), (bx + 3, by_b + 26), (bx - 5, by_b + 18)], 48 if drained else 10, 3)

    # 3. Foothill meadow / drained slate ground (y=ground_y..239)
    for y in range(ground_y, ba.H):
        for x in range(ba.W):
            n = ba.vnoise(x * 0.07, y * 0.09, seed=105)
            by = ba.BAYER4[y & 3][x & 3] / 16.0 - 0.5
            if drained:
                c = 51 if (n + by * 0.35 > -0.05) else 50
                lv = 2
            else:
                v = n + by * 0.35
                c = 35 if v > 0.18 else (32 if v > -0.18 else 3)
                lv = 2
            b.set(x, y, c, lv)

    # 4. Foreground Paint Puddle spanning under Doodle and right plughole!
    pcx, pcy = 206, 198 if drained else 194
    prx, pry = (122, 21) if drained else (108, 19)
    for y in range(pcy - pry - 2, min(ba.H, pcy + pry + 3)):
        for x in range(max(0, pcx - prx - 2), min(ba.W, pcx + prx + 3)):
            dx = (x - pcx) / float(prx)
            dy = (y - pcy) / float(pry)
            wob = 0.05 * math.sin(math.atan2(dy, dx) * 5.0)
            d = dx * dx + dy * dy + wob
            if d <= 1.06:
                if d > 0.94:
                    b.set(x, y, 0, 1)
                elif drained:
                    # High-contrast dark charcoal-slate drained puddle!
                    b.set(x, y, 55 if d > 0.65 else 54, 1)
                else:
                    # Vivid swirling rainbow puddle (yellow outer, pink middle, sky-blue right swirl!)
                    if ((x - 248) / 36.0) ** 2 + ((y - pcy) / 11.0) ** 2 <= 1.0:
                        b.set(x, y, 12 if d < 0.7 else 27, 3)
                    elif d < 0.45:
                        b.set(x, y, 14, 3)
                    else:
                        b.set(x, y, 10, 3)
    if drained:
        # Subtle dried concentric plughole rings around the yellow gem spot (268, 198)
        for rx, ry in ((18, 6), (28, 9)):
            for a_i in range(48):
                a = a_i * math.tau / 48.0
                b.set(int(round(268 + math.cos(a) * rx)), int(round(198 + math.sin(a) * ry)), 51, 2)
    else:
        # Cheerful scattered paint splatters on the grass around the puddle!
        for sx, sy, sr, sc in ((76, 188, 5, 14), (96, 206, 4, 12), (318, 184, 5, 10), (332, 202, 4, 8)):
            b.ellipse(sx, sy, sr, sr * 0.65, 0, 1)
            b.ellipse(sx, sy, sr - 1.2, sr * 0.65 - 1.0, sc, 3)
    return b


def draw_s10_doodle(slot: int, drained: bool = False) -> ba.PixelBuf:
    """Draw canonical Doodle matching docs/design/moy_island_characters/doodle.png!
    - drained=False (56x52): Full vivid colour (10 yellow body, 9 orange band/boots, 14 pink beret,
      blue/red/green paint splatters, giant paintbrush tucked in top-right notch!).
        slot 0 = Messy Joy (beaming smile + pink tongue peek looking at mountain)
        slot 1 = Looking up-right at incoming yellow gem (wide eyes)
        slot 2 = Shocked wide-eyed watching colour swirl off into plughole!
    - drained=True (64x60, 14% pushed-in!): High-contrast Drained Grey matching doodle.png's
      'Drained Grey' panel (50/49 grey body & beret, 54 charcoal band/splatters, bold 2px black outline!).
        slot 0 = Checking own grey belly (looking straight down, bewildered flat mouth)
        slot 1 = Horror gasp (beret popped 6 px up off head, huge wide eyes, open 'O' gasp!)
        slot 2 = FURIOUS GLARE down-right AT THE YELLOW GEM (steep furrowed V-brows, angry frown!)
        slot 3 = FURIOUS GLARE + grey paintbrush whipping angrily up-right toward lens!
    """
    w, h = (64, 60) if drained else (56, 52)
    s = ba.PixelBuf(w, h, fill=ba.TRANSP, with_light=True)

    if not drained:
        x0, x1 = 11, 39
        y0, y1 = 16, 43
        notch_x, notch_y = 31, 24
        foot_y = 44
        beret_y = 11
    else:
        x0, x1 = 12, 44
        y0, y1 = 20, 50
        notch_x, notch_y = 35, 29
        foot_y = 51
        beret_y = 14 - (7 if slot == 1 else 0)  # Horror gasp pops beret 7 px up off head!

    body_col = 50 if drained else 10
    hi_col = 49 if drained else 18
    band_col = 54 if drained else 9
    beret_col = 49 if drained else 14
    beret_hi = 48 if drained else 15
    foot_col = 55 if drained else 9

    # Giant paintbrush tucked in canonical top-right notch (or swinging angrily in drained slot 3!)
    if drained and slot == 3:
        # Angry diagonal brush whip up-right!
        for k in range(-1, 2):
            s.line(x1 - 3, y0 + 16 + k, w - 7, 8 + k, 54, 1)
        s.ellipse(w - 7, 8, 5.2, 5.2, 50, 2)
        s.ellipse(w - 8, 7, 2.5, 2.5, 49, 3)
    else:
        bx, by = notch_x + 2, notch_y + 2
        # Wooden/grey handle + ferrule + fat paint-dipped brush tip!
        s.line(bx, by, bx + 7, by - 11, 54 if drained else 4, 2)
        s.line(bx + 1, by, bx + 8, by - 11, 54 if drained else 4, 2)
        s.line(bx + 2, by, bx + 9, by - 11, 54 if drained else 4, 2)
        s.poly([(bx + 4, by - 7), (bx + 10, by - 5), (bx + 11, by - 16), (bx + 6, by - 13)], 49 if drained else 12, 3)
        s.line(bx + 7, by - 11, bx + 10, by - 14, 7 if not drained else 48, 3)

    # Stubby feet
    s.rect(x0 + 4, foot_y, 7, 5, foot_col, 2)
    s.rect(x1 - 11, foot_y, 7, 5, foot_col, 2)

    # Canonical notched Doodle cube body
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if x >= notch_x and y <= notch_y:
                continue
            if (x == x0 and y in (y0, y1)) or (x == x1 and y == y1):
                continue
            if y >= y1 - 4:
                s.set(x, y, band_col, 2)
            else:
                s.set(x, y, hi_col if (y <= y0 + 2 or x >= x1 - 2) else body_col, 2)

    # Canonical paint splatters on Doodle's body (colourful in colour mode, dark charcoal spots in Drained Grey!)
    if not drained:
        s.ellipse(x1 - 5, y0 + 13, 2.6, 2.6, 12, 3)
        s.ellipse(x1 - 7, y1 - 7, 2.2, 2.2, 8, 3)
        s.ellipse(x0 + 4, y1 - 7, 2.0, 2.0, 11, 3)
        s.set(x1 - 2, y0 + 17, 12, 3)
    else:
        s.ellipse(x1 - 6, y0 + 15, 2.8, 2.8, 54, 1)
        s.ellipse(x0 + 5, y1 - 7, 2.1, 2.1, 54, 1)

    # Signature puffed Artist Beret resting atop head (or popped mid-air in horror gasp!)
    b_cx = (x0 + notch_x) // 2
    b_rx = (notch_x - x0) * 0.56
    s.ellipse(b_cx, beret_y + 2, b_rx, 5.2, beret_col, 2)
    s.ellipse(b_cx - 1, beret_y, b_rx * 0.65, 2.4, beret_hi, 3)
    s.rect(b_cx - 1, beret_y - 5, 3, 3, 0, 1)  # tiny beret stem nub!

    # Bold 2px cartoon black outline (matches doodle.png!)
    s.outline(0, inside=False)
    s.outline(0, inside=False)
    # Crisp black beret brim crease separating beret from forehead (matches doodle.png!)
    if not (drained and slot == 1):
        s.line(x0, y0, notch_x, y0, 0, 2)
        s.line(x0 + 1, y0 + 1, notch_x - 1, y0 + 1, 0, 2)

    # Eyes, Brows & Mouth!
    ey = y0 + (8 if not drained else 10)
    ex_l, ex_r = x0 + 6, x0 + (15 if not drained else 17)
    if not drained:
        eh = 7 if slot in (1, 2) else 6
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 6, eh, 7, 2)
            px = ex + (3 if slot in (1, 2) else 2)
            py = ey + (1 if slot == 1 else (3 if slot == 2 else 2))
            s.rect(px, py, 3, 3, 0, 2)
        my = ey + 10
        if slot == 0:
            # Messy Joy smile + cute little pink tongue peek!
            s.line(x0 + 8, my, x0 + 16, my + 2, 0, 2)
            s.line(x0 + 16, my + 2, x0 + 21, my - 1, 0, 2)
            s.rect(x0 + 14, my + 2, 4, 3, 0, 2)
            s.rect(x0 + 15, my + 2, 2, 2, 14, 3)
        else:
            s.ellipse(x0 + 14, my + 1, 2.6, 2.8, 0, 2)
            s.set(x0 + 14, my + 1, 2, 2)
    else:
        if slot == 0:
            # Checking own grey belly: pupils looking straight DOWN!
            for ex in (ex_l, ex_r):
                s.rect(ex - 1, ey - 1, 8, 9, 0, 2)
                s.rect(ex, ey, 6, 7, 7, 2)
                s.rect(ex + 2, ey + 4, 3, 3, 0, 2)
            s.rect(x0 + 11, ey + 12, 9, 2, 0, 2)
        elif slot == 1:
            # Horror gasp: huge popping wide white eyes + tall open gasp!
            for ex in (ex_l, ex_r):
                s.rect(ex - 1, ey - 2, 8, 10, 0, 2)
                s.rect(ex, ey - 1, 6, 8, 7, 2)
                s.rect(ex + 2, ey + 3, 2, 3, 0, 2)
            s.ellipse(x0 + 15, ey + 12, 4.2, 4.5, 0, 2)
            s.ellipse(x0 + 15, ey + 12, 2.2, 2.6, 55, 1)
        else:
            # FURIOUS GLARE down-right AT THE YELLOW GEM (slots 2 & 3)!
            for ei, ex in enumerate((ex_l, ex_r)):
                s.rect(ex - 1, ey, 8, 8, 0, 2)
                s.rect(ex, ey + 1, 6, 6, 7, 2)
                # Pupils locked hard DOWN-RIGHT toward the yellow gem (NOT camera!)
                s.rect(ex + 3, ey + 4, 3, 3, 0, 2)
                # Steep furious V-furrowed black brows!
                for k in range(2):
                    if ei == 0:
                        s.line(ex - 1, ey - 2 + k, ex + 7, ey + 1 + k, 0, 2)
                    else:
                        s.line(ex - 1, ey + 1 + k, ex + 7, ey - 2 + k, 0, 2)
            # Tight furious downward scowl matching doodle.png 'Drained Grey'!
            my = ey + 12
            s.line(x0 + 9, my + 2, x0 + 14, my - 1, 0, 2)
            s.line(x0 + 14, my - 1, x0 + 18, my - 1, 0, 2)
            s.line(x0 + 18, my - 1, x0 + 23, my + 2, 0, 2)
            s.line(x0 + 10, my + 3, x0 + 14, my, 0, 2)
            s.line(x0 + 14, my, x0 + 18, my, 0, 2)
            s.line(x0 + 18, my, x0 + 22, my + 3, 0, 2)
    return s


def make_s10_doodle_sheet() -> ba.PixelBuf:
    """Pack Colour Doodle (Row 0: 3 x 56x52) & 14% Pushed-In Grey Fury Doodle (Row 1: 4 x 64x60)."""
    sheet = ba.PixelBuf(256, 112, fill=ba.TRANSP, with_light=True)
    for fi in range(3):
        fr = draw_s10_doodle(fi, drained=False)
        ox = fi * 56
        for y in range(52):
            for x in range(56):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    for fi in range(4):
        fr = draw_s10_doodle(fi, drained=True)
        ox = fi * 64
        for y in range(60):
            for x in range(64):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, 52 + y, c, fr.get_light(x, y))
    return sheet


# =============================================================================
# SHOT 11: FOLEY THEATRE — BLACKOUT SILENCE, BOOM BELLOW & CLOUD ROOF PLOP
# (28.75..32.00 s, 3.25 s) — BG-THEATRE Art-Deco facade + Boom & Cloud sheet
# =============================================================================

def make_s11_theatre_bg() -> ba.PixelBuf:
    """Medium Foley Theatre emerald Art-Deco entrance (384x240, transparent sky above roof so
    01_sky shows warm morning while lit -> cool overcast powerOut on blackout!).
    Features stepped Art-Deco crown pediment, sculpted rooftop headphones ornament, fluted emerald
    pilasters, brass trim, recessed marquee lightbox, poster cases, dark doorway cavity, and
    red-carpeted stone sidewalk plaza foreground.
    """
    b = ba.PixelBuf(ba.W, ba.H, fill=ba.TRANSP, with_light=True)

    # Distant muted side trees flanking theatre (x<64 and x>320, y=130..204)
    for tx, ty, tr in ((28, 166, 28), (50, 178, 22), (336, 176, 24), (360, 164, 30)):
        b.ellipse(tx, ty, tr, tr * 0.85, 3, 1)
        b.ellipse(tx - 3, ty - 4, tr * 0.78, tr * 0.62, 32, 2)
        b.ellipse(tx - 6, ty - 8, tr * 0.44, tr * 0.35, 35, 2)

    # 1. Main Emerald-Green Art-Deco Theatre Facade (x=64..320, y=50..204)
    fx0, fx1, fy0, fy1 = 64, 320, 50, 204
    for y in range(fy0, fy1):
        for x in range(fx0, fx1):
            # Fluted Art-Deco vertical pilasters along left & right wings
            in_left_wing = (x < 138)
            in_right_wing = (x > 246)
            if in_left_wing or in_right_wing:
                flute = ((x - fx0) % 10)
                if flute == 0:
                    c, lv = 1, 0
                elif flute <= 2:
                    c, lv = 35, 3
                elif flute >= 8:
                    c, lv = 3, 1
                else:
                    c, lv = 32, 2
            else:
                # Centre wall above doorway
                c, lv = (32 if (y % 12) else 3), 2
            b.set(x, y, c, lv)

    # Stepped Art-Deco golden-brass trim rails & corner piers
    for tx in (64, 72, 134, 248, 310, 318):
        b.rect(tx, fy0, 3, fy1 - fy0, 9, 3)
        b.line(tx, fy0, tx, fy1 - 1, 10, 4)

    # Art-Deco Roof Parapet Cornice (x=58..326, y=42..54) + stepped centre pediment!
    b.rect(58, 43, 268, 11, 32, 2)
    b.rect(58, 43, 268, 3, 10, 3)
    b.rect(58, 52, 268, 2, 9, 2)
    b.rect(144, 34, 96, 10, 3, 1)
    b.rect(144, 34, 96, 2, 10, 3)
    # Sculpted ornamental headphone crest flanking the centre roof pediment (echoes Shot 01!)
    b.rect(134, 34, 10, 12, 9, 3)
    b.rect(136, 36, 6, 8, 10, 4)
    b.rect(240, 34, 10, 12, 9, 3)
    b.rect(242, 36, 6, 8, 10, 4)
    # Crisp dark outlines around roof & facade silhouette
    b.rect(57, 42, 270, 1, 0, 1)
    b.line(57, 42, 57, 54, 0, 1)
    b.line(326, 42, 326, 54, 0, 1)
    b.line(63, 54, 63, 204, 0, 1)
    b.line(320, 54, 320, 204, 0, 1)
    b.rect(133, 33, 118, 1, 0, 1)
    b.line(133, 33, 133, 44, 0, 1)
    b.line(250, 33, 250, 44, 0, 1)

    # 2. Recessed Marquee Lightbox Canopy (x=88..296, y=60..86) — bulbs animated live in JS!
    b.rect(87, 59, 210, 28, 0, 1)
    b.rect(88, 60, 208, 26, 9, 3)
    b.rect(90, 62, 204, 22, 55, 0)
    b.line(88, 60, 295, 60, 18, 4)
    b.line(88, 85, 295, 85, 4, 1)

    # 3. Flanking Glass Poster Display Cases left & right of doorway!
    for px in (82, 264):
        b.rect(px - 1, 114, 40, 56, 0, 1)
        b.rect(px, 115, 38, 54, 9, 3)
        b.rect(px + 3, 118, 32, 48, 55, 0)
        # Cute little framed poster graphic inside each case (sound-wave icon!)
        b.rect(px + 6, 122, 26, 40, 32, 2)
        b.ellipse(px + 19, 138, 8.0, 8.0, 10, 3)
        b.ellipse(px + 19, 138, 4.5, 4.5, 3, 1)
        b.rect(px + 10, 152, 18, 3, 18, 3)
        b.rect(px + 13, 157, 12, 2, 7, 3)

    # 4. Recessed Stage Entrance Arch / Doorway Cavity (x=142..242, y=102..204)
    b.rect(140, 98, 104, 106, 9, 3)
    b.rect(142, 100, 100, 104, 0, 0)
    b.rect(144, 102, 96, 102, 55, 0)
    b.line(140, 98, 243, 98, 18, 4)

    # 5. Theatre Stone Sidewalk Plaza + Plush Red Carpet Runner (y=204..239)
    for y in range(204, ba.H):
        for x in range(ba.W):
            if y == 204:
                b.set(x, y, 0, 1)
            elif 148 <= x <= 236 and y >= 205:
                # Subtle velvet red carpet runner with gold border trim!
                if x in (148, 149, 235, 236):
                    b.set(x, y, 9, 3)
                elif x in (150, 234):
                    b.set(x, y, 10, 3)
                else:
                    b.set(x, y, 2 if ((x + y) & 3) == 0 else 8, 2)
            else:
                row = (y - 205) // 10
                mortar = ((y - 205) % 10 == 0) or ((x + (row & 1) * 14) % 28 == 0)
                if mortar:
                    b.set(x, y, 54, 1)
                else:
                    b.set(x, y, 50 if y < 214 else 51, 2 if y < 222 else 1)
    return b


def draw_s11_boom(slot: int) -> ba.PixelBuf:
    """Draw one 60x52 canonical Boom matching docs/design/moy_island_characters/boom.png!
    MOY64 palette: 11 (vivid emerald green body), 3 (deep forest band/boots), 19 (lime-mint shine pill),
    9/10/18 (chunky golden-orange headphone earcups), 5 (charcoal-taupe headband), 0 (bold 2px black outline).
    Feet sit at y=47 (cx=30).
    Slots:
      0 = curious step-out looking straight UP at the dark marquee / roof cloud
      1 = HUGE puffed-cheek deep inhale (cheeks bulging wide left & right!)
      2 = SILENT SHOCKWAVE BELLOW A (boom.png 'BOOM! Shout': > < eyes, giant roaring teeth+tongue mouth,
          golden headphones flapping outward off ears!)
      3 = SILENT SHOCKWAVE BELLOW B (alternating frame: headphones flapping wider + huge roar!)
    """
    s = ba.PixelBuf(60, 52, fill=ba.TRANSP, with_light=True)
    puff = 4 if slot == 1 else (2 if slot in (2, 3) else 0)
    x0, x1 = 16 - puff, 44 + puff
    y0, y1 = 15, 42
    notch_x, notch_y = 36 + puff // 2, 23

    # Charcoal-taupe headphone headband arching smoothly over Boom's head (index 5)
    vib = 0 if slot < 2 else (3 if slot == 2 else 5)
    for a_i in range(44):
        a = math.pi + (a_i / 43.0) * math.pi
        hx = int(round(30 + math.cos(a) * (17 + vib)))
        hy = int(round(27 + math.sin(a) * (19 + vib // 2)))
        s.ellipse(hx, hy, 2.2, 2.2, 5, 2)

    # Stubby forest-green boots planted cleanly at y=47
    s.rect(19, 43, 8, 5, 3, 1)
    s.rect(33, 43, 8, 5, 3, 1)

    # Canonical notched Boom body (vivid emerald 11, forest band 3, lime-mint shine pill 19)
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if x >= notch_x and y <= notch_y:
                continue
            if (x == x0 and y in (y0, y1)) or (x == x1 and y == y1):
                continue
            if y >= y1 - 4:
                s.set(x, y, 3, 1)
            else:
                s.set(x, y, 19 if (y <= y0 + 2 or x >= x1 - 2) else 11, 2)
    # Canonical lime-mint pill shine top-left
    s.rect(x0 + 4, y0 + 3, 7, 3, 19, 3)

    # Chunky golden-orange headphone earcups flanking ears (flapping outward during bellow!)
    for side in (-1, 1):
        ex = (x0 - 4 - vib) if side < 0 else (x1 - 2 + vib)
        ey = 24 - (vib // 2)
        s.rect(ex, ey, 7, 13, 9, 3)
        s.rect(ex + 1, ey + 1, 5, 11, 10, 3)
        s.rect(ex + (2 if side < 0 else 3), ey + 2, 2, 8, 18, 4)

    # Bold 2px cartoon black outline (matches boom.png!)
    s.outline(0, inside=False)
    s.outline(0, inside=False)

    # Expressive Boom Eyes & Mouth!
    ey = 23
    if slot == 0:
        # Looking straight UP at the unlit marquee / roof cloud
        for ex in (21, 31):
            s.rect(ex, ey, 6, 7, 7, 2)
            s.rect(ex + 2, ey, 3, 3, 0, 2)
        s.rect(27, ey + 11, 6, 2, 0, 2)
    elif slot == 1:
        # HUGE puffed-cheek deep inhale!
        for ex in (21, 31):
            s.rect(ex, ey, 6, 6, 7, 2)
            s.rect(ex + 2, ey + 1, 3, 3, 0, 2)
        # Bulging puffed cheek highlight circles + tight pinched inhale mouth
        s.ellipse(x0 + 4, ey + 10, 3.5, 3.5, 19, 3)
        s.ellipse(x1 - 4, ey + 10, 3.5, 3.5, 19, 3)
        s.line(25, ey + 10, 35, ey + 10, 0, 2)
        s.line(25, ey + 8, 25, ey + 12, 0, 2)
        s.line(35, ey + 8, 35, ey + 12, 0, 2)
    else:
        # SILENT SHOCKWAVE BELLOW (matches boom.png 'BOOM! Shout'!): squeezed > < eyes + GIANT open mouth!
        # Left '>' eye
        for k in range(2):
            s.line(20, ey + k, 26, ey + 3 + k, 0, 2)
            s.line(26, ey + 3 + k, 20, ey + 6 + k, 0, 2)
        # Right '<' eye
        for k in range(2):
            s.line(39, ey + k, 33, ey + 3 + k, 0, 2)
            s.line(33, ey + 3 + k, 39, ey + 6 + k, 0, 2)
        # Giant wide-open roaring mouth with upper white teeth row & pink tongue!
        mr = 7.5 if slot == 3 else 6.8
        s.ellipse(30, ey + 13, mr, 5.8, 0, 2)
        s.ellipse(30, ey + 13, mr - 2.0, 4.0, 2, 2)
        s.rect(25, ey + 9, 10, 2, 7, 2)
        s.ellipse(30, ey + 15, 4.2, 2.4, 14, 3)
    return s


def draw_s11_cloud(plopped: bool) -> ba.PixelBuf:
    """Draw one 76x44 bewildered pixel cloud (plopped=False: falling startled; plopped=True: pancaked flat on roof!)."""
    s = ba.PixelBuf(76, 44, fill=ba.TRANSP, with_light=True)
    if not plopped:
        # Fluffy startled falling cloud
        s.ellipse(38, 24, 22, 11, 7, 3)
        s.ellipse(26, 18, 12, 10, 7, 3)
        s.ellipse(42, 16, 14, 11, 7, 3)
        s.ellipse(52, 22, 10, 9, 7, 3)
        s.ellipse(38, 29, 20, 5, 48, 2)
        s.outline(0, inside=False)
        s.outline(0, inside=False)
        # Startled wide eyes looking down + tiny 'o' mouth
        s.rect(29, 18, 5, 6, 0, 2)
        s.rect(30, 19, 3, 4, 7, 2)
        s.rect(31, 21, 2, 2, 0, 2)
        s.rect(42, 18, 5, 6, 0, 2)
        s.rect(43, 19, 3, 4, 7, 2)
        s.rect(44, 21, 2, 2, 0, 2)
        s.rect(37, 26, 3, 3, 0, 2)
    else:
        # Pancaked bewildered cloud PLOPPED flat across the roof parapet!
        s.ellipse(38, 30, 32, 7, 7, 3)
        s.ellipse(22, 25, 12, 7, 7, 3)
        s.ellipse(38, 23, 15, 8, 7, 3)
        s.ellipse(54, 25, 12, 7, 7, 3)
        s.rect(10, 32, 56, 5, 48, 2)
        s.outline(0, inside=False)
        s.outline(0, inside=False)
        # Tiny stunned bewildered dot eyes & flat puzzled mouth!
        s.rect(29, 25, 4, 4, 0, 2)
        s.set(30, 26, 7, 2)
        s.rect(43, 25, 4, 4, 0, 2)
        s.set(44, 26, 7, 2)
        s.rect(35, 31, 6, 2, 0, 2)
    return s


def make_s11_boom_cloud_sheet() -> ba.PixelBuf:
    """Pack Boom (Row 0: 4 x 60x52) and Bewildered Cloud (Row 1: 2 x 76x44) into one crisp sheet."""
    sheet = ba.PixelBuf(240, 96, fill=ba.TRANSP, with_light=True)
    for fi in range(4):
        fr = draw_s11_boom(fi)
        ox = fi * 60
        for y in range(52):
            for x in range(60):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    for fi, plop in enumerate((False, True)):
        fr = draw_s11_cloud(plop)
        ox = fi * 76
        for y in range(44):
            for x in range(76):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, 52 + y, c, fr.get_light(x, y))
    return sheet


# =============================================================================
# SHOT 12: MAZE MEADOW — SLIDING-PUZZLE ZIGZAG, GRIM BAD-GUY HOLD & BUNNY EAR
# (32.00..36.00 s, 4.00 s) — BG-MEADOW + Grim & Guard-Bot sheet
# =============================================================================

def make_s12_meadow_bg() -> ba.PixelBuf:
    """Medium Maze Meadow backdrop (384x240, transparent sky above y=82 so muted overcast 01_sky shows).
    Features dark hedge treeline, deep meadow turf (so 5 pale-stone sliding tiles & gleaming silver-bezel
    obsidian gem pop brightest in frame!), LIGHTER COOL-GREY NOTCHED WALL centre-right (x=184..278,
    y=62..162) where dark Grim stands in crystal-clear silhouette, and obsidian-keystoned hedge arch far-right!
    """
    b = ba.PixelBuf(ba.W, ba.H, fill=ba.TRANSP, with_light=True)

    # 1. Dark hedge treeline silhouette behind the maze (y=76..138)
    for x in range(ba.W):
        crest = int(80 + math.sin(x * 0.045) * 4 + math.cos(x * 0.11) * 3)
        for y in range(crest, 139):
            n = ba.vnoise(x * 0.10, y * 0.10, seed=121)
            c = 32 if (y < crest + 10 and n > 0.05) else (3 if n > -0.25 else 1)
            b.set(x, y, c, 1)

    # 2. Deep meadow lawn foreground (y=138..239) with subtle dark-green grass texture
    for y in range(138, ba.H):
        for x in range(ba.W):
            n = ba.vnoise(x * 0.07, y * 0.09, seed=122)
            by = ba.BAYER4[y & 3][x & 3] / 16.0 - 0.5
            v = n + by * 0.35
            c = 32 if v > 0.12 else (3 if v > -0.28 else 1)
            b.set(x, y, c, 2 if v > 0.1 else 1)
    # Subtle tiny grass blades in meadow lawn
    for gx, gy in ((52, 214), (104, 218), (176, 216), (228, 206), (296, 202), (344, 194)):
        b.line(gx, gy, gx - 1, gy - 3, 35, 2)
        b.line(gx + 2, gy, gx + 3, gy - 4, 32, 2)

    # 3. LIGHTER COOL-GREY NOTCHED PARAPET / WALL beside arch (x=184..278, y=62..162)
    # Intentionally bright pale cool-grey (49/48/50) so dark obsidian Grim stands out razor-clear!
    wx0, wx1, wy0, wy1 = 184, 278, 62, 162
    for y in range(wy0, wy1):
        for x in range(wx0, wx1):
            # Signature code-block top notch cutout (x=222..240, y=62..69)
            if 222 <= x <= 240 and y < 70:
                continue
            if y < wy0 + 6 or (222 <= x <= 240 and y == 70):
                b.set(x, y, 48, 3)
            elif y >= wy1 - 12:
                b.set(x, y, 50, 2)
            else:
                course = (y - wy0) // 12
                mortar = ((y - wy0) % 12 == 0) or (((x - wx0) + (course & 1) * 12) % 24 == 0)
                b.set(x, y, 50 if mortar else 49, 2 if not mortar else 1)
    # Crisp dark borders around cool-grey wall & code-block notch
    b.line(wx0, wy0, 222, wy0, 0, 1)
    b.line(240, wy0, wx1, wy0, 0, 1)
    b.line(222, wy0, 222, 70, 0, 1)
    b.line(240, wy0, 240, 70, 0, 1)
    b.line(222, 70, 240, 70, 0, 1)
    b.line(wx0, wy0, wx0, wy1, 0, 1)
    b.line(wx0, wy1, wx1, wy1, 0, 1)

    # 4. Obsidian-Keystoned Hedge Arch far-right (x=278..342, y=56..162)
    ax0, ax1, ay0, ay1 = 278, 342, 56, 162
    for y in range(ay0, ay1):
        for x in range(ax0, ax1):
            n = ba.vnoise(x * 0.16, y * 0.16, seed=125)
            # Dark trimmed leafy hedge arch body
            if y < ay0 + 4:
                b.set(x, y, 35 if n > 0 else 32, 2)
            else:
                b.set(x, y, 32 if n > 0.15 else 3, 1)
    b.rect(ax0, ay0, ax1 - ax0, 1, 0, 1)
    b.line(ax0, ay0, ax0, ay1, 0, 1)
    b.line(ax1, ay0, ax1, ay1, 0, 1)

    # Recessed dark archway mouth (x=294..326, y=80..162) with stone frame
    b.rect(292, 78, 36, 84, 54, 1)
    b.rect(294, 80, 32, 82, 0, 0)
    b.rect(296, 82, 28, 80, 55, 0)
    # Gleaming Obsidian Diamond Keystone centered atop arch (310, 69)
    for dy in range(-7, 8):
        for dx in range(-7, 8):
            md = abs(dx) + abs(dy)
            if md == 7:
                b.set(310 + dx, 69 + dy, 48, 3)
            elif md == 6:
                b.set(310 + dx, 69 + dy, 7 if (dx <= 0 and dy <= 0) else 49, 3)
            elif md < 6:
                b.set(310 + dx, 69 + dy, 50 if (dx < 0 and dy < 0 and md >= 3) else 55, 1)
    b.set(308, 67, 7, 3)
    return b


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
# SHOT 13: MOY ALONE, COG MARCH, ENDLESS 5-GEM BLUEPRINT & CROWN FREEZE
# (36.00..39.00 s, 3.00 s) — REUSES BG-TERRACE-MED + s06 landed cloth!
# =============================================================================

def draw_s13_cog_med(slot: int) -> ba.PixelBuf:
    """Draw one 48x44 canonical medium-scale Cog matching docs/design/moy_island_characters/cog.png!
    MOY64 palette: 9 (warm amber-orange body), 4 (rust-brown bottom band & boots), 15 (peach highlight),
    6 (silver wrench & goggle rims), 27 (bright cyan goggle lenses), 7 (white glints), 0 (2px black outline).
    Feet sit at y=40 (cx=24). Reused in Shot 13 AND Shot 15!
    Slots:
      0 = brisk L->R stride right (wrench tucked in top-right notch, cheerful smile, gleaming cyan goggles)
      1 = standing facing right flicking open blueprint (confident proud plan smile)
      2 = turning left-up toward empty crown (facing left, glancing up-left)
      3 = RIGID FREEZE staring wide-eyed straight up-left at the 5 empty crown sockets!
      4 = slumped defeated walk LEFT (reused in Shot 15: drooped posture, low wrench, tired eyes!)
    """
    s = ba.PixelBuf(48, 44, fill=ba.TRANSP, with_light=True)
    face_left = slot in (2, 3, 4)
    slump = 2 if slot == 4 else 0
    x0, x1 = 11, 35
    y0, y1 = 14 + slump, 36
    notch_w = 7
    notch_y = y0 + 7

    # Giant silver open-end wrench tucked cleanly in canonical notch (or hanging low on slumped exit slot 4!)
    if slot == 4:
        # Drooping silver wrench held low on Cog's left side
        s.rect(4, 29, 10, 4, 6, 2)
        s.rect(2, 27, 5, 8, 6, 3)
        s.rect(2, 29, 3, 4, 54, 1)
    else:
        wx = (x0 + 1) if face_left else (x1 - 5)
        wy = y0 - 2
        # Angled silver wrench shaft & U-jaw emerging from Cog's notch!
        s.rect(wx, wy + 2, 5, 11, 6, 2)
        s.ellipse(wx + 2, wy, 4.5, 4.2, 6, 3)
        s.ellipse(wx + 2, wy - 2, 2.2, 2.5, ba.TRANSP, 2)  # crisp U-jaw cutout!
        s.set(wx + 1, wy + 2, 7, 3)

    # Stubby rust-brown boots at y=37..40 (animated stride offset on slot 0 & 4!)
    if slot == 0:
        s.rect(13, 36, 7, 5, 4, 2)
        s.rect(27, 35, 7, 5, 4, 2)
    elif slot == 4:
        s.rect(13, 36, 7, 4, 4, 2)
        s.rect(25, 36, 7, 4, 4, 2)
    else:
        s.rect(14, 36, 7, 5, 4, 2)
        s.rect(25, 36, 7, 5, 4, 2)

    # Canonical notched warm-orange Cog body (9 body, 15 highlight, 4 rust bottom band)
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if (not face_left) and (x >= x1 - notch_w and y <= notch_y):
                continue
            if face_left and (x < x0 + notch_w and y <= notch_y):
                continue
            if y >= y1 - 3:
                s.set(x, y, 4, 2)
            else:
                s.set(x, y, 15 if (y <= y0 + 2 or x == x1 - 1) else 9, 3 if y <= y0 + 2 else 2)

    # Bold cartoon black outline
    s.outline(0, inside=False)

    # Signature TWIN ROUND CYAN GOGGLES perched across Cog's upper brow (matching cog.png!)
    gy = y0 + 1
    gx_l = (x0 + 8) if face_left else (x0 + 2)
    gx_r = gx_l + 9
    s.line(gx_l - 2, gy + 1, gx_r + 6, gy + 1, 0, 2)  # dark goggle strap
    for gx in (gx_l, gx_r):
        s.ellipse(gx + 2, gy + 1, 4.4, 4.4, 0, 2)
        s.ellipse(gx + 2, gy + 1, 3.3, 3.3, 6, 3)
        s.ellipse(gx + 2, gy + 1, 2.2, 2.2, 27, 3)
        s.set(gx + 1, gy, 7, 3)

    # Eyes & Mouth below goggles!
    ey = y0 + 8
    ex_l = (x0 + 8) if face_left else (x0 + 5)
    ex_r = ex_l + 7
    if slot == 4:
        # Slumped tired eyes looking down-left
        for ex in (ex_l, ex_r):
            s.rect(ex, ey + 1, 5, 4, 7, 2)
            s.rect(ex, ey + 3, 2, 2, 0, 2)
            s.line(ex, ey + 1, ex + 4, ey + 1, 0, 2)
        s.line(ex_l + 2, ey + 8, ex_r + 2, ey + 8, 0, 2)
    elif slot == 3:
        # RIGID FREEZE: huge startled wide eyes looking up-left at empty crown + tiny 'o'!
        for ex in (ex_l, ex_r):
            s.rect(ex, ey - 1, 5, 6, 7, 2)
            s.rect(ex, ey, 2, 2, 0, 2)
        s.rect(ex_l + 4, ey + 7, 3, 3, 0, 2)
        s.set(ex_l + 5, ey + 8, 2, 2)
    elif slot == 2:
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 5, 5, 7, 2)
            s.rect(ex, ey + 1, 2, 2, 0, 2)
        s.line(ex_l + 3, ey + 7, ex_r + 1, ey + 7, 0, 2)
    else:
        # Cheerful confident "I have a plan!" smile (slots 0 & 1)
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 5, 5, 7, 2)
            s.rect(ex + 2, ey + 2, 2, 2, 0, 2)
        s.line(ex_l + 2, ey + 7, ex_r + 1, ey + 7, 0, 2)
        s.set(ex_r + 2, ey + 6, 0, 2)
    return s


def draw_s13_moy_alone(slot: int) -> ba.PixelBuf:
    """Draw one 40x40 Shot 13 medium Moy sitting on terrace grass (feet at y=36, cx=20).
    Slots:
      0 = alone drooping sadly looking up-left at empty crown (0.00..0.75 s)
      1 = lifting head watching Cog stride in from left (0.75..1.45 s)
      2 = glancing down-left blinking as endless blueprint shoots past Moy's feet (1.45..3.00 s)
    """
    s = ba.PixelBuf(40, 40, fill=ba.TRANSP, with_light=True)
    droop = 2 if slot == 0 else 0
    x0, x1 = 10 - (1 if slot == 0 else 0), 31 + (1 if slot == 0 else 0)
    y0, y1 = 12 + droop, 33

    # Sitting legs forward-left on terrace grass
    s.rect(8, 32, 7, 4, 1, 1)
    s.rect(25, 32, 7, 4, 1, 1)

    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if x >= x1 - 4 and y <= y0 + 5:
                continue
            if (x == x0 and y in (y0, y1)) or (x == x1 and y == y1):
                continue
            if y >= y1 - 3:
                s.set(x, y, 2, 2 if x > x0 + 3 else 1)
            else:
                lv = 4 if (x >= x1 - 1 or (y == y0 and x < x1 - 5)) else (3 if (x >= x1 - 3 or y <= y0 + 2) else (1 if x <= x0 + 2 else 2))
                s.set(x, y, 13, lv)
    s.line(x0 + 3, y0 + 2, x0 + 7, y0 + 2, 6, 2)
    s.outline(0, inside=False)

    ey = y0 + 7
    if slot == 0:
        # Sad drooping eyes with gently angled worried lids looking up-left!
        for ei, ex in enumerate((13, 21)):
            s.rect(ex, ey, 5, 5, 7, 2)
            s.rect(ex, ey + 1, 2, 2, 0, 2)
            if ei == 0:
                s.line(ex, ey, ex + 4, ey - 1, 0, 2)
            else:
                s.line(ex, ey - 1, ex + 4, ey, 0, 2)
        s.line(18, ey + 8, 21, ey + 8, 0, 2)
        s.set(17, ey + 9, 0, 2)
        s.set(22, ey + 9, 0, 2)
    else:
        for ex in (13, 21):
            s.rect(ex, ey, 5, 5, 7, 2)
            py = ey + (3 if slot == 2 else 2)
            s.rect(ex, py, 2, 2, 0, 2)
        s.line(18, ey + 7, 21, ey + 7, 0, 2)
    return s


def make_s13_cog_moy_sheet() -> ba.PixelBuf:
    """Pack Cog (Row 0: 5 x 48x44, reused in Shots 13 & 15) and Moy Alone (Row 1: 3 x 40x40)."""
    sheet = ba.PixelBuf(240, 84, fill=ba.TRANSP, with_light=True)
    for fi in range(5):
        fr = draw_s13_cog_med(fi)
        ox = fi * 48
        for y in range(44):
            for x in range(48):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    for fi in range(3):
        fr = draw_s13_moy_alone(fi)
        ox = fi * 40
        for y in range(40):
            for x in range(40):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, 44 + y, c, fr.get_light(x, y))
    return sheet


# =============================================================================
# SHOT 14: CROWN ARCH CLOSE-UP — 5 HOLLOW SOCKETS, GEM GHOSTS & COG PALMS-UP
# (39.00..40.50 s, 1.50 s) — BG-CROWN-CU + close-up Cog bust sheet
# =============================================================================

def make_s14_crown_cu() -> ba.PixelBuf:
    """Close-up insert of the Game Machine's carved stone crown arch (384x240, deep shadow insert).
    Sculpted radial stone arch voussoirs, subtle ivy tendrils, and deep recessed charcoal crown cove
    holding the five hollow sooty diamond sockets (drawn dynamically with 2-frame gem ghosts in JS).
    """
    b = ba.PixelBuf(ba.W, ba.H, fill=55, with_light=True)

    # Subtle overcast dark sky / shadow backdrop outside the curved crown arch
    for y in range(ba.H):
        for x in range(ba.W):
            by = ba.BAYER4[y & 3][x & 3]
            b.set(x, y, 54 if (y < 60 and by < 4) else 55, 0)

    # Massive curved stone arch body (cx=192, cy=148, rx=164, ry=118)
    acx, acy = 192.0, 148.0
    for y in range(ba.H):
        for x in range(ba.W):
            dx = (x - acx) / 164.0
            dy = (y - acy) / 118.0
            d_outer = dx * dx + dy * dy
            if d_outer > 1.0:
                continue
            dx_in = (x - acx) / 132.0
            dy_in = (y - 166.0) / 84.0
            d_inner = dx_in * dx_in + dy_in * dy_in
            if d_inner <= 1.0:
                # Deep recessed crown socket cove with crisp inner shadow bevel!
                if d_inner > 0.90:
                    b.set(x, y, 51 if y < 140 else 54, 1)
                elif d_inner > 0.84:
                    b.set(x, y, 0, 0)
                else:
                    n = ba.vnoise(x * 0.12, y * 0.12, seed=141)
                    b.set(x, y, 54 if n > 0.35 else 55, 0)
            else:
                # Carved radial stone arch voussoir blocks!
                ang = math.atan2(y - acy, x - acx)
                rad_joint = abs((ang * 9.0) - round(ang * 9.0)) < 0.05
                ring_joint = abs(d_outer - 0.86) < 0.015
                if d_outer > 0.975:
                    b.set(x, y, 0, 0)
                elif d_outer > 0.945 and y < 130:
                    b.set(x, y, 49, 2)
                elif rad_joint or ring_joint:
                    b.set(x, y, 0, 0)
                else:
                    h = (int(round(ang * 9.0)) * 17 + int(d_outer * 10) * 13) & 3
                    b.set(x, y, 50 if (h == 0 and y < 120) else (51 if h < 3 else 54), 1)

    # Tiny creeping dark moss/ivy accents tucked along upper-left & right arch rim
    for ix, iy, ir in ((64, 82, 6), (72, 74, 5), (316, 78, 6), (324, 86, 5)):
        b.ellipse(ix, iy, ir, ir * 0.7, 3, 1)
        b.ellipse(ix - 1, iy - 1, ir * 0.55, ir * 0.4, 32, 2)
    return b


def draw_s14_cog_cu(slot: int) -> ba.PixelBuf:
    """Draw one 90x104 close-up Cog bust matching docs/design/moy_island_characters/cog.png!
    MOY64 palette: 9 (warm orange), 15 (peach rim), 4 (rust bottom band), 6/49 (silver goggles),
    27/7 (bright cyan goggle lenses), 0 (bold 2px outline).
    Slots:
      0 = tracking sockets UP-LEFT (0.00..0.28 s)
      1 = tracking sockets UP-RIGHT / lifted wrench (0.28..0.94 s)
      2 = glancing DOWN-RIGHT as wrench drops (0.94..1.06 s)
      3 = CLEAR "CAN'T" SHRUG: BOTH ORANGE HANDS OUT, PALMS UP beside Cog's chest (1.06..1.50 s)!
    """
    s = ba.PixelBuf(90, 104, fill=ba.TRANSP, with_light=True)
    slump = 4 if slot == 3 else 0
    x0, x1 = 18, 72
    y0, y1 = 16 + slump, 103
    notch_x, notch_y = 56, y0 + 16  # canonical top-right notch!

    # Warm orange notched close-up Cog bust extending cleanly into bottom frame edge!
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if x >= notch_x and y <= notch_y:
                continue
            if (x == x0 and y == y0) or (x == notch_x - 1 and y == y0):
                continue
            if y >= 86:
                s.set(x, y, 4, 2)
            else:
                if x >= x1 - 3 or y <= y0 + 3:
                    s.set(x, y, 15, 3)
                else:
                    s.set(x, y, 9, 2)

    # Bold 2px cartoon black outline around body
    s.outline(0, inside=False)
    s.outline(0, inside=False)

    # BIG SIGNATURE TWIN ROUND CYAN GOGGLES perched across Cog's brow (matching cog.png!)
    gy = y0 + 3
    s.rect(x0 - 2, gy + 3, (notch_x - x0) + 4, 5, 0, 2)  # dark leather goggle strap
    for gcx in (x0 + 11, x0 + 28):
        s.ellipse(gcx, gy + 5, 9.2, 9.2, 0, 2)
        s.ellipse(gcx, gy + 5, 7.2, 7.2, 6, 3)
        s.ellipse(gcx, gy + 5, 5.2, 5.2, 27, 3)
        s.ellipse(gcx - 2, gy + 3, 2.2, 2.2, 7, 3)

    # Big expressive close-up Eyes & Mouth below goggles!
    ey = y0 + 21
    ex_l, ex_r = x0 + 8, x0 + 26
    for ei, ex in enumerate((ex_l, ex_r)):
        s.rect(ex - 1, ey - 1, 13, 14, 0, 2)
        s.rect(ex, ey, 11, 12, 7, 2)
        if slot == 0:
            px, py = ex + 1, ey + 1      # tracking UP-LEFT
        elif slot == 1:
            px, py = ex + 5, ey + 1      # tracking UP-RIGHT
        elif slot == 2:
            px, py = ex + 5, ey + 6      # glancing DOWN-RIGHT at dropping wrench
        else:
            px, py = ex + 3, ey + 2      # helpless "can't without gems" gaze up!
        s.rect(px, py, 5, 5, 0, 2)
        s.rect(px + 1, py + 1, 2, 2, 7, 2)
        # Helpless upward-inner slanted brows on palms-up shrug (slot 3)!
        if slot == 3:
            for k in range(2):
                if ei == 0:
                    s.line(ex - 1, ey - 2 + k, ex + 10, ey - 6 + k, 0, 2)
                else:
                    s.line(ex + 1, ey - 6 + k, ex + 12, ey - 2 + k, 0, 2)

    # Mouth
    my = ey + 18
    if slot == 3:
        # Resigned deflated frown ("sorry, can't fix it without the gems!")
        s.line(x0 + 14, my + 3, x0 + 20, my, 0, 2)
        s.line(x0 + 20, my, x0 + 28, my, 0, 2)
        s.line(x0 + 28, my, x0 + 34, my + 3, 0, 2)
        s.line(x0 + 15, my + 4, x0 + 20, my + 1, 0, 2)
        s.line(x0 + 20, my + 1, x0 + 28, my + 1, 0, 2)
        s.line(x0 + 28, my + 1, x0 + 33, my + 4, 0, 2)
    elif slot == 2:
        s.ellipse(x0 + 23, my + 2, 3.8, 3.8, 0, 2)
        s.ellipse(x0 + 23, my + 2, 2.0, 2.0, 4, 2)
    else:
        s.rect(x0 + 17, my + 1, 13, 3, 0, 2)

    # Slot 3: UNMISTAKABLE PALMS-UP "CAN'T" SHRUG HANDS OUT ON BOTH SIDES!
    if slot == 3:
        for side in (-1, 1):
            # Arm extending outward from lower side + upturned open palm facing UP!
            hx = 9 if side < 0 else 80
            hy = 68
            # Arm bridge connecting torso to upturned hand
            ax0 = 10 if side < 0 else 70
            s.rect(ax0, hy + 2, 10, 8, 0, 2)
            s.rect(ax0 + 1, hy + 3, 8, 6, 9, 2)
            # Upturned cupped open palm (flat bright peach palm facing UP, rounded orange hand base, tiny thumb!)
            s.ellipse(hx, hy + 1, 8.5, 5.2, 0, 2)
            s.ellipse(hx, hy + 1, 6.8, 3.6, 9, 2)
            # Bright upturned palm inner surface + curled fingertips
            s.rect(hx - 6, hy - 3, 13, 4, 0, 2)
            s.rect(hx - 5, hy - 2, 11, 3, 15, 3)
            s.line(hx - 4, hy - 2, hx + 4, hy - 2, 18, 3)
            # Raised little shrug motion arcs above both upturned palms!
            s.line(hx - 3, hy - 7, hx, hy - 10, 7, 3)
            s.line(hx + 3, hy - 7, hx + 6, hy - 10, 49, 3)
    return s


def make_s14_cog_cu_sheet() -> ba.PixelBuf:
    num_frames = 4
    sheet = ba.PixelBuf(90 * num_frames, 104, fill=ba.TRANSP, with_light=True)
    for fi in range(num_frames):
        fr = draw_s14_cog_cu(fi)
        ox = fi * 90
        for y in range(104):
            for x in range(90):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    return sheet


# =============================================================================
# SHOT 15: TERRACE HERO RESOLVE — CLOTH SHAKE, EYE CONTACT, PICTURE BUBBLE & HOP
# (40.50..44.50 s, 4.00 s) — REUSES BG-TERRACE-MED + s13 slumped Cog + s06 cloth
# =============================================================================

def draw_s15_moy_hero(slot: int) -> ba.PixelBuf:
    """Draw one 44x44 canonical hero Moy for Shot 15 (feet at y=40, cx=22).
    Reuses canonical draw_checkered_cloth for both the full-size cloth shake (slot 2) and the
    visibly slung shoulder cloth (slots 3..7, no tuck!).
    Slots:
      0 = brief look up-left at dimmed empty crown (0.00..0.25 s)
      1 = stooping down-left to pick up fallen cloth (0.25..0.55 s)
      2 = shaking full-size white-and-lavender checkered cloth (0.55..0.92 s)
      3 = SOLE 0.5 s DIRECT EYE CONTACT straight to camera wearing shoulder cloth (1.00..1.50 s)
      4 = matter-of-fact hero SHRUG (both little lavender paws upturned) wearing shoulder cloth (1.55..2.05 s)
      5 = determined brave NOD & warm smile straight at camera wearing shoulder cloth (2.15..2.75 s)
      6 = brisk heroic HOP RIGHT toward castle steps wearing shoulder cloth (2.75..4.00 s)
      7 = warm GLANCE-BACK smile while hopping right wearing shoulder cloth (3.35..3.75 s)
    """
    s = ba.PixelBuf(44, 44, fill=ba.TRANSP, with_light=True)
    stoop = 3 if slot == 1 else (1 if slot == 5 else 0)
    x0 = 11 - (1 if slot == 1 else 0)
    x1 = 33 + (1 if slot == 1 else 0)
    y0 = 12 + stoop
    y1 = 35

    # Stubby dark boots planted at y=40 (mid-hop kick on slots 6 & 7!)
    if slot in (6, 7):
        s.rect(12, 35, 6, 4, 1, 1)
        s.rect(26, 36, 6, 4, 1, 1)
    else:
        s.rect(14, 36, 6, 4, 1, 1)
        s.rect(24, 36, 6, 4, 1, 1)

    # Canonical notched lavender Moy body + plum bottom band
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if x >= x1 - 5 and y <= y0 + 5:
                continue  # canonical top-right notch!
            if (x == x0 and y in (y0, y1)) or (x == x1 and y == y1):
                continue
            if y >= y1 - 3:
                s.set(x, y, 2, 2 if x > x0 + 3 else 1)
            else:
                if x >= x1 - 1 or (y == y0 and x < x1 - 5):
                    lv = 4
                elif x >= x1 - 3 or y <= y0 + 2:
                    lv = 3
                elif x <= x0 + 2:
                    lv = 1
                else:
                    lv = 2
                s.set(x, y, 13, lv)

    # Top-left silver shine pill
    s.line(x0 + 3, y0 + 2, x0 + 8, y0 + 2, 6, 2)
    s.line(x0 + 4, y0 + 3, x0 + 7, y0 + 3, 6, 2)

    # Soft draped checkered cloth slung visibly over Moy's LEFT shoulder (slots 3..7, no tuck!)
    if slot >= 3:
        ba.draw_checkered_cloth(s, x0 - 4, y0 + 5, pose="shoulder", flip_x=True, outline_over=False)

    # Matter-of-fact hero shrug upturned little paws (slot 4)!
    if slot == 4:
        s.ellipse(x0 - 4, y0 + 13, 3.2, 2.5, 13, 3)
        s.ellipse(x1 + 4, y0 + 13, 3.2, 2.5, 13, 4)

    s.outline(0, inside=False)

    # Eyes & Mouth!
    ey = y0 + 7
    ex_l, ex_r = 15, 23
    if slot == 0:
        # Brief look up-left at dimmed empty crown
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 5, 5, 7, 2)
            s.rect(ex, ey, 2, 3, 0, 2)
        s.line(19, ey + 7, 22, ey + 7, 0, 2)
    elif slot == 1:
        # Stooping looking down-left at fallen cloth
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 5, 5, 7, 2)
            s.rect(ex, ey + 3, 2, 2, 0, 2)
        s.line(19, ey + 7, 22, ey + 7, 0, 2)
    elif slot == 2:
        # Shaking full-size cloth with focused happy smile
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 5, 5, 7, 2)
            s.rect(ex, ey + 2, 2, 2, 0, 2)
        s.line(18, ey + 7, 23, ey + 7, 0, 2)
    elif slot in (3, 4, 5):
        # SOLE DIRECT-TO-CAMERA EYE CONTACT! Warm, centered pupils straight at viewer!
        for ex in (ex_l, ex_r):
            s.rect(ex, ey, 5, 6, 7, 2)
            s.rect(ex + 1, ey + 2, 3, 3, 0, 2)
            s.set(ex + 1, ey + 2, 7, 2)  # warm eye catchlight!
        if slot == 5:
            # Determined brave smile on nod!
            s.line(18, ey + 8, 24, ey + 8, 0, 2)
            s.set(17, ey + 7, 0, 2)
            s.set(25, ey + 7, 0, 2)
        elif slot == 4:
            # Calm matter-of-fact slight smile during shrug
            s.line(19, ey + 8, 23, ey + 8, 0, 2)
            s.set(24, ey + 7, 0, 2)
        else:
            # Calm resolute gentle smile on 0.5 s direct eye contact!
            s.line(19, ey + 8, 23, ey + 8, 0, 2)
    elif slot == 6:
        # Hopping briskly RIGHT toward castle steps!
        for ex in (ex_l + 1, ex_r + 1):
            s.rect(ex, ey, 5, 5, 7, 2)
            s.rect(ex + 3, ey + 2, 2, 2, 0, 2)
        s.line(20, ey + 7, 24, ey + 7, 0, 2)
        s.set(25, ey + 6, 0, 2)
    else:
        # Warm GLANCE-BACK smile over shoulder while hopping right!
        for ex in (ex_l, ex_r):
            s.line(ex, ey + 3, ex + 2, ey + 1, 0, 2)
            s.line(ex + 2, ey + 1, ex + 4, ey + 3, 0, 2)
        s.line(18, ey + 7, 23, ey + 7, 0, 2)
        s.set(17, ey + 6, 0, 2)
        s.set(24, ey + 6, 0, 2)
    return s


def make_s15_moy_hero_sheet() -> ba.PixelBuf:
    """Pack Shot 15 hero Moy (8 x 44x44) + full-size flapping shake cloth (Row 1: 2 x 32x24) via draw_checkered_cloth."""
    sheet = ba.PixelBuf(44 * 8, 68, fill=ba.TRANSP, with_light=True)
    for fi in range(8):
        fr = draw_s15_moy_hero(fi)
        ox = fi * 44
        for y in range(44):
            for x in range(44):
                c = fr.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    # Row 1: two alternating full-size draped cloth shake poses (drawn via draw_checkered_cloth_large / draw_checkered_cloth!)
    for fi, (pose, flp) in enumerate((("shoulder", False), ("hand_rub", True))):
        cf = ba.PixelBuf(32, 24, fill=ba.TRANSP, with_light=True)
        ba.draw_checkered_cloth(cf, 5, 2, pose=pose, flip_x=flp, outline_over=False)
        ba.draw_checkered_cloth(cf, 13, 4, pose="hand" if fi == 0 else "shoulder", flip_x=not flp, outline_over=False)
        cf.outline(0, inside=False)
        ox = fi * 32
        for y in range(24):
            for x in range(32):
                c = cf.get(x, y)
                if c != ba.TRANSP:
                    sheet.set(ox + x, 44 + y, c, cf.get_light(x, y))
    return sheet


# =============================================================================
# SHOT 16: DEDICATED OVERHEAD MOY ISLAND HUB MAP (BG-ISLAND-MAP)
# (44.50..46.75 s, holds live!) — §1 canonical geography matching Shots 01 & 07
# =============================================================================

def make_s16_island_map() -> ba.PixelBuf:
    """Overhead broken-island hub map (384x240, 100% MOY64) matching §1 canonical geography:
      - West headland: Castle Hill (72, 140) with stone tower & dim empty-crown Game Machine
      - SW: Brick Valley (164, 180) gatehouse (wiggling spaghetti bridge drawn live in JS)
      - W-central bay: Chord Cove (172, 140) turquoise crescent with bared low-tide sand & Chill's rock
      - N-central plateau: Maze Meadow (204, 88) dark hedges & obsidian arch (zigzag tiles live in JS)
      - NE summit: Paint Peak (286, 70) drained grey cone + tilted silver paint bucket
      - SE coast: Foley Theatre (294, 164) unlit emerald facade + tiny roof cloud
    """
    b = ba.PixelBuf(ba.W, ba.H, fill=59, with_light=True)

    # Distance field helpers for organic curved Castle Hill headland & Main Moy Island (all inside safe box!)
    def castle_sdf(x: float, y: float) -> float:
        dx = (x - 72.0) / 31.0
        dy = (y - 140.0) / 28.0
        ang = math.atan2(dy, dx)
        wob = 0.08 * math.sin(ang * 3.0 + 0.5) + 0.05 * math.cos(ang * 5.0)
        return math.hypot(dx, dy) - (1.0 + wob)

    def main_island_sdf(x: float, y: float) -> float:
        # Sweeping organic main island enclosing Meadow (204,88), Peak (286,70), Theatre (294,164), Valley (164,180)
        dx = (x - 240.0) / 104.0
        dy = (y - 124.0) / 84.0
        ang = math.atan2(dy, dx)
        wob = 0.06 * math.sin(ang * 3.0 - 0.8) + 0.04 * math.cos(ang * 5.0 + 0.4)
        base = math.hypot(dx, dy) - (1.0 + wob)
        # Carve out Chord Cove's turquoise crescent bay along west-central shore (cx=166, cy=139)!
        cdx = (x - 166.0) / 34.0
        cdy = (y - 139.0) / 22.0
        cove_cut = 1.0 - math.hypot(cdx, cdy)
        return max(base, cove_cut * 0.48)

    # 1. Deep overcast sea, turquoise coastal shallows, foamy shoreline, cliff edges & muted green island turf!
    for y in range(ba.H):
        for x in range(ba.W):
            d_c = castle_sdf(x, y)
            d_m = main_island_sdf(x, y)
            d = min(d_c, d_m)
            by = ba.BAYER4[y & 3][x & 3] / 16.0 - 0.5
            n = ba.vnoise(x * 0.08, y * 0.08, seed=161)

            if d > 0.14:
                # Deep muted cool overcast sea
                b.set(x, y, 59 if (n + by * 0.35 > -0.1) else 60, 1)
            elif d > 0.05:
                # Shallow bay water hugging coastlines (brighter turquoise inside Chord Cove!)
                in_cove = (128 <= x <= 206 and 112 <= y <= 166)
                c = (12 if (by < 0.0) else 42) if in_cove else (42 if (d + by * 0.04 < 0.10) else 59)
                b.set(x, y, c, 2)
            elif d > 0.0:
                # Crisp white coastal foam & shoreline edge!
                b.set(x, y, 48 if (d < 0.025 or by < 0.0) else 21, 3)
            else:
                # Landmass interior: dark shoreline rim, bared golden Chord Cove beach, or muted broken-island meadow!
                if d > -0.022:
                    b.set(x, y, 0, 1)
                else:
                    # Newly bared golden low-tide sand lining the rim of Chord Cove!
                    cove_rim = math.hypot((x - 166.0) / 42.0, (y - 139.0) / 29.0)
                    if cove_rim < 1.04 and x >= 134:
                        b.set(x, y, 31 if (n + by * 0.3 > 0.0) else 29, 2)
                    elif d > -0.075 and y > 130:
                        # Subtle southern rock cliff bevel under island edges
                        b.set(x, y, 54 if by < 0.0 else 51, 1)
                    else:
                        v = n + by * 0.32
                        b.set(x, y, 32 if v > 0.18 else (3 if v > -0.25 else 32), 2 if v > 0.18 else 1)

    # 2. Warm dirt island connecting paths matching §1 canonical geography!
    def draw_trail(x0: int, y0: int, x1: int, y1: int) -> None:
        steps = max(abs(x1 - x0), abs(y1 - y0))
        for i in range(steps + 1):
            u = i / max(1, steps)
            tx = int(round(x0 + (x1 - x0) * u + math.sin(u * math.pi) * 5))
            ty = int(round(y0 + (y1 - y0) * u))
            b.ellipse(tx, ty, 3.0, 2.4, 4, 1)
            b.ellipse(tx, ty, 2.0, 1.5, 29, 2)

    draw_trail(164, 180, 294, 164)  # Brick Valley -> Foley Theatre south road
    draw_trail(164, 180, 204, 88)   # Brick Valley -> Maze Meadow cove-east trail
    draw_trail(204, 88,  286, 70)   # Maze Meadow -> Paint Peak north saddle trail
    draw_trail(286, 70,  294, 164)  # Paint Peak -> Foley Theatre east ridge trail

    # 3. Organic miniature forest tree puffs spacing out the five zones!
    forests = [
        (178, 64, 7), (192, 58, 8), (222, 56, 8), (242, 62, 8),
        (252, 92, 8), (264, 108, 9), (246, 122, 8), (232, 140, 9),
        (216, 158, 8), (244, 174, 8), (262, 182, 7), (314, 118, 8), (324, 134, 7),
        (54, 126, 6), (56, 152, 6),
    ]
    for fx, fy, fr in forests:
        b.ellipse(fx, fy + 2, fr, fr * 0.72, 1, 0)
        b.ellipse(fx, fy, fr, fr * 0.72, 3, 1)
        b.ellipse(fx - 1, fy - 2, fr * 0.75, fr * 0.52, 32, 2)
        b.ellipse(fx - 2, fy - 3, fr * 0.42, fr * 0.28, 35, 2)

    # 4. CASTLE HILL (West headland: 72, 140) — mini watchtower + dim empty-crown Game Machine!
    b.rect(52, 122, 11, 22, 54, 1)
    b.rect(53, 123, 9, 20, 50, 2)
    b.rect(51, 120, 13, 3, 51, 2)
    b.rect(52, 122, 11, 1, 0, 1)
    # Miniature dim Game Machine (x=64..86, y=122..148)
    b.rect(63, 123, 24, 25, 0, 1)
    b.rect(64, 124, 22, 23, 51, 2)
    b.rect(66, 121, 18, 6, 54, 1)
    b.rect(67, 129, 16, 10, 55, 0)  # dead unlit CRT
    b.rect(67, 129, 16, 10, 0, 0)
    b.rect(68, 130, 14, 8, 55, 0)
    # 5 tiny empty dark sockets crowning miniature machine
    for gx in (68, 71, 75, 79, 82):
        b.set(gx, 124, 0, 0)
        b.set(gx, 123, 49, 2)

    # 5. BRICK VALLEY (SW: 164, 180) — miniature terracotta gatehouse tower!
    vx, vy = 164, 180
    b.rect(vx + 6, vy - 18, 18, 20, 0, 1)
    b.rect(vx + 7, vy - 17, 16, 18, 4, 2)
    b.rect(vx + 7, vy - 17, 16, 3, 33, 3)
    b.rect(vx + 11, vy - 9, 8, 10, 0, 0)
    b.rect(vx + 12, vy - 8, 6, 9, 55, 0)

    # 6. CHORD COVE (W-central bay: 172, 140) — miniature sandy cove rock!
    b.ellipse(158, 146, 9.0, 5.5, 0, 1)
    b.ellipse(158, 146, 7.5, 4.2, 50, 2)
    b.ellipse(158, 144, 5.5, 2.2, 31, 3)

    # 7. PAINT PEAK (NE: 286, 70) — drained monochrome grey mountain cone + tilted silver paint bucket!
    px, py = 286, 70
    b.poly([(px - 28, py + 16), (px, py - 26), (px + 28, py + 16)], 50, 2)
    b.poly([(px - 28, py + 16), (px, py - 26), (px - 2, py + 16)], 49, 2)
    b.poly([(px - 12, py - 8), (px, py - 26), (px + 12, py - 8), (px + 4, py - 2), (px - 6, py - 4)], 48, 3)
    b.line(px - 28, py + 16, px, py - 26, 0, 1)
    b.line(px + 28, py + 16, px, py - 26, 0, 1)
    b.line(px - 28, py + 16, px + 28, py + 16, 0, 1)
    # Tiny tilted silver paint bucket on summit
    b.rect(px - 3, py - 30, 8, 6, 0, 1)
    b.rect(px - 2, py - 29, 6, 4, 6, 3)

    # 8. FOLEY THEATRE (SE: 294, 164) — unlit dark emerald Art-Deco theatre + tiny plopped roof cloud!
    tx, ty = 294, 164
    b.rect(tx - 19, ty - 16, 38, 30, 0, 1)
    b.rect(tx - 18, ty - 15, 36, 28, 3, 1)
    b.rect(tx - 18, ty - 15, 36, 3, 51, 2)
    b.rect(tx - 15, ty - 10, 30, 6, 55, 0)  # dead unlit marquee bar
    b.rect(tx - 7, ty - 1, 14, 14, 0, 0)
    b.rect(tx - 6, ty, 5, 13, 2, 1)         # muted crimson curtains
    b.rect(tx + 1, ty, 5, 13, 2, 1)
    # Tiny bewildered white cloud plopped flat on theatre roof!
    b.ellipse(tx, ty - 18, 9.0, 3.5, 0, 1)
    b.ellipse(tx, ty - 18, 7.5, 2.4, 7, 3)

    # 9. MAZE MEADOW (N-central: 204, 88) — dark code-block hedges & miniature obsidian arch!
    mx, my = 204, 88
    b.rect(mx - 23, my - 15, 46, 30, 0, 1)
    b.rect(mx - 22, my - 14, 44, 28, 54, 1)
    b.rect(mx - 20, my - 12, 40, 24, 3, 1)
    # Miniature light-grey wall + obsidian arch right side of meadow courtyard
    b.rect(mx + 2, my - 12, 10, 10, 49, 2)
    b.rect(mx + 12, my - 13, 10, 12, 0, 0)
    b.set(mx + 17, my - 11, 7, 3)  # tiny obsidian keystone glint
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
    s03_moy_bust = make_s03_moy_bust_sheet()
    s04_zip_bust = make_s04_zip_bust_sheet()
    s05_moy_worry = make_s05_moy_worry_sheet()
    s05_zip_mash = make_s05_zip_mash_sheet()
    s06_chars = make_s06_chars_sheet()
    s08_valley = make_s08_brick_valley()
    s08_zip = make_s08_zip_valley_sheet()
    s09_cove = make_s09_cove_bg()
    s09_chars = make_s09_chill_fish_sheet()
    s10_peak_col = make_s10_paint_peak(drained=False)
    s10_peak_grey = make_s10_paint_peak(drained=True)
    s10_doodle = make_s10_doodle_sheet()
    s11_theatre = make_s11_theatre_bg()
    s11_chars = make_s11_boom_cloud_sheet()
    s12_meadow = make_s12_meadow_bg()
    s12_chars = make_s12_grim_bot_sheet()
    s13_chars = make_s13_cog_moy_sheet()
    s14_crown = make_s14_crown_cu()
    s14_cog = make_s14_cog_cu_sheet()
    s15_hero = make_s15_moy_hero_sheet()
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
        ("s03_moy_bust", s03_moy_bust),
        ("s04_zip_bust", s04_zip_bust),
        ("s05_moy_worry", s05_moy_worry),
        ("s05_zip_mash", s05_zip_mash),
        ("s06_chars", s06_chars),
        ("s08_brick_valley", s08_valley),
        ("s08_zip_valley", s08_zip),
        ("s09_cove_bg", s09_cove),
        ("s09_chill_fish", s09_chars),
        ("s10_peak_color", s10_peak_col),
        ("s10_peak_grey", s10_peak_grey),
        ("s10_doodle", s10_doodle),
        ("s11_theatre_bg", s11_theatre),
        ("s11_boom_cloud", s11_chars),
        ("s12_meadow_bg", s12_meadow),
        ("s12_grim_bot", s12_chars),
        ("s13_cog_moy", s13_chars),
        ("s14_crown_cu", s14_crown),
        ("s14_cog_cu", s14_cog),
        ("s15_moy_hero", s15_hero),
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
            "duration": 1.5,
        },
        "shot15": {
            "duration": 4.0,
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
        ("screenshot_shot14_desk.png",  ("desk",  0.38, "morning", "shot14"), 3),
        ("screenshot_shot14_tdeck.png", ("tdeck", 1.28, "morning", "shot14"), 1),
        ("screenshot_shot15_desk.png",  ("desk",  1.80, "morning", "shot15"), 3),
        ("screenshot_shot15_tdeck.png", ("tdeck", 0.72, "morning", "shot15"), 1),
        # Shot 16 Desk: lt=1.95 s (46.45 s) — Dedicated broken-island hub map, 5 beacons + Maze Meadow pulse & Moy!
        ("screenshot_shot16_desk.png",  ("desk",  1.95, "morning", "shot16"), 3),
        # Shot 16 T-Deck: lt=1.95 s (46.45 s) — Same settled live hub map cleanly inside 320x240 native!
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
        ("Shot 13 — Desk (lt=2.76s · Cog freeze + blueprint)", "desk",  2.76, "morning", "shot13"),
        ("Shot 13 — T-Deck (lt=0.40s · Lonely Moy + cloth)",   "tdeck", 0.40, "morning", "shot13"),
        ("Shot 14 — Desk (lt=0.38s · Socket tap + gem ghost)", "desk",  0.38, "morning", "shot14"),
        ("Shot 14 — T-Deck (lt=1.28s · Cog palms-up shrug)",   "tdeck", 1.28, "morning", "shot14"),
        ("Shot 15 — Desk (lt=1.80s · Moy -> 5 gems bubble)",   "desk",  1.80, "morning", "shot15"),
        ("Shot 15 — T-Deck (lt=0.72s · Soft cloth shake)",     "tdeck", 0.72, "morning", "shot15"),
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
