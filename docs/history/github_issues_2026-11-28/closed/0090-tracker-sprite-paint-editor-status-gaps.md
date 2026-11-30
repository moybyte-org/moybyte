# #90 — [tracker] Sprite / paint editor — status & gaps

- **State:** CLOSED
- **Labels:** tracker, area:editor, maturity:prototype
- **Author:** nikola-j
- **Created:** 2026-07-14
- **Updated:** 2026-10-28
- **Closed:** 2026-10-28
- **URL:** https://github.com/moybyte-org/moybyte/issues/90

## Description

**Living tracker** for the SPRITES tab: `PaintEditor` in `runtime/editors_paint_map.py`, over `SpriteSheet` in `runtime/editors_sheet.py`, with `PaintLayer` / `PaintLayout` in `runtime/paint_layer.py`. It also backs the Settings **Icon editor** (`IconSheet`), so the two share their gaps. Sub-tracker of #88.

**Maturity:** ③ prototype, a working indexed pixel editor.

**What works today:**
- 16-color indexed painting on a zoomed grid, tap + drag-to-draw with Bresenham line-fill.
- Palette picker + eyedropper, sprite selector.
- Multi-tile sizes 1×1 / 2×2 / 3×3 with grid + preview overlays.
- Cross-cart sprite reuse (GET/PUT shared sheet), PICO-8-style `sprites.moygfx` serialize, dirty + SAVE, responsive grid.
- Undo/redo on the #111 op-history.
- Bucket fill, and flip / rotate / shift / clear.
- RECT / LINE / OVAL shape tools, region SELECT with copy / cut / paste, and an ERASE toggle that paints index 0 (008bbc81; `tests/test_paint_tools_v90.py`).

**Known gaps / wishlist** (add freely):
- [x] Undo / redo
- [x] Fill / bucket tool
- [x] Rectangle / line / shape tools: RECT / LINE / OVAL
- [x] Selection / move / copy / paste of pixel regions: SELECT + copy / cut / paste
- [x] Flip / rotate / shift / clear-sprite
- [x] In-editor transparency / color-erase toggle: ERASE paints index 0
- [x] Mirror-draw: a MIRROR toggle echoes PEN/erase strokes across the sprite's centre, whole multi-tile span, one undo step (badf9c0e). Flood is the bucket tool.
- [x] Icon editor: per-icon RESET to the built-in default, undoable, the other slots untouched (19474167)
- [ ] Icon editor: slot naming/labels

## Comments (2)

### nikola-j — 2026-07-16

**Shipped (2026-07-16, on master):** in-editor undo/redo (bounded 24-deep ring of region-only snapshots — 64B..2.3KB each; a whole press-drag-release stroke = one step), an iterative bucket fill, and whole-sprite transforms (flip H/V, rotate 90, shift-with-wrap x4, clear) respecting the multi-tile SIZE. Tool row draws icon glyphs; also live in Settings → EDIT ICONS (IconSheet reuse). Review-hardened: the FILL once-per-press guard survives the pointer wobbling off-grid mid-press (dedicated per-press flag + regression test). The refactor pass moved the stack bookkeeping onto the shared UndoStack and cut each tool tap from three full region reads to one. Rectangle/line/shape tools, region select/copy/paste, transparency toggle etc. remain open above.

### nikola-j — 2026-07-20

Implemented (local master, not yet pushed): RECT/LINE/OVAL shape tools (integer-only rasterizers, drag preview, single-undo-step stamp), region SELECT→COPY/PASTE/CUT with marquee + tap-to-stamp (transparent paste default), and an ERASE (color-0) toggle. Toolbar reorganized to two rows to fit without shrinking the 144px grid; works in both the Sprites tab and the Settings icon editor. 24 new tests. Deferred wishlist: mirror-draw, per-icon reset + slot labels.
