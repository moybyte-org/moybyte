# #4 — Sprite/paint editor + sprite storage in .kcart

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-24
- **Updated:** 2026-06-24
- **Closed:** 2026-06-24
- **URL:** https://github.com/moybyte-org/moybyte/issues/4

## Description

Add a sprite/paint editor and define sprite storage in the .kcart format (kid_carts currently notes sprites later).

Needed for the Make-it-mine / paint pillar and the sprite editor milestone (Plan v0.4 Milestone 3).

## Comments (1)

### nikola-j — 2026-06-24

Done. `SpriteSheet` (8x8 indexed tiles) + `sprites.kgfx` (PICO-8 __gfx__-style hex) in the `.kcart`; on-device paint editor (zoomed grid + 16-color palette + sprite selector) in the shared `console.py`; `spr(n, x, y[, colorkey, scale])` renders sheet sprites (or an `Image`) on both backends. Host + device share the same code.
