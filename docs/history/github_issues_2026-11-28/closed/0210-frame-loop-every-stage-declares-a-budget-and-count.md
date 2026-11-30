# #210 — Frame loop: every stage declares a budget and counts its own deadline misses

- **State:** CLOSED
- **Labels:** area:perf, maturity:spec, area:tooling, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-08-27
- **Updated:** 2026-09-18
- **Closed:** 2026-09-18
- **URL:** https://github.com/moybyte-org/moybyte/issues/210

## Description

**Status:** OPEN — spec.
**Relates to:** #66 (the perf ledger — this is how a number in it gets attributed), #208 (shared bodies with no executable coverage — the registry this should land on), #58 (P4 numbers), #107 (the periodic render-spike staircase: an open hunt this mechanism would have shortened)

## One line

Every stage of the frame loop declares a time budget and counts its own misses, so "the frame was slow" becomes "**this stage** was slow" without anyone going hunting.

## The problem

Attribution is currently detective work. We measure the frame in aggregate — `PERF`, `HITCH`, `DRAWBRK`, `DRAW2`, `CHROMEBRK`, `PUMP` — and when a number moves, somebody guesses at a suspect and adds a probe for it by hand. `13c3d9e` ("the PERF line says when a lockstep match is eating the frames") is exactly that: a hand-added accusation against one suspect, written after a hunt. #107 is an open hunt of the same shape that has been running for weeks.

The loop itself is already the right place to fix this, because its order is a pinned invariant (`runtime/device_boot.py:552`):

```
inputs -> dev channel -> idle tick -> pointer -> present -> frame
       -> backlight gate -> pump.tail -> tail -> pace -> account
```

Ten named stages, one author, order tests in `tests/test_device_boot.py`. Nothing about them is measured individually.

## Shape

Each stage carries a declared budget and reports three numbers:

| field | meaning |
|---|---|
| `budget_us` | declared, per stage — what this stage is supposed to cost |
| `last_us` | the most recent sample |
| `max_us` | high-water mark since the last reset |
| `misses` | count of frames where `last_us > budget_us` |

- **A stage with no declared budget reports `None`, never `0`.** Same rule as everywhere else: a frozen `0` is also what a broken meter looks like, and that ambiguity is what hid `fold=0` for weeks.
- **`misses` is the field that matters.** `max_us` alone is noise on a console that GCs; a miss *count* against a declared budget is a statement about intent, and it survives being read once a minute over serial.
- Reset on cart start/exit so a run's numbers aren't polluted by the launcher's.

## Where it should live

On the meter registry, not as an eleventh diag line. Today every meter has its own route — the `perf_capture`-gated `PERF`/`PUMP`/`I2CSTAT`/`DRAWBRK` lines, `bounce_stats`, `overlap_stats`, `fold_count`, `pump_last_us`, the `state` blob — and which routes exist differs per board, so the Guition denies `device_diag` and has no `PUMP` line at all while its `state` route works fine.

Deadline misses are just meters. If they land on a shared registry where a board registers only the levers it has, then `state` is a dump of it, `PERF` is a selection of it, the web console can read it, and "report a missing lever as 0" stops being a rule anyone has to remember. **That unification is #208's territory** — this issue should ride it rather than grow a parallel route.

## Cost

The measurement is a `ticks_us` pair per stage, which is what `perf_capture` already pays for the whole frame. Gate it the same way (`perf_capture`), so kid mode pays nothing. The accounting itself is integer compares.

## Done when

- Every stage in the pinned order declares a budget or explicitly declares none.
- `state` reports `{stage: {budget_us, last_us, max_us, misses}}` on all three boards, with `None` where a board has no such stage.
- Host tests pin the field shape and the miss arithmetic; the order tests in `tests/test_device_boot.py` gain a companion asserting every stage in the order is represented.
- One existing open perf hunt (#107 is the candidate) is re-run against it and the report says which stage, or says explicitly that no stage is over budget — which is itself a finding.

## Comments (2)

### nikola-j — 2026-09-08

## The stage meters in anger, and the one field they were missing (2026-09-08)

First real attribution run against these on glass (#220, Guition P4). The
routing works exactly as designed: `diag 1` arms them, `state` dumps them on a
board that stages no `device_diag`, `ws.stage_meters.reset()` between a run's
settle and the sample keeps the launcher's frames out, and every stage the
board has a hook for reported while `tail`'s budget stayed `None`. The
`perf_capture` gate meant no rebuild was needed to get a table.

**What was missing: a mean.** `last_us` is one arbitrary frame and `max_us` is
the run's worst GC — neither answers "where does the frame go", which is the
question the meters exist for. Reading `last_us` repeatedly over serial is
also biased: the frame a `state` command lands in is the frame that just did
serial work. So `report()` now carries `avg_us` beside them, from a rolling
sum and count (`total`/`seen`).

Two details that are the design, not incidentals:

- The sum **halves itself with its count** at `_MEAN_CAP = 1 << 28`. An
  accumulator that walks past the 30-bit small int under REPR_C starts
  allocating a bignum on every frame — a meter paying for itself in exactly
  the pathology it exists to find. The halving also makes the mean a window,
  which is the more useful reading on a console whose cadence changes with
  the cart.
- `n` and `misses` stay **lifetime** counts and get their own lists. Halving
  the miss denominator would misreport the miss ratio, which is the field the
  class docstring says is the one that matters.

Cost is one add and one compare more per `mark`, still allocation-free, still
behind `perf_capture`. `tests/test_device_boot.py` pins the mean, the fold and
that `n` survives it; `tests/test_dev_channel.py` pins the new field in the
`state` shape.

**One wart worth knowing.** `report()` builds a plain dict, so on device the
stages come back in MicroPython's hash order, not `STAGE_ORDER` — the host
test asserts the order and passes because CPython dicts are insertion-ordered.
Not worth a fix (any reader can sort by `STAGE_ORDER`, which is exported), but
a tool that trusts the wire order will be wrong on glass.

The meters did their job: they turned "~8ms is spent outside the draw" into
"4.10ms is, and cutting it changes nothing because the PPA fence absorbs it
1:1" in two measurements. Full table and the verdict in #220.

### nikola-j — 2026-09-18

Shipped on `dev` (`5370579`). Each of the eleven names in the pinned stage order (inputs, dev, idle, pointer, present, frame, backlight, pump.tail, tail, pace, account) declares a budget and reports `budget_us` / `last_us` / `max_us` / `misses` / `n`. `misses` is the field that matters — a high-water mark alone is noise on a console that GCs, while a COUNT against a declared intent survives being read once a minute over serial; `n` is the denominator it is only readable against. `n` and `misses` are lifetime counts on their own lists, so the fold cannot halve the miss denominator. One add and one compare per `mark`, still allocation-free, still behind `perf_capture`.

They earned it immediately: on the 10.1" Guition they turned "~8ms is spent outside the draw" into "4.10ms is, and cutting it changes nothing because the PPA fence absorbs it 1:1" in two measurements (`5133a25`, table in #220).

Guards: `tests/test_device_boot.py` pins the mean, the fold and that `n` survives it; `tests/test_dev_channel.py` pins the new field in the `state` shape.

One wart, recorded rather than fixed: `report()` builds a plain dict, so on device the stages come back in MicroPython hash order, not `STAGE_ORDER`. Any reader can sort by `STAGE_ORDER` (exported); a tool that trusts the wire order will be wrong on glass.
