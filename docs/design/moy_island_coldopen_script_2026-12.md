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
- **Close-up on the slow screen:** Shots 03–05 are framed **from inside the
  machine looking out through the CRT screen**, behind the hollow loading bar,
  so Moy's and Zip's faces read huge while foreshadowing Grim's later reveal
  that the machine was already sick before Zip touched it.
- **No villain:** Trouble comes from character flaws; Grim only looks menacing.
- **Wordless for ages 4–8 (funny for adults too):** Zero on-screen text, zero
  spoken dialogue. Storytelling relies on pantomime, silhouette, non-verbal
  vocalisations, sound effects, music, and Moy's picture-only bubble.
- **Cadence:** **59.00 s** total runtime (**708 frames** on a 12 fps character
  grid; camera pans, shakes, particles, and palette cycling update at native
  display cadence). The look viewer's Play all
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
- **Close-ups are the same design, only bigger:** Shots 03–05 and 14 are
  whole-number nearest-neighbour upscales of the pixel library's `close`
  sheets, never separately drawn busts (Decision 4).
- **Shot 02's body tap starts the loading:** the CRT wakes on Shot 03's loading
  UI with an empty bar, and Shot 03 lights the first chunk on the cut.
- **The checkered cloth is gone after Shot 02:** it slides off the cabinet into
  the grass while Moy admires the glint, and no later shot shows it.
- **Colour sits between the original strong colours and the 2026-12-04 mute**
  (brief §3), and Zones 08–12 match Shot 01's richness.
- **Shot 14:** Cog taps the sockets with the wrench on its back.
- **Shot 15:** a long look at the empty crown; Moy does not shake itself off.
- **Shot 01 runs Zip's whole route:** `5.5 s`, so Zip crosses the island and
  bounces beside Moy to the cut; every later shot and cue moves `2.0 s` later.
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
  contact frame stays. The library's `press` rows (Moy, Zip) and Zip's
  `feral_press` are these frames.
- **The blueprint unrolls as an action you can watch:** Cog bumps the roll, the
  roll travels along the grass laying the sheet behind it, runs out, and its
  last curl flips flat; the five-gem drawing on the flat sheet is the point of
  Shot 13.
- **The unroll's length is the joke:** "the unroll should be even longer in
  length so that we have the comical effect of it unrolling forever". The roll
  keeps one steady pace and its size well past the end of the plan, out of the
  frame and on across the island, while Moy and Cog follow it with their eyes
  and stare after it; then Cog just points at the plan at its feet.
- **The loading bar visibly stalls:** "for the loading bar im not sure we
  convey correctly that it has stalled". The bar sits in a dark framed panel
  of the screen's interface with nine countable blocks; it fills on an even
  beat so the viewer learns it, stops one block short and the empty slot
  blinks on that beat; the last block flickers on for a frame and drops out,
  twice, while Moy and Zip lean in and sag; then the bar loses a block, which
  sets Zip off on the button, and each press knocks off another.
- **No pedestal inside the screen:** in Shots 03–05 the A button sits on the
  console's own control deck, which runs along the bottom of the view in Shot
  02's material, button and joystick, with the characters standing behind it.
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
  screen holds without it for a beat, and the full-size Zip pops up at the
  head of the terrace's steps, where Shot 02 finds it and where it bolts back
  down in Shot 06.
- **A seated Moy shows two feet:** its body rests on the ground with two feet
  poking out in front (no feet and a flat bottom at the 8 px size), never a
  band cut into four stubs.

---

## 1. Logline, Beats & Island Geography

