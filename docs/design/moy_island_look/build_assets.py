#!/usr/bin/env python3
"""Generate indexed MOY64 pixel-art layers, baked sun light maps, sprite sheets,
real Moy's Jump assets, offline fallback bundle, and standalone HTML for Moy Island Shot 01.

All visible pixels are strictly indices 0..63 into MOY64_RGB (device/device_canvas.py).
Index 64 is used as the PNG tRNS transparent colour key in layer PNGs.
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import pathlib
import random
import subprocess
from typing import Dict, List, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFont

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
SUN_X, SUN_Y = 168, 84
HORIZON_Y = 86

# Shot 01 CRT mode: dark standby glass with sunrise reflection (keeps Moy's Jump code intact, switched off for Shot 01)
SHOT01_LIVE_CRT = False

# Live Moy's Jump CRT screen rectangle on the smaller 3/4 Game Machine (exact 48x36 = 6x4.5 tiles, 4:3)
SCREEN_X, SCREEN_Y, SCREEN_W, SCREEN_H = 58, 99, 48, 36

# Moy's ground point (the library frame's anchor) on the sunlit grass terrace, its cloth against the
# Game Machine's right flank
MOY_WORLD_X, MOY_WORLD_Y = 123, 180

# Control-deck chunky A button centre (used for local red specular glint)
A_BTN_X, A_BTN_Y = 98, 141

# Foley Theatre sound-ring origin (Boom's giant headphones crest)
THEATRE_SOUND_X, THEATRE_SOUND_Y = 321, 154

# Five arch gems in canonical L->R crown order (docs/design/moy_island_coldopen_script_2026-12.md):
# Zip (red), Chill (blue), Doodle (yellow), Boom (green), Grim (obsidian black in silver bezel)
GEM_SPECS = [
    {"x": 64,  "y": 89, "tint": "red",      "phase": 0.0, "guardian": "zip"},
    {"x": 73,  "y": 85, "tint": "cyan",     "phase": 1.2, "guardian": "chill"},
    {"x": 82,  "y": 83, "tint": "gold",     "phase": 2.4, "guardian": "doodle"},
    {"x": 91,  "y": 85, "tint": "green",    "phase": 3.6, "guardian": "boom"},
    {"x": 100, "y": 89, "tint": "obsidian", "phase": 4.8, "guardian": "grim"},
]

# Zip's Shot 01 route across the island (owner, 2026-12-03):
#   1) Far (~8x8) runner across Maze Meadow -> Brick Valley -> terracotta bridge -> passes behind the grassy
#      knoll at the top of the terrace path (06_castle_hill, x=148..178, top y=148), which hides it whole.
#   2) A hidden beat behind the knoll covers the size switch (no intermediate sizes).
#   3) Near (full cold-open size) steps out from behind the knoll's left flank onto the terrace path ->
#      brake-skid -> bounce beside Moy.
# Each leg records normalized progress u (0..1, over 0.40..3.90 s of the shot), world (x, y) foot anchor, facing
# dir (-1 left, +1 right), depth plane ("island" = layer 5 px=0.52, "hidden", "behind_hill" = behind layer 6
# px=0.88, "terrace" = layer 8 px=0.88), and exact size tier ("far" = ~8x8, "near" = full terrace scale).
ZIP_ROUTE = [
    {"u": 0.00, "x": 266, "y": 110, "dir": -1, "plane": "island",      "size": "far"},
    {"u": 0.10, "x": 223, "y": 111, "dir": -1, "plane": "island",      "size": "far"},
    {"u": 0.16, "x": 225, "y": 120, "dir":  1, "plane": "island",      "size": "far"},
    {"u": 0.23, "x": 255, "y": 120, "dir":  1, "plane": "island",      "size": "far"},
    {"u": 0.28, "x": 243, "y": 128, "dir": -1, "plane": "island",      "size": "far"},
    {"u": 0.37, "x": 255, "y": 148, "dir":  1, "plane": "island",      "size": "far"},
    {"u": 0.47, "x": 244, "y": 170, "dir": -1, "plane": "island",      "size": "far"},
    {"u": 0.55, "x": 223, "y": 184, "dir": -1, "plane": "island",      "size": "far"},
    {"u": 0.59, "x": 212, "y": 176, "dir": -1, "plane": "island",      "size": "far"},
    {"u": 0.71, "x": 180, "y": 174, "dir": -1, "plane": "island",      "size": "far"},
    {"u": 0.75, "x": 168, "y": 175, "dir": -1, "plane": "island",      "size": "far"},
    {"u": 0.76, "x": 166, "y": 176, "dir": -1, "plane": "hidden",      "size": "far"},
    {"u": 0.83, "x": 166, "y": 177, "dir": -1, "plane": "hidden",      "size": "near"},
    {"u": 0.84, "x": 176, "y": 178, "dir": -1, "plane": "behind_hill", "size": "near"},
    {"u": 0.90, "x": 168, "y": 179, "dir": -1, "plane": "behind_hill", "size": "near"},
    {"u": 0.91, "x": 167, "y": 179, "dir": -1, "plane": "terrace",     "size": "near"},
    {"u": 0.96, "x": 161, "y": 179, "dir": -1, "plane": "terrace",     "size": "near"},
    {"u": 1.00, "x": 158, "y": 179, "dir": -1, "plane": "terrace",     "size": "near"},
]

# Persistent sneaker smoke bursts spawned along Zip's route (small 8x8 wisps on far island; full skid clouds on terrace)
ZIP_SMOKE_PUFFS = [
    {"u": 0.05, "x": 250, "y": 108, "plane": "island",  "sz": 0},
    {"u": 0.12, "x": 224, "y": 110, "plane": "island",  "sz": 0},
    {"u": 0.20, "x": 242, "y": 118, "plane": "island",  "sz": 0},
    {"u": 0.29, "x": 244, "y": 127, "plane": "island",  "sz": 0},
    {"u": 0.38, "x": 255, "y": 147, "plane": "island",  "sz": 0},
    {"u": 0.48, "x": 245, "y": 168, "plane": "island",  "sz": 0},
    {"u": 0.56, "x": 225, "y": 182, "plane": "island",  "sz": 0},
    {"u": 0.63, "x": 200, "y": 173, "plane": "island",  "sz": 0},
    {"u": 0.68, "x": 188, "y": 172, "plane": "island",  "sz": 0},
    {"u": 0.73, "x": 176, "y": 172, "plane": "island",  "sz": 0},
    {"u": 0.91, "x": 174, "y": 180, "plane": "terrace", "sz": 1},
    {"u": 0.95, "x": 170, "y": 179, "plane": "terrace", "sz": 2},
    {"u": 0.98, "x": 167, "y": 177, "plane": "terrace", "sz": 2},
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


def _make_lut(mapping: Dict[int, int]) -> List[int]:
    lut = list(range(64))
    for k, v in mapping.items():
        lut[k] = v
    return lut


# Atmospheric depth muting (owner, 2026-12-04: halfway between original strong colours and over-muted pastel),
# strictly 100% MOY64:
#   - FAR planes (sky, sun rays, distant sea, far island): moderate atmospheric soften; keeps sea 12/42 mid-tones,
#     Paint Peak 9/14/12 lit drips (pastels 18/25/21 on shaded side only), sky 9/37 orange near sun -> 16/17 top.
#   - MID planes (five zones, Castle Hill foliage/terrace grass, machine shell): drops only neon hues one step
#     to their earthier neighbour (never pastel mint): 11->3 shade/base (47 sunlit 3-4), 39->3/32, 38->35,
#     10->37, 12 stays 12 with 27 highlight, 36 stays 36 lit / 4 base, theatre curtains 8->2.
#   - FOCUS (Moy, cloth, Zip, CRT, 5 crown gems, deck A button): full saturation.
FAR_MORNING_OVERRIDES: Dict[int, List[int]] = {
    # Far foliage: calm earthy sage/olive atmospheric depth (no chalky mint/seafoam)
    1:  [60, 60, 60, 59, 50],
    58: [60, 59, 58, 32, 35],
    3:  [60, 58, 58, 32, 35],
    32: [60, 58, 32, 32, 35],
    39: [59, 58, 32, 35, 35],
    47: [58, 32, 35, 35, 19],
    11: [58, 32, 32, 35, 35],
    38: [58, 32, 35, 35, 18],
    # Paint Peak drips: lit side (lv 2..3) keeps 9, 14, 12; shaded side (lv 0..1) softens to 18, 25, 21
    10: [31, 18, 9,  9,  10],
    9:  [31, 18, 9,  9,  18],
    37: [31, 18, 37, 9,  18],
    14: [13, 25, 14, 14, 16],
    45: [13, 25, 25, 14, 25],
    46: [13, 25, 14, 14, 26],
    62: [13, 13, 62, 25, 25],
    2:  [13, 13, 2,  25, 26],
    12: [50, 21, 12, 12, 21],
    42: [50, 22, 42, 12, 21],
    60: [50, 59, 59, 42, 22],
}

MID_MORNING_OVERRIDES: Dict[int, List[int]] = {
    # Earthy calm greens (no pastel mint 19/20; neon dropped one step to earthy neighbour)
    58: [1,  58, 58, 3,  32],
    3:  [1,  58, 3,  32, 47],
    32: [1,  58, 32, 35, 47],
    39: [58, 3,  32, 35, 47],
    11: [58, 3,  3,  47, 47],
    47: [3,  32, 35, 47, 47],
    38: [32, 35, 35, 35, 18],
    40: [58, 3,  3,  32, 35],
    # Chord Cove water keeps 12/42 richness with 27 highlights (not washed to 27 everywhere)
    12: [60, 42, 12, 12, 27],
    42: [1,  59, 42, 12, 21],
    21: [42, 12, 21, 27, 48],
    # Terracotta bricks (36 lit, 4 base), antique gold (10->37), theatre velvet curtains (8->2)
    4:  [33, 56, 4,  36, 37],
    36: [56, 4,  4,  36, 37],
    37: [30, 28, 37, 37, 18],
    9:  [30, 28, 37, 9,  10],
    10: [30, 28, 37, 37, 18],
    8:  [1,  63, 2,  2,  4],
    14: [2,  63, 14, 25, 16],
    45: [2,  62, 62, 25, 25],
    46: [2,  63, 2,  14, 26],
}


def _derive_tod_ramps(morning_ramps: List[List[int]], is_far: bool = False) -> Dict[str, List[List[int]]]:
    """Derive Morning/Day/Evening/Night 64x5 MOY64 ramp tables from one morning ramp table."""
    tod: Dict[str, List[List[int]]] = {
        "morning": morning_ramps,
        "day": [
            [morning_ramps[i][1], morning_ramps[i][2], morning_ramps[i][2], morning_ramps[i][3], morning_ramps[i][3]]
            if i != 0 else [0, 0, 0, 0, 0]
            for i in range(64)
        ],
        "evening": [],
        "night": [],
    }
    for i in range(64):
        if i == 0:
            tod["evening"].append([0, 0, 0, 0, 0])
            tod["night"].append([0, 0, 0, 0, 0])
            continue
        erow, nrow = [], []
        for lv in range(5):
            r, g, b = MOY64_RGB[morning_ramps[i][lv]]
            if lv <= 1:
                erow.append(nearest_moy64(int(r * 0.86 + 18), int(g * 0.66 + 4), int(b * 1.04 + 18), exclude=(0,)))
            elif lv >= 3:
                erow.append(nearest_moy64(min(255, int(r * 1.08 + 18)), int(g * 0.84 + 6), int(b * 0.76 + 8), exclude=(0,)))
            else:
                erow.append(nearest_moy64(min(255, int(r * 1.04 + 10)), int(g * 0.88 + 4), int(b * 0.88 + 6), exclude=(0,)))
            if is_far:
                nrow.append(
                    nearest_moy64(
                        int(r * 0.22 + 16),
                        int(g * 0.30 + 22),
                        int(b * 0.52 + 38),
                        exclude=(0, 43, 44, 45),
                    )
                )
            else:
                nrow.append(
                    nearest_moy64(
                        int(r * 0.24 + 8),
                        int(g * 0.36 + 14),
                        int(b * 0.62 + 28),
                        exclude=(0, 43, 44, 45),
                    )
                )
        tod["evening"].append(erow)
        tod["night"].append(nrow)
    return tod


def build_depth_tod_palettes() -> Tuple[
    Dict[str, Dict[str, List[List[int]]]],
    Dict[str, List[int]],
    Dict[str, List[int]],
    Dict[str, List[int]],
]:
    """Build per-depth-plane MOY64 ramps (focus/mid/far) and calm sky/sea/ray LUTs across all four ToD steps."""
    focus_morning = build_ramp_table()
    mid_morning = [list(MID_MORNING_OVERRIDES.get(i, focus_morning[i])) for i in range(64)]
    far_morning = [list(FAR_MORNING_OVERRIDES.get(i, focus_morning[i])) for i in range(64)]

    plane_tod_ramps: Dict[str, Dict[str, List[List[int]]]] = {
        "focus": _derive_tod_ramps(focus_morning, is_far=False),
        "mid": _derive_tod_ramps(mid_morning, is_far=False),
        "far": _derive_tod_ramps(far_morning, is_far=True),
    }

    # Sky LUTs (01_sky bands [18,15,10,9,37,17,13,51,61,1] + 02_sun + drifting clouds)
    sky_tod: Dict[str, List[int]] = {
        # Halfway morning sunrise: keeps warm 9/37 orange near the sun, softening to pastel 16/17 & calm periwinkle up top
        "morning": _make_lut({
            18: 52, 15: 18, 10: 15, 9: 9, 37: 37, 17: 17, 13: 16, 51: 22, 61: 13, 1: 51,
        }),
        "day": _make_lut({
            1: 22, 61: 22, 51: 49, 13: 21, 17: 21, 37: 21, 9: 48, 15: 48, 18: 48, 10: 7, 7: 7,
        }),
        "evening": _make_lut({
            1: 1, 61: 61, 51: 61, 13: 62, 17: 13, 37: 29, 9: 16, 15: 17, 18: 15, 10: 18, 7: 52,
        }),
        "night": _make_lut({
            1: 1, 61: 1, 51: 1, 13: 1, 17: 60, 37: 60, 9: 60, 15: 59, 18: 59, 10: 51, 7: 48,
        }),
    }

    # Distant sea LUTs (03_distant_sea: keeps 12/42 mid-tones with 21/22 only on highlights)
    sea_tod: Dict[str, List[int]] = {
        "morning": _make_lut({
            21: 22, 12: 12, 42: 42, 59: 59, 60: 59, 10: 18, 18: 52, 27: 21,
        }),
        "day": _make_lut({
            60: 59, 59: 50, 42: 22, 12: 21, 21: 48, 10: 48, 18: 48, 27: 48, 7: 7,
        }),
        "evening": _make_lut({
            60: 1, 59: 60, 42: 60, 12: 50, 21: 49, 10: 17, 18: 16, 27: 29, 7: 15,
        }),
        "night": _make_lut({
            60: 1, 59: 1, 42: 60, 12: 59, 21: 51, 10: 50, 18: 50, 27: 49, 7: 48,
        }),
    }

    # Subtle Bayer-dithered sun/moon ray step-up tables matched to each sky LUT
    ray_tod: Dict[str, List[int]] = {
        "morning": _make_lut({
            51: 50, 13: 22, 22: 48, 16: 17, 17: 15, 37: 17, 9: 15, 15: 18, 18: 52, 52: 7,
        }),
        "day": _make_lut({
            22: 21, 49: 48, 21: 48, 48: 7,
        }),
        "evening": _make_lut({
            1: 61, 61: 13, 62: 25, 13: 29, 29: 16, 16: 17, 17: 15, 15: 18, 18: 52, 52: 7,
        }),
        "night": _make_lut({
            1: 60, 60: 59, 59: 51, 51: 50, 54: 51,
        }),
    }
    return plane_tod_ramps, sky_tod, sea_tod, ray_tod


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

    # 1. Soft, low organic misty coastal headland rolling smoothly behind Maze Meadow
    foothill = [
        (194, 92), (206, 84), (222, 80), (240, 78), (258, 82),
        (272, 87), (282, 94), (194, 94),
    ]
    b.poly(foothill, 32, 2)
    for y in range(77, 95):
        for x in range(194, 283):
            if b.get(x, y) == TRANSP:
                continue
            by = BAYER4[y & 3][x & 3] / 16.0
            n = vnoise(x * 0.16, y * 0.20, seed=17)
            if y > 86 and (y - 86) / 7.0 > by:
                b.set(x, y, 29 if n > 0.0 else 50, 2)
            elif y < 82:
                b.set(x, y, 47 if n > -0.1 else 39, 3 if x < 248 else 2)
            else:
                b.set(x, y, 39 if n > -0.15 else 32, 2 if x < 256 else 1)

    # 2. PAINT PEAK — Doodle's playful dripping paint mountain in the NE (well separated from Maze Meadow)
    # Summit centred around x=314, y=38 (bucket perched on top at y=27..41, cleanly inside safe box!)
    peak_poly = [
        (260, 126), (268, 112), (277, 99), (286, 86), (294, 72),
        (301, 58), (308, 45), (314, 38), (322, 43), (330, 54),
        (340, 68), (351, 82), (363, 96), (376, 110),
        (383, 120), (383, 134), (260, 134),
    ]
    b.poly(peak_poly, 32, 2)

    def ridge_x(y: int) -> float:
        return 315.0 + math.sin((y - 38) * 0.06) * 5.0 + (y - 38) * 0.14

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

    # Base lush green lower painted hills (y=94..134) so the peak roots naturally into the island saddle
    for y in range(38, 134):
        for x in range(260, W):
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
            if b.get(x, yb + 1) != TRANSP:
                b.set(x, yb + 1, 1, 1)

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
            gy = y_start + max(1, dlen - 2)
            gx = dx - max(1, int(rad * 0.45))
            if b.get(gx, gy) != TRANSP:
                b.set(gx, gy, 7, 3)
            if b.get(gx, gy - 1) != TRANSP and dlen >= 5:
                b.set(gx, gy - 1, c_hi, 3)
            for ox in range(-int(rad), int(rad) + 1):
                py = y_start + dlen + 2
                if b.get(dx + ox, py) != TRANSP:
                    b.set(dx + ox, py, 1, 1)

    # Layer A (lowest paint sheet): Vivid cyan-blue paint cascading down lower slopes
    paint_cascade(
        lambda x: 54 + (x - 315) * 0.24,
        lambda x: 94 + math.sin((x - 275) * 0.16) * 4.8 + (x - 315) * 0.20,
        282, 376,
        c_base=12, c_hi=27, c_sh=42,
        gloss_lobes=[(301, 8, 2.4), (322, 9, 2.5), (340, 7, 2.3), (357, 8, 2.4)],
    )

    # Layer B (mid paint sheet): Bold magenta-pink paint pouring across left-center & right shoulder
    paint_cascade(
        lambda x: 48 + abs(x - 314) * 0.30,
        lambda x: 81 + math.sin((x - 272) * 0.20) * 4.5 + (x - 311) * 0.16,
        274, 360,
        c_base=14, c_hi=25, c_sh=45,
        gloss_lobes=[(286, 8, 2.3), (301, 7, 2.2), (318, 9, 2.5), (335, 8, 2.4), (348, 6, 2.1)],
    )

    # Layer C (top hero paint sheet): Doodle's signature BRIGHT YELLOW pouring from the tilted bucket!
    paint_cascade(
        lambda x: 38,
        lambda x: 64 + math.sin((x - 296) * 0.24) * 5.0 + max(0, (310 - x) * 0.55) + max(0, (x - 322) * 0.35),
        284, 344,
        c_base=10, c_hi=18, c_sh=9,
        gloss_lobes=[(292, 11, 2.5), (303, 14, 2.8), (314, 11, 2.5), (326, 11, 2.5), (336, 8, 2.2)],
    )

    # Sunlit lime-green glossy paint splash hugging lower-left foothill terrace
    paint_cascade(
        lambda x: 86 + (290 - x) * 0.20,
        lambda x: 102 + math.sin(x * 0.25) * 3.2,
        268, 302,
        c_base=11, c_hi=38, c_sh=3,
        gloss_lobes=[(276, 6, 2.0), (288, 7, 2.2), (297, 5, 1.9)],
    )

    # 3. GIANT TILTED PAINT BUCKET perched at the summit (x=307..324, y=27..41) pouring yellow paint!
    bucket_body = [(313, 28), (324, 32), (320, 42), (309, 38)]
    b.poly(bucket_body, 49, 2)
    for y in range(28, 43):
        for x in range(309, 325):
            if b.get(x, y) == 49:
                if y < 32 or x < 314:
                    b.set(x, y, 48, 3)
                elif x > 320:
                    b.set(x, y, 50, 1)
                else:
                    b.set(x, y, 6, 2)
    b.ellipse(311, 33, 3.0, 5.2, 54, 1)
    b.ellipse(311, 34, 2.4, 4.0, 10, 3)
    b.poly([(307, 34), (313, 34), (311, 46), (303, 45)], 10, 3)
    b.line(308, 35, 305, 44, 7, 3)
    b.line(312, 36, 310, 45, 9, 2)
    b.line(314, 28, 324, 32, 0, 1)
    b.line(324, 32, 320, 42, 0, 1)
    b.line(320, 42, 310, 39, 0, 1)
    b.line(313, 28, 309, 34, 0, 1)
    for a in range(200, 360, 10):
        rad = math.radians(a)
        hx = int(round(319 + math.cos(rad) * 5.5))
        hy = int(round(30 + math.sin(rad) * 3.8))
        b.set(hx, hy, 54, 1)

    # Crisp dark indigo silhouette outline around upper Paint Peak
    snap = bytes(b.px)
    for y in range(25, 114):
        for x in range(260, W):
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
# Five distinct, generously spaced places matching canonical §1 geography!
# Depth plane: Island & Zones (one unified ground & cove plane)
# ---------------------------------------------------------------------------
def make_near_island(moys_jump_tiles: Dict[int, List[List[int]]]) -> PixelBuf:
    b = PixelBuf(W, H, fill=TRANSP, with_light=True)

    # ------------------------------------------------------------------
    # 1. UNIFIED ISLAND LANDMASS + WIDE CRESCENT CHORD COVE (ZERO holes!)
    # ------------------------------------------------------------------
    # Wide Chord Cove water basin (x=156..252, y=128..239) curving smoothly west into distant sea
    cove_water = bytearray(W * H)

    def cove_left_edge(y: int) -> float:
        return 156.0 + math.sin((y - 128) * 0.042) * 7.0 + max(0.0, (y - 178) * 0.22)

    def cove_right_beach(y: int) -> float:
        # Sweeping turquoise crescent bay (y=130..174) curving cleanly around Brick Valley & down to y=239
        if y < 156:
            t = (y - 128) / 28.0
            return 200.0 + t * 44.0 + math.sin(t * math.pi) * 14.0
        elif y < 182:
            t = (y - 156) / 26.0
            return 244.0 - t * 28.0 + math.sin(t * math.pi) * 6.0
        else:
            t = (y - 182) / 58.0
            return 216.0 + t * 38.0 + math.sin(t * 2.1) * 5.0

    # Fill turquoise cove basin first (landmasses draw cleanly on top)
    for y in range(126, H):
        xl = cove_left_edge(y)
        xr = cove_right_beach(y)
        for x in range(int(xl) - 4, int(xr) + 12):
            if not (0 <= x < W):
                continue
            by = BAYER4[y & 3][x & 3] / 16.0
            mouth_dist = x - xl
            top_dist = y - (126.0 + max(0.0, (200 - x) * 0.22))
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

    # Northern Maze Meadow plateau (north-central, x=196..294, y=93..134) + eastern wooded saddle
    meadow_land = [
        (198, 105), (212, 95), (242, 92), (288, 95), (344, 102), (383, 112),
        (383, 162), (344, 158), (304, 152), (272, 146), (248, 138),
        (224, 133), (204, 128), (194, 118), (195, 110),
    ]
    shore_poly = [(x - 2, y + 3) for (x, y) in meadow_land]
    b.poly(shore_poly, 18, 2)
    b.poly(meadow_land, 39, 2)

    # Eastern & Southern Island Body (connects Maze Meadow east rim -> Brick Valley -> wide meadow -> Foley Theatre!)
    # Solid all the way down to y=239 — ZERO transparent holes!
    cape_pts: List[Tuple[float, float]] = [(244, 134), (383, 144), (383, 239)]
    for cy in range(239, 134, -4):
        cape_pts.append((cove_right_beach(cy) + 5.0, float(cy)))
    cape_beach = [(x - 5.0, y) for (x, y) in cape_pts]
    b.poly(cape_beach, 18, 2)
    b.poly(cape_pts, 3, 2)

    # Re-clear cove_water mask wherever land or beach now covers it
    for y in range(126, H):
        for x in range(156, W):
            if b.get(x, y) in (39, 3, 18, 31, 4, 33, 32, 58, 47):
                cove_water[y * W + x] = 0

    # Organic dappled grass texture across plateau, meadow & southern headland
    for y in range(92, H):
        for x in range(192, W):
            c = b.get(x, y)
            if c in (39, 3):
                n = vnoise(x * 0.14, y * 0.18, seed=11)
                if y < 146:
                    if n > 0.30:
                        b.set(x, y, 47, 2 if x > 286 else 3)
                    elif n < -0.35:
                        b.set(x, y, 3, 2 if x < 310 else 1)
                    else:
                        b.set(x, y, 39, 2)
                else:
                    if n > 0.22:
                        b.set(x, y, 39, 2)
                    elif n < -0.45:
                        b.set(x, y, 32, 1)
                    else:
                        b.set(x, y, 3, 1 if x > 348 else 2)

    # Continuous sandy crescent beach rim + frothy white surf along northern & eastern shores
    for x in range(196, 250):
        for y in range(144, 108, -1):
            if b.get(x, y) in (39, 47, 3):
                b.set(x, y + 1, 4, 2)
                b.set(x, y + 2, 18, 2)
                b.set(x, y + 3, 31, 2)
                b.set(x, y + 4, 7, 3)
                for ky in range(1, 5):
                    if y + ky < H:
                        cove_water[(y + ky) * W + x] = 0
                break
    for y in range(140, H):
        xr = int(round(cove_right_beach(y)))
        for dx, col, lv in [(0, 7, 3), (1, 18, 3), (2, 18, 2), (3, 31, 2), (4, 31, 2)]:
            px = xr + dx
            if 0 <= px < W:
                b.set(px, y, col, lv)
                cove_water[y * W + px] = 0

    # Small sunlit sandy rock outcrop on Chord Cove's northern shoreline (subtle nod to Chill's rock!)
    b.ellipse(202, 132, 6.0, 3.5, 29, 2)
    b.ellipse(201, 131, 4.5, 2.2, 31, 3)
    b.line(197, 134, 207, 134, 54, 1)

    # ------------------------------------------------------------------
    # ZONE A: MAZE MEADOW (North-central plateau, x=210..274, y=100..127)
    # Grim's finger-traceable winding code-block hedge maze + obsidian arch!
    # ------------------------------------------------------------------
    b.rect(211, 102, 63, 25, 18, 2)
    b.rect(214, 104, 57, 21, 31, 2)

    # Sunlit curving island trail from Maze Meadow front arch (243, 128) along Chord Cove's eastern headland -> Brick Valley (230, 178)!
    trail_pts = [
        (239, 126), (248, 126), (258, 140), (260, 154), (249, 172), (233, 181),
        (227, 176), (241, 167), (251, 152), (249, 140), (239, 131),
    ]
    b.poly(trail_pts, 29, 2)
    trail_inner = [
        (241, 127), (246, 127), (256, 141), (258, 153), (247, 170), (232, 179),
        (229, 177), (243, 168), (253, 152), (251, 141), (241, 130),
    ]
    b.poly(trail_inner, 18, 2)
    # Secondary dirt trail east from Maze Meadow toward Paint Peak foothills
    b.poly([(272, 118), (298, 114), (304, 118), (272, 123)], 31, 2)

    def draw_code_hedge(x: int, y: int, w: int, h: int, notch_top: bool = True, tab_right: bool = False):
        """Chunky interlocking Junior code-block hedge wall with crisp shadow and puzzle-piece notch."""
        for sy in range(y + 2, y + h + 2):
            for sx in range(x + 2, x + w + 2):
                if b.get(sx, sy) != TRANSP:
                    b.set(sx, sy, 58, 1)
        b.rect(x, y + h - 2, w, 2, 58, 1)
        for yy in range(y, y + h - 1):
            for xx in range(x, x + w):
                n = vnoise(xx * 0.45, yy * 0.45, seed=23)
                if yy == y:
                    b.set(xx, yy, 38 if n > 0 else 47, 3)
                elif yy == y + 1:
                    b.set(xx, yy, 47 if n > -0.2 else 39, 2)
                else:
                    b.set(xx, yy, 39 if n > 0 else 3, 2)
        if notch_top and w >= 10:
            tx = x + 3
            b.rect(tx, y, 4, 2, 18, 2)
            b.rect(tx + 1, y + 2, 2, 1, 58, 1)
        if tab_right and h >= 5:
            b.rect(x + w, y + 1, 2, 3, 47, 2)
            b.set(x + w + 1, y + 3, 58, 1)
        for xx in range(x, x + w):
            b.set(xx, y + h, 1, 1)
        for yy in range(y, y + h + 1):
            b.set(x, yy, 1, 1)

    # Outer hedge enclosure (open front arch at x=236..250, y=124; open east trail exit at x=270, y=118)
    draw_code_hedge(210, 100, 64, 4, notch_top=True, tab_right=False)     # north outer wall
    draw_code_hedge(210, 103, 5, 22, notch_top=False, tab_right=False)    # west outer leg
    draw_code_hedge(210, 123, 28, 5, notch_top=True, tab_right=False)     # south-west wall up to front arch
    draw_code_hedge(250, 123, 24, 5, notch_top=True, tab_right=False)     # south-east wall beside front arch
    draw_code_hedge(269, 103, 5, 14, notch_top=False, tab_right=False)    # east outer leg

    # Interior vertical legs + L-turns forming a clean, readable winding corridor for Zip!
    draw_code_hedge(228, 111, 5, 13, notch_top=False, tab_right=True)     # inner left vertical leg
    draw_code_hedge(220, 108, 13, 4, notch_top=True, tab_right=False)     # inner top-left turn
    draw_code_hedge(242, 104, 5, 12, notch_top=False, tab_right=True)     # inner centre vertical leg
    draw_code_hedge(242, 114, 17, 4, notch_top=True, tab_right=False)     # inner centre-right L-turn
    draw_code_hedge(256, 107, 5, 10, notch_top=False, tab_right=False)    # inner right vertical leg

    # Front rim Hedge Loop Archway (x=238..249, y=120..129) with Grim's gleaming obsidian keystone!
    b.rect(238, 121, 11, 8, 18, 2)
    b.rect(240, 122, 7, 7, 31, 2)
    for a in range(0, 181, 5):
        rad = math.radians(a)
        ax = int(round(243 + math.cos(rad) * 7))
        ay = int(round(126 - math.sin(rad) * 7))
        b.circle(ax, ay, 2, 39, 2 if ay < 122 else 1)
    for a in range(15, 166, 10):
        rad = math.radians(a)
        ax = int(round(243 + math.cos(rad) * 6))
        ay = int(round(125 - math.sin(rad) * 6))
        b.set(ax, ay, 38, 3)
    b.rect(241, 117, 5, 3, 54, 1)
    b.set(243, 116, 1, 0)
    b.set(242, 118, 49, 2)

    # Organic clustered forest canopies framing Maze Meadow, Paint Peak saddle, and the green hillside above Foley Theatre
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
        # North shoreline forest rim behind Maze Meadow
        (202, 102, 4), (213, 96, 5), (226, 94, 5), (240, 93, 5),
        (255, 95, 5), (270, 97, 5), (284, 101, 5),
        # Green wooded saddle separating Paint Peak from Maze Meadow & Foley Theatre
        (298, 107, 6), (314, 114, 6), (330, 118, 6), (346, 124, 6),
        (362, 130, 7), (375, 136, 6),
        (288, 128, 5), (304, 132, 5), (324, 136, 5), (344, 140, 6), (362, 146, 6),
        # Scattered meadow trees breathing in the open green gap between Brick Valley & Foley Theatre!
        (274, 158, 5), (288, 152, 5), (280, 174, 4), (272, 206, 5), (288, 212, 5),
    ]:
        draw_tree_cluster(tx, ty, tr)

    # ------------------------------------------------------------------
    # ZONE B: CHORD COVE (Wide turquoise crescent bay north of bridge, x=162..246, y=130..174!)
    # ------------------------------------------------------------------
    def is_safe_cove_water(x: int, y: int, margin: int = 3) -> bool:
        if not (0 <= x < W and 0 <= y < H):
            return False
        if not cove_water[y * W + x]:
            return False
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
                    b.set(x, yy, 7, 3)
        for line_off in (-4, -2, 0, 2, 4):
            for x in range(x0 + 3, x1 - 3):
                t_end = min((x - x0 - 2) / 9.0, (x1 - 3 - x) / 9.0, 1.0)
                if abs(line_off) > 4.5 * t_end:
                    continue
                yy = int(round(y_base + math.sin(x * freq + phase) * amp + line_off))
                if is_safe_cove_water(x, yy, margin=3):
                    b.set(x, yy, 1, 2)

    # Two graceful S-curving musical-staff waves cleanly inside the wide open crescent cove above the bridge
    # (notes placed clear of Zip's silhouette crossing the bridge!), plus one soft lower staff in the south channel
    draw_staff_wave(145.0, 3.2, 0.085, 1.6, 170, 240)
    draw_staff_wave(160.0, 2.8, 0.090, 3.4, 174, 224)
    draw_staff_wave(206.0, 4.2, 0.085, 0.9, 178, 234)

    def draw_bold_note(nx: int, ny: int, stem_up: bool = True, flag: bool = True):
        """Bold 2px-thick eighth note cleanly readable at 1x over bright turquoise water."""
        if not is_safe_cove_water(nx + 1, ny, margin=2):
            return
        for dy in (0, 1, 2):
            for dx in (0, 1, 2, 3):
                if (dx == 0 and dy == 0) or (dx == 3 and dy == 2):
                    continue
                b.set(nx + dx, ny + dy, 0, 1)
        if stem_up:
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

    draw_bold_beamed_pair(186, 146, 10, -2)
    draw_bold_note(216, 145, stem_up=True, flag=True)
    draw_bold_note(177, 160, stem_up=True, flag=True)
    draw_bold_beamed_pair(194, 207, 10, -2)

    # ------------------------------------------------------------------
    # ZONE C: BRICK VALLEY (Southwest: bridge + arched gatehouse + stepped terracotta terraces!)
    # Generously separated by ~40 px of green meadow from Foley Theatre on the SE coast!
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

    # 1. Left stone abutment tucked behind Castle Hill's descending steps (x=152..166)
    for y in range(174, 193):
        for x in range(152, 167):
            if y % 4 == 0 or ((x + ((y // 4) & 1) * 3) % 6 == 0):
                b.set(x, y, 54, 1)
            else:
                b.set(x, y, 29 if x > 159 else 34, 2 if x > 159 else 1)
    b.rect(152, 172, 15, 3, 31, 3)

    # 2. Terracotta Brick Bridge spanning cleanly from Castle Hill (x=163) to Brick Valley gatehouse (x=214)
    for bx in range(163, 215):
        top_y = 175 + int(max(0, (bx - 196) * 0.14))
        arch_dx = (bx - 188) / 11.5
        if abs(arch_dx) < 1.0:
            bot_y = int(191 - math.sqrt(1.0 - arch_dx * arch_dx) * 9.5)
        else:
            bot_y = 193
        for by in range(top_y, bot_y):
            c, l = terracotta_brick(bx, by, bx < 200)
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

    # 3. Brick Valley Stepped Platformer Terraces on sunny green hillside east of gatehouse (x=229..262)
    b.poly([(222, 168), (264, 164), (266, 194), (222, 196)], 3, 2)
    terraces = [
        (230, 174, 18, 9),   # lower brick platform beside gatehouse
        (246, 180, 16, 8),   # east platformer step
        (234, 164, 15, 8),   # upper stepped brick terrace rising toward Maze Meadow trail
    ]
    for tx, ty, tw, th in terraces:
        for yy in range(ty, ty + th):
            for xx in range(tx, tx + tw):
                c, l = terracotta_brick(xx, yy, xx < tx + tw - 4)
                b.set(xx, yy, c, l)
        b.rect(tx, ty - 1, tw, 2, 36, 3)
        b.line(tx, ty - 2, tx + tw - 1, ty - 2, 0, 1)
        b.line(tx, ty + th, tx + tw - 1, ty + th, 0, 1)
        b.line(tx - 1, ty - 1, tx - 1, ty + th, 0, 1)
        b.line(tx + tw, ty - 1, tx + tw, ty + th, 0, 1)

    # Crisp 5x5 midground golden collectible coins hovering cleanly above Brick Valley terraces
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

    draw_small_coin(241, 156)
    draw_small_coin(255, 172)

    # 4. Brick Valley Gatehouse Tower (x=212..230, y=154..195) WITH OPEN ARCHWAY at bridge deck height!
    for ty in range(160, 195):
        for tx in range(213, 230):
            c, l = terracotta_brick(tx, ty, tx < 224)
            b.set(tx, ty, c, l)
    b.poly([(210, 161), (221, 152), (233, 161)], 51, 2)
    b.line(210, 161, 221, 152, 49, 3)
    b.line(221, 152, 233, 161, 1, 1)
    # Warm upper tower window (self-lit at Night!)
    b.rect(219, 164, 5, 6, 1, 0)
    b.rect(220, 165, 3, 4, 10, 3)
    # Open dark gatehouse archway at road height (y=177..193)
    for ay in range(177, 193):
        for ax in range(216, 226):
            adx = (ax - 220.5) / 5.0
            ady = (181.0 - ay) / 4.5
            if ay >= 181 or (adx * adx + ady * ady <= 1.0):
                b.set(ax, ay, 1, 0)
    b.rect(216, 189, 10, 4, 31, 2)
    b.rect(217, 190, 8, 2, 18, 2)
    for a in range(0, 181, 12):
        rad = math.radians(a)
        vx = int(round(220.5 + math.cos(rad) * 5.2))
        vy = int(round(181.0 - math.sin(rad) * 4.8))
        b.set(vx, vy, 29, 3)
    for ty in range(160, 195):
        b.set(212, ty, 0, 1)
        b.set(230, ty, 0, 1)

    # 5. Winding sunlit cobbled road across the open green meadow from Brick Valley -> Foley Theatre plaza!
    road_to_theatre = [
        (229, 188), (248, 191), (274, 193), (304, 194), (336, 196),
        (335, 203), (302, 202), (272, 200), (245, 197), (227, 194),
    ]
    b.poly(road_to_theatre, 29, 2)
    road_inner = [
        (230, 190), (248, 193), (274, 195), (304, 196), (332, 197),
        (331, 201), (302, 200), (273, 198), (246, 195), (229, 192),
    ]
    b.poly(road_inner, 18, 2)
    for rx, ry in [(238, 193), (256, 195), (274, 196), (292, 198), (314, 199)]:
        b.set(rx, ry, 31, 2)
        b.set(rx + 2, ry + 1, 29, 2)

    # ------------------------------------------------------------------
    # ZONE D: FOLEY THEATRE (Southeast coast — x=304..346, y=147..196, strictly inside safe box!)
    # Clearly separated by ~40 px of green meadow from Brick Valley & ~30 px wooded hill below Paint Peak!
    # ------------------------------------------------------------------
    tx0, tx1 = 304, 338       # front facade width = 34 px
    ty_top, ty_bot = 160, 196  # facade height = 36 px (+ headphones crest to y=147)

    # 3/4 Shadowed right side wall (x=338..345, y=159..194) with Stage Door & warm lamp!
    b.poly([(338, 163), (345, 159), (345, 192), (338, 196)], 58, 1)
    b.line(339, 168, 344, 165, 37, 2)
    b.rect(340, 180, 4, 12, 1, 0)
    b.rect(341, 181, 2, 10, 33, 1)
    b.set(341, 178, 10, 3)  # warm stage-door lamp (self-lit at night)

    # Main Art-Deco Stepped Proscenium Facade in Boom's emerald green
    b.rect(tx0, ty_top, tx1 - tx0, ty_bot - ty_top, 3, 2)
    b.rect(tx0 + 4, ty_top - 4, 26, 4, 3, 2)
    b.rect(tx0 + 9, ty_top - 7, 16, 4, 11, 2)
    b.rect(tx0, ty_top, 3, ty_bot - ty_top, 39, 2)
    b.rect(tx1 - 3, ty_top, 3, ty_bot - ty_top, 58, 1)
    b.line(tx0 + 1, ty_top, tx1 - 2, ty_top, 10, 3)
    b.line(tx0 + 5, ty_top - 4, tx1 - 6, ty_top - 4, 10, 3)
    b.line(tx0 + 10, ty_top - 7, tx1 - 11, ty_top - 7, 10, 3)

    # Giant Green-and-Gold Boom Headphones crowning the theatre gable!
    for a in range(180, 361, 8):
        rad = math.radians(a)
        hx = int(round(321 + math.cos(rad) * 9.0))
        hy = int(round(157 + math.sin(rad) * 8.0))
        b.set(hx, hy - 2, 0, 1)
        b.set(hx, hy - 1, 10, 3)
        b.set(hx, hy, 11, 3)
        b.set(hx, hy + 1, 0, 1)
    for ex in (309, 328):
        b.rect(ex, 154, 5, 9, 0, 1)
        b.rect(ex + 1, 155, 3, 7, 11, 3)
        b.rect(ex + 1, 156, 1, 5, 19, 3)
        b.rect(ex + 3, 156, 1, 5, 10, 3)
    b.rect(316, 156, 10, 7, 1, 0)
    b.line(318, 159, 318, 161, 10, 3)
    b.line(320, 157, 320, 161, 7, 3)
    b.line(322, 158, 322, 161, 11, 3)
    b.line(324, 159, 324, 161, 10, 3)

    # Glowing Theatre Marquee (x=302..340, y=167..175)
    b.rect(302, 167, 38, 9, 0, 1)
    b.rect(303, 168, 36, 7, 9, 2)
    b.rect(305, 169, 32, 5, 1, 0)
    for mx in range(304, 338, 3):
        b.set(mx, 168, 7 if ((mx // 3) & 1) else 10, 3)
        b.set(mx, 174, 10 if ((mx // 3) & 1) else 7, 3)
    for mx in range(308, 334, 4):
        b.rect(mx, 171, 2, 2, 10, 3)
        b.set(mx, 170, 18, 3)

    # Crimson & Gold Stage Curtains framing warmly lit doorway (x=312..330, y=177..195)
    b.rect(312, 177, 18, 19, 1, 0)
    b.rect(316, 179, 10, 16, 18, 3)
    b.rect(318, 181, 6, 12, 7, 3)
    b.poly([(312, 177), (319, 177), (316, 187), (318, 195), (312, 195)], 8, 2)
    b.poly([(330, 177), (323, 177), (326, 187), (324, 195), (330, 195)], 8, 2)
    b.line(313, 178, 313, 194, 2, 1)
    b.line(329, 178, 329, 194, 2, 1)
    b.rect(312, 177, 18, 2, 8, 2)
    b.rect(312, 179, 18, 1, 10, 3)
    b.rect(314, 187, 3, 1, 10, 3)
    b.rect(325, 187, 3, 1, 10, 3)

    # Framed show posters flanking the curtains
    b.rect(305, 179, 6, 9, 0, 1)
    b.rect(306, 180, 4, 7, 10, 2)
    b.rect(307, 181, 2, 3, 12, 2)
    b.set(307, 185, 8, 2)
    b.rect(331, 179, 6, 9, 0, 1)
    b.rect(332, 180, 4, 7, 14, 2)
    b.rect(333, 181, 2, 3, 7, 3)
    b.set(333, 185, 11, 2)

    # Crisp dark outlines around Foley Theatre
    b.line(tx0 - 1, ty_top, tx0 - 1, ty_bot, 0, 1)
    b.line(tx1, ty_top, tx1, ty_bot, 0, 1)
    b.line(345, 159, 345, 192, 0, 1)
    b.line(tx0 - 1, ty_bot, tx1, ty_bot, 0, 1)
    b.line(tx1, ty_bot, 345, 192, 0, 1)

    b.bake_sun_rim(SUN_X, SUN_Y, rim_depth=1, shadow_depth=2, preserve_cols=(0, 1, 8, 10, 7))
    return b


# ---------------------------------------------------------------------------
# LAYER 6: CASTLE HILL (Watchtower, Continuous Perspective Courtyard Walls, Grass Terrace & Path)
# Depth plane: Castle Hill (SHARED with 07_game_machine and 08_moy — zero ground sliding!)
# ---------------------------------------------------------------------------
def make_castle_hill() -> PixelBuf:
    b = PixelBuf(W, H, fill=TRANSP, with_light=True)
    rng = random.Random(77)

    # 1. Left Castle Watchtower Turret (x=24..45, y=54..162) — scaled cleanly to the smaller wide-shot machine!
    # Arrow-slit sits at x=38..40 (cleanly inside BOTH Desk x>=22 and T-Deck x>=32 safe box x>=38!)
    for y in range(65, 164):
        for x in range(25, 45):
            t = (x - 25) / 20.0
            course = y // 6
            mortar_y = (y % 6 == 0)
            mortar_x = ((x + (course & 1) * 4) % 8 == 0)
            if mortar_y or mortar_x:
                c, l = (54 if t < 0.76 else 51), 1
            else:
                v = ((x // 8) * 17 + course * 31) & 3
                if t < 0.28:
                    c, l = (51 if v else 54), 1
                elif t < 0.75:
                    c, l = (50 if v < 2 else 34), 2
                elif t < 0.88:
                    c, l = 29, 3
                else:
                    c, l = 31, 4
            b.set(x, y, c, l)

    # Watchtower upper parapet & merlons (y=54..65)
    b.rect(23, 59, 24, 6, 50, 2)
    b.rect(23, 59, 8, 6, 51, 1)
    b.rect(44, 59, 3, 6, 31, 4)
    for cx in (23, 30, 37, 43):
        mw = 5 if cx < 43 else 4
        b.rect(cx, 54, mw, 6, 50, 2 if cx > 27 else 1)
        b.rect(cx + mw - 1, 54, 1, 6, 31, 4)
        b.rect(cx, 54, mw, 1, 0, 1)
        b.line(cx, 54, cx, 59, 0, 1)
        b.line(cx + mw, 54, cx + mw, 59, 0, 1)
    b.rect(24, 65, 22, 2, 54, 0)
    # Clean unclipped arrow-slit at x=38..40 (self-lit warm amber at Night!)
    b.rect(38, 80, 3, 10, 1, 0)
    b.rect(37, 84, 5, 2, 1, 0)
    b.line(24, 65, 24, 164, 0, 1)
    b.line(45, 65, 45, 164, 0, 1)

    # 2. Back Castle Battlement Curtain Wall connecting tower behind the Game Machine
    b.poly([(0, 128), (58, 128), (58, 166), (0, 166)], 51, 1)
    for cx in range(3, 54, 12):
        b.rect(cx, 121, 7, 7, 50, 2)
        b.rect(cx + 5, 121, 2, 7, 31, 3)
        b.rect(cx, 121, 7, 1, 0, 1)
        b.line(cx, 121, cx, 128, 0, 1)
        b.line(cx + 7, 121, cx + 7, 128, 0, 1)
    for y in range(128, 166):
        for x in range(0, 58):
            if y % 7 == 0 or ((x + ((y // 7) & 1) * 5) % 10 == 0):
                b.set(x, y, 54, 0)
            elif y > 138 and x > 34:
                b.set(x, y, 54, 0)

    # 3. Grassy Castle Hilltop Terrace & Overhanging Sandstone Cliff (x=0..172)
    # Kept lush and grassy (owner preference, 2026-12-03), trimmed back so the 5 zones dominate the island vista!
    def hill_top_y(x: int) -> int:
        if x < 64:
            return int(160 - (64 - x) * 0.04)
        if x < 138:
            return int(159 + (x - 64) * 0.04)
        if x < 164:
            return int(162 + ((x - 138) / 26.0) ** 1.35 * 14)
        if x < 176:
            return int(176 + ((x - 164) / 12.0) ** 1.35 * 30)
        return 240

    hill_pts: List[Tuple[float, float]] = [(0, 156)]
    for x in range(0, 176, 4):
        hill_pts.append((x, hill_top_y(x)))
    hill_pts.extend([(176, 208), (180, 224), (186, 240), (0, 240)])
    b.poly(hill_pts, 39, 2)

    def overhang_y(x: int) -> int:
        if x < 106:
            return 246
        if x < 170:
            t = (x - 106) / 64.0
            return int(242 - t * 46 + math.sin(x * 0.35) * 2.5)
        return 196

    for y in range(154, H):
        for x in range(0, 188):
            if b.get(x, y) == TRANSP:
                continue
            oy = overhang_y(x)
            if y > oy:
                ridge = vnoise(x * 0.16, y * 0.09, seed=91)
                strata = math.sin(y * 0.32 + x * 0.06)
                if y <= oy + 5:
                    b.set(x, y, 33, 0)
                elif x > 160 and ridge > -0.1:
                    b.set(x, y, 37 if ridge > 0.35 else 36, 4 if x > 165 else 3)
                elif ridge > 0.28:
                    b.set(x, y, 4 if strata > 0 else 28, 2)
                elif ridge < -0.28:
                    b.set(x, y, 33 if strata < 0 else 57, 1)
                else:
                    b.set(x, y, 57 if strata < -0.2 else 4, 2)
            else:
                n = vnoise(x * 0.14, y * 0.18, seed=64)
                by = BAYER4[y & 3][x & 3] / 16.0 - 0.5
                rim_dist = oy - y

                # Organic ground shadows under smaller Game Machine, centred two-seat bench, and Moy
                gm_d = ((x - 80.0) / 34.0) ** 2 + ((y - 168.0) / 7.5) ** 2
                stool_d = ((x - 82.0) / 18.5) ** 2 + ((y - 173.0) / 4.0) ** 2
                moy_d = ((x - (MOY_WORLD_X - 2)) / 14.0) ** 2 + ((y - (MOY_WORLD_Y - 2)) / 3.4) ** 2

                if moy_d < 0.72:
                    b.set(x, y, 1, 0)
                elif moy_d < 1.05 or gm_d < 0.85 or stool_d < 0.88:
                    c = 58 if (n + by * 0.35) < 0.10 else 32
                    b.set(x, y, c, 1)
                elif rim_dist < 7:
                    c = 38 if (rim_dist < 3 and n > -0.2) else 47
                    b.set(x, y, c, 4 if rim_dist < 3 else 3)
                elif x > 92 and y > 172:
                    # Bright sunlit green grass apron around Moy & Zip arrival area!
                    c = 47 if (n + by * 0.35) > -0.05 else 39
                    b.set(x, y, c, 3 if (x > 126 or y < 200) else 2)
                elif x > 74:
                    c = 39 if (n + by * 0.35) > -0.10 else 3
                    b.set(x, y, c, 2)
                else:
                    c = 3 if (n + by * 0.35) > 0.0 else 32
                    b.set(x, y, c, 1)

    # 4. CARVED COBBLED PATH & STONE STEPS climbing from the Brick Valley bridge landing (x=166, y=174)
    # straight up onto the sunlit grassy terrace beside Moy (x=130..146, y=184..190) — Zip's final climb!
    path_poly = [
        (132, 186), (146, 182), (156, 175), (166, 173),
        (168, 183), (158, 189), (146, 194), (132, 195),
    ]
    b.poly(path_poly, 29, 2)
    path_center = [
        (135, 188), (147, 184), (157, 177), (165, 175),
        (166, 181), (157, 186), (146, 191), (135, 192),
    ]
    b.poly(path_center, 31, 3)
    steps = [
        (144, 183, 149, 190),
        (150, 180, 155, 187),
        (156, 177, 161, 184),
        (162, 174, 166, 181),
    ]
    for x0, y0, x1, y1 in steps:
        b.line(x0, y0, x1, y1, 54, 1)
        b.line(x0 - 1, y0, x1 - 1, y1, 18, 3)
    b.line(144, 182, 165, 173, 54, 1)
    b.line(146, 193, 167, 183, 54, 1)

    # Grassy knoll at the top of the terrace path (x=145..183, crest y=147), tall enough to hide a full-size Zip:
    # Shot 01's tiny Zip runs off the bridge behind it and the full-size Zip steps out from its left flank.
    KN_CX, KN_TOP, KN_HALF = 164, 147, 19
    for x in range(KN_CX - KN_HALF, KN_CX + KN_HALF + 1):
        d = abs(x - KN_CX) / KN_HALF
        top = int(round(KN_TOP + (d ** 2.4) * 32))
        for y in range(top, 186):
            n = vnoise(x * 0.18, y * 0.22, seed=19)
            by = BAYER4[y & 3][x & 3] / 16.0 - 0.5
            depth = y - top
            if depth < 2:
                c, l = (38 if (x > KN_CX - 8 and depth == 0) else 47), 4 if x > KN_CX - 6 else 3
            elif x < KN_CX - 9:
                c, l = (39 if n + by * 0.4 > 0.0 else 3), 2
            else:
                c, l = (47 if n + by * 0.4 > -0.05 else 39), 3
            b.set(x, y, c, l)
    # A round bush on the crest and a grey stone on its lit side so the knoll reads as a hill, not a pillar
    for (bx, byy, r) in ((157, 150, 5),):
        for y in range(byy - r, byy + r + 1):
            for x in range(bx - r, bx + r + 1):
                if (x - bx) ** 2 + (y - byy) ** 2 <= r * r:
                    hi = (x - bx) + (byy - y) > 2
                    b.set(x, y, 47 if hi else (32 if (x + y) & 1 else 3), 3 if hi else 1)
    for y in range(158, 164):
        for x in range(170, 178):
            if (x - 173.5) ** 2 / 16.0 + (y - 161) ** 2 / 9.0 <= 1.0:
                b.set(x, y, 29 if y < 160 else 50, 3 if y < 160 else 2)

    # Continuous stone corner bastion joining back curtain wall & tower down into the left courtyard parapet
    for fy in range(128, 174):
        for fx in range(0, 26):
            course = fy // 7
            if fy % 7 == 0 or ((fx + (course & 1) * 5) % 10 == 0):
                b.set(fx, fy, 54, 0)
            else:
                b.set(fx, fy, 50 if fx > 14 else 51, 2 if fx > 14 else 1)
    b.line(26, 128, 26, 173, 0, 1)

    # 5. CONTINUOUS PERSPECTIVE LEFT COURTYARD PARAPET WALL (locked to Castle Hill plane!)
    parapet_segs = [
        (0,  164, 28, 178, 8, 46),
        (14, 178, 48, 195, 9, 48),
        (36, 195, 74, 214, 9, 32),
    ]
    for x0, y0, x1, y1, td, wh in parapet_segs:
        top_poly = [(x0, y0), (x1, y1), (x1 - td, y1 + 4), (x0 - td, y0 + 4)]
        b.poly(top_poly, 29, 3)
        b.line(x0, y0, x1, y1, 31, 4)
        b.line(x0 - td, y0 + 4, x1 - td, y1 + 4, 54, 1)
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
        end_poly = [(x1 - td, y1 + 4), (x1, y1), (x1, min(H, y1 + wh - 4)), (x1 - td, min(H, y1 + wh))]
        b.poly(end_poly, 34, 3)
        b.line(x0, y0, x1, y1, 0, 1)
        b.line(x1, y1, x1, min(H - 1, y1 + wh - 4), 0, 1)
        b.line(x1 - td, y1 + 4, x1 - td, min(H - 1, y1 + wh), 0, 1)
        mx = (x0 + x1) // 2 - 2
        my = (y0 + y1) // 2 + 1
        for dy in range(-1, 3):
            for dx in range(-3, 4):
                if abs(dx) + dy <= 3:
                    b.set(mx + dx, my + dy, 47 if dy < 1 else 32, 3 if dy < 1 else 1)

    # 6. Jagged pixel grass blades hanging naturally over the sandstone cliff rim
    for x in range(108, 170, 3):
        oy = overhang_y(x)
        blen = 3 + ((x * 7) % 4)
        for k in range(blen):
            b.set(x, oy + k, 47 if k < 2 else 3, 3 if k < 2 else 2)
            b.set(x + 1, oy + k, 38 if k == 0 else 39, 3 if k == 0 else 2)
        b.set(x, oy + blen, 0, 1)
        b.set(x + 1, oy + blen, 0, 1)

    # 7. Grounded grass tufts & wildflowers safely inside the grassy terrace
    for tx, ty, th in [(68, 198, 4), (92, 206, 4), (116, 202, 4), (138, 200, 4), (150, 192, 4)]:
        if ty < overhang_y(tx) - 8 and b.get(tx, ty) in (39, 47, 3, 32):
            for dx, h_off in ((-2, 1), (0, 0), (2, 1)):
                for k in range(th - h_off):
                    b.set(tx + dx, ty - k, 38 if k == th - h_off - 1 else (47 if k >= 2 else 3), 3 if k >= 2 else 2)
            b.set(tx, ty - th, 10 if tx & 1 else 7, 2)

    for _ in range(24):
        gx = rng.randint(52, 158)
        gy = rng.randint(172, 214)
        if gy < overhang_y(gx) - 8 and b.get(gx, gy) in (39, 47, 3, 32):
            b.set(gx, gy - 1, 47 if gx > 98 else 39, 3 if gx > 120 else 2)
            b.set(gx - 1, gy, 3, 2)
            if rng.random() < 0.16:
                b.set(gx, gy - 2, rng.choice((10, 7, 14)), 2)

    # Crisp dark silhouette on right cliff edge
    snap = bytes(b.px)
    for y in range(154, H):
        for x in range(114, 188):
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
# LAYER 7: SMALLER 3/4 GAME MACHINE + GROUNDED BRASS PIPES + 5 CANONICAL GEMS + CENTRED STOOL
# Control-deck chunky A button and centred wooden step-stool on the grassy terrace.
# Depth plane: Castle Hill (SHARED with 06_castle_hill and 08_moy — zero ground sliding!)
# ---------------------------------------------------------------------------
def make_game_machine() -> PixelBuf:
    b = PixelBuf(W, H, fill=TRANSP, with_light=True)

    def draw_vpipe(x: int, y0: int, y1: int, w: int = 5):
        for y in range(y0, y1):
            for dx in range(w):
                if dx == 0 or dx == w - 1:
                    b.set(x + dx, y, 0, 1)
                elif dx == 1:
                    b.set(x + dx, y, 30, 1)
                elif dx == w - 2:
                    b.set(x + dx, y, 10, 3)
                else:
                    b.set(x + dx, y, 37, 2)

    def draw_hpipe(x0: int, x1: int, y: int, h: int = 5):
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

    def draw_elbow(cx: int, cy: int, r: int = 3):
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

    # 1. RIVETED BRASS ORGAN PIPES (compact scale; top caps at y=66..72, left pipe grounded into terrace collar!)
    draw_vpipe(64, 66, 84, 6)
    draw_flange(63, 66, 8, 3)
    draw_vpipe(55, 72, 88, 5)
    draw_flange(54, 72, 7, 3)

    # Left exhaust pipe running down the 3/4 flank into a grounded collar on the grassy terrace (y=167)
    draw_vpipe(44, 92, 114, 5)
    draw_flange(43, 92, 7, 3)
    draw_hpipe(45, 54, 110, 5)
    draw_elbow(46, 112, 3)

    draw_hpipe(45, 54, 126, 5)
    draw_vpipe(44, 128, 168, 5)
    draw_elbow(46, 128, 3)
    draw_flange(43, 146, 7, 3)
    draw_flange(42, 165, 9, 4)

    # 2. SMALLER 3/4 PERSPECTIVE STONE MONUMENT BODY (x=49..109, y=74..168, front centre=82!)
    def in_left_flank(x: int, y: int) -> bool:
        if not (49 <= x < 56 and 79 <= y <= 168):
            return False
        if y >= 94:
            return True
        t = (x - 49) / 7.0
        top_y = 93.0 - t * 12.0
        return y >= top_y

    for y in range(79, 169):
        for x in range(49, 56):
            if not in_left_flank(x, y):
                continue
            py_persp = y - int((x - 49) * 0.25)
            course = py_persp // 6
            mortar_y = (py_persp % 6 == 0)
            mortar_x = ((x + (course & 1) * 3) % 6 == 0)
            if mortar_y or mortar_x:
                b.set(x, y, 1, 0)
            else:
                h = ((x // 5) * 11 + course * 19) & 3
                b.set(x, y, 54 if h < 2 else 51, 1)

    def in_front_body(x: int, y: int) -> bool:
        if 56 <= x <= 108 and 94 <= y <= 168:
            return True
        if 56 <= x <= 108 and 74 <= y < 95:
            nx = (x - 82.0) / 26.5
            ny = (y - 95.0) / 20.5
            return nx * nx + ny * ny <= 1.0
        return False

    for y in range(74, 169):
        for x in range(56, 109):
            if not in_front_body(x, y):
                continue
            course = y // 6
            mortar_y = (y % 6 == 0)
            mortar_x = ((x + (course & 1) * 5) % 10 == 0)
            sun_t = (x - 56) / 52.0
            brick_hash = ((x // 10) * 19 + course * 37) & 7
            if mortar_y or mortar_x:
                c, l = (54 if sun_t < 0.85 else 5), (0 if sun_t < 0.15 else 1)
            else:
                if sun_t < 0.12:
                    c, l = (51 if brick_hash < 4 else 50), 1
                elif sun_t < 0.86:
                    c = 34 if brick_hash < 3 else (50 if brick_hash < 6 else 5)
                    l = 2
                elif sun_t < 0.94:
                    c, l = 29, 3
                else:
                    c, l = 31, 4
            b.set(x, y, c, l)

    # Dark vertical corner crease between left 3D flank and front stone face
    for y in range(81, 168):
        if b.get(55, y) != TRANSP:
            b.set(55, y, 0, 1)

    # Recessed dark arch panel holding the 5 GUARDIAN GEMS (x=59..105, y=79..95)
    for y in range(79, 96):
        for x in range(59, 106):
            nx = (x - 82.0) / 23.0
            ny = (y - 95.0) / 16.0
            d = nx * nx + ny * ny
            if d <= 1.0 and y <= 95:
                if d > 0.82 or y >= 94:
                    b.set(x, y, 54, 1)
                else:
                    b.set(x, y, 55, 0)
    b.ellipse(82, 96, 13, 4, 50, 2)

    # 3. FIVE GUARDIAN GEMS IN CANONICAL L->R CROWN ORDER (script §1):
    # Zip (red), Chill (blue), Doodle (yellow), Boom (green), Grim (obsidian-black in gleaming silver bezel)
    gem_palettes = [
        # (x, y, c_hi, c_mid, c_sh, c_spec, bezel_col)
        (64,  89, 36, 8,  2,  7, 0),    # Zip: true red
        (73,  85, 21, 12, 42, 7, 0),    # Chill: vivid blue
        (82,  83, 18, 10, 9,  7, 0),    # Doodle: bright yellow
        (91,  85, 19, 11, 3,  7, 0),    # Boom: emerald green
        (100, 89, 50, 54, 55, 7, 49),   # Grim: gleaming obsidian-black in silver bezel
    ]
    for gx, gy, c_hi, c_mid, c_sh, c_spec, bezel_col in gem_palettes:
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                md = abs(dx) + abs(dy)
                if md == 4:
                    b.set(gx + dx, gy + dy, bezel_col, 2 if bezel_col else 1)
                elif md == 3:
                    b.set(gx + dx, gy + dy, c_sh if dy > 0 else c_mid, 2)
                elif md <= 2:
                    if dx <= 0 and dy <= 0:
                        b.set(gx + dx, gy + dy, c_spec if md == 0 else c_hi, 3)
                    elif dy > 0:
                        b.set(gx + dx, gy + dy, c_sh, 2)
                    else:
                        b.set(gx + dx, gy + dy, c_mid, 2)
        if bezel_col:
            b.set(gx - 1, gy - 1, 7, 3)
            b.set(gx, gy - 2, 48, 3)

    # 4. Recessed CRT Screen Frame around the LIVE 48x36 Moy's Jump opening (58, 99, 48, 36)
    b.rect(SCREEN_X - 2, SCREEN_Y - 2, SCREEN_W + 4, SCREEN_H + 4, 54, 1)
    b.rect(SCREEN_X - 1, SCREEN_Y - 1, SCREEN_W + 2, SCREEN_H + 2, 1, 0)
    b.line(SCREEN_X - 1, SCREEN_Y + SCREEN_H + 1, SCREEN_X + SCREEN_W + 1, SCREEN_Y + SCREEN_H + 1, 50, 2)
    b.line(SCREEN_X + SCREEN_W + 1, SCREEN_Y - 1, SCREEN_X + SCREEN_W + 1, SCREEN_Y + SCREEN_H + 1, 50, 2)

    # 5. 3/4 Perspective Control Console Deck Shelf (y=137..149)
    # Left 3D return flank of deck
    b.poly([(48, 145), (53, 138), (56, 138), (55, 145)], 51, 1)
    b.rect(48, 145, 7, 5, 54, 1)
    b.line(48, 145, 55, 145, 50, 2)
    # Angled sunlit front deck surface
    deck_top = [(55, 145), (56, 138), (108, 138), (112, 145)]
    b.poly(deck_top, 29, 2)
    b.poly([(101, 138), (108, 138), (112, 145), (105, 145)], 31, 3)
    b.rect(55, 145, 57, 5, 34, 2)
    b.rect(104, 145, 8, 5, 29, 3)
    b.rect(55, 149, 57, 1, 54, 1)
    for sx in range(62, 110, 12):
        b.line(sx, 145, sx, 149, 54, 1)
    b.line(55, 145, 112, 145, 31, 3)
    b.line(48, 150, 112, 150, 0, 1)
    b.line(55, 145, 55, 150, 0, 1)

    # Mini speaker grille on far-left of deck
    b.rect(58, 139, 13, 5, 54, 1)
    b.rect(59, 140, 11, 3, 1, 0)
    b.line(60, 141, 68, 141, 55, 1)

    # Crisp Arcade Joystick left-of-centre (x=78; dark ball top so crimson A button owns red on the deck!)
    b.ellipse(78, 143, 3.2, 1.5, 54, 1)
    b.line(78, 138, 78, 142, 0, 1)
    b.circle(78, 137, 2, 1, 1)
    b.set(77, 136, 7, 3)

    # Chunky crimson deck A button right-of-centre (x=93..103, y=139..144)
    b.ellipse(A_BTN_X, A_BTN_Y + 2, 5.5, 2.2, 54, 1)
    b.ellipse(A_BTN_X, A_BTN_Y + 1, 4.8, 1.8, 50, 2)
    b.rect(A_BTN_X - 4, A_BTN_Y - 1, 9, 3, 8, 2)
    b.ellipse(A_BTN_X, A_BTN_Y - 1, 4.2, 1.8, 8, 2)
    b.line(A_BTN_X - 2, A_BTN_Y - 2, A_BTN_X + 2, A_BTN_Y - 2, 36, 2)
    b.set(A_BTN_X + 1, A_BTN_Y - 2, 7, 3)

    # Lower stone base: small recessed cartridge slot far-left (clear of centred two-seat bench!)
    b.rect(57, 155, 8, 6, 28, 2)
    b.rect(58, 156, 6, 4, 1, 0)
    b.line(57, 155, 64, 155, 37, 2)
    b.line(57, 161, 64, 161, 0, 1)

    # Centred two-step wooden bench wide enough for two Moys (x=67..97, centre=82, top y=154 -> A at mid-body height)
    b.rect(67, 154, 31, 4, 28, 2)      # upper seat plank
    b.line(67, 154, 97, 154, 37, 3)    # sunlit top edge
    b.line(67, 157, 97, 157, 57, 1)    # plank underside shade
    b.rect(69, 158, 3, 15, 57, 1)      # left main leg
    b.rect(93, 158, 3, 15, 57, 2)      # right main leg
    b.rect(70, 162, 25, 3, 28, 2)      # lower step plank
    b.line(70, 162, 94, 162, 37, 3)    # lower step sunlit lip
    b.rect(72, 165, 21, 2, 33, 1)      # cross brace under step
    b.rect(72, 167, 2, 6, 57, 1)       # left step support
    b.rect(91, 167, 2, 6, 57, 2)       # right step support

    # 6. ORGANIC CREEPING PIXEL MOSS & TINY HANGING VINES (preserves style reference look!)
    for x in range(60, 104):
        nx = (x - 82.0) / 26.5
        arch_y = int(round(95.0 - math.sqrt(max(0.0, 1.0 - nx * nx)) * 20.5))
        drape = int(2 + 3.0 * max(0.0, vnoise(x * 0.18, 1.2, seed=88) + 0.35))
        for k in range(drape):
            py = arch_y + k
            if in_front_body(x, py) and py < 80:
                l = 3 if x > 90 else (2 if x > 70 else 1)
                if k == 0:
                    b.set(x, py, 47 if x > 76 else 32, l)
                elif k < drape - 1:
                    b.set(x, py, 32 if ((x + py) & 1) else 3, l)
                else:
                    b.set(x, py, 58, 1)

    moss_zones = [
        (50, 92, 7, 16, 1),    # left 3D flank shoulder moss
        (103, 90, 5, 11, 3),   # right upper edge
        (55, 143, 9, 6, 1),    # deck left corner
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
                if n + edge_fade * 0.9 > 0.38:
                    c = 47 if (y < zy + 3 and zl >= 2) else (32 if n > 0.0 else 3)
                    b.set(x, y, c, zl if c != 3 else max(1, zl - 1))

    for vx, vy, vlen in [(53, 108, 9), (107, 102, 7)]:
        for k in range(vlen):
            ox = int(round(math.sin(k * 0.6)))
            b.set(vx + ox, vy + k, 32 if k & 1 else 3, 2 if vx > 80 else 1)

    b.outline(0, inside=False)
    b.bake_sun_rim(SUN_X, SUN_Y, rim_depth=1, shadow_depth=2, preserve_cols=(0, 8, 36, 10, 7, 48, 49, 55))
    # Clean screen cutout
    b.rect(SCREEN_X, SCREEN_Y, SCREEN_W, SCREEN_H, 1, 2)
    return b


# ---------------------------------------------------------------------------
# CANONICAL SOFT WHITE-AND-LAVENDER CHECKERED CLOTH (ONE definition, used everywhere!)
# Strictly MOY64 (zero gem colours). Drawn as soft fabric — irregular draped silhouette,
# curved fold lines, hanging corner, uneven hem, and check weave following the folds:
#   - "hand" / "hand_rub": bunched in Moy's left paw against the Game Machine, draping down
#   - "shoulder": draped squarely over Moy's right shoulder ledge, hanging straight with weight
# White crest uses index 52 at lv=3 (maps to pure #fff1e8 in Morning/Day, warm cream in Evening,
# and soft moonlit silver in Night so it never glows unnaturally in the dark).
# ---------------------------------------------------------------------------
CLOTH_PAL = {
    "white_hi": (52, 3),   # #e6dcd3 -> #fff1e8 (Morning/Day), warm cream (Evening), moonlit (Night)
    "white_mid": (48, 2),  # #dae1f2 soft off-white fold slope
    "white_sh": (49, 2),   # #afb6c7 shaded white fold crease
    "lav_hi": (23, 2),     # #b7a1e6 pastel lavender raised fabric
    "lav_mid": (13, 2),    # #83769c muted lavender fold slope
    "lav_sh": (61, 2),     # #402e66 deep violet-lavender fold crease
    "outline": 0,          # #000000 crisp 1px exterior outline / over-body seam
}

# Drape grids shared by draw_checkered_cloth:
#   '.'     = transparent
#   'A/B/C' = raised cloth on pleat 0 (front/left), 1 (mid), 2 (back/right)
#   'a/b/c' = softly sloped cloth on pleat 0, 1, 2
#   '1/2'   = curved fold crease lines between pleats (shade=-1; shifts check UV across folds)
_CLOTH_POSES: Dict[str, Tuple[str, ...]] = {
    # Bunched in Moy's left paw while polishing (interior 8x12 -> slot x=1..8, clear of body outline at x=9)
    "hand": (
        "...aaAA.",  # bunched fabric ruffle peeking just above paw grip
        ".AAAA1A.",  # soft crumpled upper edge pressing against cabinet stone
        "AAAA1BB.",  # bunched wiping pad pinched into paw at right
        ".AAA1BB.",  # narrow gathered waist right at paw grip
        ".AA1BB2c",  # two curved fold lines fan downward from the pinch
        "AAA1BB2c",  # fabric billows softly down-left below hand
        "AAA1BB2c",  # broad pleats keep checks crisp at 1x & 3x
        "AA1BBB2c",  # check pattern bends along the curved fold creases
        "AA1BBb2c",  # tucked back fold finishes higher (uneven hem)
        ".A1bBBc.",  # continuous gently wavy hem across all folds
        ".AAa.bb.",  # soft secondary hem ripple; front-left corner hangs lower
        "..Aa....",  # soft hanging corner tip hovering above grass
    ),
    # Wiping up-left (frame 2, bob=-1): bunched pad shifts up-left, loose lower corner swings right
    "hand_rub": (
        "..aaAA..",  # wiping pad pushed up-left against cabinet
        "AAAA1A..",
        "AAAA1BB.",  # paw raised wiping
        ".AAA1BB.",  # gathered waist
        ".AA1BB2c",  # folds angle softly rightward behind upward wipe
        "..AA1B2c",
        "..AA1B2c",  # hanging lower drape trails with soft inertia
        "..AA1B2c",
        "...A1B2c",  # trailing uneven hem
        "...AAb2c",
        "....AA..",  # trailing hanging corner
        ".....a..",
    ),
    # Draped with weight over Moy's right shoulder ledge (interior 9x13 -> slot x=22..30, clear of eye x=18..20)
    "shoulder": (
        ".aAAAAa..",  # broad soft fold crest sitting squarely across shoulder ledge
        "AAAA1BBb.",  # curves naturally over rounded outer shoulder corner
        "AAA1BBBBc",  # drapes down front flank AND off outer right edge
        "AAA1BBB2C",  # gravity pulls straight down with weight
        "AAA1BBB2C",  # two vertical drape folds (creases at col 3 & col 7)
        "AAa1BBB2C",  # soft natural curve on inner front edge
        ".AA1BBB2C",  # broad pleats keep checks crisp at 1x & 3x
        ".AA1BBB2C",  # hanging fullness
        ".AA1BBb2C",  # uneven hem starts curving softly
        ".AAa1BB2C",  # continuous wavy hem across front & outer drape
        "..Aa.bB2C",  # soft front corner; heavier outer fold hangs lower
        "......bCC",  # weighted outer corner hanging past Moy's side
        ".......Cc",  # hanging lower corner tip
    ),
    # Body-shimmy polish: soft cloth trapped vertically between cabinet flank (left) and Moy's body (right);
    # top fold peeks 1-2 px above Moy's shine, bottom drapes down with an uneven folded hem (zero arms/paws!).
    "shimmy": (
        ".aAAAA..",
        "AAAA1Bb.",
        "AAA1BB2c",
        "AAA1BB2c",
        "AAA1BB2c",
        "AAA1BB2c",
        "AAA1BB2c",
        ".AA1BB2c",
        ".AA1BB2c",
        ".AA1Bb2c",
        ".AA1Bb2.",
        "..AAb2..",
        "..AAb...",
        "...a....",
    ),
    # Body-shimmy upward bob: top pushed 1 px higher against cabinet, lower hem trailing softly
    "shimmy_up": (
        ".aAAAA..",
        "AAAA1Bb.",
        "AAAA1BBc",
        "AAA1BB2c",
        "AAA1BB2c",
        "AAA1BB2c",
        ".AA1BB2c",
        ".AA1BB2c",
        ".AA1BB2c",
        "..A1BB2c",
        "..AA1B2c",
        "...AAb2.",
        "....AA..",
        ".....a..",
    ),
    # Dropped rumpled heap on the grass after sliding off the cabinet flank (Shot 02)
    "heap": (
        "....aAAAa.....",
        "..aAAA1BBba...",
        ".AAAA1BBB2Cba.",
        "AAAA1BBB2CC2cb",
        "AAA1BBB2CC2ccb",
        ".aA1bb2cC2ccb.",
    ),
}


def _sample_cloth_pixel(u: float, v: float, shade: int) -> Tuple[int, int]:
    """Sample one pixel of the canonical white-and-lavender checkered cloth with fold shading."""
    cu = math.floor(u / 2.0) & 1
    cv = math.floor(v / 2.0) & 1
    is_lav = (cu ^ cv) == 1
    if not is_lav:
        if shade >= 1:
            return CLOTH_PAL["white_hi"]
        if shade == 0:
            return CLOTH_PAL["white_mid"]
        return CLOTH_PAL["white_sh"]
    if shade >= 1:
        return CLOTH_PAL["lav_hi"]
    if shade == 0:
        return CLOTH_PAL["lav_mid"]
    return CLOTH_PAL["lav_sh"]


def draw_checkered_cloth(
    buf: PixelBuf,
    x0: int,
    y0: int,
    pose: str = "hand",
    outline_over: bool = False,
    flip_x: bool = False,
) -> None:
    """Draw Moy's soft white-and-lavender checkered cloth from ONE shared weave & fold model.
    pose: 'hand' (bunched in paw), 'hand_rub' (wiping motion with trailing hem),
          or 'shoulder' (draped with weight over Moy's shoulder).
    flip_x: mirror horizontally (e.g. left-shoulder drape vs right-shoulder drape).
    """
    assert pose in _CLOTH_POSES, f"Unsupported cloth pose {pose!r}"
    raw_grid = _CLOTH_POSES[pose]
    grid = tuple(row[::-1] for row in raw_grid) if flip_x else raw_grid
    gw = len(grid[0])
    filled = {
        (rx, ry)
        for ry, row in enumerate(grid)
        for rx, ch in enumerate(row)
        if ch != "."
    }

    if outline_over:
        # Soft 1px contact shadow on Moy's body just beneath/beside the draped edge
        sh_dx = 1 if flip_x else -1
        for rx, ry in filled:
            for ddx, ddy in ((sh_dx, 0), (0, 1)):
                if (rx + ddx, ry + ddy) not in filled:
                    px, py = x0 + rx + ddx, y0 + ry + ddy
                    c_bg = buf.get(px, py)
                    if c_bg != TRANSP and c_bg != 0:
                        buf.set_light(px, py, max(0, buf.get_light(px, py) - 1))
        # Crisp 1px seam ONLY where the cloth edge overlaps Moy's solid body
        for rx, ry in filled:
            for ddx, ddy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                if (rx + ddx, ry + ddy) not in filled:
                    px, py = x0 + rx + ddx, y0 + ry + ddy
                    if buf.get(px, py) != TRANSP:
                        buf.set(px, py, CLOTH_PAL["outline"], 1)

    for ry, row in enumerate(grid):
        for rx, ch in enumerate(row):
            if ch == ".":
                continue
            sx = (gw - 1 - rx) if flip_x else rx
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

            if pose == "hand":
                # Check weave angles gently down-left with the hanging corner & steps across folds
                u = sx + pleat * 1.15 - (ry - 3) * (0.18 if pleat == 0 else -0.05)
                v = ry + pleat * 0.95 + (0.24 * max(0, 3 - sx) if ry >= 5 else 0.0)
            elif pose == "hand_rub":
                u = sx + pleat * 1.15 - (ry - 2) * 0.24
                v = ry + pleat * 0.95 + sx * 0.14
            else:
                # Foreshortened slightly over the shoulder crest, then straight weighted hang
                u = sx + pleat * 1.10
                v = (ry * 1.4 if ry <= 1 else ry + 0.8) + pleat * 0.95

            col, lv = _sample_cloth_pixel(u, v, shade)
            buf.set(x0 + rx, y0 + ry, col, lv)


# ---------------------------------------------------------------------------
# LAYER 8: CANONICAL MOY (32x32 sprite sheet — 6 frames: idle polish, blink, polish-bob, cheer, night-sleep, glance-right)
# Round 4 Shot 01/02 staging: stands on sunlit green grass beside the right side of the Game Machine
# holding the soft white-and-lavender checkered polishing cloth!
# Depth plane: Castle Hill (SHARED with 06_castle_hill and 07_game_machine)
# ---------------------------------------------------------------------------
def draw_moy_frame(frame: int) -> PixelBuf:
    """Draw one 32x32 canonical Moy sprite matching docs/design/moy_island_characters/moy.svg.
    Frames:
      0 = idle polishing stance (soft bunched white-and-lavender checkered cloth held left against cabinet)
      1 = quick blink
      2 = gentle polish rub bob (bunched cloth wipes up-left, hanging corner trails softly right)
      3 = joyful ^ ^ cheer on coin/flag or Zip arrival
      4 = night sleeping pose (curved closed eyes, checkered cloth draped with weight over right shoulder)
      5 = friendly smile glancing right toward Zip arriving on the terrace
    """
    s = PixelBuf(32, 32, fill=TRANSP, with_light=True)
    bob = -1 if frame in (2, 3) else 0

    def in_moy_body(x: int, y: int) -> bool:
        yy = y - bob
        if not (10 <= x <= 27 and 7 <= yy <= 23):
            return False
        # Canonical top-right rectangular notch!
        if x >= 22 and yy <= 12:
            return False
        if (x, yy) in (
            (10, 7), (21, 7),
            (27, 13),
            (10, 23), (27, 23),
        ):
            return False
        return True

    # Two sturdy plum feet grounded on grass (bottom at y=26 -> world y=178)
    for fx0 in (12, 20):
        fy0 = 24 + (bob if frame == 3 else 0)
        for y in range(fy0, fy0 + 3):
            for x in range(fx0, fx0 + 5):
                if (x == fx0 or x == fx0 + 4) and y == fy0 + 2:
                    continue
                s.set(x, y, 2, 1 if x < fx0 + 3 else 2)

    # Canonical lavender body (13) + plum lower band (2), high-contrast lighting over green grass
    for y in range(32):
        for x in range(32):
            if not in_moy_body(x, y):
                continue
            yy = y - bob
            if yy >= 21:
                l = 3 if x >= 25 else (2 if x >= 13 else 1)
                s.set(x, y, 2, l)
            else:
                if x >= 26 or (x >= 20 and yy <= 8) or (x >= 22 and yy == 13):
                    l = 4
                elif x >= 25 or yy == 8:
                    l = 3
                elif x <= 11:
                    l = 1
                else:
                    l = 2
                s.set(x, y, 13, l)

    # Canonical top-left silver pill shine (index 6)
    for x in range(12, 16):
        s.set(x, 9 + bob, 6, 2)
    s.set(13, 10 + bob, 6, 2)
    s.set(14, 10 + bob, 6, 2)

    # Soft white-and-lavender checkered cloth drawn via the single canonical draw_checkered_cloth()
    # No arms/paws: cloth is trapped between Moy's left side and the cabinet flank (body shimmy),
    # with its top edge 1-2 px above Moy's top shine (y=9+bob).
    if frame == 4:
        # Night nap: cloth rests like a soft blanket over Moy's right side
        draw_checkered_cloth(s, 22, 12 + bob, pose="shoulder", outline_over=True)
    elif frame == 2:
        # Upward body-shimmy bob: cloth slides up with Moy's flank against cabinet
        draw_checkered_cloth(s, 3, 5 + bob, pose="shimmy_up", outline_over=False)
    else:
        # Body-shimmy polish / blink / happy bounce / glance right: cloth pinned between flank & cabinet
        draw_checkered_cloth(s, 3, 6 + bob, pose="shimmy", outline_over=False)

    # Crisp 1px black outline around pure canonical Moy + checkered cloth silhouette
    s.outline(0, inside=False)

    # Canonical Eyes & Expression (drawn after outline so pure white 7 stays crisp!)
    ey = 12 + bob
    if frame == 1:
        for ex in (13, 18):
            s.line(ex, ey + 2, ex + 2, ey + 2, 0, 2)
    elif frame == 3:
        for ex in (13, 18):
            s.set(ex, ey + 2, 0, 2)
            s.set(ex + 1, ey + 1, 0, 2)
            s.set(ex + 2, ey + 2, 0, 2)
    elif frame == 4:
        for ex in (13, 18):
            s.set(ex, ey + 1, 0, 2)
            s.set(ex + 1, ey + 2, 0, 2)
            s.set(ex + 2, ey + 1, 0, 2)
    else:
        for ex in (13, 18):
            s.rect(ex, ey, 3, 4, 7, 2)
            # Frame 5 glances RIGHT toward arriving Zip; frames 0 & 2 look LEFT at the Game Machine being polished!
            px = ex + (1 if frame == 5 else 0)
            py = ey + 1 if frame in (0, 5) else ey + 2
            s.rect(px, py, 2, 2, 0, 2)

    my = 18 + bob
    if frame == 3:
        s.line(15, my, 19, my, 0, 2)
        s.rect(16, my + 1, 3, 2, 0, 2)
        s.set(17, my + 2, 14, 2)
    elif frame == 4:
        s.rect(16, my, 2, 2, 0, 2)
    else:
        s.set(15, my, 0, 2)
        s.line(16, my + 1, 18, my + 1, 0, 2)
        s.set(19, my, 0, 2)

    return s


def make_moy_layer_and_sheet() -> Tuple[PixelBuf, PixelBuf, PixelBuf]:
    num_frames = 6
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
# CANONICAL ZIP PIXEL SPRITE SHEET (zip_sheet.png — 6 x 32x32 frames, ONE design!)
# Matches docs/design/moy_island_characters/zip.svg & pixel_sprites.png.
# One shared palette, notched body silhouette, yellow/white sweatband with fluttering
# two-prong tails, red/white sneakers, crisp eyes, and 1px black outline across
# exactly two sizes (owner, 2026-12-03):
#   - far  (~8x8 island runner: Maze Meadow, Brick Valley & bridge)
#   - near (full cold-open terrace scale matching Moy, 2x of far)
# Every frame is authored once facing LEFT and mirrored horizontally at blit time
# whenever Zip runs right. Ground anchor in every 32x32 slot is (cx=16, feet_y=26).
# ---------------------------------------------------------------------------
ZIP_PAL = {
    "body": 8,     # true crimson red (#ff004d)
    "band": 2,     # deep plum lower band (#7e2553)
    "shine": 14,   # pink upper-back highlight (#ff77a8)
    "sb_top": 10,  # bright yellow sweatband upper stripe & upper tail (#ffec27)
    "sb_bot": 7,   # crisp white sweatband lower stripe & lower tail (#fff1e8)
    "shoe": 8,     # red sneaker upper
    "sole": 7,     # white sneaker sole
    "stripe": 10,  # yellow sneaker accent
    "eye": 7,      # white sclera / teeth
    "outline": 0,  # crisp 1px black exterior outline & pupils
}

ZIP_SHEET_SLOTS: Tuple[Tuple[str, str], ...] = (
    ("far", "run_a"),     # 0: far (~8x8) sprint stride A (wide stride)
    ("far", "run_b"),     # 1: far (~8x8) sprint stride B (passing stride, -1px bob)
    ("near", "run_a"),    # 2: near (full) sprint stride A (wide stride)
    ("near", "run_b"),    # 3: near (full) sprint stride B (passing stride, -1px bob)
    ("near", "skid"),     # 4: near (full) braking skid (leaned back, wide eyes & 'O' mouth)
    ("near", "arrived"),  # 5: near (full) arrived hyped stance facing left toward Moy
)


def draw_zip_frame(size: str, pose: str) -> PixelBuf:
    """Draw one 32x32 canonical Zip frame from ONE character definition.
    size: 'far' (~8x8 simplified runner) or 'near' (full cold-open terrace size).
    pose: 'run_a', 'run_b', 'skid', or 'arrived'. Always authored facing LEFT.
    """
    assert size in ("far", "near"), f"Unsupported Zip size {size!r}"
    assert pose in ("run_a", "run_b", "skid", "arrived"), f"Unsupported Zip pose {pose!r}"
    s = PixelBuf(32, 32, fill=TRANSP, with_light=True)
    pal = ZIP_PAL
    bob = -1 if pose == "run_b" else 0
    lean = 1 if (size == "near" and pose == "skid") else 0

    if size == "far":
        # 1) Canonical notched body (7x6 interior -> ~9x9 outlined with sneakers; 1:2 of near)
        for yy in range(20, 26):
            y = yy + bob
            for x in range(13, 20):
                # Canonical top-left notch matching full-size Zip
                if x <= 14 and yy <= 21:
                    continue
                if yy == 25:
                    s.set(x, y, pal["band"], 2)
                elif x == 19 and 22 <= yy <= 23:
                    s.set(x, y, pal["shine"], 3)
                else:
                    s.set(x, y, pal["body"], 3 if x == 19 else 2)

        # 2) Signature yellow-over-white sweatband + fluttering two-prong tail
        sb_y = 20 + bob
        for x in range(15, 20):
            s.set(x, sb_y, pal["sb_top"], 3)
            s.set(x, sb_y + 1, pal["sb_bot"], 3)
        if pose == "run_b":
            s.set(20, sb_y, pal["sb_top"], 3)
            s.set(21, sb_y - 1, pal["sb_top"], 3)
            s.set(20, sb_y + 1, pal["sb_bot"], 3)
            s.set(21, sb_y + 1, pal["sb_bot"], 3)
        else:
            s.set(20, sb_y, pal["sb_top"], 3)
            s.set(21, sb_y, pal["sb_top"], 3)
            s.set(20, sb_y + 1, pal["sb_bot"], 3)
            s.set(21, sb_y + 1, pal["sb_bot"], 3)

        # 3) Alternating red-and-white sprinting sneakers grounded on feet_y=26
        if pose == "run_a":
            s.set(12, 26, pal["shoe"], 2)
            s.set(13, 26, pal["sole"], 3)
            s.set(19, 26, pal["shoe"], 2)
            s.set(20, 26, pal["sole"], 3)
        else:
            s.set(14, 25, pal["shoe"], 2)
            s.set(15, 25, pal["sole"], 3)
            s.set(17, 25, pal["shoe"], 2)
            s.set(18, 25, pal["sole"], 3)

        # 4) Crisp 1px black outline
        s.outline(pal["outline"], inside=False)

        # 5) Crisp eyes looking left (separated by 1px crimson brow from white sweatband)
        ey = 23 + bob
        for ex in (14, 17):
            s.set(ex, ey, pal["outline"], 2)
            s.set(ex + 1, ey, pal["eye"], 3)
        return s

    # Near (full cold-open terrace scale matching Moy, ~18x20 interior / ~20x22 outlined)
    # 1) Canonical notched body
    for y in range(7, 24):
        yy = y - bob
        if not (7 <= yy <= 23):
            continue
        x_shift = lean if yy < 15 else 0
        for x in range(8, 26):
            xx = x - x_shift
            if not (8 <= xx <= 25):
                continue
            if xx <= 12 and yy <= 12:
                continue
            if (xx, yy) in ((13, 7), (25, 7), (8, 13), (8, 23), (25, 23)):
                continue
            if yy >= 21:
                s.set(x, y, pal["band"], 2 if x >= 14 else 1)
            elif xx >= 23 and yy <= 19:
                s.set(x, y, pal["shine"], 3)
            else:
                s.set(x, y, pal["body"], 3 if xx >= 22 else 2)

    # 2) Signature yellow-over-white sweatband + fluttering two-prong tail
    sb_y = 9 + bob
    for x in range(13 + lean, 25 + lean):
        s.set(x, sb_y, pal["sb_top"], 3)
        s.set(x, sb_y + 1, pal["sb_bot"], 3)
    tx0 = 25 + lean
    if pose == "skid":
        s.line(tx0, sb_y, tx0 + 4, sb_y - 2, pal["sb_top"], 3)
        s.line(tx0, sb_y + 1, tx0 + 4, sb_y, pal["sb_bot"], 3)
    elif pose == "run_b":
        s.line(tx0, sb_y, tx0 + 4, sb_y - 2, pal["sb_top"], 3)
        s.line(tx0, sb_y + 1, tx0 + 4, sb_y + 1, pal["sb_bot"], 3)
    else:
        s.line(tx0, sb_y, tx0 + 4, sb_y - 1, pal["sb_top"], 3)
        s.line(tx0, sb_y + 1, tx0 + 4, sb_y + 2, pal["sb_bot"], 3)

    # 3) Signature red-and-white sneakers with yellow stripe grounded on feet_y=26
    def draw_near_shoe(sx: int, sy: int, sw: int) -> None:
        s.rect(sx, sy, sw, 2, pal["shoe"], 2)
        s.line(sx, sy + 2, sx + sw - 1, sy + 2, pal["sole"], 3)
        s.set(sx + 1, sy, pal["stripe"], 3)

    if pose == "run_a":
        draw_near_shoe(6, 24, 6)
        draw_near_shoe(20, 23, 6)
    elif pose == "run_b":
        draw_near_shoe(9, 23, 6)
        draw_near_shoe(17, 23, 6)
    elif pose == "skid":
        draw_near_shoe(7, 24, 6)
        draw_near_shoe(16, 24, 6)
    else:
        draw_near_shoe(10, 24, 5)
        draw_near_shoe(19, 24, 5)

    # 4) Crisp 1px black outline
    s.outline(pal["outline"], inside=False)

    # 5) Eyes & Expression (drawn crisp after outline)
    ey = 12 + bob
    for ex in (12 + lean, 17 + lean):
        s.rect(ex, ey, 3, 4, pal["eye"], 3)
        s.rect(ex, ey + 1, 2, 2, pal["outline"], 2)
        if pose in ("run_a", "run_b"):
            s.line(ex, ey, ex + 2, ey, pal["outline"], 2)

    my = 18 + bob
    if pose == "skid":
        s.rect(15 + lean, my - 1, 3, 3, pal["outline"], 2)
        s.set(16 + lean, my, pal["band"], 2)
    else:
        s.line(13 + lean, my, 18 + lean, my, pal["outline"], 2)
        s.line(14 + lean, my + 1, 17 + lean, my + 1, pal["eye"], 3)
        s.line(14 + lean, my + 2, 17 + lean, my + 2, pal["outline"], 2)

    return s


def make_zip_sheet() -> PixelBuf:
    num_frames = len(ZIP_SHEET_SLOTS)
    sheet = PixelBuf(32 * num_frames, 32, fill=TRANSP, with_light=True)
    for fi, (size, pose) in enumerate(ZIP_SHEET_SLOTS):
        fr = draw_zip_frame(size, pose)
        ox = fi * 32
        for y in range(32):
            for x in range(32):
                c = fr.get(x, y)
                if c != TRANSP:
                    sheet.set(ox + x, y, c, fr.get_light(x, y))
    return sheet


# ---------------------------------------------------------------------------
# LAYER 9: VERY FRONT EDGE (Close foreground framing foliage at extreme bottom corners + drifting dust)
# Depth plane: Very Front Edge (cleanly detached from castle walls behind — never slides across ground!)
# ---------------------------------------------------------------------------
def make_foreground() -> PixelBuf:
    b = PixelBuf(W, H, fill=TRANSP, with_light=True)

    def draw_close_foliage_cluster(cx: int, cy: int, scale: int):
        for dx, dy, r, c, l in [
            (0, 2, scale + 2, 1, 0),
            (-scale, 1, scale, 58, 1),
            (scale, 2, scale, 58, 1),
            (0, -1, scale, 58, 1),
            (-scale // 2, -2, max(2, scale - 2), 32, 2),
        ]:
            b.circle(cx + dx, cy + dy, r, c, l)

    for cx, cy, sc in [(14, 224, 9), (30, 232, 9), (48, 236, 7), (64, 238, 6)]:
        draw_close_foliage_cluster(cx, cy, sc)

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
# SMALL ANIMATED PROPS SHEET (Seabirds 2 frames, drifting clouds, grass tuft 2 frames,
# plus 3 sizes of Zip sneaker smoke puffs + cartoon speed lines!)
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

    # Zip Sneaker Smoke Puff 0 (small airy wisp 8x8 at x=0..7, y=12..19)
    s.circle(3, 16, 2, 6)
    s.circle(5, 15, 1, 7)
    s.set(2, 15, 7)
    s.set(3, 15, 7)
    s.set(3, 14, 7)
    s.set(6, 13, 6)

    # Zip Sneaker Smoke Puff 1 (billowy sneaker puff 12x10 at x=10..21, y=11..20)
    s.circle(13, 16, 2, 50)
    s.circle(17, 15, 3, 6)
    s.circle(14, 14, 2, 7)
    s.circle(18, 14, 2, 7)
    s.set(16, 12, 7)
    s.set(11, 18, 6)
    s.set(20, 17, 50)

    # Zip Sneaker Smoke Puff 2 (energetic skid cloud 16x12 at x=24..39, y=10..21)
    s.circle(28, 17, 3, 50)
    s.circle(34, 16, 3, 50)
    s.circle(31, 14, 3, 6)
    s.circle(28, 15, 2, 7)
    s.circle(31, 13, 2, 7)
    s.circle(35, 14, 2, 7)
    s.set(25, 18, 6)
    s.set(38, 13, 7)
    s.set(37, 18, 50)

    # Zip Speed Streaks (12x6 at x=44..55, y=13..18 — crisp yellow & red motion dashes)
    s.line(44, 14, 52, 14, 10)
    s.line(46, 16, 55, 16, 8)
    s.line(45, 18, 50, 18, 7)
    return s


def encode_png_b64(path: pathlib.Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def eval_zip_route(u: float) -> Tuple[float, float, int, str, str]:
    """Interpolate Zip's position, facing direction, depth plane, and size tier at route u in [0, 1]."""
    u = max(0.0, min(1.0, u))
    for i in range(len(ZIP_ROUTE) - 1):
        a = ZIP_ROUTE[i]
        b_pt = ZIP_ROUTE[i + 1]
        if u <= b_pt["u"] or i == len(ZIP_ROUTE) - 2:
            span = max(1e-6, b_pt["u"] - a["u"])
            f = max(0.0, min(1.0, (u - a["u"]) / span))
            x = a["x"] + (b_pt["x"] - a["x"]) * f
            y = a["y"] + (b_pt["y"] - a["y"]) * f
            return x, y, int(b_pt["dir"]), str(b_pt["plane"]), str(b_pt["size"])
    last = ZIP_ROUTE[-1]
    return float(last["x"]), float(last["y"]), int(last["dir"]), str(last["plane"]), str(last["size"])


def render_moys_jump_frame(moys_tiles: Dict[int, List[List[int]]], level: dict, tick: int = 38) -> bytearray:
    """Render a 48x36 live Moy's Jump frame matching index.html's MoysJumpSim."""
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

    # Pick a lively mid-jump pose on the level framed tightly for 48x36 (6x4.5 tiles!)
    px, py = 34, 91
    cam_x = max(0, min(160 - SCREEN_W, px - 16))
    cam_y = 80

    c_off = (tick // 14) % 96
    draw_tile(19, ((14 - c_off + 96) % 96) - 8, 4)
    draw_tile(20, ((22 - c_off + 96) % 96) - 8, 4)

    for ty in range(9, 15):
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

    draw_tile(4, px - cam_x, py - cam_y, True)

    # Compact HUD
    draw_tile(5, 1, 1, True)
    draw_digit("1", 10, 3, 1)
    draw_digit("1", 9, 2, 7)
    lv_str = str(level["label"])
    draw_tile(10, SCREEN_W - 13, 1, True)
    draw_digit(lv_str, SCREEN_W - 4, 3, 1)
    draw_digit(lv_str, SCREEN_W - 5, 2, 7)
    return fb


def render_scene_screenshot(
    layers: Sequence[Tuple[PixelBuf, float, float, bool]],
    moy_sheet: PixelBuf,
    zip_sheet: PixelBuf,
    props_sheet: PixelBuf,
    game_fb: bytearray,
    plane_tod_ramps: Dict[str, Dict[str, List[List[int]]]],
    sky_tod: Dict[str, List[int]],
    sea_tod: Dict[str, List[int]],
    ray_tod: Dict[str, List[int]],
    tints: Dict[str, List[int]],
    vp_w: int,
    vp_h: int,
    ox: int,
    oy: int,
    scale: int,
    out_path: pathlib.Path | None,
    tod: str = "morning",
    t: float = 0.0,
    zip_u: float | None = 0.80,
) -> Image.Image:
    """Faithfully composite the indexed MOY64 scene matching index.html's renderFrame and save PNG."""
    ramps_focus = plane_tod_ramps["focus"][tod]
    ramps_mid = plane_tod_ramps["mid"][tod]
    ramps_far = plane_tod_ramps["far"][tod]
    sk_tod = sky_tod[tod]
    se_tod = sea_tod[tod]
    ray_lut = ray_tod[tod]
    cyan_tint = tints["cyan"]
    red_tint = tints["red"]
    tint_map = tints
    is_night = (tod == "night")
    light_boost = 1.48 if is_night else 1.0
    screen_pulse = 1.04
    a_pulse = 0.92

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

    def blit_zip_and_smoke(plane: str, dx: int, dy: int) -> None:
        if is_night or zip_u is None:
            return
        # Persistent sneaker smoke puffs along the route on this depth plane (shrink into wispy curls as they age!)
        puff_rects = [(0, 12, 8, 8), (10, 11, 12, 10), (24, 10, 16, 12)]
        for pf in ZIP_SMOKE_PUFFS:
            if pf["plane"] != plane:
                continue
            age = zip_u - pf["u"]
            if age < 0.0 or age > 0.65:
                continue
            sz = pf["sz"]
            if age > 0.42:
                sz = 0
            elif age > 0.20 and sz == 2:
                sz = 1
            rx, ry, rw, rh = puff_rects[sz]
            rise = int(round(age * 11.0))
            px = int(round(pf["x"] - rw / 2)) - ox - dx
            py = int(round(pf["y"] - rh / 2)) - rise - oy - dy
            blit_spr(props_sheet, rx, ry, rw, rh, px, py)

        # Zip sprite itself if currently on this depth plane (never drawn while plane == "hidden")
        zx, zy, zdir, zplane, zsize = eval_zip_route(zip_u)
        if zplane != plane:
            return
        run_phase = int(zip_u * 36) & 1
        if zsize == "far":
            zfr = 1 if run_phase else 0
        else:
            zfr = 5 if zip_u >= 0.995 else (4 if zip_u >= 0.955 else (3 if run_phase else 2))
        flip_x = zdir > 0
        sx0 = zfr * 32
        dst_x = int(round(zx)) - 16 - ox - dx
        dst_y = int(round(zy)) - 26 - oy - dy
        assert zip_sheet.lt is not None
        for y in range(32):
            py = dst_y + y
            if py < 0 or py >= vp_h:
                continue
            for x in range(32):
                px = dst_x + x
                if px < 0 or px >= vp_w:
                    continue
                src_x = (32 - x) if flip_x else x
                if src_x < 0 or src_x >= 32:
                    continue
                si = y * zip_sheet.w + (sx0 + src_x)
                c = zip_sheet.px[si]
                if c == TRANSP:
                    continue
                # Keep Zip crisp and vivid (focus saturation: bright red 8, yellow 10, white 7 pop clearly at 1x!)
                lv = zip_sheet.lt[si]
                if c not in (0, 7, 8, 10) and lv < 5:
                    c = ramps_focus[c][lv]
                fb[py * vp_w + px] = c

    sway_x = math.sin(t * 0.42) * 5.0
    sway_y = math.cos(t * 0.31) * 1.4

    for li, (buf, pxf, pyf, is_lit) in enumerate(layers):
        dx = int(round(sway_x * pxf))
        dy = int(round(sway_y * pyf))

        # Full-size Zip emerging from behind Castle Hill crest on Castle Hill's exact depth plane
        if li == 5:
            blit_zip_and_smoke("behind_hill", dx, dy)

        if li == 7:
            fr = 4 if is_night else (5 if (zip_u is not None and zip_u >= 0.87) else 0)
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
                        c = ramps_focus[c][lv]
                    if SHOT01_LIVE_CRT:
                        wx, wy = MOY_WORLD_X + x, MOY_WORLD_Y + y
                        s_dist = math.hypot((wx - (SCREEN_X + SCREEN_W * 0.5)) * 0.9, wy - (SCREEN_Y + SCREEN_H))
                        bayer = BAYER4[py & 3][px & 3] / 16.0
                        glow_rad = 54.0 if is_night else 30.0
                        glow = (1.0 - s_dist / glow_rad) * screen_pulse
                        if c != 0 and c != 7 and glow > ((0.26 if is_night else 0.44) + bayer * 0.48) and x < (18 if is_night else 11):
                            c = cyan_tint[c]
                    fb[py * vp_w + px] = c
            # Draw Zip & terrace sneaker smoke on Castle Hill's shared depth plane!
            blit_zip_and_smoke("terrace", dx, dy)
            continue

        ldata = buf.px
        ltdata = buf.lt if is_lit else None
        layer_ramps = ramps_far if li == 3 else ramps_mid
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
                    c = se_tod[c]
                elif ltdata is not None:
                    is_a_btn = (li == 6 and A_BTN_X - 5 <= wx <= A_BTN_X + 5 and A_BTN_Y - 3 <= wy <= A_BTN_Y + 3 and c in (8, 36, 7))
                    is_gem = (li == 6 and 78 <= wy <= 95 and 59 <= wx <= 106 and c not in (0, 54, 55))
                    is_th_glow = (li == 4 and (
                        (303 <= wx <= 339 and 168 <= wy <= 174 and c in (10, 7, 18)) or
                        (316 <= wx <= 326 and 179 <= wy <= 194 and c in (18, 7)) or
                        (wx == 341 and wy == 178 and c == 10)
                    ))
                    is_gate_win = (li == 4 and 220 <= wx <= 222 and 165 <= wy <= 168 and c == 10)
                    is_tower_win = (li == 5 and is_night and 38 <= wx <= 40 and 80 <= wy <= 89 and c == 1)
                    lv = ltdata[src_row + wx]
                    if is_tower_win:
                        c = 10 if wy <= 84 else 9
                    elif not is_a_btn and not is_gem and not (is_night and (is_th_glow or is_gate_win)) and lv < 5:
                        c = layer_ramps[c][lv]

                    if li in (5, 6):
                        bayer = by_row[x & 3] / 16.0
                        if SHOT01_LIVE_CRT and (li == 6 or (wy >= 156 and 52 <= wx <= 122)):
                            sdx = max(0, max(SCREEN_X - wx, wx - (SCREEN_X + SCREEN_W)))
                            sdy = max(0, max(SCREEN_Y - wy, wy - (SCREEN_Y + SCREEN_H)))
                            s_dist = math.hypot(sdx, sdy)
                            base_rad = (18.0 if is_night else 9.5) if li == 6 else (28.0 if is_night else 15.0)
                            if c not in (0, 8, 36) and 0 < s_dist < base_rad:
                                if (1.0 - s_dist / base_rad) * screen_pulse > 0.28 + bayer * 0.56:
                                    c = cyan_tint[c]
                        if li == 6:
                            r_dist = math.hypot(wx - A_BTN_X, wy - A_BTN_Y)
                            r_rad = 12.0 if is_night else 7.5
                            if c != 0 and 4.5 < r_dist < r_rad and not is_a_btn:
                                if (1.0 - r_dist / r_rad) * a_pulse > 0.36 + bayer * 0.54:
                                    c = red_tint[c]
                        if li == 6 and 76 <= wy <= 98 and 56 <= wx <= 110:
                            for g in GEM_SPECS:
                                gd = math.hypot(wx - g["x"], wy - g["y"])
                                g_pulse = 0.78 + 0.35 * math.sin(t * 3.4 + g["phase"])
                                if gd <= 1.3 and g_pulse > 0.92:
                                    c = 7
                                elif c != 0 and 3.5 < gd < 8.5 * light_boost:
                                    if (1.0 - (gd - 3.5) / (5.2 * light_boost)) * g_pulse > 0.26 + bayer * 0.56:
                                        c = tint_map[g["tint"]][c]
                fb[dst_row + x] = c

        # Dynamic layer overlays matching index.html
        if li == 0:
            for clx, cly in [(42, 26), (224, 32), (130, 14)]:
                blit_spr(props_sheet, 16, 0, 24, 10, clx - ox - dx, cly - oy - dy, lambda c: sk_tod[c])
        elif li == 1:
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
            for bdx, bdy, bf in [(184, 44, 0), (206, 52, 8), (238, 38, 0)]:
                blit_spr(props_sheet, bf, 0, 8, 8, bdx - ox - dx, bdy - oy - dy, lambda c: ramps_far[c][2])
        elif li == 4:
            # Foley Theatre sound rings (calm mid) + island-plane Zip (focus saturation) & sneaker smoke!
            fcx, fcy = THEATRE_SOUND_X - ox - dx, THEATRE_SOUND_Y - oy - dy
            for r_idx in range(3):
                prog = (0.18 + r_idx / 3.0) % 1.0
                rad = 8.0 + prog * 22.0
                fade = 1.0 - prog
                raw_col = 7 if prog < 0.35 else (11 if prog < 0.7 else 10)
                col = ramps_mid[raw_col][2] if raw_col != 7 else 7
                steps = int(rad * 4)
                for s in range(steps):
                    ang = -math.pi * 0.90 + (s / steps) * math.pi * 0.72
                    px = int(round(fcx + math.cos(ang) * rad))
                    py = int(round(fcy + math.sin(ang) * rad * 0.72))
                    if 0 <= px < vp_w and 0 <= py < vp_h and fade > BAYER4[py & 3][px & 3] / 16.0:
                        fb[py * vp_w + px] = col
            blit_zip_and_smoke("island", dx, dy)
        elif li == 5:
            for gx, gy in [(68, 194), (86, 204), (104, 196), (122, 206), (130, 196)]:
                blit_spr(props_sheet, 44, 0, 8, 8, gx - ox - dx, gy - oy - dy, lambda c: ramps_mid[c][3])
        elif li == 6:
            dst_x, dst_y = SCREEN_X - ox - dx, SCREEN_Y - oy - dy
            standby_pulse = 0.55 + 0.45 * math.sin(t * 2.4)
            for sy in range(SCREEN_H):
                py = dst_y + sy
                if py < 0 or py >= vp_h:
                    continue
                for sx in range(SCREEN_W):
                    px = dst_x + sx
                    if px < 0 or px >= vp_w:
                        continue
                    if SHOT01_LIVE_CRT:
                        c = game_fb[sy * SCREEN_W + sx]
                        if sx + sy < 10 and (sx + sy) % 3 == 0 and c == 12:
                            c = 21
                    else:
                        # Dark curved CRT glass with subtle sunrise reflection and faint cyan standby glow
                        edge_d = min(sx, SCREEN_W - 1 - sx, sy, SCREEN_H - 1 - sy)
                        c = 0 if edge_d == 0 else (55 if edge_d == 1 else (1 if (sy & 3) == 0 else 54))
                        # Curved diagonal sunrise reflection across upper-left glass
                        diag = sx + sy * 1.15
                        bayer = BAYER4[py & 3][px & 3] / 16.0
                        if 5 <= diag <= 19 and sy < 20 and sx < 24:
                            if is_night:
                                if 8 <= diag <= 13 and bayer < 0.45:
                                    c = 51
                            else:
                                if 8 <= diag <= 12 and (sx + sy) < 16:
                                    c = 18 if bayer < 0.55 else 17
                                elif 14 <= diag <= 18 and bayer < 0.42:
                                    c = 13 if sy > 10 else 17
                        elif 22 <= diag <= 25 and 4 <= sy <= 14 and not is_night and bayer < 0.35:
                            c = 50
                        # Faint cyan standby pip + soft inner halo at bottom-right glass corner
                        sd = math.hypot(sx - (SCREEN_W - 6), sy - (SCREEN_H - 5))
                        if sd <= 1.2:
                            c = 21 if standby_pulse > 0.5 else 12
                        elif sd < 5.0 and (1.0 - sd / 5.0) * standby_pulse > 0.35 + bayer * 0.65:
                            c = 59 if sd > 2.6 else 42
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
    if out_path is not None:
        im.save(out_path, optimize=True)
    return im


def render_viewer_frames_via_node(
    bundle_js: str,
    requests: Sequence[Tuple[str, float] | Tuple[str, float, str] | Tuple[str, float, str, str]],
) -> List[Tuple[int, int, bytes]]:
    """Run docs/design/moy_island_look/index.html's actual JS viewer engine in Node
    and return indexed MOY64 framebuffers for each (framing, t_sec[, tod[, shot]]) request.
    """
    html = (HERE / "index.html").read_text(encoding="utf-8")
    needle = '<script src="layers_bundle.js"></script>'
    idx = html.index(needle) + len(needle)
    s0 = html.index("<script>", idx) + len("<script>")
    s1 = html.index("</script>", s0)
    viewer_js = html[s0:s1]
    subprocess.run(["node", "--check"], input=viewer_js.encode("utf-8"), check=True)

    req_json = json.dumps([
        {
            "framing": r[0],
            "t": r[1],
            "tod": (r[2] if len(r) > 2 else "morning"),
            "shot": (r[3] if len(r) > 3 else "shot01"),
        }
        for r in requests
    ])
    harness = f"""
const makeEl = () => ({{
  style: {{}},
  classList: {{ toggle() {{}}, add() {{}}, remove() {{}} }},
  className: "",
  textContent: "",
  innerHTML: "",
  width: 340,
  height: 200,
  title: "",
  dataset: {{}},
  appendChild() {{}},
  addEventListener() {{}},
  getBoundingClientRect() {{ return {{ left: 0, top: 0, width: 340, height: 200 }}; }},
  getContext(kind) {{
    if (kind === "webgl2") return null;
    return {{
      createImageData(w, h) {{ return {{ data: new Uint8ClampedArray(w * h * 4) }}; }},
      putImageData() {{}},
      fillRect() {{}},
      imageSmoothingEnabled: false,
    }};
  }},
}});
const els = new Map();
globalThis.window = globalThis;
globalThis.location = {{ protocol: "file:", hash: "" }};
globalThis.requestAnimationFrame = () => 0;
globalThis.addEventListener = () => {{}};
globalThis.document = {{
  getElementById(id) {{
    if (!els.has(id)) els.set(id, makeEl());
    return els.get(id);
  }},
  createElement() {{ return makeEl(); }},
  querySelectorAll() {{ return []; }},
}};
{bundle_js}
{viewer_js}
(async () => {{
  await window.MOY_SCENE.ready;
  const reqs = {req_json};
  const metas = [];
  const bufs = [];
  for (const r of reqs) {{
    window.MOY_SCENE.state.framing = r.framing;
    window.MOY_SCENE.state.tod = r.tod || "morning";
    window.MOY_SCENE.state.shot = r.shot || "shot01";
    window.MOY_SCENE.state.lighting = true;
    window.MOY_SCENE.state.mouseX = 0;
    window.MOY_SCENE.state.mouseY = 0;
    window.MOY_SCENE.applyLayout();
    const res = window.MOY_SCENE.renderNow(r.t);
    for (let i = 0; i < res.fb.length; i++) {{
      if (res.fb[i] >= 64) throw new Error("Non-MOY64 index " + res.fb[i] + " at shot=" + r.shot + " t=" + r.t);
    }}
    metas.push({{ w: res.w, h: res.h }});
    bufs.push(Buffer.from(res.fb.slice()));
  }}
  process.stdout.write(Buffer.from(JSON.stringify(metas) + "\\n", "utf8"));
  for (const b of bufs) process.stdout.write(b);
}})().catch((err) => {{ console.error(err); process.exit(1); }});
"""
    proc = subprocess.run(["node"], input=harness.encode("utf-8"), capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"Node viewer playback failed (rc={proc.returncode}):\n{proc.stderr.decode('utf-8', 'replace')}")
    raw = proc.stdout
    nl = raw.index(b"\n")
    metas = json.loads(raw[:nl].decode("utf-8"))
    out: List[Tuple[int, int, bytes]] = []
    off = nl + 1
    for m in metas:
        n = m["w"] * m["h"]
        out.append((m["w"], m["h"], raw[off : off + n]))
        off += n
    assert off == len(raw), f"Expected {off} bytes from viewer, got {len(raw)}"
    return out


def fb_to_rgb_image(fb: bytes, w: int, h: int) -> Image.Image:
    rgb = bytearray(w * h * 3)
    for i, idx in enumerate(fb):
        r, g, b_col = MOY64_RGB[idx & 63]
        rgb[i * 3] = r
        rgb[i * 3 + 1] = g
        rgb[i * 3 + 2] = b_col
    return Image.frombytes("RGB", (w, h), bytes(rgb))


def render_zip_route_contact_sheet(
    zip_sheet: PixelBuf,
    bundle_js: str,
    out_path: pathlib.Path,
) -> None:
    """Render a side-by-side contact sheet of Zip's sprite strip and every stage along the Shot 01 route
    directly from index.html's live JS viewer playback (Desk 340x200 with 3x Zip inset crops + T-Deck 320x240).
    """
    def load_font(sz: int, bold: bool = False):
        cands = (
            ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"]
            if bold else ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"]
        )
        for p in cands:
            if pathlib.Path(p).exists():
                return ImageFont.truetype(p, sz)
        return ImageFont.load_default()

    f_title = load_font(20, bold=True)
    f_head = load_font(12, bold=True)
    f_body = load_font(11, bold=False)

    # 16 route frames covering every leg, facing flip, behind-hill vanish, hidden beat, crest rise, path run, skid, arrival
    desk_samples = [
        (0.04,  0.75 + 0.04  * 2.25, "01 Maze top (far L)"),
        (0.21,  0.75 + 0.21  * 2.25, "02 Maze low (far R)"),
        (0.27,  0.75 + 0.27  * 2.25, "03 Maze arch (far L)"),
        (0.34,  0.75 + 0.34  * 2.25, "04 Trail east (far R)"),
        (0.44,  0.75 + 0.44  * 2.25, "05 Trail west (far L)"),
        (0.54,  0.75 + 0.54  * 2.25, "06 Gatehouse (far L)"),
        (0.63,  0.75 + 0.63  * 2.25, "07 Bridge E (far L)"),
        (0.68,  0.75 + 0.68  * 2.25, "08 Bridge W (far L)"),
        (0.735, 0.75 + 0.735 * 2.25, "09 Ducking behind hill"),
        (0.765, 0.75 + 0.765 * 2.25, "10 Vanished behind hill"),
        (0.835, 0.75 + 0.835 * 2.25, "11 Hidden start of rise"),
        (0.860, 0.75 + 0.860 * 2.25, "12 Crest rise (near)"),
        (0.878, 0.75 + 0.878 * 2.25, "13 Crest apex (behind)"),
        (0.920, 0.75 + 0.920 * 2.25, "14 Path sprint (near)"),
        (0.975, 0.75 + 0.975 * 2.25, "15 Brake skid (near)"),
        (1.000, 3.18,                "16 Arrived bounce (near)"),
    ]
    tdeck_samples = [
        (0.21,  0.75 + 0.21  * 2.25, "T-Deck 320x240: Maze (far R)"),
        (0.665, 0.75 + 0.665 * 2.25, "T-Deck 320x240: Bridge (far L)"),
        (0.860, 0.75 + 0.860 * 2.25, "T-Deck 320x240: Hill rise (near)"),
        (0.980, 0.75 + 0.980 * 2.25, "T-Deck 320x240: Terrace skid (near)"),
    ]

    reqs = [("desk", t_play) for _, t_play, _ in desk_samples] + [("tdeck", t_play) for _, t_play, _ in tdeck_samples]
    rendered = render_viewer_frames_via_node(bundle_js, reqs)
    desk_imgs = [fb_to_rgb_image(fb, w, h) for w, h, fb in rendered[: len(desk_samples)]]
    tdeck_imgs = [fb_to_rgb_image(fb, w, h) for w, h, fb in rendered[len(desk_samples) :]]

    pad = 16
    gap = 12
    cols = 4
    cw = 340 + 102
    ch = 200 + 24
    strip_h = 162
    tdeck_h = 240 + 26
    sheet_w = pad * 2 + cols * cw + (cols - 1) * gap
    sheet_h = pad * 2 + 54 + strip_h + gap + 4 * ch + 3 * gap + 28 + tdeck_h
    sheet = Image.new("RGB", (sheet_w, sheet_h), (18, 20, 28))
    draw = ImageDraw.Draw(sheet)

    draw.text(
        (pad, pad),
        "Moy Island Shot 01 — Zip Single-Design Route Contact Sheet (Viewer Playback: index.html)",
        fill=(255, 241, 232), font=f_title,
    )
    draw.text(
        (pad, pad + 26),
        "Rendered directly from index.html JS playback (0 non-MOY64 pixels): 6 slots in zip_sheet.png, 2 sizes (far ~8x8 & near full), Castle Hill hides the switch.",
        fill=(152, 162, 189), font=f_body,
    )

    # Row 0: Sprite sheet strip at 4x (6 slots + mirrored far_run_a)
    sy0 = pad + 54
    draw.rectangle([pad, sy0, sheet_w - pad, sy0 + strip_h], fill=(28, 32, 44), outline=(65, 72, 92), width=1)
    strip_items = [
        (0, False, "0: far_run_a (L)"),
        (0, True,  "0m: far_run_a (R)"),
        (1, False, "1: far_run_b (L)"),
        (2, False, "2: near_run_a (L)"),
        (3, False, "3: near_run_b (L)"),
        (4, False, "4: near_skid (L)"),
        (5, False, "5: near_arrived (L)"),
    ]
    cell_sw = (sheet_w - pad * 2 - 20) // len(strip_items)
    for idx, (slot, flip_x, label) in enumerate(strip_items):
        slot_img = Image.new("RGB", (32, 32), (44, 52, 68))
        px_out = slot_img.load()
        sx0 = slot * 32
        for y in range(32):
            for x in range(32):
                src_x = (32 - x) if flip_x else x
                if src_x < 0 or src_x >= 32:
                    continue
                c = zip_sheet.px[y * zip_sheet.w + (sx0 + src_x)]
                if c != TRANSP:
                    px_out[x, y] = MOY64_RGB[c & 63]
        zoom = slot_img.resize((128, 128), Image.NEAREST)
        bx = pad + 10 + idx * cell_sw + (cell_sw - 128) // 2
        sheet.paste(zoom, (bx, sy0 + 8))
        draw.rectangle([bx - 1, sy0 + 7, bx + 128, sy0 + 136], outline=(82, 90, 112), width=1)
        draw.text((bx, sy0 + 140), label, fill=(255, 236, 39), font=f_body)

    # Rows 1..4: 16 Desk frames from viewer playback + 3x zoomed crop around Zip
    gy0 = sy0 + strip_h + gap
    for i, ((u_val, t_play, label), im) in enumerate(zip(desk_samples, desk_imgs)):
        r, c = i // cols, i % cols
        x0 = pad + c * (cw + gap)
        y0 = gy0 + r * (ch + gap)
        draw.rectangle([x0, y0, x0 + cw, y0 + ch], fill=(24, 28, 38), outline=(65, 72, 92), width=1)
        sheet.paste(im, (x0 + 1, y0 + 1))

        zx, zy, zdir, zplane, zsize = eval_zip_route(u_val)
        sway_x = math.sin(t_play * 0.42) * 5.0
        sway_y = math.cos(t_play * 0.31) * 1.4
        pxf, pyf = (0.52, 0.22) if zplane == "island" else (0.88, 0.34)
        scx = int(round(zx)) - 22 - int(round(sway_x * pxf))
        scy = int(round(zy)) - 10 - 20 - int(round(sway_y * pyf))
        if zplane == "hidden":
            scx, scy = 154 - 22, 174 - 20
        cx0 = max(0, min(340 - 34, scx - 17))
        cy0 = max(0, min(200 - 34, scy - 17))
        crop = im.crop((cx0, cy0, cx0 + 34, cy0 + 34)).resize((100, 100), Image.NEAREST)
        sheet.paste(crop, (x0 + 341, y0 + 1))
        draw.rectangle([x0 + 341, y0 + 1, x0 + 441, y0 + 101], outline=(255, 236, 39), width=1)
        draw.text((x0 + 344, y0 + 108), f"u={u_val:.3f}", fill=(255, 241, 232), font=f_body)
        draw.text((x0 + 344, y0 + 124), f"t={t_play:.2f}s", fill=(180, 190, 210), font=f_body)
        draw.text((x0 + 344, y0 + 140), f"sz={zsize}", fill=(120, 230, 160), font=f_body)
        draw.text((x0 + 344, y0 + 156), f"pl={zplane}", fill=(120, 200, 255), font=f_body)
        draw.text((x0 + 344, y0 + 172), f"dir={zdir:+d}", fill=(255, 170, 120), font=f_body)
        draw.text((x0 + 6, y0 + 205), f"{label}", fill=(255, 236, 39), font=f_head)

    # Bottom row: 4 T-Deck 320x240 native frames from viewer playback
    ty0 = gy0 + 4 * ch + 3 * gap + 8
    draw.text((pad, ty0), "T-Deck Framing Check (320x240 1x native rendered directly from index.html viewer):", fill=(255, 241, 232), font=f_head)
    ty1 = ty0 + 20
    t_gap = (sheet_w - pad * 2 - 4 * 322) // 3
    for i, ((u_val, t_play, label), im_td) in enumerate(zip(tdeck_samples, tdeck_imgs)):
        x0 = pad + i * (322 + t_gap)
        draw.rectangle([x0, ty1, x0 + 322, ty1 + 264], fill=(24, 28, 38), outline=(65, 72, 92), width=1)
        sheet.paste(im_td, (x0 + 1, ty1 + 1))
        draw.text((x0 + 6, ty1 + 245), f"{label} (t={t_play:.2f}s)", fill=(255, 236, 39), font=f_body)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, optimize=True)
    print(f"Wrote viewer-playback Zip route contact sheet: {out_path} ({sheet_w}x{sheet_h}, 0 non-MOY64 pixels)")


def render_cloth_sheet(
    moy_sheet: PixelBuf,
    tod_ramps: Dict[str, List[List[int]]],
    desk_path: pathlib.Path,
    tdeck_path: pathlib.Path,
    out_path: pathlib.Path,
) -> None:
    """Render a compact 1x and 3x inspection sheet of Moy's soft white-and-lavender checkered cloth:
    standalone poses (hand, hand_rub, shoulder), all 6 moy_sheet frames + morning shoulder preview,
    and Desk 3x + T-Deck 1x native framing crops.
    """
    def load_font(sz: int, bold: bool = False):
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

    def render_buf(buf: PixelBuf, bg: Tuple[int, int, int], ramps: List[List[int]] | None) -> Image.Image:
        im = Image.new("RGB", (buf.w, buf.h), bg)
        px = im.load()
        for y in range(buf.h):
            for x in range(buf.w):
                c = buf.get(x, y)
                if c == TRANSP:
                    continue
                if ramps is not None and c != 7 and buf.lt is not None:
                    c = ramps[c][buf.get_light(x, y)]
                px[x, y] = MOY64_RGB[c & 63]
        return im

    def standalone_cloth(pose: str) -> PixelBuf:
        b = PixelBuf(16, 18, fill=TRANSP, with_light=True)
        draw_checkered_cloth(b, 3, 2, pose=pose, outline_over=False)
        b.outline(CLOTH_PAL["outline"], inside=False)
        return b

    def slice_moy_slot(slot: int) -> PixelBuf:
        b = PixelBuf(32, 32, fill=TRANSP, with_light=True)
        sx0 = slot * 32
        assert moy_sheet.lt is not None
        for y in range(32):
            for x in range(32):
                si = y * moy_sheet.w + (sx0 + x)
                c = moy_sheet.px[si]
                if c != TRANSP:
                    b.set(x, y, c, moy_sheet.lt[si])
        return b

    pad = 14
    sheet_w = 880
    sheet_h = 656
    sheet = Image.new("RGB", (sheet_w, sheet_h), (20, 24, 34))
    draw = ImageDraw.Draw(sheet)

    draw.text(
        (pad, pad),
        "Moy Island Shot 01 — Soft Checkered Cloth Sheet (1x & 3x, 100% MOY64)",
        fill=(255, 241, 232), font=f_title,
    )
    draw.text(
        (pad, pad + 22),
        "One canonical draw_checkered_cloth() in build_assets.py: bunched in hand while polishing, draped with weight over shoulder.",
        fill=(152, 162, 189), font=f_body,
    )

    # Row 1: Standalone cloth poses at 1x and 3x (Morning lit + Night lit for shoulder)
    y1 = pad + 44
    draw.rectangle([pad, y1, sheet_w - pad, y1 + 106], fill=(28, 32, 44), outline=(65, 72, 92), width=1)
    draw.text((pad + 10, y1 + 6), "Standalone Cloth (1x & 3x):", fill=(255, 236, 39), font=f_head)
    standalone_items = [
        ("hand (bunched, morning)",  "hand",     tod_ramps["morning"], (42, 48, 62)),
        ("hand_rub (wipe, morning)", "hand_rub", tod_ramps["morning"], (42, 48, 62)),
        ("shoulder (weight, morn)",  "shoulder", tod_ramps["morning"], (42, 48, 62)),
        ("shoulder (weight, night)", "shoulder", tod_ramps["night"],   (22, 34, 52)),
    ]
    cw1 = (sheet_w - pad * 2 - 20) // len(standalone_items)
    for i, (label, pose, ramps, bg) in enumerate(standalone_items):
        bx = pad + 10 + i * cw1
        sc = standalone_cloth(pose)
        im1 = render_buf(sc, bg, ramps)
        im3 = im1.resize((sc.w * 3, sc.h * 3), Image.NEAREST)
        sheet.paste(im1, (bx + 6, y1 + 30))
        draw.rectangle([bx + 5, y1 + 29, bx + 6 + sc.w, y1 + 30 + sc.h], outline=(82, 90, 112), width=1)
        draw.text((bx + 6, y1 + 52), "1x", fill=(160, 170, 192), font=f_body)
        sheet.paste(im3, (bx + 36, y1 + 26))
        draw.rectangle([bx + 35, y1 + 25, bx + 36 + sc.w * 3, y1 + 26 + sc.h * 3], outline=(82, 90, 112), width=1)
        draw.text((bx + 92, y1 + 48), "3x", fill=(160, 170, 192), font=f_body)
        draw.text((bx + 4, y1 + 86), label, fill=(220, 228, 245), font=f_body)

    # Row 2: Moy frames on sunlit terrace grass (and moonlit night) at 1x & 3x
    y2 = y1 + 116
    draw.rectangle([pad, y2, sheet_w - pad, y2 + 168], fill=(28, 32, 44), outline=(65, 72, 92), width=1)
    draw.text((pad + 10, y2 + 6), "Moy + Cloth Frames (moy_sheet.png at 1x & 3x):", fill=(255, 236, 39), font=f_head)
    moy_items = [
        ("0: idle polish", 0, tod_ramps["morning"], (105, 195, 52)),
        ("2: polish rub",  2, tod_ramps["morning"], (105, 195, 52)),
        ("3: cheer",       3, tod_ramps["morning"], (105, 195, 52)),
        ("5: glance (TD)", 5, tod_ramps["morning"], (105, 195, 52)),
        ("4: shldr (day)", 4, tod_ramps["morning"], (105, 195, 52)),
        ("4: shldr (nit)", 4, tod_ramps["night"],   (28, 52, 74)),
    ]
    cw2 = (sheet_w - pad * 2 - 20) // len(moy_items)
    for i, (label, slot, ramps, bg) in enumerate(moy_items):
        bx = pad + 10 + i * cw2
        mb = slice_moy_slot(slot)
        im1 = render_buf(mb, bg, ramps)
        im3 = im1.resize((96, 96), Image.NEAREST)
        sheet.paste(im1, (bx, y2 + 26))
        draw.rectangle([bx - 1, y2 + 25, bx + 32, y2 + 58], outline=(82, 90, 112), width=1)
        draw.text((bx + 38, y2 + 34), "1x", fill=(160, 170, 192), font=f_body)
        sheet.paste(im3, (bx, y2 + 64))
        draw.rectangle([bx - 1, y2 + 63, bx + 96, y2 + 160], outline=(82, 90, 112), width=1)
        draw.text((bx + 100, y2 + 104), "3x", fill=(160, 170, 192), font=f_body)
        draw.text((bx + 38, y2 + 20), label, fill=(220, 228, 245), font=f_body)

    # Row 3: In-scene verification from actual regenerated Desk (3x) and T-Deck (1x native) screenshots!
    y3 = y2 + 178
    draw.rectangle([pad, y3, sheet_w - pad, sheet_h - pad], fill=(28, 32, 44), outline=(65, 72, 92), width=1)
    draw.text((pad + 10, y3 + 6), "In-Scene Framing Check (Desk 3x crop + T-Deck 320x240 1x native & 3x terrace crop):", fill=(255, 236, 39), font=f_head)

    desk_im = Image.open(desk_path)
    tdeck_im = Image.open(tdeck_path)
    # Desk is 1020x600 (3x of 340x200 with ox=22, oy=20); Moy is at (82, 132) -> 3x (246, 396)
    desk_crop = desk_im.crop((180, 354, 414, 558))  # 234x204 at exact 3x Desk scale!
    sheet.paste(desk_crop, (pad + 10, y3 + 28))
    draw.rectangle([pad + 9, y3 + 27, pad + 10 + desk_crop.width, y3 + 28 + desk_crop.height], outline=(82, 90, 112), width=1)
    draw.text((pad + 10, y3 + 238), "Desk 3x (Game Machine + Moy + cloth)", fill=(220, 228, 245), font=f_body)

    # Full T-Deck 320x240 1x native framing check!
    td_x = pad + 260
    sheet.paste(tdeck_im, (td_x, y3 + 28))
    draw.rectangle([td_x - 1, y3 + 27, td_x + 320, y3 + 268], outline=(255, 236, 39), width=1)
    draw.text((td_x, y3 + 274), "T-Deck 320x240 (1x native framing)", fill=(255, 236, 39), font=f_body)

    # T-Deck 3x zoomed crop around Moy + cloth + arriving Zip (ox=32, oy=0 -> Moy at x=72, y=152)
    td_crop = tdeck_im.crop((54, 140, 134, 208)).resize((240, 204), Image.NEAREST)
    tc_x = td_x + 336
    sheet.paste(td_crop, (tc_x, y3 + 28))
    draw.rectangle([tc_x - 1, y3 + 27, tc_x + 240, y3 + 232], outline=(82, 90, 112), width=1)
    draw.text((tc_x, y3 + 238), "T-Deck 3x crop (Moy + cloth + Zip)", fill=(220, 228, 245), font=f_body)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, optimize=True)
    print(f"Wrote cloth sheet: {out_path} ({sheet_w}x{sheet_h})")


