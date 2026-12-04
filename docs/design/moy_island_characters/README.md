# Moy Island character model sheets

Vector cutout rigs, 16x16 pixel sprites, 8x8 micro-icons, and a shared-scale
line-up for all seven Moys described in `docs/design/moy_island_story_2026-12.md`:
Moy (the helper) plus the five island guardians and Cog (Sky Lab). Every
character shares the canonical 16x16 body and top-right notch of the `"moy"`
sprite in `runtime/shell/chrome.py` (Moy sits at 0.88x scale in the vector
line-up as the smallest Moy), and none has arms (owner, 2026-12-04): a Moy acts
with hops, leans and body bumps, and its prop rides on its back
(`part-back-prop`).

## Files

| File | Contents |
|---|---|
| `index.html` | Self-contained browser model sheet with live SVG/CSS idle animations (bob, blink, secondary motion), silhouette toggle, cutout part explode toggle, and animated pixel walk previews |
| `lineup.svg`, `lineup.png` | All seven Moys side by side at shared scale: vector cutout rigs, pure black silhouettes, 16x16 pixel sprites at 4x and 1x, and 8x8 icons |
| `pixel_sprites.png` | Combined 4x and native 1x showcase of all seven characters' 16x16 frames (`idle`, `walk1`, `walk2`, `happy`, `sad`) and 8x8 icons |
| `moy.svg`, `moy.png`, `moy_sprites_1x.png` | Moy (lavender helper): front cutout rig, 3/4 view, 4 expressions, 3 story poses, and raw 1x sprite strip |
| `zip.svg`, `zip.png`, `zip_sprites_1x.png` | Zip (red, Brick Valley): sweatband, smoking sneakers, sprint/skid/wait poses, and 1x strip |
| `chill.svg`, `chill.png`, `chill_sprites_1x.png` | Chill (blue, Chord Cove): oversized shades, double-shades/groove/soaked poses, and 1x strip |
| `doodle.svg`, `doodle.png`, `doodle_sprites_1x.png` | Doodle (yellow, Paint Peak): beret, paintbrush, paint-splatter/camera-splat/grey poses, and 1x strip |
| `boom.svg`, `boom.png`, `boom_sprites_1x.png` | Boom (green, Foley Theatre): giant headphones, shout/whisper/holding-silence poses, and 1x strip |
| `grim.svg`, `grim.png`, `grim_sprites_1x.png` | Grim (black, Maze Meadow): spiky hood, tattered hem, plush-bunny poses, and 1x strip |
| `cog.svg`, `cog.png`, `cog_sprites_1x.png` | Cog (orange, Sky Lab): round goggles, wrench, blueprint/wrench/overthinking poses, and 1x strip |

## Palette (MOY64)

All vector fills and pixel sprites use exact indices from `MOY64_RGB` in
`device/device_canvas.py`:

| Character | Body | Band / feet | Shine | Accents & outfit |
|---|---|---|---|---|
| **Moy** | `13` (`#83769c`) | `2` (`#7e2553`) | `6` (`#c2c3c7`) | `7` (`#fff1e8`), `0` (`#000000`) |
| **Zip** | `8` (`#ff004d`) | `2` (`#7e2553`) | `14` (`#ff77a8`) | `7` (`#fff1e8`), `10` (`#ffec27`), `6` (`#c2c3c7`) |
| **Chill** | `12` (`#29adff`) | `1` (`#1d2b53`) | `21` (`#a1d1e6`) | `0` (`#000000`), `27` (`#a1e6e6`) |
| **Doodle** | `10` (`#ffec27`) | `9` (`#ffa300`) | `7` (`#fff1e8`) | `14` (`#ff77a8`), `2` (`#7e2553`), `12` (`#29adff`), `8` (`#ff004d`), `11` (`#00e436`), `4` (`#ab5236`) |
| **Boom** | `11` (`#00e436`) | `3` (`#008751`) | `19` (`#aee6a1`) | `9` (`#ffa300`), `10` (`#ffec27`), `5` (`#5f574f`) |
| **Grim** | `55` (`#292929`) | `54` (`#393d47`) | `51` (`#585d6b`) | `5` (`#5f574f`), `10` (`#ffec27`), `14` (`#ff77a8`) |
| **Cog** | `9` (`#ffa300`) | `4` (`#ab5236`) | `15` (`#ffccaa`) | `6` (`#c2c3c7`), `5` (`#5f574f`), `27` (`#a1e6e6`), `12` (`#29adff`) |

## Cutout SVG part names

Each character rig (`<g id="char-<name>">`, `<g class="moy-rig">`) is built in
a shared `160x160` coordinate space (10x the 16x16 pixel grid) from independent
`<g>` layers ordered back to front for cutout animation:

- `part-back-prop` — rear prop (`zip` sneaker smoke, `doodle` paintbrush, `grim` peeking bunny, `cog` wrench)
- `part-feet` — `part-foot-left` and `part-foot-right` (standard feet, Zip's sneakers, Chill's tapping foot, Grim's cloaked feet)
- `part-body` — canonical notched body, bottom band, top-left shine, and Doodle's splatters
- `part-eyes` — `part-eye-left` (`part-pupil-left`) and `part-eye-right` (`part-pupil-right`)
- `part-mouth` — swappable mouth shapes
- `part-outfit` — `part-sweatband`, `part-sunglasses` (`part-sunglasses-mini`), `part-beret`, `part-headphones`, `part-hood`, or `part-goggles`
- `part-front-prop` — foreground story props (Moy's cloth/button, Chill's notes/splash, Doodle's camera splat, Boom's sound waves, Grim's hugged bunny, Cog's blueprint/gears)
