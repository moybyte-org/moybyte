# Map (grep -n a name to jump there):
#   settings                 the manifest's `world`, checked: what opens a world, on either tier
#   refusal                  why a world cart may not start, or None
#   Stage                    the cart itself, as a handler's `self`
#   WorldRun                 a Python cart's world, over the module moy_world
#   WorldRun.namespace       the names the cart is handed
#   WorldRun.tick            one tick: _update, the step, the events' handlers
#   WorldRun.draw_scene      the actors drawn, and the overlay
#   WorldRun.load_scene      a scene's rows spawned by kind
#   WorldRun.text            what the desync check compares beside the globals
"""The 2D event world of a cart that requires the extension `moybyte.world`
(docs/moy_cart_api.md, "The event world"; docs/future/world2d_2026-12.md
section A). The world itself is native/moy_world, reached as the module
`moy_world`; this is a Python run's side of it, which the Player opens beside
the cart's namespace and ticks in place of its `_update`. A Lua and a compiled
run's side is C (native/moycore/moycore_world.h, moycore_world_wasm.h) and
takes `settings` alone from here."""

from array import array

import moy_world as _mw
from moy_image import Image

KEYS = ("actors", "events", "solid", "view", "bounds")
_BOX_INK = 8                    # the overlay's boxes and labels
# One draw's scratch, no run's own: a batch's rows and one actor's place.
_ROWS = array("h", bytearray(2 * 4 * 257))
_AT = array("i", (0, 0, 0, 0, 0))


def _number(d, key, lo, hi, first):
    v = d.get(key, first)
    if type(v) is not int or not lo <= v <= hi:
        raise ValueError('world: "%s" is a whole number, %d to %d' % (key, lo, hi))
    return v


def settings(cart):
    """The cart's world as its manifest sets it up: the actors' and the events'
    caps, the wall flag, whether the view is from the side, and the bounds or
    None (what `moycore.world2d` takes). ValueError names the field that is
    wrong."""
    d = cart.get("world")
    if d is None and cart.get("path"):
        from moy_carts import world_of
        d = world_of(cart["path"])
    if d is None:
        d = {}
    if not isinstance(d, dict):
        raise ValueError('"world" is an object')
    for k in d:
        if k not in KEYS:
            raise ValueError('world: no field is named "%s"' % k)
    view = d.get("view", "top")
    if view not in ("side", "top"):
        raise ValueError('world: "view" is "side" or "top"')
    b = d.get("bounds")
    if b is not None:
        if not isinstance(b, list) or len(b) != 4 or not all(type(v) is int and -32768 <= v <= 32768 for v in b) \
                or b[2] < 1 or b[3] < 1:
            raise ValueError('world: "bounds" is [x, y, w, h] in pixels')
        b = tuple(b)
    return (_number(d, "actors", 1, 1024, 256), _number(d, "events", 1, 1024, 256),
            _number(d, "solid", 0, 7, 0), view == "side", b)


def refusal(cart):
    """Why this world cart may not start, or None."""
    if cart.get("type", "game") != "game":
        return 'the world is for a "type": "game" cart'
    if cart.get("runtime", "python") not in ("python", "lua", "wasm"):
        return "the world is not for a %s cart yet" % cart["runtime"]
    if cart.get("fps") not in (30, 60):
        return 'a world cart runs at "fps": 30 or 60'
    try:
        settings(cart)
    except ValueError as exc:
        return str(exc)
    return None


class Stage:
    """The cart itself: its own numbers (`stage.score`), and who hears a
    button for the whole game."""


class _Names:
    """The table `world`."""


def _bare(*_a):
    raise ValueError("on(...) is written above the function it calls")


