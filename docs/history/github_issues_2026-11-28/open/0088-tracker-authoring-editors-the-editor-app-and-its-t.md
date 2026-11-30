# #88 — [tracker] Authoring & editors — the Editor app and its tabs

- **State:** OPEN
- **Labels:** tracker, area:editor, maturity:prototype
- **Author:** nikola-j
- **Created:** 2026-07-14
- **Updated:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/88

## Description

**Living tracker** for the authoring side of the console: the Editor app and its six tabs (Config · Blocks · Code · Sprites · Map · Music), plus the Settings Icon editor. Each tab has its own sub-tracker, nested below. Read this one for the overall picture; the per-editor children carry the concrete gaps.

**Maturity:** ③ prototype. Every editor runs on glass and is usable, but next to a "real" editor they are still feature-thin (owner's framing). The per-editor trackers list what is missing.

**Cross-cutting gaps (affect several editors):**
- [x] Undo/redo on every tab: the #111 op-history behind the bar's UNDO / REDO icons (1b1114d9, a7f42071).
- [x] Copy / paste in every editor (Code, Paint, Map, Music, Blocks). Text crosses apps through the shared clipboard (`widgets.Clipboard`). Pixels do not yet; that lane is #132.
- [x] An on-device undo/redo affordance: the bar's UNDO / REDO icons (`_ZONE_UNDO` / `_ZONE_REDO` in `runtime/editor_app.py`).
- [x] The stale `runtime/bar_layer.py` comment implying the music editor isn't built is gone.

**Per-editor sub-trackers:** Code (#89, closed: every gap shipped) · Sprite/Paint (#90) · Map (#91) · Music (#92) · Blocks (#93) · Config (#94).

## Comments (3)

### nikola-j — 2026-07-18

**Owner decision (2026-07-18): on-device undo/redo gets visible buttons — likely in the top taskbar.** The Editor's lent bar zone (PROJECTS / tab ladder / PLAY / SAVE) grows undo/redo icons — 16×16 `IconSheet` tiles like the rest, wired to the same journal verbs host Ctrl+Z/Y already hits, so every tab (Code/Blocks/Sprites/Map/Music) inherits them. Bar real estate at 320×240 is the constraint to verify; if the zone gets tight, the fallback is the ≡ overflow — but buttons are the intent. Resolves the cross-cutting gap flagged here and in #89 (`code_layer.py:213`).

### nikola-j — 2026-07-20

Implemented the decided undo/redo affordance (local master, not yet pushed): 16×16 IconSheet undo/redo tiles (icon version 4→5 so seeded devices re-bake) in the Editor bar zone across ALL tabs, wired to the existing journal walk with live dimmed-state via new can_undo()/can_redo(); bar invalidates on commit so the state flips during idle autosave. Also fixed the stale _draw_dock comment in bar_layer.py. 2 new tests.

### nikola-j — 2026-08-21

## Two shell-tier duplications worth taking, measured (2026-08-22)

From a tree-wide duplication sweep. Method: strip comments/docstrings, collapse whitespace, multiset-intersect byte-identical lines. Calibrated so it reports the two S3 panel drivers at 63–75 % the commit before they were merged into one body.

### `MapLayout` ↔ `SceneLayout` — 59 % (48/81), plus 13 hand-copied constants

The **largest identical block anywhere in `runtime/`** — the runner-up cross-file pair in the whole tree is 17 lines. Sub-blocks measure higher: the responsive palette strip is **77 %** (10/12), the palette hit test 57 % (8/13).

On top of the class bodies, **13 byte-identical module-level constants** are hand-copied between `map_editor_ui.py` and `scene_editor_ui.py`: `_TP_X0/_TP_Y0/_TP_CELL/_TP_COLS/_TP_ROWS/_TP_PAGE/_TP_AREA/_TP_PREV/_TP_NEXT` and `_PAN_UP/_LF/_RT/_DN`.

The shared body is w/h/fs + the `_base` fast path, `body_fill`/`panel`/`title_xy`, the right-column pan D-pad + `zoom_btn`, the whole `tp_*` palette strip and the toolbar anchors — **including every `_base` frozen literal**. Per-editor is the viewport prefix (`mv_*` vs `sv_*`), `zooms`, and each surface's own buttons.

**What breaks today:** `scene_editor_ui.py` says *"identical geometry to the map editor's palette (one muscle memory)"* and nothing enforces it. `tests/test_responsive_editors.py` and `tests/test_scene_editor.py` each pin their own module against its own frozen constants, so changing the map's `tp_rows` headroom turns **neither** red — two tabs over the same sprite sheet, silently different palette geometry, and the green run on the untouched tab reads as agreement.

Home: `runtime/chrome.py`, which already owns `Layout` and `CodeLayout`; both modules already `from chrome import _gbtn`, so there is no new cycle. Both sides already have baseline + reflow tests, so the extraction is verifiable on both arms.

**Take the Layout and the palette; leave the rest.** Below that line the "Scene is practically the map editor" story is a myth, function by function: `_mv_area`/`_sv_area` **0 %**, zoom 0 %, undo 0 %, redo 0 %, release 0 %, `_draw_map`/`_draw_scene` 19 %, click 30 %. Cell-space vs world-space is a real difference.

### Rename mode across the three Desk-Lab apps

`ListShellApp` already owns the *middle* of this mode (`_typed_rename`, `_edge_key`, `RENAME_MAX`), but entry and draw are still copied: entry `writer_app`↔`sheets_app` **75 %** (6/8), with `files_app` inlining the same four lines into `_act`; draw 56–67 %.

Half of this already bit: `files_app` carried `RENAME_MAX = 20` against the base's 24 while renaming the same docs and tables the other two do, so opening RENAME on a 22-character name and pressing Enter silently truncated it. Fixed 2026-08-22 — the cap now lives only on the class, and `tests/test_rename_cap.py` pins that the seed is exactly what typing can reproduce (`RENAME_MAX` had appeared in **zero** test files).

**Do not "fix" the remaining copies by routing them onto `ui.text_field`.** That widget draws a themed field with a yellow caret rect; the rename copies draw a hard `white` field, an `accent` ring and a trailing `"_"`. Different pixels, and those pixels sit inside the 87 shell goldens × 5 configs plus the 300 sub-surface hashes. Unify the three into `app_shell` **preserving current rendering**; adopting the widget is a separate, golden-updating decision.

### Also open, same sweep
Four block-tree walkers were unified 2026-08-22 (they had already drifted — two recursed `c` then `p`, one `p` then `c`), as were the two Bresenham line walkers in Paint that rasterise into the same sprite.
