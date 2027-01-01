"""Performance as checks (docs/testing_2026-12.md section 5): the boot
animation, the start probe, the roster, the PICO-8 bench, the drift of the
end from the start, and the PERF line every board emits in its one format.
tests/glass/perf.py has the boot reading, the probe, the gate and the record.

The memory cycle fails a leak: what one cart per runtime leaves behind when
it is opened and closed, in every memory the board has (tools/perf_drift.py,
CYCLE). The boot animation runs
first in the session, the start probe next and the drift checks last (conftest's FIRST and LAST put them there); the roster
runs in this module's place.
The drift checks hold the end probe to the start's: the rates each within
its band of the start; the memory a session loses within the board's
allowance (tools/perf_drift.py: the worst of 2026-12-03, owner 2026-12-05)
and, as the record's `drift ` metrics, within their band of the board's
history.
"""

import warnings

import pytest

import glass
from glass import heap_pages, perf
import perf_drift
import perf_pass
from glass import needs
from on_glass import perf_diag, store_as_begun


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
def test_perf_boot_animation(board):
    """The boot animation of the boot the pass gave the board, first thing
    in the session: its frame rate, dropped slots, longest gap and longest
    and mean draw (perf_pass.BOOT_ANIM_SPEC), each within its history band;
    one past it is taken again on a boot of its own. A board whose boot
    played none reads None, which fails only where its history played
    one."""
    st = perf.stage(board)
    taken = perf.Taken(st)
    taken.phase(perf_pass.BOOT_ANIM, perf.boot_reading(st))
    worse = perf.gate(st, taken)
    assert not st.errors.get(perf_pass.BOOT_ANIM), st.errors[perf_pass.BOOT_ANIM]
    assert not worse, "%s (%s)" % (perf.worse_text(worse),
                                   st.conditions.get("boot_anim"))


@needs("console")
def test_perf_start_probe(board):
    """The probe set first thing after the session's boot: the record's idle
    desk, heaps, internal SRAM by part and Star Catcher, each within its
    history band. An idle desk draws nothing and collects nothing. Its
    internal SRAM free and largest block are the desk's as it booted, so
    what any part of the image keeps internal at idle, the compiled
    engine's statics included, is held to the board's history here. The
    drift's are read last, the speaker up (perf_pass.Stage.session_sram) and
    every page's drawing context made (session_pages)."""
    st = perf.stage(board)
    taken = perf.Taken(st)
    st.begin()
    try:
        perf.probe(st, taken, perf.past_band)
        began = st.session_sram()
        began.update(st.session_pages())
    finally:
        st.end()
    perf.RUN.start = {k: dict(v) for k, v in st.metrics.items()}
    perf.RUN.start.update(began)
    keep_sites("start", st)
    worse = perf.gate(st, taken)
    assert not st.errors.get("sram"), st.errors["sram"]
    assert st.metrics["desk idle fps"]["value"] == 0, st.metrics["desk idle fps"]
    collections = st.metrics["desk idle gc collections"]["value"]
    assert collections in (None, 0), st.metrics["desk idle gc collections"]
    assert not worse, perf.worse_text(worse)


# ms a cart's frame may cost more twenty seconds into its run than in its
# first ones.
CLIMB_MS = 0.5


@needs("console")
def test_perf_a_game_s_frame_does_not_climb_as_it_runs(board):
    """The probe's cart run once for 22 seconds: its frame at the end costs
    what it did at the start (perf_pass.Stage.climb). The record keeps the
    difference; the board's history has no say in it."""
    st = perf.stage(board)
    st.begin()
    try:
        st.climb(perf.PROBE_CART)
    finally:
        st.end()
    m = st.metrics[perf.PROBE_CART + " climb"]
    perf.RUN.metrics.update(st.metrics)
    assert m["value"] < CLIMB_MS, "%.2f ms a frame at first, %.2f after 20 s" % tuple(m["samples"])


