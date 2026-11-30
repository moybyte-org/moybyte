# #5 — Project gallery: add Pet and Tiny Runner system carts

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-24
- **Updated:** 2026-06-25
- **Closed:** 2026-06-25
- **URL:** https://github.com/moybyte-org/moybyte/issues/5

## Description

Grow the seed cartridges (system_carts and CARTS in kid_runtime) beyond wallpapers: a Pet cart and Tiny Runner as a cart, all duplicate/edit/run-able.

Milestone 4 in KidCode_Console_Plan_v0_4.md.

## Comments (1)

### nikola-j — 2026-06-25

Resolved on the `fleet-integration` branch (not yet merged to `master` / no PR).

Added **Pixel Pet** and **Tiny Runner** as system carts (plus Hop Quest + Tap Only Red from #19), all duplicate/edit/run-able with a "Make it mine" card set and attract auto-play. Their characters are real, editable sprite-sheet tiles (not hardcoded ASCII), selectable via sprite-tile picker cards (see #15).

Registered in both `system_carts/` (host) and the embedded device `CARTS` in `kid_runtime.py` — and a new `tests/test_device_seed_parity.py` now enforces the two stay byte-identical so they can't silently drift. Gameplay covered by `tests/test_seed_carts.py`.
