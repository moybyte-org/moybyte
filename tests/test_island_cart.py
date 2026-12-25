"""Moybyte Island as a live-drawn Lua cart (tools/island_cart.py): a few frames
of every shot that lowers, converted from the viewer (tools/island_convert.py),
built into the cart, and played by the host's Player on the boards' Lua.

  * every frame the cart draws is the converter's replay of the film frame
    the console's clock has reached, pixel for pixel, from its first shot
    through its cuts and back round the loop, though it paints each draw list
    once, into a layer, and only where the picture changed (the first of a
    shot whole), and its atlases are a stream made ready ahead of the film;
  * a tick held up past whole shots, or round the loop, shows the frame its
    time is in;
  * every sound cue fires once a loop, none skipped;
  * every shot is played: the bake inserts (Shots 01, 08 and 09) as their
    frames' images, the glass's shots (an accepted overlay, their characters
    carried mirrored and keyed) and the drain (images through a colour table);
  * a draw list painted is the ops that show a pixel, each clipped to where it
    shows: an op drawn over whole is not drawn, a keyed frame round the screen
    is drawn as its sides;
  * a circle outline wider than RING draws as lines whose pixels are the
    film's circle's, never libmoy's circb, which is another circle;
  * main.lua is the generic player with the build's tables filled in: the
    shots' draw lists are film.bin's, read and unpacked a list at a time;
  * a copy without its film.bin says so and plays nothing;
  * the official cart (system_carts/moybyte.moybyte_island.moy) is the build
    of the whole film, byte for byte.
"""

import collections
import os
import re
import shutil
import time

import pytest

from test_island_convert import _node
from tools import island_cart, island_convert

# A few film frames (at island_convert.FPS) of each shot (the bake inserts in pictures that follow each other:
# Shot 09's a sample of its rate apart, the glass's shots with their mirrored, keyed characters, Shot 05 shaken
# and at rest, the drain through its table).
PICK = {"shot01": [50, 51, 225, 400], "shot02": [25, 150], "shot03": [100], "shot04": [150],
        "shot05": [100, 150, 155], "shot06": [0, 50, 200], "shot07": [0, 30], "shot08": [75, 76, 150],
        "shot09": [25, 30, 125], "shot10": [10, 150], "shot11": [50, 125], "shot12": [50, 150],
        "shot13": [50, 95, 125, 250, 350], "shot14": [25, 100, 200], "shot15": [50, 200], "shot16": [0, 10, 100]}
TICK = 1 / 60                   # the console's frame: the cart's rate is free, a tick a display frame
PLAYS = tuple(sorted(PICK))


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """(the scene folder, the cart folder, the build's report)."""
    _node()
    scene = str(tmp_path_factory.mktemp("island_scene"))
    island_convert.write(island_convert.trace(tuple(PICK), PICK), scene)
    cart = os.path.join(str(tmp_path_factory.mktemp("island_cart")), "island_live.moy")
    return scene, cart, island_cart.build(scene, cart)


def test_every_shot_is_played(built):
    _scene, cart, info = built
    assert tuple(info["included"]) == PLAYS and not info["left_out"]
    assert len(info["atlases"]) < 256
    assert sorted(_packed(cart)) == sorted(n for n, _w, _h in info["atlases"])
    assert not os.path.exists(os.path.join(cart, "images"))


def _packed(cart):
    """The cart's packed images, the references its load answers."""
    from runtime import host_app
    imgs = host_app.moy_carts.load(cart)["images"]
    return {k: v for k, v in imgs.items() if isinstance(v, tuple)}


