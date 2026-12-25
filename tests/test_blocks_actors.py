"""The blocks that act on things (#109): for each {tag} actor / touching {tag}? /
move actor by, to / remove actor / add actor / go to scene / draw scene. A program
with any of them is a cart of the event world (docs/moy_cart_api.md, "The event
world"): each block is asserted to compile to correct, MicroPython-safe Python,
the made carts play on a real console, and moybyte.coin_quest.moy's blocks.json
compiles to its shipped main.py. tests/test_blocks_old_projects.py holds the
play of projects made before the world to what it was.

The classic actor verbs (`actors`, `move_actor`, ... over widgets.SceneWorld) of
a cart without the world are here too: carts the blocks made before keep them."""

import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

from runtime import blocks       # noqa: E402
from runtime import widgets      # noqa: E402
from blocks_helpers import blocks_run   # noqa: E402
from ws_helpers import things           # noqa: E402

mk = blocks.make_block


def _program(vars_=None, scripts=None):
    return {"vars": list(vars_ or []), "scripts": scripts or []}


def _assert_micropython_safe(src):
    """No f-strings / eval / exec / getattr / open / import in generated carts."""
    ast.parse(src)
    for banned in ("f'", 'f"', "eval(", "exec(", "getattr(", "open(", "import "):
        assert banned not in src, "generated cart uses banned construct: " + banned


# ----------------------------------------------------------------------------
# Compile shape (the deterministic/normalized emission)
# ----------------------------------------------------------------------------

def test_for_each_actor_emits_a_loop_over_its_kind():
    prog = _program(scripts=[mk("on_update", children=[
        mk("for_each_actor", {"tag": "coin"}, children=[mk("remove_actor")])])])
    src = blocks.compile_blocks(prog)
    _assert_micropython_safe(src)
    assert 'for coin in world.each("coin"):' in src
    assert "remove_actor(coin)" in src
    assert 'world.kind("coin")' in src and "    load_scene()\n" in src


def test_touching_move_render_against_current_actor():
    prog = _program(scripts=[mk("on_update", children=[
        mk("for_each_actor", {"tag": "coin"}, children=[
            mk("if", {"cond": mk("actor_touching", {"tag": "player"})},
               children=[mk("move_actor_by", {"dx": 1, "dy": -1}),
                         mk("move_actor_to", {"x": 5, "y": 6})])])])])
    src = blocks.compile_blocks(prog)
    _assert_micropython_safe(src)
    assert 'touching(coin, "player")' in src
    assert "coin.x += 1\n" in src and "coin.y -= 1\n" in src
    assert "_goto(coin, 5, 6)" in src


def test_nested_for_each_actor_distinct_loop_vars():
    prog = _program(scripts=[mk("on_update", children=[
        mk("for_each_actor", {"tag": "a"}, children=[
            mk("for_each_actor", {"tag": "b"}, children=[
                mk("if", {"cond": mk("actor_touching", {"tag": "a"})},
                   children=[mk("remove_actor")])])])])])
    src = blocks.compile_blocks(prog)
    _assert_micropython_safe(src)
    # outer/inner loop vars differ (each its tag's name); the inner remove/touching
    # bind to the INNER actor
    assert 'for a in world.each("a"):' in src
    assert 'for b in world.each("b"):' in src
    assert "touching(b, \"a\")" in src
    assert "remove_actor(b)" in src


def test_an_actor_loop_never_takes_a_name_the_code_holds():
    """A loop's name is its tag's, numbered past a variable, a verb or a
    loop around it of the same name, and a tag that makes no name is
    `thing`: the body always reads the actor it means."""
    prog = _program(vars_=["coin"], scripts=[mk("on_update", children=[
        mk("for_each_actor", {"tag": "coin"}, children=[
            mk("for_each_actor", {"tag": "coin"}, children=[mk("remove_actor")]),
            mk("for_each_actor", {"tag": "map"}, children=[mk("remove_actor")]),
            mk("for_each_actor", {"tag": "?!"}, children=[mk("remove_actor")])])])])
    src = blocks.compile_blocks(prog)
    _assert_micropython_safe(src)
    assert 'for coin2 in world.each("coin"):' in src
    assert 'for coin3 in world.each("coin"):' in src and "remove_actor(coin3)" in src
    assert 'for map2 in world.each("map"):' in src
    assert 'for thing in world.each("?!"):' in src


