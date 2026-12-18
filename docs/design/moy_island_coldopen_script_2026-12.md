# Moy Island Cold Open: Script & Shot List (2026-12)

Studio script, shot list, comedy timing notes, and derived asset list for the
Moy Island cold open — the first sequence a new child sees on launch.

- **Story authority:** `docs/design/moy_island_story_2026-12.md` (cold open
  revision, 2026-12-03).
- **Cast rigs, silhouettes, and `MOY64` colour assignments:**
  `docs/design/moy_island_characters/README.md`.
- **Visual pipeline, dual framing, indexed layers, colour cycling, and
  lighting policy:** `docs/design/moy_island_look/README.md` (prototype render
  in `docs/design/moy_island_look/screenshot_desk.png`).
- **Storyboard & stand-in animatic:** `docs/design/moy_island_coldopen_animatic/README.md`
  (live player in `docs/design/moy_island_coldopen_animatic/index.html`, contact
  sheet in `docs/design/moy_island_coldopen_animatic/boards.png`).

## Settled direction (owner, 2026-12-03)

- **Format & framing:** All-pixel-art diorama authored on the shared `384×240`
  indexed `MOY64` canvas (`340×200` desk cropped and 3× upscaled; `320×240`
  T-Deck native). Every primary action, face, button, and reaction stays
  inside the shared safe box (`x=38..348, y=26..214`).
- **Lighting:** Authored lighting per story beat via `MOY64` palette ramps,
  sky LUTs, and local tint halos — never the real-time clock.
- **Terrace & controls:** The opening wide uses a **grassy Castle Hill terrace**
  with carved stone steps overlooking the bay and five well-spaced zones; the
  Game Machine stays compact in Shot 01 because the camera moves onto the
  terrace for the shots after. The standalone red button pedestal is gone; the
  Game Machine's control-deck **A button** is the button Zip mashes.
- **The game from inside the screen:** Shots 02–05 are framed **from inside the
  machine looking out through the CRT screen**, the game drawn on the glass
  above the two, so Moy's and Zip's faces read huge while foreshadowing Grim's later reveal
  that the machine was already sick before Zip touched it.
- **No villain:** Trouble comes from character flaws; Grim only looks menacing.
- **Wordless for ages 4–8 (funny for adults too):** Zero on-screen text, zero
  spoken dialogue. Storytelling relies on pantomime, silhouette, non-verbal
  vocalisations, sound effects, music, and Moy's picture-only bubble.
- **Cadence:** **60.75 s** total runtime (**729 frames** on a 12 fps character
  grid; camera pans, shakes, particles, palette cycling and the boot
  animation update at native display cadence). The look viewer's Play all
  (`docs/design/moy_island_look/index.html`) runs this timeline with its
  sound; the stand-in animatic keeps the earlier `46.75 s` cut (Decision 16).

## Owner's notes on the built shots (owner, 2026-12-04)

The pixel shots in `docs/design/moy_island_look/` follow these; the pixel
detail of each is in `docs/design/moy_island_look/refine_brief_2026-12-04.md`
§0–§1.

- **Moys have no arms.** Every character in the film is a Moy, and a Moy acts
  with its body: a hop, a lean, a bump with its side or front (a *body tap*),
  a foot nudge, a squash-and-stretch shrug. A prop rides where the model sheet
  puts it (`part-back-prop`) and moves only with the body.
- **Close-ups are the same design, only bigger:** Shots 02–05 and 14 are
  whole-number nearest-neighbour upscales of the pixel library's `close`
  sheets, never separately drawn busts (Decision 4).
- **Colour sits between the original strong colours and the 2026-12-04 mute**
  (brief §3), and Zones 08–12 match Shot 01's richness.
- **Shot 14:** Cog taps the sockets with the wrench on its back.
- **Shot 15:** a long look at the empty crown; Moy does not shake itself off.
- **Shot 01 runs Zip's whole route,** so Zip crosses the island and bounces
  beside Moy to the cut.
- **Shot 14 was too fast:** `4.0 s`, one tap every `0.45 s` so each tap and
  its gem ghost reads, with room for the wrench slide-off and the shrug.
- **Shot 15: Cog stays, Moy leaves.** Cog stays under the crown (looking at
  it, then at Moy) and Moy's hop down the steps is the exit; `5.0 s`.
