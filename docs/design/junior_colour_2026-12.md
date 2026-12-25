# Editor Junior Colour System (2026-12)

Review and theme-owned colour design for Editor Junior at every size (1024×600
desktop and 320×240 / 320×480 handhelds). The small pages stand on the big page's
ground (`panel`). Layout, sizes, and pixel-art shapes
stay unchanged; no gradients or shadows are added.

**Before / After sheets (recoloured from real renders):**
- [Moy Night](junior_colour/moy_dark_before_after.png)
- [Moy Day](junior_colour/moy_light_before_after.png)
- [Blocks](junior_colour/blocks_light_before_after.png)
- [Play button options (A vs B)](junior_colour/play_options.png)

---

## 1. Critical Review: Clashes in Today's Renders (Worst First)

1. **Raw `#00e436` Play button (all three looks):** PICO-8 neon green is the
   largest, loudest rectangle on screen. It overwhelms the running game directly
   above it on Moy Night, clashes with Moy Day's cool slate (`#eceef3`), and
   feels pasted onto Blocks' warm cream (`#fff3dc`).
2. **Saturated purple selected plate behind colour pixel art (Moy Day `#4c3fd6`,
   Blocks `#6a2cff`, Moy Night `#b6a8f7`):** Flooding behind multi-colour icons
   (rail tabs, thing pill, paint/map stamps, selected piano) drowns dark-purple
   Moy and colourful icons. On Music, it overwrites the selected `C` chord's
   orange fill with solid purple, hiding which chord `C` is.
3. **Blocks ignores its own palette and outlines:** `blocks.json` defines
   `look.tiles` (coral `#ff6b4a`, yellow `#ffd23f`, mint `#7be0b4`, sky
   `#7cc8ff`, lilac `#b79cff`, orange `#ff9a62`, leaf `#9be36b`) with 2 px
   `#1a1530` outlines. Junior uses none of them, dropping Moy Day's dusty khaki
   (`#e6d2a4`) and bubblegum pink (`#e6a1cd`) with thin coloured borders onto
   warm cream.
4. **Music invents a second, louder palette (all three looks):** Giant solid
   PICO-8 orange/green/magenta/blue beat slabs plus electric-blue drum pads and
   a `#00e436` drum switch clash with the theme and reuse Play's exact neon
   green for `G` beats on Moy Night.
5. **Picture-vs-fill collisions:**
   - *White music note on white* (`moy_light_4music.png`, `blocks_light_4music.png`):
     unselected chord buttons are white, so the white note vanishes.
   - *Speaker waves on pink (`sound`)* on Moy Day/Blocks: pink arcs blend into
     the `#e6a1cd` fill.
   - *Neon green arrows/badges on green (`world`)* on Moy Night (`#00e631` rim +
     arrow) and Moy Day (`+`/`-` coin badges on `#a4e6d5`).
   - *Dark-indigo Moy and blue `fall` arrow on dark blue (`move`)* on Moy Night
     (`#293c62`), and low-contrast white dots on light blue in 320×240 light.

---

## 2. Theme Colour Roles and Exact Hex Table

Each theme answers one `look.junior` table with **8 entries** — six tile kinds
(`when`, `move`, `sound`, `look`, `world`, `time`), `play`, and `plate` (the
selected backing behind any multi-colour picture) — each a `(fill, edge, ink)`
triple.

**Music reuses the same six (zero extra palette):** chords `C → when`,
`F → move`, `G → world`, `Am → sound`. A beat wears its
chord's kind: on a light theme its `fill`, on a dark one a fill up to half way
to the `edge`, as far as the `ink` reads at 4.5:1, since eight
nearly black blocks had to be read to be told apart. The
beat playing is filled with the `edge`, in black or white ink, but where the
edge is the theme's own ink. Selected chord keeps its
own `fill` + a thicker `edge`; unselected chords tint 55% toward `fill`
so white notes never sit on white. Drum pads use `plate.fill` + `plate.edge`
dots. A switch that is on wears `play.fill` and `play.edge` with a white knob in
every theme; one that is off is an outline in `border` with an `ink_dim` knob.

