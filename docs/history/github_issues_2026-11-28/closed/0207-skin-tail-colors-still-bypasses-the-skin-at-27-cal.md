# #207 — Skin tail: `colors=` still bypasses the skin at 27 call sites, and two of them say Phase 4 was meant to replace them

- **State:** CLOSED
- **Labels:** area:editor, maturity:prototype, area:wm, build:host
- **Author:** nikola-j
- **Created:** 2026-08-20
- **Updated:** 2026-08-28
- **Closed:** 2026-08-28
- **URL:** https://github.com/moybyte-org/moybyte/issues/207

## Description

Phase 4 of the 2026-08 UI refactor made style **data**: `runtime/skin.py`, nested pre-flattened tables, a per-widget path cheaper than the `state_colors` it replaced (two subscripts returning a shared tuple, against 2–3 dict `.get`s plus a per-call allocation), and a second skin ("outline") that restyles every surface of all five golden configs with **no file outside `skin.py` and its test mentioning it** — the owner's "easily change the UI look" ask, proven rather than asserted (`939da2f`).

**The escape hatch it was supposed to retire is still there.** `ui.button` / `ui.row` / `ui.cell` / `ui.text_field` all take `colors=(field, ink, edge)`, an explicit triple that **bypasses the skin entirely**, and at HEAD (`3b22d5a`) it is passed at **27 call sites across nine shell modules**:

| module | sites | | module | sites |
|---|---|---|---|---|
| `settings_layer.py` | 9 | | `music_editor_ui.py` | 2 |
| `code_layer.py` | 5 | | `achievements_ui.py` | 2 |
| `cards_layer.py` | 4 | | `update_ui.py` | 1 |
| `sheets_app.py` | 2 | | `system_menu_ui.py` | 1 |
| | | | `storybook_app.py` | 1 |

Two of those sites say so in the code, in the present tense, and were written by the phase that did not do it:

    runtime/system_menu_ui.py:150   # escape hatch, and the one line Phase 4 replaces with a skin entry.
    runtime/settings_layer.py:1082  # Phase 4 replaces with a skin entry.

**Why it matters, and why it is not urgent.** The hatch exists for a real reason — `ui.py`'s own docstring gives it: *"a site whose pixels are frozen off-token"* (Storybook's literal 7/0 rows, `cards_layer`'s own palette). Some of those 27 genuinely are frozen-by-golden and should stay. But every one that is NOT is a pixel the second skin cannot reach, which quietly weakens the exact property the phase shipped: today "a new skin restyles everything" is true of the surfaces the goldens render and false at 27 hand-picked spots.

## What the work is

1. **Triage the 27.** Each is one of three things: (a) frozen off-token by a golden and staying, (b) a colour that *is* a semantic role and should be a skin entry, (c) a role the skin catalog does not have yet and needs. The two commented sites are already labelled (b) by their authors.
2. **Move (b) and (c) into `skin.py`**, then delete `colors=` from those call sites.
3. **Ratchet whatever survives.** A test that pins the surviving `colors=` sites by count or by name, so the hatch cannot silently re-grow — the same shape as the existing skin ratchet that pins "outline" to two files.

## The net that makes this safe, and the trap in it

The refactor shipped **87 pixel goldens × 5 configs** (`tests/test_shell_goldens.py`) plus **300 sub-surface hashes** (`tests/test_settings_layer_pixels.py`) — precisely the net a colour move needs, since a wrong move is a changed pixel.

**But the 320×240/1× baseline does NOT exercise the toolkit.** `editor_app._draw_zone` and its siblings are guarded `if not ws.layout._base`, so perturbing a widget turns the Guition / fs3 / windowed configs red and leaves **both T-Deck rows green**. Verify a change on the non-`_base` configs; a green T-Deck row proves nothing. (Recorded in CLAUDE.md for the same reason.)

Authority for the phase and its cuts: `docs/ui_refactor_2026-08.md` §3 Phase 4. The other UI-refactor tail — the `ui.Hits` interaction pump and `row(hits=)`, shipped with zero shell consumers — is recorded on #177, which is its natural consumer.

## Comments (1)

### nikola-j — 2026-08-28

## Landed 2026-08-28 (dev, unpushed): 27 -> 14, each survivor with a written reason

Triaged all 27 against this issue's own three buckets. Counted with an AST pass over every *triple* reaching a `colors=` argument (including each branch of a `colors = ...; colors=colors` site), which gives exactly 27 at HEAD — same total as the grep here, slightly different per-file distribution, since the grep counted 3 prose mentions and folded `system_menu`'s 3 branches and `storybook`'s 2 into 1 each.

**Result: 10 sites now name a kind, 2 `colors=` arguments deleted outright, 1 branch merged away. 14 survive, all (a).** The survivors are genuinely frozen off-token pixels — Storybook's cream 7/0 deck rows, `cards_layer`'s own palette, `update_ui`'s per-phase status colour, `code_layer`'s popup rows (which *must* paint no field: the row rects tile the panel edge-to-edge, so any kind's rest field erases the shell's own border — measured, 114 differing bytes at fs=1). Both sites that said in the present tense that Phase 4 would replace them are among the 10 that moved.

**The root finding**, which explains most of the 27: the `row` kind's REST spec is `("panel", 60)` — it always paints a field — while the shell's commonest row paints none until selected and inks from the chrome family. Four kinds close that gap: `row_menu`, `row_list`, `row_chrome`, `row_cta`. `row_menu` and `row_list` are deliberately two entries and not one: `ink_dim` and `chrome_ink_dim` resolve differently on machine/dark, so collapsing them passes every golden and moves a pixel on one theme.

`ui.row`/`ui.cell` gained the `kind=` argument `ui.button` already had, so the moved sites name a kind rather than passing a resolved triple through the hatch. The specs live in `ui.DEFAULT_SPECS` (no cycle — the `ui -> chrome -> settings_layer -> ui` hazard was specific to putting the table in `chrome.py`), which also means the kinds no longer depend on `skin.py` having been imported; `skin.py` keeps its "outline" deltas, which is what a skin is.

**Ratchet, both directions:** the 14 survivors pinned by module, count and prose reason (a new one fails, a stale entry fails); a floor on the 10 that moved, counting the `kind=` shape so it cannot pass vacuously; every kind a surface asks for must exist, and every registered kind must have a consumer.

**On the trap in the net, which is real.** No golden moved, and the net was verified rather than assumed: mutating `row_menu` REST turns 11 red (both T-Deck rows included — these rows are drawn on the `_base` tier too, so the usual "a green T-Deck row proves nothing" caveat does not apply *here*). But mutating `row_cta` REST leaves **both golden suites green** — Storybook's shelf always opens with "+ NEW" selected, so that row never renders at rest. That gap is why there is a transcription pin (each kind/state against the exact pre-#207 expression, x 12 theme sets); it is the only thing that sees it.

**The property restored, measured in pixels.** Settings surface under "outline", with vs without the new kinds:

| config | newly skin-reachable |
|---|---|
| 480x320 fs1 | 20,536 / 307,200 (6.7%) |
| 800x480 fs3 | 98,416 / 768,000 (12.8%) |
| 1024x600 fs2 windowed | 92,064 / 1,228,800 (7.5%) |

Host suite 3537 passed / 54 skipped / 0 failed; goldens 23 passed unchanged. Closing.
