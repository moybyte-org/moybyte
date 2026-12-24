"""The 2D event world's core (native/moy_world/moy_world.c) and its Python
module: a random run printing one digest plain, under the sanitizers and in 32
bits; the module's scenario equal on CPython, the desktop MicroPython and the
boards' object model, run to run; and the rules a game leans on, one by one."""

import os
import shutil
import subprocess

import pytest

import runtime  # noqa: F401 -- the shared tree on sys.path
import moy_world as mw
from unix_mp import ROOT, require_unix_mp

NATIVE = os.path.join(ROOT, "native")
HARNESS = [os.path.join(ROOT, "tests", "moy_world_harness", "main.c"),
           os.path.join(NATIVE, "moy_world", "moy_world.c")]
SEEDS = [str(s) for s in range(1, 25)]


def _built(exe, *flags):
    cc = shutil.which(os.environ.get("CC", "cc"))
    if cc is None:
        pytest.skip("no C compiler")
    got = subprocess.run([cc, "-std=c99", "-Wall", "-Wextra", "-Werror", *flags,
                          "-I", os.path.join(NATIVE, "moy_world"), "-I", os.path.join(NATIVE, "moy_kernel"),
                          *HARNESS, "-lm", "-o", exe], capture_output=True, text=True)
    assert got.returncode == 0, got.stderr
    return exe


def _said(exe):
    got = subprocess.run([exe, *SEEDS], capture_output=True, text=True, timeout=300)
    assert got.returncode == 0, got.stderr[-2000:]
    return got.stdout


def test_a_random_run_is_one_digest_plain_and_under_the_sanitizers(tmp_path):
    plain = _said(_built(str(tmp_path / "plain"), "-O2"))
    assert plain.count("\n") == 60 * len(SEEDS)
    assert plain == _said(_built(str(tmp_path / "san"), "-O1", "-g", "-fsanitize=address,undefined",
                                 "-fno-sanitize-recover=all"))


def test_the_module_plays_one_run_on_every_vm(capsys):
    path = os.path.join(ROOT, "tests", "world2d_driver.py")
    with open(path) as f:
        exec(compile(f.read(), path, "exec"), {})
    here = capsys.readouterr().out
    assert here.count("\n") == 120
    for board in (False, True, True):
        mp = require_unix_mp("moy_world", board_model=board)
        got = subprocess.run([str(mp), path], capture_output=True, text=True, timeout=120)
        assert got.returncode == 0, got.stderr[-2000:]
        assert got.stdout == here


# -- the rules, one by one ---------------------------------------------------------


class Stage:
    pass


class Game:
    """A world of its own on a 160x120 screen, a map from rows of text ("#" a
    wall), and what its handlers heard."""

    def __init__(self, rows=None, side=False, rate=30, **kw):
        self.stage, self.rate, self.fns, self.heard = Stage(), rate, [], []
        self.w = mw.open(kw.get("actors", 256), kw.get("events", 256), 0, side, kw.get("bounds"),
                         160, 120, self.stage)
        self.flags = bytearray(512)
        self.flags[0] = 1
        if rows:
            cells = bytearray(b"".join(bytes(ch == "#" for ch in r) for r in rows))
            mw.level(cells, len(rows[0]), len(rows), self.flags)

    def on(self, who, event, filter=None, fn=None):
        mw.on(who, event, filter)
        name = event if filter is None else event + " " + filter
        self.fns.append(fn or (lambda *a: self.heard.append((name,) + a)))

    def run(self, n=1, press=0, player=0):
        for _ in range(n):
            mw.begin(self.w, self.rate)
            if press:
                mw.press(player, press)
            mw.run(self.fns, None)
        got, self.heard = self.heard, []
        return got

    def secs(self, s):
        return self.run(round(s * self.rate))


@pytest.fixture(autouse=True)
def _closed():
    yield
    o = mw._NOW[0]
    if o is not None:
        mw.close(o)


FLOOR = ["." * 20] * 14 + ["#" * 20]           # its top at y 112


