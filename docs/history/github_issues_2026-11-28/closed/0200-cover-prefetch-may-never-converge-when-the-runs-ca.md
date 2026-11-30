# #200 — Cover prefetch may never converge when the runs cache evicts

- **State:** CLOSED
- **Labels:** area:perf, maturity:spec
- **Author:** nikola-j
- **Created:** 2026-08-15
- **Updated:** 2026-09-18
- **Closed:** 2026-09-18
- **URL:** https://github.com/moybyte-org/moybyte/issues/200

## Description

Surfaced by a **single** unreproduced failure of `tests/test_cover_pipeline.py::test_prefetch_stops_once_every_cart_is_known` on 2026-08-15 (`assert True is False` — `ws._cover_seen` never went False). Filing the mechanism, not the flake, because if the mechanism is real the symptom is an idle console walking the cart list forever — precisely what that test exists to prevent.

## Why "it was just CPU load" is not the answer

`Workstation._cover_prefetch_tick` (runtime/console.py, ~2236) has **no time budget**. It warms exactly one cart's runs per tick, then prebuilds, then clears `_cover_seen`. The tick count is deterministic, so wall-clock pressure should not change the outcome.

Measured on the test's own fixture: 37 carts, converged after **42** of the 200 ticks the test allows (23 cover-less, 14 runs cached, 0 still-unknown). A 4.8x margin. For this to fail, something has to nearly 5x the tick count.

## The candidate

The walk's convergence test is `self._cover_runs_get(path) is not None`, and `_cover_runs` is pixel-capped and LRU (`_COVER_CACHE_MAX_PIXELS`). If warming cart N evicts cart 1's runs, cart 1 becomes unknown again and the loop never terminates: `_cover_seen` stays True and the prefetch re-arms forever.

That failure mode depends on cart count and cover *size*, not on load, so a fixture set or a real card slightly larger than today's could cross it. Today's margin is comfortable; the open question is whether it is a margin or a cliff.

## Next step

Force `_COVER_CACHE_MAX_PIXELS` down (or the cart count up) and see whether `_cover_seen` ever clears. If eviction is the cause, the fix is to record "runs were known once" separately from "runs are cached now", so the walk converges even when the cache is under pressure — the two questions are genuinely different and the code currently conflates them.

## Not reproduced

4 clean full-suite runs (2218 passed, 22 skipped), the file in isolation (12 passed), the single test in isolation, and the direct convergence probe above. The one failing run happened to be racing a concurrent `make firmware-build-p4`, which is suggestive but, per the above, not sufficient on its own.

## Comments (1)

### nikola-j — 2026-09-18

Fixed on `dev` (`3316cef`). The mechanism was real, and it was the conflation the body named: "runs are cached now" and "this cart has been walked" are different questions, and the walk asked the first.

`CoverCache.prefetch_tick` now makes ONE PASS PER ARM over both phases. Two cursors advance monotonically and neither is rewound by a cache miss, so the arm terminates in at most (roster + prebuild specs) ticks whatever the LRU does. Measured before the fix, with more cover bytes than `_COVER_RUNS_MAX_BYTES`: 2000 ticks, 2000 loads, latch never cleared — against 83 ticks / 73 loads for the same roster with the cache big enough.

Guards in `tests/test_cover_pipeline.py`: `test_prefetch_stops_with_a_runs_cache_too_small_for_every_cover`, `test_prefetch_stops_with_a_cover_cache_too_small_for_the_visible_set`, `test_prefetch_converges_on_a_machine_too_slow_for_the_build_budget`, `test_prefetch_stops_once_every_cart_is_known` — all four pass. `7b2e802` separately made a cover the heap refuses a missing thumbnail rather than a dead prefetch.
