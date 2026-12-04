# Moy Island cold open: refinement brief for the art pass (2026-12-04)

Reviewer's brief for the art agent. Inputs: the owner's notes on Shots 01-13
(2026-12-04, plus the correction to note 1), the story, the script's shot table and
Decisions, the animatic, the look README, the character sheets, and every built
`screenshot_shot*_desk/tdeck.png` and layer sheet in
`docs/design/moy_island_look/layers/`. Pixel positions are in desk screenshot
pixels (1020x600, so divide by 3 for native) unless marked "native".

## 0. The owner's notes, as rules

| # | Rule | What it means in pixels |
|---|---|---|
| 1 | **Moys have no arms.** (Correction, 2026-12-04: Moy does *not* jump onto the button.) A Moy presses something with its **body**: a small hop or lean that bumps the button with its side or front, a **body tap**. | No stub, nub, stick, paw, fist, palm or hand on any Moy in any frame. Every Moy in this film is a Moy (Moy, Zip, Chill, Doodle, Boom, Grim, Cog: `moy_island_characters/README.md` "Each is a Moy: same body, same notch"). Props attach to the body the way the model sheet attaches them (`part-back-prop`: Doodle's brush, Cog's wrench, Grim's bunny). Expressions come from eyes, brows, mouth, squash/stretch, tilt, hop and the notch. |
| 2 | **Close-ups use the same design, only bigger.** | A Shot 03-05 face is the terrace sprite, nearest-neighbour upscaled by a whole number, with nothing added. Not a new tall-pillar bust. |
| 3 | **Colour: between the original strong colours and the current mute.** | See §3. |
| 4 | **Shot 02's body tap starts the loading; Shot 03's bar follows from it.** | The loading UI appears on the CRT in Shot 02 at the tap. Shot 03 opens on that same UI, empty, and the first chunk lights on the cut. |
| 5 | **The checkered cloth is gone after Shot 02.** | No cloth in Shots 03-16: not on a shoulder, not in the tumble, not on the grass, not in the shake. |
| 6 | **Zones 08-12 must match Shot 01's richness.** | See §2's zone entries and §4. |
| 7 | **Shot 14: Cog taps the sockets with a wrench.** | A wrench that reads as a wrench, Cog's own wrench from its model sheet, held without arms (see Shot 14). |

### Arm/hand inventory (everything found; each must go)

| Sheet / shot | Character | What is there now |
|---|---|---|
| `moy_sheet.png` (Shot 01, reused in 07) | Moy | a lavender/grey paw nub on Moy's left side holding the cloth against the cabinet (visible zoomed at about desk 255-290, 430-470); frame 3 lifts the cloth on it |
| `s02_moy_sheet.png` frame 8 (Shot 02 tap) | Moy | a straight lavender stick arm out of Moy's right side to the A button (T-Deck at about x=135,y=150) |
| `s05_moy_worry.png` frames 3-4 (Shot 05) | Moy | two round "hands by the cheeks" with motion ticks, both sides of the face (desk at about 205,335 and 355,335) |
| `s15_moy_hero.png` frame 5 and the shrug frames (Shot 15) | Moy | a lavender stub to the right of the body (desk at about 630,455) |
| `s06_chars.png` Zip frames 1 and 3 (Shot 06 hover/click) | Zip | a raised red stick arm with a pink paw over A (T-Deck at about 140,160) |
| `s06_chars.png` Zip frames 4-5 and `s08_zip_valley.png` all frames | Zip | side nubs on both flanks that read as stubby arms and fists |
| `s05_zip_mash.png` / Shot 05 | Zip | the "short pumping fist" and 12 Hz fist smear on the A button at the bottom lip (desk 640-760, 430-540) |
| `s10_doodle.png` grey frame 4 (Shot 10 swipe) | Doodle | the brush on a long straight rod out of the body, reading as an arm swinging it |
| `s13_cog_moy.png` frame 5 (Shot 13 blueprint flick) | Cog | the wrench thrust forward off the body like it is in a hand |
| `s14_cog_cu.png` frame 4 (Shot 14 shrug) | Cog | two orange palms-up cupped hands on both sides of the body (T-Deck clearly) |
| `s14` wrench | Cog | a long silver pole that comes down from the top of the frame, held by nothing |

The script and story also write arms into the action ("short arm", "fist",
"hands by cheeks", "palms up", "slings over a shoulder", "taps A"). Draw the
no-arms version given per shot below; the doc wording is listed in §5 for the
main session.

## 1. How a Moy does things without arms (use these and nothing else)

- **Press (body tap):** anticipation squash (1 frame, body 1 px lower and 1 px
  wider), a small hop or lean toward the button, contact with the **side or
  front of the body** (the button dips 1-2 px, its top flattens, a 2-frame glow
  ring), recoil back to standing. Moy's tap is one polite bump. Zip's mash is
  the same bump repeated: Zip bounces in place on the bench and bumps A with its
  right side, faster and faster.
- **Polish:** the cloth is pressed between Moy's side and the cabinet; Moy
  shimmies its body up and down (1-2 px bob) so the cloth rubs. Squeak.
- **Shrug:** the whole body rises 2 px and drops 3 px (squash), brows up, mouth
  flat or wavy, eyes slide sideways. No hands.
- **Worry/terror:** eyes huge, brows steep, mouth trembling, body shivers 1 px
  left/right, sweatdrop, the body shrinks (squash) and leans away.
- **Carry/use a prop:** the prop sits where the model sheet puts it
  (`part-back-prop`). It moves when the body tilts, hops or spins. Cog's wrench
  is mounted on its back top-right; Doodle's brush on its back top-right.
- **Nudge something:** a foot nudge (the feet are on every model) or a body bump.

## 2. Shot by shot

### Shot 01: sunrise wide, Zip's route (0.0-5.5 s)

- **Communicates:** a happy, peaceful island; little Moy is looking after the
  big game machine; a fast red friend zooms in.
- **On screen (both framings):** the wide as built (Castle Hill left, compact
  machine with centred stool, five zones in §1 geography, sun over the
  channel). Moy right of the machine polishing; tiny 8x8 Zip on the route, then
  full-size Zip skidding in on the terrace path.
- **Wrong now:**
  - Moy's paw nub holding the cloth (§0 inventory). Redraw the polish as the
    body shimmy: cloth trapped between Moy's left side and the cabinet flank,
    cloth top edge 1-2 px above Moy's top shine, Moy bobbing.
  - The CRT plays live *Moy's Jump* (coins, flag, Moy). The story says the
    machine is slow to start and Moy presses A *to play*; a game already
    running contradicts Shots 02-03. Show the dark glass with a sunrise
    reflection, as in Shot 02 (or a dim standby glow), so Shot 02's wake is the
    first time the screen lights. (The live CRT is a README feature; keep the
    code, switch it off for this shot. Flag it if the owner wants it back.)
  - Colour: this shot is the reference for richness but carries the over-mute
    (§3). Re-grade, do not repaint.
- **Continuity out:** Moy polishing on the right of the machine with the cloth;
  Zip beside Moy. Zip stays in Shot 02, waiting on the grass right of the
  machine; Shot 03's glass does not see it, and Shot 04 has it rush over to
  look.

### Shot 02: terrace medium, polish, body tap, boot (5.5-9.0 s)

- **Communicates:** Moy finishes polishing, then presses the button to start a
  game, and the machine starts (slowly).
- **On screen:** machine left-of-centre with five gems R-B-Y-G-K, deck with
  joystick left and A right-of-centre; centred wooden bench in front; Moy on
  the right flank; bay, Paint Peak and steps right.
- **Wrong now:**
  - Moy's stick arm on the tap (frame 8); the shoulder sling of the cloth
    (no arms to sling it).
  - **Geometry:** Moy cannot reach A. Deck top is at about native y=120, the
    stool top about y=146, Moy is about 22 px tall, so standing on the stool
    Moy's top only just reaches the deck lip. In the T-Deck frame Moy floats in
    front of the deck with a gap under the feet. Fix by making the stool a
    **wooden bench wide enough for two Moys** (about 50 px wide native, its
    seat about 7 px below the deck's front lip so a Moy on it plainly stands
    on the seat, not on the deck), so that a Moy standing on the bench has the
    A button **beside its upper body on its right** and reaches it with a
    sideways lean. The same bench serves Shot 06, where Zip stands on it to Moy's
    right. Keep it centred in front of the machine (Decision 10).
  - The cloth: per note 5, Moy leaves it here. Staging that needs no new beat:
    Moy steps back from the flank to admire the glint and the cloth, no longer
    pinned, **slides down the cabinet and drops in a heap on the grass** by the
    machine's right foot. Moy, beaming at the glint, does not notice and walks
    to the bench. This also makes it gone from 03-16 without explanation.
  - The CRT is pure black at the tap. On the body tap the button dips and glows,
    then on the boot *ba-ding* the CRT wakes **showing the exact loading UI of
    Shot 03, seen from outside**: the mini-Moy boot icon and the empty hollow
    cyan bar, at the same relative positions on the glass. A
    2-3 frame cyan pulse running from the A button up the deck seam to the
    screen frame makes "button caused this" readable for a 4-year-old.
- **Action (no arms):** shimmy-polish (3.5-4.55) / step back, glint, cloth
  slides off and drops (4.55-4.98) / walk left (4.98-5.52) / hop onto the bench
  (5.52-5.92) / look up at the screen, lean right and **body-tap A with the
  right side** (6.15) / button glow, pulse, CRT wakes with the empty bar (6.30).
- **Continuity out:** Moy on the bench, leaning back to centre, eyes on the
  screen; bar empty and blinking; no cloth on Moy.

### Shot 03: inside the machine, slow load (9.0-11.75 s)

- **Communicates:** the game is loading very slowly; Moy waits patiently and
  happily.
- **On screen:** the inner CRT bezel frame; through the glass the terrace and
  sky behind Moy; the loading bar and boot icon floating in front of Moy's
  face. Looking out from inside swaps the sides (owner, 2026-12-04): A
  lower-left, the deck's joystick (ball and stick, as in Shot 02) lower-right
  in a housing like the button's, sprites flipped, the bar inset to leave the
  joystick room and growing from its right end. Moy right of centre with room for Zip on the left in 04.
- **Wrong now:**
  - **Moy is a different design** (`s03_moy_bust.png`): a tall flat pillar
    (about 88x140 native), no black outline, no feet, a band taking the bottom
    third, eyes high, no shine shading, no notch silhouette from the model.
    Replace it with the terrace Moy (`s02_moy_sheet` frames, body about 20x22
    native) **nearest-neighbour x4** (about 80x88 native), framed from about
    the band up or whole. Faces (beam, blink, squint, eyes-pop, patient smile)
    are drawn as new frames **on the terrace sprite's grid** and then
    upscaled, so the same expression exists at both sizes.
  - Cloth on Moy's shoulder: remove (note 5).
  - The bar is already about 40 % full at 1.88 s and starts part-filled. Per
    note 4 the shot opens on the **empty** bar of Shot 02's last frame and the
    first chunk lights on the cut, then a second; then the stall, the shudder
    and the coughed pixel.
  - Show the top of the glowing A button at the bottom-left lip in 03 too
    (as 05 does), fading from the tap's glow, so the three inside shots share
    one geography and the cause is still on screen.
- **Continuity:** in, Moy's last pose of 02 (just after the body tap); out,
  Moy beaming, bar stalled at 2 chunks, room on the left.

### Shot 04: inside, Zip arrives impatient (11.75-14.25 s)

- **Communicates:** Zip wants to play too and can't stand waiting.
- **On screen:** as 03; Zip enters from the left in smoke and crowds in on
  Moy's left (its right on the terrace).
- **Wrong now:**
  - **Zip is a different design** (`s04_zip_bust.png`): a tall pillar with a
    separate red block "cap" above the sweatband, no outline, no sneakers, no
    notch. Replace with the terrace Zip (`zip_sheet.png` full-size frames,
    about 24x22 native) **x4**, same notch, outline, sweatband across the body
    with two tails, red-white sneakers. Expressions (squint, side-eye, V-brows,
    gritted teeth, steam, eye twitch) drawn on the terrace grid, then upscaled.
  - Moy as in 03 (x4, no cloth).
  - Zip's bounce (2→4→6 Hz) must read as the whole body hopping on the bench,
    feet visible or the bottom edge moving, which also sets up 05's body mash.
- **Continuity out:** Zip's eyes snap down to the A button at the lip.

### Shot 05: inside, mash and overload (14.25-17.25 s)

- **Communicates:** Zip bashes the button over and over, the machine starts to
  break, and Moy is scared.
- **On screen:** tighter: both faces bigger (Moy and Zip **x5** of the terrace
  sprite, about 100x110 and 120x110 native, which fits the 310 px safe box
  side by side), the bar glitching, the A button at the bottom-left lip, the
  bezel rim going red-hot, steam, sparks.
- **Wrong now:**
  - Pillar busts (`s05_moy_worry.png`, `s05_zip_mash.png`): replace as above.
  - Moy's two cheek hands (frames 3-4): replace with the no-arms terror (body
    shiver, shrink, huge darting eyes, wavy mouth, sweatdrop).
  - Zip's pumping fist and fist smear: replace with **Zip's body bumping A**:
    the button sits at the bottom-left lip, beside Zip's lower body on its left;
    Zip lurches down-left so the outlined lower-left corner of its body
    knocks the cap's top-right edge and the cap dips, the sneakers staying off
    the cap; at 12 Hz the lurch repeats with speed ticks while the face stays
    sharp. Stage 3's face is feral, not happy: one crazed bug-eye and one slit
    under a brow slammed down, gritted or yelling bared teeth, no tongue.
  - The button carries an "A" letter (desk about 690,530). The film is
    wordless and the button has no letter elsewhere; remove it.
  - Cloth on Moy: remove.
