# Moy Island Look Prototype — Shot 01 (All-Pixel Diorama + Zone Media)

Live, animated browser build of the cold open's **Shot 01** (*sunrise over five well-spaced Moy Island zones, Castle Hill's grassy terrace with the compact Game Machine (its CRT dark on standby), the centred two-seat wooden bench, and Moy slotting a cartridge into its side as Zip zips through Maze Meadow, Brick Valley, and the bridge; the boot animation of the console in a close view of the screen; and Zip popping up the steps beside Moy with sneaker smoke*), built strictly from indexed pixel-art operations inside the 64-colour console palette `MOY64_RGB` (`device/device_canvas.py`).

Open `docs/design/moy_island_look/index.html` (or the self-contained single-file `docs/design/moy_island_look/shotA_standalone.html`) directly in a browser via `file://` or a local HTTP server. Controls include Play/Pause (`Space`), `1×`/`2×`/`3×` integer scale, Desk vs T-Deck framing from the shared layers, **Show Layers** (3D exploded stack + optional baked light-map inspection), **Lighting ON/OFF**, and a **Hub Time** ramp-shift selector (`Morning`, `Day`, `Evening`, `Night`).

| Desk framing (`340×200` at 3× integer → `1020×600` on P4) | T-Deck framing (`320×240` at 1× native) |
|---|---|
| ![Desk framing](screenshot_desk.png) | ![T-Deck framing](screenshot_tdeck.png) |

---

## Style Reference

**This hand-built parallax scene is the style reference for the cold open and the island (owner, 2026-12-03):** its characters, props and pixel treatment, drawn by `build_assets.py` in `MOY64`. Generated concept images (the A1 stills, a local open model) were tried and set aside: they lose the characters' shapes and the scene's look. New shots are built in this pipeline, staged from `docs/design/moy_island_coldopen_animatic/`.

## Native Resolution, Shared Framing & Depth Planes

All nine scene layers are authored once on a shared **`384×240`** indexed world canvas, with every primary landmark composed inside the shared safe box (`x=38..348, y=26..214`):

- **P4 Desk (`340×200` native → `1020×600` at 3× integer on `1024×600`):**
  - `200 × 3 = 600` fills 100% of the P4's vertical glass with zero vertical letterboxing and exact integer pixels.
  - `340 × 3 = 1020` fills 99.6% of the 1024 px width (leaving 2 px dark bezel per side) while keeping width a multiple of 4 for 32-bit DMA/PPA alignment and clean 4×4 `fillp` Bayer dither tiling.
  - Aspect ratio is `1.70:1`, matching the P4's `1024:600` (`1.71:1`) widescreen composition.
  - One indexed frame is `68,000 B` (`136,000 B` RGB565), fitting comfortably inside the ESP32-P4's 256 KB L2 cache before hardware `moy_ppa` 3× upscale to the `1024×600` scan-out buffer.