def _files(top):
    """{path in the cart: its bytes, or for the image pack each atlas's decoded pixels, under
    images.moypak/<name>}: an atlas's deflate stream is zopfli's, which another version may write
    otherwise for the same pixels."""
    from runtime.carts.moyimg import PACK_FILE, decode_moyimg
    out = {}
    for base, _dirs, names in os.walk(top):
        for n in names:
            path = os.path.relpath(os.path.join(base, n), top)
            if path == PACK_FILE:
                for name, ref in _packed(top).items():
                    out[PACK_FILE + "/" + name] = decode_moyimg(ref)
                continue
            with open(os.path.join(base, n), "rb") as f:
                out[path] = f.read()
    return out


_WHOLE = """
import json, sys
sys.path.insert(0, %r)
from tools import island_cart, island_convert
island_convert.write(island_convert.trace(), %r)
info = island_cart.build(%r, %r)
print(json.dumps({"left_out": info["left_out"], "atlases": len(info["atlases"])}))
"""


def test_the_official_cart_is_the_build_of_the_whole_film(tmp_path):
    """The whole film's trace and build run in a process of their own: together they take about
    1.5 GB, which this one gives back by ending."""
    import json
    import subprocess
    import sys
    _node()
    scene, cart = str(tmp_path / "scene"), str(tmp_path / "cart.moy")
    out = subprocess.run([sys.executable, "-c", _WHOLE % (island_cart.ROOT, scene, scene, cart)],
                         capture_output=True, text=True, timeout=1200)
    assert out.returncode == 0, out.stderr[-2000:]
    info = json.loads(out.stdout.strip().splitlines()[-1])
    assert not info["left_out"], info["left_out"]
    assert info["atlases"] < 256, "a Lua run holds at most 256 images (native/moycore/moycore_lua.c)"
    got, have = _files(cart), _files(island_cart.CART)
    stale = sorted(n for n in set(got) | set(have) if got.get(n) != have.get(n))
    assert not stale, ("%s differs from the build: python3 tools/island_convert.py /tmp/island --cart %s, "
                       "with island_cart.VERSION up by one" % (", ".join(stale[:8]), island_cart.CART))


def test_main_lua_is_the_generic_player_with_the_tables_filled_in(built):
    _scene, cart, info = built
    with open(os.path.join(cart, "main.lua"), encoding="utf-8") as f:
        lua = f.read()
    at = 0
    for piece in re.split("@[A-Z_]+@", island_cart.PLAYER):              # the player's text, in order
        at = lua.index(piece, at) + len(piece)
    assert at == len(lua)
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


def _film(scene):
    """The replay's (shot, its pixels) per film frame, in the cart's order, and the film's fps."""
    rp = island_convert.Replay(scene)
    film = []
    for shot in rp.doc["shots"]:
        if shot["id"] in PLAYS:
            rp.start()
            for entry in shot["frames"]:
                for o in entry["ops"]:
                    rp.op(o)
                film += [(shot["id"], bytes(rp.surf[0]))] * entry["hold"]
    return film, rp.doc["fps"]


def _open(cart, tmp_path):
    """A workstation playing a copy of `cart` that writes the film frame each draw shows to its cell 2."""
    from ws_helpers import select_on_home
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    there = os.path.join(carts, os.path.basename(cart))
    shutil.copytree(cart, there)
    with open(os.path.join(there, "config.json"), "w") as f:
        f.write('{"frame_cell": 1}')                # each draw writes the film frame it shows
    ws = host_app.build_workstation(carts)
    ws.ach.seed({"first_open": 20261208, "first_run": 20261208})      # no badge over the film
    assert select_on_home(ws, island_cart.TITLE) is not None
    ws.open()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    return ws


def _move_clock(ws, ms):
    """The running cart's clock moved on `ms` (back, when negative), as the Player's resume moves it."""
    import moy_play
    pl = ws.run.player
    moy_play.hold(pl._run_handle, -ms)
    ws.run.cart_start_ms -= ms