def test_draw_scene_emits_bare_call():
    prog = _program(scripts=[mk("on_draw", children=[mk("draw_scene")])])
    src = blocks.compile_blocks(prog)
    assert "draw_scene()" in src


def test_actor_blocks_outside_any_actor_do_nothing(tmp_path):
    """With no actor around it, a statement is `pass` and a question answers for
    a thing that is not there."""
    prog = _program(vars_=["hit", "at", "way"], scripts=[mk("on_update", children=[
        mk("move_actor_by", {"dx": 1, "dy": 1}),
        mk("remove_actor"),
        mk("set_var", {"var": "at", "value": mk("my_x")}),
        mk("set_var", {"var": "way", "value": mk("my_dir")}),
        mk("set_var", {"var": "hit",
                       "value": mk("actor_touching", {"tag": "coin"})})])])
    src = blocks.compile_blocks(prog)
    _assert_micropython_safe(src)
    ws, frame = blocks_run(tmp_path, prog, [{"tag": "coin", "tile": 2, "x": 0, "y": 0}])
    frame()
    assert (ws.ns["hit"], ws.ns["at"], ws.ns["way"]) == (False, 0, 90)


# ----------------------------------------------------------------------------
# Behaviour on the console
# ----------------------------------------------------------------------------

def test_coin_collector_removes_and_scores(tmp_path):
    rows = [
        {"tag": "player", "tile": 1, "x": 40, "y": 40, "flip": 0},
        {"tag": "coin", "tile": 2, "x": 44, "y": 44, "flip": 0},   # overlaps player
        {"tag": "coin", "tile": 2, "x": 200, "y": 200, "flip": 0},  # far away
    ]
    prog = _program(vars_=["score"], scripts=[
        mk("on_update", children=[
            mk("for_each_actor", {"tag": "coin"}, children=[
                mk("if", {"cond": mk("actor_touching", {"tag": "player"})}, children=[
                    mk("remove_actor"),
                    mk("change_var", {"var": "score", "value": 1})])])]),
        mk("on_draw", children=[mk("draw_scene")])])
    ws, frame = blocks_run(tmp_path, prog, rows)
    frame(3)
    assert ws.ns["score"] == 1                          # exactly the touching coin
    assert [(c.x, c.y) for c in things(ws, "coin")] == [(200, 200)]


def test_move_player_with_buttons(tmp_path):
    rows = [{"tag": "player", "tile": 1, "x": 100, "y": 100, "flip": 0}]
    prog = _program(scripts=[mk("on_update", children=[
        mk("for_each_actor", {"tag": "player"}, children=[
            mk("if", {"cond": mk("btn", {"dir": "right"})},
               children=[mk("move_actor_by", {"dx": 2, "dy": 0})])])])])
    ws, frame = blocks_run(tmp_path, prog, rows)
    frame()
    frame(3, ("right",))
    p = things(ws, "player")[0]
    assert p.x == 106 and p.y == 100                   # +2 x three frames


def test_remove_while_iterating_visits_every_actor(tmp_path):
    rows = [{"tag": "coin", "tile": 2, "x": i * 4, "y": 0} for i in range(5)]
    prog = _program(scripts=[mk("on_update", children=[
        mk("for_each_actor", {"tag": "coin"}, children=[mk("remove_actor")])])])
    ws, frame = blocks_run(tmp_path, prog, rows)
    assert len(things(ws, "coin")) == 5
    frame()
    assert things(ws, "coin") == []                    # all five removed, none skipped


def test_an_actor_gone_while_its_loop_waits_is_passed_over(tmp_path):
    """A loop that lets frames pass over an actor something else removes: the
    statements that name it do nothing from there."""
    prog = _program(vars_=["n"], scripts=[
        mk("on_start", children=[mk("for_each_actor", {"tag": "coin"}, children=[
            mk("wait", {"secs": 1}),
            mk("change_my_x", {"dx": 5}),
            mk("if", {"cond": mk("op_gt", {"a": mk("my_x"), "b": 0})}, children=[
                mk("change_var", {"var": "n", "value": 1})])])]),
        mk("on_update", children=[mk("for_each_actor", {"tag": "coin"}, children=[
            mk("if", {"cond": mk("btn", {"dir": "a"})}, children=[mk("remove_actor")])])])])
    assert "if coin.live:" in blocks.compile_blocks(prog)
    ws, frame = blocks_run(tmp_path, prog, [{"tag": "coin", "tile": 2, "x": 8 * i, "y": 0} for i in range(3)])
    frame(35)
    assert ws.ns["n"] == 1
    frame(1, ("a",))
    frame(70)
    assert ws.ns["n"] == 1


