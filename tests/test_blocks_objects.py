"""Per-object scripts (#85/#93, Phase 2): each scene object/tag has its OWN block
scripts, compiled to a function `for star in world.each("star")` calls with each
live actor, or, for a key or a message, one the event world calls (`@on`).

Covers the compiler (emission, auto draw_scene, byte-identical when absent,
round-trip/graduation, prune) and the BlockEditor per-target root.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

from runtime import blocks as B                      # noqa: E402
from runtime import widgets                          # noqa: E402
from runtime.editors_block import BlockEditor        # noqa: E402
from blocks_helpers import blocks_run                # noqa: E402
from ws_helpers import things                        # noqa: E402

mb = B.make_block


def _prog_with_objects():
    return {
        "vars": ["score"],
        "scripts": [mb("on_start"), mb("on_update"),
                    mb("on_draw", children=[mb("cls", {"c": 0})])],
        "objects": [
            {"tag": "player", "scripts": [
                mb("on_start", children=[mb("set_var", {"var": "score", "value": 0})]),
                mb("on_update", children=[mb("move_actor_by", {"dx": 2, "dy": 0})]),
                mb("on_draw")]},
            {"tag": "coin", "scripts": [
                mb("on_update", children=[mb("remove_actor")])]},
        ],
    }


# -- compiler -----------------------------------------------------------------

def test_object_scripts_emit_actor_loops():
    src = B.compile_blocks(_prog_with_objects())
    # each script is a function of its own, which its lifecycle function
    # calls for each actor of the tag
    assert 'for player in world.each("player"):' in src
    assert "        update_player(player)" in src
    assert 'for coin in world.each("coin"):' in src
    assert "def update_player(player):\n    player.x += 2" in src
    assert "def update_coin(coin):\n    remove_actor(coin)" in src


def test_object_var_assignment_hoists_global():
    src = B.compile_blocks(_prog_with_objects())
    # `score = 0` in the player's start script -> its function declares it global.
    init = src.split("def _init():", 1)[1].split("def ", 1)[0]
    assert 'for player in world.each("player"):' in init
    assert "start_player(player)" in init
    start = src.split("def start_player(player):", 1)[1].split("def ", 1)[0]
    assert "global score" in start


def test_an_object_script_stays_in_its_loop_where_stop_or_break_would_leave_it():
    """`stop` leaves the lifecycle function and `break out of loop` the actor
    loop, which a script's own function would not: such a program keeps
    every object script in its loop."""
    for stopper in ("stop", "break_loop"):
        prog = _prog_with_objects()
        prog["objects"][1]["scripts"][0]["c"].append(mb(stopper))
        src = B.compile_blocks(prog)
        assert "def update_coin" not in src, stopper
        assert ('for coin in world.each("coin"):\n        remove_actor(coin)\n        '
                + ("return" if stopper == "stop" else "break")) in src, stopper


def test_auto_draw_scene_when_objects_present_and_not_manual():
    src = B.compile_blocks(_prog_with_objects())
    assert "draw_scene()" in src
    # ...but never doubled when the kid already added a draw scene block.
    prog = _prog_with_objects()
    prog["scripts"][2]["c"].append(mb("draw_scene"))
    src2 = B.compile_blocks(prog)
    assert src2.count("draw_scene()") == 1


def test_no_objects_is_byte_identical():
    base = {"vars": [], "scripts": [mb("on_start"), mb("on_update"), mb("on_draw")]}
    with_empty = dict(base); with_empty["objects"] = []
    assert B.compile_blocks(base) == B.compile_blocks(with_empty)
    # and a legacy program (no "objects" key at all) is unaffected.
    legacy = {"scripts": [mb("on_update", children=[mb("cls", {"c": 0})])]}
    assert "world" not in B.compile_blocks(legacy) and "load_scene" not in B.compile_blocks(legacy)
    assert "draw_scene()" not in B.compile_blocks(legacy)


def test_object_program_round_trips_for_graduation():
    prog = _prog_with_objects()
    src = B.compile_blocks(prog)
    assert B.source_roundtrips(prog, src)          # cosmetic-identical -> stays blocks


def test_blank_and_duplicate_tags_are_dropped():
    prog = {"scripts": [], "objects": [
        {"tag": "", "scripts": [mb("on_update", children=[mb("remove_actor")])]},
        {"tag": "e", "scripts": [mb("on_update", children=[mb("move_actor_by", {"dx": 1, "dy": 1})])]},
        {"tag": "e", "scripts": [mb("on_update", children=[mb("remove_actor")])]},
    ]}
    objs = B.collect_objects(prog)
    assert [o["tag"] for o in objs] == ["e"]        # blank dropped, dup 'e' first-wins
    src = B.compile_blocks(prog)
    assert src.count('for e in world.each("e"):') == 1


def test_an_objects_scripts_run_for_each_of_its_actors(tmp_path):
    ws, frame = blocks_run(tmp_path, _prog_with_objects(), [
        {"tag": "player", "tile": 1, "x": 10, "y": 10},
        {"tag": "coin", "tile": 2, "x": 50, "y": 50},
        {"tag": "coin", "tile": 2, "x": 60, "y": 60}])
    frame()
    p = things(ws, "player")[0]
    assert (p.x, p.y) == (12, 10)                       # moved by its own script
    assert things(ws, "coin") == []                     # both coins removed themselves


# -- Scratch self-motion / sensing vocabulary (#85/#93) -----------------------

def test_self_motion_blocks_write_the_actors_own_fields():
    prog = {"scripts": [], "objects": [{"tag": "ball", "scripts": [
        mb("on_start", children=[mb("set_my_x", {"x": 100}), mb("set_my_y", {"y": 50})]),
        mb("on_update", children=[
            mb("change_my_x", {"dx": 2}),
            mb("if", {"cond": mb("touching_edge")}, children=[mb("set_my_x", {"x": 0})]),
        ])]}]}
    src = B.compile_blocks(prog)
    assert "def _atedge(" in src                     # emitted only because used
    assert "ball.x = 100" in src and "ball.x += 2" in src
    assert "if _atedge(ball):" in src
    # helpers are gated: an unused one is never emitted
    assert "def _bounce(" not in src and "def _by(" not in src


def test_self_motion_runs_and_the_stage_has_none(tmp_path):
    prog = {"scripts": [
        # the Stage is no thing: its set_my_x does nothing
        mb("on_start", children=[mb("set_my_x", {"x": 999})])],
        "objects": [{"tag": "ball", "scripts": [
            mb("on_start", children=[mb("set_my_x", {"x": 100}), mb("set_my_y", {"y": 20})]),
            mb("on_update", children=[mb("change_my_x", {"dx": 5})])]}]}
    ws, frame = blocks_run(tmp_path, prog, [{"tag": "ball", "tile": 1, "x": 0, "y": 0}])
    frame()
    ball = things(ws, "ball")[0]
    assert (ball.x, ball.y) == (105, 20)              # set to (100,20) then +5 x


# -- motion depth (direction / steps / bounce) --------------------------------

def test_motion_depth_compiles_and_runs(tmp_path):
    prog = {"scripts": [], "objects": [{"tag": "ball", "scripts": [
        mb("on_start", children=[mb("point_dir", {"d": 90})]),
        mb("on_update", children=[mb("move_steps", {"n": 5}), mb("bounce_edge")])]}]}
    src = B.compile_blocks(prog)
    assert "import math" in src                       # move steps needs trig
    assert "_movesteps(ball, 5)" in src and "_bounce(ball)" in src
    ws, frame = blocks_run(tmp_path, prog, [{"tag": "ball", "tile": 1, "x": 100, "y": 100}])
    frame()
    ball = things(ws, "ball")[0]
    assert ball.x == 105 and ball.y == 100           # dir 90 (right) -> +5 x


# -- looks (a cart without the world: the classic draw_scene) --------------------------------

def _rec_api(scene_rows):
    from runtime import host_app, host_canvas, input as inp
    from runtime.moy_image import Image
    host_canvas.install()
    from device_canvas import DeviceCanvas
    calls = []

    class Rec(DeviceCanvas):
        # A real canvas with the draw verbs recorded: draw_scene's dispatch is
        # what is under test, not its pixels. Built over a HostCompositor so it
        # is the same class the console runs, one layer of overrides thick.
        def __init__(self, w, h):
            DeviceCanvas.__init__(self, host_canvas.HostCompositor(w, h))

        def spr_tile(self, sheet, n, x, y, ck, scale, flip):
            calls.append(("spr", n, scale, flip))

        def spr(self, img, x, y, scale=1, flip=0):
            calls.append(("rotspr", getattr(img, "w", 0), getattr(img, "h", 0)))

        def rect(self, *a):
            calls.append(("rect",) + a)

        def rectb(self, *a):
            calls.append(("rectb",) + a)

        def print(self, *a, **k):
            calls.append(("print",) + a)

    class Sheet:
        TILE = 8
        count = 16

        def tile_image(self, n, transparent=-1):
            return Image(8, 8, [n] * 64, transparent)

        def tile_span_image(self, *a):
            return None

    scenes = widgets.Scenes({"main": json.dumps(scene_rows)}, ["main"])
    ns = host_app.make_api(Rec(320, 240), inp.InputState(), {}, sheet=Sheet(),
                           audio=None, scenes=scenes)
    return ns, scenes.world(), calls


def test_looks_flags_honoured_by_draw_scene():
    ns, world, calls = _rec_api([
        {"tag": "a", "tile": 1, "x": 50, "y": 50},
        {"tag": "b", "tile": 2, "x": 80, "y": 80},
        {"tag": "c", "tile": 3, "x": 100, "y": 100}])
    for act in world.actors():
        if act.tag == "b":
            act.flags["hidden"] = True
        if act.tag == "c":
            act.flags["size"] = 200
        if act.tag == "a":
            act.flags["say"] = "hi"
    ns["draw_scene"]()
    sprs = {c[1]: c for c in calls if c[0] == "spr"}   # tile -> ("spr", tile, scale, flip)
    assert 2 not in sprs                             # hidden 'b' not drawn
    assert sprs[3][2] == 2                            # 'c' size 200% -> scale 2
    assert sprs[1][2] == 1                            # 'a' normal -> scale 1
    assert any(c[0] == "print" and c[1] == "hi" for c in calls)   # say bubble


def test_direction_all_around_rotates_the_sprite():
    # Default rotation style is "all around": a directed sprite is drawn ROTATED
    # (an Image blit via canvas.spr), not as a plain sheet tile.
    ns, world, calls = _rec_api([
        {"tag": "P", "tile": 1, "x": 40, "y": 40},
        {"tag": "N", "tile": 2, "x": 60, "y": 60}])
    for a in world.actors():
        if a.tag == "P":
            a.flags["dir"] = 180            # point down -> 90 deg rotation
    ns["draw_scene"]()
    assert any(c[0] == "rotspr" for c in calls)          # P drew rotated
    assert any(c[0] == "spr" and c[1] == 2 for c in calls)   # N (no dir) plain tile


def test_left_right_rotation_style_flips():
    ns, world, calls = _rec_api([
        {"tag": "L", "tile": 1, "x": 10, "y": 10},
        {"tag": "R", "tile": 2, "x": 30, "y": 30}])
    for a in world.actors():
        a.flags["rot"] = "leftright"        # Scratch left-right style
        if a.tag == "L":
            a.flags["dir"] = -90            # point left -> mirror
        if a.tag == "R":
            a.flags["dir"] = 90             # point right
    ns["draw_scene"]()
    flip = {c[1]: c[3] for c in calls if c[0] == "spr"}
    assert flip[1] == 1                     # pointing left -> mirrored
    assert flip[2] == 0                     # pointing right -> not


# -- events (key / broadcast / receive) ---------------------------------------

def test_a_key_hat_is_the_worlds_press(tmp_path):
    prog = {"scripts": [], "objects": [{"tag": "hero", "scripts": [
        mb("on_key", {"key": "left"}, children=[mb("change_my_x", {"dx": -3})])]}]}
    src = B.compile_blocks(prog)
    assert '@on("hero", "press", "left")\ndef press_hero(hero, _player):\n    hero.x -= 3\n' in src
    ws, frame = blocks_run(tmp_path, prog, [{"tag": "hero", "tile": 1, "x": 50, "y": 0}])
    frame()
    frame(4, ("left",))
    assert things(ws, "hero")[0].x == 47              # once a press, not once a frame


def test_a_broadcast_is_heard_in_the_next_frame(tmp_path):
    prog = {"vars": ["at", "n"], "scripts": [
        mb("on_update", children=[
            mb("change_var", {"var": "n", "value": 1}),
            mb("if", {"cond": mb("op_eq", {"a": mb("var", {"var": "n"}), "b": 3})},
               children=[mb("broadcast", {"msg": "win"})])]),
        mb("on_receive", {"msg": "win"}, children=[
            mb("set_var", {"var": "at", "value": mb("var", {"var": "n"})})])],
        "objects": [{"tag": "flag", "scripts": [
            mb("on_receive", {"msg": "win"}, children=[mb("say", {"text": "yay"})])]}]}
    src = B.compile_blocks(prog)
    assert 'send("win")' in src
    assert '@on(stage, "receive", "win")\ndef hear_stage(_stage):' in src
    assert '@on("flag", "receive", "win")\ndef hear_flag(flag):' in src
    ws, frame = blocks_run(tmp_path, prog, [{"tag": "flag", "tile": 1, "x": 0, "y": 0}])
    while ws.ns["n"] < 3:
        frame()
    assert things(ws, "flag")[0].say is None and ws.ns["at"] == 0
    frame()
    assert things(ws, "flag")[0].say == "yay" and ws.ns["at"] == 4


def test_a_hat_that_waits_starts_once_and_goes_on_by_the_frame(tmp_path):
    """A key or a message starts a script that waits; heard again while it
    runs, it goes on, as an update script's does."""
    prog = {"vars": ["n"], "scripts": [], "objects": [{"tag": "hero", "scripts": [
        mb("on_key", {"key": "a"}, children=[
            mb("change_my_x", {"dx": 1}), mb("wait", {"secs": 1}), mb("change_my_x", {"dx": 10})])]}]}
    ws, frame = blocks_run(tmp_path, prog, [{"tag": "hero", "tile": 1, "x": 0, "y": 0}])
    frame()
    frame(1, ("a",))
    assert things(ws, "hero")[0].x == 1
    frame()
    frame(1, ("a",))
    frame(35)
    assert things(ws, "hero")[0].x == 11
    frame(1, ("a",))
    assert things(ws, "hero")[0].x == 12


