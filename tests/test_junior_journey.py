"""A whole small game made in Editor Junior on the P4's glass with nothing but
a gamepad, and with nothing but a keyboard (docs/media/editor_2026-12/README.md,
"Keys and the pad"): New game picked on the kids desk's home, someone drawn and
put on the level, a rule with four actions, a song, Play and back; and a game
of two levels with a gap to jump and a coin that counts.

Every press goes in where a device's does (the pad's as tests/test_pad_journeys.py
presses them, the keys as the simulator types them) and nothing is called to act.
What is asked of Junior is what a child sees: which stop wears the ring, and so
which arrow leads to the one wanted.

`MOYBYTE_JOURNEY_SHOTS=<dir>` writes a PNG of the glass after each step.
"""

import json
import os

import pytest

from runtime import host_app
from runtime import junior_rules as R
from runtime import moy_input as mi
from runtime import os_log
from test_pad_journeys import Pad
from ws_helpers import ship_shelf

SHOTS = os.environ.get("MOYBYTE_JOURNEY_SHOTS")
WAYS = {"right": (0, 1), "left": (0, -1), "down": (1, 0), "up": (-1, 0)}


class PadHand(Pad):
    name = "pad"
    NEXT, HINT, JUMP = "r", "y", "a"

    def down(self, *buttons):
        self.sim.pad_apply(self.drv, self.pads.events(True, set(buttons)))
        self.frames(1)


class KeysHand:
    """A keyboard at a console that is driven with nothing else."""

    name = "keys"
    NEXT, HINT, JUMP = "e", "m", "z"       # in a game A is Z, the key its tile shows
    CODES = {"right": mi.KEY_RIGHT, "left": mi.KEY_LEFT, "up": mi.KEY_UP, "down": mi.KEY_DOWN,
             "a": 13, "e": ord("e"), "m": ord("m"), "z": ord("z")}

    def __init__(self, ws):
        self.ws = ws
        self.drv = host_app.ConsoleDriver(ws)
        self.held = ()
        self.frames(4)

    def frames(self, n=1):
        for _ in range(n):
            self.drv.frame(1 / 30)

    def down(self, *names):
        """The keys `names` down and no other."""
        for k in self.held:
            if k not in names:
                self.drv.key_up(self.CODES[k])
        for k in names:
            if k not in self.held:
                self.drv.key_down(self.CODES[k])
        self.held = names
        self.frames(1)

    def tap(self, *names, n=4):
        if names == ("b",):
            self.drv.escape()
        else:
            self.down(*names)
            self.down()
        self.frames(n)


class Child:
    """The hand on Junior, by the ring it wears."""

    def __init__(self, hand):
        self.hand = hand
        self.ws = hand.ws
        self.shots = 0

    @property
    def j(self):
        return self.ws.editor_desk.junior_view()

    def at(self):
        r, c = self.j.focus
        return self.j._rows[r][c][1]

    def _path(self, want):
        """The arrows from the ring to the stop `want`, as Junior is drawn."""
        j = self.j
        here = j._at_focus()
        came = {here: ()}
        todo = [here]
        found = None
        for at in todo:
            if j._rows[at[0]][at[1]][1] == want:
                found = came[at]
                break
            for name, d in WAYS.items():
                j.focus = at
                j._step(*d)
                got = j._at_focus()
                if got not in came:
                    came[got] = came[at] + (name,)
                    todo.append(got)
        j.focus = here
        assert found is not None, "no way from %r to %r" % (self.at(), want)
        return found

    def go(self, want):
        for _ in range(40):
            way = self._path(want)
            if not way:
                assert any(t == want for _r, t in self.j._targets), "%r is not in view" % (want,)
                return
            for _ in range(24):                     # over a page's grid to its edge
                was, cell = self.at(), self.j._focus_rect()
                self.hand.tap(way[0])
                if self.at() != was or self.j._focus_rect() == cell or was != ("grid",):
                    break
        raise AssertionError("%r never reached %r" % (self.at(), want))

    def pick(self, *targets):
        for t in targets:
            self.go(t)
            self.hand.tap("a")

    def cell(self, x, y):
        """The page's grid, its ring on (x, y)."""
        self.go(("grid",))
        g = self.j._grid()
        read = g.cursor if self.j.tab == "paint" else g.cursor_cell
        for _ in range(40):
            cx, cy = read()
            if (cx, cy) == (x, y):
                return
            self.hand.tap("right" if cx < x else "left" if cx > x else "down" if cy < y else "up", n=1)
        raise AssertionError("the ring is at %r" % (read(),))

    def line(self, *names):
        """A held down while the arrows go along."""
        self.hand.down("a")
        for name in names:
            self.hand.down("a", name)
            self.hand.down("a")
        self.hand.down()
        self.hand.frames(4)

    def shot(self, name):
        self.shots += 1
        if SHOTS:
            import pixel_goldens
            from tools import pngwrite
            cv = self.ws.glass_canvas
            os.makedirs(SHOTS, exist_ok=True)
            pngwrite.write_png(os.path.join(SHOTS, "game_%s_%d_%s.png" % (self.hand.name, self.shots, name)),
                               pixel_goldens.rgb565_rows(cv._buf, cv.w, cv.h), cv.w, cv.h)


