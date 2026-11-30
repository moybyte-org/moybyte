# #80 — T-Deck: sym+letter digits don't type in the code editor (suspect: raw keyboard mode sticky after PLAY-exit)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-07-12
- **Updated:** 2026-07-12
- **Closed:** 2026-07-12
- **URL:** https://github.com/moybyte-org/moybyte/issues/80

## Description

Owner report (2026-07-11, during the #66 arena-fix session): sym+letter no longer produces digits in the code editor ("been a while since I tested it" — regression window unknown, could predate tonight).

**Hypothesis**: in ASCII mode the C3 keyboard resolves sym+letter on-keyboard and sends the digit byte — the console can't break that path selectively. "Letters work, sym-digits don't" is the fingerprint of the editor sitting in **raw-matrix mode** (its matrix→char mapping has no sym layer), i.e. the text-mode restore missing on the cart→editor return path (`_exit_to_caller` → menu: who re-runs `_set_text_mode(True)` for the code view?).

**Discriminator** (10s, on device): fresh boot → straight into the code editor → sym+letter.
- Works fresh, dies after a PLAY/exit → sticky raw mode; fix = restore text mode on the run-return path.
- Dead even fresh → older regression (check the C3 fw / the #69 poller's mode queue / the editor input filter).

Related: the keyboard-mode contract in CLAUDE.md ("the console flips between them per screen"), `moybyte/input.py` `set_game_mode`/`_resolve_raw_want`, `Workstation._set_text_mode` (console.py:1928), `_sync_cart_text_mode` (runs only on cart frames).

Also reported in the same breath (separate, mostly-measurement-mode): a beat of unresponsiveness after cart exit with PERF DIAG ON — the MEMX collect + FRAG probe + release-world collect stack up at exit. Kid mode should only pay the one release collect (~0.1s); verify and, if the kid-mode delay is felt, profile the exit path.

## Comments (2)

### nikola-j — 2026-07-12

Root-caused + fixed (owner isolation was the key: broken after CODE-tab PLAY, fine after Config-tab PLAY): `set_menu_view` flips text mode on tab CHANGES only; `_exit_to_caller`'s editor return preserves the tab, so returning directly to code never left the cart's raw-matrix mode — plain letters map in raw, the sym layer doesn't (digits typed nothing). Exit path now restores the returned-to tab's mode; regression test covers both return paths. On-glass verify pending the next flash. The exit-DELAY half of this issue: mostly PERF DIAG tax (MEMX collect + FRAG probe at exit) — verify with diag OFF; kid mode pays only the one release_world collect.

### nikola-j — 2026-07-12

On-glass verified by the owner (2026-07-11): sym+letter digits type again in the code editor after a CODE-tab PLAY→exit, and the exit delay was confirmed as PERF DIAG measurement tax (near-instant with diag OFF). Fix: _exit_to_caller restores the returned-to tab's text mode (commit in master). Closing.
