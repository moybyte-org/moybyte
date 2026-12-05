# Moy Island — Cold Open Storyboard & Animatic

Storyboard (10 panels at native `320×240`) and timed 40-second browser animatic
for the opening of `docs/design/moy_island_story_2026-12.md`. Every panel uses
the approved cutout rigs from `docs/design/moy_island_characters/` at their
real proportions (Moy at `0.88×` relative to the guardians) and exact MOY64
colours from `device/device_canvas.py`. Sound is shown as on-screen captions
only.

## Files

| File | Contents |
|---|---|
| `index.html` | Self-contained 40.0 s timed animatic (`320×240` stage with `1×`/`2×`/`3×` scale, Play/Pause, timeline scrub, shot-jump pills, caption toggle, HUD toggle, and Exit overlay) |
| `contact_sheet.png` | All 10 storyboard panels in a `2×5` contact sheet |
| `panel_01.png` – `panel_10.png` | Individual `320×240` storyboard panels with beat title, duration, camera note, and sound caption |
| `tools/render_storyboard.py` | Re-renders all 10 `320×240` panels and `contact_sheet.png` from `index.html` and smoke-tests the interactive controls |

## Shot list (40.0 s total)

All storyboard frames are rendered from vector cutout rigs. The final column
states which elements become pixel sprites (`16×16` characters, `8×8` tiles)
when the cutscene runs in the console engine.

