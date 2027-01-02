"""A child at Editor Junior on a board, for tests/glass/test_junior.py: what
`junior_child.Child` is to the host's tests. The steps are picked here and made
on the console, by the targets a tap takes (`Junior.tap`, `SmallJunior.take`)
and by real taps on a page's cells; the game they make is read as a checksum a
document (`game`), and what Junior shows of it as one more (`shown`)."""

import random
import time

ON_THE_CONSOLE = """
import binascii, json
import blocks, junior_kinds, junior_rules, moy_journal
def _jc_sum(v, n=0):
    # a checksum of v, whatever order its dicts are in
    if isinstance(v, dict):
        for k in sorted(v, key=str):
            n = _jc_sum(v[k], binascii.crc32(str(k).encode(), n))
        return n
    if isinstance(v, (list, tuple)):
        for x in v:
            n = _jc_sum(x, binascii.crc32(b',', n))
        return n
    try:
        return binascii.crc32(v, n)     # any buffer: a sheet's pixels are bytes or a view of them
    except TypeError:
        return binascii.crc32(repr(v).encode(), n)
class _Child:
    def j(self):
        return ws.editor_app._junior()
    def page(self):
        j = self.j()
        return j.paintview() if j.tab == 'paint' else j.mapview()
    def take(self, *t):
        ws.still_now()
        j, small = self.j(), ws.built('junior_layer')
        if small is not None and small.junior is j:
            small.take(t)
        else:
            j.tap(t)
        ws.mark_dirty()
    def tab(self, t):
        if self.j().tab != t:
            self.take('tab', t)
    def cell(self, cx, cy):
        # cell (cx, cy) of the open page brought on the glass: a tap's place, None before its first picture
        p = self.page()
        cam = (0, 0)
        if self.j().tab == 'map':
            if (cx, cy) != getattr(ws, '_jc_at', None):
                p.show(cx, cy)
                ws._jc_at = (cx, cy)
                ws.mark_dirty()
                return None
            ws._jc_at = None
            cam = p.cam
        g = p._geo
        if g is None:
            return None
        desk = ws.built('junior_layer')
        desk = desk is None or desk.junior is not self.j()
        ox, oy = ws.editor_desk._origin() if desk else (0, 0)
        return (ox + g[0] + (cx - cam[0]) * g[-1] + g[-1] // 2, oy + g[1] + (cy - cam[1]) * g[-1] + g[-1] // 2)
    def rows(self, text):
        return [{k: r[k] for k in r if k != 'flip' or r[k]} for r in json.loads(text or '[]')]
    def game(self):
        ws.still_now()
        p, j = ws.run.project, self.j()
        prog = blocks.prune_empty_objects(j.program())
        out = {k: _jc_sum(prog[k]) for k in prog if k not in ('made', 'owed') and (prog[k] or k != 'objects')}
        out['sprites'], out['flags'] = _jc_sum(p.sheet.pix), _jc_sum(p.flags)
        m = p.tilemap
        out['map'] = (m.w, m.h, _jc_sum(m.cells))
        for n in p.scenes.names:
            out[n] = _jc_sum(self.rows(p.scenes.raw(n)))
        out['config'] = _jc_sum(p.config or {})
        s = j.musicview().song()
        out['song'] = _jc_sum(s) if s else 0
        return out
    def shown(self):
        j = self.j()
        k = j.kinds()
        draft, k.draft = getattr(k, 'draft', None), None        # someone to draw, in no file yet
        try:
            out = {d: k.drawer(d) for d in junior_kinds.DRAWERS}
            out['pics'] = {t: k.tile_of(t) for t in k.tags()}
            out['hero'], out['levels'] = j.hero(), j.mapview().count()
            out['rules'] = {p: [s.when for s in junior_rules.strips(j.program(), p)] for p, _t in j.pages()}
            return out
        finally:
            k.draft = draft
    def things(self):
        m = self.j().mapview()
        n = self.j().level
        ox, oy = m.origin(n)
        return [(r['x'] // 8 - ox, r['y'] // 8 - oy) for r in m.scene(n).rows]
    def steps(self):
        return [e['seq'] for e in moy_journal.journal_list(ws.cart['path'])]
ws._jc, ws._jc_at = _Child(), None
"""
GONE = "ws._jc = ws._jc_at = None"
ERASE, SKY = -1, -2             # junior_kinds.py's