- **Continuity out:** Shot 06's freeze: Moy on the bench left, Zip on the bench
  right, A under Zip's side.

### Shot 06: outside, the beat and the burst (17.25-20.75 s)

- **Communicates:** a held breath, then one more little bump, and the machine
  bursts and throws its five gems away.
- **On screen:** terrace framed higher (crown and launch sky inside the safe
  box in both framings); Moy and Zip **on the two-seat bench**, A at Zip's
  side; machine bulging.
- **Wrong now:**
  - Zip's raised stick arm and paw (frames 1, 3) and side nubs (4-5). Replace
    with the **body tap**: freeze with Zip leaning toward A; relief, Zip
    sags back; then Zip leans in again and bumps A with its right side at
    16.42 (one dry click). The fake-out reads from the lean alone.
  - `s06_chars` Zip is a different body (rounded, no notch, bigger). Use the
    `zip_sheet.png` terrace Zip and pose it.
  - In the desk frame Moy tumbles at deck height in front of A, which only
    works because the stool is too low; with the new bench Moy tumbles off the
    bench onto the grass.
  - The cloth flies and lands (note 5): remove both. Shot 13's sad beat no
    longer needs it.
  - The CRT shows the loading UI in the T-Deck freeze but is blank in the desk
    burst frame; show the stalled bar in the freeze in both framings, then the
    screen dies on the flash.
