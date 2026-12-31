"""The suite's perf record: what its perf checks measure, gated against the
board's history and written as one record of the `pass` protocol
(docs/testing_2026-12.md section 5; tools/perf_pass.py has the record, the
band and the gate).

THE BOOT ANIMATION (`boot_reading`) is the figures the kernel kept of the
boot the pass gave the board, read first in the session (test_perf.py): a
reading taken again is a boot of its own.

THE PROBE (`probe`) is the drift test's set, taken twice: first thing after
the session's boot (test_perf.py's start probe, whose numbers are the
record's) and last (the drift tests, which hold the end to the start). It is
the idle desk (drawn fps, the collector's stops, loop ms), the heaps after a
collect and each heap's room (the ROOM line, perf_pass.ROOM_SPEC), internal
SRAM by part (the SRAM line), the code area (the CODE
line), the Lua heap and the buffer registry (the OWNERS line), the PSRAM
ledger's counts and the gc's growth stall (the LEDGER line) and one capped
cart, Star Catcher, the roster's quietest within a run on every board. The
end probe's LEDGER figures are the session's (`session ` metrics), held to
the board's history by test_perf.py's ledger check.

THE CYCLE (test_perf.py's memory check) opens and closes one cart per
runtime the board has (perf_pass.CYCLE_CARTS) and holds what each left
behind to tools/perf_drift.py's CYCLE.

THE GATE. Each metric a check takes is set beside the median of the board's
last runs under the protocol (`perf_pass.verdict`). One past its band, or
LOST (it has a baseline and this run measured nothing: its value None, or
its phase failed, as a window drag that drew no frame does), is taken once
more, in the same run, by the phase that took it; the check fails only when
both readings fail. The metrics a check failed on are the record's `worse`,
which no later run's baseline takes: a regression keeps failing until it is
fixed or accepted (tools/perf_accept.py). The probe's desk readings are taken
again before its cart runs (`probe`'s `past`): a cart leaves its speaker up,
whose internal SRAM a heap read after it counts. A board with fewer than
perf_pass.WARM earlier runs warms: its numbers are recorded and gate nothing.

THE RECORD. Where the pass names a file (MOYBYTE_PERF_OUT, with
MOYBYTE_PERF_IMAGE the stamp of the image it flashed), the session's end
writes the record there (conftest's pytest_sessionfinish). Only a pass run
with `--record` (the landing pass) appends it to the board's history, which
the gate and tools/perf_ledger.py read; any other pass gates against that
history and prints its verdict, and adds nothing to it.
"""

import contextlib
import fcntl
import os
import time

import pytest

import glass
import perf_drift
import perf_pass

PROBE_CART = "Star Catcher"


class Run:
    def __init__(self):
        self.t0 = time.monotonic()
        self.metrics = {}
        self.errors = {}
        self.phases = {}
        self.tests = []           # [(time.time(), name)]: each test as it began
        self.pages = ()           # what holds a heap past its allowance (heap_pages.read)
        self.conditions = {}
        self.start = None
        self.turned = None        # the screen the other way up than the board's own (`stage`)
        self.drift = {}
        self.worse = []           # the metrics a check failed on (the gate's)
        self.forced = {}          # the ledger's counts a check made on purpose (`forcing`)
        self.covers_owed = False  # a cover was refused or dropped, and the cards not looked at since
        self.forced_at = []       # [(boot, {key: n})]: each `forcing` block's, by its boot
        self.sites = {}           # "start", "end": each probe's PSRAM census by function
        self.late = {}            # "start", "end": THE MARK's (lost, rows) at each probe
        self.spent = [0, 0, 0.0]  # the ledger's drops, its refusals and the boot at the last look (`spent_by`)


RUN = Run()


def stage(board):
    """A perf_pass.Stage over the suite's board."""
    if RUN.turned is None:
        RUN.turned = perf_pass.is_turned(board, str(glass.BOARD_DIR))
    return perf_pass.Stage(board, glass.BOARD, str(glass.BOARD_DIR),
                           log=lambda s: print("perf: " + s))