@pytest.fixture(params=[PadHand, KeysHand], ids=["pad", "keys"])
def child(request, tmp_path):
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600), font_scale=1,
                                    windowed=True, panel_diagonal_in=7.0, pad=True)
    ship_shelf(ws, "device")
    ws.use_inputs([("touch", "touch")] + ([("local", "keys")] if request.param is KeysHand else []))
    ws.toggles.set_kids_desk(True)
    ws.home.open_library()
    return Child(request.param(ws))


@pytest.mark.usefixtures("services_on_their_own_time")
def test_a_whole_small_game_is_made_by_a_pad_alone_and_by_keys_alone(child, capfd):
    ws, hand = child.ws, child.hand
    since = os_log.next_seq()

    # New game, from the home
    for _ in range(4):
        if ws.launcher.tab == "make":
            break
        hand.tap(hand.NEXT)
    assert ws.launcher.tab == "make" and ws.launcher.selected()["type"] == "new"
    hand.tap("a", n=20)
    assert ws.editor_app.junior and ws.editor_app.playing()
    j = child.j

    # someone to play: Moy's hint leads to Paint
    hand.tap("down")                                # the first press shows the ring
    hand.tap(hand.HINT)
    assert j.tab == "paint"
    child.cell(2, 1)
    child.line("right", "right", "right", "down", "down", "down", "left", "left", "left", "up", "up")
    hand.tap("b")
    assert child.at() == ("ptool", "pen"), "B, or Esc, goes to the tools"
    hand.tap("b")
    assert child.at() == ("grid",)
    child.pick(("swatch", 8), ("ptool", "fill"))
    child.cell(3, 2)
    hand.tap("a")
    child.pick(("ptool", "erase"))
    child.cell(5, 1)
    hand.tap("a")
    child.shot("draw")
    sheet, n = ws.run.project.sheet, j.paintview().sprite()
    ox, oy = sheet.tile_origin(n)
    look = [[sheet.pget(ox + x, oy + y) for x in range(8)] for y in range(8)]
    assert [look[1][2], look[2][3], look[3][4], look[1][5], look[0][0]] == [11, 8, 8, 0, 0], look
    hero = j.paintview().pic

    # on the level
    hand.tap(hand.NEXT)
    assert j.tab == "map" and child.at() == ("grid",)
    child.pick(("stamp", hero))
    child.cell(6, 9)
    hand.tap("a")
    assert len(j.kinds().actors()) == 1
    hand.tap("b")
    assert child.at() == ("stamp", hero), "B, or Esc, goes to the stamps"
    hand.tap("b")
    assert child.at() == ("grid",), "and back to the map"
    child.shot("place")

    # it walks, and a rule of four actions
    child.go(("tab", "rules"))
    hand.tap("a")
    child.pick(("page", hero), ("rule", -1, -1), ("pick", "held:lr"))
    assert child.at() == ("add", 0, -1), "the ring is where the next action goes"
    hand.tap("a")
    child.pick(("pick", "walk"))
    child.pick(("rule", -1, -1))
    hand.tap("b")
    assert j.pick is None and child.at() == ("rule", -1, -1), "and closes a picker"
    child.pick(("rule", -1, -1), ("pick", "press:a"))
    i = [s.when for s in j.strips()].index("press:a")
    acts = [a for a in R.actions(j.program(), hero, j.hero(), "press:a")][:4]
    for a in acts:
        assert child.at() == ("add", i, -1)
        hand.tap("a")
        child.pick(("pick", a))
    assert [R.action_of(j.program(), b) for b in j.strips()[i].acts] == acts and len(acts) == 4
    child.shot("rule")
    # one more, and Undo takes it back
    hand.tap("a")
    hand.tap("a")
    assert len(j.strips()[i].acts) == 5
    child.pick(("undo", False))
    assert len(j.strips()[i].acts) == 4

    # a song
    child.pick(("tab", "music"), ("chord", 3), ("beat", 0), ("chord", 1), ("beat", 4), ("drum", 2),
               ("inst", 2), ("mrule",))
    assert [s.when for s in R.strips(j.program(), R.LEVEL)] == ["start"]
    song = j.musicview().song()
    assert (song["chords"][0], song["chords"][4]) == (3, 1), song
    child.shot("music")

    # played full screen: right walks, and back to Junior
    child.pick(("play",))
    hand.frames(10)
    assert not ws.editor_app.playing() and ws.wm.windows["desktop"].full()

    def x():
        cv = ws.run.canvas
        px = memoryview(bytes(cv._buf)).cast("H")
        return min(k % cv.w for k in range(cv.w * cv.h) if px[k] != px[0])
    was = x()
    hand.down("right")
    hand.frames(20)
    hand.down()
    assert x() > was + 8, "right walks"
    child.shot("play")
    if hand.name == "keys":
        hand.tap("b")
    else:
        hand.tap("start")
        assert ws.pause.open
        for _ in range(ws.pause.rows.index("Quit")):
            hand.tap("down")
        hand.tap("a")
    hand.frames(4)
    assert ws.editor_app.playing() and ws.wm.input_holder() == "menu" and j.tab == "music"

    # and it is all in the cart
    path = ws.cart["path"]
    ws.editor_app.save_current()
    prog = json.load(open(os.path.join(path, "blocks.json")))
    assert [s.when for s in R.strips(prog, hero)][:2] == ["held:lr", "press:a"]
    assert R.tags_of(prog, json.load(open(os.path.join(path, "scenes", "level1.moyscene"))))
    bad = [r for r in os_log.records(since, 128) if r[2] <= 3]
    assert not bad and ws.run.player.cart_error is None, bad
    out = capfd.readouterr()
    assert "Traceback" not in out.out + out.err, out.out + out.err