@needs("console")
def test_perf_roster(board):
    """The #66 roster's drawn fps and frame ms (but the probe's cart), the
    window drag where windows are, the UI tree's pages (#352: a page's open,
    its scroll, press to glass, a long list's scroll) and Jet Teapot
    uncapped where the compiled tier is, each within its history band."""
    import p4_perf
    st = perf.stage(board)
    taken = perf.Taken(st)
    roster = [t for t in p4_perf.DEFAULT_ROSTER if t != perf.PROBE_CART]
    pushed = []
    st.begin()
    try:
        if st.windowed:
            taken.phase("window drag", st.drag)
        taken.phase("tree pages", st.tree_pages)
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


@needs("console", "lua")
def test_perf_p8_bench(board):
    """The PICO-8 bench (tools/p8_bench.py): each cart this machine's corpus
    holds, imported, driven into play by its scenario and measured uncapped
    as a roster cart, within its history band; one the corpus lacks is
    ABSENT, its metrics None and gating nothing. With none held the test
    skips."""
    import p8_bench
    st = perf.stage(board)
    taken = perf.Taken(st)
    st.begin()
    try:
        for entry in p8_bench.BENCH:
            label = p8_bench.label(entry["lid"])
            with perf.lock(label):
                taken.phase(label, lambda e=entry: st.p8_bench(e))
    finally:
        st.end()
    worse = perf.gate(st, taken)
    assert not worse, perf.worse_text(worse)
    perf.skip_absent(st, "p8_absent", len(p8_bench.BENCH))


@needs("console", "elf")
def test_perf_retro_bench(board):
    """The Retro bench (tools/retro_bench.py): one homebrew ROM a system,
    opened with Retro and measured on the native tier, within its history
    band; a system this checkout lacks a module or a ROM for is ABSENT and
    has no metrics, and with none present the test skips. What the console holds at the idle
    desk after the bench, against before, is a condition of the record."""
    import retro_bench
    st = perf.stage(board)
    taken = perf.Taken(st)
    st.begin()
    try:
        run = st.retro_absent()
        if run:
            before = st.warm_memory()
            for entry in run:
                label = retro_bench.label(entry)
                with perf.lock(label):
                    taken.phase(label, lambda e=entry: st.retro(e))
            st.retro_memory(before)
    finally:
        st.end()
    worse = perf.gate(st, taken)
    assert not worse, perf.worse_text(worse)
    perf.skip_absent(st, "retro_absent", len(retro_bench.BENCH))
    # A system that is present and drew no frame fails before it has a
    # history too, which is all the gate holds it to.
    failed = {}
    for label in map(retro_bench.label, run):
        m = st.metrics.get(label + " fps") or {}
        if label in st.errors or not m.get("value"):
            failed[label] = st.errors.get(label, "drew no frame")
    assert not failed, failed


@needs("console")
def test_perf_memory_cycle(board):
    """One cart per runtime the board has (perf_pass.CYCLE_CARTS: Python,
    Lua, the compiled and the native tier) opened and closed
    perf_pass.CYCLES times after one that warms it, every memory read at
    the idle desk after the warm open and after each: the heaps (free,
    largest, low), internal SRAM by part, the gc heap, the Lua heaps, the
    buffer registry, PSRAM by the ledger's kinds and the code area by kind.
    Each figure's leak, its last read less the best of them, is within its
    floor (tools/perf_drift.py, CYCLE), so what the session pooled before
    the cycle and let go during it is none, and within its band of the
    board's history too. A runtime past its floor is cycled once more and
    fails only when both cycles are (the condition `cycle_trace` holds the
    reads); a runtime the board lacks reads None (the condition
    `cycle_absent` says why)."""
    st = perf.stage(board)
    taken = perf.Taken(st)
    runs = {"wasm": st.cycle_compiled, "elf": st.cycle_native}
    leak = perf_drift.CYCLE_PREFIX
    st.begin()
    try:
        st.put_back([t for r, t in perf_pass.CYCLE_CARTS if r in ("python", "lua")])
        for runtime, title in perf_pass.CYCLE_CARTS:
            if runtime != "python" and not glass.has(runtime):
                st.cycle_absent(runtime, "the board lacks the %s tier" % runtime)
                continue
            fn = runs.get(runtime) or (lambda r=runtime, t=title: st.cycle(r, t))
            with perf.lock(title):
                taken.phase(leak + runtime, fn)
        for runtime in sorted(st.conditions.get("cycle_over") or {}):
            title = dict(perf_pass.CYCLE_CARTS)[runtime]
            with perf.lock(title):
                taken.phase(leak + runtime, taken.failed.get(leak + runtime)
                            or runs.get(runtime)
                            or (lambda r=runtime, t=title: st.cycle(r, t)))
    finally:
        st.end()
    over = dict(st.conditions.get("cycle_over") or {})
    worse = perf.gate(st, taken)
    failed = {k: v for k, v in st.errors.items() if k.startswith(leak)}
    assert not failed, failed
    assert not over, "left behind by a cart's open and close: " + \
        perf_drift.cycle_text(over)
    assert not worse, perf.worse_text(worse)