- **Continuity out:** Moy sitting on the grass in front of the bench, dazed;
  Zip gone right; the five sockets empty.

### Shot 07: five gem trails over the bay (20.75-21.75 s)

- **Communicates:** the five gems fly away to five different places.
- **On screen:** Shot 01's wide under the power-out grade; five trails fanning
  from the crown toward each zone's §1 position.
- **Wrong now:**
  - Moy stands smiling right of the machine holding the cloth (Shot 01's
    `moy_sheet` frame reused). Moy must sit dazed on the grass in front of the
    bench, in Shot 06's last pose, small, no cloth, looking up at the trails.
  - At the cut the trails must point unmistakably at five places. Now the
    green trail heads into Maze Meadow (desk about 700,320) though green belongs
    to Foley Theatre at the far right (about 900,450), and red and blue both end
    over the cove. Re-aim: red down to the gatehouse/bridge, blue into the
    cove, yellow up to the Paint Peak summit, green far right to the theatre,
    black/silver into the maze. Thicker comet heads (3-4 px) with a 2 px tapered
    tail rather than spaced dots, so they read at 1x.
- **Continuity out:** each zone shot opens with its gem arriving from the
  upper left, matching these arcs.

### Shots 08-12: the zones (shared requirements)

Each zone shot is **Shot 01's place, seen close**. The zone's landmarks in Shot
01 (`04_far_island.png`, `05_near_island.png`) define what must be there. The
built shots now are a flat colour band per depth (sky / one hill band / one
ground band), ruled straight shapes, camouflage-blob ground textures, and props
floating in empty space. Every zone needs:

