# #263 — Code tab: completion with docs and argument fields, and a T-Deck tool row that fits

- **State:** OPEN
- **Labels:** maturity:idea, area:editor, area:tdeck
- **Author:** nikola-j
- **Created:** 2026-11-18
- **Updated:** 2026-11-18
- **URL:** https://github.com/moybyte-org/moybyte/issues/263

## Description

The Code tab's completion (#89) and its T-Deck tool row are hard to use for writing a cart on the device. This issue is the redesign of both. Tracker: #88.

## What happens today (T-Deck)

- Completion never opens on its own. The route is: tap the screen to show the tool row, tap `AC`, then pick. On a keyboard with Ctrl it is Ctrl+E.
- The tool row holds twelve tools in one row (`_TOOLS` in `runtime/editors/code_layer.py`): it is crowded, and it still wears the look from before the 2026-10 restyle.
- **Bug:** after a completion is accepted (for example `spr`), the popup's pixels stay over the code until the view scrolls.
- Completion only offers anything when the caret follows a partly typed word. On an empty line the action does nothing visible.
- A candidate is a bare name: no signature, no description. Accepting inserts the name only.

## What it should do

The reference for behaviour is a desktop IDE's completion (IntelliJ's).

**Opening**
- Ctrl+Space opens it on any keyboard that has the keys (Ctrl+E can stay as an alias).
- It opens on an empty line or after whitespace too, listing everything, and typing filters the list.
- On the P4s it opens on its own while typing. On the T-Deck it does not: there is no room for a popup that appears unasked, so it is opened by one deliberate action that needs no screen tap.

**The list**
- Each candidate shows what it is: its signature, and a line of documentation where the panel has room. The source is the cart API's verb table, so Python and Lua show the same text for the same verb.
- The list filters as the word grows and closes when nothing matches.

**Accepting**
- Accepting a verb inserts the call with its parts as fill-in fields, e.g. `spr(n, x, y)`: the first field is selected, one key moves to the next, and a hint under the field being filled says what it is ("n: sprite number").
- Leaving the last field, or typing past the closing bracket, ends the fill-in.

**Layout**
- The T-Deck's 320×240 needs a layout of its own for the list, the doc line and the field hint, so none of them covers the line being typed.
- Every state works with keys only, gamepad only and touch only (#242), and key hints name keys the board has.

## The T-Deck tool row

- Fewer, clearer entries on the current look's widgets, with the rest one step away.
- Reached without tapping the screen.
- Completion is not buried in it.

## Notes for whoever builds it

- The buffer logic is `runtime/editors/editors_code.py` (`completions`, `complete`, `buffer_words`); the popup is `code_layer.py` (`_open_completion`, `_draw_completion`, `_popup_accept`).
- The Editor draws through the public toolkit verbs and gets its frames from the engine; the popup and hints do too.
- The Code tab's pixel goldens cover the T-Deck's 320×240, so the new layout bakes there.

## Comments (1)

### nikola-j — 2026-11-18

**The T-Deck's opening action: a tap of Sym.** Held with another key, Sym still gives that key its symbol; pressed and released alone, it opens completion.

This is detectable: in raw-matrix mode the driver reads Sym as its own bit (`KBD_SYM_BIT`, raw d0, `native/moy_input/moy_kbd.c`), and a text surface reads the matrix too. A tap is Sym down then up with no other key down in between, inside a short window. The Sym bit lives in the driver today and nothing above it sees the key on its own, so the tap needs a path up to the surface (a typed byte or an event).

Limits: a keyboard on firmware older than 2025-06-12 has no raw mode and resolves Sym on the keyboard itself, so the tap cannot be seen there and the tool row stays that keyboard's route.
