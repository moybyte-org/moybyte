"""The pass's perf stage with no board: the record, the history, the noise
band and the comparison a pass prints (tools/perf_pass.py)."""

import json
import os
import re
import sys
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import perf_pass as pp                                          # noqa: E402


@pytest.fixture(autouse=True)
def history_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("MOYBYTE_PERF_DIR", str(tmp_path / "perf"))
    return tmp_path / "perf"


def rec(commit, start=pp.AFTER_SUITE, **metrics):
    return pp.record("tdeck", metrics, commit, tree="t",
                     date="2026-11-15T10:00:00", secs=1.0,
                     protocol=pp.protocol(start))


def fps(v, samples=None):
    return pp.metric(v, "fps", pp.HIGHER, samples or [v, v, v])


def ms(v, samples=None):
    return pp.metric(v, "ms", pp.LOWER, samples or [v, v])


# -- the record ----------------------------------------------------------------


def test_a_record_names_the_run_and_each_metric_carries_unit_and_samples():
    r = pp.record("p4", {"Brick Siege fps": fps(61.04, [60.5, 61.04, 61.5])},
                  "c2d35a0c+", image={"stamp": "c2d35a0c+", "sha256": "ab",
                                      "flashed": True},
                  secs=170.04, conditions={"wifi_held": []}, tree="t")
    assert r["format"] == pp.FORMAT and r["board"] == "p4"
    assert r["commit"] == "c2d35a0c+" and r["image"]["flashed"] is True
    assert r["secs"] == 170.0 and r["date"][:4].isdigit() and "T" in r["date"]
    m = r["metrics"]["Brick Siege fps"]
    assert m == {"value": 61.04, "unit": "fps", "better": "higher", "n": 3,
                 "samples": [60.5, 61.04, 61.5]}
    assert json.loads(json.dumps(r)) == r          # one JSON line a run


def test_a_metric_the_board_could_not_take_is_none_never_zero():
    m = pp.metric(None, "us", pp.LOWER)
    assert m["value"] is None and m["n"] == 0


def test_the_history_is_one_line_a_run_under_the_board_and_skips_garbage(
        history_dir):
    path = pp.append(rec("aaaaaaaa", x=fps(60)))
    assert path == str(history_dir / "tdeck.jsonl")
    with open(path, "a") as f:
        f.write("not json\n")
    pp.append(rec("bbbbbbbb", x=fps(59)))
    got = pp.history("tdeck")
    assert [r["commit"] for r in got] == ["aaaaaaaa", "bbbbbbbb"]
    assert pp.history("p4") == []


def test_the_previous_run_is_the_newest_at_another_commit():
    a, b, c = rec("aaaaaaaa"), rec("bbbbbbbb"), rec("bbbbbbbb")
    c["date"] = "later"
    # c reruns b's commit, so it compares with a, before both.
    assert pp.previous([a, b, c], c) is a
    assert pp.previous([a], rec("aaaaaaaa")) is None
    assert pp.previous([], rec("x")) is None


# -- the protocol ----------------------------------------------------------------


def test_the_previous_run_is_of_the_same_protocol_only():
    suite, fresh = rec("aaaaaaaa"), rec("bbbbbbbb", start=pp.FRESH)
    new = rec("cccccccc")
    assert pp.previous([suite, fresh], new) is suite
    assert pp.previous([fresh], new) is None
    assert pp.previous([suite, fresh], rec("cccccccc", start=pp.FRESH)) is fresh
    # --carts is part of it: a cart measures after the carts before it
    some = pp.record("tdeck", {}, "dddddddd", protocol=pp.protocol(
        pp.AFTER_SUITE, ["Hop Quest"]))
    assert pp.previous([suite, fresh], some) is None
    assert pp.protocol_name(some["protocol"]) == "after-suite (carts: Hop Quest)"


def test_with_no_run_of_its_protocol_the_block_says_so_and_flags_nothing():
    new = rec("bbbbbbbb", **{"heap sram free": pp.metric(100, "KiB", pp.HIGHER)})
    old = rec("aaaaaaaa", start=pp.FRESH,
              **{"heap sram free": pp.metric(250, "KiB", pp.HIGHER)})
    out = pp.block(new, pp.previous([old], new)).splitlines()
    assert "after-suite" in out[0]
    assert "no earlier after-suite run at another commit" in out[0]
    assert "nothing flagged" in out[0] and "WORSE" not in "\n".join(out)
    with pytest.raises(ValueError):
        pp.block(new, old)


def _legacy(commit, date, secs, flashed=None):
    r = rec(commit)
    del r["protocol"]
    r["date"], r["secs"] = date, secs
    if flashed is not None:
        r["image"] = {"stamp": commit, "flashed": flashed}
    return r


def test_a_legacy_record_has_its_protocol_inferred_on_reading():
    for r in [_legacy("a1", "2026-11-15T10:00:00", 200.0, True),    # the pass's stage
              _legacy("b2", "2026-11-15T10:30:00", 200.0, False),   # perf-baseline's
              _legacy("c3", "2026-11-15T10:34:00", 200.0, True),    # begun 40 s after b2
              _legacy("d4", "2026-11-15T11:30:00", 200.0)]:         # says nothing
        pp.append(r)
    pp.append(rec("e5"))
    got = pp.history("tdeck")
    assert [pp.protocol_name(r["protocol"]) for r in got] == [
        "after-suite, inferred", "fresh, inferred", "unknown, inferred",
        "unknown, inferred", "after-suite"]
    assert all(r["protocol"]["inferred"] for r in got[:4])
    # an inferred protocol compares like a recorded one; an unknown never does
    assert pp.previous(got, got[4])["commit"] == "a1"
    assert pp.previous(got, got[2]) is None
    out = pp.block(got[2], None).splitlines()[0]
    assert "its protocol is unknown: compared with nothing" in out


def test_perf_baseline_records_fresh_and_takes_no_other_protocol():
    """A hand run never writes the pass's protocol: its numbers would enter
    the gate's baseline."""
    pp.parser().parse_args(["tdeck", "--image", "x"])
    with pytest.raises(SystemExit):
        pp.parser().parse_args(["tdeck", "--image", "x", "--protocol", "pass"])


# -- the band and the comparison -----------------------------------------------


def test_the_band_is_the_units_default_until_the_samples_spread_wider():
    assert pp.band(fps(60)) == pp.DEFAULT_BAND["fps"]
    assert pp.band(ms(8)) == pp.DEFAULT_BAND["ms"]
    # 50, 60, 70: a MAD of 10 on 60 is 16.7%, times three.
    noisy = fps(60, [50, 60, 70])
    assert pp.band(noisy) == pytest.approx(50.0)
    # Either run's spread widens it.
    assert pp.band(fps(60), noisy) == pytest.approx(50.0)
    # Two samples say nothing about spread.
    assert pp.band(ms(8, [4, 12])) == pp.DEFAULT_BAND["ms"]


@pytest.mark.parametrize("old, new, flag", [
    (fps(60), fps(45), "WORSE"),          # the drop a floor never sees
    (fps(45), fps(60), "better"),
    (fps(60), fps(58), ""),               # inside the 5% band
    (ms(8), ms(12), "WORSE"),             # 8 ms to 12 ms
    (ms(12), ms(8), "better"),
    (ms(3.0), ms(3.4), ""),               # 13% but under the 1 ms floor
    (ms(4.9), ms(5.6), ""),               # an idle loop's 0.1 ms steps
    (fps(60, [40, 60, 80]), fps(45, [40, 45, 50]), ""),   # inside its noise
])
def test_a_move_is_flagged_past_its_band_by_the_metrics_direction(old, new, flag):
    rows = pp.compare(rec("b", x=new), rec("a", x=old))
    assert [r[-1] for r in rows] == [flag]


def test_the_change_is_in_percent_of_the_previous_value():
    (name, m, prev, change, band, flag), = pp.compare(
        rec("b", x=ms(12)), rec("a", x=ms(8)))
    assert (name, prev, change, band) == ("x", 8.0, 50.0, 10.0)


def test_a_metric_new_absent_or_from_zero_is_never_divided_by():
    old = rec("a", idle=fps(0), gone=fps(None))
    new = rec("b", idle=fps(30), gone=fps(None), fresh=ms(4))
    rows = {r[0]: r for r in pp.compare(new, old)}
    assert rows["idle"][3] is None and rows["idle"][5] == "better"
    assert rows["gone"][2] is None and rows["gone"][5] == ""
    assert rows["fresh"][2] is None and rows["fresh"][5] == ""
    rows = pp.compare(new, None)
    assert all(r[2] is None and r[5] == "" for r in rows)


def test_the_block_marks_worse_rows_and_counts_them():
    old = rec("aaaaaaaa", **{"Brick Siege fps": fps(60), "desk idle loop": ms(8)})
    new = rec("bbbbbbbb", **{"Brick Siege fps": fps(45), "desk idle loop": ms(8.1)})
    new["errors"] = {"Jet Teapot": "no OTA signing key"}
    out = pp.block(new, old).splitlines()
    assert out[0].startswith("tdeck perf  (") and "vs aaaaaaaa" in out[0]
    assert out[1].split()[:7] == ["metric", "unit", "value", "n", "prev",
                                  "change", "band"]
    bs = next(ln for ln in out if "Brick Siege fps" in ln)
    assert bs.split()[-7:] == ["45.0", "3", "60.0", "-25.0%", "5%", "<<<",
                               "WORSE"]
    assert next(ln for ln in out if "desk idle loop" in ln).endswith("10%")
    assert "  ! Jet Teapot: no OTA signing key" in out
    assert out[-1] == "  1 metric moved WORSE past its band"


def test_the_block_says_when_the_radio_was_held_in_one_run_and_not_the_other():
    old = rec("aaaaaaaa", **{"heap sram free": pp.metric(54, "KiB", pp.HIGHER)})
    new = rec("bbbbbbbb", **{"heap sram free": pp.metric(14, "KiB", pp.HIGHER)})
    old["conditions"], new["conditions"] = {"wifi_held": []}, {"wifi_held": ["ssh"]}
    out = pp.block(new, old).splitlines()
    assert ("  ! WiFi held by ssh while it measured, by nothing in aaaaaaaa's run: "
            "the station's internal SRAM is in one heap and not the other") in out
    assert "  ! " + pp.radio_text(new, old) in out      # the drift checks' failure says it too
    new["conditions"] = {"wifi_held": []}
    assert pp.radio_text(new, old) == ""
    assert not any("WiFi held" in ln for ln in pp.block(new, old).splitlines())
    del old["conditions"]                   # a run that did not record its holders
    new["conditions"] = {"wifi_held": ["ssh"]}
    assert not any("WiFi held" in ln for ln in pp.block(new, old).splitlines())


def test_the_first_run_says_it_is_the_baseline():
    out = pp.block(rec("aaaaaaaa", x=fps(60)), None).splitlines()
    assert "this is the baseline" in out[0]
    assert next(ln for ln in out if ln.lstrip().startswith("x ")).split()[4] == "-"


# -- the meters' readings --------------------------------------------------------


def test_idle_reads_give_drawn_fps_and_the_collectors_stops():
    # (ticks_ms, drawn, (collections, pause us, longest since last read))
    reads = [(1000, 100, (5, 900, 0)), (3000, 160, (6, 1400, 500)),
             (5000, 220, (6, 1400, 0)), (7000, 280, (8, 2600, 700))]
    m = pp.idle_metrics(reads)
    assert m["desk idle fps"]["value"] == 30.0 and m["desk idle fps"]["n"] == 3
    # Three collections over six seconds.
    assert m["desk idle gc collections"]["value"] == 30.0
    assert m["desk idle gc collections"]["unit"] == "/min"
    assert m["desk idle gc longest pause"]["value"] == 700


