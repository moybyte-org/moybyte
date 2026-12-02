# Moybyte 3D Boot Animation Concepts

Three distinct real-time 3D boot concepts designed for Moybyte's actual hardware
(ESP32-P4 desks at 1024×600 / 1280×800 and ESP32-S3 handhelds at 320×240),
drawn strictly with flat opaque shading in Moybyte's own palette (MOY64 in
`device/device_canvas.py` and the Moy theme tokens in
`native/moy_ui/themes/moy.json`). None of the concepts use glass, reflections,
blur, bloom, alpha blending or soft shadows.

Each concept runs on Core 0 in C while MicroPython boots on Core 1, adding zero
seconds to startup, and syncs directly to the chosen Cmaj7 boot chime
(`chime_moy_chosen.wav`, copied beside the previews from
`docs/design/boot_and_setup/chime_moy_chosen.wav`): **C3 ("da")** at `0.00 s`
of the sample, a `0.36 s` breath, then **E3 · G3 · B3** `0.13 s` apart that
ring out to `3.00 s`.

## Interactive previews

Serve this folder locally (e.g. `python3 -m http.server` inside
`docs/design/boot_concepts/`) so WebAudio fetches `chime_moy_chosen.wav` cleanly:

- `01_cartridge_drop.html` — Concept 1: **Cartridge Drop (Slot & Bloom)**
- `02_toy_origami.html` — Concept 2: **Block Pop-Up (Toy Origami)**
- `03_arcade_horizon.html` — Concept 3: **Arcade Horizon (Demoscene Warp)**

Every preview opens at `1024×600` (P4 Desk), includes a `320×240` (S3 Handheld)
toggle at native pixel density, plays `chime_moy_chosen.wav` in sync, and has a
Replay button plus a timeline scrubber.

---

## Concept 1 — Cartridge Drop (Slot & Bloom)

**Idea in one line:** A chunky 3D Moybyte cartridge tumbles into a console dock
on the "da", erupts with 3D play-and-make toys on E3/G3, and launches 3D Moy
above the `moybyte` wordmark on B3.

![Concept 1 screenshot strip](01_cartridge_drop_strip.png)

### Beat sheet (`3.75 s` total · chime fires at `0.75 s`)

| Time | Chime beat | On-screen action |
|---|---|---|
| `0.00 – 0.75 s` | Silence (wind-up) | The console dock rises into view over Moy Night (`#0f1127`) backdrop circles while the indigo cartridge tumbles down from upper-right, aligning its gold pins above the slot over a hard-edged contact polygon. |
| `0.75 s` | **"da" (C3)** | Cartridge slams home into the slot; the dock recoils with a damped vertical bounce, the front LED bar flips emerald (`#00e436`), and a crisp opaque lavender octagonal shock ring snaps outward across the floor pad. |
| `0.75 – 1.11 s` | `0.36 s` breath | Dock settles cleanly from its recoil while the seated cartridge holds center stage. |
| `1.11 s` | **E3** | Left Play wing blooms out of the slot seam on parabolic arcs: flat-shaded 3D golden star (`#ffec27`), pixel heart (`#ff004d`), and sky-blue octahedron (`#29adff`). |
| `1.24 s` | **G3** | Right Make wing blooms symmetrically: tangerine musical note (`#ffa300`), emerald toy brick (`#00e436`), and bubble-pink cube (`#ff77a8`). |
| `1.37 s` | **B3** | Extruded 3D canonical Moy (`runtime/shell/chrome.py`) springs out of the cartridge with a celebratory 360° spin while lowercase `moybyte` flips upright across the bottom third. |
| `1.45 – 3.75 s` | Ring-out & handover | Orbiting toys bob lightly, then toys and dock tuck cleanly downward (`2.65 – 3.35 s`) as the camera eases front-on and 3D Moy settles into the canonical Moy + `moybyte` lockup. |

### Why it fits Moybyte

