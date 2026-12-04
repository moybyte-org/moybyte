"""Performance as checks (docs/testing_2026-12.md section 5): the start
probe, the roster, the drift of the end from the start, and the PERF line
every board emits in its one format. tests/glass/perf.py has the probe, the
gate and the record.

The start probe runs first in the session and the drift checks last
(conftest's ORDER puts them there); the roster runs in this module's place.
The drift checks hold the end probe to the start's, each metric within its
band of the start: the rates assert, the memory ones are strict xfails
naming their issues until those are fixed (the owner's decision of
2026-11-27: the drift test lands before the drift is fixed).
"""

import pytest

import glass
from glass import perf
import perf_pass
from glass import needs
from on_glass import perf_diag


def perf_line_is_the_one_format(board):
    """The PERF line, on real glass, in the one shape every board emits
    (#206 item 2).

    It had three shapes under one name, and the T-Deck's went through the diag
    ring -- whose `Moybyte <uptime> ` stamp made both readers filter it out, so
    the board whose fps most needed measuring was invisible to the tool that
    measures it. Hence: parse with the module that WRITES the line, assert every
    declared field arrived, and assert absence is spelled `-`.

    An idle desk paints nothing, so fps= reads 0/<loop rate>. That is the
    idle-paints-zero invariant, and this line is its witness."""
    from runtime.perf_line import FIELDS, parse_perf
    with perf_diag(board):
        n0 = len(board.lines)
        board.drain(5.0)
        lines = board.perf_lines(n0)
    assert lines, "no PERF lines in 5s under PERF DIAG"
    got = parse_perf(lines[-1])
    missing = [n for n, _s, _u in FIELDS if n not in got]
    assert not missing, "%s: fields missing from %r" % (missing, lines[-1])
    fps = got["fps"]
    # Drawn frames cannot exceed looped ones -- the pair is the whole point of
    # `fps=<drawn>/<looped>`, and an idle desk sits at 0 drawn.
    assert isinstance(fps, tuple) and fps[1] > 0, lines[-1]
    assert 0 <= fps[0] <= fps[1], lines[-1]
    for name, _spec, _unit in FIELDS:
        v = got[name]
        assert v is None or isinstance(v, (float, tuple, str)), (name, v)
    # WHICH columns are `-` is the board's own capability claim, so the suites
    # assert that themselves -- this body is shared by a board that fills them.
    return got


@needs("console")
def test_perf_line_is_the_one_format(board):
    """Which columns are `-` is the board's own capability claim: the window
    meters are the windowed tier's, the PPA's a board with one (its timeouts
    stay 0), the fences a P4's."""
    got = perf_line_is_the_one_format(board)
    if glass.has("ppa"):
        assert isinstance(got["ppa"], tuple) and len(got["ppa"]) == 5, got
        assert got["ppa"][4] == 0, "PPA timeouts must stay 0: %r" % (got["ppa"],)
    else:
        assert got["ppa"] is None, got["ppa"]
    if not glass.has("windowed"):
        for name in ("wmr", "wmw", "wms"):
            assert got[name] is None, (name, got[name])
    if not glass.has("esp32p4"):
        for name in ("fence_ms", "gfence_ms"):
            assert got[name] is None, (name, got[name])


@needs("console")
def test_perf_start_probe(board):
    """The probe set first thing after the session's boot: the record's idle
    desk, heaps, internal SRAM by part and Star Catcher, each within its
    history band. An idle desk draws nothing and collects nothing. Its
    internal SRAM free and largest block are the desk's as it booted, so
    what any part of the image keeps internal at idle, the compiled
    engine's statics included, is held to the board's history here."""
    st = perf.stage(board)
    taken = perf.Taken(st)
    st.begin()
    try:
        perf.probe(st, taken, perf.past_band)
    finally:
        st.end()
    perf.RUN.start = {k: dict(v) for k, v in st.metrics.items()}
    worse = perf.gate(st, taken)
    assert not st.errors.get("sram"), st.errors["sram"]
    assert st.metrics["desk idle fps"]["value"] == 0, st.metrics["desk idle fps"]
    collections = st.metrics["desk idle gc collections"]["value"]
    assert collections in (None, 0), st.metrics["desk idle gc collections"]
    assert not worse, perf.worse_text(worse)


