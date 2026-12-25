# Map (grep -n a name to jump there):
#   arm_prompt                 the edge a modal prompt opens on, neutralised
#   _Blit                      the cursor sprite's blittable
#   -- persistence             Pmem
#   Pmem                       a cart's 256 persistent signed ints
#   -- placed-actor scenes     Actor, Scenes, SceneWorld
#   Actor                      one placed actor from a scene
#   Scenes                     a cart's scenes, parsed
#   SceneWorld                 the live actor world a cart mutates
#   -- the popover             Popup
#   Popup                      the one popover: rows or a component
"""Self-contained console support widgets, extracted from Workstation
(runtime/shell/console.py) -- the cohesive, boundaried little classes with their own state
that don't belong to any one surface Layer or the router:

  * `_Blit`        -- the minimal blittable the cursor sprite + the #39 game->system
                      composite build (canvas.spr reads only w/h/pix/transparent).
  * `Pmem`         -- a cart's persistent 256x uint32 memory (TIC-80 pmem()).
  * `Actor`/`Scenes` -- a cart's placed-actor scenes (#85): read-only data rows +
                      the scene()/load_scene() accessor over the .moyscene blobs.
  * `Popup`        -- the one popover (#52, docs/theme_and_shell_2026-11.md §8.6): the
                      system menu's rows, or a bar widget's component.
  * `arm_prompt`   -- the input-edge neutraliser a modal prompt opens with.

All are backend-agnostic + MicroPython-safe: they take NO NAMES/canvas (they don't
draw chrome -- Popup/Launcher DRAWING lives on their owners), so this file is a
dependency-free leaf. The trivial helpers a couple of them need (`_ticks_ms` /
`_ticks_diff` / `_err_text` / `_in`) are duplicated here (time-/pure-only) rather
than imported back from console -- no circular import.
console.py imports these classes back so `console.Popup` /
`console.Pmem` / ... still resolve for its own use + the tests + host_app.
(`json` is imported for Scenes, which parses the .moyscene blobs -- available on
both CPython and MicroPython.)

(Launcher stayed in console.py: its draw() needs the palette NAMES + the shared
glyph raster (`ui.glyph`) + the tile-type constants, and its bare-construction
default needs Layout -- moving it would inject NAMES/a glyph fn into a class the
Workstation constructs, or pull the whole glyph vocabulary out here, i.e. the ugly
cross-import web. It's cohesive with the launcher-home rendering, so it's left put.)
"""
import json


from layout_base import bar_rows as _bar_rows
from ticks import _ticks_ms, _ticks_diff  # noqa: F401 -- re-exported
import moy_mem as _mem
from moy_store import pmem_cell as _pmem_cell


# What MicroPython's RuntimeError and CPython's RecursionError both say.
_TOO_DEEP = "maximum recursion depth exceeded"


def _err_text(exc):
    """A short, kid-readable one-liner for an exception (type: message). Robust
    on MicroPython, whose exceptions sometimes stringify oddly. A recursion
    that never stopped is said in plain words."""
    try:
        name = type(exc).__name__
    except Exception:  # noqa: BLE001
        name = "Error"
    try:
        msg = str(exc)
    except Exception:  # noqa: BLE001
        msg = ""
    if _TOO_DEEP in msg:
        return "The program called itself too many times"
    if name == "Stuck":         # the runaway watch's words, whole (moy_play.guest)
        return msg
    if name == "SystemExit":    # sys.exit("words") or sys.exit(3)
        code = exc.args[0] if exc.args else 0
        return ("exit %d" % code) if isinstance(code, int) else str(code)
    if not msg:
        return name
    msg = name + ": " + msg
    if " name '" in msg or "global '" in msg:      # a verb the cart does not have
        from moy_store_base import gone_text
        msg = gone_text(msg)
    return msg


def leaves(exc):
    """Whether what a cart raised is a sys.exit() with nothing to say, which
    ends it as `quit()` does. One with words or a code is its error."""
    return isinstance(exc, SystemExit) and not (exc.args and exc.args[0])