Cartridges are the core mental model of the OS ("See it. Play it. Open it.
Change it."). Watching a physical cartridge click into a chunky toy console and
spill out both game icons (star, heart, gem) and maker icons (music note,
building brick, pixel block) explains Moybyte without a single word of copy.
Moy Night's midnight palette (`#0f1127`, `#23274b`, `#b6a8f7`) gives MOY64
primaries bold contrast without feeling sterile or corporate.

### How to build it on P4 and S3

- **Shared C core (`+native/moy_kernel/moy_boot_anim.c`):** Fixed-point Q16.16
  transforms, backface culling, 1 directional dot-product per face quantized to
  a 3-entry RGB565 shade LUT per material, painter's sort on visible face
  centroids, and integer scanline triangle fill (`mg_tri` in
  `native/moy_gfx/moy_gfx_kernels.c`). Static const meshes live in flash
  (greedy-merged quads for the cartridge label and 3D Moy).
- **ESP32-P4 (400 MHz dual RISC-V + PPA, 1024×600 / 1280×800):** `moy_ppa`
  clears the DSI back buffer (`native/p4/moy_dsi`) to `#0f1127` and stamps the
  two flat backdrop circles in hardware DMA. Core 0 software-rasterizes the
  scene directly into a centred `512×300` scratch viewport (or full-glass
  clipped rect) and PPA scales 2× onto the panel, then stamps the crisp
  `moybyte` wordmark (`moy_scr_draw` in `native/moy_gfx/moy_scr.c`).
  - **Budget:** ~380–440 visible triangles peak (when cartridge + 6 toys + 3D
    Moy are all onscreen at `1.90 s`), ~140 K rasterized pixels/frame at 512×300
    internal res, targeting locked **60 fps**.
  - **Memory:** ~10 KB flash for static meshes, **~22 KB internal SRAM** for
    transformed vertex/face arrays and sort bins; **0 B extra PSRAM** (reuses
    existing DSI back buffer + small 512×300 DMA tile or direct render).
- **ESP32-S3 (240 MHz dual Xtensa, 320×240 SPI):** Uses the existing banded
  flush path (`native/moy_flush/moy_flush.c` + `moy_scr_draw` strips), simplifying
  the 6 toys to 4 single-primitive polyhedra (diamond, cube, pyramid, octahedron)
  and rendering the cartridge label Moy as a pre-baked 16×16 blit rather than
  per-pixel quads.
  - **Budget:** ~170–210 visible triangles peak, ~30 K filled pixels/frame,
    targeting steady **30–35 fps** (bounded by SPI flush while yielding the bus
    to `native/moy_sd` bursts).
  - **Memory:** ~8 KB flash, **~10 KB internal SRAM**, **0 B extra PSRAM**.

### Build cost

**~2.5 to 3 weeks** (1 engineer): mesh table authoring and greedy voxel export
for Moy + cartridge + 6 toy props, painter's-algorithm clipping polish where
the cartridge seats inside the dock slot (requires splitting the dock top lip
into front/back draw passes so the cartridge slides cleanly *inside* the slot),
P4 PPA scaling glue, S3 banded LOD pass, and host visual regression tests.

---

## Concept 2 — Block Pop-Up (Toy Origami)

**Idea in one line:** A sculpted 3D notched Moy cube tumbles end-over-end
across Moy Day stepping tiles, wakes up on the "da", unfolds a pop-up book of
toy blocks on E3/G3/B3, and folds flat into the exact Moy Day boot splash.

![Concept 2 screenshot strip](02_toy_origami_strip.png)

### Beat sheet (`3.80 s` total · chime fires at `0.80 s`)

| Time | Chime beat | On-screen action |
|---|---|---|
| `0.00 – 0.80 s` | Silence (wind-up) | Opens directly on Moy Day (`#eceef3`) with its exact two pastel backdrop circles (`#e2e5ee`, `#e5e3f1`). Under an orthographic camera, a 3D grape cube with Moy's top-right bite cut out tumbles across three crisp 90° corner-pivots, stamping red, orange and indigo flat trail tiles behind it. |
| `0.80 s` | **"da" (C3)** | Final 90° roll slams square onto the center pad with toy squash-and-stretch. Stubby plum feet pop down, warm cream eyes and smile snap open on the front face, and a crisp flat `#d7dbe8` mat locks underneath. |
| `0.80 – 1.16 s` | `0.36 s` breath | Moy settles upright from the bounce while trail tiles begin retracting cleanly. |
| `1.16 s` | **E3** | Pop-up hinge ring 1 flips 90° upright from the tabletop: indigo stepped block, sky-blue tower, and a Moy Day white card arch topped with its signature `#4c3fd6` accent stripe. |
| `1.29 s` | **G3** | Pop-up hinge ring 2 flips upright around the sides: coral-and-yellow arcade arch, emerald-and-tangerine flag block, and chunky yellow and pink pixel cubes. |
| `1.42 s` | **B3** | A spinning golden mini-cube — the exact missing top-right "byte" — hops over Moy to hover above the notch while `moybyte` (with `#4c3fd6` underline bar) flips upright along the front edge. |
| `1.50 – 3.80 s` | Ring-out & handover | At `2.45 – 3.05 s`, the pop-up blocks hinge cleanly back down flat into the tabletop while the orthographic camera swings dead-front (`2.65 – 3.60 s`), landing pixel-for-pixel on the flat Moy + `moybyte` splash (`native/moy_kernel/moy_boot.h`). |

### Why it fits Moybyte

It looks like the actual OS came to life. It opens on Moy Day's exact ground
and backdrop circles (and adapts trivially to Moy Night `#0f1127` by reading
`moy_kernel_splash_pal`), borrows the desktop's white card with the `#4c3fd6`
top stripe, turns Moy's notched silhouette into a physical character joke (the
missing golden byte hopping to its corner), and uses bold flat wooden-block
colors from MOY64 and Settings → Appearance. Kids see a living toy pop-up book;
adults see clean, disciplined industrial graphic design.

