# #166 — Flaky CI golden: test_cards_editor_320x240_is_byte_identical failed once, green on rerun of identical code

- **State:** CLOSED
- **Labels:** build:host-partial
- **Author:** nikola-j
- **Created:** 2026-07-27
- **Updated:** 2026-08-01
- **Closed:** 2026-08-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/166

## Description

CI run 30285868299 (`6e87acf`, 2026-07-27, Python 3.11 leg) failed `tests/test_responsive_editors.py::test_cards_editor_320x240_is_byte_identical`; the commit touched only `runtime/wm_windowed.py` (no causal path to a 320×240 fullscreen-tier golden), the full suite passes locally in CI order, and a `--failed` rerun of the SAME sha went green. So the golden is nondeterministic under CI load — one flake observed.

A byte-identical golden should not be able to flake: something time-seeded feeds its pixels (caret/blink state? a wall-clock-derived frame count?). Either root-cause the nondeterminism (preferable — the #39 baselines are load-bearing contracts) or move it to the workflow's excluded "wall-clock-flaky redraw tests" set KNOWINGLY. One data point so far; close as noise if it never recurs.

## Comments (1)

### nikola-j — 2026-08-01

## Root-caused and fixed — closing (not as noise)

This issue offered two outs: root-cause the nondeterminism, or close as noise if it never recurs. It is the first one, and the cause was found while chasing a *sibling* of this test.

**It recurred on 2026-07-29, on `test_block_editor_320x240_is_byte_identical`** — same file, same shape — and took CI down on the Python 3.11 leg at 16:25:54 while 3.10 passed the identical commit. That timestamp is the answer:

> The OS bar prints a live **HH:MM**. Each byte-identical test builds **two whole workstations** — seeding ~30 carts each — and compares their rendered frames. A minute boundary falling between the two renders changes **21 bytes of clock text**.

Which is exactly the hypothesis in this issue's last paragraph ("something time-seeded feeds its pixels… a wall-clock-derived frame count?"), confirmed. Under CI load the gap between the two workstation builds is wide enough to straddle a minute; locally it rarely is. That also explains the signature that made this look supernatural: a commit with **no causal path** to a 320×240 golden failing it, and a rerun of the same sha going green.

**Fixed in `5889db3`**: `_quiesce` now pins a constant `_clock_text` alongside hiding the cursor and the toast. `test_cards_editor_320x240_is_byte_identical` — this issue's test — goes through `_render_editor`, which calls `_quiesce`, so it is covered by the same fix rather than by luck. Verified there against a two-hour clock jump.

Worth keeping from that commit: the per-second clock cache is **not** the hook — `bar_layer` compares `now_s == self._clock_at`, so a sentinel forces a recompute every frame instead of freezing it. That was tried the wrong way first.

The goldens stayed load-bearing contracts rather than being moved to the excluded set, which was the preferred outcome here. ~20 CI runs since, and the only red ones were unrelated (a hardcoded path, then the guard written to catch it).