1. **Five depth planes like Shot 01:** sky (with the power-out clouds), a far
   plane that shows **a neighbouring zone or Castle Hill from Shot 01's
   geography** (so the island reads as one place), a mid plane of the zone's
   own landscape, the action plane, and a foreground framing element (grass
   tufts, a kerb, a rock, a hedge corner) at the bottom or a corner edge.
2. **Shot 01's tree, grass, stone and water stamps** reused at the closer
   scale, with Shot 01's light direction (sun from the upper left/centre) and
   its baked light maps, so shading is the same family.
3. **Ground as material,** not camouflage blobs: grass with tufts and flower
   dots, brick courses with mortar, sand with ripples, stone with cracks.
4. **The guardian at the terrace character scale** (about 22-26 px tall native,
   same sheet as their model), standing on something, with a contact shadow.
5. **The break happening to the set itself** (the road, the water, the paint,
   the lights, the tiles), with one clear motion a child can follow.
6. **The zone's identity hue kept in the dim grade** (§3): terracotta valley,
   turquoise cove, rainbow peak, emerald theatre, green-hedge meadow.

### Shot 08: Brick Valley (21.75-24.75 s)

- **Communicates:** Zip zooms past, comes back, and the road curls up like
  spaghetti; Zip knows this is Zip's fault.
- **On screen (both framings):** gatehouse left with the road running out of
  its arch toward the right; road across the frame; Zip skids in on the right
  shoulder; red gem lodges in a coil left of centre.
- **Wrong now:** the gatehouse is grey crenellated stone with a flag; Shot 01's
  is **terracotta brick with a dark slate pyramid roof and an open arch**.
  Brick ledges and coins float in the sky (Shot 01 puts the stepped brick
  terraces and coins **on land**). The road is a thin brick strip; the
  "spaghetti" is a sine wave of separate brick stubs that reads as a fence.
  Background is one hedge-blob band and one murky dither band. Foreground is
  flat blue-grey paving. Zip has side nubs (arms) and is not the terrace Zip.
