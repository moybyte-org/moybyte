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
held` carries: the gc heap grows by whole areas (#62), 512 KiB at the first on
the S3 consoles, and a session grows it by one or by none, so PSRAM free
alone reads two sessions of one image half a megabyte apart.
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
ISSUES = {"heap sram free": "#91", "heap sram largest": "#91", PSRAM: "#62",
          "heap gc held": "#62"}
for _part in perf_pass.SRAM_PARTS:
    ISSUES["sram " + _part] = "#91"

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
    "guition_s3": {"before": "a159c90d",
                   "heap sram free": -16.15, "heap sram largest": -33.0,
                   PSRAM: -756.77, "heap gc held": 0.25,
                   "sram radio": 3.35, "sram display": 0.0, "sram vm": 0.0,
                   "sram kernel": 0.68, "sram system": 0.0, "sram unnamed": 12.18},
    # 9a0df269 to 0732ac1c
    "p4": {"before": None,
           "heap sram free": -70.28, "heap sram largest": -106.0,
           PSRAM: -965.4, "heap gc held": 0.01,
           "sram radio": 8.67, "sram usb": 0.0, "sram audio": 6.2,
           "sram vm": -0.13, "sram kernel": 0.68, "sram system": 0.0,
           "sram unnamed": 60.2},
    # 9a0df269 to 1256099c; PSRAM from a4e45005 on (owner, 2026-12-06): the
    # SSH server's first start, 46 KiB kept parked, as guition_s3 (f07a0551, 679795b2).
    "guition_p4": {"before": None,
                   "heap sram free": -65.99, "heap sram largest": -44.0,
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
            out[name] = None if p is None or g is None else round(p + g, 2)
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
