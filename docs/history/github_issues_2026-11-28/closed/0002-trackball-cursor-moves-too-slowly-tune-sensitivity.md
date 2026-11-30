# #2 — Trackball cursor moves too slowly: tune sensitivity

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-24
- **Updated:** 2026-06-25
- **Closed:** 2026-06-25
- **URL:** https://github.com/moybyte-org/moybyte/issues/2

## Description

The trackball-to-cursor mapping feels slow crossing the 320px screen.

Increase the per-pulse step and/or add light acceleration so fewer rolls cover the screen, while keeping it controllable for kids.

Files: kid_runtime.py (_cursor_delta, fed from TrackBall.poll pulse counts; the run_desktop loop).

## Comments (1)

### nikola-j — 2026-06-25

Resolved on the `fleet-integration` branch (not yet merged to `master` / no PR).

Tuned `_cursor_delta` (shared console, used by `run_desktop`): per-pulse base step 4→7 and added light acceleration (coefficient 1→2 on the quadratic term), so a brisk roll crosses the 320px screen in ~3 rolls instead of ~5 while single-pulse precision is retained.

This is a feel tweak — final tuning should be confirmed on the physical T-Deck. Logic (sign symmetry, integer output, accel growth) is covered by `tests/test_launcher_scroll.py`.