def test_a_build_without_gc_pauses_reports_absent_not_zero():
    reads = [(1000, 100, None), (3000, 160, None), (5000, 220, None)]
    m = pp.idle_metrics(reads)
    assert m["desk idle gc collections"]["value"] is None
    assert m["desk idle gc longest pause"]["value"] is None
    assert m["desk idle fps"]["value"] == 30.0


def test_heapcaps_reads_as_kib_and_an_absent_heap_stays_absent():
    line = ("HEAPCAPS psram=8388608/4194304/2097152/1048576 "
            "sram=307200/102400/40960/20480 dma=-  gc=2097152/1048576/3")
    m = pp.heap_metrics(line)
    assert m["heap sram free"]["value"] == 100.0
    assert m["heap sram largest"]["value"] == 40.0
    assert m["heap psram free"]["value"] == 4096.0
    assert m["heap gc held"]["value"] == 2048.0
    assert m["heap gc live"]["better"] == pp.LOWER
    m = pp.heap_metrics("HEAPCAPS psram=- sram=- dma=- gc=-")
    assert all(v["value"] is None for v in m.values())


def test_the_largest_block_moves_by_more_than_one_tlsf_class_before_it_flags():
    """A largest free block reads in TLSF size classes: one class step at its
    size (8 KiB at 160 KiB) is inside its band, two are a move."""
    assert pp.tlsf_step_kib(160.0) == 8.0 and pp.tlsf_step_kib(168.0) == 8.0
    assert pp.tlsf_step_kib(100.0) == 4.0 and pp.tlsf_step_kib(300.0) == 16.0
    assert pp.tlsf_step_kib(None) == 0.0

    def largest(kib):
        return "HEAPCAPS psram=- sram=307200/240000/%d/180000 dma=- gc=-" % (kib * 1024)

    def rec(i, kib):
        return pp.record("p4", pp.heap_metrics(largest(kib)), "c%07d" % i,
                         date="2026-11-%02dT10:00:00" % (i + 1), protocol=pp.protocol(pp.PASS))
    recs = [rec(i, 168) for i in range(6)]
    for kib, flag in ((160, False), (152, True)):
        now = rec(9, kib)
        v = pp.verdict(recs, now, "heap sram largest")
        assert (v["flag"] == "WORSE") is flag, (kib, v)
    assert pp.heap_metrics(largest(40))["heap sram largest"]["min_move"] == pp.SRAM_MIN_MOVE


def test_a_turned_screen_is_gated_against_its_own_history_alone():
    """A board upright has no rotation's buffer: its probe is held to earlier
    upright runs, and a board's own runs never to them."""
    def rec(i, value, turned):
        return pp.record("guition_p4", {"sram display": pp.metric(value, "KiB", pp.LOWER)},
                         "%08x" % i, date="2026-12-%02dT10:00:00" % (i + 1),
                         protocol=pp.protocol(pp.PASS, turned=turned))
    own = [rec(i, 0.34, False) for i in range(6)]
    up = rec(9, None, True)
    assert pp.verdict(own, up, "sram display")["flag"] == "warming"
    assert pp.lost(own, up, ["sram"]) == []
    assert pp.verdict(own, rec(9, None, False), "sram display")["flag"] == pp.LOST
    assert pp.protocol(pp.PASS) == pp.protocol(pp.PASS, turned=False)
    assert "turned" in pp.protocol_name(up["protocol"])


@pytest.mark.parametrize("way, turned", [("portrait", True), ("landscape", False)])
def test_a_screen_is_turned_against_the_boards_own_way_up(way, turned):
    b = types.SimpleNamespace(pyval=lambda _e: (way, "landscape"))
    fw = os.path.join(ROOT, "firmware")
    assert pp.is_turned(b, os.path.join(fw, "guition_jc8012p4a1c")) is turned
    assert pp.is_turned(b, os.path.join(fw, "lilygo_t_deck_plus_mainline")) is False


def test_each_perf_line_takes_the_loop_line_of_its_period():
    lines = ["PERF cart=Sakura fps=30/60 busy=2ms",
             "LOOP n=120 ms=2.4 inputs=0.1 sleep=14.0",
             "Moybyte 1234 PERF cart=Sakura fps=30/60 busy=2ms",
             "PERF cart=Sakura fps=30/60 busy=3ms",
             "LOOP n=120 ms=2.6 inputs=0.1 sleep=14.0",
             "noise"]
    got = pp.pair_loop(lines)
    assert [g["loop_ms"] for g in got] == [2.4, None, 2.6]
    assert [g["cart"] for g in got] == ["Sakura"] * 3


def test_a_frame_is_the_loop_work_behind_one_drawn_frame():
    # A paced cart: two loop frames of 2.4 ms each per drawn frame.
    assert pp.frame_ms({"fps": (30.0, 60.0), "loop_ms": 2.4}) == pytest.approx(4.8)
    # No LOOP line: PERF's whole-ms busy= stands in.
    assert pp.frame_ms({"fps": (60.0, 60.0), "busy": 9.0, "loop_ms": None}) == 9.0
    # Nothing drawn: no frame to cost.
    assert pp.frame_ms({"fps": (0.0, 60.0), "loop_ms": 1.0}) is None


def test_a_loop_that_spins_between_frames_has_no_frame_cost():
    # A run in the kernel's front: 1619 loop frames a second, 30 drawn, no
    # sleep -- LOOP's 0.6 ms is the spin's, and 0.6 * 1619 / 30 is the period.
    s = {"fps": (30.0, 1619.0), "loop_ms": 0.6}
    assert pp.spins(s) and pp.frame_ms(s) is None
    assert not pp.spins({"fps": (30.0, 60.0)})


def test_perf_samples_give_drawn_fps_and_frame_ms():
    samples = [{"fps": (60.0, 60.0), "loop_ms": 9.0},
               {"fps": (58.0, 58.0), "loop_ms": 11.0},
               {"fps": (59.0, 59.0), "loop_ms": None, "busy": None}]
    m = pp.perf_metrics(samples, "window drag")
    assert m["window drag fps"]["value"] == 59.0
    assert m["window drag frame"]["value"] == round((9.0 * 60 + 11.0 * 58) / 118, 2)
    assert m["window drag frame"]["n"] == 2


def test_a_frame_over_samples_of_unequal_cost_is_their_work_over_their_frames():
    # A turning teapot: 40 ms frames for one sample, 50 ms for the next.
    samples = [{"fps": (25.0, 25.0), "loop_ms": 40.0},
               {"fps": (20.0, 20.0), "loop_ms": 50.0}]
    m = pp.perf_metrics(samples, "Jet Teapot uncapped")
    assert m["Jet Teapot uncapped frame"]["value"] == round(2000.0 / 45, 2)


def test_the_history_keeps_the_metrics_in_the_order_they_were_taken():
    names = ["desk idle fps", "heap sram free", "Brick Siege fps", "Brick Siege frame"]
    pp.append(rec("aaaaaaaa", **{n: fps(1) for n in names}))
    assert list(pp.history("tdeck")[0]["metrics"]) == names


# -- the gate -------------------------------------------------------------------


def _pass(commit, date, fps, samples=None):
    return pp.record("tdeck", {"Brick Siege fps": pp.metric(
        fps, "fps", pp.HIGHER, samples or [fps, fps, fps])}, commit,
        date=date, protocol=pp.protocol(pp.PASS))


def _history(values):
    return [_pass("c%07d" % i, "2026-11-%02dT10:00:00" % (i + 1), v)
            for i, v in enumerate(values)]


def test_a_board_with_fewer_than_five_runs_warms_and_flags_nothing():
    recs = _history([60.0] * (pp.WARM - 1))
    now = _pass("ffffffff", "2026-11-30T10:00:00", 30.0)
    v = pp.verdict(recs, now, "Brick Siege fps")
    assert v["flag"] == "warming" and v["baseline"] is None and v["n"] == pp.WARM - 1


def test_the_baseline_is_the_median_of_the_last_ten_at_other_commits():
    recs = _history([10.0] * 5 + [60.0] * 10)
    now = _pass("ffffffff", "2026-11-30T10:00:00", 60.0)
    same = _pass("ffffffff", "2026-11-29T10:00:00", 1.0)    # this image's rerun
    base, vals = pp.baseline(recs + [same], now, "Brick Siege fps")
    assert base == 60.0 and len(vals) == pp.BASE_N and 1.0 not in vals


def test_a_move_past_the_band_is_worse_by_its_direction():
    recs = _history([60.0] * 6)
    assert pp.verdict(recs, _pass("f", "2026-12-01", 50.0), "Brick Siege fps")["flag"] == "WORSE"
    assert pp.verdict(recs, _pass("f", "2026-12-01", 70.0), "Brick Siege fps")["flag"] == "better"
    assert pp.verdict(recs, _pass("f", "2026-12-01", 58.0), "Brick Siege fps")["flag"] == ""


def test_the_band_widens_with_the_historys_spread_and_the_runs_own():
    noisy = _history([50.0, 60.0, 70.0, 55.0, 65.0, 60.0])
    m = pp.metric(60.0, "fps", pp.HIGHER, [60.0, 60.0, 60.0])
    assert pp.gate_band(m, [r["metrics"]["Brick Siege fps"]["value"] for r in noisy]) > 25
    m = pp.metric(60.0, "fps", pp.HIGHER, [40.0, 60.0, 80.0])
    assert pp.gate_band(m, [60.0] * 6) > 90


def test_an_accept_restarts_the_baseline_from_the_runs_after_it():
    recs = _history([60.0] * 6)
    acc = [pp.accept_record("tdeck", "Brick Siege fps", "#66: the batched blit",
                            date="2026-11-06T12:00:00")]
    v = pp.verdict(recs, _pass("f", "2026-12-01", 45.0), "Brick Siege fps", accepts=acc)
    assert v["flag"] == "warming" and v["n"] == 0
    acc = [pp.accept_record("tdeck", "*", "#66", date="2026-11-06T12:00:00")]
    assert pp.verdict(recs, _pass("f", "2026-12-01", 45.0), "Brick Siege fps",
                      accepts=acc)["flag"] == "warming"


def test_an_accept_is_its_own_line_that_no_reader_takes_for_a_run(tmp_path):
    path = str(tmp_path / "tdeck.jsonl")
    pp.append(_pass("aaaaaaaa", "2026-11-01T10:00:00", 60.0), path)
    pp.append(pp.accept_record("tdeck", "*", "#66"), path)
    assert [r["commit"] for r in pp.history("tdeck", path)] == ["aaaaaaaa"]
    assert [r["metric"] for r in pp.history("tdeck", path, accepts=True)] == ["*"]


def test_internal_sram_has_its_own_floor_where_psram_keeps_the_units():
    """A 12 KiB internal move is a move; the KiB unit's 32 KiB floor read the
    Guition P4's USB host as none."""
    recs = [pp.record("p4", {"heap sram free": pp.metric(115.0, "KiB", pp.HIGHER, n=1, sram=True),
                             "heap psram free": pp.metric(20000.0, "KiB", pp.HIGHER, n=1)},
                      "c%07d" % i, date="2026-11-%02dT10:00:00" % (i + 1),
                      protocol=pp.protocol(pp.PASS)) for i in range(6)]
    now = pp.record("p4", {"heap sram free": pp.metric(103.0, "KiB", pp.HIGHER, n=1, sram=True),
                           "heap psram free": pp.metric(19980.0, "KiB", pp.HIGHER, n=1)},
                    "ffffffff", date="2026-12-01T10:00:00", protocol=pp.protocol(pp.PASS))
    got = pp.gate(now, recs, [])
    assert got["heap sram free"]["flag"] == "WORSE"
    assert got["heap psram free"]["flag"] == ""