def render_mute_sheet(
    layer_stack: Sequence[Tuple[PixelBuf, float, float, bool]],
    moy_sheet: PixelBuf,
    zip_sheet: PixelBuf,
    props_sheet: PixelBuf,
    game_lvl6: bytearray,
    game_lvl2: bytearray,
    plane_tod_ramps: Dict[str, Dict[str, List[List[int]]]],
    sky_tod: Dict[str, List[int]],
    sea_tod: Dict[str, List[int]],
    ray_tod: Dict[str, List[int]],
    tints: Dict[str, List[int]],
    bundle_js: str,
    out_path: pathlib.Path,
) -> None:
    """Render a side-by-side Before/After atmospheric-muting sheet (Desk + T-Deck) plus Day/Evening/Night
    viewer-playback checks (100% MOY64).
    """
    def load_font(sz: int, bold: bool = False):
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

    # Reconstruct exact pre-muting ("before") palettes using unmuted focus ramps + identity morning sky/sea
    unmuted_ramps = {
        "focus": plane_tod_ramps["focus"],
        "mid": plane_tod_ramps["focus"],
        "far": plane_tod_ramps["focus"],
    }
    id_lut = list(range(64))
    unmuted_sky = {
        "morning": id_lut,
        "day": _make_lut({1: 42, 61: 42, 51: 12, 13: 12, 17: 12, 37: 21, 9: 21, 15: 27, 18: 48, 10: 7}),
        "evening": sky_tod["evening"],
        "night": _make_lut({
            1: 1, 61: 1, 51: 1, 13: 1, 17: 60, 37: 60, 9: 60, 15: 59, 18: 59, 10: 42, 12: 60, 42: 1, 21: 59, 27: 42, 7: 48,
        }),
    }
    unmuted_ray = {
        "morning": _make_lut({1: 61, 61: 13, 51: 13, 13: 17, 17: 37, 37: 9, 9: 15, 15: 18, 18: 10, 10: 7, 12: 21, 42: 12}),
        "day": _make_lut({1: 61, 61: 13, 51: 13, 13: 17, 17: 37, 37: 9, 9: 15, 15: 18, 18: 10, 10: 7, 12: 21, 42: 12}),
        "evening": ray_tod["evening"],
        "night": _make_lut({1: 60, 60: 59, 59: 42, 42: 21, 54: 51, 51: 50}),
    }

    before_desk = render_scene_screenshot(
        layer_stack, moy_sheet, zip_sheet, props_sheet, game_lvl6,
        unmuted_ramps, unmuted_sky, unmuted_sky, unmuted_ray, tints,
        340, 200, 22, 20, 1, None, tod="morning", t=0.0, zip_u=0.665,
    )
    after_desk = render_scene_screenshot(
        layer_stack, moy_sheet, zip_sheet, props_sheet, game_lvl6,
        plane_tod_ramps, sky_tod, sea_tod, ray_tod, tints,
        340, 200, 22, 20, 1, None, tod="morning", t=0.0, zip_u=0.665,
    )
    before_tdeck = render_scene_screenshot(
        layer_stack, moy_sheet, zip_sheet, props_sheet, game_lvl2,
        unmuted_ramps, unmuted_sky, unmuted_sky, unmuted_ray, tints,
        320, 240, 32, 0, 1, None, tod="morning", t=0.0, zip_u=0.98,
    )
    after_tdeck = render_scene_screenshot(
        layer_stack, moy_sheet, zip_sheet, props_sheet, game_lvl2,
        plane_tod_ramps, sky_tod, sea_tod, ray_tod, tints,
        320, 240, 32, 0, 1, None, tod="morning", t=0.0, zip_u=0.98,
    )
    before_night = render_scene_screenshot(
        layer_stack, moy_sheet, zip_sheet, props_sheet, game_lvl6,
        unmuted_ramps, unmuted_sky, unmuted_sky, unmuted_ray, tints,
        340, 200, 22, 20, 1, None, tod="night", t=0.0, zip_u=0.665,
    )

    # Render Day, Evening, Night (Desk + T-Deck) directly from live index.html JS viewer to verify full parity!
    viewer_reqs = [
        ("desk",  2.25, "day"),
        ("desk",  2.25, "evening"),
        ("desk",  0.00, "night"),
        ("tdeck", 0.00, "night"),
    ]
    vframes = [fb_to_rgb_image(fb, w, h) for w, h, fb in render_viewer_frames_via_node(bundle_js, viewer_reqs)]
    after_day, after_eve, after_night_desk, after_night_tdeck = vframes

    pad = 14
    gap = 14
    # 2 columns of 340px (at 1x for T-Deck/ToD + 2x Desk top? Keep crisp 2-column 736px layout with 2x Desk header?
    # Better: 2 columns x 340px = crisp compact sheet where every pixel is 1:1 native, plus 2x Desk morning comparison!)
    col_w = 680
    sheet_w = pad * 2 + col_w * 2 + gap
    # Row 1: Desk Morning 2x Before | After (680x400 each!)
    # Row 2: T-Deck 320x240 1x Before | After + Night Before | After (all 4 in one clean row!)
    # Row 3: Live viewer ToD check: Day (Desk) | Evening (Desk) | Night (Desk) | Night (T-Deck)
    y_r1 = pad + 44
    h_r1 = 400 + 26
    y_r2 = y_r1 + h_r1 + gap
    h_r2 = 240 + 28
    y_r3 = y_r2 + h_r2 + gap
    h_r3 = 200 + 26
    sheet_h = y_r3 + h_r3 + pad

    sheet = Image.new("RGB", (sheet_w, sheet_h), (20, 24, 34))
    draw = ImageDraw.Draw(sheet)

    draw.text(
        (pad, pad),
        "Moy Island Shot 01 — Atmospheric Depth Muting Before / After (100% MOY64, 0 added colours)",
        fill=(255, 241, 232), font=f_title,
    )
    draw.text(
        (pad, pad + 22),
        "Far planes (sky/rays/sea/Paint Peak): most muted, lighter & cooler | Mid planes (5 zones, Castle Hill): moderate step down | Focus (Moy, cloth, Zip, CRT, 5 gems, A): full saturation.",
        fill=(152, 162, 189), font=f_body,
    )

    # Row 1: Desk Morning Before vs After at 2x (680x400 each)
    for i, (lbl, im) in enumerate([
        ("BEFORE — Desk 340x200 (2x) · Morning Sunrise (unmuted)", before_desk),
        ("AFTER — Desk 340x200 (2x) · Morning Sunrise (depth-muted, focus vivid)", after_desk),
    ]):
        x0 = pad + i * (col_w + gap)
        draw.rectangle([x0 - 1, y_r1 - 1, x0 + 680, y_r1 + 422], fill=(28, 32, 44), outline=(65, 72, 92), width=1)
        sheet.paste(im.resize((680, 400), Image.NEAREST), (x0, y_r1))
        draw.text((x0 + 6, y_r1 + 404), lbl, fill=(255, 236, 39) if i == 1 else (200, 210, 228), font=f_head)

    # Row 2: T-Deck 320x240 (1x native) Before vs After + Night Before vs After (Desk 340x200)
    r2_items = [
        ("BEFORE — T-Deck 320x240 (1x)", before_tdeck, 320, 240, False),
        ("AFTER — T-Deck 320x240 (1x)",  after_tdeck,  320, 240, True),
        ("AFTER — T-Deck NIGHT (1x, JS viewer)", after_night_tdeck, 320, 240, True),
        ("BEFORE — Desk NIGHT (340x200)", before_night, 340, 200, False),
    ]
    rx = pad
    for lbl, im, iw, ih, hi in r2_items:
        draw.rectangle([rx - 1, y_r2 - 1, rx + iw, y_r2 + 266], fill=(28, 32, 44), outline=(255, 236, 39) if hi else (65, 72, 92), width=1)
        sheet.paste(im, (rx, y_r2 + (240 - ih) // 2))
        draw.text((rx + 6, y_r2 + 245), lbl, fill=(255, 236, 39) if hi else (200, 210, 228), font=f_head)
        rx += iw + 24

    # Row 3: All 4 Hub Time-of-Day steps AFTER (Morning / Day / Evening / Night Desk 340x200 via JS viewer)
    r3_items = [
        ("AFTER — Morning (Desk 1x)", after_desk),
        ("AFTER — Day (Desk 1x, JS viewer)", after_day),
        ("AFTER — Evening (Desk 1x, JS viewer)", after_eve),
        ("AFTER — Night (Desk 1x, JS viewer)", after_night_desk),
    ]
    r3_gap = (sheet_w - pad * 2 - 4 * 340) // 3
    for i, (lbl, im) in enumerate(r3_items):
        x0 = pad + i * (340 + r3_gap)
        draw.rectangle([x0 - 1, y_r3 - 1, x0 + 340, y_r3 + 224], fill=(28, 32, 44), outline=(65, 72, 92), width=1)
        sheet.paste(im, (x0, y_r3))
        draw.text((x0 + 6, y_r3 + 205), lbl, fill=(255, 236, 39), font=f_body)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, optimize=True)
    print(f"Wrote atmospheric muting sheet: {out_path} ({sheet_w}x{sheet_h}, 0 non-MOY64 pixels)")


def _load_git_png(rev: str, rel_path: str) -> Image.Image:
    """Load a PNG image straight from a git commit without modifying the working tree."""
    import io
    raw = subprocess.check_output(["git", "show", f"{rev}:{rel_path}"], cwd=str(REPO))
    return Image.open(io.BytesIO(raw)).convert("RGB")


def render_grade_target_sheet(bundle_js: str, out_path: pathlib.Path) -> None:
    """Render a BEFORE / NOW / TARGET colour-grade comparison sheet (Desk, T-Deck, Night, Power-Out)."""
    try:
        f_title = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 14)
        f_head = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 11)
        f_body = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 10)
    except Exception:
        f_title = f_head = f_body = ImageFont.load_default()

    # Load BEFORE (original strong colours, 55c574b25) and NOW (2026-12-04 over-mute, 21f41bcba)
    bef_desk = _load_git_png("55c574b25", "docs/design/moy_island_look/screenshot_desk.png").resize((340, 200), Image.NEAREST)
    now_desk = _load_git_png("21f41bcba", "docs/design/moy_island_look/screenshot_desk.png").resize((340, 200), Image.NEAREST)
    tgt_desk = Image.open(HERE / "screenshot_desk.png").convert("RGB").resize((340, 200), Image.NEAREST)

    bef_td = _load_git_png("55c574b25", "docs/design/moy_island_look/screenshot_tdeck.png")
    now_td = _load_git_png("21f41bcba", "docs/design/moy_island_look/screenshot_tdeck.png")
    tgt_td = Image.open(HERE / "screenshot_tdeck.png").convert("RGB")

    now_po = _load_git_png("21f41bcba", "docs/design/moy_island_look/screenshot_shot07_desk.png").resize((340, 200), Image.NEAREST)
    tgt_po = Image.open(HERE / "screenshot_shot07_desk.png").convert("RGB").resize((340, 200), Image.NEAREST)

    vframes = [
        fb_to_rgb_image(fb, w, h)
        for w, h, fb in render_viewer_frames_via_node(
            bundle_js, [("desk", 0.0, "night"), ("desk", 2.25, "day"), ("desk", 2.25, "evening")]
        )
    ]
    tgt_night, tgt_day, tgt_eve = vframes

    pad, gap = 14, 14
    col_w = 340
    sheet_w = pad * 2 + col_w * 3 + gap * 2
    y1 = pad + 42
    y2 = y1 + 224 + gap
    y3 = y2 + 264 + gap
    sheet_h = y3 + 224 + pad

    sheet = Image.new("RGB", (sheet_w, sheet_h), (20, 24, 34))
    draw = ImageDraw.Draw(sheet)
    draw.text(
        (pad, pad),
        "Moy Island Colour Grade — BEFORE (strong) / NOW (over-muted) / TARGET (halfway + cool slate-lavender power-out)",
        fill=(255, 241, 232), font=f_title,
    )
    draw.text(
        (pad, pad + 21),
        "100% MOY64, 0 added colours · Mid neon dropped 1 step earthy (no pastel mint) · Far keeps sea 12/42, Peak 9/14/12 lit, sky 9/37 near sun · Power-out cool slate-lavender.",
        fill=(152, 162, 189), font=f_body,
    )

    for i, (lbl, im, hi) in enumerate([
        ("BEFORE (55c574b25) — Desk 340x200", bef_desk, False),
        ("NOW (21f41bcba) — Desk 340x200 (over-muted)", now_desk, False),
        ("TARGET — Desk 340x200 (halfway)", tgt_desk, True),
    ]):
        x0 = pad + i * (col_w + gap)
        draw.rectangle([x0 - 1, y1 - 1, x0 + 340, y1 + 222], fill=(28, 32, 44), outline=(255, 236, 39) if hi else (65, 72, 92))
        sheet.paste(im, (x0, y1))
        draw.text((x0 + 6, y1 + 204), lbl, fill=(255, 236, 39) if hi else (200, 210, 228), font=f_head)

    for i, (lbl, im, hi) in enumerate([
        ("BEFORE — T-Deck 320x240 (1x)", bef_td, False),
        ("NOW — T-Deck 320x240 (1x)", now_td, False),
        ("TARGET — T-Deck 320x240 (1x)", tgt_td, True),
    ]):
        x0 = pad + i * (col_w + gap) + 10
        draw.rectangle([x0 - 1, y2 - 1, x0 + 320, y2 + 262], fill=(28, 32, 44), outline=(255, 236, 39) if hi else (65, 72, 92))
        sheet.paste(im, (x0, y2))
        draw.text((x0 + 6, y2 + 244), lbl, fill=(255, 236, 39) if hi else (200, 210, 228), font=f_head)

    for i, (lbl, im, hi) in enumerate([
        ("NOW Power-Out (grey-brown 5/34/53)", now_po, False),
        ("TARGET Power-Out (cool slate-lavender 13/50/22)", tgt_po, True),
        ("TARGET Night (ToD check · Desk 1x)", tgt_night, True),
    ]):
        x0 = pad + i * (col_w + gap)
        draw.rectangle([x0 - 1, y3 - 1, x0 + 340, y3 + 222], fill=(28, 32, 44), outline=(255, 236, 39) if hi else (65, 72, 92))
        sheet.paste(im, (x0, y3))
        draw.text((x0 + 6, y3 + 204), lbl, fill=(255, 236, 39) if hi else (200, 210, 228), font=f_head)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, optimize=True)
    print(f"Wrote BEFORE/NOW/TARGET colour grade sheet: {out_path} ({sheet_w}x{sheet_h})")


