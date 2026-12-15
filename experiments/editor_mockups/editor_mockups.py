#!/usr/bin/env python3
# Map (grep -n a name to jump there):
#   SOUNDS, SONG        the mock cart's sound bank and song
#   Ink                 the palette, the channel and kind inks
#   D                   one frame's drawing context: panes, buttons, rings, labels
#   SPRITES             the pixel pictures the tool draws (tiles, the live game)
#   note_grid           the note grid, drawn as `note_grid.NoteGrid` draws it
#   arrangement         the song's four lanes of slots
#   desk_music          the full Music editor at 1024x600
#   handheld_music      the full Music editor at 320x240
#   Junior              the Editor's Junior mode: its frame and its tabs
#   main                the scenes and the command
"""The Editor's mockups (2026-12): the full Music editor (#171, #92) and the
Editor's Junior mode, each drawn on the goldens' workstation
(`tests/test_shell_goldens.py`) with the toolkit's own parts (`ui_draw`'s
buttons, chips, tabs, labels and hints, the theme's icon set, its fonts and
its colour roles) at the board's real size, in Moy, written as PNGs.

usage: .venv/bin/python experiments/editor_mockups/editor_mockups.py OUT [FILTER ...] [--theme NAME]

A scene opens the real Editor on Star Catcher (full screen on the desk, the
Music tab on a handheld) and draws the page under its head over the glass:
the head (its title, its tabs, undo, Play, the window's buttons) is the
shell's own. What the toolkit does
not draw (the note grid's design, the slot pictures, the picture tiles, the
live game) is drawn here; docs/media/editor_2026-12/README.md lists each.
Each is written as THEME-MODE_SCENE.png (and @3x for 320x240).
"""

import argparse
import fnmatch
import gc
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import look_shots as L  # noqa: E402  -- the review kit's renderer

MODE = ["dark"]

# -- the mock cart: its sounds and its song -----------------------------------------

# A step is (pitch, vol, effect); pitch -1 is a rest. 57 is A4, 60 C5.
FX_NAMES = ("None", "Slide", "Vibrato", "Drop", "Fade in", "Fade out", "Arp", "Arp slow")
WAVE_SHORT = ("SQR", "TRI", "SAW", "NOI", "PLS", "ORG", "TLT", "PHA")
WAVE_WORDS = ("Square", "Triangle", "Saw", "Noise", "Pulse", "Organ", "Tilted", "Phaser")


def _steps(pitches, vols=6, fx=None):
    vols = vols if isinstance(vols, (list, tuple)) else [vols] * len(pitches)
    fx = fx or [0] * len(pitches)
    return [(p, 0 if p < 0 else v, f) for p, v, f in zip(pitches, vols, fx)]


SOUNDS = [
    {"name": "Lead", "wave": 0, "speed": 16, "steps": _steps(
        (64, 67, 69, 67, 64, 62, 60, -1), (6, 5, 6, 5, 6, 5, 6, 0), (0, 0, 2, 0, 0, 0, 5, 0))},
    {"name": "Lead end", "wave": 0, "speed": 16, "steps": _steps(
        (64, 67, 72, 71, 69, 67, 69, -1), 6, (0, 0, 1, 0, 0, 0, 5, 0))},
    {"name": "Bass", "wave": 1, "speed": 16, "steps": _steps(
        (36, -1, 43, -1, 41, -1, 43, -1), 6)},
    {"name": "Drums", "wave": 3, "speed": 16, "steps": _steps(
        (70, -1, 58, -1, 70, 70, 58, -1), (7, 0, 5, 0, 6, 4, 5, 0), (0, 0, 3, 0, 0, 0, 3, 0))},
    {"name": "Sparkle", "wave": 5, "speed": 16, "steps": _steps(
        (72, 76, 79, 76, 74, 77, 81, 77), 3, (6,) * 8)},
    {"name": "Jump", "wave": 4, "speed": 24, "game": True, "steps": _steps(
        (55, 57, 60, 62, 64, 67, 69, 72, 74, 76, -1, -1, -1, -1, -1, -1),
        (7, 7, 6, 6, 5, 5, 4, 3, 2, 1, 0, 0, 0, 0, 0, 0), (1,) + (0,) * 15)},
    {"name": "Coin", "wave": 0, "speed": 20, "game": True, "steps": _steps(
        (76, 76, 81, 81, 81, 81, -1, -1), (6, 6, 7, 6, 5, 4, 0, 0), (0, 0, 0, 0, 0, 5, 0, 0))},
    {"name": "Wind", "wave": 7, "speed": 8, "game": True, "loop": 4, "steps": _steps(
        (62, 63, 64, 65, 67, 66, 65, 64, 65, 67, 69, 67, 65, 64, 63, 64),
        (1, 2, 3, 4, 4, 4, 3, 4, 4, 5, 4, 4, 3, 4, 3, 4), (4, 4, 4, 0, 2, 2, 0, 2, 2, 2, 0, 2, 2, 0, 2, 2))},
    # a recorded clip: a sound of the bank like the rest, `sfx(n)` plays it
    {"name": "Hello", "wave": 0, "speed": 0, "game": True, "clip": True, "steps": []},
]

# The song: a row is one sound a channel (-1 silent), as the model's rows are.
SONG = [
    (0, 2, 3, -1), (0, 2, 3, -1), (1, 2, 3, -1), (0, 2, 3, 4),
    (0, 2, 3, 4), (0, 2, 3, 4), (1, 2, 3, 4), (-1, 2, 3, 4),
    (0, 2, 3, -1), (0, 2, 3, -1), (1, 2, 3, -1), (-1, 2, -1, -1),
]
SONG_SPEED = 2            # rows a second: a row holds 8 steps at speed 16


def uses(n):
    return sum(1 for row in SONG for s in row if s == n)


# -- inks ---------------------------------------------------------------------------

_MOY64 = bytes.fromhex(
    "0000001d2b537e2553008751ab52365f574fc2c3c7fff1e8ff004dffa300ffec2700e43629adff83769cff77a8ffccaa"
    "e6a1a1e6b9a1e6d2a1aee6a1a1e6d1a1d1e6a1b4e6b7a1e6d8a1e6e6a1cae6a1b1a1e6e68c6b4da88d7966502eccbf9f"
    "50734757382b857a6d9e936ae0582de0992dd2e02d30e02d2de08a2de0e02d8ae0512de0a72de0e02dc4e02d7871e02d"
    "dae1f2afb6c7828899585d6be6dcd38c857e393d47292929662e2e66492e2e66552e55662e3e66402e66662e60662e45")


def index_of(want):
    """The MOY64 index nearest `want` (an 0xRRGGBB)."""
    w = ((want >> 16) & 255, (want >> 8) & 255, want & 255)
    return min(range(64), key=lambda i: sum((_MOY64[3 * i + k] - w[k]) ** 2 for k in range(3)))


class Ink:
    """The inks the mock adds to the theme's roles: a channel's (its notes,
    its lane, its slots), a picture tile's kind, the chord's, per mode."""

    @staticmethod
    def night():
        return MODE[0] == "dark"

    @classmethod
    def channel(cls, c):
        return (12, 11, 9, 14)[c] if cls.night() else (42, 3, 4, 45)[c]

    @classmethod
    def kind(cls, k):
        """A tile kind's (fill, edge-and-picture-ground): a dark tint and its
        hue on Moy Night, a pastel and its deep kin on Moy Day."""
        night = {"when": (0x66492E, 0xFFEC27), "move": (0x2E3E66, 0x29ADFF),
                 "sound": (0x662E45, 0xFF77A8), "look": (0x402E66, 0x83769C),
                 "world": (0x2E6655, 0x00E436), "add": (0, 0)}
        day = {"when": (0xE6D2A1, 0xE0992D), "move": (0xA1D1E6, 0x2D8AE0),
               "sound": (0xE6A1CA, 0xE02DC4), "look": (0xB7A1E6, 0x512DE0),
               "world": (0xA1E6D1, 0x008751), "add": (0, 0)}
        a, b = (night if cls.night() else day)[k]
        return index_of(a), index_of(b)

    @classmethod
    def chord(cls, k):
        """The four chords' inks (I, IV, V, vi), the one hue each wherever
        that chord shows."""
        return ((9, 12, 11, 14) if cls.night() else (37, 42, 3, 45))[k]

    @classmethod
    def wave(cls, w):
        return (12, 11, 8, 6, 9, 14, 10, 13)[w] if cls.night() else \
            (42, 3, 8, 5, 4, 45, 35, 13)[w]


# -- the drawing context -------------------------------------------------------------

class D:
    """One frame's drawing over the glass: the theme's roles, the toolkit's
    parts, the one focus ring drawn last."""

    def __init__(self, ws, touch=False):
        self.ws = ws
        self.cv = ws.glass_canvas
        self.th = ws.theme_colors
        self.fs = max(1, int(getattr(self.cv, "font_scale", 1)))
        self.touch = touch
        self.rings = []

    @property
    def light(self):
        return MODE[0] != "dark"

    def icon(self, kind, rect, ink):
        return self.ws.draw_icon(kind, rect, ink, cv=self.cv)

    def gd(self, kind, rect, color, cv):
        self.ws.draw_icon(kind, rect, color, cv=cv)

    def label(self, rect, text, ink=None, align=0, role=None):
        from runtime import ui_draw, ui_font
        was = ui_font.print_face(role) if role else None
        ui_draw.label(self.cv, rect, text, self.th["ink"] if ink is None else ink, align)
        if role:
            ui_font.print_font(was)

    def text_w(self, text, role=None):
        from runtime import ui_draw
        return ui_draw.text_width(text, self.fs, role)

    def button(self, rect, label="", kind="normal", glyph=None, on=False, focus=False,
               disabled=False):
        from runtime import ui_draw
        ui_draw.button(self.cv, self.th, rect, label, kind, on,
                       glyph=glyph, glyph_draw=self.gd if glyph else None, disabled=disabled)
        if focus and not self.touch:
            self.rings.append((rect, 8))

    def icon_button(self, rect, glyph, ink=None, on=False, focus=False, kind="normal"):
        """A square button carrying only its icon, centred."""
        from runtime import ui_draw
        ui_draw.button(self.cv, self.th, rect, "", kind, on)
        th = self.th
        self.icon(glyph, rect, ink if ink is not None else
                  (th["value_ink"] if kind == "primary" or on else th["ink"]))
        if focus and not self.touch:
            self.rings.append((rect, 8))

    def chip(self, rect, label, on=False, glyph=None, focus=False):
        from runtime import ui_draw
        ui_draw.chip(self.cv, self.th, rect, label, on, glyph=glyph,
                     glyph_draw=self.gd if glyph else None)
        if focus and not self.touch:
            self.rings.append((rect, 6))

    def tab(self, rect, label, active, focus=False):
        from runtime import ui_draw
        ui_draw.tab(self.cv, self.th, rect, active, label, labels_on=True)
        if focus and not self.touch:
            self.rings.append((rect, 6))

    def hints(self, rect, items, desk=False):
        from runtime import ui_draw
        if not self.touch:
            ui_draw.hints(self.cv, self.th, rect, items, desk)

    def ring(self, rect, r=8):
        if not self.touch:
            self.rings.append((rect, r))

    def bar(self, rect):
        """A focused row's mark: the accent bar at its left."""
        if not self.touch:
            x, y, w, h = rect
            self.cv.rect(x, y + 2, 4 * self.fs, h - 4, self.th["accent"])

    def draw_rings(self):
        for (x, y, w, h), r in self.rings:
            g = 2 * self.fs
            self.cv.rrect(x - 2 * g, y - 2 * g, w + 4 * g, h + 4 * g, (r + 4) * self.fs, None,
                          ring=self.th["accent"], line=2 * self.fs)
        self.rings = []

    def pane(self, rect, title=None, icon=None, tools=()):
        """A desk Editor pane: the surface, its edge, a header of its icon and
        title and its tools at the right (icon buttons, 28 px). The content
        rect under the header."""
        x, y, w, h = rect
        th = self.th
        self.cv.rrect(x, y, w, h, 8, th["surface"], ring=th["border"])
        if title is None:
            return (x + 1, y + 1, w - 2, h - 2)
        tx = x + 12
        if icon:
            self.icon(icon, (tx, y + 6, 20, 20), th["ink"])
            tx += 24
        self.label((tx, y + 6, w - (tx - x) - 12 - 32 * len(tools), 20), title)
        bx = x + w - 8
        for t in reversed(tools):
            bx -= 30
            self.icon(t, (bx, y + 4, 26, 24), th["ink"])
        return (x + 1, y + 32, w - 2, h - 33)

    def shade(self, rect, ink, alpha, r=0):
        """A translucent `ink` over `rect` (the toolkit's shadow, unblurred)."""
        x, y, w, h = rect
        self.cv.shadow(x, y, w, h, r, ink, alpha, 0)


# -- small pictures the icon set has no slot for ----------------------------------------

