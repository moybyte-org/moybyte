"""Moy's Jump, Editor Junior's unfinished starter
(docs/junior_learning_2026-12.md §3): seven one-screen levels, the first
whole and each after it missing one rule, made entirely of blocks.

Its blocks.json is the source of truth and compiles to the shipped main.py.
Its rules keep the shapes Junior's Rules shows (a trigger and its actions,
an `if` in a thing's update, the always strip, actions in the level's
start), and the rest is the cart's own custom blocks: the body that stops
Moy at Ground and at solid things and carries it on one, the doors. It runs
through the real console: each level as shipped, and as fixed."""

import ctypes
import json
import os
from pathlib import Path

import pytest

import moy_world
from runtime import junior_rules as R
from runtime.editors import blocks
from ws_helpers import build_ws, open_cart, things

ROOT = Path(__file__).resolve().parent.parent
CART = ROOT / "system_carts" / "moybyte.moys_jump.moy"
TITLE = "Moy's Jump"
LEVEL_W, LEVEL_H = 160, 120                     # a level is 20x15 cells of 8 px
PER_ROW = 6                                     # six screens to a row of the map
LEVELS = 7
START = (8, 96)                                 # where Moy stands in each level
SOLID_THINGS = {"cloud": 24, "door": 25, "gate": 26}


def _program():
    return json.loads((CART / "blocks.json").read_text())


def _hat(scripts, kind):
    return next(h for h in scripts if h["t"] == kind)


def _object(prog, tag):
    return next(o for o in prog["objects"] if o["tag"] == tag)


def ox(n):
    """Level `n`'s left edge in the world."""
    return n % PER_ROW * LEVEL_W


def oy(n):
    """Level `n`'s top edge in the world."""
    return n // PER_ROW * LEVEL_H


def _manifest():
    return json.loads((CART / "manifest.json").read_text())


# -- the cart as files -------------------------------------------------------

def test_blocks_compile_to_the_shipped_main():
    src = (CART / "main.py").read_text()
    assert blocks.compile_blocks(_program()) == src
    assert blocks.is_block_authored_source(src)
    compile(src, "main.py", "exec")
    for banned in ("f'", 'f"', "eval(", "exec(", "getattr(", "open(", "import "):
        assert banned not in src, banned


def test_manifest_names_junior_its_hero_and_the_six_challenges():
    man = _manifest()
    v = man["moybyte"]
    assert v["editor"] == "junior"
    assert man["canvas"] == "160x120" and man["fps"] == 60
    assert v["type"] == "game" and man["genre"] == "platformer"
    assert man["description"].startswith("An unfinished game.")
    j = v["junior"]
    assert j["hero"] == "moy" and len(j["challenges"]) == LEVELS
    assert [c.get("star", True) for c in j["challenges"]] == [False] + [True] * 6
    assert j["challenges"][1]["rule"] == ["press:a", "jump"]       # the jump is on A


def test_moy_walks_and_falls_and_has_no_jump():
    """Moy's update is "<- -> held -> walk", "always -> fall 5" and its
    body (§3.3): the jump is the first thing a child adds (§3.4)."""
    prog = _program()
    moy = _hat(_object(prog, "moy")["scripts"], "on_update")["c"]
    assert moy[0]["p"]["cond"]["t"] == "op_or"
    assert moy[0]["c"] == [{"t": "call", "p": {"name": "walk", "args": [2, "left or right"]}}]
    assert moy[1] == {"t": "always", "p": {}, "c": [
        {"t": "call", "p": {"name": "fall", "args": [5]}}]}
    assert moy[2] == {"t": "call", "p": {"name": "body", "args": []}}
    assert len(moy) == 3
    assert "btnp" not in json.dumps(prog["objects"])


def test_the_things_pages_lack_what_their_levels_teach():
    """The coin scores and goes but is silent (Level 4); the spikes and the
    flag have no rule (Levels 5 and 6); the cloud has none (Level 7); the
    critter waits in the Things drawer with two rules of its own (§3.10)."""
    prog = _program()
    coin = _hat(_object(prog, "coin")["scripts"], "on_update")["c"]
    assert len(coin) == 1 and coin[0]["p"]["cond"] == {"t": "actor_bumps", "p": {"tag": "moy"}}
    assert [a["t"] for a in coin[0]["c"]] == ["change_var", "remove_actor"]
    assert _hat(_object(prog, "flag")["scripts"], "on_update")["c"] == []
    tags = [o["tag"] for o in prog["objects"]]
    assert "spikes" not in tags and "cloud" not in tags
    critter = _object(prog, "critter")
    assert critter["tile"] == 27
    rules = _hat(critter["scripts"], "on_update")["c"]
    assert rules[0]["p"]["cond"] == {"t": "actor_bumps", "p": {"tag": "moy"}}
    assert rules[1]["c"] == [{"t": "actor_move", "p": {"dir": "right", "n": 1}}]
    start = _hat(prog["scripts"], "on_start")["c"]
    assert start == [{"t": "music", "p": {"n": 0}}]
    assert _hat(prog["scripts"], "on_update")["c"] == [
        {"t": "call", "p": {"name": "open_doors", "args": []}}]