CHARACTERS_DIR = HERE.parent / "moy_island_characters" / "pixel"


def install_character_library() -> dict:
    """Copy the pixel character library's sheets (docs/design/moy_island_characters/pixel_rig.py) into
    layers/ as char_<name>_<size>.png, byte for byte, and return sheets.json's characters with each
    entry's file renamed to its layers/ name. The film draws every character from these sheets."""
    doc = json.loads((CHARACTERS_DIR / "sheets.json").read_text(encoding="utf-8"))
    for old in LAYERS_DIR.glob("char_*.png"):
        old.unlink()
    chars = {}
    for name, sizes in doc["characters"].items():
        chars[name] = {}
        for size, entry in sizes.items():
            dst = f"char_{name}_{size}.png"
            (LAYERS_DIR / dst).write_bytes((CHARACTERS_DIR / entry["file"]).read_bytes())
            chars[name][size] = {**entry, "file": dst}
    return {"fps": doc["fps"], "characters": chars}


def build_standalone_html(bundle_js: str) -> None:
    """Inline layers_bundle.js into index.html to produce a self-contained single-file viewer."""
    index_path = HERE / "index.html"
    if not index_path.exists():
        return
    html = index_path.read_text(encoding="utf-8")
    needle = '<script src="layers_bundle.js"></script>'
    if needle not in html:
        raise RuntimeError(f"Expected {needle!r} in {index_path}")
    safe_js = bundle_js.replace("</script>", "<\\/script>")
    standalone = html.replace(needle, f"<script>\n{safe_js}</script>", 1)
    (HERE / "shotA_standalone.html").write_text(standalone, encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Build Moy Island Shot 01 indexed MOY64 assets.")
    parser.add_argument(
        "--contact-sheet",
        type=pathlib.Path,
        default=None,
        help="Optional output path for a Zip route contact sheet PNG (Desk + T-Deck + sprite strip).",
    )
    parser.add_argument(
        "--cloth-sheet",
        type=pathlib.Path,
        default=None,
        help="Optional output path for a 1x/3x Moy checkered cloth inspection sheet PNG.",
    )
    parser.add_argument(
        "--mute-sheet",
        type=pathlib.Path,
        default=None,
        help="Optional output path for a Before/After atmospheric-muting comparison sheet PNG.",
    )
    parser.add_argument(
        "--shots-sheet",
        type=pathlib.Path,
        default=None,
        help="Optional output path for the multi-shot cold-open contact sheet PNG.",
    )
    parser.add_argument(
        "--grade-sheet",
        type=pathlib.Path,
        default=None,
        help="Optional output path for the BEFORE/NOW/TARGET colour grade comparison sheet PNG.",
    )
    args = parser.parse_args(argv)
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
    zip_sheet = make_zip_sheet()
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
    save_indexed_png(LAYERS_DIR / "zip_sheet.png", zip_sheet, is_light=False)
    save_indexed_png(LAYERS_DIR / "zip_sheet_light.png", zip_sheet, is_light=True)
    save_indexed_png(LAYERS_DIR / "moys_jump_tiles.png", moys_sheet, is_light=False)
    save_indexed_png(LAYERS_DIR / "props_sheet.png", props_sheet, is_light=False)

    # Build cold-open shots 02+ layers reusing build_assets primitives and Shot 01 assets
    import sys as _sys
    if str(HERE) not in _sys.path:
        _sys.path.insert(0, str(HERE))
    import shots_builder
    extra_shots_meta = shots_builder.build_all_extra_shots(LAYERS_DIR)
    char_library = install_character_library()

    # Four coarse hub Time-of-Day steps + per-depth-plane atmospheric muting (owner decisions 2026-12-03 & 2026-12-04):
    # Pure MOY64 palette remaps/ramps across focus (full sat), mid (moderate step down), and far (most muted, lighter/cooler).
    plane_tod_ramps, sky_tod, sea_tod, ray_tod = build_depth_tod_palettes()
    tod_ramps = plane_tod_ramps["focus"]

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
            "aButton": [A_BTN_X, A_BTN_Y],
            "theatreSound": [THEATRE_SOUND_X, THEATRE_SOUND_Y],
            "gems": GEM_SPECS,
            "zipRoute": ZIP_ROUTE,
            "zipSmoke": ZIP_SMOKE_PUFFS,
        },
        "shots": extra_shots_meta,
        "chars": char_library,
        "moy64": MOY64_RGB,
        "todRamps": tod_ramps,
        "planeRamps": plane_tod_ramps,
        "skyTod": sky_tod,
        "seaTod": sea_tod,
        "rayTod": ray_tod,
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
    # Desk screenshot: tiny 8x8 Zip sprinting across the Brick Valley bridge with sneaker smoke tracing Maze Meadow -> Brick Valley -> Bridge!
    render_scene_screenshot(
        layer_stack, moy_sheet, zip_sheet, props_sheet, game_lvl6,
        plane_tod_ramps, sky_tod, sea_tod, ray_tod, tints, 340, 200, 22, 20, 3, HERE / "screenshot_desk.png",
        tod="morning", t=0.0, zip_u=0.665,
    )
    # T-Deck screenshot: full-size Zip braking-skidding onto the grassy terrace right beside Moy after emerging from behind Castle Hill!
    render_scene_screenshot(
        layer_stack, moy_sheet, zip_sheet, props_sheet, game_lvl2,
        plane_tod_ramps, sky_tod, sea_tod, ray_tod, tints, 320, 240, 32, 0, 1, HERE / "screenshot_tdeck.png",
        tod="morning", t=0.0, zip_u=0.98,
    )
    shots_builder.render_extra_shot_screenshots(bundle_js, HERE)
    print(f"Generated {len(png_files)} indexed MOY64 PNGs, screenshots, and shotA_standalone.html")
    if args.contact_sheet is not None:
        render_zip_route_contact_sheet(zip_sheet, bundle_js, args.contact_sheet)
    if args.cloth_sheet is not None:
        render_cloth_sheet(
            moy_sheet, tod_ramps, HERE / "screenshot_desk.png", HERE / "screenshot_tdeck.png", args.cloth_sheet
        )
    if args.mute_sheet is not None:
        render_mute_sheet(
            layer_stack, moy_sheet, zip_sheet, props_sheet, game_lvl6, game_lvl2,
            plane_tod_ramps, sky_tod, sea_tod, ray_tod, tints, bundle_js, args.mute_sheet,
        )
    if args.shots_sheet is not None:
        shots_builder.render_coldopen_contact_sheet(bundle_js, args.shots_sheet)
    if args.grade_sheet is not None:
        render_grade_target_sheet(bundle_js, args.grade_sheet)


if __name__ == "__main__":
    main()