def fx_glyph(d, fx, rect, ink):
    """An effect's mark, 12 px, centred: slide a rising line, vibrato a
    wave, drop a falling line, fade in and out a wedge, the arpeggios three
    stepped dots (close for fast, apart for slow). None draws a dot."""
    cv = d.cv
    x, y, w, h = rect
    cx, cy = x + w // 2, y + h // 2
    if fx == 0:
        cv.rect(cx - 1, cy - 1, 2, 2, ink)
    elif fx == 1:
        for k in range(10):
            cv.rect(cx - 5 + k, cy + 4 - k * 8 // 9, 2, 2, ink)
    elif fx == 2:
        for k in range(12):
            dy = (0, 1, 2, 2, 1, 0, -1, -2, -2, -1, 0, 1)[k]
            cv.rect(cx - 6 + k, cy + dy, 1, 2, ink)
    elif fx == 3:
        for k in range(10):
            cv.rect(cx - 5 + k, cy - 4 + k * 8 // 9, 2, 2, ink)
    elif fx in (4, 5):
        for k in range(11):
            hh = 1 + (k if fx == 4 else 10 - k) * 8 // 10
            cv.rect(cx - 5 + k, cy + 4 - hh, 1, hh, ink)
    elif fx in (6, 7):
        gap = 3 if fx == 6 else 5
        for k in range(3):
            cv.rect(cx - gap - 1 + k * gap, cy + 3 - k * 3, 3, 3, ink)


def wave_glyph(d, w, rect, ink):
    """A wave's shape, 14 x 8, centred: what a wave swatch carries."""
    cv = d.cv
    x, y, ww, h = rect
    x0, y0 = x + (ww - 14) // 2, y + (h - 8) // 2
    shape = {
        0: (0, 0, 0, 0, 7, 7, 7, 0, 0, 0, 0, 7, 7, 7),
        1: (7, 5, 3, 1, 0, 1, 3, 5, 7, 5, 3, 1, 0, 1),
        2: (7, 6, 5, 4, 3, 2, 1, 7, 6, 5, 4, 3, 2, 1),
        3: (3, 6, 1, 5, 0, 7, 2, 4, 6, 1, 7, 3, 0, 5),
        4: (0, 0, 7, 7, 7, 7, 7, 0, 0, 7, 7, 7, 7, 7),
        5: (4, 1, 0, 2, 5, 7, 6, 3, 1, 0, 2, 5, 7, 5),
        6: (7, 5, 4, 2, 1, 0, 6, 7, 5, 4, 2, 1, 0, 6),
        7: (3, 1, 0, 1, 4, 6, 7, 6, 3, 2, 4, 6, 7, 5),
    }[w]
    prev = shape[0]
    for k, v in enumerate(shape):
        a, b = min(prev, v), max(prev, v)
        cv.rect(x0 + k, y0 + a, 1, b - a + 1, ink)
        prev = v


def contour(d, rect, steps, ink, lo=None, hi=None):
    """A sound's notes as a slot's picture: each note a short bar at its
    height across `rect`, a rest a gap."""
    x, y, w, h = rect
    ps = [p for p, v, _f in steps if p >= 0 and v]
    if not ps:
        return
    lo = min(ps) if lo is None else lo
    hi = max(ps) if hi is None else hi
    span = max(1, hi - lo)
    n = len(steps)
    cw = max(1, w // n)
    for i, (p, v, _f) in enumerate(steps):
        if p < 0 or not v:
            continue
        yy = y + h - 3 - (p - lo) * (h - 3) // span
        d.cv.rect(x + i * w // n, yy, max(1, cw - 1), 3, ink)


# -- the note grid ------------------------------------------------------------------------

NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_SHARPS = (1, 3, 6, 8, 10)


def note_name(p):
    return NOTE_NAMES[p % 12] + str(p // 12) if p >= 0 else "--"


def note_grid(d, rect, low, rows, cols, cursor=None, spans=(), names_w=26, veil_from=None,
              plate=None):
    """The note grid in `rect`, drawn as `note_grid.NoteGrid` draws it
    (branch musicgrid): a row a semitone from `low` (the sharps shaded,
    each C ruled and named), a column a step; `cols` is a list of columns,
    each a list of notes (pitch, vol, ink, solid). A solid note is a filled
    cell; a ghost (another channel's) its ink at a quarter; a note past the
    rows a bar at that edge. `spans` rule the slots' bounds (a column index
    each), `plate` (a, b) puts the value plate under the selected slot's
    columns, `cursor` (col, pitch) rings its cell. Answers the cells' rect
    and a column's width."""
    cv, th = d.cv, d.th
    x, y, w, h = rect
    rh = h // rows
    gh = rh * rows
    n = len(cols)
    cw = (w - names_w) // n
    gx, gy, gw = x + names_w, y + (h - gh) // 2, cw * n
    ground = th["surface"] if d.light else th["panel"]
    cv.rrect(gx, gy, gw, gh, 4, ground, th["border"])
    for k in range(rows):
        if (low + k) % 12 in _SHARPS:
            d.shade((gx + 1, gy + gh - (k + 1) * rh, gw - 2, rh), th["ink"], 10)
    for k in range(1, rows):
        if (low + k) % 12 == 0:
            cv.rect(gx + 1, gy + gh - k * rh, gw - 2, 1, th["border"])
    for i in range(1, n):
        d.shade((gx + i * cw, gy + 1, 1, gh - 2), th["ink"], 16)
    if plate is not None:
        a, b = plate
        d.shade((gx + a * cw + 1, gy + 1, (b - a) * cw - 2, gh - 2), th["value"], 34, 3)
    for s in spans:
        cv.rect(gx + s * cw, gy + 1, 1, gh - 2, th["border"])
        cv.rect(gx + s * cw + 1, gy + 1, 1, gh - 2, th["border"])
    if veil_from is not None and veil_from < n:
        d.shade((gx + veil_from * cw, gy + 1, (n - veil_from) * cw - 1, gh - 2), ground, 150)
    pad = 2 if cw > 8 else 1
    for i, notes in enumerate(cols):
        for p, v, ink, solid in notes:
            if p < 0:
                continue
            cx = gx + i * cw + pad
            k = p - low
            if k >= rows:
                (cv.rect if solid else _ghost_rect(d))(cx, gy + 1, cw - 2 * pad, 2, ink)
            elif k < 0:
                (cv.rect if solid else _ghost_rect(d))(cx, gy + gh - 3, cw - 2 * pad, 2, ink)
            elif not solid:
                d.shade((cx, gy + gh - (k + 1) * rh + 1, cw - 2 * pad, rh - 2), ink, 90, 3)
            elif v:
                cv.rrect(cx, gy + gh - (k + 1) * rh + 1, cw - 2 * pad, rh - 2, 3, ink)
            else:
                cv.rrect(cx, gy + gh - (k + 1) * rh + 1, cw - 2 * pad, rh - 2, 3, ground, ink)
    from runtime import ui_font
    was = ui_font.print_face("mono")
    cp = cursor[1] if cursor else None
    for k in range(rows):
        p = low + k
        top = gy + gh - (k + 1) * rh
        if p == cp:
            d.label((x, top, names_w - 4, rh), note_name(p), th["value"], 2)
        elif p % 12 == 0 and (cp is None or abs(p - cp) > 1):
            d.label((x, top, names_w - 4, rh), note_name(p), th["ink_dim"], 2)
    ui_font.print_font(was)
    if cursor is not None:
        c, p = cursor
        k = p - low
        if 0 <= k < rows:
            cy = gy + gh - (k + 1) * rh
            cv.rectb(gx + c * cw, cy, cw, rh, th["value"])
            cv.rectb(gx + c * cw + 1, cy + 1, cw - 2, rh - 2, th["value"])
    return (gx, gy, gw, gh), cw


def _ghost_rect(d):
    def f(x, y, w, h, ink):
        d.shade((x, y, w, h), ink, 90)
    return f


def lanes_under(d, x, y, cw, cols, row_h, what, ink_of):
    """A lane under the grid, a cell a step: `what` "vol" draws each
    step's volume as a bar of 7 levels, "fx" its effect's mark."""
    th = d.th
    for i, st in enumerate(cols):
        if st is None:
            continue
        p, v, f, ink = st
        cx = x + i * cw
        if what == "vol":
            hh = (row_h - 4) * v // 7
            d.cv.rect(cx + 3, y + row_h - 2 - hh, cw - 6, hh, ink if p >= 0 else th["border"])
            if not v:
                d.cv.rect(cx + 3, y + row_h - 3, cw - 6, 1, th["border"])
        else:
            fx_glyph(d, f, (cx, y, cw, row_h), ink if f else th["border"])


def loop_lane(d, rect, a, b, cw, gx, focus=False, word=None):
    """A sound's loop range over its steps: a bar from step `a` to step `b`
    (its end) in the accent, the loop mark at its right end, the start's
    handle at its left (ringed where focus is on it)."""
    th = d.th
    x, y, w, h = rect
    x0, x1 = gx + a * cw, gx + b * cw
    d.cv.rrect(x0, y + h // 2 - 2, x1 - x0, 4, 2, th["accent"])
    d.cv.rrect(x0 - 1, y + 1, 7, h - 2, 3, th["accent"])
    d.icon("loop", (x1 - 24, y - 3, 20, h + 6), th["accent"])
    if word:
        tw = d.text_w(word)
        d.cv.rect(x0 + 12, y, tw + 8, h, th["surface"])
        d.label((x0 + 16, y, tw + 4, h), word, th["accent"])
    if focus:
        d.ring((x0 - 1, y + 1, 7, h - 2), 2)


# -- the song's arrangement ------------------------------------------------------------------

def slot_cell(d, rect, sid, ch, sel=False, linked=False, dim=False, flash=False):
    """One slot of a lane: the sound's notes as its picture in its channel's
    ink; selected, the value plate; linked (the selected slot's sound
    playing here too), a link mark; flashed (just made), the value ring.
    An empty slot is its lane's ground."""
    cv, th = d.cv, d.th
    x, y, w, h = rect
    if sid < 0:
        cv.rrect(x, y, w, h, 4, None, ring=th["border"])
        return
    ink = Ink.channel(ch)
    fill = th["selection"] if sel else th["surface_alt"]
    cv.rrect(x, y, w, h, 4, fill, ring=ink if (sel or linked) else th["border"])
    s = SOUNDS[sid]
    contour(d, (x + 4, y + 3, w - 8, h - 6), s["steps"], th["selection_ink"] if sel else ink)
    if dim:
        d.shade((x + 1, y + 1, w - 2, h - 2), th["surface"], 150, 4)
        return
    if linked and not sel:
        cv.rect(x + w - 7, y + 3, 4, 4, ink)
    if flash:
        cv.rrect(x - 3, y - 3, w + 6, h + 6, 6, None, ring=th["ink"], line=2)


def arrangement(d, rect, sel, view, dim=False, multi=(), flash=None, drop=None):
    """The song as four lanes, a slot a row: a ruler of the rows ending in
    the song's loop ("back to 1"), then a lane a channel (its number in its
    ink; the lane the game's sounds share marked with the game), the rows
    the grid below shows bracketed under the ruler, the selected slots on
    the plate with the sound's other slots linked, and a last column that
    adds a row."""
    th = d.th
    x, y, w, h = rect
    lab_w, end_w = 52, 92
    n = len(SONG)
    rw = min(60, (w - lab_w - 8 - end_w) // 12)
    lane_h = (h - 26) // 4
    sr, sc = sel
    ssid = SONG[sr][sc] if sr is not None else None
    cells = set(multi) | ({(sr, sc)} if sr is not None else set())
    for r in range(n):
        d.label((x + lab_w + r * rw, y, rw, 18), str(r + 1),
                th["ink"] if view and view[0] <= r < view[1] else th["ink_dim"], 1)
    if view:
        # the rows the grid shows: a bracket under their numbers
        bx, bw = x + lab_w + view[0] * rw + 2, (view[1] - view[0]) * rw - 4
        d.cv.rect(bx, y + 20, bw, 2, th["value"])
        d.cv.rect(bx, y + 16, 2, 6, th["value"])
        d.cv.rect(bx + bw - 2, y + 16, 2, 6, th["value"])
    ex = x + lab_w + n * rw + 6
    # the song's loop, where the ruler ends
    d.icon("loop", (ex, y, 18, 18), th["accent"])
    d.label((ex + 22, y, end_w - 22, 18), "back to 1", th["accent"])
    for c in range(4):
        ly = y + 26 + c * lane_h
        ink = Ink.channel(c)
        d.cv.rrect(x + 6, ly + (lane_h - 18) // 2, 18, 18, 9, ink)
        d.label((x + 6, ly + (lane_h - 18) // 2, 18, 18), str(c + 1), th["panel"], 1)
        if c == 3:
            d.icon("game", (x + 27, ly + (lane_h - 18) // 2, 20, 18), th["ink_dim"])
        for r in range(n):
            sid = SONG[r][c]
            slot_cell(d, (x + lab_w + r * rw + 2, ly + 2, rw - 4, lane_h - 4), sid, c,
                      sel=(r, c) in cells, linked=sid == ssid and sid >= 0, dim=dim,
                      flash=flash == (r, c))
    # the row a click adds: a dashed column across the lanes
    ly0, lh = y + 26 + 2, 4 * lane_h - 4
    for k in range(0, lh - 6, 10):
        d.cv.rect(ex, ly0 + k, 2, 6, th["border"])
        d.cv.rect(ex + 56, ly0 + k, 2, 6, th["border"])
    for k in range(0, 56, 10):
        d.cv.rect(ex + k, ly0, 6, 2, th["border"])
        d.cv.rect(ex + k, ly0 + lh - 2, 6, 2, th["border"])
    d.icon("plus", (ex + 18, ly0 + lh // 2 - 22, 22, 22), th["ink_dim"])
    d.label((ex, ly0 + lh // 2 + 2, 58, 18), "row", th["ink_dim"], 1)
    if drop is not None:
        r, c = drop
        rx, ry = x + lab_w + r * rw + 2, y + 26 + c * lane_h + 2
        d.cv.rrect(rx - 3, ry - 3, rw + 2, lane_h + 2, 6, None, ring=th["value"], line=2)
    return rw, lab_w


# -- the scenes' data ------------------------------------------------------------------------

def song_cols(rows, focus_ch, sel_row=None):
    """The note grid's columns over song rows `rows`: a column a step of a
    row (each row its 8 heard steps), the focused channel's notes solid
    and the others' ghosts."""
    cols, steps = [], []
    for r in rows:
        for k in range(8):
            notes, st = [], None
            for c in range(4):
                sid = SONG[r][c]
                if sid < 0:
                    continue
                p, v, f = SOUNDS[sid]["steps"][k]
                if c == focus_ch:
                    notes.append((p, v, Ink.channel(c), True))
                    st = (p, v, f, Ink.channel(c))
                elif v and c != 2:
                    notes.append((p, v, Ink.channel(c), False))
            cols.append(sorted(notes, key=lambda t: t[3]))
            steps.append(st)
    return cols, steps


def sound_cols(sid, ink):
    s = SOUNDS[sid]["steps"]
    return [[(p, v, ink, True)] for p, v, f in s], [(p, v, f, ink) for p, v, f in s]


def popover(d, rect, title, lines, buttons, focus=0, desk=True):
    """A small ask over the page: a title, lines of dim text, a row of
    buttons (the first primary), the shadow under it."""
    th = d.th
    x, y, w, h = rect
    d.cv.shadow(x, y, w, h, 12, 0, 140, 12, 0, 4)
    d.cv.rrect(x, y, w, h, 12, th["surface"], ring=th["value"], line=2)
    lh = 22 if desk else 16
    d.label((x + 14, y + 10, w - 28, lh), title, th["ink"], role="title" if desk else None)
    for i, t in enumerate(lines):
        d.label((x + 14, y + 12 + lh + i * (lh - 2), w - 28, lh - 2), t, th["ink_dim"])
    bh = 30 if desk else 22
    bx = x + 14
    by = y + h - bh - 12
    for i, (word, wid) in enumerate(buttons):
        d.button((bx, by, wid, bh), word, "primary" if i == 0 else "normal", focus=i == focus)
        bx += wid + 10


# -- the full Music editor, desk ------------------------------------------------------------

DESK_TOP = 40          # the full-screen Editor's head


def _ground(d):
    d.cv.rect(0, DESK_TOP, d.cv.w, d.cv.h - DESK_TOP, d.th["panel"])


def clip_tile(d, rect, ink, fill=None):
    """A recorded clip's picture: its waveform, bars about a middle line."""
    x, y, w, h = rect
    if fill is not None:
        d.cv.rrect(x, y, w, h, 4, fill, ring=d.th["border"])
    amp = (2, 5, 8, 4, 9, 7, 3, 6, 9, 5, 2, 4, 7, 3, 1)
    n = min(len(amp), (w - 4) // 3)
    mid = y + h // 2
    for k in range(n):
        a = amp[k] * (h - 4) // 20
        d.cv.rect(x + 3 + k * 3, mid - a, 2, 2 * a + 1, ink)


def drag_ghost(d, i, at):
    """A sound dragged out of Sounds toward a slot, the pointer on it."""
    th = d.th
    dx, dy = at
    d.cv.shadow(dx, dy, 120, 28, 6, 0, 120, 8, 0, 3)
    d.cv.rrect(dx, dy, 120, 28, 6, th["selection"], ring=th["value"])
    d.label((dx + 10, dy, 70, 28), SOUNDS[i]["name"], th["selection_ink"])
    contour(d, (dx + 82, dy + 7, 30, 14), SOUNDS[i]["steps"], th["selection_ink"])
    d.icon("pointer", (dx + 96, dy + 18, 22, 22), th["ink"])


def sounds_list(d, rect, sel, focus=None, flash=None):
    """The cart's sounds: a row each, its number, its name, its wave's
    glyph and its notes' picture in neutral ink (colour is the channels'),
    and how many slots use it (a game's own, none: "game"); a recorded
    clip is its waveform. New and Record at the foot."""
    th = d.th
    x, y, w, h = d.pane(rect, "Sounds", "music", ())
    rh = 30
    from runtime import ui_font
    for i, s in enumerate(SOUNDS):
        ry = y + 4 + i * rh
        if ry + rh > y + h - 80:
            break
        on = i == sel
        if on:
            d.cv.rrect(x + 4, ry, w - 8, rh - 2, 4, th["selection"])
        ink = th["selection_ink"] if on else th["ink"]
        dim = th["selection_ink"] if on else th["ink_dim"]
        was = ui_font.print_face("mono")
        d.label((x + 8, ry, 20, rh - 2), str(i + 1), dim, 2)
        ui_font.print_font(was)
        d.label((x + 32, ry, 78, rh - 2), s["name"], ink)
        if s.get("clip"):
            clip_tile(d, (x + 110, ry + 5, 44, rh - 12), dim)
        else:
            wave_glyph(d, s["wave"], (x + 110, ry, 16, rh - 2), dim)
            contour(d, (x + 128, ry + 7, 24, rh - 16), s["steps"], dim)
        if s.get("game"):
            d.icon("game", (x + w - 30, ry + 4, 22, 20), dim)
        else:
            d.label((x + w - 46, ry, 40, rh - 2), "%d×" % uses(i), dim, 2)
        if focus == i:
            d.bar((x + 4, ry, w - 8, rh - 2))
        if flash == i:
            d.cv.rrect(x + 1, ry - 3, w - 2, rh + 4, 7, None, ring=th["ink"], line=2)
    fy = y + h - 74
    d.button((x + 8, fy, w - 16, 30), "New sound", glyph="plus")
    d.button((x + 8, fy + 36, w - 16, 30), "Record")
    d.cv.circ(x + 8 + (w - 16) // 2 - d.text_w("Record") // 2 - 14, fy + 36 + 15, 6, th["danger"])


def slim_row(d, rect, st, wave, focus=None, sound=None, ch=0):
    """The selected step's row: the slot's sound and how many slots play it
    ("Lead ×7", in its channel's ink), the wave brush (a swatch a wave told
    apart by its glyph, the step's on the plate), the volume's stepper, the
    effect's chips."""
    th = d.th
    x, y, w, h = rect
    p, v, f = st
    if sound is not None:
        word = "%s ×%d" % (SOUNDS[sound]["name"], uses(sound)) if uses(sound) else \
            SOUNDS[sound]["name"]
        cw_ = d.text_w(word) + 20
        d.cv.rrect(x, y + (h - 24) // 2, cw_, 24, 12, None, ring=Ink.channel(ch)
                   if uses(sound) else th["border"])
        d.label((x, y + (h - 24) // 2, cw_, 24), word,
                Ink.channel(ch) if uses(sound) else th["ink"], 1)
        x += cw_ + 12
    d.label((x, y, 44, h), "Wave", th["ink_dim"])
    bx = x + 46
    for k in range(8):
        r = (bx + k * 28, y + (h - 26) // 2, 26, 26)
        on = k == wave
        d.cv.rrect(r[0], r[1], r[2], r[3], 6, th["selection"] if on else th["surface_alt"],
                   ring=th["value"] if on else th["border"])
        wave_glyph(d, k, r, th["selection_ink"] if on else th["ink"])
        if focus == "wave" and on:
            d.ring(r, 6)
    vx = bx + 8 * 28 + 12
    d.label((vx, y, 30, h), "Vol", th["ink_dim"])
    d.icon_button((vx + 30, y + (h - 26) // 2, 26, 26), "minus", focus=focus == "vol")
    d.label((vx + 58, y, 20, h), str(v), th["ink"], 1)
    d.icon_button((vx + 80, y + (h - 26) // 2, 26, 26), "plus")
    fx_x = vx + 118
    d.label((fx_x, y, 24, h), "FX", th["ink_dim"])
    for k in range(8):
        r = (fx_x + 26 + k * 28, y + (h - 26) // 2, 26, 26)
        on = k == f
        d.cv.rrect(r[0], r[1], r[2], r[3], 6, th["selection"] if on else th["surface_alt"],
                   ring=th["border"])
        fx_glyph(d, k, r, th["selection_ink"] if on else th["ink"])
        if focus == "fx" and on:
            d.ring(r, 6)
    return fx_x + 26 + 8 * 28


def _song_head(d, ax, ay, aw, top_h, words):
    inner = d.pane((ax, ay, aw, top_h), "Song 1", "music", ("play",))
    d.label((ax + 120, ay + 6, 300, 20), words, d.th["ink_dim"])
    return inner


def desk_song(d, scene):
    """The Music workspace on a song: the sounds and the four lanes above,
    the song's notes below, one grid across the rows the lanes mark, the
    selected slot's channel solid and the others ghosts; a slot's sound
    shared with other slots says so and offers its own copy. Under touch
    the grid zooms to the slot's row and its steps' volume and effect are
    set from the step's row alone."""
    th = d.th
    _ground(d)
    touch = scene.get("touch", False)
    sel = scene.get("sel", (4, 0))
    sr, sc = sel
    sid = SONG[sr][sc]
    view = scene.get("view", (3, 7))
    if touch:
        view = (sr, sr + 1)
    top_h = 214
    sounds_list(d, (6, DESK_TOP + 6, 200, 548), sid if sid >= 0 else scene.get("list_sel"),
                flash=scene.get("flash_sound"))
    ax, ay, aw = 218, DESK_TOP + 6, 800
    inner = _song_head(d, ax, ay, aw, top_h, "Tempo %d rows a second  ·  %d row%s"
                       % (SONG_SPEED, len(SONG), "s" if len(SONG) > 1 else ""))
    arr_x = inner[0] + 4
    rw, lab_w = arrangement(d, (inner[0] + 4, inner[1] + 2, inner[2] - 8, inner[3] - 6), sel,
                            view, multi=scene.get("multi", ()), flash=scene.get("flash_slot"),
                            drop=scene.get("drop"))
    gy = ay + top_h + 8
    gh = 600 - 6 - gy
    if scene.get("drag"):
        drag_ghost(d, *scene["drag"])
    if sid < 0:
        # an empty song: nothing to edit until a slot has a sound
        inner = d.pane((ax, gy, aw, gh), "Lane %d  ·  row %d" % (sc + 1, sr + 1), None, ())
        cy = gy + gh // 2
        for i, t in enumerate(("Drag a sound from Sounds into a slot,",
                               "or click a slot, then click a sound.")):
            d.label((ax + 20, cy - 24 + i * 24, aw - 40, 22), t, th["ink_dim"], 1)
        return
    s = SOUNDS[sid]
    u = uses(sid)
    head = "Lane %d  ·  %s" % (sc + 1, s["name"])
    inner = d.pane((ax, gy, aw, gh), head, None, ())
    hx = ax + 12 + d.text_w(head) + 16
    if u > 1:
        shared = "Shared: %d slots play it" % u
    else:
        shared = "Its own sound"
    sw = d.text_w(shared) + 20
    d.cv.rrect(hx, gy + 6, sw, 20, 10, None, ring=Ink.channel(sc) if u > 1 else th["border"])
    d.label((hx, gy + 6, sw, 20), shared, Ink.channel(sc) if u > 1 else th["ink_dim"], 1)
    if u > 1:
        d.button((hx + sw + 10, gy + 4, 132, 24), "Make a copy", glyph="dup",
                 focus=scene.get("focus") == "copy")
    if touch:
        d.chip((ax + aw - 232, gy + 4, 104, 24), "One row", on=True)
    d.button((ax + aw - 118, gy + 4, 108, 24), "Hear row", glyph="play")
    cols, steps = song_cols(range(*view), sc)
    k = (sr - view[0]) * 8
    stp = scene.get("step", 2)
    st = steps[k + stp]
    slim_row(d, (inner[0] + 12, inner[1], inner[2] - 24, 32), st[:3], s["wave"],
             scene.get("slim"), sound=sid, ch=sc)
    grid_y = inner[1] + 38
    lanes_h = 0 if touch else 26 + 20 + 8
    grid_h = inner[3] - 38 - lanes_h - 8
    cur = (k + stp, st[0])
    low, rows = scene.get("low", 55), 24
    if touch:
        low, rows = 59, 14
    (gx, gy2, gw, gh2), cw = note_grid(
        d, (inner[0] + 12, grid_y, inner[2] - 24, grid_h), low, rows, cols, cursor=cur,
        spans=[8 * i for i in range(1, view[1] - view[0])],
        plate=None if touch else (k, k + 8), names_w=30)
    # the slots' numbers over the grid's spans, the selected's in its ink
    for i, r in enumerate(range(*view)):
        sid_r = SONG[r][sc]
        word = "%d  %s" % (r + 1, SOUNDS[sid_r]["name"] if sid_r >= 0 else "silent")
        lx = gx + i * 8 * cw + 6
        ink = Ink.channel(sc) if sid_r == sid else th["ink_dim"]
        d.cv.rect(lx - 3, gy2 + 3, d.text_w(word) + 8, 16, th["panel"])
        d.label((lx, gy2 + 3, 8 * cw - 12, 16), word, ink)
    if touch:
        # a finger's step: the touched note's column lit to the grid's foot
        d.shade((gx + stp * cw + 1, gy2 + 1, cw - 2, gh2 - 2), th["value"], 30, 3)
    else:
        ly = gy2 + gh2 + 6
        d.label((inner[0] + 4, ly, 34, 26), "Vol", th["ink_dim"])
        lanes_under(d, gx, ly, cw, steps, 26, "vol", None)
        d.label((inner[0] + 4, ly + 28, 34, 20), "FX", th["ink_dim"])
        lanes_under(d, gx, ly + 28, cw, steps, 20, "fx", None)
    if scene.get("ask"):
        popover(d, (gx + (k + stp + 1) * cw + 16, gy2 + 40, 400, 150),
                "%s plays in %d slots" % (s["name"], u),
                ("Change all of them, or give this slot", "its own copy? Asked once a sound."),
                (("All %d" % u, 92), ("Just this one", 136)), focus=0)
    if scene.get("menu"):
        rows_ = sorted(r for r, _c in scene.get("multi", ()))
        m = len(rows_) or 1
        mx = arr_x + lab_w + (rows_[-1] + 1) * rw - 6
        my = ay + 32 + 26 + 4
        items = (("copy", "Copy %d slots" % m), ("paste", "Paste"),
                 ("dup", "Make %d copies" % m), ("del", "Delete %d slots" % m))
        mw, ih = 196, 32
        d.cv.shadow(mx, my, mw, ih * len(items) + 12, 10, 0, 140, 12, 0, 4)
        d.cv.rrect(mx, my, mw, ih * len(items) + 12, 10, th["surface"], ring=th["border"])
        for i, (g, word) in enumerate(items):
            iy = my + 6 + i * ih
            if i == 0:
                d.cv.rrect(mx + 4, iy, mw - 8, ih, 6, th["selection"])
            ink = th["selection_ink"] if i == 0 else (th["danger"] if g == "del" else th["ink"])
            d.icon(g, (mx + 12, iy + 6, 20, 20), ink)
            d.label((mx + 40, iy, mw - 50, ih), word, ink)


def desk_sound(d, scene):
    """A sound alone: one the song does not play (a game's jump, its wind)
    picked in Sounds. The lanes stay, dimmed, the sound in no slot; the
    grid below is its steps in neutral ink (colour is the channels'); a
    looping sound's loop range rides over them, its start's handle a stop
    of its own. A game sound the song leaves no channel says where."""
    th = d.th
    _ground(d)
    sid = scene["sound"]
    s = SOUNDS[sid]
    top_h = 214
    sounds_list(d, (6, DESK_TOP + 6, 200, 548), sid)
    ax, ay, aw = 218, DESK_TOP + 6, 800
    inner = _song_head(d, ax, ay, aw, top_h, "%s plays in no slot" % s["name"])
    arrangement(d, (inner[0] + 4, inner[1] + 2, inner[2] - 8, inner[3] - 6), (None, None),
                None, dim=True)
    gy = ay + top_h + 8
    gh = 600 - 6 - gy
    head = s["name"]
    inner = d.pane((ax, gy, aw, gh), head, "music", ())
    hx = ax + 36 + d.text_w(head) + 16
    full = [r + 1 for r, row in enumerate(SONG) if all(c >= 0 for c in row)]
    if full and scene.get("warn", True):
        tag = "No channel at rows %d–%d" % (full[0], full[-1])
        tw = d.text_w(tag) + 40
        d.cv.rrect(hx, gy + 6, tw, 20, 10, None, ring=th["danger"])
        d.icon("warn", (hx + 6, gy + 6, 20, 20), th["danger"])
        d.label((hx + 26, gy + 6, tw - 30, 20), tag, th["danger"], 1)
    else:
        tag = "The game plays it"
        tw = d.text_w(tag) + 20
        d.cv.rrect(hx, gy + 6, tw, 20, 10, None, ring=th["border"])
        d.label((hx, gy + 6, tw, 20), tag, th["ink_dim"], 1)
    d.button((hx + tw + 10, gy + 4, 112, 24), "Into a slot", glyph="plus")
    d.label((ax + aw - 244, gy + 4, 54, 24), "Rate", th["ink_dim"])
    d.icon_button((ax + aw - 196, gy + 4, 24, 24), "minus")
    d.label((ax + aw - 170, gy + 4, 26, 24), str(s["speed"]), th["ink"], 1)
    d.icon_button((ax + aw - 142, gy + 4, 24, 24), "plus")
    d.button((ax + aw - 108, gy + 4, 98, 24), "Hear", glyph="play")
    ink = th["ink"]
    cols, steps = sound_cols(sid, ink)
    stp = scene.get("step", 4)
    st = steps[stp]
    slim_row(d, (inner[0] + 12, inner[1], inner[2] - 24, 32), st[:3], s["wave"],
             scene.get("slim"))
    loop = s.get("loop")
    top = inner[1] + 38
    lane_h = 22 if loop is not None or scene.get("loop_off") else 0
    lanes_h = 26 + 20 + 8
    grid_h = inner[3] - 38 - lanes_h - 8 - lane_h
    low = scene.get("low", 55)
    cur = (stp, st[0])
    extra = scene.get("then", 0)
    shown = cols + [[(p, v, ink, False) for p, v, ink, _s in cols[loop + j % (len(cols) - loop)]]
                    for j in range(extra)] if loop is not None else cols
    (gx, gy2, gw, gh2), cw = note_grid(
        d, (inner[0] + 12, top + lane_h, inner[2] - 24, grid_h), low, 24, shown,
        cursor=None if scene.get("focus") == "loop" else cur,
        spans=[len(cols)] if extra else ())
    if loop is not None:
        loop_lane(d, (inner[0] + 12, top, inner[2] - 24, lane_h - 4), loop, len(cols), cw, gx,
                  focus=scene.get("focus") == "loop", word="Loops from step %d" % (loop + 1))
        if extra:
            d.label((gx + len(cols) * cw + 8, top, extra * cw - 8, lane_h - 4),
                    "then again", th["ink_dim"])
    ly = gy2 + gh2 + 6
    d.label((inner[0] + 4, ly, 34, 26), "Vol", th["ink_dim"])
    lanes_under(d, gx, ly, cw, steps, 26, "vol", None)
    d.label((inner[0] + 4, ly + 28, 34, 20), "FX", th["ink_dim"])
    lanes_under(d, gx, ly + 28, cw, steps, 20, "fx", None)


# -- the full Music editor, handheld ----------------------------------------------------------

HH_TOP = 28            # the handheld Editor's head
HH_KEYS = ("confirm", "Note", "A D", "Slot", "W S", "Lane", "Q E", "Tab")


def _hh_ground(d):
    d.cv.rect(0, HH_TOP, 320, 240 - HH_TOP, d.th["panel"])


def hh_lane(d, y, sel, ch):
    """One lane of slot chips: the channel's number, the rows' slots as far
    as fit (the selected on the plate, its sound's other slots linked),
    and where the slot is in the song ("row 5/12")."""
    th = d.th
    ink = Ink.channel(ch)
    d.cv.rrect(6, y + 4, 26, 26, 13, ink)
    d.label((6, y + 4, 26, 26), str(ch + 1), th["panel"], 1)
    sr = sel
    sid = SONG[sr][ch]
    first = max(0, sr - 2)
    for i in range(5):
        r = first + i
        if r >= len(SONG):
            break
        rx = 38 + i * 40
        slot_cell(d, (rx, y + 2, 37, 30), SONG[r][ch], ch, sel=r == sr,
                  linked=SONG[r][ch] == sid and sid >= 0)
        if r == sr:
            d.ring((rx, y + 2, 37, 30), 4)
    d.label((238, y + 2, 80, 30), "row %d/%d" % (sr + 1, len(SONG)), th["ink_dim"], 1)


def hh_slim(d, y, st, wave, focus=None, word=None, ink=None):
    """The step's row: whose it is (a slot's sound and its count in its
    channel's ink), its note, its wave's swatch, its volume, its effect;
    each a value the left and right keys change where focus is on it."""
    th = d.th
    p, v, f = st
    from runtime import ui_font
    x = 6
    if word:
        tw = d.text_w(word) + 12
        d.cv.rrect(x, y + 1, tw, 20, 10, None, ring=ink if ink is not None else th["border"])
        d.label((x, y + 1, tw, 20), word, ink if ink is not None else th["ink"], 1)
        x += tw + 6
    was = ui_font.print_face("mono")
    d.label((x, y, 30, 22), note_name(p), th["value"])
    ui_font.print_font(was)
    x += 32
    r = (x, y + 1, 52, 20)
    d.cv.rrect(r[0], r[1], r[2], r[3], 5, th["surface_alt"], ring=th["border"])
    wave_glyph(d, wave, (x + 2, y + 1, 18, 20), th["ink"])
    d.label((x + 20, y + 1, 30, 20), WAVE_SHORT[wave], th["ink"], 1)
    if focus == "wave":
        d.ring(r, 5)
    x += 56
    d.label((x, y, 28, 22), "Vol", th["ink_dim"])
    d.label((x + 28, y, 12, 22), str(v), th["ink"])
    x += 42
    r = (x, y + 1, 24, 20)
    d.cv.rrect(r[0], r[1], r[2], r[3], 5, th["surface_alt"], ring=th["border"])
    fx_glyph(d, f, r, th["ink"])


def handheld_song(d, scene):
    """The Music tab on a T-Deck: one lane of slot chips over one page of
    the grid (the selected slot's 8 steps, an octave, the other lanes'
    notes ghosts), the step's row, the hints with the lane's keys."""
    _hh_ground(d)
    sr, sc = scene.get("sel", (4, 0))
    hh_lane(d, HH_TOP + 2, sr, sc)
    cols, steps = song_cols([sr], sc)
    stp = scene.get("step", 2)
    st = steps[stp]
    sid = SONG[sr][sc]
    hh_slim(d, HH_TOP + 38, st[:3], SOUNDS[sid]["wave"],
            word="%s ×%d" % (SOUNDS[sid]["name"], uses(sid)), ink=Ink.channel(sc))
    note_grid(d, (4, HH_TOP + 62, 312, 126), scene.get("low", 59), 12, cols,
              cursor=(stp, st[0]), names_w=26)
    if scene.get("ask"):
        u = uses(sid)
        popover(d, (20, 92, 280, 96), "%s plays in %d slots" % (SOUNDS[sid]["name"], u),
                ("Change all, or this slot alone?",),
                (("All %d" % u, 70), ("Just this one", 118)), focus=0, desk=False)
        d.hints((8, 220, 304, 20), ("left right", "Pick", "confirm", "OK", "back", "Cancel"))
        return
    d.hints((8, 220, 304, 20), HH_KEYS)


def handheld_sound(d, scene):
    """A sound alone on a T-Deck: the sounds as one row of chips in place
    of the lane, the grid its steps by a page in neutral ink, a loop its
    own row."""
    th = d.th
    _hh_ground(d)
    sid = scene["sound"]
    s = SOUNDS[sid]
    y = HH_TOP + 2
    first = max(0, sid - 3)
    for i in range(5):
        k = first + i
        if k >= len(SOUNDS):
            break
        r = (6 + i * 62, y + 4, 58, 26)
        on = k == sid
        d.cv.rrect(r[0], r[1], r[2], r[3], 6, th["selection"] if on else th["surface_alt"],
                   ring=th["border"])
        d.label((r[0] + 4, r[1], r[2] - 8, r[3]), SOUNDS[k]["name"],
                th["selection_ink"] if on else th["ink"], 1)
    ink = th["ink"]
    cols, steps = sound_cols(sid, ink)
    page = scene.get("page", 0)
    cols8, steps8 = cols[page * 8:page * 8 + 8], steps[page * 8:page * 8 + 8]
    stp = scene.get("step", 1)
    st = steps8[stp]
    focus = scene.get("focus")
    loop = s.get("loop")
    if focus == "loop":
        ry = HH_TOP + 36
        d.cv.rect(0, ry, 320, 26, th["panel"])
        d.bar((4, ry, 312, 26))
        d.icon("loop", (12, ry + 3, 20, 20), th["accent"])
        d.label((36, ry, 160, 26), "Loops from step %d" % (loop + 1), th["ink"])
        from runtime import ui_draw
        w = ui_draw.metrics("value_row")[2]
        x = 300
        for k in range(2 * (w - 1) + 1):
            o = k if k < w else 2 * (w - 1) - k
            d.cv.rect(x + o, ry + 13 - (w - 1) + k, 1, 1, th["ink_dim"])
    else:
        hh_slim(d, HH_TOP + 38, st[:3], s["wave"], word="Step %d" % (page * 8 + stp + 1))
    gy = HH_TOP + 64
    lane_h = 12 if loop is not None else 0
    (gx, _gy, _gw, _gh), cw = note_grid(
        d, (4, gy + lane_h, 312, 124 - lane_h), 60, 12, cols8,
        cursor=None if focus == "loop" else (stp, st[0]), names_w=26)
    if loop is not None:
        a = max(0, loop - page * 8)
        b = min(8, len(cols) - page * 8)
        x0, x1 = gx + a * cw, gx + b * cw
        d.cv.rrect(x0, gy + 3, x1 - x0, 3, 1, th["accent"])
        d.cv.rrect(x0, gy, 4, lane_h - 2, 2, th["accent"])
    if focus == "loop":
        d.hints((8, 220, 304, 20), ("left right", "Start", "confirm", "Loop off", "back",
                                    "Back"))
    else:
        d.hints((8, 220, 304, 20), ("confirm", "Note", "A D", "Sound", "Q E", "Tab"))

# -- Junior ------------------------------------------------------------------------------------

# 8 x 8 pictures, a character a pixel: '.' clear, else a key of the
# picture's inks (`_INKS`), drawn at 3 to 6 px a pixel. The flag is the
# level's goal; the level's start is the blob placed on the page.
SPRITES = {
    "blob": ("..gggg..", ".gggggg.", "gwkggwkg", "gggggggg", "gggggggg", "gg.gg.gg",
             ".gggggg.", "..g..g.."),
    "coin": ("..yyyy..", ".yYYYYy.", "yYyyyYYy", "yYyYYyYy", "yYyYYyYy", "yYyyyYYy",
             ".yYYYYy.", "..yyyy.."),
    "brick": ("rrrrrrrr", "rRRRrRRR", "rRRRrRRR", "rrrrrrrr", "RRrRRRrR", "RRrRRRrR",
              "rrrrrrrr", "rRRRrRRR"),
    "grass": ("gggggggg", "gGgggGgg", "bbgbbbgb", "bbbbbbbb", "bBbbbbBb", "bbbbbbbb",
              "bbbBbbbb", "bbbbbbbb"),
    "spikes": ("........", "...w....", "...w...w", "..www..w", "..www.ww", ".wwwwwww",
               ".wwwwwww", "kkkkkkkk"),
    "flag": (".wrrrr..", ".wrrrrr.", ".wrrrr..", ".w......", ".w......", ".w......",
             ".w......", "kkk....."),
    "star": ("...yy...", "...yy...", "yyyyyyyy", ".yyyyyy.", "..yyyy..", ".yy..yy.",
             ".y....y.", "........"),
    "drum": ("..wwww..", ".wkkkkw.", "wwwwwwww", "rRrRrRrR", "rRrRrRrR", "rRrRrRrR",
             ".rRrRrR.", "........"),
    "mic": ("...ww...", "..wkkw..", "..wkkw..", "..wkkw..", "w.wwww.w", ".w.ww.w.",
            "...ww...", "..wwww.."),
    "sprout": ("........", "gg....gg", "gGg..gGg", ".gGggGg.", "...gg...", "...gg...",
               "..bbbb..", ".bbbbbb."),
    # the hand of Moy's hints: a finger that taps (drawn in the theme's ink)
    "hand": ("..x.....", "..x.....", "..xxxx..", "..xxxxx.", "x.xxxxxx", "xxxxxxxx",
             ".xxxxxx.", "..xxxx.."),
}


def _inks():
    return {"g": 11, "G": 3, "w": 7, "k": 0, "y": 10, "Y": 9, "r": 4, "R": 8, "b": 4,
            "B": 28}


def sprite(d, name, x, y, s, ink=None):
    inks = _inks()
    inks["x"] = d.th["ink"] if ink is None else ink
    for j, line in enumerate(SPRITES[name]):
        for i, ch in enumerate(line):
            if ch != ".":
                d.cv.rect(x + i * s, y + j * s, s, s, inks[ch])


def sprite_in(d, name, rect, s, ink=None):
    x, y, w, h = rect
    sprite(d, name, x + (w - 8 * s) // 2, y + (h - 8 * s) // 2, s, ink)


def big_icon(d, kind, rect, ink, scale=2):
    """An icon-set picture at a tile's size (the set's masks stop at 24 px)."""
    grow(d, lambda r: d.icon(kind, r, ink), rect, ink, scale)


def big_text(d, text, rect, ink, scale=4):
    """A word or a number at a picture's size, grown as an icon is."""
    grow(d, lambda r: d.label(r, text, ink, 1), rect, ink, scale)


def grow(d, paint, rect, ink, scale):
    """`paint` drawn into a 24 px box off the glass's corner on black, then
    each pixel it inked at least half grown `scale` times in `ink`,
    nearest, centred in `rect`."""
    cv = d.cv
    x, y, w, h = rect
    s = 24
    sx, sy = cv.w - s, cv.h - s
    buf, stride = cv._buf, cv.w * 2

    def word(i, j):
        o = (sy + j) * stride + (sx + i) * 2
        return (buf[o] << 8) | buf[o + 1]

    def lum(v):
        return ((v >> 11) & 31) * 2 + ((v >> 5) & 63) + (v & 31) * 2

    keep = [bytes(buf[(sy + j) * stride + sx * 2:(sy + j) * stride + (sx + s) * 2])
            for j in range(s)]
    cv.rect(sx, sy, s, s, 0)
    cv.rect(sx, sy, 1, 1, ink)
    full = max(1, lum(word(0, 0)))
    cv.rect(sx, sy, s, s, 0)
    paint((sx, sy, s, s))
    on = [[lum(word(i, j)) * 2 >= full for i in range(s)] for j in range(s)]
    for j in range(s):
        o = (sy + j) * stride + sx * 2
        buf[o:o + 2 * s] = keep[j]
    ox, oy = x + (w - s * scale) // 2, y + (h - s * scale) // 2
    for j in range(s):
        for i in range(s):
            if on[j][i]:
                cv.rect(ox + i * scale, oy + j * scale, scale, scale, ink)


def dashed(d, rect, ink=None):
    cv, th = d.cv, d.th
    x, y, w, h = rect
    ink = th["border"] if ink is None else ink
    for k in range(0, w - 8, 10):
        cv.rect(x + 4 + k, y, 6, 2, ink)
        cv.rect(x + 4 + k, y + h - 2, 6, 2, ink)
    for k in range(0, h - 8, 10):
        cv.rect(x, y + 4 + k, 2, 6, ink)
        cv.rect(x + w - 2, y + 4 + k, 2, 6, ink)


# A tile is (kind, picture, number, word): the picture a sprite's name,
# "icon:NAME" (an icon grown to the tile), or one of the drawn pictures
# below ("touch:THING" the blob touching it, "keys_lr", "walk", "score").
T_WALK_KEYS = ("when", "keys_lr", None, "← → held")
T_UP = ("when", "icon:arrow_up", None, "↑ pressed")
T_COIN = ("when", "touch:coin", None, "blob touches a coin")
T_FLAG = ("when", "touch:flag", None, "blob touches the flag")
T_SPIKES = ("when", "touch:spikes", None, "blob touches spikes")
T_START = ("when", "icon:play", None, "level starts")
A_WALK = ("move", "walk", 2, "walk that way")
A_JUMP = ("move", "icon:arrow_up", 3, "jump")
A_SOUND = ("sound", "icon:volume", None, "coin sound")
A_SCORE = ("world", "score", None, "score +1")
A_GONE = ("look", "star", None, "coin goes")
A_NEXT = ("world", "icon:forward", None, "next level")
A_AGAIN = ("world", "icon:retry", None, "level again")
A_MUSIC = ("sound", "icon:music", None, "music on")
A_STOP = ("move", "icon:stop", None, "stop")
A_HIDE = ("look", "icon:eraser", None, "hide")
A_BIG = ("look", "icon:resize", None, "grow")

BLOB_RULES = ((T_WALK_KEYS, [A_WALK]), (T_UP, [A_JUMP]), (T_COIN, [A_SOUND, A_SCORE, A_GONE]),
              (T_FLAG, [A_NEXT]), (T_SPIKES, [A_AGAIN]))
WORLD_RULES = ((T_START, [A_MUSIC]),)


def tile(d, rect, spec=None, on=False, add=False, words=False, flash=False):
    """A picture tile: its kind's fill and edge, the picture in the middle,
    a number tile's dots under it; with words on, its word under it all."""
    cv, th = d.cv, d.th
    x, y, w, h = rect
    if add:
        dashed(d, rect, th["value"] if on else None)
        if on:
            cv.rrect(x + 2, y + 2, w - 4, h - 4, 10, th["selection"])
        big_icon(d, "plus", rect, th["selection_ink"] if on else th["ink_dim"], 1)
        return
    kind, pic, number, word = spec
    fill, edge = Ink.kind(kind)
    cv.rrect(x, y, w, h, 12, fill, ring=th["value"] if on else edge, line=3 if on else 2)
    ph = h - (12 if number else 0)
    s = 5 if w <= 64 else 6
    if pic.startswith("icon:"):
        big_icon(d, pic[5:], (x, y, w, ph), edge, 2)
    elif pic.startswith("touch:"):
        # the contact: the blob and the thing, touching
        sprite(d, "blob", x + w // 2 - 23, y + ph // 2 - 12, 3)
        sprite(d, pic[6:], x + w // 2 - 1, y + ph // 2 - 12, 3)
    elif pic == "keys_lr":
        big_icon(d, "arrow_left", (x + 4, y, w // 2 - 4, ph), edge, 1)
        big_icon(d, "arrow_right", (x + w // 2, y, w // 2 - 4, ph), edge, 1)
    elif pic == "walk":
        big_icon(d, "arrow_left", (x + 4, y - 2, w // 2 - 4, ph), edge, 1)
        big_icon(d, "arrow_right", (x + w // 2, y - 2, w // 2 - 4, ph), edge, 1)
        cv.rect(x + 12, y + ph // 2 + 12, w - 24, 2, edge)
    elif pic == "score":
        # the counter, as the game's corner shows it, gaining one
        sprite(d, "coin", x + 8, y + ph // 2 - 12, 3)
        d.label((x + 30, y + ph // 2 - 14, w - 32, 22), "+1", edge, 1, role="title")
    else:
        sprite_in(d, pic, (x, y, w, ph), s)
    if number:
        dw = 6
        tw = min(number, 5) * (dw + 3) - 3
        for k in range(number):
            row, col = divmod(k, 5)
            cv.circ(x + (w - tw) // 2 + col * (dw + 3) + 3, y + h - 12 + row * 9, 3, edge)
    if words:
        d.label((x - 12, y + h + 1, w + 24, 15), word, th["ink"], 1)
    if flash:
        cv.rrect(x - 4, y - 4, w + 8, h + 8, 14, None, ring=th["value"], line=2)


LEVELS = {
    1: {"bricks": ((3, 4, 3), (6, 2, 2)), "coins": ((3, 3), (4, 3), (6, 1), (7, 1), (2, 4)),
        "spikes": ()},
    2: {"bricks": ((1, 3, 2), (4, 4, 2), (6, 2, 2)), "coins": ((1, 2), (4, 3), (6, 1), (7, 1)),
        "spikes": (3, 4)},
}


def game(d, rect, scene):
    """The live game at 320 x 240, the cart as edited on the level the Map
    has open: its own pictures (the blob at the start, bricks, coins, the
    goal's flag) in a frame. The frame lights in the play ink while the
    game has the keys."""
    cv, th = d.cv, d.th
    x, y, w, h = rect
    lv = LEVELS[scene.get("level", 1)]
    keys = scene.get("keys")
    cv.rrect(x - 4, y - 4, w + 8, h + 8, 12, th["surface_alt"],
             ring=th["play"] if keys else th["border"], line=3 if keys else 2)
    cv.rect(x, y, w, h, 1)
    for k in range(18):
        cv.rect(x + (k * 53) % w, y + (k * 37) % (h - 80) + 8, 2, 2, 13 if k % 3 else 6)
    for i in range(8):
        sprite(d, "spikes" if i in lv["spikes"] else "brick", x + i * 40, y + h - 40, 5)
    for bx, by, n in lv["bricks"]:
        for i in range(n):
            sprite(d, "brick", x + (bx + i) * 40, y + by * 40 - 40, 5)
    for cx_, cy_ in lv["coins"]:
        sprite(d, "coin", x + cx_ * 40 + 8, y + cy_ * 40 - 32, 3)
    sprite(d, "flag", x + 280, y + h - 80, 5)
    sprite(d, "blob", x + 20, y + h - 80, 5)
    sprite(d, "coin", x + 8, y + 8, 2)
    cv.print("x 3", x + 28, y + 10, 7, 1)


class Junior:
    """The Editor's Junior mode on a P4's desk or in the browser console:
    the full-screen Editor's strip kept (its title, the grown-ups' Words
    and Peek code, the window's buttons), a rail of picture tabs over Undo
    and Redo, the work area, the live game with its keys' state and Play,
    Moy."""

    TABS = (("rules", "blocks"), ("paint", "paint"), ("map", "map"), ("music", "music"))
    WORK = (128, DESK_TOP + 12, 548, 600 - DESK_TOP - 24)
    GAME = (688, DESK_TOP + 18, 320, 240)

    def __init__(self, d, scene):
        self.d, self.s = d, scene
        self.words = scene.get("words", False)

    def strip(self):
        """The head without its workspace row: the cart's title stays left,
        the window's buttons right, and between them the grown-ups' two
        controls: Words (every tile's word under it) and Peek code."""
        d = self.d
        th = d.th
        img_bg = th["bar"] if "bar" in th else th["panel"]
        d.cv.rect(150, 0, 870 - 150 + 30, DESK_TOP - 1, img_bg)
        d.chip((672, 6, 64, 28), "Aa", on=self.words)
        d.button((744, 6, 140, 28), "Peek code", glyph="code", on=self.s["tab"] == "peek")

    def frame(self):
        d, th = self.d, self.d.th
        s = self.s
        self.strip()
        d.cv.rect(0, DESK_TOP, 1024, 600 - DESK_TOP, th["panel"])
        # the rail
        d.cv.rect(0, DESK_TOP, 112, 600 - DESK_TOP, th["surface"])
        d.cv.rect(112, DESK_TOP, 1, 600 - DESK_TOP, th["border"])
        tab = {"sounds": "rules", "record": "rules", "peek": "rules"}.get(s["tab"], s["tab"])
        for i, (key, icon) in enumerate(self.TABS):
            r = (12, DESK_TOP + 14 + i * 100, 88, 88)
            on = key == tab
            d.cv.rrect(r[0], r[1], r[2], r[3], 14, th["selection"] if on else th["surface_alt"],
                       ring=th["value"] if on else th["border"], line=2)
            big_icon(d, icon, r, th["selection_ink"] if on else th["ink"], 2)
            if s.get("focus") == ("rail", i):
                d.ring(r, 14)
        for i, (g, live) in enumerate((("undo", True), ("redo", s.get("redo", False)))):
            r = (12, 452 + i * 72, 88, 64)
            pressed = g == "undo" and s.get("undone")
            d.cv.rrect(r[0], r[1], r[2], r[3], 14, th["selection"] if pressed else
                       th["surface_alt"], ring=th["border"], line=2)
            big_icon(d, g, r, th["selection_ink"] if pressed else
                     (th["ink"] if live else th["ink_dim"]), 2)
        # the game, its keys' state, Play
        gx, gy, gw, gh = self.GAME
        game(d, self.GAME, s)
        if s.get("restart"):
            # an edit restarts the level from its start
            r = (gx + gw - 64, gy + 6, 58, 28)
            d.cv.rrect(r[0], r[1], r[2], r[3], 14, th["surface"], ring=th["value"])
            d.icon("retry", (r[0] + 4, r[1] + 4, 20, 20), th["value"])
            self.level_dots(r[0] + 30, r[1] + 14, s.get("level", 1), th["value"])
        self.keys_pill((gx - 4, gy + gh + 10, gw + 8, 34))
        pr = (gx - 4, gy + gh + 54, gw + 8, 70)
        d.cv.rrect(pr[0], pr[1], pr[2], pr[3], 18, th["play"])
        ink = th["panel"]
        big_icon(d, "play", (pr[0] + 70, pr[1], 70, pr[3]), ink, 2)
        big_icon(d, "resize", (pr[0] + 146, pr[1], 40, pr[3]), ink, 1)
        big_icon(d, "map", (pr[0] + 196, pr[1], 40, pr[3]), ink, 1)
        for k in range(s.get("level", 1)):
            d.cv.circ(pr[0] + 248 + k * 16, pr[1] + pr[3] // 2, 5, ink)
        if s.get("focus") == "play":
            d.ring(pr, 18)
        if s.get("pad_hints"):
            d.hints((gx - 8, 470, 344, 24), s["pad_hints"], desk=True)
        else:
            self.moy(s.get("hint", ("hand", "tile")))

    def level_dots(self, x, y, n, ink):
        for k in range(n):
            self.d.cv.circ(x + 4 + k * 10, y, 3, ink)

    def keys_pill(self, r):
        """Where the keys go: to the game once it is tapped or clicked
        ("game has the keys", the frame in the play ink); else to the
        editor, and the pill says how to give them to the game."""
        d, th = self.d, self.d.th
        x, y, w, h = r
        keys = self.s.get("keys")
        d.cv.rrect(x, y, w, h, h // 2, th["surface_alt"],
                   ring=th["play"] if keys else th["border"], line=2)
        ink = th["play"] if keys else th["ink_dim"]
        if keys:
            d.icon("play", (x + 12, y + 6, 22, 22), ink)
            d.icon("key", (x + 38, y + 6, 22, 22), ink)
            d.label((x + 66, y, w - 76, h), "game has the keys", ink)
        else:
            sprite(d, "hand", x + 14, y + 5, 3, ink)
            d.icon("game", (x + 42, y + 6, 22, 22), ink)
            d.label((x + 70, y, w - 80, h), "tap the game to play it", ink)

    def moy(self, hint):
        d, th = self.d, self.d.th
        mx, my = 1024 - 84, 600 - 84
        from runtime import iconsets
        img = iconsets.pixel_image("moy", None)
        if img is not None:
            d.cv.spr(img, mx, my, 4)
        bx, by, bw, bh = mx - 124, my - 30, 112, 64
        d.cv.rrect(bx, by, bw, bh, 14, th["surface_alt"], ring=th["border"], line=2)
        d.cv.tri(bx + bw - 2, by + bh - 26, bx + bw - 2, by + bh - 12, bx + bw + 12,
                 by + bh - 16, th["surface_alt"])
        a, b = hint
        if b == "tile":
            fill, edge = Ink.kind("when")
            d.cv.rrect(bx + 16, by + 18, 30, 30, 6, fill, ring=edge, line=2)
            d.icon("plus", (bx + 19, by + 21, 24, 24), edge)
        elif b in SPRITES:
            sprite_in(d, b, (bx + 10, by + 10, 44, 44), 4)
        else:
            d.icon(b, (bx + 14, by + 14, 36, 36), th["ink"])
        if a == "hand":
            sprite(d, "hand", bx + 62, by + 14, 4, th["value"])
        else:
            d.icon(a, (bx + 58, by + 16, 40, 34), th["value"])

    def held(self, rect, word):
        """Tap-and-hold on a tile: the finger on it and its word over it."""
        d, th = self.d, self.d.th
        x, y, w, h = rect
        tw = d.text_w(word) + 24
        bx, by = x + w // 2 - tw // 2, y + h + 10
        d.cv.shadow(bx, by, tw, 30, 10, 0, 120, 8, 0, 3)
        d.cv.rrect(bx, by, tw, 30, 10, th["surface"], ring=th["value"], line=2)
        d.cv.tri(x + w // 2 - 7, by + 1, x + w // 2 + 7, by + 1, x + w // 2, by - 7,
                 th["value"])
        d.label((bx, by, tw, 30), word, th["ink"], 1)
        sprite(d, "hand", x + w // 2 - 4, y + h // 2 - 4, 4, th["ink"])

    # -- the tabs --------------------------------------------------------------------------

    STRIP_H, TILE = 78, 60

    def whose(self, y, who):
        """Whose rules the page holds: a tab a thing of the cart (the blob,
        the coin, the level itself), the open one wide with its rules'
        mark."""
        d, th = self.d, self.d.th
        x = self.WORK[0]
        tabs = (("blob", "Blob's rules"), ("coin", "Coin's rules"), ("map", "The level's rules"))
        tx = x
        for key, word in tabs:
            on = key == who
            w = (self.words and on) and 230 or (150 if on else 64)
            d.cv.rrect(tx, y, w, 44, 12, th["selection"] if on else th["surface_alt"],
                       ring=th["value"] if on else th["border"], line=2)
            ink = th["selection_ink"] if on else th["ink"]
            if key == "map":
                d.icon("map", (tx + 8, y + 8, 28, 28), ink)
            else:
                sprite(d, key, tx + 10, y + 6, 4)
            if on:
                d.icon("blocks", (tx + 50, y + 10, 24, 24), ink)
                if self.words:
                    d.label((tx + 80, y, w - 88, 44), word, ink)
                else:
                    big_icon(d, "arrow_right", (tx + 80, y, 24, 44), ink, 1)
                    d.cv.rrect(tx + 110, y + 12, 20, 20, 5, Ink.kind("when")[0],
                               ring=Ink.kind("when")[1])
            tx += w + 10

    def strips(self, rules, y0, edit=None, picked=None, flash=None, focus=None, more=True):
        """A strip a rule, read left to right: the trigger, an arrow, the
        actions, a dashed + where the next action goes; a "+ rule" strip
        under the last."""
        d, th = self.d, self.d.th
        x, y, w, h = self.WORK
        sy = y0
        T, SH = self.TILE, self.STRIP_H
        tops = []
        for i, (when, acts) in enumerate(rules):
            edited = edit == i
            d.cv.rrect(x, sy, w, SH, 14, th["surface"],
                       ring=th["value"] if edited else th["border"], line=2 if edited else 1)
            ty = sy + (3 if self.words else 9)
            tx = x + 12
            tile(d, (tx, ty, T, T), when, words=self.words, on=focus == (i, 0))
            tx += T + 6
            big_icon(d, "arrow_right", (tx, ty, 26, T), th["ink_dim"], 1)
            tx += 32
            for j, a in enumerate(acts):
                tile(d, (tx, ty, T, T), a, on=picked == (i, j + 1) or focus == (i, j + 1),
                     words=self.words, flash=flash == (i, j + 1))
                if focus == (i, j + 1):
                    d.ring((tx, ty, T, T), 12)
                tx += T + 8
            tile(d, (tx, ty, T, T), add=True, on=picked == (i, "+"))
            tops.append((sy, tx))
            sy += SH + 8
        if not more:
            return tops
        # the next rule's strip
        r = (x, sy, w, 40)
        dashed(d, r)
        big_icon(d, "plus", (x + 12, sy, 24, 40), th["ink_dim"], 1)
        d.cv.rrect(x + 44, sy + 10, 20, 20, 5, Ink.kind("when")[0], ring=Ink.kind("when")[1])
        big_icon(d, "arrow_right", (x + 70, sy, 24, 40), th["ink_dim"], 1)
        if self.words:
            d.label((x + 100, sy, 200, 40), "a new rule", th["ink_dim"])
        return tops

    def rules(self):
        """Rules: whose rules these are, then a strip a rule."""
        s = self.s
        y = self.WORK[1]
        who = s.get("who", "blob")
        self.whose(y, who)
        rules = BLOB_RULES if who == "blob" else WORLD_RULES
        return self.strips(rules, y + 54, edit=s.get("edit"), picked=s.get("picked"),
                           flash=s.get("flash"), focus=s.get("focus"))

    def picker(self):
        """The + of a rule opened: a panel hanging under that strip, its
        notch at the +, offering only what is legal there (after a trigger,
        actions; a trigger's own slot offers triggers), and the bin."""
        d, th = self.d, self.d.th
        tops = self.rules()
        x, y, w, h = self.WORK
        i = self.s["picked"][0]
        sy, px_ = tops[i]
        py = sy + self.STRIP_H + 12
        acts = (A_WALK, A_JUMP, A_STOP, A_SOUND, A_MUSIC, A_GONE, A_HIDE, A_BIG, A_SCORE,
                A_NEXT, A_AGAIN)
        T = 64
        pw, ph = w, 2 * (T + 10) + 24
        d.cv.shadow(x, py, pw, ph, 16, 0, 150, 14, 0, 5)
        d.cv.rrect(x, py, pw, ph, 16, th["surface"], ring=th["value"], line=2)
        nx = px_ + self.TILE // 2
        d.cv.tri(nx - 10, py + 1, nx + 10, py + 1, nx, py - 10, th["value"])
        for k, a in enumerate(acts):
            col, row = k % 7, k // 7
            tile(d, (x + 12 + col * (T + 10), py + 12 + row * (T + 10), T, T), a)
        # the bin: from a tile it removes that tile, from a +, the rule
        r = (x + 12 + 6 * (T + 10), py + 12 + (T + 10), T, T)
        d.cv.rrect(r[0], r[1], r[2], r[3], 12, th["surface_alt"], ring=th["danger"], line=2)
        big_icon(d, "trash", r, th["danger"], 2)

    def number(self):
        """The number picker hanging under the edited strip (the strip, its
        trigger and its tile stay in view): the number big, and ten cells of
        dots in two rows of five, each cell 64 px."""
        d, th = self.d, self.d.th
        tops = self.rules()
        x, y, w, h = self.WORK
        i, j = self.s["picked"]
        n = self.s.get("n", 3)
        sy, _px = tops[i]
        py = sy + self.STRIP_H + 12
        C, G = 64, 8
        pw, ph = 16 + 112 + 16 + 5 * (C + G) - G + 16, 2 * (C + G) - G + 32
        px = x
        d.cv.shadow(px, py, pw, ph, 16, 0, 150, 14, 0, 5)
        d.cv.rrect(px, py, pw, ph, 16, th["surface"], ring=th["value"], line=2)
        tx = x + 12 + (self.TILE + 6) + 32 + (j - 1) * (self.TILE + 8) + self.TILE // 2
        d.cv.tri(tx - 10, py + 1, tx + 10, py + 1, tx, py - 10, th["value"])
        _fill, edge = Ink.kind("move")
        # the number, big
        nb = (px + 16, py + 16, 112, ph - 32)
        d.cv.rrect(nb[0], nb[1], nb[2], nb[3], 14, th["selection"])
        big_text(d, str(n), nb, th["selection_ink"], 5)
        gx = px + 16 + 112 + 16
        for k in range(10):
            row, col = divmod(k, 5)
            r = (gx + col * (C + G), py + 16 + row * (C + G), C, C)
            on = k + 1 == n
            d.cv.rrect(r[0], r[1], r[2], r[3], 12, th["selection"] if on else th["surface_alt"],
                       ring=th["value"] if on else th["border"], line=2)
            m = k + 1
            for q in range(m):
                rr, cc = divmod(q, 5)
                cols = min(m, 5)
                d.cv.circ(r[0] + (C - (cols * 10 - 4)) // 2 + cc * 10 + 3,
                          r[1] + (C // 2 if m <= 5 else C // 2 - 6) + rr * 12, 4,
                          th["selection_ink"] if on else edge)

    def peek(self):
        """Peek code, for a grown-up: the strip picked in Rules over the
        cart's code, read only, the `if` that strip compiled to lit; then
        the grow tile (open the cart in the full Editor) and when the way
        back stays open."""
        d, th = self.d, self.d.th
        x, y, w, h = self.WORK
        d.cv.rrect(x, y, w, 44, 12, th["surface_alt"], ring=th["border"])
        d.icon("lock", (x + 12, y + 10, 24, 24), th["ink_dim"])
        d.label((x + 44, y, 300, 44), "The cart's code, read only", th["ink"])
        d.icon_button((x + w - 44, y + 8, 30, 28), "close")
        saved = self.words
        self.words = False
        self.strips(BLOB_RULES[2:3], y + 54, edit=0, more=False)
        self.words = saved
        cy = y + 54 + self.STRIP_H + 4
        ch = 266
        d.cv.rrect(x, cy, w, ch, 10, th["surface"], ring=th["border"])
        lines = (
            "def blob_rules(blob):",
            "    if btn(\"left\") or btn(\"right\"):",
            "        blob.walk(2)",
            "    if btnp(\"up\"):",
            "        blob.jump(3)",
            "    if blob.touches(\"coin\"):",
            "        sfx(1)",
            "        score.add(1)",
            "        blob.touched.hide()",
            "    if blob.touches(\"flag\"):",
            "        next_level()",
        )
        from runtime import ui_font
        was = ui_font.print_face("mono")
        lh = 22
        for k, t in enumerate(lines):
            ly = cy + 10 + k * lh
            if 5 <= k <= 8:
                d.cv.rect(x + 2, ly, w - 4, lh, th["selection"])
                if k == 5:
                    d.cv.rect(x + 2, ly, 4, 4 * lh, th["value"])
            ink = th["selection_ink"] if 5 <= k <= 8 else th["ink"]
            d.label((x + 8, ly, 28, lh), str(k + 12), th["ink_dim"] if not 5 <= k <= 8 else ink, 2)
            d.label((x + 44, ly, w - 52, lh), t, ink)
        ui_font.print_font(was)
        # the grow tile, and the way back
        gy = cy + ch + 8
        r = (x, gy, 64, 64)
        fill, edge = Ink.kind("world")
        d.cv.rrect(r[0], r[1], r[2], r[3], 12, fill, ring=edge, line=2)
        sprite_in(d, "sprout", r, 6)
        d.label((x + 76, gy + 4, w - 80, 22), "Grow: open this cart in the full Editor",
                th["ink"])
        d.label((x + 76, gy + 26, w - 80, 20), "Back to Junior stays offered while Junior",
                th["ink_dim"])
        d.label((x + 76, gy + 44, w - 80, 20), "can read every rule the code holds.",
                th["ink_dim"])

    def paint(self):
        """Paint: three tools at 80 px (the eraser last, as on Map), the
        mirror apart as a switch that shows on or off, one big sprite of
        fat pixels with the mirror's line, 12 swatches of MOY64, the cart's
        things in a row."""
        d, th = self.d, self.d.th
        x, y, w, h = self.WORK
        mirror = self.s.get("mirror", True)
        for i, t in enumerate(("pencil", "bucket", "eraser")):
            r = (x + i * 92, y, 80, 80)
            on = i == 0
            d.cv.rrect(r[0], r[1], r[2], r[3], 14, th["selection"] if on else th["surface_alt"],
                       ring=th["value"] if on else th["border"], line=2)
            big_icon(d, t, r, th["selection_ink"] if on else th["ink"], 2)
        # the mirror: a switch, its knob and its picture
        r = (x + 3 * 92 + 24, y, 140, 80)
        d.cv.rrect(r[0], r[1], r[2], r[3], 14, th["surface_alt"], ring=th["border"], line=2)
        big_icon(d, "mirror", (r[0], r[1], 70, 80), th["ink"], 2)
        sw = (r[0] + 76, r[1] + 26, 52, 28)
        d.cv.rrect(sw[0], sw[1], sw[2], sw[3], 14, th["play"] if mirror else th["border"])
        d.cv.circ(sw[0] + (38 if mirror else 14), sw[1] + 14, 10, 7)
        self.mirror_rect = r
        # the sprite, a pixel 36 px
        s = 36
        sx, sy = x + 8, y + 96
        d.cv.rrect(sx - 6, sy - 6, 8 * s + 12, 8 * s + 12, 12, th["surface"], ring=th["border"])
        for j in range(8):
            for i in range(8):
                ch = SPRITES["blob"][j][i]
                c = _inks()[ch] if ch != "." else (th["surface_alt"] if (i + j) % 2 else
                                                   th["surface"])
                d.cv.rect(sx + i * s, sy + j * s, s - 1, s - 1, c)
        if mirror:
            for k in range(0, 8 * s, 12):
                d.cv.rect(sx + 4 * s - 2, sy + k, 3, 7, th["value"])
        # the swatches
        sw_ = (11, 3, 12, 1, 10, 9, 8, 14, 4, 7, 6, 0)
        bx = sx + 8 * s + 24
        for k, c in enumerate(sw_):
            cx = bx + (k % 3) * 66 + 30
            cy = sy + (k // 3) * 72 + 34
            if c == 11:
                d.cv.circ(cx, cy, 30, th["value"])
                d.cv.circ(cx, cy, 27, th["panel"])
            d.cv.circ(cx, cy, 24, c)
            if c in (0, 1):
                d.cv.circb(cx, cy, 24, th["border"])
        ty = y + h - 92
        d.cv.rrect(x, ty, w, 92, 14, th["surface_alt"], ring=th["border"])
        for i, name in enumerate(("blob", "coin", "brick", "grass", "spikes", "flag")):
            r = (x + 12 + i * 88, ty + 10, 72, 72)
            on = i == 0
            d.cv.rrect(r[0], r[1], r[2], r[3], 12, th["selection"] if on else th["surface"],
                       ring=th["value"] if on else th["border"], line=2)
            sprite_in(d, name, r, 6)
        if self.s.get("hold") == "mirror":
            self.held(self.mirror_rect, "mirror: on" if mirror else "mirror: off")

    def map(self):
        """Map: the levels as thumbnails (the open one plays in the game's
        frame), a + that makes a level with ground, a start and a goal; the
        page under them (the blob placed is the start, the flag the goal);
        the stamps in a tray, the eraser last."""
        d, th = self.d, self.d.th
        s = self.s
        x, y, w, h = self.WORK
        lvl = s.get("level", 1)
        for i in range(4):
            r = (x + i * 138, y, 128, 84)
            if i == 3:
                dashed(d, r)
                # a new level comes made: ground, the blob at its start, the flag
                d.shade((r[0] + 10, r[1] + 52, r[2] - 20, 8), 4, 140)
                sprite(d, "blob", r[0] + 16, r[1] + 36, 2)
                sprite(d, "flag", r[0] + r[2] - 34, r[1] + 36, 2)
                big_icon(d, "plus", (r[0], r[1] + 6, r[2], 30), th["ink_dim"], 1)
                continue
            on = i + 1 == lvl
            d.cv.rrect(r[0] - 3, r[1] - 3, r[2] + 6, r[3] + 6, 12,
                       th["selection"] if on else th["surface_alt"],
                       ring=th["value"] if on else th["border"], line=2)
            d.cv.rect(r[0] + 6, r[1] + 6, r[2] - 12, r[3] - 26, 1)
            d.cv.rect(r[0] + 6, r[1] + r[3] - 28, r[2] - 12, 8, 4)
            for k in range(i + 2):
                d.cv.rect(r[0] + 20 + k * 26, r[1] + 22 + (k % 2) * 10, 16, 5, 4)
                d.cv.circ(r[0] + 28 + k * 26, r[1] + 15 + (k % 2) * 10, 3, 10)
            d.cv.rect(r[0] + 12, r[1] + r[3] - 36, 6, 6, 11)
            d.cv.rect(r[0] + r[2] - 20, r[1] + r[3] - 38, 3, 10, 8)
            self.level_dots(r[0] + r[2] // 2 - 5 * (i + 1), r[1] + r[3] - 10, i + 1,
                            th["selection_ink"] if on else th["ink_dim"])
        py = y + 100
        cs = 32
        cols, rows = 17, 9
        pw = cols * cs
        px = x + (w - pw) // 2
        d.cv.rect(px, py, pw, rows * cs, 1)
        for i in range(1, cols):
            d.shade((px + i * cs, py, 1, rows * cs), 7, 18)
        for j in range(1, rows):
            d.shade((px, py + j * cs, pw, 1), 7, 18)
        lv = LEVELS[lvl]
        for i in range(cols):
            spike = (i // 2) in lv["spikes"]
            sprite(d, "spikes" if spike else "grass", px + i * cs, py + 8 * cs, 4)
        for bx, by, n in lv["bricks"]:
            for i in range(2 * n):
                sprite(d, "brick", px + (2 * bx + i) * cs, py + (2 * by - 2) * cs, 4)
        for cx_, cy_ in lv["coins"]:
            sprite(d, "coin", px + 2 * cx_ * cs + 4, py + min(7, 2 * cy_ - 1) * cs + 4, 3)
        sprite(d, "blob", px + cs, py + 7 * cs, 4)
        sprite(d, "flag", px + 15 * cs, py + 7 * cs, 4)
        fl = s.get("flash_cell")
        if fl:
            i, j = fl
            sprite(d, "coin", px + i * cs + 4, py + j * cs + 4, 3)
            d.cv.rrect(px + i * cs - 4, py + j * cs - 4, cs + 8, cs + 8, 8, None,
                       ring=th["value"], line=3)
            d.icon("spark", (px + i * cs + cs, py + j * cs - 18, 20, 20), th["value"])
        else:
            d.cv.rectb(px + 8 * cs, py + 3 * cs, cs, cs, th["value"])
            d.cv.rectb(px + 8 * cs + 1, py + 3 * cs + 1, cs - 2, cs - 2, th["value"])
        ty = y + h - 92
        d.cv.rrect(x, ty, w, 92, 14, th["surface_alt"], ring=th["border"])
        for i, name in enumerate(("brick", "grass", "coin", "spikes", "flag", "blob", "eraser")):
            r = (x + 10 + i * 76, ty + 12, 68, 68)
            on = i == 0
            d.cv.rrect(r[0], r[1], r[2], r[3], 12, th["selection"] if on else th["surface"],
                       ring=th["value"] if on else th["border"], line=2)
            if name == "eraser":
                big_icon(d, "eraser", r, th["ink"], 2)
            else:
                sprite_in(d, name, r, 6)

    CHORDS = (("C", (60, 64, 67)), ("F", (65, 69, 72)), ("G", (67, 71, 74)), ("Am", (69, 72, 76)))
    MUSIC = (0, 0, 1, 1, 3, 3, 2, 2)       # the 8 beats' chords (indices into CHORDS)
    DRUMS = (1, 0, 2, 0, 1, 1, 2, 0)       # 0 none, 1 boom, 2 tap

    def music(self):
        """Music: four chord tiles in one key, each its hue, a touched one
        sounding; Hear, which plays the song with its beat's playhead
        moving; an 8-beat strip a chord a beat; a drum row; three
        instruments and the drums' switch."""
        d, th = self.d, self.d.th
        x, y, w, h = self.WORK
        for i, (name, notes) in enumerate(self.CHORDS):
            r = (x + i * 106, y, 96, 96)
            ink = Ink.chord(i)
            on = i == self.s.get("chord", 3)
            d.cv.rrect(r[0], r[1], r[2], r[3], 16, th["selection"] if on else th["surface_alt"],
                       ring=ink, line=3 if on else 2)
            for k in range(3):
                cy = r[1] + 66 - k * 16
                d.cv.oval(r[0] + 26 + k * 6, cy - 6, 18, 12, ink)
            d.cv.rect(r[0] + 42, r[1] + 20, 3, 46, ink)
            d.label((r[0] + 54, r[1] + 8, 36, 20), name, th["ink"] if not on else
                    th["selection_ink"], 2, role="title")
            if on:
                # touched, it sounds
                d.icon("volume", (r[0] + 56, r[1] + 64, 28, 24), th["selection_ink"])
        # Hear: the song on, its playhead moving
        hear = self.s.get("hear", True)
        r = (x + 4 * 106 + 4, y, w - 4 * 106 - 4, 96)
        d.cv.rrect(r[0], r[1], r[2], r[3], 16, th["play"] if hear else th["surface_alt"],
                   ring=th["play"] if hear else th["border"], line=2)
        big_icon(d, "pause" if hear else "play", (r[0], r[1] - 8, r[2], r[3]),
                 th["panel"] if hear else th["ink"], 2)
        if self.words:
            d.label((r[0], r[1] + r[3] - 24, r[2], 20), "Hear", th["panel"] if hear else
                    th["ink"], 1)
        by = y + 118
        bw = 64
        d.cv.rrect(x, by, w, 150, 14, th["surface"], ring=th["border"])
        head = self.s.get("beat", 4)
        for b in range(8):
            r = (x + 12 + b * 66, by + 12, bw - 4, 80)
            c = self.MUSIC[b]
            ink = Ink.chord(c)
            d.cv.rrect(r[0], r[1], r[2], r[3], 12, ink)
            if hear and b == head:
                d.cv.rrect(r[0] - 3, r[1] - 3, r[2] + 6, r[3] + 6, 14, None, ring=th["ink"],
                           line=3)
            d.label((r[0], r[1] + 26, r[2], 28), self.CHORDS[c][0], th["panel"], 1,
                    role="title")
            dr = self.DRUMS[b]
            rr = (r[0] + 8, by + 104, r[2] - 16, 38)
            d.cv.rrect(rr[0], rr[1], rr[2], rr[3], 10,
                       th["surface_alt"] if not dr else Ink.kind("move")[0],
                       ring=th["border"] if not dr else Ink.kind("move")[1], line=2)
            if dr == 1:
                d.cv.circ(rr[0] + rr[2] // 2, rr[1] + 19, 11, Ink.kind("move")[1])
            elif dr == 2:
                d.cv.circ(rr[0] + rr[2] // 2, rr[1] + 19, 5, Ink.kind("move")[1])
        if hear:
            # the playhead: a line through the beat that sounds, its mark above
            hx = x + 12 + head * 66 + (bw - 4) // 2
            d.cv.tri(hx - 9, by - 14, hx + 9, by - 14, hx, by - 3, th["ink"])
        iy = by + 168
        names = (("piano", 5), ("game", 0), ("flute", 1))
        for i, (n, wv) in enumerate(names):
            r = (x + i * 120, iy, 108, 92)
            on = i == 0
            d.cv.rrect(r[0], r[1], r[2], r[3], 14, th["selection"] if on else th["surface_alt"],
                       ring=th["value"] if on else th["border"], line=2)
            self.instrument(n, r, th["selection_ink"] if on else th["ink"])
        r = (x + 3 * 120 + 8, iy, w - 3 * 120 - 8, 92)
        d.cv.rrect(r[0], r[1], r[2], r[3], 14, th["surface_alt"], ring=th["border"], line=2)
        sprite_in(d, "drum", (r[0], r[1], 90, r[3]), 6)
        sw = (r[0] + 100, r[1] + 32, 60, 30)
        d.cv.rrect(sw[0], sw[1], sw[2], sw[3], 15, th["play"])
        d.cv.circ(sw[0] + 44, sw[1] + 15, 11, 7)

    def instrument(self, name, r, ink):
        cv = self.d.cv
        x, y, w, h = r
        if name == "piano":
            for k in range(5):
                cv.rect(x + 20 + k * 14, y + 22, 12, 48, 7)
            for k in (0, 1, 3):
                cv.rect(x + 29 + k * 14, y + 22, 8, 28, 0)
        elif name == "game":
            cv.rrect(x + 22, y + 26, 64, 40, 12, ink)
            cv.rect(x + 34, y + 42, 14, 4, self.d.th["surface_alt"])
            cv.rect(x + 39, y + 37, 4, 14, self.d.th["surface_alt"])
            cv.circ(x + 68, y + 40, 4, self.d.th["surface_alt"])
            cv.circ(x + 76, y + 50, 4, self.d.th["surface_alt"])
        else:
            cv.rrect(x + 14, y + 42, 80, 10, 5, ink)
            for k in range(4):
                cv.circ(x + 34 + k * 14, y + 47, 2, self.d.th["surface_alt"])

    def sounds(self):
        """A sound tile's picker, over Rules: the ready sounds, each a tile
        that plays as it is touched, and the microphone's tile (veiled
        where the board has no microphone); the cart's recordings under
        them, each a sound of the cart's bank."""
        d, th = self.d, self.d.th
        self.rules()
        x, y, w, h = self.WORK
        d.shade((x - 16, DESK_TOP, w + 32 + (1024 - x - w - 16), 600 - DESK_TOP), 0, 140)
        pw, ph = 520, 330
        px, py = x + (w - pw) // 2 + 120, y + 60
        d.cv.shadow(px, py, pw, ph, 18, 0, 140, 16, 0, 6)
        d.cv.rrect(px, py, pw, ph, 18, th["surface"], ring=th["border"], line=2)
        ready = (("blob", "arrow_up"), ("coin", None), ("star", None), ("spikes", None),
                 ("flag", None), ("drum", None), ("blob", "heart"), ("sprout", None))
        for i, (pic, extra) in enumerate(ready):
            r = (px + 16 + (i % 4) * 100, py + 16 + (i // 4) * 100, 88, 88)
            on = i == 1
            fill, edge = Ink.kind("sound")
            d.cv.rrect(r[0], r[1], r[2], r[3], 14, th["selection"] if on else fill,
                       ring=th["value"] if on else edge, line=3 if on else 2)
            sprite_in(d, pic, (r[0], r[1], r[2] - (20 if extra else 0), r[3]), 6)
            if extra:
                d.icon(extra, (r[0] + r[2] - 30, r[1] + 8, 24, 24), edge)
            for k in range(3):
                hh = (6, 12, 8)[k]
                d.cv.rect(r[0] + 10 + k * 6, r[1] + r[3] - 10 - hh, 4, hh, edge)
        mic_ok = self.s.get("mic", True)
        r = (px + 16 + 4 * 100, py + 16, 88, 188)
        d.cv.rrect(r[0], r[1], r[2], r[3], 14, th["surface_alt"],
                   ring=th["danger"] if mic_ok else th["border"], line=2)
        if mic_ok:
            d.cv.circ(r[0] + 44, r[1] + 70, 32, th["danger"])
            sprite_in(d, "mic", (r[0], r[1] + 34, 88, 72), 5)
        else:
            d.cv.circ(r[0] + 44, r[1] + 70, 32, th["border"])
            sprite_in(d, "mic", (r[0], r[1] + 34, 88, 72), 5)
            d.shade((r[0] + 2, r[1] + 2, r[2] - 4, r[3] - 4), th["surface_alt"], 150, 12)
            d.cv.line(r[0] + 18, r[1] + 40, r[0] + 70, r[1] + 100, th["ink_dim"])
            d.cv.line(r[0] + 19, r[1] + 40, r[0] + 71, r[1] + 100, th["ink_dim"])
        ry = py + 16 + 210
        for k in range(4):
            rr = (px + 16 + k * 100, ry, 88, 88)
            if k == 0:
                fill, edge = Ink.kind("sound")
                d.cv.rrect(rr[0], rr[1], rr[2], rr[3], 14, fill, ring=edge, line=2)
                sprite_in(d, "mic", (rr[0], rr[1], rr[2], rr[3] - 16), 5)
                for j in range(9):
                    hh = (4, 9, 14, 8, 12, 6, 10, 5, 3)[j]
                    d.cv.rect(rr[0] + 14 + j * 7, rr[1] + 76 - hh, 4, hh, edge)
            else:
                tile(d, rr, add=True)
        d.icon_button((px + pw - 56, py + ph - 56, 40, 40), "close")

    def record(self):
        """Recording a sound: the big record button turned stop, the level
        as it comes in, the seconds left; then hear it, keep it or again."""
        d, th = self.d, self.d.th
        self.rules()
        x, y, w, h = self.WORK
        d.shade((x - 16, DESK_TOP, 1024 - x + 16, 600 - DESK_TOP), 0, 140)
        pw, ph = 520, 330
        px, py = x + (w - pw) // 2 + 120, y + 60
        d.cv.shadow(px, py, pw, ph, 18, 0, 140, 16, 0, 6)
        d.cv.rrect(px, py, pw, ph, 18, th["surface"], ring=th["border"], line=2)
        cx, cy = px + 110, py + 130
        d.cv.circ(cx, cy, 70, th["danger"])
        d.cv.circ(cx, cy, 58, th["surface"])
        d.cv.circ(cx, cy, 50, th["danger"])
        d.cv.rrect(cx - 18, cy - 18, 36, 36, 6, 7)
        lv = (3, 6, 12, 22, 34, 40, 30, 44, 52, 38, 26, 30, 46, 36, 20, 10, 6, 4)
        lx = px + 210
        for k, v in enumerate(lv):
            d.cv.rrect(lx + k * 15, cy - v, 10, 2 * v, 4, th["danger"] if k < 14 else
                       th["border"])
        d.cv.rrect(px + 210, py + 230, 280, 12, 6, th["surface_alt"])
        d.cv.rrect(px + 210, py + 230, 196, 12, 6, th["danger"])
        for i, (g, k) in enumerate((("play", "normal"), ("check", "primary"),
                                    ("retry", "normal"))):
            r = (px + 40 + i * 160, py + ph - 76, 120, 56)
            d.cv.rrect(r[0], r[1], r[2], r[3], 16, th["surface_alt"], ring=th["border"])
            big_icon(d, g, r, th["ink_dim"], 2)
        d.cv.rrect(px + pw - 110, py + 18, 92, 26, 13, th["danger"])
        d.cv.circ(px + pw - 94, py + 31, 5, 7)
        d.label((px + pw - 84, py + 18, 60, 26), "REC", 7, 1)

    def draw(self):
        self.frame()
        getattr(self, self.s.get("draw", self.s["tab"]))()


# -- the scenes ------------------------------------------------------------------------------

DESK, HANDHELD = L.DESK, L.HANDHELD
N, ND = ("dark",), ("dark", "light")
PAD = ("confirm", "Pick", "back", "Back", "left right", "Tile", "up down", "Rule")


def _junior(ws, sc):
    d = D(ws, touch=sc.get("touch", True))
    Junior(d, sc).draw()
    d.draw_rings()


def _grown(ws, sc):
    """A cart grown out of Junior, open in the full Editor: the band over
    its page offers the way back while Junior can read every line, and
    says why not once it cannot."""
    d = D(ws)
    th = d.th
    y, h = DESK_TOP, 44
    d.cv.rect(0, y, 1024, h, th["surface_alt"])
    d.cv.rect(0, y + h, 1024, 1, th["border"])
    sprite(d, "sprout", 14, y + 6, 4)
    ok = sc.get("readable", False)
    if ok:
        d.label((56, y, 600, h), "Junior can read every line of this cart.", th["ink"])
        d.button((1024 - 196, y + 8, 180, 28), "Back to Junior", "primary")
    else:
        d.icon("warn", (54, y + 12, 20, 20), th["danger"])
        d.label((80, y, 700, h), "Back to Junior is off: line 23's while loop has no tile "
                "in Junior.", th["ink"])
        d.button((1024 - 196, y + 8, 180, 28), "Back to Junior", disabled=True)
        d.button((1024 - 340, y + 8, 132, 28), "Show line", glyph="code")
    d.draw_rings()


def _swap(sc):
    """The scene's own bank and song in place of the mock cart's, while it
    draws (a copy made, a song emptied)."""
    global SONG, SOUNDS
    was = SONG, SOUNDS
    if "song" in sc:
        SONG = sc["song"]
    if "sounds" in sc:
        SOUNDS = sc["sounds"]
    return was


def _music(fn):
    def draw(ws, sc):
        global SONG, SOUNDS
        was = _swap(sc)
        try:
            d = D(ws, touch=sc.get("touch", False))
            fn(d, sc)
            d.draw_rings()
        finally:
            SONG, SOUNDS = was
    return draw


def _with_copy():
    """The bank after Make a copy on row 5's Lead: "Lead 2", that slot's."""
    lead2 = dict(SOUNDS[0], name="Lead 2")
    sounds = SOUNDS + [lead2]
    song = [tuple(row) for row in SONG]
    song[4] = (len(sounds) - 1,) + song[4][1:]
    return sounds, song


_COPY_SOUNDS, _COPY_SONG = _with_copy()

SCENES = {
    # the full Music editor: the song (lanes over one grid), a sound alone, a loop
    "music_desk-song": (DESK, ND, _music(desk_song), {"sel": (4, 0), "view": (3, 7)}),
    "music_desk-song-bass": (DESK, N, _music(desk_song), {"sel": (5, 1), "view": (3, 7),
                                                         "step": 2, "low": 31}),
    "music_desk-ask": (DESK, N, _music(desk_song), {"sel": (4, 0), "view": (3, 7),
                                                   "ask": True}),
    "music_desk-copied": (DESK, N, _music(desk_song), {
        "sel": (4, 0), "view": (3, 7), "sounds": _COPY_SOUNDS, "song": _COPY_SONG,
        "flash_sound": len(_COPY_SOUNDS) - 1, "flash_slot": (4, 0)}),
    "music_desk-menu": (DESK, N, _music(desk_song), {
        "sel": (3, 0), "view": (1, 5), "multi": ((1, 0), (2, 0), (3, 0)), "menu": True}),
    "music_desk-empty": (DESK, N, _music(desk_song), {
        "sel": (0, 0), "song": [(-1, -1, -1, -1)], "view": None, "list_sel": 0,
        "drag": (0, (300, 120)), "drop": (0, 0)}),
    "music_desk-touch": (DESK, N, _music(desk_song), {"sel": (4, 0), "touch": True}),
    "music_desk-sound": (DESK, N, _music(desk_sound), {"sound": 5, "step": 1}),
    "music_desk-loop": (DESK, ND, _music(desk_sound), {"sound": 7, "focus": "loop",
                                                      "then": 8, "low": 55, "warn": False}),
    "music_handheld-song": (HANDHELD, ND, _music(handheld_song), {"sel": (4, 1), "low": 33}),
    "music_handheld-ask": (HANDHELD, N, _music(handheld_song), {"sel": (4, 0), "ask": True}),
    "music_handheld-sound": (HANDHELD, N, _music(handheld_sound), {"sound": 5, "step": 3}),
    "music_handheld-loop": (HANDHELD, N, _music(handheld_sound), {"sound": 7, "page": 0,
                                                                  "focus": "loop"}),
    # Junior on the P4s' desk and the browser console
    "junior_rules": (DESK, ND, _junior, {"tab": "rules", "keys": True}),
    "junior_rules-picker": (DESK, N, _junior, {"tab": "rules", "draw": "picker",
                                              "picked": (2, "+"), "edit": 2,
                                              "hint": ("hand", "tile")}),
    "junior_rules-number": (DESK, N, _junior, {"tab": "rules", "draw": "number",
                                              "picked": (1, 1), "edit": 1, "n": 3}),
    "junior_rules-keys": (DESK, N, _junior, {"tab": "rules", "touch": False,
                                            "focus": (1, 1), "edit": 1, "pad_hints": PAD}),
    "junior_rules-words": (DESK, N, _junior, {"tab": "rules", "who": "map", "words": True}),
    "junior_peek": (DESK, N, _junior, {"tab": "peek"}),
    "junior_grown": (DESK, N, _grown, {"editor_tab": "code"}),
    "junior_paint": (DESK, N, _junior, {"tab": "paint", "hold": "mirror",
                                        "hint": ("hand", "bucket")}),
    "junior_map": (DESK, N, _junior, {"tab": "map", "level": 2, "hint": ("hand", "brick")}),
    "junior_map-undo": (DESK, N, _junior, {"tab": "map", "undone": True, "redo": True,
                                           "restart": True, "flash_cell": (12, 1),
                                           "hint": ("hand", "undo")}),
    "junior_music": (DESK, ND, _junior, {"tab": "music", "chord": 3, "beat": 4,
                                         "hint": ("hand", "music")}),
    "junior_sounds": (DESK, N, _junior, {"tab": "sounds", "hint": ("hand", "coin")}),
    "junior_sounds-nomic": (DESK, N, _junior, {"tab": "sounds", "mic": False,
                                               "hint": ("hand", "coin")}),
    "junior_record": (DESK, N, _junior, {"tab": "record", "hint": ("volume", "mic")}),
}


def _setup(config, scene):
    def setup(g, ws):
        desk = config == DESK
        if desk:
            ws.home.open_desk()
        ws.open_in_editor(g._cart_by_title(ws, "Star Catcher"))
        if desk:
            L._settle(g, ws, 2)
            win = ws.wm.windows["menu"]
            if not win.full():
                ws.wm.toggle_max(win)
            ws.editor_desk.switch(scene.get("editor_tab", "sound"))
        else:
            ws.text.set_menu_view("music")
    return setup


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out")
    ap.add_argument("filters", nargs="*")
    ap.add_argument("--theme", default=L.DEFAULT)
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    g = L._goldens()
    g._CLOCK = L.CLOCK
    from PIL import Image
    n = 0
    for name, (config, modes, draw, scene) in SCENES.items():
        if a.filters and not any(f in name or fnmatch.fnmatch(name, f) for f in a.filters):
            continue
        for mode in modes:
            gc.collect()
            MODE[0] = mode
            image = L._image

            def capture(ws, _i=image, _d=draw, _s=scene):
                if _d is not None:
                    _d(ws, _s)
                return _i(ws)
            L._image = capture
            try:
                img, settled, _report = L.render(g, config, a.theme, mode,
                                                 _setup(config, scene), False)
            finally:
                L._image = image
            base = os.path.join(a.out, "%s-%s_%s" % (a.theme, mode, name))
            img.save(base + ".png")
            if img.size == (320, 240):
                img.resize((960, 720), Image.NEAREST).save(base + "@3x.png")
            print("%-30s %-5s %dx%d%s" % (name, mode, img.size[0], img.size[1],
                                          "" if settled else "  (did not settle)"))
            n += 1
    print("%d renders -> %s" % (n, a.out))


if __name__ == "__main__":
    main()
