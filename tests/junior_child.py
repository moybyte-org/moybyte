"""A child at Editor Junior (runtime/editors/junior.py, junior_small.py), for
the tests that make a game as one does.

`Child` is a console on a desk ("desk") or a handheld ("hand", "tall"), a game
open in Junior, and a `do_*` for each thing a child does there, by the targets
and presses the glass takes. Each `do_*` has three numbers, which it takes
modulo what there is to pick. `step` does one and holds the game to its rules
(test_junior_random.py names them): a broken one raises `Wrong`.
"""

import json
import os
import random
import shutil
from pathlib import Path

from runtime import blocks as B
from runtime import moy_journal
from runtime import host_app, moy_carts
from runtime import junior_kinds as K
from runtime import junior_music as Mu
from runtime import junior_rules as R

DT = 1 / 30
SIZES = {"desk": (1024, 600), "hand": (320, 240), "tall": (320, 480)}


class Wrong(AssertionError):
    """A rule the game broke: (which, what)."""

    def __init__(self, rule, what):
        AssertionError.__init__(self, "%s: %s" % (rule, what))
        self.rule = rule


def console(carts, body):
    if body == "desk":
        ws = host_app.build_workstation(str(carts), sys_size=SIZES[body], font_scale=1, windowed=True,
                                        panel_diagonal_in=7.0)
    else:
        size = SIZES[body]
        ws = host_app.build_workstation(str(carts), sys_size=None if body == "hand" else size, pad=True)
    return ws, host_app.ConsoleDriver(ws)


def _program(prog):
    """The program as the store keeps it, which leaves an object with nothing in it out: no block, and
    no rule that waits for its action (`row`)."""
    prog = json.loads(json.dumps(moy_carts.program_of(prog)))
    for ob in prog.get("objects") or ():
        ob["scripts"] = [s for s in ob.get("scripts") or () if s.get("c") or (s.get("p") or {}).get("row")]
    prog["objects"] = [ob for ob in prog.get("objects") or () if ob["scripts"] or set(ob) - {"tag", "scripts"}]
    return json.dumps({k: v for k, v in prog.items() if k not in ("made", "owed") and (v or k != "objects")},
                      sort_keys=True)


def _rows(text):
    """A scene's things, a flip that is none as no flip."""
    return [{k: v for k, v in r.items() if k != "flip" or v} for r in json.loads(text or "[]")]