def test_seven_levels_side_by_side_on_the_one_map():
    """Level n is the map's nth 20-column region and the scene `level<n+1>`,
    whose actors stand in that region, its Moy at the start on the ground."""
    head, *rows = (CART / "map.moymap").read_text().split("\n")
    w, h = map(int, head.split())
    assert (w, h) == (PER_ROW * 20, 30) and len(rows) == 30      # under SPEC.md's 128
    assert _manifest()["moybyte"]["assets"]["scenes"] == [
        "level%d" % (n + 1) for n in range(LEVELS)]
    for level in range(LEVELS):
        scene = json.loads((CART / "scenes" / ("level%d.moyscene" % (level + 1))).read_text())
        assert all(ox(level) <= a["x"] < ox(level) + LEVEL_W
                   and oy(level) <= a["y"] < oy(level) + LEVEL_H for a in scene), level
        assert [a for a in scene if a["tag"] == "moy"] == [
            {"tag": "moy", "tile": 1, "x": ox(level) + START[0], "y": oy(level) + START[1],
             "flip": 0}]
        cx, cy = ox(level) // 8 + START[0] // 8, oy(level) // 8 + START[1] // 8 + 1
        assert rows[cy][cx * 2:cx * 2 + 2] != "00", level
    tags = lambda n: [a["tag"] for a in json.loads(
        (CART / "scenes" / ("level%d.moyscene" % n)).read_text())]
    assert tags(1) == ["moy"] and tags(2) == ["moy"] and tags(3) == ["moy"]
    assert "door" in tags(4) and tags(4).count("coin") == 5
    assert "gate" in tags(5) and tags(5).count("spikes") == 2
    assert "flag" in tags(6) and "flag" in tags(7) and "cloud" in tags(7)


def test_the_solid_things_pictures_have_the_ground_flag():
    flags = (CART / "flags.moyflags").read_text().split("\n")[0]
    for tile in SOLID_THINGS.values():
        assert int(flags[tile * 2:tile * 2 + 2], 16) & 1, tile
    assert not int(flags[27 * 2:27 * 2 + 2], 16) & 1                # the critter passes


def test_the_bank_holds_the_soft_sounds_and_a_chord_step_song():
    """The song is chord steps and drums, two channels, so the game's
    sounds have the other two to themselves."""
    from runtime import junior_music as M
    bank = json.loads((CART / "sounds.json").read_text())
    names = [s.get("name") for s in bank["sfx"]]
    assert names == ["coin", "jump", "hit", "goal", "chords", "drums"]
    ready = {k: [list(x) for x in st] for k, _p, _m, _sp, st in M.READY}
    assert all(bank["sfx"][i]["steps"] == ready[names[i]] for i in range(4))
    assert bank["music"][0]["pattern"] == [[4, 5]] and bank["music"][0]["loop"]


# -- the cart on the console -------------------------------------------------

@pytest.fixture
def game(tmp_path):
    ws = build_ws(tmp_path)
    open_cart(ws, TITLE)
    assert ws.cart_error is None, ws.cart_error
    ws.sounds = []
    ws.ns["sfx"] = lambda n, *a: ws.sounds.append(n)
    step(ws, 2)
    return ws


def step(ws, n=1, keys=()):
    for _ in range(n):
        for k in ("left", "right", "up", "down", "a", "b"):
            ws.input.set_held(k, k in keys)
        ws.input.begin_frame()
        ws.frame(1 / 60)
        assert ws.cart_error is None, ws.cart_error


def until(ws, done, keys=(), n=60):
    """Step with `keys` held until `done(ws)`; False if it never was."""
    for _ in range(n):
        step(ws, 1, keys)
        if done(ws):
            return True
    return False


def place(ws, x, y):
    m = moy(ws)
    m.x, m.y, m.vx, m.vy = x, y, 0, 0


def moy(ws):
    return things(ws, "moy")[0]


def rules(ws, fn):
    """The cart's program changed by `fn(prog)`, compiled into its copy on
    the console, and the game run again on the level it was playing."""
    level = ws.ns["level"]
    cart = next(c for c in ws.carts.all if c.get("title") == TITLE)
    path = Path(cart["path"])
    prog = json.loads((path / "blocks.json").read_text())
    fn(prog)
    (path / "blocks.json").write_text(json.dumps(prog))
    (path / "main.py").write_text(blocks.compile_blocks(prog))
    ws.carts.reload(cart)
    open_cart(ws, TITLE)
    ws.sounds = []
    ws.ns["sfx"] = lambda n, *a: ws.sounds.append(n)
    ws.ns["cfg"] = lambda k, d=None: level if k == "level" else d
    step(ws, 2)
    assert ws.ns["level"] == level


def moy_rule(when, act):
    def fn(prog):
        upd = _hat(_object(prog, "moy")["scripts"], "on_update")["c"]
        upd.insert(1, {"t": "if", "p": {"cond": when}, "c": [act]})
    return fn


A_JUMP = moy_rule({"t": "btnp", "p": {"dir": "a"}},
                  {"t": "call", "p": {"name": "jump", "args": [3, "a"]}})


def go(ws, level):
    ws.ns["level"] = level
    ws.ns["restart"]()
    step(ws)


def walk_right(ws, n=600, jump_x=(), keys=("right",)):
    """Hold right, pressing A where Moy passes each of `jump_x` (level
    x), until the level changes; whether it did."""
    level = ws.ns["level"]
    todo = list(jump_x)
    for _ in range(n):
        k = list(keys)
        if todo and moy(ws).x - ox(level) >= todo[0] and ws.ns["air"] == 0:
            k.append("a")
            todo.pop(0)
        step(ws, 1, k)
        if ws.ns["level"] != level or ws.ns["won"]:
            return True
    return False


