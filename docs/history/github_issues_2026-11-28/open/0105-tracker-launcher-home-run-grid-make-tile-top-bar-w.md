# #105 — [tracker] Launcher & home — run-grid, Make tile, top bar, wallpaper

- **State:** OPEN
- **Labels:** tracker, maturity:hardened, area:launcher
- **Author:** nikola-j
- **Created:** 2026-07-14
- **Updated:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/105

## Description

**Living tracker** for the launcher / home surface: the run-grid (tap = run), the pinned Make tile → project picker, Settings, the zoned top bar, and the wallpaper backdrop.

**Maturity:** ⑥ hardened. It ships on every console board; the home grid, selection and zoned bar are on glass.

**Known gaps / wishlist** (add freely):
- [ ] Launcher live-wallpaper cost. The default home is a still image, because an animated wallpaper defeats the redraw gate and the retained home stamp (`docs/theming_2026-09.md` §4.9). The cost itself is #66's. (#86, the UI repaint floor, is closed.)
- [x] Search / filter across a growing cart library: the launcher's SEARCH row (`tests/test_launcher_search_favorites.py`)
- [ ] Folders / grouping / sort options
- [ ] Favorites / recents. Favorites shipped (`cart_manager.is_favorite`). Recents are recorded (`cart_manager.recent()`), but no surface shows them yet.

**Member issues:** moybyte-org/moybyte#86 (closed, nested below).

## Comments (5)

### nikola-j — 2026-07-20

## Two worlds SHIPPED host-side (2026-07-20): the desktop is the make world, the Library is the game launcher

Owner-directed redesign of the windowed tier (host web + P4 "One"; fullscreen tiers untouched — the Player tier only ever gets the launcher, its desktop story is the web view). UX decisions were made against `docs/shell_ux_v1.md` (now carrying the status note + a §9 desk row) and the Picotron precedent (games take fullscreen workspaces, not floating windows; our taskbar chips play the workspace-tab role).

**The model:**
- **Boot = the DESKTOP** (new stack kind `"desk"`): wallpaper (same one machine-wide) + a static icon column — **PLAY**, **PROJECTS**, and the system apps (Files/Paint/Writer/Sheets/Storybook/Calc) — + the one OS bar with taskbar chips. The desk is the make world's FLOOR: its bar draws **no X** (nothing beneath it); every process opened on it is a window (all prior windowed behavior unchanged inside: the ONE "Make" window, decoupled focus, surgical closes, wifi-over-game).
- **PLAY icon → the fullscreen Library**, purely the game launcher. On this tier system-app carts LEAVE the shelf (they are desk icons instead): **"apps are windows, games are fullscreen"** is the one rule a kid holds. Kid-made "app"-type carts stay on the shelf (they run under the Player's §9 minimal-bar contract).
- **A Library tap runs the game FULLSCREEN** — hold-BACKSPACE exits back to the Library. This strengthens §12: a launcher-launched game on the One owns the whole frame budget (no window composite). The Editor's PLAY inside the desk still runs the playtest in a window beside the editor.
- **Make tile / a card's CHANGE drop back to the desk** (CHANGE with that project's Editor open as a window). Leaving the desk closes its windows (v1 — autosave makes that free).

**Mechanics** (the windowed machinery already deferred to fullscreen presentation whenever it had no windows, so the change is about when windows are created): `_slots()` builds windows only from stack entries ABOVE `"desk"`; `_rebuild` branches on desk-presence; `ws.windowed_chrome` became a world-aware property (`wm.desk_open()`) so the bar/dock/wifi-deep-link/app-layout chrome all follow the active world; a world-flip relayout in `_on_nav` prevents cross-world stale-layout leaks; `composite_game` gained the play-world fullscreen path routed through the polymorphic `_blit_game` (the P4's native RGB565 blit + the web's b64-spr path both covered — the parent's index loops can't run on the P4 canvas); the desk icons live on the existing `_BackdropLayer` (they ride the drag backdrop cache for free); `close_player`/`close_window_kind` exit hooks are desk-gated so play-world exits take the fullscreen go_home rules.