@needs("console")
def test_perf_kept_by_the_vm(board):
    """What the VM kept of the checks it lived through, read before the
    memory module's soft resets end it (conftest's BEFORE_RESETS): the drift
    checks read a VM those resets started, so what a page, an app or the
    Editor left on the gc heap is gone by then, while a person's console runs
    on. Each figure is the drift's (tools/perf_drift.py), end less the start
    probe's, held to the board's history as a `kept ` metric. The condition
    `kept_since` names the first check the VM saw: a boot or a VM stop on the
    way started it."""
    if perf.RUN.start is None:
        pytest.skip("the start probe did not run")
    st = perf.stage(board)
    taken = perf.Taken(st)
    since = board.pyval(glass.vm_since("no check"), timeout=20, strict=True)
    st.begin()
    try:
        board.pyexec("import gc\ngc.collect()", strict=True)
        board.drain(1.0)
        taken.phase("heap", st.heap)
        taken.phase("ledger", st.ledger)
        st.metrics.update(st.session_sram())
        areas = board.pyval("__import__('gc').areas()", timeout=20)
    finally:
        st.end()
    kept = perf_drift.metrics(perf.RUN.start, st.metrics, perf_drift.KEPT)
    perf.RUN.metrics.update(kept)
    live = [(m.get("heap gc live") or {}).get("value") for m in (perf.RUN.start, st.metrics)]
    perf.RUN.conditions["kept_since"] = since
    perf.RUN.conditions["kept_gc"] = {"areas": areas, "live": live}
    print("kept since %s: %s; gc %s" % (since, {
        k[len(perf_drift.KEPT):]: m["value"] for k, m in kept.items()},
        perf.RUN.conditions["kept_gc"]))
    assert "heap" not in st.errors, st.errors
    worse = perf.gate_keys(list(kept))
    assert not worse, "%s, since %s" % (perf.worse_text(worse), since)


# -- the drift: start against end ------------------------------------------------


@pytest.fixture(scope="module")
def end_probe(board):
    """The probe again at the session's end, and each metric's move from the
    start into the record's `drift` block."""
    if perf.RUN.start is None:
        pytest.skip("the start probe did not run")
    st = perf.stage(board)
    taken = perf.Taken(st)
    # the dev channel's shell session the suite's `sh` lines left parked
    # (native/moy_sh/moy_sh_board.c): the suite's, not the session's it reads
    board.cmd("sh exit", wait_for="SH exit", timeout=15)
    # ...nor the carts it pushed, whose covers the desk holds
    store_as_begun(board)
    st.begin()
    try:
        # one past its band is taken once more by the phase that took it,
        # as the gate does (the desk's before the cart): a drift fails on two
        # readings, never on one
        def past(metrics):
            return [name for name, _, _, _ in drifted(metrics, list(metrics))]
        perf.probe(st, taken, past)
        taken.retake(past(st.metrics))
        # the long session's cost to what the person feels, read last: a
        # modal's first frame and a window's drag
        taken.phase("modal open", st.modal_open)
        if st.windowed:
            taken.phase("window drag", st.drag)
        perf.RUN.conditions["end"] = {k: st.conditions.get(k)
                                      for k in ("wifi_held", "sram_tasks")}
        keep_sites("end", st)
        name_pages(board, st)
        # the last thing read: it drops the caches everything above drew with
        if glass.has("caches"):
            taken.phase("room dropped", st.room_dropped)
    finally:
        st.end()
    for name, m in st.metrics.items():
        a = (perf.RUN.start.get(name) or {}).get("value")
        b = m.get("value")
        perf.RUN.drift[name] = None if a is None or b is None else round(b - a, 2)
    perf.RUN.metrics.update(perf_drift.metrics(perf.RUN.start, st.metrics))
    perf.RUN.metrics.update({SESSION + name: dict(st.metrics[name]) for name in LEDGER + FELT
                             if name in st.metrics})
    perf.RUN.metrics.update(perf_pass.end_metrics(
        st.metrics, perf_pass.ROOM_END + (perf_pass.ROOM_DROPPED,) + KMEM_END + UI_END,
        (perf.RUN.metrics.get(perf_pass.GROWN) or {}).get("value")))
    # less what the suite's checks made the ledger count on purpose (perf.forcing)
    perf.subtract_forced(perf.RUN.metrics, board, SESSION)
    return st.metrics