### How to build it on P4 and S3

- **Shared C core (`+native/moy_kernel/moy_boot_anim.c`):** Pure convex box
  primitives! Every piece in the entire animation is a union of axis-aligned
  boxes transformed by 3×3 Q16.16 rotation matrices under **orthographic
  projection** (zero per-vertex division!). Because the 8 hinged diorama pieces
  occupy fixed radial slots around Moy, a **fixed per-object painter order**
  (`back card -> rear towers -> Moy -> front cubes`) eliminates per-triangle
  sorting and eliminates Z-fighting altogether.
- **ESP32-P4 (400 MHz dual RISC-V + PPA, 1024×600 / 1280×800):** `moy_ppa`
  clears to the stored theme ground and draws the two flat backdrop circles
  (the same path `native/moy_gfx/moy_backdrop.c` uses on the real desk). Core 0
  rasterizes directly at **full native 1024×600** (or 1280×800) into the DSI
  back buffer using `mg_tri` — no intermediate scaling buffer needed because
  the scene is only ~160–190 visible triangles and flat-shaded box faces are
  wide horizontal spans!
  - **Budget:** ~150–190 visible triangles peak (~280 total front+back before
    culling), ~110 K filled pixels/frame at full 1024×600, targeting locked
    **60 fps** with >50% Core 0 headroom.
  - **Memory:** ~4 KB flash (a compact list of box dimensions + hinge pivots +
    palette indices), **~8 KB internal SRAM** (vertex scratch for ~20 boxes),
    **0 B extra PSRAM**.
- **ESP32-S3 (240 MHz dual Xtensa, 320×240 SPI):** Runs the **exact same C
  scene table** through `moy_scr_draw` band passes — no separate LOD meshes
  required (optionally omitting the two small foreground corner cubes to keep
  the 320×240 frame airy). Orthographic projection without perspective divides
  keeps vertex transform time under `0.4 ms` on Xtensa.
  - **Budget:** ~120–150 visible triangles peak, ~22 K filled pixels/frame at
    320×240, targeting steady **35–40 fps** (purely SPI-flush bound).
  - **Memory:** ~4 KB flash, **~6 KB internal SRAM**, **0 B extra PSRAM**.

### Build cost

**~1.5 to 2 weeks** (1 engineer): tiny box-primitive scene table (~350 lines of
C), zero perspective-clipping edge cases, zero Z-buffer, single shared asset
table across P4 and S3, clean handover directly into `moy_boot_logo_render`,
and deterministic host golden tests.

---

## Concept 3 — Arcade Horizon (Demoscene Warp)

**Idea in one line:** A first-person arcade camera blasts across a Mode-7
perspective floor between low-poly hills toward an octagonal sun as seven MOY64
beams slam into a winged 3D Moy crest that winks on the chord.

![Concept 3 screenshot strip](03_arcade_horizon_strip.png)

### Beat sheet (`3.85 s` total · chime fires at `0.85 s`)

| Time | Chime beat | On-screen action |
|---|---|---|
| `0.00 – 0.85 s` | Silence (warp fly-in) | Camera races forward across an alternating indigo/navy perspective highway between flat-shaded crystalline hills toward a stepped octagonal MOY64 sun (`#ff004d` / `#ffa300` / `#ffec27`). Seven bold MOY64 color beams streak inward from the horizon along perspective lanes. |
| `0.85 s` | **"da" (C3)** | Camera brakes hard as the 7 beams fuse at center screen into a chunky beveled 3D Moy crest banking sharply in 3/4 view; a bright sky-blue (`#29adff`) shock-bar zips backward down the racing floor. |
| `0.85 – 1.21 s` | `0.36 s` breath | The beveled crest swings smoothly left-to-right catching sharp flat-shaded facets while the highway decelerates beneath it. |
| `1.21 s` | **E3** | Inner pair of swept 3D chevron wings (`#29adff` cyan, `#4c3fd6` indigo) bursts outward behind the crest. |
| `1.34 s` | **G3** | Middle pair of swept 3D chevron wings (`#00e436` emerald, `#ffec27` yellow) fans wider symmetrically. |
| `1.47 s` | **B3** | Outer sunburst wings (`#ff004d` red, `#ffa300` orange, `#ff77a8` pink) snap open, Moy's face pops awake on the crest, and lowercase `moybyte` (over a 6-bar MOY64 ribbon) snaps in on the lower third. |
| `1.55 – 3.85 s` | Ring-out & handover | At `2.02 – 2.22 s`, Moy gives a cheeky wink. From `2.60 – 3.65 s`, hills sink beneath the horizon, wings fold cleanly behind the crest, and the floor drops away leaving the centered crest + `moybyte` over Moy Night. |

