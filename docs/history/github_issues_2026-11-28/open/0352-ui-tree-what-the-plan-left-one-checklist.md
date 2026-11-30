# #352 — UI tree: what the plan left (one checklist)

- **State:** OPEN
- **Labels:** area:apps, maturity:prototype, area:wm
- **Author:** nikola-j
- **Created:** 2026-11-27
- **Updated:** 2026-11-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/352

## Description

What the UI tree plan (2026-11-19/20) left unfinished, checked against origin/dev on 2026-11-27. The decision record is `docs/history/ui_tree_2026-11.md`: why the tree won, the owner's decisions, the phases as planned against as landed, and what was skipped.

## Bugs
- [ ] **Dead retired names in the contract.** `contract.json` `retired.props` sends `below@scroll` to `new=` and `lit` to `marked= (on a tool)`. Scroll has only `follow`/`snap`, and there is no `tool` kind since 6cedcdc8d, so the N04 hint leads to an N01. Re-point both, or drop the retirements. Check `tools@app` → "a tools node" too.
- [ ] **The uncommitted spec is cited.** `contract.json`'s `spec` field, the generated schema headers (`moy_uitree_schema.h`, the SDK's `uitree_schema.h`), about 30 `§N` comments in `native/moy_uitree` and `runtime/uitree`, `known.json`'s about (`spike/uitree_conf/HANDOFF.md`), and "today's verbs" in `uitree_app.py`, `uitree_editor.py` and `uitree_c.py`. Re-point all of them to `docs/app_api_v1.md` §3 and the contract.

## Engine and fronts
- [ ] **Front parity, Lua:** `known.json`'s 21 gaps: `panes`/`pane`, `text_editor`, `tools`, `doc`, `image`, `pictures`, `work`, `card.image`, and action/hook `unit`; plus the codes Lua never raises (A07, L03, N07, S12, U08, W02).
- [ ] **Front parity, Python:** `known.json`'s 12 gaps: `page arg=`, `ui.pictures`; plus the codes it never raises (G01, H03, K01, O04, P02, P03, P04, S05, S09, W01).
- [ ] **Fold F (K12):** one set of checks in C and thin fronts. Only the prop check moved; types, models, focus and the build rules are still checked per front.
- [ ] **Handle generations for compiled apps (I3):** M01 is reserved and never raised.
- [ ] **The engine's memory as a row of THE SHARES:** `uit_malloc` takes PSRAM from `moy_kalloc` outside the shares (native/moy_play/moy_play.h).
- [ ] **A cart's pages compiled at install** (`uit_save`/`uit_load`, designed in `native/moy_uitree/README.md`). Today only the image's pages are compiled.

## The window manager (K3/W, K10)
- [ ] **Measure the Python between the kernel and an app** on the T-Deck and a P4: ms per frame and per event (frame loop, WM policy and paint, bar handlers, input routing) for an idle page, a scroll, a drag, a key and an app open, on Python, Lua and compiled apps.
- [ ] **Owner decision on those numbers:** nothing, the window table in C, or the WM's policy in C. `runtime/wm` is 8,378 lines of Python. The cursor is a Python stamp over a C save-under, not a compositor plane.
- [ ] If the WM moves: correct `docs/refactor_2026-11.md`'s "console stays Python".

## Tests and measurements (fold into #351 where it fits)
- [ ] **Invariant I1:** no handler runs on a frame that needs none. `Engine.calls`/`frame_calls` exist but no test reads them. Cover a scroll, a key step, a toggle, a slider and a theme switch.
- [ ] **A model of 1,000 and 5,000 rows** scrolling while rows arrive, with its memory on the Guition S3.
- [ ] **The checker's layout check:** every page at every board's size and text scale.
- [ ] **The engine's targets as perf-pass metrics:** page open, a tree page's scroll frame, press-to-glass, a long list with zero handler runs.

## Flash
- [ ] **P4 image headroom is 0.7–1.4%** (`docs/perf/image.md`). `moy_uitree` is about 165 KB on the S3s and 184 KB on the P4s; the spike estimated 14 KB. Find what can come out or move before the next large P4 feature.

## From #243 (closed 2026-11-02 with unticked gaps)
- [ ] **`Player.release_world`** releases the run canvas (`runtime/run/player.py:728`) before the reclaim that waits for its async copies (`:814`). Show harm or reorder.
- [ ] **Home band frames** still allocate up to 1–3 KB (`test_frame_alloc`'s `HOME_BAND_FRAME`, `HOME_SWIPE_FRAME`). The goal is zero.
- [ ] **Tests that patch `_ticks_ms`** only in modules already imported (`test_shift_apps`, `test_wm_records`, `test_desk_panes`).
- [ ] **Owner look call:** text view row pitch, line+2 (now) or line+4.

## Docs
- [ ] **#239's body** still describes the on-screen keyboard as "the same field verb". It is now the tree's `field` kind (`keys=`).