def test_the_level_start_turns_the_music_on(game):
    played = []
    game.ns["music"] = lambda n, *a: played.append(n)
    game.ns["_init"]()
    assert played == [0]


def test_moy_stands_walks_and_faces_the_way_it_walks(game):
    assert (moy(game).x, moy(game).y) == START and moy(game).tile == 1
    step(game, 20, ("right",))
    assert moy(game).x == START[0] + 20 and moy(game).y == START[1]
    assert moy(game).tile in (2, 3)                        # a walking costume
    step(game, 5, ("left",))
    assert moy(game).x == START[0] + 15
    assert moy(game).turn == 270                   # drawn mirrored
    step(game, 1)
    assert moy(game).tile == 1


def test_level_one_is_whole_a_walk_out_of_its_open_right_edge(game):
    for k in ("up", "a"):
        step(game, 1, (k,))
    assert moy(game).vy == 0 and 1 not in game.sounds         # no jump yet
    assert walk_right(game)
    assert game.ns["level"] == 1 and 3 in game.sounds
    assert (moy(game).x, moy(game).y) == (LEVEL_W + START[0], START[1])


def test_level_two_wants_the_jump_on_a(game):
    go(game, 1)
    assert not walk_right(game, 240, (32,))                    # A does nothing yet
    assert 2 in game.sounds                                    # into the gap, again
    rules(game, A_JUMP)
    assert walk_right(game, 600, (32,))
    assert game.ns["level"] == 2 and 1 in game.sounds


def test_level_three_wants_a_bigger_number(game):
    go(game, 2)
    rules(game, A_JUMP)
    assert not walk_right(game, 400, (72,))                    # jump 3 stops at the wall
    rules(game, lambda p: _hat(_object(p, "moy")["scripts"], "on_update")["c"][1]["c"][0][
        "p"].__setitem__("args", [5]))
    assert walk_right(game, 600, (72,))


def test_gravity_three_is_the_moon_answer(game):
    go(game, 2)
    rules(game, A_JUMP)
    rules(game, lambda p: _hat(_object(p, "moy")["scripts"], "on_update")["c"][2]["c"][0][
        "p"].__setitem__("args", [3]))
    assert walk_right(game, 600, (72,))


def door_there(ws, tag):
    return bool(things(ws, tag))


def test_level_four_door_goes_when_a_coin_makes_a_sound(game):
    go(game, 3)
    rules(game, A_JUMP)
    assert not walk_right(game, 500, (24, 56, 88))             # silent coins: the door stays
    assert game.ns["score"] >= 1 and door_there(game, "door")

    def coin_sound(p):
        A_JUMP(p)
        _hat(_object(p, "coin")["scripts"], "on_update")["c"][0]["c"].append(
            {"t": "call", "p": {"name": "sound", "args": [0]}})
    go(game, 0)
    rules(game, coin_sound)
    go(game, 3)
    assert walk_right(game, 600, (24, 56, 88))
    assert game.ns["level"] == 4


def test_level_five_gate_goes_when_the_spikes_start_the_level_again(game):
    go(game, 4)
    assert not walk_right(game, 400)                           # harmless spikes, a shut gate
    assert door_there(game, "gate")

    def spikes(p):
        p["objects"].append({"tag": "spikes", "scripts": [{"t": "on_update", "p": {}, "c": [
            {"t": "if", "p": {"cond": {"t": "actor_bumps", "p": {"tag": "moy"}}},
             "c": [{"t": "call", "p": {"name": "restart", "args": []}}]}]}]})
    rules(game, lambda p: (spikes(p), A_JUMP(p)))
    assert door_there(game, "gate")
    walk_right(game, 120)                                      # onto the spikes: again
    assert not door_there(game, "gate") and game.ns["gate_open"] == 1
    assert walk_right(game, 600, (56,))                        # over the spikes, through


def test_level_six_flag_wants_next_level(game):
    go(game, 5)
    assert not walk_right(game, 400)                           # the flag does nothing

    def flag(p):
        _hat(_object(p, "flag")["scripts"], "on_update")["c"].append(
            {"t": "if", "p": {"cond": {"t": "actor_bumps", "p": {"tag": "moy"}}},
             "c": [{"t": "call", "p": {"name": "next_level", "args": []}}]})
    rules(game, flag)
    assert walk_right(game) and game.ns["level"] == 6


def cloud_moves(p):
    p["objects"].append({"tag": "cloud", "scripts": [{"t": "on_update", "p": {}, "c": [
        {"t": "always", "p": {}, "c": [{"t": "actor_move", "p": {"dir": "right", "n": 1}}]}]}]})
    _hat(_object(p, "flag")["scripts"], "on_update")["c"].append(
        {"t": "if", "p": {"cond": {"t": "actor_bumps", "p": {"tag": "moy"}}},
         "c": [{"t": "call", "p": {"name": "next_level", "args": []}}]})




def onto_the_cloud(ws):
    assert until(ws, lambda w: moy(w).x >= ox(6) + 42, ("right",), n=120)   # wholly on it
    step(ws, 10)


def test_moy_stands_on_the_still_cloud_and_cannot_cross(game):
    go(game, 6)
    onto_the_cloud(game)
    cloud = things(game, "cloud")[0]
    assert moy(game).y == cloud.y - 8 and game.ns["air"] == 0
    assert not walk_right(game, 300)


def cloud(ws, n=0):
    return things(ws, "cloud")[n]


