# Map (grep -n a name to jump there):
#   JuniorPaint       Editor Junior's Paint page: the tools, the sprite, the swatches, the things
#   JuniorPaint.press a press on the sprite: the pencil's stroke begins, the bucket fills
#   JuniorPaint.release  the stroke ended: the undo entry it made
#   JuniorPaint.step  Undo or Redo of an entry: the thing it painted
#   JuniorPaint.draw  the page in the work area, its taps recorded on the Junior
"""Editor Junior's Paint page (docs/media/editor_2026-12/README.md, "Paint"):
the pencil, the bucket and the eraser, the mirror apart as a switch, one
sprite at up to 36 px a pixel beside twelve swatches, and the cart's things in a
tray, which pick the sprite painted. After the things come the child's
own sprites and the tray's +, which makes a new one (owner, 2026-12-01):
sheet tiles `NEW_TILES`, a sprite there shown once it has a pixel, or
while it is the one open.

It paints through the full Editor's core, a `PaintEditor` over the cart's
sheet of its own (so the Paint tab's commit never clears its undo): a
stroke or a fill is one step of its history, which Junior's Undo walks in
the order its pages' edits were made (`Junior.undo`)."""

from editors_paint_map import PaintEditor, _pe_line
from junior_map import BRICK, GRASS
from ticks import _ticks_ms, _ticks_diff
from view_host import checker as _checker, sprite_cells as _sprite_cells

TOOL, TOOL_PITCH = 80, 92
GRID = 288                      # the sprite's side: 36 px a pixel of an 8x8 sprite
CELL_MIN = 16                   # a pixel's least side, where the page is short
SWATCH, SWATCH_DX, SWATCH_DY = 24, 66, 72
THING, THING_PITCH, TRAY_H = 72, 88, 92
FLASH_MS = 900

# The tools: (key, glyph, word); the eraser last, as on the Map.
TOOLS = (("pen", "pencil", "pencil"), ("fill", "bucket", "bucket"), ("erase", "eraser", "eraser"))
# The swatches, MOY64's base colours but 0 (the eraser's clear) and the two
# the sprites draw least.
SWATCHES = (11, 3, 12, 1, 10, 9, 8, 14, 4, 7, 6, 5)
# The cart's things: (key, kind, the tile or the tag), the starter's six.
THINGS = (("moy", "actor", "moy"), ("coin", "actor", "coin"), ("brick", "tile", BRICK),
          ("grass", "tile", GRASS), ("spikes", "actor", "spikes"), ("flag", "actor", "flag"))
# The sheet's tiles the tray's + makes new sprites in (the starter's art
# ends before them), and a new sprite's key in the tray.
NEW_TILES = range(32, 36)
NEW = "sprite:"