def name_pages(board, st):
    """What lives in the areas the gc heap grew by, where it holds more than
    the board's allowance."""
    v = perf_drift.moves(perf.RUN.start, st.metrics).get("heap gc held")
    if v is None or not perf_drift.judge(glass.BOARD, {"heap gc held": v})[0]:
        return
    try:
        perf.RUN.pages = heap_pages.read(board, perf.RUN.tests) or ()
    except Exception as exc:  # noqa: BLE001 -- the drift is the finding, not its reader
        perf.RUN.pages = ("the heap's pages were not read: %r" % exc,)
    perf.RUN.conditions["heap pages"] = list(perf.RUN.pages)
    print("\n".join(perf.RUN.pages))


def keep_sites(when, st):
    """The probe's PSRAM census by function (perf_pass.Stage.kmem) kept for
    the residue, and in the record's conditions with THE MARK's table."""
    if st.late is not None:
        perf.RUN.late[when] = st.late
        perf.RUN.conditions["kmem late " + when] = {"lost": st.late[0], "rows": st.late[1]}
    if st.sites is not None:
        perf.RUN.sites[when] = (st.sites, st.sites_named)
        perf.RUN.conditions["kmem sites " + when] = st.sites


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


# The LEDGER line's figures, counted since the boot: the end probe's, less
# what the checks made on purpose (perf.forcing), are the session's
# (native/moy_kernel/memory_budget.md section 7).
SESSION = "session "
LEDGER = tuple(name for name, _k, _u, _g in perf_pass.LEDGER_SPEC)
# What the session cost what the person feels, read at its end: a modal's
# first frame, opened and closed, and a window's drag (where windows are).
FELT = ("modal open frame", "modal close frame", "window drag fps", "window drag frame")

# The region's figures the end probe records again as `end <name>`
# (native/moy_kernel/memory_lifetimes_2026-12.md, THE GUARDS): what the session made it
# take and miss.
KMEM_END = ("kpool high", "kpool high less ring", "kpool misses")
# The most the UI engine held of PSRAM since the boot (moy_uitree.mem()[3]), at the end too
UI_END = ("psram ui high",)

RATES = ("desk idle fps", "desk idle loop", "%s fps" % perf.PROBE_CART,
         "%s frame" % perf.PROBE_CART)


@needs("console")
def test_perf_drift_rates(end_probe):
    """The idle desk's loop and Star Catcher's fps and frame at the end are
    those of the start."""
    out = drifted(end_probe, RATES)
    assert not out, "%r, the timers standing by check: %r" % (out, perf.RUN.conditions.get("wakes by check"))


def drift_holds(end_probe, names):
    """The session's drift of `names` within the board's allowance
    (tools/perf_drift.py) and each `drift ` metric within its band of the
    board's history (the gate): either fails. One that beats its allowance
    by more than the margin warns that the entry can tighten. A failure says
    where the radio's holders at the start differ from the board's run
    before (perf.radio_text): that drift is the board's state, not the
    image."""
    drift = perf_drift.moves(perf.RUN.start, end_probe)
    over, tighten = perf_drift.judge(glass.BOARD, {n: drift[n] for n in names})
    if tighten:
        warnings.warn(perf_drift.tighten_text(glass.BOARD, tighten))
    worse = perf.gate_drift(names)
    if over or worse:
        pytest.fail("; ".join(t for t in (perf_drift.over_text(glass.BOARD, over),
                                          perf.worse_text(worse), perf.radio_text(),
                                          "\n" + "\n".join(perf.RUN.pages) if "heap gc held" in names else "")
                              if t))


