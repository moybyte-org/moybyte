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