class WorldRun:
    """One Python run's world."""

    def __init__(self, pl, cart):
        self.pl = pl
        self.pid = pl.pid
        cv = pl.run.canvas
        self.stage = Stage()
        self.w = _mw.open(*(settings(cart) + (cv.w, cv.h, self.stage)))
        self._fns = []              # a handler's function by its number
        self._press = []            # (bit, name) of each button some handler is for
        self._update = self._draw = self._btnp = self._players = None
        self._say = None            # world.log's printer while it is on
        self._lines = None          # each handler's line, for it
        self._dropped = 0
        self._boxes = False
        self._turned = Image(1, 1, bytearray(1), -1)

    # -- the cart's names

    def namespace(self, ns, drops):
        """The world's names into the cart's namespace `ns`, those of `drops`
        (cart_verbs.WORLD_DROPS) out of it."""
        t = _Names()
        for k in ("kind", "each", "count", "nearest", "within", "cast", "solid", "top", "on_floor", "turn",
                  "forward", "face", "after", "every", "pause", "step", "reset"):
            setattr(t, k, getattr(_mw, k))
        t.later = t.after       # v0.26's Harpoon Pop calls it so
        t.log = self.log
        t.boxes = self.boxes
        ns["world"] = t
        ns["stage"] = self.stage
        ns["on"] = self.on
        ns["spawn"] = _mw.spawn
        ns["send"] = _mw.send
        ns["touching"] = _mw.touching
        ns["move_actor"] = _mw.move
        ns["remove_actor"] = _mw.remove
        ns["load_scene"] = self.load_scene
        ns["draw_scene"] = self.draw_scene
        for k in drops:
            ns.pop(k, None)
        self._btnp = ns["btnp"]
        self._players = ns["players"]
        self._level()

    def on(self, who, event, filter=None):  # noqa: A002 -- the cart's name for it
        i = _mw.on(who, event, filter)
        fns = self._fns
        fns.append(_bare)
        if event == "press":
            row = (1 << _mw.button(filter), filter)
            if row not in self._press:
                self._press.append(row)

        def keep(fn):
            fns[i] = fn
            return fn
        return keep

    def load_scene(self, name=None):
        """Scene `name`'s rows as actors; with no name the scene the run
        stands at, its first until it loads another."""
        scenes = self.pl.run.project.play_scenes
        if name is not None:
            if name not in scenes.names:
                raise ValueError('load_scene: no scene is named "%s"' % name)
            scenes.load_scene(name)
        _mw.reset()
        for r in scenes.scene():
            a = _mw.place(r.tag, r.x, r.y, r.tile, r.flip)
            for k, v in r.flags.items():
                if k == "hidden":
                    a.hidden = bool(v)
                elif k not in _ENGINE:
                    try:
                        setattr(a, k, v)
                    except AttributeError:
                        pass        # a flag the kind declares no field for

    # -- the Player's

    def start(self, ns):
        """The cart ran its body and `_init`: its hooks, for `tick` and
        `draw`."""
        self._update = ns.get("_update")
        self._draw = ns.get("_draw")
        return self.draw if self._draw is not None else None

    def _level(self):
        pr = self.pl.run.project
        tm = pr.play_map
        if tm is None or pr.play_flags is None:
            _mw.level(None, 0, 0, pr.play_flags)
        else:
            _mw.level(tm.cells, tm.w, tm.h, pr.play_flags)

    def entry(self):
        """What puts this world in place for its process's callbacks. The table
        that keeps it outlives a run, so it holds the world and no Player."""
        w = self.w
        return lambda: _mw.use(w)

    def each(self, kind):
        """The actors of `kind`, for who watches the run."""
        _mw.use(self.w)
        try:
            return _mw.each(kind)
        except ValueError:          # the cart has no such kind
            return ()

    def tick(self, dt):
        _mw.begin(self.w, 60 if dt < 0.025 else 30)
        if self._update is not None:
            self._update(dt)
        rows = self._press
        if rows:
            hit = self._btnp
            for p in range(min(self._players(), 4)):
                m = 0
                for row in rows:
                    if hit(row[1], p):
                        m |= row[0]
                if m:
                    _mw.press(p, m)
        n = _mw.run(self._fns, self._say)
        if n and not self._dropped:
            self._dropped = n
            print('Moybyte world: a tick had more events than "events" allows: %d dropped' % n)

    def draw(self):
        _mw.use(self.w)
        self._draw()

    def draw_scene(self):
        cv = self.pl.run.canvas
        sheet = self.pl.run.project.sheet
        q = _ROWS
        if sheet is not None:
            scale = _mw.rows(q, True)
            while scale:
                if scale > 0:
                    cv.spr_batch(sheet, q, -1, scale)
                else:
                    self._look(cv, sheet)
                scale = _mw.rows(q, False)
        if self._boxes:
            b = _AT
            for s in range(_mw.stats(self.w)[5]):
                label = _mw.box(s, b)
                if label:
                    cv.rectb(b[0], b[1], b[2], b[3], _BOX_INK)
                    cv.print(label, b[0], b[1] - 8, _BOX_INK)

    def _look(self, cv, sheet):
        """What is no run of tiles: a turned picture or a speech."""
        b = _AT
        im = self._turned
        say = _mw.look(b, sheet.pix, im.pix)
        if type(say) is int:
            im.pix = bytearray(say)
            say = _mw.look(b, sheet.pix, im.pix)
        if say is None:
            im.w = b[2]
            im.h = b[3]
            cv.spr(im, b[0], b[1], b[4])
            return
        w = len(say) * 8 + 4
        cv.rect(b[0], b[1], w, 10, 7)
        cv.rectb(b[0], b[1], w, 10, 0)
        cv.print(say, b[0] + 2, b[1] + 1, 0)

    def text(self):
        """The world's part of the desync check's text: a digest of its C
        state and of the actors' own fields."""
        return "world=%d" % _mw.digest(self.w)

    def close(self):
        self._fns = self._press = self._update = self._draw = self._btnp = self._players = None
        self._say = None
        _mw.close(self.w)

    # -- what the learner sees

    def boxes(self, on=True):
        self._boxes = bool(on)

    def log(self, on=True):
        self._say = self._print if on else None
        if on:
            self._lines = None

    def _print(self, line, i):
        if self._lines is None:
            self._find()
        at = self._lines[i]
        print("Moybyte world: %s -> %s%s" % (line, getattr(self._fns[i], "__name__", "?"),
                                             " (line %d)" % at if at else ""))

    def _find(self):
        """The line each handler is written on: the nth `def` of a name is
        the nth handler of that name. A compiled cart has no lines."""
        from moy_carts import source_text
        src = source_text(self.pl.run.project.cart)
        at = {}
        for i, line in enumerate((src or "").split("\n")):
            s = line.strip()
            if s[:4] == "def " and "(" in s:
                at.setdefault(s[4:s.find("(")].strip(), []).append(i + 1)
        self._lines = out = []
        was = {}                    # a function under two `on`s is one def
        for fn in self._fns:
            rows = at.get(getattr(fn, "__name__", None))
            k = id(fn)
            if k not in was:
                was[k] = rows.pop(0) if rows else 0
            out.append(was[k])


_ENGINE = ("x", "y", "vx", "vy", "tile", "flip", "turn", "player", "tag", "cx", "cy", "live", "solid")
