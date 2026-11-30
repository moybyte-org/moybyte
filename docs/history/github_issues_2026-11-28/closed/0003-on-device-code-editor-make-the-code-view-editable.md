# #3 — On-device code editor (make the Code view editable)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-24
- **Updated:** 2026-06-24
- **Closed:** 2026-06-24
- **URL:** https://github.com/moybyte-org/moybyte/issues/3

## Description

The desktop Menu has a read-only Code view (_draw_code in kid_runtime.py). Make it a real editor:
- edit main.py with the keyboard,
- save via the live SD path (kid_carts.save_code wrapped in with_sd_live),
- Run to apply.

Part of the TIC-80-on-device goal (on-device code + sprite editors).

## Comments (1)

### nikola-j — 2026-06-24

Done. On-device code editor lives in the shared `console.py` + `editors.CodeEditor`: edit the cart's real `main.py`, full-screen editor, caret nav (trackball/arrows) with 1-cell scrolloff + horizontal scroll, drag-to-scroll, tap-to-place, RUN/SAVE/CLOSE icons, save via the live SD path, and a tappable symbol palette for `= ( ) [ ] { } < > %` (the keyboard has no `=`). Keyboard text entry was root-caused and fixed (the keyboard's 5-byte 'raw' mode garbled text; now uses native 1-byte ASCII). Runs identically on the host sim. Reliability follow-up tracked in #14.