@pytest.mark.serial
def test_the_cart_draws_the_replay_s_every_frame_on_the_clock(built, tmp_path):
    from runtime import lua_binding
    if not lua_binding.HostLuaRun.available():
        pytest.skip("host lua binding not built (needs a C compiler)")
    from runtime import moycore
    from runtime.host_canvas import indices_of
    scene, cart, info = built
    film, fps = _film(scene)
    ws = _open(cart, tmp_path)
    pl = ws.run.player
    from array import array
    seen, wrong, cells = collections.Counter(), collections.Counter(), array("i", bytes(1024))
    early, late = [], []            # per draw: the frame's start and end, less the film time of what it shows
    t0, lag = [0.0], [0]            # lag: the ms the clock was given back
    play = pl.play

    def tick(n, dt, draw):
        play(n, dt, draw)
        if not (n and draw):
            return
        moycore.pmem_image(cells)
        g = cells[2]                            # the film frame the cart says it shows
        at = (cells[0] * len(film) + g) * 1000 / fps
        early.append(t0[0] - lag[0] - at)
        late.append(time.monotonic() * 1000 - lag[0] - at)
        sid, want = film[g]
        seen[sid] += 1
        wrong[sid] += bytes(indices_of(ws.run.canvas)) != want
    pl.play = tick
    end = time.monotonic() + 30
    mark = time.monotonic() * 1000
    while time.monotonic() < end and not (cells[0] == 1 and cells[2] > 2):     # round the loop and into it
        t0[0] = time.monotonic() * 1000
        ws.input.begin_frame()
        ws.frame(TICK)
        assert pl.cart_error is None, pl.cart_error
        # a tick the host's load held up past half a film frame gives the clock that time back, so no tick passes
        # a shot of this few-frame film whole (test_a_late_tick_shows_the_frame_the_clock_reached is the one that does)
        now = time.monotonic() * 1000
        over = int(now - mark - 500 / fps)
        if over > 0:
            _move_clock(ws, -over)
            lag[0] += over
        mark = now
    assert cells[0] == 1
    assert set(seen) == set(PLAYS) and not +wrong, dict(wrong)
    # every sound cue the loop reaches fired once, none skipped (the cells are written as the loop ends; a cue
    # this few-frame film's plan puts past its end is never reached)
    cues = [c for c in info["sound"]["cues"] if c[0] < 1000 * len(film) / fps]
    assert cues and cells[3] == len(cues) and cells[5] == 0
    # the cart's clock is the console's: a frame shows the film frame its time is in, so some one offset
    # puts every frame's span over its film frame's 1 / fps (give or take the clock's whole ms)
    assert max(early) - 1000 / fps < min(late) + 2, (max(early), min(late))


