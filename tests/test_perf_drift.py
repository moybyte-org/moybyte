"""tools/perf_drift.py: the allowance a session's memory drift is held to,
and the drift metrics the perf gate holds to the board's history."""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import perf_drift as pd                                         # noqa: E402
import perf_pass as pp                                          # noqa: E402


def probe(**kib):
    return {name.replace("_", " "): pp.metric(v, "KiB", pp.HIGHER, n=1)
            for name, v in kib.items()}


def at_entry(board):
    """A drift reading exactly the board's allowance entry."""
    e = pd.ALLOWANCE[board]
    return {n: e[n] for n in pd.NAMES if n in e}


def test_moves_are_end_less_start_and_psram_is_net_of_the_gc_heap():
    start = probe(heap_sram_free=100.0, ledger_psram_free=4000.0, heap_gc_held=1000.0)
    end = probe(heap_sram_free=90.0, ledger_psram_free=3000.0, heap_gc_held=1512.0)
    d = pd.moves(start, end)
    assert d["heap sram free"] == -10.0
    # 1000 KiB less PSRAM, 512 of it a gc area grown: 488 lost outside the gc heap
    assert d[pd.PSRAM] == -488.0
    assert d["heap gc held"] == 512.0
    assert d["sram unnamed"] is None


def test_the_ledgers_caches_count_as_free_room():
    """A cache is made from headroom and given back to the take that needs
    it: the pool and the desk's caches a session ends with are no drift."""
    start = probe(ledger_psram_free=4000.0, heap_gc_held=1000.0, ledger_caches=5000.0)
    end = probe(ledger_psram_free=2500.0, heap_gc_held=1000.0, ledger_caches=6400.0)
    assert pd.moves(start, end)[pd.PSRAM] == -100.0
    # an image with no meter for them reads PSRAM as before
    assert pd.moves(probe(ledger_psram_free=4000.0, heap_gc_held=1000.0),
                    probe(ledger_psram_free=3900.0, heap_gc_held=1000.0))[pd.PSRAM] == -100.0


def test_a_held_cache_is_no_free_room():
    """The ledger drops a cache nobody holds: one more held is drift."""
    start = probe(ledger_psram_free=4000.0, heap_gc_held=1000.0, ledger_caches=700.0,
                  ledger_spare=700.0)
    end = probe(ledger_psram_free=3700.0, heap_gc_held=1000.0, ledger_caches=1000.0,
                ledger_spare=700.0)
    assert pd.moves(start, end)[pd.PSRAM] == -300.0
    end = probe(ledger_psram_free=3700.0, heap_gc_held=1000.0, ledger_caches=1000.0,
                ledger_spare=1000.0)
    assert pd.moves(start, end)[pd.PSRAM] == 0.0


def test_a_record_s_drift_block_reads_as_the_metrics():
    d = pd.of_block({"ledger psram free": -1148.5, "heap gc held": 512.0,
                     "heap sram free": -63.0})
    assert d[pd.PSRAM] == -636.5 and d["heap sram free"] == -63.0
    assert d["heap sram largest"] is None


def test_the_entry_passes_and_one_past_the_margin_fails():
    for board in pd.ALLOWANCE:
        over, tighten = pd.judge(board, at_entry(board))
        assert over == [] and tighten == [], board
    d = at_entry("guition_s3")
    bound = pd.ALLOWANCE["guition_s3"]["heap sram free"] - 4.0
    d["heap sram free"] = bound                 # the margin: still allowed
    assert pd.judge("guition_s3", d) == ([], [])
    d["heap sram free"] = -63.0                 # the 2026-12-03 step
    over, _ = pd.judge("guition_s3", d)
    assert [(n, b, i) for n, _v, b, i in over] == [("heap sram free", bound, "#389")]


def test_held_more_is_worse_for_a_part_and_the_gc_heap():
    d = at_entry("tdeck")
    d["sram unnamed"] = 64.6
    d["heap gc held"] = 1024.0
    over, _ = pd.judge("tdeck", d)
    assert sorted(n for n, *_ in over) == ["heap gc held", "sram unnamed"]


