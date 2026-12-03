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

## Settled direction (owner, 2026-12-03)

- **Format & framing:** All-pixel-art diorama authored on the shared `384×240`
  indexed `MOY64` canvas (`340×200` desk cropped and 3× upscaled; `320×240`
  T-Deck native). Every primary action, face, button, and reaction stays
  inside the shared safe box (`x=38..348, y=26..214`).
- **Lighting:** Authored lighting per story beat via `MOY64` palette ramps,
  sky LUTs, and local tint halos — never the real-time clock.
- **Terrace & controls:** The opening wide uses a **raised three-quarter view
  of a round stone terrace** overlooking the bay and all five zones. The
  standalone red button pedestal is gone; the Game Machine's control-deck
  **A button** is the button Zip mashes.
- **Close-up on the slow screen:** The struggling loading bar gets its own
  dedicated insert close-up (foreshadowing Grim's later reveal that the
  machine was already sick before Zip touched it).
- **No villain:** Trouble comes from character flaws; Grim only looks menacing.
- **Wordless for ages 4–8 (funny for adults too):** Zero on-screen text, zero
  spoken dialogue. Storytelling relies on pantomime, silhouette, non-verbal
  vocalisations, sound effects, music, and Moy's picture-only bubble.
- **Cadence:** **41.5 s** total runtime (**498 frames** on a 12 fps character
  grid; camera pans, shakes, particles, and palette cycling update at native
  display cadence).

---

## 1. Logline & Beats

**Logline:** On a golden sunrise overlooking Moy Island, tiny caretaker Moy
polishes the Game Machine on the castle's round stone terrace and politely
taps A to play, only for the machine's loading bar to crawl, stall, and cough
a pixel; impatient Zip skids in and mashes the A button into a manic blur
until the overloaded machine pops its five crown gems across the island,
breaking every zone in its guardian's own silly way while the guardians either
bolt, shrug, fume, roar, or smirk — leaving Cog staring at five empty sockets
and tiny Moy picking up the cloth to go bring the gems home.

| Beat | Time | Length | Shots | Story turn |
|---|---|---|---|---|
| **1. Setup** | `0.0–8.0 s` | `8.0 s` | 01–02 | Sunrise peace, Zip's unprompted double-pass gag, tiny Moy polishing the Game Machine and tapping A to play. |
| **2. Escalation** | `8.0–17.0 s` | `9.0 s` | 03–05 | The struggling loading bar stalls and coughs a pixel; Zip skids in, taps a smoking sneaker, and mashes A into overload. |
| **3. The Burst** | `17.0–24.0 s` | `7.0 s` | 06–07 | A dead-silent hold breaks into a spring-loaded cartoon burst; five gems scatter across the bay and break all five zones. |
| **4. Consequence** | `24.0–36.5 s` | `12.5 s` | 08–14 | Five snappy guardian reactions (Zip, Chill, Doodle, Boom, Grim); Cog arrives with wrench and endless blueprint and stops at five empty sockets. |
| **5. Call to Action** | `36.5–41.5 s` | `5.0 s` | 15–16 | Moy picks up the cloth, looks straight at the child with a picture-only "I'll go" bubble, and steps out; the island map opens with Maze Meadow pulsing. |

**Staging rule (180° screen direction):** Castle Hill's round stone terrace
sits left; Moy Island stretches across the bay to the right. Moy works from
right of the Game Machine facing left and exits right down the castle steps.
Zip arrives from the right (Brick Valley bridge) and bolts back right. Gems
launch left-to-right. Cog arrives from the left so the blueprint unrolls
left-to-right across the terrace and off the right frame edge. Crown gems sit
left-to-right in the established arch order: **yellow** (Doodle / Paint Peak),
**blue** (Chill / Chord Cove), **green** (Boom / Foley Theatre), **red**
(Zip / Brick Valley), and **obsidian-black** in silver bezel (Grim / Maze
Meadow).

---

## 2. Shot List

Every duration is an exact multiple of 3 frames at 12 fps (`0.25 s`). Shots
total **41.5 s** (Shot 16 holds live on the interactive map after `41.5 s`).