def test_a_late_tick_shows_the_frame_the_clock_reached(built, tmp_path):
    """A tick the console held up (a long dt, a stalled frame: the clock moved
    on past whole shots, and round the loop) cuts past every shot it passed
    and shows the film frame its time is in, never one past its shot's end."""
    from runtime import lua_binding
    if not lua_binding.HostLuaRun.available():
        pytest.skip("host lua binding not built (needs a C compiler)")
    from runtime import moycore
    from runtime.host_canvas import indices_of
    from array import array
    scene, cart, _info = built
    film, fps = _film(scene)
    ws = _open(cart, tmp_path)
    pl = ws.run.player
    cells = array("i", bytes(1024))
    shown = []                                  # per draw: the film frame it shows, counted from the first loop's start

    def tick(n, dt, draw):
        play(n, dt, draw)
        if n and draw:
            moycore.pmem_image(cells)
            g = cells[2]
            assert 0 <= g < len(film), (g, len(film))
            assert bytes(indices_of(ws.run.canvas)) == film[g][1], (g, film[g][0])
            shown.append(cells[0] * len(film) + g)
    play = pl.play
    pl.play = tick

    def frame(dt=TICK):
        ws.input.begin_frame()
        ws.frame(dt)
        assert pl.cart_error is None, pl.cart_error

    for _ in range(3):
        frame()
    shots = [len([f for f in film if f[0] == sid]) for sid in PLAYS]
    for held in (max(shots) * 3, len(film) + max(shots) * 2, 1):    # frames past several shots, round the loop, one
        t0 = time.monotonic()
        frame()
        before = shown[-1]
        _move_clock(ws, held * 1000 // fps)            # the clock moves on while the frame is held up
        frame(held / fps)
        took = (time.monotonic() - t0) * fps + 1
        assert held - 1 <= shown[-1] - before <= held + took, (held, shown[-1] - before)


def test_a_copy_without_its_film_says_so_and_plays_nothing(built, tmp_path):
    """A copy without its film.bin (one cut short on its way) has its
    atlases and no film, and says so instead of failing."""
    from runtime import lua_binding
    if not lua_binding.HostLuaRun.available():
        pytest.skip("host lua binding not built (needs a C compiler)")
    from ws_helpers import select_on_home
    from runtime import host_app
    from runtime.host_canvas import indices_of
    _scene, cart, _info = built
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    there = os.path.join(carts, os.path.basename(cart))
    shutil.copytree(cart, there)
    os.remove(os.path.join(there, "film.bin"))
    ws = host_app.build_workstation(carts)
    ws.ach.seed({"first_open": 20261208, "first_run": 20261208})
    assert select_on_home(ws, island_cart.TITLE) is not None
    ws.open()
    pl = ws.run.player
    for _ in range(5):
        ws.input.begin_frame()
        ws.frame(TICK)
        assert pl.cart_error is None, pl.cart_error
    px = bytes(indices_of(ws.run.canvas))
    assert 0 < sum(1 for p in px if p == 7) < len(px) // 20          # its two lines of text on black


def test_a_draw_list_paints_only_the_pixels_each_op_shows():
    from tools.island_cart import CLS, RECT, SPR, _Paint
    rp = island_convert.Replay.__new__(island_convert.Replay)
    ring = bytearray([island_cart.KEY]) * (320 * 240)          # a keyed frame 10 px wide round the screen
    for y in range(240):
        for x in range(320):
            if not (10 <= x < 310 and 10 <= y < 230):
                ring[y * 320 + x] = 5
    rp.images, rp.pals = {"ring": (320, 240, bytes(ring))}, {}
    ops = [{"op": CLS, "c": 1, "clip": None},
           {"op": RECT, "x": 0, "y": 0, "w": 320, "h": 240, "c": 2, "pat": 0, "clip": None},
           {"op": RECT, "x": 50, "y": 50, "w": 20, "h": 20, "c": 3, "pat": 0, "clip": None},
           {"op": SPR, "img": "ring", "src": [0, 0, 320, 240], "x": 0, "y": 0, "w": 320, "h": 240, "flip": 0,
            "clip": None}]
    pt = _Paint(rp, (320, 240))
    pic, who = pt.paint(ops)
    got = island_cart._draws(ops, island_cart._shows(who, 320, 240), [[0, 0, 320, 240]])
    assert [o["op"] for o in got] == [RECT, RECT] + [SPR] * 4          # the clear drawn over is gone
    assert sum(island_cart.area(o, 320, 240) for o in got) < 320 * 240 * 11 // 10   # each pixel about once
    assert pt.paint(got)[0] == pic
    moved = [dict(o, x=60) if o.get("c") == 3 else o for o in ops]
    pic2, who2 = pt.paint(moved)
    regions = island_cart._changed(island_cart._diff(pic, pic2, 320, 240), 320, 240, 8)
    assert all(48 <= r[0] and r[2] <= 80 and 48 <= r[1] and r[3] <= 72 for r in regions)   # its CELL-px cells
    painted = bytearray(pic)
    pt.start()
    pt.surf[0][:] = painted
    for o in island_cart._draws(moved, island_cart._shows(who2, 320, 240), regions):
        pt.op(island_cart._scene_op(o))
    assert bytes(pt.surf[0]) == pic2
