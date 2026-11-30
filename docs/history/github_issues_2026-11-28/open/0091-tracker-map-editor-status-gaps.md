# #91 — [tracker] Map editor — status & gaps

- **State:** OPEN
- **Labels:** tracker, area:editor, maturity:prototype
- **Author:** nikola-j
- **Created:** 2026-07-14
- **Updated:** 2026-11-26
- **URL:** https://github.com/moybyte-org/moybyte/issues/91

## Description

**Living tracker** for the MAP tab: `MapEditor` in `runtime/editors_paint_map.py`, over `TileMap` in `runtime/editors_sheet.py`, with `MapEditorUI` / `MapLayout` in `runtime/map_editor_ui.py`. Sub-tracker of #88.

**Maturity:** ③ prototype, a working tile-stamp editor.

**What works today:**
- Tile-stamp painting, paged tile-palette brush select, SIZE brush 1/2/3.
- ERASE + a first-class EMPTY/"sky" brush, eyedropper.
- D-pad + touch-drag pan with tap-vs-pan disambiguation.
- Multi-level zoom (fit-both default + 16/24/32 upscales).
- `map.moymap` serialize, dirty + SAVE, responsive view.
- Undo/redo, rectangle and flood tools, map resize, and region select / copy / cut / paste / move (fa075eb2, ad49585d; `tests/test_map_region_v91.py`).

**Known gaps / wishlist** (add freely):
- [x] Undo / redo
- [x] Rectangle / fill / flood tools
- [x] Map resize: add/remove rows & columns
- [ ] Multiple map layers. It changes the cart-facing `map()` contract, so it needs its own spec before any building.
- [x] Select / copy / paste / move of map regions

## Comments (3)

### nikola-j — 2026-07-16

**Shipped (2026-07-16, on master):** per-gesture undo/redo (cell-delta batches recording only changed cells; big batches — >1/8 of the map — compact to bounded whole-map byte snapshots, ~18KB vs ~665KB for a full 96x96 flood, so the 32-step ring stays device-RAM-safe), a TOOL cycle stamp→rect→flood (rect drag-fills with yellow preview, flood is iterative 4-connected; both honor ERASE and the SKY brush), and map RESIZE via a W/H stepper panel (top-left anchored, content preserved, 1..96 clamp; resize clears history — recorded indices are meaningless on a new grid). Toolbar draws icon glyphs; the active tool shows its own icon. Layers and region select/copy/paste remain open above.

### nikola-j — 2026-07-20

Implemented (local master, not yet pushed): map region SELECT/COPY/CUT/PASTE — marquee drag, tap-to-stamp, raw-cell clipboard (exact round-trip incl. EMPTY), single-undo-step paste/cut, naming and UX mirroring the paint editor's #90 model. 14 new tests. Layers deliberately NOT built: no settled design and it would change the cart-facing map() contract — needs its own spec first.

### nikola-j — 2026-11-26

**Selection: cut and copy pick up a floating piece (from #270, Jovan; owner 2026-11-26: tracked here).** Today Cut and Copy act at once and nothing shows what was taken. Proposed, the usual pixel-editor way: Cut or Copy lifts the selection as a floating piece shown over the map; the user drags it to place it, with OK (stamp it down), Cancel (put it back: Cut restores the cells, Copy drops the piece), Flip (mirror) and Rotate. Pad and touch both: the pad nudges the piece a cell at a time, a finger drags it. Not for the 2026-11-30 demo.
