"""The first ten minutes with Editor Junior on a handheld
(docs/media/junior_small_2026-12.md section 4), each by touch alone, by a
pad alone and by the T-Deck's keys alone: Moy's Jump played to the gap of
Level 2, fixed in Junior by following Moy, and won; and a new game whose hero
is drawn, stood on the ground, given a rule and walked.

Every press goes in where a device's does and nothing is called to act. What
is asked of Junior is what a child sees: where a tile stands, and which one
wears the ring.

`MOYBYTE_JOURNEY_SHOTS=<dir>` writes a PNG of the glass after each step.
"""

import os

import pytest

from runtime import host_app
from runtime import junior_rules as R
from runtime import moy_input as mi

DT = 1 / 30
WIDE, TALL, BROAD = (320, 240), (320, 480), (480, 320)
SHOTS = os.environ.get("MOYBYTE_JOURNEY_SHOTS")


class Hand:
    """A child at the console: what they see of Junior, and one way in."""

    kinds = ()

    def __init__(self, ws, drv):
        self.ws, self.drv = ws, drv
        self.held = set()
        self.shots = 0
        ws.use_inputs([(k, k) for k in self.kinds])
        ws.input_used(self.kinds[0])

    def frames(self, n=4):
        for _ in range(n):
            self.ws.toast_until = 0
            self.drv.frame(DT)

    def until(self, done, what, most=400):
        for _ in range(most):
            if done():
                return
            self.frames(1)
        raise AssertionError("never " + what)

    @property
    def L(self):
        return self.ws.junior_layer

    @property
    def j(self):
        return self.L.junior

    def shot(self, name):
        self.shots += 1
        if SHOTS:
            from PIL import Image
            cv = self.ws.glass_canvas
            os.makedirs(SHOTS, exist_ok=True)
            Image.frombytes("RGB", (cv.w, cv.h), bytes(self.drv.rgb888())).save(os.path.join(
                SHOTS, "%s_%d_%d_%s.png" % (self.kinds[0], cv.h, self.shots, name)))

    def where(self, t):
        """(the page's stop that holds target `t`, its rect on the glass),
        None where neither is there."""
        L, j = self.L, self.j
        box = L.page._ui.box
        if j.pick is not None and t in L._targets:
            key = "p%d/take" % L._targets.index(t)
            return key, box(key)
        for rid in ["who", "tray"] + _strips(L):
            key = rid if rid in ("who", "tray") else rid + "/strip"
            r = box(key)
            if r is None:
                continue
            for got, x, w in L._laid(j, rid, L._width(rid))[0]:
                if got == t:
                    return key, (r[0] + x, r[1], w, r[3])
        for key in ("_".join(str(v) for v in t), "do/" + " ".join(str(v) for v in t), t[0]):
            r = box(key)
            if r is not None:
                return key, r
        return None

    def follow(self, *wants):
        """What Moy's hand points at taken, which is each of `wants`."""
        for want in wants:
            assert self.L._hinted() == want, "Moy points at %r" % (self.L._hinted(),)
            self.take(want)

    to = follow                     # a tab, and a page on it


def _strips(L):
    import junior_small
    return [r.id for r in junior_small.s.strips]