def rect_in(px, py, rect):
    """Whether (px, py) lies in `rect` (x, y, w, h): the one rect hit-test."""
    x, y, w, h = rect
    return x <= px < x + w and y <= py < y + h


def arm_prompt(ws):
    """Neutralise the input edge that opened a modal prompt, so the prompt's
    first frame cannot carry the still-latched A/Enter/tap straight into
    commit or cancel (#29): Blocks' prompts open through it; the prompt's own UI context then takes the byte held as it
    opened as typing nothing (its host's key), and the keyboard goes to text
    mode as its surface answers `typing` (runtime/shell/input_policy.py)."""
    # EVERYBODY let go: the shared object's meaning (every source), not a
    # driver's per-source "I hold nothing" (runtime/shell/input.py).
    ws.input.release_all()
    clear = getattr(ws.input, "clear_edges", None)
    if clear is not None:
        clear()
    if ws.pointer is not None:
        ws.pointer.click = False        # the tap that opened the prompt is not OK


class _Blit:
    """Minimal blittable for the cursor sprite (canvas.spr reads only these)."""
    def __init__(self, w, h, pix, transparent=-1):
        self.w = w
        self.h = h
        self.pix = pix
        self.transparent = transparent


def rotate_indices(pix, w, h, deg, transparent):
    """Rotate an indexed sprite (`pix` = w*h palette indices) by `deg` degrees, nearest-
    neighbour, expanding the canvas so no corner is clipped. Pixels that fall outside the
    source become -1 (Canvas.spr always skips index < 0), so the rotated sprite has clean
    transparent corners; the source's own `transparent` index is carried through. Pure
    integer/float pixel math -> host and device rotate identically (#85/#93 all-around
    rotation). Returns (out_pix, out_w, out_h)."""
    import math
    a = math.radians(deg)
    ca = math.cos(a)
    sa = math.sin(a)
    ow = int(abs(w * ca) + abs(h * sa) + 0.5) or 1
    oh = int(abs(w * sa) + abs(h * ca) + 0.5) or 1
    out = [-1] * (ow * oh)
    ocx = (ow - 1) * 0.5
    ocy = (oh - 1) * 0.5
    icx = (w - 1) * 0.5
    icy = (h - 1) * 0.5
    for oy in range(oh):
        ry = oy - ocy
        for ox in range(ow):
            rx = ox - ocx
            sx = ca * rx + sa * ry + icx     # inverse-rotate into the source
            sy = -sa * rx + ca * ry + icy
            ix = int(sx + 0.5)
            iy = int(sy + 0.5)
            if 0 <= ix < w and 0 <= iy < h:
                out[oy * ow + ox] = pix[iy * w + ix]
    return out, ow, oh


# --- the unlock banner --------------------------------------------------------

TOAST_MS = 2600          # how long the unlock banner stays on screen


# --- persistence --------------------------------------------------------------

