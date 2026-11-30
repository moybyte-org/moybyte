# #32 — Native tilemap render primitive (map()) — one C call instead of per-tile draws

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-25
- **Updated:** 2026-06-26
- **Closed:** 2026-06-26
- **URL:** https://github.com/moybyte-org/moybyte/issues/32

## Description

## Problem

Tile-based carts redraw their whole tilemap cell-by-cell every frame, and each cell is several `rect`/`spr` calls. On device every one of those crosses MicroPython→C, and the per-call overhead dominates.

Measured on **Hop Quest** (`system_carts/platformer.kcart`): a static 20×13 level with **127 solid tiles, drawn at 3 calls each = 381 draw calls/frame** (`main.py:240`), plus a full grid scan with string indexing — for geometry that never moves. Result: ~10 FPS, almost all of it spent in those calls, not in the pixels or the display bus. (Flush-bound carts that draw less sit ~22 FPS — see the SPI-tuning issue.)

This is the pattern PICO-8 / TIC-80 solve with a single native `map()` primitive: one call blits a whole tilemap region from the map data + sprite sheet. Nobody writes the 381-call version there because the engine gives them the fast one.

## Proposal

Add a native tilemap blit, e.g. `map(cells, sheet, x, y, ...)` backed by `kc_gfx` (the existing RGB565 C kernel — `native/kc_gfx/modkc_gfx.c`), so an entire tilemap region is one C call instead of hundreds of Python-dispatched draws. Sketch:

- A `kc_gfx.blit_map(dst, dw, dh, dx, dy, cells, map_w, map_h, tile_atlas, tile_w, tile_h, key)` that walks the index grid in C and blits each tile from a pre-converted RGB565 atlas (reuse the per-sprite RGB565 cache already added for `spr`).
- A cart-facing `map()` in the drawing API (host + device, identical signature — the v0.4 portability contract), matching TIC-80's `map()` shape so carts stay portable.
- Bonus: caching the static layer (draw map once → blit each frame) effectively makes the background free.

## Why it matters

This is the single biggest lever for tile games feeling smooth on-device, independent of the runtime decision (#6) and the display-bus ceiling. It's also a prerequisite for any real platformer/RPG content.

Related: #30 (sprite/background editing — produces the tiles this consumes), #11 (TIC-80-compatible API — `map()` lives there), #6 (Lua-first vs MicroPython — native draw ops are the deeper version of this).

Context: surfaced while fixing on-device rendering perf (native `kc_gfx` path for `cls`/`rect`/`spr` + sprite RGB565 cache + on-screen FPS counter).

## Comments (2)

### nikola-j — 2026-06-26

## Implemented — needs an on-device FPS reading to close

`map()` is implemented on branch `worktree-agent-af3171f96684b7f33` (commit `bf68fd8`, not merged/pushed):

- **`TileMap`** (`runtime/editors.py`) + `map.kmap` blob in the `.kcart` (mirrors `sprites.kgfx`); `mget`/`mset`; stored/seeded via `kid_carts` + the generator (`tools/gen_device_carts.py` → `cart["map"]`).
- **Cart API** `map(mx,my,w,h,sx,sy,colorkey,scale)` + `mget`/`mset` in **both** `make_api` backends (identical signature).
- **Native `kc_gfx.blit_map`** (C): walks the cell grid and blits each tile from a pre-converted RGB565 atlas in one call, bounds-clamped like `blit565`; `DeviceCanvas.map()` drives it with a Python per-tile fallback. Host `Canvas.map()` is a pure-Python reference.
- **Hop Quest converted**: the static 20×13 level is now one `map()` call (was ~381 per-tile draws), collision reads `mget()`.

### Verification (host)
- **222 tests pass** (TileMap/map/mget/mset, `map.kmap` round-trip + seed + host↔device parity, "Hop still plays").
- The C compiles + links; a Python port of `blit_map` produces **pixel-identical RGB565** to the host renderer over the full Hop level (0 mismatches / 76,800 px).

### Predicted FPS (to confirm on device) — reasoned from this issue's own data
At 10 fps Hop's ~100 ms frame ≈ ~45 ms shared flush ceiling + ~55 ms of per-tile MicroPython→C dispatch; lighter carts are flush-bound at ~22 fps.

| build | Hop | why |
|---|---|---|
| speedups OFF (Python path) | ~10 | baseline |
| speedups ON (native blit, **same 381 calls**) | **~10–12** | blit cuts per-call pixel cost, not the call **count** — Hop is dispatch-bound |
| **`map()`** (381 dispatches → **1**) | **~18–22** | dispatch collapsed; lands near the flush ceiling (offset slightly by the now-*textured* ground) |

**Measurement protocol:** flash each build, clear `/sd/kidcode/carts` before the map build (so the converted Hop seeds), run Hop, read the bottom-right FPS overlay.

**Data-driven next step:** if `map ≥ ~18` → the lever works, land it + optionally add static-layer caching (the "background nearly free" bonus). If `map` stays low → the bottleneck is the SPI flush ceiling, not draw calls (separate issue), and caching won't help.

### Unverified
On-device FPS itself (no hardware run available); the textured ground tile is a close-but-not-byte-identical match to the original solid block (gameplay identical).

### nikola-j — 2026-06-26

✅ **Renders correctly on hardware** — Hop Quest and Battle City both draw their tilemaps via the single native `map()` blit. Closing the feature.

⚠️ **Perf reality (important, feeds #43/#44):** on device Hop Quest measured **~12 fps** and Battle City **14–15** — *below* the predicted ~18–22 for Hop. So collapsing 381 per-tile calls → 1 did **not** produce the predicted jump, which means Hop's frame is **not** primarily draw-*call*-bound after all — the ceiling is the SPI flush + per-frame MicroPython cost, not dispatch count. Logged this in #43/#44: it tempers the expected payoff of the sprite-batch lever (#43) and strengthens the case for the DMA flush-overlap (#44 step 3) + the runtime question (#6) as the real levers.
