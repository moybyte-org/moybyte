# Map (grep -n a name to jump there):
#   JuniorPaint       Editor Junior's Paint page: the tools, the sprite, the swatches, the drawers
#   JuniorPaint.press a press on the sprite: the pencil's stroke begins, the bucket fills
#   JuniorPaint.release  the stroke ended: the undo entry it made
#   JuniorPaint.step  Undo or Redo of an entry: the picture it painted
#   JuniorPaint.draw  the page in the work area, its taps recorded on the Junior
#   JuniorPaint.backdrop  the backdrop picture's document, read from the cart's image
"""Editor Junior's Paint page (docs/media/editor_2026-12/README.md, "Paint";
docs/junior_learning_2026-12.md §6.2): the pencil, the bucket and the
eraser, the mirror apart as a switch, one sprite at up to 36 px a pixel
beside twelve swatches, and the Map's three drawers at the foot
(junior_kinds.py), whose stamps pick the picture painted: a Ground or
Backdrop tile, or the picture a kind of thing wears. A drawer's + new makes
an empty picture of its kind (`Kinds.new`, sheet tiles `NEW_TILES`) and
opens it; a stamp dragged onto another drawer's tab moves its picture
there, as on the Map; the Backdrop drawer's sky stamp changes the sky.

It paints through the full Editor's core, a `PaintEditor` over the cart's
sheet of its own (so the Paint tab's commit never clears its undo): a
stroke or a fill is one step of its history, which Junior's Undo walks in
the order its pages' edits were made (`Junior.undo`).

**The backdrop picture** (the Backdrop drawer's `PICTURE` stamp, §6.2) is
the cart's paint image `images/backdrop.moyimg`, game-sized, which the
game draws over the sky and under the map (the blocks' `draw_image`). It
is painted at the biggest whole scale the page holds, up to 3, with the
pencil in three sizes, the bucket and the eraser and no mirror, through
Paint's document model (`paint_doc.PaintDocument`): a stroke is one of its
undo steps and one of Junior's. Colour 0 is its clear, as a sprite's is:
the eraser paints it, and the game's see-through black shows the sky
there."""

from editors_paint_map import PaintEditor, _pe_line
from ticks import _ticks_ms, _ticks_diff
import junior_kinds as K
from view_host import sprite_cells as _sprite_cells
from moyimg import encode_moyimg, decode_moyimg

TOOL, TOOL_PITCH = 80, 92
GRID = 288                      # the sprite's side: 36 px a pixel of an 8x8 sprite
CELL_MIN = 16                   # a pixel's least side, where the page is short
SWATCH, SWATCH_DX, SWATCH_DY = 24, 66, 72
THING, THING_GAP, TRAY_PAD = 64, 6, 10
FLASH_MS = 900
SLOW_STEPS, FAST = 8, 4         # the backdrop's cursor held: steps of one, then of four

# The tools: (key, glyph, word); the eraser last, as on the Map.
TOOLS = (("pen", "pencil", "pencil"), ("fill", "bucket", "bucket"), ("erase", "eraser", "eraser"))
# The backdrop picture's pencil sizes, a pixel across and more, and their
# words; its eraser is as wide as the pencil last picked.
SIZES = (1, 3, 6)
SIZE_WORDS = ("small pencil", "pencil", "big pencil")
BTOOLS = tuple(("pen", z) for z in SIZES) + (("fill", 0), ("erase", 0))
BACKDROP = "backdrop"           # the cart's image the backdrop picture is
SCALE_MAX = 3                   # the backdrop picture's scale on the page, at most
# The swatches, MOY64's base colours but 0 (the eraser's clear) and the two
# the sprites draw least.
SWATCHES = (11, 3, 12, 1, 10, 9, 8, 14, 4, 7, 6, 5)


