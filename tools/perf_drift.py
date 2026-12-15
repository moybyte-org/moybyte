"""The memory a session may lose: each console's allowance, and the drift
metrics the perf gate holds (tests/glass/test_perf.py's drift checks).

A session's drift is its end probe less its start probe (tests/glass/perf.py,
THE PROBE). Two bounds hold it:

THE ALLOWANCE (`ALLOWANCE`, `judge`): the most each console may end a session
down, per metric: the worst of the board's records on the day the owner named
(2026-12-03, before the step each entry names) plus the metric's MARGIN. A
session past it fails; one that beats the entry's reading by more than the
margin is told to tighten the entry, which is how the allowance only ever
shrinks. An entry is changed by a fix that moved it, never widened to pass.

THE GATE: each drift metric (`metrics`) joins the record under its `drift `
name and is held to the board's own history like every other metric
(perf_pass.verdict), so a step that stays inside the allowance still fails
the pass. A drift's floor is its own (FLOOR): it is a difference of two
readings, each with its noise.

The metrics, in KiB: internal SRAM free, its largest block and each part of
the SRAM line (perf_pass.SRAM_PARTS), the gc heap held, and PSRAM free outside
the gc heap -- PSRAM free's drift less the gc heap's growth, which `heap gc
held` carries: the gc heap grows by whole areas (#248), 512 KiB at the first on
the S3 consoles, and a session grows it by one or by none, so PSRAM free
alone reads two sessions of one image half a megabyte apart. The PSRAM
ledger's caches count as free (the LEDGER line's `ledger caches`): each is
made from headroom and given back to the take that needs it
(native/moy_kernel/memory_budget.md section 2), so the glass's pool and the
desk's caches a session ends with are no drift.

THE CYCLE (`CYCLE`, `cycle_metrics`, `cycle_over`): what one cart's open and
close leaves behind, per runtime -- the memory read at the idle desk before
and after perf_pass.CYCLES of them, each figure's move held to its floor (a
move past it fails the check) and, as the record's `cycle ` metrics, to the
board's history. A runtime the board lacks reads None.
"""

import perf_pass

DRIFT = "drift "
PSRAM = "heap psram outside gc"

# The drift metrics: name -> (better, allowance margin KiB, gate floor KiB,
# gate band %).
SPEC = {
    "heap sram free": (perf_pass.HIGHER, 4.0, 4.0, perf_pass.SRAM_BAND),
    "heap sram largest": (perf_pass.HIGHER, 8.0, 32.0, 5.0),
    PSRAM: (perf_pass.HIGHER, 32.0, 64.0, 5.0),
    "heap gc held": (perf_pass.LOWER, 32.0, 768.0, 5.0),
}
for _part in perf_pass.SRAM_PARTS:
    SPEC["sram " + _part] = (perf_pass.LOWER, 4.0, 4.0, perf_pass.SRAM_BAND)
# Why each metric's floor is what it is:
#   internal SRAM free and its parts: the probe repeats them to within 1 KiB
#     (perf_pass.SRAM_MIN_MOVE's 2 KiB per reading), twice over for a drift;
#   the largest block: TLSF's size classes and where the session's last
#     allocations fell -- one image's end read 49-72 KiB less on the T-Deck
#     and 40-106 KiB on the Waveshare;
#   PSRAM outside gc: the KiB unit's 32 KiB per reading, twice;
#   the gc heap: one area grown or not (above) is no move; a second is.
NAMES = tuple(SPEC)
ISSUES = {"heap sram free": "#360", "heap sram largest": "#360", PSRAM: "#248",
          "heap gc held": "#248"}
for _part in perf_pass.SRAM_PARTS:
    ISSUES["sram " + _part] = "#360"

