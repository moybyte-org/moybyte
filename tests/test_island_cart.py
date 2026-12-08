"""Moybyte Island as a live-drawn Lua cart (tools/island_cart.py): a few frames
of every shot that lowers, converted from the viewer (tools/island_convert.py),
built into the cart, and played by the host's Player on the boards' Lua.

  * every frame the cart draws is the converter's replay of that frame, pixel
    for pixel, from its first shot through its cuts and back round the loop;
  * a shot holding an op the cart's verbs cannot draw (Shot 01's bake inserts)
    is left out, and the build says which op; the glass's shots (an accepted
    overlay, their characters carried mirrored and keyed) and the drain
    (images through a colour table) are played;
  * a circle outline wider than RING draws as lines whose pixels are the
    film's circle's, never libmoy's circb, which is another circle;
  * main.lua is the generic player with the build's tables filled in: the
    shots' draw lists are film.bin's, read a shot at a time.
"""

import collections
import os
import shutil

import pytest

from test_island_convert import _node
from tools import island_cart, island_convert

# A few frames of each shot the cart plays (the glass's shots with their mirrored, keyed characters, Shot 05
# shaken and at rest, the drain through its table), and Shot 01, which it leaves out.
PICK = {"shot01": [10], "shot02": [5, 30], "shot03": [20], "shot04": [30], "shot05": [20, 30, 31],
        "shot06": [0, 10, 40], "shot07": [0, 6], "shot10": [2, 30], "shot11": [10, 25], "shot12": [10, 30],
        "shot13": [10, 19, 25, 50, 70], "shot14": [5, 20, 40], "shot15": [10, 40], "shot16": [0, 2, 20]}
PLAYS = ("shot02", "shot03", "shot04", "shot05", "shot06", "shot07", "shot10", "shot11", "shot12", "shot13",
         "shot14", "shot15", "shot16")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """(the scene folder, the cart folder, the build's report)."""
    _node()
    scene = str(tmp_path_factory.mktemp("island_scene"))
    island_convert.write(island_convert.trace(tuple(PICK), PICK), scene)
    cart = os.path.join(str(tmp_path_factory.mktemp("island_cart")), "island_live.moy")
    return scene, cart, island_cart.build(scene, cart)


def test_the_shots_that_lower_are_played_and_the_rest_left_out_saying_why(built):
    _scene, cart, info = built
    assert tuple(info["included"]) == PLAYS
    assert list(info["left_out"]) == ["shot01"] and "insert" in info["left_out"]["shot01"]
    assert len(info["atlases"]) < 256
    assert sorted(os.listdir(os.path.join(cart, "images"))) == ["%s.moyimg" % n for n, _w, _h in info["atlases"]]


def test_main_lua_is_the_generic_player_with_the_tables_filled_in(built):
    _scene, cart, info = built
    with open(os.path.join(cart, "main.lua"), encoding="utf-8") as f:
        lua = f.read()
    head, body = island_cart.PLAYER.split("@SHOTS@\n}\n")
    assert lua.endswith(body)
    assert all('{"%s", ' % s in lua for s in PLAYS)
    assert os.path.getsize(os.path.join(cart, "film.bin")) == info["bytes"]["film.bin"]


def test_a_wide_circle_outline_is_lines_drawing_the_film_s_circle():
    o = {"op": "circle", "s": 0, "cx": 150, "cy": 100, "r": 90, "c": 7, "fill": 0, "clip": [0, 0, 320, 200]}
    want = {(x, y) for x, y in island_convert._circle(150, 100, 90) if 0 <= x < 320 and 0 <= y < 200}
    got = set()
    for a, b in island_cart._arcs(o, (320, 240)):
        got |= set(island_convert._line(*a, *b))
    assert {(x, y) for x, y in got if 0 <= x < 320 and 0 <= y < 200} == want
    assert len(island_cart._arcs(o, (320, 240))) < len(island_cart._ring(o, (320, 240)))


def test_the_cart_draws_the_replay_s_every_frame(built, tmp_path):
    from runtime import lua_binding
    if not lua_binding.HostLuaRun.available():
        pytest.skip("host lua binding not built (needs a C compiler)")
    from ws_helpers import select_on_home
    from runtime import host_app
    from runtime.host_canvas import indices_of
    scene, cart, _info = built
    rp = island_convert.Replay(scene)
    film = []                                   # (shot, its pixels) per film frame, in the cart's order
    for shot in rp.doc["shots"]:
        if shot["id"] in PLAYS:
            rp.start()
            for entry in shot["frames"]:
                for o in entry["ops"]:
                    rp.op(o)
                film += [(shot["id"], bytes(rp.surf[0]))] * entry["hold"]
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    shutil.copytree(cart, os.path.join(carts, os.path.basename(cart)))
    ws = host_app.build_workstation(carts)
    assert select_on_home(ws, island_cart.TITLE) is not None
    ws.open()
    pl = ws.run.player
    assert pl.cart_error is None, pl.cart_error
    ticks = len(film) * island_cart.RATE // rp.doc["fps"] + 8        # round the loop and into it again
    fps, rate = rp.doc["fps"], island_cart.RATE
    seen, wrong, k, g = collections.Counter(), collections.Counter(), [0], [0]
    play = pl.play

    def tick(n, dt, draw):
        play(n, dt, draw)
        for _ in range(n):                      # the cart's clock: G ticks into the loop, back to 0 past its end
            k[0] += 1
            g[0] += 1
            if g[0] * fps // rate >= len(film):
                g[0] = 0
        if n and draw:
            sid, want = film[g[0] * fps // rate]
            seen[sid] += 1
            wrong[sid] += bytes(indices_of(ws.run.canvas)) != want
    pl.play = tick
    for _ in range(2 * ticks):
        if k[0] >= ticks:
            break
        ws.input.begin_frame()
        ws.frame(1 / island_cart.RATE)
        assert pl.cart_error is None, pl.cart_error
    assert k[0] >= ticks
    assert set(seen) == set(PLAYS) and not +wrong, dict(wrong)