**Verification:** 1372 tests green (8 windowed tests updated to the new stack shape, 2 launched system apps via the desk instead of the now-filtered shelf, 1 retired contract rewritten — "the desktop beneath windows launches Library carts" became "a desk icon opens its app"; 9 new tests in `tests/test_two_worlds.py` pin boot-to-desk, the no-X floor, the PLAY loop, the shelf filter, fullscreen play + exit, CHANGE→desk+editor, icon-tap windows, the world-flip relayout regression, and fullscreen-tier untouchedness). Pointer-driven tour with screenshots at 1024×600 passes; both webview services restarted (:8080 = the desktop, :80 = the unchanged fullscreen tier).

**Open tail:** P4 flash + on-glass verify (the fullscreen play path's `cls` letterbox each frame is a measure-first perf note; the desk itself rides the existing backdrop cache); desk icon art (most system carts have no sprite sheet → generic glyph; cover-thumb icons would be nicer); recents on the desk (`desk_mru` system.json note); an ALT+ENTER-style fullscreen toggle on the desk's playtest window if ever wanted.

### nikola-j — 2026-07-20

Desk icon art tail closed (2026-07-20): all seven system carts (paint/files/writer/sheets/storybook/calc/theme_picker) now carry an authored 8×8 tile-0 icon in their `sprites.moygfx` (manifest versions bumped per moybyte-org/moybyte#47 so seeded devices re-seed). The desk icons, the fullscreen tiers' launcher cards, and the device seeds all pick them up through the existing `_icon_sheet_for` sheet-tile-0 path — no new mechanism.

### nikola-j — 2026-07-20

Committed + pushed: `d77976e` (the two-worlds desktop — boot-to-desk, fullscreen play world, world-aware chrome, 9 new tests; docs/shell_ux_v1.md + CLAUDE.md updated) and `5b295bd` (authored tile-0 icons for all seven system-app carts, versions bumped per moybyte-org/moybyte#47). Open tail: P4 flash + on-glass verify of the two-worlds split (noted in moybyte-org/moybyte#58's context via CLAUDE.md), desk recents (desk_mru), fullscreen toggle on the desk playtest window if ever wanted.

### nikola-j — 2026-07-20

Implemented the decision-free wishlist items (local master, not yet pushed): SEARCH via a sysmenu row (wifi-password typing idiom, live title filter, drag-cache keyed on query), favorites (star badge on the selected card → system.json), and recents recorded into the settled desk_mru key (newest-first, cap 8, stale paths dropped) with ws.recent_carts() ready for a surface. 17 new tests. Skipped as design-open: folders/grouping/sort, and WHERE recents render.

### nikola-j — 2026-07-23

Theming milestone shipped in df0a81a (visual identity v1 §4.3 Phase 5 + light/dark, owner ask):

- **Every theme family now has a dark AND a light variant** — `theme_colors(name, variant)`, picked via DARK/LIGHT chips in Appearance → THEMES, persisted as `theme_variant`. Light sets are full token dicts (papers/pastels + dark ink, the family tint kept for titles/selection); dark sets are the frozen legacy tokens, byte-identical.
- **Tokens now reach the whole system:** OS bar + dock, Settings (rows + WiFi panel), ≡ menu/About, achievements, OTA screens, windowed-WM strips/chips, and all editor tabs on every responsive tier — the `_base` 320×240 branches keep frozen literals only in dark chrome, so light variants theme the small tier too (code = a light/dark pair via `_HL_LIGHT`). New roles with frozen-literal statics: `chrome_ink(_dim)`, `selection_ink`, `bar(_edge/_light)`, `title_active/inactive`.
- **Bar icons derive plate-free light-mode sprites at draw time** (plate keyed via sentinel 63, white strokes → ink-black) so wifi/battery read on a light band; the mascot keeps its authored colors.

Docs: `docs/visual_identity_v1.md` §4.3 status + `docs/shell_ux_v1.md`. Not yet flashed — both boards pick the shared runtime up at the next build (T-Deck: light variants selectable on the small tier; P4: windowed chrome roles).