def test_a_messages_name_is_as_long_as_a_child_types_it(tmp_path):
    """The world's names hold 23 bytes: a longer message has a shorter name in
    the code, one of its own."""
    a, b = "the first of the long messages", "the first of the long messages too"
    prog = {"vars": ["n"], "scripts": [
        mb("on_start", children=[mb("broadcast", {"msg": a})]),
        mb("on_receive", {"msg": a}, children=[mb("change_var", {"var": "n", "value": 1})]),
        mb("on_receive", {"msg": b}, children=[mb("change_var", {"var": "n", "value": 100})])]}
    ws, frame = blocks_run(tmp_path, prog)
    frame(3)
    assert ws.ns["n"] == 1


def test_names_the_world_has_are_still_a_childs_in_an_old_program(tmp_path):
    """`stage`, `on` and `world` name parts of the world: a program that has a
    variable or a block of that name compiles with its own renamed, and a new
    block may not take one."""
    assert B.is_reserved_name("stage") and B.is_reserved_name("spawn")
    prog = {"vars": ["stage"], "lists": ["on"], "scripts": [
        mb("on_start", children=[
            mb("list_add", {"list": "on", "value": 4}),
            {"t": "call", "p": {"name": "send", "args": [3]}}])],
        "procs": [{"t": "proc_def", "p": {"name": "send", "params": ["world"]}, "c": [
            mb("set_var", {"var": "stage", "value": mb("var", {"var": "world"})}),
            mb("change_var", {"var": "stage", "value": mb("list_len", {"list": "on"})})]}],
        "objects": [{"tag": "stage", "scripts": [
            mb("on_update", children=[mb("change_my_x", {"dx": 1})])]}]}
    before = json.dumps(prog)
    ws, frame = blocks_run(tmp_path, prog, [{"tag": "stage", "tile": 1, "x": 0, "y": 0}])
    frame(2)
    assert ws.ns["stage_"] == 4 and things(ws, "stage")[0].x == 2
    assert json.dumps(prog) == before