def test_a_board_that_gets_better_is_told_to_tighten():
    d = at_entry("p4")
    better = d["heap sram free"] = pd.ALLOWANCE["p4"]["heap sram free"] + 5.0
    d[pd.PSRAM] = pd.ALLOWANCE["p4"][pd.PSRAM] + 10.0     # inside the margin: no word
    over, tighten = pd.judge("p4", d)
    assert over == []
    assert tighten == [("heap sram free", better, pd.ALLOWANCE["p4"]["heap sram free"])]
    assert "heap sram free" in pd.tighten_text("p4", tighten)


def test_a_board_with_no_entry_fails_on_what_it_measured():
    over, tighten = pd.judge("no_such_board", {"heap sram free": -1.0, "sram usb": None})
    assert over == [("heap sram free", -1.0, None, "#389")] and tighten == []
    assert "no allowance for no_such_board" in pd.over_text("no_such_board", over)


def test_a_part_the_board_lacks_is_absent_from_its_entry_and_its_metrics():
    assert "sram usb" not in pd.ALLOWANCE["guition_s3"]
    lacks = {"sram usb": pp.metric(None, "KiB", pp.LOWER, n=1, sram=True)}
    start = dict(probe(heap_sram_free=100.0), **lacks)
    end = dict(probe(heap_sram_free=99.0), **lacks)
    got = pd.metrics(start, end)
    assert "drift sram usb" not in got and "drift heap psram outside gc" not in got
    assert got["drift heap sram free"]["value"] == -1.0


def test_what_the_vm_kept_is_recorded_before_it_is_held_to_anything():
    """The `kept ` metrics have no allowance: the board's first values warm its
    history, and from perf_pass.WARM on a heap that keeps an area more fails."""
    start = probe(heap_gc_held=2048.0)
    def now(v, i):
        return rec("c%d" % i, "2026-12-%02dT00:00" % (i + 1), metrics=pd.metrics(
            start, probe(heap_gc_held=2048.0 + v), pd.KEPT))
    name = pd.KEPT + "heap gc held"
    old = [now(0.0, i) for i in range(pp.WARM)]
    assert pp.verdict([], now(2048.0, 9), name)["flag"] not in pp.FAILS
    assert pp.verdict(old, now(2048.0, 9), name)["flag"] in pp.FAILS
    assert pp.verdict(old, now(0.0, 9), name)["flag"] == ""


def test_a_drift_the_end_lost_is_none_so_the_gate_reads_it_lost():
    start = probe(heap_sram_free=100.0)
    end = {"heap sram free": pp.metric(None, "KiB", pp.HIGHER, n=1)}
    assert pd.metrics(start, end)["drift heap sram free"]["value"] is None


def test_every_entry_holds_every_metric_but_the_parts_its_board_lacks():
    for board, entry in pd.ALLOWANCE.items():
        missing = [n for n in pd.NAMES if n not in entry and not n.startswith("sram ")]
        assert not missing, (board, missing)
        assert set(entry) - {"before"} <= set(pd.NAMES), board


# -- the gate over the drift metrics --------------------------------------------


def rec(commit, date, drift=None, metrics=None, worse=()):
    r = pp.record("guition_s3", dict(metrics or {}), commit,
                  protocol=pp.protocol(pp.PASS))
    r["date"] = date
    if drift is not None:
        r["drift"] = drift
    r["worse"] = list(worse)
    return r


