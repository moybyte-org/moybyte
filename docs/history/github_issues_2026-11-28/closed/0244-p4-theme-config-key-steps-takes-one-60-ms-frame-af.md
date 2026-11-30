# #244 — P4: Theme Config key_steps takes one ~60 ms frame after the Code bench rows (dev, order-dependent)

- **State:** CLOSED
- **Labels:** area:perf, maturity:idea, area:editor, area:p4, build:device
- **Author:** nikola-j
- **Created:** 2026-10-29
- **Updated:** 2026-11-01
- **Closed:** 2026-11-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/244

## Description

On the P4, `tools/input_bench.py`'s **Theme Config text, key_steps** row has a ~78 ms p90. One frame is ~60 ms of content (`home` 2.6), and it shows on dev at both c2211b23 and 085dca37 (78.2, 78.3). The rc_e6a6cfe1 baseline row was 24.3.

- It is not a collection: the GC log showed none in that frame.
- It shows only in a FULL-ORDER run, where the Code rows run before Config. It did not show in the subsets "Code full screen + Theme Config text" or "Code long line + Theme Config text", nor in a run where the Code rows broke.

Found while gating #243 step 1, and not caused by it (dev has it). The clue is whatever the Code rows leave behind: a cache, a layer, a held page, `win_full.menu` (since guarded by the bench on branch ui1), or a text record.

## Comments (1)

### nikola-j — 2026-11-01

Gone since Theme Config moved onto ui.text_view (3152e7732, 4764fea0f). On the P4, #66 now has Theme Config at 23-33 ms, down from 70-111. The cause was never named, so the next full-order bench should look at key_steps again.