- **Make it:** far: sky, Paint Peak small and far right, the **terracotta bridge
  arch and the channel** at the left edge behind the gatehouse with Castle Hill
  and the dark machine tiny on the far left horizon (where Zip came from).
  Mid: rolling meadow with Shot 01's round trees, the **stepped brick terraces
  climbing the hill with 5x5 gold coins sitting on the steps**. Action plane:
  the gatehouse (terracotta 4/36/56, slate roof, dark arch interior) and a wide
  brick road with a stone kerb, bricks in courses with mortar lines and a
  lit top edge, slightly larger toward the bottom. Foreground: grass verge and
  tufts along the bottom, one kerbstone corner.
- **Break:** the road **peels up as one continuous ribbon**: show the road's top
  face (bricks) and its darker underside as the ribbon lifts and rolls into 3-4
  springy coils that boing twice and settle, rippling left to right from the
  impact; the end of the road dangles out of the gatehouse arch. Dust puffs.
  The red gem glows inside the left coil.
- **Zip's joke:** overshoot, an empty road for 0.25 s, skid back with smoke;
  then the guilty stare: eyes slide to the coils and back, a sweatdrop slides,
  one foot shuffles. No arms.
- **Continuity:** Zip enters from the right (Shot 06 bolted right). Out: hard
  cut to the cove.

### Shot 09: Chord Cove (24.75-27.25 s)

- **Communicates:** the sea's music goes backwards, the tide goes out and a
  fish swims backwards; Chill doesn't care.
- **On screen:** Chill's rock centre-left on the beach, turquoise water with
  musical staff waves to the right and behind, a fish in the water, the blue
  gem splashing in bottom-right.
- **Wrong now:** the water is a flat wall of straight ruled staff lines across
  the whole width with the fish pasted on it; headlands are two flat dark bars;
  the rock is a grey blob with wavy stripes (reads as a tyre); sand is a flat
  stipple; Chill stands upright on top rather than lounging. Shot 01's cove is a
  **sandy crescent with turquoise water and S-curved staves clipped to the
  water, bold 2 px notes**.
- **Make it:** far: horizon sea, the cove's headlands as Shot 01's green
  cliffs with **Maze Meadow's hedges and trees on top right** (the meadow is
  just north). Mid: turquoise water in perspective, the five staff lines
  **curving with the wave crests** and foam lines, notes riding the lines.
  Action plane: the crescent beach curving round, a band of darker wet sand
  and a foam edge; Chill's rock as warm sandstone (Shot 01's cove rock family)
  with a tide pool, a strand of seaweed and a shell. Foreground: dune grass
  tufts in a bottom corner. Chill **lounges**, body tilted back against the
  rock top, one foot over the edge tapping. The fish swims **in** the water,
  half in a wave, not over it.
- **Break:** the water line **slides away up the screen toward the horizon**,
  uncovering bands of rippled wet sand with a starfish and a shell; the staff
  lines slide right (backwards), and the **notes flip to mirror images**, a
  readable "backwards" for a child; the fish drifts tail-first with the
  surprised face. Chill doesn't look; one nod.
- **Continuity:** gem arrives from upper left. Out: cut to the peak.

### Shot 10: Paint Peak (27.25-30.75 s)

- **Communicates:** all the colour drains out of the mountain and out of
  Doodle into the yellow gem, and Doodle is furious.
- **On screen:** Paint Peak behind; the paint puddle in the foreground under
  and right of Doodle; Doodle; yellow gem in the puddle.
- **Wrong now:** the mountain is a plain ruled triangle with flat colour bands;
  Shot 01's peak has **glossy scalloped dripping paint sheets and a tilted paint
  bucket at the summit pouring yellow**. The ground is camouflage blobs; the
  puddle is a plain ellipse. The grey state (`s10_peak_grey.png`) is a separate,
  simpler drawing. The grey Doodle frames are a different, bigger sprite
  (64x60 vs 56x52) and the swipe frame has the brush on an arm-like rod.
- **Make it:** far: sky, the wooded saddle and the sea far left. Mid/back: the
  **peak in Shot 01's shape**, scalloped drip edges, paint sheets in yellow,
  magenta and cyan, the bucket at the summit with its pour. Mid: the wooded
  saddle at the foot of the peak with trees whose canopies are splashed with
  paint colours. Action plane: a meadow foothill with paint-dot flowers and
  paint-splattered rocks; the puddle as a **painter's palette shape** (a
  thumb-hole notch) of mixed paint pools. Foreground: a splattered rock corner.
- **Break:** colour peels off the slopes as **ribbons that spiral down into the
  puddle**, top of the mountain first, then the trees, then Doodle; what is left
  is **the same drawing in greys** (same layer through a grey ramp, not a new
  drawing), only the yellow gem stays warm. Grey Doodle is **the same sprite
  palette-swapped**.
- **Push-in:** a 14 % push-in resamples pixel art. Make it a cut to the same
  framing at **integer 2x** on Doodle (Doodle about 50 px tall native), or hold
  the framing and let the beret pop carry it.