| # | Time (len) | Location | Framing & Camera | Action & Staging (L–R, eye-lines) | Sound & Music (no dialogue) | Lighting Beat | Art Needed (BG / Chars / FX) |
|---|---|---|---|---|---|---|---|
| **01** | `0.0–3.5 s` (`3.5 s`) | Castle Hill round stone terrace & Moy Island bay | **Wide establishing.** Raised 3/4 view of round stone terrace foreground-left, sun centre, all 5 zones across bay right. Gentle `4 px` parallax settle R→L (`0.0–2.0 s`), then lock. | Golden sunrise: birds glide, sea shimmers, Paint Peak drips, Chord Cove note-waves roll in, Foley marquee chases. At `1.5 s`, red **Zip** rockets across terrace foreground L→R leaving 3 smoke puffs. `0.4 s` peace. At `2.3 s`, Zip blasts back R→L faster, spinning a grass tuft. One bird halts mid-flap to peer down. | `M1: Sunrise Theme` (warm marimba + flute), soft surf, birds. `1.5 s`: sneaker *ZOOOM!* doppler; `0.4 s` quiet + bird chirp; `2.3 s`: higher reverse *ZOOOOM!* | **Morning Sunrise:** warm `morning` ramp, Bayer god rays, cycling water shimmer & 5 glowing crown gems. | **BG:** `BG-ISLAND-WIDE` (reworked terrace/machine over existing sky/sea/island). **Chars:** `zip_streak`. **FX:** `FX-AMBIENT-ISLAND`, `FX-SNEAKER-SMOKE`. |
| **02** | `3.5–8.0 s` (`4.5 s`) | Castle Hill round stone terrace | **Medium.** Round terrace foreground, Game Machine left-of-centre angled 3/4 right (5 crown gems gleaming, clean deck with joystick + chunky **A button**, wooden stool at base), stone steps & bay right. `0.5 s` gentle push-in, then static. | Tiny **Moy** (right of stool, facing left) rubs lower CRT bezel with cream-and-gold cloth (*squeak-squeak*), leans back beaming at a fresh glint. Moy sets cloth neatly beside stool, hops up onto stool (`2` eager bounces), looks up at screen, and gives the **A button** one polite tap. | `M1` playful pluck. Two cheerful cloth squeaks, sparkle *ding*, two wooden stool clacks, crisp single *click* on A, hopeful boot *ba-ding!* sagging into a low sluggish hum. | **Morning Sunrise** + soft cyan CRT wake glow on Moy's face; crown gems cycle calmly. | **BG:** `BG-TERRACE-MED`. **Chars:** `moy_polish`, `moy_stool_climb`, `moy_tap_a`. **FX:** `FX-SPARKLE-GLINT`, **REUSE** `FX-AMBIENT-ISLAND` (distant birds/shimmer). |
| **03** | `8.0–11.5 s` (`3.5 s`) | Game Machine CRT screen | **Close-up / Insert.** CRT fills safe box inside rounded stone bezel; faint crown-gem reflection at top rim, tiny power LED bottom-left. Camera static. | Dark-blue boot screen: tiny Moy icon above a chunky progress bar + 4-frame dot spinner (zero text). Bar crawls `2 px` right (`8.0–8.8 s`), stalls dead (`8.8–9.5 s`), shudders, **coughs a stray pixel** that pops out and plops off-screen (`9.5–10.5 s`), slips `1 px` back, then wheezes `1 px` right (`10.5–11.5 s`). In bottom bezel reflection, Moy's eyes look up and blink happily. | `M2: Slow Load` sparse ticking pizzicato. Slow drive *chug… chug…* (`0.7 s` dead pause), dry glitch cough (*khh-bep!*) + tiny *bloop* drop, weary *chug*. | **CRT Cyan Focus:** cyan screen light dominates; bezel catches warm sunrise rim; 1-frame dim dip on the pixel cough. | **BG:** `BG-CRT-CU`. **Chars:** `moy_bezel_eyes`. **FX:** `FX-LOAD-BAR`. |
| **04** | `11.5–14.0 s` (`2.5 s`) | Castle Hill round stone terrace | **Medium two-shot.** Same terrace frame as Shot 02; Moy on stool centre-left, open landing lane right. Brief `2 px` recoil left on Zip's skid. | Moy nods happily looking left-up at the crawling screen. At `11.7 s`, **Zip** skids in from right in sneaker smoke, halting right beside Moy's stool, leaning forward eager to play. Zip eyes the bar (`12.1 s`), glances left at patient Moy, looks back up. Zip's red sneaker taps faster (`12.5–13.5 s`: *tap… tap… tap-tap-tap!*) as smoke curls higher. Eye twitch (`13.5 s`); Zip locks down-left onto the **A button**. | Loud rubber *SKRRRT!* skid + curious chirp (*"Ooh?"*). Accelerating sneaker taps sync with `M2` adding a tight nervous rimshot. | **Morning Sunrise** + stuttering cyan CRT glow on both characters (foreshadowing sick hardware). | **BG:** **REUSE** `BG-TERRACE-MED`. **Chars:** `moy_wait_happy`, `zip_skid`, `zip_foot_tap`. **FX:** **REUSE** `FX-SNEAKER-SMOKE`, **REUSE** `FX-AMBIENT-ISLAND`. |
| **05** | `14.0–17.0 s` (`3.0 s`) | Game Machine control deck | **Tight Insert.** Chunky **A button** centre-left on stone deck, lower CRT corner top-left, brass pipes left edge. Static for 2 taps, then escalating shake `1 px → 2 px → 3 px`. | Zip reaches from right glancing up-left at the CRT: **Stage 1** (`14.0–14.6 s`) two deliberate taps (*clack… clack*); **Stage 2** (`14.6–15.4 s`) four brisk hits — machine lets out a wet brass *burp!* and steams; **Stage 3** (`15.4–17.0 s`) manic 1-frame double-smear blur! A button sparks, brass pipes glow red-hot, CRT snows; **Moy's** wide worried eyes lean in bottom-left staring right-up at Zip's hand. | *Clack… clack… clack-clack-clack-clack-TAKATAKATAKATAKA!* Wet metallic *BURP!*, rising steam-kettle whistle, rattling bolts, frantic rising chromatic synth (`M3: Overload Build`). | **Overload Flicker:** hot red/orange pipe halo (`TINT_RED`) strobing against manic cyan/magenta CRT static. | **BG:** `BG-DECK-CU`. **Chars:** `zip_mash_cu`, `moy_worry_peek`. **FX:** `FX-OVERLOAD`. |
| **06** | `17.0–20.0 s` (`3.0 s`) | Castle Hill round stone terrace | **Medium-wide.** Same terrace plane as Shot 02 framed slightly higher so crown & launch sky stay inside safe box. Dead static during hold, `4 px` decaying shake on burst. | `17.0–17.75 s` **(The Beat):** Total freeze. Machine bulged `2 px`, Zip's finger `2 px` over A, Moy wide-eyed; both stare straight up at the crown. Tiny *"...pffft"* squeak (`17.45 s`); one loose bolt drops (*tink*). `17.75–18.85 s` **(The Burst):** 2-frame white-gold flash, fizzy cartoon smoke puff, **five gems pop from crown** like champagne corks (`pop-pop-pop-pop-POP!`) launching upward-right. Moy tumbles gently off stool onto grass; cloth flutters down. `18.85–20.0 s`: Zip stares at empty crown, gulps, and **bolts off right** in sneaker smoke. | **Music tacet.** `0.75 s` hard dead silence, then mouse-sized *pffft* + bolt *tink*. Layered comic *KA-BOING-PFFWOOOSH!* + 5 pitched cork-pops (one per zone timbre), soft grass thud, panicked *"Eep!"* + *ZOOOM!* | **Overheat → Flash → Power-Out Dim:** hot tint (`0.75 s`) → 2-frame `MOY64` index `7` flash → sudden drop to authored cool muted **power-out dim**; CRT dead black with lazy smoke curl. | **BG:** **REUSE** `BG-TERRACE-MED` (power-out dim ramp + dead CRT overlay). **Chars:** `moy_freeze_tumble`, `zip_freeze_bolt`, **REUSE** `zip_streak` (exit bolt). **FX:** `FX-BURST-POP`, **REUSE** `FX-OVERLOAD` (bolt/steam), **REUSE** `FX-SNEAKER-SMOKE`. |
| **07** | `20.0–24.0 s` (`4.0 s`) | Moy Island bay panorama | **Wide panorama.** Exact Shot 01 framing; crisp `1 px` micro-shakes synced to each of the 5 impacts. | Five bright colour-coded gem trails arc L→R from Castle Hill and strike in a `0.45 s` rhythmic cascade: (1) **Paint Peak** (yellow) — colours drain downward to flat stone-grey like a bath; (2) **Maze Meadow** (black/silver) — hedges clack-shuffle sideways, tiny guard-bots spin; (3) **Chord Cove** (blue) — note-waves jerk and scroll backwards; (4) **Foley Theatre** (green) — marquee pops dark, sound rings snap dead; (5) **Brick Valley** (red) — terracotta brick road peels up into bouncy **spaghetti coils**. | Five descending whistles into five distinct stingers (`M4: Five Breaks`): tub-drain *glug-slurp!*, tile-shuffle *clack-clack!*, vinyl scratch → reversed chord, power-down *bwooop* into `0.2 s` vacuum, rubber *boioioing!* | **Power-Out Dim:** sunrise rays gone, cool slate-lavender sky; brief local colour flash on each impact before each zone dulls/glitches. | **BG:** **REUSE** `BG-ISLAND-WIDE` (power-out dim ramp). **Chars:** none (distant scale). **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (includes live Paint Peak grey `pal()` sweep). |
| **08** | `24.0–25.5 s` (`1.5 s`) | Brick Valley (gatehouse & bridge) | **Medium.** Curled terracotta spaghetti road curving across frame; red gem glinting half-buried in a coil at left. Static camera. | **Zip** blasts across frame L→R past the curled bricks (`24.0–24.35 s`), vanishes, immediately darts back in **R→L** (`24.5–24.9 s`) skidding to a smoky halt centre-right, eyes wide and darting left at the coiled road and red gem with a nervous sweatdrop. | `M5: Zip` frantic snare flutter. Double sneaker *WHOOSH — SKRRRT!*, tiny guilty Zip squeak (*"Uh-oh…"* intonation, non-verbal). | **Dim Overcast:** cool muted Brick Valley ramp; red gem pulses gently in the bricks. | **BG:** `BG-VALLEY-BROKEN`. **Chars:** **REUSE** `zip_streak`, **REUSE** `zip_skid`, `zip_guilty_stare`. **FX:** **REUSE** `FX-SNEAKER-SMOKE`. |
| **09** | `25.5–27.0 s` (`1.5 s`) | Chord Cove (crescent beach & rock) | **Medium.** Sandy rock centre-left, musical-staff turquoise bay sweeping right; blue gem stuck in sand bottom-right. Static camera. | Behind **Chill**, musical notes and waves scroll **backwards** out to sea and a tiny pixel fish swims tail-first past Chill's head. Chill sits lounging on the rock in giant shades, looking coolly down-right (**never looking up or back**), tapping one foot and giving one unfazed nod. | `M5: Chill` 2-note backwards bass groove + reverse water slosh + tiny reversed fish *bloop*. | **Dim Overcast:** cool muted cove ramp; crisp highlight glint across Chill's dark shades. | **BG:** `BG-COVE-BROKEN`. **Chars:** `chill_unbothered`. **FX:** **REUSE** `FX-ZONE-BREAKS` (reversed staff cycle + backwards fish). |
| **10** | `27.0–28.75 s` (`1.75 s`) | Paint Peak (foothill & paint slope) | **Medium.** Drained-grey paint mountain behind, flat-grey spilled paint puddle foreground; yellow gem sitting bright in a dry bucket right. Static camera. | **Doodle** (centre, completely **grey** — grey body, grey beret, grey brush) looks down at own grey belly, gasps in horror, glares dead-centre straight into the camera, and whips the brush forward — flinging a **grey paint splat** onto the upper-right lens corner that sticks `0.35 s` and squeaks downward off-frame. | `M5: Doodle` squeaky indignant oboe trill. Tiny scandalised gasp, angry brush *SWISH!*, wet *SPLAT!*, rubbery window-wiper *squeeeak* slide. | **Drained Monochrome:** live `pal()` saturation-0 grey ramp over Paint Peak & Doodle; only the fallen yellow gem holds a tiny warm glint. | **BG:** `BG-PEAK-BROKEN` (grey `pal()` ramp). **Chars:** `doodle_grey_fury` (grey `pal()` swap). **FX:** `FX-GREY-SPLAT`. |
| **11** | `28.75–30.75 s` (`2.0 s`) | Foley Theatre (front entrance) | **Medium.** Emerald-green Art-Deco theatre dead dark behind; red curtains centre; green gem beside doorway left. Static until bellow, then hard `4 px` vertical/horizontal shake (`0.6 s`). | Dead silence (`28.75–29.1 s`). **Boom** pops out through the curtains centre, looks up at the unlit marquee, puffs cheeks huge, and bellows forward-outward — headphones vibrating off ears, concentric pixel shockwaves blasting outward — and a bewildered pixel **cloud literally drops from top-of-frame** and *PLOPS!* flat onto the theatre roof. Boom blinks upward at it. | `0.35 s` dead silence, deep cartoon inhale, massive comical vocalised *"BWAAA?!"* + brass blast (`M5: Boom`), airy descending whistle, soft pillowy *PLOP!* as cloud lands. | **Dim Overcast:** unlit theatre bulbs; brief bright rim-flash on the shockwave rings. | **BG:** `BG-THEATRE-BROKEN`. **Chars:** `boom_bellow`. **FX:** `FX-SHOCKWAVE-CLOUD`. |
| **12** | `30.75–32.5 s` (`1.75 s`) | Maze Meadow (obsidian hedge arch) | **Medium.** Scrambled code-block hedges filling frame, obsidian-keystoned arch centre-right, obsidian gem glinting on stone path bottom-left; one guard-bot spinning in tight circles behind left hedge. Static camera. | **Grim** steps calmly out of the hedge arch (`30.75–31.1 s`) facing left at the scrambled maze and dizzy guard-bot, holds `0.5 s` deadpan (`31.1–31.6 s`), cracks a tiny satisfied smirk with a brisk nod, turns smoothly, and ducks straight back inside. Behind the far-left hedge corner, one tiny **pink plush bunny ear** peeks right and hastily ducks down. | Instant quiet (`M5: Grim` lone dry low bassoon/celesta note). Soft spinning-bot whirr, deadpan dry vocal grunt (*"hmmph"*), neat footstep-turn, tiny muffled squeak as bunny hides. | **Dim Overcast:** cool slate shadows accentuating Grim's hood silhouette and bright yellow eyes. | **BG:** `BG-MEADOW-BROKEN`. **Chars:** `grim_approve_exit`, `grim_bunny_peek`. **FX:** **REUSE** `FX-ZONE-BREAKS` (spinning guard-bot). |
| **13** | `32.5–35.0 s` (`2.5 s`) | Castle Hill round stone terrace | **Medium.** Same terrace plane as Shot 02/06; Game Machine left (dim, faint smoke wisp), Moy centre-right near fallen cloth. Static camera. | **Cog** strides briskly in from screen left facing right with wrench over shoulder, pauses centre-left, and flicks open a rolled **blueprint** — it shoots straight L→R across the terrace past Moy's feet (Moy glances down blinking) and **keeps unrolling endlessly off screen right**! Cog turns left-up to the machine, flips open its crown hatch — and **freezes rigid** staring inside. | `M6: Cog March` quirky ticking pizzicato. Confident paper *FWIP-rrrrrrroll!* continuing off-screen, metal hatch *CLANK-creak*, abrupt musical stop! | **Power-Out Dim:** cool muted terrace lighting; dead CRT; faint twilight rim on terrace stones. | **BG:** **REUSE** `BG-TERRACE-MED` (dim ramp + open crown hatch overlay). **Chars:** `cog_march_blueprint`, `cog_open_freeze`, **REUSE** `moy_wait_happy`. **FX:** `FX-BLUEPRINT-ROLL`. |
| **14** | `35.0–36.5 s` (`1.5 s`) | Game Machine crown arch | **Close-up / Insert.** Curved stone arch fills frame showing **five dark, hollow, sooty diamond sockets** (L–R matching the 5 missing gems). Static camera. | `35.0–35.5 s`: A wisp of dust drifts from the centre socket; Cog's silver wrench enters bottom-left and taps the empty metal rim (*tink-tink!* — hollow ring). `35.5–36.5 s` (`1.0 s` hold): **Cog's** orange goggles rise into lower-left peering up-right across all five dark holes, then shoulders slump with a puzzled head-shake. | Deflated downward trombone/synth slide (`M6` transition). Two hollow metallic *tink-tink!* echoes, quiet Cog sigh (*"hmmm…"*). | **Deep Shadow Insert:** dim stone bezel; faint cool rim highlights inside the five empty sockets so every hollow diamond reads clearly at `320×240`. | **BG:** `BG-CROWN-CU`. **Chars:** `cog_wrench_slump_cu`. **FX:** `FX-EMPTY-SOCKETS`. |
| **15** | `36.5–39.25 s` (`2.75 s`) | Castle Hill round stone terrace | **Medium-close.** Lower terrace foreground reframed tighter from Shot 02/13: Cog stepping back puzzled far-left, Moy centre, stone steps descending toward the broken bay on right. Static camera. | **Moy** bends down, picks up the fallen polishing cloth, gives it one brisk shake (tiny soot puff!), and tucks it neatly. Moy turns **straight to the camera** (direct eye contact), gives a small determined shrug and nod as a **picture-only speech bubble** pops up (5 gem dots + arrow right toward the island, zero text). Moy hops briskly right toward the castle steps, glancing back once with a warm smile. | Soft cloth *fwoof!* shake. Warm, brave simple melody enters (`M6: Hero Resolve` — clear bell + warm square lead). Bright bubble *pop!*, cheerful Moy hum (*"mm-hm!"*), light stone footsteps. | **Hopeful Clearing:** subtle authored shift — clouds thin slightly along the horizon, putting a gentle warm highlight on Moy's lavender face and the steps ahead. | **BG:** **REUSE** `BG-TERRACE-MED` (tighter crop/reframe on lower terrace & steps). **Chars:** `moy_pickup_shrug`, `moy_step_off`, **REUSE** `cog_open_freeze` (slumped idle left). **FX:** `FX-MOY-BUBBLE`, **REUSE** `FX-BURST-POP` (tiny soot puff). |
| **16** | `39.25–41.5 s` (`2.25 s`, then holds live) | Moy Island map | **Wide / Overhead Hub Map.** Brisk `0.4 s` dissolve/pan into full centred Moy Island map showing all five broken zones cleanly inside safe box. Static live hold after `41.5 s`. | All five broken zones sit visible across the island. Five bright colour-coded gem beacons blink rhythmically where each gem landed (yellow Peak, black/silver Meadow, blue Cove, green Theatre, red Valley). Four beacons soften slightly as **Maze Meadow** swells into a bright golden-white **pulse** with a tiny hopping Moy marker — ready for the child's first press. | `M6` blooms seamlessly into the looping island-map theme; five soft pitched beacon pings (matching Shot 06's five cork-pop pitches!), settling on Maze Meadow's gentle inviting chime. | **Broken Island Hub:** muted broken-zone palettes making the five blinking gem beacons and pulsing Maze Meadow beacon pop with unmistakable contrast. | **BG:** `BG-ISLAND-MAP` (reuses zone landmarks & broken `MOY64` ramps from `BG-ISLAND-WIDE`). **Chars:** none (`8×8` Moy marker in `FX-MAP-PINS`). **FX:** `FX-MAP-PINS`, **REUSE** `FX-ZONE-BREAKS` (ambient loops). |