# Each console's worst drift on 2026-12-03, before its step (its `before`), KiB.
# A metric the board lacks (an SRAM part it has no driver for) is absent.
ALLOWANCE = {
    # 1dac9a8a, 95946ac9, 185f793e, 4c7ab151; aad966de's range held ~46 KiB
    # more internal SRAM at the session's end on the T-Deck and the CoreS3.
    "tdeck": {"before": "aad966de",
              "heap sram free": -27.48, "heap sram largest": -55.0,
              PSRAM: -829.79, "heap gc held": 512.2,
              "sram radio": 3.33, "sram usb": 0.0, "sram audio": 4.84,
              "sram display": 0.0, "sram vm": 0.0, "sram kernel": 0.34,
              "sram system": 0.0, "sram unnamed": 18.99},
    # 9a0df269, 95946ac9, 185f793e, 4c7ab151
    "cores3": {"before": "aad966de",
               "heap sram free": -39.79, "heap sram largest": -68.0,
               PSRAM: -731.9, "heap gc held": 512.06,
               "sram radio": 3.34, "sram usb": 0.0, "sram audio": 4.84,
               "sram display": 0.0, "sram vm": 0.0, "sram kernel": 0.34,
               "sram system": 0.0, "sram unnamed": 31.29},
    # 9a0df269 to f223ab96, all but a159c90d's descendants; from a159c90d's
    # range on the same ~46 KiB lands internal at the session's end. PSRAM and
    # the largest block from dca295cd on (owner, 2026-12-06): the journey's
    # password starts the SSH server, which keeps its globals parked
    # (native/moy_ssh/README.md, Memory) -- 45 KiB PSRAM, the largest block
    # 60 -> 31 KiB, once; the cover cache swings the end 49 KiB (f07a0551, 679795b2).
    # The gc heap from #386's first-use modules on: the boot's live heap fits
    # the first 1 MiB area, so the session's first app grows the one 512 KiB
    # area the boot grew before, as on the T-Deck and the CoreS3.
    "guition_s3": {"before": "a159c90d",
                   "heap sram free": -16.15, "heap sram largest": -33.0,
                   PSRAM: -756.77, "heap gc held": 512.0,
                   "sram radio": 3.35, "sram display": 0.0, "sram vm": 0.0,
                   "sram kernel": 0.68, "sram system": 0.0, "sram unnamed": 12.18},
    # 9a0df269 to 0732ac1c. The largest block from 960824bf on: the NimBLE
    # pools in PSRAM raised the boot's largest block 160 -> 184 KiB, and the
    # session's end stayed where it was (50-76 KiB, 64 at d6a3868f).
    "p4": {"before": None,
           "heap sram free": -70.28, "heap sram largest": -130.0,
           PSRAM: -965.4, "heap gc held": 0.01,
           "sram radio": 8.67, "sram usb": 0.0, "sram audio": 6.2,
           "sram vm": -0.13, "sram kernel": 0.68, "sram system": 0.0,
           "sram unnamed": 60.2},
    # 9a0df269 to 1256099c; PSRAM from a4e45005 on (owner, 2026-12-06): the
    # SSH server's first start, 46 KiB kept parked, as guition_s3 (f07a0551, 679795b2).
    # The largest block from 960824bf on: the boot's rose 88 -> 104 KiB with
    # the NimBLE pools in PSRAM, and the session's end held at 48 KiB.
    "guition_p4": {"before": None,
                   "heap sram free": -65.99, "heap sram largest": -60.0,
                   PSRAM: -1108.9, "heap gc held": 0.01,
                   "sram radio": 3.34, "sram usb": 0.0, "sram audio": 6.21,
                   "sram display": 0.0, "sram vm": 0.0, "sram kernel": 0.68,
                   "sram system": 0.0, "sram unnamed": 55.78},
}


def _value(probe, name):
    v = (probe.get(name) or {}).get("value")
    return v if isinstance(v, (int, float)) else None


def of_block(block):
    """{name: KiB or None} of NAMES from a record's `drift` block (each
    probe metric's end less its start)."""
    out = {}
    for name in NAMES:
        if name == PSRAM:
            p, g = block.get("heap psram free"), block.get("heap gc held")
            c = block.get("ledger caches") or 0.0
            out[name] = None if p is None or g is None else round(p + g + c, 2)
        else:
            out[name] = block.get(name)
    return out


def moves(start, end):
    """{name: end less start, KiB, or None} of NAMES over two probes'
    metrics ({name: metric}); None where either probe lacks it."""
    block = {}
    for name in set(start) | set(end):
        a, b = _value(start, name), _value(end, name)
        block[name] = None if a is None or b is None else round(b - a, 2)
    return of_block(block)


def metric(name, value):
    """The `drift ` metric of `name` for the record: its own band and floor."""
    better, _margin, floor, band = SPEC[name]
    m = perf_pass.metric(value, "KiB", better, n=1)
    m["band"] = band
    m["min_move"] = floor
    return m


def metrics(start, end):
    """{"drift <name>": metric} over two probes' metrics: the record's drift
    metrics, which the gate holds to the board's history. A metric neither
    probe took is absent; one a probe lost is None."""
    out = {}
    for name, v in moves(start, end).items():
        took = [_value(start, n) for n in
                (("heap psram free", "heap gc held") if name == PSRAM else (name,))]
        if v is None and None in took:
            continue
        out[DRIFT + name] = metric(name, v)
    return out


def bound(entry, name):
    """The worst drift `entry` allows for `name`: its reading plus the margin."""
    better, margin, _floor, _band = SPEC[name]
    v = entry[name]
    return round(v - margin if better == perf_pass.HIGHER else v + margin, 2)