def test_level_seven_moy_rides_the_moving_cloud_across(game):
    go(game, 6)
    rules(game, cloud_moves)
    place(game, ox(6) + 32, oy(6) + 96)                        # at the gap's edge
    assert until(game, lambda w: cloud(w).x <= ox(6) + 41
                 and cloud(w).way == "right", n=600)
    step(game, 8, ("right",))                                  # onto the cloud
    assert game.ns["air"] == 0
    x0, c0 = moy(game).x, cloud(game).x
    step(game, 40)
    assert cloud(game).x > c0 and abs((moy(game).x - x0) - (cloud(game).x - c0)) <= 1
    assert moy(game).y == cloud(game).y - 8 and game.ns["level"] == 6
    assert until(game, lambda w: cloud(w).way == "left", n=400)
    assert walk_right(game) and game.ns["won"] == 1            # off the cloud to the flag


def a_jump(height):
    """Moy's "A pressed -> jump `height`": the one rule, made or renumbered."""
    def fn(p):
        upd = _hat(_object(p, "moy")["scripts"], "on_update")["c"]
        got = [s for s in upd if s.get("t") == "if" and s["p"]["cond"].get("t") == "btnp"]
        if got:
            got[0]["c"][0]["p"]["args"][0] = height
        else:
            A_JUMP(p)
            a_jump(height)(p)
    return fn


BODY = ("air", "want_jump", "jump_way", "push", "push_x", "push_y", "face_x", "face_y", "level")


def reaches(ws, there):
    """Whether any play of left, right and A from where the game stands gets
    to where `there(moy)` is so, or to the next level: a search over each
    frame's keys, each place Moy can be in (x, y, its fall and how long in the
    air) tried once, the world put back as it was (its one block,
    moy_world_bytes) before each. A is tried only where it jumps at once (on
    the ground or just off it): A in the air is a press kept for the landing,
    the same as pressing it there."""
    ns, world, level = ws.ns, ws.run.player.world, ws.ns["level"]
    held, fresh = set(), set()
    ns["btn"] = lambda k, *a: k in held
    ns["btnp"] = lambda k, *a: k in fresh
    at, size = world.w.w, moy_world.stats(world.w)[6]

    def where():
        me = moy(ws)
        return me.x, round(me.y, 1), round(me.vy), min(ns["air"], 8)

    walks = [(), ("left",), ("right",)]
    jumps = walks + [("a",), ("left", "a"), ("right", "a")]
    seen, todo = {where()}, [([ns[v] for v in BODY], ctypes.string_at(at, size))]
    while todo:
        nxt = []
        for names, block in todo:
            for keys in jumps if names[0] < 8 else walks:
                for v, x in zip(BODY, names):
                    ns[v] = x
                ctypes.memmove(at, block, size)
                held.clear()
                held.update(keys)
                fresh.clear()
                fresh.update(k for k in keys if k == "a")
                world.tick(1 / 60)
                if ns["level"] != level or ns["won"] or there(moy(ws)):
                    return True
                if where() not in seen:
                    seen.add(where())
                    nxt.append(([ns[v] for v in BODY], ctypes.string_at(at, size)))
        todo = nxt
    return False


def reaches_the_flag(ws):
    flag = things(ws, "flag")[0]
    x, y = flag.x, flag.y
    return reaches(ws, lambda me: abs(me.x - x) < 8 and abs(me.y - y) < 8)


@pytest.mark.parametrize("level", range(LEVELS))
def test_as_shipped_the_game_is_unfinished(game, level):
    """Level 1 alone is whole (§3.1): with the rules the cart ships with, no
    play of the arrows and A ends any level after it."""
    go(game, level)
    assert reaches(game, lambda me: False) == (level == 0)


def test_level_seven_is_crossed_only_on_the_moving_cloud(game):
    """The ceiling runs from the level's left edge over the gap, so no jump
    the picker gives, with the walk and fall as shipped, gets above it or
    across the gap: the still cloud leaves the flag out of reach (owner,
    2026-12-02: the roof was a way round the cloud). The same search finds
    the way over the roof the bricks left open from the left edge."""
    for height in (3, 5, 10):
        rules(game, a_jump(height))
        go(game, 6)
        assert not reaches_the_flag(game), height
    go(game, 6)
    roof = oy(6) // 8 + 8
    assert all(game.ns["fget"](game.ns["mget"](c, roof), 0) for c in range(16))
    for c in range(4):
        game.ns["mset"](c, roof, -1)                       # the bricks from column 4, as
    assert reaches_the_flag(game)                          # they were: over the roof


def test_a_solid_thing_turns_round_at_ground_and_pushes_moy(game):
    go(game, 6)
    rules(game, cloud_moves)
    seen = set()
    for _ in range(500):
        step(game)
        seen.add(cloud(game).way)
        assert ox(6) + 40 <= cloud(game).x <= ox(6) + 120
    assert seen == {"right", "left"}                            # it went back and forth
    # a cloud at Moy's own height coming at it: Moy is pushed, never inside
    # it, as far as the level's edge, where the cloud goes over it and turns
    ns = game.ns
    place(game, ox(6) + 16, oy(6) + 96)
    step(game, 2)
    for n in (0, 1):
        c = cloud(game, n)
        c.y, c.x, c.way = oy(6) + 96, ox(6) + 30 + 8 * n, "left"
    turned = False
    for _ in range(80):
        step(game)
        c, m = cloud(game), moy(game)
        assert m.x + 8 <= c.x or turned or c.x < ox(6) + 8
        turned = turned or c.way == "right"
    me = moy(game)
    assert turned and me.x == ox(6)
    assert until(game, lambda ws: me.x >= ox(6) + 24, ("right",), n=300) and me.live   # free, no life lost


