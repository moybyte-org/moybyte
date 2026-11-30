# #356 — Making a game on the console: what got in the way

- **State:** OPEN
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-11-30
- **Updated:** 2026-11-30
- **URL:** https://github.com/moybyte-org/moybyte/issues/356

## Description

The owner made a game on the Waveshare P4 in Python, in the Code editor. This is what got in the way. The easy items are being fixed before the console is shown to people; the rest stay open here.

## Being fixed now (cart errors, Waveshare P4)
- [ ] Notes doesn't work on any board.
- [ ] If `update` is defined without `dt`, the error names no line.
- [ ] A `+=` on an undefined variable (a missing `global`) crashes the whole console instead of ending the cart with an error line. The repro is the owner's paddle demo on the P4.
- [ ] After an app crash, the Code app shows an error bar: "exited after three tries".

## Being fixed now (editor, Guition 10.1″ P4)
- [ ] A paste that scrolls the view right doesn't appear until an arrow key is pressed.
- [ ] Shortcuts: Ctrl+X cuts the line, Ctrl+D duplicates it, Ctrl+Space opens autocomplete, and Ctrl+arrows jump by word (with Shift, they select by word).
- [ ] Undo sometimes undoes too much.
- [ ] I can't type in the editor while a game is running, even with the editor focused.
- [ ] Paint's Fit mode leaves bars all around; Fit should show the whole image.
- [ ] The pause control is a moon icon; it should be a clear pause icon.
- [ ] Investigate: auto-reload (a toggle beside pause that re-runs the cart on save).
- [ ] Investigate: the editor gets very slow while a game runs.

## Later
- **Docs and a tricks library.** These are the things you'd google but can't offline: AABB collision explained, damaging an object, particles, juice and dynamism, music and sounds. We write our own; the PICO-8 manual and the fanzines are copyrighted, so they can be a model for the topics, not a source of text.
- **Virtual displays.** Organise the work across desktops, e.g. the editor on one and docs or Paint on another.
- **Python's `global` in every function.** Options: point game makers at Lua, which has no `global` problem; or give the Python starter template a `state` object (`s.score += 1`); or both.