# ----------------------------------------------------------------------------
# SceneWorld unit behaviour (the shared, per-backend-free implementation)
# ----------------------------------------------------------------------------

def test_world_is_independent_of_scene_and_resets():
    scenes = widgets.Scenes(
        {"main": json.dumps([{"tag": "coin", "tile": 2, "x": 10, "y": 10}])}, ["main"])
    scenes.reset()
    w = scenes.world()
    w.actors()[0]  # build it
    a = w.actors("coin")[0]
    w.move(a, 5, 5)
    assert w.actors("coin")[0].x == 15
    # scene() is unchanged authored data
    assert scenes.scene()[0].x == 10
    # reset drops the world; a fresh one projects from the scene again
    scenes.reset()
    w2 = scenes.world()
    assert w2 is not w
    assert w2.actors("coin")[0].x == 10


def test_touching_tag_skips_self_and_needs_overlap():
    scenes = widgets.Scenes({"main": json.dumps([
        {"tag": "coin", "tile": 2, "x": 0, "y": 0},
        {"tag": "coin", "tile": 2, "x": 4, "y": 0},     # overlaps the first
        {"tag": "coin", "tile": 2, "x": 100, "y": 0}])}, ["main"])
    scenes.reset()
    w = scenes.world()
    first, second, far = w.actors("coin")
    assert w.touching(first, "coin") is True            # overlaps `second`, not itself
    assert w.touching(far, "coin") is False             # nothing within 8px
    assert w.touching(first, second) is True            # actor-vs-actor form
    assert w.touching(None, "coin") is False            # None guard


def test_empty_scene_world_is_harmless():
    scenes = widgets.Scenes({}, [])
    scenes.reset()
    w = scenes.world()
    assert w.actors() == []
    assert w.actors("coin") == []
    w.remove(None)                                       # no crash


# ----------------------------------------------------------------------------
# Reserved names + graduation round-trip
# ----------------------------------------------------------------------------

def test_new_verbs_are_reserved():
    for name in ("actors", "touching", "move_actor", "move_actor_to",
                 "remove_actor", "add_actor", "draw_scene"):
        assert blocks.is_reserved_name(name)


def test_actor_program_round_trips_for_graduation():
    prog = _program(vars_=["score"], scripts=[
        mk("on_update", children=[
            mk("for_each_actor", {"tag": "coin"}, children=[
                mk("if", {"cond": mk("actor_touching", {"tag": "player"})},
                   children=[mk("remove_actor"),
                             mk("change_var", {"var": "score", "value": 1})])])]),
        mk("on_draw", children=[mk("draw_scene")])])
    src = blocks.compile_blocks(prog)
    assert blocks.source_roundtrips(prog, src)           # no false graduation
    # a genuine hand-edit past the vocabulary DOES graduate
    assert not blocks.source_roundtrips(prog, src + "\nfoo = 1\n")


# ----------------------------------------------------------------------------
# The shipped moybyte.coin_quest.moy seed cart: its blocks.json is the source of truth
# ----------------------------------------------------------------------------

def _coin_quest_dir():
    return str(ROOT / "system_carts" / "moybyte.coin_quest.moy")


def test_coin_quest_blocks_json_compiles_to_shipped_main():
    base = _coin_quest_dir()
    with open(base + "/blocks.json") as f:
        prog = json.loads(f.read())
    with open(base + "/main.py") as f:
        shipped = f.read()
    assert blocks.compile_blocks(prog) == shipped        # pinned golden (#109)
    assert blocks.is_block_authored_source(shipped)
    _assert_micropython_safe(shipped)


