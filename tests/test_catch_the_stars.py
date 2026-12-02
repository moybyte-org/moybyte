"""Catch the Stars, Editor Junior's second starter
(docs/junior_learning_2026-12.md §3.14): Moy walks the ground with no pull
(always -> fall 0), and what falls is caught for a point or missed for a
heart. Three one-screen levels, the first whole and each after it missing
one rule; a level ends when nothing is left to catch. Its blocks.json is the
source of truth and compiles to the shipped main.py. It runs through the
real console: each level as shipped, and as fixed."""

import json
import shutil
from pathlib import Path

import pytest

from runtime.editors import blocks
from runtime import junior_rules as R
from ws_helpers import build_ws, open_cart

ROOT = Path(__file__).resolve().parent.parent
CART = ROOT / "system_carts" / "moybyte.catch_the_stars.moy"
TITLE = "Catch the Stars"
FALLING = ("star", "moon", "comet")


def _program():
    return json.loads((CART / "blocks.json").read_text())


def _manifest():
    return json.loads((CART / "manifest.json").read_text())


def test_blocks_compile_to_the_shipped_main():
    src = (CART / "main.py").read_text()
    assert blocks.compile_blocks(_program()) == src
    assert blocks.is_block_authored_source(src)


def test_its_rules_are_junior_s_tiles_and_each_level_lacks_one():
    prog = _program()
    assert R.unreadable(prog) is None

    def page(tag):
        return [(s.when, [R.action_of(prog, a) for a in s.acts]) for s in R.strips(prog, tag)]

    assert page("moy") == [("held:lr", ["walk"]), ("always", ["fall"])]
    assert page("star") == [("bump:moy", ["plus:score", "gone"]),
                            ("ground", ["minus:hearts", "home"]), ("always", ["move:down"])]
    assert page("moon") == [("bump:moy", ["plus:score", "gone"]),         # Level 2: no fall
                            ("ground", ["minus:hearts", "home"])]
    assert page("comet") == [("bump:moy", ["plus:score"]),                # Level 3: never goes
                             ("ground", ["minus:hearts", "home"]), ("always", ["move:down"])]
    assert page(R.LEVEL) == [("start", ["music"]), ("reach:hearts", ["plus:hearts", "again"])]
    assert [(b["p"]["var"], b["p"]["show"], b["p"]["start"]) for b in R.counters(prog)] == [
        ("score", R.NUMBER, 0), ("hearts", R.EACH, 3)]
    j = _manifest()["moybyte"]["junior"]
    assert (j["hero"], j["goal"]) == ("moy", "score")
    assert [c["page"] for c in j["challenges"]] == ["moy", "moon", "comet"]
    assert j["challenges"][0]["star"] is False


# -- the cart on the console -------------------------------------------------

def stock(tmp_path):
    """The cart in a fresh store: an official cart no store is seeded with
    (`"seed": false`), which a console gets from its release's index."""
    (tmp_path / "carts").mkdir(parents=True, exist_ok=True)
    shutil.copytree(str(CART), str(tmp_path / "carts" / CART.name))


def test_it_is_published_and_seeded_nowhere():
    m = _manifest()["moybyte"]
    assert m["seed"] is False and m["system"] is True and m["editor"] == "junior"


@pytest.fixture
def game(tmp_path):
    stock(tmp_path)
    ws = build_ws(tmp_path)
    open_cart(ws, TITLE)
    assert ws.cart_error is None, ws.cart_error
    step(ws, 2)
    return ws


def step(ws, n=1, keys=()):
    for _ in range(n):
        for k in ("left", "right", "up", "down", "a", "b"):
            ws.input.set_held(k, k in keys)
        ws.input.begin_frame()
        ws.frame(1 / 60)
        assert ws.cart_error is None, ws.cart_error


def moy(ws):
    return ws.ns["actors"]("moy")[0]


def falling(ws):
    return [a for t in FALLING for a in ws.ns["actors"](t)]


def catch(ws, n=1800):
    """Moy steered under the lowest falling thing until the level changes
    or the game is won; whether it did."""
    level = ws.ns["level"]
    for _ in range(n):
        things = falling(ws)
        keys = ()
        if things:
            x = max(things, key=lambda a: a.y).x - moy(ws).x
            keys = ("left",) if x < -1 else ("right",) if x > 1 else ()
        step(ws, 1, keys)
        if ws.ns["level"] != level or ws.ns["won"]:
            return True
    return False


def rules(ws, fn):
    """The cart's program changed by `fn(prog)` in its copy on the
    console, and the game run again on the level it was playing."""
    level = ws.ns["level"]
    cart = next(c for c in ws.carts.all if c.get("title") == TITLE)
    path = Path(cart["path"])
    prog = json.loads((path / "blocks.json").read_text())
    fn(prog)
    (path / "blocks.json").write_text(json.dumps(prog))
    (path / "main.py").write_text(blocks.compile_blocks(prog))
    ws.carts.reload(cart)
    open_cart(ws, TITLE)
    ws.ns["cfg"] = lambda k, d=None: level if k == "level" else d
    step(ws, 2)
    assert ws.ns["level"] == level


def test_level_one_is_whole_catch_the_three_stars(game):
    assert (moy(game).y, len(game.ns["actors"]("star"))) == (96, 3)
    assert game.ns["hearts"] == 3 and game.ns["score"] == 0
    assert catch(game)
    assert game.ns["level"] == 1 and game.ns["score"] == 3


def test_moy_stays_on_the_ground_and_walls_keep_it_on_the_screen(game):
    step(game, 90, ("left",))
    assert moy(game).y == 96 and 0 < moy(game).x < 16
    step(game, 150, ("right",))
    assert moy(game).y == 96 and 136 < moy(game).x < 152 and game.ns["level"] == 0


def test_a_missed_star_costs_a_heart_and_comes_back_and_no_hearts_start_it_again(game):
    star = max(game.ns["actors"]("star"), key=lambda a: a.y)
    home = (star.x, star.y)
    away = ("left",) if star.x > 80 else ("right",)
    for _ in range(300):
        step(game, 1, away)
        if game.ns["hearts"] < 3:
            break
    assert game.ns["hearts"] == 2 and star.x == home[0] and abs(star.y - home[1]) <= 2   # back up
    game.ns["hearts"] = 1
    before = moy(game)
    step(game, 400)
    assert game.ns["hearts"] == 3 and moy(game) is not before      # the level again
    assert len(game.ns["actors"]("star")) == 3


def test_level_two_wants_the_moon_to_fall(game):
    assert catch(game)
    assert not catch(game, 900)                       # the stars caught, the moon hangs
    assert [a.y for a in game.ns["actors"]("moon")] == [8]

    def moon_falls(prog):
        o = next(o for o in prog["objects"] if o["tag"] == "moon")
        upd = next(s for s in o["scripts"] if s["t"] == "on_update")["c"]
        upd.append({"t": "always", "p": {}, "c": [{"t": "actor_move",
                                                   "p": {"dir": "down", "n": 1}}]})
    rules(game, moon_falls)
    assert catch(game) and game.ns["level"] == 2


def test_level_three_wants_the_comet_to_go(game):
    game.ns["level"] = 2
    game.ns["restart"]()
    step(game)
    assert not catch(game, 900) and game.ns["score"] >= 2   # caught, again and again

    def comet_goes(prog):
        o = next(o for o in prog["objects"] if o["tag"] == "comet")
        upd = next(s for s in o["scripts"] if s["t"] == "on_update")["c"]
        upd[0]["c"].append({"t": "remove_actor", "p": {}})
    rules(game, comet_goes)
    assert catch(game) and game.ns["won"] == 1