@needs("console")
def test_perf_drift_gc_heap(end_probe):
    """The gc heap held and PSRAM free outside it at the end are the start's,
    less what the board's allowance gives (#248: the gc heap grows by areas
    and keeps one a survivor holds)."""
    drift_holds(end_probe, (perf_drift.PSRAM, "heap gc held"))


@needs("console")
def test_perf_drift_internal_sram(end_probe):
    """Internal SRAM at the end is free as at the start, in as large a
    block, and no part holds more, less what the board's allowance gives
    (#389)."""
    drift_holds(end_probe, ["heap sram free", "heap sram largest"] + [
        "sram %s" % p for p in perf_pass.SRAM_PARTS])


@needs("console")
def test_perf_drift_ledger(end_probe):
    """What the session cost the PSRAM ledger, read at its end: the takes
    refused, the caches refused and dropped and the gives of blocks it never
    booked, each within its band of the board's history, which gates them
    LOWER (native/moy_kernel/memory_budget.md section 7), less those
    refused by design (perf.refused_by_design) and those a launch's need
    dropped (perf.launching), which the record keeps by name."""
    print("%s refused by design: %s, dropped by a launch: %s" % (
        glass.BOARD, perf.RUN.conditions.get("refused_by_design") or "none",
        perf.RUN.conditions.get("dropped_by_launch") or "none"))
    print("the check, its drops, its cache refusals:\n" + "\n".join(
        "  %r" % (row,) for row in perf.RUN.conditions.get("ledger by check") or ()))
    worse = perf.gate_keys([SESSION + name for name in LEDGER])
    assert not worse, perf.worse_text(worse)


@needs("console")
def test_perf_drift_room(end_probe):
    """Every heap's free bytes and largest block at the session's end
    (perf_pass.ROOM_END), and PSRAM's room with the caches dropped
    (perf_pass.ROOM_DROPPED), each within its band of the board's history: a
    heap whose free total holds while its room falls is cut into pieces too
    small for what a session asks of it (#389). A heap the board lacks reads
    None, and PSRAM's largest block and the gc heap's longest run are
    information."""
    worse = perf.gate_keys([perf_pass.END + n for n in
                            perf_pass.ROOM_END + (perf_pass.ROOM_DROPPED,)])
    assert not worse, perf.worse_text(worse)


@needs("console")
def test_perf_drift_felt(end_probe):
    """A modal's first frame, opened and closed, and a window's drag at the
    session's end, each within its band of the board's history: the caches
    a long session drops or is refused are what those frames make or blit."""
    names = [SESSION + n for n in FELT if n in end_probe]
    assert SESSION + "modal open frame" in names, "the modal's frame was not read"
    worse = perf.gate_keys(names)
    assert not worse, perf.worse_text(worse)


# -- THE GUARDS (native/moy_kernel/memory_lifetimes_2026-12.md): exact, no band ------------------


@needs("console")
def test_perf_drift_region_takes_every_block(end_probe):
    """The kernel's small-block pool took every block it was asked for
    since the boot: a miss is a lasting block the general heap took
    instead (moy_kernel.kpool()). A board with no pool reads None."""
    misses = end_probe["kpool misses"]["value"]
    if misses is None:
        pytest.skip("the board keeps no small-block pool")
    assert misses == 0, "the kernel's pool refused %d blocks since the boot (its " \
        "high water %s KiB of %s KiB)" % (misses, end_probe["kpool high"]["value"],
                                          end_probe["kpool size"]["value"])


@needs("console")
def test_perf_drift_net_pool_takes_every_block(board):
    """The radio's, lwIP's and the connections' lasting PSRAM blocks lay in
    the net's pool all session (native/moy_kernel/moy_netpool.h): a miss is one
    the general heap took instead, where it parts the free run."""
    pool = board.pyval("__import__('moy_kernel').netpool()", strict=True)
    if pool is None:
        pytest.skip("the board keeps no net's pool")
    assert pool[1] == 0, "the net's pool refused %d blocks since the boot (its high water " \
        "%d of %d bytes)" % (pool[1], pool[0], pool[2])