def test_a_bump_on_a_solid_thing_is_the_landing_or_the_walk_into_it(game):
    go(game, 3)
    hits = []
    game.ns["_on_door"] = hits

    def door_rule(p):
        p["objects"].append({"tag": "door", "scripts": [{"t": "on_update", "p": {}, "c": [
            {"t": "if", "p": {"cond": {"t": "actor_bumps", "p": {"tag": "moy"}}},
             "c": [{"t": "remove_actor", "p": {}}]}]}]})
    rules(game, door_rule)
    assert walk_right(game, 400)                               # "Moy bumps me -> goes" opens it


def test_spikes_switched_solid_are_stood_on(game):
    game.ns["fset"](9, 0, True)
    go(game, 4)
    place(game, ox(4) + 72, 70)                                # above the spikes
    step(game, 40)
    assert moy(game).y == 88 and game.ns["air"] == 0


def test_the_level_has_a_ceiling(game):
    game.ns["jump_height"] = 30                                     # a jump far past the top
    game.ns["want_jump"] = 8
    assert until(game, lambda ws: moy(ws).y < 0)
    step(game, 2)
    assert 0 <= moy(game).y < 2 and moy(game).vy > 0        # stopped there, then falls
    assert until(game, lambda ws: moy(ws).y == START[1] and ws.ns["air"] == 0, n=120)


def test_a_hero_buried_in_ground_starts_on_top_of_it(game):
    ns = game.ns
    ground = ns["mget"](1, 13)                             # the grass under Moy's start
    assert ns["fget"](ground, 0)
    ns["mset"](1, 12, ground)                              # Moy's start cell made Ground,
    ns["mset"](1, 11, ground)                              # and the one above it
    ns["restart"]()
    assert (moy(game).x, moy(game).y) == (START[0], START[1] - 16)   # the first free cell above
    for row in range(13):
        ns["mset"](1, row, ground)                         # the column solid to the top
    ns["restart"]()
    assert moy(game).y == 0


def test_falling_into_a_pit_restarts_the_level(game):
    go(game, 1)
    place(game, LEVEL_W + 52, 96)                          # over level 2's gap
    step(game, 30)
    assert moy(game).x == LEVEL_W + START[0] and moy(game).y == START[1]
    assert 2 in game.sounds


def test_the_last_level_is_the_last_scene_not_a_number():
    """next_level goes on while a scene `level<n+2>` has actors, so a level
    added as a scene is reachable; the cart starts on the level its
    `setting` names (Editor Junior's frame) and restarts it with
    `go to scene`."""
    src = (CART / "main.py").read_text()
    assert 'if len(scene("level" + str(level + 2))) > 0:' in src
    assert 'level = cfg("level", 0)' in src
    assert '_scene("level" + str(level + 1))' in src


# -- every way: walk and jump go where their rule's key points ------------------

def held(d):
    return {"t": "btn", "p": {"dir": d}}


def press(d):
    return {"t": "btnp", "p": {"dir": d}}


def call(name, n, way):
    return {"t": "call", "p": {"name": name, "args": [n, way]}}


def moy_rules(*pairs, fall=5):
    """Moy's rules made the (trigger, action) `pairs`, then "always ->
    fall `fall`" and its body."""
    def fn(prog):
        upd = _hat(_object(prog, "moy")["scripts"], "on_update")["c"]
        upd[:] = [{"t": "if", "p": {"cond": w}, "c": [a]} for w, a in pairs] + [
            {"t": "always", "p": {}, "c": [{"t": "call", "p": {"name": "fall", "args": [fall]}}]},
            {"t": "call", "p": {"name": "body", "args": []}}]
    return fn


FOUR_WAYS = [(held(d), call("walk", 2, d)) for d in ("left", "right", "up", "down")]


def xy(ws):
    return moy(ws).x, moy(ws).y


def test_with_fall_zero_moy_walks_up_and_down_and_stops_on_release(game):
    """Top-down: no pull, so a walk up or down is steady while held and
    Moy stands still the frame it is let go; Ground and the level's top
    stop it."""
    rules(game, moy_rules(*FOUR_WAYS, fall=0))
    x, y = START
    step(game, 10, ("up",))
    assert xy(game) == (x, y - 10) and moy(game).tile in (2, 3)     # walking, not leaping
    step(game, 5)
    assert xy(game) == (x, y - 10) and moy(game).vy == 0 and moy(game).tile == 1
    step(game, 4, ("right",))
    assert xy(game) == (x + 4, y - 10)                              # no pull: no fall
    step(game, 30, ("down",))
    assert xy(game) == (x + 4, y)                                   # the ground stops it
    assert until(game, lambda w: moy(w).y == oy(0), ("up",), n=200)
    step(game, 5, ("up",))
    assert moy(game).y == oy(0)                                   # and the level's top


def test_with_fall_zero_a_wall_stops_the_walk(game):
    go(game, 2)
    rules(game, moy_rules(*FOUR_WAYS, fall=0))
    step(game, 200, ("right",))
    x, y = xy(game)
    step(game, 20, ("right",))
    assert xy(game) == (x, y) == (x, START[1]) and game.ns["level"] == 2
    assert game.ns["world"].solid(x + 8, y + 1) or game.ns["world"].solid(x + 8, y + 7)