class Pmem:
    """A cart's persistent memory: 256 x SIGNED 32-bit ints, TIC-80 pmem().

    Backend-agnostic (host + device share this). The Workstation builds one per
    cart, its cells read by moy_carts.load_pmem, and injects its `cell`
    accessor into make_api as `pmem(i[, v])`: read pmem(i) -> int, write
    pmem(i, v) -> RAM + a dirty mark, never a write to the store -- a
    no-change write does not even dirty it, so a cart writing the same value
    every frame stays clean.

    The cells are a Buf (moy_mem.buf) of 256 int32, off the gc heap as a
    sheet's pixels are, and a cell is read and written in C
    (moy_store.pmem_cell over native/moy_store/moy_pmem.h's moy_pmem_get and
    moy_pmem_set, the bodies a run in C's pmem verb takes too). `values()`
    lists them for a reader (the dev channel, a test).

    A save never stalls play, however often the cart writes (owner,
    2026-11-18). The Player's frame tail calls `tick`, which hands the cells
    to the store's saver (native/moy_store/moy_save.h) at most once per
    SAVE_MS while they moved: many writes collapse into one save. On a card
    the hand-over returns at once and the saver's task writes the record:
    one slot of pmem.bin (native/moy_store/moy_pmem.h), a few sectors written
    in place; the frame never waits for a save in flight. On internal flash,
    whose writes turn the cache off on both cores whatever task makes them,
    the saver writes then, at this frame boundary: one record appended to the
    pmem log (native/moy_store/moy_plog.h) where the board has one, written
    back into pmem.bin at an idle desk frame (moy_carts.tidy_pmem). Exit,
    pause and a crash call `flush`, which saves now and waits for whatever is
    in flight. A save the store refuses loses that one snapshot, never retried
    per frame.

    `saver` is the store side: later(cells) (handed over), now(cells) (on the
    medium when it returns), wait(). `on_write(cells)` is a plain synchronous
    writer, the same thing for a caller with no saver. `path` names the
    pmem.bin a Lua or compiled run saves itself to while it plays
    (device/moycore_glue.py)."""

    CELLS = 256
    SAVE_MS = 10000

    def __init__(self, cells=None, on_write=None, saver=None, path=None):
        # `cells`: a buffer of CELLS int32 a reader filled; none is all zero,
        # so an embedded/non-SD cart still gets working RAM. A slot holds a
        # SIGNED 32-bit integer -- exactly what SPEC.md 4.2 makes a Lua
        # integer, which is where every value comes from and goes back to.
        self.cells = cells if cells is not None else _mem.buf(4 * self.CELLS)
        self._on_write = on_write   # called(cells) to persist; None = volatile
        self._saver = saver
        self.path = path
        self._dirty = False
        self._last = None           # _ticks_ms of the last save `tick` made

    def cell(self, index, value=None):
        i = int(index)
        if value is None:
            return _pmem_cell(self.cells, i)
        if _pmem_cell(self.cells, i, int(value)):
            self._dirty = True
        return _pmem_cell(self.cells, i)

    def values(self):
        """The cells as a list of ints."""
        return [_pmem_cell(self.cells, i) for i in range(self.CELLS)]

    def tick(self, now):
        """The frame's save, if one is due: True when the cells were handed over."""
        if not self._dirty:
            return False
        saver = self._saver
        if saver is None and self._on_write is None:
            return False
        last = self._last
        if last is not None and _ticks_diff(now, last) < self.SAVE_MS:
            return False
        self._last = now
        self._dirty = False
        if saver is None:
            self._on_write(self.cells)
        else:
            saver.later(self.cells)
        return True

    def flush(self):
        """Persist the cells now IF a write changed them since the last save,
        and wait for any save still in flight. True when a save ran. Cleared
        before writing: a failed save loses that one snapshot."""
        saver = self._saver
        if not self._dirty:
            if saver is not None:
                saver.wait()
            return False
        if saver is None and self._on_write is None:
            return False
        self._dirty = False
        if saver is not None:
            saver.now(self.cells)
        else:
            self._on_write(self.cells)
        return True


# --- placed-actor scenes (#85) ----------------------------------------------
#
# A scene is a saved table of placed actors (a sprite + a world position + a tag),
# authored WYSIWYG and consumed once at cart start (data-only, #85 Variant A). Each
# .moyscene file is compact JSON: an ordered list of rows {tag, tile, x, y, flip,
# flags}; order is the spawn order and the default draw order. The cart reads the
# table in _init and spawns whatever it wants -- there is NO drawing here, so this
# lives once in shared code (host == device) and make_api just binds the accessors.


class Actor:
    """One placed actor from a scene (#85): a read-only data ROW the cart branches on.

    Attribute access -- a.tag / a.tile / a.x / a.y / a.flip / a.flags -- like the
    {tag, tile, x, y, flip, flags} JSON it came from. `tag` is the kind string code/
    blocks dispatch on; `tile` the sheet index (placement preview + default draw);
    `x`/`y` world-space ints; `flip` 0/1; `flags` an optional dict of kid-tunable
    extras. A scene's rows are read-only by convention (writing a scene back at
    runtime is out of scope -- that's pmem's job); a live actor of the world
    takes any other field a cart gives it (hero.vy = 0), kept in the instance
    dict every instance already has (no __slots__, on purpose), and reading one
    never set is Python's AttributeError, which the Lua rows match
    (runtime/run/lua_ext.py). MicroPython-safe (plain attributes, no
    dependencies)."""

    def __init__(self, tag="", tile=0, x=0, y=0, flip=0, flags=None):
        self.tag = str(tag)
        self.tile = int(tile)
        self.x = int(x)
        self.y = int(y)
        self.flip = int(flip)
        self.flags = flags if isinstance(flags, dict) else {}

    def __repr__(self):
        return "Actor(tag=%r, tile=%d, x=%d, y=%d, flip=%d)" % (
            self.tag, self.tile, self.x, self.y, self.flip)


