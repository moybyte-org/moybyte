# #1 — Launcher: scroll the cart list (touch + trackball)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-24
- **Updated:** 2026-06-25
- **Closed:** 2026-06-25
- **URL:** https://github.com/moybyte-org/moybyte/issues/1

## Description

The launcher shows a fixed window of carts (Launcher.VISIBLE in kid_runtime.py). With more carts than fit on screen there is no way to reach the rest on device.

Add scrolling:
- Touch: drag up/down to scroll the list.
- Trackball: scroll when navigating past the visible window (the launcher already draws up/down arrows).
- Idea from testing: autoscroll when the pointer dwells in the lower region of the launcher.

Files: kid_runtime.py (Launcher class, tile_at, _scroll).

## Comments (1)

### nikola-j — 2026-06-25

Resolved on the `fleet-integration` branch (not yet merged to `master` / no PR).

Implemented launcher cart-list scrolling:
- **Touch** drag-to-scroll up/down on the cart list, plus dwell autoscroll at the top/bottom edge band.
- **Trackball/keyboard** nav scrolling preserved (window follows the selection), with `^`/`v` affordances that reflect scrollability at both ends.

Code review caught and fixed two bugs that made a deliberate tap open the *wrong* cart:
- autoscroll edge-bands overlapped the first/last visible tile (held tap mis-routed) → autoscroll now gated on a real drag;
- downward drag floored on negative deltas so 1px scrolled a whole row → now truncates toward zero (symmetric up/down).

Covered by `tests/test_launcher_scroll.py`.
