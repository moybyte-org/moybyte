"""The PICO-8 bench's driver and its absence (tools/p8_bench.py).

No BBS cart is here or fetched (.claude/rules/testing.md): each case writes a
few lines of p8 source into a corpus folder of its own and runs the bench's
build of it on the real Player."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import p8_bench  # noqa: E402
import perf_pass  # noqa: E402
from runtime import moy_carts  # noqa: E402

# Each tick: btn(1) held counts into `held`, btnp(4) presses into `presses`,
# btn() with no argument records the bitfield, and the first rnd is kept.
PROBE = """pico-8 cartridge // http://www.pico-8.com
version 42
__lua__
held, presses, mask, first = 0, 0, 0, nil
function _update()
  if first == nil then first = rnd(1000) end
  if btn(1) then held = held + 1 end
  if btnp(4) then presses = presses + 1 end
  mask = btn()
end
function _draw() cls(0) end
"""

ENTRY = {"lid": "probe-1",
         "hold": [("right", 10, 5, 0), ("o", 20, 2, 10)],
         "steps": [(15, "marked = p8bench_tick")],
         "play": 1}


def _need_lua():
    from runtime import lua_binding
    if not lua_binding.HostLuaRun.available():
        pytest.skip("host lua binding not built (needs a C compiler)")


def _run(tmp_path, ticks, source=None):
    """The probe (or `source`) built from a corpus of its own and run
    `ticks` logic ticks on the Player; its Lua state."""
    from ws_helpers import build_ws
    corpus = tmp_path / "corpus"
    corpus.mkdir(parents=True, exist_ok=True)
    (corpus / "probe-1.p8").write_text(source or PROBE, encoding="utf-8")
    ws = build_ws(tmp_path / "ws")
    out = Path(ws.carts_root) / p8_bench.folder("probe-1")
    assert p8_bench.build(ENTRY, str(out), str(corpus)) == str(out)
    cart = moy_carts.load(str(out))
    assert cart["title"] == p8_bench.title("probe-1")
    ws.launcher.items.append(cart)
    ws.launcher.sel = len(ws.launcher.items) - 1
    ws.open()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    for _ in range(ticks):
        ws.input.begin_frame()
        ws.frame(1.0 / 30)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    return ws.run.player.lua


def test_the_driver_plays_its_timeline_in_ticks(tmp_path):
    """A hold reads held over its span and nowhere else, a repeating press
    is one edge each period, a step runs on its tick, and the driver counts
    the ticks it ran."""
    _need_lua()
    lua = _run(tmp_path, 45)
    assert lua.get_global("p8bench_tick") == 45
    assert lua.get_global("held") == 5            # right over ticks 10..14
    assert lua.get_global("presses") == 3         # o at ticks 20, 30 and 40
    assert lua.get_global("marked") == 15
    assert lua.get_global("mask") == 0            # nothing held at tick 45


def test_the_driver_seeds_rnd(tmp_path):
    """Two runs of a scenario draw the same `rnd`."""
    _need_lua()
    a = _run(tmp_path / "a", 2).get_global("first")
    b = _run(tmp_path / "b", 2).get_global("first")
    assert a is not None and a == b


# Each tick sums the logic's first rnd and keeps time(); each draw takes
# `extra` more rnd, as a cart's _draw may: how many draws an uncapped board
# makes between two ticks is its pace's.
PACED = """pico-8 cartridge // http://www.pico-8.com
version 42
__lua__
sum, clock, extra = 0, 0, 0
function _update60()
  sum = sum + rnd(1000)
  clock = time()
end
function _draw()
  for i = 1, extra do rnd(1) end
end
"""


def test_the_logic_reads_the_same_rnd_and_time_however_many_draws_the_board_makes(
        tmp_path):
    """A run whose draws take more `rnd`, and whose ticks come at another
    wall-clock pace, reaches the same logic: rnd is reseeded from the tick
    for each tick and each draw, and time() is the ticks at the cart's rate."""
    _need_lua()
    a = _run(tmp_path / "a", 15, PACED)      # two ticks a 1/30 s frame
    b = _run(tmp_path / "b", 0, PACED)
    b.exec("extra = 7")
    for _ in range(30):
        assert b.call("_draw", "[]") is None
        assert b.call("_update", "[0.0167]") is None
    assert a.get_global("p8bench_tick") == b.get_global("p8bench_tick") == 30, (
        a.get_global("p8bench_tick"), b.get_global("p8bench_tick"))
    assert a.get_global("sum") == b.get_global("sum")
    assert a.get_global("clock") == b.get_global("clock") == 30 / 60


def test_the_survivors_crowd_is_the_same_at_every_pace(tmp_path):
    """Bunny Survivor's `_draw` moves its logic (the start screen's end, what
    ages), so its crowd was 60 to 110 strong by the board's draws per tick.
    With its steps the actors are the same at one draw a tick and at one in
    three. Skips where this machine's corpus lacks the cart."""
    _need_lua()
    from ws_helpers import build_ws
    entry = next(e for e in p8_bench.BENCH if e["lid"] == "bunnysurvivor-9")
    if p8_bench.source(entry["lid"]) is None:
        pytest.skip("the corpus lacks the cart")

    def crowd(name, ticks):
        ws = build_ws(tmp_path / name)
        out = Path(ws.carts_root) / p8_bench.folder(entry["lid"])
        p8_bench.build(entry, str(out))
        ws.launcher.items.append(moy_carts.load(str(out)))
        ws.launcher.sel = len(ws.launcher.items) - 1
        ws.open()
        lua = ws.run.player.lua
        lua.exec("function seen() n, at = #bugs, playerx + playery "
                 "for e in all(bugs) do at = at + e.pos.x * 3 + e.pos.y end end")
        rows = []
        for tick in range(1, 1201):
            assert lua.call("_update", "[0.0167]") is None
            if tick % ticks == 0:
                assert lua.call("_draw", "[]") is None
            if tick % 60 == 0:
                lua.call("seen", "[]")
                rows.append((tick, lua.get_global("n"), lua.get_global("at")))
        return rows
    a = crowd("a", 1)
    assert a == crowd("b", 3)
    assert {n for tick, n, _ in a if tick > entry["play"]} == {64}