def history(free):
    return [rec("c%02d" % i, "2026-12-0%dT%02d:00:00" % (1 + i // 24, i % 24),
                drift={"heap sram free": v, "ledger psram free": -651.0,
                       "heap gc held": 0.0})
            for i, v in enumerate(free)]


def test_the_gate_reads_the_drift_of_records_from_before_the_metric():
    records = history([-63.0, -62.5, -63.2, -63.0, -62.8])
    now = rec("new", "2026-12-06T00:00:00")
    now["metrics"] = pd.metrics(probe(heap_sram_free=100.0), probe(heap_sram_free=37.0))
    v = pp.verdict(records, now, "drift heap sram free")
    assert v["baseline"] == -63.0 and v["flag"] == ""
    now["metrics"] = pd.metrics(probe(heap_sram_free=100.0), probe(heap_sram_free=30.0))
    assert pp.verdict(records, now, "drift heap sram free")["flag"] == pp.WORSE


def test_a_step_inside_its_floor_is_no_move():
    records = history([-63.0] * 5)
    now = rec("new", "2026-12-06T00:00:00")
    now["metrics"] = pd.metrics(probe(heap_sram_free=100.0), probe(heap_sram_free=34.0))
    assert pp.verdict(records, now, "drift heap sram free")["flag"] == ""


def test_a_gc_area_grown_or_not_is_no_move_and_a_second_is():
    records = history([-63.0] * 5)
    for held, flag in ((512.0, ""), (1536.0, pp.WORSE)):
        now = rec("new", "2026-12-06T00:00:00")
        now["metrics"] = pd.metrics(probe(heap_gc_held=1000.0),
                                    probe(heap_gc_held=1000.0 + held))
        assert pp.verdict(records, now, "drift heap gc held")["flag"] == flag, held


def test_a_failed_drift_is_never_its_own_baseline():
    records = history([-63.0] * 5)
    records += [rec("bad%d" % i, "2026-12-05T1%d:00:00" % i,
                    metrics=pd.metrics(probe(heap_sram_free=100.0),
                                       probe(heap_sram_free=20.0)),
                    worse=["drift heap sram free"]) for i in range(6)]
    now = rec("new", "2026-12-06T00:00:00")
    now["metrics"] = pd.metrics(probe(heap_sram_free=100.0), probe(heap_sram_free=20.0))
    v = pp.verdict(records, now, "drift heap sram free")
    assert v["baseline"] == -63.0 and v["flag"] == pp.WORSE


# -- the cycle ----------------------------------------------------------------------


def memory(**kib):
    """A memory read: CYCLE's figures in KiB, `_` for spaces."""
    return {name.replace("_", " "): pp.metric(v, "KiB", pp.HIGHER, n=1)
            for name, v in kib.items()}


QUIET = dict(heap_sram_free=100.0, heap_sram_largest=60.0, heap_psram_free=4000.0,
             heap_psram_largest=3000.0, heap_gc_held=1024.0, heap_gc_live=300.0,
             lua_heap_sram=0.0, lua_heap_psram=0.0, psram_buffers=50.0,
             code_used=400.0, code_held=200.0, code_free=1000.0)


def test_a_cycle_that_leaves_nothing_is_not_over_and_its_metrics_are_zero():
    reads = [memory(**QUIET)] * 6
    m = pd.cycle_metrics("lua", reads)
    assert set(m) == {"leak lua " + n for n in pd.CYCLE}
    assert all(v["value"] in (0.0, None) for v in m.values())
    assert m["leak lua heap sram free"]["value"] == 0.0
    assert pd.cycle_over(reads) == []


def test_a_code_sector_or_lua_bytes_left_behind_are_over():
    after = dict(QUIET, code_used=404.0, code_free=996.0, lua_heap_sram=6.0,
                 heap_sram_free=98.0)
    over = {n: v for n, v, _f in pd.cycle_over([memory(**QUIET), memory(**after)])}
    assert over == {"code used": 4.0, "code free": -4.0, "lua heap sram": 6.0}


def test_a_leak_is_the_last_read_less_the_best_so_a_pool_let_go_is_none():
    """What the session pooled before the cycle and the cycle let go reads
    no leak (the 63 KiB buffer a full pass reached the cycle with, which a
    subset run never had); what grows read by read is a leak from its
    least."""
    pooled = memory(**dict(QUIET, psram_buffers=113.6, heap_psram_free=3936.4))
    reads = [pooled] + [memory(**QUIET)] * 5
    assert pd.cycle_moves(reads)["psram buffers"] == 0.0
    assert pd.cycle_moves(reads)[pd.PSRAM] == 0.0
    assert pd.cycle_over(reads) == []
    growing = [pooled] + [memory(**dict(QUIET, psram_buffers=50.0 + 2 * i))
                          for i in range(5)]
    assert pd.cycle_moves(growing)["psram buffers"] == 8.0
    assert [n for n, _v, _f in pd.cycle_over(growing)] == ["psram buffers"]
    trace = pd.cycle_trace(growing, ["psram buffers"])
    assert trace == {"psram buffers": [113.6, 50.0, 52.0, 54.0, 56.0, 58.0]}


def test_a_low_water_is_information_never_a_leak():
    reads = [memory(**dict(QUIET, heap_sram_low=80.0)),
             memory(**dict(QUIET, heap_sram_low=40.0))]
    m = pd.cycle_metrics("python", reads)["leak python heap sram low"]
    assert m["value"] == -40.0 and not pp.gated(m)
    assert pd.cycle_over(reads) == []


def test_every_memory_is_a_figure_of_the_cycle():
    """#320's last box: the code area by kind, PSRAM and internal SRAM by
    owner with their free, largest and low, the Python and Lua heaps."""
    for name in ("code used", "code free", "code held", "code python", "code lua",
                 "code aot", "code elf", "heap psram largest", "heap psram low",
                 "heap sram largest", "heap sram low", "heap gc live", "lua heap sram",
                 "lua heap psram", "lua heap services", pd.PSRAM):
        assert name in pd.CYCLE, name
    for kind in pp.PSRAM_KINDS:
        assert "psram " + kind in pd.CYCLE
    for part in pp.SRAM_PARTS:
        assert "sram " + part in pd.CYCLE


def test_psram_moves_net_of_a_gc_area_and_a_gc_area_is_no_leak():
    after = dict(QUIET, heap_psram_free=3488.0, heap_gc_held=1536.0)
    assert pd.cycle_moves([memory(**QUIET), memory(**after)])[pd.PSRAM] == 0.0
    assert pd.cycle_over([memory(**QUIET), memory(**after)]) == []


def test_a_runtime_the_board_lacks_reads_none_never_zero():
    m = pd.cycle_metrics("elf", [])
    assert m and all(v["value"] is None for v in m.values())
    assert pd.cycle_over([]) == []


def test_the_soak_fails_a_figure_past_its_allowance_of_the_boot():
    """THE SOAK (#389): room lost the worse way past its allowance fails, a
    Lua heap left holding fails, a figure either reading lacks holds
    nothing, and every figure is one the soak's lines read."""
    boot = {"heap psram room": 4800.0, "lua heap psram": 0.0, "heap gc largest": None}
    end = {"heap psram room": 2900.0, "lua heap psram": 20.0, "heap gc largest": 10.0}
    over = pd.soak_over(boot, end)
    assert [o[0] for o in over] == ["heap psram room", "lua heap psram"]
    assert "4800 -> 2900" in pd.soak_text(over)
    assert pd.soak_over(boot, {"heap psram room": 4400.0, "lua heap psram": 4.0}) == []
    read = set(pp.room_metrics(None)) | set(pp.heap_metrics("HEAPCAPS")) \
        | set(pp.code_metrics(None)) | set(pp.owners_metrics(None))
    assert set(pd.SOAK) <= read


def test_a_cache_dropped_between_two_lines_is_no_drift():
    """The home's 150 KiB frame made after the heaps were read and before the
    ledger was: the free and the spare are the ledger's one line's, so what the
    other lines saw moves nothing."""
    kib = 1024
    lines = {"heapcaps": "HEAPCAPS sram=0/90000/60000/50000 psram=0/%d/9000/9000 gc=1048576/600000/1"
                         % (5223 * kib),
             "owners": "OWNERS lua_sram=0 lua_psram=0 lua_svc=0 buffers=0 covers=0 psram_cache=%d" % (541 * kib),
             "ledger": "LEDGER psram_free=%d caches=9 cache_bytes=%d spare_bytes=%d spare_pages=0"
                       % (5073 * kib, 691 * kib, 691 * kib)}

    class Board:
        def pyexec(self, src, **kw):
            return ""

        def cmd(self, word, **kw):
            return lines[word]

    st = pp.Stage(Board(), "cores3", "", log=lambda s: None)
    st.kmem = lambda: None
    start = st.session_pages()
    assert start["heap psram free"]["value"] == 5223.0
    assert pd.moves(start, dict(start))[pd.PSRAM] == 0.0
    end = dict(start, **probe(ledger_psram_free=4841.0, ledger_spare=923.0))
    assert pd.moves(start, end)[pd.PSRAM] == 0.0
