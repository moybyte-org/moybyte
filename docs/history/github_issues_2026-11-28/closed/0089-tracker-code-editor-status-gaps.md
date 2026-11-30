# #89 — [tracker] Code editor — status & gaps

- **State:** CLOSED
- **Labels:** tracker, area:editor, maturity:prototype
- **Author:** nikola-j
- **Created:** 2026-07-14
- **Updated:** 2026-10-03
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/89

## Description

**Living tracker** — the CODE tab (`CodeEditor` in `runtime/editors.py`; `CodeLayer`/`CodeLayout` in `runtime/code_layer.py`). Sub-tracker of #88.

**Maturity:** ③ prototype — a working single-file editor.

**What works today:** line buffer + (row,col) cursor, caret movement with wrapping, tap-to-place, vertical+horizontal scroll with drag, auto-indent carry on newline, Tab→2 spaces, memoized MicroPython-safe syntax highlighting, on-screen symbol palette (`=()[]{}<>:;,."_%`) for keys the T-Deck keyboard lacks, journal undo/redo (host Ctrl+Z/Y), inline runtime-error gutter marker + reason.

**Known gaps / wishlist** (add freely):
- [x] Find / search
- [x] Copy / cut / paste + text selection / range ops
- [ ] Jump-to-definition / symbol navigation
- [ ] Autocomplete / completion
- [x] Line-number gutter (only the crash-gutter tick is drawn)
- [x] Block indent / outdent + auto-dedent (indent only carries forward on newline)
- [x] Multi-file editing — the tab holds a FILE (SPEC.md §4's `sources`), with a switcher chip on a cart that has more than one
- [ ] Resolve the on-device undo/redo affordance — flagged owner design-call at `code_layer.py:213-218` (no T-Deck combo, only host Ctrl+Z/Y)

## Comments (6)

### nikola-j — 2026-07-16

**Shipped (2026-07-16, on master):** text selection + copy/cut/paste (internal clipboard, device-identical), incremental find (prev/next/case, wraps), optional line-number gutter (crash tick becomes a red line number), and block indent/outdent — all behind an on-screen tool palette (TLS toggle, top-right of the code body) so every verb is touch-reachable; host Ctrl+C/X/V/F layer on top. Review-hardened: find-bar stale-anchor crash after a buffer-shrinking CUT (clamped, core-defensive), SEL-mode eating the first typed char (zero-width anchor collapse), and find skipping the match under the caret (include_current on the incremental path) — each with a fail-first regression test. Tool buttons draw 12x12 glyphs from the shared chrome._GLYPHS vocabulary. Remaining gaps stay unchecked above.

### nikola-j — 2026-07-18

**Owner decision (2026-07-18):** the on-device undo/redo affordance (`code_layer.py:213` design-call) is decided — visible buttons in the Editor's lent top-bar zone, shared across all tabs. Details in #88.

### nikola-j — 2026-07-20

Implemented (local master, not yet pushed): autocomplete (AC button / Ctrl+E — API verbs + in-buffer words, popup at caret, snapshot-on-open) and jump-to-symbol (DEF button / Ctrl+G — def/class + Lua functions list). Pure-logic core additions in editors_code.py, popups only draw when open so the 320×240 idle parity contract holds. 20 new tests. Still open on this tracker: multi-file editing.

### nikola-j — 2026-07-23

Crash UX rework shipped in df0a81a (owner ask — "just throw me to the error line"):

- **Crash-to-code throw:** a failed start (syntax) or mid-frame crash no longer parks on the OOPS panel — the run exits straight into the Code tab, caret on the crashing line (works even when the editor was already open from a PLAY), inline marker set, and a tap/type-dismissible error popup (`ws._crash_to_code`; windowed tier closes the playtest window like a normal exit). The panel survives only as the no-open-cart fallback.
- **The marker re-checks instead of blanket-clearing:** every edit/undo re-validates — the red underline retires only when the source parses again, and FOLLOWS the live syntax error (without yanking the caret) while it doesn't. Runtime markers retire on parse-clean (closest static answer); Lua keeps clear-on-edit (no host parser).
- **Undo fixes:** journal-walk undo restores the caret (was: reset to the top of the file); local burst undo already landed at the edit. Both tiers covered in `test_safe_edit.py`.

### nikola-j — 2026-09-11

**Multi-file editing shipped (dev `35af208`), and the p8 half that gives it something to edit (`31bf826`).**

**The Code tab holds a FILE.** A cart of several scripts (SPEC.md §4's `sources`) gets a FILE chip left of the TLS toggle naming the open one; tapping it opens a switcher popup over the cart's load order. At ONE source the chip does not exist — no rect, no tap, no draw — so a hand-written cart reads exactly as it did.

- A file switch is an exit path for the file being left, which is the tab-switch discipline one rung down (#111/#154): the outgoing buffer hard-commits, so a half-typed line survives, and the in-RAM op history re-baselines at the boundary instead of carrying one file's ops into another's journal line.
- `history.active_tab_files` follows the open file: an undo on `p8.lua` must not revert the newest commit to `main.lua`, for the same reason the Map tab's must not.
- **Crash-to-code goes to the file that raised.** `cart_chunks` names main's chunk `@cart` and every other script after its own file, so a port's error reads `p8.lua:412:` — and the old parser, which only ever asked about main, found *nothing* there: no line, no marker, no throw, for exactly the generated half where a shim raises. `_lua_cart_where` asks about every script and takes the earliest position; `player.crash_file` carries the answer, and a marker is only applied when the crash's file is the open one.

**Creating a file stays out of the way** (owner call): the chip is a switcher with no create. The one door is the Config tab's **ADVANCED** row → `+ NEW SCRIPT`, offered only where a second script would actually run — the python tier runs `main` and nothing else, so listing one there would be a file that silently never runs. It slugs the typed name under the cart's own extension, refuses one the folder already holds, and opens the new file in the Code tab. That row also stops sending a cart's own script through the *text* handle: every entry in the load order routes here now.

**What it has to edit** — `31bf826`, following moy-spec `bafe987`: a PICO-8 cart's `-->8` TABS are files now, in tab order, tab 0 being `main.lua`, named after the comment their author titled them with (`--board` → `board.lua`) or the number PICO-8 shows. *dungeons & diagrams* goes from 28 KB of everything in one `main.lua` to 5.4 KB of game beside `menu`/`tutorial`/`board`/`puzzles_list`. Two of the twelve corpus carts have tabs, which is the honest size of it — BBS carts are often minified into one. Where cutting them apart would break the cart (a top-level `local` crossing, a `goto` and its label apart, a long string holding a `-->8` line) they stay in one file and the import report says which.

Guards: `tests/test_code_multifile.py` (22, across store/console/surfaces, including a crash in a non-main script opening that file on that line, and a script added through the door being a real chunk of the cart), plus nine in `tests/test_import_p8.py` for the tab split. Full suite 4979, browser console rebuilt, its 9 Chrome checks green.

Still open here: jump-to-definition, autocomplete, and the on-device undo/redo affordance.

### nikola-j — 2026-10-03

Closing. Every gap on the checklist has shipped:
- Selection, clipboard, find, gutter and indent (2a16c640).
- Autocomplete and jump-to-symbol (f9fb70dd): the AC / DEF buttons. Jump is a list of defs and classes, not caret go-to-definition.
- Multi-file carts: the Code tab holds a file, and a PICO-8 cart's tabs are its files (35af2080, 31bf8260).
- On-device undo / redo: the bar's UNDO / REDO icons, on every Editor tab (1b1114d9).

Pinned by `tests/test_code_editor_gaps.py` and `tests/test_code_multifile.py`.

---
_Generated by [Claude Code](https://claude.ai/code)_