---

## 3. Comedy Timing Notes

Every joke in a wordless cartoon lives in its **rhythm and contrast**, not in
extra frames. Preserve these exact timings when cutting the animatic:

### 1. The Holds (why stillness creates the laugh)
- **Shot 01 (`1.9–2.3 s`, `0.4 s` gap between Zip's passes):** Long enough for
  the viewer to settle back into peaceful birdsong (*"Wait, what was that?
  Never mind—"*), short enough that Zip's faster reverse pass reads as an
  instant punchline. Under `0.2 s` it blurs into one move; over `0.8 s` the
  comic link breaks.
- **Shot 03 (`8.8–9.5 s`, `0.7 s` stall on the loading bar):** Freeze the
  progress bar completely dead while Moy blinks happily in the bezel. Every
  adult instantly recognizes a stuck loader; holding `0.7 s` turns the tiny
  coughed pixel (`9.5 s`) into an unexpected physical sneeze.
- **Shot 12 (`31.1–31.6 s`, `0.5 s` deadpan on Grim):** Following Boom's
  loudest shot in the reel (`Shot 11`), cutting to silence and holding half a
  second on Grim's unblinking stare before the dry *"hmmph"* makes the volume
  drop hit twice as hard.
- **Shot 14 (`35.5–36.5 s`, `1.0 s` empty-socket beat):** Gives a four-year-old
  a full second to visually connect *five gems flew out* → *five hollow holes*
  with zero text explanation.

### 2. The Build in Zip's Mashing (Shots 04–05)
Build through an unmistakable **rule-of-three acceleration**, priming the
tempo before Zip ever touches the A button:
1. **Foot-tap primer (Shot 04, `12.5–13.5 s`):** Sneaker taps double speed
   (`2 Hz → 4 Hz → 6 Hz`: *tap… tap… tap-tap-tap!*), syncing with the ticking
   rimshot so the audience feels Zip's impatience physically.
2. **Test taps (Shot 05, `14.0–14.6 s`):** Two deliberate, spaced presses
   (`0.35 s` apart: *CLACK… CLACK*). Zip checks the screen after each —
   relatably reasonable, which makes what follows funnier.
3. **Warning stage (Shot 05, `14.6–15.4 s`):** Four quick hits (`~0.18 s`
   apart: *clack-clack-clack-clack!*). The machine answers with its comic
   warning — a wet metallic *burp!* and pipe steam. Any sensible character
   would stop; Zip doubles down.
4. **Full cartoon blur (Shot 05, `15.4–17.0 s`):** Alternating 1-frame smear
   cycles at `12 Hz` (*TAKATAKATAKATAKA!*), camera shake stepping
   `1 px → 2 px → 3 px`, rising chromatic music, Moy leaning in wide-eyed.
   Hold peak frenzy for `1.6 s` — long enough to reach absurdity, short enough
   that the sudden cutoff hits like a wall.

### 3. The Beat Before the Burst (Shot 06, `17.0–17.75 s`)
The most important **9 frames (`0.75 s`)** in the cold open:
- Cut music, rattle, steam roar, and shake to **total silence** on frame 1 of
  Shot 06.
- Hold the machine swollen `2 px` wide, Zip's finger hovering `2 px` over A,
  Moy frozen on the stool.
- At `17.45 s` (past halfway), drop one tiny fake-out: a mouse-sized
  *"...pffft"* squeak and a single loose bolt falling (*tink*).
- That `0.3 s` miniature exhale makes the viewer relax (*"oh, it's fine—"*),
  doubling the shock of the `17.75 s` *KA-BOING-POP!* while keeping the burst
  spring-loaded and playful rather than frightening for four-year-olds.

### 4. Dual-Audience Payoffs (ages 4–8 + adults)
- **Cascading consequence (Shot 07):** Staggering the five gem strikes by
  `0.45 s` turns destruction into a musical domino run — kids latch onto
  spaghetti bricks and the draining paint mountain; adults catch the backwards
  fish and vinyl-scratch chord.
- **Montage energy pendulum (Shots 08–12):** Alternate high and low energy so
  no two adjacent shots repeat a rhythm: frantic (**Zip**) → flat zero
  (**Chill**) → outraged + fourth-wall grey camera splat (**Doodle**) → peak
  volume + falling cloud (**Boom**) → icy deadpan *"hmmph"* + hidden pink
  bunny ear (**Grim**).
- **Emotional button (Shots 13–15):** Cog's hyper-competent setup (infinite
  blueprint shooting off-screen) deflates instantly at the five empty sockets,
  handing the baton to quiet, tiny Moy. Moy picking up the **same polishing
  cloth** from Shot 02 before turning to the child with a matter-of-fact shrug
  lands the whole story's heart without a single superhero cliché or word.

---

## 4. Asset List

Derived strictly from the 16 shots above. All visual assets are authored in
indexed `MOY64` (`device/device_canvas.py`) for the `384×240` world canvas
unless noted. Frame counts are on the **12 fps** character grid.

### Backgrounds (11 total)

| Asset ID | Used in | Canvas | Status & Reference |
|---|---|---|---|
| `BG-ISLAND-WIDE` | Shots 01, 07 | `384×240` (9 layers + light maps) | **Partially exists — rework terrace/machine:** `01_sky.png`, `02_sun.png`, `03_distant_sea.png`, `04_far_island.png`, `05_near_island.png`, `09_foreground.png` exist in `docs/design/moy_island_look/layers/`. Rework `06_castle_hill.png` (raised 3/4 round stone terrace) and `07_game_machine.png` (remove red button pedestal; highlight deck A button). |
| `BG-TERRACE-MED` | Shots 02, 04, 06, 13, 15 | `384×240` (layered + dead-CRT & open-hatch overlays) | **New** (adapts reworked `06_castle_hill` + `07_game_machine` at medium terrace framing; reused across 5 shots). |
| `BG-CRT-CU` | Shot 03 | `384×240` | **New** (stone CRT bezel frame + recessed screen aperture). |
| `BG-DECK-CU` | Shot 05 | `384×240` | **New** (tight control deck with hero A button, joystick edge, lower CRT corner, left brass pipes). |
| `BG-CROWN-CU` | Shot 14 | `384×240` | **New** (close-up stone crown arch with 5 dark hollow diamond sockets). |
| `BG-VALLEY-BROKEN` | Shot 08 | `384×240` | **New** (Brick Valley gatehouse & curled spaghetti bricks; reusable for Brick Valley intro). |
| `BG-COVE-BROKEN` | Shot 09 | `384×240` | **New** (Chord Cove rock outcrop & musical-staff bay strip; reusable for Chord Cove intro). |
| `BG-PEAK-BROKEN` | Shot 10 | `384×240` | **New** (authored in colour and shifted via live grey `pal()` ramp; reusable for Paint Peak intro/ending). |
| `BG-THEATRE-BROKEN` | Shot 11 | `384×240` | **New** (Foley Theatre exterior with unlit marquee & curtains; reusable for Foley Theatre intro). |
| `BG-MEADOW-BROKEN` | Shot 12 | `384×240` | **New** (Maze Meadow obsidian arch & scrambled hedge walls; reusable for Maze Meadow intro). |
| `BG-ISLAND-MAP` | Shot 16 (hub) | `384×240` | **New** (centred 5-zone hub map reusing landmark pixel motifs and `MOY64` ramps from `BG-ISLAND-WIDE`). |

### Character Animation Sets (12 fps)

Vector model sheets, `MOY64` palettes, `16×16` game strips (`idle`, `walk1`,
`walk2`, `happy`, `sad`), and `8×8` micro-icons already exist for all seven
characters in `docs/design/moy_island_characters/`. Story-scale `32×32`
pixel animation exists only for Moy's base 5 frames
(`docs/design/moy_island_look/layers/moy_sheet.png`).

| Character | Move ID | Shots | Scale | Frames (12 fps) | Status & Reference |
|---|---|---|---|---|---|
| **Moy** | `moy_polish` | 02 | `32×32` | 6 fr | **Partially exists:** extends `polish_bob` in `docs/design/moy_island_look/layers/moy_sheet.png`. |
| **Moy** | `moy_stool_climb` | 02 | `32×32` | 8 fr | **New** (set cloth, two hops onto stool, settle). |
| **Moy** | `moy_tap_a` | 02 | `32×32` | 5 fr | **New** (polite single reach & press on A). |
| **Moy** | `moy_wait_happy` | 04, 13 | `32×32` | 4 fr | **Exists:** reuses `idle` + `blink` from `docs/design/moy_island_look/layers/moy_sheet.png`. |
| **Moy** | `moy_bezel_eyes` | 03 | `32×16` | 3 fr | **New** (faint happy blinking eyes in lower bezel reflection). |
| **Moy** | `moy_worry_peek` | 05 | `48×48` | 4 fr | **New** (close-up worried lean-in bottom-left). |
| **Moy** | `moy_freeze_tumble` | 06 | `32×32` | 10 fr | **New** (wide-eyed freeze, soft stool tumble, blinking sit-up). |
| **Moy** | `moy_pickup_shrug` | 15 | `32×32` | 14 fr | **New** (stoop for cloth, shake soot, turn to camera, shrug + nod). |
| **Moy** | `moy_step_off` | 15 | `32×32` | 6 fr | **New** (story-scale walk/hop cycle + glance back; ref `moy_sprites_1x.png`). |
| **Zip** | `zip_streak` | 01, 06, 08 | `32×32` | 4 fr | **New** (pixel adaptation of sprint pose in `docs/design/moy_island_characters/zip.svg`). |
| **Zip** | `zip_skid` | 04, 08 | `32×32` | 6 fr | **New** (pixel adaptation of skid pose in `docs/design/moy_island_characters/zip.svg`). |
| **Zip** | `zip_foot_tap` | 04 | `32×32` | 6 fr | **New** (accelerating foot-tap + eye twitch; ref `zip.svg` wait pose). |
| **Zip** | `zip_mash_cu` | 05 | `48×48` | 10 fr | **New** (3 fr test tap, 3 fr brisk hit, 4 fr manic double-smear cycle). |
| **Zip** | `zip_freeze_bolt` | 06 | `32×32` | 9 fr | **New** (hovering-finger freeze, shock recoil, gulp, ignite bolt). |
| **Zip** | `zip_guilty_stare` | 08 | `32×32` | 4 fr | **New** (darting guilty eyes + sweatdrop). |
| **Chill** | `chill_unbothered` | 09 | `32×32` | 6 fr | **New** (lounging rock groove + cool nod; ref `docs/design/moy_island_characters/chill.svg`). |
| **Doodle** | `doodle_grey_fury` | 10 | `32×32` | 12 fr | **New** (check grey belly, gasp, fume, camera brush-whip; grey via `pal()` swap; ref `docs/design/moy_island_characters/doodle.svg`). |
| **Boom** | `boom_bellow` | 11 | `32×32` | 12 fr | **New** (curtain pop, huge inhale, wide-mouth roar + shaking headphones, look up; ref `docs/design/moy_island_characters/boom.svg`). |
| **Grim** | `grim_approve_exit` | 12 | `32×32` | 11 fr | **New** (arch step-out, deadpan smirk + nod, turn-back exit; ref `docs/design/moy_island_characters/grim.svg`). |
| **Grim (prop)** | `grim_bunny_peek` | 12 | `12×12` | 4 fr | **New** (pink plush bunny ear peeking & ducking behind left hedge; ref `grim.svg`). |
| **Cog** | `cog_march_blueprint` | 13 | `32×32` | 10 fr | **New** (wrench stride + two-hand blueprint flick; ref `docs/design/moy_island_characters/cog.svg`). |
| **Cog** | `cog_open_freeze` | 13, 15 | `32×32` | 6 fr | **New** (flip crown hatch + rigid halt; slumped final frame reused in Shot 15). |
| **Cog** | `cog_wrench_slump_cu` | 14 | `48×48` | 8 fr | **New** (wrench *tink-tink* on empty bezel + goggles rise & shoulder droop). |

### Effects & Props (14 sets)

| Effect ID | Shots | Contents & Rough Frames | Status & Reference |
|---|---|---|---|
| `FX-AMBIENT-ISLAND` | 01, 02, 04 | Birds (`2 fr`), clouds, grass tufts (`2 fr`), water shimmer cycle, god rays, crown gem cycle | **Exists** in `docs/design/moy_island_look/layers/props_sheet.png` and `docs/design/moy_island_look/build_assets.py`. |
| `FX-SNEAKER-SMOKE` | 01, 04, 06, 08 | White/grey skid puffs & curling sneaker wisps (`5 fr`) | **New.** |
| `FX-SPARKLE-GLINT` | 02 | 4-point glass shine star (`4 fr`) | **New.** |
| `FX-LOAD-BAR` | 03 | Mini Moy silhouette (`16×16` **exists** in `docs/design/moy_island_characters/pixel_sprites.png`), chunky bar, spinner (`4 fr`), falling coughed pixel, glitch scanline (`2 fr`) | **Partially exists** (mini Moy icon exists; bar & glitch sprites new). |
| `FX-OVERLOAD` | 05, 06 | Brass-pipe steam puffs (`4 fr`), A-button sparks (`3 fr`), red-hot pipe halo, CRT static snow (`3 fr`), tumbling loose bolt (`3 fr`) | **New.** |
| `FX-BURST-POP` | 06, 15 | 2-frame index-`7` flash, comic soot/sparkle cloud (`6 fr`), 5 spinning diamond gems (`3 fr`), fluttering cloth (`4 fr`), tiny soot smudge | **New.** |
| `FX-GEM-TRAILS` | 07 | 5 colour-coded comet arcs (`MOY64` indices `10`, `12`, `11`, `8`, `55`/`6`) + impact rings (`4 fr`) | **New.** |
| `FX-ZONE-BREAKS` | 07, 09, 12, 16 | Paint Peak live grey `pal()` sweep + receding drip (`3 fr`); Maze hedge slide (`4 fr`) + spinning guard-bot (`12×12`, `4 fr`); Cove reversed water scroll + tail-first fish (`4 fr`); Theatre marquee off-sweep + collapsing rings (`3 fr`); Valley spaghetti brick curl (`5 fr`) | **New** (Paint Peak drain uses zero extra bitmaps beyond the 3-frame drip accent). |
| `FX-GREY-SPLAT` | 10 | Grey camera-corner paint splat sticking & sliding down (`6 fr`) | **New.** |
| `FX-SHOCKWAVE-CLOUD` | 11 | Concentric sound-wave rings (`4 fr`) + falling bewildered pixel cloud squash-plop (`6 fr`) | **New.** |
| `FX-BLUEPRINT-ROLL` | 13 | Looping cyan-and-white unrolling scroll strip (`4 fr`) | **New.** |
| `FX-EMPTY-SOCKETS` | 14 | Drifting socket dust motes (`3 fr`) + hollow bezel glint (`2 fr`) | **New.** |
| `FX-MOY-BUBBLE` | 15 | Pop-in rounded pixel speech bubble (`4 fr`) with icon-only 5 gems + arrow right (zero text) | **New.** |
| `FX-MAP-PINS` | 16 | 5 blinking gem beacons (`4 fr`), Maze Meadow pulse ring (`6 fr`), hopping `8×8` Moy marker (**exists** in `docs/design/moy_island_characters/pixel_sprites.png`) | **Partially exists** (`8×8` Moy icon exists; beacons & pulse ring new). |

### Sounds (all **New** — zero spoken words)

| Group | Cue IDs & Descriptions | Shots |
|---|---|---|
| **Ambient** | `SFX-SURF` (soft morning sea wash), `SFX-BIRDS` (morning chirps + confused single chirp) | 01, 02 |
| **Terrace & Cloth** | `SFX-SQUEAK` (2× glass polish squeaks), `SFX-GLINT` (sparkle chime), `SFX-STOOL` (2× wood hops), `SFX-CLOTH-SHAKE` (soft *fwoof* soot shake), `SFX-STEPS` (light stone hops) | 02, 15 |
| **Game Machine** | `SFX-BTN-CLICK` (crisp arcade A press, pitch-escalating variants), `SFX-BOOT-SAG` (cheerful *ba-ding* drooping to sluggish hum), `SFX-DRIVE-CHUG` (slow load chug), `SFX-PIXEL-COUGH` (dry *khh-bep* + tiny *bloop* drop), `SFX-BURP` (wet brass burp), `SFX-STEAM-WHISTLE` (rising kettle whine + bolt rattle), `SFX-PFFFT-TINK` (tiny steam squeak + loose bolt drop), `SFX-BURST` (*KA-BOING-PFFWOOOSH* + 5 zone-timbre cork pops), `SFX-HATCH` (metal hatch clank), `SFX-WRENCH-TINK` (2× hollow socket taps) | 02–06, 13–14 |
| **Zone Breaks & Gags** | `SFX-ZOOOM` (2× doppler sneaker flybys + exit), `SFX-SKID` (rubber *SKRRRT!*), `SFX-DRAIN` (tub *glug-slurp*), `SFX-SHUFFLE` (hedge *clack-clack*), `SFX-REV-CHORD` (vinyl scratch → backwards wave + fish bloop), `SFX-POWER-DOWN` (*bwooop* into silence), `SFX-BOING-BRICK` (springy brick curl), `SFX-SPLAT-SQUEAK` (brush swish, wet splat, rubbery slide), `SFX-CLOUD-PLOP` (descending whistle + soft *plop*), `SFX-BLUEPRINT` (endless paper *FWIP-rrrrroll!*), `SFX-BUBBLE-POP` (warm UI pop), `SFX-BEACON-PING` (5 pitched map pings + Maze pulse chime) | 01, 04, 06–16 |
| **Non-verbal Vocalisations** | `VOX-ZIP-CHIRP` (curious *"Ooh?"*), `VOX-ZIP-EEP` (panicked *"Eep!"* + guilty squeak), `VOX-DOODLE-GASP` (scandalised gasp), `VOX-BOOM-ROAR` (giant comic *"BWAAA?!"*), `VOX-GRIM-GRUNT` (dry *"hmmph"*), `VOX-COG-SIGH` (puzzled *"hmmm…"*), `VOX-MOY-HUM` (determined *"mm-hm!"*) | 04, 06, 08, 10–15 |

### Music Cues (all **New**)

| Cue ID | Shots | Time | Musical Shape |
|---|---|---|---|
| `M1: Sunrise Theme` | 01–02 | `0.0–8.0 s` | Warm major marimba/kalimba & flute sunrise motif; ducks cleanly for Zip's flybys, bounces under Moy's polish, sags flat on sluggish boot. |
| `M2: Slow Load` | 03–04 | `8.0–14.0 s` | Dry ticking pizzicato that freezes dead during the loading-bar stall, then adds a tight nervous rimshot synced to Zip's accelerating foot-tap. |
| `M3: Overload Build` | 05 | `14.0–17.0 s` | Rising chromatic xylophone & synth flutter climbing in speed and pitch — **hard cutoff to total silence** at `17.0 s` (Shot 06 is intentionally tacet so the silent hold and five pitched cork-pops carry the rhythm). |
| `M4: Five Breaks` | 07 | `20.0–24.0 s` | Five `0.45 s`-spaced zone-timbre micro-stingers settling into a quiet muted bass pulse. |
| `M5: Guardian Montage` | 08–12 | `24.0–32.5 s` | Five quick-cut character micro-leitmotifs (snare flutter, backwards bass, angry oboe trill, silence-into-tuba blast, lone dry bassoon note). |
| `M6: Hero Resolve & Map` | 13–16 | `32.5–41.5 s+` | Quirky march for Cog (`32.5–34.5 s`), deflated slide on empty sockets (`35.0–36.5 s`), warm brave bell-and-lead motif for Moy (`37.0 s`), blooming into the looping island hub-map theme (`39.25 s+`). |

---

## 5. Open Questions for the Owner

1. **Shot 16 island map — dedicated centred `BG-ISLAND-MAP` or panned reuse of `BG-ISLAND-WIDE`?**
   In `docs/design/moy_island_look/screenshot_desk.png`, the five zones occupy
   the right half of the frame while Castle Hill sits left.
   - *Recommendation:* Author a dedicated centred `BG-ISLAND-MAP` (reusing the
     same zone landmarks and `MOY64` ramps) and transition cleanly into it from
     Shot 15, so every zone has generous touch/cursor room on the 2.8″ T-Deck
     when the child returns to the hub after each game.

2. **Doodle's grey camera splat in Shot 10 — plant the gag here or save it for Paint Peak?**
   `docs/design/moy_island_story_2026-12.md` makes Doodle painting the camera
   yellow a signature running gag.
   - *Recommendation:* Keep the *grey* splat in Shot 10. It gives four-year-olds
     a huge tactile laugh during the montage and makes Doodle's triumphant
     yellow splat in Paint Peak a funnier callback.

3. **Grim's pink plush bunny in Shot 12 — tease one peeking ear now or hold it until Maze Meadow?**
   The story notes the bunny is hidden worse in each of Grim's scenes.
   - *Recommendation:* Keep the tiny `12×12` peeking ear ducking behind the left
     hedge in Shot 12. It takes 4 frames, keeps Grim's faux-villain tone intact
     on first watch, and delights attentive kids and parents on rewatch.

4. **Close-up sprite scale (`48×48` hand/face sprites in Shots 05 & 14 vs integer-scaled `32×32`)?**
   Shots 05 (Zip mashing A) and 14 (Cog's wrench and goggles at the empty
   sockets) read far more crisply at `320×240` with dedicated close-up pixel
   art (~22 frames total) than with 2× zoomed sprites.
   - *Recommendation:* Author dedicated `48×48` close-up pixel sprites for Shots
     05 and 14 so every shot preserves uniform 1:1 native pixel scale across
     the diorama.

5. **Skip & replay behaviour for the 41.5 s cold open?**
   First-time kids should watch unhurriedly without accidentally cancelling it
   by mashing A (like Zip!), while returning players need quick access to the
   map.
   - *Recommendation:* Ignore accidental taps for the first `3.0 s` on initial
     launch, allow hold-B (or a quiet corner tap) to skip straight to Shot 16
     thereafter, and keep a small replay button on the island hub map.