def test_the_sram_line_reads_as_parts_and_a_missing_part_is_absent():
    line = ("SRAM total=266883 free=120119 largest=38912 low=39540 unnamed=52147 "
            "radio=10495 usb=- audio=0 display=45397 vm=16725 kernel=6658 "
            "system=15342 tasks=mp_task:vm:16725,tiT:radio:3409")
    got, tasks = pp.sram_metrics(line)
    assert got["sram usb"]["value"] is None
    assert got["sram audio"]["value"] == 0
    assert round(got["sram radio"]["value"], 1) == 10.2
    assert got["sram radio"]["min_move"] == pp.SRAM_MIN_MOVE
    assert tasks == [("mp_task", "vm", 16725), ("tiT", "radio", 3409)]
    assert pp.sram_metrics("SRAM -") == ({}, [])
    assert "sram kalloc" not in got                 # an image that keeps no table


def test_what_our_own_allocator_holds_in_internal_sram_is_in_the_record():
    """No part names it, so 1.5 KB that moved to the boot read as free memory
    gone and nobody's: the record has it, and the pass says it moved."""
    line = ("SRAM total=227328 free=118044 largest=77824 low=83394 unnamed=23480 radio=6052 "
            "usb=0 audio=348 display=44380 vm=20818 kernel=348 system=13291 kalloc=%d "
            "sites=%s tasks=mp_task:vm:20818")
    was = pp.sram_metrics(line % (0, ""))[0]
    now = pp.sram_metrics(line % (1512, "42012345:936:1,42012399:576:1"))[0]
    assert now["sram kalloc"]["value"] == 1.48 and not pp.gated(now["sram kalloc"])
    assert pp.sram_moves({"metrics": now}, {"metrics": was}) == [("kalloc", 1.48)]


def test_the_block_names_the_internal_sram_parts_that_moved():
    def r(commit, usb):
        return pp.record("p4", {"sram usb": pp.metric(usb, "KiB", pp.LOWER, n=1, sram=True),
                                "sram vm": pp.metric(16.0, "KiB", pp.LOWER, n=1, sram=True)},
                         commit, protocol=pp.protocol(pp.PASS))
    text = pp.block(r("bbbbbbbb", 13.0), r("aaaaaaaa", 1.0))
    assert "internal SRAM since aaaaaaaa: usb +12.0 KiB" in text
    assert "vm" not in text.split("internal SRAM since", 1)[1]


def test_the_suite_takes_a_reading_past_its_band_again_and_fails_only_on_two(
        tmp_path, monkeypatch):
    """tests/glass/perf.py's gate: a first reading past the band is taken
    again by the phase that took it; a second inside the band passes, a
    second past it fails."""
    monkeypatch.setenv("MOYBYTE_PERF_DIR", str(tmp_path))
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from glass import perf
    monkeypatch.setattr(perf.glass, "BOARD", "tdeck")
    for i in range(6):
        pp.append(_pass("c%07d" % i, "2026-11-%02dT10:00:00" % (i + 1), 60.0))

    class St:
        def __init__(self, readings):
            self.metrics, self.errors, self.phases, self.conditions = {}, {}, {}, {}
            self.readings = list(readings)

        def _phase(self, label, fn):
            fn()

        def cart(self):
            self.metrics["Brick Siege fps"] = pp.metric(
                self.readings.pop(0), "fps", pp.HIGHER, [1, 1, 1])

    for readings, worse in (([40.0, 59.0], 0), ([40.0, 41.0], 1)):
        st = St(readings)
        taken = perf.Taken(st)
        taken.phase("Brick Siege", st.cart)
        assert len(perf.gate(st, taken)) == worse
        assert st.readings == []


def test_the_probe_takes_a_desk_reading_again_before_its_cart(tmp_path, monkeypatch):
    """tests/glass/perf.py's probe: a desk reading past its band is taken
    again before the probe's cart runs (a cart leaves its speaker up), and
    the gate sets the two readings beside the band without a third."""
    monkeypatch.setenv("MOYBYTE_PERF_DIR", str(tmp_path))
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from glass import perf
    monkeypatch.setattr(perf.glass, "BOARD", "tdeck")
    monkeypatch.setattr(perf, "RUN", perf.Run())
    for i in range(6):
        pp.append(pp.record("tdeck", {"heap sram free": pp.metric(
            240.0, "KiB", pp.HIGHER, n=1, sram=True)}, "c%07d" % i,
            date="2026-11-%02dT10:00:00" % (i + 1), protocol=pp.protocol(pp.PASS)))

    class St:
        def __init__(self, readings):
            self.metrics, self.errors, self.phases, self.conditions = {}, {}, {}, {}
            self.readings = list(readings)
            self.order = []

        def _phase(self, label, fn):
            self.order.append(label)
            fn()

        def heap(self):
            self.metrics["heap sram free"] = pp.metric(
                self.readings.pop(0), "KiB", pp.HIGHER, n=1, sram=True)

        def desk_idle(self): pass
        def room(self): pass
        def sram(self): pass
        def code(self): pass
        def owners(self): pass
        def ledger(self): pass
        def kmem(self): pass
        def desk_loop(self): pass
        def cart(self, name): pass

    for readings, worse in (([200.0, 239.0], 0), ([200.0, 201.0], 1), ([240.0], 0)):
        st = St(readings)
        taken = perf.Taken(st)
        perf.probe(st, taken, perf.past_band)
        cart = st.order.index(perf.PROBE_CART)
        assert st.order.count("heap") == len(readings)
        assert st.order.index("heap", st.order.index("heap") + 1 if len(readings) > 1 else 0) < cart
        assert len(perf.gate(st, taken)) == worse
        assert st.readings == [] and st.order.count("heap") == len(readings)


def test_the_ledger_line_gates_its_counts_lower_and_informs_its_table():
    """The LEDGER line (runtime/boot/dev_channel.py's ledger_line): the
    ledger's refusals, cache refusals, drops, strays and stale entries each
    gate LOWER; the gc's growth stall and the table's high-water mark are
    information; a figure the build lacks is None, never 0."""
    from runtime.dev_channel import ledger_line

    class Mem:
        KINDS = 2

        def stats(self):
            return (100, 50, 2560, 40, 90, 12, 14, 3, 1, 0, 7, 70000, 0, 2, 5, 3072)

        def kind_name(self, k):
            return ("procs", "media")[k]

        def held(self, k):
            return 1000 * (k + 1)

    class Gc:
        def grows(self):
            return (9, 4, 12345, 3000)

    line = ledger_line(Mem(), Gc())
    assert line.startswith("LEDGER psram_free=100 psram_largest=50 table_cap=2560")
    assert "procs=1000 media=2000 grows=9 added=4 grow_us=12345 grow_max_us=3000" in line
    got = pp.ledger_metrics(line)
    assert got["ledger refused"]["value"] == 3 and got["ledger drops"]["value"] == 7
    assert got["ledger stale"]["value"] == 2
    assert got["gc grow stall"]["value"] == 12345 and got["gc grow stall longest"]["value"] == 3000
    assert not pp.gated(got["gc grow stall"]) and not pp.gated(got["gc grow stall longest"])
    assert got["ledger caches"]["value"] == 3.0 and not pp.gated(got["ledger caches"])
    assert all(m["better"] == pp.LOWER for m in got.values())
    assert not pp.gated(got["ledger table high"]) and pp.gated(got["ledger drops"])
    bare = pp.ledger_metrics(ledger_line(Mem(), None))
    assert bare["gc grow stall"]["value"] is None and bare["ledger drops"]["value"] == 7
    assert all(m["value"] is None for m in pp.ledger_metrics(ledger_line(None)).values())
    assert all(m["value"] is None for m in pp.ledger_metrics(None).values())


# -- a regression fails until it is fixed or accepted ---------------------------


def test_a_regression_is_never_its_own_baseline():
    """The metrics a suite failed on are its record's `worse`, which no later
    baseline takes: a drop sits WORSE on every pass, however many there are,
    until it is fixed or accepted (the Waveshare's window drag went 46 -> 0
    and became its own baseline after three runs, 2026-12-02)."""
    recs = _history([46.0] * 5)
    for i in range(8):
        r = _pass("d%07d" % i, "2026-11-2%dT10:00:00" % i, 20.0)
        r["worse"] = ["Brick Siege fps"]
        recs.append(r)
    now = _pass("ffffffff", "2026-11-30T10:00:00", 20.0)
    v = pp.verdict(recs, now, "Brick Siege fps")
    assert v["baseline"] == 46.0 and v["flag"] == pp.WORSE
    unmarked = _history([46.0] * 5) + [_pass("d%07d" % i, "2026-11-2%dT10:00:00" % i, 20.0)
                                       for i in range(8)]
    assert pp.verdict(unmarked, now, "Brick Siege fps")["baseline"] == 20.0


def test_an_accept_takes_a_regression_as_the_new_baseline():
    recs = _history([46.0] * 5)
    for i in range(6):
        r = _pass("d%07d" % i, "2026-11-2%dT10:00:00" % i, 20.0)
        recs.append(r)
    recs[-6]["worse"] = ["Brick Siege fps"]
    acc = [pp.accept_record("tdeck", "Brick Siege fps", "#1: intended",
                            date="2026-11-20T12:00:00")]
    now = _pass("ffffffff", "2026-11-30T10:00:00", 20.0)
    v = pp.verdict(recs, now, "Brick Siege fps", accepts=acc)
    assert v["baseline"] == 20.0 and v["flag"] == ""


def test_a_metric_with_a_baseline_that_measured_nothing_is_lost():
    recs = _history([46.0] * 5)
    now = pp.record("tdeck", {"Brick Siege fps": pp.metric(None, "fps", pp.HIGHER)},
                    "ffffffff", date="2026-11-30T10:00:00", protocol=pp.protocol(pp.PASS))
    assert pp.verdict(recs, now, "Brick Siege fps")["flag"] == pp.LOST
    warm = pp.verdict(recs[:2], now, "Brick Siege fps")
    assert warm["flag"] == "warming", "nothing to lose without a baseline"


def test_a_metric_whose_own_error_stands_is_lost():
    """A cart's frame that a spinning loop leaves out of the record, on a
    board that has measured it: its error is the metric's, not the cart's."""
    def run(i, frame, errors=None):
        got = {"Sakura Lua fps": pp.metric(30.0, "fps", pp.HIGHER)}
        if frame:
            got["Sakura Lua frame"] = pp.metric(frame, "ms", pp.LOWER)
        return pp.record("cores3", got, "c%07d" % i, date="2026-11-%02dT10:00:00" % (i + 1),
                         errors=errors, protocol=pp.protocol(pp.PASS))
    recs = [run(i, 33.0) for i in range(6)]
    spun = {"Sakura Lua frame": "the loop spins"}
    assert pp.gate(run(9, None, spun), recs, [])["Sakura Lua frame"]["flag"] == pp.LOST
    never = [run(i, None, spun) for i in range(6)]
    assert "Sakura Lua frame" not in pp.gate(run(9, None, spun), never, [])


