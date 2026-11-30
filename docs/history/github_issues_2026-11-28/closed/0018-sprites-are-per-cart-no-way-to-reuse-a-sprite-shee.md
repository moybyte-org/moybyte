# #18 — Sprites are per-cart: no way to reuse a sprite/sheet across cartridges

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-24
- **Updated:** 2026-06-25
- **Closed:** 2026-06-25
- **URL:** https://github.com/moybyte-org/moybyte/issues/18

## Description

Each `.kcart` has its own `sprites.kgfx`, so a sprite painted in one cart can't be used in another (hit when trying to use a painted sprite as the Ocean cart's fish -- you have to repaint it in that cart).

Consider one of: a shared/system sprite sheet carts can reference, an import/copy-sprite path between carts, or a small built-in sprite library. Minor, future enhancement.

## Comments (1)

### nikola-j — 2026-06-25

Resolved on the `fleet-integration` branch (not yet merged to `master` / no PR).

Implemented a **shared sprite sheet** (`/sd/kidcode/shared.kgfx`, a sibling of the carts dir) plus a `SpriteSheet.copy_tile(src_sheet, src_n, dst_n)` import primitive — and **wired it into the paint editor** as GET/PUT buttons:
- **PUT** drops the current tile into the shared sheet;
- **GET** copies a tile from the shared sheet into the current cart's sheet.

So a kid paints a sprite in cart A, taps PUT, opens cart B, taps GET — the sprite moves over with no repainting (exactly the Ocean-fish case from the report). MicroPython-safe (`os`/`json` only); works identically on host and device. Covered by `tests/test_sprite_reuse.py`.