@pytest.mark.parametrize("rate", [30, 60])
def test_distance_a_second_is_the_velocity_at_either_rate(rate):
    g = Game(rate=rate, bounds=(-999, -999, 9999, 9999))
    mw.kind("a", body="area")
    a = mw.spawn("a", 0, 0, vx=70, vy=-33)
    g.secs(3)
    assert (a.x, a.y) == (210.0, -99.0)


@pytest.mark.parametrize("rate", [30, 60])
def test_a_jump_is_as_high_at_either_rate_and_lands_on_the_floor(rate):
    g = Game(FLOOR, side=True, rate=rate)
    mw.kind("hero", w=8, h=12, gravity=600)
    h = mw.spawn("hero", 40, 80)
    g.secs(1)
    assert (h.y, h.vy, mw.on_floor(h)) == (100.0, 0.0, True)
    h.vy = -200
    top = 100
    for _ in range(rate):
        g.run()
        top = min(top, h.y)
    assert abs(100 - top - 200 * 200 / 1200) < 1.5
    assert h.y == 100.0 and mw.on_floor(h)


def test_an_actor_s_own_gravity_is_read_every_tick():
    g = Game(FLOOR, side=True, rate=60)
    mw.kind("hero", w=8, h=12, gravity=0)
    h, still = mw.spawn("hero", 40, 60), mw.spawn("hero", 80, 60)
    h.gravity = 540
    h.vy = -180                                 # 30 px up at 540 a second, down at 900
    top = 60
    for _ in range(20):
        g.run()
        top = min(top, h.y)
    assert (h.gravity, top) == (540.0, 30.0)
    h.gravity = 900
    g.secs(1)
    assert (h.y, mw.on_floor(h), still.y, mw.on_floor(still)) == (100.0, True, 60.0, False)
    h.gravity = 0                               # it hangs where it is, and stands on nothing
    g.run()
    assert (h.y, mw.on_floor(h)) == (100.0, False)
    h.gravity = 100
    g.run()
    assert mw.on_floor(h)
    top_view = Game(FLOOR)
    mw.kind("hero")
    with pytest.raises(ValueError, match='gravity needs the world.s "view": "side"'):
        mw.spawn("hero", 0, 0).gravity = 5
    assert top_view.heard == []


def test_a_fast_character_stops_at_a_thin_wall_and_slides():
    g = Game(["......#.....", "......#.....", "......#.....", "............"])
    mw.kind("ball")
    a = mw.spawn("ball", 0, 0, vx=1900, vy=30)
    g.run()
    assert (a.x, a.vx, a.y, a.vy) == (40.0, 0.0, 1.0, 30.0)


def test_a_map_changed_in_play_is_in_the_next_move():
    g = Game()
    cells, flags = bytearray(20), bytearray(512)
    flags[3] = 1
    mw.level(cells, 20, 1, flags)
    mw.kind("a")
    a = mw.spawn("a", 0, 0)
    cells[4] = 4
    mw.move(a, 60, 0)
    assert a.x == 24.0
    cells[4] = 0
    mw.move(a, 36, 0)
    assert a.x == 60.0


def test_a_platform_carries_its_rider():
    g = Game(FLOOR, side=True)
    mw.kind("hero", w=8, h=8)
    mw.kind("lift", w=24, h=8, solid=True, gravity=0)
    lift = mw.spawn("lift", 40, 60)
    h = mw.spawn("hero", 48, 52)
    g.run()                                     # it stands from its first step on
    lift.vx = 30
    g.secs(1)
    assert (lift.x, h.x, h.y) == (70.0, 78.0, 52.0)
    lift.vx = 0
    lift.vy = -30
    g.secs(1)
    assert (lift.y, h.y, mw.on_floor(h)) == (30.0, 22.0, True)


