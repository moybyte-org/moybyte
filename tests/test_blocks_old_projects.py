"""Block projects made before the event world was (docs/moy_cart_api.md, "The
event world"). `tests/fixtures/blocks_classic/` holds main.py files as the
compiler of then made them, over actor verbs no cart has now: those of two seed
carts, and of `fish`, a program of the blocks for things (its blocks and scenes
are the .json beside).

Run off the shelf such a cart says what to do; opened in the Editor its code is
made again and it plays."""

import json
import shutil
from pathlib import Path

import pytest

from runtime import host_app
from runtime.editors import blocks
from blocks_helpers import stepper
from ws_helpers import open_cart, things

ROOT = Path(__file__).resolve().parent.parent
OLD = ROOT / "tests" / "fixtures" / "blocks_classic"
WORLD = "moybyte.world"
SEEDS = ("coin_quest", "tap_only_red")
store = host_app.moy_carts


def project(tmp_path, name):
    """The project `name` as its owner has it: a kid's cart, its blocks and the
    code the old compiler made of them."""
    carts = tmp_path / "carts"
    store.ensure_dirs(str(carts))
    old = (OLD / (name + ".py")).read_text()
    if name in SEEDS:
        path = carts / "user.old.moy"
        shutil.copytree(ROOT / "system_carts" / ("moybyte.%s.moy" % name), path)
        man = json.loads((path / "manifest.json").read_text())
        man.pop("extensions")
        man["title"], man["id"] = "Old", "user.old"
        man["moybyte"].pop("system")
        (path / "manifest.json").write_text(json.dumps(man))
        prog = json.loads((path / "blocks.json").read_text())
    else:
        it = json.loads((OLD / (name + ".json")).read_text())
        prog = it["blocks"]
        path = Path(store.create(
            "Old", str(carts), src="", type="game", format="moy-1", fps=30,
            scenes={k: json.dumps(v) for k, v in it["scenes"].items()})["path"])
        (path / "sprites.moygfx").write_text("\n".join(
            "".join("%x" % ((x // 3 + y // 2 + x // 8 + 1) % 16) for x in range(128)) for y in range(256)))
        (path / "map.moymap").write_text("40 30\n" + "\n".join(
            "".join("21" if y in (12, 5) and 1 <= x < 20 else "00" for x in range(40)) for y in range(30)))
        (path / "flags.moyflags").write_text("\n".join(
            "".join("01" if t in (2, 32) else "00" for t in range(r, r + 32)) for r in range(0, 512, 32)))
    prog["made"] = blocks.made_digest(old)
    (path / "blocks.json").write_text(json.dumps(prog))
    (path / "main.py").write_text(old)
    return str(path)


def opened(path):
    ws = host_app.build_workstation(str(Path(path).parent))
    cart = next(c for c in ws.carts.all if c.get("path") == path)
    ws.carts.reload(cart)
    open_cart(ws, "Old")
    assert ws.cart_error is None, ws.cart_error
    return ws


def made_with(path):
    man = json.loads((Path(path) / "manifest.json").read_text())
    return WORLD in man.get("extensions", ()), (Path(path) / "main.py").read_text()


def edited(path):
    """The project at `path`, opened in the Editor."""
    ws = host_app.build_workstation(str(Path(path).parent))
    cart = next(c for c in ws.carts.all if c.get("path") == path)
    ws.launcher.items = [cart]
    ws.launcher.sel = 0
    ws.open_in_editor()
    return ws


@pytest.mark.parametrize("name", SEEDS + ("fish",))
def test_an_old_project_says_what_to_do_and_plays_once_the_editor_opened_it(tmp_path, name):
    path = project(tmp_path, name)
    ws = host_app.build_workstation(str(Path(path).parent))
    open_cart(ws, "Old")
    ws.frame(1 / 30)
    assert "is gone: " in ws.cart_error and "opens in the Editor" in ws.cart_error, ws.cart_error
    assert made_with(path) == (False, (OLD / (name + ".py")).read_text())

    ws = edited(path)
    world, src = made_with(path)
    assert world and src == ws.cart["src"] and blocks.in_world(src) and not ws.cart.get("graduated")
    assert src == blocks.compile_blocks(ws.cart["blocks"])
    ws = opened(path)
    rows = ws.ns["scene"]()
    assert rows and {a.tag for a in rows} <= {a.tag for r in rows for a in things(ws, r.tag)}
    before = bytes(ws.run.canvas._buf)
    stepper(ws, 30)(30, ("right",), (160, 120))
    assert ws.cart_error is None, ws.cart_error
    assert bytes(ws.run.canvas._buf) != before


def test_an_old_project_that_says_nothing_of_its_code_has_it_an_undo_away(tmp_path):
    """Its blocks made the code, or somebody changed it since: it is made again
    so that it plays, and Undo gives what it was."""
    path = project(tmp_path, "coin_quest")
    f = Path(path) / "blocks.json"
    prog = json.loads(f.read_text())
    prog.pop("made")
    f.write_text(json.dumps(prog))
    was = (Path(path) / "main.py").read_text() + "mine = 1\n"
    (Path(path) / "main.py").write_text(was)
    ws = edited(path)
    assert made_with(path) == (True, blocks.compile_blocks(ws.cart["blocks"]))
    assert ws.history.undo() is True
    ws.home.go_home()
    assert made_with(path)[1] == was
    ws = edited(path)
    assert made_with(path)[1] == was and ws.cart["graduated"] is True


def test_a_changed_old_project_is_left_as_it_is(tmp_path):
    """Code changed by hand since the blocks made it is its owner's."""
    path = project(tmp_path, "coin_quest")
    was = (Path(path) / "main.py").read_text() + "mine = 1\n"
    (Path(path) / "main.py").write_text(was)
    ws = edited(path)
    assert made_with(path) == (False, was) and ws.cart.get("graduated")


def test_the_manifest_follows_the_code_over_blocks_saves_undo_and_redo(tmp_path):
    """Blocks with no things, then with some: the save makes it a cart of the
    world, an undo to the code of before takes the extension away again, and
    a redo gives it back. The game runs at each."""
    carts = str(tmp_path / "carts")
    store.ensure_dirs(carts)
    path = store.create("Old", carts, src="", type="game")["path"]
    assert store.save_blocks(store.load(path), blocks.empty_program()) == (store.SAVE_OK, "")
    ws = edited(path)

    def is_world():
        in_ram = WORLD in ws.cart["extensions"]
        assert in_ram == made_with(path)[0] == blocks.in_world(ws.cart["src"])
        assert not ws.cart.get("graduated")
        ws.start()
        ws.frame(1 / 30)
        assert ws.cart_error is None, ws.cart_error
        assert (ws.run.player.world is not None) == in_ram
        return in_ram

    def restyle(comment):
        ws.text.set_menu_view("code")
        ws.screen = "menu"
        ws.editor.set_text(ws.cart["src"] + comment)
        assert ws.saves.save_code() is True
    assert not is_world()
    restyle("# mine\n")
    assert not is_world()
    ws.text.open_blocks()
    ws.frame(1 / 30)                    # the tab left behind commits here
    ws.block_ui.blocks_ed.program["scripts"].append(
        blocks.make_block("on_draw", children=[blocks.make_block("draw_scene")]))
    assert ws.block_ui.save_blocks() is True, ws.block_ui.blk_status
    assert is_world()
    restyle("# mine again\n")
    assert is_world()
    assert ws.history.undo() is True and is_world()         # the remark
    assert ws.history.undo() is True and not is_world()     # the blocks' save
    assert ws.history.redo() is True and is_world()


def test_a_program_with_nothing_in_it_is_no_cart_of_the_world(tmp_path):
    """Blocks that only draw and read buttons compile as they did, with no
    extension; and a cart made for the world leaves it when its things go."""
    carts = str(tmp_path / "carts")
    store.ensure_dirs(carts)
    cart = store.create("Plain", carts, src="", type="game")
    for prog, want in ((blocks.empty_program(), False),
                       ({"scripts": [blocks.make_block("on_draw", children=[
                           blocks.make_block("draw_scene")])]}, True),
                       (blocks.empty_program(), False)):
        assert store.save_blocks(cart, prog) == (store.SAVE_OK, "")
        assert (WORLD in cart["extensions"]) == want
        man = json.loads((Path(cart["path"]) / "manifest.json").read_text())
        assert (WORLD in man.get("extensions", ())) == want
        assert man.get("fps") == (30 if want else man.get("fps"))


def test_things_are_for_a_game(tmp_path):
    carts = str(tmp_path / "carts")
    store.ensure_dirs(carts)
    cart = store.create("Paper", carts, src="cls(1)\n", type="wallpaper")
    prog = {"scripts": [blocks.make_block("on_draw", children=[blocks.make_block("draw_scene")])]}
    assert store.save_blocks(cart, prog) == (store.SAVE_BAD_SYNTAX, "things are for a game")
    assert (Path(cart["path"]) / "main.py").read_text() == "cls(1)\n"


def crowd(n):
    return [dict(tag="coin" if i else "hero", tile=1 + i % 3, x=8 * (i % 40), y=8 * (i // 40), flip=0) for i in range(n)]


CROWD = {"vars": ["n"], "scripts": [
    blocks.make_block("on_draw", children=[blocks.make_block("cls", {"color": "black"}), blocks.make_block("draw_scene")])],
    "objects": [{"tag": "coin", "scripts": [blocks.make_block("on_update", children=[
        blocks.make_block("change_var", {"var": "n", "value": 1}),
        blocks.make_block("if", {"cond": blocks.make_block("actor_touching", {"tag": "hero"})},
                          children=[blocks.make_block("remove_actor")])])]},
        {"tag": "hero", "scripts": [blocks.make_block("on_update", children=[
            blocks.make_block("move_actor_by", {"dx": 1, "dy": 0})])]}]}
def crowded(tmp_path, rows):
    carts = str(tmp_path / "carts")
    store.ensure_dirs(carts)
    path = store.create("Old", carts, src="", type="game", format="moy-1", fps=30,
                        scenes={"main": json.dumps(crowd(rows))})["path"]
    (Path(path) / "blocks.json").write_text(json.dumps(CROWD))
    return path


def holds(path):
    man = json.loads((Path(path) / "manifest.json").read_text())
    return man["moybyte"].get("world", {}).get("actors")


def test_a_project_with_300_things_plays(tmp_path):
    """A world holds 256 things unless its manifest says more: a save says so
    where a scene needs it."""
    path = crowded(tmp_path, 300)
    cart = store.load(path)
    assert store.save_blocks(cart, cart["blocks"]) == (store.SAVE_OK, "")
    assert holds(path) == 300
    ws = opened(path)
    stepper(ws, 30)(60)
    assert ws.cart_error is None and ws.ns["n"] > 10000


def test_a_save_says_how_many_things_the_world_holds(tmp_path):
    """A small scene asks nothing; one that grows, saved in the Scene tab,
    asks more; the scripts' own things have room beside a full scene's; a
    number its owner wrote is never made less; and 1024 is the most."""
    path = crowded(tmp_path, 200)
    cart = store.load(path)
    assert store.save_blocks(cart, cart["blocks"])[0] == store.SAVE_OK and holds(path) is None
    store.save_scene(cart, "big", json.dumps(crowd(280)))
    assert holds(path) == 280
    prog = dict(CROWD, scripts=CROWD["scripts"] + [blocks.make_block("on_start", children=[
        blocks.make_block("add_actor", {"tag": "coin", "tile": 2, "x": 4, "y": 200})])])
    assert store.save_blocks(cart, prog)[0] == store.SAVE_OK and holds(path) == 280 + 128
    store.save_scene(cart, "big", "[]")
    assert store.save_blocks(cart, CROWD)[0] == store.SAVE_OK and holds(path) == 408
    store.save_scene(cart, "big", json.dumps(crowd(1100)))
    assert holds(path) == 1024


def test_a_level_past_what_the_game_holds_says_what_to_do(tmp_path):
    for rows, blocks_saved, why in (
            (1100, True, "this level has more than 1024 things: take some out"),
            (300, False, 'this level has more than 256 things: take some out, or let the game hold more '
                         '("world": {"actors": 1024} in its manifest)')):
        path = crowded(tmp_path / str(rows), rows)
        cart = store.load(path)
        assert store.save_blocks(cart, cart["blocks"])[0] == store.SAVE_OK
        if not blocks_saved:                            # a cart written by hand
            man = json.loads((Path(path) / "manifest.json").read_text())
            del man["moybyte"]["world"]
            (Path(path) / "manifest.json").write_text(json.dumps(man))
        ws = host_app.build_workstation(str(Path(path).parent))
        open_cart(ws, "Old")
        assert ws.cart_error.endswith(why), ws.cart_error


def jump(tmp_path, **man):
    """A child's copy of Moy's Jump with its compiled copy beside its code, as
    a console leaves it: the load holds no source of it."""
    from tools.mpy_cart import trailer
    path = tmp_path / "carts" / "user.jump.moy"
    store.ensure_dirs(str(tmp_path / "carts"))
    shutil.copytree(ROOT / "system_carts" / "moybyte.moys_jump.moy", path)
    got = json.loads((path / "manifest.json").read_text())
    got.update({"title": "Jump", "id": "user.jump"}, **man)
    got["moybyte"].pop("system", None)
    (path / "manifest.json").write_text(json.dumps(got))
    (path / "main.mpy").write_bytes(b"M\x06\x00\x1f" + trailer((path / "main.py").read_bytes()))
    assert store.load(str(path))["src"] is None
    return path


def plays(ws):
    ws.start()
    ws.frame(1 / 30)
    assert ws.cart_error is None, ws.cart_error
    assert ws.run.player.world is not None


def test_a_saved_scene_leaves_the_world_of_a_game_whose_code_is_not_in_memory(tmp_path):
    """The code is read for what it needs; an empty text would say no world,
    and every start after it ends in "name 'world' isn't defined"."""
    path = jump(tmp_path)
    ws = edited(str(path))
    p = ws.run.project
    p.cart["src"] = None
    assert p.commit_scene("level1", (path / "scenes" / "level1.moyscene").read_text())
    p.follow_world()
    assert made_with(str(path))[0] and WORLD in ws.cart["extensions"]
    assert store.world_of(str(path))["view"] == "side"
    plays(ws)
    cart = store.load(str(path))        # and with no workspace over it
    store.save_scene(cart, "level1", (path / "scenes" / "level1.moyscene").read_text())
    assert made_with(str(path))[0] and WORLD in cart["extensions"]


def test_code_that_cannot_be_read_changes_nothing_in_the_manifest(tmp_path):
    path = jump(tmp_path)
    cart = store.load(str(path))
    (path / "main.py").unlink()
    was = (path / "manifest.json").read_text()
    store.follow_blocks(cart)
    store.follow_blocks(cart, "")
    assert (path / "manifest.json").read_text() == was and WORLD in cart["extensions"]


def test_a_game_that_lost_its_world_has_it_back_as_it_starts(tmp_path):
    path = jump(tmp_path)
    man = json.loads((path / "manifest.json").read_text())
    del man["extensions"], man["moybyte"]["world"]
    (path / "manifest.json").write_text(json.dumps(man))
    ws = edited(str(path))
    plays(ws)
    assert made_with(str(path))[0]
    assert store.world_of(str(path))["view"] == "side"


def test_hand_written_code_keeps_its_world_as_a_scene_is_saved(tmp_path):
    path = jump(tmp_path)
    cart = store.load(str(path))
    store.set_graduated(cart, True)
    (path / "main.py").write_text("def _draw():\n    world.step()\n")
    was = store.world_of(str(path))
    store.save_scene(cart, "level1", (path / "scenes" / "level1.moyscene").read_text())
    assert made_with(str(path))[0] and WORLD in cart["extensions"]
    assert store.world_of(str(path)) == was