@needs("console")
def test_perf_roster(board):
    """The #66 roster's drawn fps and frame ms (but the probe's cart), the
    window drag where windows are and Jet Teapot uncapped where the compiled
    tier is, each within its history band."""
    import p4_perf
    st = perf.stage(board)
    taken = perf.Taken(st)
    roster = [t for t in p4_perf.DEFAULT_ROSTER if t != perf.PROBE_CART]
    pushed = []
    st.begin()
    try:
        if st.windowed:
            taken.phase("window drag", st.drag)
        st.put_back(roster)
        pushed = st.push_fixtures(roster)
        tiles = st.tiles()
        for title in roster:
            if title not in tiles:
                st.errors[title] = "not a run tile on this board's home: not measured"
                continue
            with perf.lock(title):
                taken.phase(title, lambda t=title: st.cart(t))
        if glass.has("wasm"):
            with perf.lock(perf_pass.COMPILED):
                taken.phase(perf_pass.COMPILED, st.compiled)
    finally:
        st.end(pushed)
    worse = perf.gate(st, taken)
    assert not worse, perf.worse_text(worse)


# -- the drift: start against end ------------------------------------------------


@pytest.fixture(scope="module")
def end_probe(board):
    """The probe again at the session's end, and each metric's move from the
    start into the record's `drift` block."""
    if perf.RUN.start is None:
        pytest.skip("the start probe did not run")
    st = perf.stage(board)
    taken = perf.Taken(st)
    st.begin()
    try:
        # one past its band is taken once more by the phase that took it,
        # as the gate does (the desk's before the cart): a drift fails on two
        # readings, never on one
        def past(metrics):
            return [name for name, _, _, _ in drifted(metrics, list(metrics))]
        perf.probe(st, taken, past)
        taken.retake(past(st.metrics))
        perf.RUN.conditions["end"] = {k: st.conditions.get(k)
                                      for k in ("wifi_held", "sram_tasks")}
    finally:
        st.end()
    for name, m in st.metrics.items():
        a = (perf.RUN.start.get(name) or {}).get("value")
        b = m.get("value")
        perf.RUN.drift[name] = None if a is None or b is None else round(b - a, 2)
    return st.metrics


def drifted(end, names):
    """[(name, start, end, band %)] of `names` whose end is past its band of
    the start, the worse way: the metric's own band, widened by the spread of
    the two probes' samples (perf_pass.band), and its floor."""
    out = []
    for name in names:
        m, s = end.get(name), perf.RUN.start.get(name)
        base = (s or {}).get("value")
        val = (m or {}).get("value")
        if base is None or val is None:
            continue
        bd = perf_pass.band(m, s)
        pct = 100.0 * (val - base) / abs(base) if base else None
        worse = (val > base) != (m.get("better") == perf_pass.HIGHER)
        if worse and abs(val - base) > perf_pass.min_move(m) and \
                (pct is None or abs(pct) > bd):
            out.append((name, base, val, bd))
    return out


RATES = ("desk idle fps", "desk idle loop", "%s fps" % perf.PROBE_CART,
         "%s frame" % perf.PROBE_CART)


@needs("console")
def test_perf_drift_rates(end_probe):
    """The idle desk's loop and Star Catcher's fps and frame at the end are
    those of the start."""
    out = drifted(end_probe, RATES)
    assert not out, out


# The PSRAM a session may end with less of, KiB: the drift's own bound, the
# same on every board: the KiB unit's 5% band is a megabyte of a Waveshare
# P4's PSRAM, as much as a session loses there.
PSRAM_DRIFT_KIB = 256


@needs("console")
@pytest.mark.xfail(strict=True, reason="#62: the gc heap grows by doubling and "
                   "never gives an area back, and a session ends with less "
                   "PSRAM free")
def test_perf_drift_gc_heap(end_probe):
    """The gc heap holds at the end what it held at the start, and PSRAM is
    as free, to PSRAM_DRIFT_KIB."""
    out = drifted(end_probe, ("heap gc held",))
    s = (perf.RUN.start.get("heap psram free") or {}).get("value")
    e = (end_probe.get("heap psram free") or {}).get("value")
    if s is not None and e is not None and s - e > PSRAM_DRIFT_KIB:
        out.append(("heap psram free", s, e, "%d KiB" % PSRAM_DRIFT_KIB))
    assert not out, out


@needs("console")
@pytest.mark.xfail(strict=True, reason="#91: internal SRAM ends a session "
                   "with less free and its largest block cut")
def test_perf_drift_internal_sram(end_probe):
    """Internal SRAM at the end is free as at the start, in as large a
    block, and no part holds more."""
    names = ["heap sram free", "heap sram largest"] + [
        "sram %s" % p for p in perf_pass.SRAM_PARTS]
    out = drifted(end_probe, names)
    assert not out, out
