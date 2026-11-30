# #62 — Native text primitive (moy_gfx) — last non-native draw op; fixes device scale/clip/font-parity

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-07-02
- **Updated:** 2026-07-04
- **Closed:** 2026-07-04
- **URL:** https://github.com/moybyte-org/moybyte/issues/62

## Description

## Problem

Text is the **one draw op that isn't native**. After #43 (native `spr`/`circ`/`line`/batch) and #32 (`map`), the `moy_gfx` C kernel covers every primitive — `fill`/`fill_rect`/`line`/`circ`/`circb`/`blit565`/`blit_map`/`blit_batch`/`blit_window` — **except `print`**, which falls back to `framebuf.text`:

```python
# modules/moy_runtime.py — DeviceCanvas.print (~L518)
def print(self, s, x, y, c, scale=2):
    self._fb.text(str(s), int(x) - self._cam_x, int(y) - self._cam_y, self._col(c))
```

`framebuf.text` is C (one MP→C call per string, so it isn't draw-call-bound), but it carries three real limitations, all visible in that one line:

1. **`scale` is silently ignored on device.** The arg is accepted but never applied — framebuf's font always draws 1×. A `print(..., 2)` title renders 2× on the host and 1× on device. Host/device text is **not** the same size.
2. **framebuf's built-in 8×8 font, not the host's petme128** (`runtime/font.py`). So device text is not pixel-exact against the host — it never was (acknowledged in the code comment). This breaks the host==device goal for any screen with text.
3. **No arbitrary-rect clip.** framebuf.text can't clip to the canvas clip rect (host clips text per-pixel).

## Proposal

A native text primitive in `moy_gfx`, the text analogue of `blit_batch`/`blit_map`: blit **pre-rendered petme128 glyph tiles** straight into the RGB565 buffer, with camera offset, clip rect, and integer scale handled in C. One MP→C call per string (or per screen of text).

Sketch:
- Bake the shared **petme128** glyphs (`runtime/font.py`) into an RGB565/1-bpp glyph atlas once (like the sprite RGB565 cache).
- `moy_gfx.text(dst, dw, dh, s, x, y, col, scale, clip...)` walks the string in C, blitting each glyph tile at `x + i*8*scale`, honoring scale + clip.
- `DeviceCanvas.print` routes to it (framebuf.text stays as the no-`moy_gfx` fallback).
- **Host parity:** the host already rasterizes petme128 per-pixel — using the same glyph source makes device text **pixel-exact** against the host at last, and fixes the `scale` gap in both directions.

This closes all three gaps in one move: native speed + honored `scale` + clip + true host==device font parity.

## Why it matters (and why it's not urgent for games)

- **Games** are light on text (a score HUD) — text is **not** their fps bottleneck, so this is **not** a 60fps lever. The fps levers stay #54 Stage 2 (GDMA window copy) + dirty-rect.
- **Text-heavy screens** — the **code editor** especially (a grid of glyphs) — are where `framebuf.text`'s generic per-pixel writes add up, and where the missing `scale`/clip/parity actually bites. Note those screens are mostly-static, so **dirty-rect flush likely helps their fps more**; the win here is correctness (scale, clip, parity) + editor smoothness, not frame rate.

## Scope / acceptance

- [ ] petme128 glyph atlas baked for the kernel (host + device share the source).
- [ ] `moy_gfx.text(...)` native op (camera + clip + integer scale).
- [ ] `DeviceCanvas.print` routes to it; framebuf.text remains the fallback.
- [ ] `scale` is honored on device (fixes the host/device size mismatch).
- [ ] Host==device text parity test (extend the existing device-canvas parity suite).

## Related

- #43 — native draw ops (this is the last primitive)
- #32 — `map()` native primitive (same "one C call" pattern)
- #54 — scroll engine / the actual 60fps levers
- #39 — responsive native-res system UI + settings-resizable font (interacts with text scale)

Surfaced while auditing device draw primitives during web-view perf work: every primitive is native except text.

## Comments (3)

### nikola-j — 2026-07-04

## Implemented — host-verified end to end, awaiting a T-Deck flash

`moy_gfx.text` landed (working tree, session 2026-07-04): one C call renders a whole string into the RGB565 buffer with **camera + clip rect + pal + integer scale** handled in C.

- **One glyph source**: `runtime/font.py`'s petme128 blob is now staged to the device as frozen `moy_font` (build.sh) and passed to the kernel — host and device rasterize literally the same bytes. `DeviceCanvas.print` routes to it; framebuf.text (same glyphs, no clip) stays the no-gfx / old-build fallback.
- **Scale semantics correction vs this issue's text**: the host `Canvas.print` already ignores the per-call `scale` arg too (parity-by-design; system-UI scaling is the #39 `font_scale` path). So print stays 8px on both sides — the C op takes a scale param for #39's future, but the kid-facing arg remains ignored. `docs/moy_cart_api.md` corrected (it still claimed `scale=2` works).
- **Parity**: text joined `tests/test_device_canvas_parity.py` (native path, fallback path, camera+pal, clip-rect — pixel-identical to the host). Plus a REAL-C check: the unix-MicroPython build with the actual compiled module passes 11 parity cases (clip/camera/scale/edge/byte-walk) against a host-semantics reference, byte-for-byte.
- **Firmware build green** (T-Deck target, moy_font frozen).

**Expectation check (feeds #66 lever 1):** on unix MP, `moy_gfx.text` ≈ framebuf.text per call (0.87x) — as this issue predicted, text was never draw-call-bound, so do NOT expect Battle City/Hop fps from this. The win is correctness (clip leak fixed, parity at last). Where the 23–26ms render actually goes is now measurable: DRAW2 gained `map=/text=/fill=` per-verb µs attribution — read it on the next hardware session before touching anything.

**Remaining to close**: flash + eyeball device text (editor, HUDs, clipped text), confirm `DRAW2 text=` is negligible.

### nikola-j — 2026-07-04

## Hardware-confirmed running (2026-07-04 late serial log)

The instrumentation flash includes this: device text now renders through `moy_gfx.text` in real play (Battle City / Hop / Sky Run / tap_red HUDs all drawing), and the new `DRAW2 text=` column sizes it at **1.3ms/frame for Battle City's 11 prints** (~120µs/string into PSRAM), 0.4–0.9ms elsewhere — negligible, as predicted; the win is clip/parity/one-glyph-source.

Remaining before close: one human eyeball that device text looks right (editor + HUDs + anything under clip). Pixel parity is machine-proven (host suite + real-C unix run), so this is a formality.

### nikola-j — 2026-07-04

Closing: all acceptance items met. Native moy_gfx.text shipped (petme128 blob shared host↔device via frozen moy_font, camera+clip+pal in C, framebuf fallback kept), pixel parity machine-proven (host suite + real-C unix run), hardware-confirmed rendering in play (DRAW2 text=1.3ms for Battle City's 11 prints), and owner eyeball OK (2026-07-04). Scale semantics resolved as parity-by-ignoring on the game canvas (the #39 font_scale path owns system-UI scaling; the C op takes a scale param for that future). Not an fps lever, as measured — the render-bound carts' fps work continues in #66.