- **Doodle's joke (no arms):** belly check (looks down at itself), gasp, beret
  pops, glare at the gem, then a **body spin/hop-twist that whips the brush on
  its back** toward the lens and flings the grey splat. Splat sticks, slides off.
- **Continuity:** gem from upper left into the puddle. Out: cut to the theatre.

### Shot 11: Foley Theatre (30.75-34.00 s)

- **Communicates:** the theatre's lights and sound go dead; Boom roars and no
  sound comes out; a cloud falls over.
- **On screen:** the theatre front filling the frame, marquee, curtained
  doorway centre, Boom in the doorway, green gem left of the door.
- **Wrong now:** the facade is **teal** stripes; Shot 01's is **emerald green
  Art-Deco crowned with giant headphones and a sound-bar crest**: the crest is
  missing. The marquee is a dark bar of square bulbs; the posters are blank
  frames with a circle; the ground is a flat strip; Boom is small for the
  doorway (about 40 px of 140 px door).
- **Make it:** far: sky and the **wooded hills rising to Paint Peak** behind
  (Shot 01: hills separate the theatre from the peak). Mid: the emerald facade
  (3/11/40 family through the mid ramp) with stepped Art-Deco pilasters, brass
  trim, and **the giant headphones crest on the roof with sound rings**. The
  marquee: a row of round warm bulbs (9/10) that chase. Posters as **pictures**
  (a cartoon cat, a stage curtain, a Moy face), no letters. Crimson-and-gold
  curtains; the side stage door. Action plane: the plaza in perspective with a
  red carpet to the door, two velvet-rope posts. Foreground: plaza paving edge
  and a hedge or lamp post at one side. Boom at terrace scale stepping onto the
  carpet so Boom reads in both framings.
- **Break:** on the gem's strike, bulbs pop dark left to right, the roof rings
  shrink into the headphones crest and stop, and the crest's cups droop one
  pixel (dead). Silent bellow: cheeks puff, mouth wide, headphones flap, ring
  shockwaves with dust kicked off the plaza. The roar has no sound but has
  force: a cloud dozes over the roof from the first frame, the outermost ring
  reaches it and it jolts (wobble, startled face), then it drops and pancakes
  on the roof.
- **Continuity:** gem from upper left. Out: instant quiet into the meadow.

### Shot 12: Maze Meadow (34.00-38.00 s)

- **Communicates:** the path's steps get scrambled; Grim looks like the bad guy
  and seems to like it; (secret: a pink bunny).
- **On screen:** the five-tile path foreground, light-grey wall centre-right,
  obsidian arch far right, the guard-bot on the path, Grim stepping out in front
  of the wall, the gem bottom-left.
- **Wrong now:** hedges are flat green rectangles with a dot grid; the "wall"
  is a pasted brick block; the arch is a camouflage-green box with a black
  rectangle door; the ground is dark camouflage blobs. Shot 01's meadow is
  **hedge walls with interlocking code-block notches, an obsidian arch with a
  keystone, and a sunlit stone trail**.
- **Make it:** far: sky, and **Paint Peak's summit** peeking above the treeline
  right (the meadow sits between the cove and the peak). Mid: **rows of maze
  hedges receding** (hedge tops in perspective with notches and tabs like code
  blocks, leafy texture, lit top edge, dark base). Action plane: the light-grey
  notched stone wall (keep it light so Grim reads) capped with hedge; the
  **obsidian arch** in black stone (54/55) with a silver rim and the keystone
  socket, a dark interior with a hint of steps. The path: five pale stone tiles
  set into meadow grass (tufts, a few white flowers), each with its step arrow.
  Foreground: a hedge corner bottom-right; a round bush beside the arch.