### Why it fits Moybyte

Moybyte is a fantasy game console built for making and playing games, and this
concept celebrates that lineage openly — classic StarFox / OutRun / Amiga
demoscene energy running live on bare-metal ESP32 silicon. Every effect is
native to integer microcontroller graphics (banded sky fills, scanline floor
projection, low-poly pyramids and extruded chevron wings), so it looks fast,
confident, and unmistakably console-first rather than desktop-corporate.

### How to build it on P4 and S3

- **Shared C core (`+native/moy_kernel/moy_boot_anim.c`):** Splits the screen
  into two ultra-fast layers:
  1. **Zero-triangle background:** 4 horizontal sky bands, 3 concentric
     octagonal sun polygons with horizontal cutout bars, and a **scanline
     perspective floor** (OutRun / Mode-7 math: 1 precomputed `1 / (y - y_hor)`
     table lookup per scanline to emit alternating ground strips and 2 curb
     spans via `mg_fill_run` — **0 triangles** for the entire highway!).
  2. **Low-poly foreground:** 8 four-sided hill pyramids (`32` tris), 7 racing
     beam boxes (`42` tris before `0.85 s`), then the beveled crest + 8 chevron
     wings (`~110` visible tris after `0.85 s`), drawn back-to-front in fixed
     layer order (`hills -> wings -> crest`).
- **ESP32-P4 (400 MHz dual RISC-V + PPA, 1024×600 / 1280×800):** `moy_ppa`
  fills the 4 sky bands in DMA hardware (`<0.5 ms`), Core 0 writes the
  perspective floor scanlines with 32-bit word stores (`mg_fill_run`), and
  `mg_tri` rasterizes the low-poly hills, crest, and wings directly at full
  native `1024×600`.
  - **Budget:** **~110–145 visible triangles** peak (floor uses 0 tris),
    ~260 K filled pixels/frame (mostly fast horizontal `mg_fill_run` spans),
    targeting locked **60 fps**.
  - **Memory:** ~5 KB flash (hill/wing/crest tables + 320-entry reciprocal
    table), **~10 KB internal SRAM**, **0 B extra PSRAM**.
- **ESP32-S3 (240 MHz dual Xtensa, 320×240 SPI):** Banded `moy_scr_draw` runs
  the exact same scanline floor math (`~110` bottom scanlines = `<0.6 ms` on
  Xtensa!) plus ~95–120 triangles for the 6 nearest hills, crest, and 6 wings.
  - **Budget:** ~95–120 visible triangles peak, ~40 K filled pixels/frame,
    targeting steady **35–40 fps** (SPI-flush bound).
  - **Memory:** ~5 KB flash, **~7 KB internal SRAM**, **0 B extra PSRAM**.

### Build cost

**~2 weeks** (1 engineer): scanline perspective floor generator + reciprocal
table, fixed-order low-poly hill/wing/crest rasterizer, camera braking curve,
and P4/S3/host parity tests.

---

## Comparison & Recommendation

| Criterion | 1 · Cartridge Drop | 2 · Block Pop-Up (Toy Origami) | 3 · Arcade Horizon |
|---|---|---|---|
| **Visual world** | Moy Night hardware toy | **Moy Day (or Night) desktop toy** | Twilight arcade demoscene |
| **Handover to real OS** | Clean to Moy Night; color cut to Moy Day | **Seamless — folds straight into `moy_boot_logo_render`** | Clean to Moy Night; color cut to Moy Day |
| **Peak visible tris (P4 / S3)** | ~440 / ~210 | **~190 / ~150** | ~145 / ~120 (+ scanline floor) |
| **SRAM / Flash budget (P4)** | ~22 KB / ~10 KB | **~8 KB / ~4 KB** | ~10 KB / ~5 KB |
| **320×240 clarity** | Good (dense at B3 climax) | **Sharpest — orthographic blocks** | Very strong |
| **Sorting / clipping complexity** | Medium (slot occlusion pass + face sort) | **Lowest (fixed radial ring order, no perspective divide)** | Low (fixed layer order + scanline floor) |
| **Build effort** | ~2.5–3 weeks | **~1.5–2 weeks** | ~2 weeks |

