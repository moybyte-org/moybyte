# #243 — [tracker] UI consolidation — every surface on the engine's blocks, perf-gated

- **State:** CLOSED
- **Labels:** tracker, area:perf, area:editor, maturity:prototype, area:wm, area:launcher
- **Author:** nikola-j
- **Created:** 2026-10-29
- **Updated:** 2026-11-02
- **Closed:** 2026-11-02
- **URL:** https://github.com/moybyte-org/moybyte/issues/243

## Description

Every Moybyte surface draws and scrolls through the public UI API's engine blocks (one scroller with fling, glide and fast frames, themed) instead of a bespoke frame or scroll path, and a new app composes the blocks instead of adding a verb. Design: `docs/ui_blocks_2026-10.md`. The surfaces were audited at e6a6cfe1 on 2026-10-28 (every bespoke path with file:line; the audit's line counts are estimates).

**The rule (owner, 2026-10-30): move first, then one perf pass.** Every surface moves onto the blocks on the host, held by goldens, allocation pins and tests. Then one pass benches every moved surface with `tools/input_gate.py` on both boards against dev 4d0483d3 (the last dev before the moves) and optimizes the blocks until each holds within the owner's tolerance; the T-Deck Code rows' +1.1 ms is accepted. Until 2026-10-30 a surface moved only when it held its p90 on both boards; eight gate rounds on step 1 showed the per-move gate measuring a moving target. Bench rows go in #66.

## Status