@needs("console")
def test_perf_drift_region_keeps_a_fifth_to_spare(end_probe):
    """The pool's high water since the boot, a fifth on top, is within its
    size (MOY_KPOOL_REGION), so a busier session than this one finds room. It
    is judged less the 32 KB ring the first push over the cable makes, which
    a console nobody pushes to never has; both are in the record. Past it,
    find what came into the pool before making the pool larger: its room is
    the games'."""
    got = perf_pass.kpool_spare(end_probe)
    if got is None:
        pytest.skip("the board keeps no small-block pool")
    peak, most = got
    print("\nPOOL: %.1f KiB at its highest, %.1f with the cable's ring, of %.0f"
          % (peak, end_probe["kpool high"]["value"], end_probe["kpool size"]["value"]))
    assert peak <= most, "the kernel's pool held %.1f KiB (%.1f with the cable's ring) " \
        "of %.0f, and a fifth to spare allows %.1f" % (
            peak, end_probe["kpool high"]["value"], end_probe["kpool size"]["value"], most)


@needs("console")
def test_perf_drift_no_run_leaves_memory(end_probe):
    """At the session's end, no run alive, the PSRAM ledger's kinds only a
    run holds (perf_pass.RUN_KINDS: PROCS, ELF, LANES) hold nothing, and no
    block made after the start whose lifetime says it ends (RUN, BRIEF:
    THE MARK, native/moy_kernel/moy_kmem.h) is alive, each named by its
    call: a run's owners gave back all it took. A board with no ledger and
    no mark reads None."""
    held = {k: end_probe["psram " + k]["value"] for k in perf_pass.RUN_KINDS}
    late = perf.RUN.late.get("end")
    if all(v is None for v in held.values()) and late is None:
        pytest.skip("the board keeps no PSRAM ledger and no mark")
    left = {k: v for k, v in held.items() if v}
    assert not left, "held at the idle desk with no run alive, KiB: %s" % left
    if late is not None:
        lost, rows = late
        alive = perf_pass.ended_alive(rows)
        assert not alive, "RUN or BRIEF blocks alive at the idle desk (function, " \
            "bytes, lifetime): %s" % alive
        if lost:
            warnings.warn("%s: the mark's table had no room for %d blocks: the check "
                          "saw the rest" % (glass.BOARD, lost))


@needs("console")
def test_perf_drift_residue_sites_only_shrink(end_probe):
    """The functions whose PSRAM census grew from the start probe to the
    end probe (the residue: blocks a session made and kept) are on the
    board's pinned list (tests/glass/residue_pins.py): a site not on it
    fails, a new residue; a pinned one this session did not find warns,
    naming itself, so its pin is removed by hand. A board with no census
    skips; one with no pin yet records its list."""
    from glass import residue_pins
    if "start" not in perf.RUN.sites or "end" not in perf.RUN.sites:
        pytest.skip("the board keeps no PSRAM census")
    (start, named), (end, named_end) = perf.RUN.sites["start"], perf.RUN.sites["end"]
    if not (named and named_end):
        pytest.skip("no symbols for this board's image: %s"
                    % perf.RUN.conditions.get("kmem symbols"))
    found = perf_pass.residue(start, end)
    perf.RUN.conditions["residue"] = {k: [start.get(k, [0, 0, 0]), end[k]] for k in found}
    print("%s residue: %s" % (glass.BOARD, perf.RUN.conditions["residue"]))
    pinned = residue_pins.PINS.get(glass.BOARD)
    if pinned is None:
        pytest.skip("no residue pin for %s yet; this session's: %s" % (glass.BOARD, found))
    new, gone = perf_pass.residue_verdict(found, pinned)
    if gone:
        warnings.warn("%s: pinned residue sites this session did not find (remove "
                      "their pins from tests/glass/residue_pins.py once fixed): %s"
                      % (glass.BOARD, gone))
    assert not new, "residue sites not pinned (a block a session made and kept): %s" % new
