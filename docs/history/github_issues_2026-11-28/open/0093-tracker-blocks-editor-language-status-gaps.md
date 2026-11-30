# #93 — [tracker] Blocks editor & language — status & gaps

- **State:** OPEN
- **Labels:** tracker, area:blocks, maturity:device
- **Author:** nikola-j
- **Created:** 2026-07-14
- **Updated:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/93

## Description

**Living tracker** for the BLOCKS tab and the block language: `BlockEditor` in `runtime/editors_block.py`, the vocabulary and compiler in `runtime/blocks.py`, and `BlockEditorUI` / `BlockLayout` in `runtime/block_editor_ui.py`. Sub-tracker of #88.

**Maturity:** ⑤ device. The most complete editor: it works on glass with a rich block set, typed slot editors, variables/lists, compile-on-save, and one-way graduate-to-code.

**What works today:**
- A structured outline over a flattened script, with `+` insert points.
- Insert / delete / reorder, copy / paste / duplicate, cross-parent moves and undo/redo (e8f032e2). Event hats and the else divider are protected.
- If/else, 8 block categories.
- Typed slot editors: number keypad, text, variable, list, dropdown, nested-reporter expr.
- Variables and lists, with reference-rewrite rename.
- Custom "my blocks" with parameters, plus the #48 depth: lists, repeat-until/wait-until, break/stop, and the operator set (mod/round/abs/min/max, and more).
- Compile to `blocks.json` + `main.py` with a syntax check.
- Graduate-to-code, with a data-loss guard and a graduated-frozen state.
- On-screen digit grid, responsive.

**Known gaps / wishlist** (add freely):
- [x] Lists depth and custom "my blocks" / procedures (#48, closed)
- [x] Copy / paste / duplicate of blocks or subtrees
- [x] Move a block across the if/else boundary or to a different parent
- [x] Undo / redo within the outline
- [ ] Multi-script authoring. SIX hats exist today: the three lifecycle ones (`on_start`/`on_update`/`on_draw`) plus `on_tap`, `on_key` and `on_receive`, which shipped with #109 and compile into `_update` behind a guard. Still missing: **more than one script per hat**, running concurrently.
- [ ] Drag-and-drop reordering (out of scope by design)

## Comments (2)

### nikola-j — 2026-07-16

**Shipped (2026-07-16, on master):** block/subtree copy, paste-at-any-insert-point, and duplicate (deep copies — pasted subtrees share no state; hat/else guards mirror the existing insert/delete rules), an explicit cross-parent MOVE flow ('...' → Move to… arms the source, any + spot is the destination — crosses the if/else divider and re-parents the same object as ONE undo step, rejecting drops into its own subtree), and bounded outline undo/redo (40-deep whole-program snapshots; in-session only, never crosses a save/graduation). Review-hardened: cart['blocks'] is now always a snapshot, never the editor's live tree (save_blocks json round-trips, the in-RAM save and build() fallback clone) — an undo after a save no longer leaves the cart dict holding the un-undone tree that the graduation compare reads. The block language/compiler is untouched; existing carts compile byte-identically. Custom blocks (#48) and multi-event authoring remain open above.

### nikola-j — 2026-07-17

Tracker update (2026-07-17): **custom blocks (My Blocks / procedures with parameters) shipped** — the last #48 piece (merge `d09b9bc`, pushed). New `myblocks` category: define hats with params, per-proc call blocks with dynamic arg slots, compiling to plain top-level `def`s; static call-graph recursion guard (self + mutual → `pass`), deleted-proc calls degrade to `pass`, graduation-safe deterministic emission, pre-#48 programs compile byte-identically. Details + remaining on-glass smoke in #48.