| # | Time | Dur | Beat | Characters | What moves | Camera & sound caption | Pixel sprites vs vector/primitives in-engine |
|---|---|---|---|---|---|---|---|
| 01 | `0.0–3.5s` | 3.5s | Sunrise over Moy Island | Zip | Sun rises, water sparkles drift, birds flap; Zip streaks L→R then R→L across the ridge | Wide establishing, static · `[birds chirping... WHOOSH! ...WHOOSH!]` | **Pixel sprites:** Zip (`16×16` sprint + `8×8` smoke puffs), `8×8` flapping birds. **Primitives/layer:** banded sunrise sky, island hill, castle silhouette |
| 02 | `3.5–8.0s` | 4.5s | Moy Plays Moy's Jump | Moy | Moy bobs in rhythm with a tiny controller, pupils track the screen, quick 120 ms blink; mini Moy's Jump hops, grabs coin, heads for flag | Medium two-shot · `[boing! ding! 8-bit chiptune humming...]` | **Pixel sprites:** mini Moy's Jump (`8×8` Moy, coin, flag, brick/grass tiles on screen), floating music note. **Cutout/Image:** Moy (`Image` or `2×` `16×16` sprite), Game Machine chassis |
| 03 | `8.0–11.5s` | 3.5s | Zip From the Wrong Side | Moy, Zip | Moy keeps playing; Zip skids in from the right edge (wrong side) in sneaker smoke, grins at the big red button | Medium, slight push-in · `[SKRRRT! *sneaker smoke*]` | **Pixel sprites:** mini Moy's Jump on screen, Zip skid smoke puffs. **Cutout/Image:** Moy, Zip, Game Machine |
| 04 | `11.5–14.5s` | 3.0s | The Big Red Button | Zip, Moy | Zip slams the big red button down, warning lights flash, Zip streaks off left; shocked Moy peeks up from bottom-left | Tight close-up, snap zoom · `[KLUNK! BEEP-BEEP-BEEP! zip!]` | **Pixel sprites:** impact stars, smoke puffs. **Primitives/Image:** oversized button & hazard base (`rect`/`tri`), large close-up Zip & Moy cutouts (`sspr` or `.moyimg`) |
| 05 | `14.5–18.5s` | 4.0s | Kaboom! Five Parts Fly | Moy | Machine wobbles and inflates, screen glitches to static, starburst explosion shakes frame, Moy tumbles back, 5 glowing parts arc to the 5 zones | Wide hill, camera shake · `[WOBBLE... KAAA-BOOM! fwoosh x5!]` | **Pixel sprites:** `16×16` Moy tumble, five `8×8` glowing part icons, smoke puffs. **Primitives:** starburst `circ`, dotted parabolic trails, island hill |
| 06 | `18.5–22.5s` | 4.0s | Five Zones Go Wrong | — | 5-panel montage: Meadow tiles shuffle, Cove waves/fish reverse, Peak drains to grey, Theatre mutes with red `×`, Valley roads curl like spaghetti | 5-panel island montage · `[bzzt! ...dlrow olleh... glug... (silence)... sproing!]` | **Pixel sprites/tiles:** `8×8` maze tiles, backwards `8×8` fish & notes, muted speaker icon. **Primitives:** clipped (`clip`) 5-box grid, grey drain `rect`, curled road `line`/`circ` |
| 07 | `22.5–27.0s` | 4.5s | Zip, Chill & Doodle | Zip, Chill, Doodle (grey) | 3-way split: Zip bounces impatiently at crater; Chill lounges coolly while backwards fish arcs behind; grey Doodle quivers with steam | 3-way comic split · `[tap-tap-tap \| *cool sigh* \| *grey paint splat!*]` | **Pixel sprites:** crater smoke, backwards fish, steam puffs. **Cutout/Image:** Zip, Chill, grey-remapped Doodle (`pal` remap of Doodle's sheet or grey `.moyimg`) |
| 08 | `27.0–31.0s` | 4.0s | Boom & Grim | Boom, Grim | 2-way split: Boom shouts "WHAT?!" with shockwave rings, left panel shakes and a cloud drops with a thud; Grim deadpans "good." and retreats into doorway past peeking pink bunny | 2-way split, left shakes · `[WHAT?! *THUD* (cloud falls) \| "...good." *click*]` | **Pixel sprites:** falling cloud, peeking pink plush bunny (`16×16`). **Cutout/Image:** Boom, Grim. **Primitives:** shockwave `circb`, doorway `rect`, speech bubbles |
| 09 | `31.0–35.5s` | 4.5s | Moy's Shrug ("I'll go.") | Moy | Cracked Game Machine smokes with static screen; Moy glances at it, turns to camera, quick blink, shrugs with a Moy's Jump thought bubble | Medium close-up, slow push-in · `[...fizzle... *tiny sigh* ... "I'll go."]` | **Pixel sprites:** mini Moy's Jump inside thought bubble, rising smoke puffs. **Cutout/Image:** Moy, cracked Game Machine |
| 10 | `35.5–40.0s` | 4.5s | The Island Map Opens | Moy | Ocean sparkles drift, castle smokes, 4 greyed zones sit idle; Maze Meadow pulses with concentric yellow rings and tiny Moy hops beside it | Top-down map, beacon pulse · `[ping! ping! (adventure motif starts)]` | **Pixel sprites:** `8×8` Moy map icon, `8×8` zone badges, castle tile. **Primitives/layer:** pre-rendered island map (`make_layer`), pulsing `circb` beacon |

## In-engine version (320×240 and P4 1024×600)

### Assets needed

- **One shared `128×128` sprite sheet (`sprites.moygfx`)** carrying:
  - The six `16×16` character rigs (`moy`, `zip`, `chill`, `doodle`, `boom`, `grim`) in 2–3 key frames (`idle`, `action`, `blink`), using `pal()` to turn Doodle grey in Shot 07 with zero extra sheet space.
  - Mini Moy's Jump `8×8` tiles (tiny Moy, grass, dirt, brick, coin, flag) — reused directly from `system_carts/moybyte.moys_jump.moy/`.
  - `8×8` props: five glowing part icons, smoke puffs, birds, backwards fish, music notes, muted speaker, pink plush bunny, and map badges.
- **Pre-rendered backdrops (`make_layer` / `images/*.moyimg`)**:
  - Castle terrace (`320×240`), sunrise island (`320×240`), Game Machine intact & cracked (`128×160` `.moyimg` with colorkey), and top-down island map (`320×240`) so heavy backgrounds blit in one `draw_layer` / `background` call per frame.
- **Optional large close-up cutouts (`images/*.moyimg`)** for Shots 04, 07, 08, and 09 if the cutscene keeps the cartoon vector look at close range rather than `sspr`-scaling the `16×16` sprites.

### Draw verbs per shot (Moybyte cart API, `docs/moy_cart_api.md`)

- **Shot 01:** `draw_layer(sunrise_bg)`, `rect` (ocean sparkles), `spr` (birds, Zip at `scale=2`, smoke puffs), `line` (speed streaks).
- **Shot 02 & 03:** `background(terrace_img)`, `spr(machine_img, ...)`, `clip(screen_rect)` + `rect`/`spr` for live mini Moy's Jump, `clip()`, `spr` for Moy, controller, Zip, smoke puffs; `camera()` for slight push-in/shake.
- **Shot 04:** `cls`, `line` (radial burst), `rect`/`tri` (machine side, hazard base, big red button), `sspr` or `spr(closeup_img)` for Zip and shocked Moy, `camera(shake_x, shake_y)`.
- **Shot 05:** `cls`, `oval`/`rect` (island hill, castle), `sspr` (squashing/stretching Game Machine during wobble/inflate), `circ` (starburst), `spr` (tumbling Moy, 5 glowing parts), `pix`/`line` (dotted arcs), `camera(shake_x, shake_y)`.
- **Shot 06:** `cls(0)`, five `clip(x, y, w, h)` panels using `map` (shuffling Maze Meadow), `spr` (backwards fish, muted speaker), `rect` + `fillp` (Paint Peak grey drain), `line`/`circ` (Brick Valley spaghetti), `rectb` (white panel borders).
- **Shot 07:** `cls(0)`, three `clip()` columns; `pal()` remaps Doodle's indices (`10→6`, `9→50`, `14→50`, `2→51`, `12→51`, `8→5`, `11→50`, `4→5`) to MOY64 greys before drawing Doodle; `spr` for Zip, Chill, Doodle, fish, steam.
- **Shot 08:** `cls(0)`, two `clip()` halves; left half uses `camera(shake_x, shake_y)` + `circb` (shockwaves) + `spr` (Boom, falling cloud); right half uses `rect` (doorway mask), `spr` (Grim, pink bunny), `print("good.", ...)`.
- **Shot 09:** `background(gloomy_terrace)`, `spr(machine_broken_img)`, `spr(moy_img)`, `rect`/`circ` (thought bubble + mini Moy's Jump), `pal` / `clip` for screen static.
- **Shot 10:** `background(island_map_img)`, `circb` (pulsing Maze Meadow beacon), `spr` (bouncing `8×8` Moy icon, zone badges, rising castle smoke), `print` for zone labels.

### Scaling from `320×240` (T-Deck) to `1024×600` (ESP32-P4)

- **As a standard game cart (`320×240` logical canvas):** the cutscene authors once at `320×240` and runs identically on T-Deck, CoreS3, Guition S3, and P4. On the P4's `1024×600` panel, the console's PPA presenter scales the `320×240` frame cleanly (integer `2×` = `640×480` centered, or `2.5×` aspect-fit = `800×600` with `112 px` black pillarboxes) with no reflow and zero extra art.
- **As a responsive app/shell intro (`_layout(w, h, fs)`):** keep the `320×240` cartoon stage at integer `2×` (`640×480`) centered in the `1024×600` frame, placing the Skip/Exit affordance and optional captions in the `60 px` bottom band so nothing ever overlaps the art on P4.

## Open questions for the owner

1. **Vector `.moyimg` close-ups vs scaled `16×16` sprites:** in Shots 02–04 and 07–09, should the in-engine cutscene draw pre-rasterised cartoon `.moyimg` cutouts (matching the vector storyboard) or `2×`–`3×` scaled `16×16` pixel sprites (smaller flash footprint, more retro)?
2. **Speech bubbles in Shot 08:** Boom's `"WHAT?!"` and Grim's `"good."` use tiny one-word comic bubbles here. Should the in-engine version keep those two visual comic words, or replace them with pure icon/gesture comedy (`!?` burst for Boom, thumbs-down / door-slam for Grim) to stay 100% wordless for 4-year-olds?
3. **Skip / Exit behaviour on first boot:** should pressing any button (or a dedicated Skip/Exit corner button) jump straight to the pulsing island map (Shot 10), or should the very first cold open require holding Exit for 0.5 s so a toddler doesn't accidentally skip it?
4. **Caption strip on device:** the animatic shows sound captions because it has no audio. On the console (where real SFX and chiptune audio play), should captions be off by default with an accessibility toggle in Settings?