| step | what | state |
|---|---|---|
| 0 | measure where the engine pass's time goes | **done 2026-10-30** (#66): engine C layout ~1% of busy samples; the app's Python per verb call ~50% and the shift's pixel move ~40%. Visible-rows-only loses 3-6 ms on T-Deck key frames, wins on drag. Decision in `docs/ui_blocks_2026-10.md` §1/§4.1: carry unchanged rows in C through an extended `ui.table` |
| 1 | Code, theme Config text, the desk's made code, the text console on `ui.text_view` | **landed on dev (local, ccb75fbd)**, 2026-10-30. Gate 8 (#66): Theme Config, Code find and P4 full screen drag far faster; T-Deck Code ball/key_held +1.1, T-Deck console +1.5, P4 windowed Code type/paste +2.4-3.4, P4 full screen fling/type_fast (mostly the full-screen switch's first frames) left to the perf pass |
| 2 | Notes on `ui.text_view` (monospace, owner 2026-10-29; a `.md` later opens as a synced source/preview pair) | **on dev (local, 74440594..e20f385c)**: the note is a keyed text view in the code face; `text_reveal` lands the caret; the Player's private Notes frame path and the host rows frame (C + bindings) retired; −1169 lines net. Owner look calls: heading weight, box glyph and link styling are gone (plain source), the desk note draws at the code face (~11 px, was 15), no finger pan sideways. Left: Notes' chrome draws every frame (a page holding placed stops can't yet be a rows frame's R) |
| 3 | Editor desk panes and sprite pickers through the engine | **on dev (local, 6d3720ba..63831f98)**: `ui.split` (records its panes; `split_frame` decides a pane-alone frame across contexts before any pass; `split_toward` moves pane focus) and `ui.part_at` (a held press stays the part's through a drag) in all three faces; the desk's dividers, pane-alone and prompt frames, pane focus and Sheet hit test go through them; Paint's picker on `part_at` + `Hold`. The desk keeps only data (a surroundings gen, which panes may draw alone). Perf pass: the Sheet part's ground fill (+1 fill on the P4 desk) |
| 4 | Music steps, Blocks outline, cards drawer on an extended `ui.table` (a part column, per-row marks) | Blocks outline and Music steps **on the table of parts (dev local, 7a3babeb..29d85bf9)**: the page holding a carried table can be the shift region R, with the table's move inside it; an app-moved current row lands in one frame; `AppHost.rows` retired. Music's current step now wears the table's square-ended current-row mark instead of the round plate (owner look call). The cards' legacy drawer is gone (dev local 66a32bad): the broken manifest is a `ui.empty` page with a Files button, the file list a placed `ui.table`; cards_layer.py −551 net, `Workstation.adjust` gone. Left: `ui_draw.row_drag` and `scroll_cues` have no runtime caller |
| 5 | one modal hold | **landed**: `ui_draw.Hold` (HeldPage + DialogRows + the pause card's under + WM snapshots); net −36 lines (the audit estimated −300: the hold's behaviour moved, it did not vanish); no golden changed; every gate row held |
| 6 | Python twins of C | ball coast on the C scroller with loop dt, `ScrollRegion` constants, `popover_band` → `moy_ui_modal_band`, `theme_editor._hit` **landed on dev (local)**; left: `code_layer._highlight`, the second word wrap (go with step 2) |
| 7 | home grid, icons, PROJECTS bands; then the carousel | **on dev (local, de67f78c..7b5ad45f)**: a table of parts lies side by side (`o.axis "x"`, `o.snap`, `o.offset`, `o.spill`, `ui.table_dist`, three faces); the grid, icons, carousel and desk shelf are band passes over it; `draw_shift`, `_drag_partial`, the kept faces and `moy_gfx.face` retired (launcher_layer −454 lines). **Perf debts for step 8**: every band frame draws whole (the plain-ground shift, the two-cell key step and the kept faces are gone); a moving home frame allocates 1.1-2.8 KB (pinned at a 3 KB ceiling, dev was 0.5-2.8); the band's PaintRing, `_still_ring` and `_band_alone` stay private; carousel card sizes are still its own geometry (`table_dist` is 1/256 of a row) |
| 8 | the perf pass: every moved surface's `input_gate` rows against dev 4d0483d3 on both boards, the blocks optimized until they hold | after the moves |

## Known gaps
- [x] A full nest fails silently (now an error in every face, `tests/test_ui_nest.py`; dev 3dd748fb): `ui.scroll`/`ui.text_view` return, `ui.dialog` answers -1, `ui.popover` answers 0 ("dismissed") (`moy_ui_api.c`).
- [x] No allocation pin covers a text-view frame (pinned on ui1, 50f35929)
- [x] (ui1 ec0376e8 guards it) The P4 keeps the Editor's full-screen state (`win_full.menu`) across runs, which swaps the "Code" and "Code full screen" bench rows.
- [ ] `docs/scroll_and_text_2026-10.md` §5 says Notes draws through TextView; it paints itself (`runtime/editor_handle.py`) until step 2.

## Inventory (line numbers at e6a6cfe1; grep before trusting them)
- **Private frame paths** (each drives the engine's shift/floor calls itself; `AppHost._shift` in `runtime/ui_draw.py` is the one that stays): `TextView.plan`/`_lag` (ui_draw.py, gone in step 1); `Player._rows_begin`/`_copy_page`/`_rows_close` (player.py:1662-1820, Notes); `PaintLayer._pick_held`/`_chain` (paint_layer.py:1334-1374); `EditorDesk._code_rows`/`_pane_rows`/`_prompt_rows` (editor_desk.py:712, :808, :866); `Launcher.draw_shift` + `_band_alone`/`_copy_from_last`/`_drag_partial` (launcher_layer.py:863, :2805-3017); `editor_blocks.py:196` and `editor_handle.py:851, :867` (`floor_take`); `editor_desk.py:897` (`floor_box`). `PaintRing` is instantiated six times.
- **Pixel → text cell, four copies**: code_layer.py:557, :631, :839; `EditorHandle._cell_at` (editor_handle.py:1269). Step 1 replaces the Code copies with `ui.text_at`.

- [ ] Owner look call: the text view's row pitch is mono line+2; the old text console's was line+4. The denser pitch costs the T-Deck ~0.9 ms on whole console frames.
- [ ] Settings / ball_fast records nothing in input_bench on the T-Deck (dev and ui6 alike).
- [ ] P4 Theme Config key_steps 78 ms frame on dev: #244.
- [x] 40 `ui.button`s in one `ui.scroll`: Down stopped at Row 37 because the page, region and 38 buttons fill `MOY_UI_API_STOPS` (40). The limit stays; a lost stop is now counted (`moy_ui_api_lost`), logged once, and pinned in test_ui_public (0e9dfb67).
- [ ] The s0/ui4 benches left scratch content on the T-Deck (input_bench resets Bench Scratch per run on ui1): carts "Bench Scratch", "Bench Scratch Blocks", docs and drawings `bench_scratch*`.
- [ ] Python per verb call is the independent lever (dict/attribute lookups, per-frame strings): an allocation-lean MusicPage cut its Python from ~15 to ~11 ms a frame.
- [x] Bound-method getattr probes on the launcher's and WM's frame paths are `hasattr` (dev 1590d5db). Only `shift_last` allocated; the `copy_last` probes find an instance attribute. The T-Deck home's idle allocated 16 B a frame (a generator in `_button_keys`), fixed and pinned (5c48b3c0).
- [x] The preflight gap: the alloc windows were wall-clock only, so under xdist load they measured ~59 frames and a 1-in-8 16 B leak stayed under `SLACK`. Every window now runs at least 150 frames (0e961006).
- [x] The P4 windowed WM's per-frame method probes (`blit_strip_async`, `blit_strip_rect`, `set_viewport`, `blit_game`, `flush_batch`, `_live_resize_ok`) build no bound method (dev 4d0483d3); no host pin reaches the P4 path, so the batch's P4 bench is the check.
- [ ] The home's band frames (non-carousel boards) allocate ~0.5-3.4 KB a frame (`wallpaper.restorer` closure, `_drag_partial` rect lists and paint keys); step 7 reworks that path.
- [ ] `test_shift_apps.py::test_the_text_console_draws_its_prompt_alone[1-True]` failed once under `-n 8` on 2026-10-30 and passed on every rerun: a timing flake to pin down.
- [ ] P4 full-screen bench rows measure the switch's first 2-3 frames (whole paints on the 3-buffer ring), not the input; dev's Python TextView drew rows there without knowing its canvas changed (stale pixels?). The bench should settle a row's setup before it measures.
- [ ] test_shell_goldens' Settings draw budget fails in 2-4 configs under xdist beside test_seed_carts*/test_notes_cart/test_user_apps/test_board_routing/test_web_persist_e2e (reproduced on 83673d00); passes alone and serially.
- [ ] test_device_seed_parity (11) and test_cart_textmode fail when run alone (`No module named 'tdeck_input'`), also at 4d0483d3; CI's full run was green: a module path set up by another test.
- [x] Load-only test failures: a leaked painted-frame record between tests (`ui_draw.console_reset`, dev c7c82737), and a host heap-use-after-free when two consoles shared one owner map (dev 52e4a3a0). The released-buffer hazard under it was on the boards too: a reclaimed buffer's canvas rows (df3b6b94) and its cached `Buf` views (d1488283) now write nowhere. ASan lane: `tools/asan_pytest.sh`.
- [ ] `Player.release_world` releases the run canvas before reclaiming through the stock canvas, so an async layer copy aimed at the run canvas may not drain before its buffer goes back (depends on whether `mg_lr_forget` waits on the shared engine).
- [ ] Other tests patch `_ticks_ms` only in modules already imported (test_shift_apps, test_desk_panes, test_wm_records); a module first imported later reads the real clock.
- [ ] Guition S3 `test_a_stuck_run_with_the_vm_down_is_ended` failed once in the 2026-10-30 board pass (no `STOP refused or raised` within 10 s) and wedged the next test; passed on rerun.

## Comments (2)

### nikola-j — 2026-10-31

Step 8 (the perf pass), first batch, pushed in c7c82737..dae134cf (CI, firmware build and web E2E green; preflight and a four-board pass green before the push).

- Home band frames: a band that did not move draws nothing, a key step draws only the cells it changed (9ed74dee, 9fd83c61), kept faces back for grid and icons. Grid drag p90 back to dev 4d0483d3 on all four boards.
- P4 desk prompts (a6cffb4e) and Sprite pickers (f4951aab): pass dev on both P4s and the T-Deck.
- Code full screen fling (1993fb0c): faster than dev on both P4s; the window row's signature is recorded on every paint, `sf_on` gone.
- Notes: markdown coloured in the text view (`MOY_UI_SYN_MARKDOWN`, 285b5d1e), desk note at 15 px (6fcaa45b), Run for a .py/.lua document from the editor handle (4c975734), the list returns on its row with its focus mark in the first frame (5962d290, 307a9aa6, 51c1c8b0, be96cf6a).
- test_frame_alloc runs on a frame clock (ecacdeb4).

Still open on perf-p4: Notes on both P4s (every frame runs the app pass), home icons scrolling vertically and the carousel, Guition S3 pickers' first frame, the S3 stuck-run and soft-reset suite tests. Numbers go to #66 when the pass ends.

### nikola-j — 2026-11-02

Done (owner, 2026-11-02). Every surface draws and scrolls through the engine's blocks, and the homeland move is on dev. The owner ended the perf pass after round 8 (about 1.5 ms over dev is acceptable). The 2026-11 code-layout refactor landed on top of it (c0ef716de). The open perf items moved to #249.