### Which one to ship: **Concept 2 — Block Pop-Up (Toy Origami)**

**Ship Concept 2.** It wins on product coherence, cross-tier readability, and C
implementation discipline at the same time:

1. **One continuous surface from first light to desktop.** Moybyte's boot rule
   (`native/moy_kernel/moy_boot.h`) is that first light and the shell share one
   picture so the console never looks like it started twice. Concept 2 opens on
   the stored theme's exact ground and backdrop circles (Moy Day by default, or
   Moy Night via `moy_kernel_splash_pal`), plays a joyful 3D scene in that
   world, and folds every prop flat into the exact canonical Moy + `moybyte`
   lockup.
2. **Playful for kids, crafted for adults.** The rolling notched block, waking
   eyes, 90° pop-up book blocks, and the golden missing-byte gag deliver genuine
   delight on every power-on without leaning on retro-arcade clichés (Concept 3)
   or a busy multi-object stack (Concept 1).
3. **Fastest, smallest, least fragile C code on both boards.** Orthographic
   convex boxes in fixed radial rings mean zero Z-buffer, zero perspective
   frustum clipping bugs, ~8 KB SRAM, ~4 KB flash, and one shared scene table
   for P4 (full native 1024×600 at 60 fps) and S3 (320×240 at 35–40 fps) in
   roughly 1.5–2 weeks of engineering.

*(Concept 1 and Concept 3 remain strong runner-ups: Concept 1 is the clearest
storytelling piece for marketing/trailers, and Concept 3 is a natural unlockable
or optional "Arcade" boot theme later on.)*

---

## Round 2 — Making, Building Blocks & the Rolling Entrance

Owner feedback on Round 1 narrowed the brief to a tighter synthesis:

- **No game console and no cartridge-into-console.** Moybyte is an OS for
  making things, not a game console.