class Scenes:
    """A cart's placed-actor scenes (#85), parsed from the scenes/*.moyscene blobs.

    Backend-agnostic + MicroPython-safe (json only). The Workstation builds one per
    cart from the raw {name: json-text} blobs moy_carts.load returns (+ the manifest's
    ordered names, element 0 = the default active scene) and injects scene()/
    load_scene() into make_api, so both the host and the device get the accessors from
    THIS one implementation. Parsing is lazy + memoised, so scene() is cheap even
    called every frame. The active scene resets to the default on each run via reset()
    (Player.start), so a load_scene() switch never leaks across a re-run ("resets on
    next _init", #85 Section 6). An absent/malformed scene yields an empty list -- a
    cart with no scenes just spawns nothing, never crashes."""

    def __init__(self, blobs=None, names=None):
        self._raw = dict(blobs) if blobs else {}
        if names:
            order = [n for n in names if n in self._raw]
        else:
            order = sorted(self._raw.keys())
        self.names = order                 # ordered scene names (0 = default active)
        self._default = order[0] if order else None
        self.active = self._default
        self._cache = {}                   # name -> [Actor], parsed once
        self._world = None                 # #109: the live mutable actor world (lazy)
        self.gen = 0                       # bumps on every put

    def copy(self):
        """An independent Scenes over the same blobs, at its default scene."""
        return Scenes(self._raw, self.names)

    def reset(self):
        """Back to the default active scene -- called at each run's start so a
        load_scene() switch doesn't persist into the next _init (#85). Also drops
        the parse cache: scene() hands out the CACHED Actor objects (fresh list,
        shared rows), so a cart that mutated its rows in-place would otherwise
        carry that drift into its next run. Re-parsing once per run is cheap. The
        live actor world (#109) is dropped too, so each run starts from the scene."""
        self.active = self._default
        self._cache = {}
        self._world = None

    def world(self):
        """The live mutable actor world (#109) for the actor-aware blocks + the
        touching()/move_actor()/remove_actor() cart-API verbs. One per run: it's
        created lazily here and dropped by reset() at each run's start, so a fresh
        run always projects from the scene again. make_api calls this once and binds
        the world's methods (host == device -- pure data, no drawing)."""
        if self._world is None:
            self._world = SceneWorld(self)
        return self._world

    def _parse(self, name):
        got = self._cache.get(name)
        if got is not None:
            return got
        actors = []
        blob = self._raw.get(name)
        if blob is not None:
            try:
                rows = json.loads(blob)
            except (ValueError, TypeError):
                rows = None
            if isinstance(rows, list):
                for r in rows:
                    if isinstance(r, dict):
                        actors.append(Actor(
                            r.get("tag", ""), r.get("tile", 0),
                            r.get("x", 0), r.get("y", 0),
                            r.get("flip", 0), r.get("flags")))
        self._cache[name] = actors
        return actors

    def scene(self, name=None):
        """Iterate a scene's actors (read-only rows). scene() -> the ACTIVE scene;
        scene(name) -> a named scene WITHOUT switching the active one. A missing or
        malformed scene yields an empty list (never raises). A fresh list copy each
        call, so a cart mutating it can't corrupt the parse cache."""
        n = self.active if name is None else name
        if n is None:
            return []
        return list(self._parse(n))

    def load_scene(self, name):
        """Set the active scene and return its actors; the live actor world
        starts afresh from it (the same scene again brings back what a run
        removed). An unknown name leaves the active scene and the world
        unchanged and returns [] (the graceful missing-scene path)."""
        if name in self._raw:
            self.active = name
            if self._world is not None:
                self._world.reset()
            return list(self._parse(name))
        return []

    def raw(self, name):
        """The raw .moyscene blob of scene `name` (None when absent) -- the
        placement editor (#85 Stage 2) parses this into its editable rows."""
        return self._raw.get(name)

    def put(self, name, text):
        """Replace scene `name`'s raw blob IN the live object (#85 Stage 2: the
        placement editor syncs each committed gesture here, so a PLAY without an
        explicit SAVE runs the freshest placement, which the run copies,
        `ProjectStore.play_world`). A NEW name joins the order (and
        becomes the default when there was none); the parse cache entry drops so
        the next scene() re-parses."""
        known = name in self._raw
        self._raw[name] = text
        self.gen += 1
        if not known:
            self.names.append(name)
            if self._default is None:
                self._default = name
            if self.active is None:
                self.active = name
        self._cache.pop(name, None)


