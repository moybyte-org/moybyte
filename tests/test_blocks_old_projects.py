"""Block projects made before the event world was (docs/moy_cart_api.md, "The
event world"). `tests/fixtures/blocks_classic/` holds main.py files as the
compiler of then made them, over the classic actor verbs: those of the four
seed carts, and of two programs that between them call every helper the blocks
had for things (`fish`, `yard`; their blocks and scenes are the .json beside).

Such a cart runs untouched, and its program saved again in Blocks compiles to
the world with the same play: the same variables, the same things in the same
places and the same picture, frame for frame."""

import json
import random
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
SEEDS = ("coin_quest", "tap_only_red", "moys_jump", "catch_the_stars")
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


def picture(ws):
    cv = ws.run.canvas
    return bytes(cv._buf[:cv.w * 2 * min(cv.h, 180)])       # above the console's toast


def look(ws, names):
    if ws.run.player.world is None:
        rows = ws.ns["actors"]()
    else:
        tags = {r.tag for r in ws.ns["scene"]()} | {"bubble"}
        rows = [a for t in tags for a in things(ws, t)]
    return ({n: ws.ns[n] for n in names},
            sorted((a.tag, a.tile, round(a.x, 1), round(a.y, 1)) for a in rows), picture(ws))


KEYS = ((), ("right",), ("right", "a"), ("left",), ("up",), ("a",), (), ("right", "b"), ("down",))


def played(path, frames=600):
    """What the project at `path` shows each frame of a play of keys and taps."""
    ws = opened(path)
    r = random.Random(7)
    ws.ns["rnd"] = lambda n=1.0: r.random() * n
    names = ws.cart["blocks"].get("vars", [])
    frame = stepper(ws, ws.cart["fps"] or 30)
    keys = random.Random(3)
    held, out = (), []
    for i in range(frames):
        if i % 25 == 0:
            held = keys.choice(KEYS)
        tap = None
        if i % 40 == 39:
            tap = keys.randrange(0, ws.run.canvas.w), keys.randrange(0, ws.run.canvas.h)
        frame(1, held, tap)
        out.append(look(ws, names))
    return out


@pytest.mark.parametrize("name", SEEDS + ("fish", "yard"))
def test_an_old_project_plays_the_same_made_again_for_the_world(tmp_path, name):
    path = project(tmp_path, name)
    was = played(path)
    cart = store.load(path)
    assert WORLD not in cart["extensions"]
    assert store.save_blocks(cart, cart["blocks"]) == (store.SAVE_OK, "")
    assert WORLD in store.load(path)["extensions"]
    now = played(path)
    for i, (a, b) in enumerate(zip(was, now)):
        assert a[0] == b[0], i
        assert a[1] == b[1], i
        assert a[2] == b[2], i
    assert len({repr(a[:2]) for a in was}) > 20, "nothing happened in the play"


def test_the_manifest_follows_the_code_over_blocks_saves_undo_and_redo(tmp_path):
    """An old project opened in the Editor: nothing changes until its blocks are
    saved, which makes it a cart of the world; an undo to code of before takes
    the extension away again, and a redo gives it back. The game runs at each."""
    path = project(tmp_path, "coin_quest")
    ws = host_app.build_workstation(str(Path(path).parent))
    cart = next(c for c in ws.carts.all if c.get("path") == path)
    ws.launcher.items = [cart]
    ws.launcher.sel = 0
    ws.open_in_editor()

    def is_world():
        man = json.loads((Path(path) / "manifest.json").read_text())
        in_ram = WORLD in ws.cart["extensions"]
        assert in_ram == (WORLD in man.get("extensions", ()))
        assert in_ram == blocks.in_world(ws.cart["src"])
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
    assert ws.block_ui.save_blocks() is True, ws.block_ui.blk_status
    assert is_world()
    restyle("# mine again\n")
    assert is_world()
    assert ws.history.undo() is True and not is_world()
    assert ws.history.redo() is True and is_world()
    # and off the shelf, whose entry was read before
    ws.home.go_home()
    open_cart(ws, "Old")
    assert ws.cart_error is None and ws.run.player.world is not None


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
OLD_CROWD = """n = 0

def _update(dt):
    global n
    for coin in actors("coin"):
        n += 1
        if touching(coin, "hero"):
            remove_actor(coin)
    for hero in actors("hero"):
        move_actor(hero, 1, 0)

def _draw():
    cls(col("black"))
    draw_scene()
"""


def crowded(tmp_path, rows):
    carts = str(tmp_path / "carts")
    store.ensure_dirs(carts)
    path = store.create("Old", carts, src=OLD_CROWD, type="game", format="moy-1", fps=30,
                        scenes={"main": json.dumps(crowd(rows))})["path"]
    (Path(path) / "blocks.json").write_text(json.dumps(dict(CROWD, made=blocks.made_digest(OLD_CROWD))))
    return path


def holds(path):
    man = json.loads((Path(path) / "manifest.json").read_text())
    return man["moybyte"].get("world", {}).get("actors")


def test_an_old_project_with_300_things_plays_the_same(tmp_path):
    """The classic verbs drew a scene of any size, a world holds 256 things
    unless its manifest says more: a save says so where a scene needs it."""
    path = crowded(tmp_path, 300)
    was = played(path, 60)
    cart = store.load(path)
    assert store.save_blocks(cart, cart["blocks"]) == (store.SAVE_OK, "")
    assert holds(path) == 300
    now = played(path, 60)
    assert was == now and was[-1][0]["n"] > 10000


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