def test_a_platform_of_several_pieces_moves_as_one():
    g = Game(["#" + "." * 18 + "#"], side=True)
    mw.kind("lift", w=8, h=8, solid=True, gravity=0)
    left, right = mw.spawn("lift", 40, 60), mw.spawn("lift", 48, 60)
    for lift in (left, right):
        lift.vx = 30
    g.secs(1)
    assert (left.x, right.x) == (70.0, 78.0)
    right.vx = -30                              # and may turn at different walls
    g.secs(0.5)
    assert (left.x, right.x) == (85.0, 63.0)


def test_a_solid_crate_pushes_what_is_in_its_way_as_far_as_a_wall():
    g = Game([".........#.."])
    mw.kind("hero", w=8, h=8)
    mw.kind("crate", w=8, h=8, solid=True)
    c, h = mw.spawn("crate", 0, 0, vx=60), mw.spawn("hero", 10, 0)
    g.secs(3)
    assert (c.x, h.x, c.vx) == (56.0, 64.0, 0.0)
    h.vx = -60                                  # and a hero does not move a crate
    g.run()
    assert (c.x, h.x, h.vx) == (56.0, 64.0, 0.0)


def test_touch_is_an_edge_heard_on_both_sides_lower_slot_first():
    g = Game()
    mw.kind("hero", groups=["team"])
    mw.kind("coin", body="area")
    a = mw.spawn("hero", 0, 0)
    c = mw.spawn("coin", 20, 0)
    g.on("coin", "touch", "team")
    g.on("hero", "touch", "coin")
    g.on(g.stage, "touch", "hero")
    assert g.run(3) == []
    a.x = 16
    # a stage handler's filter is what the actor met
    assert g.run(3) == [("touch coin", a, c), ("touch team", c, a), ("touch hero", c, a)]
    a.x = 0
    assert g.run() == []
    a.x = 16
    assert len(g.run(2)) == 3


def test_a_start_comes_the_tick_after_the_spawn_and_a_timer_when_it_is_due():
    g = Game()
    mw.kind("a", body="area")
    g.on("a", "start")
    g.on("a", "timer", "t")
    g.on(g.stage, "timer", "tick")
    a = mw.spawn("a", 1, 1)
    mw.later(a, 0.5, "t")
    mw.every(g.stage, 0.2, "tick")
    got = [(i, e[0]) for i in range(1, 22) for e in g.run()]
    assert got == [(1, "start"), (6, "timer tick"), (12, "timer tick"), (15, "timer t"), (18, "timer tick")]
    mw.every(g.stage, 0, "tick")
    assert g.run(20) == []


def test_leave_waits_for_the_actor_to_have_been_inside():
    g = Game(bounds=(0, 0, 100, 100))
    mw.kind("bird", body="area", leave="event")
    mw.kind("shot", body="area", leave="remove")
    g.on("bird", "leave")
    b = mw.spawn("bird", -40, 10, vx=300)
    s = mw.spawn("shot", 50, 50, vy=-300)
    assert g.run(3) == []                       # not in yet
    got = []
    for i in range(20):
        got += [(i, e) for e in g.run()]
    assert len(got) == 1 and got[0][1] == ("leave", b) and b.x > 100
    assert not s.live


def test_a_press_goes_to_its_players_actors_then_the_stage():
    g = Game()
    mw.kind("hero")
    g.on("hero", "press", "a")
    g.on(g.stage, "press", "a")
    a, b = mw.spawn("hero", 0, 0), mw.spawn("hero", 40, 0, player=1)
    bit = 1 << mw.button("a")
    assert g.run(press=bit) == [("press a", a, 0), ("press a", g.stage, 0)]
    assert g.run(press=bit, player=1) == [("press a", b, 1), ("press a", g.stage, 1)]
    assert g.run() == []
    assert mw.button("jump") < 0


def test_a_removed_actor_is_gone_at_once_and_its_handle_never_returns():
    g = Game(actors=2)
    mw.kind("a", body="area", hp=3)
    a = mw.spawn("a", 5, 5)
    mw.remove(a)
    assert (mw.count("a"), list(mw.each("a")), a.live) == (0, [], False)
    a.x = 9                                     # a write is nothing
    mw.move(a, 1, 1)
    mw.remove(a)
    assert (a.x, a.hp, a.tag) == (5, 3, "a")    # it reads as it was in this tick
    g.run()
    with pytest.raises(ValueError, match="this actor was removed"):
        a.hp
    old = [a]
    for _ in range(6):
        g.run()
        b = mw.spawn("a", 0, 0)
        assert b.hp == 3 and b not in old and not any(o.live for o in old)
        mw.remove(b)
        old.append(b)