- **Keep Concept 1's Moy and pop-out elements.** Use the canonical 16×16
  silhouette from `runtime/shell/chrome.py` (with the notch and thin extruded
  slab proportions, ~24% depth-to-width, instead of Concept 2's chunky cube)
  and keep the flat-shaded 3D creations bursting out (star, musical note,
  studded brick, faceted gem, voxel heart, pixel cube).
- **Keep Concept 2's rolling entrance and toy blocks.** Moy rolling/tumbling
  across tiles into place is the signature move (the Dreamcast callout), and
  building blocks anchor the making motif for kids and adults alike — playful
  without reading babyish, crisp enough to impress.

### Round 2 interactive previews

Serve `docs/design/boot_concepts/` locally (`python3 -m http.server`) so
WebAudio loads `chime_moy_chosen.wav`:

- `04_maker_domino.html` — Concept 4: **Maker Stepping-Stones (Roll & Burst)**
- `05_block_atelier.html` — Concept 5: **Block Atelier (Midnight Workbench)**
- `06_kinetic_bridge.html` — Concept 6: **Kinetic Block Bridge (Build & Bloom)**

---

### Concept 4 — Maker Stepping-Stones (Roll & Burst)

**Idea in one line:** A thin canonical 3D Moy slab rolls corner-over-corner
across tactile stepping tiles onto a Moy Day builder's plinth on "da", rises
architectural wooden blocks while Concept 1's creations burst out on E3/G3,
and hands over pixel-for-pixel into the real Moy Day splash.

![Concept 4 screenshot strip](04_maker_domino_strip.png)

#### Beat sheet (`3.80 s` total · chime fires at `0.80 s`)

| Time | Chime beat | On-screen action |
|---|---|---|
| `0.00 – 0.80 s` | Silence (wind-up) | Opens on Moy Day (`#eceef3`) with its exact pastel backdrop circles (`#e2e5ee`, `#e5e3f1`) under an orthographic camera. Thin-slab 16×16 Moy rolls end-over-end across three tactile stepping tiles; each strike depresses the tile and flips its cap to MOY64 red, orange, and sky blue. |
| `0.80 s` | **"da" (C3)** | Final 90° roll lands Moy square on the white-and-indigo Builder's Plinth with toy squash-and-stretch while a crisp opaque `#4c3fd6` octagonal ring snaps outward around the plinth base. |
| `0.80 – 1.16 s` | `0.36 s` breath | Moy settles upright on the plinth as the stepping tiles begin retracting cleanly into the desk. |
| `1.16 s` | **E3** | Left architectural block columns (indigo/sky stepped block, coral-and-yellow bridge, and the Moy Day white card monolith behind Moy) rise from the tabletop as the 3D golden star (`#ffec27`), sky gem (`#29adff`), and crimson voxel heart (`#ff004d`) burst upward on parabolic arcs. |
| `1.29 s` | **G3** | Right block towers click upward (sky/emerald tower and orange/pink stepped block) as the tangerine musical note (`#ffa300`), emerald studded brick (`#00e436`), and bubble-pink cube (`#ff77a8`) burst out symmetrically. |
| `1.42 s` | **B3** | Moy gives a joyful hop-shimmy, a spinning golden missing-byte mini-block arcs above the top-right notch, and lowercase `moybyte` (with `#4c3fd6` stripe) flips upright below. |
| `1.50 – 3.80 s` | Ring-out & handover | Moy flashes a crisp pixel wink (`2.05 – 2.24 s`). At `2.48 – 3.55 s`, blocks telescope down and creations tuck away as the orthographic camera glides dead-front into the exact `moy_boot_logo_render` splash. |

#### How to build it on P4 and S3

- **Shared C core (`+native/moy_kernel/moy_boot_anim.c`):** Pure **orthographic
  projection** (zero per-vertex division, zero frustum clipping edge cases).
  Thin-slab Moy uses a static 2D greedy-merged front/back face table plus an
  extruded perimeter rim (~120 visible tris after backface culling); the
  plinth, stepping tiles, and architectural blocks are convex boxes in fixed
  back-to-front ring order (`back monolith -> rear towers -> plinth -> Moy ->
  bursting creations`), requiring centroid sorting only across the 6 small
  floating props.
- **ESP32-P4 (400 MHz dual RISC-V + PPA, 1024×600 / 1280×800):** `moy_ppa`
  fills the stored theme ground and stamps the two flat backdrop circles
  (`native/moy_gfx/moy_backdrop.c`). Core 0 rasterizes the scene straight into
  the native `1024×600` DSI back buffer via `mg_tri` (`native/moy_gfx/moy_gfx_kernels.c`)
  and draws the wordmark with `moy_scr_draw`.
  - **Budget:** **~260–310 visible triangles** peak (`1.92 s`), ~125 K filled
    pixels/frame at full `1024×600`, locked **60 fps**.
  - **Memory:** ~6 KB flash (merged Moy slab + box list + 6 prop tables),
    **~12 KB internal SRAM**, **0 B extra PSRAM**.
- **ESP32-S3 (240 MHz dual Xtensa, 320×240 SPI):** Runs the same orthographic
  scene through banded `moy_scr_draw` strips, reducing the 6 floating props to
  4 core silhouettes (star, gem, note, studded brick) and omitting the two outer
  foreground blocks to keep 320×240 airy.
  - **Budget:** **~160–195 visible triangles** peak, ~26 K filled pixels/frame,
    steady **35–40 fps** (SPI-flush bound).
  - **Memory:** ~5 KB flash, **~8 KB internal SRAM**, **0 B extra PSRAM**.
- **Build cost:** **~1.5 to 2 weeks** (1 engineer).

---

### Concept 5 — Block Atelier (Midnight Workbench)

**Idea in one line:** Thin canonical Moy rolls down a floating staircase of
studded building blocks in Moy Night space onto a dark studio workbench on
"da", magnetically snaps those blocks into an architectural skyline while
creations erupt on E3/G3, and pirouettes 360° into the Moy Night splash.

![Concept 5 screenshot strip](05_block_atelier_strip.png)

#### Beat sheet (`3.80 s` total · chime fires at `0.80 s`)

| Time | Chime beat | On-screen action |
|---|---|---|
| `0.00 – 0.80 s` | Silence (wind-up) | Opens on Moy Night (`#0f1127`) with opaque dark-indigo backdrop discs under a `32°` perspective camera. Thin-slab 16×16 Moy roll-hops down three floating studded building blocks, lighting each block's cap red, orange, and yellow as it springs under impact. |
| `0.80 s` | **"da" (C3)** | Moy touches down squarely on the dark slate Maker Workbench (`#23274b` with a `#b6a8f7` edge rim and recessed 4-tile mat). The workbench recoils cleanly and a crisp opaque lavender square frame pulses outward around its perimeter. |
| `0.80 – 1.16 s` | `0.36 s` breath | Workbench and Moy settle from impact while the three lit stair blocks hover above-left. |
| `1.16 s` | **E3** | The three stair blocks glide magnetically behind the workbench and stretch into a stepped indigo/slate/sky skyline beside a rising pegboard monolith (carrying 4 MOY64 color swatches); the golden star, crimson heart, and sky gem erupt leftward on sweeping arcs. |
| `1.29 s` | **G3** | An emerald-and-orange studio L-block slides magnetically onto the right side of the workbench while the tangerine note, emerald studded brick, and pink maker cube erupt rightward. |
| `1.42 s` | **B3** | Thin-slab Moy rises cleanly above the workbench with a poised 360° vertical pirouette while lowercase `moybyte` (with `#b6a8f7` bar) flips upright below. |
| `1.50 – 3.80 s` | Ring-out & handover | Creations bob in a symmetrical dark-mode halo; from `2.55 – 3.65 s`, the workbench, skyline, and creations slide cleanly away as the camera settles straight-on onto the canonical Moy Night splash. |

#### How to build it on P4 and S3

- **Shared C core (`+native/moy_kernel/moy_boot_anim.c`):** Fixed-point Q16.16
  perspective projection (`fov 32°`, 1 reciprocal per vertex), backface culling,
  3-shade RGB565 Lambert LUT, and per-object layer sorting (`monolith & skyline
  -> workbench -> Moy -> 6 creations`). Because the stair blocks glide on
  analytic linear/cubic paths behind the table plane, they never intersect Moy
  or the workbench.
- **ESP32-P4 (400 MHz dual RISC-V + PPA, 1024×600 / 1280×800):** `moy_ppa`
  clears to `#0f1127` and stamps the two Moy Night backdrop circles; Core 0
  rasterizes directly at native `1024×600` (or `512×300` with 2× PPA upscale
  if wider headroom is desired) and draws the crisp `moybyte` wordmark.
  - **Budget:** **~290–340 visible triangles** peak (`1.92 s`), ~135 K filled
    pixels/frame, locked **60 fps**.
  - **Memory:** ~7 KB flash, **~16 KB internal SRAM**, **0 B extra PSRAM**.
- **ESP32-S3 (240 MHz dual Xtensa, 320×240 SPI):** Banded `moy_scr_draw` pass;
  replaces the 6 cylinder block studs with flat cap bevel boxes and trims the
  creations from 6 to 4 primitives (star, gem, note, brick).
  - **Budget:** **~175–210 visible triangles** peak, ~30 K filled pixels/frame,
    steady **30–35 fps** (SPI-flush bound).
  - **Memory:** ~6 KB flash, **~9 KB internal SRAM**, **0 B extra PSRAM**.
- **Build cost:** **~2 to 2.5 weeks** (1 engineer).

---

### Concept 6 — Kinetic Block Bridge (Build & Bloom)

**Idea in one line:** Colorful building blocks flip into a bridge just ahead of
rolling thin-slab Moy on Moy Day, lock onto a white-and-indigo keyframe block
on "da", then split and re-stack into cantilevered towers that launch Concept
1's creations into a semicircular halo.

![Concept 6 screenshot strip](06_kinetic_bridge_strip.png)

#### Beat sheet (`3.80 s` total · chime fires at `0.80 s`)

| Time | Chime beat | On-screen action |
|---|---|---|
| `0.00 – 0.80 s` | Silence (wind-up) | Opens on Moy Day (`#eceef3`) under a low-angle `28°` tracking camera. Red, orange, yellow, and emerald building blocks flip up from below just ahead of thin canonical Moy's rolling edge — literally building the path as Moy tumbles corner-over-corner across them with tactile spring dips. |
| `0.80 s` | **"da" (C3)** | Moy rolls square onto the newly flipped white-and-indigo Keyframe Block at center; the block recoils, a crisp opaque `#4c3fd6` diamond shock-frame expands beneath it, and the 4 bridge blocks lock into a clean horizontal ribbon. |
| `0.80 – 1.16 s` | `0.36 s` breath | Moy recovers from its landing squash atop the keyframe block while the camera settles into centered symmetry. |
| `1.16 s` | **E3** | The bridge blocks break formation, rise, and re-stack into balanced cantilevered wooden-block towers flanking Moy (red/orange/yellow on the left, emerald base on the right) while the golden star, sky gem, and crimson voxel heart launch from the left tower into a high arc. |
| `1.29 s` | **G3** | Architectural capstones (sky/indigo prism on the right, indigo/white cap on the left) drop magnetically onto the towers while the tangerine note, emerald studded brick, and pink cube launch symmetrically from the right tower. |
| `1.42 s` | **B3** | Thin-slab Moy lifts off the keyframe block with a crisp 360° twirl showing off its thin silhouette, a golden missing-byte cube pops beside the notch, and lowercase `moybyte` flips upright below. |
| `1.50 – 3.80 s` | Ring-out & handover | From `2.55 – 3.65 s`, the towers and keyframe block drop cleanly out of view, the halo creations tuck behind Moy, and the camera levels straight-on into the canonical Moy Day `moy_boot_logo_render` splash. |

#### How to build it on P4 and S3

- **Shared C core (`+native/moy_kernel/moy_boot_anim.c`):** Slight-perspective
  (`fov 28°`) integer rasterizer reusing the exact same 4 bridge boxes as the
  E3 tower bodies — zero extra geometry between wind-up and climax! Fixed
  depth order (`towers & capstones -> keyframe block -> Moy -> halo creations`)
  keeps sorting trivial because the towers sit behind `z = -0.55` while Moy
  rolls at `z = 0`.
- **ESP32-P4 (400 MHz dual RISC-V + PPA, 1024×600 / 1280×800):** `moy_ppa`
  clears the stored theme ground and stamps the backdrop circles; Core 0
  rasterizes directly into the native `1024×600` DSI back buffer via `mg_tri`.
  - **Budget:** **~275–325 visible triangles** peak (`1.92 s`), ~120 K filled
    pixels/frame at full `1024×600`, locked **60 fps**.
  - **Memory:** ~6.5 KB flash, **~14 KB internal SRAM**, **0 B extra PSRAM**.
- **ESP32-S3 (240 MHz dual Xtensa, 320×240 SPI):** Banded `moy_scr_draw` pass
  with the same 4 morphing bridge blocks, 1 simplified capstone per tower, and
  4 core floating props (star, gem, note, brick).
  - **Budget:** **~165–200 visible triangles** peak, ~25 K filled pixels/frame,
    steady **35–40 fps** (SPI-flush bound).
  - **Memory:** ~5.5 KB flash, **~8 KB internal SRAM**, **0 B extra PSRAM**.
- **Build cost:** **~2 weeks** (1 engineer).

---

### Round 2 Comparison & Recommendation

| Criterion | 4 · Maker Stepping-Stones | 5 · Block Atelier | 6 · Kinetic Block Bridge |
|---|---|---|---|
| **Visual world** | **Moy Day (adapts cleanly to Night)** | Moy Night studio workbench | **Moy Day (adapts cleanly to Night)** |
| **Dreamcast roll move** | Crisp 90° corner-pivot roll across lighting tiles | Parabolic roll-hop down floating studded blocks | **Self-building bridge flips up ahead of rolling Moy** |
| **Moy proportions** | Thin canonical 16×16 slab (notch + wink) | Thin canonical 16×16 slab (360° pirouette) | Thin canonical 16×16 slab (360° twirl) |
| **Handover to real splash** | **Pixel-exact orthographic Moy Day lockup** | Clean to Moy Night; color cut to Moy Day | **Clean low-angle level-out to Moy Day lockup** |
| **Peak visible tris (P4 / S3)** | **~310 / ~195** | ~340 / ~210 | ~325 / ~200 |
| **SRAM / Flash budget (P4)** | **~12 KB / ~6 KB** | ~16 KB / ~7 KB | ~14 KB / ~6.5 KB |
| **320×240 clarity** | **Sharpest — orthographic lines** | Very crisp contrast | Very strong |
| **Build effort** | **~1.5–2 weeks** | ~2–2.5 weeks | ~2 weeks |

#### Which Round 2 concept to ship: **Concept 4 — Maker Stepping-Stones (Roll & Burst)** (with **Concept 6** as close runner-up)

**Ship Concept 4.** It reconciles every piece of Round 1 feedback without
compromise and remains the leanest C implementation across P4 and S3:

1. **Unmistakably a maker OS, zero console baggage.** Tactile stepping tiles,
   a white-and-indigo Moy Day builder's plinth, rising wooden-block columns,
   and Concept 1's bursting star, gem, heart, note, studded brick, and pixel
   cube tell the whole "build and make" story cleanly for kids and adults alike.
2. **Fixes Concept 2's chunky cube while keeping its best magic.** Moy keeps
   its exact thin 16×16 extruded silhouette and notch from Concept 1, performs
   the crisp Dreamcast-style corner-pivot roll across color-flipping tiles,
   keeps the golden missing-byte gag above the notch, and adds a cheeky pixel
   wink during ring-out.
3. **Orthographic precision + lowest C risk.** Zero perspective divides, zero
   frustum clipping edge cases, ~12 KB SRAM / ~6 KB flash, locked 60 fps at
   native `1024×600` on P4 and 35–40 fps on S3, and an exact handover into
   `moy_boot_logo_render` on both Moy Day and Moy Night (reading the stored
   theme from `moy_kernel_splash_pal`).

*(If you want slightly higher kinetic spectacle and are willing to spend half a
week more on perspective transforms, **Concept 6 — Kinetic Block Bridge** is a
compelling runner-up: blocks flipping into a bridge ahead of rolling Moy and
re-stacking into towers turns "making" into the physics itself. **Concept 5 —
Block Atelier** is the strongest dark-mode counterpart if Moy Night becomes the
default hero theme.)*