class Child:
    """The child at `board`, a game open in Junior."""

    STEPS = ("new new draw draw draw stamp stamp stamp erase rule rule act move delete level "
             "undo undo redo away full play").split()

    def __init__(self, board, until):
        self.board, self.until = board, until
        self.path = self.val("ws.cart['path']")
        self.past, self.at, self.log = [self.game()], 0, []

    def val(self, expr, timeout=30):
        return self.board.pyval(expr, timeout=timeout, strict=True)

    def take(self, *t):
        self.val("ws._jc.take(*%r)" % (t,))
        self.board.drain(0.12)

    def tab(self, t):
        self.val("ws._jc.tab(%r)" % t)
        self.board.drain(0.12)

    def game(self):
        return self.val("ws._jc.game()")

    def shown(self):
        return self.val("ws._jc.shown()")

    def steps(self):
        """The numbers of the store's steps, the last edit's and its code's in."""
        self.until(self.board, "not ws.run.project.saver_busy() and not ws.run.project.code_owed()", "saved", 30)
        return self.val("ws._jc.steps()")

    def drawers(self):
        s = self.shown()
        return {d: [k for k in s[d] if k != SKY] for d in ("things", "ground", "backdrop")}

    def tap_cell(self, x, y):
        """A finger on the open page's cell."""
        end = time.monotonic() + 8
        at = None
        while at is None and time.monotonic() < end:
            at = self.val("ws._jc.cell(%d, %d)" % (x, y))
            self.board.drain(0.1)
        assert at is not None, "the page has no cell on the glass"
        self.board.tap(*at, settle=0.25)
        self.until(self.board, "not ws.pointer.down and not ws._ptr_was_down", "let the finger go")

    def edited(self, what):
        """What was just done is one step of Undo, or changed nothing."""
        now = self.game()
        if now == self.past[self.at]:
            return False
        del self.past[self.at + 1:]
        self.past.append(now)
        self.at += 1
        assert self.val("ws._jc.j().can_undo()"), "Undo does not know " + what
        return True

    def undo(self, redo=False):
        """The arrow pressed once: the game before, or the one ahead."""
        self.take("undo", redo)
        self.at += 1 if redo else -1
        now, want = self.game(), self.past[self.at]
        assert now == want, "%s: %r" % ("Redo" if redo else "Undo", _differ(want, now))

    def reopen(self):
        self.board.pyexec("ws.open_in_editor([c for c in ws.carts.all if c['path'] == %r][0])" % self.path,
                          timeout=30, strict=True)
        self.until(self.board, "ws.editor_app.junior and ws._jc.j() is not None and ws.cart['path'] == %r"
                   % self.path, "opened it in Junior")
        self.board.drain(0.5)

    def home(self):
        self.val("ws.still_now()")
        self.board.pyexec("ws.home.go_home()", timeout=20, strict=True)
        self.until(self.board, "set(ws.wm.stack.kinds()) <= {'launcher', 'desk'}", "came home")

    def over_home(self):
        """Home, the game opened again: it is the game it was."""
        was, shown, title = self.game(), self.shown(), self.val("ws.cart['title']")
        self.home()
        self.reopen()
        assert self.game() == was, _differ(was, self.game())
        assert self.shown() == shown, _differ(shown, self.shown())
        assert self.val("ws.cart['title']") == title

    def full(self, tab):
        """The full Editor's `tab` looked at, and back: no step of it."""
        was, steps = self.game(), self.steps()
        self.take("tab_full", tab)
        self.board.drain(0.4)
        assert self.val("bool(ws.editor_app.back_to_junior())")
        self.until(self.board, "ws.editor_app.junior and ws._jc.j() is not None", "came back to Junior")
        self.board.drain(0.3)
        assert self.game() == was, "%s: %r" % (tab, _differ(was, self.game()))
        assert self.steps() == steps, tab + " looked at is a step"

    def stroke(self, x, y, colour):
        self.take("ptool", "pen")
        self.take("swatch", colour)
        self.tap_cell(x, y)

    def stamp(self, key, x, y):
        kind = [d for d, keys in self.drawers().items() if key in keys][0]
        self.tab("map")
        self.take("drawer", kind)
        self.take("stamp", key)
        self.tap_cell(x, y)

    # -- a random one --------------------------------------------------------------------

    def step(self, name, r):
        """One step, what `r` picks; the log says what it was."""
        told = getattr(self, "do_" + name)(r)
        self.log.append((name, told))
        st = self.board.state(keys=("cart_error",))
        assert not st.get("cart_error"), st
        return told

    def walk(self, seed, steps):
        r = random.Random(seed)
        for _ in range(steps):
            self.step(r.choice(self.STEPS), r)

    def _key(self, r, kinds=("things", "ground")):
        keys = [(d, k) for d, ks in self.drawers().items() if d in kinds for k in ks]
        return r.choice(keys) if keys else (None, None)

    def do_new(self, r):
        kind = r.choice(("things", "ground", "backdrop"))
        self.tab(r.choice(("paint", "map")))
        self.take("drawer", kind)
        self.take("new", kind)
        self.edited("a new picture")
        self.stroke(r.randrange(8), r.randrange(8), r.choice((11, 3, 12, 10)))
        return kind, self.edited("a stroke on a new picture")

    def do_draw(self, r):
        kind, key = self._key(r)
        if key is None:
            return None
        self.tab("paint")
        self.take("drawer", kind)
        self.take("pic", key)
        self.stroke(r.randrange(8), r.randrange(8), r.choice((11, 3, 12, 10, 9, 8)))
        return key, self.edited("a stroke")

    def do_stamp(self, r):
        _kind, key = self._key(r)
        if key is None:
            return None
        cell = r.randrange(20), r.randrange(13)
        self.stamp(key, *cell)
        return key, cell, self.edited("a stamp")

    def do_erase(self, r):
        self.tab("map")
        self.take("stamp", ERASE)
        on = [c for c in self.val("ws._jc.things()") if 0 <= c[0] < 20 and 0 <= c[1] < 13]
        cell = r.choice(on) if on else (3, 3)
        self.tap_cell(*cell)
        return cell, self.edited("an erased thing")

    def _rules_page(self, r):
        self.tab("rules")
        page = r.choice(self.val("[k for k, _t in ws._jc.j().shown_pages()]"))
        self.take("page", page)
        return page

    def _pick(self, r):
        keys = self.val("list(ws._jc.j().legal())")
        key = r.choice(keys) if keys else None
        self.take(*(("pick", key) if keys else ("off",)))
        return key

    def do_rule(self, r):
        page = self._rules_page(r)
        self.take("rule", -1, -1)
        return page, self._pick(r), self.edited("a rule")

    def do_act(self, r):
        page = self._rules_page(r)
        rules = self.val("[i for i, s in enumerate(ws._jc.j().strips())"
                         " if s.kind != __import__('junior_rules').GREY]")
        if not rules:
            return None
        self.take("add", r.choice(rules), -1)
        return page, self._pick(r), self.edited("an action")

    def do_move(self, r):
        kind, key = self._key(r)
        if key is None or key == self.val("ws._jc.j().hero()"):
            return None
        to = r.choice([d for d in ("things", "ground", "backdrop") if d != kind])
        self.tab("paint")
        self.val("setattr(ws._jc.j(), 'pick', {'kind': 'move', 'key': %r, 'strip': -1, 'tile': -1, 'at': None})" % key)
        self.take("moveto", to)
        return key, to, self.edited("a move")

    def do_delete(self, r):
        kind, key = self._key(r)
        if key is None:
            return None
        self.tab("paint")
        self.take("drawer", kind)
        self.take("pic", key)
        if not self.val("bool(ws._jc.j().kinds().can_delete(%r))" % key):
            return key, "stays"
        self.take("pbin")
        if self.val("ws._jc.j().pick is not None"):
            self.take("delete", True)
        return key, self.edited("a picture deleted")

    def do_level(self, r):
        self.tab("map")
        n = self.val("ws._jc.j().mapview().count()")
        if n < 3:
            self.take("level", -1)
            return self.edited("a level")
        self.take("level", r.randrange(n))

    def do_undo(self, r, redo=False):
        n = 0
        for _ in range(r.randrange(1, 4)):
            can = self.val("bool(ws._jc.j().can_undo(%r))" % redo)
            assert can == (self.at < len(self.past) - 1 if redo else self.at > 0), (
                "Redo" if redo else "Undo", "lit" if can else "dark", self.at, len(self.past))
            if not can:
                break
            self.undo(redo)
            n += 1
        return n

    def do_redo(self, r):
        return self.do_undo(r, True)

    def do_away(self, _r):
        self.over_home()

    def do_full(self, r):
        tab = r.choice(("blocks", "paint", "map", "music", "scene", "code"))
        self.full(tab)
        return tab

    def do_play(self, r):
        self.take("play")
        self.board.drain(0.5 + r.random())
        assert self.val("bool(ws.editor_app.junior_full_back())"), "no way back from Play"
        self.until(self.board, "ws.editor_app.junior and ws._jc.j() is not None", "came back from Play")
        self.board.drain(0.3)
        now = self.game()
        assert now == self.past[self.at], _differ(self.past[self.at], now)


def _differ(a, b):
    return {k: (a.get(k), b.get(k)) for k in sorted(set(a) | set(b), key=str) if a.get(k) != b.get(k)}
