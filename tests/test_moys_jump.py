"""Moy's Jump, the Editor Junior starter (#86 step 2.5): a three-level
platformer starring Moy, made entirely of blocks.

Its blocks.json is the source of truth and compiles to the shipped main.py.
Its rules keep the shape Junior's Rules can show (a trigger and its actions,
an `if` in a thing's update, actions in the level's start), and the rest is
the cart's own custom blocks. It runs through the real console: walking,
jumping, coins, spikes, the flag and every level to the end."""

import json
from pathlib import Path

import pytest

from runtime.editors import blocks
from ws_helpers import build_ws, open_cart

ROOT = Path(__file__).resolve().parent.parent
CART = ROOT / "system_carts" / "moybyte.moys_jump.moy"
TITLE = "Moy's Jump"
LEVEL_W = 160                                   # a level is 20 cells of 8 px
START = (8, 96)                                 # where Moy stands in the scene


def _program():
    return json.loads((CART / "blocks.json").read_text())


def _hat(scripts, kind):
    return next(h for h in scripts if h["t"] == kind)


def _object(prog, tag):
    return next(o for o in prog["objects"] if o["tag"] == tag)


# -- the cart as files -------------------------------------------------------

def test_blocks_compile_to_the_shipped_main():
    src = (CART / "main.py").read_text()
    assert blocks.compile_blocks(_program()) == src
    assert blocks.is_block_authored_source(src)
    compile(src, "main.py", "exec")
    for banned in ("f'", 'f"', "eval(", "exec(", "getattr(", "open(", "import "):
        assert banned not in src, banned


def test_manifest_names_junior_and_the_small_canvas():
    man = json.loads((CART / "manifest.json").read_text())
    assert man["moybyte"]["editor"] == "junior"
    assert man["canvas"] == "160x120" and man["fps"] == 60
    assert man["moybyte"]["type"] == "game" and man["genre"] == "platformer"


def test_the_rules_have_the_shapes_junior_shows():
    """Moy's update is its two rules, each an `if` over one trigger, then
    "always → fall 5" (gravity, docs/junior_learning_2026-12.md §2.3) and
    the one call to its body; each thing Moy bumps holds its own bump rule
    (§2.2); the level's start turns the music on."""
    prog = _program()
    moy = _hat(_object(prog, "moy")["scripts"], "on_update")["c"]
    triggers = [r["p"]["cond"] for r in moy[:2]]
    assert all(r["t"] == "if" for r in moy[:2])
    assert moy[2] == {"t": "always", "p": {}, "c": [
        {"t": "call", "p": {"name": "fall", "args": [5]}}]}
    assert moy[3] == {"t": "call", "p": {"name": "body", "args": []}}
    assert triggers[0]["t"] == "op_or"                          # <- -> held
    assert [triggers[0]["p"][k]["t"] for k in "ab"] == ["btn", "btn"]
    assert triggers[1] == {"t": "btnp", "p": {"dir": "up"}}     # up pressed
    assert [a["p"]["name"] for a in moy[0]["c"]] == ["walk"]
    assert moy[1]["c"] == [{"t": "call", "p": {"name": "jump", "args": [3]}}]
    for tag, acts in (("coin", ["change_var", "sfx", "remove_actor"]), ("flag", ["call"]),
                      ("spikes", ["sfx", "call"])):
        rules = _hat(_object(prog, tag)["scripts"], "on_update")["c"]
        assert len(rules) == 1 and rules[0]["p"]["cond"] == {
            "t": "actor_bumps", "p": {"tag": "moy"}}
        assert [a["t"] for a in rules[0]["c"]] == acts
    start = _hat(prog["scripts"], "on_start")["c"]
    assert start == [{"t": "music", "p": {"n": 0}}]