# The live actors a run holds at most: a Lua run's world is capped at this
# (runtime/run/lua_ext.py's placement prelude), so add_actor is on both.
MAX_ACTORS = 256


class SceneWorld:
    """The live, mutable actor world for the actor-aware blocks (#109, #85 Section 8).

    `scene()` is READ-ONLY authored data (the placement, unchanged across runs); the
    world is the PLAYABLE projection the game acts on -- it MOVES and REMOVES actors
    and those changes persist across frames within a run. It is built LAZILY from the
    active scene's rows on first access (fresh, independent Actor copies, so touching
    the world never drifts the scene's parse cache), and dropped by Scenes.reset() at
    each run's start, so a fresh run always projects from the scene again.

    This is a classic cart's world; a cart that requires `moybyte.world` has the
    event world in its place (native/moy_world). The actor blocks compile to plain calls on these verbs -- `actors(tag)` (a SNAPSHOT list, so
    a for-each can safely remove during iteration), `touching(a, b)` (AABB over the
    8px tile boxes; `b` an Actor or a tag string), `move_actor`/`move_actor_to`,
    `remove_actor`, `add_actor` -- and the SAME verbs ship in make_api, so a kid who graduates to
    code calls exactly what they used to click. Backend-agnostic + MicroPython-safe
    (pure data, no drawing -- draw_scene lives in make_api, which owns the canvas)."""

    def __init__(self, scenes):
        self._scenes = scenes
        self._actors = None                # lazy: [Actor], built on first access

    def _ensure(self):
        if self._actors is None:
            live = []
            src = []
            if self._scenes is not None:
                try:
                    src = self._scenes.scene()
                except Exception:  # noqa: BLE001 -- a bad scene just spawns nothing
                    src = []
            for a in src:
                live.append(Actor(a.tag, a.tile, a.x, a.y, a.flip,
                                  dict(a.flags) if a.flags else None))
            self._actors = live
        return self._actors

    def reset(self):
        """Drop the live actors: the next access projects the active scene
        again (`Scenes.load_scene`)."""
        self._actors = None

    def actors(self, tag=None):
        """A SNAPSHOT list of the live actors (all of them, or only those of `tag`).
        A fresh list each call, so a `for each` loop over it can remove_actor() an
        item mid-iteration without skipping the next -- the remove-while-iterating
        trap is handled here, never by the kid (#85 Section 8)."""
        live = self._ensure()
        if tag is None:
            return list(live)
        return [a for a in live if a.tag == tag]

    def add(self, tag, tile, x, y):
        """A new live actor of `tag` drawing sheet tile `tile` at world (x, y),
        after every other actor (list order = draw order), answered so the
        cart can keep it. Past MAX_ACTORS live actors it raises, as a Lua
        run's world does."""
        live = self._ensure()
        if len(live) >= MAX_ACTORS:
            raise ValueError("add_actor: a run holds at most %d live actors"
                             % MAX_ACTORS)
        a = Actor(tag, tile, x, y)
        live.append(a)
        return a

    def first(self, tag):
        """The first live actor of `tag`, or None: what an observer of the
        run reads each frame (Editor Junior's hints), with no list made."""
        for a in self._ensure():
            if a.tag == tag:
                return a
        return None

    def remove(self, actor):
        """Remove `actor` from the live world (by identity). A no-op for an actor
        already gone or for None (a `remove actor` block outside a for-each), so a
        misplaced block never crashes the cart."""
        if actor is None:
            return
        live = self._ensure()
        for i in range(len(live)):
            if live[i] is actor:
                del live[i]
                return

    def move(self, actor, dx, dy):
        """Nudge `actor` by (dx, dy) world pixels. None -> no-op (a `move actor`
        block outside a for-each)."""
        if actor is not None:
            actor.x = int(actor.x + dx)
            actor.y = int(actor.y + dy)

    def move_to(self, actor, x, y):
        """Place `actor` at world (x, y). None -> no-op."""
        if actor is not None:
            actor.x = int(x)
            actor.y = int(y)

    def touching(self, a, b):
        """AABB overlap over the 8px tile boxes (#85 Section 8). `a` is an actor; `b`
        is an Actor OR a tag string. A tag tests `a` against ANY OTHER live actor of
        that tag (a==b identity is skipped, so an actor never 'touches' itself).
        Returns False for a None `a` (a `touching?` reporter outside a for-each)."""
        if a is None:
            return False
        if isinstance(b, Actor):
            return self._overlap(a, b)
        for other in self._ensure():
            if other is a:
                continue
            if other.tag == b and self._overlap(a, other):
                return True
        return False

    def _overlap(self, a, b):
        return (a.x < b.x + 8 and b.x < a.x + 8 and
                a.y < b.y + 8 and b.y < a.y + 8)