class Taken:
    """The metrics a run of phases took, each with the phase that took it,
    so a reading past its band is taken again by the same phase."""

    def __init__(self, st):
        self.st = st
        self.by = {}
        self.first = {}
        self.failed = {}          # label -> fn of each phase that failed

    def phase(self, label, fn):
        before = dict(self.st.metrics)
        self.st._phase(label, fn)
        for k, v in self.st.metrics.items():
            if before.get(k) is not v:
                self.by[k] = (label, fn)
        if label in self.st.errors:
            self.failed[label] = fn

    def again(self, name):
        label, fn = self.by[name]
        for k, (lb, _) in self.by.items():
            if lb == label and k in self.st.metrics:
                self.first.setdefault(k, self.st.metrics[k])
        with lock(label):
            self.st._phase(label, fn)
        RUN.conditions.setdefault("taken_again", []).append(name)
        return self.st.metrics.get(name)

    def retake(self, names):
        """Each of `names` taken once more by its phase, a phase once."""
        for name in names:
            if name in self.by and name not in self.first:
                self.again(name)


@contextlib.contextmanager
def lock(cart):
    """The machine's perf lock for `cart`, held while a check measures it:
    the pass runs every board's suite at once, and two consoles in the same
    two-player cart form a match and measure its shared tick. Consoles in
    different carts form none, so each cart has its own lock and the boards
    measure the roster one cart behind another, not one board after
    another."""
    d = os.path.join(os.path.expanduser("~"), ".cache", "moybyte")
    os.makedirs(d, exist_ok=True)
    name = "".join(c if c.isalnum() else "_" for c in cart.lower())
    with open(os.path.join(d, "perf-%s.lock" % name), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def probe(st, taken, past=None):
    """The probe set into `st.metrics` (THE PROBE). `past(metrics)` names
    the desk's readings past their band, each taken once more before the
    cart runs, in the state of its first reading (THE GATE)."""
    taken.phase("desk idle", st.desk_idle)
    taken.phase("heap", st.heap)
    taken.phase("room", st.room)
    taken.phase("sram", st.sram)
    taken.phase("code", st.code)
    taken.phase("owners", st.owners)
    taken.phase("ledger", st.ledger)
    taken.phase("kmem", st.kmem)
    taken.phase("desk idle loop", st.desk_loop)
    if past is not None:
        taken.retake(past(st.metrics))
    with lock(PROBE_CART):
        taken.phase(PROBE_CART, lambda: st.cart(PROBE_CART))


def boot_reading(st):
    """The boot animation's phase for `st`: the boot the session found, read
    as it is; each time it is taken again (THE GATE), the board booted again
    first, since one boot is one reading (glass.reboot)."""
    calls = []

    def read():
        if calls:
            st.log("%s: booted again for a reading of its own" % perf_pass.BOOT_ANIM)
            glass.reboot(st.b)
            RUN.conditions.setdefault("rebooted", []).append(perf_pass.BOOT_ANIM)
        calls.append(1)
        st.boot_anim()
    return read


def image():
    stamp = os.environ.get("MOYBYTE_PERF_IMAGE") or "?"
    return {"stamp": stamp, "flashed": bool(os.environ.get("MOYBYTE_PERF_IMAGE"))}


def record(metrics=None, errors=None):
    """The suite's record as it stands (or of `metrics` and `errors`), its
    `worse` the metrics a check failed on."""
    rec = perf_pass.record(
        glass.BOARD, dict(RUN.metrics if metrics is None else metrics),
        image()["stamp"], image=image(), secs=time.monotonic() - RUN.t0,
        conditions=dict(RUN.conditions, phases=RUN.phases),
        errors=RUN.errors if errors is None else errors,
        protocol=perf_pass.protocol(perf_pass.PASS, turned=RUN.turned))
    rec["worse"] = sorted(set(RUN.worse))
    return rec


def past_band(metrics):
    """The names of `metrics` past their band of the board's history: the
    gate's first verdict, for `probe`'s `past`."""
    records = perf_pass.history(glass.BOARD)
    accepts = perf_pass.history(glass.BOARD, accepts=True)
    rec = record(metrics)
    return [name for name in metrics
            if perf_pass.verdict(records, rec, name, metrics[name], accepts)["flag"]
            in perf_pass.FAILS]


def gate(st, taken):
    """`st`'s metrics into the run's record, each past its band or LOST
    taken once more (one `probe` took again is set beside its first reading
    instead), and each phase that failed where it measured before run once
    more; [(name, value, baseline, band %)] of those that failed twice,
    which are the record's `worse` (a LOST one's value None)."""
    fails = perf_pass.FAILS
    records = perf_pass.history(glass.BOARD)
    accepts = perf_pass.history(glass.BOARD, accepts=True)
    rec = record(st.metrics)
    worse = []
    for name in list(st.metrics):
        v = perf_pass.verdict(records, rec, name, st.metrics[name], accepts)
        if v["flag"] in fails and name in taken.first:
            v = perf_pass.verdict(records, rec, name, taken.first[name], accepts)
        elif v["flag"] in fails and name in taken.by:
            m = taken.again(name)
            if m is not None:
                v = perf_pass.verdict(records, rec, name, m, accepts)
        if v["flag"] in fails:
            worse.append((name, st.metrics[name]["value"], v["baseline"], v["band"]))
    for label, fn in list(taken.failed.items()):
        if label not in st.errors:
            continue
        gone = perf_pass.lost(records, record(st.metrics, st.errors), [label], accepts)
        if not gone:
            continue
        with lock(label):
            taken.phase(label, fn)
        RUN.conditions.setdefault("taken_again", []).append(label)
        for name in perf_pass.lost(records, record(st.metrics, st.errors), [label],
                                   accepts):
            worse.append((name, None, perf_pass.baseline(records, rec, name, accepts)[0],
                          0.0))
    RUN.worse.extend(n for n, _v, _b, _bd in worse)
    RUN.metrics.update(st.metrics)
    RUN.errors.update(st.errors)
    RUN.phases.update(st.phases)
    RUN.conditions.update({k: v for k, v in st.conditions.items()
                           if k not in RUN.conditions})
    return worse


def gate_drift(names):
    """[(name, value, baseline, band %)] of the `drift ` metrics of `names`
    (tools/perf_drift.py) the gate fails against the board's history, which
    are the record's `worse`. The end probe took each of its readings past
    its band of the start twice already, so none is taken again."""
    return gate_keys([perf_drift.DRIFT + name for name in names])


def gate_keys(keys):
    """[(name, value, baseline, band %)] of the record's metrics `keys` the
    gate fails against the board's history, which join the record's `worse`;
    none is taken again."""
    records = perf_pass.history(glass.BOARD)
    accepts = perf_pass.history(glass.BOARD, accepts=True)
    rec = record()
    worse = []
    for key in keys:
        m = RUN.metrics.get(key)
        if m is None:
            continue
        v = perf_pass.verdict(records, rec, key, m, accepts)
        if v["flag"] in perf_pass.FAILS:
            worse.append((key, m["value"], v["baseline"], v["band"]))
    RUN.worse.extend(n for n, _v, _b, _bd in worse)
    return worse


def radio_text():
    """perf_pass.radio_text of the session's record against the board's run
    before: a station up at the session's start (an SSH password keeps one up
    from the boot) holds the network stack whose first start a session
    without one pays for, ~7 KiB internal on the Waveshare P4 (lwIP's task,
    the SSH server's two parked tasks, lwIP's blocks)."""
    rec = record()
    return perf_pass.radio_text(rec, perf_pass.previous(perf_pass.history(glass.BOARD), rec))


def skip_absent(st, condition, entries):
    """Skip the test of a bench this checkout holds none of the `entries` of,
    with what each lacks (`st`'s condition, perf_pass.py): it measured
    nothing, which is no pass."""
    absent = st.conditions.get(condition) or ()
    if len(absent) >= entries:
        why = sorted(set(absent.values())) if isinstance(absent, dict) else absent
        pytest.skip("measured nothing, %s: %s" % (condition, "; ".join(why)))


def worse_text(worse):
    return "; ".join(("%s %s against a baseline of %s (band %.0f%%)" % (n, v, b, bd))
                     if v is not None else
                     ("%s measured nothing against a baseline of %s" % (n, b))
                     for n, v, b, bd in worse)


# What each check cost the ledger and which timers stood at its end: the session's
# figures name no check, and one of either that a run shows and the next does not
# is found by name alone.
_SPENT = ("(lambda s, W: (s[10], s[9], [(w[1], w[3], str(w[5]).split(' at ')[0]) for w in W]))"
          "(__import__('moy_mem').stats(), __import__('moybyte').WAKES.list)")


def spent_by(board, name):
    """The drops and cache refusals the ledger counted since the last look, and
    the wakes that stand, under check `name` in the record's conditions
    (`ledger by check`, `wakes by check`: a check that changed neither has
    no row)."""
    if RUN.start is None or not (glass.has("caches") and glass.has("console")):
        return
    got = board.pyval(_SPENT, timeout=20)
    if got is None:
        return
    drops, refused, wakes = got
    d0, r0, b0 = RUN.spent
    now = boot(board)
    fresh = not same_boot(b0, now)
    if fresh:
        d0 = r0 = 0
    if fresh or drops != d0 or refused != r0:
        RUN.conditions.setdefault("ledger by check", []).append(
            [name, drops - d0, refused - r0] + (["boot"] if fresh else []))
    rows = RUN.conditions.setdefault("wakes by check", [])
    wakes = sorted([list(w) for w in wakes], key=str)
    if (rows[-1][1] if rows else []) != wakes:
        rows.append([name, wakes])
    RUN.spent = [drops, refused, now]


# The ledger's counts a check can make on purpose, by their place in
# moy_mem.stats() (runtime/boot/dev_channel.py's LEDGER_FIELDS).
FORCED = {"refused": 7, "cache_refused": 9, "drops": 10}


@contextlib.contextmanager
def forcing(board):
    """A block of a check whose ledger refusals and drops are its own doing:
    a probe that makes PSRAM short to watch the ledger drop or refuse
    (test_compiled.py's posted shortfall). What they add to the ledger's
    counts is the run's `forced`, which the end probe takes out of the
    session's (test_perf.py, subtract_forced: only those of the boot the end
    probe reads, since the counts start again at a reset) and the record
    keeps in its conditions: the session's counts are what the console's own
    work made (memory_budget.md section 7). A block that reboots the board
    inside it is no block of this: the counts start again at a boot."""
    read = "(lambda s: (%s))(__import__('moy_mem').stats())" % ", ".join(
        "s[%d]" % i for i in FORCED.values())
    refused_by_design(board)
    before = board.pyval(read, strict=True)
    try:
        yield
    finally:
        after = board.pyval(read, strict=True)
        refused_by_design(board, keep=False)        # (among the block's already)
        made = {key: b - a for key, a, b in zip(FORCED, before, after)}
        RUN.forced_at.append((boot(board), made))
        for key, n in made.items():
            RUN.forced[key] = RUN.forced.get(key, 0) + n


@contextlib.contextmanager
def launching(board, title):
    """`title`'s launch beside what else runs, to its end. A run's need is a
    reservation the unheld caches give way to before Python would be stopped
    for it (memory_budget.md, decision 6; native/moy_play/moy_play_stop.c), a
    dropped one costing the repaint a launch makes anyway: how many go is how
    far the free PSRAM fell short that day, not what the session lost. So its
    drops come out of the session's count, by name in the record's
    conditions, and every card has its picture again (`covers_back`). Its
    refusals stay the session's."""
    read = "__import__('moy_mem').stats()[%d]" % FORCED["drops"]
    before = board.pyval(read, strict=True)
    yield
    n = board.pyval(read, strict=True) - before
    if n:
        RUN.forced_at.append((boot(board), {"drops": n}))
        told = RUN.conditions.setdefault("dropped_by_launch", {})
        told[title] = told.get(title, 0) + n
        RUN.covers_owed = True


# THE REFUSALS BY DESIGN: caches asked for as things to take or do without. The home's kept frame and its
# band's backdrop (runtime/home/launcher_layer.py) are given back under an app
# and asked for again on the way home; refused, the home paints live. A bar's
# strip (runtime/shell/bar_layer.py) refused as a cache is made a layer the
# bar keeps. A card whose cover is refused (runtime/shell/cover_cache.py) shows
# its letter, so a check in which one was is held to the glass at its end:
# every card in view has its picture (`covers_back`). Each is counted on the
# board where it is asked for, and only a refusal for want of free bytes: one
# for another reason (no whole piece, no slot) and every other holder's stay
# the session's. A board with windows counts no strips, its titles being some.
HOME_KEPT, BAR_STRIP, COVERS = "the home's kept picture", "a bar's strip", "a card's cover"
_DESIGNED = """
import launcher_layer as _l
_l._refused = [0, 0, 0]
def _w(l=_l, m=__import__('moy_mem'), c=type(ws.sys_canvas)):
    def count(f, k, order=None):
        def g(*a):
            n = m.stats()[%d]
            r = f(*a)
            if ((order is None or a[-1] == order) and m.stats()[%d] == n + 1
                    and "(PSRAM's free bytes)" in m.why()):
                l._refused[k] += 1
            return r
        return g
    l._remade = count(l._remade, 0)
    if %d:
        c.new_cache = count(c.new_cache, 1, m.STRIP)
    c.cache_bytes = count(c.cache_bytes, 2, m.COVER)
_w()
del _l, _w
"""


def refused_by_design(board, keep=True):
    """The refusals by design since the last call, taken off the board and,
    with `keep`, out of the session's count as a `forcing` block's are, each
    kept by name in the record's conditions. The counts live in the VM: one
    that started since (a stop for a game) is counted from here on, and what
    it was refused before stays the session's."""
    if RUN.start is None or not (glass.has("caches") and glass.has("console")):
        return 0            # (the start probe reads a VM nothing was added to)
    at = "__import__('launcher_layer')._refused"
    got = board.pyval("getattr(__import__('launcher_layer'), '_refused', None)", timeout=20)
    if got is None:
        k = FORCED["cache_refused"]
        board.pyexec(_DESIGNED % (k, k, not glass.has("windowed")), timeout=20)
        return 0
    n = sum(got)
    if n:
        board.pyexec("%s[:] = [0, 0, 0]" % at, timeout=20)
        if keep:
            RUN.forced_at.append((boot(board), {"cache_refused": n}))
            kept = RUN.conditions.setdefault("refused_by_design", {})
            for name, count in zip((HOME_KEPT, BAR_STRIP, COVERS), got):
                if count:
                    kept[name] = kept.get(name, 0) + count
            RUN.covers_owed = RUN.covers_owed or got[2] > 0
    return n


# Every card in view drawn again, none from its kept face, each noted as it
# asks its cover: {title: whether it has its picture or is known to carry none}.
_CARDS = """
def _c(G=ws.launcher, C=ws.covers, L=ws.launcher_layer):
    seen = ws._g['_cards'] = {}
    def ask(it, div):
        c = C.cover_for(it, div)
        seen[it.get('title')] = c is not None or C.none_for(it)
        return c
    ws._g['_cover_for'] = G.cover_for
    G.cover_for = ask
    G.release_faces()
    C.gen += 1
    ws.wm.caches_moved()
_c()
ws.frame_state.dirty = True
"""
_CARDS_END = "ws.launcher.cover_for = ws._g.pop('_cover_for')"


def covers_back(board):
    """Where a cover was refused or a launch dropped caches since the last call
    and the home is in front with nothing running: every card in view has its picture, and had it on
    the glass before this asked the home to paint. Another screen in front
    leaves it owed to the next check's end."""
    if not RUN.covers_owed:
        return
    st = board.state(keys=("stack", "cart", "front"))
    if st.get("cart") or st.get("front") or st.get("stack") != ["launcher"]:
        return
    import board as board_tool
    band = board.pyval("tuple(ws.launcher.band_rect())", strict=True)
    was = board_tool.grab(board, rect=band)
    board.pyexec(_CARDS, strict=True)
    try:
        board.drain(2.5)
        cards = board.pyval("ws._g.pop('_cards')", strict=True)
    finally:
        board.pyexec(_CARDS_END, strict=True)
    now = board_tool.grab(board, rect=band)
    RUN.covers_owed = False
    print("%s: covers were refused or dropped; the cards in view now: %s" % (glass.BOARD, cards))
    assert cards and all(cards.values()), "cards without their picture: %s" % sorted(
        t for t, has in cards.items() if not has)
    assert was == now, "a card stood without its picture until the home painted again"


# THE BOOT a reading belongs to: the host's clock at the board's boot,
# taken from its uptime (time.ticks_ms, esp_timer's since the chip's reset,
# which a VM's restart does not reset). Two readings of one boot agree to
# the serial's round trip; a reset moves it by the uptime it ended. The
# ledger's counts start again at a reset, so a forced count belongs to the
# session's only while the board is in the boot that made it.
BOOT_SLACK_S = 5.0


def boot(board):
    t0 = time.time()
    up = board.pyval("__import__('time').ticks_ms()", strict=True)
    return (t0 + time.time()) / 2.0 - up / 1000.0


def same_boot(a, b):
    import p4_perf
    period = p4_perf._TICKS_PERIOD / 1000.0      # the uptime wraps, and the estimate with it
    d = (a - b + period / 2.0) % period - period / 2.0
    return abs(d) <= BOOT_SLACK_S


def subtract_forced(metrics, board, prefix):
    """The session's ledger counts in `metrics` (`prefix` + each
    LEDGER_SPEC name, counted since the board's boot) less what the
    `forcing` blocks of that same boot made the ledger count; the record's
    `forced` keeps every block's. A count under what they made was read of
    another boot: it is no reading (None, which the gate fails as LOST), as
    one below zero would hide as many real ones."""
    now = boot(board)
    made = {}
    for at, counts in RUN.forced_at:
        if same_boot(at, now):
            for key, n in counts.items():
                made[key] = made.get(key, 0) + n
    for name, key, _u, _g in perf_pass.LEDGER_SPEC:
        m = metrics.get(prefix + name)
        if key in made and m is not None and m.get("value") is not None:
            left = m["value"] - made[key]
            m["value"] = left if left >= 0 else None
            if left < 0:
                RUN.errors[prefix + name] = "the checks forced %d, the ledger counted %d" % (
                    made[key], left + made[key])
    RUN.conditions["forced"] = dict(RUN.forced)
    RUN.conditions["forced_this_boot"] = made


def took(name, value, unit, better, sram=False):
    """One number a check measured outside the probe and the roster (a
    start's internal SRAM), into the record."""
    RUN.metrics[name] = perf_pass.metric(value, unit, better, n=1, sram=sram)


def write():
    """The record to MOYBYTE_PERF_OUT, when the pass named one and a perf
    check ran."""
    import json
    out = os.environ.get("MOYBYTE_PERF_OUT")
    if not out or not RUN.metrics:
        return
    rec = record()
    if RUN.drift:
        rec["drift"] = RUN.drift
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w") as f:
        json.dump(rec, f, indent=1)
