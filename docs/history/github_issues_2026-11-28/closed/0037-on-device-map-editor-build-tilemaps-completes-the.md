# #37 — On-device map editor (build tilemaps; completes the map() loop #32)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-26
- **Updated:** 2026-06-26
- **Closed:** 2026-06-26
- **URL:** https://github.com/moybyte-org/moybyte/issues/37

## Description

Now that `map()`/`mget`/`mset` + the `map.kmap` format exist (#32), kids still can't *create* a map on-device — only Hop's hardcoded level uses it. Add a map editor mirroring the paint editor: a tile palette to pick a sprite id, a pannable map grid, tap-to-place (`mset`)/erase, save to `map.kmap`, and a nav button to open it. Host==device, indexed canvas, MicroPython-safe. **In progress** (autonomous build agent). Related: #32, #30 (sprite editing).

## Comments (4)

### nikola-j — 2026-06-26

**Implemented + on master.** On-device map editor mirroring the paint editor: `MapEditor` core (place/erase/pick/select-brush/pan over the cart's live `TileMap`), a `menu_view=="map"` UI (panned map grid, paged tile palette, pan d-pad, ERASE/SAVE/CLOSE), a MAP nav button + grid glyph, and `save_map` → `map.kmap` via the SD wrapper. Edits are picked up live (`TileMap.gen` bump). 240 tests; host-rendered and it reads cleanly (grid + palette legible).

Owner UX decisions to maybe revisit: paged 4×4 tile palette (vs scroll) for the 256-tile sheet; 14px cells (8×8 tile centered, no upscale); pointer-only pan (no drag / hold-repeat); no trackball nav in map view.

Needs on-device check: touch hit-testing, 14px-cell/palette legibility at 320×240, and the SD `map.kmap` write. Leaving OPEN until you've tested on hardware.

### nikola-j — 2026-06-26

🛠️ **Two device-test bugs found → fix in progress.**
1. **Can't pan with touch**, and the map is larger than the 320×240 view, so panning is essential to edit it. → add **touch-drag panning** (tap = paint, drag = pan).
2. **No empty/"sky" tile** to place (missing in Hop Quest and Battle City). → make the **empty tile (index 0 / transparent) a selectable palette entry** so you can paint sky/clear cells.
Dispatched a fix agent (host-tested, shared `runtime/`). Will report repro steps when it lands.

### nikola-j — 2026-06-26

✅ **Both fixes merged to master** (`e3a49f0`). 412 tests green.

- **Touch-drag pan:** in the map view, **tap = paint one cell, drag = pan** (a drag past ~6 px latches into a pan and *reverts* the press-edge stamp, so a pan never leaves a stray tile and never falsely dirties the map). The on-screen d-pad still pans, and WASD/arrows now pan too.
- **Empty/"sky" tile:** a first-class **SKY** swatch (checkerboard) on the bottom button row, right of CLOSE. Pick it → brush becomes EMPTY → painting clears a cell (renders as background, `mget` → -1/0). Title shows "MAP  SKY" when active.

**Host repro** (`python tools/simulate_desktop.py --scale 3`, or `--cart system_carts/hop_quest.kcart`):
1. Open a cart → click **MAP** (top overlay).
2. **Pan:** press-hold the mouse on the grid and drag >6 px → the window scrolls, nothing paints.
3. **Paint:** single-click (no drag) a cell → stamps the brush.
4. **Sky:** click the **SKY** checkerboard swatch (bottom, right of CLOSE) → title "MAP  SKY"; click a filled cell → it clears.

(Host: mouse = touch, mouse-drag = hold+move.) Left OPEN for your device touch test.

### nikola-j — 2026-06-26

✅ Verified on device — the map editor's zoom (default fits both shipped maps, cycles in for detail) works (owner: "zoom works as well"), alongside the earlier touch-drag pan + selectable SKY/empty tile. Closing. (If touch-drag pan or the SKY swatch misbehave on hardware, reopen — those shipped in the same line of work.)
