# #157 — Per-cart palette: let a cart supply its own 64 colors (the canvas already takes the parameter)

- **State:** CLOSED
- **Labels:** maturity:idea, build:device
- **Author:** nikola-j
- **Created:** 2026-07-26
- **Updated:** 2026-09-20
- **Closed:** 2026-09-20
- **URL:** https://github.com/moybyte-org/moybyte/issues/157

## Description

## The distinction this issue rests on

Two things have been conflated as "the palette constraint":

- **HARD constraint — indexed, ≤64 simultaneous colors, 1 byte/pixel.** 320×240 indexed = 76.8 KB vs 153.6 KB for RGB565. On a 512 KB-SRAM S3 that is the difference between the architecture working and not, and it is what makes every draw op cheap. **Not negotiable.**
- **CONVENTION — *which* 64 colors.** MOY64 is the OS's visual identity. **Nothing technical forces a cart to use it.**

A cart supplying its own 64 colors costs **128 bytes** (64 × RGB565) and **zero per-pixel work** — the indices→RGB565 step already does a LUT lookup; it would just use a different table.

## The code is already most of the way there

`runtime/canvas.py:79` — `self.palette = palette or _pal.MOY64`. The table is **already a constructor parameter**, not a hardcode. Missing: exposing it to carts, and threading it through the device `PAL565` conversion + the web protocol.

Note this is **distinct from the existing `pal(c0, c1)`** (`canvas.py:219`), which is PICO-8-style index *remapping* — draw index 3 as index 11. That cannot introduce a color the palette lacks. This issue is about redefining the entries.

## Why it matters (the third-party-dev unlock)

Came out of the hardware + third-party-dev thread. For a developer porting an existing ESP32 app, "you must use our 64 colors" is the single biggest objection — and it turns out to be **the wrong objection**, because they can just declare their own. A dev with 12 specific RGB colors gets **exact** colors, not nearest-match.

Worked example: an e-reader wanting 4–16 grays is trivially satisfied. The only apps genuinely excluded are those needing **>64 distinct colors on screen at once** — photos, smooth gradients, alpha blending, antialiased text — which need dithering or don't fit.

Useful to **Python and Lua carts today**; does not depend on any new runtime.

## Design questions (decide before implementing)

1. **Per-cart or per-frame?** A manifest field applied at cart start is nearly free and covers the whole dev case. A settable verb enables classic color cycling but fights the sprite caches (below). **Recommendation: manifest-declared static palette first**, dynamic later if a cart actually needs it.
2. **Does the system stay MOY64 always?** **Recommendation: yes** — OS chrome keeps the brand identity, carts get their own gamut. That keeps the visual-coherence argument *and* unblocks devs instead of trading one for the other.

## Wrinkles / work

1. **Sprite caches are the real cost.** moybyte-org/moybyte#72's pal-state variant cache and the per-sprite pre-scaled RGB565 cache bake resolved colors in. Set-once-at-start = free; animated per frame = cache thrash. Another argument for the static form first.
2. **Windowed tier needs verification.** On the P4 desk a cart window sits beside MOY64 chrome. The game surface converts indices→RGB565 *before* the PPA composite, so a per-surface palette should just work — **verify on the actual `blit_game` path** rather than assuming.
3. **Web view** ships indices with the palette held browser-side → send the custom palette once per cart. Small.
4. **Host/device parity** — both backends must apply it identically (the usual `_base`-verbatim discipline).
5. **Shelf coherence** — launcher thumbnails in wildly different palettes look inconsistent. Aesthetic; arguably a feature.
6. **Manifest plumbing precedent:** moybyte-org/moybyte#67 added `runtime`/`main` fields that already flow through `load`/`save_*`/`create`/`duplicate`/`seed_builtins` — a `palette` field rides the same path.

## Refs

- moybyte-org/moybyte#72 — pal-state variant cache (the invalidation constraint)
- moybyte-org/moybyte#67 — manifest field precedent (`runtime`/`main`), dual cart runtimes
- moybyte-org/moybyte#66 / moybyte-org/moybyte#77 — the SRAM/perf budget the indexed format exists to satisfy
- `runtime/canvas.py:79` (palette param), `canvas.py:219` (`pal` remap), `runtime/palette.py` (MOY64), `docs/moy_cart_api.md` § Palette

## Comments (1)

### nikola-j — 2026-09-20

## Verified landed — closing (2026-09-20)

Swept the tree against this issue's asks. Every one is in place, and the on-glass half was done over a month ago.

- **Manifest field**: `moy_carts.py:646` reads `man.get("palette")` (SPEC.md 2.2, 64 `"RRGGBB"` strings); `create()` writes it (`:1444`) and `duplicate` carries it (`:1523`), so a cart's palette survives a copy.
- **Player**: `_cart_palette` / `_cart_palette_canvas` save the default table while a cart's own palette is applied, and `_restore_palette` puts it back at run death.
- **The device half — which is the part that was inert.** `tests/test_cart_palette.py`'s header records the P4-glass verification of 2026-08-15: *before* the fix `hasattr(ws.canvas, "palette")` was False, assigning one was accepted, and `PAL565[8]` stayed `0xf809`. The feature worked in the simulator and was inert on the hardware it shipped to — the same shape as the T-Deck's missing web console. `DeviceCanvas` carries the palette now, and the tests drive the real class through `runtime/host_canvas`, not a host-only twin.
- **Tests**: 10 in `tests/test_cart_palette.py`, plus `tests/test_gate_pal_sync.py`.

Both design questions in the body resolved the way the body recommended: a manifest-declared static palette (no per-frame verb, so the sprite caches are not fought), and the system chrome stays MOY64 — only the cart's raster changes.