# -- prune --------------------------------------------------------------------

def test_prune_drops_empty_objects_only():
    prog = {"scripts": [], "objects": [
        {"tag": "used", "scripts": [mb("on_update", children=[mb("remove_actor")])]},
        {"tag": "empty", "scripts": [mb("on_start"), mb("on_update"), mb("on_draw")]},
    ]}
    pruned = B.prune_empty_objects(prog)
    assert [o["tag"] for o in pruned["objects"]] == ["used"]
    # original untouched (the live editor keeps its entries)
    assert len(prog["objects"]) == 2
    # all-empty -> the key is removed entirely (byte-identical output)
    allempty = {"scripts": [], "objects": [{"tag": "x", "scripts": [mb("on_update")]}]}
    assert "objects" not in B.prune_empty_objects(allempty)


# -- BlockEditor per-target root ----------------------------------------------

def test_set_target_materializes_object_and_flattens_its_scripts():
    be = BlockEditor(B)
    be.set_target("enemy")
    assert be.target == "enemy"
    objs = be.program["objects"]
    assert objs[0]["tag"] == "enemy"
    # a sprite carries the standard event hats, incl. "when I'm tapped" (on_tap)
    assert [h["t"] for h in objs[0]["scripts"]] == \
        ["on_start", "on_update", "on_draw", "on_tap"]
    # the outline now flattens the enemy's hats, NOT the Stage scripts
    assert any(r.kind == "block" and r.block.get("t") == "on_update" for r in be.rows)