def test_three_levels_side_by_side_on_the_one_map():
    """Level n is the map's nth 20-column region and the scene `level<n+1>`,
    whose actors stand in that region: its own Moy (where it starts), its
    flag, its coins and spikes."""
    head, *rows = (CART / "map.moymap").read_text().split("\n")
    w, h = map(int, head.split())
    assert (w, h) == (60, 15) and len(rows) == 15
    man = json.loads((CART / "manifest.json").read_text())
    assert man["moybyte"]["assets"]["scenes"] == ["level1", "level2", "level3"]
    for level in range(3):
        scene = json.loads((CART / "scenes" / ("level%d.moyscene" % (level + 1))).read_text())
        assert all(level * LEVEL_W <= a["x"] < (level + 1) * LEVEL_W for a in scene), level
        assert [a for a in scene if a["tag"] == "moy"] == [
            {"tag": "moy", "tile": 1, "x": level * LEVEL_W + START[0], "y": START[1],
             "flip": 0}]
        tags = [a["tag"] for a in scene]
        assert tags.count("flag") == 1, level
        assert tags.count("coin") >= 3 and tags.count("spikes") >= 1, level
        # Moy's start is on the ground in every level
        cx, cy = level * 20 + START[0] // 8, START[1] // 8 + 1
        assert rows[cy][cx * 2:cx * 2 + 2] != "00", level


def test_the_last_level_is_the_last_scene_not_a_number():
    """next_level goes on while a scene `level<n+2>` has actors, so a level
    added as a scene is reachable; the cart starts on the level its
    `setting` names (Editor Junior's frame) and restarts it with
    `go to scene`."""
    src = (CART / "main.py").read_text()
    assert "level < 2" not in src
    assert 'len(scene((str("level") + str((level + 2))))) > 0' in src
    assert 'level = cfg("level", 0)' in src
    assert 'load_scene((str("level") + str((level + 1))))' in src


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
    chords = bank["sfx"][4]["steps"]
    assert len(chords) == 32
    assert chords[0][0] == 60 and chords[0][4:] == [4, 7]           # C E G at once
    assert max(s[2] for s in chords) <= 3                           # quiet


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


def place(ws, x, y, air=0):
    ws.ns["px"], ws.ns["py"], ws.ns["vy"], ws.ns["air"] = x, y, 0, air


def moy(ws):
    return ws.ns["actors"]("moy")[0]


def test_the_level_start_turns_the_music_on(game):
    played = []
    game.ns["music"] = lambda n, *a: played.append(n)
    game.ns["_init"]()
    assert played == [0]


def test_moy_stands_walks_and_faces_the_way_it_walks(game):
    assert (moy(game).x, moy(game).y) == START and moy(game).tile == 1
    step(game, 20, ("right",))
    assert game.ns["px"] == START[0] + 20 and game.ns["py"] == START[1]
    assert moy(game).tile in (2, 3)                        # a walking costume
    step(game, 5, ("left",))
    assert game.ns["px"] == START[0] + 15
    assert moy(game).flags["dir"] == 270                   # drawn mirrored
    step(game, 1)
    assert moy(game).tile == 1


def test_up_jumps_and_lands_back_on_the_ground(game):
    step(game, 1, ("up",))
    assert game.sounds == [1]
    top = START[1]
    for _ in range(60):
        step(game)
        top = min(top, game.ns["py"])
    assert START[1] - 30 <= top <= START[1] - 24           # "jump 3": three tiles
    assert game.ns["py"] == START[1] and game.ns["air"] == 0
    step(game, 1, ("up",))                                 # and again
    assert game.ns["py"] < START[1]


def test_bricks_are_a_wall_and_a_floor(game):
    place(game, 103, 80)                                   # beside level 1's bricks
    step(game, 6, ("right",))
    assert game.ns["px"] == 105                            # stopped at their side
    place(game, 116, 60)                                   # above them
    step(game, 20)
    assert game.ns["py"] == 72 and game.ns["air"] == 0     # standing on them


