# #215 — Map editor: an OVERVIEW zoom rung — most shipped maps no longer fit at the most zoomed-out level

- **State:** CLOSED
- **Labels:** maturity:spec, area:editor, build:host
- **Author:** nikola-j
- **Created:** 2026-09-01
- **Updated:** 2026-09-18
- **Closed:** 2026-09-18
- **URL:** https://github.com/moybyte-org/moybyte/issues/215

## Description

Most shipped maps no longer fit in the Map editor at its most zoomed-out level, so a
kid editing them pans blind through a level they can never see whole.

## The numbers

The map view's available rectangle is 192x164 px on the 320x240 board. Shipped maps:

| cart | map | fits at default zoom? |
|---|---|---|
| brick_siege / _lua | 15x15 | yes |
| ray_test / ray_lua | 16x16 | yes |
| letter_blitz | 20x10 | yes |
| platformer (Hop Quest) | 40x26 | **no** |
| harpoon_pop | 40x30 | **no** |
| layer_test | 64x30 | **no** |
| scroll_demo (Sky Run) | 100x30 | **no** |

## Why bumping the fit constants does not fix it

`_MV_FIT_COLS` / `_MV_FIT_ROWS` in `runtime/map_editor_ui.py` feed `_mv_default_cell()`,
which picks the largest cell showing that many rows/cols. But `map_editor_ui.py:895` is

```python
scale = max(1, cell // sheet.TILE)
```

`spr` only upscales by whole numbers, so **8px is the floor**: below it a tile cannot
shrink and instead spills over its neighbours (`off` goes negative). Measured:

- target 24x20 -> 8px cell, crisp, shows 24x20 — the most that renders correctly
- target 40x30 -> 4px cell, 8px tiles in 4px cells, the map renders as an unreadable smear

So no constant fits a 40-wide map, let alone Sky Run's 100.

## The shape of a fix

Add an OVERVIEW rung below the current default: when the cell is under 8px, stop drawing
tile images and draw each cell as a solid block of its tile's dominant colour — a minimap.
It is legible at 2-4px per cell, fits any map, and is the view a kid actually wants when
asking "where am I in this level". The existing zoom rungs (8/16/24/32) stay as-is for
detail work.

Alternatives considered: `sspr` can stretch to an arbitrary destination rect, so a true
downscale is possible, but at 4px a downscaled 8x8 tile is noise — a dominant-colour block
reads better and costs less.

## Note for whoever picks this up

`_MV_FIT_COLS = 20  # widest shipped map (platformer)` has been **wrong since layer_test
shipped at 64x30** — it was read as a survey of shipped maps when it is really a fit
target. Whatever lands here should make that distinction explicit in the comment, or the
next reader will re-derive the same wrong conclusion.

The constant is mirrored byte-identically in all three `firmware/*/modules/map_editor_ui.py`.

Found while giving Hop Quest, Sky Run and Harpoon Pop real tilemaps (seed-cart asset pass,
2026-09-01). Umbrella: #95.

## Comments (1)

### nikola-j — 2026-09-18

Shipped on `dev` (`9541c95`, `6b876a9`). The OVERVIEW rung is a sentinel appended LAST to `layout.zooms` on every tier, not a fixed size: its cell is fitted to the map that is open, floored at 4px, and the view pans below that floor. Below one tile-pixel per cell each cell paints its tile's DOMINANT COLOUR — at 4px a downscaled 8x8 tile is noise, and a dominant-colour block reads better and costs less.

The stale-constant trap in the body is closed too: `_MV_FIT_COLS = 20 "widest shipped map"` is gone, and the comment in its place says explicitly that the target is the whole map whatever its size, so nothing here needs updating when a wider one ships.

Guards: `tests/test_map_overview_v215.py`, plus `tests/test_responsive_editors.py` and `tests/test_v04_userland.py`.
