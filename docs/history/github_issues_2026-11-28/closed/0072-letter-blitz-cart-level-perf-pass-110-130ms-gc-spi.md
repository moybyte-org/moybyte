# #72 — Letter Blitz: cart-level perf pass -- 110-130ms GC spikes in _update + heavy unbatched shape rendering (17-33fps)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-07-04
- **Updated:** 2026-07-07
- **Closed:** 2026-07-07
- **URL:** https://github.com/moybyte-org/moybyte/issues/72

## Description

First hardware profile of the merged cart (owner serial, 2026-07-05, default-driver build):

- **fps 17–33, swinging** (other carts hold steady bands). DRAWBRK render 21–49ms with frequent HITCH `render=140–174ms` frames.
- **Metronome logic spikes**: HITCH `raw(logic=110–130)` every few seconds (one 440ms outlier). live=556–572k and ~0.2ms/KB collect cost make these **implicit GC collects inside the cart's _update** — the sakura disease (#63/#66), but from OBJECT churn (lists/strings/tuples per frame), not floats (REPR_C already shipped). The cart needs an allocation diet (preallocate particle/tank lists, avoid per-frame string building) or a smaller live set.
- **Rendering is almost entirely unbucketed Python shape calls**: DRAW2 shows map=0 batch=0, fill 1.2–11, text 0.5–1.3 — so 20–40ms/frame is per-call `circ`/`line`/`pix`/`rect` dispatch + rasterizing. The cart should adopt the fast idioms it now sits next to (docs/moy_cart_api.md 'Make it fast'): static maze/backdrop into a layer (it already uses one sporadically — layer=0–3.6ms), sprites/batches for tanks and particles instead of shape clusters.

It's a seed cart — the curriculum kids copy — so it should model the habits. Target after the pass: steady 30fps, no >80ms logic frames.

Baseline lines to compare after: PERF/DRAWBRK/DRAW2 + HITCH logic= during ~2min of play.

## Comments (3)

### nikola-j — 2026-07-05

## Fresh data point (2026-07-05, same session as the #69 keyboard-fix confirmation)

Still present, same shape as the original report. Sampled across a ~230s play session:

- **fps swinging 12-45**, same pattern as before -- not a regression, not improved.
- `render=` frequently 50-270ms in HITCH lines (e.g. `render=266.0`, `render=236.0`, `render=228.0`), consistent with the "unbatched shape calls" diagnosis.
- Two `GC collect=118-120ms` pauses landed during the session (`free=6940-6970k live=556-588k churn=30-687k`) -- matches the "implicit GC from object churn in `_update`" theory, churn varies a lot frame-to-frame (30k up to 687k) which fits per-frame list/tuple/string allocation rather than a steady leak.
- One outlier worth noting: `CHROMEBRK bar=124.76` and a `chrome=278.0` HITCH frame -- chrome/bar cost spiking way above its usual ~0.00-0.35ms is new-ish and not part of the original report's diagnosis (render/GC only). Might be worth a look when the perf pass happens, though it's infrequent (once in the session) and could just be a one-off (bar redraw coinciding with something else).

No action taken this session -- just logging the confirmation that the perf pass is still needed and the numbers haven't drifted.

### nikola-j — 2026-07-07

## Cart pass BUILT + host-verified (working tree; pixels proven identical)

**The real render pig wasn't "unbatched shapes" — it was `pal()` defeating the sprite cache.** The engine caches each Image pre-baked (RGB565, one scale) keyed on `_palgen`; every `pal()` bumps `_palgen`. This cart tinted every tank/glyph/cannon with a `pal(...)/spr(...)/pal()` sandwich, so **every sprite was re-baked pixel-by-pixel in Python on every draw**, plus a fresh bytearray per bake (the churn feeding the implicit collects). The same glyph Image drawn at scales 2/3/4 also thrashed the single-slot cache even without `pal()`.

**Changes** (`system_carts/letter_blitz.moy/main.py`, version 8→9):
- Pre-tinted sprite caches keyed by everything that changes pixels: `_glyph` → `(letter, ink, scale)`, `_tank_sprite` → `(orientation, body, scale)`, cannon ready/reloading variants, per-mood brick. **Zero `pal()` on the play path** (gallery, trace, record, boss — all).
- Allocation diet: `_tick_fx` + `_update_tank_bullets` compact their lists IN PLACE (write-index + `del tail`) instead of building 6 fresh keep-lists per frame; HUD strings rebuilt only when the value behind them changes.
- docs/moy_cart_api.md "Make it fast" grew habit #4: *never wrap `spr()` in `pal()` per frame — bake tinted copies once* (this cart now models it).

**Verification:**
- **Pixel A/B: byte-identical.** New deterministic harness (seeded `rnd`, frame-locked `time()`, real console + device engine under unix MP) hashes the RGB565 framebuffer over 400 frames: old cart and new cart produce the same digest.
- **Perf (unix-MP console bench, x86 µs/frame):** cart `_draw` **310.9 → 171.0 (−45%)**, churn **6.4KB → 3.9KB/frame (−40%)**. The remaining draw cost is legitimate per-call dispatch of ~35 draw verbs (the #43-class floor), not pathology. On-device expectation: render 21–49ms → roughly half, and the bake-alloc churn spikes gone; the two ~120ms session collects should spread out ~2x further.
- 900 pytest green (one test updated for the new `_glyph(letter, ink, scale)` signature — same drawability assertion).

**Still to verify on hardware:** fps band + HITCH `render=` lines during ~2min of gallery play (the issue's baseline comparison), and the feel of the trace/record screens (both also stopped pal-thrashing — the record screen was re-baking 26 glyphs per frame).

Engine-side follow-up worth considering later (not done here): a small multi-slot bake cache keyed by a pal-map fingerprint would forgive the `pal()`+`spr()` idiom for every future kid cart instead of asking carts to pre-bake. Filing under "engine idea", not blocking.

### nikola-j — 2026-07-07

**Fixed and hardware-confirmed (2026-07-08): Letter Blitz plays 33–45fps uncapped** (was 12–45 with felt stutters). Two layers of fix:

1. **Cart pass (v9)**: the real defect was per-frame `pal()` tint REBAKES (not "unbatched shapes") — every tinted sprite re-baked its RGB565 cache each frame. Pre-tinted caches + in-place fx lists + HUD string cache cut draw ~45%.
2. **Engine forgiveness (the durable fix)**: content-keyed pal-state ids + a per-Image RGB-variant cache (cap 6) in BOTH canvases — so the ORIGINAL kid-shaped cart (pal-tint per frame, the natural idiom) now runs at cached speed too: draw 310 → 214µs x86, framebuffer digest identical to the hand-fixed cart. No kid needs to know the rule that bit this cart.

The 110–130ms GC pauses from the issue title: root-caused to the measurement mode itself (PERF DIAG's 30s forced collect + 20s SD flush, #68 — owner-confirmed "without the diag knob there is no stutter") plus organic collects now cheapened by the #66 live-set diet (collects 62–110ms, every few minutes at most). Remaining logic spikes (~110ms on word-complete events) are cart-shaped work, tracked as an idiom question, not an engine defect. Ledger: #66.
