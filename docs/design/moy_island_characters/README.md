# Moy Island character model sheets

Vector cutout rigs, 16x16 pixel sprites, 8x8 micro-icons, and a shared-scale
line-up for all seven Moys described in `docs/design/moy_island_story_2026-12.md`:
Moy (the helper) plus the five island guardians and Cog (Sky Lab). Every
character shares the canonical 16x16 body and top-right notch of the `"moy"`
sprite in `runtime/shell/chrome.py` (Moy sits at 0.88x scale in the vector
line-up as the smallest Moy), and none has arms (owner, 2026-12-04): a Moy acts
with hops, leans and body bumps, and its prop rides on its back
(`part-back-prop`).

Grim is a black-hat hacker in a tilted wide-brim black hat, with the plush
bunny hidden inside it (owner, 2026-12-04): the spiky hood and ragged hem it
replaced lost their detail below 3 px, while the brim still reads at 8 px as a
flat line wider than the body under a crown bump.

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
| `grim.svg`, `grim.png`, `grim_sprites_1x.png` | Grim (black, Maze Meadow): a black-hat hacker in a tilted wide-brim black hat and a straight hem, the hat acting (brim-down sulk, hat pop), the bunny-under-the-hat poses, and 1x strip |
| `cog.svg`, `cog.png`, `cog_sprites_1x.png` | Cog (orange, Sky Lab): round goggles, wrench, blueprint/wrench/overthinking poses, and 1x strip |
| `pixel_rig.py`, `pixel/` | The pixel character library: one parametric rig that draws all seven Moys at three sizes (below) |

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
| **Grim** | `55` (`#292929`) | `54` (`#393d47`) | `51` (`#585d6b`) | `10` (`#ffec27`); hat: crown `55`, brim `54`, band `51`; bunny `14` (`#ff77a8`), `15` (`#ffccaa`), `7` (`#fff1e8`), `2` (`#7e2553`) |
| **Cog** | `9` (`#ffa300`) | `4` (`#ab5236`) | `15` (`#ffccaa`) | `6` (`#c2c3c7`), `5` (`#5f574f`), `27` (`#a1e6e6`), `12` (`#29adff`) |

## Cutout SVG part names

Each character rig (`<g id="char-<name>">`, `<g class="moy-rig">`) is built in
a shared `160x160` coordinate space (10x the 16x16 pixel grid) from independent
`<g>` layers ordered back to front for cutout animation:

- `part-back-prop` — rear prop (`zip` sneaker smoke, `doodle` paintbrush, `grim` plush bunny under the hat, `cog` wrench)
- `part-feet` — `part-foot-left` and `part-foot-right` (standard feet, Zip's sneakers, Chill's tapping foot)
- `part-body` — canonical notched body, bottom band, top-left shine, and Doodle's splatters
- `part-eyes` — `part-eye-left` (`part-pupil-left`) and `part-eye-right` (`part-pupil-right`)
- `part-mouth` — swappable mouth shapes
- `part-outfit` — `part-sweatband`, `part-sunglasses` (`part-sunglasses-mini`), `part-beret`, `part-headphones`, Grim's `part-hem` and `part-hat` (`part-hat-crown`, `part-hat-band`, `part-hat-brim`), or `part-goggles`
- `part-front-prop` — foreground story props (Moy's cartridge/button, Chill's notes/splash, Doodle's camera splat, Boom's sound waves, Cog's blueprint/gears)

## Pixel character library

`pixel_rig.py` defines the seven Moys as data over one shared parametric rig and
writes `pixel/`. A frame is a pose description (`pose()`: a dict of rig
parameters), and each size is a renderer of that description, so a pose added
to a character exists at every size:

| Size | Body grid | Sheet | What it carries |
|---|---|---|---|
| `close` | 32x32: the canonical 16x16 body doubled (notch 8x8, 2 px outline) | `<name>_close.png` | The master: pupils that look, brows, the full mouth set, every accessory shape. Film close-ups are whole-number upscales of it |
| `wide` | 16x16: the canonical body; Moy's idle is `chrome.py`'s `"moy"` icon pixel for pixel | `<name>_wide.png` | The same silhouette and colours, a 2x2 eye with a 1 px pupil, a 5 px mouth set |
| `far` | 8x8: the micro-icon body | `<name>_far.png` | Silhouette, body colour and one accessory cue; one-pixel eyes |

Each sheet is an indexed PNG over MOY64 (`MOY64_HEX`, the bytes of
`device/device_canvas.py`'s `MOY64_RGB`), index 64 transparent, one row per
named pose, frames left to right in uniform cells. A character that needs more
room than its size's cell takes `headroom` rows on top (Grim, for the bunny
under the lifted hat; Doodle at 32 px, for the popped beret) or `margin` columns on both sides (Zip's streaming ties,
Doodle's brush at 16 px); the body sits where the size puts it, on the ground
line moved down by the headroom. `pixel/sheets.json` gives, per character and
size, the sheet's `cell` and `ground_y`, then each row's pose name and per
frame: its `hold` in
12 fps ticks, `anchor` (the feet's ground point; on the cell's ground line for a
`grounded` frame, the feet's bottom for an airborne one), `body` (the body box),
`prop_tip` for a frame that carries a prop (Cog's wrench head, Doodle's brush
tip, Moy's cartridge), and `contact` for a body tap: on a `press` row's contact
frame, the front corner a button's cap top meets (the cell point just below the
front-most body column). `<name>_review.png` is an RGB
review sheet at x6: the vector front view cropped from `<name>.png` beside the
three idles, then every pose row at all three sizes with its ground line and
anchor tick. `lineup_review.png` stands the seven close idles on one ground
line over the vector line-up from `lineup.png`.

The rig's parameters, applied the same to every character:

- `facing` (+1 right, the notch side; -1 mirrors the whole sprite, notch
  included) and `view` (`front`, or `back`: no face, notch mirrored).
- `sq`: squash (-) and stretch (+) in whole close pixels, width traded for
  height (`W - sq`, `H + sq`); `lean`: the top of the body sheared by whole
  pixels toward the facing side, the feet unsheared (the top corner's rows carry
  the whole lean, the bottom corner's none, and the rows between step evenly); `lift` with `planted`
  (feet stay on the ground) or not (feet ride with the body); `x`: a whole-sprite
  offset for a step or a shake. Smaller sizes take these amounts halved or
  quartered, rounded half away from zero.
- `feet`: `stand`, `walk_a`, `walk_b`, `pass_l`, `pass_r`, `run_a`, `run_b`,
  `skid`, `sit`, `dangle`, `tuck`. `sit` rests the body a little above the
  ground (`sit_proud`) with exactly two closed boots overlapping its bottom in
  front, soles on the ground, and the bottom band whole between them; at `far`
  it draws no feet and a flat bottom (owner, 2026-12-05: a seated Moy has two
  feet, never four stubs).
- `eyes`: `open`, `blink`, `half`, `wide`, `squint`, `happy` (closed, arched
  up), `closed`, `angry`, `worried`; `look` and `look_r` (each eye's gaze,
  -1..1 per axis, in screen space; a `wide` eye looking up puts its pupil on
  the white's top row); `x_face_dy` moves the eyes, brows and mouth down (up
  when negative) on the body, close px: the face tipped up to look up or down
  to look down; `brows`: `none`, `flat`, `raised`,
  `angry`, `worried`, `skeptical`; `mouth`: `smile`, `grin`, `flat`, `o`, `O`,
  `teeth`, `frown`, `tongue`, `tremble`, `smirk`, `yell`, `bellow`, `none`;
  `sweat` (a drop, never a block: a point on top over a white belly with a blue
  shade, beside the head; `x_sweat_dy` slides it down), `blush`.
- `x_rot`: the drawn frame turned 1..3 quarter turns counter-clockwise on the
  pixel grid (the rig's own pixels, never resampled), standing on the same bottom
  row, for a tumble's sideways and upside-down frames.
- Per character (`x_` parameters): Zip's `x_ties`, the headband's two cloth
  ends (white with the band's yellow stripe) trailing back from a knot behind
  the head, each state a pixel pattern (`ZIP_TIES`, `ZIP_TIES_WIDE`) with ends
  of unequal length and nothing that points up like fingers or hangs like an
  arm: `rest`, `trail` and `flutter` stream back; `perk`, `taut` (pulled level
  on a drive), `flick` (the upper end kicked a pixel up the frame after a slam)
  and `droop` (hanging from the knot) are the short states, 4 px ends shorter
  than the head is tall, for the poses beside another character; `trail` on
  its own when running or leaning hard; at 16 px the ties are 2–3 px; Chill's
  `x_glint` and `x_tap` (the tapping foot: 1 resting, 2 toe lifted); Doodle's `x_brush` (`back`, `dab`,
  `none`), `x_grey` (the drained palette) and `x_beret_up` (the beret popped up
  off the head); Boom's `x_flap` (headphones
  lifted off the head); Grim's `x_hat` (`on`, `sink`, `down`: the brim over
  the eyes, `pop`: off the head, `lift`, `perch`: balanced on the bunny's ears)
  and `x_bunny` (1..3: the ears up through the crown; `reveal`: the whole plush
  bunny sitting on Grim's head); Cog's `x_goggles` (`up`, `down`) and `x_wrench`
  (`back`, `tilt`, `reach`, `none`); Moy's `x_cart` (the cartridge carried on its head) with `x_cart_dx` and
  `x_cart_dy` (the cartridge slid along or lifted off the head). A row whose
  frames set `x_only` draws a detached prop alone: Zip's `puff`, Moy's `cart`, Cog's `wrench` (its
  first frame the same pixels as the wrench on the idle Cog's back, then turning flat about its handle's end,
  `prop_base`).

Every character has the common rows `idle`, `blink`, `hop` (5: anticipation
squash, rise stretch, apex, land squash, settle), `walk` (4), `run` (4),
`lean_left`, `lean_right`, `bump`, `sit`, `look_up`, `happy`, `surprised`,
`worried`, `angry` and `sad`, then its own:

| Character | Signature rows |
|---|---|
| Moy | `carry` (a cartridge balanced on its head, a breath), `carry_hop`, `carry_walk`, `carry_walk` (eyes ahead on where it is going), `slot` (ready, a rear-back held 5, the drive that slides the cartridge forward off the head, the contact with the cartridge gone, the recoil, the grin, a smile at the slot), `cart` (the cartridge alone: a yellow shell with two grip ridges at its top end, a framed picture label and a connector tab, 16×10 at 32 px), `glance` (a look round and a grin), `play` (eyes up on a game above it, a breath), `nudge` (a lean away, then the body driven back into a joystick behind it and held 2, the release), `nudge_hm` (the same nudge, puzzled), `wait_up` (a worried wait, eyes up), `sleep`, `tumble` (7: a backward roll in quarter turns onto the seat of its body), `dazed_sit`, `eye_contact` (no smile: a worried turn to the lens), `sad_rise`, `sad_walk`, `sad_look_up` (getting up, shuffling and a long look up with one sag, all sad), `idea_shrug` (a small brightening, then the body's shrug), `lens_smile`, `terror` (8: a pop of terror after each slam and a shiver between, the sweatdrop sliding), `determined_nod` (level brows over a flat mouth, then the determined smile), `curious`, `hope_up` (a hopeful stretch up, the body taller: brows up and a small mouth, then worried brows; no smile), `slump` (a deep sag), `frozen` (popped eyes, raised brows, an open mouth and a sweatdrop held 6, then a tremble), `wary` (worried brows, flat mouth, one blink), `track` (wide eyes following something falling), `sit_watch` (seated: sees something come, lifts as it passes, follows it, looks down at it), `sit_track` (seated: follows something going away to the right, then stares after it), `droop_sit`, `droop_breathe` |
| Zip | `skid`, `impatient` (9: a flat stand, then an airborne and a landed frame for each of four stages: flat squint, furrowed brows with a tight mouth, gritted teeth, crossed eyes with teeth, sweat and a shake), `hope_up` (a stretch up with the grin), `side_eye` (half-lidded, one brow up), `harden` (brows down, mouth tight), `press` (ready, rear back, strike, contact held 2, rebound, squint; the ties `perk` on the rear-back, `taut` on the strike and contact, `flick` the frame after), `feral_press` (rear and contact alternating, two crazed faces, the ties `flick` and `taut` in turn), `tense` (a wide-eyed freeze leaning in, ties `perk`), `relief` (the exhale and sag, ties `droop`), `twitch` (wide, squint, crossed), `panic_lean`, `run_panic` (the run with a panicked face), `recoil` (leaning back from a burst, ties `droop` then `perk`), `shiver_watch` (ties `perk`), `hop_down` (a panicked hop off a seat: crouch, spring with a trembling mouth, tuck with a small *o*, land, settle), `gulp` (a stare, the swallow's stretch and squash), `wary_up` (a worried look up), `guilty`, `guilty_dart` (eyes darting, the sweatdrop sliding), `lock_on` (eyes locked down on the button, ties `perk`), `hyped`, `puff`, `watch` (eyes up on a game, grinning, a breath), `watch_huh` (the same, the grin gone), `wait_up` (a flat wait, eyes up), `watch_hop` (a bounce with the grin) |
| Chill | `lounge`, `foot_tap`, `cool_nod`, `glint`, `moved` |
| Doodle | `paint_dab`, `gasp`, `glare`, `spin` (front, edge-on with the brush hidden, back with the brush up its back, edge-on, front: nothing juts like an arm), `grey_idle`, `grey_check` (looking down at its grey self: pupils low, the face low on the body, leaning forward), `grey_gasp` (the beret popping up), `grey_glare` (two frames, a furious huff), `grey_spin`, `starry` |
| Boom | `inhale`, `bellow`, `look_up_hush`, `whisper`, `walk_glum` (a walk with a puzzled flat face), `frown_up` (a frown up), `spent` (panting), `hush_blink` (a blink keeping the hushed look up); the look-ups (`look_up_hush`, `frown_up`, `hush_blink`) carry the face tipped up the body |
| Grim | `stare`, `glare`, `smirk`, `turn_away` (the smirk kept through the turn), `away_ears` (walking away, back view, the bunny's ears rising through the crown), `bunny_peek` (ears up through the hat), `deep_sigh`, `sulk` (brim over the eyes), `hat_pop`, `bunny` (the hat pops up and perches on the ears of the bunny sitting on Grim's head) |
| Cog | `march`, `bump_drive` (a bump with a real rear-back: stretch back, wind-up squash, the drive and its contact, follow-through, settle), `freeze`, `tap_up` (three hop-tilts bringing the wrench up), `tap_back` (a crouch and a hop tilting back, the wrench head up behind it), `tap_back_wide` (the same with the freeze's wide eyes), `shrug`, `watch_fall` (looking down after the dropped wrench), `shrug_bare` (rise, drop, brows up, mouth flat), `bare_drop` (a hop down landing in a squash), `bare_look_up` (wide eyes up), `bare_watch` (the four without the wrench), `go_on`, `search_up` (a look up sinking over three frames: raised, worried, frowning), `stays_slump`, `goggles_down`, `thinking`, `track` (wide eyes following something going away to the right, then a stare after it), `point` (a lean toward something on the ground at its front, beaming), `wrench` |

No Moy has arms: a pose acts with the body, and a prop rides on the back and
moves only with it. One vector signature pose draws an arm (Moy's "One-Hand
Stop"); the pixel library has no counterpart for it.

The cold-open animatic (`docs/design/moy_island_look/`, script
`docs/design/moy_island_coldopen_script_2026-12.md`) draws every character
from these sheets:
its `build_assets.py` copies `pixel/` into the look's `layers/` and its
`index.html` picks frames by row name and places them by anchor.

Regenerate from this folder with `python3 pixel_rig.py` (stdlib and Pillow,
deterministic). `tests/test_moy_island_pixel_rig.py` rebuilds it in memory and
holds the committed sheets and `sheets.json` to it, every pixel to a MOY64
index, every character to the common rows at every size, every cell to its
size's cell grown only by the character's headroom and margin, every grounded
anchor to the ground line, and the 16 px Moy to `chrome.py`'s icon.
