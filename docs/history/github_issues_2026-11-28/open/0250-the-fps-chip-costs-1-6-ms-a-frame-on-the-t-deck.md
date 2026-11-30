# #250 — The FPS chip costs 1.6 ms a frame on the T-Deck

- **State:** OPEN
- **Labels:** area:perf, maturity:idea, build:device
- **Author:** nikola-j
- **Created:** 2026-11-04
- **Updated:** 2026-11-26
- **URL:** https://github.com/moybyte-org/moybyte/issues/250

## Description

The in-game FPS chip (`runtime/system/perf_hud.py`, `PerfHud.draw`) costs **1609–1676 µs per frame on the T-Deck**. On dc01101c (2026-10-22) it cost about 300 µs. Measured in #249: Brick Siege runs at 52 fps with the chip on and 57 with it off. Because of this, SHOW FPS is now off by default (owner, 2026-11-04). The goal is a chip cheap enough to turn back on by default, keeping its current look.

**Where the time goes** (µs per frame):
- Two `ui_draw.perf` calls (measure + paint), about 490 each.
- `cart_text` ×2 at ~30 each; `ui_draw.overdrew` ~50; `Player.overdrew` ~40; `patch_cart_frame` ~37.
- The rest is Python glue.
- Inside a game frame every moy_ui call runs with the caches cold. The measure call takes 325 µs in the frame and 46 µs when repeated at once; the paint call takes 614, then 286.
- With the chip layer present but drawing nothing, the frame costs about 0.2 ms more.

**Constraint:** the pill's corners are antialiased against the game behind them (moy_shape coverage, unless the theme sets `stepped`), so caching its pixels whole would not be pixel-exact.

**Options:**
- moy_ui paints the solid interior from a cache and only the corner and edge coverage fresh.
- Measure only when the text changes (the fps digits change at most a few times a second), and keep the box between changes.
- Collapse the Python glue into one native call.

**Done when:** the chip costs ≤0.3 ms per frame on the T-Deck, measured same-boot A/B under the #249 setup, with pixels unchanged (goldens).

## Comments (1)

### nikola-j — 2026-11-26

**Size on a small-canvas cart (owner, 2026-11-26, iPhone, browser console).** On an imported PICO-8 cart (Celeste, 128×128 canvas) the FPS chip and the perf panel (frame / draw / flush / logic / idle) are drawn in the cart's pixels, so they scale up with the cart: on a phone the chip is a large pill over the play area and the panel covers most of the screen. Brick Siege's larger canvas shows them at a sensible size. The chip and panel should keep one size in screen terms whatever the cart's canvas. Not to fix now (owner).
