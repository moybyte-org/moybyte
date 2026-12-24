#!/usr/bin/env python3
"""Write port/console_font.c, the console's 8x8 text face (runtime/toolkit/
font.py, MicroPython's font_petme128_8x8, MIT) as Retro-Go's own GUI reads a
font (rg_gui.h's rg_font_t), so its modules carry no other.

    python3 experiments/retro_go/console_font.py
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "port", "console_font.c")
HEAD = """// The console's text face as Retro-Go's GUI reads one. Written by
// console_font.py from runtime/toolkit/font.py: do not edit.
//
// The glyphs are MicroPython's (extmod/font_petme128_8x8.h).
%s
#include "rg_gui.h"

// A glyph is its code (16 bits), its rows from the top, its width, its height,
// its columns from the left and the advance, then its rows, eight pixels a byte.
const rg_font_t font_console = {
    .name = "Console",
    .type = 0,
    .width = 8,
    .height = 8,
    .chars = %d,
    .data = {
%s
        0x00, 0x00,
    },
};
"""


def source():
    root = os.path.dirname(os.path.dirname(HERE))
    sys.path.insert(0, os.path.join(root, "runtime", "toolkit"))
    import font
    with open(os.path.join(root, "THIRD_PARTY.md")) as f:
        text = f.read().split("### 3.1 The console font", 1)[1]
    mit = [ln[1:].strip() for ln in text[:text.index("\n### ")].splitlines() if ln.startswith(">")]
    rows = []
    n = len(font._FONT) // 8
    for i in range(n):
        cols = font._FONT[8 * i:8 * i + 8]
        bits = [sum(((c >> y) & 1) << (7 - x) for x, c in enumerate(cols)) for y in range(8)]
        rows.append("        " + ", ".join("0x%02X" % b for b in [font.FIRST + i, 0, 0, 8, 8, 0, 8] + bits) + ",")
    return HEAD % ("\n".join(("// " + ln).rstrip() for ln in mit), n, "\n".join(rows))


if __name__ == "__main__":
    with open(OUT, "w") as f:
        f.write(source())