# --- the popover (#52; docs/theme_and_shell_2026-11.md §8.6) ----------------------
# The ONE popover: a panel anchored to a bar widget's cell, opening into the
# content side of its bar, drawn ON TOP of whatever screen is up, with its OWN
# open/selected state. Its contents are either ROWS -- the system menu, its
# first content, drawn as sysmenu_ui's card -- or a COMPONENT (popover.py:
# the calendar, the wifi panel, the power rows), one at a time.
#
# Rows are tuples; the first element is a kind:
#   ("header", text)               -- a dim section title; NOT cursor-selectable
#   ("sep",)                        -- a 1px separator line between groups
#   ("item", text, action)         -- a selectable row; `action` is called on activate
# The cursor (`sel`) only ever lands on "item" rows (move()/_clamp skip the rest);
# activate() runs the selected item's action then closes (close-on-select).
_POPUP_X = 0                  # panel left edge (flush to the screen left, x = 0)
_POPUP_Y = 18                 # the hang edge with no anchor: under an 18px top bar
_POPUP_W = 128                # panel width (~120-140px band; 128 keeps it clear of clock)
# A row whose icon (its 4th element) is this destroys: it draws in the danger
# rows' ink, and the cursor never OPENS on it, so one press of the key that
# opened the menu cannot delete.
DANGER_ICON = "trash"


