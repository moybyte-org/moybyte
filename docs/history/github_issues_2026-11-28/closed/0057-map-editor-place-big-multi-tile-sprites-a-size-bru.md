# #57 — Map editor: place big (multi-tile) sprites — a SIZE brush

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-30
- **Updated:** 2026-07-10
- **Closed:** 2026-07-10
- **URL:** https://github.com/moybyte-org/moybyte/issues/57

## Description

## Problem
The map editor (#32) stamps a **single 8×8 tile per cell** — `MapEditor.place()` is one `tilemap.mset(cx, cy, n)`, and the palette/brush pick one 8×8 tile id. There's no way to place a **big multi-tile sprite** (16×16 / 24×24) as a unit. The map *zoom* only magnifies the on-screen cells; each cell is still one 8×8 tile.

Big sprites already exist everywhere *except* the map editor:
- the **Paint editor** has a SIZE button — 1 / 2 / 3 = 8×8 / 16×16 / 24×24 (`PaintEditor.cycle_size`),
- carts draw them with `spr(n, x, y, w=2, h=2)` (#30),
- `SpriteSheet.tile_span_image(n, tw, th)` already reads the contiguous block.

Today the only way to get a 16×16 sprite onto the map is to place its 4 sub-tiles by hand — for a 16-wide sheet, `n` / `n+1` / `n+16` / `n+17` in a 2×2 cell block. Tedious and error-prone for a kid building a level.

## Prior art (researched: PICO-8 / TIC-80 / Picotron)
- **PICO-8** — map is 8×8 cells; bigger placement is done with the **selection tool → stamp tool** (select a rectangle of the sheet/map, stamp it as a block; shift+drag in the sprite navigator multi-selects). No fixed "size" brush.
- **TIC-80** — map editor is 8×8 tiles with a rectangular **select tool** (shortcut `3`); its select/copy/paste has historically been limited/buggy. The 8/16/32/64 sizing lives in the **sprite** editor (art), not in map placement.
- **Picotron** — chose a **bigger 16×16 base map tile**; sprites can be 16/32/64, but the **map editor only renders the top-left 16×16 corner** of a larger sprite, and `mget`/flags only read that corner (a known, reported limitation). So even the newest console hasn't fully solved big-sprite-on-map.

**Takeaway:** the two real patterns are (a) a **fixed size brush** and (b) **rectangular select + stamp**. Select+stamp is more powerful but adds modes/tools and reading; a size brush is simpler and matches what a kid already learns in the paint editor. For KidCode's pre-literate / one-tap audience, the **size brush** is the right v1.

## Proposed design — v1: SIZE brush (mirror the paint editor)
A **SIZE** control in the map view cycling 1 → 2 → 3, and `MapEditor.place` stamps the whole `size×size` block of **consecutive tile ids** in one tap:
- `place(cx, cy)` for brush `n`, size `s`: for `dy in 0..s-1, dx in 0..s-1`, `mset(cx+dx, cy+dy, n + dy*cols + dx)` — the SAME contiguous tile-id layout `spr(w,h)` / `tile_span_image` use, so a map-placed big sprite is byte-identical to the code-drawn one. Clamp to the map; skip ids past the sheet.
- `erase(cx, cy)`: clear the `s×s` block.
- SIZE button mirrors the paint editor's; clamp the span to what fits the sheet from `n` (like `PaintEditor._clamp_size`).
- Default SIZE = 1, so today's behavior is unchanged.
- Shared host==device (`runtime/editors.py` + `runtime/console.py` map view), with tests + the device-seed/parity suite kept green.

**Possible later (power feature):** PICO-8/TIC-80-style rectangular **select + stamp** for arbitrary blocks — more flexible, but more UI and reading; likely overkill for the kid audience right now.

## Acceptance
- [ ] A SIZE control in the map editor (1/2/3), default 1 (no behavior change at size 1).
- [ ] Tapping with SIZE=2 places a 16×16 sprite (its 4 tiles) in one tap; erase clears the whole block.
- [ ] The stamped block matches what `spr(n, x, y, w=2, h=2)` renders.
- [ ] Clamped at map + sheet edges; host==device parity; host tests.

Refs: #32 (map editor), #30 (multi-tile sprites), the `PaintEditor` SIZE brush.

Sources: [PICO-8 manual](https://www.lexaloffle.com/dl/docs/pico-8_manual.html) · [PICO-8 Map wiki](https://pico-8.fandom.com/wiki/Map) · [TIC-80 Map Editor wiki](https://github.com/nesbox/TIC-80/wiki/Map-Editor) · [TIC-80 Sprites and Maps](https://github.com/nesbox/TIC-80/wiki/Sprites-and-Maps) · [Picotron manual](https://www.lexaloffle.com/dl/docs/picotron_manual.html) · [Picotron large-sprite map limitation (BBS)](https://www.lexaloffle.com/bbs/?tid=141704)

## Comments (1)

### nikola-j — 2026-07-10

Close-out detail for 653b418 (auto-closed by the commit; posting the summary separately):

**What landed** — the issue's v1 SIZE-brush design, host-verified:
- `MapEditor` mirrors `PaintEditor`'s size model: `SIZES (1,2,3)` + `cycle_size()`; `place()` stamps the whole `stamp_span()` block of consecutive tile ids (`n + dy*cols + dx`) — the exact layout `spr(n,x,y,w,h)`/`tile_span_image` read, with a pixel-parity test proving map-stamped == code-drawn. The span clamps at the sheet edge exactly like `tile_span_image` (no id wrap into the next sheet row), `mset` drops off-map cells, `erase` clears the full square. Default 1 = old behavior byte-for-byte.
- Map view: a SIZE button (`S1/S2/S3`, styled like the zoom `Z1`) in the free top-left d-pad corner slot; `_MAP_SIZE` constant + `MapLayout` base/responsive branches (the #39 base-verbatim contract holds, layout test extended). The tile palette outlines the brush block's other tiles so a 2x2/3x3 pick shows its footprint before stamping.
- The #37 tap-vs-pan revert generalizes to the block: a drag-that-becomes-a-pan restores every stamped cell + dirty/gen (regression test).

**Acceptance** — all boxes: SIZE control default 1 / one-tap 16x16 place + block erase / matches `spr(w=2,h=2)` (pixel test) / clamped at map+sheet edges / host==device by shared staged code, 978 host tests green. End-to-end: drove the console headlessly — SIZE tap → S2 → one map tap stamps `[1,2,17,18]` in Battle City, screenshot-checked.

**Still to smoke on-glass** (rides the next firmware build): the tap flow on the T-Deck/P4.
**Deferred** (per the issue's own scoping): the PICO-8/TIC-80 rectangular select+stamp power tool.