def test_coin_quest_plays_on_the_console(tmp_path):
    from ws_helpers import build_ws, open_cart
    ws = build_ws(tmp_path)
    open_cart(ws, "Coin Quest")
    x, n = things(ws, "player")[0].x, len(things(ws, "coin"))
    assert n >= 1
    from blocks_helpers import stepper
    stepper(ws)(10, ("right",))
    assert things(ws, "player")[0].x == x + 20 and ws.cart_error is None


def test_coin_quest_pickup_asks_for_a_sound_that_exists(tmp_path):
    """`sfx(0)` on every pickup, and the cart ships no `sounds.json`.

    That is not a hole: a cart with no bank is handed `AudioBank.default()` by
    `Project._build_audio`, and its slot 0 IS the rising coin blip. So the
    pickup is audible on every tier -- but only while both halves hold, and
    each can break alone: the block could emit a slot the bank has not got, or
    the cart could grow an EMPTY `sounds.json` and take the default away.
    """
    from ws_helpers import build_ws, open_cart

    ws = build_ws(tmp_path)
    open_cart(ws, "Coin Quest")
    assert ws.cart_error is None
    heard = []
    ws.ns["sfx"] = lambda n, *a: heard.append(n)
    coin, player = things(ws, "coin")[0], things(ws, "player")[0]
    player.x, player.y = coin.x, coin.y
    ws.frame(1 / 30)
    assert heard == [0], "the pickup no longer plays slot 0"
    sfx0 = ws.run.audio.bank.get_sfx(0)
    assert sfx0 is not None and sfx0.steps, "Coin Quest picks up in silence"


def test_going_to_a_scene_again_brings_back_its_actors_and_counts_them(tmp_path):
    """`go to scene` starts the world afresh from the scene (a level
    restarted with its coins), and a name no scene has changes nothing; `actors in scene` counts a scene's actors, 0
    for one there is none of; `setting` reads the cart's config."""
    prog = _program(vars_=["n", "none", "lvl"], scripts=[
        mk("on_start", children=[
            mk("set_var", {"var": "lvl", "value": mk("setting", {"key": "level"})})]),
        mk("on_update", children=[
            mk("for_each_actor", {"tag": "coin"}, children=[mk("remove_actor")]),
            mk("load_scene", {"name": "main"}),
            mk("load_scene", {"name": "nope"}),
            mk("set_var", {"var": "n", "value": mk("scene_size", {"name": "main"})}),
            mk("set_var", {"var": "none", "value": mk("scene_size", {"name": "nope"})})])])
    src = blocks.compile_blocks(prog)
    _assert_micropython_safe(src)
    assert '_scene("main")' in src and 'len(scene("nope"))' in src
    assert 'cfg("level", 0)' in src
    ws, frame = blocks_run(tmp_path, prog, [{"tag": "coin", "tile": 5, "x": 8, "y": 8},
                                            {"tag": "moy", "tile": 1, "x": 0, "y": 8}],
                           cfg={"level": 2})
    frame(2)
    assert len(things(ws, "coin")) == 1
    assert (ws.ns["n"], ws.ns["none"], ws.ns["lvl"]) == (2, 0, 2)


# ----------------------------------------------------------------------------
# Actors made in code (add_actor)
# ----------------------------------------------------------------------------

def test_an_added_actor_joins_the_world_after_the_others_and_every_verb_reaches_it():
    scenes = widgets.Scenes(
        {"main": json.dumps([{"tag": "coin", "tile": 2, "x": 10, "y": 10}])}, ["main"])
    w = scenes.world()
    hero = w.add("hero", 1.9, 12.7, -3.5)
    assert (hero.tag, hero.tile, hero.x, hero.y, hero.flip, hero.flags) == \
        ("hero", 1, 12, -3, 0, {})                     # int() as the scene's rows
    assert [a.tag for a in w.actors()] == ["coin", "hero"]     # draw order: last
    assert w.actors("hero") == [hero]
    assert w.touching(hero, "coin") is False            # 13 px down: apart
    w.move(hero, 0, 10)
    assert w.touching(hero, "coin") is True
    assert w.touching(w.actors("coin")[0], hero) is True
    w.move_to(hero, 100, 100)
    assert (hero.x, hero.y) == (100, 100)
    w.remove(hero)
    assert w.actors("hero") == []
    assert len(scenes.scene()) == 1                     # the scene never changes