def test_a_metric_that_did_not_move_is_kept_by_its_name(tmp_path):
    """The file holds what moved since the board's last record; reading it
    gives every record whole, in the last one's order, and the gate holds a
    count that has been 0 all along to 0."""
    path = str(tmp_path / "tdeck.jsonl")

    def run(i, drops, free, **more):
        got = {"ledger drops": pp.metric(drops, "count", pp.LOWER, n=1),
               "heap free": pp.metric(free, "KiB", pp.HIGHER, n=1),
               "retro": pp.metric(None, "fps", pp.HIGHER, n=0)}
        got.update(more)
        return pp.record("tdeck", got, "c%07d" % i, date="2026-11-%02dT10:00:00" % (i + 1),
                         protocol=pp.protocol(pp.PASS))
    recs = [run(i, 0, 100.0 + i) for i in range(6)]
    recs.append(run(6, 2, 105.0, new=pp.metric(1, "count", pp.LOWER)))
    recs.append(run(7, 0, 105.0))
    for r in recs:
        pp.append(r, path)
    with open(path) as f:
        kept = [sorted(json.loads(ln)["metrics"]) for ln in f]
    assert kept[1] == ["heap free"] and kept[6] == ["ledger drops", "new"] and kept[7] == ["ledger drops"]
    back = pp.history("tdeck", path)
    assert back == recs and [list(r["metrics"]) for r in back] == [list(r["metrics"]) for r in recs]
    now = run(9, 3, 105.0)
    assert pp.gate(now, back, [])["ledger drops"]["flag"] == pp.WORSE
    text = pp.block(now, back[-1], pp.gate(now, back, []))
    assert "ledger drops" in text and "retro" not in text and "2 more the same as in c0000007" in text


def test_an_ungated_metric_reports_its_move_and_never_fails():
    """An information-only metric (pp.INFO) is shown beside its baseline,
    and neither a move past the band nor a reading of nothing fails it."""
    def run(commit, date, ms):
        return pp.record("c3_zero", {"zero page root": pp.metric(
            ms, "ms", pp.LOWER, [ms] * 3, gated=False)}, commit, date=date,
            protocol=pp.protocol(pp.PASS))
    recs = [run("c%07d" % i, "2026-11-%02dT10:00:00" % (i + 1), 40.0) for i in range(6)]
    v = pp.verdict(recs, run("ffffffff", "2026-11-30T10:00:00", 120.0), "zero page root")
    assert v["flag"] == pp.INFO and v["baseline"] == 40.0 and v["change"] == 200.0
    gone = run("ffffffff", "2026-11-30T10:00:00", None)
    assert pp.verdict(recs, gone, "zero page root")["flag"] == pp.INFO
    failed = pp.record("c3_zero", {}, "ffffffff", date="2026-11-30T10:00:00",
                       errors={"zero page": "no answer"}, protocol=pp.protocol(pp.PASS))
    assert pp.gate(failed, recs, []) == {}
    assert [r[-1] for r in pp.compare(recs[-1], recs[-2])] == [pp.INFO]
    assert pp.metric(1.0, "ms", pp.LOWER) == {k: v for k, v in pp.metric(
        1.0, "ms", pp.LOWER, gated=False).items() if k != "gated"}


def test_a_metric_its_last_ten_runs_read_nothing_for_gates_nothing():
    nothing = [pp.record("tdeck", {"Brick Siege fps": pp.metric(None, "fps", pp.HIGHER)},
                         "n%07d" % i, date="2026-11-20T10:%02d:00" % i,
                         protocol=pp.protocol(pp.PASS))
               for i in range(pp.BASE_N)]
    recs = _history([46.0] * 5) + nothing
    now = pp.record("tdeck", {"Brick Siege fps": pp.metric(None, "fps", pp.HIGHER)},
                    "ffffffff", date="2026-11-30T10:00:00", protocol=pp.protocol(pp.PASS))
    v = pp.verdict(recs, now, "Brick Siege fps")
    assert v["flag"] == "warming" and v["n"] == 0, v
    recs = _history([46.0] * 5) + nothing[:pp.BASE_N - pp.WARM]
    assert pp.verdict(recs, now, "Brick Siege fps")["flag"] == pp.LOST


def test_a_failed_phase_loses_the_metrics_it_measured_before_and_the_block_says_so():
    recs = _history([46.0] * 5)
    now = pp.record("tdeck", {}, "ffffffff", date="2026-11-30T10:00:00",
                    errors={"Brick Siege": "the cart never started",
                            "Hop Quest": "not a run tile on this board's home"},
                    protocol=pp.protocol(pp.PASS))
    assert pp.lost(recs, now, ["Brick Siege", "Hop Quest"]) == ["Brick Siege fps"]
    v = pp.gate(now, recs, [])
    assert v["Brick Siege fps"]["flag"] == pp.LOST and v["Brick Siege fps"]["unit"] == "fps"
    out = pp.block(now, recs[-1], v)
    row = next(ln for ln in out.splitlines() if ln.lstrip().startswith("Brick Siege fps"))
    assert row.endswith("<<< LOST: measured nothing")
    assert "1 metric with a baseline measured nothing" in out


class _DragBoard:
    """A board whose drag verb plays and whose PERF lines say what it drew."""

    def __init__(self, drawn):
        self.lines = []
        self.drawn = drawn

    def state(self, *a, **k):
        return {"order": ["desktop", "settings"]}

    def cmd(self, line, wait_for=None, timeout=None):
        if line.startswith("drag"):
            for _ in range(5):
                self.lines += ["PERF cart=- fps=%d/60 busy=9ms" % self.drawn,
                               "LOOP n=120 ms=9.0 inputs=0.1 sleep=1.0"]
            self.lines.append("REMOTE drag done")
            return "REMOTE drag win=settings cx=1 cy=1 frames=300 step=6"
        return "REMOTE " + line

    def wait_line(self, text, timeout):
        return next((ln for ln in self.lines if text in ln), None)

    def drain(self, secs):
        pass

    def pyexec(self, *a, **k):
        pass


@pytest.mark.parametrize("drawn", [0, 46])
def test_a_window_drag_that_drew_nothing_is_an_error_not_zero_fps(drawn):
    st = pp.Stage(_DragBoard(drawn), "p4", "/nonexistent", log=lambda s: None)
    st.chip = False
    st._phase("window drag", st.drag)
    if drawn:
        assert st.metrics["window drag fps"]["value"] == 46.0
        assert "window drag" not in st.errors
    else:
        assert "window drag fps" not in st.metrics
        assert st.errors["window drag"].startswith("the drag drew no frame")