class JuniorPaint:
    """The Paint page of Junior `j` (runtime/editors/junior.py)."""

    TAB = "paint"

    def __init__(self, j):
        self.j = j
        self.ws = j.ws
        self.thing = "moy"
        self.tool = "pen"
        self.flash = None           # (thing, when): what Undo brought back
        self._pe = None
        self._last = None           # the stroke's last cell
        self._gen = 0               # the history's gen when the press began
        self._geo = None            # (x, y, cell) of the sprite last drawn
        self._q = None              # the sprite's cells as quads (view_host.sprite_cells)

    def editor(self):
        sh = self.ws.run.project.sheet
        if sh is None:
            return None
        pe = self._pe
        if pe is None or pe.sheet is not sh:
            pe = self._pe = PaintEditor(sh)
            pe.color = SWATCHES[0]
        return pe

    def sprite(self, key=None):
        """The sprite thing `key` (the open one) wears."""
        key = key or self.thing
        if key.startswith(NEW):
            return int(key[len(NEW):])
        for k, kind, what in THINGS:
            if k == key:
                if kind == "tile":
                    return what
                t = self.j.mapview().actor_tile(what)
                return 0 if t is None else t
        return 0

    def commit(self):
        """The sheet written where a stroke moved it (`Junior.commit`)."""
        sh = self.ws.run.project.sheet
        if self._pe is not None and sh is not None and sh.dirty:
            self.ws.run.project.commit_sprites()

    # -- taps and strokes ---------------------------------------------------------

    def tap(self, t):
        pe = self.editor()
        if pe is None:
            return
        kind = t[0]
        if kind == "ptool":
            self.tool = t[1]
        elif kind == "mirror":
            pe.mirror = not pe.mirror
        elif kind == "swatch":
            pe.color = t[1]
            if self.tool == "erase":
                self.tool = "pen"
        elif kind == "thing":
            self.thing = t[1]
        elif kind == "pnew":
            n = self.new_sprite()
            if n is not None:
                self.thing = NEW + str(n)
                if self.tool == "erase":
                    self.tool = "pen"

    def _blank(self, n):
        sh = self.editor().sheet
        ox, oy = sh.tile_origin(n)
        for ly in range(8):
            for lx in range(8):
                if sh.pget(ox + lx, oy + ly):
                    return False
        return True

    def tray(self):
        """The tray's keys: the things, then the child's sprites (those of
        `NEW_TILES` with a pixel, or open)."""
        out = [k for k, _kind, _what in THINGS]
        if self.editor() is None:
            return out
        for n in NEW_TILES:
            key = NEW + str(n)
            if key == self.thing or not self._blank(n):
                out.append(key)
        return out

    def new_sprite(self):
        """The tile the + opens: the open sprite where it is a new one still
        blank, else the first of `NEW_TILES` with nothing painted; None when
        every one has art (the + is gone then)."""
        if self.editor() is None:
            return None
        if self.thing.startswith(NEW) and self._blank(self.sprite()):
            return self.sprite()
        for n in NEW_TILES:
            if self._blank(n) and NEW + str(n) != self.thing:
                return n
        return None

    def glyph(self):
        """The open tool's glyph (Moy's hint)."""
        return [g for k, g, _w in TOOLS if k == self.tool][0]

    def word(self, t):
        kind = t[0]
        if kind == "ptool":
            return [w for k, _g, w in TOOLS if k == t[1]][0]
        if kind == "mirror":
            pe = self.editor()
            return "mirror: on" if pe is not None and pe.mirror else "mirror: off"
        if kind == "thing":
            return "your sprite" if t[1].startswith(NEW) else t[1]
        if kind == "pnew":
            return "new sprite"
        return None

    def _cell(self, px, py):
        g = self._geo
        if g is None:
            return None
        x, y, cell = g
        lx, ly = (px - x) // cell, (py - y) // cell
        return (lx, ly) if 0 <= lx < 8 and 0 <= ly < 8 else None

    def press(self, px, py):
        """The pencil's or the eraser's stroke begun on the pixel pressed, or
        the bucket's fill there."""
        pe = self.editor()
        c = self._cell(px, py)
        self._last = None
        if pe is None or c is None:
            return
        self._gen = pe._hist.gen
        pe.n, pe.size = self.sprite(), 1
        pe.erase = self.tool == "erase"
        if self.tool == "fill":
            pe.fill(c[0], c[1])
            return
        pe.begin_stroke()
        pe.paint(c[0], c[1])
        self._last = c

    def drag(self, px, py):
        """The stroke on to the pixel under the pointer, the ones between it
        and the last painted too. True where it painted."""
        last = self._last
        c = self._cell(px, py)
        if last is None or c is None or c == last:
            return False
        pe = self.editor()
        for lx, ly in _pe_line(last[0], last[1], c[0], c[1]):
            pe.paint(lx, ly)
        self._last = c
        return True

    def release(self, px, py):
        """The press let go: the undo entry ("paint", thing) it made, or
        None where nothing changed."""
        pe = self.editor()
        self._last = None
        if pe is None:
            return None
        pe.end_stroke()
        pe.erase = False
        return ("paint", self.thing) if pe._hist.gen != self._gen else None

    def step(self, entry, redo=False):
        pe = self.editor()
        if pe is None or not (pe.redo() if redo else pe.undo()):
            return None
        return entry[1]

    def landed(self, entry, got):
        self.thing = got
        self.flash = (got, _ticks_ms())

    # -- drawing ------------------------------------------------------------------

    def draw(self, cv, th, x, y, w, h, u):
        """The tools and the mirror, the sprite with the swatches beside it,
        the things' tray; each tap target recorded on the Junior, a row of
        focus stops each."""
        j = self.j
        pe = self.editor()
        if pe is None:
            return
        row = []
        T = TOOL * u
        for i, (key, glyph, word) in enumerate(TOOLS):
            r = (x + i * TOOL_PITCH * u, y, T, T)
            on = key == self.tool
            cv.rrect(r[0], r[1], T, T, 14 * u, th["selection"] if on else th["surface_alt"],
                     th["value"] if on else th["border"], 2 * u)
            j.pic(cv, glyph, r, th["selection_ink"] if on else th["ink"])
            j._word(cv, th, r, word, u)
            j._target(r, ("ptool", key), row)
        # the mirror: its picture and a switch that shows on or off
        r = (x + (3 * TOOL_PITCH + 24) * u, y, 140 * u, T)
        cv.rrect(r[0], r[1], r[2], r[3], 14 * u, th["surface_alt"], th["border"], 2 * u)
        j.pic(cv, "mirror", (r[0], r[1], 70 * u, T), th["ink"])
        j.switch(cv, th, r[0] + 76 * u, r[1] + 26 * u, pe.mirror, u)
        j._word(cv, th, r, self.word(("mirror",)), u)
        j._target(r, ("mirror",), row)
        j._rows.append(row)
        # the sprite, a pixel `cell` px, as big as the page holds over the
        # tray; the clear ones transparency's checker
        sx, sy = x + 8 * u, y + (TOOL + 16) * u
        cell = max(CELL_MIN * u, min(GRID * u // 8, (y + h - (TRAY_H + 18) * u - sy) // 8))
        self._geo = (sx, sy, cell)
        f = self.flash
        lit = f is not None and f[0] == self.thing and _ticks_diff(_ticks_ms(), f[1]) < FLASH_MS
        if f is not None and not lit:
            self.flash = None
        cv.rrect(sx - 6 * u, sy - 6 * u, 8 * cell + 12 * u, 8 * cell + 12 * u, 12 * u,
                 th["surface"], th["value"] if lit else th["border"], (3 if lit else 1) * u)
        if lit:
            self.ws.request_frame()
        sh = pe.sheet
        ox, oy = sh.tile_origin(self.sprite())
        greys = self.ws.look.live.fixed
        self._q = _sprite_cells(cv, sh, ox, oy, 8, sx, sy, cell, cell - 1, cell // 3, greys,
                                self._q)
        if pe.mirror:
            for k in range(0, 8 * cell, 12 * u):
                cv.rect(sx + 4 * cell - 2 * u, sy + k, 3 * u, 7 * u, th["value"])
        grid = (sx, sy, 8 * cell, 8 * cell)
        j._target(grid, ("grid",))
        j._rows.append([(grid, ("grid",))])
        # the swatches, three across, their rows as tall as the sprite
        row = []
        bx = sx + 8 * cell + 24 * u
        dy = min(SWATCH_DY * u, 2 * cell)
        R = min(SWATCH * u, dy // 2 - 3 * u)
        for k, c in enumerate(SWATCHES):
            cx = bx + (k % 3) * SWATCH_DX * u + R + 6 * u
            cy = sy + (k // 3) * dy + R + 10 * u
            if c == pe.color and self.tool != "erase":
                cv.circ(cx, cy, R + 6 * u, th["value"])
                cv.circ(cx, cy, R + 3 * u, th["panel"])
            cv.circ(cx, cy, R, c)
            j._target((cx - R, cy - R, 2 * R, 2 * R), ("swatch", c), row)
            if k % 3 == 2:
                j._rows.append(row)
                row = []
        # the things' tray
        ty = y + h - TRAY_H * u
        cv.rrect(x, ty, w, TRAY_H * u, 14 * u, th["surface"], th["border"], 2 * u)
        row = []
        keys = self.tray()
        plus = self.new_sprite() is not None
        n = len(keys) + (1 if plus else 0)
        pitch = min(THING_PITCH * u, (w - 24 * u) // n)
        T = min(THING * u, pitch - 8 * u)
        d = max(8, (T - 24 * u) // 8 * 8)
        for i, key in enumerate(keys):
            r = (x + 12 * u + i * pitch, ty + (TRAY_H * u - T) // 2, T, T)
            on = key == self.thing
            cv.rrect(r[0], r[1], r[2], r[3], 12 * u, th["selection"] if on else th["surface_alt"],
                     th["value"] if on else th["border"], 2 * u)
            tx, ty2 = sh.tile_origin(self.sprite(key))
            px, py = r[0] + (T - d) // 2, r[1] + (T - d) // 2
            _checker(cv, px, py, d, d, max(1, d // 16), greys[0], greys[1])
            cv.sspr(sh, tx, ty2, 8, 8, px, py, d, d, 0)
            j._word(cv, th, r, self.word(("thing", key)), u)
            j._target(r, ("thing", key), row)
        if plus:
            r = (x + 12 * u + len(keys) * pitch, ty + (TRAY_H * u - T) // 2, T, T)
            j._dashed(cv, r, th["border"], u)
            j.small(cv, "plus", r, th["ink_dim"])
            j._word(cv, th, r, "new sprite", u)
            j._target(r, ("pnew",), row)
        j._rows.append(row)