**Logline:** On a golden sunrise overlooking Moy Island, tiny caretaker Moy
polishes the Game Machine from its side on Castle Hill's grassy terrace,
shimmying a white-and-lavender checkered cloth against the cabinet, while
impatient Zip zips across the island through Maze Meadow, Brick Valley, and the
bridge right up to Moy; moving onto the terrace, Moy steps back to admire the
glint (the cloth slides off into the grass unnoticed), walks over to the bench
centred in front of the machine while Zip fidgets on the grass and watches,
hops up, and politely bonks A with the front corner of its body,
and the screen wakes on an empty loading bar; seen from inside the machine
behind the loading bar, the bar ticks in on a beat and stops one block short,
the last block won't stick, and the bar loses a block while impatient Zip skids in beside Moy, builds through hilarious impatient
faces, and body-slams A faster and faster beside wide-eyed worried Moy, until a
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
| **1. Setup** | `0.0–9.0 s` | `9.0 s` | 01–02 | Sunrise peace over the five spaced canonical zones and grassy Castle Hill terrace (smaller wide-shot machine, centred two-seat bench, Moy polishing the right side); small 16 px red Zip zips through Maze Meadow, Brick Valley, and over the bridge, runs behind Castle Hill, and a beat later pops up the terrace's steps at full size to skid in beside Moy with sneaker smoke; cutting closer onto the terrace, Moy finishes polishing while Zip fidgets on the grass to the right, leaves the cloth where it slid into the grass, walks to the bench, hops up, and body-taps A, waking the screen on an empty loading bar. |
| **2. Escalation** | `9.0–19.0 s` | `10.0 s` | 03–05 | Framed from inside the machine looking out behind the loading bar's panel: the bar ticks in block by block on a steady beat and stops one block short, its last block flickers on and drops out twice, and the bar goes backwards; Zip skids in to Moy's right, builds impatient faces, and mashes A right below the glass beside giant worried Moy. |
| **3. The Burst** | `19.00–24.25 s` | `5.25 s` | 06–07 | Hard cut back outside: a `1.25 s` fake-out hold ends when Zip (on the bench at Moy's right, A at its side) lands one dry body tap (`20.17 s`, 1-frame bulge) triggering a staggered burst (gems pop first, then Moy tumbles off the bench onto the grass, then bright-red Zip gulps and bolts); five gem trails fan across the bay to each zone's canonical position. |
| **4. Consequence** | `24.25–51.25 s` | `27.0 s` | 08–14 | Five cause-and-effect zone shots — each gem streaks in, breaks its zone live on impact, and triggers its guardian's reaction (Zip's empty-road overshoot + guilty stare, Chill's crisp tide pull-out & nod, Doodle's puddle plughole swirl-drain + gem glare, silent Boom, Grim's sliding-tile zigzag + silver-bezel gem + extended bad-guy stare and smirk); Moy sits alone until Cog arrives with a 5-gem blueprint, taps all five hollow sockets with the wrench on its back (a 2-frame coloured ghost on each), and shrugs *"can't"* with its body as the wrench slides off. |
| **5. Call to Action** | `51.25–59.00 s` | `7.75 s` | 15–16 | Under the dimmed empty crown, Moy and Cog hold a long look up at it; Moy makes sole direct eye contact, pops the picture-only *"Moy → 5 gems"* bubble, and hops off down the steps while Cog stays and watches it go; the island hub map opens with crown-order pings and Maze Meadow pulsing. |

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
a Moy standing on the seat. Moy polishes from
the right side of the machine facing left, then walks over and hops onto the
bench; Zip arrives from the right (Brick Valley bridge), stands on the bench
directly to **Moy's right** with A at its right side, so every press is a body
tap (never a reach over Moy), and later bolts back right.
Shots 03–05 look **out from inside the machine through the CRT screen behind
the hollow loading bar**, so left and right are mirrored against the terrace
shots: Zip and the A button on the left, Moy and the joystick on the right, every
sprite facing the other way and the bar filling right-to-left; Shot 06's cut back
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
total **59.00 s** (`708 frames`; Shot 16 holds live on the interactive map after
`59.00 s`).

| # | Time (len) | Location | Framing & Camera | Action & Staging (L–R, eye-lines) | Sound & Music (no dialogue) | Lighting Beat | Art Needed (BG / Chars / FX) |
|---|---|---|---|---|---|---|---|
| **01** | `0.0–5.5 s` (`5.5 s`) | Castle Hill grassy terrace & Moy Island bay | **Wide establishing.** Grassy Castle Hill terrace foreground-left with compact Game Machine (dark standby CRT, deck A button, centred two-seat wooden bench, Moy polishing right side), sun centred in the open bay channel, and five well-spaced zones across the island in §1 canonical geography. Gentle `4 px` parallax settle R→L (`0.0–1.8 s`), then lock. | Golden sunrise (`0.0–0.40 s`): birds glide, sea shimmers, Paint Peak drips, Chord Cove note-waves roll in, Foley marquee chases; tiny **Moy** stands on the sunny grass right of the machine polishing with the white-and-lavender checkered cloth pinned between its side and the cabinet, bobbing so the cloth rubs. At `0.40 s`, **small (16 px `wide`) red Zip** runs through **Maze Meadow** (`0.40–1.38 s`), bursts out the obsidian arch down the cove-rim trail into **Brick Valley** and through its gatehouse (`1.38–2.47 s`), crosses R→L over the terracotta **bridge** (`2.47–3.03 s`), and **runs behind Castle Hill**: the bridge passes behind the hill, whose stepped shoulder wipes Zip off the deck (`3.03–3.20 s`, f37–f38). For a beat there is **no Zip on screen** (`3.25–3.92 s`, f39–f47): Moy keeps polishing, dust rises from behind the hill and feet patter. Then Zip **pops up the terrace's steps at full cold-open size** (same single character design, no intermediate sizes): headband and head first from behind the treads (`4.00–4.08 s`, f48–f49), a leap over the top tread (`4.17–4.25 s`, f50–f51, the library's `hop`), down onto the lawn into the brake-skid beside **Moy** (`4.33–5.08 s`, f52–f60), trailing sneaker smoke readable at `320×240`; Moy glances back over its shoulder and grins (from `4.58 s`, f55). On the island a fading line of white speed dashes trails the tiny runner. Zip bounces eagerly beside smiling Moy (`5.08–5.50 s`, f61–f65), standing at the head of the steps where Shot 02 finds it, while an overhead bird halts mid-flap (`1.65–2.55 s`) to peer down. | `M1: Sunrise Theme` (warm marimba + flute), soft surf, birds. Rising doppler *ZOOOM!* across Maze Meadow (`0.42 s`), Brick Valley (`1.70 s`), and bridge (`2.50 s`), curious bird chirp (`1.95 s`), five quickening footfalls from behind the hill (`3.30–3.90 s`), a rising *bwip* as Zip pops up (`4.00 s`), snappy terrace braking *SKRRRT!* (`4.36 s`), Moy's happy hello (`4.69 s`) and two hyped bounce *boings* (`5.10`, `5.36 s`) under the sunrise theme's closing phrase (`3.90–5.10 s`). | **Morning Sunrise:** warm `morning` ramp, Bayer god rays, a steady sun disc (no pulsing ring), cycling water shimmer & 5 glowing canonical crown gems (R-B-Y-G-K). | **BG:** `BG-ISLAND-WIDE` (`docs/design/moy_island_look/layers/`). **Chars:** `moy_polish`, `zip_island_route`. **FX:** `FX-AMBIENT-ISLAND`, `FX-SNEAKER-SMOKE`. |
| **02** | `5.5–9.0 s` (`3.5 s`) | Castle Hill grassy terrace | **Medium.** Grassy terrace foreground, Game Machine left-of-centre (5 crown gems gleaming R-B-Y-G-K, waist-height deck with joystick left + chunky **A button** right-of-centre, **two-seat wooden bench centred in front of the machine**), a flight of worn stone steps going down to the right off the lawn's end (slab treads with lit tops and bright worn nosings, risers in shadow, cut into the turf bank on the hill side under a course of rough retaining stones, a worn post at its head, moss and grass in the joints, leaving the frame at the bottom right toward the bay; the same flight, small, tops the terrace path in Shot 01's wide) & bay right. `0.5 s` gentle push-in, then static. | **Zip** waits on the grass right of the machine where Shot 01 left it, clear of the cloth heap and Moy's path, fidgeting with small impatient hops and watching Moy the whole shot. Tiny **Moy** stands on the **right side** of the machine facing left, a **white-and-lavender checkered cloth** pinned between its side and the cabinet, and shimmies its body up and down so the cloth rubs (no gem colour; `≥ 6×4 px` at `320×240`; *squeak-squeak*, `5.5–6.55 s`), steps back beaming at a fresh glint that flashes four long rays off the bezel (`6.55–6.92 s`; Zip starts at it a frame later, `6.67 s`) while the cloth, no longer pinned, slips down the cabinet into a heap at the machine's foot, unnoticed, **walks left along the grass in front of the bench to its middle** (`6.92–7.42 s`), well away from the A cap, and **steps up onto the seat there** still facing left (`7.42–7.83 s`: a crouch, one rise frame halfway up with no apex, the landing squash on the seat and its settle), turns on the seat to face A (`7.83 s`), **shuffles right along the seat** to its spot on the right half in two small steps (`7.92–8.08 s`), a gap between it and the **A button**, and settles there for a beat (`8.08–8.33 s`). Only then does it press A once, politely, with its body: rears back (`8.33–8.58 s`), drives its body over (`8.58 s`) and bonks the cap down with its front corner (contact `8.67–8.83 s`: the cap sunk and flashing, a small impact star, a cyan pulse running up the deck seam), and springs back as the CRT wakes on Shot 03's loading UI (mini-Moy boot icon, the loading bar's panel with its nine slots **empty**, `8.83 s`), beaming. Zip holds still from the shuffle on and starts as the screen wakes. | `M1` playful pluck. Two cheerful cloth squeaks, sparkle *ding*, light walk steps (`6.92–7.25 s`), one wooden bench clack on the landing (`7.67 s`), two soft shuffle taps (`7.92–8.00 s`), crisp single *click* on A (`8.67 s`), hopeful boot *ba-ding!* as the screen wakes (`8.83 s`) sagging into a short low hum. | **Morning Sunrise** + soft cyan CRT wake glow on screen; crown gems cycle calmly. | **BG:** `BG-TERRACE-MED`. **Chars:** `moy_polish`, `moy_bench_climb`, `moy_tap_a`. **FX:** `FX-SPARKLE-GLINT`, **REUSE** `FX-AMBIENT-ISLAND` (distant birds/shimmer). |
| **03** | `9.0–12.25 s` (`3.25 s`) | Inside Game Machine CRT looking out | **Inside-screen POV.** Dark rounded inner CRT housing framing sunny Castle Hill terrace seen out through the glass; the loading bar's dark framed panel and the mirrored mini-Moy boot icon sit in the foreground glass, part of the screen's interface, **in front of** Moy's giant face. Seen from inside, left and right are mirrored against the terrace shots: nearest the glass, Shot 02's control deck runs along the bottom of the view as one continuous piece in its own material and trim (tan deck top, sunlit bevel, stone lip blocks), with the deck's **A button** (Shot 02's red cap in its grey ring, ×3) standing on it at the left and the deck **joystick** (Shot 02's navy ball on its stick in a round base plate) at the right; the characters stand behind the deck, its far edge crossing them at the chest below the mouth and hiding their lower bodies and feet. The loading bar's panel (x `88–296`, y `71–95`) stands in the sky above the characters' heads, clear of every face: nine blocks big enough to count at ×1, each empty slot a dim outline; every sprite faces the other way, and the bar fills right-to-left. The whole view sits under the **screen glass** (scanlines, corners shading darker, a diagonal glare streak), which the terrace shots never carry. Camera static. | The picture is already on from Shot 02's wake: its scanlines settle over the first two frames (`9.00–9.17 s`). Moy (the library sheet ×3) stands right of centre below the loading bar (zero text), leaving the left for Zip in 04. The bar opens empty as Shot 02 left it and **ticks in one block every `0.25 s`** (`9.25–11.00 s`, eight blocks) while Moy watches it with a grin and nods to each tick, its eyes shut only on each nod's dip, so the viewer learns the beat. **The ninth tick never comes** (`11.25 s`): the empty last slot blinks white on the same beat (`11.25–12.25 s`) while Moy waits, its idle still breathing, and blinks once (`11.67 s`). | `M2: Slow Load`: one dry pizzicato tick per block, climbing a scale (`9.25–11.00 s`); silence on the beat where the ninth tick should be. | **CRT Cyan Focus:** cool cyan glass tint over exterior morning terrace while protected Moy reads bright lavender. | **BG:** `BG-CRT-INSIDE`. **Chars:** `moy_inside_wait`. **FX:** `FX-LOAD-BAR`. |
| **04** | `12.25–16.00 s` (`3.75 s`) | Inside Game Machine CRT looking out | **Inside-screen two-shot.** Same looking-out CRT framing behind the stalled loading bar; Moy and Zip are their library sheets ×3, mirrored as in 03, far enough apart, and Zip's headband ties short and perked up once it braces at the button (flung up off each slam in 05), that the ties never reach Moy; Moy scoots right, Zip enters from the left (Moy's right on the terrace is screen-left here). Brief `2 px` recoil rightward on Zip's skid. | Moy beams behind the bar, the empty slot still blinking on the beat. At `12.45 s`, **Zip** runs in from the left behind the deck and skids to a stop in billowing sneaker smoke on **Moy's left**, crowding Moy over (Moy scoots right, startled, a few pixels clear of the joystick, and waits wary from here on, never smiling), and side-eyes Moy. **The block that won't stick:** on the beat at `13.25 s` the last block flickers on for one frame and drops out; Moy and Zip lean in looking up at it (`13.25–13.33 s`; Moy hopeful, brows up and a small mouth, never smiling) and sag (`13.42–13.75 s`). Zip hops impatiently (`13.83 s`); the block flickers on and drops out again (`14.25 s`): another lean in and sag (`14.25–14.75 s`). Zip hops faster and faster, whole body and sneakers (`14.83–15.42 s`, `4→6 Hz`), with curling sneaker smoke as its big face escalates to angry furrowed brows, gritted teeth, sweatband steam in round white puffs and a sweat drop running down while Moy worries. **The bar goes backwards** (`15.50 s`): on the beat it loses a block, which drops out of the panel. Zip snaps — a wild eye twitch (`15.50–15.67 s`) — turns to face the **A button** on the deck beside it and locks its eyes fiercely down onto the cap (`15.75 s`) while Moy, startled, glances left at it. | Loud rubber *SKRRRT!* skid + curious chirp (*"Ooh?"*). A hopeful tick and a *bzzt* on each block that won't stick, a deflated note on each sag; nervous sneaker taps on Zip's hops; a descending *bwoop* as the bar loses its block. | **CRT Cyan Focus:** cool cyan glass view; protected Moy and bright-red Zip pop sharply. | **BG:** **REUSE** `BG-CRT-INSIDE`. **Chars:** `moy_inside_wait`, `zip_inside_impatient`. **FX:** **REUSE** `FX-LOAD-BAR`, **REUSE** `FX-SNEAKER-SMOKE`. |
| **05** | `16.00–19.00 s` (`3.0 s`) | Inside Game Machine CRT looking out | **Inside-screen POV.** Zip (left) and Moy (right) where 04 left them, their library sheets ×3 mirrored as in 03, below the loading bar, both standing behind the deck with room between them; the joystick stands on the deck at the right (on Stage 3's slams it wobbles), and at the left the chunky **A button** (Shot 02's cap and ring at ×3, half Zip's width) stands on the deck's far edge with its cap level with Zip's shoulder, a gap from Zip at rest. Static; the screen nudges down `1 px` on Stage 2's contacts and `2 px` on Stage 3's, still between them. | Every press is the library's `press` row: Zip rears back, drives its body over and bonks the cap with its front corner — on the contact frame the cap sinks by however deep the corner lands (a third of its height or more, deeper on the feral slams) and flashes pink, a white-and-yellow impact star sits on the cap, and the loading bar's panel frame flashes white; every press of Stages 1 and 2 knocks one more block off the bar, which drops out of the panel (seven blocks down to one); the frame Zip lifts off, the cap springs back a pixel past rest. Moy flinches a frame after each contact. **Stage 1** (`16.00–17.00 s`): the cut lands on both faces as Shot 04 left them (Zip's lock-on, Moy's wide-eyed track, `16.00–16.17 s`), then two deliberate taps (*clack… clack*), contacts `16.33–16.42 s` and `16.83 s`; Zip squints at the stuck bar between them (`16.58 s`) while Moy watches politely and blinks. **Stage 2** (`17.00–17.92 s`): four brisk slams with gritted teeth, rear-contact-rebound each (contacts `17.08`, `17.33`, `17.58`, `17.83 s`) — at the third the machine lets out a wet brass *burp!* (`17.58 s`) wobbling the bar green and billowing steam up from behind the deck between the two, popping Moy's giant eyes wide in alarm. **Stage 3** (`17.92–19.00 s`): peak comedy contrast — Zip's `feral_press` row, rear and contact alternating at `6 Hz` (contacts every other frame from `18.00 s`) with **Zip's wild feral face** (asymmetric crazed bug-eyes under a slammed-down brow, yelling bared teeth, flying sweat) and speed ticks off its back, sparks flying up off the cap and the bar glitching snow, while **Moy's giant terrified worried face** (huge bug-eyes popping wide on every slam, steep worried brows, trembling mouth, a shiver, sliding sweatdrop) flinches right, away from Zip! | *Clack… clack… clack-clack-clack-clack-TAKATAKATAKA!* (one per contact frame) Wet metallic *BURP!*, rising steam-kettle whistle, rattling inner bezel bolts, frantic rising chromatic synth (`M3: Overload Build`). | **CRT Cyan → Overload Flicker:** cool glass shifts warm (`OVERLOAD_1`), then strobes red-hot inner bezel rim (`OVERLOAD_1`/`2`) against cyan/magenta bar glitch snow while both faces stay crystal clear. | **BG:** **REUSE** `BG-CRT-INSIDE` (red-hot inner rim). **Chars:** `zip_inside_mash`, `moy_inside_worry`. **FX:** `FX-OVERLOAD`, **REUSE** `FX-LOAD-BAR`. |
| **06** | `19.00–23.25 s` (`4.25 s`) | Castle Hill grassy terrace | **Hard cut back OUTSIDE (Medium-wide).** Same terrace plane as Shot 02 framed higher so crown & launch sky fit safe box. The `1.25 s` Beat opens on a dead-still whole-number **×2 cut-in** (the same drawing at ×2) on the bench, both Moys and the A button (`19.00–20.25 s`), so the freeze, the relief sag, the re-lean and the tap read; hard cut back to ×1 exactly on the flash (`20.25 s`), so the gem pop and Moy's tumble play wide; `4 px` decaying shake on burst. | `19.00–20.25 s` **(The Beat, `1.25 s`):** Total freeze (`19.00–19.50 s`: machine bulged, Moy frozen wide-eyed on the left half of the **bench**, Zip on its right half directly to **Moy's right**, leaning toward A). Tiny *"...pffft"* (`19.50 s`) and loose bolt drop (*tink*, `19.70 s`). Genuine relief a frame after the pffft (`19.58–19.92 s`: Zip exhales and sags upright, the sag held four frames; Moy blinks and exhales), then Zip presses A once more: faces it across the gap (`19.92 s`), rears back (`20.00 s`), drives over (`20.08 s`) and **bonks A down with its front corner at `20.17 s`** — the cap sunk and pink, a small impact star, one tiny dry *click* and a **1-frame overpressure bulge** (`20.17–20.25 s`)! **Staggered Burst (`20.25–23.25 s`):** 2-fr white-gold flash (`20.25–20.42 s`); **gems pop first** (`20.42–20.92 s`: 5 gems pop cleanly L→R R-B-Y-G-K against darkened sky) while Zip recoils on the bench away from A; **then Moy tumbles** softly off the seat's front, rolls along the grass under Zip's spot and sits dazed before the bench (`20.92–21.50 s`) while Zip, still on the bench, shivers watching it; **then bright-red Zip hops down, stares, gulps, and bolts right** (`21.50–23.25 s`: a crouch and a hop off the bench's right end onto the grass `21.50–22.08 s`, the stare at Moy and a gulp `22.08–22.67 s`, a panicked lean away `22.67–22.92 s`, then the run with its panicked face, sweating, out of frame by `23.25 s`). | **Music tacet.** `0.5 s` hard dead silence → mouse *pffft* + bolt *tink* → quiet relief exhale → **tiny dry A *click* (`20.17 s`)** → comic *KA-BOING-PFFWOOOSH!* (`20.25 s`) + 5 pitched cork-pops L→R (C5, D5, E5, G5, A5, `20.42–20.82 s`) → soft grass thud as Moy lands (`21.36 s`) → tiny gulp (`22.33 s`) → panicked *"Eep!"* (`22.67 s`) + *ZOOOM!* (`22.92 s`) | **Overheat → Flash → Power-Out Dim:** hot tint (`1.25 s`) → 2-frame `MOY64` index `7` flash → sudden drop to cool muted **power-out dim**; **Zip and Moy are exempt from the dim ramp** so Zip stays bright red and Moy stays lavender. | **BG:** **REUSE** `BG-TERRACE-MED` (power-out dim ramp + dead CRT overlay). **Chars:** `moy_freeze_tumble`, `zip_freeze_bolt`, **REUSE** `zip_streak` (exit bolt). **FX:** `FX-BURST-POP`, **REUSE** `FX-OVERLOAD` (bolt/steam), **REUSE** `FX-SNEAKER-SMOKE`. |
| **07** | `23.25–24.25 s` (`1.0 s`) | Moy Island bay panorama | **Wide connecting beat.** Exact Shot 01 framing; the camera drifts `6 px` right after the fanning trails over the shot, each Shot 01 plane at its own parallax rate. | Shot 06 flew the gems out of its frame, so the shot opens with all five already well out over the bay past Castle Hill's empty crown, each on its own heading with a short trail that stays clear of the crown, in §1 canonical crown stagger order (**red** Valley, **blue** Cove, **yellow** Peak, **green** Theatre, **black/silver** Meadow), and they **fan straight toward each zone's §1 canonical position** across the muted bay, each heading where its own shot lands it (yellow for the paint puddle at Paint Peak's foot, Shot 10); the cut comes at peak five-way separation with every trail still in flight, before any gem lands. Moy sits dazed on the grass in front of the bench, and Zip panics on down the steps onto the bridge, both at the wide's 16 px size (as in Shot 01's and Shot 13's wides). | `M4: Five Trails` — five staggered, bright arching whistles pitched to Shot 06's five cork-pop notes (C5, D5, E5, G5, A5), sweeping outward across the bay. | **Power-Out Dim:** sunrise rays gone, cool slate-lavender sky; five bright emissive comet trails pop cleanly over the dimmed bay. | **BG:** **REUSE** `BG-ISLAND-WIDE` (power-out dim ramp, all 5 zones still intact). **Chars:** **REUSE** `moy_freeze_tumble` (dazed sit). **FX:** `FX-GEM-TRAILS`. |
| **08** | `24.25–27.25 s` (`3.0 s`) | Brick Valley (gatehouse & bridge) | **Medium.** Intact straight terracotta brick road stretching across frame, gatehouse left, stone shoulder foreground. Static, then `2 px` impact shake (`25.25–25.47 s`); as the curl settles the camera creeps `8 px` right toward Zip (`25.58–26.00 s`; the hills and terraces behind at `0.4` of the ground's travel, the sky at `0.1`), then a hard whole-number **×2 cut-in** holds the guilty stare (`26.00–27.25 s`), Zip on the right and the red gem in its coil on the left, so the stare lands on it in frame. | **Zip**, still panicked from Shot 06, streaks right along the brick road and off-frame (`24.25–24.50 s`), leaving an **empty, still road beat (`24.50–24.75 s`: *"where's Zip?"*)**, then skids back R→L along the road and slides down onto the right shoulder (`24.75–25.00 s`, keeping Zip's running gag cleanly readable with zero screen-direction break) and catches breath (`25.00–25.07 s`). At `24.95–25.25 s`, the **red gem** streaks down from upper-left — Zip looks up at it, wary and sweating — and slams into the road (`25.25 s`): straight bricks ripple L→R into bouncy **spaghetti coils** (`25.25–25.85 s`), lodging the pulsing red gem left. Bright-red Zip flinches (`25.25–25.58 s`), then holds the full **`1.67 s` wide-eyed guilty stare** darting left at the coiled bricks and red gem with a sliding sweatdrop (`25.58–27.25 s`). | Overshoot *ZOOOM!* (`24.27 s`), **quiet empty beat (`24.50–24.75 s`)**, return *SKRRRT!* (`24.76 s`), descending whistle (`24.93 s`), impact thud + rubbery brick-curl *BOIOIOING!* (`25.25 s`), `M5: Zip` light snare flutter, tiny guilty descending squeak (`26.20 s`). | **Dim Overcast:** cool muted Brick Valley ramp; **Zip exempt from dim ramp** so bright-red Zip pops; bright 2-frame impact core on strike, pulsing red gem in coils. | **BG:** `BG-VALLEY` (intact road state). **Chars:** **REUSE** `zip_streak`, `zip_skid`, `zip_guilty_stare`. **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (live brick spaghetti ripple), **REUSE** `FX-SNEAKER-SMOKE`. |
| **09** | `27.25–29.75 s` (`2.5 s`) | Chord Cove (crescent beach & rock) | **Medium.** Sandy rock centre-left, musical-staff turquoise bay sweeping right, crescent beach bottom. Static, with crisp `2 px` micro-shake on splash (`27.75–27.92 s`); as the tide pulls out the camera drifts `6 px` right with the backwards groove (`27.87–29.75 s`), the far headlands at `0.4`, the sky at `0.1`. | Crisp **`0.5 s` intact high-tide pre-roll** (`27.25–27.75 s`): high tide laps near the rock, notes and waves glide **forwards** R→L, and a **2×-sized fish** swims calmly nose-first left; **Chill** lounges on the rock in giant shades facing down-right, tapping one foot. At `27.47–27.75 s`, the **blue gem** streaks down from upper-left and splashes into the open water bottom-right (`27.75 s`, a white spout, flung droplets and two ripple rings): **the tide visibly pulls out baring the golden sand** + starfish & shell (`27.87–28.60 s`), notes jerk dead and **reverse** L→R out to sea, and the 2× fish gets a wide-eyed **surprised face** as it drifts **tail-first backwards** right past Chill (`27.87–29.63 s`). Chill **never looks up or back** — pauses one tap on the scratch, locks onto the backwards groove, and gives one unfazed cool nod, a whole-body dip forward and back (`28.75–29.15 s`). | Two mellow forwards bass notes + inward wave wash (`27.27–27.50 s`), descending whistle (`27.47 s`), splash + vinyl scratch (`27.75 s`), `M5: Chill` backwards bass groove + receding water slosh (`27.93 s`) + tiny reversed fish *bloop* (`28.87 s`). | **Dim Overcast:** cool muted cove ramp; blue impact flash ring, newly bared pale-sand tide contrast, cyan highlight glint across Chill's dark shades. | **BG:** `BG-COVE`. **Chars:** `chill_unbothered`. **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (tide pull-out + forwards→backwards staff & 2× surprised fish flip). |
| **10** | `29.75–33.25 s` (`3.5 s`) | Paint Peak (foothill & paint slope) | **Medium → ×2 cut.** Paint Peak mountain behind, vivid paint puddle spanning foreground under Doodle and right. `2 px` plop shake (`30.40–30.60 s`), then a **hard cut to the same drawing at whole-number ×2 onto Doodle at `31.15 s`** so Doodle fills the reaction. | Opens in **full vivid colour** (`29.75–30.40 s`) under the same overcast power-out sky as Shots 06–09: bright yellow **Doodle** (pink beret, paint brush) beams happily at the colourful mountain. At `30.13–30.40 s`, the **yellow gem** streaks down from upper-left and **lands directly in the paint puddle right (`30.40 s`) as the plughole**: vivid paint ribbons and a spinning whirlpool **swirl every colour off the mountain and straight down Doodle into the yellow gem** (`30.40–31.15 s`), leaving only the yellow gem warm. At `31.15 s`, the ×2 cut lands on **high-contrast dark-outlined grey Doodle** (bold dark outline & eyes against pale stone mountain and dark slate puddle): Doodle looks down at its own grey belly, puzzled, brows up (`31.15–31.58 s`), gasps in horror as its beret pops up off its head (`31.58–31.83 s`), **glares furiously down-right at the yellow gem** (`31.83 s`, and again from `32.37 s`, huffing with fury, preserving Shot 15's sole direct-to-camera look for Moy!), and spins angrily through edge-on frames (the brush hidden behind the body edge-on and riding up its back in the back view, never jutting like an arm) so the grey brush whips round toward the upper-right lens (`31.87–32.37 s`) — a blob of grey paint leaves the brush tip as the whip comes round and grows as it flies at the lens over five 12 fps frames (`32.03–32.40 s`), landing as a **grey paint splat** big on the glass that sticks `0.4 s` (`32.40–32.80 s`) and squeaks cleanly off-frame to the right, clear of the gem, dragging a smear (`32.80–33.20 s`). | Bright playful pluck (`29.79 s`), descending whistle (`30.11 s`), wet paint-puddle *PLOP!* + swirling plughole *glug-glug-slurp!* (`30.40–31.12 s`), `M5: Doodle` squeaky indignant oboe trill (`31.20 s`), scandalised gasp (`31.58 s`), angry brush *SWISH!* (`31.98 s`), wet *SPLAT!* (`32.40 s`), rubbery window-wiper *squeeeak* slide (`32.80 s`). | **Overcast sky; Full Colour → Live Swirl-Drain → High-Contrast Monochrome:** colours swirl inward into the yellow gem; after `31.15 s`, pale stone peak and dark slate puddle separate medium-grey Doodle's bold dark outline and eyes while the yellow gem holds its warm emissive glow. | **BG:** `BG-PEAK` (colour → swirl-drain → pale grey + dark slate puddle). **Chars:** `doodle_grey_fury` (colour → dark-outlined grey). **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (converging paint ribbons + whirlpool drain), `FX-GREY-SPLAT`. |
| **11** | `33.25–36.50 s` (`3.25 s`) | Foley Theatre (front entrance) | **Medium.** Emerald-green Art-Deco theatre facade, marquee bar, red stage curtains centre. The camera settles `6 px` left into place before the bellow (`33.25–34.95 s`; on the desk it frames `16 px` above the desk's usual origin so the dozing cloud stays whole in frame through every jolt and its fling; the wooded hills behind at `0.4`, the sky at `0.1`) under the `2 px` impact shake (`33.90–34.10 s`), static through quiet, then hard `4 px` vertical/horizontal shake on silent bellow (`35.00–35.60 s`). A hard whole-number **×2 cut-in** on Boom, whole and centred, holds its acting (`34.33–35.17 s`: the frown up, the inhale and the roar's first frames, the settle drift taken out); the cut back to ×1 as the rings reach the cloud lets the jolts, the fling and the plop play wide. | Opens **brightly lit and lively** (`33.25–33.90 s`) under the overcast power-out sky: chasing yellow marquee bulbs, rooftop sound rings pulsing, and a small white **cloud dozing** in the sky over the roof's right end, half out over the hills beyond it. At `33.63–33.90 s`, the **green gem** streaks down from upper-left and slams beside the doorway left (`33.90 s`): marquee bulbs pop dark L→R, sound rings collapse dead, and the theatre drops into **total dead silence** (`34.20–35.90 s`). Red curtains part (`34.13 s`); **Boom** pops out puzzled at the silence (`34.17 s`), frowns up at the unlit marquee (`34.33–34.67 s`), breathes in and puffs its cheeks huge, its whole body swelling wide and its headphones lifting (`34.67–35.00 s`), and bellows forward-outward (`35.00–35.60 s`) — mouth wide, headphones flapping off ears, concentric pixel shockwaves blasting outward, `4 px` screen shake — **all in total audio silence**. The roar makes no sound but still has force: each time the outermost ring reaches the cloud it **jolts awake** with a wobble and a startled face (`35.18`, `35.38`, `35.58 s`), whole in frame on the desk too; the last ring flings it up and left off its rest along an arc inside the frame (`35.58–35.67 s`), and it drops over three 12 fps frames (`35.75–35.92 s`) and *PLOPS!* slumped flat onto the theatre roof left of where it dozed (`35.92 s`). Boom, spent and panting after the roar (`35.67–35.83 s`), looks up startled at the falling cloud (`35.83 s`: pupils at the top of its eyes, its face tipped up its body) and blinks straight upward at it, hushed (`35.92–36.50 s`); no grin anywhere in the shot. | Lively theatre chime (`33.27 s`), descending whistle (`33.61 s`), impact + power-down *bwooop!* (`33.90 s`) snapping to `1.7 s` **total vacuum silence** (`34.20–35.92 s` — **zero audio on Boom's inhale, roar, or cloud drop!**), broken only by one soft pillowy *PLOP!* (`35.92 s`, the sole sound). | **Overcast sky; Lit Warm Marquee → Dim Overcast + Rim Flash:** warm lit theatre snaps dark on impact into cool overcast; brief bright rim-flash pulses on the silent shockwave rings; Paint Peak over the hills is grey from the first frame (drained in Shot 10). | **BG:** `BG-THEATRE` (lit → unlit marquee state). **Chars:** `boom_bellow`. **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (marquee off-sweep & collapsing rings), `FX-SHOCKWAVE-CLOUD`. |
| **12** | `36.50–40.50 s` (`4.0 s`) | Maze Meadow (light grey hedge wall & obsidian arch) | **Medium.** Straight 5-tile light-stone path foreground, lighter cool-grey notched hedge wall centre-right beside dark obsidian-keystoned arch far-right. The camera creeps `6 px` right toward the wall and the arch through the patrol pre-roll (`36.70–38.10 s`; the hedge rows and far peak at `0.4`, the sky at `0.1`) under a crisp `1 px` micro-shake on impact (`37.50–37.67 s`); a hard whole-number **×2 cut-in** holds the stare and smirk (`38.15–39.80 s`), Grim right of centre and the dizzy guard-bot whole on the left, and the cut back to ×1 on the turn lets the walk into the arch and the bunny's ears read wide. | Instant quiet (`36.50 s`). Full **`1.0 s` intact pre-roll** (`36.50–37.50 s`): a clear **straight 5-tile light-stone path** runs across the meadow with the calm guard-bot walking straight along it L→R. At `37.22–37.50 s`, the **obsidian gem** streaks down from upper-left and lands bottom-left (`37.50 s`) with a **gleaming silver bezel star glint — the brightest focal point in frame**. On impact (`37.50–37.86 s`), the **5 tiles clack-slide like a sliding puzzle into a broken zigzag** and the guard-bot spins with **orbiting dizzy marks**. **Grim** rises up the arch's interior steps as a black silhouette, hat first (`37.67–37.85 s`), then steps all the way out **in front of the lighter cool-grey hedge wall** (never inside the dark arch mouth!) under its **tilted wide-brim black hat with bright yellow eyes** (`37.85–38.15 s`), holds a **`1.05 s` menacing stare** (`38.15–39.20 s`: `0.70 s` cold deadpan → `0.35 s` narrowed yellow-eye glare), lingers **`0.6 s` on a slow bad-guy smirk & deliberate nod** (`39.20–39.80 s`, a long hold so a child reads Grim as the opening's bad guy), turns away (`39.80 s`) and walks to the obsidian arch seen from behind (`39.96–40.24 s`); as it goes, the **pink plush bunny's ears** rise up through the crown of **Grim's own hat** (`40.03–40.10 s`), Grim stops a beat on the threshold with the ears at full height (`40.24–40.36 s`), and sinks down the interior steps as a black silhouette, the ears last to show (`40.36–40.48 s`). | Instant quiet handoff from Boom's lone plop! Soft patrol ticks (`36.63–37.20 s`), quiet obsidian whistle (`37.20 s`), dry stone *tink* + tile-puzzle *clack-clack!* (`37.50–37.72 s`), `M5: Grim` low bassoon entrance (`37.88 s`) + ominous semitone drop (`38.60 s`) on narrowed glare, soft spinning-bot whirr, dry lingering vocal grunt (*"hmmph"*, `39.22 s`), tiny muffled bunny squeak (`40.07 s`). | **Dim Overcast:** dark meadow turf makes the 5 pale-stone tiles and gleaming silver-bezel gem pop brightest in frame; lighter cool-grey hedge wall makes Grim's hat-brim silhouette, narrowed yellow eyes, and lingering smirk razor-clear. | **BG:** `BG-MEADOW` (light grey hedge wall beside arch + shiftable upper hedges). **Chars:** `grim_approve_exit`, `grim_bunny_peek`. **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (5 sliding light-stone tiles → broken zigzag + patrolling → spinning guard-bot with dizzy marks). |
| **13** | `40.50–47.25 s` (`6.75 s`) | Castle Hill grassy terrace, then the island | **Medium.** Same terrace plane as Shot 02/06 (two-seat bench centred in front of machine); Game Machine left (dim, empty crown sockets visible, faint smoke wisp), Moy seated on the grass before the bench (exactly where Shot 06 left it). Static camera. A hard whole-number **×2 cut-in** as Cog rears back holds Cog, the plan being laid and Moy (`41.58–42.75 s`); ×1 again as the roll passes the plan's end, so its run across the rest of the terrace and out of frame reads wide. A cut to the **wide island** (Shot 07's view of Shot 01's island under the power-out grade, Moy and Cog at 16 px on the terrace) follows the roll (`44.50–45.75 s`), with a ×2 cut-in on its run-out, curl flip and bounce (`45.08–45.75 s`); back on the terrace the ×2 cut-in holds the flat plan (`45.75–46.58 s`), and ×1 again lets Cog's look up at the crown read wide. | **`0.75 s` Moy alone beat (`40.50–41.25 s`):** protected-lavender **Moy** sits alone on the grass in front of the bench, drooping and looking sadly up-left at the dim empty crown. At `41.17 s`, **Cog** strides briskly in from screen left facing right, the wrench riding in its back notch, pushing a rolled paper **blueprint** ahead of its feet (a roll, not a canister: its near end a pale spiral of wound paper, its loose edge flapping on the grass behind it; `41.17–41.58 s`), rears back, stretching away from it (`41.58 s`), winds up in a squash (`41.67 s`) and drives its body into the roll (**the bump**, contact `41.75 s`, a small impact star), following through. The roll travels L→R along the grass in front of Moy at **one steady pace** (`120 px/s`, held 12 fps frames) and **never gets smaller on the terrace**, laying one blueprint sheet behind it whose grid and drawing appear as they are laid: first the plan proper, a wordless technical drawing in white and pale line: a corner stamp, **the Game Machine's front elevation** between its dimension lines, a detail of **its crown with the five gems in their colours**, each on a leader line (the repair plan needs the gems!), a side section and a gear train, the whole plan laid by `42.75 s` while Cog beams. Moy sees it coming (`41.83 s`), lifts as it rolls past its feet (`42.08 s`), follows it (`42.25 s`) and turns round to watch it go (`42.42 s`). **It keeps going:** past the plan's end over a sheet that is drawn on all the way and gets sillier as it goes (five zone sketches, each with its gem; then Cog's doodles: the smiling face, a framed portrait of the wrench, a gear with a face, noughts and crosses, an exploded bolt, a mug's ring over a bitten sandwich, a crossed-out bad idea, a dragged pen's wobbly line and a last tiny heart, with tiny footprints along the near edge), across the rest of the terrace and down the steps, the sheet lying on each tread and folding over each nosing, out of the frame at the bottom right (`43.83–43.92 s`), the sheet trailing off the edge; Cog's beam turns into a wide-eyed stare (`43.00 s`), Moy's look follows it level (`42.83 s`) and goes blank (`43.42 s`). **Held stare (`44.00–44.50 s`):** both stare off right after it. **Wide (`44.50–45.75 s`):** the roll, small, comes out of the Brick Valley gatehouse arch with the white strip trailing all the way back up to the terrace (back across the lawn to the steps, down them, over the bridge, into the arch), trundles along the valley path at the same pace, runs out at the Foley Theatre's door (a roll 9 px across trailing two rows of white paper, so both read at ×1), its last curl flips up and stands clear of the path (`45.33 s`) and lands with a `3 px` bounce (`45.42 s`); Moy and Cog, tiny on the terrace, are still staring after it. **Back on the terrace (`45.75 s`):** a beat of stare, then Moy turns back to the plan and Cog simply leans toward the plan at its feet (`45.92 s`) and beams (`46.25 s`); back at ×1, Cog turns up to the real empty crown (`46.58 s`), whose five hollow sockets catch the light once, rims white then pale (`46.67–47.00 s`), and **freezes rigid** (`46.75–47.25 s`). | Quiet lonely `0.75 s` opening. `41.17 s`: `M6: Cog March` quirky ticking pizzicato enters. A soft paper *bump* (`41.75 s`), then one steady *rrrrroll* that does not ease (`41.77–43.94 s`), and the march falls silent as the roll leaves the frame: silence on the stare. Far off, the same roll, faint (`44.50–45.33 s`), and a tiny *tick* as its last curl lands (`45.42 s`). The march picks up again on the cut back (`45.75 s`) and stops abruptly as Cog freezes (`46.75 s`)! | **Power-Out Dim:** cool muted terrace and island lighting; dead CRT; Paint Peak grey in the bay and in the wide (drained in Shot 10); **Moy and Cog exempt from dim ramp** so lavender Moy and orange Cog read cleanly. | **BG:** **REUSE** `BG-TERRACE-MED` (dim ramp), **REUSE** `BG-ISLAND-WIDE` (power-out, as Shot 07). **Chars:** `moy_alone_droop`, `cog_march_blueprint`, `cog_crown_freeze`. **FX:** `FX-BLUEPRINT-ROLL` (final 5-gem schematic panel and the long blank strip). |
| **14** | `47.25–51.25 s` (`4.0 s`) | Game Machine crown arch | **Close-up / Insert.** The terrace crown (Shot 02's dark band under the stone dome) fills the frame at whole-number ×3, showing **five dark, hollow, sooty diamond sockets** (L–R matching R-B-Y-G-K; the fifth keeps its silver bezel). Below the band the machine goes on as in the terrace shots, dim: the CRT's upper bezel (a dark metal face with a lit bevel, two screw heads and a faint reflection streak), its lip as the ledge Cog stands on, the dead glass with faint reflections below it, and dust motes drifting in the air. Cog stays whole in frame at every tap in both framings. Static camera. | **Cog** (the library sheet ×3) comes up from below the frame in two hops while the paper tails (`47.25–47.45 s`), lands on the top lip of the CRT bezel under the first socket and stares up, still wide-eyed from Shot 13's freeze. Cog then hops along the lip under the band, one hop every `0.45 s`, facing right throughout (notch first, as it marched in Shot 13, the wrench on that side), and after each clink looks up searching, a little lower each time, brows worried and finally frowning; tipping its body at the top of each hop so the silver wrench on its back **taps all five sockets one by one, left to right** (`47.65, 48.10, 48.55, 49.00, 49.45 s`): **each tap burns a bright coloured ghost of that socket's gem (R, B, Y, G, K) for `0.14 s`, fading in its trail colour over `0.16 s` back to hollow** (the fifth, the obsidian gem, burns as a white gem round a black core so it parts from its silver bezel, then fades to pale grey), tying every empty hole directly to its missing gem colour while Cog's cyan goggles track L→R. A beat under the last socket (`49.65–49.80 s`), then the wrench **slides slowly off Cog's back**, coming out from behind it the same wrench it rode as, and falls out of frame while Cog watches it go (`49.80–50.40 s`), Cog keeps looking down where it went, and gives a clear **"can't" body shrug**: rise, drop, brows up, mouth flat (`50.55–50.87 s`), held to the cut; Shot 15 opens on the landing of its hop down off the machine. | Five hollow metallic *tinks* L→R pitched identically to Shot 06's five cork pops (`C5, D5, E5, G5, A5`), wrench slide (`49.80 s`) and deflated tip (`50.10 s`), soft off-frame clunk as it lands on the deck below (`50.40 s`), resigned Cog sigh on the shrug (`50.60 s`). | **Deep Shadow Insert:** dim stone bezel; crisp rim highlights inside the five hollow sockets + vivid emissive coloured gem ghosts on each tap so all five missing gems read cleanly at `320×240`. | **BG:** `BG-CROWN-CU`. **Chars:** `cog_wrench_slump_cu`. **FX:** `FX-EMPTY-SOCKETS` (coloured gem ghosts). |
| **15** | `51.25–56.25 s` (`5.0 s`) | Castle Hill grassy terrace | **Medium-close.** Reframed terrace keeping the **dimmed, empty crown (5 hollow sockets) in the top-left of the frame** (with the dimmed bench centred below), Cog under it left of the bench, Moy centre, stone steps descending toward the broken bay right. Static; a hard whole-number **×2 cut-in** on Moy, its face just below the centre of the frame and the steps it is about to take on the right, holds its look up and then the turn to the lens and the `0.5 s` eye contact (`52.70–53.55 s`) and cuts back to ×1 as the bubble pops (at ×2 it would not fit the safe box); then a gentle `4 px` drift right toward the steps as Moy leaves (`54.55–56.25 s`; far planes slower). | `51.25–53.05 s`: Moy sags on the grass where Shot 13 left it, gets up still sad, eyes down (`51.40–51.73 s`), and shuffles right to the centre with the same sad face (`51.73–52.25 s`), while slumped **Cog** (still under the crown, left of the bench, without its wrench, which lies flat on the deck right of the A button where it fell) lands from its hop down off the machine (`51.25–51.58 s`, a squash on the grass) and holds a **long look up** at the empty crown, its eyes wide on it; Moy turns and joins the long look up, worried and never smiling (`52.25–53.05 s`), each with one small sag of the body (Cog `52.08 s`, Moy `52.75 s`). `52.85 s`: Cog turns to Moy and watches it from here on. `53.05–53.55 s`: Moy turns **straight to the camera and holds `0.5 s` sole direct eye contact**, worried and flat-mouthed, before the bubble. `53.55–54.75 s`: **picture-only speech bubble** pops up as Moy's idea, leading with **Moy's own terrace face → arrow → five coloured gems (R-B-Y-G-K)** (*"I'll go get them"*, Junior's picture grammar!): Moy brightens a little as it pops (`53.55–53.72 s`: eyes wide, brows up, a small *o*), gives its **body shrug** (`53.72–54.13 s`) and the determined nod (`54.13–54.63 s`), its first smile coming with the nod (`54.47 s`). `54.75–55.95 s`: Moy hops briskly right over the blueprint, which lies across the terrace where Shot 13 laid it and runs off toward the steps, and down the castle steps, glancing back once at the lens with a smile (`55.11–55.35 s`); Cog stays, gives one little *"go on"* hop with happy eyes (`55.40–55.70 s`), and is left alone under the crown looking after Moy (`55.95–56.25 s`). | Quiet head under the long crown look, a soft low Cog sag (`51.85 s`). Warm, brave melody enters as Moy turns (`52.55 s`, `M6: Hero Resolve` — clear bell + warm square lead), its last note on the hop-off (`55.30 s`). Bright bubble *pop!* (`53.55 s`), cheerful Moy hum (*"mm-hm!"*, `54.38 s`, on the nod), light stone hop steps (`54.99–55.71 s`), Cog's little rising *hup* (`55.55 s`). | **Hopeful Clearing:** subtle authored shift — clouds thin slightly along the horizon, putting a gentle warm highlight on the castle steps ahead while the empty crown stays dimmed top-left and Paint Peak, drained in Shot 10, stays grey. | **BG:** **REUSE** `BG-TERRACE-MED` (reframe keeping empty crown top-left & steps right). **Chars:** `moy_crown_look_shrug`, `moy_step_off`, `cog_stays` (no wrench: look up, turned to Moy, *"go on"* hop). **FX:** `FX-MOY-BUBBLE`. |
| **16** | `56.25–59.00 s` (`2.75 s`, then holds live) | Moy Island map | **Wide / Overhead Hub Map.** Brisk `0.4 s` iris opening from a disc half the frame wide (no all-black frame) onto the island's map: an illustrated pixel world map of the island as the film leaves it, read off Shot 01's view from Castle Hill (near is low, far is high, left stays left) and whole inside the safe box. The land stands out of a bright sea as a raised slab (foam and pale shallows, sand on the south and east shores, a rock face under every southern edge), its turf shaded as rolling ground, round trees in clumps, cream dotted trails joining the places. Each place is a small picture of what its shot left: Castle Hill with the watchtower, the Game Machine (dead screen, empty crown), the bench and the terrace's steps; the brick bridge and gatehouse, the brick road east of it curled into three loops; the musical beach with its tide pulled back off rippled sand, the staves and a few notes stranded, a pool left behind; Maze Meadow as a hedge maze round a court of scrambled tiles under its dark arch; Paint Peak drained grey with its bucket tipped on the summit and a grey puddle at its foot; the Foley Theatre dark, its marquee dead, the cloud slumped over its roof. The blueprint's white strip trails from the terrace over the bridge and along the road to where the roll ran out. Wordless. Static live hold after `59.00 s`. | All five broken zones sit in their §1 canonical positions (matching Shots 01 and 07). The five gems lie where each landed, `11 px` diamonds floating over their shadows, and ping **in crown order** with a spreading ring (red on the curled road, blue in the cove's pool, yellow in the puddle at Paint Peak's foot, green on the theatre's cloud, black/silver in the maze's court), then glint on and off. **Maze Meadow** (landing last) is picked out with a white ring and a spreading gold one, and the Moy marker (the library's 16 px `wide` Moy on its `hop` row, over its shadow) hops on the bridge, setting out, clear of every ring — ready for the child's first press. | `M6` blooms seamlessly into the looping island-map theme; five soft pitched **beacon pings in crown order** matching Shot 06's cork pops & Shot 14's wrench taps (`C5, D5, E5, G5, A5`, `56.75–57.43 s`), settling straight from Grim last onto Maze Meadow's gentle inviting chime (`57.70 s`). | **Broken Island Hub:** the map keeps its own daylight colours (bright sea, lit turf), the broken places drawn in the colours their shots left them (the peak grey, the theatre dark); the gems, black-rimmed, and their rings are the brightest things on it. | **BG:** `BG-ISLAND-MAP` (reuses §1 zone layout, landmarks & broken `MOY64` ramps from `BG-ISLAND-WIDE`). **Chars:** `moy_map_marker`. **FX:** `FX-MAP-PINS`, **REUSE** `FX-ZONE-BREAKS` (ambient loops). |

---

## 3. Comedy Timing Notes

Every joke in a wordless cartoon lives in its **rhythm and contrast**, not in
extra frames. Preserve these exact timings when cutting the animatic:

### 1. The Holds (why stillness creates the laugh)
- **Shot 01 (`0.0–0.40 s` peace & `4.0–5.5 s` arrival beat):** Hold `0.4 s` of
  serene morning light across all five spaced zones before bright-red Zip
  erupts inside Maze Meadow, so the eye absorbs the island geography first and
  then naturally tracks Zip's rising sneaker-smoke ribbon through Brick Valley,
  over the bridge and behind Castle Hill; the hill hides Zip for a beat, and
  the `1.5 s` arrival (up the steps, skid, bounce) beside smiling Moy lands the
  entrance cleanly before cutting closer to the terrace in Shot 02.
- **Shots 03–04 (`9.25–15.50 s`, the stalled loading bar):** Teach the beat
  first: eight blocks tick in, one every `0.25 s`, with Moy nodding to each.
  The ninth tick simply does not come (`11.25 s`), and the empty last slot
  blinks on the beat the ticks had for `1.0 s` while Moy waits. Every adult
  recognizes a stuck loader from the missing tick alone; the block that
  flickers on and drops out (`13.25 s`, `14.25 s`) and the bar losing a block
  (`15.50 s`) escalate it in the same rhythm.
- **Shot 08 (`24.50–24.75 s`, `0.25 s` empty road beat):** After Zip streaks
  right off-frame (`24.25–24.50 s`), leave the intact brick road completely
  empty and still for three frames so the child asks *"where's Zip?"* right
  before Zip skids back in from the wrong side (`24.75–25.00 s`).
- **Shot 11 (`34.20–35.92 s`, `1.7 s` total blackout silence through Boom's
  visual bellow):** Cutting Foley Theatre's lively marquee chase to total dead
  silence — and keeping **complete audio silence** right through Boom's puffed
  cheeks, wide mouth, shockwaves, and `4 px` screen shake — obeys the zone's
  own rule ("the theatre goes silent") and turns Boom's roar into a stronger
  visual joke, broken only by the cloud's tiny pillowy *PLOP!* (`35.92 s`).
- **Shot 12 (`38.15–39.80 s`, `1.65 s` extended bad-guy stare & smirk on Grim):**
  Continuing the hushed contrast after Boom's silent roar and lone *plop*,
  holding longer on Grim in front of the lighter grey hedge —
  a cold stare narrowing his yellow eyes (`38.15–39.20 s`) under a
  sinister semitone bassoon drop, then a lingering smirk and slow nod
  (`39.20–39.80 s`) with the dry *"hmmph"* — lets a child read Grim as the
  opening's bad guy before the bunny's ears poke up through Grim's hat as it
  walks off into the arch (`40.06 s`).
- **Shot 14 (`47.65–51.25 s`, five socket ghosts + body shrug):** Flashing a
  coloured gem ghost on each pitched metallic *tink* (R, B, Y, G, K), one hop
  every `0.45 s` so each tap and its ghost reads on its own, then a beat
  before the wrench slides off Cog's back and Cog shrugs with its whole body
  tells a four-year-old *"I can fix it, but not without the five coloured
  gems"* with zero text.
- **Shot 15 (`51.25–53.55 s`, long crown look, then the sole `0.5 s` direct
  eye-contact hold):** A `1.6 s` look up at the empty crown with Cog beside
  the bench gives Moy's decision room to form, so the half-second of pure
  camera eye contact *before* the *"Moy → 5 gems"* bubble pops feels earned
  and unhurried. Cog staying is the point of the exit: Moy is the one who
  goes, and the shot ends on Cog alone under the empty crown.

### 2. The Build in Zip's Mashing (Shots 04–05, Inside the Screen)
Framed from inside the machine behind the hollow loading bar, build through an
unmistakable **rule-of-three acceleration** where big facial comedy drives every
step:
1. **Impatient bounce primer (Shot 04, `13.83–15.50 s`):** Zip stands on Moy's
   left (seen from inside) hopping between the bar's two failed blocks at
   `2 Hz`, then after the second at `4 Hz → 6 Hz` (*tap… tap… tap-tap-tap!*),
   escalating from flat squint to furrowed brows, gritted teeth and sweatband
   steam; the bar losing a block (`15.50 s`) snaps it into a wild eye twitch
   and it locks onto the button.
2. **Test taps (Shot 05, `16.00–17.00 s`):** Two deliberate presses on the A
   button beside Zip, each the whole four-part press (rear back, strike,
   contact, release; *CLACK… CLACK*), and each knocks another block off the bar.
   Zip squints at the bar between them — relatably reasonable, which makes what
   follows funnier.
3. **Warning stage (Shot 05, `17.00–17.92 s`):** Four brisk slams (`0.25 s`
   apart, the rear-back down to one frame: *clack-clack-clack-clack!*) with
   gritted teeth, each knocking one more block off until one is left. The
   machine answers with its comic warning — a wet metallic *burp!* (`17.58 s`),
   green bar wobble, and rising steam that pop Moy's giant
   eyes wide in alarm.
4. **Feral slams (Shot 05, `17.92–19.00 s`):** Rear and contact alternating at
   `6 Hz` (*TAKATAKATAKA!*), every contact still a held frame with the cap
   down, a `2 px` screen nudge, sparks off the cap and the bar flashing; red-hot
   inner bezel flicker, Zip's feral bug-eye mashing face, and Moy's giant
   terrified face flinching at every slam with a sliding sweatdrop. Hold the
   frenzy to the cut so the hard cut back outside hits like a wall.

### 3. The Beat Before the Burst (Shot 06, `19.00–20.25 s`, Cut Back Outside)
The most important **15 frames (`1.25 s`)** in the cold open:
- Hard cut back outside and drop music, rattle, steam roar, and shake to
  **total silence** on frame 1 of Shot 06 (`19.00 s`).
- Hold frozen for `0.5 s` (`19.00–19.50 s`): machine swollen wide, Moy frozen
  wide-eyed on the left half of the **bench**, and Zip on its right half
  directly to **Moy's right**, leaning toward A.
- At `19.50 s`, drop the fake-out: a mouse-sized *"...pffft"* squeak and a
  single loose bolt falling (*tink*, `19.70 s`).
- Hold `0.45 s` of genuine relief (`19.55–20.00 s`: Zip sags back upright, Moy
  exhales — *"oh, it's fine"*), let Zip rear back and lunge again (`20.00–20.17 s`), and
  **bonk A down at `20.17 s`** with one tiny dry *click* and a **1-frame overpressure bulge** (`20.17–20.25 s`) right
  before the flash (`20.25 s`), so the child sees that Zip's "just one more
  press" directly causes the burst.
- Stagger the burst (`20.25–23.25 s`) so the child's eye tracks each event in
  order: **five gems pop first** (`20.42–20.92 s`, clean against darkened sky,
  unobscured by smoke) → **Moy tumbles off the bench** onto the grass
  (`20.92–21.50 s`) → **bright-red Zip stares,
  gulps, and bolts right** (`21.50–23.25 s`).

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

### Backgrounds (10 total)

| Asset ID | Used in | Canvas | Status & Reference |
|---|---|---|---|
| `BG-ISLAND-WIDE` | Shots 01, 07 | `384×240` (9 layers + light maps) | **Exists** in `docs/design/moy_island_look/layers/` (Pass 2: compact Game Machine with dark standby CRT and deck A button, canonical R-B-Y-G-K crown gems, and centred two-seat bench on the grassy Castle Hill terrace; five well-spaced canonical zones across the bay). Shot 07 reuses the dim ramp with all 5 zones still intact. |
| `BG-TERRACE-MED` | Shots 02, 06, 13, 15 | `384×240` (layered + dead-CRT overlay) | **New** (adapts reworked `06_castle_hill` + `07_game_machine` at medium terrace framing with a two-seat wooden bench centred in front of the machine and the deck A button beside the upper body of a Moy standing on its seat; reused across 4 shots, reframed in 15 to keep empty crown top-left). |
| `BG-CRT-INSIDE` | Shots 03, 04, 05 | `384×240` (interior CRT housing + exterior terrace backdrop) | **New** (dark rounded interior CRT frame with corner mounting bolts & red-hot overload rim variant, looking out through the glass onto sunny Castle Hill terrace behind the hollow foreground loading bar; seen from inside, so left and right are mirrored: Shot 02's control deck at ×3 along the bottom with its A button at the left and its joystick at the right, the characters standing behind it; the whole view under the screen glass: scanlines, shaded corners, and a glare streak). |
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
| **Moy** | `moy_polish` | 01, 02 | `close` | `polish`, `cloth_glance`; `sleep` in Shot 01 at night |
| **Moy** | `moy_bench_climb` | 02 | `close` | `happy`, `walk`, `hop` (the step-up: crouch, rise, land, settle), `idle` and `walk` for the turn and the shuffle along the seat; the cloth is the detached `cloth` row, sliding, crumpling on the grass and heaped |
| **Moy** | `moy_tap_a` | 02 | `close` | `press` (rear back, strike, its `contact` frames on A, rebound, beam) |
| **Moy** | `moy_inside_wait` | 03, 04 | `close` ×3 | `idle`, `bar_nod` (eyes on the bar, shut only on each nod's dip), `blink`, `hope_up` (the lean-in: brows up, a small mouth), `sad`, `surprised`, `wary` (once startled it waits wary, never smiling), `track`, `worried` |
| **Moy** | `moy_inside_worry` | 05 | `close` ×3 | `track` (Shot 04's last face across the cut), `wary` (with its one blink), `surprised`, `worried`, `terror` (the feral stage) |
| **Moy** | `moy_freeze_tumble` | 06, 07 | `close`, `wide` in 07 | `worried`, `blink`, `surprised`, `tumble`, `dazed_sit` |
| **Moy** | `moy_alone_droop` | 13 | `close`, ×2 in the cut | `droop_breathe`, `sit_watch` (sees the roll, lifts as it passes, follows it, looks at the plan) |
| **Moy** | `moy_crown_look_shrug` | 15 | `close` | `droop_breathe`, `sad_rise`, `sad_walk`, `sad_look_up`, `eye_contact`, `idea_shrug`, `determined_nod`; the bubble's face is `idle` at ×1 |
| **Moy** | `moy_step_off` | 15 | `close` | `hop` along arcs, `lens_smile` for the glance back |
| **Moy** | `moy_map_marker` | 16 | `wide` | `hop` |
| **Zip** | `zip_island_route` | 01, 02 | `wide`, then `close` | `run` across the island; `run` and `hop` up the steps, `skid`, `hyped` on the terrace; `idle`, `hop`, `surprised` fidgeting in 02 |
| **Zip** | `zip_inside_impatient` | 04 | `close` ×3 | `run`, `skid`, `look_up`, `sad`, `impatient` (`2→4→6 Hz`), `twitch`, `lock_on` (its headband ties perked up short, clear of Moy) |
| **Zip** | `zip_inside_mash` | 05 | `close` ×3 | `press` (taps and brisk slams), `feral_press` (feral slams), the ties perked up on each rear-back and flung up off each slam; a press's contact frame carries a `contact` (where the cap's top meets its front corner) |
| **Zip** | `zip_freeze_bolt` | 06 | `close` | `tense` (ties perked), `relief` (ties drooping), `press` (the tap on A at `20.17 s`), `recoil`, `shiver_watch`, `hop_down`, `gulp`, `panic_lean` |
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

### Effects & Props (14 sets)

| Effect ID | Shots | Contents & Rough Frames | Status & Reference |
|---|---|---|---|
| `FX-AMBIENT-ISLAND` | 01, 02 | Birds (`2 fr`), clouds, grass tufts (`2 fr`), water shimmer cycle, god rays, crown gem cycle | **Exists** in `docs/design/moy_island_look/layers/props_sheet.png` and `docs/design/moy_island_look/build_assets.py`. |
| `FX-SNEAKER-SMOKE` | 01, 04, 06, 08 | Multi-size white/grey skid puffs, route trail wisps & speed lines (`4` sprites) | **Partially exists** in `docs/design/moy_island_look/layers/props_sheet.png` (3 smoke sizes + speed lines for Shot 01). |
| `FX-SPARKLE-GLINT` | 02 | 4-point glass shine star (`4 fr`) | **New.** |
| `FX-LOAD-BAR` | 03, 04, 05 | Mirrored mini Moy silhouette (`16×16`, ref `docs/design/moy_island_characters/pixel_sprites.png`), the loading bar's dark framed panel with nine blocks filling right-to-left (dim outlined empty slots, the next slot's outline blinking white, the flickering block, blocks dropping out of the panel), burp green wobble & Stage 3 static bursts | **Built** (`renderInsideCRTFrame` in the look viewer). |
| `FX-OVERLOAD` | 05, 06 | Rising steam puffs (`4 fr`), A-button sparks (`3 fr`), red-hot inner bezel & pipe halo, rattling corner bolts (`2 fr`), tumbling loose bolt (`3 fr`) | **New.** |
| `FX-BURST-POP` | 06 | 2-frame index-`7` flash, comic soot/sparkle cloud (`6 fr`), 5 spinning diamond gems (`3 fr`), tiny soot smudge | **New.** |
| `FX-GEM-TRAILS` | 07–12 | 5 wide bay fanning comet arcs in §1 canonical R-B-Y-G-K order (`MOY64` indices `8`, `12`, `10`, `11`, `55`/`6`) aimed at §1 zone positions + medium-scale incoming streaks, impact cores & rings (`4 fr`) + Meadow gleaming silver-bezel 4-point star glint (`4 fr`) | **New.** |
| `FX-ZONE-BREAKS` | 08–12, 16 | Valley live flat→spaghetti brick curl ripple (`6 fr`); Cove tide pull-out baring sand + forwards→backwards staff & 2× surprised fish flip (`5 fr`); Peak converging paint ribbons & whirlpool vortex swirling colour off mountain & Doodle into the yellow gem plughole (`6 fr`); Theatre marquee bulbs off-sweep & collapsing rooftop rings (`4 fr`); Meadow 5 light-stone path tiles clack-sliding into a broken zigzag (`4 fr`) + patrolling→spinning guard-bot (`12×12`, `4 fr`) with orbiting dizzy stars; ambient broken loops for Shot 16 | **New.** |
| `FX-GREY-SPLAT` | 10 | Grey paint blob leaving the brush tip and growing toward the lens (`2 fr` at 12 fps), then the camera-corner splat sticking & sliding down (`6 fr`) | **New.** |
| `FX-SHOCKWAVE-CLOUD` | 11 | Concentric sound-wave rings (`4 fr`) + the cloud: dozing, jolted by the outermost ring, flung up and squash-plopped (dozing, startled and plopped frames) | **New.** |
| `FX-BLUEPRINT-ROLL` | 13 | One blueprint sheet: the roll (a paper cylinder lying across the sheet, its near end a turning spiral) shrinking as it travels and lays the sheet behind it, the grid and plan revealed as they are laid, the last curl flipping over, the end's bounce and curled corner; the sheet is drawn on along its whole length (`drawBlueprintPlan`): the plan proper (stamp, the Game Machine's front elevation, the crown's detail with the five coloured gems on leader lines, side section, gear train), five zone sketches each with its gem, then Cog's doodles; the island wide's strip stays plain | **New.** |
| `FX-EMPTY-SOCKETS` | 14 | Drifting socket dust motes (`3 fr`), hollow bezel glint (`2 fr`), and 2-frame coloured gem ghosts (R, B, Y, G, K) fading back to hollow on each wrench tap | **New.** |
| `FX-MOY-BUBBLE` | 15 | Pop-in rounded pixel speech bubble (`4 fr`) leading with tiny Moy face → arrow → 5 coloured gem dots (R-B-Y-G-K; zero text) | **New.** |
| `FX-MAP-PINS` | 16 | 5 gem beacons (`11 px` diamonds over their shadows, a two-ring ping on arrival, a glint that comes and goes), Maze Meadow's selection rings, the hopping Moy marker (the library's `wide` Moy `hop` row over its shadow), the sea's two-frame sparkle | **New** beacons & rings. |

### Sounds (all **New** — zero spoken words)

| Group | Cue IDs & Descriptions | Shots |
|---|---|---|
| **Ambient** | `SFX-SURF` (soft morning sea wash), `SFX-BIRDS` (morning chirps + confused single chirp) | 01, 02 |
| **Terrace** | `SFX-SQUEAK` (2× glass polish squeaks), `SFX-GLINT` (sparkle chime), `SFX-BENCH` (single wood hop), `SFX-STEPS` (light terrace walk & castle-step hops) | 02, 15 |
| **Game Machine** | `SFX-BTN-CLICK` (crisp arcade A press, pitch-escalating variants + Shot 06 final dry click at `20.17 s`), `SFX-BOOT-SAG` (cheerful *ba-ding* drooping to sluggish hum), `SFX-LOAD-TICK` (one tick per block; the hopeful ninth tick and its *bzzt*; the lost block's *bwoop*), `SFX-BURP` (wet brass burp), `SFX-STEAM-WHISTLE` (rising kettle whine + bolt rattle), `SFX-PFFFT-TINK` (tiny steam squeak + loose bolt drop), `SFX-BURST` (*KA-BOING-PFFWOOOSH* + 5 L→R zone-timbre cork pops), `SFX-WRENCH-TINK` (5× hollow socket taps L→R pitched to Shot 06's cork pops + gentle wrench drop) | 02–06, 14 |
| **Zone Breaks & Gags** | `SFX-ZOOOM` (progressively closer island-route doppler across Maze Meadow, Brick Valley & bridge + exit + Valley overshoot), `SFX-SKID` (terrace arrival & rubber *SKRRRT!*), `SFX-GEM-WHISTLE` (bay split fan + 5 incoming zone whistles), `SFX-BOING-BRICK` (springy brick curl), `SFX-REV-CHORD` (splash + vinyl scratch → receding tide slosh + backwards wave + fish bloop), `SFX-DRAIN` (wet paint-puddle *PLOP!* + swirling plughole *glug-glug-slurp!*), `SFX-POWER-DOWN` (*bwooop* into `1.7 s` total silence), `SFX-SHUFFLE` (dry stone *tink* + sliding-tile puzzle *clack-clack!*), `SFX-SPLAT-SQUEAK` (brush swish, wet splat, rubbery slide), `SFX-CLOUD-PLOP` (lone soft roof *plop* breaking Boom's silent bellow), `SFX-BLUEPRINT` (soft paper bump, a *FWIP-rrrrroll!* easing out with the roll, the last curl's *flap*), `SFX-BUBBLE-POP` (warm UI pop), `SFX-BEACON-PING` (5 pitched map pings in crown order R-B-Y-G-K + Maze pulse chime) | 01, 04, 06–16 |
| **Non-verbal Vocalisations** | `VOX-ZIP-CHIRP` (curious *"Ooh?"*), `VOX-ZIP-EEP` (panicked *"Eep!"* + guilty squeak), `VOX-DOODLE-GASP` (scandalised gasp), `VOX-GRIM-GRUNT` (dry *"hmmph"*), `VOX-COG-SIGH` (resigned *"can't"* sigh), `VOX-MOY-HUM` (determined *"mm-hm!"*) | 04, 06, 08, 10, 12, 14–15 |

### Music Cues (all **New**)

| Cue ID | Shots | Time | Musical Shape |
|---|---|---|---|
| `M1: Sunrise Theme` | 01–02 | `0.0–9.0 s` | Warm major marimba/kalimba & flute sunrise motif; swells briskly under Zip's island route, bounces under Moy's polish, sags flat on sluggish boot. |
| `M2: Slow Load` | 03–04 | `9.0–16.0 s` | One dry pizzicato tick per block on a `4 Hz` beat (`9.25–11.00 s`, climbing a scale), then silence on the beat where the ninth tick should be; a hopeful tick and a *bzzt* on each block that won't stick (`13.25 s`, `14.25 s`), nervous sneaker taps on Zip's hops and a descending *bwoop* as the bar loses a block (`15.50 s`). |
| `M3: Overload Build` | 05 | `16.0–19.0 s` | A clack and a falling blip on each press of Stages 1–2 as a block is knocked off, then a chromatic climb with a clack on every feral contact (`17.92 s` on) — **hard cutoff to total silence** at `19.00 s` (Shot 06 is intentionally tacet so the `1.25 s` fake-out hold, dry A click, and five pitched cork-pops carry the rhythm). |
| `M4: Five Trails` | 07 | `23.25–24.25 s` | Five fanned, pitched arching gem whistles (R-B-Y-G-K) sweeping across the bay into the first zone arrival. |
| `M5: Five Breaks & Guardians` | 08–12 | `24.25–40.50 s` | Five cause-and-effect zone beds — each opens on intact ambient (with a quiet `0.25 s` empty-road beat in 08), snaps on gem impact + zone-break stinger, and rides its guardian micro-leitmotif (snare flutter, backwards bass, angry oboe trill, blackout vacuum silence broken only by cloud *plop!*, low Grim bassoon + ominous semitone drop under the extended bad-guy hold). |
| `M6: Hero Resolve & Map` | 13–16 | `41.25–59.00 s+` | Quiet lonely `0.75 s` opening on Moy alone (`40.50–41.25 s`), quirky march for Cog (`41.17–43.92 s`, then silent while the roll runs on, back from `45.75 s` to the freeze at `46.75 s`), five pitched wrench taps + deflated slide (`47.65–50.60 s`), warm brave bell-and-lead motif entering as Moy turns to the lens (`52.55 s`), blooming into the looping island hub-map theme (`56.25 s+`). |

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
   Acts on every finding in `docs/design/moy_island_coldopen_animatic/review_round1.md`:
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
   `docs/design/moy_island_coldopen_animatic/review_round2.md` — fixing Zip's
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
    and stage Moy polishing the right side with the white-and-lavender
    checkered cloth.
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
    it stares, gulps and bolts (review round 2, 2026-12-05), and the film runs
    `59.00 s` (`708 frames`).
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
    black-hat design and Moy's cloth the library's check.
