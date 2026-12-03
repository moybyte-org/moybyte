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
- **Cadence:** **46.75 s** total runtime (**561 frames** on a 12 fps character
  grid; camera pans, shakes, particles, and palette cycling update at native
  display cadence).

---

## 1. Logline & Beats

**Logline:** On a golden sunrise overlooking Moy Island, tiny caretaker Moy
polishes the Game Machine on the castle's round stone terrace, slings the cloth
over a shoulder, and politely taps A to play, only for the machine's loading
bar to crawl, stall, and cough a pixel; impatient Zip skids in and mashes the A
button into a manic blur until the overloaded machine pops its five crown gems
across the island, breaking every zone in its guardian's own silly way while
the guardians look guilty, shrug, fume, roar silently, or smirk — leaving
lonely Moy by the dim machine as Cog arrives, counts the five empty sockets one
by one, and slumps, until tiny Moy picks up the cloth and steps out to bring
the gems home.

| Beat | Time | Length | Shots | Story turn |
|---|---|---|---|---|
| **1. Setup** | `0.0–7.0 s` | `7.0 s` | 01–02 | Sunrise peace, Zip's unprompted double-pass gag, tiny Moy polishing the Game Machine, slinging the cloth over a shoulder, and tapping A to play. |
| **2. Escalation** | `7.0–15.25 s` | `8.25 s` | 03–05 | The struggling loading bar stalls and coughs a pixel; Zip skids in, taps a smoking sneaker, and mashes A into overload. |
| **3. The Burst** | `15.25–19.75 s` | `4.5 s` | 06–07 | A `1.25 s` fake-out hold breaks into a staggered spring-loaded burst (gems pop first, then Moy tumbles with the cloth, then Zip gulps and bolts); five gem trails fan out across the bay in five directions. |
| **4. Consequence** | `19.75–40.0 s` | `20.25 s` | 08–14 | Five cause-and-effect zone shots — each gem streaks into frame, breaks its zone live on impact, and triggers its guardian's reaction (Zip, Chill, Doodle, silent Boom, Grim); Moy sits alone by the dim machine until Cog arrives with an endless blueprint and taps all five empty sockets L→R. |
| **5. Call to Action** | `40.0–46.75 s` | `6.75 s` | 15–16 | Under the dimmed empty crown, Moy picks up and shakes the cloth, makes direct eye contact, pops the picture-only "I'll go" bubble, and hops out; the island map opens with Maze Meadow pulsing. |

**Staging rule (180° screen direction):** Castle Hill's round stone terrace
sits left; Moy Island stretches across the bay to the right. Moy works from
right of the Game Machine facing left and exits right down the castle steps.
Zip arrives from the right (Brick Valley bridge) and bolts back right. Gems
launch left-to-right. Cog arrives from the left so the blueprint unrolls
left-to-right across the terrace and off the right frame edge. Crown gems sit
left-to-right in the unified canonical montage order: **red** (Zip / Brick
Valley), **blue** (Chill / Chord Cove), **yellow** (Doodle / Paint Peak),
**green** (Boom / Foley Theatre), and **obsidian-black** in silver bezel (Grim
/ Maze Meadow). The same left-to-right order drives Shot 06's five cork pops,
Shot 07's trail stagger, Shots 08–12, Shot 14's five wrench taps, Shot 15's
bubble dots, and Shot 16's five beacon pings.

---

## 2. Shot List

Every duration is an exact multiple of 3 frames at 12 fps (`0.25 s`). Shots
total **46.75 s** (Shot 16 holds live on the interactive map after `46.75 s`).