class JuniorPaint:
    """The Paint page of Junior `j` (runtime/editors/junior.py)."""

    TAB = "paint"

    def __init__(self, j):
        self.j = j
        self.ws = j.ws
        tags = j.kinds().tags()
        # the picture painted: a tile, or a kind's tag
        hero = j.hero()
        self.pic = hero if hero in tags else "flag" if "flag" in tags or not tags else tags[0]
        self.drawer = K.THINGS      # the open drawer
        self.first = 0              # the open drawer's first stamp shown
        self.tool = "pen"
        self.flash = None           # (picture, when): what Undo brought back
        self._pe = None
        self._last = None           # the stroke's last cell
        self._gen = 0               # the history's gen when the press began
        self._geo = None            # (x, y, cell) of the sprite last drawn
        self._q = None              # the sprite's cells as quads (view_host.sprite_cells)
        self.size = SIZES[1]        # the backdrop pencil's (and eraser's) width
        self._doc = None            # the backdrop picture (paint_doc.PaintDocument)
        self._doc_of = None         # the cart path it was read from
        self._src = None            # the image text it was read from or painted into
        self._was = None            # its last undo step when the press began
        self._text = None           # its .moyimg text, where unsaved
        self._blank = True          # it has no pixel painted
        self._cur = {}              # the keys' pixel, by whether it is the backdrop picture's
        self.drawing = False        # A is down on it: a stroke of the keys
        self._run = 0               # the steps a held arrow has made
        self._g = 0                 # the sprite's row of focus stops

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
        """The sheet tile stamp `key` (the open picture) shows."""
        t = self.j.kinds().picture(self.pic if key is None else key)
        return 0 if t is None else t

    def picked(self):
        return self.pic

    def open(self, key):
        """Picture `key` open, its drawer with it; the eraser back to the pencil."""
        self.pic = key
        self.drawer = self.j.kinds().kind_of(key)
        if self.tool == "erase":
            self.tool = "pen"

    def commit(self):
        """The sheet and the backdrop picture written where a stroke moved
        them (`Junior.commit`)."""
        project = self.ws.run.project
        sh = project.sheet
        if self._pe is not None and sh is not None and sh.dirty:
            project.commit_sprites()
        if self._text is not None and self._doc_of == project.cart.get("path"):
            if project.commit_image(BACKDROP, self._text):
                self._text = None

    # -- the backdrop picture ---------------------------------------------------

    def _game_size(self):
        cv = self.ws.run.project.cart.get("canvas")
        return (cv[0], cv[1]) if isinstance(cv, (tuple, list)) and len(cv) == 2 else (320, 240)

    def backdrop(self, make=True):
        """The backdrop picture's document: the cart's image read at first
        use, or a clear one of the game's size where it has none; None where
        it has none and `make` is false. Read again where the cart's image
        is no longer the one it was read from or painted into (another
        cart, or the image restored by the store)."""
        project = self.ws.run.project
        path = project.cart.get("path")
        d = self._doc
        blob = (project.images or {}).get(BACKDROP)
        if d is not None and self._doc_of == path and blob is self._src:
            return d
        if blob is None and not make:
            return None
        if d is not None:
            d.release()
        from paint_doc import PaintDocument
        got = decode_moyimg(blob) if blob else None
        if got is None:
            w, h = self._game_size()
            got = (w, h, bytes(w * h))
        d = self._doc = PaintDocument(got[0], got[1])
        d.load(got)
        self._doc_of = path
        self._src = blob
        self._text = None
        self._blank = not max(d.pix)
        return d

    def _publish(self):
        """The picture as painted handed to the cart's images, the next run's
        `image("backdrop")`, and owed to the store (`commit`)."""
        d = self._doc
        project = self.ws.run.project
        text = encode_moyimg(d.W, d.H, d.pix)
        if project.images is None:
            project.images = {}
        project.images[BACKDROP] = text
        self._src = self._text = text
        self._blank = not max(d.pix)

    def backdrop_look(self, cv, th, cx, cy, s):
        """The backdrop picture's stamp, `s` wide and centred on (cx, cy):
        the picture over the sky in a frame, or a little landscape where
        nothing is painted."""
        d = self.backdrop(False)
        fw = s
        fh = s * 3 // 4
        if d is not None:
            fh = s * d.H // d.W
        fx, fy = cx - fw // 2, cy - fh // 2
        u = self.j.u
        cv.rect(fx - 2 * u, fy - 2 * u, fw + 4 * u, fh + 4 * u, th["border"])
        cv.rect(fx, fy, fw, fh, self.j.kinds().sky_ink())
        if d is not None and not self._blank:
            cv.sspr(d.image, 0, 0, d.W, d.H, fx, fy, fw, fh, 0)
            return
        band = fh // 3
        cv.circ(fx + fw - fw // 4, fy + fh // 4, max(2, fh // 7), 10)
        cv.circ(fx + fw // 3, fy + fh - band, fh // 4, 11)
        cv.rect(fx, fy + fh - band, fw, band, 3)

    # -- taps and strokes ---------------------------------------------------------

    def tap(self, t):
        pe = self.editor()
        if pe is None:
            return
        kind = t[0]
        if kind == "ptool":
            self.tool = t[1]
            if len(t) > 2:
                self.size = t[2]
        elif kind == "mirror":
            pe.mirror = not pe.mirror
        elif kind == "swatch":
            pe.color = t[1]
            if self.tool == "erase":
                self.tool = "pen"
        elif kind == "pic":
            self.pic = t[1]

    def glyph(self):
        """The open tool's glyph (Moy's hint)."""
        return [g for k, g, _w in TOOLS if k == self.tool][0]

    def word(self, t):
        kind = t[0]
        if kind == "ptool":
            if len(t) > 2:
                return SIZE_WORDS[SIZES.index(t[2])]
            return [w for k, _g, w in TOOLS if k == t[1]][0]
        if kind == "mirror":
            pe = self.editor()
            return "mirror: on" if pe is not None and pe.mirror else "mirror: off"
        if kind == "pic":
            return self.j.kinds().word(t[1])
        return None

    # -- the keys ------------------------------------------------------------------

    def _dims(self):
        d = self._doc
        return (d.W, d.H) if self.pic == K.PICTURE and d is not None else (8, 8)

    def cursor(self):
        """The pixel the keys paint: where they left it, else the middle."""
        w, h = self._dims()
        x, y = self._cur.get(self.pic == K.PICTURE, (w // 2, h // 2))
        return min(x, w - 1), min(y, h - 1)

    def cursor_rect(self):
        """What A paints at the cursor, on the glass: a pixel, or the backdrop
        pencil's width of them."""
        x, y, s = self._geo
        w, h = self._dims()
        cx, cy = self.cursor()
        z = self.size if self.pic == K.PICTURE and self.tool != "fill" else 1
        x0, y0 = max(0, cx - z // 2), max(0, cy - z // 2)
        return (x + x0 * s, y + y0 * s, (min(w, cx - z // 2 + z) - x0) * s,
                (min(h, cy - z // 2 + z) - y0) * s)

    def nudge(self, dy, dx, fresh=True):
        """The cursor moved by `dy` rows and `dx` columns, a stroke of the
        keys with it; on the backdrop picture an arrow held a while goes four
        pixels a step. False where it already stands at the edge."""
        w, h = self._dims()
        self._run = 0 if fresh else self._run + 1
        n = FAST if self.pic == K.PICTURE and self._run > SLOW_STEPS else 1
        x, y = self.cursor()
        got = (max(0, min(w - 1, x + dx * n)), max(0, min(h - 1, y + dy * n)))
        if got == (x, y):
            return False
        self._cur[self.pic == K.PICTURE] = got
        if self.drawing:
            self._drag_to(got)
        return True

    def pen_down(self):
        """A down on the picture: the tool in use begins at the cursor."""
        self.drawing = True
        self._press_at(self.cursor())

    def next_tool(self):
        """The next tool of the row, round to the first (a pad's X)."""
        tools = BTOOLS if self.pic == K.PICTURE else tuple((k, 0) for k, _g, _w in TOOLS)
        at = [n for n, (k, z) in enumerate(tools) if k == self.tool and z in (0, self.size)][0]
        self.tool, z = tools[(at + 1) % len(tools)]
        self.size = z or self.size

    def tool_target(self):
        """The tool in use's target in the row."""
        if self.pic == K.PICTURE and self.tool == "pen":
            return ("ptool", "pen", self.size)
        return ("ptool", self.tool)

    def beside(self, r, dr, dc):
        """The row of focus stops from row `r` where it is not the next: the
        swatches stand beside the picture, so up and down pass them by and
        left and right go between. None where the rows' own order holds."""
        g = self._g
        end = g + (len(SWATCHES) + 2) // 3
        if r == g:
            return end + 1 if dr > 0 else (g + 1, end) if dc > 0 else None
        if g < r <= end:
            return g - 1 if dr < 0 and r == g + 1 else (g, g) if dc < 0 else None
        return g if r == end + 1 and dr < 0 else None

    # -- the strokes ---------------------------------------------------------------

    def _cell(self, px, py):
        """The picture's pixel under (px, py): the sprite's, or the backdrop
        picture's; None off it."""
        g = self._geo
        if g is None:
            return None
        x, y, cell = g
        lx, ly = (px - x) // cell, (py - y) // cell
        if self.pic == K.PICTURE:
            d = self._doc
            return (lx, ly) if d is not None and 0 <= lx < d.W and 0 <= ly < d.H else None
        return (lx, ly) if 0 <= lx < 8 and 0 <= ly < 8 else None

    def press(self, px, py):
        """The pencil's or the eraser's stroke begun on the pixel pressed, or
        the bucket's fill there."""
        self._press_at(self._cell(px, py))

    def _press_at(self, c):
        pe = self.editor()
        self._last = None
        if pe is None or c is None:
            return
        if self.pic == K.PICTURE:
            d = self._doc
            self._was = d.history[-1] if d.history else None
            ink = 0 if self.tool == "erase" else pe.color
            d.snapshot()
            if self.tool == "fill":
                d.flood(c[0], c[1], ink)
                return
            d.stamp(c[0], c[1], ink, self.size)
            self._last = c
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
        return self._drag_to(self._cell(px, py))

    def _drag_to(self, c):
        last = self._last
        if last is None or c is None or c == last:
            return False
        pe = self.editor()
        if self.pic == K.PICTURE:
            self._doc.line(last[0], last[1], c[0], c[1],
                           0 if self.tool == "erase" else pe.color, self.size)
            self._last = c
            return True
        for lx, ly in _pe_line(last[0], last[1], c[0], c[1]):
            pe.paint(lx, ly)
        self._last = c
        return True

    def release(self, px=0, py=0):
        """The press let go: the undo entry ("paint", picture) it made, or
        None where nothing changed."""
        self.drawing = False
        pe = self.editor()
        self._last = None
        if pe is None:
            return None
        if self.pic == K.PICTURE:
            d = self._doc
            if d is None or not d.action_live:
                return None
            d.finish()
            if (d.history[-1] if d.history else None) is self._was:
                return None
            self._publish()
            return ("paint", K.PICTURE)
        pe.end_stroke()
        pe.erase = False
        return ("paint", self.pic) if pe._hist.gen != self._gen else None

    def step(self, entry, redo=False):
        if entry[1] == K.PICTURE:
            d = self.backdrop()
            if not (d.redo() if redo else d.undo()):
                return None
            self._publish()
            return K.PICTURE
        pe = self.editor()
        if pe is None or not (pe.redo() if redo else pe.undo()):
            return None
        return entry[1]

    def landed(self, entry, got):
        self.open(got)
        self.flash = (got, _ticks_ms())

    # -- drawing ------------------------------------------------------------------

    def draw(self, cv, th, x, y, w, h, u):
        """The tools and the mirror, the sprite with the swatches beside it,
        the drawers; each tap target recorded on the Junior, a row of focus
        stops each."""
        j = self.j
        pe = self.editor()
        if pe is None:
            return
        if self.pic == K.PICTURE:
            self._draw_backdrop(cv, th, pe, x, y, w, h, u)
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
        # the bin, at the row's end: the open picture deleted
        r = (x + w - T, y, T, T)
        live = j.kinds().can_delete(self.pic)
        ink = th["danger"] if live else th["ink_dim"]
        cv.rrect(r[0], r[1], T, T, 14 * u, th["surface_alt"], ink if live else th["border"], 2 * u)
        j.pic(cv, "trash", r, ink)
        j._word(cv, th, r, "delete", u)
        if live:
            j._target(r, ("pbin",), row)
        j._rows.append(row)
        # the sprite, a pixel `cell` px, as big as the page holds over the
        # tray; the clear ones transparency's checker
        sx, sy = x + 8 * u, y + (TOOL + 16) * u
        cell = max(CELL_MIN * u, min(GRID * u // 8, (y + h - self.tray_h() - 18 * u - sy) // 8))
        self._frame(cv, th, sx, sy, 8 * cell, 8 * cell, u)
        self.draw_sprite(cv, th, sx, sy, cell, u)
        grid = (sx, sy, 8 * cell, 8 * cell)
        j._target(grid, ("grid",))
        self._g = len(j._rows)
        j._rows.append([(grid, ("grid",))])
        self._swatches(cv, th, pe, sx + 8 * cell + 24 * u, sy, min(SWATCH_DY * u, 2 * cell), u)
        self._drawers(cv, th, x, y, w, h, u)

    def draw_sprite(self, cv, th, sx, sy, cell, u):
        """The sprite painted, a pixel `cell` px, from (sx, sy), the mirror's
        line down its middle."""
        pe = self.editor()
        self._geo = (sx, sy, cell)
        sh = pe.sheet
        ox, oy = sh.tile_origin(self.sprite())
        greys = self.ws.look.live.fixed
        self._q = _sprite_cells(cv, sh, ox, oy, 8, sx, sy, cell, cell - 1, cell // 3, greys,
                                self._q)
        if pe.mirror:
            for k in range(0, 8 * cell, 12 * u):
                cv.rect(sx + 4 * cell - 2 * u, sy + k, 3 * u, 7 * u, th["value"])

    def draw_picture(self, cv, sx, sy, s):
        """The backdrop picture over the sky, a pixel `s` px, from (sx, sy)."""
        d = self.backdrop()
        self._geo = (sx, sy, s)
        cv.rect(sx, sy, d.W * s, d.H * s, self.j.kinds().sky_ink())
        cv.blit_indices_scale(d.image, 0, 0, d.W, d.H, sx, sy, s, 0)

    def _frame(self, cv, th, x, y, w, h, u):
        """The frame round the picture painted, lit a moment where Undo
        brought it back."""
        f = self.flash
        lit = f is not None and f[0] == self.pic and _ticks_diff(_ticks_ms(), f[1]) < FLASH_MS
        if f is not None and not lit:
            self.flash = None
        cv.rrect(x - 6 * u, y - 6 * u, w + 12 * u, h + 12 * u, 12 * u,
                 th["surface"], th["value"] if lit else th["border"], (3 if lit else 1) * u)
        if lit:
            self.ws.request_frame()

    def _swatches(self, cv, th, pe, bx, sy, dy, u):
        """The swatches, three across from (bx, sy), a row `dy` tall."""
        j = self.j
        row = []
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

    def _drawers(self, cv, th, x, y, w, h, u):
        """The drawers along the page's foot."""
        j = self.j
        th_ = self.tray_h()
        tabs, row, _strip = j.kinds().tray(cv, th, self, "pic", (x, y + h - th_, w, th_),
                                           THING * u, THING_GAP * u)
        j._rows.append(tabs)
        j._rows.append(row)

    def _draw_backdrop(self, cv, th, pe, x, y, w, h, u):
        """The backdrop picture's page: the pencil in three sizes, the bucket
        and the eraser in a row, the picture over the sky at the biggest
        whole scale the page holds (to `SCALE_MAX`) with the swatches beside
        it, and the drawers."""
        j = self.j
        d = self.backdrop()
        row = []
        T = TOOL * u
        for i, (key, z) in enumerate(BTOOLS):
            r = (x + i * TOOL_PITCH * u, y, T, T)
            on = key == self.tool and (z == 0 or z == self.size)
            ink = th["selection_ink"] if on else th["ink"]
            cv.rrect(r[0], r[1], T, T, 14 * u, th["selection"] if on else th["surface_alt"],
                     th["value"] if on else th["border"], 2 * u)
            if z:
                # the pencil up and left, a dot of its width down and right
                j.pic(cv, "pencil", (r[0] + 4 * u, r[1] + 4 * u, T - 24 * u, T - 24 * u), ink)
                cv.circ(r[0] + T - 20 * u, r[1] + T - 20 * u, (2 + 2 * z) * u, ink)
                t = ("ptool", key, z)
            else:
                j.pic(cv, [g for k, g, _w in TOOLS if k == key][0], r, ink)
                t = ("ptool", key)
            j._word(cv, th, r, self.word(t), u)
            j._target(r, t, row)
        j._rows.append(row)
        sx, sy = x + 8 * u, y + (TOOL + 16) * u
        side = 24 * u + 2 * SWATCH_DX * u + 2 * SWATCH * u + 6 * u    # the swatches' column
        s = max(1, min(SCALE_MAX, (w - 8 * u - side) // d.W,
                       (y + h - self.tray_h() - 18 * u - sy) // d.H))
        pw, ph = d.W * s, d.H * s
        self._frame(cv, th, sx, sy, pw, ph, u)
        self.draw_picture(cv, sx, sy, s)
        grid = (sx, sy, pw, ph)
        j._target(grid, ("grid",))
        self._g = len(j._rows)
        j._rows.append([(grid, ("grid",))])
        self._swatches(cv, th, pe, sx + pw + 24 * u, sy, min(SWATCH_DY * u, ph // 4), u)
        self._drawers(cv, th, x, y, w, h, u)

    def tray_h(self):
        """The drawers' height: the tabs over a strip of stamps."""
        return (K.TAB_H + THING + 2 * TRAY_PAD + (16 if self.j.words else 0)) * self.j.u
