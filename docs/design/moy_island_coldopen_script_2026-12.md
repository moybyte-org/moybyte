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
- **Cadence:** **56.50 s** total runtime (**678 frames** on a 12 fps character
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
- **No pedestal inside the screen:** in Shots 03–05 the A button sits on the
  console's own control deck, which runs along the bottom of the view in Shot
  02's material, button and joystick, with the characters standing behind it.
- **The inside view reads as looking out through the console's screen glass:**
  scanlines, corners shading darker and a glare streak over the whole picture
  under the bezel, and Shot 03 opens on the screen switching on; the terrace
  shots carry none of it.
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
behind the glowing loading bar, the loader crawls, stalls, and coughs a pixel
while impatient Zip skids in beside Moy, builds through hilarious impatient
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
| **1. Setup** | `0.0–9.0 s` | `9.0 s` | 01–02 | Sunrise peace over the five spaced canonical zones and grassy Castle Hill terrace (smaller wide-shot machine, centred two-seat bench, Moy polishing the right side); small 16 px red Zip zips through Maze Meadow, Brick Valley, and over the bridge, disappears behind the grassy knoll at the top of Castle Hill's terrace path, and steps out from behind it at full size along the path to Moy with sneaker smoke; cutting closer onto the terrace, Moy finishes polishing while Zip fidgets on the grass to the right, leaves the cloth where it slid into the grass, walks to the bench, hops up, and body-taps A, waking the screen on an empty loading bar. |
| **2. Escalation** | `9.0–17.25 s` | `8.25 s` | 03–05 | Framed from inside the machine looking out behind the hollow loading bar: the loader crawls, stalls, and coughs a pixel before Moy's big face; Zip skids in to Moy's right, builds impatient faces, and mashes A right below the glass beside giant worried Moy. |
| **3. The Burst** | `17.25–21.75 s` | `4.5 s` | 06–07 | Hard cut back outside: a `1.25 s` fake-out hold ends when Zip (on the bench at Moy's right, A at its side) lands one dry body tap (`18.42 s`, 1-frame bulge) triggering a staggered burst (gems pop first, then Moy tumbles off the bench onto the grass, then bright-red Zip gulps and bolts); five gem trails fan across the bay to each zone's canonical position. |
| **4. Consequence** | `21.75–48.75 s` | `27.0 s` | 08–14 | Five cause-and-effect zone shots — each gem streaks in, breaks its zone live on impact, and triggers its guardian's reaction (Zip's empty-road overshoot + guilty stare, Chill's crisp tide pull-out & nod, Doodle's puddle plughole swirl-drain + gem glare, silent Boom, Grim's sliding-tile zigzag + silver-bezel gem + extended bad-guy stare and smirk); Moy sits alone until Cog arrives with a 5-gem blueprint, taps all five hollow sockets with the wrench on its back (a 2-frame coloured ghost on each), and shrugs *"can't"* with its body as the wrench slides off. |
| **5. Call to Action** | `48.75–56.50 s` | `7.75 s` | 15–16 | Under the dimmed empty crown, Moy and Cog hold a long look up at it; Moy makes sole direct eye contact, pops the picture-only *"Moy → 5 gems"* bubble, and hops off down the steps while Cog stays and watches it go; the island hub map opens with crown-order pings and Maze Meadow pulsing. |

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
to the right and on down the knoll path, over the Brick Valley bridge, through
its gatehouse arch and along the valley path, running out at the Foley
Theatre's door. Characters are exempt from the power-out and overcast sky dim ramps
(except Doodle during Shot 10's colour drain) so Zip stays bright red and Moy
stays lavender in every dim shot.

---

## 2. Shot List

Every duration is an exact multiple of 3 frames at 12 fps (`0.25 s`). Shots
total **56.50 s** (`678 frames`; Shot 16 holds live on the interactive map after
`56.50 s`).

| # | Time (len) | Location | Framing & Camera | Action & Staging (L–R, eye-lines) | Sound & Music (no dialogue) | Lighting Beat | Art Needed (BG / Chars / FX) |
|---|---|---|---|---|---|---|---|
| **01** | `0.0–5.5 s` (`5.5 s`) | Castle Hill grassy terrace & Moy Island bay | **Wide establishing.** Grassy Castle Hill terrace foreground-left with compact Game Machine (dark standby CRT, deck A button, centred two-seat wooden bench, Moy polishing right side), sun centred in the open bay channel, and five well-spaced zones across the island in §1 canonical geography. Gentle `4 px` parallax settle R→L (`0.0–1.8 s`), then lock. | Golden sunrise (`0.0–0.40 s`): birds glide, sea shimmers, Paint Peak drips, Chord Cove note-waves roll in, Foley marquee chases; tiny **Moy** stands on the sunny grass right of the machine polishing with the white-and-lavender checkered cloth pinned between its side and the cabinet, bobbing so the cloth rubs. At `0.40 s`, **small (16 px `wide`) red Zip** runs through **Maze Meadow** (`0.40–1.38 s`), bursts out the obsidian arch down the cove-rim trail into **Brick Valley** and through its gatehouse (`1.38–2.47 s`), crosses R→L over the terracotta **bridge** (`2.47–3.03 s`), and **disappears behind the grassy knoll** at the top of the terrace path, a hill tall enough to hide a full-size Zip (`3.03–3.31 s`, gone for three frames); then Zip steps out from behind the knoll onto the terrace path at **full cold-open size** (`3.31–3.90 s`, same single character design — no intermediate sizes) to brake-skid beside **Moy**, trailing sneaker smoke readable at `320×240`; on the island a fading line of white speed dashes trails the tiny runner. Zip bounces eagerly beside smiling Moy (`3.90–5.50 s`) while an overhead bird halts mid-flap (`1.65–2.55 s`) to peer down. | `M1: Sunrise Theme` (warm marimba + flute), soft surf, birds. Rising doppler *ZOOOM!* across Maze Meadow (`0.42 s`), Brick Valley (`1.70 s`), and bridge (`2.50 s`), curious bird chirp (`1.95 s`), snappy terrace braking *SKRRRT!* (`3.72 s`), Moy's happy hello (`4.05 s`) and three hyped bounce *boings* (`4.30–5.20 s`) under the sunrise theme's closing phrase (`3.90–5.10 s`). | **Morning Sunrise:** warm `morning` ramp, Bayer god rays, a steady sun disc (no pulsing ring), cycling water shimmer & 5 glowing canonical crown gems (R-B-Y-G-K). | **BG:** `BG-ISLAND-WIDE` (`docs/design/moy_island_look/layers/`). **Chars:** `moy_polish`, `zip_island_route`. **FX:** `FX-AMBIENT-ISLAND`, `FX-SNEAKER-SMOKE`. |
| **02** | `5.5–9.0 s` (`3.5 s`) | Castle Hill grassy terrace | **Medium.** Grassy terrace foreground, Game Machine left-of-centre (5 crown gems gleaming R-B-Y-G-K, waist-height deck with joystick left + chunky **A button** right-of-centre, **two-seat wooden bench centred in front of the machine**), stone steps & bay right. `0.5 s` gentle push-in, then static. | **Zip** waits on the grass right of the machine where Shot 01 left it, clear of the cloth heap and Moy's path, fidgeting with small impatient hops and watching Moy the whole shot. Tiny **Moy** stands on the **right side** of the machine facing left, a **white-and-lavender checkered cloth** pinned between its side and the cabinet, and shimmies its body up and down so the cloth rubs (no gem colour; `≥ 6×4 px` at `320×240`; *squeak-squeak*, `5.5–6.55 s`), steps back beaming at a fresh glint (`6.55–6.98 s`) while the cloth, no longer pinned, slips down the cabinet into a heap at the machine's foot, unnoticed, **walks left across the terrace toward the bench** (`6.98–7.52 s`), **hops onto the right half of the bench seat** (`7.52–7.92 s`), a gap between it and the **A button**, and presses A once, politely: rears back (`7.92–8.08 s`), drives its body over (`8.08 s`) and bonks the cap down with its front corner (contact `8.17–8.33 s`: the cap sunk and flashing, a small impact star, a cyan pulse running up the deck seam), springs back as the CRT wakes on Shot 03's loading UI (mini-Moy boot icon, **empty** hollow bar, `8.33 s`), beams, and looks up at the screen (`8.58 s`). | `M1` playful pluck. Two cheerful cloth squeaks, sparkle *ding*, light walk steps (`7.08–7.48 s`), one wooden bench clack (`7.90 s`), crisp single *click* on A (`8.17 s`), hopeful boot *ba-ding!* (`8.33 s`) sagging into a low sluggish hum. | **Morning Sunrise** + soft cyan CRT wake glow on screen; crown gems cycle calmly. | **BG:** `BG-TERRACE-MED`. **Chars:** `moy_polish`, `moy_bench_climb`, `moy_tap_a`. **FX:** `FX-SPARKLE-GLINT`, **REUSE** `FX-AMBIENT-ISLAND` (distant birds/shimmer). |
| **03** | `9.0–11.75 s` (`2.75 s`) | Inside Game Machine CRT looking out | **Inside-screen POV.** Dark rounded inner CRT housing framing sunny Castle Hill terrace seen out through the glass; hollow glowing cyan loading bar and mirrored mini-Moy boot icon float in the foreground glass **in front of** Moy's giant face. Seen from inside, left and right are mirrored against the terrace shots: nearest the glass, Shot 02's control deck runs along the bottom of the view as one continuous piece in its own material and trim (tan deck top, sunlit bevel, stone lip blocks), with the deck's **A button** (Shot 02's red cap in its grey ring, ×3) standing on it at the left and the deck **joystick** (Shot 02's navy ball on its stick in a round base plate) at the right; the characters stand behind the deck, its far edge crossing them at the chest below the mouth and hiding their lower bodies and feet. The loading bar (x `92–292`, the same margins as Shot 02's wake screen) floats in the sky above the characters' heads, every sprite faces the other way, and the bar fills right-to-left. The whole view sits under the **screen glass** (scanlines, corners shading darker, a diagonal glare streak), which the terrace shots never carry. Camera static. | The glass switches on (`9.00–9.25 s`): a bright line across the black screen opens to the picture, which flashes bright and settles. Moy (the library sheet ×3) stands right of centre below the translucent loading bar (zero text), leaving the left for Zip in 04. The bar opens empty as Shot 02 left it, lights its first chunk on the cut and crawls to `2` chunks (`9.0–9.75 s`) as Moy bounces beaming; bar **stalls dead** (`9.75–10.45 s`) while Moy blinks twice and leans closer squinting down at it; bar shudders and **coughs a stray pixel** that arcs off to the left past Moy and drops behind the deck (`10.45–11.75 s`) as Moy's giant eyes pop wide tracking it all the way down, then smile patiently. | `M2: Slow Load` sparse ticking pizzicato. Slow drive *chug… chug…* (`0.7 s` dead pause `9.75–10.45 s`), dry glitch cough (*khh-bep!*) + tiny *bloop* drop. | **CRT Cyan Focus:** cool cyan glass tint over exterior morning terrace while protected Moy reads bright lavender; 1-frame dim dip on the pixel cough. | **BG:** `BG-CRT-INSIDE`. **Chars:** `moy_inside_wait`. **FX:** `FX-LOAD-BAR`. |
| **04** | `11.75–14.25 s` (`2.5 s`) | Inside Game Machine CRT looking out | **Inside-screen two-shot.** Same looking-out CRT framing behind the stuck stuttering loading bar; Moy and Zip are their library sheets ×3, mirrored as in 03, far enough apart that Zip's headband ties never reach Moy; Moy scoots right, Zip enters from the left (Moy's right on the terrace is screen-left here). Brief `2 px` recoil rightward on Zip's skid. | Moy beams happily behind the bar. At `11.95 s`, **Zip** runs in from the left behind the deck and skids to a stop in billowing sneaker smoke on **Moy's left**, crowding Moy over. Zip peers down at the stuck bar (`12.35 s`), snaps a skeptical side-eye right at serene smiling Moy (`12.50–12.67 s`), then hops faster and faster, whole body and sneakers (`12.75–13.75 s`, `2→4→6 Hz`), with curling sneaker smoke as Zip's big face escalates from flat squint → angry furrowed brows & gritted teeth → sweatband steam. Wild eye twitch (`13.77–13.99 s`); Zip turns to face the **A button** on the deck beside it and snaps its eyes fiercely down onto the cap while Moy glances left curiously. | Loud rubber *SKRRRT!* skid + curious chirp (*"Ooh?"*). Accelerating sneaker taps sync with `M2` adding a tight nervous rimshot. | **CRT Cyan Focus (Stutter):** cool cyan glass view with brief dim stutter flashes foreshadowing sick hardware; protected Moy and bright-red Zip pop sharply. | **BG:** **REUSE** `BG-CRT-INSIDE`. **Chars:** `moy_inside_wait`, `zip_inside_impatient`. **FX:** **REUSE** `FX-LOAD-BAR`, **REUSE** `FX-SNEAKER-SMOKE`. |
| **05** | `14.25–17.25 s` (`3.0 s`) | Inside Game Machine CRT looking out | **Inside-screen POV.** Zip (left) and Moy (right) where 04 left them, their library sheets ×3 mirrored as in 03, below the hollow loading bar, both standing behind the deck with room between them; the joystick stands on the deck at the right (on Stage 3's slams it wobbles), and at the left the chunky **A button** (Shot 02's cap and ring at ×3, half Zip's width) stands on the deck's far edge with its cap level with Zip's shoulder, a gap from Zip at rest. Static; the screen nudges down `1 px` on Stage 2's contacts and `2 px` on Stage 3's, still between them. | Every press is the library's `press` row: Zip rears back, drives its body over and bonks the cap with its front corner — on the contact frame the cap sinks by however deep the corner lands (a third of its height or more, deeper on the feral slams) and flashes pink, a white-and-yellow impact star sits on the cap, and the loading bar's outline flashes white; the frame Zip lifts off, the cap springs back a pixel past rest. Moy flinches a frame after each contact. **Stage 1** (`14.25–15.25 s`): two deliberate taps (*clack… clack*), contacts `14.58–14.67 s` and `15.08 s`; Zip squints at the stuck bar between them (`14.83 s`) while Moy watches politely and blinks. **Stage 2** (`15.25–16.17 s`): four brisk slams with gritted teeth, rear-contact-rebound each (contacts `15.33`, `15.58`, `15.83`, `16.08 s`) — at the third the machine lets out a wet brass *burp!* (`15.83 s`) wobbling the bar green and billowing steam up from behind the deck between the two, popping Moy's giant eyes wide in alarm. **Stage 3** (`16.17–17.25 s`): peak comedy contrast — Zip's `feral_press` row, rear and contact alternating at `6 Hz` (contacts every other frame from `16.25 s`) with **Zip's wild feral face** (asymmetric crazed bug-eyes under a slammed-down brow, yelling bared teeth, flying sweat) and speed ticks off its back, sparks flying up off the cap and the bar glitching snow, while **Moy's giant terrified worried face** (huge bug-eyes popping wide on every slam, steep worried brows, trembling mouth, a shiver, sliding sweatdrop) flinches right, away from Zip! | *Clack… clack… clack-clack-clack-clack-TAKATAKATAKA!* (one per contact frame) Wet metallic *BURP!*, rising steam-kettle whistle, rattling inner bezel bolts, frantic rising chromatic synth (`M3: Overload Build`). | **CRT Cyan → Overload Flicker:** cool glass shifts warm (`OVERLOAD_1`), then strobes red-hot inner bezel rim (`OVERLOAD_1`/`2`) against cyan/magenta bar glitch snow while both faces stay crystal clear. | **BG:** **REUSE** `BG-CRT-INSIDE` (red-hot inner rim). **Chars:** `zip_inside_mash`, `moy_inside_worry`. **FX:** `FX-OVERLOAD`, **REUSE** `FX-LOAD-BAR`. |
| **06** | `17.25–20.75 s` (`3.5 s`) | Castle Hill grassy terrace | **Hard cut back OUTSIDE (Medium-wide).** Same terrace plane as Shot 02 framed higher so crown & launch sky fit safe box. The `1.25 s` Beat opens on a dead-still whole-number **×2 cut-in** (the same drawing at ×2) on the bench, both Moys and the A button (`17.25–18.50 s`), so the freeze, the relief sag, the re-lean and the tap read; hard cut back to ×1 exactly on the flash (`18.50 s`), so the gem pop and Moy's tumble play wide; `4 px` decaying shake on burst. | `17.25–18.50 s` **(The Beat, `1.25 s`):** Total freeze (`17.25–17.75 s`: machine bulged, Moy frozen wide-eyed on the left half of the **bench**, Zip on its right half directly to **Moy's right**, leaning toward A). Tiny *"...pffft"* (`17.75 s`) and loose bolt drop (*tink*, `17.95 s`). Genuine relief (`17.80–18.25 s`: Zip sags back upright, Moy exhales), then Zip presses A once more: faces it across the gap (`18.17 s`), rears back (`18.25 s`), drives over (`18.33 s`) and **bonks A down with its front corner at `18.42 s`** — the cap sunk and pink, a small impact star, one tiny dry *click* and a **1-frame overpressure bulge** (`18.42–18.50 s`)! **Staggered Burst (`18.50–20.75 s`):** 2-fr white-gold flash (`18.50–18.67 s`); **gems pop first** (`18.67–19.17 s`: 5 gems pop cleanly L→R R-B-Y-G-K against darkened sky); **then Moy tumbles** softly off the bench and sits dazed on the grass before it (`19.17–19.75 s`); **then bright-red Zip stares, gulps, and bolts right** (`19.75–20.75 s`). | **Music tacet.** `0.5 s` hard dead silence → mouse *pffft* + bolt *tink* → quiet relief exhale → **tiny dry A *click* (`18.42 s`)** → comic *KA-BOING-PFFWOOOSH!* (`18.50 s`) + 5 pitched cork-pops L→R (C5, D5, E5, G5, A5, `18.67–19.07 s`) → soft grass thud as Moy lands (`19.61 s`) → panicked *"Eep!"* + *ZOOOM!* | **Overheat → Flash → Power-Out Dim:** hot tint (`1.25 s`) → 2-frame `MOY64` index `7` flash → sudden drop to cool muted **power-out dim**; **Zip and Moy are exempt from the dim ramp** so Zip stays bright red and Moy stays lavender. | **BG:** **REUSE** `BG-TERRACE-MED` (power-out dim ramp + dead CRT overlay). **Chars:** `moy_freeze_tumble`, `zip_freeze_bolt`, **REUSE** `zip_streak` (exit bolt). **FX:** `FX-BURST-POP`, **REUSE** `FX-OVERLOAD` (bolt/steam), **REUSE** `FX-SNEAKER-SMOKE`. |
| **07** | `20.75–21.75 s` (`1.0 s`) | Moy Island bay panorama | **Wide connecting beat.** Exact Shot 01 framing; the camera drifts `6 px` right after the fanning trails over the shot, each Shot 01 plane at its own parallax rate. | Five bright colour-coded gem trails launch out of Castle Hill's empty crown in §1 canonical crown stagger order (**red** Valley, **blue** Cove, **yellow** Peak, **green** Theatre, **black/silver** Meadow) and **fan straight toward each zone's §1 canonical position** across the muted bay, cutting at peak five-way separation before any gem lands; tiny Moy sits dazed on the grass in front of the bench. | `M4: Five Trails` — five staggered, bright arching whistles pitched to Shot 06's five cork-pop notes (C5, D5, E5, G5, A5), sweeping outward across the bay. | **Power-Out Dim:** sunrise rays gone, cool slate-lavender sky; five bright emissive comet trails pop cleanly over the dimmed bay. | **BG:** **REUSE** `BG-ISLAND-WIDE` (power-out dim ramp, all 5 zones still intact). **Chars:** **REUSE** `moy_freeze_tumble` (dazed sit). **FX:** `FX-GEM-TRAILS`. |
| **08** | `21.75–24.75 s` (`3.0 s`) | Brick Valley (gatehouse & bridge) | **Medium.** Intact straight terracotta brick road stretching across frame, gatehouse left, stone shoulder foreground. Static, then `2 px` impact shake (`22.75–22.97 s`); as the curl settles the camera creeps `8 px` right toward Zip (`23.08–23.50 s`; the hills and terraces behind at `0.4` of the ground's travel, the sky at `0.1`), then a hard whole-number **×2 cut-in** on Zip and the nearest coil holds the guilty stare (`23.50–24.75 s`), Zip centred under the last two coils. | **Zip** streaks right along the brick road and off-frame (`21.75–22.00 s`), leaving an **empty, still road beat (`22.00–22.25 s`: *"where's Zip?"*)**, then skids back R→L along the road and slides down onto the right shoulder (`22.25–22.50 s`, keeping Zip's running gag cleanly readable with zero screen-direction break) and catches breath (`22.50–22.57 s`). At `22.45–22.75 s`, the **red gem** streaks down from upper-left — Zip snaps eyes up-left — and slams into the road (`22.75 s`): straight bricks ripple L→R into bouncy **spaghetti coils** (`22.75–23.35 s`), lodging the pulsing red gem left. Bright-red Zip flinches (`22.75–23.08 s`), then holds the full **`1.67 s` wide-eyed guilty stare** darting left at the coiled bricks and red gem with a sliding sweatdrop (`23.08–24.75 s`). | Overshoot *ZOOOM!* (`21.77 s`), **quiet empty beat (`22.00–22.25 s`)**, return *SKRRRT!* (`22.26 s`), descending whistle (`22.43 s`), impact thud + rubbery brick-curl *BOIOIOING!* (`22.75 s`), `M5: Zip` light snare flutter, tiny guilty descending squeak (`23.70 s`). | **Dim Overcast:** cool muted Brick Valley ramp; **Zip exempt from dim ramp** so bright-red Zip pops; bright 2-frame impact core on strike, pulsing red gem in coils. | **BG:** `BG-VALLEY` (intact road state). **Chars:** **REUSE** `zip_streak`, `zip_skid`, `zip_guilty_stare`. **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (live brick spaghetti ripple), **REUSE** `FX-SNEAKER-SMOKE`. |
| **09** | `24.75–27.25 s` (`2.5 s`) | Chord Cove (crescent beach & rock) | **Medium.** Sandy rock centre-left, musical-staff turquoise bay sweeping right, crescent beach bottom. Static, with crisp `2 px` micro-shake on splash (`25.25–25.42 s`); as the tide pulls out the camera drifts `6 px` right with the backwards groove (`25.37–27.25 s`), the far headlands at `0.4`, the sky at `0.1`. | Crisp **`0.5 s` intact high-tide pre-roll** (`24.75–25.25 s`): high tide laps near the rock, notes and waves glide **forwards** R→L, and a **2×-sized fish** swims calmly nose-first left; **Chill** lounges on the rock in giant shades facing down-right, tapping one foot. At `24.97–25.25 s`, the **blue gem** streaks down from upper-left and splashes into the open water bottom-right (`25.25 s`, a white spout, flung droplets and two ripple rings): **the tide visibly pulls out baring the golden sand** + starfish & shell (`25.37–26.10 s`), notes jerk dead and **reverse** L→R out to sea, and the 2× fish gets a wide-eyed **surprised face** as it drifts **tail-first backwards** right past Chill (`25.37–27.13 s`). Chill **never looks up or back** — pauses one tap on the scratch, locks onto the backwards groove, and gives one unfazed cool nod, a whole-body dip forward and back (`26.25–26.65 s`). | Two mellow forwards bass notes + inward wave wash (`24.77–25.00 s`), descending whistle (`24.97 s`), splash + vinyl scratch (`25.25 s`), `M5: Chill` backwards bass groove + receding water slosh (`25.43 s`) + tiny reversed fish *bloop* (`26.37 s`). | **Dim Overcast:** cool muted cove ramp; blue impact flash ring, newly bared pale-sand tide contrast, cyan highlight glint across Chill's dark shades. | **BG:** `BG-COVE`. **Chars:** `chill_unbothered`. **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (tide pull-out + forwards→backwards staff & 2× surprised fish flip). |
| **10** | `27.25–30.75 s` (`3.5 s`) | Paint Peak (foothill & paint slope) | **Medium → ×2 cut.** Paint Peak mountain behind, vivid paint puddle spanning foreground under Doodle and right. `2 px` plop shake (`27.90–28.10 s`), then a **hard cut to the same drawing at whole-number ×2 onto Doodle at `28.65 s`** so Doodle fills the reaction. | Opens in **full vivid colour** (`27.25–27.90 s`) under the same overcast power-out sky as Shots 06–09: bright yellow **Doodle** (pink beret, paint brush) beams happily at the colourful mountain. At `27.63–27.90 s`, the **yellow gem** streaks down from upper-left and **lands directly in the paint puddle right (`27.90 s`) as the plughole**: vivid paint ribbons and a spinning whirlpool **swirl every colour off the mountain and straight down Doodle into the yellow gem** (`27.90–28.65 s`), leaving only the yellow gem warm. At `28.65 s`, the ×2 cut lands on **high-contrast dark-outlined grey Doodle** (bold dark outline & eyes against pale stone mountain and dark slate puddle): Doodle checks own grey belly (`28.65–29.10 s`), gasps in horror as beret pops (`29.10–29.30 s`), **glares furiously down-right at the yellow gem** (`29.30–29.45 s`, and again from `29.68 s`, preserving Shot 15's sole direct-to-camera look for Moy!), and spins angrily so the grey brush on its back whips toward the upper-right lens (`29.45–29.68 s`) — a blob of grey paint leaves the brush tip as the whip comes round and grows as it flies at the lens over five 12 fps frames (`29.53–29.90 s`), landing as a **grey paint splat** that sticks `0.4 s` (`29.90–30.30 s`) and squeaks cleanly off-frame (`30.30–30.70 s`). | Bright playful pluck (`27.29 s`), descending whistle (`27.61 s`), wet paint-puddle *PLOP!* + swirling plughole *glug-glug-slurp!* (`27.90–28.62 s`), `M5: Doodle` squeaky indignant oboe trill (`28.70 s`), scandalised gasp (`29.10 s`), angry brush *SWISH!* (`29.48 s`), wet *SPLAT!* (`29.90 s`), rubbery window-wiper *squeeeak* slide (`30.30 s`). | **Overcast sky; Full Colour → Live Swirl-Drain → High-Contrast Monochrome:** colours swirl inward into the yellow gem; after `28.65 s`, pale stone peak and dark slate puddle separate medium-grey Doodle's bold dark outline and eyes while the yellow gem holds its warm emissive glow. | **BG:** `BG-PEAK` (colour → swirl-drain → pale grey + dark slate puddle). **Chars:** `doodle_grey_fury` (colour → dark-outlined grey). **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (converging paint ribbons + whirlpool drain), `FX-GREY-SPLAT`. |
| **11** | `30.75–34.00 s` (`3.25 s`) | Foley Theatre (front entrance) | **Medium.** Emerald-green Art-Deco theatre facade, marquee bar, red stage curtains centre. The camera settles `6 px` left into place before the bellow and, on the desk, tilts `10 px` down from the sky to rest `10 px` above the desk's usual origin with the dozing cloud whole in frame (`30.75–32.45 s`; the wooded hills behind at `0.4`, the sky at `0.1`) under the `2 px` impact shake (`31.40–31.60 s`), static through quiet, then hard `4 px` vertical/horizontal shake on silent bellow (`32.50–33.10 s`). | Opens **brightly lit and lively** (`30.75–31.40 s`) under the overcast power-out sky: chasing yellow marquee bulbs, rooftop sound rings pulsing, and a small white **cloud dozing** in the sky over the right half of the roof. At `31.13–31.40 s`, the **green gem** streaks down from upper-left and slams beside the doorway left (`31.40 s`): marquee bulbs pop dark L→R, sound rings collapse dead, and the theatre drops into **total dead silence** (`31.70–33.40 s`). Red curtains part (`31.87 s`); **Boom** pops out (`31.93 s`), looks up at the unlit marquee, puffs cheeks huge (`32.20–32.50 s`), and bellows forward-outward (`32.50–33.10 s`) — mouth wide, headphones flapping off ears, concentric pixel shockwaves blasting outward, `4 px` screen shake — **all in total audio silence**. The roar makes no sound but still has force: each time the outermost ring reaches the cloud it **jolts awake** with a wobble and a startled face (`32.64`, `32.84`, `33.04 s`), whole in frame on the desk too; the last ring flings it up off its rest, and it drops over three 12 fps frames (`33.10–33.40 s`) and *PLOPS!* flat onto the theatre roof (`33.40 s`). Boom blinks straight upward at it (`33.40–34.00 s`). | Lively theatre chime (`30.77 s`), descending whistle (`31.11 s`), impact + power-down *bwooop!* (`31.40 s`) snapping to `1.7 s` **total vacuum silence** (`31.70–33.40 s` — **zero audio on Boom's inhale, roar, or cloud drop!**), broken only by one soft pillowy *PLOP!* (`33.40 s`, the sole sound). | **Overcast sky; Lit Warm Marquee → Dim Overcast + Rim Flash:** warm lit theatre snaps dark on impact into cool overcast; brief bright rim-flash pulses on the silent shockwave rings. | **BG:** `BG-THEATRE` (lit → unlit marquee state). **Chars:** `boom_bellow`. **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (marquee off-sweep & collapsing rings), `FX-SHOCKWAVE-CLOUD`. |
| **12** | `34.00–38.00 s` (`4.0 s`) | Maze Meadow (light grey hedge wall & obsidian arch) | **Medium.** Straight 5-tile light-stone path foreground, lighter cool-grey notched hedge wall centre-right beside dark obsidian-keystoned arch far-right. The camera creeps `6 px` right toward the wall and the arch through the patrol pre-roll (`34.20–35.60 s`; the hedge rows and far peak at `0.4`, the sky at `0.1`) under a crisp `1 px` micro-shake on impact (`35.00–35.17 s`); a hard whole-number **×2 cut-in** on Grim holds the stare and smirk (`35.65–37.30 s`), and the cut back to ×1 on the turn lets the walk into the arch and the bunny's ears read wide. | Instant quiet (`34.00 s`). Full **`1.0 s` intact pre-roll** (`34.00–35.00 s`): a clear **straight 5-tile light-stone path** runs across the meadow with the calm guard-bot walking straight along it L→R. At `34.72–35.00 s`, the **obsidian gem** streaks down from upper-left and lands bottom-left (`35.00 s`) with a **gleaming silver bezel star glint — the brightest focal point in frame**. On impact (`35.00–35.36 s`), the **5 tiles clack-slide like a sliding puzzle into a broken zigzag** and the guard-bot spins with **orbiting dizzy marks**. **Grim** steps all the way out **in front of the lighter cool-grey hedge wall** (never inside the dark arch mouth!) under its **tilted wide-brim black hat with bright yellow eyes** (`35.35–35.65 s`), holds a **`1.05 s` menacing stare** (`35.65–36.70 s`: `0.70 s` cold deadpan → `0.35 s` narrowed yellow-eye glare), lingers **`0.6 s` on a slow bad-guy smirk & deliberate nod** (`36.70–37.30 s`, a long hold so a child reads Grim as the opening's bad guy), turns away (`37.30 s`) and walks to the obsidian arch seen from behind (`37.46–37.74 s`); as it goes, the **pink plush bunny's ears** rise up through the crown of **Grim's own hat** (`37.53–37.60 s`), Grim stops a beat on the threshold with the ears at full height (`37.74–37.86 s`), and sinks down the interior steps as a black silhouette, the ears last to show (`37.86–37.98 s`). | Instant quiet handoff from Boom's lone plop! Soft patrol ticks (`34.13–34.70 s`), quiet obsidian whistle (`34.70 s`), dry stone *tink* + tile-puzzle *clack-clack!* (`35.00–35.22 s`), `M5: Grim` low bassoon entrance (`35.38 s`) + ominous semitone drop (`36.10 s`) on narrowed glare, soft spinning-bot whirr, dry lingering vocal grunt (*"hmmph"*, `36.72 s`), tiny muffled bunny squeak (`37.57 s`). | **Dim Overcast:** dark meadow turf makes the 5 pale-stone tiles and gleaming silver-bezel gem pop brightest in frame; lighter cool-grey hedge wall makes Grim's hat-brim silhouette, narrowed yellow eyes, and lingering smirk razor-clear. | **BG:** `BG-MEADOW` (light grey hedge wall beside arch + shiftable upper hedges). **Chars:** `grim_approve_exit`, `grim_bunny_peek`. **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (5 sliding light-stone tiles → broken zigzag + patrolling → spinning guard-bot with dizzy marks). |
| **13** | `38.00–44.75 s` (`6.75 s`) | Castle Hill grassy terrace, then the island | **Medium.** Same terrace plane as Shot 02/06 (two-seat bench centred in front of machine); Game Machine left (dim, empty crown sockets visible, faint smoke wisp), Moy seated on the grass before the bench (exactly where Shot 06 left it). Static camera. A hard whole-number **×2 cut-in** as Cog rears back holds Cog, the plan being laid and Moy (`39.08–40.25 s`); ×1 again as the roll passes the plan's end, so its run across the rest of the terrace and out of frame reads wide. A cut to the **wide island** (Shot 07's view of Shot 01's island under the power-out grade, Moy and Cog at 16 px on the terrace) follows the roll (`42.00–43.25 s`); back on the terrace the ×2 cut-in holds the flat plan (`43.25–44.08 s`), and ×1 again lets Cog's look up at the crown read wide. | **`0.75 s` Moy alone beat (`38.00–38.75 s`):** protected-lavender **Moy** sits alone on the grass in front of the bench, drooping and looking sadly up-left at the dim empty crown. At `38.67 s`, **Cog** strides briskly in from screen left facing right, the wrench riding in its back notch, pushing a rolled paper **blueprint** ahead of its feet (a roll, not a canister: its near end a pale spiral of wound paper, its loose edge flapping on the grass behind it; `38.67–39.08 s`), rears back (`39.08 s`), leans in (`39.17 s`) and **bumps the roll** (contact `39.25 s`, a small impact star). The roll travels L→R along the grass in front of Moy at **one steady pace** (`120 px/s`, held 12 fps frames) and **never gets smaller on the terrace**, laying one blueprint sheet behind it whose grid and drawing appear as they are laid: first **the Game Machine drawn with five coloured gems** (the repair plan needs the gems!), then gears, wiring and a lead to a socket, the whole plan laid by `40.17 s` while Cog beams. Moy sees it coming (`39.33 s`), lifts as it rolls past its feet (`39.58 s`), follows it (`39.75 s`) and turns round to watch it go (`39.92 s`). **It keeps going:** past the plan's end over blank paper (one small doodle of a smiling face), across the rest of the terrace in front of the steps and out of the frame on the right (`41.42 s`), the sheet trailing off the edge; Cog's beam turns into a wide-eyed stare (`40.50 s`), Moy's look follows it level (`40.33 s`) and goes blank (`40.92 s`). **Held stare (`41.50–42.00 s`):** both stare off right after it. **Wide (`42.00–43.25 s`):** the roll, small, comes out of the Brick Valley gatehouse arch with the white strip trailing all the way back up to the terrace (down the knoll path, over the bridge, into the arch), trundles along the valley path at the same pace, runs out at the Foley Theatre's door, its last curl flips over (`42.83 s`) and lands with a bounce (`42.92 s`); Moy and Cog, tiny on the terrace, are still staring after it. **Back on the terrace (`43.25 s`):** a beat of stare, then Moy turns back to the plan and Cog simply leans toward the plan at its feet (`43.42 s`) and beams (`43.75 s`); back at ×1, Cog turns up to the real empty crown (`44.08 s`) and **freezes rigid** (`44.25–44.75 s`). | Quiet lonely `0.75 s` opening. `38.67 s`: `M6: Cog March` quirky ticking pizzicato enters. A soft paper *bump* (`39.25 s`), then one steady *rrrrroll* that does not ease (`39.27–41.44 s`), and the march falls silent as the roll leaves the frame: silence on the stare. Far off, the same roll, faint (`42.00–42.83 s`), and a tiny *tick* as its last curl lands (`42.92 s`). The march picks up again on the cut back (`43.25 s`) and stops abruptly as Cog freezes (`44.25 s`)! | **Power-Out Dim:** cool muted terrace and island lighting; dead CRT; **Moy and Cog exempt from dim ramp** so lavender Moy and orange Cog read cleanly. | **BG:** **REUSE** `BG-TERRACE-MED` (dim ramp), **REUSE** `BG-ISLAND-WIDE` (power-out, as Shot 07). **Chars:** `moy_alone_droop`, `cog_march_blueprint`, `cog_crown_freeze` (library rows: Moy `droop_breathe`, `sit_watch`, `sit_track`; Cog `march`, `bump`, `happy`, `track`, `point`, `look_up`, `freeze`). **FX:** `FX-BLUEPRINT-ROLL` (final 5-gem schematic panel and the long blank strip). |
| **14** | `44.75–48.75 s` (`4.0 s`) | Game Machine crown arch | **Close-up / Insert.** The terrace crown (Shot 02's dark band under the stone dome) fills the frame at whole-number ×3, showing **five dark, hollow, sooty diamond sockets** (L–R matching R-B-Y-G-K; the fifth keeps its silver bezel). Below the band the machine goes on as in the terrace shots, dim: the CRT's upper bezel (a dark metal face with a lit bevel, two screw heads and a faint reflection streak), its lip as the ledge Cog stands on, the dead glass with faint reflections below it, and dust motes drifting in the air. Cog stays whole in frame at every tap in both framings. Static camera. | **Cog** (the library sheet ×3) comes up from below the frame in two hops while the paper tails (`44.75–44.95 s`), lands on the top lip of the CRT bezel under the first socket and stares up. Cog then hops along the lip under the band, one hop every `0.45 s` (between the third and fourth it drops back from the clink, steps left and turns on the lip to face the rest), tipping its body at the top of each hop so the silver wrench on its back **taps all five sockets one by one, left to right** (`45.15, 45.60, 46.05, 46.50, 46.95 s`): **each tap burns a bright coloured ghost of that socket's gem (R, B, Y, G, K) for `0.14 s`, fading in its trail colour over `0.16 s` back to hollow**, tying every empty hole directly to its missing gem colour while Cog's cyan goggles track L→R. A beat under the last socket (`47.15–47.30 s`), then the wrench **slides slowly off Cog's back** and falls out of frame while Cog watches it go (`47.30–47.90 s`), Cog keeps looking down where it went, and gives a clear **"can't" body shrug**: rise, drop, brows up, mouth flat (`48.05–48.37 s`), held to the cut. | Five hollow metallic *tinks* L→R pitched identically to Shot 06's five cork pops (`C5, D5, E5, G5, A5`), wrench slide (`47.30 s`) and deflated tip (`47.60 s`), soft off-frame clunk in the grass (`47.90 s`), resigned Cog sigh on the shrug (`48.10 s`). | **Deep Shadow Insert:** dim stone bezel; crisp rim highlights inside the five hollow sockets + vivid emissive coloured gem ghosts on each tap so all five missing gems read cleanly at `320×240`. | **BG:** `BG-CROWN-CU`. **Chars:** `cog_wrench_slump_cu`. **FX:** `FX-EMPTY-SOCKETS` (coloured gem ghosts). |
| **15** | `48.75–53.75 s` (`5.0 s`) | Castle Hill grassy terrace | **Medium-close.** Reframed terrace keeping the **dimmed, empty crown (5 hollow sockets) in the top-left of the frame** (with the dimmed bench centred below), Cog under it left of the bench, Moy centre, stone steps descending toward the broken bay right. Static; a hard whole-number **×2 cut-in** on Moy, its face just below the centre of the frame and the steps it is about to take on the right, holds its look up and then the turn to the lens and the `0.5 s` eye contact (`50.20–51.05 s`) and cuts back to ×1 as the bubble pops (at ×2 it would not fit the safe box); then a gentle `4 px` drift right toward the steps as Moy leaves (`52.05–53.75 s`; far planes slower). | `48.75–50.35 s`: Moy gets up off the grass where Shot 13 left it (`48.90–49.17 s`) and shuffles right to the centre (`49.17–49.70 s`) while it and slumped **Cog** (still under the crown, left of the bench, without its wrench) hold a **long look up** at the empty crown, each with one small sag of the body (Cog `49.30 s`, Moy `49.70 s`). `50.35 s`: Cog turns to Moy and watches it from here on. `50.55–51.05 s`: Moy turns **straight to the camera and holds `0.5 s` sole direct eye contact** before the bubble. `51.05–52.25 s`: **picture-only speech bubble** pops up leading with **Moy's own terrace face → arrow → five coloured gems (R-B-Y-G-K)** (*"I'll go get them"*, Junior's picture grammar!), paired with Moy's **body shrug** (`51.17–51.57 s`) and determined nod (`51.65–51.87 s`). `52.25–53.45 s`: Moy hops briskly right and down the castle steps, glancing back once at the lens (`52.70–53.00 s`); Cog stays, gives one little *"go on"* hop with happy eyes (`52.90–53.20 s`), and is left alone under the crown looking after Moy (`53.45–53.75 s`). | Quiet head under the long crown look, a soft low Cog sag (`49.35 s`). Warm, brave melody enters as Moy turns (`50.05 s`, `M6: Hero Resolve` — clear bell + warm square lead), its last note on the hop-off (`52.80 s`). Bright bubble *pop!* (`51.05 s`), cheerful Moy hum (*"mm-hm!"*, `51.70 s`), light stone hop steps (`52.49–53.21 s`), Cog's little rising *hup* (`53.05 s`). | **Hopeful Clearing:** subtle authored shift — clouds thin slightly along the horizon, putting a gentle warm highlight on Moy's lavender face and the steps ahead while the empty crown stays dimmed top-left. | **BG:** **REUSE** `BG-TERRACE-MED` (reframe keeping empty crown top-left & steps right). **Chars:** `moy_crown_look_shrug`, `moy_step_off`, `cog_stays` (no wrench: look up, turned to Moy, *"go on"* hop). **FX:** `FX-MOY-BUBBLE`. |
| **16** | `53.75–56.50 s` (`2.75 s`, then holds live) | Moy Island map | **Wide / Overhead Hub Map.** Brisk `0.4 s` iris opening from a disc half the frame wide (no all-black frame) onto a dedicated Moy Island hub map traced from Shot 01's view off Castle Hill (near is low, far is high: Castle Hill's headland whole in the bottom-left with a recognisable Game Machine (dome, five hollow socket diamonds, dead screen), the open sea to the north-west), following §1 canonical island geography cleanly inside safe box, its landmark icons large enough to read at `320×240`. Static live hold after `56.50 s`. | All five broken zones sit in their §1 canonical positions (matching Shots 01 and 07). Five bright colour-coded gem beacons blink rhythmically where each gem landed **in crown order** (red Valley, blue Cove, yellow Peak, green Theatre, black/silver Meadow). Four beacons soften slightly as **Maze Meadow** (landing last) swells into a bright golden-white **pulse** with a tiny hopping Moy marker (the library's 8 px `far` Moy) — ready for the child's first press. | `M6` blooms seamlessly into the looping island-map theme; five soft pitched **beacon pings in crown order** matching Shot 06's cork pops & Shot 14's wrench taps (`C5, D5, E5, G5, A5`, `54.25–54.93 s`), settling straight from Grim last onto Maze Meadow's gentle inviting chime (`55.20 s`). | **Broken Island Hub:** the whole map dimmed through the same power-out ramp as the terrace shots, making the five blinking gem beacons and pulsing Maze Meadow beacon pop with unmistakable contrast. | **BG:** `BG-ISLAND-MAP` (reuses §1 zone layout, landmarks & broken `MOY64` ramps from `BG-ISLAND-WIDE`). **Chars:** `moy_map_marker`. **FX:** `FX-MAP-PINS`, **REUSE** `FX-ZONE-BREAKS` (ambient loops). |

---

## 3. Comedy Timing Notes

Every joke in a wordless cartoon lives in its **rhythm and contrast**, not in
extra frames. Preserve these exact timings when cutting the animatic:

### 1. The Holds (why stillness creates the laugh)
- **Shot 01 (`0.0–0.40 s` peace & `3.9–5.5 s` arrival beat):** Hold `0.4 s` of
  serene morning light across all five spaced zones before bright-red Zip
  erupts inside Maze Meadow, so the eye absorbs the island geography first and
  then naturally tracks Zip's rising sneaker-smoke ribbon through Brick Valley,
  over the bridge, and up to Moy; the `1.6 s` arrival bounce beside smiling Moy
  lands the entrance cleanly before cutting closer to the terrace in Shot 02.
- **Shot 03 (`9.75–10.45 s`, `0.7 s` stall on the loading bar):** Freeze the
  hollow progress bar completely dead right in front of Moy's big face. Every
  adult instantly recognizes a stuck loader; holding `0.7 s` turns the tiny
  coughed pixel (`10.58 s`) — and Moy's giant eyes tracking it all the way down
  — into an unexpected physical sneeze without dragging past the 10-second hook.
- **Shot 08 (`22.00–22.25 s`, `0.25 s` empty road beat):** After Zip streaks
  right off-frame (`21.75–22.00 s`), leave the intact brick road completely
  empty and still for three frames so the child asks *"where's Zip?"* right
  before Zip skids back in from the wrong side (`22.25–22.50 s`).
- **Shot 11 (`31.70–33.40 s`, `1.7 s` total blackout silence through Boom's
  visual bellow):** Cutting Foley Theatre's lively marquee chase to total dead
  silence — and keeping **complete audio silence** right through Boom's puffed
  cheeks, wide mouth, shockwaves, and `4 px` screen shake — obeys the zone's
  own rule ("the theatre goes silent") and turns Boom's roar into a stronger
  visual joke, broken only by the cloud's tiny pillowy *PLOP!* (`33.40 s`).
- **Shot 12 (`35.65–37.30 s`, `1.65 s` extended bad-guy stare & smirk on Grim):**
  Continuing the hushed contrast after Boom's silent roar and lone *plop*,
  holding longer on Grim in front of the lighter grey hedge —
  a cold stare narrowing his yellow eyes (`35.65–36.70 s`) under a
  sinister semitone bassoon drop, then a lingering smirk and slow nod
  (`36.70–37.30 s`) with the dry *"hmmph"* — lets a child read Grim as the
  opening's bad guy before the bunny's ears poke up through Grim's hat as it
  walks off into the arch (`37.56 s`).
- **Shot 14 (`45.15–48.75 s`, five socket ghosts + body shrug):** Flashing a
  coloured gem ghost on each pitched metallic *tink* (R, B, Y, G, K), one hop
  every `0.45 s` so each tap and its ghost reads on its own, then a beat
  before the wrench slides off Cog's back and Cog shrugs with its whole body
  tells a four-year-old *"I can fix it, but not without the five coloured
  gems"* with zero text.
- **Shot 15 (`48.75–51.05 s`, long crown look, then the sole `0.5 s` direct
  eye-contact hold):** A `1.6 s` look up at the empty crown with Cog beside
  the bench gives Moy's decision room to form, so the half-second of pure
  camera eye contact *before* the *"Moy → 5 gems"* bubble pops feels earned
  and unhurried. Cog staying is the point of the exit: Moy is the one who
  goes, and the shot ends on Cog alone under the empty crown.

### 2. The Build in Zip's Mashing (Shots 04–05, Inside the Screen)
Framed from inside the machine behind the hollow loading bar, build through an
unmistakable **rule-of-three acceleration** where big facial comedy drives every
step:
1. **Impatient bounce primer (Shot 04, `12.75–13.75 s`):** Zip stands on Moy's
   left (seen from inside) bouncing on double-speed sneaker taps (`2 Hz → 4 Hz → 6 Hz`: *tap…
   tap… tap-tap-tap!*), escalating from flat squint to furrowed brows, gritted
   teeth, sweatband steam, and a wild eye twitch right beside serene beaming Moy.
2. **Test taps (Shot 05, `14.25–15.25 s`):** Two deliberate presses on the A
   button beside Zip, each the whole four-part press (rear back, strike,
   contact, release; *CLACK… CLACK*). Zip squints at the stuck bar between them
   — relatably reasonable, which makes what follows funnier.
3. **Warning stage (Shot 05, `15.25–16.17 s`):** Four brisk slams (`0.25 s`
   apart, the rear-back down to one frame: *clack-clack-clack-clack!*) with
   gritted teeth. The machine answers with its comic warning — a wet metallic
   *burp!* (`15.83 s`), green bar wobble, and rising steam that pop Moy's giant
   eyes wide in alarm.
4. **Feral slams (Shot 05, `16.17–17.25 s`):** Rear and contact alternating at
   `6 Hz` (*TAKATAKATAKA!*), every contact still a held frame with the cap
   down, a `2 px` screen nudge, sparks off the cap and the bar flashing; red-hot
   inner bezel flicker, Zip's feral bug-eye mashing face, and Moy's giant
   terrified face flinching at every slam with a sliding sweatdrop. Hold the
   frenzy to the cut so the hard cut back outside hits like a wall.

### 3. The Beat Before the Burst (Shot 06, `17.25–18.50 s`, Cut Back Outside)
The most important **15 frames (`1.25 s`)** in the cold open:
- Hard cut back outside and drop music, rattle, steam roar, and shake to
  **total silence** on frame 1 of Shot 06 (`17.25 s`).
- Hold frozen for `0.5 s` (`17.25–17.75 s`): machine swollen wide, Moy frozen
  wide-eyed on the left half of the **bench**, and Zip on its right half
  directly to **Moy's right**, leaning toward A.
- At `17.75 s`, drop the fake-out: a mouse-sized *"...pffft"* squeak and a
  single loose bolt falling (*tink*, `17.95 s`).
- Hold `0.45 s` of genuine relief (`17.80–18.25 s`: Zip sags back upright, Moy
  exhales — *"oh, it's fine"*), let Zip rear back and lunge again (`18.25–18.42 s`), and
  **bonk A down at `18.42 s`** with one tiny dry *click* and a **1-frame overpressure bulge** (`18.42–18.50 s`) right
  before the flash (`18.50 s`), so the child sees that Zip's "just one more
  press" directly causes the burst.
- Stagger the burst (`18.50–20.75 s`) so the child's eye tracks each event in
  order: **five gems pop first** (`18.67–19.17 s`, clean against darkened sky,
  unobscured by smoke) → **Moy tumbles off the bench** onto the grass
  (`19.17–19.75 s`) → **bright-red Zip stares,
  gulps, and bolts right** (`19.75–20.75 s`).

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
| `BG-CRT-INSIDE` | Shots 03, 04, 05 | `384×240` (interior CRT housing + exterior terrace backdrop) | **New** (dark rounded interior CRT frame with corner mounting bolts & red-hot overload rim variant, looking out through the glass onto sunny Castle Hill terrace behind the hollow foreground loading bar; seen from inside, so left and right are mirrored: Shot 02's control deck at ×3 along the bottom with its A button at the left and its joystick at the right, the characters standing behind it; the whole view under the screen glass: scanlines, shaded corners, a glare streak, and Shot 03's switch-on). |
| `BG-CROWN-CU` | Shot 14 | crop of `BG-TERRACE-MED` at ×3 | **Reuse** (the terrace crown, a dark band under the stone dome with 5 hollow diamond sockets and the fifth's silver bezel, cropped under the power-out grade and upscaled ×3; no layer of its own). |
| `BG-VALLEY` | Shot 08 | `384×240` | **New** (Brick Valley gatehouse & road bed authored intact so `FX-ZONE-BREAKS` curls the bricks live; reusable for Brick Valley intro & ending). |
| `BG-COVE` | Shot 09 | `384×240` | **New** (Chord Cove rock outcrop & musical-staff bay strip supporting forward and reversed wave/note scroll; reusable for Chord Cove intro & ending). |
| `BG-PEAK` | Shot 10 | `384×240` | **New** (full-colour mountain + foreground paint puddle where the yellow gem lands as plughole, draining into high-contrast pale stone peak & dark slate puddle, cut to ×2 for the reaction; reusable for Paint Peak intro & ending). |
| `BG-THEATRE` | Shot 11 | `384×240` | **New** (Foley Theatre exterior with lit→unlit marquee overlay & curtains; reusable for Foley Theatre intro & ending). |
| `BG-MEADOW` | Shot 12 | `384×240` | **New** (Maze Meadow obsidian arch far-right, lighter cool-grey notched hedge wall centre-right behind Grim, dark turf lawn & 5 shiftable light-stone path tiles; reusable for Maze Meadow intro & ending). |
| `BG-ISLAND-MAP` | Shot 16 (hub) | `384×240` | **New** (centred 5-zone hub map matching §1 canonical island geography and reusing landmark motifs and `MOY64` ramps from `BG-ISLAND-WIDE`). |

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
| **Moy** | `moy_bench_climb` | 02 | `close` | `happy`, `walk`, `hop`; the cloth is the detached `cloth` row, sliding and heaped |
| **Moy** | `moy_tap_a` | 02 | `close` | `press` (rear back, strike, its `contact` frames on A, rebound, beam), `look_up` |
| **Moy** | `moy_inside_wait` | 03, 04 | `close` ×3 | `idle`, `happy`, `blink`, `lean_right`, `surprised`, `track`, `worried` |
| **Moy** | `moy_inside_worry` | 05 | `close` ×3 | `idle`, `blink`, `surprised`, `worried` |
| **Moy** | `moy_freeze_tumble` | 06, 07 | `close` | `worried`, `blink`, `surprised`, `tumble`, `dazed_sit` |
| **Moy** | `moy_alone_droop` | 13 | `close`, ×2 in the cut | `droop_breathe`, `sit_watch` (sees the roll, lifts as it passes, follows it, looks at the plan) |
| **Moy** | `moy_crown_look_shrug` | 15 | `close` | `look_up`, `eye_contact`, `sad`, `determined_nod`; the bubble's face is `idle` at ×1 |
| **Moy** | `moy_step_off` | 15 | `close` | `walk`, `hop` along arcs, `eye_contact` for the glance back |
| **Moy** | `moy_map_marker` | 16 | `far` | `hop` |
| **Zip** | `zip_island_route` | 01, 02 | `wide`, then `close` | `run` across the island; `run`, `skid`, `hyped` on the terrace; `idle`, `hop`, `surprised`, `lean_right` fidgeting in 02 |
| **Zip** | `zip_inside_impatient` | 04 | `close` ×3 | `run`, `skid`, `impatient` (`2→4→6 Hz`), `lock_on` |
| **Zip** | `zip_inside_mash` | 05 | `close` ×3 | `press` (taps and brisk slams), `feral_press` (feral slams); a press's contact frame carries a `contact` (where the cap's top meets its front corner) |
| **Zip** | `zip_freeze_bolt` | 06 | `close` | `lean_right`, `blink`, `press` (the tap on A at `18.42 s`), `hop`, `guilty`, `lean_left` |
| **Zip** | `zip_streak` | 06, 08 | `close` | `run` |
| **Zip** | `zip_skid` | 08 | `close` | `skid` |
| **Zip** | `zip_guilty_stare` | 08 | `close` | `look_up`, `surprised`, `guilty` |
| **Chill** | `chill_unbothered` | 09 | `close` | `foot_tap`, `glint`, `cool_nod`, `lounge` |
| **Doodle** | `doodle_grey_fury` | 10 | `close`, ×2 in the cut | `paint_dab`, `look_up`, `surprised`, `worried`; `grey_idle`, `grey_gasp`, `grey_glare`, `grey_spin` |
| **Boom** | `boom_bellow` | 11 | `close` | `walk`, `inhale`, `bellow`, `look_up`, `blink`, `look_up_hush` |
| **Grim** | `grim_approve_exit` | 12 | `close` | `walk`, `stare`, `glare`, `smirk`, `turn_away` |
| **Grim** | `grim_bunny_peek` | 12 | `close` | `away_ears`: walking into the arch seen from behind, the plush bunny's ears rising up through the hat's crown |
| **Cog** | `cog_march_blueprint` | 13 | `close`, ×2 in the cut | `march`, `bump` (the bump that sends the roll off), `happy` |
| **Cog** | `cog_crown_freeze` | 13 | `close` | `look_up`, `freeze` |
| **Cog** | `cog_wrench_slump_cu` | 14 | `close` ×3 | `hop`, `tap_back` (its airborne frame's `prop_tip` on each rim), the detached `wrench`, `watch_fall`, `shrug_bare` |
| **Cog** | `cog_stays` | 15 | `close` | `bare_look_up`, `bare_watch`, `go_on` |

### Effects & Props (14 sets)

| Effect ID | Shots | Contents & Rough Frames | Status & Reference |
|---|---|---|---|
| `FX-AMBIENT-ISLAND` | 01, 02 | Birds (`2 fr`), clouds, grass tufts (`2 fr`), water shimmer cycle, god rays, crown gem cycle | **Exists** in `docs/design/moy_island_look/layers/props_sheet.png` and `docs/design/moy_island_look/build_assets.py`. |
| `FX-SNEAKER-SMOKE` | 01, 04, 06, 08 | Multi-size white/grey skid puffs, route trail wisps & speed lines (`4` sprites) | **Partially exists** in `docs/design/moy_island_look/layers/props_sheet.png` (3 smoke sizes + speed lines for Shot 01). |
| `FX-SPARKLE-GLINT` | 02 | 4-point glass shine star (`4 fr`) | **New.** |
| `FX-LOAD-BAR` | 03, 04, 05 | Mirrored mini Moy silhouette (`16×16`, ref `docs/design/moy_island_characters/pixel_sprites.png`), hollow foreground cyan loading bar filling right-to-left, falling coughed pixel, glitch scanline (`2 fr`), burp green wobble & Stage 3 static bursts | **Partially exists** (mini Moy icon exists; hollow foreground bar & glitch sprites new). |
| `FX-OVERLOAD` | 05, 06 | Rising steam puffs (`4 fr`), A-button sparks (`3 fr`), red-hot inner bezel & pipe halo, rattling corner bolts (`2 fr`), tumbling loose bolt (`3 fr`) | **New.** |
| `FX-BURST-POP` | 06 | 2-frame index-`7` flash, comic soot/sparkle cloud (`6 fr`), 5 spinning diamond gems (`3 fr`), tiny soot smudge | **New.** |
| `FX-GEM-TRAILS` | 07–12 | 5 wide bay fanning comet arcs in §1 canonical R-B-Y-G-K order (`MOY64` indices `8`, `12`, `10`, `11`, `55`/`6`) aimed at §1 zone positions + medium-scale incoming streaks, impact cores & rings (`4 fr`) + Meadow gleaming silver-bezel 4-point star glint (`4 fr`) | **New.** |
| `FX-ZONE-BREAKS` | 08–12, 16 | Valley live flat→spaghetti brick curl ripple (`6 fr`); Cove tide pull-out baring sand + forwards→backwards staff & 2× surprised fish flip (`5 fr`); Peak converging paint ribbons & whirlpool vortex swirling colour off mountain & Doodle into the yellow gem plughole (`6 fr`); Theatre marquee bulbs off-sweep & collapsing rooftop rings (`4 fr`); Meadow 5 light-stone path tiles clack-sliding into a broken zigzag (`4 fr`) + patrolling→spinning guard-bot (`12×12`, `4 fr`) with orbiting dizzy stars; ambient broken loops for Shot 16 | **New.** |
| `FX-GREY-SPLAT` | 10 | Grey paint blob leaving the brush tip and growing toward the lens (`2 fr` at 12 fps), then the camera-corner splat sticking & sliding down (`6 fr`) | **New.** |
| `FX-SHOCKWAVE-CLOUD` | 11 | Concentric sound-wave rings (`4 fr`) + the cloud: dozing, jolted by the outermost ring, flung up and squash-plopped (dozing, startled and plopped frames) | **New.** |
| `FX-BLUEPRINT-ROLL` | 13 | One blueprint sheet: the roll (a paper cylinder lying across the sheet, its near end a turning spiral) shrinking as it travels and lays the sheet behind it, the grid and plan revealed as they are laid, the last curl flipping over, the end's bounce and curled corner; the plan is the Game Machine drawn with five coloured gems | **New.** |
| `FX-EMPTY-SOCKETS` | 14 | Drifting socket dust motes (`3 fr`), hollow bezel glint (`2 fr`), and 2-frame coloured gem ghosts (R, B, Y, G, K) fading back to hollow on each wrench tap | **New.** |
| `FX-MOY-BUBBLE` | 15 | Pop-in rounded pixel speech bubble (`4 fr`) leading with tiny Moy face → arrow → 5 coloured gem dots (R-B-Y-G-K; zero text) | **New.** |
| `FX-MAP-PINS` | 16 | 5 blinking gem beacons (`4 fr`), Maze Meadow pulse ring (`6 fr`), hopping Moy marker (the library's `far` Moy `hop` row) | **New** beacons & pulse ring. |

### Sounds (all **New** — zero spoken words)

| Group | Cue IDs & Descriptions | Shots |
|---|---|---|
| **Ambient** | `SFX-SURF` (soft morning sea wash), `SFX-BIRDS` (morning chirps + confused single chirp) | 01, 02 |
| **Terrace** | `SFX-SQUEAK` (2× glass polish squeaks), `SFX-GLINT` (sparkle chime), `SFX-BENCH` (single wood hop), `SFX-STEPS` (light terrace walk & castle-step hops) | 02, 15 |
| **Game Machine** | `SFX-BTN-CLICK` (crisp arcade A press, pitch-escalating variants + Shot 06 final dry click at `18.42 s`), `SFX-BOOT-SAG` (cheerful *ba-ding* drooping to sluggish hum), `SFX-DRIVE-CHUG` (slow load chug), `SFX-PIXEL-COUGH` (dry *khh-bep* + tiny *bloop* drop), `SFX-BURP` (wet brass burp), `SFX-STEAM-WHISTLE` (rising kettle whine + bolt rattle), `SFX-PFFFT-TINK` (tiny steam squeak + loose bolt drop), `SFX-BURST` (*KA-BOING-PFFWOOOSH* + 5 L→R zone-timbre cork pops), `SFX-WRENCH-TINK` (5× hollow socket taps L→R pitched to Shot 06's cork pops + gentle wrench drop) | 02–06, 14 |
| **Zone Breaks & Gags** | `SFX-ZOOOM` (progressively closer island-route doppler across Maze Meadow, Brick Valley & bridge + exit + Valley overshoot), `SFX-SKID` (terrace arrival & rubber *SKRRRT!*), `SFX-GEM-WHISTLE` (bay split fan + 5 incoming zone whistles), `SFX-BOING-BRICK` (springy brick curl), `SFX-REV-CHORD` (splash + vinyl scratch → receding tide slosh + backwards wave + fish bloop), `SFX-DRAIN` (wet paint-puddle *PLOP!* + swirling plughole *glug-glug-slurp!*), `SFX-POWER-DOWN` (*bwooop* into `1.7 s` total silence), `SFX-SHUFFLE` (dry stone *tink* + sliding-tile puzzle *clack-clack!*), `SFX-SPLAT-SQUEAK` (brush swish, wet splat, rubbery slide), `SFX-CLOUD-PLOP` (lone soft roof *plop* breaking Boom's silent bellow), `SFX-BLUEPRINT` (soft paper bump, a *FWIP-rrrrroll!* easing out with the roll, the last curl's *flap*), `SFX-BUBBLE-POP` (warm UI pop), `SFX-BEACON-PING` (5 pitched map pings in crown order R-B-Y-G-K + Maze pulse chime) | 01, 04, 06–16 |
| **Non-verbal Vocalisations** | `VOX-ZIP-CHIRP` (curious *"Ooh?"*), `VOX-ZIP-EEP` (panicked *"Eep!"* + guilty squeak), `VOX-DOODLE-GASP` (scandalised gasp), `VOX-GRIM-GRUNT` (dry *"hmmph"*), `VOX-COG-SIGH` (resigned *"can't"* sigh), `VOX-MOY-HUM` (determined *"mm-hm!"*) | 04, 06, 08, 10, 12, 14–15 |

### Music Cues (all **New**)

| Cue ID | Shots | Time | Musical Shape |
|---|---|---|---|
| `M1: Sunrise Theme` | 01–02 | `0.0–9.0 s` | Warm major marimba/kalimba & flute sunrise motif; swells briskly under Zip's island route, bounces under Moy's polish, sags flat on sluggish boot. |
| `M2: Slow Load` | 03–04 | `9.0–14.25 s` | Dry ticking pizzicato that freezes dead during the `0.7 s` loading-bar stall, then adds a tight nervous rimshot synced to Zip's accelerating foot-tap. |
| `M3: Overload Build` | 05 | `14.25–17.25 s` | Rising chromatic xylophone & synth flutter climbing in speed and pitch — **hard cutoff to total silence** at `17.25 s` (Shot 06 is intentionally tacet so the `1.25 s` fake-out hold, dry A click, and five pitched cork-pops carry the rhythm). |
| `M4: Five Trails` | 07 | `20.75–21.75 s` | Five fanned, pitched arching gem whistles (R-B-Y-G-K) sweeping across the bay into the first zone arrival. |
| `M5: Five Breaks & Guardians` | 08–12 | `21.75–38.00 s` | Five cause-and-effect zone beds — each opens on intact ambient (with a quiet `0.25 s` empty-road beat in 08), snaps on gem impact + zone-break stinger, and rides its guardian micro-leitmotif (snare flutter, backwards bass, angry oboe trill, blackout vacuum silence broken only by cloud *plop!*, low Grim bassoon + ominous semitone drop under the extended bad-guy hold). |
| `M6: Hero Resolve & Map` | 13–16 | `38.75–56.50 s+` | Quiet lonely `0.75 s` opening on Moy alone (`38.00–38.75 s`), quirky march for Cog (`38.67–41.42 s`, then silent while the roll runs on, back from `43.25 s` to the freeze at `44.25 s`), five pitched wrench taps + deflated slide (`45.15–48.10 s`), warm brave bell-and-lead motif entering as Moy turns to the lens (`50.05 s`), blooming into the looping island hub-map theme (`53.75 s+`). |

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
    castle hill the machine stands on; then Zip enters the terrace along the
    path at full cold-open size beside Moy. Exactly two sizes (16 px far, 32 px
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
    2026-12-05: "unrolling forever"); the film runs `56.50 s` (`678 frames`).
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
