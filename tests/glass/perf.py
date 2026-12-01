"""The suite's perf record: what its perf checks measure, written as one
record of the `pass` protocol (docs/testing_2026-12.md section 5;
tools/perf_pass.py has the record and the band).

THE PROBE (`probe`) is the drift test's set, taken twice: first thing after
the session's boot (test_perf.py's start probe, whose numbers are the
record's) and last (the drift tests, which hold the end to the start). It is
the idle desk (drawn fps, the collector's stops, loop ms), the heaps after a
collect, internal SRAM by part (the SRAM line) and one capped cart, Star
Catcher, the roster's quietest within a run on every board.

THE RECORD. Where the pass names a file (MOYBYTE_PERF_OUT, with
MOYBYTE_PERF_IMAGE the stamp of the image it flashed), the session's end
writes the record there (conftest's pytest_sessionfinish), and the pass
appends it to the board's history for tools/perf_ledger.py.
"""

import contextlib
import fcntl
import os
import time

import glass
import perf_pass

PROBE_CART = "Star Catcher"


class Run:
    def __init__(self):
        self.t0 = time.monotonic()
        self.metrics = {}
        self.errors = {}
        self.phases = {}
        self.conditions = {}
        self.start = None
        self.drift = {}


RUN = Run()


def stage(board):
    """A perf_pass.Stage over the suite's board."""
    return perf_pass.Stage(board, glass.BOARD, str(glass.BOARD_DIR),
                           log=lambda s: print("perf: " + s))


class Taken:
    """The metrics a run of phases took, each with the phase that took it."""

    def __init__(self, st):
        self.st = st
        self.by = {}

    def phase(self, label, fn):
        before = dict(self.st.metrics)
        self.st._phase(label, fn)
        for k, v in self.st.metrics.items():
            if before.get(k) is not v:
                self.by[k] = (label, fn)


@contextlib.contextmanager
def lock():
    """The machine's perf lock, held while a check measures a cart: the
    pass runs every board's suite at once, and two consoles in the same
    two-player cart form a match and measure its shared tick."""
    d = os.path.join(os.path.expanduser("~"), ".cache", "moybyte")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "perf.lock"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def probe(st, taken):
    """The probe set into `st.metrics` (THE PROBE)."""
    taken.phase("desk idle", st.desk_idle)
    taken.phase("heap", st.heap)
    taken.phase("sram", st.sram)
    taken.phase("desk idle loop", st.desk_loop)
    with lock():
        taken.phase(PROBE_CART, lambda: st.cart(PROBE_CART))


def image():
    stamp = os.environ.get("MOYBYTE_PERF_IMAGE") or "?"
    return {"stamp": stamp, "flashed": bool(os.environ.get("MOYBYTE_PERF_IMAGE"))}


def record(metrics=None):
    """The suite's record as it stands (or of `metrics`)."""
    return perf_pass.record(
        glass.BOARD, dict(RUN.metrics if metrics is None else metrics),
        image()["stamp"], image=image(), secs=time.monotonic() - RUN.t0,
        conditions=dict(RUN.conditions, phases=RUN.phases),
        errors=RUN.errors, protocol=perf_pass.protocol(perf_pass.PASS))


def gate(st, taken):
    """`st`'s metrics into the run's record; [(name, value, baseline, band
    %)] of those past their band. The bounds report and gate nothing while
    each board warms (docs/testing_2026-12.md, P4)."""
    RUN.metrics.update(st.metrics)
    RUN.errors.update(st.errors)
    RUN.phases.update(st.phases)
    RUN.conditions.update({k: v for k, v in st.conditions.items()
                           if k not in RUN.conditions})
    return []


def worse_text(worse):
    return "; ".join("%s %s against a baseline of %s (band %.0f%%)"
                     % (n, v, b, bd) for n, v, b, bd in worse)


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
