# Map (grep -n a name to jump there):
#   Kinds             the cart's pictures as Ground, Backdrop and Things, and the drawers
#   Kinds.drawer      a drawer's stamps: tiles by number (the sky first in Backdrop), tags
#   Kinds.move        a picture to another drawer, everywhere it is used: what `Junior.did` notes of it
#   Kinds.new         "+ new": an empty picture of a kind, the stamp that wears it
#   Kinds.delete      a stamp gone, everywhere it is used: as a move
#   Kinds.sky_block   the drawing code's `cls`, whose colour is the game's sky
#   Kinds.look        a stamp in its kind's look: Ground's edge, Backdrop faded, a thing's dot
#   Kinds.tray        the drawers' tray: the three tabs, the open drawer's stamps, its + new
#   Kinds.overlay     "show me" over the Map's page: Ground hatched, Backdrop dotted, things ringed
"""Editor Junior's kinds of tile (docs/junior_learning_2026-12.md §2.1 and
§6): what the cart's pictures are in the game, named.

- **Ground**: a map tile whose picture has flag 0 set; Moy stands on it.
- **Backdrop**: a map tile whose picture has flag 0 clear; Moy passes.
- **Things**: the actors of the levels' scenes, a kind a tag.

A picture's kind is where it is used: worn by a thing it is in Things, on
map cells in Ground or Backdrop by its flag, and both where it is both.
Ground also holds every other drawn picture with its flag set, so a
picture moved there with no cell keeps its drawer; Backdrop the pictures
moved there this session with no cell, and the child's new pictures
(`NEW_TILES`) no thing wears. A thing kind with no thing placed is known by
its page in Rules: its program object keeps the picture (`"tile"`, which
the compile ignores), and a new kind made here is `t<tile>` until one is
placed.

A move between drawers changes the picture's kind everywhere it is used,
as one step of Undo (`move`): Ground and Backdrop swap by
the flag; a tile to Things turns every cell of it, on every level, into a
thing there; a kind to Ground or Backdrop turns each of its things into a
cell and sets the flag, and its object keeps the picture. A stamp deleted
(`delete`) is one step too, and so is "+ new".

**A kind nothing shows is said in the program.** A picture's kind is where it
is used: a cell, an actor, a rule, a tile the object keeps, a drawn picture's
flag. What none of these tells (a thing that stands nowhere, an empty picture,
one moved to a drawer before it is used) is a row of `kinds` in blocks.json,
[picture, drawer], and no other is (`_tell`). The compiler does not read it,
and a game without the list is read by the rest alone.

**The sky** is the colour of the drawing code's `cls` (the level page's
`on_draw`), stepped through `SKIES` by the Backdrop drawer's first stamp.
On Paint the stamp after it is **the backdrop picture** (`PICTURE`), the
game-sized paint image the game draws over the sky (junior_paint.py); it
stays in its drawer, as the sky does."""

import ui_draw as _ui
import blocks as B
import junior_rules as R
from blocks_catalog import COLORS

GROUND, BACKDROP, THINGS = "ground", "backdrop", "things"
DRAWERS = (GROUND, BACKDROP, THINGS)
SKY = -2                        # the Backdrop drawer's first stamp: the game's sky
PICTURE = -3                    # Paint's Backdrop drawer's second: the backdrop picture
FIXED = (SKY, PICTURE)          # Backdrop's stamps that are no sheet tile
ERASE = -1                      # the Map's eraser: an empty cell
STAYS = (SKY, PICTURE, ERASE)   # the stamps no drag carries to another drawer
SOLID = 1                       # flag 0: Ground, and a solid thing's picture
NEW_TILES = range(32, 255)      # the sheet's tiles new pictures are made in: to the map's last
SKIES = ("blue", "orange", "dark_blue", "pink", "green", "light_grey")
WORD = {GROUND: "ground", BACKDROP: "backdrop", THINGS: "things"}
TAB_W, TAB_H = 120, 48           # a drawer's tab, in desk units

# fillp patterns (SPEC.md 6: a set bit is a hole): half the pixels, and a
# diagonal line every four.
HALF = 0x5A5A
HATCH = 0x7BDE
EDGE = 0                        # Ground's firm edge, MOY64 black


def thing_tag(tile):
    """The tag a picture turned into a new kind of thing takes."""
    return "t" + str(tile)