def test_a_cart_the_corpus_lacks_is_absent(tmp_path, monkeypatch):
    """No corpus, or no such cart in it: the cart's metrics are None and
    gate nothing, the condition names it, and no board is asked anything."""
    monkeypatch.setenv("MOY_P8_CORPUS", str(tmp_path))
    assert all(p8_bench.source(e["lid"]) is None for e in p8_bench.BENCH)
    st = perf_pass.Stage(None, "tdeck", str(tmp_path))
    for e in p8_bench.BENCH:
        st.p8_bench(e)
    for e in p8_bench.BENCH:
        for suffix in (" fps", " frame"):
            m = st.metrics[p8_bench.label(e["lid"]) + suffix]
            assert m["value"] is None and not perf_pass.gated(m)
    assert st.conditions["p8_absent"] == [e["lid"] for e in p8_bench.BENCH]
    assert not st.errors


def test_a_bench_with_nothing_to_measure_skips(tmp_path, monkeypatch):
    """Both benches' tests: with every entry absent the test skips with what
    is missing, and with one present it does not."""
    monkeypatch.syspath_prepend(str(ROOT / "tests"))
    import retro_bench
    from glass import perf
    st = perf_pass.Stage(None, "xiao", str(tmp_path))
    st.conditions["p8_absent"] = ["a-1", "b-2"]
    perf.skip_absent(st, "p8_absent", 3)
    with pytest.raises(pytest.skip.Exception, match="p8_absent: a-1; b-2"):
        perf.skip_absent(st, "p8_absent", 2)
    perf.skip_absent(st, "retro_absent", len(retro_bench.BENCH))
    st.conditions["retro_absent"] = {e["system"]: "no ROM" for e in retro_bench.BENCH}
    with pytest.raises(pytest.skip.Exception, match="retro_absent: no ROM"):
        perf.skip_absent(st, "retro_absent", len(retro_bench.BENCH))


def test_the_bench_is_one_table_of_known_buttons():
    lids = [e["lid"] for e in p8_bench.BENCH]
    assert len(set(lids)) == len(lids)
    # a changed scenario is another metric, never a move of the old one's
    assert p8_bench.label("mossmoss-17") == "p8 mossmoss-17"
    assert p8_bench.label("bunnysurvivor-9") == "p8 bunnysurvivor-9 scene 2"
    for e in p8_bench.BENCH:
        assert e["why"] and e["play"] > 0
        for b, start, n, every in e["hold"]:
            assert b in p8_bench.BUTTONS and start >= 0 and n > 0 and every >= 0


# A brown track with a car on it, which moves; what a cart that lost its
# sheet draws instead is black.
TRACK = """pico-8 cartridge // http://www.pico-8.com
version 42
__lua__
x = 0
function _update() x = x + 1 end
function _draw() cls(4) rectfill(x, 60, x + 8, 66, 8) end
"""


def test_a_boards_picture_is_held_to_this_checkouts_by_its_colours(tmp_path):
    """THE PICTURE: the same cart further on is alike, a black one is not,
    and the pass fails on the second and keeps the share of both."""
    _need_lua()
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "probe-1.p8").write_text(TRACK, encoding="utf-8")
    entry = dict(ENTRY, steps=[], play=20)
    local = str(tmp_path / p8_bench.folder("probe-1"))
    assert p8_bench.build(entry, local, str(corpus)) == local
    here = p8_bench.picture(local, 20)
    later = p8_bench.picture(local, 60)
    assert len(here) == 128 * 128 and here != later
    assert p8_bench.alike(here, later) > 0.95

    st = perf_pass.Stage.__new__(perf_pass.Stage)
    st.b, st.conditions, st.log = None, {}, print
    import board
    shown = {"px": later}
    grab, board.grab = board.grab, lambda b, source: (shown["px"], 128, 128)
    try:
        st._p8_look(entry, local)
        assert st.conditions["p8_picture"]["probe-1"] > 0.95
        shown["px"] = [0] * len(here)
        with pytest.raises(RuntimeError, match="the wrong picture"):
            st._p8_look(entry, local)
        assert st.conditions["p8_picture"]["probe-1"] == 0.0
    finally:
        board.grab = grab


def test_a_cart_that_stops_has_no_picture(tmp_path):
    _need_lua()
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "probe-1.p8").write_text(TRACK.replace("x = x + 1", "x = x + nothing"),
                                       encoding="utf-8")
    local = str(tmp_path / p8_bench.folder("probe-1"))
    p8_bench.build(ENTRY, local, str(corpus))
    with pytest.raises(RuntimeError, match="stopped short of tick 20"):
        p8_bench.picture(local, 20)