def judge(board, drift):
    """(over, tighten) of a session's `drift` ({name: KiB}, as `moves`)
    against `board`'s allowance: `over` [(name, drift, bound, issue)] past
    it, `tighten` [(name, drift, entry)] beating the entry by more than its
    margin. A board with no entry is over on every metric it measured
    (bound None): its first session's drift is the entry to add."""
    entry = ALLOWANCE.get(board)
    over, tighten = [], []
    for name in NAMES:
        v = drift.get(name)
        if v is None:
            continue
        if entry is None or name not in entry:
            over.append((name, v, None, ISSUES[name]))
            continue
        better, margin, _floor, _band = SPEC[name]
        b = bound(entry, name)
        up = better == perf_pass.HIGHER
        if (v < b) if up else (v > b):
            over.append((name, v, b, ISSUES[name]))
        elif (v > entry[name] + margin) if up else (v < entry[name] - margin):
            tighten.append((name, v, entry[name]))
    return over, tighten


def over_text(board, over):
    return "; ".join(
        ("%s %+.1f KiB, past the allowance %+.1f (%s)" % (n, v, b, i)) if b is not None
        else ("%s %+.1f KiB with no allowance for %s (%s)" % (n, v, board, i))
        for n, v, b, i in over)


def tighten_text(board, tighten):
    return "%s's drift beats its allowance (tools/perf_drift.py ALLOWANCE): %s" % (
        board, "; ".join("%s %+.1f KiB, entry %+.1f" % t for t in tighten))


# -- the cycle: a cart opened and closed ------------------------------------------

CYCLE_PREFIX = "cycle "

# What one cart's open and close may leave behind, KiB, read at the idle desk
# before and after perf_pass.CYCLES of them (perf_pass.Stage.cycle, after one
# open that warms the cart): name -> (better, floor). A move the worse way
# past its floor fails the cycle; each move is also a metric the gate holds to
# the board's history, its floor its own.
#   internal SRAM free: the probe repeats it to within 1 KiB, twice over;
#   its largest block and PSRAM's: TLSF's size classes and where the last
#     allocations fell (the drift's floors), and PSRAM's moves with a gc area;
#   PSRAM outside gc: two readings' 32 KiB;
#   the gc heap held: one area grown is no move (#248), a second is;
#   the gc heap live: what the console keeps of a run (its recent row, the
#     log ring) is the same after each, so a few KiB is a leak's floor;
#   the Lua heap and the buffer registry: a closed run holds none of either;
#   the code area: an open runs the extent it installed once, so used, held
#     and free move by no sector at all.
CYCLE = {
    "heap sram free": (perf_pass.HIGHER, 4.0),
    "heap sram largest": (perf_pass.HIGHER, 32.0),
    PSRAM: (perf_pass.HIGHER, 64.0),
    "heap psram largest": (perf_pass.HIGHER, 576.0),
    "heap gc held": (perf_pass.LOWER, 768.0),
    "heap gc live": (perf_pass.LOWER, 16.0),
    "lua heap sram": (perf_pass.LOWER, 4.0),
    "lua heap psram": (perf_pass.LOWER, 16.0),
    "psram buffers": (perf_pass.LOWER, 4.0),
    "code used": (perf_pass.LOWER, 0.0),
    "code held": (perf_pass.LOWER, 0.0),
    "code free": (perf_pass.HIGHER, 0.0),
}


def cycle_moves(before, after):
    """{name: after less before, KiB, or None} of CYCLE over two memory
    reads ({name: metric}); None where either lacks it."""
    out = {}
    for name in CYCLE:
        if name == PSRAM:
            p = [_value(x, "heap psram free") for x in (before, after)]
            g = [_value(x, "heap gc held") for x in (before, after)]
            out[name] = None if None in p or None in g else round(
                (p[1] - p[0]) + (g[1] - g[0]), 2)
        else:
            a, b = _value(before, name), _value(after, name)
            out[name] = None if a is None or b is None else round(b - a, 2)
    return out


def cycle_metrics(runtime, before, after):
    """{"cycle <runtime> <name>": metric} of every CYCLE name, None where
    either read lacks it (a runtime the board lacks: both empty)."""
    out = {}
    for name, v in cycle_moves(before, after).items():
        better, floor = CYCLE[name]
        m = perf_pass.metric(v, "KiB", better, n=1)
        m["band"], m["min_move"] = 5.0, floor
        out["%s%s %s" % (CYCLE_PREFIX, runtime, name)] = m
    return out


def cycle_over(before, after):
    """[(name, move KiB, floor)] of the CYCLE figures that moved the worse
    way past their floor: what the cycle left behind."""
    out = []
    for name, v in cycle_moves(before, after).items():
        if v is None:
            continue
        better, floor = CYCLE[name]
        if (v < -floor) if better == perf_pass.HIGHER else (v > floor):
            out.append((name, v, floor))
    return out


def cycle_text(over):
    """{runtime: [(name, move, floor)]} as one line."""
    return "; ".join("%s: %s" % (rt, ", ".join(
        "%s %+.1f KiB (floor %.0f)" % (n, v, f) for n, v, f in rows))
        for rt, rows in sorted(over.items()))