def test_a_sideways_jump_is_a_push_of_its_number_in_cells(game):
    """"-> held -> jump 3" pushes Moy right three cells along the ground,
    gravity on; held on, the next push waits for this one to end (the
    jump's buffer, as a press in the air waits for the landing)."""
    rules(game, moy_rules((held("right"), call("jump", 3, "right"))))
    x, y = START
    step(game, 1, ("right",))
    assert game.ns["push"] == 12 and 1 in game.sounds
    step(game, 30)
    assert xy(game) == (x + 24, y) and game.ns["push"] == 0
    step(game, 6, ("right",))
    assert game.ns["push"] == 12 - 5                                # one push, not six
    step(game, 60)
    assert xy(game) == (x + 72, y)                                  # and the one it buffered


def test_with_fall_zero_a_is_a_dash_the_way_moy_faces(game):
    rules(game, moy_rules(*FOUR_WAYS, (press("a"), call("jump", 3, "a")), fall=0))
    x, y = START
    step(game, 2, ("up",))
    step(game, 1, ("a",))
    step(game, 20)
    assert xy(game) == (x, y - 2 - 24)                              # facing up: up
    step(game, 1, ("right",))
    step(game, 1, ("a",))
    step(game, 20)
    assert xy(game) == (x + 1 + 24, y - 26)
    step(game, 1, ("a",))                                           # standing on nothing
    step(game, 20)
    assert xy(game) == (x + 49, y - 26)


def test_with_a_pull_up_is_the_leap_and_none_comes_at_the_top(game):
    """"^ held -> jump 3" is A's leap; pressed again in the air nothing
    happens until Moy lands."""
    rules(game, moy_rules((press("up"), call("jump", 3, "up")), (press("a"), call("jump", 3, "a"))))
    step(game, 1, ("up",))
    top = START[1]
    for _ in range(25):
        step(game)
        top = min(top, moy(game).y)
    assert 24 <= START[1] - top <= 30 and game.ns["air"] > 8
    step(game, 1, ("a",))                                           # at the top: no second jump
    assert moy(game).vy >= 0 and game.ns["push"] == 0


# -- the starter's own rules play as they always have ---------------------------

def test_the_backdrop_picture_draws_over_the_sky_and_under_the_map(game):
    """The level's drawing code draws the cart's paint image `backdrop`
    after the sky and before the map, its black see-through
    (docs/junior_learning_2026-12.md §6.2); on a one-screen level it stands
    still. The starter ships none, so it draws nothing until a child paints
    one."""
    from runtime.moyimg import encode_moyimg
    prog = _program()
    draw = _hat(prog["scripts"], "on_draw")["c"]
    kinds = [b["t"] for b in draw]
    assert kinds.index("cls") < kinds.index("call") and draw[kinds.index("call")]["p"]["name"] == "draw_level"
    draw = next(d for d in prog["procs"] if d["p"]["name"] == "draw_level")["c"]
    kinds = [b["t"] for b in draw]
    assert kinds.index("draw_image") < kinds.index("camera") < kinds.index("draw_map")
    assert draw[kinds.index("draw_image")]["p"]["name"] == "backdrop"
    assert not (CART / "images").exists()
    ws = game
    go(ws, 2)                           # a level whose map is not at x 0
    cv = ws.run.canvas
    spots = [(5, 50), (50, 50), (5, 110)]
    before = [cv.pix(x, y) for x, y in spots]
    sky = before[1]
    assert before[0] == sky and before[2] != sky          # (5, 110) is Ground
    pix = bytearray(LEVEL_W * LEVEL_H)
    for y in range(LEVEL_H):
        for x in range(10):
            pix[y * LEVEL_W + x] = 8
    cart = next(c for c in ws.carts.all if c.get("title") == TITLE)
    ws.carts_store.save_image(cart, "backdrop", encode_moyimg(LEVEL_W, LEVEL_H, pix))
    rules(ws, lambda p: None)
    assert ws.ns["level"] == 2
    cv = ws.run.canvas
    assert [cv.pix(x, y) for x, y in spots] == [8, sky, before[2]]
    step(ws, 40, ("right",))            # Moy walks; a one-screen level's camera stays
    assert moy(ws).x > ox(2) + 30 and ws.ns["cam_x"] == ox(2)
    assert [cv.pix(x, y) for x, y in spots] == [8, sky, before[2]]


# -- levels wider than the screen --------------------------------------------