| # | Time (len) | Location | Framing & Camera | Action & Staging (L–R, eye-lines) | Sound & Music (no dialogue) | Lighting Beat | Art Needed (BG / Chars / FX) |
|---|---|---|---|---|---|---|---|
| **01** | `0.0–3.5 s` (`3.5 s`) | Castle Hill round stone terrace & Moy Island bay | **Wide establishing.** Raised 3/4 view of round stone terrace foreground-left, sun centre, all 5 zones across bay right. Gentle `4 px` parallax settle R→L (`0.0–2.0 s`), then lock. | Golden sunrise: birds glide, sea shimmers, Paint Peak drips, Chord Cove note-waves roll in, Foley marquee chases. At `1.5 s`, red **Zip** rockets across terrace foreground L→R leaving 3 smoke puffs. `0.4 s` peace. At `2.3 s`, Zip blasts back R→L faster, spinning a grass tuft. One bird halts mid-flap to peer down. | `M1: Sunrise Theme` (warm marimba + flute), soft surf, birds. `1.5 s`: sneaker *ZOOOM!* doppler; `0.4 s` quiet + bird chirp; `2.3 s`: higher reverse *ZOOOOM!* | **Morning Sunrise:** warm `morning` ramp, Bayer god rays, cycling water shimmer & 5 glowing crown gems (R-B-Y-G-K). | **BG:** `BG-ISLAND-WIDE` (reworked terrace/machine over existing sky/sea/island). **Chars:** `zip_streak`. **FX:** `FX-AMBIENT-ISLAND`, `FX-SNEAKER-SMOKE`. |
| **02** | `3.5–7.0 s` (`3.5 s`) | Castle Hill round stone terrace | **Medium.** Round terrace foreground, Game Machine left-of-centre angled 3/4 right (5 crown gems gleaming R-B-Y-G-K, clean deck with joystick + chunky **A button**, wooden stool at base), stone steps & bay right. `0.5 s` gentle push-in, then static. | Tiny **Moy** (right of stool, facing left) rubs lower CRT bezel with cream-and-gold cloth (*squeak-squeak*, `3.5–4.65 s`), leans back beaming at a fresh glint (`4.65–5.15 s`), slings the cloth over a shoulder, hops onto the stool in **one** eager hop (`5.15–5.7 s`), looks up at screen, and gives the **A button** one polite tap (`6.15 s`). | `M1` playful pluck. Two cheerful cloth squeaks, sparkle *ding*, one wooden stool clack, crisp single *click* on A (`6.15 s`), hopeful boot *ba-ding!* (`6.3 s`) sagging into a low sluggish hum. | **Morning Sunrise** + soft cyan CRT wake glow on Moy's face; crown gems cycle calmly. | **BG:** `BG-TERRACE-MED`. **Chars:** `moy_polish`, `moy_stool_climb`, `moy_tap_a`. **FX:** `FX-SPARKLE-GLINT`, **REUSE** `FX-AMBIENT-ISLAND` (distant birds/shimmer). |
| **03** | `7.0–9.75 s` (`2.75 s`) | Game Machine CRT screen | **Close-up / Insert.** CRT fills safe box inside rounded stone bezel; faint 5-gem reflection at top rim (R-B-Y-G-K), tiny power LED bottom-left (no bezel reflection). Camera static. | Dark-blue boot screen: tiny Moy icon above a chunky progress bar + 4-frame dot spinner (zero text). Bar crawls `2` steps right (`7.0–7.75 s`), stalls dead (`7.75–8.45 s`), shudders, and **coughs a stray pixel** that pops out and plops off-screen (`8.45–9.75 s`), leaving the bar stubbornly stuck. | `M2: Slow Load` sparse ticking pizzicato. Slow drive *chug… chug…* (`0.7 s` dead pause `7.75–8.45 s`), dry glitch cough (*khh-bep!*) + tiny *bloop* drop. | **CRT Cyan Focus:** cyan screen light dominates; bezel catches warm sunrise rim; 1-frame dim dip on the pixel cough. | **BG:** `BG-CRT-CU`. **Chars:** none. **FX:** `FX-LOAD-BAR`. |
| **04** | `9.75–12.25 s` (`2.5 s`) | Castle Hill round stone terrace | **Medium two-shot.** Same terrace frame as Shot 02; Moy on stool centre-left (cloth over shoulder), open landing lane right. Brief `2 px` recoil left on Zip's skid. | Moy nods happily looking left-up at the crawling screen. At `9.95 s`, **Zip** skids in from right in sneaker smoke, halting right beside Moy's stool, leaning forward eager to play. Zip eyes the bar (`10.35 s`), glances left at patient Moy, looks back up. Zip's red sneaker taps faster (`10.75–11.75 s`: *tap… tap… tap-tap-tap!*) as smoke curls higher. Eye twitch (`11.75 s`); Zip locks down-left onto the **A button**. | Loud rubber *SKRRRT!* skid + curious chirp (*"Ooh?"*). Accelerating sneaker taps sync with `M2` adding a tight nervous rimshot. | **Morning Sunrise** + stuttering cyan CRT glow on both characters (foreshadowing sick hardware). | **BG:** **REUSE** `BG-TERRACE-MED`. **Chars:** `moy_wait_happy`, `zip_skid`, `zip_foot_tap`. **FX:** **REUSE** `FX-SNEAKER-SMOKE`, **REUSE** `FX-AMBIENT-ISLAND`. |
| **05** | `12.25–15.25 s` (`3.0 s`) | Game Machine control deck | **Tight Insert.** Chunky **A button** centre-left on stone deck, lower CRT corner top-left, brass pipes left edge. Static for 2 taps, then escalating shake `1 px → 2 px → 3 px`. | Zip reaches from right glancing up-left at the CRT: **Stage 1** (`12.25–12.85 s`) two deliberate taps (*clack… clack*); **Stage 2** (`12.85–13.65 s`) four brisk hits — machine lets out a wet brass *burp!* (`13.3 s`) and steams; **Stage 3** (`13.65–15.25 s`) manic 1-frame double-smear blur! A button sparks, brass pipes glow red-hot, CRT snows; **Moy's** wide worried eyes (cloth on shoulder) lean in bottom-left staring right-up at Zip's hand. | *Clack… clack… clack-clack-clack-clack-TAKATAKATAKATAKA!* Wet metallic *BURP!*, rising steam-kettle whistle, rattling bolts, frantic rising chromatic synth (`M3: Overload Build`). | **Overload Flicker:** hot red/orange pipe halo (`TINT_RED`) strobing against manic cyan/magenta CRT static. | **BG:** `BG-DECK-CU`. **Chars:** `zip_mash_cu`, `moy_worry_peek`. **FX:** `FX-OVERLOAD`. |
| **06** | `15.25–18.75 s` (`3.5 s`) | Castle Hill round stone terrace | **Medium-wide.** Same terrace plane as Shot 02 framed slightly higher so crown & launch sky stay inside safe box. Dead static during Beat, `4 px` decaying shake on burst. | `15.25–16.50 s` **(The Beat, `1.25 s`):** Total freeze (`15.25–15.75 s`: machine bulged, Zip's finger hovering over A, Moy wide-eyed with cloth over shoulder). Tiny *"...pffft"* (`15.75 s`) and loose bolt drop (*tink*, `15.91 s`). Relief (`15.75–16.25 s`: Zip's shoulders drop, Moy exhales), then **Zip's finger starts moving back toward A again** (`16.25–16.50 s`). **Staggered Burst (`16.50–18.75 s`):** 2-fr white-gold flash (`16.50–16.67 s`); **gems pop first** (`16.67–17.17 s`: 5 gems pop cleanly L→R R-B-Y-G-K like corks against clear darkened sky, with only minimal low soot puffs so gems stay unobscured); **then Moy tumbles** softly off stool onto grass (`17.17–17.75 s`) as the shoulder cloth flies off and lands clearly on the terrace beside Moy; **then Zip stares, gulps, and bolts right** (`17.75–18.75 s`). | **Music tacet.** `0.5 s` hard dead silence → mouse *pffft* + bolt *tink* → quiet relief exhale → comic *KA-BOING-PFFWOOOSH!* + 5 pitched cork-pops L→R (C5, D5, E5, G5, A5) → soft grass thud → panicked *"Eep!"* + *ZOOOM!* | **Overheat → Flash → Power-Out Dim:** hot tint (`1.25 s`) → 2-frame `MOY64` index `7` flash → sudden drop to authored cool muted **power-out dim**; CRT dead black with lazy smoke curl. | **BG:** **REUSE** `BG-TERRACE-MED` (power-out dim ramp + dead CRT overlay). **Chars:** `moy_freeze_tumble`, `zip_freeze_bolt`, **REUSE** `zip_streak` (exit bolt). **FX:** `FX-BURST-POP`, **REUSE** `FX-OVERLOAD` (bolt/steam), **REUSE** `FX-SNEAKER-SMOKE`. |
| **07** | `18.75–19.75 s` (`1.0 s`) | Moy Island bay panorama | **Wide connecting beat.** Exact Shot 01 framing; static camera. | Five bright colour-coded gem trails launch out of Castle Hill's empty crown in canonical stagger order (**red** Valley, **blue** Cove, **yellow** Peak, **green** Theatre, **black/silver** Meadow) and **fan apart L→R across the muted bay** toward all five intact zones, cutting at peak five-way separation before any gem lands. | `M4: Five Trails` — five staggered, bright arching whistles pitched to Shot 06's five cork-pop notes (C5, D5, E5, G5, A5), sweeping outward across the bay. | **Power-Out Dim:** sunrise rays gone, cool slate-lavender sky; five bright emissive comet trails pop cleanly over the dimmed bay. | **BG:** **REUSE** `BG-ISLAND-WIDE` (power-out dim ramp, all 5 zones still intact). **Chars:** none. **FX:** `FX-GEM-TRAILS`. |
| **08** | `19.75–22.50 s` (`2.75 s`) | Brick Valley (gatehouse & bridge) | **Medium.** Intact straight terracotta brick road stretching across frame, gatehouse left, stone shoulder foreground. Static, then `2 px` impact shake (`20.50–20.72 s`). | **Zip** streaks past right off-frame (`19.75–19.89 s`) and skids right back in R→L onto the right shoulder (`19.89–20.13 s`, keeping Zip's overshoot gag with zero screen-direction break), catching breath over the intact road (`20.13–20.27 s`). At `20.20–20.50 s`, the **red gem** streaks down from upper-left — Zip snaps eyes up-left — and slams into the road (`20.50 s`): straight bricks ripple L→R into bouncy **spaghetti coils** (`20.50–21.10 s`), lodging the pulsing red gem left. Zip flinches (`20.50–20.83 s`), then holds a wide-eyed **guilty stare** darting left at the coiled bricks and red gem with a sliding sweatdrop (`20.83–22.50 s`). | Brief overshoot *zip-SKRRT!* (`19.77–20.12 s`), descending whistle (`20.18 s`), impact thud + rubbery brick-curl *BOIOIOING!* (`20.50 s`), `M5: Zip` light snare flutter, tiny guilty descending squeak (*"Uh-oh…"* intonation, `21.45 s`). | **Dim Overcast:** cool muted Brick Valley ramp; bright 2-frame impact core on strike, pulsing red gem in coils. | **BG:** `BG-VALLEY` (intact road state). **Chars:** **REUSE** `zip_streak`, `zip_skid`, `zip_guilty_stare`. **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (live brick spaghetti ripple), **REUSE** `FX-SNEAKER-SMOKE`. |
| **09** | `22.50–25.50 s` (`3.0 s`) | Chord Cove (crescent beach & rock) | **Medium.** Sandy rock centre-left, musical-staff turquoise bay sweeping right, crescent beach bottom. Static, with crisp `2 px` micro-shake on splash (`23.50–23.67 s`). | Full `1.0 s` intact pre-roll (`22.50–23.50 s`): high tide laps near the rock, notes and waves glide **forwards** R→L, and a **2×-sized fish** swims calmly nose-first left; **Chill** lounges on the rock in giant shades facing down-right, tapping one foot. At `23.20–23.50 s`, the **blue gem** streaks down from upper-left and splashes bottom-right (`23.50 s`): **the tide visibly pulls out baring the golden sand** (`23.62–24.35 s`), notes jerk dead and **reverse** L→R out to sea, and the 2× fish gets a wide-eyed **surprised face** as it drifts **tail-first backwards** right past Chill (`23.62–25.40 s`). Chill **never looks up or back** — pauses one tap on the scratch, locks onto the backwards groove, and gives one unfazed cool nod (`24.50–24.90 s`). | Three mellow forwards bass notes + inward wave wash (`22.53–23.25 s`), descending whistle (`23.18 s`), splash + vinyl scratch (`23.50 s`), `M5: Chill` backwards bass groove + receding water slosh + tiny reversed fish *bloop* (`24.55 s`). | **Dim Overcast:** cool muted cove ramp; blue impact flash ring, newly bared pale-sand tide contrast, cyan highlight glint across Chill's dark shades. | **BG:** `BG-COVE`. **Chars:** `chill_unbothered`. **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (tide pull-out + forwards→backwards staff & 2× surprised fish flip). |
| **10** | `25.50–29.00 s` (`3.5 s`) | Paint Peak (foothill & paint slope) | **Medium.** Paint Peak mountain behind, spilled paint puddle foreground, empty metal bucket right. Static, with `2 px` bucket-clang shake (`26.15–26.35 s`). | Opens in **full vivid colour** (`25.50–26.15 s`): bright yellow **Doodle** (pink beret, paint brush) beams happily at the colourful mountain. At `25.88–26.15 s`, the **yellow gem** streaks down from upper-left and clangs straight into the bucket right (`26.15 s`): a live top-to-bottom **bath-drain sweep** (`26.15–26.90 s`) pulls every colour out of the mountain, puddle, and **straight down Doodle's body** into flat stone-grey (only the fallen yellow gem holds bright yellow). Now completely grey, Doodle checks own grey belly (`26.90–27.35 s`), gasps in horror as beret pops up (`27.35–27.75 s`), glares dead-centre into the camera (`27.75–28.15 s`), and whips the brush forward (`27.98 s`) — flinging a **grey paint splat** onto the upper-right lens corner that sticks `0.4 s` (`28.15–28.55 s`) and squeaks cleanly off-frame (`28.55–28.95 s`). | Bright playful pluck (`25.54 s`), descending whistle (`25.86 s`), metallic bucket *CLANG!* + tub-drain *glug-slurp!* (`26.15–26.88 s`), `M5: Doodle` squeaky indignant oboe trill (`26.95 s`), scandalised gasp (`27.35 s`), angry brush *SWISH!* (`27.98 s`), wet *SPLAT!* (`28.15 s`), rubbery window-wiper *squeeeak* slide (`28.55 s`). | **Full Colour → Live Bath-Drain → Drained Monochrome:** saturated peak sweeps top-to-bottom via live `pal()` saturation-0 grey ramp over Paint Peak & Doodle; only the yellow gem keeps its warm emissive glow. | **BG:** `BG-PEAK` (colour → live grey `pal()` sweep). **Chars:** `doodle_grey_fury` (colour → live grey `pal()` swap). **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (bath-drain line & receding drips), `FX-GREY-SPLAT`. |
| **11** | `29.00–32.25 s` (`3.25 s`) | Foley Theatre (front entrance) | **Medium.** Emerald-green Art-Deco theatre facade, marquee bar, red stage curtains centre. `2 px` impact shake (`29.65–29.85 s`), static through quiet, then hard `4 px` vertical/horizontal shake on silent bellow (`30.75–31.35 s`). | Opens **brightly lit and lively** (`29.00–29.65 s`): chasing yellow marquee bulbs, rooftop sound rings pulsing. At `29.38–29.65 s`, the **green gem** streaks down from upper-left and slams beside the doorway left (`29.65 s`): marquee bulbs pop dark L→R, sound rings collapse dead, and the theatre drops into **total dead silence** (`29.95–31.65 s`). Red curtains part (`30.12 s`); **Boom** pops out (`30.18 s`), looks up at the unlit marquee, puffs cheeks huge (`30.45–30.75 s`), and bellows forward-outward (`30.75–31.35 s`) — mouth wide, headphones flapping off ears, concentric pixel shockwaves blasting outward, `4 px` screen shake — **all in total audio silence**. A bewildered pixel **cloud still drops from top-of-frame** (`31.35–31.65 s`) and *PLOPS!* flat onto the theatre roof (`31.65 s`). Boom blinks straight upward at it (`31.65–32.25 s`). | Lively theatre chime (`29.02 s`), descending whistle (`29.36 s`), impact + power-down *bwooop!* (`29.65 s`) snapping to `1.7 s` **total vacuum silence** (`29.95–31.65 s` — **zero audio on Boom's inhale, roar, or cloud drop!**), broken only by one soft pillowy *PLOP!* (`31.65 s`, the sole sound). | **Lit Warm Marquee → Dim Overcast + Rim Flash:** warm lit theatre snaps dark on impact into cool overcast; brief bright rim-flash pulses on the silent shockwave rings. | **BG:** `BG-THEATRE` (lit → unlit marquee state). **Chars:** `boom_bellow`. **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (marquee off-sweep & collapsing rings), `FX-SHOCKWAVE-CLOUD`. |
| **12** | `32.25–35.25 s` (`3.0 s`) | Maze Meadow (obsidian hedge arch) | **Medium.** Code-block hedges filling frame, obsidian-keystoned arch centre-right, stone path bottom-left. Crisp `1 px` micro-shake on impact (`33.25–33.42 s`), then static. | Instant quiet (`32.25 s`). Full `1.0 s` intact pre-roll (`32.25–33.25 s`): orderly aligned hedges and a calm guard-bot completing **one full straight horizontal patrol leg** L→R. At `32.97–33.25 s`, the **obsidian gem** streaks down from upper-left and lands cleanly bottom-left (`33.25 s`): hedges **clack-shuffle sideways** (`33.25–33.63 s`) into a scrambled jumble and the guard-bot jerks into tight dizzy circles. **Grim** steps calmly out of the hedge arch (`33.60–33.90 s`) facing left, holds **`0.5 s` deadpan** (`33.90–34.40 s`), cracks a tiny satisfied smirk + brisk nod (`34.40–34.70 s`), turns smoothly right, and ducks back inside (`34.70–34.97 s`). Only **after** Grim turns (`34.70 s`), one tiny **pink plush bunny ear** peeks out on the **same right side as Grim's exit**, holds `~0.5 s` (`34.70–35.25 s`), and hastily ducks back down. | Instant quiet handoff from Boom's lone plop! Soft patrol ticks (`32.35–33.05 s`), quiet obsidian whistle (`32.95 s`), dry stone *tink* + hedge-shuffle *clack-clack!* (`33.25–33.49 s`), `M5: Grim` lone dry low bassoon note (`33.63 s`), soft spinning-bot whirr, deadpan dry vocal grunt (*"hmmph"*, `34.43 s`), tiny muffled bunny squeak (`34.77 s`). | **Dim Overcast:** cool slate shadows accentuating Grim's hood silhouette, bright yellow eyes, and silver-rimmed obsidian gem. | **BG:** `BG-MEADOW` (neat → scrambled hedge state). **Chars:** `grim_approve_exit`, `grim_bunny_peek`. **FX:** `FX-GEM-TRAILS`, `FX-ZONE-BREAKS` (hedge clack-shuffle + full straight patrol→spinning guard-bot). |
| **13** | `35.25–38.50 s` (`3.25 s`) | Castle Hill round stone terrace | **Medium.** Same terrace plane as Shot 02/06; Game Machine left (dim, empty crown sockets visible, faint smoke wisp), Moy centre-right beside fallen cloth (exact landing spot from Shot 06). Static camera. | **`0.75 s` Moy alone beat (`35.25–36.00 s`):** tiny **Moy** sits alone on the grass beside the fallen cloth, body drooping, looking sadly up-left at the dim empty crown. At `36.00 s`, **Cog** strides briskly in from screen left facing right with wrench over shoulder (`36.00–36.60 s`), pauses centre-left, and flicks open a rolled **blueprint** (`36.60 s`) — it shoots straight L→R past Moy's feet (Moy glances down blinking) and **keeps unrolling endlessly off screen right** for a full `1.0 s` (`36.60–37.60 s`, continuing through the cut). At `37.60 s`, Cog turns left-up, looks straight up at the empty crown (no hatch), and **freezes rigid** (`37.85–38.50 s`). | Quiet lonely `0.75 s` opening. `36.00 s`: `M6: Cog March` quirky ticking pizzicato enters. Confident paper *FWIP-rrrrrrroll!* (`36.60 s`) continuing **under the cut** into Shot 14; march stops abruptly as Cog freezes (`37.85 s`)! | **Power-Out Dim:** cool muted terrace lighting; dead CRT; faint twilight rim on terrace stones. | **BG:** **REUSE** `BG-TERRACE-MED` (dim ramp). **Chars:** `moy_alone_droop`, `cog_march_blueprint`, `cog_crown_freeze`, **REUSE** `moy_wait_happy`. **FX:** `FX-BLUEPRINT-ROLL`. |
| **14** | `38.50–40.00 s` (`1.5 s`) | Game Machine crown arch | **Close-up / Insert.** Curved stone arch fills frame showing **five dark, hollow, sooty diamond sockets** (L–R matching R-B-Y-G-K). Static camera. | Blueprint paper roll trails softly under the cut (`38.50–38.75 s`). Cog's silver close-up wrench enters and **taps all five sockets one by one, left to right** (`38.58, 38.75, 38.92, 39.08, 39.25 s` — five hollow *tinks* counting the missing gems aloud in sound!) while **Cog's** orange goggles rise bottom-left tracking L→R across every hollow hole. Wrench drops (`39.25 s`); Cog slumps with a puzzled head-shake (`39.25–40.00 s`). | Blueprint paper tail fading (`38.50 s`), five hollow metallic *tinks* L→R pitched identically to Shot 06's five cork pops (`C5, D5, E5, G5, A5`), deflated downward trombone/synth slide (`39.25 s`), quiet Cog sigh (*"hmmm…"*, `39.50 s`). | **Deep Shadow Insert:** dim stone bezel; faint cool rim highlights inside the five empty sockets + crisp glint on each tapped rim so all five hollow diamonds read clearly at `320×240`. | **BG:** `BG-CROWN-CU`. **Chars:** `cog_wrench_slump_cu`. **FX:** `FX-EMPTY-SOCKETS`. |
| **15** | `40.00–44.50 s` (`4.5 s`) | Castle Hill round stone terrace | **Medium-close.** Reframed terrace keeping the **dimmed, empty crown (5 hollow sockets) in the top-left of the frame**, Moy centre, fallen cloth beside Moy, stone steps descending toward the broken bay right. Static camera. | Slumped **Cog** walks quietly off frame left at the start (`40.00–40.50 s`), leaving the frame to Moy. `40.00–40.75 s`: small, still **Moy** looks up-left at the empty crown (answering Shot 13's droop). `40.75–41.50 s`: Moy stoops, picks up the fallen polishing cloth, gives it **one brisk shake** (tiny soot puff!), and slings it over a shoulder (no tuck). `41.50–42.00 s`: Moy turns **straight to the camera and holds `0.5 s` direct eye contact** before the bubble. `42.00–43.25 s`: **picture-only speech bubble** pops up (5 gem dots L→R R-B-Y-G-K + arrow right, matching the 5 empty crown sockets top-left!), Moy gives a small determined shrug and nod. `43.25–44.50 s`: Moy hops briskly right toward the castle steps (cloth over shoulder), glancing back once with a warm smile (`43.85–44.25 s`). | Quiet `0.75 s` hold. Soft cloth *fwoof!* shake (`41.15 s`). Warm, brave melody enters on eye contact (`41.55 s`, `M6: Hero Resolve` — clear bell + warm square lead). Bright bubble *pop!* (`42.00 s`), cheerful Moy hum (*"mm-hm!"*, `42.65 s`), light stone footsteps (`43.45, 43.75, 44.05 s`). | **Hopeful Clearing:** subtle authored shift — clouds thin slightly along the horizon, putting a gentle warm highlight on Moy's lavender face and the steps ahead while the empty crown stays dimmed top-left. | **BG:** **REUSE** `BG-TERRACE-MED` (reframe keeping empty crown top-left & steps right). **Chars:** `moy_pickup_shrug`, `moy_step_off`, **REUSE** `cog_crown_freeze` (exiting left). **FX:** `FX-MOY-BUBBLE`, **REUSE** `FX-BURST-POP` (tiny soot puff). |
| **16** | `44.50–46.75 s` (`2.25 s`, then holds live) | Moy Island map | **Wide / Overhead Hub Map.** Brisk `0.4 s` dissolve/pan into full centred Moy Island map showing all five broken zones cleanly inside safe box. Static live hold after `46.75 s`. | All five broken zones sit visible across the island. Five bright colour-coded gem beacons blink rhythmically where each gem landed in canonical order (red Valley, blue Cove, yellow Peak, green Theatre, black/silver Meadow). Four beacons soften slightly as **Maze Meadow** (landing last) swells into a bright golden-white **pulse** with a tiny hopping Moy marker — ready for the child's first press. | `M6` blooms seamlessly into the looping island-map theme; five soft pitched beacon pings L→R matching Shot 06's cork pops & Shot 14's wrench taps (`C5, D5, E5, G5, A5`), settling straight from Grim last onto Maze Meadow's gentle inviting chime. | **Broken Island Hub:** muted broken-zone palettes making the five blinking gem beacons and pulsing Maze Meadow beacon pop with unmistakable contrast. | **BG:** `BG-ISLAND-MAP` (reuses zone landmarks & broken `MOY64` ramps from `BG-ISLAND-WIDE`). **Chars:** none (`8×8` Moy marker in `FX-MAP-PINS`). **FX:** `FX-MAP-PINS`, **REUSE** `FX-ZONE-BREAKS` (ambient loops). |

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
- **Shot 03 (`7.75–8.45 s`, `0.7 s` stall on the loading bar):** Freeze the
  progress bar completely dead. Every adult instantly recognizes a stuck
  loader; holding `0.7 s` turns the tiny coughed pixel (`8.58 s`) into an
  unexpected physical sneeze without dragging past the 10-second hook.
- **Shot 11 (`29.95–31.65 s`, `1.7 s` total blackout silence through Boom's
  visual bellow):** Cutting Foley Theatre's lively marquee chase to total dead
  silence — and keeping **complete audio silence** right through Boom's puffed
  cheeks, wide mouth, shockwaves, and `4 px` screen shake — obeys the zone's
  own rule ("the theatre goes silent") and turns Boom's roar into a stronger
  visual joke, broken only by the cloud's tiny pillowy *PLOP!* (`31.65 s`).
- **Shot 12 (`33.90–34.40 s`, `0.5 s` deadpan on Grim):** Continuing the hushed
  contrast after Boom's silent roar and lone *plop*, holding half a second on
  Grim's unblinking stare before the dry *"hmmph"* and delaying the right-side
  bunny ear until after Grim turns (`34.70 s`) lets both gags land cleanly in
  sequence.
- **Shot 14 (`38.58–40.00 s`, five L→R socket taps + slump):** Counting all
  five hollow holes aloud in pitched metallic *tinks* (matching Shot 06's five
  cork pops) before Cog slumps tells a four-year-old *"five gems gone"* with
  zero text explanation.
- **Shot 15 (`40.00–40.75 s` crown look + `41.50–42.00 s` direct eye contact
  hold):** Giving Moy stillness under the empty crown (answering Shot 13's
  lonely droop) and half a second of pure camera eye contact *before* the
  5-gem bubble pops lets the child feel Moy's decision ("I'll go") rather than
  rushing past it.

### 2. The Build in Zip's Mashing (Shots 04–05)
Build through an unmistakable **rule-of-three acceleration**, priming the
tempo before Zip ever touches the A button:
1. **Foot-tap primer (Shot 04, `10.75–11.75 s`):** Sneaker taps double speed
   (`2 Hz → 4 Hz → 6 Hz`: *tap… tap… tap-tap-tap!*), syncing with the ticking
   rimshot so the audience feels Zip's impatience physically.
2. **Test taps (Shot 05, `12.25–12.85 s`):** Two deliberate, spaced presses
   (`0.35 s` apart: *CLACK… CLACK*). Zip checks the screen after each —
   relatably reasonable, which makes what follows funnier.
3. **Warning stage (Shot 05, `12.85–13.65 s`):** Four quick hits (`~0.18 s`
   apart: *clack-clack-clack-clack!*). The machine answers with its comic
   warning — a wet metallic *burp!* (`13.3 s`) and pipe steam. Any sensible
   character would stop; Zip doubles down.
4. **Full cartoon blur (Shot 05, `13.65–15.25 s`):** Alternating 1-frame smear
   cycles at `12 Hz` (*TAKATAKATAKATAKA!*), camera shake stepping
   `1 px → 2 px → 3 px`, rising chromatic music, Moy leaning in wide-eyed.
   Hold peak frenzy for `1.6 s` — long enough to reach absurdity, short enough
   that the sudden cutoff hits like a wall.

### 3. The Beat Before the Burst (Shot 06, `15.25–16.50 s`)
The most important **15 frames (`1.25 s`)** in the cold open:
- Cut music, rattle, steam roar, and shake to **total silence** on frame 1 of
  Shot 06 (`15.25 s`).
- Hold frozen for `0.5 s` (`15.25–15.75 s`): machine swollen wide, Zip's finger
  hovering `2 px` over A, Moy frozen wide-eyed on the stool with cloth over a
  shoulder.
- At `15.75 s`, drop the fake-out: a mouse-sized *"...pffft"* squeak and a
  single loose bolt falling (*tink*, `15.91 s`).
- Hold `0.5 s` of genuine relief (`15.75–16.25 s`: Zip's shoulders drop, Moy
  exhales — *"oh, it's fine"*), then spend `0.25 s` (`16.25–16.50 s`) letting
  **Zip's finger start moving back toward A again** right as the machine
  bursts (`16.50 s`), tying cause straight back to effect.
- Stagger the burst (`16.50–18.75 s`) so the child's eye tracks each event in
  order: **five gems pop first** (`16.67–17.17 s`, clean against darkened sky,
  unobscured by smoke) → **Moy tumbles & shoulder cloth lands** clearly on the
  terrace (`17.17–17.75 s`) → **Zip stares, gulps, and bolts right**
  (`17.75–18.75 s`).

### 4. Dual-Audience Payoffs (ages 4–8 + adults)
- **Cause and effect in one shot (Shots 07–12):** Shot 07 (`1.0 s`) establishes
  *five gems, five directions* over the bay without spoiling any breakage at
  tiny distance. Each guardian shot (`08–12`) then opens intact (`1.0 s`
  pre-roll in Cove and Meadow so motion and patrol changes read cleanly), lands
  its gem live in frame, breaks the environment on impact, and delivers the
  guardian's reaction immediately — so a four-year-old connects *gem + zone +
  guardian* in one breath, while adults catch the pulled-out tide and 2×
  surprised backwards fish, live bath-drain colour sweep across Doodle, silent
  screen-shaking Boom roar, and right-side bunny ear after Grim exits.
- **Montage energy pendulum (Shots 08–12):** Alternate high and low energy so
  no two adjacent shots repeat a rhythm: overshoot skid + bouncy spaghetti road
  + guilty stare (**Zip**) → pulled-out tide + unfazed cool nod (**Chill**) →
  vivid colour bath-drain + outraged fourth-wall grey camera splat (**Doodle**)
  → blackout vacuum + silent screen-shaking bellow + lone cloud *plop!*
  (**Boom**) → quiet straight patrol → hedge shuffle + deadpan *"hmmph"* +
  post-exit right-side pink bunny ear (**Grim**).
- **Emotional button (Shots 13–15):** Opening Shot 13 on `0.75 s` of lonely,
  drooping Moy under the empty crown gives Moy a feeling to answer in Shot 15.
  Cog's hyper-competent setup (infinite blueprint shooting off-screen, paper
  still rolling under the cut) deflates as Cog taps all five empty sockets L→R
  and slumps. Under that same dimmed empty crown in Shot 15, Moy picking up the
  **same polishing cloth** from Shot 02/06, holding eye contact before the
  5-gem bubble pops, and hopping off lands the whole story's heart without a
  single word.

---

## 4. Asset List

Derived strictly from the 16 shots above. All visual assets are authored in
indexed `MOY64` (`device/device_canvas.py`) for the `384×240` world canvas
unless noted. Frame counts are on the **12 fps** character grid.

### Backgrounds (11 total)

| Asset ID | Used in | Canvas | Status & Reference |
|---|---|---|---|
| `BG-ISLAND-WIDE` | Shots 01, 07 | `384×240` (9 layers + light maps) | **Partially exists — rework terrace/machine:** `01_sky.png`, `02_sun.png`, `03_distant_sea.png`, `04_far_island.png`, `05_near_island.png`, `09_foreground.png` exist in `docs/design/moy_island_look/layers/`. Rework `06_castle_hill.png` (raised 3/4 round stone terrace) and `07_game_machine.png` (remove red button pedestal; highlight deck A button). Shot 07 reuses the dim ramp with all 5 zones still intact. |
| `BG-TERRACE-MED` | Shots 02, 04, 06, 13, 15 | `384×240` (layered + dead-CRT overlay) | **New** (adapts reworked `06_castle_hill` + `07_game_machine` at medium terrace framing; reused across 5 shots, reframed in 15 to keep empty crown top-left). |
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
| **Moy** | `moy_stool_climb` | 02 | `32×32` | 6 fr | **New** (sling cloth over shoulder, one eager hop onto stool, settle). |
| **Moy** | `moy_tap_a` | 02 | `32×32` | 5 fr | **New** (polite single reach & press on A, cloth over shoulder). |
| **Moy** | `moy_wait_happy` | 04, 13 | `32×32` | 4 fr | **Exists:** reuses `idle` + `blink` from `docs/design/moy_island_look/layers/moy_sheet.png`. |
| **Moy** | `moy_alone_droop` | 13 | `32×32` | 4 fr | **New** (sitting on terrace grass beside fallen cloth, drooping posture looking up at empty crown). |
| **Moy** | `moy_worry_peek` | 05 | `48×48` | 4 fr | **New** (close-up worried lean-in bottom-left, cloth corner on shoulder). |
| **Moy** | `moy_freeze_tumble` | 06 | `32×32` | 12 fr | **New** (wide-eyed freeze, relief exhale, soft stool tumble as shoulder cloth flies off, blinking sit-up). |
| **Moy** | `moy_pickup_shrug` | 15 | `32×32` | 14 fr | **New** (crown look, stoop for cloth, one soot shake + sling over shoulder, camera hold, shrug + nod). |
| **Moy** | `moy_step_off` | 15 | `32×32` | 6 fr | **New** (story-scale walk/hop cycle with cloth on shoulder + glance back; ref `moy_sprites_1x.png`). |
| **Zip** | `zip_streak` | 01, 06, 08 | `32×32` | 4 fr | **New** (pixel adaptation of sprint pose in `docs/design/moy_island_characters/zip.svg`). |
| **Zip** | `zip_skid` | 04, 08 | `32×32` | 6 fr | **New** (pixel adaptation of skid pose in `docs/design/moy_island_characters/zip.svg`; Shot 08 overshoots right then skids back onto shoulder). |
| **Zip** | `zip_foot_tap` | 04 | `32×32` | 6 fr | **New** (accelerating foot-tap + eye twitch; ref `zip.svg` wait pose). |
| **Zip** | `zip_mash_cu` | 05 | `48×48` | 10 fr | **New** (3 fr test tap, 3 fr brisk hit, 4 fr manic double-smear cycle). |
| **Zip** | `zip_freeze_bolt` | 06 | `32×32` | 11 fr | **New** (hovering-finger freeze, relief shoulder-drop, finger re-approach to A, shock recoil, gulp, ignite bolt). |
| **Zip** | `zip_guilty_stare` | 08 | `32×32` | 6 fr | **New** (impact flinch, darting guilty eyes, side-glance + sweatdrop). |
| **Chill** | `chill_unbothered` | 09 | `32×32` | 6 fr | **New** (lounging rock groove — brief tap pause on scratch, resumes backwards + cool nod; ref `docs/design/moy_island_characters/chill.svg`). |
| **Doodle** | `doodle_grey_fury` | 10 | `32×32` | 15 fr | **New** (happy paint dab in colour, startle during live top-down grey `pal()` drain, check grey belly, horror gasp, glare, camera brush-whip; ref `docs/design/moy_island_characters/doodle.svg`). |
| **Boom** | `boom_bellow` | 11 | `32×32` | 12 fr | **New** (curtain pop, huge silent inhale, wide-mouth silent roar + flapping headphones, look up; ref `docs/design/moy_island_characters/boom.svg`). |
| **Grim** | `grim_approve_exit` | 12 | `32×32` | 11 fr | **New** (arch step-out, deadpan smirk + nod, turn-back exit; ref `docs/design/moy_island_characters/grim.svg`). |
| **Grim (prop)** | `grim_bunny_peek` | 12 | `12×12` | 4 fr | **New** (pink plush bunny ear peeking & ducking on the right exit side after Grim turns; ref `grim.svg`). |
| **Cog** | `cog_march_blueprint` | 13 | `32×32` | 10 fr | **New** (wrench stride + two-hand blueprint flick; ref `docs/design/moy_island_characters/cog.svg`). |
| **Cog** | `cog_crown_freeze` | 13, 15 | `32×32` | 6 fr | **New** (look up at empty crown + rigid halt; slumped exit-left walk reused at start of Shot 15). |
| **Cog** | `cog_wrench_slump_cu` | 14 | `48×48` | 10 fr | **New** (wrench tapping all 5 empty sockets L→R + goggles tracking across & shoulder droop). |

### Effects & Props (14 sets)

| Effect ID | Shots | Contents & Rough Frames | Status & Reference |
|---|---|---|---|
| `FX-AMBIENT-ISLAND` | 01, 02, 04 | Birds (`2 fr`), clouds, grass tufts (`2 fr`), water shimmer cycle, god rays, crown gem cycle | **Exists** in `docs/design/moy_island_look/layers/props_sheet.png` and `docs/design/moy_island_look/build_assets.py`. |
| `FX-SNEAKER-SMOKE` | 01, 04, 06, 08 | White/grey skid puffs & curling sneaker wisps (`5 fr`) | **New.** |
| `FX-SPARKLE-GLINT` | 02 | 4-point glass shine star (`4 fr`) | **New.** |
| `FX-LOAD-BAR` | 03 | Mini Moy silhouette (`16×16` **exists** in `docs/design/moy_island_characters/pixel_sprites.png`), chunky bar, spinner (`4 fr`), falling coughed pixel, glitch scanline (`2 fr`) | **Partially exists** (mini Moy icon exists; bar & glitch sprites new). |
| `FX-OVERLOAD` | 05, 06 | Brass-pipe steam puffs (`4 fr`), A-button sparks (`3 fr`), red-hot pipe halo, CRT static snow (`3 fr`), tumbling loose bolt (`3 fr`) | **New.** |
| `FX-BURST-POP` | 06, 15 | 2-frame index-`7` flash, comic soot/sparkle cloud (`6 fr`), 5 spinning diamond gems (`3 fr`), fluttering cloth (`4 fr`), tiny soot smudge | **New.** |
| `FX-GEM-TRAILS` | 07–12 | 5 wide bay fanning comet arcs in canonical R-B-Y-G-K order (`MOY64` indices `8`, `12`, `10`, `11`, `55`/`6`) + medium-scale incoming streaks, impact cores & rings (`4 fr`) | **New.** |
| `FX-ZONE-BREAKS` | 08–12, 16 | Valley live flat→spaghetti brick curl ripple (`6 fr`); Cove tide pull-out baring sand + forwards→backwards staff & 2× surprised fish flip (`5 fr`); Peak live top-to-bottom grey `pal()` bath-drain front + receding drips (`4 fr`); Theatre marquee bulbs off-sweep & collapsing rooftop rings (`4 fr`); Meadow aligned→scrambled hedge clack-slide (`4 fr`) + full straight patrol→spinning guard-bot (`12×12`, `4 fr`); ambient broken loops for Shot 16 | **New** (Paint Peak drain sweeps the existing colour art with zero extra full-screen bitmaps). |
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
| **Terrace & Cloth** | `SFX-SQUEAK` (2× glass polish squeaks), `SFX-GLINT` (sparkle chime), `SFX-STOOL` (single wood hop), `SFX-CLOTH-SHAKE` (soft *fwoof* soot shake), `SFX-STEPS` (light stone hops) | 02, 15 |
| **Game Machine** | `SFX-BTN-CLICK` (crisp arcade A press, pitch-escalating variants), `SFX-BOOT-SAG` (cheerful *ba-ding* drooping to sluggish hum), `SFX-DRIVE-CHUG` (slow load chug), `SFX-PIXEL-COUGH` (dry *khh-bep* + tiny *bloop* drop), `SFX-BURP` (wet brass burp), `SFX-STEAM-WHISTLE` (rising kettle whine + bolt rattle), `SFX-PFFFT-TINK` (tiny steam squeak + loose bolt drop), `SFX-BURST` (*KA-BOING-PFFWOOOSH* + 5 L→R zone-timbre cork pops), `SFX-WRENCH-TINK` (5× hollow socket taps L→R pitched to Shot 06's cork pops) | 02–06, 14 |
| **Zone Breaks & Gags** | `SFX-ZOOOM` (2× doppler sneaker flybys + exit + Valley overshoot), `SFX-SKID` (rubber *SKRRRT!*), `SFX-GEM-WHISTLE` (bay split fan + 5 incoming zone whistles), `SFX-BOING-BRICK` (springy brick curl), `SFX-REV-CHORD` (splash + vinyl scratch → receding tide slosh + backwards wave + fish bloop), `SFX-DRAIN` (bucket *CLANG!* + tub *glug-slurp!*), `SFX-POWER-DOWN` (*bwooop* into `1.7 s` total silence), `SFX-SHUFFLE` (dry stone *tink* + hedge *clack-clack!*), `SFX-SPLAT-SQUEAK` (brush swish, wet splat, rubbery slide), `SFX-CLOUD-PLOP` (lone soft roof *plop* breaking Boom's silent bellow), `SFX-BLUEPRINT` (endless paper *FWIP-rrrrroll!* continuing under cut into Shot 14), `SFX-BUBBLE-POP` (warm UI pop), `SFX-BEACON-PING` (5 pitched map pings R-B-Y-G-K + Maze pulse chime) | 01, 04, 06–16 |
| **Non-verbal Vocalisations** | `VOX-ZIP-CHIRP` (curious *"Ooh?"*), `VOX-ZIP-EEP` (panicked *"Eep!"* + guilty squeak), `VOX-DOODLE-GASP` (scandalised gasp), `VOX-GRIM-GRUNT` (dry *"hmmph"*), `VOX-COG-SIGH` (puzzled *"hmmm…"*), `VOX-MOY-HUM` (determined *"mm-hm!"*) | 04, 06, 08, 10, 12, 14–15 |

### Music Cues (all **New**)

| Cue ID | Shots | Time | Musical Shape |
|---|---|---|---|
| `M1: Sunrise Theme` | 01–02 | `0.0–7.0 s` | Warm major marimba/kalimba & flute sunrise motif; ducks cleanly for Zip's flybys, bounces under Moy's polish, sags flat on sluggish boot. |
| `M2: Slow Load` | 03–04 | `7.0–12.25 s` | Dry ticking pizzicato that freezes dead during the `0.7 s` loading-bar stall, then adds a tight nervous rimshot synced to Zip's accelerating foot-tap. |
| `M3: Overload Build` | 05 | `12.25–15.25 s` | Rising chromatic xylophone & synth flutter climbing in speed and pitch — **hard cutoff to total silence** at `15.25 s` (Shot 06 is intentionally tacet so the `1.25 s` fake-out hold and five pitched cork-pops carry the rhythm). |
| `M4: Five Trails` | 07 | `18.75–19.75 s` | Five fanned, pitched arching gem whistles (R-B-Y-G-K) sweeping across the bay into the first zone arrival. |
| `M5: Five Breaks & Guardians` | 08–12 | `19.75–35.25 s` | Five cause-and-effect zone beds — each opens on intact ambient, snaps on gem impact + zone-break stinger, and rides its guardian micro-leitmotif (snare flutter, backwards bass, angry oboe trill, blackout vacuum silence broken only by cloud *plop!*, lone dry bassoon note). |
| `M6: Hero Resolve & Map` | 13–16 | `36.0–46.75 s+` | Quiet lonely `0.75 s` opening on Moy alone (`35.25–36.0 s`), quirky march for Cog (`36.0–37.85 s`), five pitched wrench taps + deflated slide (`38.5–40.0 s`), warm brave bell-and-lead motif entering on Moy's camera hold (`41.55 s`), blooming into the looping island hub-map theme (`44.5 s+`). |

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
   ear peeks on the right exit side *after* Grim turns (`34.70 s`, held ~`0.5 s`)
   and ducks back down, keeping Grim's deadpan/smirk uncluttered.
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
   directions), and each guardian shot (`08–12`) opens intact, lands its gem in
   frame, breaks the zone on impact, and plays the guardian's in-character
   reaction in one shot.
7. **Round 2 animatic revision (`46.75 s` / `561 frames`, 2026-12-03):**
   Acts on every finding in `docs/design/moy_island_coldopen_animatic/review_round1.md`:
   - Trimmed setup drag in Shots 02–03 (`-1.75 s` combined; bezel reflection,
     cloth set-down, second stool bounce, and bar slip-back dropped) so Zip
     arrives before `10 s`.
   - Stretched Shot 06's fake-out Beat to `1.25 s` (relief exhale + Zip's finger
     moving back toward A on the burst) and staggered the burst (`gems first →
     Moy tumble & cloth landing → Zip gulp & bolt`).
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
     Cog exiting left, a `0.5 s` direct eye-contact hold before the bubble, and
     continuous polishing-cloth prop tracking (over Moy's shoulder in 02–06 →
     lands on terrace in 06 → sits beside Moy in 13 → shaken and slung back
     over shoulder in 15).
   - Recorded Zip's guilty stare (with a quick overshoot skid-back micro-gag)
     in `docs/design/moy_island_story_2026-12.md` so script and story agree.
   - Defaulted on-frame debug labels **OFF** in the player and contact sheet so
     every shot is judged strictly wordless.
