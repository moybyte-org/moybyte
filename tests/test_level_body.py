"""The blocks behind a Junior game's tiles (`blocks.level_program`): the same
as Moy's Jump's, whatever canvas and hero they are filled in for, and a new
game that offers and plays every tile the starter does."""

import json
from pathlib import Path

import pytest

from runtime import blocks as B
from runtime import junior_kinds as K
from runtime import junior_rules as R
from test_kids_desk import DT, _open_game

ROOT = Path(__file__).resolve().parent.parent
CART = ROOT / "system_carts" / "moybyte.moys_jump.moy"


def test_the_module_is_what_moys_jump_gives():
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    import gen_level_body
    assert gen_level_body.OUT.read_text() == gen_level_body.module(), "run tools/gen_level_body.py"


def test_filled_in_for_moy_they_are_moys_jumps_own_blocks():
    prog = json.loads((CART / "blocks.json").read_text())
    import gen_level_body as G
    want = {d["p"]["name"]: G.take(d, {}, {}) for d in prog["procs"] if d["p"]["name"] not in G.OWN}
    got = {d["p"]["name"]: d for d in B.level_program(160, 120, "$hero")["procs"]}
    assert got == want


@pytest.mark.parametrize("size", [(160, 120), (320, 240), (128, 128)])
def test_it_compiles_for_a_canvas_with_no_name_left_in_it(size):
    prog = B.level_program(size[0], size[1], "t32")
    src = B.compile_blocks(prog)
    compile(src, "main.py", "exec")
    assert "$" not in json.dumps(prog) and 'world.each("t32")' in src


# -- a new game ---------------------------------------------------------------------

class Game:
    """A new game open in Junior on the P4, its hero drawn, on a floor of the
    child's own ground across Level 1."""

    def __init__(self, tmp_path, floor=range(20)):
        self.ws, self.drv, j = _open_game(tmp_path)
        self.j = j
        j.tap(("tab", "paint"))
        self.paint()
        self.m = m = j.mapview()
        j.new_picture(K.GROUND)
        self.ground = j.paintview().pic
        self.paint()
        j.tap(("tab", "map"))
        self.stamp(self.ground, [(x, 13) for x in floor])
        self.stamp("hero", [(2, 12)])
        self.frames(6)

    def paint(self):
        pe = self.j.paintview().editor()
        ox, oy = pe.sheet.tile_origin(self.j.paintview().sprite())
        for y in range(8):
            for x in range(8):
                pe.sheet.pset(ox + x, oy + y, 8)

    def stamp(self, what, cells):
        self.m.stamp = what
        for c in cells:
            self.j.stamp_at(c)

    def rule(self, page, when, *acts):
        j = self.j
        i = j.edit(R.add_rule, page, when)
        for a in acts:
            assert a in R.actions(j.program(), page, j.hero(), when), a
            j.edit(R.add_action, page, i, a)

    def frames(self, n, *held):
        for b in ("left", "right", "up", "down", "a"):
            self.drv.hold(b, b in held)
        for _ in range(n):
            self.drv.frame(DT)
        assert self.ws.run.player.cart_error is None

    def play(self):
        self.j.changed()
        self.frames(4)
        self.ws.wm.move_focus("desktop")

    @property
    def hero(self):
        return next(iter(self.ws.run.player.world.each("hero")))

    def var(self, name):
        return self.ws.run.player.ns[name]


def test_a_new_game_offers_every_tile_moys_jump_does(tmp_path):
    g = Game(tmp_path)
    g.stamp(K.thing_tag(g.j.kinds().new(K.THINGS)[1:]), [])
    g.j.edit(R.add_counter, 32)
    moy = json.loads((CART / "blocks.json").read_text())
    prog = g.j.program()

    def tiles(p, key, hero):
        return {k.split(":")[0] if k.startswith(("plus:", "minus:")) else k
                for k in R.actions(p, key, hero)}
    assert tiles(prog, "hero", "hero") == tiles(moy, "moy", "moy")
    assert tiles(prog, "t99", "hero") == tiles(moy, "coin", "moy")
    assert tiles(prog, R.LEVEL, "hero") == tiles(moy, R.LEVEL, "moy")
    assert g.m.most() == 3