def test_a_loop_takes_removals_and_leaves_out_what_it_spawns():
    Game()
    mw.kind("a", body="area")
    mw.kind("b", body="area")
    for i in range(6):
        mw.spawn("a", i * 10, 0)
    seen = []
    for a in mw.each("a"):
        seen.append(a.x)
        mw.spawn("a", 90, 90)
        for b in mw.each("a"):
            if b.x == a.x + 10:
                mw.remove(b)
                break
    assert seen == [0.0, 20.0, 40.0]
    assert [a.x for a in mw.within(mw.spawn("b", 0, 0), 25, "a")] == [0.0, 20.0]
    assert mw.nearest(mw.spawn("b", 33, 0), "a", 100).x == 40.0


def test_the_cap_the_queue_and_the_pause():
    g = Game(actors=4, events=2)
    mw.kind("a", body="area")
    g.on("a", "start")
    for i in range(4):
        mw.spawn("a", i * 20, 0)
    with pytest.raises(ValueError, match="at most 4"):
        mw.spawn("a", 0, 0)
    assert len(g.run()) == 2
    assert mw.stats(g.w)[3] == 2
    mw.pause()
    before = mw.digest(g.w)
    one = next(iter(mw.each("a")))
    one.vx = 30
    g.run(5)
    assert one.x == 0.0
    mw.step()
    g.run(5)
    assert one.x == 1.0 and mw.digest(g.w) != before


def test_reset_drops_the_actors_the_timers_and_the_rest_of_the_tick():
    g = Game()
    mw.kind("a", body="area")
    heard = []

    def start(self):
        heard.append(self)
        mw.reset()
        mw.spawn("a", 7, 7)
    g.on("a", "start", fn=start)
    g.on(g.stage, "timer", "t")
    for _ in range(3):
        mw.spawn("a", 0, 0)
    mw.later(g.stage, 0.1, "t")
    assert g.run() == [] and len(heard) == 1
    assert [a.x for a in mw.each("a")] == [7.0]
    assert g.run(8) == [] and len(heard) == 9   # each start begins again


def test_a_message_sent_before_a_reset_is_heard_by_who_is_there_then():
    g = Game()
    mw.kind("a", body="area")
    heard = []
    g.on("a", "receive", "go", fn=lambda self: heard.append(self.x))
    mw.spawn("a", 1, 0)
    mw.send("go")
    mw.reset()
    mw.spawn("a", 2, 0)
    assert g.run() == [] and heard == [2]
    assert g.run() == [] and heard == [2]


@pytest.mark.parametrize("props, why", [
    (dict(body="rock"), "body"), (dict(w=0), "w"), (dict(layer=99), "layer"), (dict(leave="stay"), "leave"),
    (dict(body="area", solid=True), "area"), (dict(gravity=5), "gravity"), (dict(tag=1), "tag"),
    (dict(hp=[1]), "hp"),
])
def test_a_wrong_prop_is_refused_by_its_name(props, why):
    Game()
    with pytest.raises(ValueError, match=why):
        mw.kind("a", **props)


def test_a_wrong_name_is_an_error_that_says_so():
    g = Game()
    mw.kind("a", hp=1)
    a = mw.spawn("a", 0, 0)
    for call in (lambda: mw.spawn("b", 0, 0), lambda: mw.count("b"), lambda: mw.on("a", "tuoch", None),
                 lambda: mw.on("a", "press", None), lambda: mw.on("a", "press", "jump"),
                 lambda: mw.on("a", "timer", None), lambda: setattr(a, "x", "far"), lambda: setattr(a, "cx", 1)):
        with pytest.raises(ValueError):
            call()
    with pytest.raises(AttributeError, match='"a" declares no field \'mana\''):
        a.mana = 3
    with pytest.raises(TypeError):
        mw.remove(7)
    g.on("ghost", "start")                      # its kind may come later, not never
    with pytest.raises(ValueError, match="ghost"):
        g.run()