def test_load_scene_clears_the_actors_code_added():
    scenes = widgets.Scenes(
        {"main": json.dumps([{"tag": "coin", "tile": 2, "x": 10, "y": 10}])}, ["main"])
    w = scenes.world()
    w.add("hero", 1, 0, 0)
    scenes.load_scene("nope")                           # unknown: the world stays
    assert [a.tag for a in w.actors()] == ["coin", "hero"]
    scenes.load_scene("main")
    assert [a.tag for a in w.actors()] == ["coin"]


def test_a_cart_with_no_scenes_builds_its_world_in_code_and_plays_again():
    w = widgets.Scenes({}, []).world()
    for i in range(3):
        w.add("coin", 2, i * 20, 0)
    for a in w.actors():                                # play again: all out...
        w.remove(a)
    assert w.actors() == []
    w.add("coin", 2, 0, 0)                              # ...and made afresh
    assert len(w.actors("coin")) == 1


def test_a_run_holds_at_most_256_live_actors_whoever_made_them():
    w = widgets.Scenes({}, []).world()
    for i in range(widgets.MAX_ACTORS):
        w.add("t", 1, i, 0)
    try:
        w.add("t", 1, 0, 0)
    except ValueError as exc:
        assert "256" in str(exc)
    else:
        raise AssertionError("the 257th actor was let in")
    w.remove(w.actors()[0])
    w.add("t", 1, 0, 0)                                 # room again after a remove


def test_the_add_actor_block_makes_an_actor_the_other_blocks_reach(tmp_path):
    prog = _program(vars_=["n"], scripts=[
        mk("on_start", children=[
            mk("add_actor", {"tag": "coin", "tile": 2, "x": 40, "y": 40}),
            mk("add_actor", {"tag": "player", "tile": 1, "x": 44, "y": 44})]),
        mk("on_update", children=[
            mk("for_each_actor", {"tag": "coin"}, children=[
                mk("if", {"cond": mk("actor_touching", {"tag": "player"})}, children=[
                    mk("remove_actor"),
                    mk("change_var", {"var": "n", "value": 1})])])]),
        mk("on_draw", children=[mk("draw_scene")])])
    src = blocks.compile_blocks(prog)
    _assert_micropython_safe(src)
    assert 'spawn("coin", int(40), int(40), tile=int(2))' in src or 'spawn("coin", 40, 40, tile=2)' in src
    ws, frame = blocks_run(tmp_path, prog, scenes={"main": []})
    frame()
    assert ws.ns["n"] == 1 and things(ws, "coin") == []
    p = things(ws, "player")[0]
    assert (p.x, p.y, p.tile) == (44, 44, 1)


MP_FIELDS = """
import sys
sys.path.insert(0, @TREE@)
import widgets
w = widgets.Scenes({}, []).world()
h = w.add('hero', 1, 0, 0)
h.vy = -5
h.hearts = 3
h.vy += 0.5
print(h.vy, h.hearts, w.actors('hero')[0].hearts)
try:
    h.safe
    print('NO ERROR')
except AttributeError:
    print('AttributeError')
"""


def test_an_actor_keeps_any_field_on_the_vm_a_board_runs(tmp_path):
    """The board's MicroPython (single-precision, REPR_C) gives an Actor
    free fields as CPython does, and reading one never set raises."""
    import subprocess
    from unix_mp import require_unix_mp, runtime_tree
    exe = require_unix_mp(why="an actor's own fields on the VM a board runs",
                          board_model=True)
    script = tmp_path / "fields.py"
    script.write_text(MP_FIELDS.replace("@TREE@", repr(runtime_tree())))
    done = subprocess.run([str(exe), str(script)], capture_output=True, text=True,
                          timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.split("\n")[:2] == ["-4.5 3 3", "AttributeError"], done.stdout


def test_an_actor_keeps_any_field_and_reading_one_never_set_raises():
    w = widgets.Scenes({}, []).world()
    h = w.add("hero", 1, 0, 0)
    h.vy, h.hearts = -5, 3
    h.vy += 0.5
    assert (w.actors("hero")[0].vy, w.actors("hero")[0].hearts) == (-4.5, 3)
    try:
        h.safe
    except AttributeError:
        pass
    else:
        raise AssertionError("a field never set read as a value")
