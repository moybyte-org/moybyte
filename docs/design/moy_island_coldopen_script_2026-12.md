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
- **Cadence:** **45.0 s** total runtime (**540 frames** on a 12 fps character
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
| **3. The Burst** | `17.0–21.0 s` | `4.0 s` | 06–07 | A dead-silent hold breaks into a spring-loaded cartoon burst; five gem trails leave Castle Hill and fan out across the bay in five directions. |
| **4. Consequence** | `21.0–40.0 s` | `19.0 s` | 08–14 | Five cause-and-effect zone shots — each gem streaks into frame, breaks its zone on impact, and triggers its guardian's reaction (Zip, Chill, Doodle, Boom, Grim); Cog arrives with wrench and endless blueprint and stops at five empty sockets. |
| **5. Call to Action** | `40.0–45.0 s` | `5.0 s` | 15–16 | Moy picks up the cloth, looks straight at the child with a picture-only "I'll go" bubble, and steps out; the island map opens with Maze Meadow pulsing. |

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
total **45.0 s** (Shot 16 holds live on the interactive map after `45.0 s`).

| # | Time (len) | Location | Framing & Camera | Action & Staging (L–R, eye-lines) | Sound & Music (no dialogue) | Lighting Beat | Art Needed (BG / Chars / FX) |
|---|---|---|---|---|---|---|---|
| **01** | `0.0–3.5 s` (`3.5 s`) | Castle Hill round stone terrace & Moy Island bay | **Wide establishing.** Raised 3/4 view of round stone terrace foreground-left, sun centre, all 5 zones across bay right. Gentle `4 px` parallax settle R→L (`0.0–2.0 s`), then lock. | Golden sunrise: birds glide, sea shimmers, Paint Peak drips, Chord Cove note-waves roll in, Foley marquee chases. At `1.5 s`, red **Zip** rockets across terrace foreground L→R leaving 3 smoke puffs. `0.4 s` peace. At `2.3 s`, Zip blasts back R→L faster, spinning a grass tuft. One bird halts mid-flap to peer down. | `M1: Sunrise Theme` (warm marimba + flute), soft surf, birds. `1.5 s`: sneaker *ZOOOM!* doppler; `0.4 s` quiet + bird chirp; `2.3 s`: higher reverse *ZOOOOM!* | **Morning Sunrise:** warm `morning` ramp, Bayer god rays, cycling water shimmer & 5 glowing crown gems. | **BG:** `BG-ISLAND-WIDE` (reworked terrace/machine over existing sky/sea/island). **Chars:** `zip_streak`. **FX:** `FX-AMBIENT-ISLAND`, `FX-SNEAKER-SMOKE`. |
| **02** | `3.5–8.0 s` (`4.5 s`) | Castle Hill round stone terrace | **Medium.** Round terrace foreground, Game Machine left-of-centre angled 3/4 right (5 crown gems gleaming, clean deck with joystick + chunky **A button**, wooden stool at base), stone steps & bay right. `0.5 s` gentle push-in, then static. | Tiny **Moy** (right of stool, facing left) rubs lower CRT bezel with cream-and-gold cloth (*squeak-squeak*), leans back beaming at a fresh glint. Moy sets cloth neatly beside stool, hops up onto stool (`2` eager bounces), looks up at screen, and gives the **A button** one polite tap. | `M1` playful pluck. Two cheerful cloth squeaks, sparkle *ding*, two wooden stool clacks, crisp single *click* on A, hopeful boot *ba-ding!* sagging into a low sluggish hum. | **Morning Sunrise** + soft cyan CRT wake glow on Moy's face; crown gems cycle calmly. | **BG:** `BG-TERRACE-MED`. **Chars:** `moy_polish`, `moy_stool_climb`, `moy_tap_a`. **FX:** `FX-SPARKLE-GLINT`, **REUSE** `FX-AMBIENT-ISLAND` (distant birds/shimmer). |
| **03** | `8.0–11.5 s` (`3.5 s`) | Game Machine CRT screen | **Close-up / Insert.** CRT fills safe box inside rounded stone bezel; faint crown-gem reflection at top rim, tiny power LED bottom-left. Camera static. | Dark-blue boot screen: tiny Moy icon above a chunky progress bar + 4-frame dot spinner (zero text). Bar crawls `2 px` right (`8.0–8.8 s`), stalls dead (`8.8–9.5 s`), shudders, **coughs a stray pixel** that pops out and plops off-screen (`9.5–10.5 s`), slips `1 px` back, then wheezes `1 px` right (`10.5–11.5 s`). In bottom bezel reflection, Moy's eyes look up and blink happily. | `M2: Slow Load` sparse ticking pizzicato. Slow drive *chug… chug…* (`0.7 s` dead pause), dry glitch cough (*khh-bep!*) + tiny *bloop* drop, weary *chug*. | **CRT Cyan Focus:** cyan screen light dominates; bezel catches warm sunrise rim; 1-frame dim dip on the pixel cough. | **BG:** `BG-CRT-CU`. **Chars:** `moy_bezel_eyes`. **FX:** `FX-LOAD-BAR`. |
| **04** | `11.5–14.0 s` (`2.5 s`) | Castle Hill round stone terrace | **Medium two-shot.** Same terrace frame as Shot 02; Moy on stool centre-left, open landing lane right. Brief `2 px` recoil left on Zip's skid. | Moy nods happily looking left-up at the crawling screen. At `11.7 s`, **Zip** skids in from right in sneaker smoke, halting right beside Moy's stool, leaning forward eager to play. Zip eyes the bar (`12.1 s`), glances left at patient Moy, looks back up. Zip's red sneaker taps faster (`12.5–13.5 s`: *tap… tap… tap-tap-tap!*) as smoke curls higher. Eye twitch (`13.5 s`); Zip locks down-left onto the **A button**. | Loud rubber *SKRRRT!* skid + curious chirp (*"Ooh?"*). Accelerating sneaker taps sync with `M2` adding a tight nervous rimshot. | **Morning Sunrise** + stuttering cyan CRT glow on both characters (foreshadowing sick hardware). | **BG:** **REUSE** `BG-TERRACE-MED`. **Chars:** `moy_wait_happy`, `zip_skid`, `zip_foot_tap`. **FX:** **REUSE** `FX-SNEAKER-SMOKE`, **REUSE** `FX-AMBIENT-ISLAND`. |
| **05** | `14.0–17.0 s` (`3.0 s`) | Game Machine control deck | **Tight Insert.** Chunky **A button** centre-left on stone deck, lower CRT corner top-left, brass pipes left edge. Static for 2 taps, then escalating shake `1 px → 2 px → 3 px`. | Zip reaches from right glancing up-left at the CRT: **Stage 1** (`14.0–14.6 s`) two deliberate taps (*clack… clack*); **Stage 2** (`14.6–15.4 s`) four brisk hits — machine lets out a wet brass *burp!* and steams; **Stage 3** (`15.4–17.0 s`) manic 1-frame double-smear blur! A button sparks, brass pipes glow red-hot, CRT snows; **Moy's** wide worried eyes lean in bottom-left staring right-up at Zip's hand. | *Clack… clack… clack-clack-clack-clack-TAKATAKATAKATAKA!* Wet metallic *BURP!*, rising steam-kettle whistle, rattling bolts, frantic rising chromatic synth (`M3: Overload Build`). | **Overload Flicker:** hot red/orange pipe halo (`TINT_RED`) strobing against manic cyan/magenta CRT static. | **BG:** `BG-DECK-CU`. **Chars:** `zip_mash_cu`, `moy_worry_peek`. **FX:** `FX-OVERLOAD`. |
| **06** | `17.0–20.0 s` (`3.0 s`) | Castle Hill round stone terrace | **Medium-wide.** Same terrace plane as Shot 02 framed slightly higher so crown & launch sky stay inside safe box. Dead static during hold, `4 px` decaying shake on burst. | `17.0–17.75 s` **(The Beat):** Total freeze. Machine bulged `2 px`, Zip's finger `2 px` over A, Moy wide-eyed; both stare straight up at the crown. Tiny *"...pffft"* squeak (`17.45 s`); one loose bolt drops (*tink*). `17.75–18.85 s` **(The Burst):** 2-frame white-gold flash, fizzy cartoon smoke puff, **five gems pop from crown** like champagne corks (`pop-pop-pop-pop-POP!`) launching upward-right. Moy tumbles gently off stool onto grass; cloth flutters down. `18.85–20.0 s`: Zip stares at empty crown, gulps, and **bolts off right** in sneaker smoke. | **Music tacet.** `0.75 s` hard dead silence, then mouse-sized *pffft* + bolt *tink*. Layered comic *KA-BOING-PFFWOOOSH!* + 5 pitched cork-pops (one per zone timbre), soft grass thud, panicked *"Eep!"* + *ZOOOM!* | **Overheat → Flash → Power-Out Dim:** hot tint (`0.75 s`) → 2-frame `MOY64` index `7` flash → sudden drop to authored cool muted **power-out dim**; CRT dead black with lazy smoke curl. | **BG:** **REUSE** `BG-TERRACE-MED` (power-out dim ramp + dead CRT overlay). **Chars:** `moy_freeze_tumble`, `zip_freeze_bolt`, **REUSE** `zip_streak` (exit bolt). **FX:** `FX-BURST-POP`, **REUSE** `FX-OVERLOAD` (bolt/steam), **REUSE** `FX-SNEAKER-SMOKE`. |
| **07** | `20.0–21.0 s` (`1.0 s`) | Moy Island bay panorama | **Wide connecting beat.** Exact Shot 01 framing; static camera. | Five bright colour-coded gem trails launch out of Castle Hill's empty crown and **fan apart L→R across the muted bay** toward all five intact zones (yellow high toward Peak, black/silver toward Meadow, blue toward Cove, green toward Theatre, red toward Valley), cutting at peak five-way separation before any gem lands. | `M4: Five Trails` — five staggered, bright arching whistles pitched to Shot 06's five cork-pop notes, sweeping outward across the bay. | **Power-Out Dim:** sunrise rays gone, cool slate-lavender sky; five bright emissive comet trails pop cleanly over the dimmed bay. | **BG:** **REUSE** `BG-ISLAND-WIDE` (power-out dim ramp, all 5 zones still intact). **Chars:** none. **FX:** `FX-GEM-TRAILS`. |
| **08** | `21.0–23.75 s` (`2.75 s`) | Brick Valley (gatehouse & bridge) | **Medium.** Intact straight terracotta brick road stretching across frame, gatehouse left, stone shoulder foreground. Static, then `2 px` impact shake (`21.7–21.92 s`). | **Zip** finishes skidding in L→R from the Castle Hill bridge onto the right shoulder (`21.0–21.28 s`), catching breath in fading sneaker smoke (no double streak). At `21.4–21.7 s`, the **red gem** streaks down from upper-left — Zip snaps eyes up-left — and slams into the road left-of-centre (`21.7 s`): the straight bricks ripple L→R and peel up into bouncy **spaghetti coils** (`21.7–22.3 s`), lodging the pulsing red gem in a coil left. Zip flinches (`21.7–21.95 s`), then holds a wide-eyed **guilty stare** darting left at the coiled bricks and red gem with a sliding sweatdrop (`22.25–23.75 s`). | Brief finishing *skrrt* (`21.02 s`), descending whistle (`21.38 s`), impact thud + rubbery brick-curl *BOIOIOING!* (`21.7 s`), `M5: Zip` light snare flutter, tiny guilty descending squeak (*"Uh-oh…"* intonation, `22.65 s`). | **Dim Overcast:** cool muted Brick Valley ramp; bright 2-frame impact core on strike, pulsing red gem in coils. | **BG:** `BG-VALLEY` (intact road state). **Chars:** **REUSE** `zip_skid`, `zip_guilty_stare`. **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (live brick spaghetti ripple), **REUSE** `FX-SNEAKER-SMOKE`. |
| **09** | `23.75–26.5 s` (`2.75 s`) | Chord Cove (crescent beach & rock) | **Medium.** Sandy rock centre-left, musical-staff turquoise bay sweeping right, crescent beach bottom. Static, with crisp `2 px` micro-shake on splash (`24.5–24.67 s`). | Intact cove (`23.75–24.5 s`): notes and waves glide **forwards** R→L toward shore and a tiny pixel fish swims nose-first left; **Chill** lounges on the rock in giant shades facing down-right, tapping one foot. At `24.2–24.5 s`, the **blue gem** streaks down from upper-left and splashes into the sand bottom-right (`24.5 s`): notes jerk dead and **reverse direction** scrolling L→R out to sea, and the pixel fish halts and swims **tail-first backwards** right past Chill's head (`24.6–26.35 s`). Chill **never looks up or back** — pauses one tap on the scratch, locks onto the backwards groove, and gives one unfazed cool nod (`25.45–25.85 s`). | Two mellow forwards bass notes + inward wave wash (`23.78 s`), descending whistle (`24.18 s`), splash + vinyl scratch (`24.5 s`), `M5: Chill` 2-note backwards bass groove + reverse water slosh + tiny reversed fish *bloop* (`25.45 s`). | **Dim Overcast:** cool muted cove ramp; blue impact flash ring, then crisp cyan highlight glint across Chill's dark shades. | **BG:** `BG-COVE`. **Chars:** `chill_unbothered`. **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (forwards→backwards staff & fish flip). |
| **10** | `26.5–30.0 s` (`3.5 s`) | Paint Peak (foothill & paint slope) | **Medium.** Paint Peak mountain behind, spilled paint puddle foreground, empty metal bucket right. Static, with `2 px` bucket-clang shake (`27.15–27.35 s`). | Opens in **full vivid colour** (`26.5–27.15 s`): bright yellow **Doodle** (pink beret, paint brush) beams happily at the colourful mountain. At `26.88–27.15 s`, the **yellow gem** streaks down from upper-left and clangs straight into the bucket right (`27.15 s`): a live top-to-bottom **bath-drain sweep** (`27.15–27.9 s`) pulls every colour out of the mountain, puddle, and **straight down Doodle's body** into flat stone-grey (only the fallen yellow gem holds bright yellow). Now completely grey, Doodle checks own grey belly (`27.9–28.35 s`), gasps in horror as beret pops up (`28.35–28.75 s`), glares dead-centre into the camera (`28.75–29.15 s`), and whips the brush forward (`28.98 s`) — flinging a **grey paint splat** onto the upper-right lens corner that sticks `0.4 s` (`29.15–29.55 s`) and squeaks cleanly off-frame (`29.55–29.95 s`). | Bright playful pluck (`26.54 s`), descending whistle (`26.86 s`), metallic bucket *CLANG!* + tub-drain *glug-slurp!* (`27.15–27.88 s`), `M5: Doodle` squeaky indignant oboe trill (`27.95 s`), scandalised gasp (`28.35 s`), angry brush *SWISH!* (`28.98 s`), wet *SPLAT!* (`29.15 s`), rubbery window-wiper *squeeeak* slide (`29.55 s`). | **Full Colour → Live Bath-Drain → Drained Monochrome:** saturated peak sweeps top-to-bottom via live `pal()` saturation-0 grey ramp over Paint Peak & Doodle; only the yellow gem keeps its warm emissive glow. | **BG:** `BG-PEAK` (colour → live grey `pal()` sweep). **Chars:** `doodle_grey_fury` (colour → live grey `pal()` swap). **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (bath-drain line & receding drips), `FX-GREY-SPLAT`. |
| **11** | `30.0–33.25 s` (`3.25 s`) | Foley Theatre (front entrance) | **Medium.** Emerald-green Art-Deco theatre facade, marquee bar, red stage curtains centre. `2 px` impact shake (`30.65–30.85 s`), static through silence, then hard `4 px` vertical/horizontal shake on bellow (`31.75–32.35 s`). | Opens **brightly lit and lively** (`30.0–30.65 s`): chasing yellow marquee bulbs, rooftop sound rings pulsing. At `30.38–30.65 s`, the **green gem** streaks down from upper-left and slams beside the doorway left (`30.65 s`): marquee bulbs pop dark L→R, sound rings collapse dead, and the theatre drops into **total dead silence** (`30.95–31.45 s`). Red curtains part (`31.12 s`); **Boom** pops out (`31.18 s`), looks up at the unlit marquee, puffs cheeks huge (`31.45–31.75 s`), and bellows forward-outward (`31.75–32.35 s`) — headphones vibrating off ears, concentric pixel shockwaves blasting outward — until a bewildered pixel **cloud literally drops from top-of-frame** (`32.35–32.65 s`) and *PLOPS!* flat onto the theatre roof (`32.65 s`). Boom blinks straight upward at it (`32.65–33.25 s`). | Lively theatre chime (`30.02 s`), descending whistle (`30.36 s`), impact + power-down *bwooop!* (`30.65 s`) snapping to `0.5 s` **dead vacuum silence** (`30.95–31.45 s`), deep cartoon inhale (`31.45 s`), massive comic *"BWAAA?!"* + brass blast (`31.75 s`, `M5: Boom`), airy descending whistle (`32.35 s`), soft pillowy *PLOP!* (`32.65 s`). | **Lit Warm Marquee → Dim Overcast + Rim Flash:** warm lit theatre snaps dark on impact into cool overcast; brief bright rim-flash pulses on the shockwave rings. | **BG:** `BG-THEATRE` (lit → unlit marquee state). **Chars:** `boom_bellow`. **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (marquee off-sweep & collapsing rings), `FX-SHOCKWAVE-CLOUD`. |
| **12** | `33.25–36.0 s` (`2.75 s`) | Maze Meadow (obsidian hedge arch) | **Medium.** Code-block hedges filling frame, obsidian-keystoned arch centre-right, stone path bottom-left. Crisp `1 px` micro-shake on impact (`33.7–33.87 s`), then static. | Instant quiet (`33.25 s`). Orderly aligned hedges and a calm guard-bot rolling straight along the left hedge (`33.25–33.7 s`). At `33.43–33.7 s`, the **obsidian gem** streaks down from upper-left and lands cleanly on the stone path bottom-left (`33.7 s`): hedges **clack-shuffle sideways** (`33.7–34.1 s`) into a scrambled jumble and the guard-bot jerks into tight dizzy circles. **Grim** steps calmly out of the hedge arch (`34.25–34.6 s`) facing left at the chaos, holds **`0.5 s` deadpan** (`34.6–35.1 s`), cracks a tiny satisfied smirk with a brisk nod (`35.1–35.5 s`), turns smoothly, and ducks straight back inside (`35.5–36.0 s`). Behind the far-left hedge corner, one tiny **pink plush bunny ear** peeks right (`34.9–35.8 s`) and hastily ducks down. | Instant quiet drop from Boom! Quiet obsidian whistle (`33.42 s`), dry stone *tink* + hedge-shuffle *clack-clack!* (`33.7–33.94 s`), `M5: Grim` lone dry low bassoon note (`34.28 s`), soft spinning-bot whirr, deadpan dry vocal grunt (*"hmmph"*, `35.15 s`), neat turn, tiny muffled bunny squeak (`35.55 s`). | **Dim Overcast:** cool slate shadows accentuating Grim's hood silhouette, bright yellow eyes, and silver-rimmed obsidian gem. | **BG:** `BG-MEADOW` (neat → scrambled hedge state). **Chars:** `grim_approve_exit`, `grim_bunny_peek`. **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (hedge clack-shuffle + patrol→spinning guard-bot). |
| **13** | `36.0–38.5 s` (`2.5 s`) | Castle Hill round stone terrace | **Medium.** Same terrace plane as Shot 02/06; Game Machine left (dim, faint smoke wisp), Moy centre-right near fallen cloth. Static camera. | **Cog** strides briskly in from screen left facing right with wrench over shoulder, pauses centre-left, and flicks open a rolled **blueprint** — it shoots straight L→R across the terrace past Moy's feet (Moy glances down blinking) and **keeps unrolling endlessly off screen right**! Cog turns left-up to the machine, flips open its crown hatch — and **freezes rigid** staring inside. | `M6: Cog March` quirky ticking pizzicato. Confident paper *FWIP-rrrrrrroll!* continuing off-screen, metal hatch *CLANK-creak*, abrupt musical stop! | **Power-Out Dim:** cool muted terrace lighting; dead CRT; faint twilight rim on terrace stones. | **BG:** **REUSE** `BG-TERRACE-MED` (dim ramp + open crown hatch overlay). **Chars:** `cog_march_blueprint`, `cog_open_freeze`, **REUSE** `moy_wait_happy`. **FX:** `FX-BLUEPRINT-ROLL`. |
| **14** | `38.5–40.0 s` (`1.5 s`) | Game Machine crown arch | **Close-up / Insert.** Curved stone arch fills frame showing **five dark, hollow, sooty diamond sockets** (L–R matching the 5 missing gems). Static camera. | `38.5–39.0 s`: A wisp of dust drifts from the centre socket; Cog's silver wrench enters bottom-left and taps the empty metal rim (*tink-tink!* — hollow ring). `39.0–40.0 s` (`1.0 s` hold): **Cog's** orange goggles rise into lower-left peering up-right across all five dark holes, then shoulders slump with a puzzled head-shake. | Deflated downward trombone/synth slide (`M6` transition). Two hollow metallic *tink-tink!* echoes, quiet Cog sigh (*"hmmm…"*). | **Deep Shadow Insert:** dim stone bezel; faint cool rim highlights inside the five empty sockets so every hollow diamond reads clearly at `320×240`. | **BG:** `BG-CROWN-CU`. **Chars:** `cog_wrench_slump_cu`. **FX:** `FX-EMPTY-SOCKETS`. |
| **15** | `40.0–42.75 s` (`2.75 s`) | Castle Hill round stone terrace | **Medium-close.** Lower terrace foreground reframed tighter from Shot 02/13: Cog stepping back puzzled far-left, Moy centre, stone steps descending toward the broken bay on right. Static camera. | **Moy** bends down, picks up the fallen polishing cloth, gives it one brisk shake (tiny soot puff!), and tucks it neatly. Moy turns **straight to the camera** (direct eye contact), gives a small determined shrug and nod as a **picture-only speech bubble** pops up (5 gem dots + arrow right toward the island, zero text). Moy hops briskly right toward the castle steps, glancing back once with a warm smile. | Soft cloth *fwoof!* shake. Warm, brave simple melody enters (`M6: Hero Resolve` — clear bell + warm square lead). Bright bubble *pop!*, cheerful Moy hum (*"mm-hm!"*), light stone footsteps. | **Hopeful Clearing:** subtle authored shift — clouds thin slightly along the horizon, putting a gentle warm highlight on Moy's lavender face and the steps ahead. | **BG:** **REUSE** `BG-TERRACE-MED` (tighter crop/reframe on lower terrace & steps). **Chars:** `moy_pickup_shrug`, `moy_step_off`, **REUSE** `cog_open_freeze` (slumped idle left). **FX:** `FX-MOY-BUBBLE`, **REUSE** `FX-BURST-POP` (tiny soot puff). |
| **16** | `42.75–45.0 s` (`2.25 s`, then holds live) | Moy Island map | **Wide / Overhead Hub Map.** Brisk `0.4 s` dissolve/pan into full centred Moy Island map showing all five broken zones cleanly inside safe box. Static live hold after `45.0 s`. | All five broken zones sit visible across the island. Five bright colour-coded gem beacons blink rhythmically where each gem landed (yellow Peak, black/silver Meadow, blue Cove, green Theatre, red Valley). Four beacons soften slightly as **Maze Meadow** swells into a bright golden-white **pulse** with a tiny hopping Moy marker — ready for the child's first press. | `M6` blooms seamlessly into the looping island-map theme; five soft pitched beacon pings (matching Shot 06's five cork-pop pitches!), settling on Maze Meadow's gentle inviting chime. | **Broken Island Hub:** muted broken-zone palettes making the five blinking gem beacons and pulsing Maze Meadow beacon pop with unmistakable contrast. | **BG:** `BG-ISLAND-MAP` (reuses zone landmarks & broken `MOY64` ramps from `BG-ISLAND-WIDE`). **Chars:** none (`8×8` Moy marker in `FX-MAP-PINS`). **FX:** `FX-MAP-PINS`, **REUSE** `FX-ZONE-BREAKS` (ambient loops). |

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
- **Shot 11 (`30.95–31.45 s`, `0.5 s` blackout vacuum before Boom's inhale):**
  Cutting Foley Theatre's lively marquee chase to total dead silence on the
  green gem's power-down *bwooop* lets the eerie quiet register before Boom
  pops through the curtains and explodes into the reel's loudest roar.
- **Shot 12 (`34.6–35.1 s`, `0.5 s` deadpan on Grim):** Following Boom's
  loudest shot in the reel (`Shot 11`), dropping immediately to crisp quiet
  (dry hedge *clack-clack!* and soft bot whirr) and holding half a second on
  Grim's unblinking stare before the dry *"hmmph"* makes the volume drop hit
  twice as hard.
- **Shot 14 (`39.0–40.0 s`, `1.0 s` empty-socket beat):** Gives a four-year-old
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
- **Cause and effect in one shot (Shots 07–12):** Shot 07 (`1.0 s`) establishes
  *five gems, five directions* over the bay without spoiling any breakage at
  tiny distance. Each guardian shot (`08–12`) then opens intact, lands its gem
  live in frame, breaks the environment on impact, and delivers the guardian's
  reaction immediately — so a four-year-old connects *gem + zone + guardian*
  in one breath, while adults catch the intact-to-reversed fish flip, live
  bath-drain colour sweep across Doodle, and lights-out marquee drop.
- **Montage energy pendulum (Shots 08–12):** Alternate high and low energy so
  no two adjacent shots repeat a rhythm: bouncy spaghetti road + guilty stare
  (**Zip**, with no repeated double-streak) → flat zero unfazed nod (**Chill**)
  → vivid colour bath-drain + outraged fourth-wall grey camera splat (**Doodle**,
  given `3.5 s` so gasp, glare, and splat wipe all read cleanly) → blackout
  vacuum into peak volume + falling cloud (**Boom**) → icy quiet hedge shuffle +
  deadpan *"hmmph"* + hidden pink bunny ear (**Grim**).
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
| `BG-ISLAND-WIDE` | Shots 01, 07 | `384×240` (9 layers + light maps) | **Partially exists — rework terrace/machine:** `01_sky.png`, `02_sun.png`, `03_distant_sea.png`, `04_far_island.png`, `05_near_island.png`, `09_foreground.png` exist in `docs/design/moy_island_look/layers/`. Rework `06_castle_hill.png` (raised 3/4 round stone terrace) and `07_game_machine.png` (remove red button pedestal; highlight deck A button). Shot 07 reuses the dim ramp with all 5 zones still intact. |
| `BG-TERRACE-MED` | Shots 02, 04, 06, 13, 15 | `384×240` (layered + dead-CRT & open-hatch overlays) | **New** (adapts reworked `06_castle_hill` + `07_game_machine` at medium terrace framing; reused across 5 shots). |
| `BG-CRT-CU` | Shot 03 | `384×240` | **New** (stone CRT bezel frame + recessed screen aperture). |
| `BG-DECK-CU` | Shot 05 | `384×240` | **New** (tight control deck with hero A button, joystick edge, lower CRT corner, left brass pipes). |
| `BG-CROWN-CU` | Shot 14 | `384×240` | **New** (close-up stone crown arch with 5 dark hollow diamond sockets). |
| `BG-VALLEY` | Shot 08 | `384×240` | **New** (Brick Valley gatehouse & road bed authored intact so `FX-ZONE-BREAKS` curls the bricks live; reusable for Brick Valley intro & ending). |
| `BG-COVE` | Shot 09 | `384×240` | **New** (Chord Cove rock outcrop & musical-staff bay strip supporting forward and reversed wave/note scroll; reusable for Chord Cove intro & ending). |
| `BG-PEAK` | Shot 10 | `384×240` | **New** (authored in full colour and swept top-to-bottom via live grey `pal()` ramp on gem impact; reusable for Paint Peak intro & ending). |
| `BG-THEATRE` | Shot 11 | `384×240` | **New** (Foley Theatre exterior with lit→unlit marquee overlay & curtains; reusable for Foley Theatre intro & ending). |
| `BG-MEADOW` | Shot 12 | `384×240` | **New** (Maze Meadow obsidian arch & shiftable hedge walls moving from aligned to scrambled on impact; reusable for Maze Meadow intro & ending). |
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
| **Zip** | `zip_streak` | 01, 06 | `32×32` | 4 fr | **New** (pixel adaptation of sprint pose in `docs/design/moy_island_characters/zip.svg`). |
| **Zip** | `zip_skid` | 04, 08 | `32×32` | 6 fr | **New** (pixel adaptation of skid pose in `docs/design/moy_island_characters/zip.svg`; Shot 08 opens on single braking halt). |
| **Zip** | `zip_foot_tap` | 04 | `32×32` | 6 fr | **New** (accelerating foot-tap + eye twitch; ref `zip.svg` wait pose). |
| **Zip** | `zip_mash_cu` | 05 | `48×48` | 10 fr | **New** (3 fr test tap, 3 fr brisk hit, 4 fr manic double-smear cycle). |
| **Zip** | `zip_freeze_bolt` | 06 | `32×32` | 9 fr | **New** (hovering-finger freeze, shock recoil, gulp, ignite bolt). |
| **Zip** | `zip_guilty_stare` | 08 | `32×32` | 6 fr | **New** (impact flinch, darting guilty eyes, side-glance + sweatdrop). |
| **Chill** | `chill_unbothered` | 09 | `32×32` | 6 fr | **New** (lounging rock groove — brief tap pause on scratch, resumes backwards + cool nod; ref `docs/design/moy_island_characters/chill.svg`). |
| **Doodle** | `doodle_grey_fury` | 10 | `32×32` | 15 fr | **New** (happy paint dab in colour, startle during live top-down grey `pal()` drain, check grey belly, horror gasp, glare, camera brush-whip; ref `docs/design/moy_island_characters/doodle.svg`). |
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
| `FX-GEM-TRAILS` | 07–12 | 5 wide bay fanning comet arcs (`MOY64` indices `10`, `12`, `11`, `8`, `55`/`6`) + medium-scale incoming streaks, impact cores & rings (`4 fr`) | **New.** |
| `FX-ZONE-BREAKS` | 08–12, 16 | Valley live flat→spaghetti brick curl ripple (`6 fr`); Cove forwards→backwards staff & fish flip (`5 fr`); Peak live top-to-bottom grey `pal()` bath-drain front + receding drips (`4 fr`); Theatre marquee bulbs off-sweep & collapsing rooftop rings (`4 fr`); Meadow aligned→scrambled hedge clack-slide (`4 fr`) + patrol→spinning guard-bot (`12×12`, `4 fr`); ambient broken loops for Shot 16 | **New** (Paint Peak drain sweeps the existing colour art with zero extra full-screen bitmaps). |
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
| **Zone Breaks & Gags** | `SFX-ZOOOM` (2× doppler sneaker flybys + exit), `SFX-SKID` (rubber *SKRRRT!*), `SFX-GEM-WHISTLE` (bay split fan + 5 incoming zone whistles), `SFX-BOING-BRICK` (springy brick curl), `SFX-REV-CHORD` (splash + vinyl scratch → backwards wave + fish bloop), `SFX-DRAIN` (bucket *CLANG!* + tub *glug-slurp!*), `SFX-POWER-DOWN` (*bwooop* into dead silence), `SFX-SHUFFLE` (dry stone *tink* + hedge *clack-clack!*), `SFX-SPLAT-SQUEAK` (brush swish, wet splat, rubbery slide), `SFX-CLOUD-PLOP` (descending whistle + soft *plop*), `SFX-BLUEPRINT` (endless paper *FWIP-rrrrroll!*), `SFX-BUBBLE-POP` (warm UI pop), `SFX-BEACON-PING` (5 pitched map pings + Maze pulse chime) | 01, 04, 06–16 |
| **Non-verbal Vocalisations** | `VOX-ZIP-CHIRP` (curious *"Ooh?"*), `VOX-ZIP-EEP` (panicked *"Eep!"* + guilty squeak), `VOX-DOODLE-GASP` (scandalised gasp), `VOX-BOOM-ROAR` (giant comic *"BWAAA?!"*), `VOX-GRIM-GRUNT` (dry *"hmmph"*), `VOX-COG-SIGH` (puzzled *"hmmm…"*), `VOX-MOY-HUM` (determined *"mm-hm!"*) | 04, 06, 08, 10–15 |

### Music Cues (all **New**)

| Cue ID | Shots | Time | Musical Shape |
|---|---|---|---|
| `M1: Sunrise Theme` | 01–02 | `0.0–8.0 s` | Warm major marimba/kalimba & flute sunrise motif; ducks cleanly for Zip's flybys, bounces under Moy's polish, sags flat on sluggish boot. |
| `M2: Slow Load` | 03–04 | `8.0–14.0 s` | Dry ticking pizzicato that freezes dead during the loading-bar stall, then adds a tight nervous rimshot synced to Zip's accelerating foot-tap. |
| `M3: Overload Build` | 05 | `14.0–17.0 s` | Rising chromatic xylophone & synth flutter climbing in speed and pitch — **hard cutoff to total silence** at `17.0 s` (Shot 06 is intentionally tacet so the silent hold and five pitched cork-pops carry the rhythm). |
| `M4: Five Trails` | 07 | `20.0–21.0 s` | Five fanned, pitched arching gem whistles sweeping across the bay into the first zone arrival. |
| `M5: Five Breaks & Guardians` | 08–12 | `21.0–36.0 s` | Five cause-and-effect zone beds — each opens briefly on intact ambient, snaps on gem impact + zone-break stinger, and rides its guardian micro-leitmotif (snare flutter, backwards bass, angry oboe trill, blackout-into-tuba blast, lone dry bassoon note). |
| `M6: Hero Resolve & Map` | 13–16 | `36.0–45.0 s+` | Quirky march for Cog (`36.0–38.0 s`), deflated slide on empty sockets (`38.5–40.0 s`), warm brave bell-and-lead motif for Moy (`40.5 s`), blooming into the looping island hub-map theme (`42.75 s+`). |

---

## 5. Decisions (owner, 2026-12-03)

1. **Dedicated centred island map for Shot 16:** Shot 16 transitions into a
   dedicated centred `BG-ISLAND-MAP` (reusing zone landmarks and `MOY64` ramps
   from `BG-ISLAND-WIDE`) rather than panning the wide terrace scene, giving
   all five zones generous target room on the 2.8″ T-Deck.
2. **Doodle's grey splat stays in Shot 10:** Doodle flings a grey paint splat
   onto the lens in Shot 10; the triumphant yellow camera splat in Paint Peak
   plays as its callback.
3. **Grim's bunny ear peeks in Shot 12:** One tiny `12×12` pink plush bunny
   ear peeks from behind the left hedge and ducks back down in Shot 12.
4. **Dedicated `48×48` close-up sprites for Shots 05 and 14:** Shots 05 (Zip
   mashing A, Moy peeking) and 14 (Cog's wrench and goggles at the empty
   sockets) use dedicated `48×48` close-up sprites rather than 2×-zoomed
   `32×32` sprites, preserving 1:1 native pixel scale across every shot.
5. **Skip behaviour (hold any button for 1 s, no dead time):** Holding any
   button for `1.0 s` fills a short on-screen hold ring and skips straight to
   the Shot 16 island map. There is no lockout or dead time at the start of
   the cold open (earlier owner decision, recorded 2026-12-03).
6. **Cause-and-effect consequence shots (Round 1 restructure, owner 2026-12-03):**
   The old `4.0 s` wide panorama of all five gems landing is replaced by a brief
   `1.0 s` bay split beat (Shot 07: five trails leaving Castle Hill in five
   directions), and each guardian shot (`08–12`) now opens intact, lands its
   gem in frame, breaks the zone on impact, and plays the guardian's in-character
   reaction in one shot (no repeated double-streak in Zip's shot; Boom → Grim
   pairing and Cog's `1.0 s` empty-socket beat preserved; total runtime
   `45.0 s` / `540 frames`).