| Role | Moy Night (`moy.json` dark) | Moy Day (`moy.json` light) | Blocks (`blocks.json`) | Contrast Dark | Contrast Light |
|---|---|---|---|---|---|
| **`when`** (C) | `#332a1c` / `#f2c15a` / `#eef0fb` | `#fde9b6` / `#b87a08` / `#15161d` | `#ffe37a` / `#1a1530` / `#1a1530` | `#261e00` / `#ffe600` / `#ffffff` | `#fff2b3` / `#000000` / `#000000` |
| **`move`** (F) | `#192b47` / `#6eb8ff` / `#eef0fb` | `#cfe7ff` / `#1f6fd6` / `#15161d` | `#9ed6ff` / `#1a1530` / `#1a1530` | `#001d38` / `#38b6ff` / `#ffffff` | `#cce8ff` / `#000000` / `#000000` |
| **`sound`** (Am) | `#3a1f34` / `#f085b8` / `#eef0fb` | `#fad0e3` / `#c43576` / `#15161d` | `#ffb5a3` / `#1a1530` / `#1a1530` | `#330820` / `#ff7ac6` / `#ffffff` | `#ffd1e8` / `#000000` / `#000000` |
| **`look`** | `#2a224a` / `#b6a8f7` / `#eef0fb` | `#e2daff` / `#5c42d6` / `#15161d` | `#c7b5ff` / `#1a1530` / `#1a1530` | `#1e1238` / `#d9a6ff` / `#ffffff` | `#e5d4ff` / `#000000` / `#000000` |
| **`world`** (G) | `#15302c` / `#58d6a8` / `#eef0fb` | `#c4eedd` / `#137a56` / `#15161d` | `#9ce8c7` / `#1a1530` / `#1a1530` | `#00291c` / `#4dffb8` / `#ffffff` | `#c4f5e0` / `#000000` / `#000000` |
| **`time`** | `#38231c` / `#f29663` / `#eef0fb` | `#fbd6bd` / `#c45318` / `#15161d` | `#ffcca6` / `#1a1530` / `#1a1530` | `#331700` / `#ff9d47` / `#ffffff` | `#ffcfa8` / `#000000` / `#000000` |
| **`play`** | `#2aa86e` / `#58d6a8` / `#0b1a14` | `#18804c` / `#11633a` / `#ffffff` | `#7be0b4` / `#1a1530` / `#1a1530` | `#00b86b` / `#ffffff` / `#000000` | `#13804c` / `#000000` / `#ffffff` |
| **`plate`** | `#2b2a58` / `#b6a8f7` / `#eef0fb` | `#e6e4fb` / `#4c3fd6` / `#15161d` | `#ede5ff` / `#6a2cff` / `#1a1530` | `#1f1c00` / `#ffe600` / `#ffffff` | `#fff2b3` / `#000000` / `#000000` |

**Taste choice — Play button ([play_options.png](junior_colour/play_options.png)):**
- **Option A (Recommended): calm, theme-tuned green** (`#2aa86e` Moy Night,
  `#18804c` Moy Day, Blocks' own mint `#7be0b4` with 2 px `#1a1530` outline).
  Keeps the universal "green = Go" cue for pre-readers across every theme while
  stepping back behind the running game.
- **Option B: theme accent / Blocks coral** (`#b6a8f7`, `#4c3fd6`, Blocks'
  `look.tiles.play` coral `#ff6b4a`). Maximum chrome harmony, but Play shares
  its hue with selection/focus on Moy themes and loses the instant "Go" colour
  on handhelds.

---

## 3. Fallback Rule (Themes Without `look.junior`)

Any user or custom theme already supplies `surface`, `ink` and `value`
(`native/moy_ui/themes/*.json`). Mixing fixed hue anchors into the theme's own
`surface` and `ink` makes every custom theme (warm parchment, forest, sepia,
OLED black) harmonize automatically. The rule is `junior_colors` in
`runtime/shell/chrome.py`: a tile's fill is its anchor mixed lightly into the
surface, its edge the anchor nearer the ink (nearer white on a dark theme), its
ink the theme's own; Play is a green mixed the same way with black or white on
it, whichever reads better; the plate is the theme's `value` mixed into the
surface. An entry a theme names badly, or in part, is derived the same way and
the others stay. A custom theme with a picked accent or tint keeps its source's
tiles and Play and derives the plate.

---

## 4. Verification and Minimal Picture Adjustments

**Contrast, RGB565 and colour-blind checks** are
`tests/test_junior_colours.py`, over every theme of ours and two that say
nothing: `ink` on `fill` at least 4.5:1, and the six kinds apart in fill and
edge on the panel's RGB565, to full colour vision and to protanopia,
deuteranopia and tritanopia (Viénot). Meaning never rests on colour alone:
triggers sit left of `→` with key/clock/bump shapes, actions sit right of `→`
with distinct pictograms, and chords carry `C`/`F`/`G`/`Am` labels.

**Minimal picture changes (3 small tweaks; child sprites untouched):**
1. **Number dots under `move` / `time` tiles** (`runtime/editors/junior.py`):
   draw dots using the tile's `ink` (instead of fixed light grey/white) so dots
   read cleanly on both light pastel and dark well fills.
2. **Speaker sound-wave arcs (`pic_sfx`)**: the 3 wave arcs take the tile's
   `ink` instead of bare pink, dark on a light tile and light on a dark one, so
   they never vanish against `sound`'s fill.
3. **White music note (`pic_music`)**: no art redraw needed once unselected
   chord buttons carry the 55% chord tint instead of pure `#ffffff`.
4. **A picture's coloured part under a black edge** (Blocks, Contrast's light
   mode): an arrow or a ground line the picture draws in the tile's `edge` takes
   the `surface` where that edge is the ink of its own outline.