- **Break:** the five tiles slide like a sliding puzzle, one at a time, with
  their **arrows ending up pointing different ways** (the steps are scrambled,
  which is Grim's game); the guard-bot walks into a turned arrow and spins with
  dizzy stars.
- **Grim's beat:** as built (Grim reads well). After the stare Grim turns and
  walks into the arch, and the bunny's ear pokes up from behind Grim's back as
  it goes, so the secret plainly belongs to Grim.
- **Continuity:** gem from upper left. Out: cut to the terrace.

### Shot 13: terrace, Moy alone, Cog's blueprint (38.00-41.00 s)

- **Communicates:** Moy is sad and alone; Cog arrives with a plan, and the plan
  needs the gems.
- **On screen:** the terrace under power-out; machine dim with empty sockets;
  Moy sitting on the grass in front of the bench; Cog enters from the left; the
  blueprint unrolls right past Moy's feet.
- **Wrong now:** the cloth beside Moy (note 5): remove; Moy alone with nothing.
  Cog's blueprint flick (frame 5) holds the wrench out like a hand: Cog
  **nudges the rolled blueprint with a foot** (or bumps it with its front) and
  it unrolls. The blueprint is a flat cyan UI strip; draw it as paper: a rolled
  end, a curl at the leading edge, grid lines, and a panel beside Cog large
  enough to read at 1x (the strip is taller there): the machine's outline with
  five coloured gem diamonds in its crown. Moy's sitting pose must match Shot 07's.
- **Continuity:** in from Moy's 06/07 pose. Out: Cog looks up at the crown,
  freezes.

### Shot 14: crown close-up, wrench taps (41.00-45.00 s)

- **Communicates:** Cog taps each empty hole, sees each missing gem, and can't
  fix it without them.
- **On screen:** the crown fills the frame with five empty sockets left to
  right R-B-Y-G-K; Cog below/left, looking up; the wrench tapping each socket.
- **Wrong now:**
  - The crown is an elliptical stone ring that matches nothing; Shot 02's crown
    is a **dark band under the stone dome with five diamond sockets** (desk
    Shot 02 about 210-470, 70-120). Draw the close-up as that band and dome,
    bigger, with the same stones, moss and silver bezel on the fifth socket.
  - The "wrench" is a long silver pole from the top of the frame, held by
    nothing; it reads as a sword or a stick (note 7).
  - The Cog bust (`s14_cog_cu.png`) is a tall pillar, a different design, with
    palms-up hands in the shrug.
- **Make it:** Cog = the terrace Cog (`s13_cog_moy.png`) at **integer x3**,
  goggles and all. The wrench is **Cog's own open-end silver wrench from its
  model sheet, mounted on its back top-right**, drawn at the same x3, its head
  a hand-drawn open-end spanner head. Cog stands on a ledge, the top lip of the
  CRT bezel drawn in the close-up under the band, and **hops along it and tips
  its body so the wrench head clinks each socket** in turn (five hop-tilts, one per *tink*, `0.45 s` apart), each tap flashing the
  2-frame coloured ghost. Then the wrench **slides off Cog's back** and drops out
  of frame, and Cog does the **body shrug** (rise, drop, brows up, mouth flat).
- **Continuity:** Shot 13's Cog freeze. Out: Cog stays in 15 without the
  wrench (it was dropped).

### Shot 15: terrace, Moy decides (45.00-50.00 s)

- **Communicates:** Moy decides to go and get the gems; Moy asks you to come.
- **On screen:** reframed terrace with the empty crown top-left; Moy centre;
  steps descending right; Cog staying under the crown.
- **Wrong now:** the cloth on Moy (shake, sling) and the right arm stub on the
  shrug frame. Without the cloth (note 5) the stoop and the shake at
  40.75-41.42 have nothing to act on. Fill that time with what the script
  already has: hold Moy's look up at the empty crown longer, then Moy turns
  to camera. (A self-shake throwing off a soot puff reuses `FX-BURST-POP` and
  fits the tumble, but it is a new action: only with the owner's OK.)
- **Make it:** Moy = terrace Moy, no arms; eye contact as built; bubble (Moy
  face → arrow → five gems) is good; **body shrug** and nod; hop right toward
  the steps; the warm horizon break.
- **Continuity:** Cog stays, without the wrench, and watches Moy go (owner,
  2026-12-04: Moy is the one who leaves). Out: wipe to the map.

### Shot 16: island hub map (50.00-52.75 s, holds live). Not built yet.

- **Communicates:** here are the five places the gems landed; start with the
  pulsing one.
- **On screen:** a dedicated centred map (Decision 1) of the island in §1
  geography, inside the safe box in both framings: Castle Hill west with the
  dim machine; Brick Valley SW with the coiled road; Chord Cove west-central at
  low tide; Maze Meadow north-central with the zigzag tiles; Paint Peak NE in
  grey; Foley Theatre SE with the dark marquee. Five gem beacons ping in
  **crown order** (R, B, Y, G, K); Maze Meadow swells into a golden-white
  pulse with an 8x8 Moy marker hopping beside it.
- **Make it:** drawn as a map version of Shot 01's island (same coastline, same
  landmarks as small icons, the same broken states as 08-12), on a parchment or
  sea ground, under the broken-island grade.

## 3. Colour grade target

The 2026-12-04 mute (`mute_sheet.png`, AFTER) took the mid plane's greens to
pastel mint (11→19, 47→35, 38→19) and the far plane to pastel haze, so the
island reads washed out; the BEFORE neon greens (11 `#00e436`, 39) and the
fully orange sky were too loud. Target **halfway**:

- **Mid plane (zones, terrace):** drop only the neon hues **one step to their
  earthier neighbour, not to the pastel**: 11 → 3 in shade/base with 47 kept
  for sunlit level 3-4 only; 39 → 3/32; 38 → 35; 10 → 37 (not 18); 12 water
  stays 12 with 27 highlights (not 27 everywhere); bricks 36 stays 36 in the
  lit level, 4 base. Theatre curtains 8 → 2 (not 63).
- **Far plane:** halve the far mute: sea keeps 12/42 mid-tones with 21/22 only
  on highlights; Paint Peak keeps 9, 14, 12 in its lit drips with pastels
  (18/25/21) on the shaded side only; sky keeps 9/37 orange near the sun and
  goes pastel (16/17) only toward the top.
- **Focus:** unchanged (characters, gems, A button full saturation).
- **Power-out grade (Shots 06-15):** now it is grey-brown (sky and ground near
  5/34/53). Make it a cool slate-lavender (sky 13/50/22, ground 58/32, bricks
  56/4, water 59/42) that keeps each zone's hue identity.
- **Acceptance:** at T-Deck 1x, in a contact sheet of all shots, each zone is
  recognisable by its hue alone, and Shot 01 sits visibly between the BEFORE
  and AFTER panels of `mute_sheet.png`. Make a BEFORE / NOW / TARGET sheet
  for the owner.

## 4. Cross-shot rules

**Character consistency (one design per character at each size):**

- One source sprite per character: the terrace frames (`s02_moy_sheet` /
  `moy_sheet` for Moy, `zip_sheet` for Zip, `s09`/`s10`/`s11`/`s12`/`s13`
  sheets for the guardians, all derived from
  `docs/design/moy_island_characters/*_sprites_1x.png`). Same notch top-right,
  1 px black outline, top-left shine, band colour, feet, outfit.
- Allowed sizes: far (Zip's 8x8 on the Shot 01 route only), terrace (1x), and
  **integer upscales** of the terrace sprite for close-ups (x4 in 03-04, x5 in
  05, x3 for Cog in 14, x2 for a Doodle push-in, and the x2 cut-ins of 06, 08,
  12 and 15, which double a crop of the whole x1 frame). No separately drawn
  busts.
- New expressions are drawn on the terrace grid, so each exists at every size.
- No arms (§1). A prop moves only with the body.
- Zone guardians stand at terrace scale (about 22-26 px tall native).
- Script Decision 4 ("dedicated 48x48 close-up sprites... 1:1 native pixel
  scale") is superseded by note 2; the close-ups are scaled pixels on purpose.

**Continuity chain:**

- Cloth: Shot 01 (pressed to the flank) → Shot 02 (slides off and drops at the
  machine's foot) → never again.
- Bench: one two-seat bench, centred, in 01, 02, 06, 13, 15.
- Loading UI: appears on the CRT at Shot 02's tap → Shot 03 starts empty →
  stalls → glitches in 05 → shown stalled in 06's freeze → dies at the flash.
- Moy after the burst: sitting dazed on the grass in front of the bench in 06,
  07 and 13.
- Gems: Shot 07's five trails aim at the exact landmarks where each of 08-12's
  gems lands and where Shot 16's beacons ping.

**Work order:**

1. **Owner's notes first.** (a) Strip every arm and hand in §0's inventory and
   redraw those actions with §1's moves. (b) Rebuild the Shot 03-05 faces as
   integer upscales of the terrace sprites, with expressions on the terrace
   grid, and swap Shot 06/08's Zip for the terrace Zip. (c) Shot 02 bench
   geometry, body tap, cloth drop, CRT boot UI; Shot 03's empty-bar start and
   the button at the lip. (d) Remove the cloth from 03-07, 13 and 15 and
   replace Shot 07's Moy. (e) Shot 14's crown, wrench and Cog. (f) The colour
   grade (§3), before any zone repaint, so the zones are painted under the
   final ramps.
2. **Zones 08-12** with §2's shared requirements, one zone per commit, each
   checked side by side with Shot 01 at desk 3x and T-Deck 1x.
3. **Polish:** Shot 07's trail aim and thickness, Shot 13's paper blueprint,
   Shot 01's CRT state, Shot 16's map, the A-button letter, then a full contact
   sheet and both framings of every shot.

## 5. Docs that now say something false (for the main session, not the art agent)

- Script: shot table Shots 02, 05, 06, 14, 15 and the logline ("short arm",
  "fist", "raised hands by cheeks", "palms up", "slings the cloth over a
  shoulder", "taps A"); the cloth in 03-06, 13 and 15 and Decision 7's cloth
  tracking line; Decision 4 (48x48 close-ups); Decision 10's "presses A with a
  completely normal short arm".
- Story: cold open beats 2 and 7 (taps A, slings and shakes out the cloth);
  the finale's "finger raised over the A button" and "Moy holds up one hand"
  (outside the cold open, but they break the no-arms rule).
- Character README: `part-front-prop` lists "Moy's ... stop hand".
- Look README: Shots 02-06, 13-15 describe the arm, fist, hands, cloth and the
  dedicated busts.
