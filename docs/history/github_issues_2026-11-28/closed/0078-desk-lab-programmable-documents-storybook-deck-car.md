# #78 — Desk Lab: programmable documents — Storybook (deck→cart compiler) + Sheets, over three tiny cart verbs

- **State:** CLOSED
- **Labels:** area:apps, maturity:prototype, build:host
- **Author:** nikola-j
- **Created:** 2026-07-10
- **Updated:** 2026-10-03
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/78

## Description

## Decision (owner-agreed 2026-07-10)
The "Office equivalent" is **three standalone apps, NOT a bundle** — Writer (shipped), **Storybook/Deck**, and **Sheets** — made Moybyte-native by being **programmable documents** (the HyperCard/Flash-2000s ladder: the document IS the game): 

- a Writer doc can be read by a cart, a sheet can be game data, a deck IS a story cartridge, and everything opens as data/code in the Editor (advanced mode).
- No Desk Lab launcher folder/bundle: three tiles. "Desk Lab" is branding, not architecture.

## The interop contract: three tiny cart verbs (not app features)
`image(name)` already exists (My Art precedent). Add, when their consumers land:
- **`table(name)`** — a sheet in the cart's folder read as rows (Sheets → game data: inventories, waves, scores).
- **`text(name)`** — a Writer doc read as lines (dialog written in Writer, read by the game).
Formats stay `.moyimg`-spirit: tiny JSON, kid-greppable, engine-free (v0.4 portability contract), documented in docs/moy_cart_api.md.

## Storybook (next, in progress)
The deck **compiles to a cart** exactly like blocks→code: pages (art from Paint + text + bg) generate a short, readable `main.py` (tap to turn the page), so the story shows on the launcher, runs under the Player on every tier, and "open as code" is just the Editor's Code tab. MakeCode-style graduation applies: if the kid hand-edits the generated code past the deck's vocabulary, Storybook stops overwriting (v1: hash-compare refusal + read-only notice; full `graduated` manifest integration with the blocks machinery = follow-up).
- App pattern: cart identity (`storybook.moy`) over a responsive system process (`runtime/storybook_app.py`) — the Paint/Appearance/Writer pattern (7f7d416).
- Deck doc: `deck.json` in the story cart's folder; page art attached as `images/pageN.moyimg` (Paint's attach mechanism).

## Sheets (after Storybook)
The biggest lift: grid UI + a **hand-rolled formula parser** (the portable subset bans eval/exec; the blocks compiler is the in-house precedent). Formulas reuse the block operator vocabulary (#48: mod/round/abs/min/max) so Sheets and Blocks teach the same words. `table(name)` lands with it.

## Notes
- Heavy authoring lives naturally on P4/web-view desks; the T-Deck stays a fine player of these documents (#64 conformance).
- Related: #48 (blocks depth), #20 (quests could later be decks), #22 (web editor).

## Comments (4)

### nikola-j — 2026-07-10

Storybook shipped (host-verified): decks compile to story carts per this issue's contract — see the commit on master for the full shape (deck_to_code compiler, MY ART attach via images/pgN.moyimg + image(), v1 graduation = signature-guarded read-only refusal). Verified end-to-end headlessly: new story → typed page → Paint art attached → PLAY runs the generated cart under the Player error-free, A turns the page. Still open here: Sheets + the table()/text() verbs, full graduated-manifest integration, and on-glass smoke on the next firmware build.

### nikola-j — 2026-07-16

## Sheets + the `table()`/`text()` verbs landed on master — merge `05e8cad` (2026-07-16)

The remaining #78 scope after Storybook:

- **Sheets app** (`runtime/sheets_app.py` + `system_carts/sheets.moy`, the Writer/Storybook app pattern): workbook list → scrollable 8-col grid, formula-entry row, touch/trackball cell selection, keyboard editing, responsive `SheetsLayout` (#39 — 44 visible rows at 1024×600), autosaves to a kid-greppable `sheets.json`.
- **Formula engine** (`runtime/formula.py`): hand-rolled tokenizer + recursive-descent parser + evaluator (no `re`/`ast`, MicroPython-safe — the blocks-compiler precedent). Grammar: `+ - * /`, parens, unary minus, A1 refs, ranges in functions; the function vocabulary IS the #48 block-operator set (`mod`/`round`/`abs`/`min`/`max`) + `sum`/`avg` — Sheets and Blocks teach the same words. Cycles → `#LOOP`, malformed → `#ERR`, guaranteed never to raise or hang.
- **Interop verbs**: `table(name)` (tables/<name>.moysheet → rows of computed values) and `text(name)` (docs/<name>.moytext → lines) wired once in shared code through Project→Player→both backends' `make_api` (host==device), degrade-to-`[]`. Documented in `docs/moy_cart_api.md`. Both boards' `build.sh` now stage `sheets_app.py`/`formula.py` (added at merge — `console.py` imports the app unconditionally).
- **Tests**: 29 new (parser vocabulary/precedence/cycles/never-raise, persistence, headless cart `table()`/`text()`, app smokes).

**Still open here:** the Sheets→game attach UI (a target-cart picker; formats are shared so files placed by hand already work), full graduated-manifest integration for Storybook, a Lua bridge for the two verbs if Lua carts need them, and an on-glass smoke on the next flash.

### nikola-j — 2026-07-20

Tail implemented (local master, not yet pushed): Sheets ATTACH picker (eligible game/story carts via the ListShell row-list → save_table into the target's tables/, slug from the sheet's file name post-#108 merge; sheet stays open) and full Storybook graduation — deck.json is now a first-class origin in the shared journal graduation path (Project._journal_code_toward), so hand-edits flip the real manifest flag with a grad rider and undo-past-commit un-graduates generically. 7 new tests. Skipped per owner scope: the Lua bridge for table()/text().

### nikola-j — 2026-10-03

Closing. Of the three pieces, Storybook shipped, and the other two were built and then removed on purpose:
- **Storybook:** `runtime/storybook_app.py`, with graduation through the shared journal path, tested in `tests/test_storybook_app.py`.
- **Sheets**, its formula engine and the `table()` verb were built, then deleted: b24e0cac ("the one Desk Lab app nobody reached for") and 95eaefb1.
- **The `text()` verb** went too (65a3cd53). Notes is the one text app (1d5b9bb7).

---
_Generated by [Claude Code](https://claude.ai/code)_
