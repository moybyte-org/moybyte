"""`"fps": "free"` (SPEC.md §5's opt-out, 2026-09-06): a game whose logic is
all `speed * dt` is not paced -- it ticks and draws with the loop at the real
dt -- while every other game keeps the tick the console guarantees."""

import json
from pathlib import Path

from runtime.player import Player, FREE_DT_MAX
from runtime.player_pace import Pace
from runtime.moy_play import Tick as TickScheduler
from tools import gen_device_carts

ROOT = Path(__file__).resolve().parent.parent


class _Input:
    tick_edges = None
    keep_edges = None


class _Ws:
    steady = True
    _uncap = False
    input = _Input()


def _player():
    pl = Player.__new__(Player)
    pl._tool = False
    pl.pace = Pace(pl)
    pl._free = False
    pl.sched = TickScheduler()
    pl.tick_ms = 0
    pl.n_ticks = 1
    pl.netplay = None
    pl.ws = _Ws()
    return pl


def test_a_free_cart_is_not_paced_and_draws_every_frame():
    pl = _player()
    pl.pace.arm({"fps": "free"})
    assert pl.tick_ms == 0 and pl._free is True
    for _ in range(10):
        assert pl.frame_plan(1 / 45) is True     # every loop frame draws
        assert pl.n_ticks == 1                  # one real-dt tick each


def test_a_numbered_cart_keeps_its_tick():
    pl = _player()
    pl.pace.arm({"fps": 60})
    assert pl.tick_ms == 16 and pl._free is False
    pl = _player()
    pl.pace.arm({})
    assert pl.tick_ms == 33


def test_free_dt_is_the_real_one_up_to_a_stall():
    pl = _player()
    pl.pace.arm({"fps": "free"})
    assert pl._loop_dt(1 / 45) == 1 / 45
    assert pl._loop_dt(0.7) == FREE_DT_MAX       # a radio scan slows time, never jumps it
    pl2 = _player()                              # a tool: the loop's own dt, unclamped
    pl2._tool = True
    pl2.pace.arm({})
    assert pl2._loop_dt(0.7) == 0.7


def test_disarming_forgets_free():
    pl = _player()
    pl.pace.arm({"fps": "free"})
    pl.pace.park = lambda: None
    pl.pace.disarm()
    assert pl._free is False


def test_the_roster_carries_free_through_to_the_boards():
    carts = gen_device_carts.build_carts(str(ROOT / "system_carts"))
    by_title = {c["title"]: c for c in carts}
    assert by_title["Star Catcher"]["fps"] == "free"
    assert "fps" not in by_title["Coin Quest"]            # undeclared: paced at 30


# The seed games that declare free, each audited: every per-frame motion in its
# _update is `* dt`, and its bare `+= 1`s are event counters (lives, level,
# misses, a graze, a spawn queue). Adding a cart here is that audit. The two Lua
# carts are audited the same way: the pace comes from the manifest, not from
# the runtime, so a Lua game that counted frames would be just as wrong.
#
# The Bench twins are the one deliberate exception to the audit's terms: a
# phase IS n frames of one workload, counted on purpose, and they declare free
# so a phase row is the frame the board can run rather than the 30Hz tick --
# paced, every phase cheaper than the tick read 30.3 / p50 33 on every board
# for twelve days after #217 (owner call 2026-09-22, numbers in #66).
#
# Moybyte Island is a film: each tick shows the frame its clock (`time()`) has
# reached and fires the cues that clock has passed, so a frame count moves
# nothing, and it declares free to show as many of the film's frames as a
# console holds (#401).
FREE_SEEDS = {"Star Catcher", "Brick Siege", "Brick Siege Lua", "Letter Blitz",
              "Harpoon Pop", "Bullet Storm", "Bench", "Bench Lua",
              "Moybyte Island"}


def test_only_audited_seed_games_declare_free():
    declared = set()
    for man in (ROOT / "system_carts").glob("*.moy/manifest.json"):
        m = json.loads(man.read_text(encoding="utf-8"))
        if m.get("fps") == "free":
            declared.add(m["title"])
            assert m["moybyte"].get("type") == "game", m["title"]
    assert declared == FREE_SEEDS, sorted(declared ^ FREE_SEEDS)
