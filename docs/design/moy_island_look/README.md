# Moy Island Look Prototype — Shot A (All-Pixel Diorama + Zone Media)

Live, animated browser recreation of **Shot A** (*Moy at the Game Machine on the castle hill at sunrise, playing the real Moy's Jump, with Moy Island behind*), built strictly from indexed pixel-art operations that the Moybyte console can reproduce inside its 64-colour palette `MOY64_RGB` (`device/device_canvas.py`).

Open `docs/design/moy_island_look/index.html` directly in a browser (via `file://` or a local HTTP server). Controls include Play/Pause (`Space`), `1×`/`2×`/`3×` integer scale, Desk vs T-Deck framing from the shared layers, **Show Layers** (3D exploded stack + optional baked light-map inspection), **Lighting ON/OFF**, and a **Time of Day** ramp-shift selector (`Sunrise`, `Midday`, `Sunset`, `Night`).

| Desk framing (`340×200` at 3× integer → `1020×600` on P4) | T-Deck framing (`320×240` at 1× native) |
|---|---|
| ![Desk framing](screenshot_desk.png) | ![T-Deck framing](screenshot_tdeck.png) |

---

## Native Resolution & Shared Framing

All nine scene layers are authored once on a shared **`384×240`** indexed world canvas (providing horizontal parallax slack on both sides and full vertical coverage for 4:3 handhelds):

- **P4 Desk (`340×200` native → `1020×600` at 3× integer on `1024×600`):**
  - `200 × 3 = 600` fills 100% of the P4's vertical glass with zero vertical letterboxing and exact integer pixels.
  - `340 × 3 = 1020` fills 99.6% of the 1024 px width (leaving 2 px dark bezel per side) while keeping width a multiple of 4 for 32-bit DMA/PPA alignment and clean 4×4 `fillp` Bayer dither tiling.
  - Aspect ratio is `1.70:1`, matching the P4's `1024:600` (`1.71:1`) widescreen composition.
  - One indexed frame is `68,000 B` (`136,000 B` RGB565), fitting comfortably inside the ESP32-P4's 256 KB L2 cache before hardware `moy_ppa` 3× upscale to the `1024×600` scan-out buffer.
- **T-Deck / CoreS3 Handheld (`320×240` native 1×):**
  - Samples `[x=32..352, y=0..240]` from the **exact same `384×240` layers** with zero stretching, zero re-authoring, and zero letterboxing — revealing 40 extra vertical pixels of sunrise sky above and cliff/parapet below while keeping every landmark (castle turret, Game Machine, live *Moy's Jump*, Moy, Red Button, sun, Paint Peak, Maze Meadow, Chord Cove, Brick Valley, and Foley Theatre) cleanly in frame.

---

## Asset Pipeline (Reusable for the Rest of the Cold Open)

Every visible pixel is strictly an index `0..63` in `MOY64_RGB` (slot `64` is the PNG `tRNS` transparent colour key so black outlines stay index `0`). The pipeline in `docs/design/moy_island_look/build_assets.py` produces standard, editable 8-bit palettized PNGs under `docs/design/moy_island_look/layers/`:

1. **Author separate base layers (`01_sky.png` – `09_foreground.png`)** at `384×240` in `MOY64`:
   - Layers can be drawn programmatically (as in `build_assets.py`), painted by hand in Aseprite/Pixel Lab using the `MOY64` palette, or reduced from single-prop reference sketches to native resolution, quantized to `MOY64`, and cleaned up pixel-by-pixel for consistent outlines and light direction.
   - Each island zone encodes its medium in pixels: **Paint Peak** (`04_far_island.png`) in curving impasto brushstrokes and paint drips; **Maze Meadow** (`05_near_island.png`) as interlocking Junior code-block hedges and a loop arch; **Chord Cove** as 5-line musical-staff waves with pixel notes and a treble clef; **Brick Valley** from literal `sprites.moygfx` red-brick tiles and coins; **Foley Theatre** with a glowing marquee and expanding dithered sound rings.
2. **Bake one 3-bit directional sun light map per solid layer (`*_light.png`):**
   - Stores integer light levels `0..4` (`0` deep shadow, `1` shadow, `2` neutral base, `3` sunlit, `4` hot sunrise rim facing the sun).
   - Generated automatically from surface orientation + silhouette sun-ray probes (`bake_sun_rim`) and editable per pixel as a tiny 6-colour indexed PNG.
3. **Extract live game assets directly from carts:**
   - `build_assets.py` reads `system_carts/moybyte.moys_jump.moy/sprites.moygfx`, `map.moymap`, and `scenes/level2.moyscene` + `level6.moyscene` verbatim into `layers/moys_jump_tiles.png` and `layers_bundle.js`. The Game Machine's `80×60` CRT plays real 8×8 *Moy's Jump* tiles at 1:1 pixel scale while Moy's hands and expressions react to the live simulation.
4. **Canonical character sprite sheet (`layers/moy_sheet.png` + `moy_sheet_light.png`):**
   - Four `32×32` frames matching `docs/design/moy_island_characters/moy.svg` and `moy_sprites_1x.png` (exact top-right notch, lavender `13`, plum `2`, silver shine `6`, cream eyes `7`, black outline `0`): idle, quick blink (`115–145 ms` every `2.5–5.0 s`, occasional double blink), jump-tap bob, and coin/flag cheer.
5. **Pack offline browser bundle (`layers_bundle.js`):**
   - When served over HTTP, `index.html` fetches and decodes the raw PNG index bytes directly from `layers/*.png` via `DecompressionStream('deflate')` (avoiding browser sRGB/gamma colour drift). When opened directly from `file://`, it decodes the same PNG bytes from `layers_bundle.js`.
   - WebGL2 renders the indexed framebuffer through a 64×1 `NEAREST` `MOY64_RGB` palette texture, guaranteeing zero colours outside `MOY64` ever reach the screen.

All 19 indexed PNG layers combined total **~46 KB** on disk (`1.0–5.2 KB` per `384×240` layer).

---

## Effects Table: Console Implementation & Hardware Cost

Every visual effect in `index.html` maps directly to integer indexed operations on the console's rendering architecture (`docs/moy_cart_api.md`, `device/device_canvas.py`, `docs/perf/levers.md`, and measured board baselines in `docs/perf/ledger.md`). Estimates below assume an indexed working canvas (`320×240` = `76,800 px` on ESP32-S3; `340×200` = `68,000 px` on ESP32-P4 upscaled 3× by `moy_ppa`).

| Effect | How it is done | What the console needs | Est. cost: ESP32-S3 (`320×240`) | Est. cost: ESP32-P4 (`1024×600` via `340×200` 3×) |
|---|---|---|---|---|
| **9 parallax layers** | Back-to-front indexed layer blits shifted by `round(sway * factor)` | **Existing:** `make_layer` / `draw_layer` (opaque sky/sea) + `image()` / `spr()` (transparent midground/foreground). Static layers can collapse into 2–3 cached bands to cut overdraw. | `~3.5–5.5 ms` (opaque sky+sea GDMA copy + 3–4 sparse transparent blits; collapse static layers on S3 to stay under `_MAX_LENT_BAKES = 4`) | `~1.8–2.8 ms` (68 KB fits L2 cache; `moy_ppa` 3× upscale + DSI composite overlaps loop) |
| **Material colour ramps + baked sun light maps** | Each pixel resolves `ramp[tod][base_idx][light_level]` (64×5 byte table, 320 B in SRAM) | **New C verb** (`blit_lit` in `native/moy_gfx/`): reads `(index, light)` pair and emits `PAL565[ramp[idx][lv]]` — OR **Existing** zero-cost path: pre-bake static lit layers once per Time-of-Day change with `pal()` and draw normally. | Pre-baked per ToD: `0 ms/frame` (`~2 ms` one-time rebake). Live per-pixel `blit_lit`: `~2.0–3.0 ms` across solid layers | Pre-baked per ToD: `0 ms/frame`. Live `blit_lit`: `~0.9–1.4 ms` |
| **Time of day (Sunrise / Midday / Sunset / Night)** | Swap active 64-byte sky LUT and 320-byte ramp table; zero extra bitmaps | **Existing:** `pal(c0, c1, 1)` (screen palette) for sky/sprites + one-shot rebake of cached RGB565 scroll layers on transition | `~0.01 ms` (`pal()` LUT update; `~2–4 ms` single-frame rebake if transitioning smoothly) | `~0.01 ms` (same; `~1–2 ms` single-frame rebake) |
| **4×4 Bayer dither god rays & soft light falloff** | Screen-anchored 4×4 threshold matrix (`bayer4[y&3][x&3]`) stepping pixels up one ramp index | **Existing** for flat dithered rays: `fillp(pattern)` + `tri()`/`rect()`. **New C verb** (`shade_tri` / `tint_rect` with 64-byte LUT + 4×4 mask) for additive ramp-step rays over sky without solid fill. | `~0.6–1.2 ms` (upper sky only, `~26,000 px`, integer LUT + mask) | `~0.3–0.6 ms` |
| **Local point lights (CRT screen, 5 gems, Red Button)** | Bounding-box integer distance + 4×4 Bayer mask → 64-byte tint LUT (`TINT_CYAN`, `TINT_RED`, etc.) | **New C verb** (`light_halo(x, y, r, lut64)` operating on a small indexed region before 565 flush) — OR **Existing** fallback: 2-frame pre-baked `spr()` dithered glow overlays for pulsing halos. | `~0.4–0.9 ms` (tiny local rects: ~110×90 px around CRT + 40×40 px around button/gems) | `~0.2–0.4 ms` |
| **Colour cycling (water shimmer, sun corona, gems, button pulse)** | Rotate 3–4 palette entries in a 64-byte LUT every 4–8 frames | **Existing:** `pal(c0, c1)` before drawing indexed sprites/tilemaps (sea shimmer strip as indexed `Image`, gems & button as indexed sprites) | `~0.05 ms` (`pal()` remap costs zero extra bytes per pixel; pal-state variant cache reuses the 4 phase bakes) | `~0.02 ms` |
| **Live *Moy's Jump* on the Game Machine screen** | Run actual Level 2/6 tilemap (`80×60`, 10×7.5 tiles) with `map()` + `spr()` clipped to CRT rect | **Existing:** `clip(sx, sy, 80, 60)` + `map()` + `spr()` + `print()` | `~0.5–0.8 ms` (only `4,800 px` — 1/16th of screen!) | `~0.2–0.4 ms` |
| **Character animation & ambient motion (Moy blink/hands, birds, clouds, grass, sound rings, particles)** | ~25 small `spr()` calls + 3 pixel-arc `circb()`/`pix()` sound rings | **Existing:** `spr()` (auto-coalesced into native C batch) + `pix()`/`rect()` | `~0.3–0.6 ms` | `~0.15–0.3 ms` |
| **Total estimated frame render budget** | All effects active simultaneously (including live *Moy's Jump*) | Existing verbs cover ~80% today; adding 1 small C kernel (`blit_lit` / `tint_region`) unlocks live dynamic lights & ramp rays | **`~6.0–9.5 ms` render** (comfortably hits **30–45+ fps** alongside SPI DMA bounce flush) | **`~3.0–5.0 ms` render** (locks **60 fps** with wide headroom after `moy_ppa` 3× scale) |

---

## Files in This Folder

- `index.html` — self-contained live WebGL2 indexed scene viewer with all toggles and exploded 3D layer inspector.
- `build_assets.py` — reproducible generator that builds all indexed MOY64 PNGs, baked light maps, MOY64 material ramps, real *Moy's Jump* level extracts, and `layers_bundle.js`.
- `layers_bundle.js` — offline fallback bundle (same PNGs + ramp tables + *Moy's Jump* Level 2 & 6 data) so `index.html` works identically over `file://` without CORS errors.
- `layers/` — 19 real 8-bit indexed PNG assets:
  - `01_sky.png`, `02_sun.png`, `03_distant_sea.png`
  - `04_far_island.png` + `04_far_island_light.png`
  - `05_near_island.png` + `05_near_island_light.png`
  - `06_castle_hill.png` + `06_castle_hill_light.png`
  - `07_game_machine.png` + `07_game_machine_light.png`
  - `08_moy.png` + `08_moy_light.png`, `moy_sheet.png` + `moy_sheet_light.png`
  - `09_foreground.png` + `09_foreground_light.png`
  - `moys_jump_tiles.png`, `props_sheet.png`
- `screenshot_desk.png` — `1020×600` (exact 3× integer of `340×200`) captured from `index.html`, verified 0 pixels outside `MOY64`.
- `screenshot_tdeck.png` — `320×240` (1× native) captured from `index.html`, verified 0 pixels outside `MOY64`.

---

## What Is Left for the Next Step

1. **Console C kernel (`blit_lit` + `tint_region`) in `native/moy_gfx/`:** add one compact indexed-with-light-map blitter and bounded 64-byte LUT tint pass so live local lights and ramp-stepped god rays run on-glass on both ESP32-S3 and ESP32-P4 without pre-baking separate frames per light state.
2. **Board on-glass benchmark:** run Shot A as a test cart on T-Deck (`320×240`) and Waveshare P4 (`340×200` → `moy_ppa` 3×) to replace the estimated render costs in the table above with measured `perf_pass` numbers, and verify S3 layer-collapsing stays cleanly within `_MAX_LENT_BAKES = 4`.
3. **Cold open Shots B–D:** reuse this exact indexed layer + baked light map + `pal()` ramp pipeline for Shot B (Zip racing past and pressing the Red Button), Shot C (Paint Peak draining to grey via a live 64-byte `pal()` saturation sweep), and Shot D (the Game Machine sneeze scattering the five glowing gems across the island layers).
4. **Artist hand-polish pass:** open any PNG in `layers/` in Aseprite or Pixel Lab to refine silhouette micro-detail (e.g., extra castle masonry weathering or Guardian cameo silhouettes) — `index.html` picks up edited `layers/*.png` files automatically over HTTP.