- **T-Deck / CoreS3 Handheld (`320×240` native 1×):**
  - Samples `[x=32..352, y=0..240]` from the **exact same `384×240` layers** with zero stretching, zero re-authoring, and zero letterboxing — revealing 40 extra vertical pixels of sky above and cliff/parapet below while keeping every landmark (watchtower arrow-slit, compact Game Machine with deck A button & centred bench, Moy, Zip's route across the bay, sun, Paint Peak, Maze Meadow, Chord Cove, Brick Valley, and Foley Theatre) inside frame.

### Depth-Plane Parallax Grouping

Gentle camera sway groups the 9 layers into **six real depth planes** so every object standing on shared ground moves with the exact same integer shift and every plane boundary falls on a natural occlusion edge (horizon, water line, treeline, or cliff rim):

| Depth plane | Layers | Parallax `(px, py)` | Boundary edge |
|---|---|---|---|
| **Sky** | `01_sky`, `02_sun` | `(0.05, 0.03)` | Horizon line (`y=86`) |
| **Distant Sea** | `03_distant_sea` | `(0.14, 0.06)` | Horizon above; bay & cliff below |
| **Far Peak** | `04_far_island` | `(0.28, 0.12)` | Base tucks behind Maze Meadow treeline |
| **Island & Zones** | `05_near_island` (+ Zip & smoke across Maze, Valley & bridge) | `(0.52, 0.22)` | Water line; bridge abutment tucks behind Castle Hill cliff |
| **Castle Hill** | `06_castle_hill`, `07_game_machine`, the `08_moy` plane (library Moy and Zip + skid smoke on steps/terrace) | `(0.88, 0.34)` | Single shared plane: walls, grassy terrace, steps, machine, pipes, centred bench, Moy & arrived Zip never slide on each other |
| **Very Front Edge** | `09_foreground` | `(1.12, 0.44)` | Detached close corner foliage & drifting air motes |

---

## Lighting & Time of Day

- **Time-of-day policy (owner decision, 2026-12-03):**
  - **Story scenes** use **authored lighting per story beat** (sunrise cold open, flicker as the machine bursts, colour draining in broken zones, night finale lit by the child's game and fireworks), never the clock.
  - **The island hub** between zones follows the player's **real clock** in **four coarse steps** — **Morning**, **Day**, **Evening**, and **Night** (at night the Moys sleep and windows are lit) — with a **parent setting** to turn clock-driven time of day off.
  - **The games** may follow the same clock.
- The viewer's **Hub Time** selector defaults to these four hub steps (`Morning`, `Day`, `Evening`, `Night`), implemented as pure `MOY64` 64×5 palette-ramp swaps and 64-byte sky LUTs with zero extra bitmaps. In `Night` mode, Moy switches to the sleeping pose (closed eyes + floating pixel `z Z`), and warm self-lit windows glow on the castle watchtower arrow-slit, Brick Valley gatehouse, and Foley Theatre marquee, curtains, and stage door.

---

## Asset Pipeline (Reusable for the Rest of the Cold Open)

Every visible pixel is strictly an index `0..63` in `MOY64_RGB` (slot `64` is the PNG `tRNS` transparent colour key so black outlines stay index `0`). The pipeline in `docs/design/moy_island_look/build_assets.py` produces standard, editable 8-bit palettized PNGs under `docs/design/moy_island_look/layers/`:

1. **Author separate base layers (`01_sky.png` – `09_foreground.png`)** at `384×240` in `MOY64`:
   - Layers can be drawn programmatically (as in `build_assets.py`), painted by hand in Aseprite/Pixel Lab using the `MOY64` palette, or reduced from single-prop sketches to native resolution and cleaned pixel-by-pixel for consistent outlines and light direction.
   - Each island zone encodes its guardian's medium and colour in pixels: **Paint Peak** (`04_far_island.png`) with a tilted paint bucket pouring glossy dripping Doodle yellow, magenta, and cyan paint; **Maze Meadow** (`05_near_island.png`) as a finger-traceable interlocking code-block hedge maze with Grim's obsidian arch keystone; **Chord Cove** as a curved turquoise crescent bay with water-clipped 5-line musical-staff waves and bold 2 px notes; **Brick Valley** from midground-scale terracotta brickwork (bridge, arched gatehouse, stepped platformer terraces, and 5×5 golden coins); **Foley Theatre** in Boom's emerald green with giant crowning headphones, a glowing marquee, crimson-and-gold stage curtains, show posters, stage door, and expanding dithered sound rings.
   - The Game Machine's five arch gems follow the canonical L→R crown order (`docs/design/moy_island_coldopen_script_2026-12.md` §1): **Zip** (red), **Chill** (blue), **Doodle** (yellow), **Boom** (green), and **Grim** (gleaming obsidian-black in a silver bezel).
2. **Bake one 3-bit directional sun light map per solid layer (`*_light.png`):**
   - Stores integer light levels `0..4` (`0` deep shadow, `1` shadow, `2` neutral base, `3` sunlit, `4` hot sunrise rim facing the sun).
   - Generated automatically from surface orientation + silhouette sun-ray probes (`bake_sun_rim`) and editable per pixel as a tiny 6-colour indexed PNG.
3. **Extract live game assets directly from carts:**
   - `build_assets.py` reads `system_carts/moybyte.moys_jump.moy/sprites.moygfx`, `map.moymap`, and `scenes/level2.moyscene` + `level6.moyscene` verbatim into `layers/moys_jump_tiles.png` and `layers_bundle.js`. The film's game is those tiles on a course of its own (`MoysJumpSim` in `index.html`, Shot 02).
   - The console's boot animation is the firmware's: `build_assets.py` appends `firmware/web_runner/boot_anim.js` (the kernel's boot animation in JavaScript, its frames the C's to the pixel) to `layers_bundle.js`, and the viewer calls `MoyBoot.frame` at the close view's `276×192` for the time into Shot 01's insert, so it plays at display cadence. Its RGB565 colours are each drawn in the nearest `MOY64` colour (`nearestMoy64`), so the framebuffer stays indexed. Its chime is the kernel's recording: `native/moy_kernel/moy_chime_data.h`'s IMA-ADPCM bytes go into the bundle as base64 (`chime`) and `AnimaticAudio.chime` decodes them; the chime starts on the close view's frame that is on the glass at `BOOT_CHIME_MS` into the animation (Shot 01's frame 48), the frame the Moy lands.
4. **Characters from the pixel library (`layers/char_<name>_<size>.png`):**
   - Every character in the film is drawn from `docs/design/moy_island_characters/pixel/` (`pixel_rig.py`): `build_assets.py` copies each `close` (32 px), `wide` (16 px) and `far` (8 px) sheet byte for byte into `layers/` and puts `sheets.json` (rows, frames, anchors, holds) into the bundle under `chars`. No shot keeps its own character drawing; a missing pose is a new library row.
   - `index.html` picks a frame by row name and time (`charFrameAt`, `charBeat` for a run of rows, holding each frame its `hold` ticks at 12 fps) and `drawChar` places the size's neutral anchor on the ground line, so a row's built-in lifts, leans and squash keep their offsets and grounded feet stand on the line. The library draws a character facing right; `flip` turns it left. Cut-ins scale a sheet by a whole number.
   - Size use: `close` for wide and close shots, `wide` for a character distant in frame (Zip crossing the island in Shot 01), `far` for a map or horizon dot (Shot 16's marker).
   - Shot 01: Moy carries the cartridge on its head, hops, walks it to the cabinet's flank and slots it (`carry`, `carry_hop`, `carry_walk`, `slot`, then the detached `cart` row in the slot), glances at Zip after the skid (`glance`) and sleeps at night (`sleep`); Zip crosses the island at 16 px, runs behind Castle Hill, and comes up the steps, skids and bounces on the terrace at 32 px (`run`, `hop`, `skid`, `hyped`), with the hill hiding the switch and sneaker smoke from `layers/props_sheet.png`.
5. **Pack offline browser bundle (`layers_bundle.js`), standalone viewer (`shotA_standalone.html`), and verified screenshots:**
   - Over HTTP, `index.html` decodes raw PNG index bytes directly from `layers/*.png` via `DecompressionStream('deflate')` (avoiding browser sRGB/gamma drift). Over `file://`, it decodes the same PNG bytes from `layers_bundle.js`; `shotA_standalone.html` inlines `layers_bundle.js` directly into `index.html`.
   - WebGL2 renders the indexed framebuffer through a 64×1 `NEAREST` `MOY64_RGB` palette texture, guaranteeing zero colours outside `MOY64` reach the screen.
   - `build_assets.py` also renders `screenshot_desk.png` (`1020×600`) and `screenshot_tdeck.png` (`320×240`) directly from the indexed layers using the exact same `MOY64` compositing rules.

---

## Effects Table: Console Implementation & Hardware Cost

Every visual effect in `index.html` maps directly to integer indexed operations on the console's rendering architecture (`docs/moy_cart_api.md`, `device/device_canvas.py`, `docs/perf/levers.md`, and measured board baselines in `docs/perf/ledger.md`). Estimates below assume an indexed working canvas (`320×240` = `76,800 px` on ESP32-S3; `340×200` = `68,000 px` on ESP32-P4 upscaled 3× by `moy_ppa`).

| Effect | How it is done | What the console needs | Est. cost: ESP32-S3 (`320×240`) | Est. cost: ESP32-P4 (`1024×600` via `340×200` 3×) |
|---|---|---|---|---|
| **9 layers across 6 depth planes** | Back-to-front indexed layer blits shifted by `round(sway * factor)` | **Existing:** `make_layer` / `draw_layer` (opaque sky/sea) + `image()` / `spr()` (transparent midground/foreground). Layers sharing a depth plane (e.g. Castle Hill + Machine + Moy) collapse cleanly into one cached band on S3. | `~3.5–5.5 ms` (opaque sky+sea GDMA copy + 3–4 sparse transparent blits; collapse static layers on S3 to stay under `_MAX_LENT_BAKES = 4`) | `~1.8–2.8 ms` (68 KB fits L2 cache; `moy_ppa` 3× upscale + DSI composite overlaps loop) |
| **Material colour ramps + baked sun light maps** | Each pixel resolves `ramp[tod][base_idx][light_level]` (64×5 byte table, 320 B in SRAM) | **New C verb** (`blit_lit` in `native/moy_gfx/`): reads `(index, light)` pair and emits `PAL565[ramp[idx][lv]]` — OR **Existing** zero-cost path: pre-bake static lit layers once per Time-of-Day change with `pal()` and draw normally. | Pre-baked per ToD: `0 ms/frame` (`~2 ms` one-time rebake). Live per-pixel `blit_lit`: `~2.0–3.0 ms` across solid layers | Pre-baked per ToD: `0 ms/frame`. Live `blit_lit`: `~0.9–1.4 ms` |
| **Hub Time of Day (Morning / Day / Evening / Night)** | Swap active 64-byte sky LUT and 320-byte ramp table; zero extra bitmaps | **Existing:** `pal(c0, c1, 1)` (screen palette) for sky/sprites + one-shot rebake of cached RGB565 scroll layers on transition | `~0.01 ms` (`pal()` LUT update; `~2–4 ms` single-frame rebake if transitioning smoothly) | `~0.01 ms` (same; `~1–2 ms` single-frame rebake) |
| **4×4 Bayer dither god rays & soft light falloff** | Screen-anchored 4×4 threshold matrix (`bayer4[y&3][x&3]`) stepping pixels up one ramp index | **Existing** for flat dithered rays: `fillp(pattern)` + `tri()`/`rect()`. **New C verb** (`shade_tri` / `tint_rect` with 64-byte LUT + 4×4 mask) for additive ramp-step rays over sky without solid fill. | `~0.6–1.2 ms` (upper sky only, `~26,000 px`, integer LUT + mask) | `~0.3–0.6 ms` |
| **Local point lights (CRT screen, 5 gems, deck A button, Night windows)** | Bounding-box integer distance + 4×4 Bayer mask → 64-byte tint LUT (`TINT_CYAN`, `TINT_RED`, etc.) | **New C verb** (`light_halo(x, y, r, lut64)` operating on a small indexed region before 565 flush) — OR **Existing** fallback: 2-frame pre-baked `spr()` dithered glow overlays for pulsing halos. | `~0.3–0.7 ms` (compact local rects around the `48×36` CRT, 5 arch gems & deck A button) | `~0.15–0.3 ms` |
| **Colour cycling (water shimmer, sun corona, gems, A button glint, marquee bulbs)** | Rotate 3–4 palette entries in a 64-byte LUT every 4–8 frames | **Existing:** `pal(c0, c1)` before drawing indexed sprites/tilemaps (sea shimmer strip as indexed `Image`, gems & A button as indexed sprites) | `~0.05 ms` (`pal()` remap costs zero extra bytes per pixel; pal-state variant cache reuses the 4 phase bakes) | `~0.02 ms` |
| **Live *Moy's Jump* on the Game Machine screen** | Run actual Level 2/6 tilemap (`48×36`, 6×4.5 tiles) with `map()` + `spr()` clipped to CRT rect | **Existing:** `clip(sx, sy, 48, 36)` + `map()` + `spr()` + `print()` | `~0.3–0.5 ms` (`1,728 px` — 1/44th of screen) | `~0.1–0.2 ms` |
| **Character animation & ambient motion (Moy, Zip route & smoke, birds, clouds, grass, sound rings, particles)** | ~30 small `spr()` calls + 3 pixel-arc `circb()`/`pix()` sound rings | **Existing:** `spr()` (auto-coalesced into native C batch) + `pix()`/`rect()` | `~0.3–0.6 ms` | `~0.15–0.3 ms` |
| **Total estimated frame render budget** | All effects active simultaneously (including live *Moy's Jump*) | Existing verbs cover ~80% today; adding 1 small C kernel (`blit_lit` / `tint_region`) unlocks live dynamic lights & ramp rays | **`~6.0–9.5 ms` render** (hits **30–45+ fps** alongside SPI DMA bounce flush) | **`~3.0–5.0 ms` render** (locks **60 fps** with headroom after `moy_ppa` 3× scale) |

---

## Files in This Folder

- `index.html` — live WebGL2 indexed scene viewer with all toggles and exploded 3D layer inspector.
- `shotA_standalone.html` — self-contained single-file viewer (`layers_bundle.js` inlined directly into `index.html`).
- `build_assets.py` — reproducible generator that builds all indexed MOY64 PNGs, baked light maps, MOY64 material ramps, real *Moy's Jump* level extracts, `layers_bundle.js`, `shotA_standalone.html`, and both screenshots.
- `layers_bundle.js` — offline fallback bundle (same PNGs + ramp tables + *Moy's Jump* Level 2 & 6 data + the console's boot animation and its chime) so `index.html` works identically over `file://`.
- `layers/` — 8-bit indexed PNG assets (`build_assets.py` writes Shot 01's and the character sheets, `shots_builder.py` the `s02_`…`s16_` shot layers); Shot 01 uses:
  - `01_sky.png`, `02_sun.png`, `03_distant_sea.png`
  - `04_far_island.png` + `04_far_island_light.png`
  - `05_near_island.png` + `05_near_island_light.png`
  - `06_castle_hill.png` + `06_castle_hill_light.png`
  - `07_game_machine.png` + `07_game_machine_light.png`
  - `char_<name>_<size>.png` — the pixel library's sheets for the seven characters at `close`, `wide` and `far`, copied by `build_assets.py`
  - `09_foreground.png` + `09_foreground_light.png`
  - `moys_jump_tiles.png`, `props_sheet.png`
- `screenshot_desk.png` — `1020×600` (exact 3× integer of `340×200`), verified 0 pixels outside `MOY64`.
- `screenshot_tdeck.png` — `320×240` (1× native), verified 0 pixels outside `MOY64`.
- `review_pass1.md` (archived, `docs/history/moy_island_reviews_2026-12/look_review_pass1.md`) — independent composition and story art review for Pass 1.
- `review_sheets.py` — renders the review sheets of the whole film (see [Reviewing the Film](#reviewing-the-film)).

---

## Pass 1 (Composition, Story & Parallax Fixes)

Summary of findings from `docs/history/moy_island_reviews_2026-12/look_review_pass1.md` and owner notes addressed in Pass 1:

- **Depth-plane parallax sway (owner):** Kept gentle camera sway and grouped layers into 6 real depth planes (`06_castle_hill`, `07_game_machine`, and `08_moy` share `(0.88, 0.34)`; `01_sky` and `02_sun` share `(0.05, 0.03)`), eliminating sliding between walls, hill, machine, stool, and Moy.
- **Hub Time of Day policy (owner, 2026-12-03):** Recorded the story-vs-hub lighting decision above and switched the viewer selector to `Morning`, `Day`, `Evening`, `Night` (with sleeping Moy + `z Z` and lit castle/gatehouse/theatre windows at night).
- **Finding 1 (Moy focal priority & pose):** Moved Moy forward onto bright sunlit grass (`y=171..201`), gave Moy the cold-open polishing cloth pose glancing right toward the Big Red Button, and separated the wooden step-stool cleanly from the lower cartridge slot.
- **Finding 2 (Brick Valley bridge & zone identity):** Anchored the bridge onto a stone abutment meeting Castle Hill's carved steps, pierced the gatehouse tower with an open archway carrying a visible cobbled road to Foley Theatre and Maze Meadow, and replaced the stray water brick/coins with stepped terracotta-brick terraces and 5×5 coins on land.
- **Finding 3 (Foley Theatre silhouette):** Replaced the barn with Boom's emerald-green Art-Deco theatre featuring giant crowning headphones + sound-bar crest, a glowing chasing-bulb marquee, crimson-and-gold stage curtains over a lit doorway, framed show posters, and a side stage door inside `x <= 349`, connected directly to the gatehouse road.
- **Finding 4 (Paint Peak):** Replaced the geometric grey triangle with a soft coastal foothill, replaced the snowy cap and sandstone strata with glossy scalloped dripping paint sheets (led by Doodle yellow, magenta, and cyan), and perched a tilted paint bucket pouring yellow paint at the summit.
- **Finding 5 (Chord Cove):** Widened the bay into a continuous sandy crescent cove, clipped and tapered both S-curving 5-line musical staves strictly inside the water mask, removed the noisy 1 px treble clef, and drew bold 2 px notes strictly over bright turquoise water.
- **Finding 6 (Maze Meadow):** Rebuilt the maze as a finger-traceable winding path with bold vertical wall legs, L-turns, and interlocking code-block notches, and moved the arched entrance (with Grim's obsidian keystone) to the front rim opening onto trails to Brick Valley and Paint Peak.
- **Finding 7 (3/4 Game Machine & grounded pipes):** Added a shadowed 3/4 left stone flank, angled control deck, and grounded all left brass pipes cleanly into the flank or terrace floor collars with zero floating caps or orphaned stubs.
- **Finding 8 (Five guardian gems):** Mapped the five arch gems 1-to-1 onto Doodle (yellow), Chill (blue), Boom (green), Zip (red), and Grim (gleaming obsidian-black in a silver bezel).
- **Finding 9 (Big Red Button):** Shifted the dome to true saturated red (`8`/`36`, zero pink), warmed Brick Valley masonry to terracotta (`4`/`36`/`56`), routed the right conduit below the collar, and grounded the 3/4 stone pedestal to the terrace grass.
- **Finding 10 (Castle Hill walls & exit route):** Connected the watchtower, back curtain wall, and perspective front courtyard parapet into one continuous wall on `06_castle_hill.png`, replaced the rectangular shadow with organic contour-following shadows, and carved cobbled stone steps down the right slope to the bridge landing.
- **Finding 11 (Southern coastline & cove mouth):** Closed the unfilled transparent triangle on `05_near_island.png` with one unified headland and crescent beach down to `y=239`, and replaced the straight horizontal cove cutoff with a curved Bayer-dithered bay mouth.
- **Finding 12 (Scale ladder & cliff grass):** Halved Brick Valley bricks to `4×2` midground scale, tightened Foley Theatre to ~42 px tall, shrunk coins to `5×5 px`, and moved all cliff-rim grass tufts safely onto `06_castle_hill.png` back from the cliff lip.
- **Finding 13 (Safe box & sunburst balance):** Composed every landmark inside `x=38..348, y=26..214` (unclipped watchtower arrow-slit, top pipe cap `y=27`, Paint Peak summit `x=308, y=38`, Foley Theatre `x <= 349`), trimmed machine width to open the sea channel, and shifted/softened the rising sun (`x=208`) into open water clear of the Red Button.

---

## Pass 2 (Shot 01)

Reworked the style reference into the cold open's **Shot 01** per owner notes (2026-12-03), preserving the pixel art treatment, `MOY64` palette, shared Desk/T-Deck framing, six depth planes, time-of-day ramps, and grassy Castle Hill terrace:

- **Scale & five separated zones:** Compacted the Game Machine (`53×94 px` front body with a live `48×36` *Moy's Jump* CRT) and trimmed the Castle Hill headland back to `x<=172` with the sun centred over the open sea channel (`x=168`). That opened ~200 px across the bay so **Brick Valley**, **Chord Cove**, **Maze Meadow**, **Paint Peak**, and **Foley Theatre** read as five distinct places (~40 px of open green meadow separating Brick Valley from Foley Theatre, a wide unobstructed crescent Chord Cove north of the bridge, and a wooded saddle below Paint Peak) while preserving §1's exact canonical X/Y island geography shared with Shots 07 and 16 of `docs/design/moy_island_coldopen_animatic/`.
- **Round 4 story staging on the grassy terrace:** Removed the cut standalone Big Red Button pedestal and right conduit, highlighted the control deck's own chunky crimson **A button** beside a dark-ball joystick, centred the seat (now the two-seat bench) directly in front of the machine, ordered the five crown gems canonically left-to-right (**R-B-Y-G-K**: Zip, Chill, Doodle, Boom, Grim), and positioned Moy on the sunny grass right of the cabinet polishing its flank with the white-and-lavender checkered cloth.
- **Zip's island-route entrance:** Replaced the old foreground left-right-left dash with Zip running across the island — weaving through Maze Meadow, racing down the cove-rim trail into Brick Valley and through the gatehouse arch, crossing the terracotta bridge, running behind Castle Hill (the bridge passes behind `06_castle_hill.png`, whose stepped shoulder wipes Zip off the deck), and a beat later coming up the steps head first to leap onto the lawn and brake-skid beside Moy with sneaker smoke puffs (`props_sheet.png`), split cleanly across the Island (`0.52`) and Castle Hill (`0.88`) depth planes for crisp 1× console readability and zero parallax slide.
- **Single-design two-size Zip staging (owner, 2026-12-03):** One character in exactly two sizes, with Castle Hill concealing the size switch and no intermediate sizes; a fading line of white speed dashes trails the small runner so it reads over the busy island. The sizes are the pixel library's (owner, 2026-12-04): the 16 px `wide` sheet on the island, the 32 px `close` sheet on the terrace.
- **The cartridge (owner, 2026-12-05):** Moy carries a cartridge on its head (the library's `carry` rows, a part of the body's drawing that moves only with the body) and slots it into the machine's flank with a push of its body (`slot`); the seated cartridge is the detached `cart` row, clipped at the flank (`S01_FLANK_X`). The checkered cloth and the polishing it replaced are gone from the film and the library.
- **Atmospheric depth grade (owner, 2026-12-04: "mute all colours a bit", then "between the original strong colours and the mute"):** Remaps each depth plane, halfway between the original ramps and the full mute, to calmer `MOY64` entries across all four time-of-day steps in `build_assets.py` and `index.html` (`planeRamps`, `skyTod`, `seaTod`, `rayTod`) — far planes (sky, rays, distant sea, Paint Peak) most muted, lighter and cooler; mid planes (five zones, Castle Hill foliage/terrace grass, machine shell) stepped down moderately; focus (Moy, cloth, Zip, CRT screen, five crown gems, deck A button) kept at full saturation. The power-out grade of Shots 06–16 is a cool slate-lavender that keeps each zone's hue.

---

## Refinement (owner's notes, 2026-12-04)

Shots 01–16 follow the owner's notes of 2026-12-04 (`docs/design/moy_island_coldopen_script_2026-12.md`, "Owner's notes on the built shots"), worked shot by shot in `refine_brief_2026-12-04.md`: no Moy has arms, every character is drawn from the pixel library (`docs/design/moy_island_characters/`) and the close-ups are whole-number upscales of its sheets, and Shots 08–12 are built to Shot 01's richness. Shots 01–04 are the 2026-12-05 opening (the script's Decision 18): a cartridge, the console's boot animation, the game seen from inside the console on the glass, played with the joystick, and a stall that is a video buffering.

---

## Shot 02 (Inside Machine CRT Looking Out: the Game on the Glass, Then It Buffers — `7.25–11.75 s`)

| Desk framing (`340×200` at 3× → `1020×600`) | T-Deck framing (`320×240` at 1× native) |
|---|---|
| ![Shot 02 Desk](screenshot_shot02_desk.png) | ![Shot 02 T-Deck](screenshot_shot02_tdeck.png) |

Shots 02–05 are one view with no cut between them, the inside-screen POV (`BG-CRT-INSIDE`, `renderInsideCRTFrame`), selectable via the Shot picker (`#shot02`…`#shot05`). It looks out through the dark rounded inner CRT housing (`s03_crt_bezel.png` with corner mounting bolts and power LED) onto the muted sunrise sky (`01_sky.png`), distant sea (`03_distant_sea.png`), and exterior Castle Hill parapet (`s03_crt_backdrop.png`). The view from inside swaps the sides (the script's Decision 11): the character layer is drawn in the terrace's order and flipped about the glass centre. The bottom of the view is the machine's control deck in its own material and trim, a single piece (`drawInsideDeck`: its far edge, the tan deck top, the sunlit bevel and the stone lip blocks with their grout, in the terrace medium's palette indices), carrying at the lower left the unlabelled A button (`drawCRTLipButton`: the terrace machine's cap and ring copied pixel for pixel at ×3 as `BTN_ART`, outlined in black) and at the lower right the joystick (`drawInsideJoystick`: a round base plate on the deck top, a stick rising to a navy ball with a white highlight, a black outline and a 1 px light rim; `stickTilt` leans it). The characters, the library's 32 px sheets nearest-neighbour ×3, stand on a hidden floor behind the deck (`INSIDE_FLOOR_Y`), so its far edge (`INSIDE_DECK_Y`) crosses them at the chest below the mouth and hides their lower bodies and feet: Zip at the left beside the A button (`INSIDE_ZIP_X`), Moy at the right beside the joystick (`INSIDE_MOY_X`), where they stay from the frame they hop up to the cut outside. The A button's ring stands on the deck's edge with its cap level with Zip's shoulder, and a press sinks the cap into its ring by however deep the presser's contact corner lands. The whole picture sits under the screen glass (`drawScreenGlass`, drawn under the bezel): a 1 px scanline every third row, a shade that dithers in toward the rounded corners and deepens there, and a soft diagonal glare streak with a thin second one across the upper right, each a `MOY64` palette map built by `build_assets.py` (`tints.glassLine`, `glassShade`, `glassGlare`); the terrace shots and Shot 01's close view carry none of it.

The game is drawn on the inside of the glass, in front of the faces (`drawGlassGame`): `MoysJumpSim` plays *Moy's Jump* with the cart's own 8×8 tiles and jump on a course laid out for the film (two gaps, a brick step to jump onto, four coins), stepped deterministically from a tick so any frame renders alone, and `GLASS_VIEW` draws only its sprites, with no sky: one row of grass and brick tiles, the coins and the little Moy, at ×2 (`GLASS_SC`), mirrored, each with a 1 px black rim (`blitGame`'s `sprites`). The strip's bottom sits on `GLASS_YB`, just above the characters' heads, and the little Moy runs right to left above the big Moy's head, so nothing of the game crosses a face. Two layouts were mocked (×2 with the cart's jump; ×3 with the jump halved to fit the glass) and ×2 was kept: the real jump, more of the course in view, and room for the ring clear of the strip and the little Moy.

Shot 02 plays the `4.5 s` beat: both hop up behind the deck, each on its own side (the `hop` row rising from below the deck's edge); Moy plays with the joystick (`play`, eyes up; `nudge`: a lean away, then its body driven back into the stick for two contact frames, the stick tilted `STICK_TILT` and springing back past upright), the contacts on frames 8, 17, 27 and 35 (`S02_NUDGES`), and the little Moy jumps on each, `GAME_LEAD` ticks early so it is in the air on the contact frame; Zip watches with a grin (`watch`) and bounces a frame behind (`watch_hop`); nobody touches the A button. The sprites drop to 2 px blocks (frame 28), repeat a frame (31–32), drop to 4 px blocks (33) and freeze in the middle of the fourth jump (38); the buffering ring (`drawSpinner`: a dark see-through disc carrying eight dots, the head white, its tail fading) appears three frames later in the middle of the glass (`RING_X`, `RING_Y`) and turns one dot a frame; Zip's grin goes (`watch_huh`), Moy stares (`curious`) and nudges the stick again to no effect (`nudge_hm`, frame 45), and the two turn to each other (`wary`, `impatient`). The blocks are never a blend (`gamePicture`): each `k×k` block, counted up from the strip's bottom, takes the commonest colour in it, a line colour counting half, and is left out where the sky fills most of it. The stall is one timeline from the freeze to Shot 05 (`stallAt`): the ring's head, the block size and the game tick for any frame.

---

## Shot 03 (the Same View: Waiting on the Ring, the First Fake-Out — `11.75–14.00 s`)

| Desk framing (`340×200` at 3× → `1020×600`) | T-Deck framing (`320×240` at 1× native) |
|---|---|
| ![Shot 03 Desk](screenshot_shot03_desk.png) | ![Shot 03 T-Deck](screenshot_shot03_tdeck.png) |

Plays the `2.25 s` beat in Shot 02's view: the two still turned to each other (frames 0–1), then looking up at the ring with flat mouths (`wait_up`); at frame 9 (`S03_FAKE`) the game snaps sharp with no ring, the next frame steps the little Moy once, onto the coin hanging just ahead of it (the sim places that coin from where the freeze leaves the little Moy), and three frames on the blocks and the ring are back; a frame behind the picture both stretch up (Zip's `watch` grin, Moy's hopeful `hope_up`, no smile; frames 10–13), sag (`sad`, 14–19), and Zip starts to hop at `2 Hz` (the `impatient` row).

---

## Shot 04 (the Same View: the Second Fake-Out, Impatient Zip, the Ring Stops — `14.00–17.00 s`)

| Desk framing (`340×200` at 3× → `1020×600`) | T-Deck framing (`320×240` at 1× native) |
|---|---|
| ![Shot 04 Desk](screenshot_shot04_desk.png) | ![Shot 04 T-Deck](screenshot_shot04_tdeck.png) |

Plays the `3.0 s` beat in the same view. Moy is drawn over Zip; Zip faces Moy until it turns to the button, across a gap its press lunge closes, and once it turns its headband ties stand short and perked up (the `lock_on`, `press` and `feral_press` rows' `perk` and `flick` ties), clear of Moy's body. Zip hops at `2 Hz`; at frame 4 (`S04_FAKE`) the ring vanishes and the game is sharp again (three frames), the little Moy further on, and both stretch up (Zip's `watch`, Moy's `hope_up`, four frames) and sag (`sad`, five) as the blocks and the ring come back; Zip hops again, then whole-body faster and faster (`4 → 6 Hz` from frame 19, `S04_LATE`, the `impatient` row's faces escalating) to a sliding sweat drop (`drawSweatDrop`: the rig's drop, white with a blue shade, never a block) and sweatband steam in round white puffs while Moy worries; from frame 21 (`S04_SLOW`) the ring's head slows and stutters (`SLOW_STEPS`), and at frame 30 (`S04_LOSS`) it stops, every dot dim, and the game drops to 8 px blocks; Zip hits a wild eye twitch (the `twitch` row: wide, squint, crossed) and turns to lock its eyes down onto the A button beside it (`lock_on`), which nobody has touched, and Moy starts and glances at it (`track`).

---

## Shot 05 (the Same View: Button Mash & Overload — `17.00–20.00 s`)

| Desk framing (`340×200` at 3× → `1020×600`) | T-Deck framing (`320×240` at 1× native) |
|---|---|
| ![Shot 05 Desk](screenshot_shot05_desk.png) | ![Shot 05 T-Deck](screenshot_shot05_tdeck.png) |

Reuses `BG-CRT-INSIDE` (`s03_crt_backdrop.png`, `s03_crt_bezel.png`, muted `01_sky.png` and `03_distant_sea.png`) and `props_sheet.png` billowing steam, selectable via `#shot05`. Moy and Zip are the library's 32 px sheets nearest-neighbour ×3 where they have stood since Shot 02: Zip left, Moy right, both behind the deck with room between them, the unlabelled crimson **A button** on the deck at the left with a gap to Zip, the joystick on the deck at the right; Stage 3's slams wobble the stick. The shot is a list of 36 frames (`S05_FRAMES`, then the `feral_press` row looping), each a frame of Zip's `press` or `feral_press` row; a press is ready, rear back, strike, contact and rebound, and a contact frame (one that carries a `contact`) is the only frame the cap is down: sunk to where Zip's front corner lands, flashing pink, with an impact star on it, the game on the glass torn (the little Moy's band and the ground strip shoved apart sideways on that frame) and the ring's dots flashing white, and on Stages 2 and 3 a `1` / `2 px` screen nudge; the frame Zip lifts off, the cap springs a pixel past rest. Moy flinches a frame after each contact. Stage 1 and 2 presses each knock a dot off the stopped ring, which flies out to its side and falls (`s05Knocks`, `S05_KNOCK_ORDER`: eight dots down to two). Frame 0 carries on Shot 04's last faces (Zip's `lock_on`, Moy's `track` going on for three frames), and Moy then waits wary through Stage 1 (`wary`, its one blink on frames 7–9), never smiling. Plays the `3.0 s` three-stage escalation: two deliberate taps with a squint at the ring between them (frames 0–11), four brisk rear-contact-rebound slams (12–22) with a wet brass burp on the third (frame 19) turning the ring's dots green with steam rising from behind the deck between the two and popping Moy's eyes, then the `feral_press` row's rear and contact alternating (23–35) with speed ticks, red-hot flashing bezel rim, glitch snow over the flickering ring, and yellow/white sparks off the cap beside Moy's terror without arms: the `terror` row, a pop of terror flinching away the frame after each slam and a shiver between, its sweatdrop sliding down its head, while sweat drops fly off Zip's band.

---

## Shot 06 (Hard Cut Outside: The Beat & Staggered Burst — `20.00–24.25 s`)

| Desk framing (`340×200` at 3× → `1020×600`) | T-Deck framing (`320×240` at 1× native) |
|---|---|
| ![Shot 06 Desk](screenshot_shot06_desk.png) | ![Shot 06 T-Deck](screenshot_shot06_tdeck.png) |

The terrace medium (`BG-TERRACE-MED`: `s02_far_bay.png`, `s02_terrace_hill.png`, `s02_game_machine.png` from `shots_builder.py`, with Shot 01's `01_sky.png`, `03_distant_sea.png`, `props_sheet.png` and depth ramps; also Shots 13, 14 and 15, and at ×3 the close view of Shot 01's boot animation), with the terrace's steps at the lawn's right end (`shots_builder.py`'s `STEP_*` and `_paint_terrace_steps`: a flight of worn slab treads going down to the right off the lawn, drawn as part of the hill: lit tops with a bright worn nosing, each riser in shadow, the nosings leaning as the flight is seen a little from its foot, a course of rough retaining stones under the overhanging turf on the hill side, the flight's built-up cheek on the cliff side, a worn post at its head, two flags in the lawn leading to it, moss and grass in the lower joints, a shrub and tall grass on the brow so the hill's line against the sea stays uneven; `index.html` mirrors the numbers (`stepAt`, `stepDrop`) for Moy's hops, Zip's run down them and the blueprint), framed `14 px` higher so the crown and launching gem arcs clear both Desk and T-Deck viewports, selectable via `#shot06`. The fake-out beat (`0–1.25 s`) is the ×1 frame cropped around the bench, both Moys and the A button and doubled (`CUT_INS` in `index.html`: every cut-in renders the shot at ×1 and doubles one quarter of it, around the same world point in both framings), back to ×1 on the flash. Adds the shared slate-lavender `powerOut` `MOY64` ramp table (reused across Shots 06–16 while keeping focus characters exempt at full saturation); Moy and Zip are the library's 32 px sheets, Moy drawn over Zip and seated clear of Zip's ties (perked up short while Zip is tense, presses and recoils, drooping in the relief). Plays the `4.25 s` beat: dead-still freeze (the screen's flicker held too, `crtFrozen`; the stalled screen shows the whole frozen game at its coarsest, sky and all (`TERRACE_VIEW`), and the ring's last two dots flickering on their dark disc) with Moy on the left half of the two-seat bench and Zip on its right half frozen wide-eyed leaning toward A (the `tense` row), red-hot pipes, `0.50 s` fake-out steam pffft and falling loose bolt, a frame later Zip's relief (the `relief` row: an exhale and a sag held four frames), Zip's press on A (`press` row: rear back `1.00 s`, strike, the contact frame `1.17 s` with the cap sunk and an impact star) with overpressure machine bulge, `2`-frame pure-`MOY64` white-gold flash, then staggered power-out burst — all five R-B-Y-G-K diamond gems popping L→R out of hollow sockets first, bright-red Zip recoiling on the bench away from A (`recoil`); then Moy tumbling off the seat's front and rolling along the grass under Zip's spot (the `tumble` row's roll in quarter turns drawn on the pixel grid, a squash landing with a dust puff) and sitting there dazed while Zip shivers watching it (`shiver_watch`); then Zip hopping down off the bench's right end along an arc (`hop_down`: crouch, spring, tuck, land, settle), turning to Moy for the stare and the gulp (`gulp`), leaning away in panic (`panic_lean`) and streaking off right in sneaker smoke with a panicked face (`run_panic`), out of frame on the shot's last frame.

---

## Shot 07 (Wide Bay Panorama: Five Gem Trails — `24.25–25.25 s`)

| Desk framing (`340×200` at 3× → `1020×600`) | T-Deck framing (`320×240` at 1× native) |
|---|---|
| ![Shot 07 Desk](screenshot_shot07_desk.png) | ![Shot 07 T-Deck](screenshot_shot07_tdeck.png) |

Zero new art layers: reuses Shot 01's `BG-ISLAND-WIDE` (`01_sky.png`, `03_distant_sea.png`, `04_far_island.png`, `05_near_island.png`, `06_castle_hill.png`, `07_game_machine.png`, `09_foreground.png`, and `props_sheet.png`) verbatim under the shared `powerOut` `MOY64` ramp (sunrise rays and sun disk off, unlit CRT, five hollow dark crown sockets, full-saturation library 16 px Moy (`dazed_sit`) sitting dazed on the grass in front of the bench), selectable via `#shot07`. Plays the `1.0 s` wide split beat: five bright colour-coded diamond gems with tapered pixel comet trails (Red → Brick Valley, Blue → Chord Cove, Yellow → the paint puddle at Paint Peak's foot, Green → Foley Theatre, Obsidian-in-silver-bezel → Maze Meadow) fanning from the empty Castle Hill crown straight toward each zone's §1 canonical landmark, already well out over the bay at frame 0 (Shot 06 flew them out of its frame), nothing near the crown, and still in flight at the cut (each gem from about `0.34` to `0.76` of its path, none landing; each trail reaches back at most `0.24` of the path and never nearer the crown than `0.28` of it); Zip (the library's 16 px `run_panic`, the size Moy sits at in this wide, as in Shot 01's and Shot 13's wides) panics down the steps onto the bridge. The camera drifts `6 px` right over the shot after the fanning trails, each Shot 01 layer at its own parallax rate (sky `0.05` to foreground `1.0`), with Moy and the crown riding the machine's plane.

---

## Shot 08 (Brick Valley: Zip Overshoot, Spaghetti Brick Curl & Guilty Stare — `25.25–28.25 s`)

| Desk framing (`340×200` at 3× → `1020×600`) | T-Deck framing (`320×240` at 1× native) |
|---|---|
| ![Shot 08 Desk](screenshot_shot08_desk.png) | ![Shot 08 T-Deck](screenshot_shot08_tdeck.png) |

Brick Valley medium vignette (`BG-VALLEY`, selectable via `#shot08`) under the cool-overcast `powerOut` `MOY64` ramp while keeping bright-red Zip exempt at full saturation. Adds `s08_brick_valley.png` (Shot 01's terracotta gatehouse with its slate pyramid roof and open dark arch, stepped brick terraces, the far bridge, Castle Hill and Paint Peak, and a grass verge) with the library's 32 px Zip and `props_sheet.png` sneaker smoke. Plays the full `3.0 s` Round 4 gag: Zip, still panicked from Shot 06 (`run_panic`), overshoots right along the brick road and off-frame (`0.00–0.25 s`), leaving an empty still intact brick road beat (`0.25–0.50 s`), skids back R→L along the road in smoke and slides down onto the grass shoulder (`0.50–0.75 s`), looks up warily as the red gem streaks down (`wary_up`, `0.70–1.00 s`), flinches on impact (`2 px` shake) as the straight terracotta road peels up L→R into one continuous springy coiled ribbon with the red gem glowing inside the left coil, and holds a `1.67 s` guilty stare (the `guilty` row's wide eyes and two glances, then the `guilty_dart` row looping: eyes darting between the coils and the lens, a sweatdrop sliding) with a curling sneaker wisp. `s08_valley_far.png` holds the far and mid planes (channel, hills, stepped terraces) split from the ground plane `s08_brick_valley.png`, so the camera can creep `8 px` toward Zip while the curl settles, the far planes at `0.4` of the ground's travel and the sky at `0.1`; from `1.75 s`, as the creep ends, the rest of the stare is the ×1 frame cropped around both Zip (right) and the coiled red gem (left), and doubled (`CUT_INS` in `index.html`).

---

## Shot 09 (Chord Cove: Chill Unbothered, Tide Pull-Out & Backwards Fish — `28.25–30.75 s`)

| Desk framing (`340×200` at 3× → `1020×600`) | T-Deck framing (`320×240` at 1× native) |
|---|---|
| ![Shot 09 Desk](screenshot_shot09_desk.png) | ![Shot 09 T-Deck](screenshot_shot09_tdeck.png) |

Chord Cove medium vignette (`BG-COVE`, selectable via `#shot09`) under the cool-overcast `powerOut` `MOY64` sky/rock ramp with full-saturation Chill (`MOY64` `12/1/21/27/0` matching `docs/design/moy_island_characters/chill.png`), `2×`-sized reef fish, and blue gem. Adds `s09_cove_bg.png` (far cove headlands and weathered sandstone cove rock) and `s09_fish.png` (calm and surprised `2×` fish slots); Chill is the library's 32 px sheet, sitting on its rock. Plays the `2.5 s` Round 4 beat: `0.5 s` intact high-tide pre-roll with forwards R→L waves, five-line musical staff notes, and calm nose-first fish; incoming blue gem splashing into the open water bottom-right (`0.50 s`, `2 px` shake; a white spout, droplets and two ripple rings) pulling the tide visibly out to bare warm golden sand, wet-sand rim, starfish, and fan seashell while notes jerk and reverse L→R and the `2×` fish drifts tail-first backwards with a wide-eyed surprised face past unfazed Chill, who taps a foot, flashes a shades glint, taps again, gives a cool nod and settles into its lounge. During the tide's pull-out, a `6 px` rightward drift: the water, beach, rock and Chill the full amount, the far headlands `0.4`, the sky `0.1`.

---

## Shot 10 (Paint Peak: Plughole Swirl-Drain, Grey Fury & Lens Splat — `30.75–34.25 s`)

| Desk framing (`340×200` at 3× → `1020×600`) | T-Deck framing (`320×240` at 1× native) |
|---|---|
| ![Shot 10 Desk](screenshot_shot10_desk.png) | ![Shot 10 T-Deck](screenshot_shot10_tdeck.png) |

Paint Peak vignette (`BG-PEAK`, selectable via `#shot10`) under the power-out overcast sky from its first frame (`s10_peak_color.png` leaves its sky transparent for it), moving from full vivid colour through a live monochrome `MOY64` swirl-drain into a hard whole-number ×2 cut on the high-contrast monochrome reaction where only the yellow gem stays warm. Adds one Paint Peak drawing (`s10_peak_color.png`: scalloped drips, bucket, splashed saddle trees, and a painter's-palette puddle with a wobbly wet edge in a darker shade of its paints, no black rim) that drains live through the power-out mono table, Doodle is the library's 32 px sheet (brush on its back): its colour rows on the peak, its drained `grey_*` rows at ×2 in the reaction. Plays the `3.5 s` Round 4 beat: cheerful Messy Joy Doodle admiring colourful Paint Peak, yellow gem landing in the right paint puddle (`0.65 s`, `2 px` shake) as a spinning whirlpool plughole pulling rainbow paint ribbons off the mountain and Doodle into monochrome, the ×2 cut onto Drained Grey Doodle looking down at its grey self, puzzled (`grey_check`), a horror gasp that pops its beret up off its head (`grey_gasp`), furious glare down-right at the lone yellow gem, huffing (`grey_glare`'s two frames; saving camera eye contact for Moy in Shot 15), and an angry body spin through edge-on frames (`grey_spin`, whose edge-on and back frames keep the brush off the body's side) whose back-mounted brush lets go of a blob of paint as the whip comes round (`2.28 s`); the blob, five frames in the air at 12 fps, grows on its way to the lens and lands as a big spiky dark-grey splat with two running drips on the upper-right lens that sticks `0.4 s` and squeaks off to the right, clear of the gem, dragging a smear. Doodle's own colour drains off its flank, clear of its face.

---

## Shot 11 (Foley Theatre: Blackout Silence, Boom Bellow & Cloud Plop — `34.25–37.50 s`)

| Desk framing (`340×200` at 3× → `1020×600`) | T-Deck framing (`320×240` at 1× native) |
|---|---|
| ![Shot 11 Desk](screenshot_shot11_desk.png) | ![Shot 11 T-Deck](screenshot_shot11_tdeck.png) |

Foley Theatre medium vignette (`BG-THEATRE`, selectable via `#shot11`) under the power-out overcast sky from its first frame, Paint Peak over the hills grey (drained in Shot 10: `PEAK_PAINT` through the mono ramp), snapping from a warm lit facade into cool blackout with full-saturation Boom (`MOY64` `11/3/19/9/5/0` matching `docs/design/moy_island_characters/boom.png`). Adds `s11_theatre_bg.png` (fluted emerald Art-Deco facade, rooftop headphone crest, brass trim, marquee lightbox, flanking poster cases, and red-carpeted plaza) and `s11_cloud.png` (three cloud slots: startled, roof-pancaked and dozing); Boom is the library's 32 px sheet (`walk_glum`, `frown_up`, `inhale`, `bellow`, `spent`, `look_up_hush`, `hush_blink`), and never grins in the shot. Plays the `3.25 s` Round 4 beat: chasing warm marquee bulbs and rooftop sound arcs snapping dark L→R on the green gem strike (`0.65 s`, `2 px` shake), plush crimson curtains parting (`0.88 s`), Boom stepping out puzzled at the silence (`walk_glum`, `0.92 s`), frowning up at the dead marquee (`frown_up`, `1.08–1.42 s`; from here to the roar's first frames, `1.08–1.92 s`, a whole-number ×2 cut-in holds Boom whole and centred, `CUT_INS.shot11`, its `dx` taking out the settle drift and its `dy` the 16 px tilt, and the cut back to ×1 lands as the rings reach the cloud), breathing in and puffing its cheeks huge (the `inhale` row: its body swollen wide, blushing, the headphones lifted, `1.50 s`) and roaring in total blackout silence with flapping golden headphones, concentric pixel shockwaves, and `4 px` screen shake (`1.75–2.35 s`), while the cloud that has dozed over the roof's right end since the first frame, half out over the hills, jolts each time the outermost ring reaches it (`s11CloudHits`), whole in frame, is flung up and left off its rest by the last one along an arc inside the frame, hangs a frame at the top and falls over three 12 fps frames, accelerating, to land slumped flat on the roof left of where it dozed (`S11_PLOP_F` frames after the last strike, `2.67 s`); Boom, spent and panting after the roar (`spent`), looks up startled at the falling cloud (`look_up_hush`) and blinks straight up at it on the plop, hushed (`hush_blink`). On the desk the shot frames `16 px` above the desk origin, keeping the whole cloud in frame through the jolts and the fling. `s11_theatre_far.png` holds the wooded hills split from the facade and plaza (`s11_theatre_bg.png`), and a `6 px` leftward settle lands before the bellow (hills `0.4`, sky `0.1`) under the impact and bellow shakes.

---

## Shot 12 (Maze Meadow: Sliding Zigzag, Grim Bad-Guy Hold & Bunny Ears — `37.50–41.50 s`)

| Desk framing (`340×200` at 3× → `1020×600`) | T-Deck framing (`320×240` at 1× native) |
|---|---|
| ![Shot 12 Desk](screenshot_shot12_desk.png) | ![Shot 12 T-Deck](screenshot_shot12_tdeck.png) |

Maze Meadow medium vignette (`BG-MEADOW`, selectable via `#shot12`) under cool overcast turf so the five pale-stone sliding tiles and gleaming silver-bezel obsidian gem pop brightest in frame, while the lighter cool-grey notched stone wall separates dark obsidian Grim cleanly. Adds `s12_meadow_bg.png` (overcast treeline, deep meadow lawn, light cool-grey notched wall, and obsidian-keystoned hedge arch) and `s12_guard_bot.png` (patrolling and dizzy guard-bot slots); Grim is the library's black-hat hacker at 32 px. Plays the `4.0 s` Round 4 beat: `1.0 s` intact straight five-tile path and guard-bot patrol, obsidian gem strike bottom-left (`1.00 s`, `1 px` shake) gleaming with a white star glint as the five pale tiles slide into a broken zigzag and the guard-bot spins dizzy with orbiting stars, Grim rising up the arch's interior steps as a black silhouette (`1.17–1.35 s`) and walking out in front of the lighter cool-grey wall for an extended hold (the `stare` row's deadpan, the `glare`, then the `smirk` row's bad-guy nod) before turning (`turn_away`, `3.30 s`) and walking right to the obsidian arch seen from behind (`3.46–3.74 s`) as the pink plush bunny's ears rise up through the hat's crown (`away_ears`), pausing in the doorway, its ears fully up (`3.74–3.86 s`), then sinking down the arch's interior steps as a black silhouette, the ears last (`3.86–3.98 s`). `s12_meadow_far.png` holds the far peak and the receding hedge rows split from the wall, arch and lawn (`s12_meadow_bg.png`), the camera creeps `6 px` toward the wall and arch through the patrol pre-roll (`0.20–1.60 s`, hedges `0.4`, sky `0.1`), and Grim's stare and smirk (`1.65–3.30 s`) are the ×1 frame cropped so Grim sits right of centre with the whole dizzy guard-bot to its left, and doubled (`CUT_INS`), back to ×1 on the turn.

---

## Shot 13 (Castle Hill Terrace: Moy Alone, the Endless Blueprint & Crown Freeze — `41.50–48.25 s`)

| Desk framing (`340×200` at 3× → `1020×600`) | T-Deck framing (`320×240` at 1× native) |
|---|---|
| ![Shot 13 Desk](screenshot_shot13_desk.png) | ![Shot 13 T-Deck](screenshot_shot13_tdeck.png) |

Reuses `BG-TERRACE-MED` under the `powerOut` `MOY64` ramp (five hollow crown sockets, dead CRT, lingering smoke wisp, Paint Peak grey: `peakDrained`), selectable via `#shot13`, and for its wide Shot 07's power-out `BG-ISLAND-WIDE` (`renderIslandWideDim`, shared with Shot 07). Cog and Moy are the library's 32 px sheets on the terrace and 16 px in the wide (Cog with the wrench on its back; Moy sitting: `droop_breathe`, `sit_watch`, `sit_track`; Cog: `march`, `bump_drive`, `happy`, `track`, `point`, `look_up`, `freeze`). The blueprint is one sheet lying on the grass in the terrace's 3/4 view (far edge y `190`, near edge y `212`, from x `109` on), drawn on along its whole length in white and pale line with no letters or digits (`drawBlueprintPlan`; the script's Shot 13 row lists what is on it): the plan proper to x `227`, which the ×2 cut-ins frame, zone sketches to x `283`, then doodles down the steps, each pixel falling with the paper (`bpFall`); its roll is that paper wound up: a cylinder lying across the sheet's width, drawn as its rounded, foreshortened far end, the body with the paper's white top edge, and its near end facing us, a pale disc with the wound sheet's dark spiral turning as it rolls; while Cog pushes it, the sheet's loose edge trails and flaps on the grass behind it (`drawBlueprintRoll`, `drawBlueprintSheet`, `drawBlueprintPlan`). In the wide (Paint Peak grey there too) the sheet is a strip of two white rows over its blue edge along `WIDE_ROUTE` (`drawWideStrip`), its roll a 9 px pale disc with a dark outline and a turning spiral (`drawWideRoll`): back across the lawn to the head of the steps, down them, over the Brick Valley bridge, hidden through the gatehouse arch and on along the valley path. Plays the `6.75 s` beat frame by frame: a quiet `0.75 s` with drooping Moy alone on the grass in front of the bench (where Shots 06 and 07 left it) looking up-left at the empty crown; Cog marching in pushing the roll ahead of its feet (frames 8–12), rearing back in a stretch (13), winding up in a squash (14) and driving into the roll (15, `1.25 s`, the `bump_drive` row's contact with an impact star), following through (16–17); the roll travelling right at one steady `10 px` a frame and its full size (`s13RollX`), the grid and the plan appearing as they are laid (the Game Machine's elevation in white line, then the crown's detail with five white-rimmed R-B-Y-G-K gem diamonds on leader lines, a side section and a gear train) while Cog beams; Moy seeing it come, lifting as it passes its feet, following it (`sit_watch`) and turning round to watch it go (23, `sit_track`); the roll going on past the plan's end over the grass and on down the steps (every point of the paper lying on the tread under it and hanging in shade down each riser, `bpFall`) until it leaves the frame at the bottom right (40–41), Cog's beam turning into a stare (30, `track`); both staring off right (42–47); the wide (48–62), where the roll comes out of the gatehouse arch, trundles along the valley path, runs out by the Foley Theatre's door, the final curl flipping up to stand clear of the path (58) and landing with a `3 px` bounce (59, 60), frames 55–62 a ×2 cut-in on the run-out; back on the terrace, Moy turning back to the plan and Cog leaning toward it (65, `point`) and beaming (69); Cog looking up at the real empty crown (73), whose five hollow sockets catch the light once (74–77, rims white then pale), and freezing (75, `6.25 s`) to the cut. Frames 13–26 and 63–72 are the ×1 frame cropped around Cog, the sheet and Moy and doubled (`CUT_INS`), the second holding the whole flat plan for `0.83 s`. The camera is static.

---

## Shot 14 (Crown Close-Up: Five Hollow Sockets, Wrench Taps & Cog Shrug — `48.25–52.25 s`)

| Desk framing (`340×200` at 3× → `1020×600`) | T-Deck framing (`320×240` at 1× native) |
|---|---|
| ![Shot 14 Desk](screenshot_shot14_desk.png) | ![Shot 14 T-Deck](screenshot_shot14_tdeck.png) |

Crown close-up insert (`BG-CROWN-CU`, selectable via `#shot14`): `BG-TERRACE-MED` rendered natively under the power-out grade, cropped to the crown, and upscaled whole-number ×3, so the dark band under the stone dome, its moss, and the five hollow sockets (the fifth in its silver bezel) are the terrace medium's. The crop keeps the dome near the top and all five sockets inside the frame with a margin in both framings; the close-up draws the top lip of the CRT bezel as a ledge under the band, and Cog's feet rest on it. Between band and ledge it draws the CRT's dim upper bezel as in the terrace shots (an outline under the band, a lit bevel, a dithered metal face with two screw heads and a faint reflection streak), the ledge is that bezel's lip, the dead glass with two faint reflection streaks shows below it, and seven dust motes drift across the crop. The wrench head strikes the first socket's lower-right rim, the third's centre and the last one's lower-left rim, which keeps Cog whole in frame at both ends. Cog is the library's 32 px sheet, also ×3, placed so the `tap_back` row's airborne frame puts its wrench head (`prop_tip`) on each socket's rim; it keeps facing right, its notch leading as in Shot 13's march, and after each clink looks up searching (`search_up`), a little lower each time: brows raised, then worried, then frowning; there is no layer of its own. Plays the `4.0 s` beat: Cog comes up from below the frame in two hops on the `tap_back_wide` row, still wide-eyed from Shot 13's freeze (the first shows its wrench and head and drops back, the second lands it on the lip under the first socket at `0.20 s`, where it dips once, the first hop's rise settling into the searching face), then five hop-tilts, one every `0.45 s`, bring the open-end silver wrench on Cog's back to each socket L→R (taps at `0.40, 0.85, 1.30, 1.75, 2.20 s`, each hop rising `0.16 s`, holding the clink `0.10 s` and landing in `0.14 s`), each *tink* burning a bright hollow ghost of the missing gem (`R, B, Y, G, K`) with white tink ticks for `0.14 s` and fading in its trail colour for `0.16 s` (the fifth socket's ghost is white over a black centre, then pale grey, so the silver bezel cannot swallow it); a beat under the last socket, then the library's detached `wrench` (its first frame the worn wrench's pixels, placed on the worn wrench's head and drawn behind Cog while it slides, so it comes out from behind Cog's back as the same wrench) slides off Cog's back, tips, and drops out of frame onto the deck below, where Shot 15 shows it lying (`2.55–3.15 s`), Cog watches where it went (`watch_fall`), and gives a *"can't without the gems"* body shrug without it (`shrug_bare`, from `3.30 s`), held to the cut; Shot 15 opens on its landing from the hop down off the machine.

---

## Shot 15 (Castle Hill Terrace: Crown Look, Eye Contact & Hero Resolve — `52.25–57.25 s`)

| Desk framing (`340×200` at 3× → `1020×600`) | T-Deck framing (`320×240` at 1× native) |
|---|---|
| ![Shot 15 Desk](screenshot_shot15_desk.png) | ![Shot 15 T-Deck](screenshot_shot15_tdeck.png) |

Reuses `BG-TERRACE-MED` reframed `18 px` right (`shiftX = -18`) so all five dimmed hollow crown sockets stay clearly visible top-left while a subtle warm hopeful horizon break lights the carved steps right (dithered in world space), Paint Peak grey (`peakDrained`) and the blueprint lying on the terrace where Shot 13 laid it, with the library's Cog without its wrench (`bare_drop` landing, `bare_look_up` at the crown with wide eyes, `bare_watch` turned to Moy, `go_on`), the dropped wrench lying flat on the deck right of the A button (the detached `wrench` row's last frame), and Moy, selectable via `#shot15`. Plays the `5.0 s` beat: Moy opens sagging on the grass as Shot 13 left it, rises still sad (`sad_rise`, `0.15–0.48 s`) and shuffles to the centre (`sad_walk`) while Cog (under the first socket, left of the bench) lands from its hop down off the machine (`bare_drop`, `0.00–0.33 s`: two frames falling in from up and right, a squash on the grass) and holds a look up at the empty crown to `1.60 s`; Moy turns to join it, worried and never smiling (`sad_look_up`, `1.00–1.80 s`), each with one sag of the body; Cog turns to Moy (`1.60 s`); the film's one direct eye contact, worried and flat-mouthed (`eye_contact`, `1.80–2.30 s`); the zero-text picture-only bubble (`[library Moy at ×1] → 5 coloured R-B-Y-G-K gems`, `2.30–3.50 s`) popping as Moy's idea, Moy brightening a little and shrugging with its body (`idea_shrug`), then the resolute nod that brings its first smile (`determined_nod`, from `2.88 s`); and Moy's brisk hop right over the blueprint and down the castle steps with a smiling glance back at the lens (`lens_smile`, `3.50–4.70 s`). Cog stays: it watches Moy go, gives one little hop (`4.15–4.45 s`), and is left alone under the crown to the cut. From `1.45 s`, still looking up, through the turn to the lens and the eye contact to `2.30 s`, Moy is the ×1 frame cropped with its face just below centre and the steps on the right, and doubled (`CUT_INS`); the bubble pops back at ×1. As Moy leaves, the camera drifts `4 px` right toward the steps (the desk framing's slack at this reframe), far planes slower.

---

## Shot 16 (the island's map — `57.25–60.00 s`, holds live)

| Desk framing (`340×200` at 3× → `1020×600`) | T-Deck framing (`320×240` at 1× native) |
|---|---|
| ![Shot 16 Desk](screenshot_shot16_desk.png) | ![Shot 16 T-Deck](screenshot_shot16_tdeck.png) |

The island's map (`BG-ISLAND-MAP`, selectable via `#shot16`): `s16_island_map.png` is an illustrated pixel world map painted by `shots_builder.make_s16_island_map` in its own daylight colours (the script's Shot 16 row describes the picture; the function's docstring lists the places), whole inside both the Desk and T-Deck viewports. `renderShot16` draws it as painted and adds what moves: the `0.40 s` circular iris opening from a disc half the frame wide, the sea's two-frame sparkle, the broken places' loops (the road's three brick loops boinging, the cove's mirrored notes drifting backwards over the bared sand, the maze court's five paving stones sliding), the five gems as `11 px` diamonds floating over their shadows where `S16_BEACONS` puts them, pinging in crown order (`R-B-Y-G-K`) with a two-ring ping and then glinting, Maze Meadow's selection rings, and the library's 16 px `wide` Moy on its `hop` row at `S16_MOY`, on the bridge, as the marker.

---

## Reviewing the Film

A review round gives a fresh reviewer the rendered frames and the script, nothing else, and one command renders the frames:

```bash
.venv/bin/python docs/design/moy_island_look/review_sheets.py OUTDIR [--shots 3,4,5] [--framing tdeck]
```

It drives `index.html` in headless Chrome (one session for the whole film) at the film's 12 fps through `MOY_SCENE.renderTraced`, which is `renderNow` plus a log of every character `drawChar` draws (row name, frame index, box in frame pixels after the inside-screen mirror and the cut-in's ×2); the log reads and never writes a pixel. Per shot, `OUTDIR/shotNN/` gets:

- `strip.png` — every frame at ×1, labelled with its frame number in the shot and its film time; a run of identical frames is one `hold` cell.
- `beats.png` — the first frame of each beat at ×2, labelled with why it is one: a character's row change, a cut-in, or a burst of change outside the characters (a prop, a flash, a camera move).
- `faces.png` — each character tight-cropped at 6 px per sprite pixel wherever its drawn library frame changes, labelled `row[frame]`.
- `cuts.png` — the previous shot's last two frames over this shot's first two, at ×2.

A sheet stays under 1600 px wide and splits into `strip_1.png`, `strip_2.png`… past 1800 px tall. `OUTDIR/index.md` lists each shot's start, length, holds, beats and files with the script headings it answers to, and `OUTDIR/film_contact.png` holds one mid-beat frame per shot. The sheets carry no sound and only the 12 fps samples of the viewer's continuous playback.

The draw list is `MOY_SCENE.renderTraced(t, {ops: true})`: the frame as the ordered things composed into each buffer it draws (clears, keyed images, rects, lines, circles, and the mirror and ×2 passes that carry one buffer onto another), each character frame, prop, gem, socket and piece of art a function draws whole as the cell it draws, each background or layer loop as the image it reads (learned over a first pass, `{learn: true}`, from the `dlLayers` markers round those loops), the game on a screen as keyed draws of its picture, and the inside view's screen glass, Shot 10's drain and Shot 16's iris as tints and rects. Whatever else changes a pixel is an effect, named by its function and lines or by a `dlMark` in its code, with the values it wrote. With the list off the wrappers call what they wrap and nothing else, so the picture is the same. `tools/island_convert.py` turns it into images and a `scene.json` (an effect as art images, or as a bake insert, its frames' images; a tint, which the cart's set has not, as an overlay image or a redraw through its table), and `--verify` rebuilds every frame from those and lays each pixel it gets wrong on the effects that drew it; its docstring has the ops and the report.

The sound is `AnimaticAudio`'s cue list in `index.html`: each cue of Shots 01–06 is placed on its picture event's frame from the constants the pictures are drawn from. `MOY_SCENE.cues()` lists every cue's film time and label, and `MOY_SCENE.renderMix(sampleRate)` renders the whole mix through an `OfflineAudioContext` (a mono `AudioBuffer`, the same graph and cues as playback, its noise a fixed sequence), so the mix can be written to a WAV and measured in headless Chrome. `MOY_SCENE.voices()` lists every sound the mix makes as the call that makes it (its cue's time and label, the voice and its arguments), which `tools/island_sound.py` maps onto the live cart's sound bank.

The film plays on a console as the Lua cart `system_carts/moybyte.moybyte_island.moy` (Moybyte Island, 320×240, all sixteen shots and their sound), an official cart no store is seeded with: the release publishes it and Get Carts installs it. It is drawn live, not played back as video: `tools/island_cart.py` lowers `scene.json` to the cart's verbs (`sspr` from image atlases, `rect`, `line`, `circ`, `cls`), paints each draw list once and only where the picture changed, and streams the atlases ahead of the film under the run's image budget; its docstring says how. The committed folder is that build of the whole film (`python3 tools/island_convert.py OUT --cart system_carts/moybyte.moybyte_island.moy`, which needs node), and `tests/test_island_cart.py` fails when the build no longer writes it byte for byte.

---

## Next Steps

1. **Console C kernel (`blit_lit` + `tint_region`) in `native/moy_gfx/`:** add one compact indexed-with-light-map blitter and bounded 64-byte LUT tint pass so live local lights and ramp-stepped god rays run on-glass on both ESP32-S3 and ESP32-P4 without pre-baking separate frames per light state.
2. **Board on-glass benchmark:** run Shot 01 as a test cart on T-Deck (`320×240`) and Waveshare P4 (`340×200` → `moy_ppa` 3×) to replace the estimated render costs in the table above with measured `perf_pass` numbers, and verify S3 layer-collapsing stays cleanly within `_MAX_LENT_BAKES = 4`.