def test_the_drift_starts_with_the_speaker_up_and_the_record_does_not():
    """The speaker's start is not a session's leak: the drift's start is read
    with it up, and the probe's own figures stay the booted desk's."""
    class B:
        up = False

        def pyval(self, expr, timeout=None):
            assert "moy_audio" in expr and "start()" in expr
            B.up = True
            return 1

        def cmd(self, line, wait_for=None, timeout=None):
            free = 200000 - 33000 * B.up
            if line == "heapcaps":
                return "HEAPCAPS psram=- sram=307200/%d/%d/180000 dma=- gc=-" % (free, free // 2)
            return "SRAM total=266883 free=%d largest=38912 low=39540 unnamed=52147" % free

    st = pp.Stage(B(), "p4", "/nonexistent", log=lambda s: None)
    st.heap()
    booted = st.metrics["heap sram free"]["value"]
    got = st.session_sram()
    assert booted == pytest.approx(200000 / 1024, abs=0.1) == st.metrics["heap sram free"]["value"]
    assert got["heap sram free"]["value"] == pytest.approx(167000 / 1024, abs=0.1)
    assert got["heap sram largest"]["value"] < st.metrics["heap sram largest"]["value"]


def test_the_suite_runs_a_failed_phase_again_and_fails_it_where_it_measured_before(
        tmp_path, monkeypatch):
    """tests/glass/perf.py's gate: a phase that failed where its metrics have
    a baseline is run once more; failing twice fails the check and names its
    metrics in the record's `worse`, which the next baseline skips. A phase
    with no history fails nothing."""
    monkeypatch.setenv("MOYBYTE_PERF_DIR", str(tmp_path))
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from glass import perf
    monkeypatch.setattr(perf.glass, "BOARD", "tdeck")
    for i in range(6):
        pp.append(_pass("c%07d" % i, "2026-11-%02dT10:00:00" % (i + 1), 46.0))

    class St(pp.Stage):
        def __init__(self, ok):
            self.metrics, self.errors, self.phases, self.conditions = {}, {}, {}, {}
            self.log = lambda s: None
            self.ok = list(ok)

        def drag(self):
            if not self.ok.pop(0):
                raise RuntimeError("the drag drew no frame")
            self.metrics["Brick Siege fps"] = pp.metric(46.0, "fps", pp.HIGHER, [46.0])

        def other(self):
            raise RuntimeError("not a run tile on this board's home")

    for ok, worse in (([False, True], []), ([False, False], ["Brick Siege fps"])):
        monkeypatch.setattr(perf, "RUN", perf.Run())
        st = St(ok)
        taken = perf.Taken(st)
        taken.phase("Brick Siege", st.drag)
        taken.phase("Hop Quest", st.other)
        got = perf.gate(st, taken)
        assert [n for n, *_ in got] == worse and st.ok == []
        assert perf.record()["worse"] == worse
        assert "Hop Quest" in st.errors
    assert "measured nothing" in perf.worse_text(got)


# -- the boot animation ----------------------------------------------------------


# The Guition P4's boots of one image, 2026-12-05 (BOOT_ANIM_SPEC's comment).
GP4_BOOTS = [(35.7, 11, 76, 59076, 20131), (35.4, 10, 57, 56460, 20451),
             (35.2, 12, 76, 58983, 20296), (36.0, 10, 57, 56491, 20316),
             (36.0, 10, 57, 56705, 20356), (36.0, 10, 57, 56848, 20305)]


def _anim(fps, dropped, gap, draw_max, draw_avg, done=True):
    return {"frames": 127, "fps": fps, "dropped": dropped, "gap_ms_max": gap,
            "draw_us_max": draw_max, "draw_us_avg": draw_avg, "played_ms": 3857,
            "gap_at_ms": 601, "owed": 1, "chime": 0, "fails": 0, "lit_ms": 357,
            "done": done}


def _boot_rec(commit, date, anim):
    return pp.record("guition_p4", pp.boot_anim_metrics(anim), commit, date=date,
                     protocol=pp.protocol(pp.PASS))


def _boot_history():
    return [_boot_rec("c%07d" % i, "2026-11-%02dT10:00:00" % (i + 1), _anim(*b))
            for i, b in enumerate(GP4_BOOTS)]


def test_the_boot_animation_is_five_metrics_each_with_its_direction():
    got = pp.boot_anim_metrics(_anim(35.7, 11, 76, 59076, 20131))
    assert {n: (m["value"], m["unit"], m["better"]) for n, m in got.items()} == {
        "boot anim fps": (35.7, "fps", pp.HIGHER),
        "boot anim dropped": (11.0, "frames", pp.LOWER),
        "boot anim gap": (76.0, "ms", pp.LOWER),
        "boot anim draw max": (59076.0, "us", pp.LOWER),
        "boot anim draw avg": (20131.0, "us", pp.LOWER)}
    assert all(m["n"] == 1 for m in got.values())


def test_a_boot_that_played_no_animation_reads_none_never_zero():
    got = pp.boot_anim_metrics(None)
    assert len(got) == len(pp.BOOT_ANIM_SPEC)
    assert all(m["value"] is None and m["samples"] == [] for m in got.values())


def test_each_of_the_boards_own_boots_sits_inside_the_band():
    """Every boot of the spread, held to the others' median, flags nothing:
    the gap flipping by one frame slot (57 or 76 ms) included."""
    recs = _boot_history()
    for i, b in enumerate(GP4_BOOTS):
        now = _boot_rec("ffffffff", "2026-12-01T10:00:00", _anim(*b))
        others = recs[:i] + recs[i + 1:]
        assert {n: pp.verdict(others, now, n)["flag"] for n in now["metrics"]} == \
            dict.fromkeys(now["metrics"], ""), b


@pytest.mark.parametrize("name, anim", [
    ("boot anim fps", (31.0, 10, 57, 56700, 20300)),
    ("boot anim dropped", (36.0, 16, 57, 56700, 20300)),
    ("boot anim gap", (36.0, 10, 110, 56700, 20300)),
    ("boot anim draw max", (36.0, 10, 57, 75000, 20300)),
    ("boot anim draw avg", (36.0, 10, 57, 56700, 23000)),
])
def test_a_slower_boot_animation_is_worse_by_each_metric(name, anim):
    now = _boot_rec("ffffffff", "2026-12-01T10:00:00", _anim(*anim))
    flags = {n: pp.verdict(_boot_history(), now, n)["flag"] for n in now["metrics"]}
    assert flags == dict(dict.fromkeys(now["metrics"], ""), **{name: pp.WORSE})


def test_a_boot_that_played_none_where_the_board_played_one_is_lost():
    now = _boot_rec("ffffffff", "2026-12-01T10:00:00", None)
    assert {pp.verdict(_boot_history(), now, n)["flag"] for n in now["metrics"]} == {pp.LOST}


class _BootBoard:
    """A board's `start` field: `start`, or each of `starts` in turn (the
    last kept), one a reading; `drained` the seconds the phase waited."""

    def __init__(self, start, kept=True, starts=None):
        self.start, self.kept = start, kept
        self.starts = list(starts or ())
        self.drained = 0.0

    def state(self, keys=None):
        assert keys == ["start"]
        if self.starts:
            self.start = self.starts.pop(0)
        return {"start": self.start}

    def drain(self, secs):
        self.drained += secs

    def pyval(self, expr, timeout=None):
        assert "boot_anim" in expr
        return self.kept


@pytest.mark.parametrize("start, error", [
    ({"kind": "boot", "anim": _anim(35.7, 11, 76, 59076, 20131)}, None),
    ({"kind": "return", "anim": _anim(35.7, 11, 76, 59076, 20131)}, "not at a boot"),
    ({"kind": "boot", "anim": _anim(35.7, 11, 76, 59076, 20131, done=False)},
     "has not handed back"),
    (None, "no kernel start"),
])
def test_the_boot_animation_is_read_only_at_the_boot(start, error, monkeypatch):
    """A VM started again since the boot (a soft reset) is no boot to read:
    the phase fails and records nothing; so does an animation that has not
    handed back within BOOT_ANIM_WAIT_S."""
    monkeypatch.setattr(pp, "BOOT_ANIM_WAIT_S", 0.0)
    st = pp.Stage(_BootBoard(start), "guition_p4", "/nonexistent", log=lambda s: None)
    st._phase(pp.BOOT_ANIM, st.boot_anim)
    if error is None:
        assert st.metrics["boot anim fps"]["value"] == 35.7
        assert st.conditions["boot_anim"]["played_ms"] == 3857
        assert pp.BOOT_ANIM not in st.errors
    else:
        assert st.metrics == {} and error in st.errors[pp.BOOT_ANIM]


def test_an_animation_still_playing_is_waited_for():
    """The desk answers before the animation has played its length (the
    T-Deck's, and every reading of a boot the gate took again): the phase
    reads it again until it hands back, and records the finished one."""
    board = _BootBoard(None, starts=[
        {"kind": "boot", "anim": _anim(35.7, 11, 76, 40000, 20131, done=False)},
        {"kind": "boot", "anim": _anim(35.7, 11, 76, 50000, 20131, done=False)},
        {"kind": "boot", "anim": _anim(35.7, 11, 76, 59076, 20131)}])
    st = pp.Stage(board, "tdeck", "/nonexistent", log=lambda s: None)
    st._phase(pp.BOOT_ANIM, st.boot_anim)
    assert pp.BOOT_ANIM not in st.errors and board.drained > 0
    assert st.metrics["boot anim draw max"]["value"] == 59076


@pytest.mark.parametrize("kept, why", [(False, "Settings' Boot animation is off"),
                                       (None, "an image without it")])
def test_a_boot_that_played_none_says_why(kept, why):
    st = pp.Stage(_BootBoard({"kind": "boot", "anim": None}, kept), "guition_p4",
                  "/nonexistent", log=lambda s: None)
    st._phase(pp.BOOT_ANIM, st.boot_anim)
    assert {m["value"] for m in st.metrics.values()} == {None}
    assert why in st.conditions["boot_anim"] and pp.BOOT_ANIM not in st.errors


def test_the_boot_animation_taken_again_is_a_boot_of_its_own(tmp_path, monkeypatch):
    """tests/glass/perf.py's boot reading: a first reading inside its band
    boots nothing; one past it is taken again after a reboot, and fails only
    when the second boot's is past it too."""
    monkeypatch.setenv("MOYBYTE_PERF_DIR", str(tmp_path))
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from glass import perf
    import on_glass
    monkeypatch.setattr(perf.glass, "BOARD", "guition_p4")
    monkeypatch.setattr(perf.glass, "arm", lambda b: None)
    for r in _boot_history():
        pp.append(r)
    slow = _anim(30.0, 10, 57, 56700, 20300)
    for boots, worse, n in (([GP4_BOOTS[0]], [], 0), ([slow, GP4_BOOTS[1]], [], 1),
                            ([slow, slow], ["boot anim fps"], 1)):
        boots = [b if isinstance(b, dict) else _anim(*b) for b in boots]
        board = _BootBoard({"kind": "boot", "anim": boots.pop(0)})
        reboots = []

        def reboot(b, board_dir, by=None, board=board, boots=boots):
            reboots.append(1)
            board.start = {"kind": "boot", "anim": boots.pop(0)}
        monkeypatch.setattr(on_glass, "reboot", reboot)
        monkeypatch.setattr(perf, "RUN", perf.Run())
        st = pp.Stage(board, "guition_p4", "/nonexistent", log=lambda s: None)
        taken = perf.Taken(st)
        taken.phase(pp.BOOT_ANIM, perf.boot_reading(st))
        got = perf.gate(st, taken)
        assert [n for n, *_ in got] == worse and boots == []
        assert len(reboots) == n


def test_the_code_line_is_its_metrics_in_kib_and_none_without_an_area():
    import perf_pass as pp
    got = pp.code_metrics("CODE area=1048576 store=524288 used=40960 free=1003520 largest=983040 "
                          "held=8192 held_n=2 n=3 python=8192 lua=32768 aot=0 elf=0")
    assert got["code used"]["value"] == 40.0 and got["code lua"]["value"] == 32.0
    assert got["code largest"]["value"] == 960.0
    assert got["code free"]["better"] == pp.HIGHER
    assert got["code held"]["min_move"] == pp.CODE_MIN_MOVE
    # What is installed is the board's: only the area and the store together
    # are the image's.
    assert [n for n, m in got.items() if pp.gated(m)] == ["code room"]
    assert got["code room"]["value"] == 1536.0
    for line in ("CODE -", None):
        assert all(m["value"] is None for m in pp.code_metrics(line).values())


def test_the_room_line_is_each_heaps_room_in_kib_and_none_where_absent():
    """The ROOM line (#389): PSRAM's room, the gc heap's free and longest
    run; a heap the board lacks, or an image without the word, is None."""
    import perf_pass as pp
    got = pp.room_metrics("ROOM psram=4718592/1048576/3145728 sram=90112/40960 "
                          "gc=524288/131072")
    assert got["heap psram room"]["value"] == 3072.0
    assert got["heap psram room"]["min_move"] == pp.ROOM_PAGES_MOVE
    assert (got["heap gc free"]["value"], got["heap gc largest"]["value"]) == (512.0, 128.0)
    assert all(m["better"] == pp.HIGHER for m in got.values())
    assert pp.gated(got["heap psram room"])
    assert not pp.gated(got["heap gc free"]) and not pp.gated(got["heap gc largest"])
    for line in ("ROOM psram=- sram=1/1 gc=-/-", "REMOTE what?", None):
        assert all(m["value"] is None for m in pp.room_metrics(line).values())
    # every figure the end probe records again is one a probe reads
    probed = set(pp.room_metrics(None)) | set(pp.heap_metrics("HEAPCAPS")) \
        | set(pp.code_metrics(None)) | set(pp.owners_metrics(None))
    assert set(pp.ROOM_END) <= probed


def test_the_owners_line_is_the_lua_heap_and_the_registry():
    import perf_pass as pp
    got = pp.owners_metrics("OWNERS lua_sram=2048 lua_psram=- lua_svc=4096 buffers=10240")
    assert got["lua heap sram"]["value"] == 2.0
    assert got["lua heap psram"]["value"] is None
    assert got["psram buffers"]["value"] == 10.0
    assert got["lua heap services"]["value"] == 4.0
    assert all(got["psram " + k]["value"] is None for k in pp.PSRAM_KINDS)
    kinds = pp.owners_metrics("OWNERS lua_sram=0 lua_psram=0 lua_svc=0 buffers=0 covers=- "
                              "psram_procs=2048 psram_glass=1048576 psram_cache=0")
    assert kinds["psram procs"]["value"] == 2.0 and kinds["psram glass"]["value"] == 1024.0
    assert kinds["psram media"]["value"] is None
    assert not pp.gated(kinds["psram glass"])
    assert kinds["psram ui high"]["value"] is None, "an image with no engine, or from before the mark"
    ui = pp.owners_metrics("OWNERS lua_sram=0 psram_ui=1024 ui_high=3072 ui_sram=512")
    assert [ui[k]["value"] for k in ("psram ui", "psram ui high", "psram ui spilled")] == [1.0, 3.0, 0.5]
    assert not pp.gated(ui["psram ui high"])


def test_the_psram_kinds_are_the_ledgers_but_its_buffers():
    """PSRAM_KINDS is moy_mem.c's KIND_NAMES in its order, but `bufs`, which
    the OWNERS line carries as `buffers`."""
    src = open(os.path.join(ROOT, "native", "moy_kernel", "moy_mem.c")).read()
    names = re.search(r"KIND_NAMES\[MOY_MEM_KINDS\] = \{([^}]*)\}", src).group(1)
    kinds = tuple(n for n in re.findall(r'"(\w+)"', names) if n != "bufs")
    assert kinds == pp.PSRAM_KINDS


def test_the_heap_records_psram_largest_and_low():
    import perf_pass as pp
    got = pp.heap_metrics("HEAPCAPS psram=8388608/4194304/2097152/1048576 "
                          "sram=300000/100000/60000/50000 dma=-  gc=1048576/524288/2")
    assert got["heap psram largest"]["value"] == 2048.0
    assert got["heap psram low"]["value"] == 1024.0


class _MemoryBoard:
    """The replies a cycle's memory read takes, OWNERS naming covers and
    LEDGER the free bytes and the spare."""

    def __init__(self, covers, ledger="LEDGER -"):
        self.replies = {
            "heapcaps": "HEAPCAPS psram=8388608/4194304/2097152/1048576 "
                        "sram=400000/200000/100000/90000 dma=-",
            "owners": "OWNERS lua_sram=0 lua_psram=0 lua_svc=0 buffers=307200 covers=%s"
                      % covers,
            "code": "CODE -",
            "sram": "SRAM total=400000 free=200000 largest=100000 low=90000 unnamed=4096 "
                    "radio=2048 usb=- audio=- display=1024 vm=0 kernel=512 system=0 "
                    "kalloc=0 sites= tasks=",
            "ledger": ledger,
        }

    def cmd(self, line, wait_for=None, timeout=None):
        return self.replies[line]


def test_the_cycles_memory_read_takes_the_cover_cache_out_of_buffers_and_psram():
    """The shelf's cover cache refills after a push's rescan whatever cart ran:
    the cycle reads the registry and PSRAM's free without it."""
    st = pp.Stage(_MemoryBoard(262144), "p4", "/nonexistent", log=lambda s: None)
    got = st.memory()
    assert got["psram buffers"]["value"] == 300.0 - 256.0
    assert got["heap psram free"]["value"] == 4096.0 + 256.0
    bare = pp.Stage(_MemoryBoard("-"), "p4", "/nonexistent", log=lambda s: None).memory()
    assert bare["psram buffers"]["value"] == 300.0
    assert bare["heap psram free"]["value"] == 4096.0
    assert got["sram radio"]["value"] == 2.0 and got["sram usb"]["value"] is None


def test_the_cycles_memory_read_counts_the_spare_as_free_and_no_held_cache():
    """The home's kept frame, gone under a cart and made again after the close,
    reads the same before and after; a cache somebody holds is memory in use."""
    def free(psram, held, spare):
        line = "LEDGER psram_free=%d cache_bytes=%d spare_bytes=%d" % (
            psram * 1024, (held + spare) * 1024, spare * 1024)
        st = pp.Stage(_MemoryBoard("-", line), "p4", "/nonexistent", log=lambda s: None)
        return st.memory()["heap psram free"]["value"]
    assert free(4096, 288, 0) == free(4096 - 304, 288, 304) == 4096.0
    assert free(4096 - 304, 288 + 304, 0) == 4096.0 - 304


class _Board:
    """What `Stage._compiled` asks of a board: its expressions and commands,
    in order."""

    def __init__(self):
        self.said = []

    def pyval(self, expr, timeout=None, strict=False):
        self.said.append(expr)
        return False

    def cmd(self, line, wait_for=None, timeout=None):
        self.said.append(line)


def _pushes(monkeypatch, b, fresh=True):
    """push_cart's verbs on `b`, each said in order."""
    import push_cart
    monkeypatch.setattr(push_cart, "push_folder",
                        lambda _b, _d, local, folder: b.said.append(("push", local)) or fresh)
    monkeypatch.setattr(push_cart, "drop_folders",
                        lambda _b, folders: b.said.append(("drop", list(folders))))
    monkeypatch.setattr(push_cart, "consent_take",
                        lambda _b: b.said.append("take") or ("row", {}))
    monkeypatch.setattr(push_cart, "consent_give_back",
                        lambda _b, before: b.said.append(("give back", before)))


def test_jet_is_measured_on_the_wasm_cart_then_on_the_native_module_and_the_consent_put_back(
        monkeypatch):
    b = _Board()
    _pushes(monkeypatch, b)
    st = pp.Stage(b, "tdeck", "firmware/x", log=lambda *a: None)
    took = []
    monkeypatch.setattr(st, "cart", lambda title, label, n, tier=None:
                        took.append((label, b.said[-1], tier)))
    st._compiled("/tmp/jet", "/tmp/jet_dual")
    opt = pp.COMPILED_OPT
    # the wasm metric's cart carries no native module: a cart carrying both
    # keeps the VM for its run, so its wasm run is not the history's; the
    # native metric is the native module's run, or none
    assert took == [("Jet Teapot uncapped", "uncap 1", None),
                    ("Jet Teapot native uncapped", opt, "elf")]
    assert b.said.index(("push", "/tmp/jet")) < b.said.index(("push", "/tmp/jet_dual"))
    assert b.said[0] == "take"
    assert b.said[-3:] == ["uncap 0", ("drop", [pp.COMPILED_FOLDER]),
                           ("give back", ("row", {}))]


def test_a_chip_with_no_native_build_measures_the_wasm_module_alone(monkeypatch):
    b = _Board()
    _pushes(monkeypatch, b, fresh=False)
    st = pp.Stage(b, "c3_zero", "firmware/x", log=lambda *a: None)
    took = []
    monkeypatch.setattr(st, "cart", lambda title, label, n, tier=None: took.append(label))
    st._compiled("/tmp/jet")
    assert took == ["Jet Teapot uncapped"]
    assert not any("consent" in str(s) or s == "take" for s in b.said)
    assert not any(isinstance(s, tuple) and s[0] == "drop" for s in b.said)


def test_a_cycle_whose_cart_the_store_cannot_hold_is_absent_and_says_why(monkeypatch):
    """A card board on its internal store: the cart's push is refused with
    what it needs and what the store has free, and the runtime's cycle
    measures nothing (None) and says why, instead of failing the check."""
    import push_cart

    def full(_b, _d, local, folder):
        raise push_cart.StoreFull("the cart does not fit: it needs 1.0 MB more "
                                  "and the store at /moy has 0.5 MB free")
    monkeypatch.setattr(push_cart, "push_folder", full)
    st = pp.Stage(_Board(), "elecrow_p4", "firmware/x", log=lambda *a: None)
    monkeypatch.setattr(st, "cycle", lambda *a: pytest.fail("a cart not pushed was cycled"))
    st._cycle_pushed("wasm", pp.COMPILED, pp.COMPILED_FOLDER, "/tmp/jet")
    why = st.conditions["cycle_absent"]["wasm"]
    assert "needs 1.0 MB more" in why and "0.5 MB free" in why
    leak = [m for k, m in st.metrics.items() if k.startswith("leak wasm")]
    assert leak and all(m["value"] is None for m in leak)


@pytest.mark.parametrize("ran", ["wasm", None])
def test_a_run_on_another_tier_than_asked_is_not_measured(monkeypatch, ran):
    import p4_perf

    class B(_Board):
        def pyval(self, expr, timeout=None, strict=False):
            self.said.append(expr)
            return ran if "verdict" in expr else False

        def leave_cart(self):
            self.said.append("leave")

    b = B()
    st = pp.Stage(b, "cores3", "firmware/x", log=lambda *a: None)
    monkeypatch.setattr(p4_perf, "measure", lambda *a, **k: {
        "title": "Jet Teapot", "fps": 16.0, "n": 4})
    with pytest.raises(RuntimeError, match="not measured"):
        st.cart("Jet Teapot", "Jet Teapot native uncapped", 2, tier="elf")
    assert "Jet Teapot native uncapped fps" not in st.metrics
    assert b.said[-1] == "leave"


def test_the_modal_arm_times_the_menus_first_frame_and_gives_frame_back(tmp_path, monkeypatch):
    """`modal open`'s arm, run on a host console as the dev channel runs it
    on a board: the next frame opens the system menu, and the next after a
    second arm closes it, each timed into `ws._modal_us`, and `ws.frame` is
    the console's own again after it."""
    import time
    from ws_helpers import build_desktop_ws
    ws = build_desktop_ws(tmp_path)
    ws.frame(1 / 30)
    monkeypatch.setattr(time, "ticks_us", lambda: int(time.monotonic() * 1e6), raising=False)
    monkeypatch.setattr(time, "ticks_diff", lambda a, b: a - b, raising=False)
    exec(pp._MODAL_ARM, {"ws": ws})
    assert ws.sysmenu.open and ws._modal_us is None
    ws.frame(1 / 30)
    assert ws._modal_us is not None and ws._modal_us >= 0
    assert "frame" not in vars(ws)
    exec(pp._MODAL_ARM, {"ws": ws})                # the close, timed the same way
    assert not ws.sysmenu.open and ws._modal_us is None
    ws.frame(1 / 30)
    assert ws._modal_us is not None and "frame" not in vars(ws)


class _ConsoleBoard:
    """A host console behind the driver's verbs, on a clock of its own: each
    loop frame costs what `cost(ms since the run)` says, in ms."""

    def __init__(self, ws, clock, cost):
        self.ws, self.clock, self.cost, self.g, self.t0 = ws, clock, cost, {"ws": ws}, 0.0
        ws._g = self.g

    def leave_cart(self):
        pass

    def state(self):
        return {}

    def cmd(self, line, wait_for=None, timeout=None):
        assert self.ws.home.launch_named(line[len("run "):])
        self.t0 = self.clock[0]
        return "REMOTE " + line

    def drain(self, secs):
        end = self.clock[0] + secs * 1000
        while self.clock[0] < end:
            ms = self.cost(self.clock[0] - self.t0)
            self.ws.frame(ms / 1000)
            self.clock[0] += ms

    def pyexec(self, code, strict=False):
        exec(code, self.g)

    def pyval(self, expr, timeout=None, strict=False):
        return eval(expr, {"ws": self.ws})


@pytest.mark.parametrize("late", (0.0, 1.5))
def test_climb_is_what_a_frame_costs_more_late_in_its_run(tmp_path, monkeypatch, late):
    """The board's half run on a host console: the frames that drew, early
    and late, the collection's spike among them in neither median, and
    `ws.frame` the console's own again after."""
    import time
    from ws_helpers import build_desktop_ws
    ws = build_desktop_ws(tmp_path)
    clock = [5000.0]
    monkeypatch.setattr(time, "ticks_us", lambda: int(clock[0] * 1000), raising=False)
    monkeypatch.setattr(time, "ticks_diff", lambda a, b: a - b, raising=False)
    b = _ConsoleBoard(ws, clock, lambda ms: 50.0 if ms % 5000 < 17 else 17.0 + late * (ms > 10000))
    st = pp.Stage(b, "guition_s3", "/nonexistent", log=lambda s: None)
    st.climb("Star Catcher")
    m = st.metrics["Star Catcher climb"]
    assert m["value"] == pytest.approx(late, abs=0.01) and m["samples"][0] == pytest.approx(17.0, abs=0.01)
    assert not pp.gated(m) and "frame" not in vars(ws)


# -- THE REGION (native/moy_kernel/memory_lifetimes_2026-12.md, THE GUARDS) ------------------


def test_kpool_size_is_the_kernel_s():
    """The pool is a MOY_KPOOL_SHARE'th of PSRAM in whole 4 KiB pages, and
    at least MOY_KPOOL_BYTES, as moy_kernel_reserve sizes it."""
    assert pp.kpool_size(8 << 20) == 128 << 10
    assert pp.kpool_size(32 << 20) == 512 << 10
    assert pp.kpool_size(2 << 20) == 64 << 10
    assert pp.kpool_size((8 << 20) - 3 * 1024) == ((8 << 20) - 3 * 1024) // 64 & ~4095


def test_kmem_metrics_read_the_pool_and_none_without_one():
    got = pp.kmem_metrics(((200 * 1024, 3), [(0x42000010, 8192, 1)], 8 << 20))
    assert got["kpool size"]["value"] == 128.0
    assert got["kpool high"]["value"] == 200.0
    assert got["kpool misses"]["value"] == 3
    assert not any(pp.gated(m) for m in got.values())
    assert got["kpool high less ring"]["value"] is None and pp.kpool_spare(got) is None
    got = pp.kmem_metrics(((432 * 1024, 0, 480 * 1024, 400 * 1024), [], 8 << 20))
    assert (got["kpool high"]["value"], got["kpool high less ring"]["value"]) == (432.0, 400.0)
    assert pp.kpool_spare(got) == (400.0, 400.0)
    c3 = pp.kmem_metrics((None, None, 0))
    assert pp.kpool_spare(c3) is None
    assert all(m["value"] is None for m in c3.values())
    assert all(m["value"] is None for m in pp.kmem_metrics(None).values())


def test_census_names_and_sums_a_function_s_sites():
    rows = [(0x10, 4096, 1, 0), (0x14, 8192, 2, 0), (0x20, 5000, 1, 0), (0x30, 4096, 1, 0)]
    names = {0x10: "font_load", 0x14: "font_load", 0x20: "??"}
    assert pp.census(rows, names) == {"font_load": [12288, 3, 0], "20": [5000, 1, 0],
                                      "30": [4096, 1, 0]}


def test_residue_is_what_grew_and_what_appeared():
    start = {"a": [4096, 1, 0], "b": [8192, 1, 0], "c": [4096, 1, 0]}
    end = {"a": [8192, 2, 0], "b": [8192, 1, 0], "d": [4096, 1, 0]}
    assert pp.residue(start, end) == ["a", "d"]
    assert pp.residue(start, start) == []


def test_the_census_waits_for_the_desks_cover_warm(monkeypatch):
    """The census is read once the desk has warmed its covers: the cover
    cache's files are BUFS blocks, and a census read mid-warm lacks the ones
    loaded after it, which the next census names as a session's residue."""
    import prof_sample

    class B(_Board):
        warm = 2

        def pyval(self, expr, timeout=None, strict=False):
            self.said.append(expr)
            if expr == pp.COVERS_WARM:
                self.warm -= 1
                return self.warm >= 0
            return ((1, 0), [(0x10, 8192, 1, 0)], 8 << 20, None)

        def drain(self, secs):
            self.said.append("drain")

    b = B()
    monkeypatch.setattr(prof_sample, "site_names", lambda d, ras: ({0x10: "mem_buf"}, None))
    st = pp.Stage(b, "tdeck", "firmware/x", log=lambda *a: None)
    st.kmem()
    assert b.said == [pp.COVERS_WARM, "drain", pp.COVERS_WARM, "drain", pp.COVERS_WARM,
                      pp.KMEM_READ]
    assert st.sites == {"mem_buf": [8192, 1, 0]}


def test_residue_leaves_the_gc_heaps_areas_to_their_drift():
    """The gc heap's areas grow by the gc's rule, which `heap gc held`'s
    drift holds: no residue."""
    start = {"gc_try_add_heap": [2030352, 7, 0]}
    end = {"gc_try_add_heap": [2031312, 7, 0], "a": [4096, 1, 0]}
    assert pp.residue(start, end) == ["a"]


def test_residue_leaves_out_the_caches_the_ledger_may_drop():
    """Block by block: a site whose caches grew is no residue, and one that
    kept a block beside them is."""
    start = {"px_cache": [614400, 3, 614400]}
    assert pp.residue(start, {"px_cache": [1264640, 6, 1264640]}) == []
    assert pp.residue(start, {"px_cache": [1264640, 6, 957440]}) == ["px_cache"]
    assert pp.residue(start, {"px_cache": [614400, 3, 307200]}) == ["px_cache"]


def _probe(free, room, caches, spare=None, pages=None):
    out = {"heap psram free": free, "heap psram room": room, "ledger caches": caches}
    if spare is not None:
        out.update({"ledger spare": spare, "ledger spare pages": pages})
    return {k: pp.metric(v, "KiB", pp.HIGHER, n=1) for k, v in out.items()}


def test_the_ends_free_counts_the_spare_and_no_held_cache():
    """A Guition S3's end with 1,337 KiB of caches: free as if the spare ones
    were dropped, a held one counted as memory in use, and the room and the
    largest block as they lie, information. The probe's own stay as read."""
    st = _probe(3503.0, 1984.0, 1337.0, 1237.0, 1152.0)
    st["heap psram largest"] = pp.metric(544.0, "KiB", pp.HIGHER, n=1)
    got = pp.end_metrics(st, ("heap psram free", "heap psram room", "heap psram largest",
                              "code free"))
    assert {n: m["value"] for n, m in got.items()} == {
        "end heap psram free": 4740.0, "end heap psram room": 1984.0,
        "end heap psram largest": 544.0}
    assert [n for n, m in got.items() if pp.gated(m)] == ["end heap psram free"]
    assert st["heap psram free"]["value"] == 3503.0 and pp.gated(st["heap psram room"])


class _RoomBoard:
    """A board whose caches hold `held` KiB of whole pages until the drop."""

    def __init__(self, room, held):
        self.kib, self.held, self.said, self.left = room, held, [], 0

    def pyval(self, expr, **_kw):
        self.said.append(expr)
        if expr == pp.DROP_CACHES:
            self.kib, self.held = self.kib + self.held, 0
        return self.left

    def cmd(self, word, **_kw):
        self.said.append(word)
        return "ROOM psram=4880720/1933312/%d sram=89683/31744 gc=655232/75357" % (
            self.kib * 1024)


def _room_end(room, held, commit="new", board="cores3", grown=0.0):
    """A record with the end's room, read off a board whose caches hold `held`."""
    b = _RoomBoard(room, held)
    st = pp.Stage(b, board, "firmware/x", log=lambda *a: None)
    st.room_dropped()
    assert b.said == [pp.DROP_CACHES, "room", "chaos off"], "dropped first, then read"
    r = rec(commit)
    r["metrics"] = pp.end_metrics(st.metrics, (pp.ROOM_DROPPED,), grown)
    assert list(r["metrics"]) == [ROOM] and pp.gated(r["metrics"][ROOM])
    return r


ROOM = pp.END + pp.ROOM_DROPPED


def test_the_room_a_load_finds_is_read_once_the_caches_are_gone():
    """Two long sessions of 2026-12-23: 2,240 and 2,112 KiB as the caches
    lay, 3,712 and 3,584 with them dropped. More caches at the end fail
    nothing, nor does an area the gc heap took; blocks that stay between the
    free ones do: at once by one reading, on cores3 by the median of three."""
    olds = [_room_end(2240 - 64 * (i % 3), 1472, "c%07d" % i) for i in range(6)]
    for room, held, grown in ((2112, 1472, 0.0), (544, 3168, 0.0), (2240, 960, 512.0)):
        v = pp.verdict(olds, _room_end(room, held, grown=grown), ROOM)
        assert v["flag"] == "", (room, held, v)
    first = _room_end(2240, 600, "lost1")
    second = _room_end(2240, 600, "lost2")
    got = pp.verdict(olds, first, ROOM)
    assert got["flag"] == pp.ONE and got["flag"] not in pp.FAILS
    assert pp.verdict(olds + [first], second, ROOM)["flag"] == pp.WORSE
    for board in ("tdeck", "guition_s3", "p4"):
        olds = [_room_end(2240 - 64 * (i % 3), 1472, "c%07d" % i, board) for i in range(6)]
        assert pp.verdict(olds, _room_end(2240, 600, board=board), ROOM)["flag"] == pp.WORSE


def test_a_reading_judged_over_three_runs_is_never_silent():
    """One past the band is said beside what it is judged by, and one with
    too few runs, or none since an accept, says it is not judged yet."""
    olds = [_room_end(2240, 1472, "c%07d" % i) for i in range(6)]
    for i, r in enumerate(olds):
        r["date"] = "2026-12-2%dT00:00:00" % i
    low = _room_end(2240, 600)
    low["date"] = "2026-12-30T00:00:00"
    assert pp.notes(low, pp.gate(low, olds, [])) == [
        "heap psram room dropped 2840 against 3712, one reading; judged over 3: 3712"]
    fine = _room_end(2240, 1472)
    assert pp.notes(fine, pp.gate(fine, olds, [])) == []
    for had, accepts, readings, base in (
            (olds[:1], [], 2, 1), (olds[:4], [], 3, 4),
            (olds, [{"metric": ROOM, "date": "2026-12-26T00:00:00"}], 1, 0)):
        v = pp.gate(low, had, accepts)
        assert v[ROOM]["flag"] == pp.WARMING
        assert pp.notes(low, v) == [
            "heap psram room dropped 2840, not judged yet: %d of the 3 readings it is judged by, "
            "%d of the 5 runs its baseline needs" % (readings, base)]
    one = _room_end(2240, 600, board="tdeck")
    assert pp.notes(one, pp.gate(one, olds[:2], [])) == [
        "heap psram room dropped 2840, not judged yet: 2 of the 5 runs its baseline needs"]


def test_a_drop_that_left_caches_is_no_reading_and_the_lever_goes_back():
    b = _RoomBoard(2240, 1472)
    b.left = 65536
    with pytest.raises(RuntimeError, match="65536"):
        pp.Stage(b, "guition_s3", "firmware/x", log=lambda *a: None).room_dropped()
    assert b.said == [pp.DROP_CACHES, "chaos off"]


def test_the_gate_reads_an_older_records_end_with_its_caches():
    """A record from before the spare was told apart holds its end's raw
    free: judged with its caches, so a leak is WORSE from the first run and
    more caches are not."""
    def old(i):
        r = rec("c%07d" % i)
        r["metrics"] = {"end heap psram free": pp.metric(4142.0, "KiB", pp.HIGHER, n=1),
                        "session ledger caches": pp.metric(702.0, "KiB", pp.LOWER, n=1)}
        return r
    olds = [old(i) for i in range(6)]
    for free, spare, flag in ((3503.0, 1337.0, ""), (3503.0, 702.0, pp.WORSE)):
        now = rec("new")
        now["metrics"] = dict(pp.end_metrics(_probe(free, 0.0, 1337.0, spare, 0.0),
                                             ("heap psram free",)),
                              **{"session ledger spare": pp.metric(spare, "KiB", pp.LOWER, n=1)})
        v = pp.verdict(olds, now, "end heap psram free")
        assert v["baseline"] == 4844.0 and v["flag"] == flag, v


def test_an_area_the_gc_heap_took_is_not_judged_again_in_the_ends_free():
    """cores3 on 2026-12-31 and 2027-01-01: one 512 KiB area more than the
    sessions before it took is the drift's finding (`drift heap gc held`) and
    no second one here; as much PSRAM lost beside the heap is WORSE."""
    name = pp.END + pp.SPARED

    def end(commit, free, grown, told=True):
        r = rec(commit)
        m = pp.end_metrics(_probe(free, 0.0, 0.0, 0.0, 0.0), (pp.SPARED,), grown)
        if not told:                    # a record from before the areas were counted
            m = {name: pp.metric(free, "KiB", pp.HIGHER, n=1)}
        r["metrics"] = dict(m, **{pp.GROWN: pp.metric(grown, "KiB", pp.LOWER, n=1),
                                  "session ledger spare": pp.metric(0.0, "KiB", pp.LOWER, n=1)})
        return r
    for told in (False, True):
        olds = [end("c%07d" % i, 5268.85, 511.54, told) for i in range(6)]
        for free, grown, flag in ((4758.24, 1024.0, ""), (4660.79, 1024.0, ""),
                                  (4758.24, 511.54, pp.WORSE), (4246.24, 1024.0, pp.WORSE)):
            v = pp.verdict(olds, end("new", free, grown), name)
            assert v["baseline"] == 5780.39 and v["flag"] == flag, (told, free, grown, v)


def test_residue_verdict_fails_both_ways():
    assert pp.residue_verdict(["a", "d"], ("a", "d")) == ([], [])
    assert pp.residue_verdict(["a", "d"], ("a", "e")) == (["d"], ["e"])


def test_a_zero_s_look_reads_the_region():
    """The Zero's look (zero_glass.OWNED) prints the pool, the census, PSRAM's
    total and the run kinds in one line; a C3's reads None."""
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    import zero_glass as Z
    assert pp.KMEM_READ in Z.OWNED
    said = ("CODE None\nLUA 0\nKMEM ((4096, 0, 65536), [(1, 4096, 1, 0)], 8388608, "
            "(0, [(2, 64, 3)]), [0, 0, 0])\n")
    km = Z.owned(said)["kmem"]
    assert km == ((4096, 0, 65536), [(1, 4096, 1, 0)], 8388608, (0, [(2, 64, 3)]), [0, 0, 0])
    assert pp.late(km, {2: "run_alloc"}) == (0, [("run_alloc", 64, "RUN")])
    assert pp.ended_alive(pp.late(km, {})[1]) == [("2", 64, "RUN")]
    assert pp.kmem_metrics(km)["kpool size"]["value"] == 64.0
    c3 = Z.owned("KMEM (None, None, 0, (0, []), None)\n")["kmem"]
    assert c3 == (None, None, 0, (0, []), None)
    assert pp.late(c3, {}) == (0, []) and pp.late((None, None, 0, None), {}) is None


class _LedgerBoard:
    """A board's ledger counts (moy_mem.stats()) and uptime, read the way
    tests/glass/perf.py's forcing and subtract_forced read them."""

    def __init__(self):
        self.drops, self.up_ms, self.t = 0, 60_000, 1_000_000.0

    def pyval(self, expr, strict=False, timeout=None):
        if "ticks_ms" in expr:
            return self.up_ms % (1 << 30)
        st = [0] * 21
        st[10] = self.drops
        return tuple(st[i] for i in (7, 9, 10)) if "lambda s" in expr else tuple(st)

    def wait(self, secs):
        self.t += secs
        self.up_ms += int(secs * 1000)

    def reboot(self):
        self.drops, self.up_ms = 0, 0
        self.wait(20)


def _session_drops(board, monkeypatch, end_drops):
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from glass import perf
    monkeypatch.setattr(perf, "RUN", perf.Run())
    monkeypatch.setattr(perf.time, "time", lambda: board.t)
    with perf.forcing(board):
        board.drops += 3
        board.wait(5)
    return perf


def test_forced_counts_of_a_boot_the_board_left_are_not_subtracted(monkeypatch):
    """A check's forced drops (perf.forcing) come out of the session's count
    only while the board is still in the boot they were made in: a reboot
    after them (test_compiled's in-place loader reboots after the posted
    shortfall) starts the ledger's counts again, and subtracting them then
    read every full suite's `session ledger drops` as -3."""
    board = _LedgerBoard()
    perf = _session_drops(board, monkeypatch, 3)
    board.wait(600)
    metrics = {"session ledger drops": pp.metric(3, "count", pp.LOWER, n=1)}
    perf.subtract_forced(metrics, board, "session ")
    assert metrics["session ledger drops"]["value"] == 0

    board = _LedgerBoard()
    perf = _session_drops(board, monkeypatch, 3)
    board.reboot()
    board.wait(600)
    metrics = {"session ledger drops": pp.metric(0, "count", pp.LOWER, n=1)}
    perf.subtract_forced(metrics, board, "session ")
    assert metrics["session ledger drops"]["value"] == 0
    assert perf.RUN.conditions["forced"] == {"refused": 0, "cache_refused": 0, "drops": 3}

    board = _LedgerBoard()
    perf = _session_drops(board, monkeypatch, 3)
    metrics = {"session ledger drops": pp.metric(1, "count", pp.LOWER, n=1)}
    perf.subtract_forced(metrics, board, "session ")
    assert metrics["session ledger drops"]["value"] is None, "a count below zero"
    assert "forced 3" in perf.RUN.errors["session ledger drops"]
    period = (1 << 30) / 1000.0
    assert perf.same_boot(1000.0, 1000.0 + period + 1.0)     # the uptime wrapped
    assert not perf.same_boot(1000.0, 1030.0)                 # a reset


def test_the_refusals_by_design_are_counted_by_name(monkeypatch):
    """The home's kept picture, a bar's strip and a card's cover, asked for to
    take or do without (perf.refused_by_design): refused for want of free bytes they come
    out of the session's count and stand in the record by name. Every other
    holder's refusal stays, and theirs for any other reason."""
    import types
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from glass import perf
    monkeypatch.setattr(perf, "RUN", perf.Run())
    monkeypatch.setattr(perf.glass, "has", lambda what: what != "windowed")
    perf.RUN.start = {}
    free, piece = "PSRAM's free bytes", "PSRAM's largest block"
    mem = types.SimpleNamespace(n=0, said="", STRIP=6, SNAPSHOT=2, COVER=8, stats=lambda: (0,) * 9 + (mem.n, 0),
                                why=lambda: mem.said)

    def ask(why):
        if why:
            mem.n += 1
            mem.said = "moy_mem: a cache of 9 bytes refused (%s): free 1" % why

    class Canvas:
        why = None

        def new_cache(self, w, h, order):
            ask(self.why)

        def cache_bytes(self, n, order):
            ask(self.why)
    home = types.ModuleType("launcher_layer")
    home._remade = ask
    monkeypatch.setitem(sys.modules, "launcher_layer", home)
    monkeypatch.setitem(sys.modules, "moy_mem", mem)
    ws = types.SimpleNamespace(sys_canvas=Canvas())

    class Board(_LedgerBoard):
        def pyval(self, expr, strict=False, timeout=None):
            if "launcher_layer" in expr:            # a reply is a copy
                return eval(repr(eval(expr)))
            return super().pyval(expr, strict, timeout)

        def pyexec(self, src, strict=False, timeout=None):
            exec(src, {"ws": ws})
            return True
    board = Board()
    monkeypatch.setattr(perf.time, "time", lambda: board.t)
    assert perf.refused_by_design(board) == 0             # the counts begin
    for why in (free, None, free, piece):
        home._remade(why)
    for ws.sys_canvas.why, order in ((free, mem.STRIP), (None, mem.STRIP), (piece, mem.STRIP),
                                     (free, mem.SNAPSHOT)):
        ws.sys_canvas.new_cache(320, 28, order)
    ask(free)                                             # letters', from the C
    assert not perf.RUN.covers_owed
    ws.sys_canvas.why = free
    ws.sys_canvas.cache_bytes(9, mem.COVER)
    assert perf.refused_by_design(board) == 4 and perf.RUN.covers_owed and perf.refused_by_design(board) == 0
    metrics = {"session ledger cache refusals": pp.metric(mem.n, "count", pp.LOWER, n=1)}
    perf.subtract_forced(metrics, board, "session ")
    assert mem.n == 8 and metrics["session ledger cache refusals"]["value"] == 4
    assert perf.RUN.conditions["refused_by_design"] == {
        perf.HOME_KEPT: 2, perf.BAR_STRIP: 1, perf.COVERS: 1}


def test_a_launch_s_drops_are_the_launch_s(monkeypatch):
    """What the caches gave a launch comes out of the session's drops, by its
    title, and the cards are looked at after it (perf.launching); a drop
    before it or after stays the session's."""
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from glass import perf

    class Board(_LedgerBoard):
        def pyval(self, expr, strict=False, timeout=None):
            return self.drops if expr.endswith("stats()[10]") else super().pyval(expr, strict, timeout)
    board = Board()
    monkeypatch.setattr(perf, "RUN", perf.Run())
    monkeypatch.setattr(perf.time, "time", lambda: board.t)
    board.drops = 2
    with perf.launching(board, "Jet"):
        board.wait(5)
    assert not perf.RUN.covers_owed and "dropped_by_launch" not in perf.RUN.conditions
    with perf.launching(board, "Doom"):
        board.drops += 24
        board.wait(60)
    board.drops += 1
    metrics = {"session ledger drops": pp.metric(board.drops, "count", pp.LOWER, n=1),
               "session ledger refused": pp.metric(1, "count", pp.LOWER, n=1)}
    perf.subtract_forced(metrics, board, "session ")
    assert [m["value"] for m in metrics.values()] == [3, 1]
    assert perf.RUN.conditions["dropped_by_launch"] == {"Doom": 24} and perf.RUN.covers_owed


def test_the_session_s_drops_and_timers_are_told_by_check(monkeypatch):
    """The record says which check the ledger's drops and cache refusals fell
    in, less nothing across a reset, and which wakes each check left standing
    (perf.spent_by); one that changed neither has no row."""
    import types
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from glass import perf
    monkeypatch.setattr(perf, "RUN", perf.Run())
    monkeypatch.setattr(perf.glass, "has", lambda what: True)
    mem = types.SimpleNamespace(drops=2, refused=0, stats=lambda: (0,) * 9 + (mem.refused, mem.drops))
    wakes = types.SimpleNamespace(list=[])
    monkeypatch.setitem(sys.modules, "moy_mem", mem)
    monkeypatch.setitem(sys.modules, "moybyte", types.SimpleNamespace(WAKES=wakes))

    class Board(_LedgerBoard):
        def pyval(self, expr, strict=False, timeout=None):
            return eval(repr(eval(expr))) if "moy_mem" in expr else super().pyval(expr, strict, timeout)
    board = Board()
    monkeypatch.setattr(perf.time, "time", lambda: board.t)
    perf.spent_by(board, "before the start probe")
    assert "ledger by check" not in perf.RUN.conditions
    perf.RUN.start = {}
    perf.spent_by(board, "first")
    perf.spent_by(board, "quiet")
    mem.drops, mem.refused, wakes.list = 18, 1, [[7, 0, 2, 60000, True, len, -1]]
    board.wait(60)
    perf.spent_by(board, "doom")
    board.reboot()
    mem.drops, mem.refused, wakes.list = 1, 0, []
    perf.spent_by(board, "boots")
    assert perf.RUN.conditions["ledger by check"] == [
        ["first", 2, 0, "boot"], ["doom", 16, 1], ["boots", 1, 0, "boot"]]
    assert [(n, [w[:2] for w in rows]) for n, rows in perf.RUN.conditions["wakes by check"]] == [
        ("doom", [[0, 60000]]), ("boots", [])]


def test_an_image_s_addresses_are_named_by_its_own_elf_alone(tmp_path, monkeypatch):
    """dist/ can hold an image another tree built, copied here to be flashed:
    this tree's ELF then names every address wrong (2026-12-26, a pass of the
    T-Deck failed on four functions that hold nothing)."""
    import hashlib
    import board_config
    import prof_sample
    build = tmp_path / "b/.build/micropython/ports/esp32/build-MOYBYTE_X"
    build.mkdir(parents=True)
    (build / "micropython.elf").write_bytes(b"this build")
    monkeypatch.setattr(prof_sample, "ROOT", str(tmp_path))
    monkeypatch.setattr(prof_sample, "addr2line_for", lambda elf: "a2l")
    monkeypatch.setattr(prof_sample, "symbolize", lambda elf, a2l, pcs: ["f"] * len(pcs))
    monkeypatch.setattr(board_config, "load", lambda d: {"flash": {"image": "x.bin"}})
    names = lambda: prof_sample.site_names(str(tmp_path / "b"), [0x10])
    assert names() == ({0x10: "f"}, None)                   # no image to compare it with
    image = tmp_path / "x.bin"
    image.write_bytes(b"app" + hashlib.sha256(b"this build").digest() + b"code")
    assert names() == ({0x10: "f"}, None)
    image.write_bytes(b"app" + hashlib.sha256(b"another").digest() + b"code")
    got, why = names()
    assert got == {} and "not the build of" in why


def test_an_idle_desk_is_read_under_a_wallpaper_that_stands_still():
    """One that moves paints an idle desk by design: it is off the glass for
    the reading and back after it, one that raised too; a still one stays."""
    class B(_Board):
        had = "moybyte.emerald_gorge"

        def pyval(self, expr, timeout=None, strict=False):
            assert expr == pp.MOVING_WALLPAPER
            return self.had

        def pyexec(self, src, strict=False):
            self.said.append(src.split("\n")[0])

        def drain(self, secs):
            pass

    b = B()
    st = pp.Stage(b, "p4", "/nonexistent", log=lambda s: None)
    with pytest.raises(RuntimeError):
        with st.still_desk():
            b.said.append("read")
            raise RuntimeError("no reply")
    assert b.said == ["ws.look.select_wallpaper(None, persist=False)", "read",
                      "ws.look.select_wallpaper('moybyte.emerald_gorge', persist=False)"]
    assert st.conditions["desk_idle_without"] == B.had
    b.had, b.said = None, []
    with st.still_desk():
        b.said.append("read")
    assert b.said == ["read"]