def test_the_first_thing_drawn_is_the_hero_and_nothing_plays_until_a_rule_says(tmp_path):
    g = Game(tmp_path)
    assert g.j.hero() == "hero" and g.j.kinds().tile_of("hero") == 32
    assert g.j.kinds().new(K.THINGS) == "t34"
    assert [s.stmt for k, _t in g.j.pages() for s in R.strips(g.j.program(), k)] == []
    g.play()
    at = (g.hero.x, g.hero.y)
    g.frames(20, "right", "a")
    assert (g.hero.x, g.hero.y) == at


def test_the_hero_keeps_its_picture_with_nobody_on_a_level(tmp_path):
    """Drawn and not yet placed, or taken off the last level, and the game
    opened again."""
    g = Game(tmp_path)
    g.stamp(K.ERASE, [(2, 12)])
    ws, path = g.ws, g.ws.cart["path"]
    g.frames(3)
    ws.home.go_home()
    g.frames(3)
    ws.open_in_editor(next(c for c in ws.carts.all if c["path"] == path))
    g.frames(6)
    k = ws.editor_desk.junior_view().kinds()
    assert not k.placed("hero") and k.tile_of("hero") == 32 and "hero" in k.drawer(K.THINGS)
    kept = json.loads((Path(path) / "blocks.json").read_text().split("\n", 1)[-1])
    assert [o["tile"] for o in kept["objects"] if o["tag"] == "hero"] == [32], "the store has it, for a start after this one"


def test_the_hero_walks_falls_jumps_and_starts_again(tmp_path):
    g = Game(tmp_path, floor=list(range(8)) + list(range(14, 20)))
    g.rule("hero", "held:lr", "walk")
    g.rule("hero", "press:a", "jump")
    g.rule("hero", "always", "fall")
    g.play()
    x, y = g.hero.x, g.hero.y
    g.frames(10, "right")
    assert g.hero.x > x + 6 and g.hero.y == y, "it walks on its ground"
    g.frames(6, "a")
    assert g.hero.y < y - 6, "it jumps"
    g.frames(60)
    assert g.hero.y == y, "and lands"
    g.frames(90, "right")
    assert g.hero.x < 8 * 14 and g.var("level") == 0, "the gap: Level 1 again"


def test_a_second_level_is_reached_at_the_edge_and_by_next_level_and_the_last_is_won(tmp_path):
    g = Game(tmp_path)
    g.rule("hero", "held:lr", "walk")
    flag = g.j.kinds().new(K.THINGS)
    g.rule(flag, "bump:hero", "next")
    g.play()
    g.frames(120, "right")
    assert g.var("level") == 0 and g.var("won") == 0 and g.hero.x in (152, 153), "one level: its edge stops it"
    g.j.tap(("level", -1))
    assert [a["tag"] for a in g.m.scene(1).rows] == ["hero"], "a level comes with the hero"
    g.j.play_level(0)
    g.play()
    g.frames(120, "right")
    assert g.var("level") == 1 and g.j.level == 1
    g.j.play_level(1)
    x, y = g.m.scene(1).rows[0]["x"] // 8 - 20, g.m.scene(1).rows[0]["y"] // 8
    g.stamp(flag, [(x + 4, y)])
    g.play()
    g.frames(60, "right")
    assert g.var("won") == 1, "next level past the last is the game won"


def test_a_level_three_screens_wide_follows_the_hero(tmp_path):
    g = Game(tmp_path)
    g.rule("hero", "held:lr", "walk")
    g.j.tap(("wide", 1))
    g.j.tap(("wide", 1))
    assert g.m.screens(0) == 3
    g.play()
    g.frames(150, "right")
    ox = g.m.origin(0)[0] * 8
    assert g.hero.x > ox + 240 and g.var("cam_x") == g.hero.x - 76


def test_level_again_puts_everything_back(tmp_path):
    g = Game(tmp_path)
    g.rule("hero", "held:lr", "walk")
    g.rule("hero", "press:b", "again")
    g.play()
    x = g.hero.x
    g.frames(20, "right")
    assert g.hero.x > x
    g.frames(2, "b")
    g.drv.hold("b", True)
    g.drv.frame(DT)
    g.drv.hold("b", False)
    g.frames(2)
    assert g.hero.x == x
