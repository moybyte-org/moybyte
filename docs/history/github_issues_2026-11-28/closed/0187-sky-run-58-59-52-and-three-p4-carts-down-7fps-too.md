# #187 — Sky Run 58-59 -> ~52, and three P4 carts down ~7fps too — unattributed, both boards

- **State:** CLOSED
- **Labels:** area:perf, maturity:spec, area:tdeck, build:device
- **Author:** nikola-j
- **Created:** 2026-08-04
- **Updated:** 2026-08-17
- **Closed:** 2026-08-17
- **URL:** https://github.com/moybyte-org/moybyte/issues/187

## Description

Owner-noticed 2026-08-04 while verifying the #163 door-1 build: Sky Run tops out ~52fps. The ledger's trail: 43-45 (pre-extmem-120) -> 51-52 (2026-07-09, 'flush ceiling') -> **58-59** on the 2026-07-10 `-O3` build (render 7.4-7.5ms). The cart had not been re-tested since, so the window spans ~25 days of changes (#184/#186/moybuf/scene conversion/door 1 among many).

NOT obviously #163's door 1: Sky Run is layer/blit-bound (layer 4.9-5.3ms, few fills) and the blit paths kept their own pump pokes; it is also still above its pre-O3 'flush ceiling' band. But 6-7fps against the recorded 58-59 is real.

How to hunt (the #172 lesson: same-shape sessions or the numbers lie): fresh boot, PERF DIAG off, straight to Sky Run, read fps from the HUD chip; then bisect builds (the git trail from `4d87e6b`/the 07-10 master through today's `7c5c8cf` — each build.sh flash is ~30s of esptool). First split candidates: the 07-10 master vs current dev, then halve. A Bench-style fixed-workload port of Sky Run's frame (layer restore + scroll + spr batch) would make the bisect verdicts owner-independent, like #172's Bench did.

## Comments (2)

### nikola-j — 2026-08-07

## This is not T-Deck-only: three P4 carts show the same ~7fps drop

Found while re-measuring the P4 for the libmoy raster work (2026-08-07). Same shape as
Sky Run: a cart sitting well below its last recorded number, window = everything between.

| cart | board | recorded | now | drop |
|---|---|---|---|---|
| Sky Run | S3 | 58–59 (2026-07-10) | ~52 (2026-08-04) | ~6–7 |
| Hop Quest | P4 | 61.2 (2026-07-27, #58) | **54.5** | 7.2 |
| Sakura Lua | P4 | 62.0 | **54.0** | 8.0 |
| Letter Blitz | P4 | 59.5 | **52.0** | 7.5 |

Controls in the same sweep are untouched — Star Catcher 61.9 → 62.0, Brick Siege 61.0 → 62.0
— so it is not a board-wide slowdown.

**It reproduces on `master`.** I flashed master and dev on the same P4 within the hour and
they agree to within run-to-run variance, so whatever this is predates the current raster
work. It also survives a longer settle window (n=9 at 18s, identical to n=4 at 8s), so it is
not a warm-up artifact.

### Why this changes the search

A cause that lands on **both** an Xtensa S3 and a RISC-V P4, on carts as different as Sky Run
(layer/blit-bound), Letter Blitz (text-heavy) and Sakura Lua (Lua + sprite-heavy), is very
unlikely to be board-specific. That points at the shared `runtime/` console rather than
`moy_gfx`, the flush path, or anything in either firmware tree — which is a much smaller
bisect surface than "~25 days of changes" on one board.

### The tooling this issue asked for now exists for the P4 half

> A Bench-style fixed-workload port of Sky Run's frame would make the bisect verdicts
> owner-independent, like #172's Bench did.

`tools/p4_perf.py` (on dev as of `f877cc8`) does that for the P4: resets per cart, forces
PERF diag-0, runs by exact title, and reports the median of settled PERF samples — no human
reading an fps chip. Combined with `tools/p4_autotest.py` a build bisect can run unattended;
each P4 build+flash is ~80s. The P4 is now the cheaper board to bisect on, which inverts this
issue's original plan.

Caveat worth stating: `p4_perf.py` did not produce the 2026-07-27 numbers in #58, so
"regressed" vs "different instrument" is not yet formally separated for the P4 rows. The
bisect settles that too — if an older build measures 61 with today's tool, it is a real
regression; if it measures 54, the ledger entry was taken differently.

Suggest re-titling to drop "T-Deck", since it is at minimum both boards.

### nikola-j — 2026-08-17

Closing: the deficit this issue tracked was erased without ever being attributed, and the question that remains today is a different window, now owned by #66.

The trail: the P4 drops recorded here (Hop 54.5 / Sakura Lua 54 / Letter 52 on 2026-08-07) were gone by 2026-08-15, when #159's L2-cache bump put the whole P4 roster at the 60 cap (22/22) — the cache lever out-lifted whatever the regression was, so a bisect of this issue's window would now be measuring archaeology. The tooling this issue asked for exists and did its first real work: `tools/p4_perf.py` (owner-independent medians) plus `tools/p4_cart_bench.py`, whose Bench referee is now machine-readable for BOTH twins on both boards (the Lua cart reports over a pmem side-channel since 2026-08-17).

Today's below-cap state (heavy carts 48–59) is a NEW window — busy grew ~2.5–3 ms between 2026-08-15 and 2026-08-17 — recorded in #66 with the bisect plan (`a02bb33`..`0272c98`, p4_perf fresh-boot medians). The un-run S3 half of this issue (Sky Run 58-59 → ~52, never re-measured) folds into that same sweep; noted there.