def home(n):
    """Where level `n` lives once it has a width: two homes of three
    screens to a row of the map, from the third row of screens."""
    return n % 2 * 3 * LEVEL_W, (2 + n // 2) * LEVEL_H


def widen(ws, level, screens, backdrop=None):
    """The cart's copy with level `level` made `screens` screens wide, as
    Junior's Map makes it (its home, the ground across the new screens'
    foot, its setting) and, with `backdrop` (a 160x120 picture), that
    picture painted; opened and played on that level."""
    from runtime.carts.editors_sheet import TileMap
    from runtime.moyimg import encode_moyimg
    cart = next(c for c in ws.carts.all if c.get("title") == TITLE)
    path = Path(cart["path"])
    tm = TileMap.from_hex((path / "map.moymap").read_text())
    x0, y0 = ox(level) // 8, oy(level) // 8
    hx, hy = home(level)[0] // 8, home(level)[1] // 8
    tm.resize(max(tm.w, hx + 60), max(tm.h, hy + 15))
    for cy in range(15):
        for cx in range(60):
            t = tm.mget(x0 + cx, y0 + cy) if cx < 20 else 16 if cy == 13 else 17 if cy == 14 \
                else -1
            tm.mset(hx + cx, hy + cy, t)
    (path / "map.moymap").write_text(tm.to_hex())
    sc = path / "scenes" / ("level%d.moyscene" % (level + 1))
    rows = json.loads(sc.read_text())
    for r in rows:
        r["x"] += home(level)[0] - ox(level)
        r["y"] += home(level)[1] - oy(level)
    sc.write_text(json.dumps(rows))
    (path / "config.json").write_text(json.dumps({"screens%d" % (level + 1): screens}))
    if backdrop is not None:
        ws.carts_store.save_image(cart, "backdrop", encode_moyimg(LEVEL_W, LEVEL_H, backdrop))
    ws.carts.reload(cart)
    open_cart(ws, TITLE)
    ws.ns["sfx"] = lambda n, *a: None
    step(ws, 2)
    go(ws, level)
    assert (ws.ns["level_x"], ws.ns["level_y"], ws.ns["level_w"]) == home(level) + (screens * LEVEL_W,)


def test_a_wide_level_lives_in_its_home_and_moy_walks_across_it(game):
    """A level with the setting `screens<n>` is that many screens wide, in
    its home on the map (JuniorMap.home); Moy leaves it through the right
    edge of its last screen."""
    ws = game
    widen(ws, 0, 3)
    lx, ly = home(0)
    assert moy(ws).x == lx + START[0] and moy(ws).y == ly + START[1]
    assert walk_right(ws, 600)
    assert ws.ns["level"] == 1


def test_the_camera_follows_moy_across_a_wide_level(game):
    """The camera keeps Moy in the middle of the screen, never past the
    level's ends."""
    ws = game
    widen(ws, 0, 2)
    lx = home(0)[0]
    seen = []
    for _ in range(400):
        step(ws, 1, ("right",))
        if ws.ns["level"] != 0:
            break
        seen.append((moy(ws).x, ws.ns["cam_x"]))
    assert seen[0][1] == lx                             # at the start, the level's left end
    assert all(cx == max(lx, min(px - 76, lx + LEVEL_W)) for px, cx in seen)
    assert any(lx < cx < lx + LEVEL_W for _px, cx in seen)
    assert seen[-1][1] == lx + LEVEL_W                  # at the end, its last screen
    assert ws.ns["level"] == 1


def test_the_backdrop_scrolls_at_half_the_cameras_speed(game):
    """On a wide level the backdrop picture draws at half the camera's x,
    side by side with itself so it never runs out; the map scrolls at the
    camera's."""
    ws = game
    pix = bytearray(LEVEL_W * LEVEL_H)
    for y in range(LEVEL_H):
        pix[y * LEVEL_W + 100] = 8                      # a post at x 100, the sky round it
    widen(ws, 0, 3, backdrop=pix)
    cv = ws.run.canvas
    lx = home(0)[0]

    def post():
        return [x for x in range(LEVEL_W) if cv.pix(x, 60) == 8]

    assert ws.ns["cam_x"] == lx and post() == [100]
    for _ in range(600):
        step(ws, 1, ("right",))
        if ws.ns["level"] != 0:
            break
        d = ws.ns["cam_x"] - lx
        want = [x for x in (100 - round(d / 2), 260 - round(d / 2)) if 0 <= x < LEVEL_W]
        assert post() == want, (d, post())
    assert d == 2 * LEVEL_W                             # its last screen reached


def test_the_shipped_levels_are_one_screen_with_a_still_camera(game):
    """Without the setting each level is its one screen: the camera at its
    left edge, its right edge the way on, as before levels could be wide."""
    ws = game
    assert ws.run.project.config.get("screens1") is None
    for level in range(LEVELS):
        go(ws, level)
        assert (ws.ns["level_x"], ws.ns["level_y"], ws.ns["level_w"]) == (ox(level), oy(level), LEVEL_W)
        place(ws, ox(level) + 140, moy(ws).y)
        step(ws, 1)
        assert ws.ns["cam_x"] == ox(level)


PLAYED = ROOT / "tests" / "fixtures" / "moys_jump_played.json"


def _played(ws):
    """Moy frame by frame (level, x, y, vy, air, costume, facing) over one
    scripted input: Level 1 as shipped, then "A -> jump 3" through Levels 2
    and 3 (a buffered press in the air, a late one off a ledge, a fall into
    the gap), jump 5 with fall 3, and on Level 7 a wait at the gap's edge
    for the moving cloud, the ride across and a jump off it that the ceiling
    stops, onto the far side and the flag."""
    out = []

    def run(*segs):
        for keys, n in segs:
            for _ in range(n):
                step(ws, 1, keys)
                m = moy(ws)
                out.append([ws.ns["level"], moy(ws).x, moy(ws).y, moy(ws).vy,
                            ws.ns["air"], m.tile, m.turn])

    R, L, A = ("right",), ("left",), ("a",)
    run((R, 30), (L, 12), (("left", "right"), 6), ((), 4), (A, 2), (("up",), 3), (R, 140))
    rules(ws, A_JUMP)
    go(ws, 1)
    run((R, 20), (R + A, 1), (R, 30), ((), 20), (A, 1), ((), 6), (A, 1), ((), 40),
        (L, 10), (L + A, 1), (L, 25), (R, 44), (R + A, 1), (R, 60), (R, 120))
    go(ws, 2)
    run((R, 60), (R + A, 1), (R, 80))
    rules(ws, lambda p: _hat(_object(p, "moy")["scripts"], "on_update")["c"][1]["c"][0][
        "p"]["args"].__setitem__(0, 5))
    rules(ws, lambda p: _hat(_object(p, "moy")["scripts"], "on_update")["c"][2]["c"][0][
        "p"].__setitem__("args", [3]))
    run((R, 60), (R + A, 1), (R, 30), (A, 1), (R, 90))
    go(ws, 6)
    rules(ws, cloud_moves)
    run((R, 24), ((), 300), (R, 10), ((), 140), (R + A, 1), (R, 200))
    return out


def test_the_starters_rules_play_frame_for_frame_as_pinned(game):
    """"<- -> held -> walk 2", "A -> jump" and "always -> fall" move Moy
    exactly as the pinned run (MOYBYTE_UPDATE_GOLDENS=1 writes it)."""
    got = _played(game)
    if os.environ.get("MOYBYTE_UPDATE_GOLDENS"):
        PLAYED.write_text(json.dumps(got) + "\n")
    want = json.loads(PLAYED.read_text())
    first = next((i for i, (g, w) in enumerate(zip(got, want)) if g != w), None)
    assert first is None, (first, got[first], want[first])
    assert len(got) == len(want)


SOLVED = ROOT / "tests" / "fixtures" / "moys_jump_solved.json"


def hinted(level, p):
    """What Level `level + 1`'s hint asks for (the manifest's challenge), added
    to the program `p` as Junior adds it; the jump's number raised to 5."""
    c = _manifest()["moybyte"]["junior"]["challenges"][level]
    page = c["page"]
    if "number" in c:
        i, j = next((i, j) for i, s in enumerate(R.strips(p, page)) for j, a in enumerate(s.acts or ())
                    if R.action_of(p, a) == c["number"])
        R.set_number(p, page, i, j, 5)
    elif "add" in c:
        when, act = c["add"]
        R.add_action(p, page, next(i for i, s in enumerate(R.strips(p, page)) if s.when == when), act)
    elif c.get("star", True):               # Level 1's is there: the walk
        when, act = c["rule"]
        R.add_rule(p, page, when, [R.make_action(p, act, when)])


def every_fix(p):
    for level in range(LEVELS):
        hinted(level, p)


def _solve(ws):
    """The buttons of a play that finishes the game, each [keys, frames],
    found by watching Moy: a jump where it passes a level's `jumps`, the
    spikes walked onto once, and Level 7's cloud waited for and ridden."""
    out = []

    def tap(*keys):
        if out and out[-1][0] == list(keys):
            out[-1][1] += 1
        else:
            out.append([list(keys), 1])
        step(ws, 1, keys)

    for level, jumps in enumerate(((), (32,), (72,), (24, 56, 88), (), ())):
        todo = list(jumps)
        for _ in range(900):
            if ws.ns["level"] != level:
                break
            if level == 4 and ws.ns["gate_open"] and not todo and moy(ws).x < ox(4) + 40:
                todo = [56]
            if todo and moy(ws).x - ox(level) >= todo[0] and ws.ns["air"] == 0:
                todo.pop(0)
                tap("right", "a")
            else:
                tap("right")
    for _ in range(24):
        tap("right")                                    # to the gap's edge
    while not (cloud(ws).x <= ox(6) + 41 and cloud(ws).way == "right"):
        tap()
    for _ in range(8):
        tap("right")
    while cloud(ws).way == "right":
        tap()
    for _ in range(300):
        if ws.ns["won"]:
            break
        tap("right")
    return out


def test_each_level_waits_for_its_own_hint_s_rule(game):
    """With every hint's rule but one level's, the recorded play stops in that
    level: the hint names the rule that solves it, and nothing else does."""
    run = json.loads(SOLVED.read_text())
    cart = next(c for c in game.carts.all if c.get("title") == TITLE)
    blocks_json = Path(cart["path"]) / "blocks.json"
    shipped = blocks_json.read_text()
    for missing in range(1, LEVELS):
        blocks_json.write_text(shipped)
        game.ns["level"] = 0
        rules(game, lambda p: [hinted(n, p) for n in range(LEVELS)
                               if n != missing and (missing, n) != (1, 2)])     # no jump, no number
        for keys, n in run:
            step(game, n, keys)
        assert (game.ns["level"], game.ns["won"]) == (missing, 0)


def test_all_seven_levels_are_finished_by_one_run_of_buttons(game):
    """With the rule each level's hint asks for added, a recorded play of the arrows and A, from
    Level 1's start to YOU WIN (MOYBYTE_UPDATE_GOLDENS=1 plays and writes it)."""
    rules(game, every_fix)
    if os.environ.get("MOYBYTE_UPDATE_GOLDENS"):
        SOLVED.write_text(json.dumps(_solve(game)) + "\n")
        rules(game, lambda p: None)
        game.ns["level"] = 0
        game.ns["restart"]()
    levels = []
    for keys, n in json.loads(SOLVED.read_text()):
        for _ in range(n):
            step(game, 1, keys)
            if game.ns["level"] not in levels:
                levels.append(game.ns["level"])
    assert levels == [0, 1, 2, 3, 4, 5, 6] and game.ns["won"] == 1
    assert (moy(game).x, moy(game).y) != (ox(6) + START[0], oy(6) + START[1])