class Popup:
    """The popover (#52, docs/theme_and_shell_2026-11.md §8.6): owns open/closed, what
    it holds (rows or a component) and the cursor; dismisses on an outside tap,
    B or ESC. Backend-agnostic -- the host and the device drive it through the
    same indexed canvas. `widget` names the bar widget it hangs from."""

    def __init__(self):
        self.open = False
        self.items = []               # list of row tuples (see module note above)
        self.sel = 0                  # index of the highlighted SELECTABLE row
        # Panel left edge. Stage 4 moved the ≡ toggle to the bar's RIGHT zone, so the
        # dropdown anchors UNDER it (hanging down-left to stay on screen) instead of the
        # old flush-left x=0. toggle_sysmenu sets this from the live ≡ button rect before
        # opening; it defaults to _POPUP_X so a Popup opened without an anchor (tests /
        # any future caller) still lands flush-left.
        self.anchor_x = _POPUP_X
        # The edge the panel hangs from: the bar's content-side edge, set by
        # toggle_sysmenu from the bar's rect. `up` grows it upward (a bar at the
        # bottom). None is a top bar's bottom (`layout_base.bar_rows`).
        self.anchor_y = None
        self.up = False
        # Geometry scale (#39/#58): the popup's rows hold fs-scaled petme128 text,
        # so the panel/row/hit geometry must scale WITH the system font or the rows
        # overlap (glass-found on the P4 at font scale 2). toggle_sysmenu sets this
        # from _effective_font_scale(); 1 keeps every product byte-identical (the
        # T-Deck / 320x240 baseline).
        self.fs = 1
        # The menu's ROWS are tap targets, so their height follows the chrome
        # scale (#203) while the labels stay on `fs`. Equal by default, which is
        # what keeps every tier byte-identical; the panel WIDTH stays on `fs`
        # because it is sized to hold text, not to be hit.
        self.cs = 1
        # A COMPONENT in place of the rows (popover.py), its panel size fixed
        # at open; `widget` the bar widget the panel hangs from.
        self.comp = None
        self.widget = None
        self.size = (0, 0)
        # The width the anchor was placed for (toggle_popover); 0 is the rows'
        # own `_POPUP_W * fs`.
        self.w = 0

    # -- open/close ----------------------------------------------------------
    def show(self, items, widget="menu"):
        """Open with `items`, cursor on the first selectable row."""
        self._drop_comp()
        self.items = list(items)
        self.widget = widget
        self.open = True
        self.sel = self._first_selectable()

    def show_component(self, comp, widget, size):
        """Open holding `comp` (a popover.py component) in a `size` panel."""
        self._drop_comp()
        self.items = []
        self.comp = comp
        self.widget = widget
        self.size = size
        self.open = True
        self.sel = 0

    def _drop_comp(self):
        comp = self.comp
        self.comp = None
        if comp is not None:
            self.widget = None        # it no longer holds what it held
            comp.closed()

    def close(self):
        self.open = False
        self.widget = None
        self._drop_comp()

    def toggle(self, items):
        """≡ pressed: open with `items` if closed, else close (the same control
        toggles it shut)."""
        if self.open:
            self.close()
        else:
            self.show(items)

    # -- selectable-row helpers ----------------------------------------------
    def _is_selectable(self, i):
        return 0 <= i < len(self.items) and self.items[i][0] == "item"

    def _first_selectable(self):
        """The first "item" row that is not a danger row (`DANGER_ICON`); the
        first "item" row where every one is; 0 where none is."""
        first = None
        for i in range(len(self.items)):
            it = self.items[i]
            if it[0] == "item":
                if len(it) < 4 or it[3] != DANGER_ICON:
                    return i
                if first is None:
                    first = i
        return 0 if first is None else first

    def _clamp_sel(self):
        if not self._is_selectable(self.sel):
            self.sel = self._first_selectable()

    # -- navigation (cursor skips headers/separators; clamps at the ends) -----
    def move(self, d):
        """Step the highlight by d (+1 down / -1 up), skipping non-selectable rows.
        Clamps at the first/last selectable row (no wrap)."""
        if not self.open or d == 0:
            return
        step = 1 if d > 0 else -1
        i = self.sel + step
        while 0 <= i < len(self.items):
            if self.items[i][0] == "item":
                self.sel = i
                return
            i += step
        # no further selectable row in that direction -> stay put (clamp)

    def activate(self):
        """Fire the selected row's action, then close (close-on-select). No-op when
        closed or the cursor isn't on a selectable row."""
        if not self.open:
            return
        self._clamp_sel()
        if self._is_selectable(self.sel):
            action = self.items[self.sel][2]
            self.close()              # close BEFORE running so the action can re-open
            if action is not None:
                action()

    # -- geometry + hit-testing ----------------------------------------------
    def panel_rect(self):
        """(x, y, w, h) of the open component's panel. The left edge is
        `anchor_x` (set under the bar widget by `_place_popover`); the drop
        under the bar scales by `cs`."""
        w, h = self.size if self.comp is not None else (self.w, 0)
        y = _bar_rows(self.cs) if self.anchor_y is None else self.anchor_y
        if self.up:
            y -= h
        return (self.anchor_x, y, w, h)