def test_forward_turn_face_and_cast():
    g = Game(["....", "....", "...#"])
    mw.kind("a", body="area")
    a = mw.spawn("a", 0, 0)
    assert a.turn == 90
    mw.forward(a, 10)
    assert (a.x, a.y) == (10.0, 0.0)
    mw.turn(a, 90)
    mw.forward(a, 4)
    assert (a.turn, a.y) == (180, 4.0)
    mw.turn(a, -270)
    assert a.turn == 270
    b = mw.spawn("a", 10, 60)
    mw.face(a, b)
    assert a.turn == 180
    assert mw.cast(14, 30, 0, 100) == b and mw.cast(14, 30, 0, 10) is None
    assert mw.cast(26, 4, 0, 60) == "wall" and mw.cast(26, 4, 0, 4) is None
    mw.turn(a, 22.5)
    assert a.turn == 202.5
    a.turn = -0.5
    assert a.turn == 359.5
    del g


def test_what_is_solid_at_a_point_and_its_top():
    """A wall and a solid actor alike, each by its own name; an actor or a
    kind may be left out; a kind may be solid as its tile is, a level at a
    time."""
    g = Game(["....", "....", "...#"])
    g.flags[17] = 1
    mw.kind("box", solid=True, h=6)
    mw.kind("door", solid="tile")
    box = mw.spawn("box", 2, 9.5)
    assert mw.solid(2, 9.5) is box and mw.solid(10, 10) is None and mw.solid(26, 20) == "wall"
    assert mw.solid(3, 10, box) is None and mw.solid(3, 10, "box") is None and mw.solid(3, 10, "door") is box
    assert (mw.top(3, 12), mw.top(26, 23), mw.top(3, 20), mw.top(-1, -1)) == (9.5, 16, None, None)
    with pytest.raises(ValueError, match="no kind is named"):
        mw.solid(0, 0, "bat")
    for tile, solid in ((17, True), (3, False)):
        mw.reset()
        door, tree = mw.place("door", 8, 0, tile, 0), mw.place("tree", 40, 0, tile, 0)
        assert door.solid is tree.solid is solid and mw.solid(9, 1) is (door if solid else None)
    mw.reset()
    assert mw.spawn("door", 8, 0, tile=17).solid is True
    del g


def test_a_level_loaded_over_a_full_one_fits():
    """The actors a reset takes out read as they were until their room is
    asked for."""
    Game(actors=3)
    mw.kind("a")
    was = [mw.spawn("a", i, 0) for i in range(3)]
    mw.reset()
    a = mw.spawn("a", 9, 0)
    assert a.live and not any(o.live for o in was)
    mw.spawn("a", 9, 0), mw.spawn("a", 9, 0)
    with pytest.raises(ValueError, match="at most 3"):
        mw.spawn("a", 9, 0)


def test_a_row_of_a_scene_with_no_kind_is_an_area_drawing_its_tile():
    from array import array
    g = Game()
    mw.kind("hero", tile=3, tw=2, scale=2, layer=1, ox=-1)
    h = mw.place("hero", 30, 40, 3, 0)
    t = mw.place("tree", 8, 9, 17, 1)
    assert (h.tag, t.tag, t.tile, t.flip) == ("hero", "tree", 17, 1)
    q = array("h", bytearray(2 * 4 * 9))
    got = []
    scale = mw.rows(q, True)
    while scale:
        got += [(scale,) + tuple(q[i:i + 4]) for i in range(4, q[0], 4)]
        scale = mw.rows(q, False)
    assert got == [(1, 17, 8, 9, 1), (2, 3, 29, 40, 0), (2, 4, 45, 40, 0)]
    h.hidden = True
    mw.rows(q, True)
    assert q[0] == 8
    del g