def test_coyote_time_and_an_early_press_both_jump(game):
    place(game, 128, 72)                                   # on level 1's bricks
    step(game, 9, ("right",))                              # off their right end
    assert game.ns["py"] > 72 and game.ns["vy"] > 0
    step(game, 1, ("up",))                                 # late, but in time
    assert game.ns["vy"] < 0
    step(game)                                             # up let go
    place(game, 40, 90, air=20)                            # falling, just above ground
    step(game, 1, ("up",))                                 # too early to jump
    assert game.ns["vy"] >= 0
    step(game, 7)
    assert game.ns["vy"] < 0                               # it jumps on landing


def test_touching_a_coin_scores_and_it_vanishes(game):
    coins = len(game.ns["actors"]("coin"))
    step(game, 30, ("right",))                             # the first coin is on the way
    assert game.ns["score"] == 1
    assert len(game.ns["actors"]("coin")) == coins - 1
    assert 0 in game.sounds


def test_spikes_send_moy_back_to_the_start(game):
    place(game, 60, 96)
    assert until(game, lambda ws: 2 in ws.sounds, ("right",))
    assert game.ns["px"] - START[0] <= 1 and game.ns["py"] == START[1]


def test_a_restart_brings_the_levels_coins_back(game):
    coins = len(game.ns["actors"]("coin"))
    step(game, 30, ("right",))
    assert len(game.ns["actors"]("coin")) == coins - 1
    place(game, 60, 96)
    assert until(game, lambda ws: 2 in ws.sounds, ("right",))
    assert len(game.ns["actors"]("coin")) == coins and game.ns["score"] == 1


def test_the_flag_loads_level_two(game):
    place(game, 136, 96)
    assert until(game, lambda ws: ws.ns["level"] == 1, ("right",))
    assert 3 in game.sounds
    assert game.ns["px"] - (LEVEL_W + START[0]) <= 1 and game.ns["py"] == START[1]
    step(game, 30, ("right",))
    assert game.ns["level"] == 1 and game.ns["px"] > LEVEL_W + START[0]


def test_the_level_has_a_ceiling(game):
    game.ns["jh"] = 30                                     # a jump far past the top
    game.ns["jbuf"] = 8
    assert until(game, lambda ws: ws.ns["py"] == 0)
    step(game)
    assert game.ns["py"] == 0 or game.ns["vy"] >= 0        # stopped there, then falls
    assert until(game, lambda ws: ws.ns["py"] == START[1] and ws.ns["air"] == 0, n=120)


def test_a_hero_buried_in_ground_starts_on_top_of_it(game):
    ns = game.ns
    ground = ns["mget"](1, 13)                             # the grass under Moy's start
    assert ns["fget"](ground, 0)
    ns["mset"](1, 12, ground)                              # Moy's start cell made Ground,
    ns["mset"](1, 11, ground)                              # and the one above it
    ns["restart"]()
    assert (ns["px"], ns["py"]) == (START[0], START[1] - 16)   # the first free cell above
    for row in range(13):
        ns["mset"](1, row, ground)                         # the column solid to the top
    ns["restart"]()
    assert ns["py"] == 0


def test_falling_into_a_pit_restarts_the_level(game):
    game.ns["level"] = 1
    place(game, LEVEL_W + 64, 96)                          # over level 2's pit
    step(game, 30)
    assert game.ns["px"] == LEVEL_W + START[0] and game.ns["py"] == START[1]
    assert 2 in game.sounds


def test_every_level_can_be_finished(game):
    """Holding right and jumping at a few places wins the game."""
    jumps = {0: [60], 1: [50, 98], 2: [10, 60, 100]}
    for level in range(3):
        assert game.ns["level"] == level
        todo = list(jumps[level])
        for _ in range(600):
            keys = ["right"]
            if todo and game.ns["px"] - level * LEVEL_W >= todo[0] and game.ns["air"] == 0:
                keys.append("up")
                todo.pop(0)
            step(game, 1, keys)
            if game.ns["level"] != level or game.ns["won"]:
                break
    assert game.ns["won"] == 1 and game.ns["score"] >= 6