class Touch(Hand):
    kinds = ("touch", "ble")

    def __init__(self, ws, drv):
        Hand.__init__(self, ws, drv)
        ws.tpad.keys_seen = False

    def tap(self, x, y):
        self.drv.touch(int(x), int(y))
        self.frames(1)
        self.drv.touch_up()
        self.frames()

    def take(self, t):
        got = self.where(t)
        assert got is not None and got[1] is not None, "%r is not on the glass" % (t,)
        x, y, w, h = got[1]
        assert 0 <= x and x + min(w, 20) <= self.ws.sys_canvas.w and y + h // 2 < self.ws.sys_canvas.h
        self.tap(x + w // 2, y + h // 2)

    def moy(self):
        self.take(("moy",))

    def new_game(self):
        """The Make tab, its first tile and Junior game."""
        ws = self.ws
        x, y, w, h = ws.launcher_layer.tab_box("make")
        self.tap(x + w // 2, y + h // 2)
        x, y, w, h = ws.launcher.tile_rect(0)
        self.tap(x + w // 2, y + h // 2)
        x, y, w, h = ws.menu_ui._host.box("Junior game")
        self.tap(x + w // 2, y + h // 2)

    def back(self):
        way = self.ws.tpad._back
        self.tap(way[0] + 20, way[1] + way[3] // 2)

    def fix(self):
        """The pause button beside the built-in game, then the card's first."""
        r = self.ws.tpad.pause
        self.tap(r[0] + r[2] // 2, r[1] + r[3] // 2)
        assert self.ws.pause.open
        x, y, w, h = self.ws.pause._page.rect_of("pics")
        self.tap(x + w // 2, y + 12)

    def draw(self, cells):
        at = [self._mid(c) for c in cells]
        self.drv.touch(*at[0])
        self.frames(1)
        for p in at[1:]:
            self.drv.touch_drag(*p)
            self.frames(1)
        self.drv.touch_up()
        self.frames()

    def _mid(self, c):
        x, y, cell = self.j.paintview()._geo
        return x + c[0] * cell + cell // 2, y + c[1] * cell + cell // 2

    def stand(self, cx, cy):
        m = self.j.mapview()
        x, y, _cols, _rows, cell = m._geo
        self.tap(x + (cx - m.cam[0]) * cell + cell // 2, y + (cy - m.cam[1]) * cell + cell // 2)

    def run(self, until, jump=False):
        """The stick held right and A tapped by a second finger."""
        tp = self.ws.tpad
        assert tp.shows()
        self.drv.touch(tp.cx, tp.cy)
        self.frames(1)
        self.drv.touch_drag(tp.cx + tp.ring, tp.cy)
        finger = self.ws.input.source("finger2")
        a = (tp.a[0] + tp.a[2] // 2, tp.a[1] + tp.a[3] // 2)
        for k in range(600):
            if until():
                break
            if jump and k % 24 == 0:
                finger.contacts([(a[0], a[1], mi.contact_id(), mi.C_EDGE)])
            elif k % 24 == 10:
                finger.contacts([])
            self.frames(1)
        finger.contacts([])
        self.drv.touch_up()
        self.frames(1)
        assert until()


class Buttons(Hand):
    """A pad's or the T-Deck's buttons: the arrows lead the ring."""

    def press(self, name, n=4):
        self.hold(name, True)
        self.frames(1)
        self.hold(name, False)
        self.frames(n)

    def ring(self):
        """(the stop the ring is on, its rect: in a strip its tile's)."""
        L = self.L
        key = L.page._focus_key()
        r = L.page._ui.box(key)
        rid = L._focus()
        if rid is not None:
            row = L._laid(self.j, rid, L._width(rid))[0]
            _t, x, w = row[min(L._at.get(rid, 0), len(row) - 1)]
            r = (r[0] + x, r[1], w, r[3])
        return key, r

    def take(self, t):
        for _ in range(60):
            got = self.where(t)
            assert got is not None, "%r is nowhere" % (t,)
            key, (x, y, w, h) = got
            at, (ax, ay, aw, ah) = self.ring()
            if key == at and abs(x + w // 2 - ax - aw // 2) < max(4, w // 2):
                self.press("a")
                return
            if y >= ay + ah - 4 or y + h <= ay + 4:
                self.press("down" if y > ay else "up", 2)
            else:
                self.press("right" if x > ax else "left", 2)
        raise AssertionError("%r: the ring stays on %r" % (t, self.ring()))

    def to(self, *wants):
        """Moy's key opens the tab and the page his hand points at."""
        assert self.L._hinted() == wants[0], "Moy points at %r" % (self.L._hinted(),)
        self.moy()

    def follow(self, want):
        """Moy's key leads the ring to it."""
        assert self.L._hinted() == want, "Moy points at %r" % (self.L._hinted(),)
        self.moy()
        key, (x, y, w, h) = self.where(want)
        at, (ax, _ay, aw, _ah) = self.ring()
        assert at == key and ax == x, (want, at, ax, x)
        self.press("a")

    def new_game(self):
        """The Make tab by its key, its first tile and Junior game."""
        for _ in range(4):
            if self.ws.launcher.tab == "make":
                break
            self.tab()
        self.press("a")
        self.press("a")                     # the menu's first, Junior game

    def draw(self, cells):
        pv = self.j.paintview()
        assert self.ring()[0] == "grid"
        for name, d in (("left", 0), ("up", 1)):
            for _ in range(8):
                if pv.cursor()[d] > cells[0][d]:
                    self.press(name, 1)
        for name, d in (("right", 0), ("down", 1)):
            for _ in range(8):
                if pv.cursor()[d] < cells[0][d]:
                    self.press(name, 1)
        assert pv.cursor() == cells[0]
        self.hold("a", True)
        self.frames(1)
        for (x0, y0), (x1, y1) in zip(cells, cells[1:]):
            self.press("right" if x1 > x0 else "left" if x1 < x0 else "down" if y1 > y0 else "up", 1)
        self.hold("a", False)
        self.frames()

    def stand(self, cx, cy):
        m = self.j.mapview()
        for _ in range(12):
            if self.ring()[0] == "grid":
                break
            self.press("up")
        for _ in range(60):
            x, y = m.cursor_cell()
            if (x, y) == (cx, cy):
                break
            self.press("right" if x < cx else "left" if x > cx else "down" if y < cy else "up", 1)
        assert m.cursor_cell() == (cx, cy)
        self.press("a")

    def run(self, until, jump=False):
        self.hold("right", True)
        for k in range(600):
            if until():
                break
            if jump and k % 24 in (0, 10):
                self.hold("jump", k % 24 == 0)
            self.frames(1)
        self.hold("jump", False)
        self.hold("right", False)
        self.frames(1)
        assert until()

    def fix(self):
        self.system()
        assert self.ws.pause.open
        self.press("a", 8)

    def back(self):
        self.system()
        assert self.ws.pause.open
        self.press("a", 8)


class PadHand(Buttons):
    kinds = ("pad",)

    def hold(self, name, down):
        self.drv.hold("a" if name == "jump" else name, down, "pad")

    def moy(self):
        self.press("y")

    def tab(self):
        self.press("r")

    def system(self):
        self.press("start")


class TDeck(Buttons):
    kinds = ("tdeck",)
    CODES = {"right": mi.KEY_RIGHT, "left": mi.KEY_LEFT, "up": mi.KEY_UP, "down": mi.KEY_DOWN,
             "a": 13, "moy": ord("m"), "tab": ord("e"), "jump": ord("z")}

    def hold(self, name, down):
        (self.drv.key_down if down else self.drv.key_up)(self.CODES[name])

    def moy(self):
        self.press("moy")

    def tab(self):
        self.press("tab")

    def system(self):
        self.ws.system_key()                # the Mic key's press (device/tdeck_keys.py)
        self.frames()


HANDS = [(Touch, WIDE), (Touch, TALL), (Touch, BROAD), (PadHand, WIDE), (PadHand, TALL), (TDeck, WIDE)]


@pytest.fixture(params=HANDS, ids=["%s-%d" % (h.__name__.lower(), s[1]) for h, s in HANDS])
def child(request, tmp_path):
    hand, size = request.param
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=None if size == WIDE else size,
                                    panel_diagonal_in=3.5 if size == BROAD else None,
                                    first_variant="dark", pad=True)
    drv = host_app.ConsoleDriver(ws)
    got = hand(ws, drv)
    got.frames()
    return got


def _rule(j, when):
    """The actions of the open page's rule on `when`."""
    return [[R.action_of(j.program(), b) for b in s.acts] for s in j.strips() if s.when == when][0]


def test_moys_jump_is_fixed_and_level_two_won(child):
    ws = child.ws
    ws.open(ws.home.starter())              # setup's last step, Play Moy's Jump
    child.frames(6)
    ns = ws.run.player.ns
    child.run(lambda: ns["level"] == 1)
    child.shot("gap")
    child.fix()
    child.until(lambda: ws.editor_app.junior and ws.screen == "menu", "Junior")
    child.frames(12)
    j = child.j
    assert (j.level, j.page, j.tab) == (1, "moy", "rules") and j.hints.current() == ("level", 1, 2)
    child.shot("junior")
    n = len(j.strips())
    child.follow(("rule", -1, -1))
    child.shot("triggers")
    child.follow(("pick", "press:a"))
    assert j.hints.current() == ("level", 1, 2), "a trigger alone is half a rule"
    child.follow(("add", n - 1, -1))
    child.follow(("pick", "jump"))
    assert _rule(j, "press:a") == ["jump"]
    child.shot("jump")
    assert child.L._hinted() == ("play",), "and then to try it"
    child.take(("play",))
    child.until(lambda: ws.screen == "desktop", "the game")
    child.frames(6)
    ns = ws.run.player.ns
    assert ns["level"] == 1
    child.run(lambda: ns["level"] == 2, jump=True)
    child.frames(4)
    child.shot("won")
    child.back()
    assert ws.screen == "menu" and 1 in j.hints.stars(), "a star for Level 2"


def test_a_new_game_gets_a_hero_that_walks(child):
    ws = child.ws
    child.new_game()
    assert ws.launcher.tab == "make"
    child.until(lambda: ws.editor_app.junior and ws.screen == "menu", "Junior")
    child.frames(12)
    j = child.j
    child.shot("new")
    child.to(("tab", "paint"))
    assert j.tab == "paint"
    child.shot("paint")
    child.draw([(7, 7)])
    assert child.L._hinted() is None        # someone begun: the hand waits for the drawing
    child.draw([(2, 1), (3, 1), (4, 1), (5, 1), (5, 2), (5, 3), (5, 4), (4, 4), (3, 4), (2, 4), (2, 3)])
    child.shot("drawn")
    hero = j.hero()
    child.to(("tab", "map"))
    child.shot("map")
    cy = j.mapview().cam[1] + 3
    child.stand(4, cy)
    assert [(a["tag"], a["x"], a["y"]) for a in j.mapview().scene(0).rows] == [(hero, 32, 8 * cy)]
    child.shot("stood")
    child.to(("tab", "rules"), ("page", hero))
    child.follow(("rule", -1, -1))
    child.follow(("pick", "held:lr"))
    child.follow(("add", len(j.strips()) - 1, -1))
    child.follow(("pick", "walk"))
    child.shot("rule")
    assert child.L._hinted() == ("play",)
    child.take(("play",))
    child.until(lambda: ws.screen == "desktop", "the game")
    child.frames(6)
    me = next(iter(ws.run.player.world.each(hero)))
    x = me.x
    child.run(lambda: me.x > x + 16)
    child.shot("walks")
    child.back()
    assert ws.screen == "menu" and ws.editor_app.junior