- **Shot 16 runs `2.75 s`, the length the viewer plays** ("it's fine to be
  longer").

## Owner's notes on the film (owner, 2026-12-05)

- **A press reads as cause and effect, every time.** A press is four parts on
  held 12 fps frames: anticipation (the Moy rears back), strike (its body
  drives at the button), contact (held 1–2 frames: the front corner on the cap,
  the cap down a third of its height or more, an impact star) and release (the
  cap springs back the frame the Moy lifts off). The cap is down only on contact
  frames, and the press's sound and its reaction land on that frame. A Moy
  never jumps on a button; it leans over and bonks the cap with the front
  corner of its body. When the presses get fast the anticipation shortens; the
  contact frame stays. Zip's `press` and `feral_press` rows in the library
  are these frames.
- **The blueprint unrolls as an action you can watch:** Cog bumps the roll, the
  roll travels along the grass laying the sheet behind it, runs out, and its
  last curl flips flat; the five-gem drawing on the flat sheet is the point of
  Shot 13.
- **The unroll's length is the joke:** "the unroll should be even longer in
  length so that we have the comical effect of it unrolling forever". The roll
  keeps one steady pace and its size well past the end of the plan, out of the
  frame and on across the island, while Moy and Cog follow it with their eyes
  and stare after it; then Cog just points at the plan at its feet.
- **Moy is playing, not polishing.** Nobody understood the polishing, so the
  film opens on what the machine is for: "moy slots a cartridge in, the 3d
  loading screen animation plays", and then the two play. Moy carries the
  cartridge on its head (a Moy has no arms) and slots
  it with a push of its body; the cloth and the polishing are gone.
- **The boot animation is the console's own:** the kernel's boot animation
  (`firmware/web_runner/boot_anim.js`, whose frames are the firmware's to the
  pixel) plays on the Game Machine's screen in a close view, wordmark and
  chime included. Its wordmark is the film's one piece of text.
- **The game is seen from inside the console:** "instead of switching between
  their perspective and the game the game could be visible from inside the
  console (only the tiny moy and the map tiles on the bottom)". Shots 02–05
  are one view, out through the glass at Moy's and Zip's faces, with the game
  drawn on the glass in front of them: the little Moy, the coins and a strip
  of ground and brick tiles just above their heads, no sky, mirrored like the
  rest of that view. Cause and reaction share the frame, and there is no
  over-the-shoulder view of the screen.
- **Nobody swaps places:** "why do they swap positions?". Each sits down once
  on its own side and stays there: Moy at the joystick, Zip at the A button.
  Moy plays with the joystick, leaning its body into the stick; the A button
  is untouched until Zip goes for it, so the mashing is Zip's own idea. A
  character is never slid sideways as a side effect of another's move ("moy
  moving right while zip is jumping looks weird").
- **The stall is a video buffering:** "kids nowadays don't really have loading
  bars anywhere, but they all know about youtube video buffering". The game
  drops to coarse blocks, stutters and freezes, and a ring of dots chases
  round in the middle of the glass on a steady beat. There is no loading bar
  anywhere. Twice the picture snaps sharp, the little Moy moves a frame, and
  it freezes again, while Moy and Zip stretch up and sag right under it; then
  the ring stops and the picture gets worse, which sets Zip off on the button,
  and each press tears the game and knocks a dot off the ring.
- **No pedestal inside the screen:** in Shots 02–05 the A button sits on the
  console's own control deck, which runs along the bottom of the view in the
  terrace machine's material, button and joystick, with the characters standing behind it.
- **The inside view reads as looking out through the console's screen glass:**
  scanlines, corners shading darker and a glare streak over the whole picture
  under the bezel; the terrace shots carry none of it.
- **The map is an illustrated world map** ("map should be remade"): Shot 16's
  map is drawn like a game's level-select, in the film's look: a bright sea,
  land with form, beaches and cliffs, trees, dotted trails, and each place a
  small picture of what its shot left behind, with the five gems readable
  where they lie and the 16 px Moy hopping on the path.
- **The blueprint is full of drawing** ("blueprint is mostly empty"): the sheet
  carries a real technical drawing of the Game Machine near Cog (the crown's
  five gems in their colours are its point) and is drawn on all the way to its
  end, sillier the further it rolls, so there is something to watch for as
  long as the roll keeps going. Wordless: ticks, dashes and symbols.
- **The terrace's steps belong to the hill** ("steps look horrible"): one
  flight of worn slab treads cut into the turf bank at the lawn's right end,
  lit tops and shadowed risers in the terrace's own stone and light, a post at
  its head, moss, tufts and a shrub around it, the hill's line against the sea
  uneven. The wides show the same flight small ("Steps in the first shot still
  look bad and the random bush as well"): four slab treads in a black outline
  stepping down the hill's right shoulder from a post at the lawn's rim to the
  bridge, which passes behind the hill, and open lawn between Moy and the
  steps, with no mound or bush on it.
- **Zip arrives up the steps:** "zip should probably run behind the computer
  hill then a second later pop out on the stairs i guess that makes more
  sense". In Shot 01 the small Zip runs off the bridge behind Castle Hill, the
  film is on the close view of the screen while it is out of sight, and the
  full-size Zip pops up at the head of the terrace's steps as the wide
  returns; it bolts back down them in Shot 06.
- **A seated Moy shows two feet:** its body rests on the ground with two feet
  poking out in front (no feet and a flat bottom at the 8 px size), never a
  band cut into four stubs.

---

## 1. Logline, Beats & Island Geography

**Logline:** On a golden sunrise overlooking Moy Island, tiny caretaker Moy
carries a cartridge on its head to the Game Machine on Castle Hill's grassy
terrace and slots it with a push of its body, while impatient Zip zips across
the island through Maze Meadow, Brick Valley, and the bridge; the console's
boot animation plays on the screen and Zip pops up the steps beside Moy as its
chime rings out; seen from inside the machine, the game on the glass above
their faces, Moy plays *Moy's Jump* by leaning into the joystick, the little
Moy jumping each time while Zip bounces beside the untouched A button, until
the game goes the way a video does (the picture drops to blocks, stutters, and
freezes under a turning buffering ring) and Moy's next nudge does nothing; the
picture twice snaps sharp for a frame and freezes again, the ring slows and
stops and the picture gets worse, while impatient
Zip builds through hilarious impatient faces and body-slams A faster and
faster beside wide-eyed worried Moy, until a
cut back outside catches one final body tap after a fake-out pause that pops
the five crown gems across the island —
breaking every zone in its guardian's own silly way while the guardians look
guilty, shrug, fume, roar silently, or hold a lingering bad-guy smirk (Grim) —
leaving lonely Moy by the dim machine as Cog arrives with a five-gem repair
plan, hops along under the crown so the wrench on its back taps the five empty
sockets and flashes each missing gem colour, and shrugs *"can't"* as the wrench
slides off its back, until tiny Moy takes a long look at the empty crown and
steps out to bring the gems home.

| Beat | Time | Length | Shots | Story turn |
|---|---|---|---|---|
| **1. Setup** | `0.0–11.17 s` | `11.17 s` | 01–02 | Sunrise peace over the five spaced canonical zones and grassy Castle Hill terrace (smaller wide-shot machine, centred two-seat bench, Moy at its right side with a cartridge on its head); Moy slots the cartridge with a push of its body and the screen comes on, while small 16 px red Zip zips through Maze Meadow, Brick Valley, and over the bridge and runs behind Castle Hill; a close view of the screen plays the console's boot animation, and on the cut back Zip pops up the terrace's steps at full size to skid in beside Moy with sneaker smoke; from inside the machine, the two hop up behind the deck, Moy at the joystick and Zip at the A button, and Moy plays: each lean into the stick makes the little Moy on the glass jump, Zip bouncing along. |
| **2. Escalation** | `11.17–20.75 s` | `9.58 s` | 02–05 | In the same view, the game buffers like a video: the picture drops to blocks, stutters and freezes mid-jump under a turning ring, and Moy's next nudge does nothing. Twice the picture snaps sharp, moves on and freezes again: the first time both stretch up and sag, the second only Moy does while Zip side-eyes it and hardens; Zip's hops speed up through impatient faces; the ring slows, stops, and the picture gets worse, and Zip turns to the A button nobody has touched and mashes it beside giant worried Moy, every press tearing the game and knocking a dot off the ring. |
| **3. The Burst** | `20.75–26.00 s` | `5.25 s` | 06–07 | Hard cut back outside: a `1.25 s` fake-out hold ends when Zip (on the bench at Moy's right, A at its side) lands one dry body tap (`21.92 s`, 1-frame bulge) triggering a staggered burst (gems pop first, then Moy tumbles off the bench onto the grass, then bright-red Zip gulps and bolts); five gem trails fan across the bay to each zone's canonical position. |
| **4. Consequence** | `26.00–53.00 s` | `27.0 s` | 08–14 | Five cause-and-effect zone shots — each gem streaks in, breaks its zone live on impact, and triggers its guardian's reaction (Zip's empty-road overshoot + guilty stare, Chill's crisp tide pull-out & nod, Doodle's puddle plughole swirl-drain + gem glare, silent Boom, Grim's sliding-tile zigzag + silver-bezel gem + extended bad-guy stare and smirk); Moy sits alone until Cog arrives with a 5-gem blueprint, taps all five hollow sockets with the wrench on its back (a 2-frame coloured ghost on each), and shrugs *"can't"* with its body as the wrench slides off. |
| **5. Call to Action** | `53.00–60.75 s` | `7.75 s` | 15–16 | Under the dimmed empty crown, Moy and Cog hold a long look up at it; Moy makes sole direct eye contact, pops the picture-only *"Moy → 5 gems"* bubble, and hops off down the steps while Cog stays and watches it go; the island hub map opens with crown-order pings and Maze Meadow pulsing. |

### Island Geography & Canonical Gem Order

Single layout authority for **Shots 01, 07, and 16** (other docs point here
rather than repeating it):

- **Castle Hill (west headland):** grassy hilltop terrace with castle walls,
  carved stone steps descending to the bridge, and the Game Machine facing east
  across a wide open bay channel (compact in the wide Shot 01 so the five zones
  have room to breathe).
- **Brick Valley (southwest — nearest Castle Hill and lowest):** terracotta
  bridge, open-arch gatehouse, and stepped brick terraces linking Castle Hill
  to the main island, with a sunlit meadow and winding road east to Foley
  Theatre.
- **Chord Cove (west-central bay — just north of Brick Valley):** wide crescent
  beach and musical-staff bay indentation opening straight off the western sea
  channel.
- **Maze Meadow (north-central plateau — between Chord Cove and Paint Peak):**
  hedged stone-path maze and obsidian front arch opening onto a sunlit trail
  curving south-east along Chord Cove's rim into Brick Valley.
- **Paint Peak (northeast — highest summit):** painted mountain peak with
  summit bucket rising behind the wooded saddle east of Maze Meadow.
- **Foley Theatre (southeast coast — below Paint Peak):** emerald Art-Deco
  theatre facade on its own coastal plaza, separated by open meadow from Brick
  Valley and wooded hills from Paint Peak.

Left-to-right (west → east) order across the main island is **Brick Valley,
Chord Cove, Maze Meadow, Paint Peak, Foley Theatre**; top-to-bottom (north/high
→ south/low) order is **Paint Peak, Maze Meadow, Chord Cove, Foley Theatre,
Brick Valley**. Every shot showing the island preserves both orderings so Shot
07's trails fly directly to the exact places that blink on Shot 16's hub map.

**Canonical crown gem order (left to right in the crown):** **red** (Zip / Brick
Valley), **blue** (Chill / Chord Cove), **yellow** (Doodle / Paint Peak),
**green** (Boom / Foley Theatre), and **obsidian-black in a gleaming silver
bezel** (Grim / Maze Meadow). That single crown order drives Shot 06's five cork
pops, Shot 07's trail stagger, Shots 08–12, Shot 14's five wrench taps and
coloured socket ghosts, Shot 15's bubble dots, and Shot 16's five beacon pings
(**in crown order** across the map, not left-to-right).

**Staging rule (180° screen direction & terrace geometry):** Castle Hill sits
left; Moy Island stretches across the bay to the right. The two-seat wooden
bench sits squarely in the **middle, in front of the Game Machine**, never off
to the side; its seat sits below the deck's front lip, and the control deck's
chunky **A button** sits right-of-centre beside the upper body on the right of
a Moy standing on the seat, with the joystick at the deck's left. Moy slots the cartridge into
the right side of the machine facing left; Zip arrives from the right (Brick
Valley bridge, up the terrace's steps). The two sit down once and never swap:
Moy on the bench's left half at the joystick, Zip on its right half
directly to **Moy's right** with A at its right side, so every press is a body
tap (never a reach over Moy), and Zip later bolts back right.
Shots 02–05 look **out from inside the machine through the CRT screen, the
game on the glass above the two**, so left and right are mirrored against the terrace
shots: Zip and the A button on the left, Moy and the joystick on the right, every
sprite facing the other way, the little Moy running right to left and the ring chasing the other way round; Shot 06's cut back
outside restores the terrace's sides. Gems launch
left-to-right. Cog arrives from the left past the bench so the blueprint
unrolls left-to-right across the terrace floor past Moy's feet, off the terrace
to the right and on down the steps, over the Brick Valley bridge, through
its gatehouse arch and along the valley path, running out at the Foley
Theatre's door. Characters are exempt from the power-out and overcast sky dim ramps
(except Doodle during Shot 10's colour drain) so Zip stays bright red and Moy
stays lavender in every dim shot.

---

## 2. Shot List

Every duration is an exact multiple of 3 frames at 12 fps (`0.25 s`). Shots
total **60.75 s** (`729 frames`; Shot 16 holds live on the interactive map after
`60.75 s`). Shots 02–05 are one continuous view from inside the machine, with no
cut between them; they are numbered where the story turns.

| # | Time (len) | Location | Framing & Camera | Action & Staging (L–R, eye-lines) | Sound & Music (no dialogue) | Lighting Beat | Art Needed (BG / Chars / FX) |
|---|---|---|---|---|---|---|---|
| **01** | `0.0–8.00 s` (`8.00 s`) | Castle Hill grassy terrace & Moy Island bay | **Wide establishing, with a ×2 cut-in on the cartridge going in and a close view of the screen inside it.** Grassy Castle Hill terrace foreground-left with compact Game Machine (dark standby CRT, deck A button, centred two-seat wooden bench, Moy at its right side), sun centred in the open bay channel, and five well-spaced zones across the island in §1 canonical geography. Gentle `4 px` parallax settle R→L (`0.0–1.8 s`), then lock. `1.50–3.42 s` (f18–f40) is a **×2 cut-in** on Moy and the machine's right flank, from the walk's last step to the look at the seated cartridge; Zip, far off on the island, is outside it. `4.00–6.75 s` (f48–f80) is the **close view** (`BG-SCREEN-CU`): the machine's screen filling most of the frame, nobody in front of it. | Golden sunrise (`0.0–0.40 s`): birds glide, sea shimmers, Paint Peak drips, Chord Cove note-waves roll in, Foley marquee chases; tiny **Moy** stands on the sunny grass right of the machine with a **cartridge balanced on its head** (a chunky yellow shell with grip ridges across its top end, a framed picture label and a connector tab; about a third of Moy's height), looking up at it. Moy gives a proud hop (`0.33–1.00 s`) and walks the cartridge to the machine's flank with its eyes on the slot (`1.00–1.67 s`). **In the cut-in** (from `1.50 s`, the walk's last step) it squares up (`1.67 s`), **rears back and holds it** (`2.00–2.42 s`, five frames) and **drives its body at the slot**, sliding the cartridge off its head into the machine (`2.42 s`): it seats with a **clunk** on `2.58 s` (f31: an impact star on the flank, the cartridge's ridged top end left standing out of it), Moy recoils (`2.75 s`), grins (`2.92 s`) and smiles at the cartridge in its slot (`3.17–3.42 s`). Back on the wide (`3.42 s`, f41) the **screen comes on** (`3.50 s`: a line, a white frame, then the boot animation's blank first picture, which the close view picks up). Meanwhile, from `0.40 s`, **small (16 px `wide`) red Zip** runs through **Maze Meadow** (`0.40–1.38 s`) and is off down the cove-rim trail toward **Brick Valley** as the cut-in begins; when the wide returns it is on the terracotta **bridge**, crossing R→L (`3.42–3.81 s`), and **runs behind Castle Hill**: the bridge passes behind the hill, whose stepped shoulder wipes Zip off the deck (`3.81–3.95 s`, f46–f47), a fading line of white speed dashes trailing the tiny runner, which faces the way it is going on each stretch of its route. **Close view (`4.00–6.75 s`):** the console's **boot animation** plays on the screen from its start, as it really is: the Moy rolls in over coloured blocks that flip into a bridge, lands with the chime, two towers rise, it twirls as the toys fly up and the `moybyte` wordmark arrives. Back on the wide exactly as Zip **pops up the terrace's steps at full cold-open size** (same single character design, no intermediate sizes): its headband and head already over the top tread on the wide's first frame (`6.75–6.83 s`, f81–f82), a leap over the top tread (`6.92–7.00 s`, f83–f84, the library's `hop`), down onto the lawn into the brake-skid beside **Moy** (`7.08–7.83 s`), trailing sneaker smoke readable at `320×240`; Moy glances back over its shoulder and grins (from `7.33 s`, f88), and Zip bounces eagerly beside it to the cut (`7.83–8.00 s`). The cartridge's top end stays in the flank from the clunk to the end of the film, in every later view of the machine. | `M1: Sunrise Theme` (warm marimba + flute), soft surf, birds. Rising doppler *zips* as small Zip crosses the island far off: Maze Meadow as it comes out (`0.42 s`), off toward Brick Valley on the wide's last frames before the cut-in (`1.33 s`) and the bridge as the wide returns (`3.42 s`); a curious bird chirp (`1.83 s`). A rising *boing* on Moy's hop (`0.50 s`) and a soft landing (`0.75 s`), four light steps (`1.00–1.50 s`), the push's short slide (`2.42 s`) and the cartridge's **CLUNK** with its latch (`2.58 s`). The **screen comes on** (`3.50 s`): a relay click, a low thump, a rising blip and the screen's hum, which holds under the close view. On the close view's frame where the boot animation's Moy lands (`4.75 s`, f57: the frame on the glass `800 ms` into the animation), the **console's own boot chime**, the kernel's recording as it is, which with the burst is the film's loudest moment; behind the hill Zip's footfalls quicken (`4.15–6.60 s`). A rising *bwip* as Zip pops up (`6.75 s`), a whoosh on its leap (`6.92 s`), snappy braking *SKRRRT!* as it lands into the skid (`7.08 s`), Moy's happy hello as it glances back (`7.33 s`) and a hyped bounce *boing* (`7.83 s`). | **Morning Sunrise:** warm `morning` ramp, Bayer god rays, a steady sun disc (no pulsing ring), cycling water shimmer & 5 glowing canonical crown gems (R-B-Y-G-K); the close view is the screen's own light, flat. | **BG:** `BG-ISLAND-WIDE` (`docs/design/moy_island_look/layers/`), `BG-SCREEN-CU`. **Chars:** `moy_cartridge`, `zip_island_route`. **FX:** `FX-AMBIENT-ISLAND`, `FX-SNEAKER-SMOKE`, `FX-BOOT-ANIM`. |
| **02** | `8.00–12.50 s` (`4.5 s`) | Inside Game Machine CRT looking out | **Inside-screen two-shot, static; Shots 02–05 hold this one view.** Dark rounded inner CRT housing framing sunny Castle Hill terrace seen out through the glass. Seen from inside, left and right are mirrored against the terrace shots: nearest the glass, the machine's control deck runs along the bottom of the view as one continuous piece in its own material and trim (tan deck top, sunlit bevel, stone lip blocks), with the deck's **A button** (the red cap in its grey ring, ×3) standing on it at the left and the deck **joystick** (the navy ball on its stick in a round base plate) at the right; the characters, their library sheets ×3, stand behind the deck, its far edge crossing them at the chest below the mouth: **Zip at the left beside the A button, Moy at the right beside the joystick**, far enough apart that Zip's headband ties never reach Moy. **The game is on the glass in front of them:** *Moy's Jump*'s sprites only, at ×2 and mirrored, with no sky, inside a thin bright picture frame that runs from under the bezel down to the game's ground; each sprite has a 1 px black rim and a 1 px glow, and the little Moy a white rim besides. One row of grass and brick tiles runs the width of the glass above their heads at their tallest frames (a hop's peak, a stretch), with the coins over it, and the little Moy hops along it right to left **between the two, right of the glass's middle**, its whole jump in the clear band between the faces; nothing of the game crosses a face. The whole view sits under the screen glass: scanlines, corners shading darker, a glare streak across the upper right corner, clear of the little Moy. | Both **hop up behind the deck**, each straight to its own side (Moy `8.00–8.33 s`, Zip `8.17–8.50 s`), eyes up on the game. **Moy plays with the joystick:** it leans away and drives its body back into the stick, which tilts and springs back (contacts f8, f17, f27, f35: `8.67`, `9.42`, `10.25`, `10.92 s`), and on each contact frame **the little Moy jumps**: over a gap, over a brick, over a second gap, a coin taken at the top of each; **Zip bounces** a frame after every jump, grinning. The A button is not touched. Then the game goes the way a video does: its sprites drop to **2 px blocks** (`10.33 s`, f28), **repeat a frame** (`10.58–10.75 s`), drop to **4 px blocks** (`10.75 s`, f33), and **freeze in the middle of the fourth jump** (`11.17 s`, f38), the little Moy hanging in the air with a coin just ahead of it; three frames later the **buffering ring** appears in the middle of the glass, above the strip, and turns (`11.42 s`, f41). Zip's grin goes; Moy stares (`11.42 s`), then gives the stick a hopeful nudge and **nothing happens** (`11.75 s`, f45). The two **turn to each other** (`12.08–12.50 s`): Zip flat and impatient, Moy puzzled. | *Moy's Jump*'s tune, a chip note every `0.25 s`; a soft thump as each hops up behind the deck (`8.17`, `8.33 s`); a stick click and a jump blip on each nudge's contact frame (`8.67`, `9.42`, `10.25`, `10.92 s`), a chirp on the frame each coin goes (`8.75`, `9.58`, `10.42 s`). Every note is as crushed as the picture's blocks: at `2 px` (`10.33 s`) the chip's sample rate drops and its steps coarsen, gritty and a little flat, and further at `4 px` (`10.75 s`), each drop with a hiss; on the repeated frames one note sticks, retriggering (`10.58–10.75 s`); the last note holds as a buzz and **cuts dead** on the freeze (`11.17 s`). Then near-silence: the screen's low hum and, from the ring's first frame (`11.42 s`), a soft tick on each step of its head, the step past the top a little brighter; the dead nudge's lone click (`11.75 s`) and Moy's small *"hm?"* (`11.92 s`). | **CRT Cyan Focus:** cool cyan glass tint over exterior morning terrace while Moy reads bright lavender and Zip bright red; the game's own flat colours on the glass. | **BG:** `BG-CRT-INSIDE`. **Chars:** `moy_play`, `zip_watch`. **FX:** `FX-GAME-PICTURE`, `FX-BUFFER-RING`. |
| **03** | `12.50–14.75 s` (`2.25 s`) | Inside Game Machine CRT looking out | **The same view, no cut.** | Still turned to each other (`12.50–12.67 s`), then both **look up at the ring** and wait, flat-mouthed (`12.67–13.25 s`). **Fake-out 1** (`13.25 s`, f9): the game on the glass **snaps sharp** and the ring is gone; a frame later the little Moy **moves one frame** and takes the coin; three frames on (`13.50 s`, f12) the blocks and the ring are **back**. Right under it, a frame behind, both **stretch up**, the whole body a few pixels taller (`13.33–13.67 s`: Zip's grin back, Moy with brows up and a small hopeful mouth), then **sag** (`13.67–14.17 s`); Zip starts to **hop** at `2 Hz` with a flat squint (`14.17 s`) and Moy watches it, wary. | The screen's hum and the ring's soft tick on each step. The fake-out (`13.25 s`): the game's tune back bright, a note a frame, and the coin's chirp (`13.33 s`), **cut dead** on the frame the blocks come back (`13.50 s`) with a dull crushed *bzzt*; a falling sag note as both sag (`13.67 s`). A sneaker tap as Zip comes down from its first hop (`14.42 s`). | **CRT Cyan Focus.** | **BG:** **REUSE** `BG-CRT-INSIDE`. **Chars:** `moy_inside_wait`, `zip_inside_impatient`. **FX:** **REUSE** `FX-BUFFER-RING`, `FX-GAME-PICTURE`. |
| **04** | `14.75–17.75 s` (`3.0 s`) | Inside Game Machine CRT looking out | **The same view, no cut.** Zip's headband ties are two short striped ends trailing back from the knot behind its head, shorter still once it turns to the button, so the ties never reach Moy. | Zip hops at `2 Hz` with its flat squint (`14.75–15.08 s`). **Fake-out 2** (`15.08 s`, f4), a smaller hope and a bigger letdown: the game goes **sharp** with no ring for five frames, the little Moy **lands** (`15.33 s`, f7) and takes a coin (`15.42 s`, f8), and the blocks and the ring come **back** (`15.50 s`, f9) with the coin's sparks still in the air. **Only Moy stretches up** this time (`15.17–15.58 s`); Zip stays down and **side-eyes** the glass with one brow up. Then Moy **slumps**, deeper than the first time (`15.58–16.08 s`), and Zip **hardens**: brows down, mouth tight (`15.58–15.92 s`). Zip's anger then climbs a step at a time: it hops again at `2 Hz` with **furrowed brows** (`15.92 s`), at `4 Hz` with **gritted teeth** (`16.33 s`, f19), and at `6 Hz` with crossed eyes, a shake, **steam off its sweatband and flying sweat** (`16.83 s`, f25), while Moy goes from wary to worried. The ring **slows and stutters** (`16.50 s`, f21: a step, a wait, a step, one step back) and **stops**, every dot dim, as the game drops to **8 px blocks** (`17.25 s`, f30): it got worse. Moy starts; Zip's eye **twitches** (`17.25–17.50 s`) and it turns and **locks onto the A button** beside it (`17.50–17.75 s`), Moy's wide eyes tracking it. | Sneaker taps on every landing of Zip's hops (*tap… tap… tap-tap-tap!*: `15.00`, `16.17`, `16.42`, `16.67`, `17.00`, `17.17 s`). The second fake-out (`15.08 s`): five bright notes, a low blip as the little Moy lands (`15.33 s`) and the coin's chirp (`15.42 s`), cut dead with the *bzzt* as the blocks come back (`15.50 s`), a lower sag note (`15.58 s`). The ring's ticks stop coming every frame as it slows (`16.50 s`): one on each of its last steps, lower each time (`16.58`, `16.83`, `17.08`, `17.17 s`), then a crushed descending *bwoop* as it stops and the picture drops to `8 px` blocks (`17.25 s`). | **CRT Cyan Focus:** cool cyan glass view; Moy and bright-red Zip pop sharply. | **BG:** **REUSE** `BG-CRT-INSIDE`. **Chars:** `moy_inside_wait`, `zip_inside_impatient`. **FX:** **REUSE** `FX-BUFFER-RING`, `FX-GAME-PICTURE`. |
| **05** | `17.75–20.75 s` (`3.0 s`) | Inside Game Machine CRT looking out | **The same view, no cut.** Zip (left) and Moy (right) where they have stood since Shot 02, below the game's strip and the stopped buffering ring, both standing behind the deck with room between them; the joystick stands on the deck at the right (on Stage 3's slams it wobbles), and at the left the chunky **A button** (the terrace machine's cap and ring at ×3, half Zip's width) stands on the deck's far edge with its cap level with Zip's shoulder, a gap from Zip at rest. Static; the screen nudges down `1 px` on Stage 2's contacts and `2 px` on Stage 3's, still between them. | Every press is the library's `press` row: Zip rears back, drives its body over and bonks the cap with its front corner — on the contact frame the cap sinks by however deep the corner lands (a third of its height or more, deeper on the feral slams) and flashes pink, a white-and-yellow impact star sits on the cap, the game on the glass tears (the little Moy's band and the ground strip jump sideways, opposite ways, for that frame) and the ring's dots flash white; every press of Stages 1 and 2 knocks one more dot off the ring, which flies out to its side and falls (eight dots down to two); the frame Zip lifts off, the cap springs back a pixel past rest. Moy flinches a frame after each contact. **Stage 1** (`17.75–18.75 s`): the cut lands on both faces as Shot 04 left them (Zip's lock-on, Moy's wide-eyed track, `17.75–17.92 s`), then two deliberate taps (*clack… clack*), contacts `18.08–18.17 s` and `18.58 s`; Zip squints at the stopped ring between them (`18.33 s`) while Moy watches politely and blinks. **Stage 2** (`18.75–19.67 s`): four brisk slams with gritted teeth, rear-contact-rebound each (contacts `18.83`, `19.08`, `19.33`, `19.58 s`) — at the third the machine lets out a wet brass *burp!* (`19.33 s`) turning the ring's dots green and sending a billow of round steam puffs up from behind the deck between the two (a puff a frame, each swelling as it rises, none over a face), popping Moy's giant eyes wide in alarm. **Stage 3** (`19.67–20.75 s`): peak comedy contrast — Zip's `feral_press` row, rear and contact alternating at `6 Hz` (contacts every other frame from `19.75 s`) with **Zip's wild feral face** (asymmetric crazed bug-eyes under a slammed-down brow, yelling bared teeth, flying sweat) and speed ticks off its back, sparks flying up off the cap and glitch snow over the ring, while **Moy's giant terrified worried face** (huge bug-eyes popping wide on every slam, steep worried brows, trembling mouth, a shiver, sliding sweatdrop) flinches right, away from Zip! | *Clack… clack… clack-clack-clack-clack-TAKATAKATAKA!* — a clack and a crushed zap of the glass tearing on the first frame of every contact (`18.08`, `18.58`, `18.83`, `19.08`, `19.33`, `19.58 s`, then every other frame from `19.75 s`), a falling blip as each press of Stages 1–2 knocks a dot off the ring. Wet metallic *BURP!* (`19.33 s`), the bezel bolts' rattle a frame from Stage 2 (`18.75 s`), a rising steam-kettle whistle from Stage 3 (`19.67 s`) and a frantic chromatic climb, a note a frame from `19.75 s` (`M3: Overload Build`), all cut hard at `20.75 s`. | **CRT Cyan → Overload Flicker:** cool glass shifts warm (`OVERLOAD_1`), then strobes red-hot inner bezel rim (`OVERLOAD_1`/`2`) against cyan/magenta glitch snow while both faces stay crystal clear. | **BG:** **REUSE** `BG-CRT-INSIDE` (red-hot inner rim). **Chars:** `zip_inside_mash`, `moy_inside_worry`. **FX:** `FX-OVERLOAD`, **REUSE** `FX-BUFFER-RING`, `FX-GAME-PICTURE`. |
| **06** | `20.75–25.00 s` (`4.25 s`) | Castle Hill grassy terrace | **Hard cut back OUTSIDE (Medium-wide).** The terrace medium (`BG-TERRACE-MED`), Moy and Zip on the bench where they have sat since Shot 02 (Moy at the joystick, Zip at A), framed so crown & launch sky fit safe box; through the Beat the machine's screen shows the whole frozen game in its 8 px blocks, sky included, and the two dots left of the ring, flickering, and after the flash it is dead. The `1.25 s` Beat opens on a dead-still whole-number **×2 cut-in** (the same drawing at ×2) on the bench, both Moys and the A button (`20.75–22.00 s`), so the freeze, the relief sag, the re-lean and the tap read; hard cut back to ×1 exactly on the flash (`22.00 s`), so the gem pop and Moy's tumble play wide; `4 px` decaying shake on burst. | `20.75–22.00 s` **(The Beat, `1.25 s`):** Total freeze (`20.75–21.25 s`: machine bulged; the cut lands on Moy as Shot 05 left it, eyes popped wide, brows up, mouth open and a sweatdrop on its cheek, held still on the left half of the **bench**, then a tremble (`21.25–21.42 s`); Zip on its right half directly to **Moy's right**, leaning toward A). Tiny *"...pffft"* (`21.25 s`) and loose bolt drop (*tink*, `21.45 s`). Genuine relief a frame after the pffft (`21.33–21.67 s`: Zip exhales and sags upright, the sag held four frames; Moy blinks and exhales), then Zip presses A once more: faces it across the gap (`21.67 s`), rears back (`21.75 s`), drives over (`21.83 s`) and **bonks A down with its front corner at `21.92 s`** — the cap sunk and pink, a small impact star, one tiny dry *click* and a **1-frame overpressure bulge** (`21.92–22.00 s`)! **Staggered Burst (`22.00–25.00 s`):** 2-fr white-gold flash (`22.00–22.17 s`); **gems pop first** (`22.17–22.67 s`: 5 gems pop cleanly L→R R-B-Y-G-K against darkened sky) while Zip recoils on the bench away from A; **then Moy tumbles** softly off the seat's front, rolls along the grass under Zip's spot and sits dazed before the bench (`22.67–23.25 s`) while Zip, still on the bench, shivers watching it; **then bright-red Zip hops down, stares, gulps, and bolts right** (`23.25–25.00 s`: a crouch and a hop off the bench's right end onto the grass `23.25–23.83 s`, the stare at Moy and a gulp `23.83–24.42 s`, a panicked lean away `24.42–24.67 s`, then the run with its panicked face, sweating, out of frame by `25.00 s`). | **Music tacet.** `0.5 s` hard dead silence → mouse *pffft* + bolt *tink* → quiet relief exhale → **tiny dry A *click* (`21.92 s`)** → comic *KA-BOING-PFFWOOOSH!* (`22.00 s`) + 5 pitched cork-pops L→R (C5, D5, E5, G5, A5, `22.17–22.57 s`) → soft grass thud as Moy lands (`23.08 s`) → a soft pat as Zip hops down onto the grass (`23.67 s`) → tiny gulp (`24.08 s`) → panicked *"Eep!"* (`24.42 s`) + *ZOOOM!* (`24.67 s`) | **Overheat → Flash → Power-Out Dim:** hot tint (`1.25 s`) → 2-frame `MOY64` index `7` flash → sudden drop to cool muted **power-out dim**; **Zip and Moy are exempt from the dim ramp** so Zip stays bright red and Moy stays lavender. | **BG:** **REUSE** `BG-TERRACE-MED` (power-out dim ramp + dead CRT overlay). **Chars:** `moy_freeze_tumble`, `zip_freeze_bolt`, **REUSE** `zip_streak` (exit bolt). **FX:** `FX-BURST-POP`, **REUSE** `FX-OVERLOAD` (bolt/steam), **REUSE** `FX-SNEAKER-SMOKE`. |
| **07** | `25.00–26.00 s` (`1.0 s`) | Moy Island bay panorama | **Wide connecting beat.** Exact Shot 01 framing; the camera drifts `6 px` right after the fanning trails over the shot, each Shot 01 plane at its own parallax rate. | Shot 06 flew the gems out of its frame, so the shot opens with all five already well out over the bay past Castle Hill's empty crown, each on its own heading with a short trail that stays clear of the crown, in §1 canonical crown stagger order (**red** Valley, **blue** Cove, **yellow** Peak, **green** Theatre, **black/silver** Meadow), and they **fan straight toward each zone's §1 canonical position** across the muted bay, each heading where its own shot lands it (yellow for the paint puddle at Paint Peak's foot, Shot 10); the cut comes at peak five-way separation with every trail still in flight, before any gem lands. Moy sits dazed on the grass in front of the bench, and Zip panics on down the steps onto the bridge, both at the wide's 16 px size (as in Shot 01's and Shot 13's wides). | `M4: Five Trails` — five staggered, bright arching whistles pitched to Shot 06's five cork-pop notes (C5, D5, E5, G5, A5), sweeping outward across the bay. | **Power-Out Dim:** sunrise rays gone, cool slate-lavender sky; five bright emissive comet trails pop cleanly over the dimmed bay. | **BG:** **REUSE** `BG-ISLAND-WIDE` (power-out dim ramp, all 5 zones still intact). **Chars:** **REUSE** `moy_freeze_tumble` (dazed sit). **FX:** `FX-GEM-TRAILS`. |
| **08** | `26.00–29.00 s` (`3.0 s`) | Brick Valley (gatehouse & bridge) | **Medium.** Intact straight terracotta brick road stretching across frame, gatehouse left, stone shoulder foreground. Static, then `2 px` impact shake (`27.00–27.22 s`); as the curl settles the camera creeps `8 px` right toward Zip (`27.33–27.75 s`; the hills and terraces behind at `0.4` of the ground's travel, the sky at `0.1`), then a hard whole-number **×2 cut-in** holds the guilty stare (`27.75–29.00 s`), Zip on the right and the red gem in its coil on the left, so the stare lands on it in frame. | **Zip**, still panicked from Shot 06, streaks right along the brick road and off-frame (`26.00–26.25 s`), leaving an **empty, still road beat (`26.25–26.50 s`: *"where's Zip?"*)**, then skids back R→L along the road and slides down onto the right shoulder (`26.50–26.75 s`, keeping Zip's running gag cleanly readable with zero screen-direction break) and catches breath (`26.75–26.82 s`). At `26.70–27.00 s`, the **red gem** streaks down from upper-left — Zip looks up at it, wary and sweating — and slams into the road (`27.00 s`): straight bricks ripple L→R into bouncy **spaghetti coils** (`27.00–27.60 s`), lodging the pulsing red gem left. Bright-red Zip flinches (`27.00–27.33 s`), then holds the full **`1.67 s` wide-eyed guilty stare** darting left at the coiled bricks and red gem with a sliding sweatdrop (`27.33–29.00 s`). | Overshoot *ZOOOM!* (`26.02 s`), **quiet empty beat (`26.25–26.50 s`)**, return *SKRRRT!* (`26.51 s`), descending whistle (`26.68 s`), impact thud + rubbery brick-curl *BOIOIOING!* (`27.00 s`), `M5: Zip` light snare flutter, tiny guilty descending squeak as Zip's eyes start to dart (`27.83 s`). | **Dim Overcast:** cool muted Brick Valley ramp; **Zip exempt from dim ramp** so bright-red Zip pops; bright 2-frame impact core on strike, pulsing red gem in coils. | **BG:** `BG-VALLEY` (intact road state). **Chars:** **REUSE** `zip_streak`, `zip_skid`, `zip_guilty_stare`. **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (live brick spaghetti ripple), **REUSE** `FX-SNEAKER-SMOKE`. |
| **09** | `29.00–31.50 s` (`2.5 s`) | Chord Cove (crescent beach & rock) | **Medium.** Sandy rock centre-left, musical-staff turquoise bay sweeping right, crescent beach bottom. Static, with crisp `2 px` micro-shake on splash (`29.50–29.67 s`); as the tide pulls out the camera drifts `6 px` right with the backwards groove (`29.62–31.50 s`), the far headlands at `0.4`, the sky at `0.1`. | Crisp **`0.5 s` intact high-tide pre-roll** (`29.00–29.50 s`): high tide laps near the rock, notes and waves glide **forwards** R→L, and a **2×-sized fish** swims calmly nose-first left; **Chill** lounges on the rock in giant shades facing down-right, tapping one foot. At `29.22–29.50 s`, the **blue gem** streaks down from upper-left and splashes into the open water bottom-right (`29.50 s`, a white spout, flung droplets and two ripple rings): **the tide visibly pulls out baring the golden sand** + starfish & shell (`29.62–30.35 s`), notes jerk dead and **reverse** L→R out to sea, and the 2× fish gets a wide-eyed **surprised face** as it drifts **tail-first backwards** right past Chill (`29.62–31.38 s`). Chill **never looks up or back** — pauses one tap on the scratch, locks onto the backwards groove, and gives one unfazed cool nod, a whole-body dip forward and back (`30.50–30.90 s`). | Two mellow forwards bass notes + inward wave wash (`29.02–29.25 s`), descending whistle (`29.22 s`), splash + vinyl scratch (`29.50 s`), `M5: Chill` backwards bass groove + receding water slosh (`29.68 s`) + tiny reversed fish *bloop* (`30.62 s`). | **Dim Overcast:** cool muted cove ramp; blue impact flash ring, newly bared pale-sand tide contrast, cyan highlight glint across Chill's dark shades. | **BG:** `BG-COVE`. **Chars:** `chill_unbothered`. **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (tide pull-out + forwards→backwards staff & 2× surprised fish flip). |
| **10** | `31.50–35.00 s` (`3.5 s`) | Paint Peak (foothill & paint slope) | **Medium → ×2 cut.** Paint Peak mountain behind, vivid paint puddle spanning foreground under Doodle and right. `2 px` plop shake (`32.15–32.35 s`), then a **hard cut to the same drawing at whole-number ×2 onto Doodle at `32.90 s`** so Doodle fills the reaction. | Opens in **full vivid colour** (`31.50–32.15 s`) under the same overcast power-out sky as Shots 06–09: bright yellow **Doodle** (pink beret, paint brush) beams happily at the colourful mountain. At `31.88–32.15 s`, the **yellow gem** streaks down from upper-left and **lands directly in the paint puddle right (`32.15 s`) as the plughole**: vivid paint ribbons and a spinning whirlpool **swirl every colour off the mountain and straight down Doodle into the yellow gem** (`32.15–32.90 s`), leaving only the yellow gem warm. At `32.90 s`, the ×2 cut lands on **high-contrast dark-outlined grey Doodle** (bold dark outline & eyes against pale stone mountain and dark slate puddle): Doodle looks down at its own grey belly, puzzled, brows up (`32.90–33.33 s`), gasps in horror as its beret pops up off its head (`33.33–33.58 s`), **glares furiously down-right at the yellow gem** (`33.58 s`, and again from `34.12 s`, huffing with fury, preserving Shot 15's sole direct-to-camera look for Moy!), and spins angrily through edge-on frames (the brush hidden behind the body edge-on and riding up its back in the back view, never jutting like an arm) so the grey brush whips round toward the upper-right lens (`33.62–34.12 s`) — a blob of grey paint leaves the brush tip as the whip comes round and grows as it flies at the lens over five 12 fps frames (`33.78–34.15 s`), landing as a **grey paint splat** big on the glass that sticks `0.4 s` (`34.15–34.55 s`) and squeaks cleanly off-frame to the right, clear of the gem, dragging a smear (`34.55–34.95 s`). | Bright playful pluck (`31.54 s`), descending whistle (`31.86 s`), wet paint-puddle *PLOP!* + swirling plughole *glug-glug-slurp!* (`32.15–32.87 s`), `M5: Doodle` squeaky indignant oboe trill (`32.95 s`), scandalised gasp (`33.33 s`), angry brush *SWISH!* (`33.73 s`), wet *SPLAT!* (`34.15 s`), rubbery window-wiper *squeeeak* slide (`34.55 s`). | **Overcast sky; Full Colour → Live Swirl-Drain → High-Contrast Monochrome:** colours swirl inward into the yellow gem; after `32.90 s`, pale stone peak and dark slate puddle separate medium-grey Doodle's bold dark outline and eyes while the yellow gem holds its warm emissive glow. | **BG:** `BG-PEAK` (colour → swirl-drain → pale grey + dark slate puddle). **Chars:** `doodle_grey_fury` (colour → dark-outlined grey). **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (converging paint ribbons + whirlpool drain), `FX-GREY-SPLAT`. |
| **11** | `35.00–38.25 s` (`3.25 s`) | Foley Theatre (front entrance) | **Medium.** Emerald-green Art-Deco theatre facade, marquee bar, red stage curtains centre. The camera settles `6 px` left into place before the bellow (`35.00–36.70 s`; on the desk it frames `16 px` above the desk's usual origin so the dozing cloud stays whole in frame through every jolt and its fling; the wooded hills behind at `0.4`, the sky at `0.1`) under the `2 px` impact shake (`35.65–35.85 s`), static through quiet, then hard `4 px` vertical/horizontal shake on silent bellow (`36.75–37.35 s`). A hard whole-number **×2 cut-in** on Boom, whole and centred, holds its acting (`36.08–36.92 s`: the frown up, the inhale and the roar's first frames, the settle drift taken out); the cut back to ×1 as the rings reach the cloud lets the jolts, the fling and the plop play wide. | Opens **brightly lit and lively** (`35.00–35.65 s`) under the overcast power-out sky: chasing yellow marquee bulbs, rooftop sound rings pulsing, and a small white **cloud dozing** in the sky over the roof's right end, half out over the hills beyond it. At `35.38–35.65 s`, the **green gem** streaks down from upper-left and slams beside the doorway left (`35.65 s`): marquee bulbs pop dark L→R, sound rings collapse dead, and the theatre drops into **total dead silence** (`35.95–37.65 s`). Red curtains part (`35.88 s`); **Boom** pops out puzzled at the silence (`35.92 s`), frowns up at the unlit marquee (`36.08–36.42 s`), breathes in and puffs its cheeks huge, its whole body swelling wide and its headphones lifting (`36.42–36.75 s`), and bellows forward-outward (`36.75–37.35 s`) — mouth wide, headphones flapping off ears, concentric pixel shockwaves blasting outward, `4 px` screen shake — **all in total audio silence**. The roar makes no sound but still has force: each time the outermost ring reaches the cloud it **jolts awake** with a wobble and a startled face (`36.93`, `37.13`, `37.33 s`), whole in frame on the desk too; the last ring flings it up and left off its rest along an arc inside the frame (`37.33–37.42 s`), and it drops over three 12 fps frames (`37.50–37.67 s`) and *PLOPS!* slumped flat onto the theatre roof left of where it dozed (`37.67 s`). Boom, spent and panting after the roar (`37.42–37.58 s`), looks up startled at the falling cloud (`37.58 s`: pupils at the top of its eyes, its face tipped up its body) and blinks straight upward at it, hushed (`37.67–38.25 s`); no grin anywhere in the shot. | Lively theatre chime (`35.02 s`), descending whistle (`35.36 s`), impact + power-down *bwooop!* (`35.65 s`) snapping to `1.7 s` **total vacuum silence** (`35.95–37.67 s` — **zero audio on Boom's inhale, roar, or cloud drop!**), broken only by one soft pillowy *PLOP!* (`37.67 s`, the sole sound). | **Overcast sky; Lit Warm Marquee → Dim Overcast + Rim Flash:** warm lit theatre snaps dark on impact into cool overcast; brief bright rim-flash pulses on the silent shockwave rings; Paint Peak over the hills is grey from the first frame (drained in Shot 10). | **BG:** `BG-THEATRE` (lit → unlit marquee state). **Chars:** `boom_bellow`. **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (marquee off-sweep & collapsing rings), `FX-SHOCKWAVE-CLOUD`. |
| **12** | `38.25–42.25 s` (`4.0 s`) | Maze Meadow (light grey hedge wall & obsidian arch) | **Medium.** Straight 5-tile light-stone path foreground, lighter cool-grey notched hedge wall centre-right beside dark obsidian-keystoned arch far-right. The camera creeps `6 px` right toward the wall and the arch through the patrol pre-roll (`38.45–39.85 s`; the hedge rows and far peak at `0.4`, the sky at `0.1`) under a crisp `1 px` micro-shake on impact (`39.25–39.42 s`); a hard whole-number **×2 cut-in** holds the stare and smirk (`39.90–41.55 s`), Grim right of centre and the dizzy guard-bot whole on the left, and the cut back to ×1 on the turn lets the walk into the arch and the bunny's ears read wide. | Instant quiet (`38.25 s`). Full **`1.0 s` intact pre-roll** (`38.25–39.25 s`): a clear **straight 5-tile light-stone path** runs across the meadow with the calm guard-bot walking straight along it L→R. At `38.97–39.25 s`, the **obsidian gem** streaks down from upper-left and lands bottom-left (`39.25 s`) with a **gleaming silver bezel star glint — the brightest focal point in frame**. On impact (`39.25–39.61 s`), the **5 tiles clack-slide like a sliding puzzle into a broken zigzag** and the guard-bot spins with **orbiting dizzy marks**. **Grim** rises up the arch's interior steps as a black silhouette, hat first (`39.42–39.60 s`), then steps all the way out **in front of the lighter cool-grey hedge wall** (never inside the dark arch mouth!) under its **tilted wide-brim black hat with bright yellow eyes** (`39.60–39.90 s`), holds a **`1.05 s` menacing stare** (`39.90–40.95 s`: `0.70 s` cold deadpan → `0.35 s` narrowed yellow-eye glare), lingers **`0.6 s` on a slow bad-guy smirk & deliberate nod** (`40.95–41.55 s`, a long hold so a child reads Grim as the opening's bad guy), turns away (`41.55 s`) and walks to the obsidian arch seen from behind (`41.71–41.99 s`); as it goes, the **pink plush bunny's ears** rise up through the crown of **Grim's own hat** (`41.78–41.85 s`), Grim stops a beat on the threshold with the ears at full height (`41.99–42.11 s`), and sinks down the interior steps as a black silhouette, the ears last to show (`42.11–42.23 s`). | Instant quiet handoff from Boom's lone plop! Soft patrol ticks (`38.38–38.95 s`), quiet obsidian whistle (`38.95 s`), dry stone *tink* + tile-puzzle *clack-clack!* (`39.25–39.47 s`), `M5: Grim` low bassoon entrance (`39.63 s`) + ominous semitone drop (`40.35 s`) on narrowed glare, soft spinning-bot whirr, dry lingering vocal grunt (*"hmmph"*, `40.97 s`), tiny muffled bunny squeak (`41.82 s`). | **Dim Overcast:** dark meadow turf makes the 5 pale-stone tiles and gleaming silver-bezel gem pop brightest in frame; lighter cool-grey hedge wall makes Grim's hat-brim silhouette, narrowed yellow eyes, and lingering smirk razor-clear. | **BG:** `BG-MEADOW` (light grey hedge wall beside arch + shiftable upper hedges). **Chars:** `grim_approve_exit`, `grim_bunny_peek`. **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (5 sliding light-stone tiles → broken zigzag + patrolling → spinning guard-bot with dizzy marks). |
| **13** | `42.25–49.00 s` (`6.75 s`) | Castle Hill grassy terrace, then the island | **Medium.** Same terrace plane as Shot 06 (two-seat bench centred in front of machine); Game Machine left (dim, empty crown sockets visible, faint smoke wisp), Moy seated on the grass before the bench (exactly where Shot 06 left it). Static camera. A hard whole-number **×2 cut-in** as Cog rears back holds Cog, the plan being laid and Moy (`43.33–44.50 s`); ×1 again as the roll passes the plan's end, so its run across the rest of the terrace and out of frame reads wide. A cut to the **wide island** (Shot 07's view of Shot 01's island under the power-out grade, Moy and Cog at 16 px on the terrace) follows the roll (`46.25–47.50 s`), with a ×2 cut-in on its run-out, curl flip and bounce (`46.83–47.50 s`); back on the terrace the ×2 cut-in holds the flat plan (`47.50–48.33 s`), and ×1 again lets Cog's look up at the crown read wide. | **`0.75 s` Moy alone beat (`42.25–43.00 s`):** protected-lavender **Moy** sits alone on the grass in front of the bench, drooping and looking sadly up-left at the dim empty crown. At `42.92 s`, **Cog** strides briskly in from screen left facing right, the wrench riding in its back notch, pushing a rolled paper **blueprint** ahead of its feet (a white-backed roll, not a canister: its near end a blue-and-white spiral of wound paper, its blue-faced loose edge flapping on the grass behind it; `42.92–43.33 s`), rears back, stretching away from it (`43.33 s`), winds up in a squash (`43.42 s`) and drives its body into the roll (**the bump**, contact `43.50 s`, a small impact star), following through. The roll travels L→R along the grass in front of Moy at **one steady pace** (`120 px/s`, held 12 fps frames) and **never gets smaller on the terrace**, laying one blueprint sheet behind it whose grid and drawing appear as they are laid: first the plan proper, a wordless technical drawing in white and pale line: a corner stamp, **the Game Machine's front elevation** between its dimension lines, a detail of **its crown with the five gems in their colours**, each on a leader line (the repair plan needs the gems!), a side section and a gear train, the whole plan laid by `44.50 s` while Cog beams. Moy sees it coming (`43.58 s`), lifts as it rolls past its feet (`43.83 s`), follows it (`44.00 s`) and turns round to watch it go (`44.17 s`). **It keeps going:** past the plan's end over a sheet that is drawn on all the way and gets sillier as it goes (five zone sketches, each with its gem; then Cog's doodles: the smiling face, a framed portrait of the wrench, a gear with a face, noughts and crosses, an exploded bolt, a mug's ring over a bitten sandwich, a crossed-out bad idea, a dragged pen's wobbly line and a last tiny heart, with tiny footprints along the near edge), across the rest of the terrace and down the steps, the sheet lying on each tread and folding over each nosing, out of the frame at the bottom right (`45.58–45.67 s`), the sheet trailing off the edge; Cog's beam turns into a wide-eyed stare (`44.75 s`), Moy's look follows it level (`44.58 s`) and goes blank (`45.17 s`). **Held stare (`45.75–46.25 s`):** both stare off right after it. **Wide (`46.25–47.50 s`):** the roll, small, comes out of the Brick Valley gatehouse arch with the blueprint strip trailing all the way back up to the terrace (back across the lawn to the steps, down them, over the bridge, into the arch), trundles along the valley path at the same pace, runs out at the Foley Theatre's door (a 9 px white-backed roll trailing a white-edged blueprint-blue strip, so both read at ×1), its last curl flips up and stands clear of the path (`47.08 s`) and lands with a `3 px` bounce (`47.17 s`); Moy and Cog, tiny on the terrace, are still staring after it. **Back on the terrace (`47.50 s`):** a beat of stare, then Moy turns back to the plan and Cog simply leans toward the plan at its feet (`47.67 s`) and beams (`48.00 s`); back at ×1, Cog turns up to the real empty crown (`48.33 s`), whose five hollow sockets catch the light once, rims white then pale (`48.42–48.75 s`), and **freezes rigid** (`48.50–49.00 s`). | Quiet lonely `0.75 s` opening. `42.92 s`: `M6: Cog March` quirky ticking pizzicato enters. A muted hollow paper *bump* (`43.50 s`), then a steady low-mid rolling body with irregular dry paper crackle that does not ease (`43.52–45.69 s`) and soft stone-step knocks down the steps (`44.97–45.55 s`); the march falls silent as the roll leaves the frame: silence on the stare. Far off, the same roll, faint (`46.25–47.08 s`), a dry curl flip (`47.08 s`), and a tiny *tick* as its last curl lands (`47.17 s`). The march picks up again on the cut back (`47.50 s`) and stops abruptly as Cog freezes (`48.50 s`)! | **Power-Out Dim:** cool muted terrace and island lighting; dead CRT; Paint Peak grey in the bay and in the wide (drained in Shot 10); **Moy and Cog exempt from dim ramp** so lavender Moy and orange Cog read cleanly. | **BG:** **REUSE** `BG-TERRACE-MED` (dim ramp), **REUSE** `BG-ISLAND-WIDE` (power-out, as Shot 07). **Chars:** `moy_alone_droop`, `cog_march_blueprint`, `cog_crown_freeze`. **FX:** `FX-BLUEPRINT-ROLL` (blueprint roll, 5-gem schematic panel, zone sketches, doodles, and wide strip). |
| **14** | `49.00–53.00 s` (`4.0 s`) | Game Machine crown arch | **Close-up / Insert.** The terrace crown (the terrace medium's dark band under the stone dome) fills the frame at whole-number ×3, showing **five dark, hollow, sooty diamond sockets** (L–R matching R-B-Y-G-K; the fifth keeps its silver bezel). Below the band the machine goes on as in the terrace shots, dim: the CRT's upper bezel (a dark metal face with a lit bevel, two screw heads and a faint reflection streak), its lip as the ledge Cog stands on, the dead glass with faint reflections below it, and dust motes drifting in the air. Cog stays whole in frame at every tap in both framings. Static camera. | **Cog** (the library sheet ×3) comes up from below the frame in two hops (`49.00–49.20 s`), lands on the top lip of the CRT bezel under the first socket and stares up, still wide-eyed from Shot 13's freeze. Cog then hops along the lip under the band, one hop every `0.45 s`, facing right throughout (notch first, as it marched in Shot 13, the wrench on that side), and after each clink looks up searching, a little lower each time, brows worried and finally frowning; tipping its body at the top of each hop so the silver wrench on its back **taps all five sockets one by one, left to right** (`49.40, 49.85, 50.30, 50.75, 51.20 s`): **each tap burns a bright coloured ghost of that socket's gem (R, B, Y, G, K) for `0.14 s`, fading in its trail colour over `0.16 s` back to hollow** (the fifth, the obsidian gem, burns as a white gem round a black core so it parts from its silver bezel, then fades to pale grey), tying every empty hole directly to its missing gem colour while Cog's cyan goggles track L→R. A beat under the last socket (`51.40–51.55 s`), then the wrench **slides slowly off Cog's back**, coming out from behind it the same wrench it rode as, and falls out of frame while Cog watches it go (`51.55–52.15 s`), Cog keeps looking down where it went, and gives a clear **"can't" body shrug**: rise, drop, brows up, mouth flat (`52.30–52.62 s`), held to the cut; Shot 15 opens on the landing of its hop down off the machine. | Five hollow metallic *tinks* L→R pitched identically to Shot 06's five cork pops (`C5, D5, E5, G5, A5`), wrench slide (`51.55 s`) and deflated tip (`51.85 s`), soft off-frame clunk as it lands on the deck below (`52.15 s`), resigned Cog sigh on the shrug (`52.35 s`). | **Deep Shadow Insert:** dim stone bezel; crisp rim highlights inside the five hollow sockets + vivid emissive coloured gem ghosts on each tap so all five missing gems read cleanly at `320×240`. | **BG:** `BG-CROWN-CU`. **Chars:** `cog_wrench_slump_cu`. **FX:** `FX-EMPTY-SOCKETS` (coloured gem ghosts). |
| **15** | `53.00–58.00 s` (`5.0 s`) | Castle Hill grassy terrace | **Medium-close.** Reframed terrace keeping the **dimmed, empty crown (5 hollow sockets) in the top-left of the frame** (with the dimmed bench centred below), Cog under it left of the bench, Moy centre, stone steps descending toward the broken bay right. Static; a hard whole-number **×2 cut-in** on Moy, its face just below the centre of the frame and the steps it is about to take on the right, holds its look up and then the turn to the lens and the `0.5 s` eye contact (`54.45–55.30 s`) and cuts back to ×1 as the bubble pops (at ×2 it would not fit the safe box); then a gentle `4 px` drift right toward the steps as Moy leaves (`56.30–58.00 s`; far planes slower). | `53.00–54.80 s`: Moy sags on the grass where Shot 13 left it, gets up still sad, eyes down (`53.15–53.48 s`), and shuffles right to the centre with the same sad face (`53.48–54.00 s`), while slumped **Cog** (still under the crown, left of the bench, without its wrench, which lies flat on the deck right of the A button where it fell) lands from its hop down off the machine (`53.00–53.33 s`, a squash on the grass) and holds a **long look up** at the empty crown, its eyes wide on it; Moy turns and joins the long look up, worried and never smiling (`54.00–54.80 s`), each with one small sag of the body (Cog `53.83 s`, Moy `54.50 s`). `54.60 s`: Cog turns to Moy and watches it from here on. `54.80–55.30 s`: Moy turns **straight to the camera and holds `0.5 s` sole direct eye contact**, worried and flat-mouthed, before the bubble. `55.30–56.50 s`: **picture-only speech bubble** pops up as Moy's idea, leading with **Moy's own terrace face → arrow → five coloured gems (R-B-Y-G-K)** (*"I'll go get them"*, Junior's picture grammar!): Moy brightens a little as it pops (`55.30–55.47 s`: eyes wide, brows up, a small *o*), gives its **body shrug** (`55.47–55.88 s`) and the determined nod (`55.88–56.38 s`), its first smile coming with the nod (`56.22 s`). `56.50–57.70 s`: Moy hops briskly right over the blueprint, which lies across the terrace where Shot 13 laid it and runs off toward the steps, and down the castle steps, glancing back once at the lens with a smile (`56.86–57.10 s`); Cog stays, gives one little *"go on"* hop with happy eyes (`57.15–57.45 s`), and is left alone under the crown looking after Moy (`57.70–58.00 s`). | Quiet head under the long crown look, a soft low Cog sag (`53.83 s`). Warm, brave melody enters as Moy turns (`54.30 s`, `M6: Hero Resolve` — clear bell + warm square lead), its last note on the hop-off (`57.05 s`). Bright bubble *pop!* (`55.30 s`), cheerful Moy hum (*"mm-hm!"*, `56.17 s`, on the nod's dip), light stone hop steps on Moy's landings and off down the steps (`56.83–57.75 s`), Cog's little rising *hup* (`57.33 s`). | **Hopeful Clearing:** subtle authored shift — clouds thin slightly along the horizon, putting a gentle warm highlight on the castle steps ahead while the empty crown stays dimmed top-left and Paint Peak, drained in Shot 10, stays grey. | **BG:** **REUSE** `BG-TERRACE-MED` (reframe keeping empty crown top-left & steps right). **Chars:** `moy_crown_look_shrug`, `moy_step_off`, `cog_stays` (no wrench: look up, turned to Moy, *"go on"* hop). **FX:** `FX-MOY-BUBBLE`. |
| **16** | `58.00–60.75 s` (`2.75 s`, then holds live) | Moy Island map | **Wide / Overhead Hub Map.** Brisk `0.4 s` iris opening from a disc half the frame wide (no all-black frame) onto the island's map: an illustrated pixel world map of the island as the film leaves it, read off Shot 01's view from Castle Hill (near is low, far is high, left stays left) and whole inside the safe box. The land stands out of a bright sea as a raised slab (foam and pale shallows, sand on the south and east shores, a rock face under every southern edge), its turf shaded as rolling ground, round trees in clumps, cream dotted trails joining the places. Each place is a small picture of what its shot left: Castle Hill with the watchtower, the Game Machine (dead screen, empty crown), the bench and the terrace's steps; the brick bridge and gatehouse, the brick road east of it curled into three loops; the musical beach with its tide pulled back off rippled sand, the staves and a few notes stranded, a pool left behind; Maze Meadow as a hedge maze round a court of scrambled tiles under its dark arch; Paint Peak drained grey with its bucket tipped on the summit and a grey puddle at its foot; the Foley Theatre dark, its marquee dead, the cloud slumped over its roof. The blueprint's white-edged blue strip trails from the terrace over the bridge and along the road to its curled run-out end. Wordless. The camera is static and the hold after `60.75 s` is live: the sparkle, the broken places, the gems' glint, the maze's ring and the marker's hop all keep going, in one loop of `20 s` (`240 frames`). | All five broken zones sit in their §1 canonical positions (matching Shots 01 and 07). The five gems lie where each landed, `11 px` diamonds floating over their shadows, and ping **in crown order** with a spreading ring (red on the curled road, blue in the cove's pool, yellow in the puddle at Paint Peak's foot, green on the theatre's cloud, black/silver in the maze's court), then glint on and off. **Maze Meadow** (landing last) is picked out with a white ring and a spreading gold one, and the Moy marker (the library's 16 px `wide` Moy on its `hop` row, over its shadow) hops on the bridge, setting out, clear of every ring — ready for the child's first press. | `M6` blooms seamlessly into the looping island-map theme; five soft pitched **beacon pings in crown order** matching Shot 06's cork pops & Shot 14's wrench taps (`C5, D5, E5, G5, A5`, `58.50–59.18 s`), settling straight from Grim last onto Maze Meadow's gentle inviting chime (`59.45 s`). | **Broken Island Hub:** the map keeps its own daylight colours (bright sea, lit turf), the broken places drawn in the colours their shots left them (the peak grey, the theatre dark); the gems, black-rimmed, and their rings are the brightest things on it. | **BG:** `BG-ISLAND-MAP` (reuses §1 zone layout, landmarks & broken `MOY64` ramps from `BG-ISLAND-WIDE`). **Chars:** `moy_map_marker`. **FX:** `FX-MAP-PINS`, **REUSE** `FX-ZONE-BREAKS` (ambient loops). |

---

## 3. Comedy Timing Notes

Every joke in a wordless cartoon lives in its **rhythm and contrast**, not in
extra frames. Preserve these exact timings when cutting the animatic:

### 1. The Holds (why stillness creates the laugh)
- **Shot 01 (`0.0–0.40 s` peace & `6.75–8.00 s` arrival beat):** Hold `0.4 s` of
  serene morning light across all five spaced zones before bright-red Zip
  erupts inside Maze Meadow, so the eye absorbs the island geography first and
  then tracks Zip's rising sneaker-smoke ribbon out of the meadow. The
  cartridge gets the picture to itself: the ×2 cut-in on Moy and the machine's
  flank (`1.50–3.42 s`) holds the rear-back five frames before the push and
  stays on the seated cartridge ten frames after the clunk, with Zip out of it; the
  wide comes back with Zip on the bridge and the screen coming on. The close
  view of the boot animation (`4.00–6.75 s`) is the beat the hill hides Zip
  for, and the wide comes back with Zip's head already over the top step, so
  the `1.25 s` arrival (leap, skid, bounce) beside smiling Moy lands cleanly
  before the cut to the game.
- **Shot 02 (`8.00–11.17 s`, teach the game first):** four times Moy's body
  lands on the stick and the little Moy jumps on that very frame, in the clear
  of the glass between the two, with Zip's bounce a frame behind, so by the fourth jump every
  viewer owns the cause and effect; the freeze lands in the middle of that
  jump, and the nudge that then does nothing (`11.75 s`) is the laugh.
- **Shots 02–04 (`11.17–17.25 s`, the buffering ring):** the ring turns one
  dot a frame, an even beat the eye learns in a second, over a game that
  does not move at all: the one deliberately still thing in the film. Each
  fake-out breaks the beat (the game sharp for three frames at `13.25 s`, the
  little Moy a frame on; for five at `15.08 s`, the little Moy landing and
  taking a coin) and gives it straight back, and the stretch up and the sag
  play in the same frame, right under it: both the first time, only Moy the
  second, deeper, while Zip side-eyes it and hardens. Then the ring
  slows, stutters and stops (`16.50–17.25 s`): every child has watched a video
  do this.
- **Shot 08 (`26.25–26.50 s`, `0.25 s` empty road beat):** After Zip streaks
  right off-frame (`26.00–26.25 s`), leave the intact brick road completely
  empty and still for three frames so the child asks *"where's Zip?"* right
  before Zip skids back in from the wrong side (`26.50–26.75 s`).
- **Shot 11 (`35.95–37.67 s`, `1.7 s` total blackout silence through Boom's
  visual bellow):** Cutting Foley Theatre's lively marquee chase to total dead
  silence — and keeping **complete audio silence** right through Boom's puffed
  cheeks, wide mouth, shockwaves, and `4 px` screen shake — obeys the zone's
  own rule ("the theatre goes silent") and turns Boom's roar into a stronger
  visual joke, broken only by the cloud's tiny pillowy *PLOP!* (`37.67 s`).
- **Shot 12 (`39.90–41.55 s`, `1.65 s` extended bad-guy stare & smirk on Grim):**
  Continuing the hushed contrast after Boom's silent roar and lone *plop*,
  holding longer on Grim in front of the lighter grey hedge —
  a cold stare narrowing his yellow eyes (`39.90–40.95 s`) under a
  sinister semitone bassoon drop, then a lingering smirk and slow nod
  (`40.95–41.55 s`) with the dry *"hmmph"* — lets a child read Grim as the
  opening's bad guy before the bunny's ears poke up through Grim's hat as it
  walks off into the arch (`41.81 s`).
- **Shot 14 (`49.40–53.00 s`, five socket ghosts + body shrug):** Flashing a
  coloured gem ghost on each pitched metallic *tink* (R, B, Y, G, K), one hop
  every `0.45 s` so each tap and its ghost reads on its own, then a beat
  before the wrench slides off Cog's back and Cog shrugs with its whole body
  tells a four-year-old *"I can fix it, but not without the five coloured
  gems"* with zero text.
- **Shot 15 (`53.00–55.30 s`, long crown look, then the sole `0.5 s` direct
  eye-contact hold):** A `1.6 s` look up at the empty crown with Cog beside
  the bench gives Moy's decision room to form, so the half-second of pure
  camera eye contact *before* the *"Moy → 5 gems"* bubble pops feels earned
  and unhurried. Cog staying is the point of the exit: Moy is the one who
  goes, and the shot ends on Cog alone under the empty crown.

### 2. The Build in Zip's Mashing (Shots 04–05, Inside the Screen)
In the one inside view, under the game and its buffering ring, build through an
unmistakable **rule-of-three acceleration** where big facial comedy drives every
step:
1. **Impatient bounce primer (Shot 04, `14.75–17.75 s`):** Zip stands on Moy's
   left (seen from inside) hopping at `2 Hz` either side of the second
   fake-out, then at `4 Hz → 6 Hz` (*tap… tap… tap-tap-tap!*), one step angrier
   at each stage: a flat squint before the fake-out, furrowed brows and a tight
   mouth after it fails (`15.92 s`), gritted teeth at `4 Hz` (`16.33 s`), and
   only at `6 Hz` (`16.83 s`) the crossed eyes, shake, flying sweat and
   sweatband steam; the ring
   stopping dead as the picture drops to bigger blocks (`17.25 s`) snaps it
   into a wild eye twitch and it locks onto the A button, which nobody has
   touched until now: the mashing is all Zip's idea.
2. **Test taps (Shot 05, `17.75–18.75 s`):** Two deliberate presses on the A
   button beside Zip, each the whole four-part press (rear back, strike,
   contact, release; *CLACK… CLACK*), and each tears the frozen game and knocks a dot off the stopped ring.
   Zip squints at the ring between them — relatably reasonable, which makes what
   follows funnier.
3. **Warning stage (Shot 05, `18.75–19.67 s`):** Four brisk slams (`0.25 s`
   apart, the rear-back down to one frame: *clack-clack-clack-clack!*) with
   gritted teeth, each knocking one more dot off until two are left. The
   machine answers with its comic warning — a wet metallic *burp!* (`19.33 s`),
   the ring's dots turning green, and rising steam that pop Moy's giant
   eyes wide in alarm.
4. **Feral slams (Shot 05, `19.67–20.75 s`):** Rear and contact alternating at
   `6 Hz` (*TAKATAKATAKA!*), every contact still a held frame with the cap
   down, a `2 px` screen nudge, sparks off the cap and glitch snow over the ring; red-hot
   inner bezel flicker, Zip's feral bug-eye mashing face, and Moy's giant
   terrified face flinching at every slam with a sliding sweatdrop. Hold the
   frenzy to the cut so the hard cut back outside hits like a wall.

### 3. The Beat Before the Burst (Shot 06, `20.75–22.00 s`, Cut Back Outside)
The most important **15 frames (`1.25 s`)** in the cold open:
- Hard cut back outside and drop music, rattle, steam roar, and shake to
  **total silence** on frame 1 of Shot 06 (`20.75 s`).
- Hold frozen for `0.5 s` (`20.75–21.25 s`): machine swollen wide, Moy frozen
  wide-eyed on the left half of the **bench**, at the joystick, and Zip on its right half
  directly to **Moy's right**, leaning toward A.
- At `21.25 s`, drop the fake-out: a mouse-sized *"...pffft"* squeak and a
  single loose bolt falling (*tink*, `21.45 s`).
- Hold `0.45 s` of genuine relief (`21.30–21.75 s`: Zip sags back upright, Moy
  exhales — *"oh, it's fine"*), let Zip rear back and lunge again (`21.75–21.92 s`), and
  **bonk A down at `21.92 s`** with one tiny dry *click* and a **1-frame overpressure bulge** (`21.92–22.00 s`) right
  before the flash (`22.00 s`), so the child sees that Zip's "just one more
  press" directly causes the burst.
- Stagger the burst (`22.00–25.00 s`) so the child's eye tracks each event in
  order: **five gems pop first** (`22.17–22.67 s`, clean against darkened sky,
  unobscured by smoke) → **Moy tumbles off the bench** onto the grass
  (`22.67–23.25 s`) → **bright-red Zip stares,
  gulps, and bolts right** (`23.25–25.00 s`).

### 4. Dual-Audience Payoffs (ages 4–8 + adults)
- **Cause and effect in one shot (Shots 07–12):** Shot 07 (`1.0 s`) sends five
  colour-coded trails straight to each zone's canonical §1 island position
  without spoiling any breakage at tiny distance. Each guardian shot (`08–12`)
  then opens intact (a brisk `0.5 s` pre-roll in Cove once the pattern is
  established; a full `1.0 s` pre-roll in Meadow so the straight 5-tile stone
  path and patrolling bot establish clearly), lands its gem live in frame,
  breaks the environment on impact, and delivers the guardian's reaction
  immediately — so a four-year-old connects *gem + zone + guardian* in one
  breath, while adults catch the empty-road Zip overshoot, pulled-out tide and
  2× surprised backwards fish, puddle plughole swirl-drain into the yellow gem,
  silent screen-shaking Boom roar, and the bunny's ears poking up through Grim's hat as it leaves.
- **Montage energy pendulum (Shots 08–12):** Alternate high and low energy so
  no two adjacent shots repeat a rhythm: empty-road overshoot + bouncy spaghetti
  road + guilty stare (**Zip**) → brisk tide pull-out + unfazed cool nod
  (**Chill**) → puddle plughole swirl-drain + ×2 grey fury glaring at the
  gem + grey lens splat (**Doodle**) → blackout vacuum + silent screen-shaking
  bellow + lone cloud *plop!* (**Boom**) → quiet 5-tile straight patrol →
  sliding-puzzle zigzag + gleaming bezel gem + extended bad-guy glare & slow
  *"hmmph"* smirk in front of light grey hedge + pink bunny ears poking up
  through Grim's hat as it walks into the arch (**Grim**).
- **Emotional button (Shots 13–15):** Opening Shot 13 on `0.75 s` of lonely,
  drooping Moy under the empty crown gives Moy a feeling to answer in Shot 15.
  Cog's blueprint unrolls across the grass to a repair plan that needs all five
  gems (and on, comically, across the island), and Cog freezes (`0.5 s`), taps all five empty
  sockets L→R with the wrench on its back (flashing 2-frame coloured gem
  ghosts), and shrugs with its whole body as the wrench slides off. Under that
  same dimmed empty crown in Shot 15, Moy holds a long look up at it, then sole
  camera eye contact before popping the *"Moy → 5 gems"* bubble, and hops off — landing the whole story's heart without a single word.

---

## 4. Asset List

Derived strictly from the 16 shots above. All visual assets are authored in
indexed `MOY64` (`device/device_canvas.py`) for the `384×240` world canvas
unless noted. Frame counts are on the **12 fps** character grid.

### Backgrounds (11 total)

| Asset ID | Used in | Canvas | Status & Reference |
|---|---|---|---|
| `BG-ISLAND-WIDE` | Shots 01, 07 | `384×240` (9 layers + light maps) | **Exists** in `docs/design/moy_island_look/layers/` (Pass 2: compact Game Machine with dark standby CRT and deck A button, canonical R-B-Y-G-K crown gems, and centred two-seat bench on the grassy Castle Hill terrace; five well-spaced canonical zones across the bay). Shot 07 reuses the dim ramp with all 5 zones still intact. |
| `BG-TERRACE-MED` | Shots 06, 13, 15 | `384×240` (layered + dead-CRT overlay) | **New** (adapts reworked `06_castle_hill` + `07_game_machine` at medium terrace framing with a two-seat wooden bench centred in front of the machine and the deck A button beside the upper body of a Moy standing on its seat; the cartridge's ridged top end standing out of the machine's right flank under the deck; reused across 3 shots, at ×2 for Shot 01's cut-in on the cartridge is the wide instead, and at ×3 as Shot 01's close view; reframed in 15 to keep empty crown top-left). |
| `BG-CRT-INSIDE` | Shots 02, 03, 04, 05 | `384×240` (interior CRT housing + exterior terrace backdrop) | **New** (dark rounded interior CRT frame with corner mounting bolts & red-hot overload rim variant, looking out through the glass onto sunny Castle Hill terrace with the game's sprites and the buffering ring on the inside of the glass; seen from inside, so left and right are mirrored: the machine's control deck at ×3 along the bottom with its A button at the left and its joystick at the right, the characters standing behind it; the whole view under the screen glass: scanlines, shaded corners, and a glare streak across the upper right corner). |
| `BG-SCREEN-CU` | Shot 01 | crop of `BG-TERRACE-MED`'s machine at ×3 | **Reuse** (the close view of the boot animation: the terrace machine upscaled ×3 around its `92×64` screen, so the glass is `276×192` and fills most of both framings, with a strip of the stone surround at each side; no layer of its own). |
| `BG-CROWN-CU` | Shot 14 | crop of `BG-TERRACE-MED` at ×3 | **Reuse** (the terrace crown, a dark band under the stone dome with 5 hollow diamond sockets and the fifth's silver bezel, cropped under the power-out grade and upscaled ×3; no layer of its own). |
| `BG-VALLEY` | Shot 08 | `384×240` | **New** (Brick Valley gatehouse & road bed authored intact so `FX-ZONE-BREAKS` curls the bricks live; reusable for Brick Valley intro & ending). |
| `BG-COVE` | Shot 09 | `384×240` | **New** (Chord Cove rock outcrop & musical-staff bay strip supporting forward and reversed wave/note scroll; reusable for Chord Cove intro & ending). |
| `BG-PEAK` | Shot 10 | `384×240` | **New** (full-colour mountain + foreground paint puddle where the yellow gem lands as plughole, draining into high-contrast pale stone peak & dark slate puddle, cut to ×2 for the reaction; reusable for Paint Peak intro & ending). |
| `BG-THEATRE` | Shot 11 | `384×240` | **New** (Foley Theatre exterior with lit→unlit marquee overlay & curtains; reusable for Foley Theatre intro & ending). |
| `BG-MEADOW` | Shot 12 | `384×240` | **New** (Maze Meadow obsidian arch far-right, lighter cool-grey notched hedge wall centre-right behind Grim, dark turf lawn & 5 shiftable light-stone path tiles; reusable for Maze Meadow intro & ending). |
| `BG-ISLAND-MAP` | Shot 16 (hub) | `384×240` | **New** (`shots_builder.make_s16_island_map`: an illustrated world map of the five zones in their §1 canonical places, each landmark a small picture of the place as its shot left it; `S16_BEACONS` and `S16_MOY` place the gems and the Moy marker). |

### Character Animation Sets (12 fps)

Every character in the film is drawn from the pixel character library
(`docs/design/moy_island_characters/pixel_rig.py`, owner 2026-12-04): one
design per character at three sizes, `close` (32 px body) for the wide and
close shots, `wide` (16 px) for a character distant in frame, `far` (8 px) for
a map or horizon dot. A close-up is a `close` sheet upscaled by a whole number,
so each expression exists at every size. A move is a run of library rows, and a
pose a move lacks becomes a new row there, never a drawing in a shot.

| Character | Move ID | Shots | Size | Library rows |
|---|---|---|---|---|
| **Moy** | `moy_cartridge` | 01 | `close` | `carry` (the cartridge on its head), `carry_hop`, `carry_walk`, `carry_walk` (eyes on the slot), `slot` (ready, the held rear-back, the drive that slides the cartridge off its head, the contact with the cartridge gone into the slot, the recoil, the grin, the smile at the slot), the detached `cart` row (a ridged yellow shell with a picture label) for the cartridge's top end standing out of the machine's flank from the clunk on, `glance` at Zip; `sleep` at night |
| **Moy** | `moy_play` | 02 | `close` ×3 | `hop` (up behind the deck), `play` (eyes up on the game), `nudge` (a lean away, the body driven back into the joystick and held two frames, the release), `curious`, `nudge_hm` (the nudge that does nothing), `wary` |
| **Moy** | `moy_inside_wait` | 03, 04 | `close` ×3 | `wary` (the look at Zip; never smiling once the game has frozen), `wait_up` (the worried wait on the ring), `hope_up` (the stretch up at each fake-out, the whole body taller: brows up and a small mouth at the first, worried brows at the second), `sad` (the first sag), `slump` (the deeper second one), `worried`, `surprised`, `track` |
| **Moy** | `moy_inside_worry` | 05 | `close` ×3 | `track` (Shot 04's last face across the cut), `wary` (with its one blink), `surprised`, `worried`, `terror` (the feral stage) |
| **Moy** | `moy_freeze_tumble` | 06, 07 | `close`, `wide` in 07 | `frozen` (Shot 05's popped eyes held across the cut, then a tremble), `blink`, `surprised`, `tumble`, `dazed_sit` |
| **Moy** | `moy_alone_droop` | 13 | `close`, ×2 in the cut | `droop_breathe`, `sit_watch` (sees the roll, lifts as it passes, follows it, looks at the plan) |
| **Moy** | `moy_crown_look_shrug` | 15 | `close` | `droop_breathe`, `sad_rise`, `sad_walk`, `sad_look_up`, `eye_contact`, `idea_shrug`, `determined_nod`; the bubble's face is `idle` at ×1 |
| **Moy** | `moy_step_off` | 15 | `close` | `hop` along arcs, `lens_smile` for the glance back |
| **Moy** | `moy_map_marker` | 16 | `wide` | `hop` |
| **Zip** | `zip_island_route` | 01 | `wide`, then `close` | `run` across the island; `run` and `hop` up the steps, `skid`, `hyped` on the terrace |
| **Zip** | `zip_watch` | 02 | `close` ×3 | `hop` (up behind the deck), `watch` (eyes up on the game, grinning), `watch_hop` (a bounce a frame after each of the little Moy's jumps), `watch_huh` (the grin gone), `impatient` (the look at Moy) |
| **Zip** | `zip_inside_impatient` | 03, 04 | `close` ×3 | `wait_up` (the flat wait on the ring), `hope_up` (the stretch up and the grin back at the first fake-out), `sad`, `side_eye` (one brow up at the second fake-out) and `harden` (as it fails), `impatient` (the hops at `2→4→6 Hz`, an airborne and a landed frame per stage: flat squint, furrowed brows, gritted teeth, then crossed eyes with sweat and a shake), `twitch`, `lock_on` (its headband ties the short `perk` ends behind its head, clear of Moy) |
| **Zip** | `zip_inside_mash` | 05 | `close` ×3 | `press` (taps and brisk slams), `feral_press` (feral slams), the ties two short striped ends behind the head that pull level on each drive and kick a pixel up the frame after each slam, never reaching Moy; a press's contact frame carries a `contact` (where the cap's top meets its front corner) |
| **Zip** | `zip_freeze_bolt` | 06 | `close` | `tense` (ties short and level), `relief` (ties hanging), `press` (the tap on A at `21.92 s`), `recoil`, `shiver_watch`, `hop_down`, `gulp`, `panic_lean` |
| **Zip** | `zip_streak` | 06, 07, 08 | `close`, `wide` in 07 | `run_panic` |
| **Zip** | `zip_skid` | 08 | `close` | `skid` |
| **Zip** | `zip_guilty_stare` | 08 | `close` | `wary_up`, `surprised`, `guilty`, `guilty_dart` |
| **Chill** | `chill_unbothered` | 09 | `close` | `foot_tap`, `glint`, `cool_nod`, `lounge` |
| **Doodle** | `doodle_grey_fury` | 10 | `close`, ×2 in the cut | `paint_dab`, `look_up`, `surprised`, `worried`; `grey_idle`, `grey_check`, `grey_gasp`, `grey_glare`, `grey_spin` |
| **Boom** | `boom_bellow` | 11 | `close`, ×2 in the cut | `walk_glum`, `frown_up`, `inhale`, `bellow`, `spent`, `look_up_hush`, `hush_blink` (the look-ups with pupils high and the face tipped up the body) |
| **Grim** | `grim_approve_exit` | 12 | `close` | `walk`, `stare`, `glare`, `smirk`, `turn_away` |
| **Grim** | `grim_bunny_peek` | 12 | `close` | `away_ears`: walking into the arch seen from behind, the plush bunny's ears rising up through the hat's crown |
| **Cog** | `cog_march_blueprint` | 13 | `close`, ×2 in the cut | `march`, `bump_drive` (stretch back, wind-up squash, the drive into the roll, follow-through), `happy` |
| **Cog** | `cog_crown_freeze` | 13 | `close` | `look_up`, `freeze` |
| **Cog** | `cog_wrench_slump_cu` | 14 | `close` ×3 | `tap_back_wide` (the first hops, still wide-eyed from the freeze), `tap_back` (its airborne frame's `prop_tip` on each rim), `search_up` (lower after each empty socket), the detached `wrench`, `watch_fall`, `shrug_bare` |
| **Cog** | `cog_stays` | 15 | `close` | `bare_drop` (the landing off the machine), `bare_look_up` (wide eyes up at the crown), `bare_watch`, `go_on`; the dropped `wrench` lies flat on the deck |

### Effects & Props (15 sets)

| Effect ID | Shots | Contents & Rough Frames | Status & Reference |
|---|---|---|---|
| `FX-AMBIENT-ISLAND` | 01 | Birds (`2 fr`), clouds, grass tufts (`2 fr`), water shimmer cycle, god rays, crown gem cycle | **Exists** in `docs/design/moy_island_look/layers/props_sheet.png` and `docs/design/moy_island_look/build_assets.py`. |
| `FX-SNEAKER-SMOKE` | 01, 06, 08 | Multi-size white/grey skid puffs, route trail wisps & speed lines (`4` sprites) | **Partially exists** in `docs/design/moy_island_look/layers/props_sheet.png` (3 smoke sizes + speed lines for Shot 01). |
| `FX-BOOT-ANIM` | 01 | The console's own boot animation, wordmark included (the film's one piece of text), at the screen's `276×192` in the close view, each of its colours drawn in the nearest `MOY64` colour | **Built** (`firmware/web_runner/boot_anim.js`, embedded in the look viewer's bundle by `docs/design/moy_island_look/build_assets.py`). |
| `FX-GAME-PICTURE` | 02–06 | *Moy's Jump* (`system_carts/moybyte.moys_jump.moy`'s own tiles and jump) played on a fixed course and drawn on the inside of the glass: only its sprites, the little Moy, the coins and one row of grass and brick tiles, at ×2, mirrored, with no sky, inside a thin bright frame, each with a 1 px black rim and a 1 px glow and the little Moy with a white rim besides, the ground strip above the heads and the little Moy between the two; the same in whole 2, 4 and 8 px blocks (each block one colour, never a blend), torn in bands on a press; Shot 06's terrace screen shows the whole picture, sky and all, at `92×64` | **Built** (`MoysJumpSim`, `gamePicture`, `drawGlassGame` in the look viewer). |
| `FX-BUFFER-RING` | 02–06 | A video's buffering ring in the middle of the glass above the game's strip, clear of both faces and of the little Moy: eight dots on a dark see-through disc, a white head chasing round with a fading tail, one dot a frame; it slows, stutters and stops with every dot dim; a press knocks a dot off (it flies out to its side and falls), the burp turns the dots green, Stage 3 flickers them | **Built** (`drawSpinner` in the look viewer). |
| `FX-OVERLOAD` | 05, 06 | Rising steam puffs (`4 fr`), A-button sparks (`3 fr`), red-hot inner bezel & pipe halo, rattling corner bolts (`2 fr`), tumbling loose bolt (`3 fr`) | **New.** |
| `FX-BURST-POP` | 06 | 2-frame index-`7` flash, comic soot/sparkle cloud (`6 fr`), 5 spinning diamond gems (`3 fr`), tiny soot smudge | **New.** |
| `FX-GEM-TRAILS` | 07–12 | 5 wide bay fanning comet arcs in §1 canonical R-B-Y-G-K order (`MOY64` indices `8`, `12`, `10`, `11`, `55`/`6`) aimed at §1 zone positions + medium-scale incoming streaks, impact cores & rings (`4 fr`) + Meadow gleaming silver-bezel 4-point star glint (`4 fr`) | **New.** |
| `FX-ZONE-BREAKS` | 08–12, 16 | Valley live flat→spaghetti brick curl ripple (`6 fr`); Cove tide pull-out baring sand + forwards→backwards staff & 2× surprised fish flip (`5 fr`); Peak converging paint ribbons & whirlpool vortex swirling colour off mountain & Doodle into the yellow gem plughole (`6 fr`); Theatre marquee bulbs off-sweep & collapsing rooftop rings (`4 fr`); Meadow 5 light-stone path tiles clack-sliding into a broken zigzag (`4 fr`) + patrolling→spinning guard-bot (`12×12`, `4 fr`) with orbiting dizzy stars; ambient broken loops for Shot 16 | **New.** |
| `FX-GREY-SPLAT` | 10 | Grey paint blob leaving the brush tip and growing toward the lens (`2 fr` at 12 fps), then the camera-corner splat sticking & sliding down (`6 fr`) | **New.** |
| `FX-SHOCKWAVE-CLOUD` | 11 | Concentric sound-wave rings (`4 fr`) + the cloud: dozing, jolted by the outermost ring, flung up and squash-plopped (dozing, startled and plopped frames) | **New.** |
| `FX-BLUEPRINT-ROLL` | 13 | One bright blueprint-blue sheet with crisp white margins and a dotted cyan grid: the roll (a white-backed paper cylinder lying across the sheet, its near end a turning blue-and-white spiral) travelling at full size on the terrace as it lays the sheet behind it, the grid and plan revealed as they are laid, the last curl flipping over, the end's bounce and curled corner; the sheet is drawn on along its whole length (`drawBlueprintPlan`): the plan proper (stamp, the Game Machine's front elevation, the crown's detail with the five coloured gems on leader lines, side section, gear train), five zone sketches each with its gem, then Cog's doodles; the island wide's strip carries miniature plan ticks | **New.** |
| `FX-EMPTY-SOCKETS` | 14 | Drifting socket dust motes (`3 fr`), hollow bezel glint (`2 fr`), and 2-frame coloured gem ghosts (R, B, Y, G, K) fading back to hollow on each wrench tap | **New.** |
| `FX-MOY-BUBBLE` | 15 | Pop-in rounded pixel speech bubble (`4 fr`) leading with tiny Moy face → arrow → 5 coloured gem dots (R-B-Y-G-K; zero text) | **New.** |
| `FX-MAP-PINS` | 16 | 5 gem beacons (`11 px` diamonds over their shadows, a two-ring ping on arrival, a glint that comes and goes), Maze Meadow's selection rings, the hopping Moy marker (the library's `wide` Moy `hop` row over its shadow), the sea's two-frame sparkle | **New** beacons & rings. |

### Sounds (all **New** — zero spoken words)

| Group | Cue IDs & Descriptions | Shots |
|---|---|---|
| **Ambient** | `SFX-SURF` (soft morning sea wash), `SFX-BIRDS` (morning chirps + confused single chirp) | 01 |
| **Terrace** | `SFX-BENCH` (a soft thump as each hops up behind the deck), `SFX-STEPS` (light terrace walk & castle-step hops) | 02, 15 |
| **Game Machine** | `SFX-STICK` (the joystick's click on each of Moy's nudges), `SFX-BTN-CLICK` (crisp arcade A press, pitch-escalating variants + Shot 06 final dry click at `21.92 s`), `SFX-CART-CLUNK` (the cartridge's slide and seating *clunk*; the screen's relay click, thump, rising blip and hum), `SFX-BOOT-CHIME` (the console's own boot chime, the kernel's recording, under the boot animation), `SFX-GAME` (*Moy's Jump*'s tune, jump blip and coin chirp as chip notes, crushed (lower sample rate, fewer steps) as the picture drops to blocks; the stuck note; the held buzz the freeze cuts off), `SFX-BUFFER-TICK` (the screen's hum and the ring's tick on each step; a fake-out's bright notes cut dead and its *bzzt*; the slowing ticks and the stop's *bwoop*), `SFX-BURP` (wet brass burp), `SFX-TEAR` (a crushed zap on each contact as the glass tears), `SFX-STEAM-WHISTLE` (rising kettle whine + bolt rattle), `SFX-PFFFT-TINK` (tiny steam squeak + loose bolt drop), `SFX-BURST` (*KA-BOING-PFFWOOOSH* + 5 L→R zone-timbre cork pops), `SFX-WRENCH-TINK` (5× hollow socket taps L→R pitched to Shot 06's cork pops + gentle wrench drop) | 01–06, 14 |
| **Zone Breaks & Gags** | `SFX-ZOOOM` (progressively closer island-route doppler across Maze Meadow, Brick Valley & bridge + exit + Valley overshoot), `SFX-SKID` (terrace arrival & rubber *SKRRRT!*), `SFX-GEM-WHISTLE` (bay split fan + 5 incoming zone whistles), `SFX-BOING-BRICK` (springy brick curl), `SFX-REV-CHORD` (splash + vinyl scratch → receding tide slosh + backwards wave + fish bloop), `SFX-DRAIN` (wet paint-puddle *PLOP!* + swirling plughole *glug-glug-slurp!*), `SFX-POWER-DOWN` (*bwooop* into `1.7 s` total silence), `SFX-SHUFFLE` (dry stone *tink* + sliding-tile puzzle *clack-clack!*), `SFX-SPLAT-SQUEAK` (brush swish, wet splat, rubbery slide), `SFX-CLOUD-PLOP` (lone soft roof *plop* breaking Boom's silent bellow), `SFX-BLUEPRINT` (muted paper bump, steady low-mid rolling body with irregular dry paper crackle and soft stone-step knocks, faint distant wide roll, dry curl flip and tiny landing *tick*), `SFX-BUBBLE-POP` (warm UI pop), `SFX-BEACON-PING` (5 pitched map pings in crown order R-B-Y-G-K + Maze pulse chime) | 01, 04, 06–16 |
| **Non-verbal Vocalisations** | `VOX-ZIP-CHIRP` (curious *"Ooh?"*), `VOX-ZIP-EEP` (panicked *"Eep!"* + guilty squeak), `VOX-DOODLE-GASP` (scandalised gasp), `VOX-GRIM-GRUNT` (dry *"hmmph"*), `VOX-COG-SIGH` (resigned *"can't"* sigh), `VOX-MOY-HUM` (determined *"mm-hm!"*) | 04, 06, 08, 10, 12, 14–15 |

### Music Cues (all **New**)

| Cue ID | Shots | Time | Musical Shape |
|---|---|---|---|
| `M1: Sunrise Theme` | 01 | `0.0–8.00 s` | Warm major marimba/kalimba & flute sunrise motif; swells briskly under Zip's island route and Moy's hop with the cartridge, and carries on under the boot chime to Zip's arrival. |
| `M2: The Game, Then the Ring` | 02–04 | `8.00–17.75 s` | *Moy's Jump*'s own chip tune, a note every `0.25 s`, a jump blip on each nudge of the stick and a chirp per coin; the notes are crushed as the picture drops to blocks (a lower sample rate and coarser steps at `2 px`, more at `4 px`), one note sticks on the stutter, and the held last note cuts dead on the freeze (`11.17 s`). After it there is no music: the screen's hum and the buffering ring's soft tick on each step, the tune back bright for the sharp frames of each fake-out (three from `13.25 s`, five from `15.08 s`) and cut dead with a *bzzt* (`13.50 s`, `15.50 s`), nervous sneaker taps on Zip's landings, the ring's ticks thinning and falling as it slows and a crushed descending *bwoop* as it stops (`17.25 s`). |
| `M3: Overload Build` | 05 | `17.75–20.75 s` | A clack and a falling blip on each press of Stages 1–2 as a dot is knocked off the ring, then from Stage 3 (`19.67 s`) the kettle and a chromatic climb, a note a frame from `19.75 s`, with a clack on every feral contact — **hard cutoff to total silence** at `20.75 s` (Shot 06 is intentionally tacet so the `1.25 s` fake-out hold, dry A click, and five pitched cork-pops carry the rhythm). |
| `M4: Five Trails` | 07 | `25.00–26.00 s` | Five fanned, pitched arching gem whistles (R-B-Y-G-K) sweeping across the bay into the first zone arrival. |
| `M5: Five Breaks & Guardians` | 08–12 | `26.00–42.25 s` | Five cause-and-effect zone beds — each opens on intact ambient (with a quiet `0.25 s` empty-road beat in 08), snaps on gem impact + zone-break stinger, and rides its guardian micro-leitmotif (snare flutter, backwards bass, angry oboe trill, blackout vacuum silence broken only by cloud *plop!*, low Grim bassoon + ominous semitone drop under the extended bad-guy hold). |
| `M6: Hero Resolve & Map` | 13–16 | `43.00–60.75 s+` | Quiet lonely `0.75 s` opening on Moy alone (`42.25–43.00 s`), quirky march for Cog (`42.92–45.67 s`, then silent while the roll runs on, back from `47.50 s` to the freeze at `48.50 s`), five pitched wrench taps + deflated slide (`49.40–52.35 s`), warm brave bell-and-lead motif entering as Moy turns to the lens (`54.30 s`), blooming into the looping island hub-map theme (`58.00 s+`). |

---

## 5. Decisions (owner, 2026-12-03)

1. **Dedicated centred island map for Shot 16:** Shot 16 transitions into a
   dedicated centred `BG-ISLAND-MAP` (reusing zone landmarks and `MOY64` ramps
   from `BG-ISLAND-WIDE`) rather than panning the wide terrace scene, giving
   all five zones generous target room on the 2.8″ T-Deck.
2. **Doodle's grey splat stays in Shot 10:** Doodle flings a grey paint splat
   onto the lens in Shot 10; the triumphant yellow camera splat in Paint Peak
   plays as its callback.
3. **Grim's bunny ears peek in Shot 12:** The pink plush bunny's ears rise
   *after* Grim's stare, up through the crown of Grim's own hat as it walks
   into the arch (`37.56 s`), and sink in with it, so the secret plainly
   belongs to Grim while its stare and smirk stay uncluttered.
4. **Close-ups are the library sheets, upscaled (owner, 2026-12-04; it
   replaced 2026-12-03's dedicated `48×48` close-up sprites):** Shots 03–05
   (inside-screen big Moy and Zip) and 14 (Cog and the crown) show the pixel
   library's `close` sheets nearest-neighbour upscaled by a whole number (×3 in
   03–05 and in 14) with nothing added, so each character has one design at every
   size and the close-ups are scaled pixels on purpose.
5. **Skip behaviour (hold any button for 1 s, no dead time):** Holding any
   button for `1.0 s` fills a short on-screen hold ring and skips straight to
   the Shot 16 island map. There is no lockout or dead time at the start of
   the cold open (earlier owner decision, recorded 2026-12-03).
6. **Cause-and-effect consequence shots (Round 1 restructure, owner 2026-12-03):**
   The old `4.0 s` wide panorama of all five gems landing is replaced by a brief
   `1.0 s` bay split beat (Shot 07: five trails leaving Castle Hill in five
   directions), and each guardian shot (`08–12`) opens intact, lands its gem in
   frame, breaks the zone on impact, and plays the guardian's in-character
   reaction in one shot.
7. **Round 2 animatic revision (`46.75 s` / `561 frames`, 2026-12-03):**
   Acts on every finding in `docs/history/moy_island_reviews_2026-12/animatic_review_round1.md`:
   - Trimmed setup drag in Shots 02–03 (`-1.75 s` combined; bezel reflection,
     cloth set-down, second stool bounce, and bar slip-back dropped) so Zip
     arrives before `10 s`.
   - Stretched Shot 06's fake-out Beat to `1.25 s` (relief exhale + Zip leaning
     back toward A on the burst) and staggered the burst (`gems first →
     Moy tumble → Zip gulp & bolt`).
   - Unified crown, Shot 06 pops, Shot 07 stagger, Shots 08–12, Shot 14 taps,
     Shot 15 bubble dots, and Shot 16 map pings onto one canonical L→R order:
     **red, blue, yellow, green, black**.
   - Made Boom's bellow in Shot 11 **completely silent** (obeying Foley
     Theatre's rule; cloud *plop!* is the sole sound).
   - Extended intact pre-rolls to `1.0 s` in Shots 09 (visibly pulling out the
     tide + 2× surprised backwards fish) and 12 (one full straight guard-bot
     patrol leg + right-side bunny ear only after Grim turns).
   - Dropped the crown hatch in Shot 13 (adding `0.75 s` of lonely drooping Moy
     up front and running Cog's endless blueprint a full `1.0 s` with paper
     sound continuing under the cut) and turned Shot 14 into Cog tapping all
     five empty sockets L→R before slumping.
   - Expanded Shot 15 to `4.5 s` with the dimmed empty crown kept top-left,
     Cog exiting left, and a `0.5 s` direct eye-contact hold before the
     bubble.
   - Recorded Zip's guilty stare (with a quick overshoot skid-back micro-gag)
     in `docs/design/moy_island_story_2026-12.md` so script and story agree.
   - Defaulted on-frame debug labels **OFF** in the player and contact sheet so
     every shot is judged strictly wordless.
8. **Round 3 animatic lock (`45.75 s` / `549 frames`, 2026-12-03):**
   Locked the cold open cut after acting on all 10 findings and retimes in
   `docs/history/moy_island_reviews_2026-12/animatic_review_round2.md` — fixing Zip's
   final trigger press on A (`16.42 s`), Maze Meadow's sliding-tile path,
   lighter grey hedge backing, and gleaming obsidian gem, Cog's 5-gem blueprint
   payoff, 2-frame coloured socket ghosts, and *"can't"* shrug,
   §1's unified island geography across Shots 01, 07, and 16 with crown-order
   map pings, the white-and-lavender checkered cloth, Paint Peak's puddle
   plughole swirl-drain and reaction close-up (aiming Doodle's glare at the
   gem), dim-scene character colour protection, Shot 08's `0.25 s` empty-road
   overshoot beat, the `-1.0 s` pacing retimes, and Moy's face-led *"I'll go"*
   bubble.
9. **Grim portrayed as the bad guy in the opening (owner, 2026-12-03, Round 4):**
   Hold on Grim one second longer in Shot 12 (`3.00 s → 4.00 s`, bringing the
   cut to **`46.75 s` / `561 frames`**) — `1.0 s` menacing stare with narrowed
   yellow eyes (`33.65–34.65 s`) under a low semitone bassoon drop plus `0.8 s`
   lingering smirk and slow nod (`34.65–35.45 s`) before he turns inside — so a
   child reads Grim as the bad guy in the cold open. Grim is still not a
   villain in the story (`docs/design/moy_island_story_2026-12.md` stays
   unchanged on Grim's subversion); this is solely how the cold open frames him.
10. **Plausible opening terrace staging (owner, 2026-12-03, Round 4):** In Shots
    01–06 (and carried through Shots 13 and 15), the seat sits in the
    **middle, in front of the Game Machine**, never off to the side. Moy
    polishes the machine from the right side, then walks over and hops onto
    the seat; Zip arrives and stands to **Moy's right** beside the
    right-of-centre deck A button, never stretching or reaching over Moy. With
    no arms (owner, 2026-12-04), the seat is a two-seat wooden bench whose seat,
    below the deck's front lip, puts A beside the upper body on the right of a
    Moy standing on it, so both presses are body taps (refinement brief, 2026-12-04).
11. **Inside-the-machine framing for the wait and mash (owner, 2026-12-03,
    Round 4):** Shots 03–05 are framed **from inside the Game Machine looking
    out through the CRT screen behind the hollow loading bar**, so Moy's and
    Zip's huge funny faces (patient waiting, escalating impatience, Zip's feral
    mashing face, and Moy's giant worry) fill the frame; Shot 06 cuts back
    outside for the silent freeze, bulge, final body tap, and burst.
    Seen from inside, left and right are mirrored against the terrace
    (owner, 2026-12-04): A bottom-left, joystick bottom-right, Zip left, Moy
    right.
    The Round 4 change log and retime table live in
    `docs/design/moy_island_coldopen_animatic/README.md`.
12. **Grassy terrace & wide-shot scale (owner, 2026-12-03):** Keep Castle Hill's
    grassy hilltop terrace from `docs/design/moy_island_look/` (the pixel style
    reference). Shrink the Game Machine relative to the island in Shot 01 so
    all five zones read as five distinct, uncrowded places in §1's canonical
    geography; later shots move onto the terrace, so the establishing wide does
    not need the machine oversized.
13. **Shot 01 updated to Round 4 story staging (owner, 2026-12-03):** Drop the
    standalone Big Red Button pedestal from the opening pixel scene (the
    machine's own deck A button replaced it), centre the seat (the two-seat
    bench of Decision 10) in front of the machine, set the five crown gems in canonical R-B-Y-G-K order,
    and stage Moy at the machine's right side.
14. **Zip's island-route entrance in Shot 01 (owner, 2026-12-03):** Replace the
    old left-right-left foreground dash with a readable route across the island
    — Zip zips through Maze Meadow, then Brick Valley, across the terracotta
    bridge, behind Castle Hill, and onto the grassy terrace to Moy, trailing
    sneaker smoke legible at console resolution.
15. **One Zip design in two sizes on Shot 01's route (owner, 2026-12-03):** Zip
    stays one single character design drawn from one definition (the pixel
    library's, Decision 17) the entire way (same notched
    body, crimson/plum/pink palette, yellow-white sweatband and fluttering
    tails, red-white sneakers, eyes, and 1 px black outline — only pose,
    horizontal facing, and the size step change). Across Maze Meadow, Brick
    Valley, and over the bridge Zip is small (the library's 16 px `wide` sheet,
    its run cycle); after the bridge Zip disappears behind the
    castle hill the machine stands on; a beat later Zip comes up the terrace's
    steps at full cold-open size and skids in beside Moy (the arrival: owner,
    2026-12-05). Exactly two sizes (16 px far, 32 px
    near), with Castle Hill hiding the switch and no intermediate sizes.
16. **Longer Shots 01, 14 and 15; Cog stays in Shot 15 (owner, 2026-12-04):**
    Shot 01 grows from `3.5 s` to `5.5 s` so it runs Zip's whole island route
    and arrival bounce; Shot 14 from `1.5 s` to `4.0 s` because its five taps
    were too fast; Shot 15 from `4.0 s` to `5.0 s` because Cog no longer
    trudges off: Cog stays under the crown and Moy is the one who leaves. The
    film runs `52.25 s` (`627 frames`); the stand-in animatic keeps the
    earlier `46.75 s` cut. Later the same day the owner kept Shot 16 at the
    `2.75 s` the viewer plays rather than `2.25 s` (owner, 2026-12-04: "it's
    fine to be longer"), so the film ran `52.75 s` (`633 frames`). On
    2026-12-05 Shot 13 grew to `3.5 s` for the longer blueprint unroll, and the
    same day to `6.75 s` so the unroll runs on across the island (owner,
    2026-12-05: "unrolling forever"), so the film ran `56.50 s`; Shots 03 and 04
    grew to `3.25 s` and `3.75 s` so the loading bar's stall reads (owner,
    2026-12-05), and the film ran `58.25 s`; Shot 06 grew to `4.25 s` so Zip
    stays on the bench through the burst and Moy's tumble and hops down before
    it stares, gulps and bolts (review round 2, 2026-12-05), and the film ran
    `59.00 s` (`708 frames`) until Decision 18.
17. **Every character from the pixel character library (owner, 2026-12-04):**
    No shot keeps its own character drawing: each frame is a row of
    `docs/design/moy_island_characters/pixel_rig.py`'s sheets, picked by row
    name and placed by anchor on the ground line, and a pose the film lacks
    becomes a new row there at every size. `close` (32 px) serves the wide and
    close shots, `wide` (16 px) a character distant in frame, `far` (8 px) a map
    or horizon dot. The characters grew by about a third against the earlier
    sprites while the machine, console and terrace kept their size, and the
    small props they touch (the bench, the cap of A, the crown sockets) moved
    so feet and contacts land on the sheets' data. Grim is the library's
    black-hat design.
18. **The opening is a game that buffers (owner, 2026-12-05):** nobody read
    Moy's polishing or the stalled loading bar, so Shots 01–04 are recut
    around what children know: Moy slots a cartridge into the Game Machine,
    the console's own boot animation plays in a close view of the screen, Moy
    plays *Moy's Jump* with the joystick, and the game drops to blocks,
    freezes and shows a video's buffering ring. The polishing, the cloth, the
    loading bar and the terrace walk to the bench are gone (Decision 13's
    staging of Moy at the machine's right side stands; it carries the
    cartridge there). A first build showed the game over Moy's and Zip's
    shoulders and had Zip hop across Moy to reach A; the owner replaced both
    the same day: the game is seen from inside the console, on the glass in
    front of the faces, in one view from Shot 02 to Shot 05, and nobody swaps
    places (Moy at the joystick, Zip at A). Shot 01 ran `7.25 s`, Shot 02 runs
    `4.5 s`, Shot 03 `2.25 s` and Shot 04 `3.0 s`; Shots 05–16 keep their
    lengths and start `1.00 s` later than in Decision 16's cut, and the film
    ran `60.00 s` (`720 frames`). Shot 01 then grew to `8.00 s` for the ×2
    cut-in on the cartridge going in (review round 4, 2026-12-07): Shots
    02–16 start `0.75 s` later and the film runs `60.75 s` (`729 frames`).