class Kinds:
    """The kinds of the cart Junior `j` (runtime/editors/junior.py) edits."""

    def __init__(self, j):
        self.j = j
        self.ws = j.ws
        self.draft = None           # (tag, tile): the one to draw in a game with nobody in it (`first`)
        self._drawn = None          # (sheet, its gen, the tiles with a pixel painted)

    # -- the cart --------------------------------------------------------------------

    def _project(self):
        return self.ws.run.project

    def flag(self, t):
        fl = self._project().flags
        return fl is not None and 0 <= t < len(fl) and fl[t] & SOLID

    def drawn(self):
        """The sheet's tiles with a pixel painted. The drawers read it each
        frame, so it is kept until the sheet moves."""
        sh = self._project().sheet
        if sh is None:
            return ()
        got = self._drawn
        if got is None or got[0] is not sh or got[1] != sh.gen:
            out = set()
            pix, w = sh.pix, sh.w
            none = bytes(8 * w)
            for ty in range(sh.h // 8):
                at = ty * 8 * w
                if pix[at:at + 8 * w] == none:
                    continue
                for tx in range(sh.cols):
                    for x in range(at + tx * 8, at + tx * 8 + 8 * w, w):
                        if pix[x:x + 8] != none[:8]:
                            out.add(ty * sh.cols + tx)
                            break
            got = self._drawn = (sh, sh.gen, out)
        return got[2]

    def blank(self, t):
        return t not in self.drawn()

    def painted(self, t):
        """How many pixels of sheet tile `t` are painted; 0 for no tile."""
        sh = self._project().sheet
        if sh is None or t is None:
            return 0
        ox, oy = sh.tile_origin(t)
        n = 0
        for ly in range(8):
            for lx in range(8):
                if sh.pget(ox + lx, oy + ly):
                    n += 1
        return n

    def _levels(self):
        m = self.j.mapview()
        return [m.scene(n) for n in range(m.count())]

    def actors(self):
        """Every level's actors, level by level."""
        out = []
        for se in self._levels():
            out.extend(se.rows)
        return out

    def _object(self, tag):
        for o in self.j.program().get("objects") or ():
            if o.get("tag") == tag:
                return o
        return None

    def said(self):
        """The pictures whose kind only the program says: {picture: drawer}."""
        rows = self.j.program().get("kinds")
        if not isinstance(rows, list):
            return {}
        return {e[0]: e[1] for e in rows
                if isinstance(e, list) and len(e) == 2 and e[1] in DRAWERS and type(e[0]) is int and e[0] >= 0}

    def _tag_of(self, tile):
        """The kind of thing picture `tile` is said to be: the one whose
        object keeps it, else the one named for it."""
        for o in self.j.program().get("objects") or ():
            if o.get("tile") == tile and isinstance(o.get("tag"), str):
                return o["tag"]
        return thing_tag(tile)

    def tags(self):
        """The kinds of thing: the program's objects', but one with nothing
        in it, which no save keeps, the levels' actors', then those the
        program says and the one to draw."""
        prog = self.j.program()
        objs = [o for o in prog.get("objects") or () if "tile" in o or B.object_has_content(o)]
        out = R.tags_of({"objects": objs}, self.actors())
        for t, kind in self.said().items():
            if kind == THINGS and self._tag_of(t) not in out:
                out.append(self._tag_of(t))
        if self.draft is not None and self.draft[0] not in out:
            out.append(self.draft[0])
        return out

    def tile_of(self, tag):
        """The picture kind `tag` wears: its things', else its object's,
        else the one it is named for; None where it has none."""
        for a in self.actors():
            if a.get("tag") == tag:
                return a.get("tile", 0)
        o = self._object(tag)
        if o is not None and isinstance(o.get("tile"), int):
            return o["tile"]
        if self.draft is not None and self.draft[0] == tag:
            return self.draft[1]
        if tag[:1] == "t" and tag[1:].isdigit():
            return int(tag[1:])
        return None

    def placed(self, tag):
        """Whether a thing of kind `tag` stands on any level."""
        for a in self.actors():
            if a.get("tag") == tag:
                return True
        return False

    def has_rules(self, tag):
        return bool(R.strips(self.j.program(), tag))

    def _on_map(self):
        """The tiles map cells use (TileMap stores a tile + 1, 0 empty)."""
        tm = self._project().tilemap
        if tm is None:
            return set()
        return set(c - 1 for c in set(tm.cells) if c)

    def drawer(self, kind, picture=False):
        """Drawer `kind`'s stamps, in order: map tiles by number (the sky
        first in Backdrop, then the backdrop picture where `picture`, as on
        Paint), kinds of thing by tag (but a kind whose things were all made
        cells, `_to_tiles`)."""
        if kind == THINGS:
            # a kind whose things all became cells is its picture's tile
            # drawer's now; its page in Rules keeps it. A kind with no
            # thing placed whose picture no cell wears waits here (the
            # starter's critter).
            out = []
            on_map = self._on_map()
            said = self.said()
            for tag in self.tags():
                o = self._object(tag)
                told = said.get(self.tile_of(tag)) if said else None
                if (o is None or "tile" not in o or o["tile"] not in on_map) if told is None \
                        else told == THINGS:
                    out.append(tag)
                elif self.placed(tag):
                    out.append(tag)
            return out
        fl = self._project().flags
        used = self._on_map()
        for t, told in self.said().items():
            if told != THINGS:
                used.add(t)
        worn = set(t for t in (self.tile_of(tag) for tag in self.tags()) if t is not None)
        out = []
        n = len(fl) if fl is not None else 0
        for t in range(n):
            solid = fl[t] & SOLID
            if kind == GROUND:
                if solid and (t in used or (t not in worn and not self.blank(t))):
                    out.append(t)
            elif not solid and (t in used or (t not in worn and t in NEW_TILES and not self.blank(t))):
                out.append(t)
        if kind == GROUND:
            return out
        return [SKY, PICTURE] + out if picture else [SKY] + out

    def kind_of(self, key):
        """The drawer stamp `key` is in: a tag's Things, a tile's by its flag."""
        if isinstance(key, str):
            return THINGS
        if key in FIXED:
            return BACKDROP
        return GROUND if self.flag(key) else BACKDROP

    def picture(self, key):
        """The sheet tile stamp `key` shows, or None (the sky, the backdrop
        picture, the eraser)."""
        if isinstance(key, str):
            return self.tile_of(key)
        return key if key >= 0 else None

    def tab_look(self, cv, th, kind, r):
        """Drawer `kind`'s tab picture centred in `r`, of the cart's own
        tiles: Ground, the hero standing on a slab of its tiles (what you
        stand on); Backdrop, a framed picture of the sky with its tiles in
        it (what is behind); Things, the first three side by side. Nothing
        where the drawer is empty."""
        x, y, w, h = r
        sh = self._project().sheet
        if sh is None:
            return
        u = self.j.u
        s = 3 * u if kind == THINGS and w >= 80 * u else 2 * u
        z = 8 * s
        keys = self.drawer(kind)
        n = 0
        cx, cy = x + w // 2, y + h // 2
        if kind == THINGS:
            fit = min(3, w // (z + 2 * u))
            pitch = z + 2 * u
            left = cx - (min(fit, len(keys)) * pitch - 2 * u) // 2
            for k in keys:
                t = self.tile_of(k)
                if t is None:
                    continue
                if n == fit:
                    break
                ox, oy = sh.tile_origin(t)
                cv.sspr(sh, ox, oy, 8, 8, left + n * pitch, cy - z // 2, z, z, 0)
                n += 1
            return
        tiles = [k for k in keys if k != SKY and k >= 0]
        if not tiles and kind == GROUND:
            return
        fit = min(3, (w - 4 * u) // z)
        if kind == GROUND:
            left = cx - fit * z // 2
            for i in range(fit):
                t = tiles[i % len(tiles)]
                ox, oy = sh.tile_origin(t)
                cv.sspr(sh, ox, oy, 8, 8, left + i * z, cy, z, z, 0)
            hero = self.j.hero()
            hero = self.tile_of(hero) if hero is not None else None
            if hero is not None:
                ox, oy = sh.tile_origin(hero)
                cv.sspr(sh, ox, oy, 8, 8, cx - z // 2, cy - z, z, z, 0)
            return
        fw, fh = fit * z + 6 * u, z + 6 * u + 2 * u
        fx, fy = cx - fw // 2, cy - fh // 2
        cv.rect(fx - u, fy - u, fw + 2 * u, fh + 2 * u, 0)
        cv.rect(fx, fy, fw, fh, 4)
        cv.rect(fx, fy, fw, u, 9)
        cv.rect(fx + 3 * u, fy + 3 * u, fw - 6 * u, fh - 6 * u, self.sky_ink())
        for i, t in enumerate(tiles[:fit]):
            ox, oy = sh.tile_origin(t)
            cv.sspr(sh, ox, oy, 8, 8, fx + 3 * u + i * z, fy + 4 * u, z, z, 0)

    # -- the sky ---------------------------------------------------------------------

    def sky_block(self, prog=None):
        """The level's drawing code's first `cls` block, or None."""
        prog = self.j.program() if prog is None else prog
        for s in prog.get("scripts") or ():
            if isinstance(s, dict) and s.get("t") == "on_draw":
                for b in s.get("c") or ():
                    if isinstance(b, dict) and b.get("t") == "cls":
                        return b
        return None

    def sky(self):
        """The sky's colour name (the starter's blue where the cart has no cls)."""
        b = self.sky_block()
        c = (b.get("p") or {}).get("color") if b is not None else None
        return c if c in COLORS else SKIES[0]

    def sky_ink(self):
        return COLORS.index(self.sky())     # the cls slot's names, in palette order

    def next_sky(self, prog):
        """The sky in `prog` stepped to the next of `SKIES` (a Blocks edit,
        `Junior.edit`'s fn); False where the cart has no cls."""
        b = self.sky_block(prog)
        if b is None:
            return False
        p = b.setdefault("p", {})
        c = p.get("color")
        p["color"] = SKIES[(SKIES.index(c) + 1) % len(SKIES)] if c in SKIES else SKIES[0]
        return True

    # -- a move ----------------------------------------------------------------------

    def _tell(self, tile=None, kind=None):
        """The program's `kinds` made again, picture `tile` now of `kind`
        (None: gone): of it and of those said already, each that no cell,
        actor, rule or drawing shows in its drawer."""
        want = self.said()
        want.pop(tile, None)
        if kind is not None:
            want[tile] = kind
        prog = self.j.program()
        was = prog.pop("kinds", None)
        rows = []
        for d in DRAWERS:
            mine = [t for t in want if want[t] == d]
            shown = self.drawer(d) if mine else ()
            rows += [[t, d] for t in mine if (self._tag_of(t) if d == THINGS else t) not in shown]
        rows.sort()
        if was is not None:
            prog["kinds"] = was
        if rows != (was or []):
            self.j.edit_quietly(_say, rows)

    def _keep(self, tag, tile):
        """Kind `tag`, which stands on no level, keeps picture `tile`."""
        if tag != thing_tag(tile):
            o = self._object(tag)
            if o is None or o.get("tile") != tile:
                self.j.edit_quietly(_wear, tag, tile)
        self._tell(tile, THINGS)

    def erased(self, tag, tile):
        """A thing of kind `tag` was rubbed out: the last one leaves the kind
        in its drawer."""
        if not self.placed(tag):
            self._keep(tag, tile)

    def settle(self):
        """Part of every edit: the one to draw is the game's from its first
        edit on, a kind whose last rule went stays, and a program this edit
        writes says no kind that something shows by now."""
        if self.draft is not None:
            tag, tile = self.draft
            o = self._object(tag)
            if not self.placed(tag) and (o is None or "tile" not in o):
                self._keep(tag, tile)
        for o in self.j.program().get("objects") or ():
            tag = o.get("tag")
            if isinstance(tag, str) and "tile" not in o and not B.object_has_content(o) \
                    and tag not in self.tags() and self.tile_of(tag) is not None:
                self._keep(tag, self.tile_of(tag))
        if self.j.program().get("kinds") and self.j._be().dirty:
            self._tell()

    def _paint(self, tile, pixels):
        """Picture `tile`'s 64 pixels, row by row."""
        for k in range(64):
            self._project().sheet.tset(tile, k % 8, k // 8, pixels[k])

    def _set_flag(self, t, on):
        fl = self._project().flags
        if fl is None or not 0 <= t < len(fl) or bool(fl[t] & SOLID) == bool(on):
            return False
        fl[t] ^= SOLID
        self._project().flags_dirty = True
        return True

    def tag_for(self, tile):
        """The kind picture `tile` becomes as a thing: a kind whose object
        keeps it and has no thing placed, else the hero while it has no
        picture, else a new one."""
        for o in self.j.program().get("objects") or ():
            tag = o.get("tag")
            if o.get("tile") == tile and isinstance(tag, str) and not self.placed(tag):
                return tag
        hero = self.j.hero()
        if hero is not None and self.tile_of(hero) is None:
            return hero
        return thing_tag(tile)

    def move(self, key, to):
        """Stamp `key` moved to drawer `to`, everywhere its picture is used:
        ((key, kind), (key', kind')), where Undo and Redo of it land, or None
        where it changes nothing (the hero stays a thing, the sky stays the
        sky)."""
        was = self.kind_of(key)
        if key == SKY or key == ERASE or to == was or to not in DRAWERS:
            return None
        if isinstance(key, str) and key == self.j.hero():
            return None
        if isinstance(key, str):
            got = self._to_tiles(key, to)
        elif to == THINGS:
            got = self._to_things(key)
        else:
            self._set_flag(key, to == GROUND)
            self._tell(key, to)
            got = key
        if got is None:
            return None
        return (key, was), (got, to)

    def solid(self, tag):
        """Whether kind `tag` is solid: its picture's flag 0, Ground's."""
        t = self.tile_of(tag)
        return t is not None and bool(self.flag(t))

    def set_solid(self, tag):
        """Kind `tag`'s solid switch flipped (§2.1): its picture's flag 0,
        so every use of the picture turns with it. A move's answer, or None
        (the hero has no switch; a kind with no picture)."""
        t = self.tile_of(tag)
        if t is None or tag == self.j.hero():
            return None
        if not self._set_flag(t, not self.flag(t)):
            return None
        return (tag, THINGS), (tag, THINGS)

    def _to_things(self, tile):
        """Every cell of picture `tile`, on every level and what its width
        hides, a thing of one kind there: that kind's tag."""
        tag = self.tag_for(tile)
        tm = self._project().tilemap
        m = self.j.mapview()
        h = m.size()[1]
        any_ = False
        for n in range(m.count()):
            w = m.held(n)
            se = m.scene(n)
            moved = False
            lx0, ly0 = m.origin(n)
            for cy in range(ly0, ly0 + h):
                for cx in range(w):
                    mx = lx0 + cx
                    if tm is not None and tm.mget(mx, cy) == tile:
                        tm.mset(mx, cy, -1)
                        se.rows.append({"tag": tag, "tile": tile, "x": mx * 8, "y": cy * 8,
                                        "flip": 0})
                        moved = True
            if moved:
                tm.dirty = True
                tm.gen += 1
                se.sel = None
                m._wrote(n)
                any_ = True
        if any_:
            self._tell(tile, THINGS)
        else:
            self._keep(tag, tile)
        return tag

    def _to_tiles(self, tag, to):
        """Every thing of kind `tag` a map cell of its picture where it
        stood, the picture's flag set for Ground and cleared for Backdrop:
        the picture."""
        tile = self.tile_of(tag)
        if tile is None:
            return None
        tm = self._project().tilemap
        m = self.j.mapview()
        for n in range(m.count()):
            se = m.scene(n)
            keep = [a for a in se.rows if a.get("tag") != tag]
            if len(keep) == len(se.rows):
                continue
            for a in se.rows:
                if a.get("tag") == tag and tm is not None:
                    tm.mset(a["x"] // 8, a["y"] // 8, tile)
            se.rows[:] = keep
            se.sel = None
            m._wrote(n)
        if tm is not None:
            tm.dirty = True
            tm.gen += 1
        self._set_flag(tile, to == GROUND)
        o = self._object(tag)
        if o is not None and o.get("tile") != tile:
            self.j.edit_quietly(_keep_tile, tag, tile)
        self._tell(tile, to)
        return tile

    # -- + new -----------------------------------------------------------------------

    def _spare(self, kind=THINGS):
        """The tile drawer `kind`'s next picture is made in: a blank one of
        `NEW_TILES` that no cell, thing, rule or counter uses, one already
        made before the others, but one the program gives a thing for Things
        alone; None where every one is taken."""
        used = self._on_map()
        for b in R.counters(self.j.program()):
            used.add(b["p"].get("pic"))
        worn = set(self.said())
        hero = self.j.hero()
        for tag in self.tags():
            t = self.tile_of(tag)
            if tag == hero or self.placed(tag) or self.has_rules(tag) \
                    or (kind != THINGS and self._object(tag) is not None):
                used.add(t)
            worn.add(t)
        drawn = self.drawn()
        sh = self._project().sheet
        spare = None
        for t in NEW_TILES:
            if sh is None or t >= sh.cols * (sh.h // 8):
                break
            if t in used or t in drawn:
                continue
            if t in worn:
                return t
            if spare is None:
                spare = t
        return spare

    def room(self):
        """Whether `new` has a picture to give."""
        taken = len(self.drawn()) + len(self._on_map()) + len(self.tags()) \
            + len(R.counters(self.j.program()))
        return taken < len(NEW_TILES) - 32 or self._spare() is not None

    def new(self, kind):
        """An empty picture of drawer `kind` in the sheet's next one
        (`_spare`), its flag the kind's (set for Ground): its stamp, or None
        where every picture is taken. One that waits already (`waiting`) is
        it, and nothing changes."""
        got = self.waiting(kind)
        t = self._spare(kind)
        if got is not None or t is None:
            return got
        self._set_flag(t, kind == GROUND)
        if kind != THINGS:
            self._tell(t, kind)
            return t
        tag = self.tag_for(t)
        self._keep(tag, t)
        return tag

    def waiting(self, kind):
        """The empty picture of drawer `kind` that "+ new" made before, by its
        stamp, or None."""
        t = self._spare(kind)
        if kind != THINGS:
            return t if t is not None and self.said().get(t) == kind else None
        for tag in self.tags() if t is not None else ():
            if self.tile_of(tag) == t:
                return tag
        return None

    def first(self):
        """The empty picture Paint opens on in a game with nobody in it, or
        None. To look at it is no edit, so the cart has nothing of it till
        the next one (`settle`)."""
        if self.draft is None:
            t = self._spare()
            if t is not None:
                self.draft = (self.tag_for(t), t)
        return self.draft and self.draft[0]

    # -- a stamp deleted -------------------------------------------------------------

    def uses(self, key):
        """What wears stamp `key`: (how many cells or things on the levels,
        whether a rule or a counter does)."""
        t = self.picture(key)
        if isinstance(key, str):
            n = sum(1 for a in self.actors() if a.get("tag") == key)
            told = self.has_rules(key) and key != self.j.hero()
        else:
            tm = self._project().tilemap
            n = 0 if tm is None else sum(1 for c in tm.cells if c == key + 1)
            told = False
        return n, told or (not self._shared(key, t) and any(
            b["p"].get("pic") == t for b in R.counters(self.j.program())))

    def _shared(self, key, t):
        """Whether another stamp than `key` wears picture `t`."""
        if isinstance(key, str) and t in self._on_map():
            return True
        for tag in self.tags():
            if tag != key and self.tile_of(tag) == t:
                return True
        return False

    def can_delete(self, key):
        """Whether `delete` has something to take: a sheet picture, the
        hero's while it is drawn or on a level."""
        t = self.picture(key)
        return t is not None and (key != self.j.hero() or not self.blank(t) or self.placed(key))

    def delete(self, key):
        """Stamp `key` gone: its cells or things on every level, a thing's
        rules and those of others that touch it, and, where no other stamp
        wears it, its picture and the counters that show it. The hero's
        stamp stays, empty, with its rules. A move's answer: it lands on the
        drawer's stamp before it."""
        if not self.can_delete(key):
            return None
        t = self.picture(key)
        was = self.kind_of(key)
        row = self.drawer(was)
        hero = key == self.j.hero()
        shared = self._shared(key, t)
        if isinstance(key, str):
            m = self.j.mapview()
            for n in range(m.count()):
                se = m.scene(n)
                keep = [a for a in se.rows if a.get("tag") != key]
                if len(keep) != len(se.rows):
                    se.rows[:] = keep
                    se.sel = None
                    m._wrote(n)
            if not hero and self.draft is not None and self.draft[0] == key:
                self.draft = None
        else:
            tm = self._project().tilemap
            if tm is not None and t in self._on_map():
                cells = tm.cells
                for i in range(len(cells)):
                    if cells[i] == t + 1:
                        cells[i] = 0
                tm.dirty = True
                tm.gen += 1
        self.j.edit_quietly(_delete, key, hero, None if shared else t)
        if not shared:
            self._paint(t, bytes(64))
            self._set_flag(t, False)
        if self.said().get(t) == was:
            self._tell(t)
        left = self.drawer(was)
        at = row.index(key) if key in row else 0
        if hero:
            now = (key, was)
        elif left and left[max(0, at - 1)] != SKY:
            now = (left[max(0, at - 1)], was)
        else:
            now = (self.j.hero() or (self.tags() or [SKY])[0], THINGS)
        return (key, was), now

    # -- the looks -------------------------------------------------------------------

    def look(self, cv, th, key, r, ground):
        """Stamp `key`'s picture in its kind's look, centred in `r` on
        `ground`: Ground with its firm edge, Backdrop on the sky faded into
        it, a thing with its rule dot (a solid thing Ground's edge too); the
        sky a tile of its colour."""
        x, y, w, h = r
        u = self.j.u
        s = min(w, h) * 2 // 3 // 8 * 8 or 8
        px, py = x + (w - s) // 2, y + (h - s) // 2
        if key == SKY:
            cv.rrect(px, py, s, s, _ui.corner(6 * u), self.sky_ink(), th["border"], u)
            return
        if key == PICTURE:
            self.j.paintview().backdrop_look(cv, th, x + w // 2, y + h // 2, s)
            return
        t = self.picture(key)
        sh = self._project().sheet
        if t is None or sh is None:
            return
        kind = self.kind_of(key)
        if kind == BACKDROP:
            ground = self.sky_ink()             # a backdrop picture fades into the sky
            cv.rect(px, py, s, s, ground)
        ox, oy = sh.tile_origin(t)
        cv.sspr(sh, ox, oy, 8, 8, px, py, s, s, 0)
        if kind == GROUND or (kind == THINGS and self.flag(t)):     # a solid thing too
            e = max(2, s // 16)
            for k in range(e):
                cv.rectb(px - e + k, py - e + k, s + 2 * (e - k), s + 2 * (e - k), EDGE)
        if kind == BACKDROP:
            cv.fillp(HALF)
            cv.rect(px, py, s, s, ground)
            cv.fillp()
        elif kind == THINGS:
            self.dot(cv, th, key, px + s, py, max(4, s // 8))

    def dot(self, cv, th, tag, x, y, rad):
        """Kind `tag`'s rule dot centred at (x, y): filled where its kind
        has rules, a ring where it has none."""
        ink = th["value"]
        cv.circ(x, y, rad + 2, th["panel"])
        if self.has_rules(tag):
            cv.circ(x, y, rad, ink)
        else:
            cv.circb(x, y, rad, ink)

    # -- the tray --------------------------------------------------------------------

    def tray(self, cv, th, page, target, r, S, gap, tail=0):
        """The drawers in tray `r`: the three tabs along its top (the open
        one joined to the strip under it), and in the strip the open
        drawer's stamps from `page.first` (the picked one lit), ‹ and › where
        they are more than fit, and the dashed + new, `tail` pixels left free
        at its end; `S` a stamp and `gap` between. Each a target, the stamps
        `target` ("stamp", "pic"): (the tabs' row of focus stops, the
        stamps', the strip's rect)."""
        j = self.j
        u = j.u
        x, y, w, h = r
        th_ = TAB_H * u
        tw = TAB_W * u
        bg, fill = th["surface_alt"], th["surface"]
        strip = (x, y + th_, w, h - th_)
        cv.rrect(strip[0], strip[1], strip[2], strip[3], _ui.corner(14 * u), fill, th["border"], _ui.rim(2 * u))
        tabs = []
        for i, kind in enumerate(DRAWERS):
            t = (x + 16 * u + i * (tw + gap), y, tw, th_ + 2 * u)
            on = kind == page.drawer
            cv.rrect(t[0], t[1], t[2], t[3], _ui.corner(12 * u), fill if on else bg,
                     th["value"] if on else th["border"], 2 * u if on else _ui.rim(2 * u))
            if on:
                cv.rect(t[0] + 2 * u, y + th_ - 2 * u, tw - 4 * u, 6 * u, fill)
            else:
                cv.rect(t[0], y + th_, tw, 2 * u, th["border"])
            pr = (t[0] + 4 * u, y, th_, th_) if j.words else (t[0], y, tw, th_)
            self.tab_look(cv, th, kind, pr)
            if j.words:
                _ui.label(cv, (t[0] + th_, y, tw - th_ - 4 * u, th_), WORD[kind],
                          th["ink"] if on else th["ink_dim"], 1)
            j._target((t[0], y, tw, th_), ("drawer", kind), tabs)
        pad = (strip[3] - S - (16 * u if j.words else 0)) // 2
        sx, sy = x + pad, strip[1] + pad
        row = []
        keys = self.drawer(page.drawer, page.TAB == "paint")
        room = x + w - pad - tail - sx
        fit = max(1, (room + gap) // (S + gap) - 1)        # less the + new
        more = len(keys) > fit
        if more:
            fit = max(1, (room - 2 * (S // 2 + gap) + gap) // (S + gap) - 1)
        first = max(0, min(page.first, len(keys) - fit))
        page.first = first
        if more:
            a = (sx, sy, S // 2, S)
            live = first > 0
            j.small(cv, "arrow_left", a, th["ink"] if live else th["ink_dim"])
            if live:
                j._target(a, ("tray", -1), row)
            sx += S // 2 + gap
        for i in range(first, min(len(keys), first + fit)):
            key = keys[i]
            k = (sx, sy, S, S)
            on = key == page.picked()
            f, edge, _i = j.plate(on)
            f = f if on else bg
            cv.rrect(k[0], k[1], S, S, _ui.corner(12 * u), f, edge, 2 * u if on else _ui.rim(2 * u))
            self.look(cv, th, key, k, f)
            if j.words:             # a picture's number alone: the lit tab names its drawer
                n = i + 1 - sum(f in keys for f in FIXED)
                j._word(cv, th, k, str(n) if n > 0 and not isinstance(key, str) else self.word(key),
                        u, (gap // u - 4) // 2)
            j._target(k, (target, key), row)
            sx += S + gap
        k = (sx, sy, S, S)
        j._dashed(cv, k, th["border"], u)
        j.mark(cv, "plus", k, th["ink_dim"])
        if self.room():
            j._word(cv, th, k, "new", u, (gap // u - 4) // 2)
            j._target(k, ("new", page.drawer), row)
        else:                           # every picture is taken
            cv.fillp(HALF)
            cv.rect(k[0], k[1], S, S, fill)
            cv.fillp()
        sx += S + gap
        if more:
            a = (sx, sy, S // 2, S)
            live = first + fit < len(keys)
            j.small(cv, "arrow_right", a, th["ink"] if live else th["ink_dim"])
            if live:
                j._target(a, ("tray", 1), row)
        return tabs, row, (strip[0], sy, strip[2] - pad, S)

    def word(self, key):
        """Stamp `key`'s word: its kind's tag, the sky, a picture's drawer and
        its number in it."""
        if isinstance(key, str):
            return key
        if key == SKY:
            return "sky"
        if key == PICTURE:
            return "picture"
        if key == ERASE:
            return "erase"
        kind = self.kind_of(key)
        keys = [k for k in self.drawer(kind) if k not in FIXED]
        return WORD[kind] + (" %d" % (keys.index(key) + 1) if key in keys else "")

    # -- "show me" -------------------------------------------------------------------

    def overlay(self, cv, th, n, x, y, cols, rows, cell, cam, sky, show):
        """The kinds over level `n`'s page as drawn (its first cell `cam`):
        Backdrop faded to `sky` (drawn under the lattice and the things);
        with `show` (drawn over them), Ground hatched inside its firm edges,
        Backdrop's dotted outline, and every thing ringed with its rule
        dot, a solid one hatched inside its ring."""
        p = self._project()
        tm, fl = p.tilemap, p.flags
        if tm is None or fl is None:
            return
        lx0, ly0 = self.j.mapview().origin(n)
        u = self.j.u
        cx0, cy0 = cam
        x0 = lx0 + cx0
        cy0 = ly0 + cy0
        e = max(2, cell // 12)
        for cy in range(rows):
            for cx in range(cols):
                t = tm.mget(x0 + cx, cy0 + cy)
                if t < 0:
                    continue
                gx, gy = x + cx * cell, y + cy * cell
                if not fl[t] & SOLID:
                    if show:
                        self._edges(cv, tm, fl, x0 + cx, cy0 + cy, gx, gy, cell, 2 * u,
                                    False, th["ink"])
                    else:
                        cv.fillp(HALF)
                        cv.rect(gx, gy, cell, cell, sky)
                        cv.fillp()
                elif show:
                    cv.fillp(HATCH)
                    cv.rect(gx, gy, cell, cell, EDGE)
                    cv.fillp()
                    self._edges(cv, tm, fl, x0 + cx, cy0 + cy, gx, gy, cell, e, True, EDGE)
        if not show:
            return
        sh = p.sheet
        for a in self.j.mapview().scene(n).rows:
            ax = (a["x"] - x0 * 8) * cell // 8
            ay = (a["y"] - cy0 * 8) * cell // 8
            if not (0 <= ax <= (cols - 1) * cell and 0 <= ay <= (rows - 1) * cell):
                continue
            mx, my = x + ax + cell // 2, y + ay + cell // 2
            rad = cell * 3 // 4
            t = a.get("tile", 0)
            if 0 <= t < len(fl) and fl[t] & SOLID:
                cv.fillp(HATCH)
                cv.circ(mx, my, rad, EDGE)
                cv.fillp()
            for k in range(3 * u):
                cv.circb(mx, my, rad + k, th["value"])
            cv.circb(mx, my, rad + 3 * u, EDGE)
            if sh is not None:
                self.dot(cv, th, a.get("tag", ""), mx + rad * 7 // 10, my - rad * 7 // 10,
                         max(3 * u, cell // 7))

    def _edges(self, cv, tm, fl, mx, my, gx, gy, cell, e, solid, ink):
        """The sides of cell (mx, my) where its neighbour is not of its
        kind: firm (`e` thick) for Ground, dotted for Backdrop."""
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            t = tm.mget(mx + dx, my + dy)
            if t >= 0 and bool(fl[t] & SOLID) == solid:
                continue
            if dx:
                r = (gx + (cell - e if dx > 0 else 0), gy, e, cell)
            else:
                r = (gx, gy + (cell - e if dy > 0 else 0), cell, e)
            if not solid:
                cv.fillp(HALF)
            cv.rect(r[0], r[1], r[2], r[3], ink)
            if not solid:
                cv.fillp()


def _keep_tile(prog, tag, tile):
    """Kind `tag`'s object keeps picture `tile` (a Blocks edit)."""
    for o in prog.get("objects") or ():
        if o.get("tag") == tag:
            o["tile"] = tile
            return


def _say(prog, rows):
    """The program's `kinds` now `rows` (a Blocks edit)."""
    if rows:
        prog["kinds"] = rows
    else:
        prog.pop("kinds", None)


def _wear(prog, tag, tile):
    """Kind `tag`'s object, made where it has none, wears picture `tile`."""
    R._scripts(prog, tag, make=True)
    _keep_tile(prog, tag, tile)


def _forget(prog, tag):
    """Kind `tag`'s object gone, where it has one. Whether it had."""
    objs = prog.get("objects") or []
    for i, o in enumerate(objs):
        if o.get("tag") == tag:
            del objs[i]
            return True
    return False


def _delete(prog, key, hero, tile):
    """What the program has of stamp `key` gone (a Blocks edit): a thing's
    object and the other pages' rules that touch it, and the counters that
    show `tile`; the hero's object only keeps the picture. Whether anything
    changed."""
    got = False
    if hero:
        if not any(o.get("tag") == key and o.get("tile") is not None
                   for o in prog.get("objects") or ()) and tile is not None:
            _wear(prog, key, tile)
            got = True
    elif isinstance(key, str):
        got = _forget(prog, key)
        for page, _tag in R.pages(prog):
            for i in range(len(R.strips(prog, page)) - 1, -1, -1):
                if R.strips(prog, page)[i].when in ("bump:" + key, "touch:" + key):
                    R.remove_rule(prog, page, i)
                    got = True
    if tile is not None:
        for b in R.counters(prog):
            if b["p"].get("pic") == tile:
                R.remove_counter(prog, b["p"]["var"])
                got = True
    return got