def test_a_hero_jumps_a_gap_takes_a_coin_and_reaches_level_two(child, capfd):
    """The game a child wants: drawn, built over two levels, ruled and
    played, by the pad alone and by the keys alone."""
    ws, hand = child.ws, child.hand
    for _ in range(4):
        if ws.launcher.tab == "make":
            break
        hand.tap(hand.NEXT)
    hand.tap("a", n=20)
    j = child.j

    def paint(ink):
        child.pick(("swatch", ink), ("ptool", "fill"))
        child.cell(4, 4)
        hand.tap("a")

    def new(drawer, ink):
        child.pick(("drawer", drawer), ("new", drawer))
        paint(ink)
        return j.paintview().pic

    # a hero, the ground and a coin
    hand.tap("down")
    hand.tap(hand.HINT)
    assert j.tab == "paint"
    paint(8)
    hero = j.paintview().pic
    ground, coin = new("ground", 3), new("things", 10)
    tile = j.paintview().sprite()
    assert hero == j.hero() and isinstance(coin, str) and coin != hero
    child.shot("two-paint")

    # two levels: a floor with a gap, the coin past it; and a floor to land on
    def floor(cells):
        child.pick(("drawer", "ground"), ("stamp", ground))
        for x in cells:
            child.cell(x, 13)
            hand.tap("a")

    hand.tap(hand.NEXT)
    assert j.tab == "map"
    floor([x for x in range(20) if x not in (8, 9)])
    child.pick(("drawer", "things"), ("stamp", hero))
    child.cell(2, 12)
    hand.tap("a")
    child.pick(("stamp", coin))
    child.cell(14, 12)
    hand.tap("a")
    child.shot("two-level-1")
    child.pick(("level", -1))
    assert j.mapview().count() == 2 and j.level == 1
    floor(range(6))
    assert [len(j.mapview().scene(n).rows) for n in (0, 1)] == [2, 1], "the hero starts there too"
    child.shot("two-level-2")
    child.pick(("level", 0))

    # its rules, a counter of coins, and the coin's
    child.pick(("tab", "rules"), ("page", hero))
    for when, act in (("held:lr", "walk"), ("press:a", "jump"), ("always", "fall")):
        child.pick(("rule", -1, -1), ("pick", when))
        hand.tap("a")
        child.pick(("pick", act))
    child.pick(("page", R.LEVEL), ("cnew",), ("cpicked", tile))
    var = R.counters(j.program())[-1]["p"]["var"]
    child.pick(("page", coin), ("rule", -1, -1), ("pick", "bump:" + hero))
    for act in ("plus:" + var, "gone"):
        assert child.at() == ("add", 0, -1)
        hand.tap("a")
        child.pick(("pick", act))
    child.shot("two-rules")

    # played: over the gap, the coin counted, on to the second level
    child.pick(("play",))
    hand.frames(6)
    ns = ws.run.player.ns
    me = lambda: next(iter(ws.run.player.world.each(hero)))
    assert ns["level"] == 0 and ns[var] == 0
    seen = set()
    for _ in range(400):
        if ns["level"]:
            break
        jump = 52 <= me().x <= 60
        hand.down("right", *([hand.JUMP] if jump else []))
        seen.add((ns[var], me().y < 96))
    hand.down()
    assert (0, True) in seen, "the gap was jumped"
    assert ns["level"] == 1 and ns[var] == 1 and ns["won"] == 0
    hand.frames(20)
    assert ns["level"] == 1 and me().y == 96, "it stands on the second level's floor"
    child.shot("two-play")
    assert ws.run.player.cart_error is None
    out = capfd.readouterr()
    assert "Traceback" not in out.out + out.err, out.out + out.err
