# #30 — Sprite editor: background/large-sprite editing + drag-to-draw (touch)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-25
- **Updated:** 2026-06-26
- **Closed:** 2026-06-26
- **URL:** https://github.com/moybyte-org/moybyte/issues/30

## Description

The current `SpriteSheet` editor (`runtime/editors.py`, shared host+device) only handles a grid of small sprites. Two related gaps:

### 1. Background / large-sprite editing needs a different interface
Editing a backdrop or a sprite larger than one tile doesn't fit the current single-cell view. Probably needs a different interface — e.g. a scrolling/pannable canvas so you can work on something bigger than the 320×240 screen, or a zoom + pan model.

Look at how **TIC-80** and **Picotron** do this:
- TIC-80: map editor vs. sprite editor split; sprites can span multiple tiles (2x2 etc.), map is a scrollable tile grid.
- Picotron: larger sprite sheet with pan/zoom, and a separate map/userdata workflow.

Decide what fits the kid-console model (scroll vs. zoom vs. dedicated map editor) and keep the drawing API identical across host (`runtime/canvas.py`) and device (`kc_compositor`).

### 2. Drag-to-draw on the sprite editor (must work with touch)
Right now drawing is per-pixel tap/click. Add **drag to draw** — press and move paints a stroke. This must work with **touch** on the device (T-Deck), not just mouse on the host. Wire it through the shared input path so host (mouse drag) and device (touch drag) behave the same.

Both changes land in the shared `runtime/editors.py` / `runtime/console.py` so the host sim and the MicroPython device stay one codebase.

## Comments (3)

### nikola-j — 2026-06-26

**Part A + B implemented + on master.** **Drag-to-draw**: press-and-move paints a continuous stroke (Bresenham line-fill so a fast drag leaves no gaps), via the shared pointer path so host mouse-drag == device touch-drag; also applied to the map editor. **Larger sprites**: a SIZE button cycles 1×1 / 2×2 / 3×3 in the paint editor, plus a cart-facing `spr(n, x, y, w=2, h=2)` multi-tile span (host + device). 276 tests. **Unverified on device:** touch-drag hit-testing / GT911 poll cadence vs drag speed — needs your hardware feel-check. Left OPEN for testing.

### nikola-j — 2026-06-26

🤔 **One decision left on this issue — the bigger "background / larger-than-screen" interface** (the issue's "decide what fits"). The 2×2/3×3 sprites above cover "a bigger character"; this is about full backgrounds. Three options:
1. **Zoom+pan over one big sheet** (Picotron-style) — most new UI; true freehand backdrops; fiddly on a small touch screen.
2. **Tile-grid composition via the map editor (#37)** — *recommended*: backgrounds are assembled from tiles you paint + place; `map()` renders them; near-zero new UI, already shipping. Not freehand.
3. **Dedicated full-screen backdrop canvas** — true freehand full-screen art; new storage + on-device memory cost.

**My rec: option 2** (the map editor #37 + the new multi-tile sprites already deliver the practical need). **To decide:** accept 2 (nothing more to build — I'd then resolve this part), or pick 1/3 to build.

### nikola-j — 2026-06-26

✅ **Verified — drag-to-draw + larger sprites (1×1/2×2/3×3) work** (owner: "works").

**Resolving the open decision** (background / larger-than-screen editing): going with **Option 2 — compose backgrounds from tiles via the map editor (#37)** rather than building a separate full-screen freehand canvas. The map editor is now the background-building path (touch-pan + an empty/sky tile are being added there), and the multi-tile sprites cover "a bigger character." Closing #30; full-screen freehand backdrops can be reopened later if a real need shows up.
