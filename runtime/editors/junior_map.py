# Map (grep -n a name to jump there):
#   JuniorMap         Editor Junior's Map page: the level pages, "show me", the page, the drawers
#   JuniorMap.origin  a level's first cell on the map: its screen, or its home once it has a width
#   JuniorMap.home    where a level wider than a screen lives: a row of `most` screens
#   JuniorMap.put     a stamp on a cell (a map tile or a scene's thing): the undo entry it made
#   JuniorMap.step    Undo or Redo of an entry this page made: the cell it brought back
#   JuniorMap.add_level  a new level: its map region and its scene, the undo entry
#   JuniorMap.drop_level the last level gone, the undo entry
#   JuniorMap.widen   a level a screen wider or narrower: its setting, the undo entry
#   JuniorMap.draw    the page in the work area, its taps recorded on the Junior
"""Editor Junior's Map page (docs/media/editor_2026-12/README.md, "Map";
docs/junior_learning_2026-12.md §6.1): the cart's levels as pages across
the top with "show me" at their end, the open level's page under them and
the drawers at the foot (junior_kinds.py): Ground, Backdrop and Things, the
open one's stamps in their kind's look, its + new, and the eraser. A stamp
is a map tile (a sheet tile number), a kind of thing (its tag) or the
eraser; the Backdrop drawer's first, the sky, changes the sky when tapped.
The page shows the cells as the game does, Backdrop faded; "show me" lays
the kinds over it (`Kinds.overlay`).

A level is a region and a scene. Level n is the nth `cols` x `rows` screen
of the cart's one map (the cart's canvas in 8-pixel cells), as many to a
row of screens as the map's 128 cells hold (`origin`; SPEC.md 3.3's
largest map), and the scene `level<n+1>`, whose actors stand at world
positions in that region: its Moy (the start, one a level), its flag (the goal), its coins
and spikes. A cart whose Junior field names `screens` lets a level be that
many screens wide (docs/junior_learning_2026-12.md §6.1): the cart's
setting `screens<n+1>` is its width, and a level that has the setting
lives in its home, a row of that many screens below the one-screen levels
(`home`), where it has room to grow. The levels are the scenes `level1`, `level2`, ... the cart
has, in order. The starter's program reads them so (Moy's Jump: a restart
goes to the level's scene again, the next level is there while its scene
has actors), so a level added here is reachable from the one before it.

The page edits through the full Editor's cores: a terrain stamp or the
eraser on a tile is a MapEditor stroke on the cart's TileMap, an actor
stamp or the eraser on an actor a SceneEditor placement on the level's
scene, each one undo step of that core's own history. The page keeps one
MapEditor and a SceneEditor a level; Junior's Undo walks them in the order
the edits were made (`Junior.undo`)."""

from editors_paint_map import MapEditor
from editors_scene import SceneEditor, parse_rows
from ticks import _ticks_ms, _ticks_diff
import junior_kinds as K

LEVEL = "level"                 # level n is the scene LEVEL + str(n + 1)
MAX_LEVELS = 8                  # the dashed page goes once there are this many
MAP_MAX = 128                   # the widest and tallest map (SPEC.md 3.3)
SCREENS = "screens"             # the setting `screens<n+1>`: level n's width in screens

# The page's measures, in desk units (README "Map", "Cells of 24-28 px").
THUMB_W, THUMB_H, THUMB_GAP, THUMB_CELL, THUMB_MIN = 128, 96, 10, 5, 96
CELL = 24                       # a map cell: a tile grown 3x
STAMP, STAMP_GAP, TRAY_PAD = 64, 6, 8
EYE_W = 72                      # "show me": the eye over its switch
WIDE_W = 52                     # wider and narrower, in a column beside the level's page
DRAG = 10                       # a press that moves this far pans the page
FLASH_MS = 900                  # what Undo brought back, ringed

# The starter's terrain (Moy's Jump's sheet): the brick, the grass and the
# earth under it, each with the solid flag (0) the program walks on.
BRICK, GRASS, EARTH = 18, 16, 17
SOLID = K.SOLID


def scene_name(n):
    return LEVEL + str(n + 1)