class Child:
    """A child at a game of their own on `body`: what they do, and what the
    game is."""

    # the steps a run picks among, each as often as it stands here
    STEPS = ("draw draw draw draw new new stamp stamp stamp stamp stamp erase erase move move delete "
             "solid rule rule act act number trigger unrule unact counter count_edit sky level drop wide "
             "goto beat drums inst song ready undo undo undo redo redo away away cut wait mirror backdrop "
             "full full play hear beside").split()

    def __init__(self, folder, body="desk", start="new", late=False):
        self.folder = Path(folder)
        self.late = late                # the store's saver writes beside the frames, as on a board
        self.body = body
        self.carts = self.folder / "carts"
        self.n = 0                      # consoles so far
        self.log = []
        self.ws, self.drv = console(self.carts, body)
        self.frames(2)
        if start == "new":
            self.ws.home.new_kind("junior")
        else:
            self.ws.open_in_editor(next(c for c in self.ws.carts.all if c.get("title") == start))
        self.frames(6)
        self.path = self.ws.cart["path"]
        self.past = [self.game()]       # the games there were, as Undo goes back over them
        self.thinned = False            # the journal had more steps than it holds: some are joined
        self.at = 0
        self.before = []

    # -- the console ------------------------------------------------------------------

    @property
    def j(self):
        ws = self.ws
        return ws.editor_desk.junior_view() if self.body == "desk" else ws.junior_layer.junior_view()

    def frames(self, n=2):
        for _ in range(n):
            self.drv.frame(DT)
            if self.late:
                moy_journal._native._save_hold(False)
                moy_journal._native._save_hold(True)

    def take(self, t):
        """Target `t` tapped, by the body's own door, behind the work a press
        waits for (`InputRouter`)."""
        self.ws.still_now()
        if self.body == "desk":
            self.j.tap(t)
        else:
            self.ws.junior_layer.take(t)
        self.ws.mark_dirty()            # as the release that took it does
        self.frames(2)

    def press(self, pts):
        """A finger down at the first of `pts`, along the others and up."""
        self.drv.touch(*pts[0])
        self.frames(1)
        for p in pts[1:]:
            self.drv.touch_drag(*p)
            self.frames(1)
        self.drv.touch_up()
        self.frames(2)

    def at_cell(self, page, cam, c):
        for _ in range(10):             # the page just opened is a frame or two away
            if page._geo is not None:
                break
            self.ws.mark_dirty()
            self.frames(1)
        geo = page._geo
        x, y, cell = geo[0], geo[1], geo[-1]
        ox, oy = self.ws.editor_desk._origin() if self.body == "desk" else (0, 0)
        return (ox + x + (c[0] - cam[0]) * cell + cell // 2, oy + y + (c[1] - cam[1]) * cell + cell // 2)

    def reopen(self):
        cart = next((c for c in self.ws.carts.all if c["path"] == self.path), None)
        if cart is None:
            raise Wrong("kept", "the game is gone")
        self.ws.open_in_editor(cart)
        self.frames(5)
        if not self.ws.editor_app.junior:
            raise Wrong("kept", "it opens in the full Editor")

    def fresh(self, carts=None):
        """Another console over the same card."""
        self.ws.run.close_audio()
        if carts is not None:
            self.carts = carts
        self.ws, self.drv = console(self.carts, self.body)
        self.path = os.path.join(str(self.carts), os.path.basename(self.path))
        self.frames(2)
        self.reopen()

    # -- the game -----------------------------------------------------------------------

    def game(self):
        """What the open game is: each of its files' documents as the console
        holds it."""
        p = self.ws.run.project
        sc = p.scenes
        out = {"blocks": _program(self.j.program()), "sprites": bytes(p.sheet.pix),
               "flags": bytes(p.flags),
               "map": (p.tilemap.w, p.tilemap.h, bytes(p.tilemap.cells)),
               "scenes": {n: _rows(sc.raw(n)) for n in sc.names},
               "config": dict(p.config or {}),
               "backdrop": (p.images or {}).get("backdrop")}
        bank = self.ws.run.audio.bank
        d = type(bank).from_dict(bank.to_dict()).to_dict()
        out["sounds"] = dict([(n, v) for n, v in enumerate(d["sfx"])], music=d["music"])
        out["clips"] = {n: bytes(v) for n, v in bank.clips().items()}
        return out

    def shown(self, j=None):
        """What Junior shows of it: the drawers, whose picture is whose, the
        rules, the levels."""
        j = j or self.j
        k = j.kinds()
        draft, k.draft = k.draft, None  # someone to draw, in no file till the first edit
        try:
            return self._shown(j, k)
        finally:
            k.draft = draft

    def _shown(self, j, k):
        out = {d: k.drawer(d) for d in K.DRAWERS}
        out["pics"] = {t: k.tile_of(t) for t in k.tags()}
        out["hero"] = j.hero()
        out["sky"] = k.sky()
        out["levels"] = j.mapview().count()
        out["wide"] = [j.mapview().screens(n) for n in range(j.mapview().count())]
        out["rules"] = {key: [(s.when, [R.action_of(j.program(), a) for a in s.acts or ()])
                              for s in R.strips(j.program(), key)]
                        for key, _t in j.pages()}
        return out

    @staticmethod
    def differ(a, b):
        """What of two of `game`'s or `shown`'s answers is not the same."""
        out = []
        for key in a:
            if a[key] != b.get(key):
                x, y = a[key], b.get(key)
                if isinstance(x, dict) and isinstance(y, dict):
                    x, y = ({q: d[q] for q in d if d[q] != o.get(q)} for d, o in ((x, y), (y, x)))
                elif isinstance(x, tuple) and isinstance(x[2], bytes) and isinstance(y, tuple):
                    at = [(i % x[0], i // x[0], p, q) for i, (p, q) in enumerate(zip(x[2], y[2])) if p != q]
                    x, y = x[:2], (y[:2], at[:6])
                elif isinstance(x, bytes):
                    x, y = len(x), [(i, p, q) for i, (p, q) in enumerate(zip(x, y)) if p != q][:6]
                out.append("%s %.300s -> %.300s" % (key, x, y))
        return "; ".join(out)

    def agree(self):
        """One game: Junior's pages, the full Editor's and a Junior that
        remembers nothing."""
        ws, j = self.ws, self.j
        p = ws.run.project
        m = j.mapview()
        if ws.editor_app.tab != "blocks":
            raise Wrong("one game", "the Editor's tab under Junior is %s: no rule is saved" % ws.editor_app.tab)
        for n in range(m.count()):
            text = p.scenes.raw("level%d" % (n + 1)) or "[]"
            if _rows(text) != _rows(m.scene(n).serialize()):
                raise Wrong("one game", "level %d: the Map page has other things than the scene" % (n + 1))
        me = j.musicview().editor()
        if me is not None and me.bank is not ws.run.audio.bank:
            raise Wrong("one game", "the Music page edits another bank")
        was = self.shown()
        from runtime import junior
        other = junior.Junior(ws, j.desk)
        other._field, other._of = j._field, p
        now = self.shown(other)
        if was != now:
            raise Wrong("memory", "only the open Junior knows: " + self.differ(was, now))

    def whole(self, path=None):
        """The files say what the game is, and main.py is what its blocks make."""
        path = Path(path or self.path)
        prog = json.loads((path / "blocks.json").read_text().split("\n", 1)[-1])
        src = (path / "main.py").read_text()
        src = src.split("\n", 1)[-1] if src.startswith("#moy") else src
        if not prog.get("owed") and B.compile_blocks(prog).strip() not in src:
            raise Wrong("files", "main.py is not what the blocks make")

    # -- the rules the game is held to ------------------------------------------------

    def step(self, s):
        """One step, and what must hold after it."""
        name, a, b, c = s
        was = len(self.log)
        told = getattr(self, "do_" + name)(a, b, c)
        if len(self.log) == was:
            self.log.append((name, told))
        self.frames(1)
        err = self.ws.cart_error or self.ws.run.player.cart_error
        if err:
            raise Wrong("breaks", "the game: " + str(err))
        self.agree()

    def edited(self):
        """The game moved on: one step of Undo, the ones undone gone."""
        now = self.game()
        was = self.past[self.at]
        if now == was:
            return
        self.before = list(self.past)   # what a power cut before the next save finds
        del self.past[self.at + 1:]
        self.past.append(now)
        self.at += 1
        self.thinned = self.thinned or len(moy_journal.journal_list(self.path)) > 55
        if self.j.can_undo() == bool(self.ws.run.project.unsaved):      # (none past what a full card refused)
            raise Wrong("one step", "an edit Undo does not know: " + self.differ(was, now))

    def was(self, want, what):
        now = self.game()
        if now != want:
            raise Wrong("one step", "%s is not as it was: %s" % (what, self.differ(want, now)))

    # -- what a child does ------------------------------------------------------------

    def _tab(self, t):
        if self.j.tab != t:
            self.take(("tab", t))

    def _keys(self, drawers=K.DRAWERS, picture=False):
        k = self.j.kinds()
        return [key for d in drawers for key in k.drawer(d, picture) if key != K.SKY]

    def do_new(self, a, b, c):
        kind = K.DRAWERS[a % 3]
        self._tab("paint" if b % 2 else "map")
        if not self.j.kinds().room():
            return "no room"
        self.take(("drawer", kind))
        self.take(("new", kind))
        self.edited()
        key = self.j.paintview().pic
        self._stroke(b, c)
        self.edited()
        return kind, key

    def _stroke(self, b, c):
        pv = self.j.paintview()
        self.take(("ptool", "pen"))
        self.take(("swatch", (11, 3, 12, 1, 10, 9, 8, 14, 4, 7, 6, 5)[c % 12]))
        self.frames(2)
        r = random.Random(b * 31 + c)
        pts = [(r.randrange(8), r.randrange(8)) for _ in range(1 + b % 3)]
        self.press([self.at_cell(pv, (0, 0), q) for q in pts])
        return pts

    def do_draw(self, a, b, c):
        self._tab("paint")
        keys = self._keys()
        if not keys:
            return "nothing to draw"
        key = keys[a % len(keys)]
        self.take(("drawer", self.j.kinds().kind_of(key)))
        self.take(("pic", key))
        pts = self._stroke(b, c)
        self.edited()
        return key, pts

    def do_mirror(self, a, b, c):
        self._tab("paint")
        self.take(("mirror",))

    def do_backdrop(self, a, b, c):
        self._tab("paint")
        self.take(("drawer", K.BACKDROP))
        self.take(("pic", K.PICTURE))
        self.frames(2)
        pv = self.j.paintview()
        self.take(("ptool", ("pen", "fill", "erase")[a % 3], (1, 3, 6)[b % 3])[:3 if a % 3 == 0 else 2])
        self.take(("swatch", (11, 3, 12, 1)[c % 4]))
        self.frames(2)
        d = pv._doc
        pts = [(b * 7 % d.W, c * 5 % d.H), (b * 3 % d.W, c * 11 % d.H)]
        self.press([self.at_cell(pv, (0, 0), q) for q in pts])
        self.edited()
        return TOOL_NAMES[a % 3], pts

    def _cell(self, b, c):
        j = self.j
        m = j.mapview()
        cell = b % m.cols(j.level), c % m.size()[1]
        m.show(*cell)
        self.frames(2)
        self.press([self.at_cell(m, m.cam, cell)])
        return cell

    def do_stamp(self, a, b, c):
        self._tab("map")
        keys = self._keys()
        if not keys or not self.j.mapview().count():
            return "nothing to stamp"
        key = keys[a % len(keys)]
        self.take(("drawer", self.j.kinds().kind_of(key)))
        self.take(("stamp", key))
        cell = self._cell(b, c)
        self.edited()
        return key, self.j.level, cell

    def do_erase(self, a, b, c):
        """The eraser, mostly on something."""
        self._tab("map")
        j = self.j
        m = j.mapview()
        if not m.count():
            return "no level"
        full = [(r["x"] // 8 - m.origin(j.level)[0], r["y"] // 8 - m.origin(j.level)[1])
                for r in m.scene(j.level).rows]
        full = [q for q in full if 0 <= q[0] < m.cols(j.level) and 0 <= q[1] < m.size()[1]]
        self.take(("stamp", K.ERASE))
        if full and a % 4:
            b, c = full[a % len(full)]
        cell = self._cell(b, c)
        self.edited()
        return j.level, cell

    def do_move(self, a, b, c):
        """A stamp carried to another drawer (the move picker's way, as the
        keys and a handheld have it)."""
        self._tab("paint" if c % 2 else "map")
        keys = [key for key in self._keys() if key != self.j.hero()]
        if not keys:
            return "nothing to move"
        key = keys[a % len(keys)]
        to = [d for d in K.DRAWERS if d != self.j.kinds().kind_of(key)][b % 2]
        self.j.pick = {"kind": "move", "key": key, "strip": -1, "tile": -1, "at": None}
        self.take(("moveto", to))
        self.edited()
        return key, to

    def do_delete(self, a, b, c):
        self._tab("paint")
        keys = self._keys()
        if not keys:
            return "nothing to delete"
        key = keys[a % len(keys)]
        self.take(("pic", key))
        if not self.j.kinds().can_delete(key):
            return "stays"
        self.take(("pbin",))
        if self.j.pick is not None:
            self.take(("delete", b % 4 > 0))
        self.edited()
        return key

    def _page(self, a):
        self._tab("rules")
        keys = [key for key, _t in self.j.shown_pages()]
        self.take(("page", keys[a % len(keys)]))
        return self.j._page()

    def do_solid(self, a, b, c):
        page = self._page(a)
        if page == R.LEVEL or page == self.j.hero():
            return "no switch"
        self.take(("solid", page))
        self.edited()
        return page

    def _pick(self, c):
        keys = self.j.legal()
        if not keys:
            self.take(("off",))
            return None
        self.take(("pick", keys[c % len(keys)]))
        return keys[c % len(keys)]

    def do_rule(self, a, b, c):
        page = self._page(a)
        self.take(("rule", -1, -1))
        got = self._pick(c)
        self.edited()
        return page, got

    def _strip(self, a, b):
        """(page, a strip of it Junior can change), or None."""
        page = self._page(a)
        ss = [i for i, s in enumerate(self.j.strips()) if s.kind != R.GREY]
        return (page, ss[b % len(ss)]) if ss else None

    def do_act(self, a, b, c):
        got = self._strip(a, b)
        if got is None:
            return "no rule"
        self.take(("add", got[1], -1))
        key = self._pick(c)
        self.edited()
        return got + (key,)

    def do_trigger(self, a, b, c):
        got = self._strip(a, b)
        if got is None:
            return "no rule"
        self.take(("tile", got[1], -1))
        if self.j.pick["kind"] == "num":
            key = ("num", c % 11)
            self.take(key)
        else:
            key = self._pick(c)
        self.edited()
        return got + (key,)

    def do_number(self, a, b, c):
        """A tile of a strip: its number, or another tile in its place."""
        got = self._strip(a, b)
        if got is None or not self.j.strips()[got[1]].acts:
            return "no tile"
        acts = self.j.strips()[got[1]].acts
        self.take(("tile", got[1], c % len(acts)))
        p = self.j.pick
        if p["kind"] == "num":
            v = p["lo"] + b % (p["hi"] - p["lo"] + 1)
            self.take(("num", v))
        elif p["kind"] == "snd":
            v = ("ready", b % len(Mu.READY))
            self.take(v)
        else:
            v = self._pick(b)
        self.edited()
        return got + (v,)

    def do_unrule(self, a, b, c):
        got = self._strip(a, b)
        if got is None:
            return "no rule"
        self.take(("tile", got[1], -1))
        if self.j.pick["kind"] == "num":
            self.take(("off",))
            return "its number"
        self.take(("bin",))
        self.edited()
        return got

    def do_unact(self, a, b, c):
        got = self._strip(a, b)
        if got is None or not self.j.strips()[got[1]].acts:
            return "no tile"
        self.take(("tile", got[1], c % len(self.j.strips()[got[1]].acts)))
        self.take(("bin",))
        self.edited()
        return got

    def do_counter(self, a, b, c):
        self._page(0)
        self.take(("page", R.LEVEL))
        pics = self.j.counter_pictures()
        if not pics:
            return "no picture"
        self.take(("cnew",))
        self.take(("cpicked", pics[a % len(pics)]))
        self.edited()
        return pics[a % len(pics)]

    def do_count_edit(self, a, b, c):
        self._page(0)
        self.take(("page", R.LEVEL))
        cs = R.counters(self.j.program())
        if not cs:
            return "no counter"
        var = cs[a % len(cs)]["p"]["var"]
        if b % 3 == 0:
            self.take(("chow", var))
        else:
            self.take(("counter", var))
            self.take(("bin",) if b % 3 == 1 else ("num", c % 11))
        self.edited()
        return var, ("look", "gone", "start")[b % 3]

    def do_sky(self, a, b, c):
        self._tab("map" if a % 2 else "paint")
        self.take(("drawer", K.BACKDROP))
        self.take(("stamp" if a % 2 else "pic", K.SKY))
        self.edited()

    def do_level(self, a, b, c):
        self._tab("map")
        if self.j.mapview().count() >= R.MAX_LEVELS:
            return "eight"
        self.take(("level", -1))
        self.edited()

    def do_drop(self, a, b, c):
        self._tab("map")
        m = self.j.mapview()
        if m.count() < 2:
            return "the only one"
        self.take(("level", m.count() - 1))
        self.take(("dropl",))
        self.edited()

    def do_wide(self, a, b, c):
        self._tab("map")
        if self.j.mapview().most() < 2:
            return "no width"
        self.take(("wide", 1 if a % 3 else -1))
        self.edited()
        return self.j.level, self.j.mapview().screens(self.j.level)

    def do_goto(self, a, b, c):
        self._tab("map")
        n = a % max(1, self.j.mapview().count())
        self.take(("level", n))
        return n

    def _song(self):
        self._tab("music")
        return self.j.musicview().song()

    def do_beat(self, a, b, c):
        if self._song() is None:
            return "the full Editor's"
        self.take(("chord", a % 4))
        self.take(("beat", b % 8))
        self.edited()
        return a % 4, b % 8

    def do_drums(self, a, b, c):
        if self._song() is None:
            return "the full Editor's"
        self.take(("drum", b % 8) if a % 3 else ("drums",))
        self.edited()

    def do_inst(self, a, b, c):
        if self._song() is None:
            return "the full Editor's"
        self.take(("inst", a % 3))
        self.edited()

    def do_song(self, a, b, c):
        self._song()
        self.take(("mrule",))
        self.edited()

    def do_hear(self, a, b, c):
        self._song()
        self.take(("hear",))

    def do_ready(self, a, b, c):
        """A sound put on a rule's end and picked from the ready ones."""
        got = self._strip(a, b)
        if got is None:
            return "no rule"
        self.take(("add", got[1], -1))
        if "sfx" not in self.j.legal():
            self.take(("off",))
            return "no sound"
        self.take(("pick", "sfx"))
        self.edited()
        acts = self.j.strips()[got[1]].acts
        at = [i for i, x in enumerate(acts) if R.action_of(self.j.program(), x) == "sfx"][-1]
        self.take(("tile", got[1], at))
        self.take(("ready", c % len(Mu.READY)))
        now = self.game()
        # a ready sound is the bank's first, then the tile's: two edits, one step
        if now != self.past[self.at]:
            self.edited()
        return got + (Mu.READY[c % len(Mu.READY)][0],)

    def undo(self, redo):
        """The arrow pressed: it moves the game, to the next one there was, or
        past the journal's budget to one further on."""
        was, what = self.game(), "Redo" if redo else "Undo"
        self.take(("undo", redo))
        now = self.game()
        if now == was:
            raise Wrong("one step", "%s is lit and a press of it changes nothing" % what)
        way = range(self.at + 1, len(self.past)) if redo else range(self.at - 1, -1, -1)
        there = [i for i in way if self.past[i] == now]
        if not there or not self.thinned and there[0] != way[0]:
            raise Wrong("one step", "%s is not as it was%s: %s" % (
                what, " in any step" if self.thinned else "", self.differ(self.past[way[0]], now)))
        self.at = there[0]

    def do_undo(self, a, b, c):
        n = 0
        for _ in range(1 + a % 3):
            can = self.j.can_undo()
            if can != (self.at > 0):
                raise Wrong("one step", "Undo is %s, %d steps made" % ("lit" if can else "dark", self.at))
            if not can:
                break
            self.undo(False)
            n += 1
            if not self.j.can_undo(True):
                raise Wrong("one step", "Redo is dark behind an Undo")
        return n

    def do_redo(self, a, b, c):
        n = 0
        for _ in range(1 + a % 3):
            can = self.j.can_undo(True)
            if can != (self.at < len(self.past) - 1):
                raise Wrong("one step", "Redo is %s, %d steps ahead" % (
                    "lit" if can else "dark", len(self.past) - 1 - self.at))
            if not can:
                break
            self.undo(True)
            n += 1
        return n

    def do_wait(self, a, b, c):
        """The game beside the desk's Junior played a moment, by its keys."""
        if self.body == "desk":
            self.ws.wm.move_focus("desktop")
            for k in ("right", "a"):
                self.drv.hold(k, bool(b % 2))
        self.frames(1 + a % 20)
        if self.body == "desk":
            for k in ("right", "a"):
                self.drv.hold(k, False)
            self.frames(1)
            self.ws.wm.move_focus("menu")

    def do_play(self, a, b, c):
        """Play full screen, and back."""
        self.take(("play",))
        self.frames(3 + a % 10)
        if not self.ws.editor_app.junior_full_back():
            raise Wrong("breaks", "no way back from Play")
        self.frames(3)

    FULL = ("blocks", "paint", "map", "music", "scene", "code", "cards")

    def do_full(self, a, b, c):
        """The full Editor on a tab of it, looked at or an edit made there,
        and back to Junior."""
        app = self.ws.editor_app
        tab = self.FULL[a % len(self.FULL)]
        self.take(("tab_full", tab))
        self.frames(3)
        self.there(tab)
        # an edit there leaves the other files' Redo, and Junior's goes over them all: none is made
        # where there is something to redo
        told = self._full_edit(tab, b // 2, c) if b % 2 and self.at == len(self.past) - 1 else None
        self.frames(2)
        undone = 0
        if told and c % 5 == 0:         # taken back there, and made again or not
            self.ws.history.undo()
            self.frames(2)
            undone = 1
            if c % 2:
                self.ws.history.redo()
                self.frames(2)
                undone = 0
        if not app.back_to_junior():
            raise Wrong("one game", "no way back to Junior from " + tab)
        self.frames(4)
        if undone and self.game() != self.past[self.at]:
            raise Wrong("one step", "the full Editor's Undo on %s: %s" % (
                tab, self.differ(self.past[self.at], self.game())))
        if told:
            self.edited()
        else:
            self.was(self.past[self.at], "the full Editor's %s, looked at," % tab)
        return tab, told, undone

    def there(self, tab):
        """The full Editor's `tab` holds the game Junior left."""
        ws = self.ws
        now, was = self.game(), self.past[self.at]
        p = ws.run.project
        held = None
        if tab == "paint":
            held = bytes(ws.paint.sheet.pix) == was["sprites"]
        elif tab == "map":
            tm = ws.map_ui.mapedit.tilemap
            held = (tm.w, tm.h, bytes(tm.cells)) == was["map"]
        elif tab == "scene" and ws.scene_ui.sceneedit is not None and p.scenes.names:
            name = ws.scene_ui.scene_name
            held = _rows(ws.scene_ui.sceneedit.serialize()) == was["scenes"].get(name)
        elif tab == "music":
            bank = ws.music_ui.musicedit.bank
            d = type(bank).from_dict(bank.to_dict()).to_dict()
            held = dict([(n, v) for n, v in enumerate(d["sfx"])], music=d["music"]) == was["sounds"]
        elif tab == "code":
            held = ws.editor.text() == B.compile_blocks(ws.cart["blocks"])
        if held is False:
            raise Wrong("one game", "the full Editor's %s holds another game" % tab)
        if now != was:
            raise Wrong("one game", "the full Editor has another game: " + self.differ(was, now))

    def _full_edit(self, tab, b, c):
        ws = self.ws
        if tab == "paint":
            pe = ws.paint
            pe.n, pe.size, pe.color = 32 + c % 8, 1, 1 + b % 14
            pe.begin_stroke()
            pe.paint(b % 8, c % 8)
            pe.end_stroke()
            if b % 4 == 0 and c % 5:
                ws.paint_layer._toggle_flag(c % 3)
        elif tab == "map":
            me = ws.map_ui.mapedit
            me.n = 32 + c % 4
            me.begin_edit()
            me.place(b % 20, c % 15)
            me.end_edit()
        elif tab == "scene":
            se = ws.scene_ui.sceneedit
            if se is None or not ws.run.project.scenes.names:
                return None
            se.place(8 * (b % 20), 8 * (c % 15), ("coin", "hero", "t33", "a long long long name")[c % 4])
            ws.scene_ui._sync_live()
        elif tab == "music":
            me = ws.music_ui.musicedit
            me.set_pitch(40 + b % 20)
        elif tab == "blocks":
            be = ws.block_ui.blocks_ed
            be.insert_block("cls", {"color": ("red", "green", "blue")[c % 3]})
        elif tab == "cards":
            ws.run.project.commit_manifest(title="Game %d" % b)
            return None                 # Junior shows no name: no step of its Undo
        else:
            return None
        return "an edit"

    # -- leaving and coming back --------------------------------------------------------

    OUT = ("home", "close", "another", "off", "new")

    def do_away(self, a, b, c):
        """Out by any way, and the game opened again, by this console or by
        one just started."""
        ws = self.ws
        how = self.OUT[a % len(self.OUT)]
        if how != "off":
            ws.still_now()              # the press that leaves
        if how == "close" and self.body != "desk":
            how = "home"
        was, shown, title = self.game(), self.shown(), ws.cart["title"]
        if how == "home":
            ws.home.go_home()
        elif how == "close":
            ws.wm.close_window_kind("menu")
        elif how == "new":              # a game made after this one, and its first stroke
            ws.home.new_kind("junior")
            self.frames(6)
            self._tab("paint")
            self._stroke(b, c)
            key = self.j.paintview().pic
            if key not in self._keys():
                raise Wrong("one game", "the next new game's first stroke is on %r, in no drawer" % (key,))
        elif how == "another":
            ws.open_in_editor(next(x for x in ws.carts.all if x.get("title") in ("Moy's Jump", "Coin Quest")
                                   and x["path"] != self.path))
        else:
            ws.editor_app.keep()        # the power key: what the Editor holds is written
        self.frames(1 + b % 4)
        new = bool(c % 3) or how == "off"
        self.whole()
        if new:
            self.fresh()
        else:
            self.reopen()
        self.log.append(("away", (how, "a fresh console" if new else "the same")))
        if self.ws.cart["title"] != title or title not in [x.get("title") for x in self.ws.carts.all]:
            raise Wrong("kept", "the name %r is %r, on the shelf %r" % (title, self.ws.cart["title"], [
                x.get("title") for x in self.ws.carts.all if x["path"] == self.path]))
        self._back(was, shown, how)

    def _back(self, was, shown, how):
        now = self.game()
        if now != was:
            raise Wrong("kept", "after %s: %s" % (how, self.differ(was, now)))
        see = self.shown()
        if see != shown:
            raise Wrong("kept", "after %s Junior shows: %s" % (how, self.differ(shown, see)))
        self.agree()

    def do_beside(self, a, b, c):
        """Another game opened over the desk's Editor, and the Editor's window
        come back to."""
        ws = self.ws
        if self.body != "desk":
            return "a desk's"
        was, shown = self.game(), self.shown()
        ws.still_now()
        ws.open(next(x for x in ws.carts.all if x.get("title") == ("Star Catcher", "Brick Siege")[a % 2]))
        self.frames(2 + b % 20)
        ws.wm.move_focus("menu")
        self.frames(4)
        if not ws.editor_app.junior or ws.cart["path"] != self.path:
            ws.confirm.cancel() if ws.confirm.open else None     # it asks to end the other first
            self.reopen()
        self._back(was, shown, "another game")
        return ws.cart["title"]

    def do_cut(self, a, b, c):
        """The power gone at once: another console on the card as it was."""
        self.n += 1
        other = self.folder / ("cut%d" % self.n)
        shutil.copytree(self.carts, other)
        self.fresh(other)
        now = self.game()
        # a step not saved yet is lost, one not yet taken back is there again
        near = [i for i, g in enumerate(self.past) if g == now]
        if not near and now in self.before:     # an Undo and the edit after it, neither saved
            self.past = self.before
            near = [i for i, g in enumerate(self.past) if g == now]
        if not near:
            raise Wrong("kept", "after a power cut a game there never was: "
                        + self.differ(self.past[self.at], now))
        i = min(near, key=lambda i: abs(i - self.at))
        if self.at - i > 1:
            raise Wrong("kept", "a power cut took %d steps" % (self.at - i))
        if i < self.at:
            del self.past[i + 1:]
        told = i - self.at
        self.at = i
        return "%d steps" % told

    def home_again(self):
        """Every step taken back, and the game is as it began, or as it was
        later where its history gave up its oldest steps (moy_journal.h, THE
        BUDGET)."""
        # (32 programs are its bytes)
        long = max((e["seq"] for e in moy_journal.journal_list(self.path)), default=0) > 32
        while self.j.can_undo():
            self.undo(False)
        now = self.game()
        if not (long and any(p == now for p in self.past)):
            self.was(self.past[0], "every step undone, the start")
        while self.j.can_undo(True):
            self.undo(True)
        self.was(self.past[-1], "every step made again, the end")


TOOL_NAMES = ("pen", "fill", "erase")