def test_older_sprite_gains_when_tapped_on_open():
    # a sprite authored before on_tap existed gets it (never losing existing scripts)
    be = BlockEditor(B)
    be.program = {"scripts": [], "objects": [{"tag": "coin", "scripts": [
        mb("on_update", children=[mb("remove_actor")])]}]}
    be.set_target("coin")
    tids = [h["t"] for h in be.program["objects"][0]["scripts"]]
    assert "on_tap" in tids
    assert tids.count("on_update") == 1              # existing script untouched


def test_on_tap_compiles_to_a_per_sprite_tap_guard():
    prog = {"scripts": [], "objects": [{"tag": "coin", "scripts": [
        mb("on_tap", children=[mb("remove_actor")])]}]}
    src = B.compile_blocks(prog)
    assert 'for coin in world.each("coin"):' in src
    assert "if _taphit(coin):" in src and "def _taphit(" in src


def test_a_tap_hits_the_box_a_sprite_is_drawn_in(tmp_path):
    """draw_scene paints an actor 8px times its whole size multiple, and a
    tap anywhere in that box is a tap on it."""
    prog = {"vars": ["n"], "scripts": [], "objects": [{"tag": "coin", "scripts": [
        mb("on_start", children=[mb("set_size", {"n": 100})]),
        mb("on_tap", children=[mb("change_var", {"var": "n", "value": 1})])]}]}
    ws, frame = blocks_run(tmp_path, prog, [{"tag": "coin", "tile": 1, "x": 100, "y": 100}])
    coin = things(ws, "coin")[0]

    def hit(size, x, y):
        coin.size = size
        ws.ns["n"] = 0
        frame(1, tap=(x, y))
        frame()
        return ws.ns["n"]
    assert not hit(100, 120, 120), "a sprite at its own size is 8px"
    assert hit(400, 120, 120) and not hit(400, 132, 120)
    assert hit(50, 104, 104), "a sprite smaller than its own size is drawn at it"


def test_insert_lands_in_the_target_objects_scripts():
    be = BlockEditor(B)
    be.set_target("enemy")
    upd = be.program["objects"][0]["scripts"][1]      # on_update
    upd.setdefault("c", [])
    assert be.aim(upd["c"], 0)
    be.insert_block("move_actor_by", {"dx": 1, "dy": 0})
    assert [b["t"] for b in upd["c"]] == ["move_actor_by"]
    # the Stage program's scripts were NOT touched
    for s in be.program["scripts"]:
        assert not (s.get("c") or [])


def test_stage_switch_shows_global_scripts_and_procs():
    be = BlockEditor(B)
    be.set_target("enemy")
    be.set_target(None)
    assert be.target is None
    tids = [r.block.get("t") for r in be.rows if r.kind == "block"]
    assert "on_start" in tids and "on_update" in tids


def test_variable_rename_rewrites_inside_object_scripts():
    be = BlockEditor(B)
    be.program = _prog_with_objects()
    be.reflow()
    be.rename_var("score", "points")
    # the player on_start's set_var slot was rewritten inside the object entry
    player_start = be.program["objects"][0]["scripts"][0]
    assert player_start["c"][0]["p"]["var"] == "points"