class JuniorMap:
    """The Map page of Junior `j` (runtime/editors/junior.py)."""

    TAB = "map"

    def __init__(self, j):
        self.j = j
        self.ws = j.ws
        self.stamp = BRICK          # a tile, a kind's tag, or K.ERASE
        self.drawer = K.GROUND      # the open drawer
        self.first = 0              # the open drawer's first stamp shown
        self.show_me = False        # the kinds laid over the page
        self.cam = (0, 0)           # the page's first cell (column, row) in the level
        self._cam_for = None        # the level `cam` was placed for
        self.flash = None           # (level, cx, cy, when): what Undo brought back
        self._me = None
        self._se = {}               # scene name -> (SceneEditor, the text it was built on)
        self._owed = set()          # scenes edited and not yet written
        self._cfg_owed = False      # a width set and not yet written
        self._press = None          # (x, y, cam) of a press on the page
        self.panned = False
        self.cursor = None          # the cell the keys stamp on, in the level
        self._geo = None            # (x, y, cols, rows, cell) of the page last drawn

    # -- the cart ---------------------------------------------------------------

    def _project(self):
        return self.ws.run.project

    def size(self):
        """A level's (columns, rows): the cart's canvas in 8-pixel cells."""
        cart = self.ws.cart or {}
        cv = cart.get("canvas")
        if isinstance(cv, (tuple, list)) and len(cv) == 2:
            return int(cv[0]) // 8, int(cv[1]) // 8
        return 40, 30

    def per_row(self):
        """How many levels a row of the map holds."""
        return max(1, MAP_MAX // self.size()[0])

    def origin(self, n):
        """Level `n`'s first cell (column, row) on the map: the starter's
        `lx` and `ly`, in cells. Its home once it has a width (`home`), else
        its screen in the rows of one-screen levels."""
        if self.most() > 1 and self._key(n) in self._config():
            return self.home(n)
        return self.screen(n)

    def screen(self, n):
        """Level `n`'s screen in the rows of one-screen levels."""
        w, h = self.size()
        k = self.per_row()
        return (n % k) * w, (n // k) * h

    def most(self):
        """The widest a level can be, in screens: the Junior field's
        `screens` (1, the cart's program reads no width, without it)."""
        v = self.j.field().get(SCREENS)
        return v if type(v) is int and v > 1 and self._homes_fit(v) else 1

    def _homes_fit(self, most):
        w, h = self.size()
        k = self.per_row() // most
        return k > 0 and (self._first_home() + (MAX_LEVELS - 1) // k + 1) * h <= MAP_MAX

    def _first_home(self):
        """The first row of screens the homes take: the one under the rows
        MAX_LEVELS one-screen levels fill."""
        k = self.per_row()
        return (MAX_LEVELS + k - 1) // k

    def home(self, n):
        """Level `n`'s home, where it lives once it has a width: as many
        homes of `most` screens to a row as the map holds, in the rows under
        the one-screen levels (Moy's Jump: two a row, from row 2; its
        `restart` reads the same)."""
        w, h = self.size()
        most = self.most()
        k = max(1, self.per_row() // most)
        return (n % k) * most * w, (self._first_home() + n // k) * h

    def _config(self):
        return getattr(self._project(), "config", None) or {}

    def _key(self, n):
        return SCREENS + str(n + 1)

    def screens(self, n):
        """Level `n`'s width in screens: its setting, 1 without one."""
        v = self._config().get(self._key(n))
        return max(1, min(self.most(), v)) if type(v) is int else 1

    def cols(self, n):
        """Level `n`'s columns: a screen's, times its width."""
        return self.size()[0] * self.screens(n)

    def tiles(self, n):
        """The tiles level `n`'s cells wear (TileMap stores a tile + 1)."""
        tm = self._project().tilemap
        if tm is None:
            return set()
        x0, y0 = self.origin(n)
        x1, y1 = min(x0 + self.cols(n), tm.w), min(y0 + self.size()[1], tm.h)
        out = set()
        for y in range(y0, y1):
            out.update(tm.cells[y * tm.w + x0:y * tm.w + x1])
        return set(c - 1 for c in out if c)

    def names(self):
        """The levels' scenes, in order: `level1`, `level2`, ... while the cart
        has them."""
        sc = self._project().scenes
        have = getattr(sc, "names", None) or ()
        out = []
        while scene_name(len(out)) in have:
            out.append(scene_name(len(out)))
        return out

    def count(self):
        return len(self.names())

    def editor(self):
        """The MapEditor over the cart's TileMap, or None without one."""
        p = self._project()
        tm, sh = p.tilemap, p.sheet
        if tm is None or sh is None:
            return None
        if self._me is None or self._me.tilemap is not tm:
            self._me = MapEditor(tm, sh)
        return self._me

    def scene(self, n):
        """Level `n`'s SceneEditor, built again where its scene's text moved
        under it (the full Editor's Scene tab, a journal walk)."""
        name = scene_name(n)
        raw = self._project().scenes.raw(name) or "[]"
        got = self._se.get(name)
        if got is None or got[1] != raw:
            got = (SceneEditor(raw), raw)
            got[0].snap = True
            self._se[name] = got
        return got[0]

    def _wrote(self, n):
        """Level `n`'s scene into the live Scenes (the next start plays it)."""
        name = scene_name(n)
        se = self._se[name][0]
        text = se.serialize()
        self._project().scenes.put(name, text)
        self._se[name] = (se, text)
        self._owed.add(name)

    def commit(self):
        """What the page edited, written: the map and each scene it touched
        (`EditorApp.save_current` while Junior is up)."""
        p = self._project()
        for name in sorted(self._owed):
            got = self._se.get(name)
            if p.scenes.raw(name) is None:
                p.drop_scene(name)          # a level taken away
            elif got is not None:
                p.commit_scene(name, got[0].serialize())
        self._owed = set()
        tm = p.tilemap
        if tm is not None and tm.dirty:
            p.commit_map()
        if self._cfg_owed:
            self._cfg_owed = False
            p.commit_config()

    def snapshot(self, n, x0, y0, side):
        """The `side`-pixel square of level `n` at (`x0`, `y0`) in the level,
        as the game draws it: the sky, the map's cells, the scene's things
        (colour 0 clear, as the starter's `palt`); palette indices, a row
        after another."""
        out = bytearray([self.j.kinds().sky_ink()]) * (side * side)
        p = self._project()
        tm, sh = p.tilemap, p.sheet
        if sh is None:
            return out
        lx0, ly0 = self.origin(n)
        ox, oy = lx0 * 8 + x0, ly0 * 8 + y0
        if tm is not None:
            for py in range(side):
                wy = oy + py
                for px in range(side):
                    wx = ox + px
                    t = tm.mget(wx // 8, wy // 8)
                    if t >= 0:
                        c = sh.tget(t, wx % 8, wy % 8)
                        if c:
                            out[py * side + px] = c
        for a in self.scene(n).rows:
            t = a.get("tile", 0)
            ax, ay = a["x"] - ox, a["y"] - oy
            flip = a.get("flip")
            for ty in range(8):
                for tx in range(8):
                    px, py = ax + tx, ay + ty
                    if 0 <= px < side and 0 <= py < side:
                        c = sh.tget(t, 7 - tx if flip else tx, ty)
                        if c:
                            out[py * side + px] = c
        return out

    def actor_tile(self, tag):
        """The sprite kind `tag` wears (`Kinds.tile_of`)."""
        return self.j.kinds().tile_of(tag)

    def picked(self):
        return self.stamp

    def _solid(self, tile):
        """A new level's terrain walks as ground: its solid flag set where
        it was not."""
        p = self._project()
        fl = p.flags
        if fl is None or not (0 <= tile < len(fl)) or fl[tile] & SOLID:
            return
        fl[tile] |= SOLID
        p.commit_flags()

    # -- editing ----------------------------------------------------------------

    def put(self, n, cx, cy):
        """The picked stamp on cell (cx, cy) of level `n`: the undo entry it
        made, (kind, level, cx, cy) with kind "tile" or "actor", or None
        where the cell already is so."""
        w, h = self.cols(n), self.size()[1]
        if not (0 <= cx < w and 0 <= cy < h) or not (0 <= n < self.count()):
            return None
        what = self.stamp
        ox, oy = self.origin(n)
        mx, my = ox + cx, oy + cy
        if isinstance(what, int) and what >= 0:
            return self._tile(n, mx, my, cx, cy, what)
        if what == K.SKY:
            return None
        se = self.scene(n)
        x, y = mx * 8, my * 8
        i = se.actor_at(x, y)
        if what == K.ERASE:
            if i is not None:
                tag, tile = se.rows[i].get("tag"), se.rows[i].get("tile", 0)
                se.sel = i
                se.delete_sel()
                self._wrote(n)
                if tag and not self.j.kinds().placed(tag):
                    self.j.kinds().keep(tag, tile)      # the last of its kind: its picture stays
                return ("actor", n, cx, cy)
            return self._tile(n, mx, my, cx, cy, -1)
        if i is not None and se.rows[i].get("tag") == what:
            return None
        start = None
        if what == self.j.hero():   # one start a level: the stamp moves it
            for k, r in enumerate(se.rows):
                if r.get("tag") == what:
                    start = k
        if start is not None:
            se.sel = start
            se.begin_edit()
            se.move_sel(x, y)
            se.end_edit()
        else:
            tile = self.actor_tile(what)
            se.set_brush(tile if tile is not None else 0)
            se.place(x, y, what)
        se.sel = None
        self._wrote(n)
        return ("actor", n, cx, cy)

    def _tile(self, n, mx, my, cx, cy, tile):
        me = self.editor()
        if me is None or me.tilemap.mget(mx, my) == tile:
            return None
        me.n, me.size = tile, 1
        me.begin_edit()
        if tile < 0:
            me.erase(mx, my)
        else:
            me.place(mx, my)
        me.end_edit()
        return ("tile", n, cx, cy)

    def step(self, entry, redo=False):
        """Undo (or Redo) `entry`: the cell it brought back, (level, cx, cy),
        or None where its core had nothing to step."""
        kind, n = entry[0], entry[1]
        if kind == "level":
            self._put_level(n, entry[3] if redo else entry[2])
            n = min(n, self.count() - 1)
            return (n, self.cols(n) - 1, self.size()[1] - 3)
        if kind == "tile":
            me = self.editor()
            if me is None or not (me.redo() if redo else me.undo()):
                return None
            return (n, entry[2], entry[3])
        se = self.scene(n)
        before = _places(se.rows)
        if (se.redo() if redo else se.undo()) is None:
            return None
        se.sel = None
        self._wrote(n)
        after = _places(se.rows)
        w, _h = self.size()
        moved = [p for p in after if p not in before] or [p for p in before if p not in after]
        if not moved:
            return (n, entry[2], entry[3])
        _tag, x, y = moved[0]
        ox, oy = self.origin(n)
        return (n, x // 8 - ox, y // 8 - oy)

    def landed(self, entry, got):
        """Undo or Redo brought back cell `got` (level, cx, cy): that level
        played, the cell shown and ringed."""
        self.j.level = got[0]
        self.flash = (got[0], got[1], got[2], _ticks_ms())
        self.show(got[1], got[2])

    def _keep(self, n):
        """What level `n` is, for `_put_level`: the cells of its screen and of
        its home as far as the map reaches, its SceneEditor and that scene's
        text (None for no level), and its width setting (None for none)."""
        p = self._project()
        tm = p.tilemap
        w, h = self.size()
        rects = [self.screen(n) + (w, h)]
        if self.most() > 1:
            rects.append(self.home(n) + (self.most() * w, h))
        cells = []
        for x, y, rw, rh in rects:
            rw, rh = max(0, min(rw, tm.w - x)), max(0, min(rh, tm.h - y))
            cells.append((x, y, rw, [bytes(tm.cells[cy * tm.w + x:cy * tm.w + x + rw])
                                     for cy in range(y, y + rh)]))
        name = scene_name(n)
        text = p.scenes.raw(name)
        return (cells, self._se.get(name) and self._se[name][0], text,
                self._config().get(self._key(n)))

    def _put_level(self, n, kept):
        """Level `n` as `_keep` had it: its cells, its things under its own
        SceneEditor, whose steps stay true, and its width."""
        cells, se, text, wide = kept
        p = self._project()
        tm = p.tilemap
        for x, y, rw, rows in cells:
            for k, row in enumerate(rows):
                at = (y + k) * tm.w + x
                tm.cells[at:at + rw] = row
        tm.dirty = True
        tm.gen += 1
        name = scene_name(n)
        if text is None:
            p.scenes.drop(name)
            self._se.pop(name, None)
        else:
            p.scenes.put(name, text)
            if se is None:
                self._se.pop(name, None)
            else:
                se.rows[:] = parse_rows(text)
                se.sel = None
                self._se[name] = (se, text)
        self._owed.add(name)
        cfg = p.config
        if wide is not None:
            cfg[self._key(n)] = wide
        elif cfg is not None:
            cfg.pop(self._key(n), None)
        self._cfg_owed = True

    def _grow(self, w, h):
        """The map at least `w` x `h` cells, the page's steps kept (the full
        Editor's Map tab, whose steps name cells of the old one, begins its
        own again)."""
        tm = self._project().tilemap
        if tm.w >= w and tm.h >= h:
            return
        self.editor().grow(w, h)
        mu = getattr(self.ws, "map_ui", None)
        full = getattr(mu, "mapedit", None) if mu is not None else None
        if full is not None and full.tilemap is tm:
            full.clear_history()

    def add_level(self):
        """A new last level: its region of the map (grown where it must be)
        and its scene, with what the cart has of a starter's level: the
        ground across its foot where its tiles are drawn, the hero at the
        start and the flag at the end. The undo entry, ("level", n, before,
        after), or None at MAX_LEVELS."""
        n = self.count()
        p = self._project()
        tm = p.tilemap
        if n >= MAX_LEVELS or tm is None or self.editor() is None:
            return None
        w, h = self.size()
        x0, y0 = self.origin(n)
        self._grow(x0 + w, y0 + h)
        was = self._keep(n)
        for t, cy in ((GRASS, y0 + h - 2), (EARTH, y0 + h - 1)):
            if not self.j.kinds().blank(t):
                for cx in range(w):
                    tm.mset(x0 + cx, cy, t)
                self._solid(t)
        hero = self.j.hero()
        start = self.actor_tile(hero) if hero else None     # a hero not drawn yet stands nowhere
        flag = self.actor_tile("flag")
        rows = [] if flag is None else [{"tag": "flag", "tile": flag, "x": (x0 + w - 2) * 8,
                                         "y": (y0 + h - 3) * 8, "flip": 0}]
        if start is not None:
            rows.append({"tag": hero, "tile": start,
                         "x": (x0 + 1) * 8, "y": (y0 + h - 3) * 8, "flip": 0})
        import json
        text = json.dumps(rows)
        name = scene_name(n)
        p.scenes.put(name, text)
        self._se[name] = (SceneEditor(text), text)
        self._owed.add(name)
        return ("level", n, was, self._keep(n))

    def can_drop(self, n):
        """Whether level `n` can be taken away: the last of two or more."""
        return n > 0 and n == self.count() - 1

    def drop_level(self):
        """The last level gone, its cells and things with it: the undo entry,
        or None for a cart's only one."""
        n = self.count() - 1
        if not self.can_drop(n):
            return None
        self.scene(n)                   # its editor, for Undo to give back
        was = self._keep(n)
        gone = [(x, y, rw, [bytes(rw)] * len(rows)) for x, y, rw, rows in was[0]]
        self._put_level(n, (gone, None, None, None))
        return ("level", n, was, self._keep(n))

    def widen(self, n, d):
        """Level `n` a screen wider (`d` 1) or narrower (-1): its setting
        set, and the undo entry it made; None where it is as wide, or as
        narrow, as it goes. The first width moves the level to its home
        (`_move_home`). Narrower hides the last screen; what is on it stays,
        and wider brings it back."""
        most = self.most()
        if most < 2 or not (0 <= n < self.count()):
            return None
        now = max(1, min(most, self.screens(n) + d))
        if now == self.screens(n) or self.editor() is None or self._project().config is None:
            return None
        w, h = self.size()
        hx, hy = self.home(n)
        self._grow(hx + most * w, hy + h)
        self.scene(n)
        was = self._keep(n)
        if self._key(n) not in self._config():
            self._move_home(n)
        self._project().config[self._key(n)] = now
        self._cfg_owed = True
        return ("level", n, was, self._keep(n))

    def _move_home(self, n):
        """Level `n`'s cells and things moved from its screen to its home,
        the screen left empty, the home's other screens given the ground
        across their foot that a new level has."""
        tm = self._project().tilemap
        w, h = self.size()
        x0, y0 = self.screen(n)
        hx, hy = self.home(n)
        foot = [-1 if self.j.kinds().blank(t) else t for t in (GRASS, EARTH)]
        for cy in range(h):
            for cx in range(self.most() * w):
                t = tm.mget(x0 + cx, y0 + cy) if cx < w else foot[cy - h] if cy >= h - 2 else -1
                tm.mset(hx + cx, hy + cy, t)
                if cx < w:
                    tm.mset(x0 + cx, y0 + cy, -1)
        for t in foot:
            self._solid(t)
        se = self.scene(n)
        for r in se.rows:
            r["x"] += (hx - x0) * 8
            r["y"] += (hy - y0) * 8
        self._wrote(n)

    # -- the pointer ------------------------------------------------------------

    def cell_at(self, px, py):
        """The level's cell under (px, py) on the page, or None."""
        g = self._geo
        if g is None:
            return None
        x, y, cols, rows, cell = g
        if not (x <= px < x + cols * cell and y <= py < y + rows * cell):
            return None
        return (self.cam[0] + (px - x) // cell, self.cam[1] + (py - y) // cell)

    def press(self, px, py):
        self._press = (px, py, self.cam)
        self.panned = False

    def drag(self, px, py):
        """A press moving on the page: past DRAG it pans, a cell at a time.
        True where the page moved."""
        p = self._press
        g = self._geo
        if p is None or g is None:
            return False
        dx, dy = px - p[0], py - p[1]
        u = self.j.u
        if not self.panned and abs(dx) < DRAG * u and abs(dy) < DRAG * u:
            return False
        self.panned = True
        cell = g[4]
        cam = self._clamp(p[2][0] - dx // cell, p[2][1] - dy // cell)
        if cam == self.cam:
            return False
        self.cam = cam
        return True

    def release(self, px, py):
        """The press let go: the cell it was on, where it did not pan."""
        p = self._press
        self._press = None
        if p is None or self.panned:
            return None
        return self.cell_at(p[0], p[1])

    def cursor_cell(self):
        """The cell the keys stamp on: where they left it, else the page's
        middle."""
        if self.cursor is None:
            g = self._geo
            cols, rows = (g[2], g[3]) if g is not None else self._wh()
            self.cursor = (self.cam[0] + cols // 2, self.cam[1] + rows // 2)
        return self.cursor

    def nudge(self, dy, dx, _fresh=True):
        """The keys' cell moved by `dy` rows and `dx` columns and shown;
        False where it already stands at the level's edge."""
        cx, cy = self.cursor_cell()
        w, h = self._wh()
        got = (max(0, min(w - 1, cx + dx)), max(0, min(h - 1, cy + dy)))
        if got == (cx, cy):
            return False
        self.cursor = got
        self.show(*got)
        return True

    def cursor_rect(self):
        """The keys' cell on the page, as the focus ring rings it."""
        x, y, cols, rows, cell = self._geo
        cx, cy = self.cursor_cell()
        cx = max(0, min(cols - 1, cx - self.cam[0]))
        cy = max(0, min(rows - 1, cy - self.cam[1]))
        return (x + cx * cell, y + cy * cell, cell, cell)

    def _wh(self):
        """The open level's (columns, rows)."""
        return self.cols(self.j.level), self.size()[1]

    def _clamp(self, cx, cy):
        g = self._geo
        w, h = self._wh()
        cols, rows = (g[2], g[3]) if g is not None else (w, h)
        return (max(0, min(cx, w - cols)), max(0, min(cy, h - rows)))

    def show(self, cx, cy):
        """Cell (cx, cy) brought into the page's view."""
        g = self._geo
        if g is None:
            return
        cols, rows = g[2], g[3]
        x, y = self.cam
        if cx < x:
            x = cx
        elif cx >= x + cols:
            x = cx - cols + 1
        if cy < y:
            y = cy
        elif cy >= y + rows:
            y = cy - rows + 1
        self.cam = self._clamp(x, y)

    # -- drawing ----------------------------------------------------------------

    def draw(self, cv, th, x, y, w, h, u):
        """The level pages across the top and "show me" at their end, the
        open level's page, the drawers at the foot; each tap target
        recorded on the Junior, a row of focus stops for the pages and "show
        me", one for the page and one for the drawers."""
        j = self.j
        level = j.level
        n = self.count()
        sh = self._project().sheet
        sky = j.kinds().sky_ink()
        # the level pages, the dashed new one last; a window of them where
        # they are more than fit
        tg = THUMB_GAP * u
        ew = EYE_W * u
        drop = self.can_drop(level)
        total = n + (1 if n < MAX_LEVELS or drop else 0)
        tw = max(THUMB_MIN * u, min(THUMB_W * u, (w - ew - tg * total) // total))
        fit = max(1, (w - ew) // (tw + tg))
        first = max(0, min(level - 1, total - fit))
        pages = []
        for k in range(first, min(total, first + fit)):
            r = (x + (k - first) * (tw + tg), y, tw, THUMB_H * u)
            if k == n:
                if drop:                    # the last level open: a bin under the new page
                    b = (r[0], r[1] + r[3] - 40 * u, tw, 40 * u)
                    r = (r[0], r[1], tw, r[3] - 46 * u)
                    cv.rrect(b[0], b[1], b[2], b[3], 12 * u, th["surface_alt"], th["danger"], 2 * u)
                    j.small(cv, "trash", b, th["danger"])
                    j._target(b, ("dropl",), pages)
                if n < MAX_LEVELS:
                    self._new_page(cv, th, r, u, sh, sky)
                    j._target(r, ("level", -1), pages)
            else:
                self._page_thumb(cv, th, k, r, u, k == level)
                j._target(r, ("level", k), pages)
        # "show me": the eye over its switch, at the page's top right
        r = (x + w - ew, y, ew, THUMB_H * u)
        on = self.show_me
        cv.rrect(r[0], r[1], r[2], r[3], 12 * u, th["selection"] if on else th["surface_alt"],
                 th["value"] if on else th["border"], 2 * u)
        ink = th["selection_ink"] if on else th["ink"]
        j.pic(cv, "show", (r[0], r[1] + 2 * u, ew, 54 * u), ink)
        j.switch(cv, th, r[0] + (ew - 52 * u) // 2, r[1] + 60 * u, on, u)
        j._word(cv, th, r, self.word(("eye",)), u)
        j._target(r, ("eye",), pages)
        j._rows.append(pages)
        # the open level's page
        S = STAMP * u
        ty = y + h - (K.TAB_H + STAMP + 2 * TRAY_PAD + (16 if j.words else 0)) * u
        gy = y + (THUMB_H + 14) * u
        most = self.most()
        side = (WIDE_W + 8) * u if most > 1 else 0
        cell = CELL * u
        page = self.draw_level(cv, th, x, gy, w - side, ty - 12 * u - gy, cell, u)
        cols = page[2] // cell
        j._target(page, ("grid",))
        row = [(page, ("grid",))]
        if side and 0 <= level < n:
            self._wide(cv, th, x + cols * cell + 8 * u, gy, level, most, u, row)
        j._rows.append(row)
        # the drawers, the eraser at their end; their words under them with Aa on
        gap = STAMP_GAP * u
        tabs, tray, strip = j.kinds().tray(cv, th, self, "stamp", (x, ty, w, y + h - ty), S, gap,
                                           S + gap)
        r = (strip[0] + strip[2] - S, strip[1], S, S)
        on = self.stamp == K.ERASE
        cv.rrect(r[0], r[1], S, S, 12 * u, th["selection"] if on else th["surface_alt"],
                 th["value"] if on else th["border"], 2 * u)
        self.face(cv, th, K.ERASE, r, th["selection_ink"] if on else th["ink"], u)
        j._word(cv, th, r, "erase", u)
        j._target(r, ("stamp", K.ERASE), tray)
        j._rows.append(tabs)
        j._rows.append(tray)

    def draw_level(self, cv, th, x, y, w, h, cell, u):
        """The open level's page, a cell `cell` px, as much of it from (x, y)
        as (w, h) holds: the rect it takes."""
        level = self.j.level
        n = self.count()
        lw, lh = self.size()
        if 0 <= level < n:
            lw = self.cols(level)
        cols = min(lw, w // cell)
        rows = min(lh, max(1, h // cell))
        self._geo = (x, y, cols, rows, cell)
        if self._cam_for != level:      # a level opens on its ground
            self._cam_for = level
            self.cam = (0, lh - rows)
        self.cam = self._clamp(*self.cam)
        if 0 <= level < n:
            self._page(cv, th, level, x, y, cols, rows, cell, u, self._project().sheet,
                       self.j.kinds().sky_ink())
        return (x, y, cols * cell, rows * cell)

    def word(self, t):
        """The word of target `t` of this page's own."""
        if t[0] == "eye":
            return "show me: on" if self.show_me else "show me: off"
        if t[0] == "wide":
            return "wider" if t[1] > 0 else "narrower"
        if t[0] == "dropl":
            return "take level away"
        return None

    def _wide(self, cv, th, x, y, n, most, u, row):
        """Beside level `n`'s page, at its top: wider (a dashed key, its +
        and the arrow out), narrower (its - and the arrow back) and under
        them the level's screens, one page each, lit as many as it is wide
        of the `most` it can be. A key that has no further to go is dim and
        takes no tap; the others are focus stops after the page's, on `row`."""
        j = self.j
        S = WIDE_W * u
        now = self.screens(n)
        for k, (d, sign, way) in enumerate(((1, "plus", "arrow_right"),
                                            (-1, "minus", "arrow_left"))):
            r = (x, y + k * (S + 24 * u), S, S)
            can = now < most if d > 0 else now > 1
            ink = th["ink"] if can else th["ink_dim"]
            cv.rrect(r[0], r[1], S, S, 12 * u, th["surface_alt"],
                     None if d > 0 else th["border"], 2 * u)
            if d > 0:
                j._dashed(cv, r, th["value"] if can else th["border"], u)
            j.small(cv, sign, (r[0], r[1] + 4 * u, S, 22 * u), ink)
            j.small(cv, way, (r[0], r[1] + 26 * u, S, 22 * u), ink)
            j._word(cv, th, r, self.word(("wide", d)), u)
            if can:
                j._target(r, ("wide", d), row)
        pw, gap = 12 * u, 4 * u
        px = x + (S - most * pw - (most - 1) * gap) // 2
        py = y + 2 * (S + 24 * u)
        for k in range(most):
            if k < now:
                cv.rect(px + k * (pw + gap), py, pw, 10 * u, th["value"])
            else:
                cv.rrect(px + k * (pw + gap), py, pw, 10 * u, 0, None, th["border"], u)

    def face(self, cv, th, key, r, ink, u):
        """Stamp `key`'s picture in `r`, in its kind's look: its sprite, the
        sky, or the eraser's."""
        if key == K.ERASE:
            self.j.icon(cv, "eraser", r, ink, max(1, r[2] // (24 * u)) * u)
            return
        self.j.kinds().look(cv, th, key, r, th["surface_alt"])

    def _page_thumb(self, cv, th, n, r, u, on):
        """Level `n`'s page: its region and its actors small, its dots under."""
        x, y, w, h = r
        cv.rrect(x, y, w, h, 12 * u, th["selection"] if on else th["surface_alt"],
                 th["value"] if on else th["border"], 2 * u)
        lw = self.cols(n)
        c = max(u, min(THUMB_CELL * u, (w - 12 * u) // lw))
        self.draw_small(cv, n, x + (w - lw * c) // 2, y + 6 * u, c)
        self.j._dots(cv, n + 1, x, y + h - 12 * u, w,
                     th["selection_ink"] if on else th["ink_dim"], u)
        hn = self.j.hints
        if hn.earns(n):             # its star: lit once beaten, empty till then
            sr = (x + w - 26 * u, y + h - 26 * u, 22 * u, 22 * u)
            self.j.small(cv, "star", sr, 10 if n in hn.stars() else th["ink_dim"])

    def draw_small(self, cv, n, px, py, c):
        """Level `n` from (px, py), a cell `c` px of its tile's main colour,
        its things on it."""
        sh = self._project().sheet
        lw, lh = self.cols(n), self.size()[1]
        lx0, ly0 = self.origin(n)
        cv.rect(px, py, lw * c, lh * c, self.j.kinds().sky_ink())
        tm = self._project().tilemap
        if tm is not None and sh is not None:
            for cy in range(lh):
                run, ink = 0, None
                for cx in range(lw + 1):
                    t = tm.mget(lx0 + cx, ly0 + cy) if cx < lw else -1
                    k = sh.tile_color(t) if t >= 0 else None
                    if k != ink:
                        if ink is not None:
                            cv.rect(px + (cx - run) * c, py + cy * c, run * c, c, ink)
                        run, ink = 0, k
                    run += 1
        if sh is not None:
            for a in self.scene(n).rows:
                ax, ay = a["x"] // 8 - lx0, a["y"] // 8 - ly0
                if 0 <= ax < lw and 0 <= ay < lh:
                    cv.rect(px + ax * c, py + ay * c, c, c, sh.tile_color(a.get("tile", 0)))

    def _new_page(self, cv, th, r, u, sh, sky):
        """The dashed page a new level comes from: what it comes with
        (`add_level`), under a +."""
        x, y, w, h = r
        free = self.j.hints.free()
        self.j._dashed(cv, r, th["value"] if free and self.j.pulse() else th["border"], u)
        self.j.small(cv, "plus", (x, y + 6 * u, w, 28 * u), th["ink_dim"])
        if sh is None:
            return
        gy = y + h - 26 * u
        if not self.j.kinds().blank(GRASS):
            cv.rect(x + 10 * u, gy, w - 20 * u, 6 * u, sh.tile_color(GRASS))
        for tag, ax in ((self.j.hero(), x + 14 * u), ("flag", x + w - 34 * u)):
            t = self.actor_tile(tag) if tag else None
            if t is not None:
                ox, oy = sh.tile_origin(t)
                cv.sspr(sh, ox, oy, 8, 8, ax, gy - 16 * u, 16 * u, 16 * u, 0)

    def _page(self, cv, th, n, x, y, cols, rows, cell, u, sh, sky):
        """Level `n`'s page: its tiles and actors grown, Backdrop faded, the
        lattice, "show me" over them, and what Undo brought back ringed."""
        lx0, ly0 = self.origin(n)
        cx0, cy0 = self.cam
        cv.rect(x, y, cols * cell, rows * cell, sky)
        tm = self._project().tilemap
        scale = max(1, cell // 8)
        if tm is not None and sh is not None:
            cv.map(tm, sh, lx0 + cx0, ly0 + cy0, cols, rows, x, y, 0, scale)
            self.j.kinds().overlay(cv, th, n, x, y, cols, rows, cell, self.cam, sky, False)
        for k in range(cols + 1):
            cv.rect(x + k * cell - (1 if k == cols else 0), y, 1, rows * cell, th["border"])
        for k in range(rows + 1):
            cv.rect(x, y + k * cell - (1 if k == rows else 0), cols * cell, 1, th["border"])
        if sh is not None:
            for a in self.scene(n).rows:
                ax = (a["x"] - (lx0 + cx0) * 8) * cell // 8
                ay = (a["y"] - (ly0 + cy0) * 8) * cell // 8
                if 0 <= ax <= (cols - 1) * cell and 0 <= ay <= (rows - 1) * cell:
                    ox, oy = sh.tile_origin(a.get("tile", 0))
                    cv.sspr(sh, ox, oy, 8, 8, x + ax, y + ay, cell, cell, 0,
                            1 if a.get("flip") else 0)
        if self.show_me:
            self.j.kinds().overlay(cv, th, n, x, y, cols, rows, cell, self.cam, sky, True)
        f = self.flash
        if f is not None and (f[0] != n or _ticks_diff(_ticks_ms(), f[3]) > FLASH_MS):
            f = self.flash = None
        if f is not None:
            fx, fy = f[1] - cx0, f[2] - cy0
            if 0 <= fx < cols and 0 <= fy < rows:
                g = 4 * u
                cv.rrect(x + fx * cell - g, y + fy * cell - g, cell + 2 * g, cell + 2 * g,
                         8 * u, None, th["value"], 2 * u)
                self.j.small(cv, "star", (x + (fx + 1) * cell, y + fy * cell - 20 * u, 20 * u,
                                          20 * u), th["value"], 1)
            self.ws.request_frame()


def _places(rows):
    return [(r.get("tag"), r.get("x"), r.get("y")) for r in rows]
