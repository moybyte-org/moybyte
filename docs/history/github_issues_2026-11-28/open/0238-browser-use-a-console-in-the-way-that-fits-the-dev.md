# #238 — Browser: use a console in the way that fits the device it's viewed from

- **State:** OPEN
- **Labels:** maturity:idea, area:input, area:webview
- **Author:** nikola-j
- **Created:** 2026-10-18
- **Updated:** 2026-10-18
- **URL:** https://github.com/moybyte-org/moybyte/issues/238

## Description

# Browser: use a console in the way that fits the device it's viewed from

**Status:** OPEN — idea. Owner, 2026-10-18: no design yet. Figure out how a browser should use a moybyte console in a way that makes sense for the phone, tablet or computer it's opened on.
**Relates to:** `firmware/web_runner/` (the browser console), `docs/moycore_direction.md` (the two web modes), #195 (play and remix a gallery cart in the browser), #98 (input across form factors), #41 (the Zero, which serves the browser console), #237 / #146 (feedback and animation, which a phone layout would lean on).

## What exists

The browser console is the board's own OS: the same shell, compiled to wasm and drawn into a canvas at a board's resolution and metric class. It's served by the Zero (which has no screen, so the browser is its only face) and by the web pages. On a desktop browser it reads as a console in a window. On a phone it's a small console with board-sized targets, the pixel font (the browser build carries no font set), and keyboard-first navigation translated to touch.

## The question

What should a person get when they open a console from:

- **a phone:** portrait, touch only, thumbs, no keyboard. Perhaps a handheld-class layout at a native size with touch-sized targets, or a launcher plus full-screen carts with on-screen controls.
- **a tablet:** the desk tier, by touch.
- **a computer:** the desk tier at a native size, with a real keyboard and mouse. Perhaps the browser window *is* the desk, not a console framed inside a page.

## Constraints to keep

- One codebase. Host, boards and browser are ONE shell (CLAUDE.md's first rule). A browser layout is a metric class, a glass size and an input profile the shell already knows how to draw. It must not be a second UI to keep in sync.
- The Zero's image budget. Its browser console lives in its flash, which binds what the browser build can carry (fonts in particular; see the Zero README's image notes).
- Carts run unchanged on every tier. A cart sees a screen and inputs, never which browser it's in.

## Out of scope (2026-10 look sprint)

Not part of the 2026-10 look phase. The browser keeps the board console as it is until this is designed.
