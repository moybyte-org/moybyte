# Moy Island Cold Open — Storyboard & Stand-In Animatic

Self-contained timing and staging animatic for the Moy Island cold open, built
straight from `docs/design/moy_island_coldopen_script_2026-12.md`. Every
character, prop, and location is drawn as a flat `MOY64` colour stand-in
(function over art: owner, 2026-12-03) so staging, eye-lines, camera framing,
whole-palette lighting beats, and comedy holds can be verified before final
pixel art is drawn.

## Files

- `index.html` — offline browser player (no CDN, opens directly over `file://`)
  running the locked `45.75 s` reel (`549 frames` at `12 fps`) on the shared
  `384×240` world canvas, with Desk (`340×200`) and T-Deck (`320×240`) integer
  crops, a Safe Box guide (`x=38..348, y=26..214`), debug labels **OFF by
  default** (toggleable for inspection), procedural WebAudio SFX and `M1..M6`
  cue beds, a proportional 16-shot scrubber, per-shot loop, and the 1-second
  hold-any-button skip ring (active immediately from `0.0 s`).
- `boards.png` — 2× contact sheet (`680×400` per panel, `32` key frames in a
  `4×8` grid across all 16 shots, rendered strictly with labels **OFF**)
  generated directly from `index.html`'s indexed `MOY64` engine so every beat
  can be verified wordless without playback.
- `build_boards.py` — syntax-checks `index.html`, guards shot/beat timing on
  the `0.25 s` grid, canonical crown gem order, and unified island geography
  across Shots 01, 07, and 16, regenerates `boards.png` with labels off, and
  verifies zero off-palette pixels.
- `review_round1.md` — independent Round 1 review (12 findings and retime
  budget) that drove Round 2.
- `review_round2.md` — independent Round 2 review (10 findings and retime
  budget) that drove Round 3 Lock.

## How to Run

Open `docs/design/moy_island_coldopen_animatic/index.html` directly in any
modern browser (via `file://` or a local static server). Click **Play** or
press `Space` once to unlock WebAudio.

- `Space` (tap): Play / Pause
- `←` / `→` (tap): Previous / Next shot
- `L`: Loop current shot
- `M`: Mute / unmute WebAudio
- `F`: Toggle Desk `340×200` and T-Deck `320×240` framing
- `S`: Toggle shared safe-box outline
- `T`: Toggle optional debug stand-in labels (default **OFF**)
- `R`: Restart from `0.0 s`
- **Hold any key or hold on the canvas for `1.0 s`**: fills the corner skip
  ring and jumps straight to Shot 16 (the hub map), with zero start lockout.

To rebuild the contact sheet after editing `index.html`:

```bash
python3 docs/design/moy_island_coldopen_animatic/build_boards.py
```

---

## Round 1 — Consequence Restructure (`45.0 s` / `540 fr`)

Revised Shots 07–12 per owner direction (2026-12-03) to put cause and effect in
one shot so young children immediately connect *gem → zone → guardian*,
removing the old two-pass redundancy between the distant wide panorama and the
guardian montage.

### What changed and why

- **Shot 07 shortened (`4.00 s → 1.00 s`, `-3.00 s`):** Dropped the long wide
  panorama of all five distant breakages. Kept a crisp `1.0 s` wide connecting
  beat of the five bright gem trails leaving Castle Hill and fanning across the
  bay over the five still-intact zones (*"five gems, five directions"*).
- **Cause + break + reaction fused in Shots 08–12:** Each guardian shot now
  opens briefly on the **intact** zone, streaks that guardian's gem into frame,
  breaks the environment live on impact, and flows straight into the guardian's
  in-character reaction:
  - **Shot 08 — Brick Valley (`1.50 s → 2.75 s`, `+1.25 s`):** Removed the
    repeated double-streak. Zip finishes one braking halt on the right shoulder,
    watches the red gem hit the straight terracotta road and ripple it outward
    into bouncy spaghetti coils, flinches, and holds a wide-eyed guilty stare
    with a sliding sweatdrop.
  - **Shot 09 — Chord Cove (`1.50 s → 2.75 s`, `+1.25 s`):** Opens with waves,
    musical notes, and the pixel fish travelling *forwards* R→L. On the blue
    gem's splash + vinyl scratch, notes and fish halt and reverse L→R tail-first
    while Chill never looks up or back, resuming the foot-tap and giving one
    unfazed nod.
  - **Shot 10 — Paint Peak (`1.75 s → 3.50 s`, `+1.75 s`):** Opens in vivid
    full colour with happy yellow Doodle. The yellow gem clangs into the bucket
    and triggers a live top-to-bottom `MOY64` bath-drain sweep pulling colour
    down the mountain and right down Doodle's beret and body into monochrome
    grey (leaving only the yellow gem warm). Gives Doodle's look-down, horror
    gasp, camera glare, and grey lens splat + clean wipe room to breathe before
    Shot 11.
  - **Shot 11 — Foley Theatre (`2.00 s → 3.25 s`, `+1.25 s`):** Opens on a lit,
    chasing marquee with pulsing rooftop sound rings. The green gem knocks the
    marquee dark L→R and kills audio into a `0.50 s` vacuum silence before
    preserving Boom's full `2.0 s` pop-out, inhale, screen-shaking roar, and
    falling cloud plop.
  - **Shot 12 — Maze Meadow (`1.75 s → 2.75 s`, `+1.00 s`):** Drops instantly
    into quiet from Boom (preserving the **Boom → Grim** comedic pairing).
    Orderly hedges clack-shuffle sideways and the patrolling guard-bot spins
    dizzy on the obsidian gem's landing, then preserves Grim's full `1.75 s`
    step-out, `0.50 s` deadpan hold, dry *"hmmph"* smirk, exit, and peeking pink
    bunny ear.
- **Preserved intact:** Shots 01–06 (`0.00–20.00 s`), Shot 13 (`2.50 s`),
  Shot 14's full **`1.0 s` empty-socket hold** (`39.00–40.00 s`), Shot 15
  (`2.75 s`), Shot 16 (`2.25 s+`), the flat-block stand-in rule, and strict
  `MOY64` compliance (`0` off-palette pixels verified across all `28` panels).

### Where the time went (`41.50 s → 45.00 s`, net `+3.50 s` / `+42 fr`)

| Shot | Before | After | Delta | Where the frames go |
|---|---:|---:|---:|---|
| 01–06 (Setup, Escalation, Burst) | `20.00 s` | `20.00 s` | `0.00 s` | Unchanged |
| 07 (Bay Split) | `4.00 s` | `1.00 s` | `-3.00 s` | Five-trail fan only; distant breakages moved into 08–12 |
| 08 (Valley: Gem & Zip) | `1.50 s` | `2.75 s` | `+1.25 s` | Intact road + gem hit + spaghetti ripple + guilty stare (no double streak) |
| 09 (Cove: Gem & Chill) | `1.50 s` | `2.75 s` | `+1.25 s` | Forwards motion + splash scratch + live reversal + tail-first fish & nod |
| 10 (Peak: Gem & Doodle) | `1.75 s` | `3.50 s` | `+1.75 s` | Full colour + bucket clang + `0.75 s` bath-drain + uncramped gasp & splat wipe |
| 11 (Theatre: Gem & Boom) | `2.00 s` | `3.25 s` | `+1.25 s` | Lit marquee + blackout drop into `0.50 s` dead silence + full Boom payoff |
| 12 (Meadow: Gem & Grim) | `1.75 s` | `2.75 s` | `+1.00 s` | Neat maze + obsidian gem + hedge shuffle & spinning bot + full Grim beat |
| 13–16 (Cog, Sockets, Moy, Map) | `9.00 s` | `9.00 s` | `0.00 s` | Shifted `+3.50 s`; Cog's `1.0 s` socket beat intact |
| **Total** | **`41.50 s`** | **`45.00 s`** | **`+3.50 s`** | **`540 frames` at `12 fps`** |

---

## Round 2 — Moy Arc, Readable Beats & Zero-Label Cut (`46.75 s` / `561 fr`)

Acted on all 12 findings and the retime budget in `review_round1.md`
(2026-12-03). Every second added goes to Moy and to readable before/after
transitions while trimming setup drag so Zip enters before the `10 s` mark.

### Findings addressed (1–12)

1. **Shot 15 (`2.75 s → 4.50 s`, `+1.75 s`):** Reframed to keep the dimmed,
   empty crown (all five sockets) visible in the top-left third so Moy's
   five-gem bubble points at something on screen. Cog exits left at shot start.
   Timing breaks into five unhurried beats: crown look (`0.75 s`) → cloth
   pickup with one soot shake, no tuck (`0.75 s`) → pure camera eye contact
   (`0.50 s`) → bubble, shrug and nod (`1.25 s`) → hop right with glance back
   (`1.25 s`).
2. **Shot 13 opening (`+0.75 s`):** Opens on `0.75 s` of Moy alone sitting on
   the terrace grass beside the fallen cloth, posture drooping while looking up
   at the empty crown, before Cog marches in.
3. **Shot 11 silent bellow:** Boom's inhale, wide mouth, shockwaves, flapping
   headphones, and `4 px` shake now play in complete audio silence, enforcing
   Foley Theatre's blackout rule; the cloud's soft roof *plop* is the only
   sound.
4. **Shots 09 & 12 pre-rolls (`+0.25 s` each):** Extended both intact pre-rolls
   to `1.00 s`. Chord Cove now adds a clear tide pull-out that bares golden
   sand, wet shore, starfish, and shell, plus a 2× fish whose calm face snaps
   to a wide-eyed surprised `O`-mouth as it drifts tail-first. Maze Meadow
   gives the guard-bot one full straight patrol leg before switching to dizzy
   circles.
5. **Shot 06 fake-out & stagger (`3.00 s → 3.50 s`, `+0.50 s`):** Stretched the
   Beat to `1.25 s`: `0.50 s` freeze, *pffft* + bolt drop, `0.50 s` relief
   exhale, and `0.25 s` of Zip's finger starting back toward A right as the
   machine bursts. Burst events now stagger cleanly: five unobscured gems pop
   first → Moy tumbles as the cloth lands on the terrace → Zip gulps and bolts.
6. **Shots 02–03 setup trim (`-1.75 s` combined):** Shot 02 drops to `3.50 s`
   (cloth slung over shoulder instead of set down; single stool hop). Shot 03
   drops to `2.75 s` (keeps the `0.70 s` stall and pixel cough; removes the
   unreadable bezel reflection, slip-back, and wheeze). Zip arrives at `9.95 s`.
7. **Shots 13–14 hatch dropped & five-socket count:** Removed the crown hatch
   from Shot 13 so Cog lets the blueprint stream a full `1.00 s` (paper sound
   continuing under the cut) before freezing at the already-visible empty
   crown. Shot 14 becomes Cog's realisation: the wrench taps all five sockets
   left-to-right on Shot 06's five cork-pop pitches before Cog slumps.
8. **Unified gem order everywhere:** Locked crown, Shot 06 pops, Shot 07 trail
   stagger, Shots 08–12, Shot 14 wrench taps, Shot 15 bubble dots, and Shot 16
   map pings to canonical L–R order: **red, blue, yellow, green, black**
   (guarded in `build_boards.py`).
9. **Labels OFF by default:** On-frame debug labels default to **OFF** in both
   `index.html` (`T` toggles them) and `build_boards.py`; `boards.png` renders
   all `32` panels strictly wordless.
10. **Cloth prop continuity:** Caretaker Moy slings the cloth over a shoulder
    after polishing in Shot 02, wears it through Shots 04–06, drops it onto
    clear terrace grass during Shot 06's tumble, sits beside that same spot in
    Shot 13, and shakes and slings it back over a shoulder in Shot 15.
11. **Shot 12 bunny ear timing & side:** Delayed until after Grim turns right
    to exit (`34.70 s`), moved to the right exit hedge at Grim's eye line, and
    held `~0.50 s` with its squeak so Grim's deadpan smirk plays clean.
12. **Zip reaction reconciled with story doc:** Kept Shot 08's guilty stare,
    added a `0.25 s` overshoot-and-skid-back micro-gag at shot open with zero
    screen-direction break, and updated `docs/design/moy_island_story_2026-12.md`
    to match.

### Retime budget (`45.00 s → 46.75 s`, net `+1.75 s` / `+21 fr`)

| Shot | Round 1 | Round 2 | Delta | Change |
|---|---:|---:|---:|---|
| 01 (Sunrise & Zip) | `3.50 s` | `3.50 s` | `0.00 s` | Unchanged |
| 02 (Moy Polishes & Taps A) | `4.50 s` | `3.50 s` | `-1.00 s` | Cloth to shoulder; single stool hop |
| 03 (Slow Loader CU) | `3.50 s` | `2.75 s` | `-0.75 s` | Keep `0.7 s` stall + cough; drop reflection & wheeze |
| 04–05 (Zip Skids & Mashes A) | `5.50 s` | `5.50 s` | `0.00 s` | Shifted `-1.75 s`; Zip arrives at `9.95 s` |
| 06 (The Beat & Burst) | `3.00 s` | `3.50 s` | `+0.50 s` | `1.25 s` fake-out + re-reach; staggered burst |
| 07–08 (Bay Split & Valley) | `3.75 s` | `3.75 s` | `0.00 s` | R-B-Y-G-K stagger; Zip `0.25 s` overshoot + guilty stare |
| 09 (Cove: Gem & Chill) | `2.75 s` | `3.00 s` | `+0.25 s` | `1.0 s` intact pre-roll, tide pull-out, 2× surprised fish |
| 10–11 (Peak & Theatre) | `6.75 s` | `6.75 s` | `0.00 s` | Boom bellow plays silent; cloud *plop* is sole sound |
| 12 (Meadow: Gem & Grim) | `2.75 s` | `3.00 s` | `+0.25 s` | `1.0 s` straight bot patrol leg; right-side ear post-exit |
| 13 (Moy Alone & Cog's Plan) | `2.50 s` | `3.25 s` | `+0.75 s` | `0.75 s` Moy alone beat; hatch dropped; `1.0 s` blueprint |
| 14 (Five Empty Sockets CU) | `1.50 s` | `1.50 s` | `0.00 s` | Wrench taps 5 sockets L→R on Shot 06 pitches |
| 15 (Moy's Resolve) | `2.75 s` | `4.50 s` | `+1.75 s` | Crown top-left, Cog exits, `0.5 s` eye hold, uncrowded CTA |
| 16 (Island Map Hub) | `2.25 s` | `2.25 s` | `0.00 s` | R-B-Y-G-K pings handing from Grim last to Meadow pulse |
| **Total** | **`45.00 s`** | **`46.75 s`** | **`+1.75 s`** | **`561 frames` at `12 fps`, `32` wordless panels** |

---

## Round 3 — Causality, Clarity & Pacing Lock (`45.75 s` / `549 fr`)

Acted on all 10 findings and the retime budget in `review_round2.md`
(2026-12-03), tightening causality, silhouette contrast, and ending momentum to
lock the cold open at `45.75 s`.

### Findings addressed (1–10)

1. **Shot 06 final press (`16.42 s`):** After the relief exhale, Zip's arm
   arches cleanly above Moy and lands a finger squarely on A (`16.42 s`, dry
   *click* + 1-frame overpressure bulge) before the `16.50 s` flash, so the
   burst comes visibly from Zip's "just one more press" (zero extra time).
2. **Shot 12 Meadow readability:** Staged a clear 5-tile straight light-stone
   path that the guard-bot walks along, then slides like a sliding puzzle into
   a broken zigzag with orbiting dizzy stars on impact. Moved Grim out in front
   of a lighter cool-grey notched hedge wall (never inside the dark arch mouth)
   with a cool silver hood rim and bright yellow eyes, and gave the obsidian
   gem a bright silver-bezel star glint so it is the clearest gem in the cut.
3. **Shots 13–14 Cog's *"can't without gems"* beat:** Added a final schematic
   panel on Shot 13's blueprint (unrolling across the terrace floor past Moy's
   feet without covering Moy) showing the Game Machine drawn with five coloured
   gems. In Shot 14, each wrench tap flashes a 2-frame coloured gem ghost
   (R, B, Y, G, K) fading back to hollow, followed by Cog lifting the wrench,
   glancing between wrench and empty sockets, dropping it, and giving a clear
   palms-up shrug.
4. **Unified island geography (Shots 01, 07, 16):** Locked all three shots onto
   the single canonical layout authored in
   `docs/design/moy_island_coldopen_script_2026-12.md` §1 (`ISLAND_ZONES`
   checked for matching X/Y ordering and crown-order pings in
   `build_boards.py`), and corrected the script's Shot 16 audio cue to
   crown-order beacon pings.
5. **Checkered polishing cloth (Shots 02, 04–06, 13, 15):** Recoloured the
   cloth to bright white with lavender/plum gingham check (`≥ 6×4 px` at
   `320×240`, zero gem colour) so it never reads as a yellow gem; added a clear
   whip arc and trailing shoulder flap in 02 and a full-size shake in 15.
6. **Shot 10 plughole swirl & grey contrast:** Removed the right bucket; the
   yellow gem lands inside the paint puddle and acts as the plughole, swirling
   colour ribbons off Peak and Doodle straight into the gem with a *glug*.
   Added a `14%` reaction push-in at `26.65 s` onto bold dark-outlined grey
   Doodle against pale stone and a dark slate puddle, and aimed Doodle's glare
   at the yellow gem (saving direct camera eye contact for Moy in Shot 15).
7. **Dim-scene character separation (Shots 06, 08, 13):** Protected character
   colours from the overcast and power-out dim LUTs (only Doodle drains in
   Shot 10) so Zip remains vivid red beside lavender Moy under dim skies.
8. **Shot 08 empty-road overshoot (`2.75 s → 3.00 s`, `+0.25 s`):** Zip streaks
   off right (`19.75–20.00 s`), leaves an empty still road (`20.00–20.25 s`),
   and skids back in (`20.25–20.50 s`); moved the red gem hit to `20.75 s` and
   kept the full `1.67 s` guilty stare.
9. **Pacing retimes (`46.75 s → 45.75 s`, net `-1.00 s`):** Cut Shot 09
   pre-roll from `1.00 s` to `0.50 s` (`3.00 → 2.50 s`), kept Shot 12's
   `1.00 s` pre-roll for the sliding-tile before state, cut Cog's Shot 13
   freeze from `0.65 s` to `0.40 s` (`3.25 → 3.00 s`), and cut Shot 15's
   opening crown look from `0.75 s` to `0.25 s` overlapping Cog's exit with
   Moy's stoop (`4.50 → 4.00 s`).
10. **Shot 15 *"I'll go"* bubble:** Led Moy's picture-only speech bubble with a
    tiny Moy face (`Moy face → arrow → 5 coloured gem diamonds`), matching
    Junior's picture grammar alongside Moy's shrug and nod.

### Retime budget (`46.75 s → 45.75 s`, net `-1.00 s` / `-12 fr`)

| Shot | Round 2 | Round 3 (Lock) | Delta | Change |
|---|---:|---:|---:|---|
| 01–07 (Setup, Mash, Click-Burst, Bay) | `19.75 s` | `19.75 s` | `0.00 s` | Shot 06 click + 1-fr bulge inside existing `1.25 s` Beat; Shot 07 targets unified |
| 08 (Valley: Gem & Zip) | `2.75 s` | `3.00 s` | `+0.25 s` | `0.25 s` empty still road beat before skid-back; hit `20.75 s`; `1.67 s` guilty stare |
| 09 (Cove: Gem & Chill) | `3.00 s` | `2.50 s` | `-0.50 s` | Crisp `0.50 s` pre-roll accelerating zone run |
| 10–12 (Peak, Theatre, Meadow) | `9.75 s` | `9.75 s` | `0.00 s` | Shifted `-0.25 s`; Shot 12 keeps `1.00 s` straight-path pre-roll |
| 13 (Moy Alone & Cog's Plan) | `3.25 s` | `3.00 s` | `-0.25 s` | 5-gem blueprint panel; Cog freeze trimmed `0.65 → 0.40 s` |
| 14 (Five Empty Sockets CU) | `1.50 s` | `1.50 s` | `0.00 s` | 2-fr coloured gem ghosts + wrench drop & palms-up *"can't"* shrug |
| 15 (Moy's Resolve) | `4.50 s` | `4.00 s` | `-0.50 s` | Opening crown look `0.75 → 0.25 s`; Cog exit overlaps stoop; Moy-face bubble |
| 16 (Island Map Hub) | `2.25 s` | `2.25 s` | `0.00 s` | Unified island geography + crown-order pings; live hold after `45.75 s` |
| **Total** | **`46.75 s`** | **`45.75 s`** | **`-1.00 s`** | **`549 frames` at `12 fps`, `32` wordless panels** |

---

## Lock

- **Final runtime:** **`45.75 s`** (`549 frames` on the `12 fps` character grid;
  Shot 16 holds live on the interactive hub map after `45.75 s`).
- **Locked references:** canonical island geography, crown gem order, full
  staging script, and derived asset list live in
  `docs/design/moy_island_coldopen_script_2026-12.md` (§1, §2, §4); verified
  wordless contact sheet (`32` panels, labels OFF, `0` non-`MOY64` pixels) is
  `boards.png`.

### Locked shot list

1. **Shot 01** (`3.50 s`, `0.00–3.50 s`) — Sunrise over canonical island layout; Zip double-pass flyby (`0.4 s` gap) & puzzled bird.
2. **Shot 02** (`3.50 s`, `3.50–7.00 s`) — Moy polishes CRT with white-and-lavender checkered cloth, slings it with flap, hops once onto stool & taps A.
3. **Shot 03** (`2.75 s`, `7.00–9.75 s`) — CRT insert: loading bar crawls 2 steps, stalls dead `0.7 s`, shudders & coughs a stray pixel.
4. **Shot 04** (`2.50 s`, `9.75–12.25 s`) — Zip skids in beside Moy (`9.95 s`), taps smoking sneaker faster (`2→4→6 Hz`), twitches & locks onto A.
5. **Shot 05** (`3.00 s`, `12.25–15.25 s`) — Tight deck insert (`48×48` CU): 3-stage A-button mash to `12 Hz` blur, burp, sparks & worried Moy peek.
6. **Shot 06** (`3.50 s`, `15.25–18.75 s`) — `1.25 s` fake-out Beat ends on Zip's final dry click (`16.42 s`) + 1-fr bulge → staggered burst (gems → Moy tumble & cloth → bright-red Zip bolts).
7. **Shot 07** (`1.00 s`, `18.75–19.75 s`) — Bay split: five bright trails leave Castle Hill in crown order toward each canonical island zone.
8. **Shot 08** (`3.00 s`, `19.75–22.75 s`) — Brick Valley: Zip overshoots, leaves `0.25 s` empty road, skids back; red gem curls road into spaghetti (`20.75 s`); `1.67 s` guilty stare.
9. **Shot 09** (`2.50 s`, `22.75–25.25 s`) — Chord Cove: `0.5 s` high-tide pre-roll; blue gem pulls tide out & reverses notes + 2× surprised fish; Chill nods unfazed.
10. **Shot 10** (`3.50 s`, `25.25–28.75 s`) — Paint Peak: yellow gem lands in puddle as plughole swirling colour in; `14%` push-in on dark-outlined grey Doodle glaring at gem + grey lens splat.
11. **Shot 11** (`3.25 s`, `28.75–32.00 s`) — Foley Theatre: green gem blacks out lit marquee into `1.7 s` total silence through Boom's screen-shaking silent bellow; lone cloud *plop!*
12. **Shot 12** (`3.00 s`, `32.00–35.00 s`) — Maze Meadow: `1.0 s` straight 5-tile path & patrol; silver-bezel gem triggers zigzag tile slide & dizzy bot; Grim smirks on light grey hedge; right-side bunny ear.
13. **Shot 13** (`3.00 s`, `35.00–38.00 s`) — `0.75 s` lonely Moy beside checkered cloth; Cog enters, unrolls endless blueprint ending on 5-gem machine schematic & freezes `0.4 s` at empty crown.
14. **Shot 14** (`1.50 s`, `38.00–39.50 s`) — Crown CU (`48×48`): wrench taps 5 sockets L→R flashing 2-fr coloured gem ghosts; Cog compares wrench to holes, drops it & gives palms-up *"can't"* shrug.
15. **Shot 15** (`4.00 s`, `39.50–43.50 s`) — Dim crown top-left; `0.25 s` look + Cog exit overlapping Moy's stoop; full-size cloth shake; `0.5 s` sole eye hold; *"Moy → 5 gems"* bubble + shrug/nod; Moy hops out.
16. **Shot 16** (`2.25 s+`, `43.50–45.75 s+`) — Dedicated centred hub map matching canonical geography; 5 crown-order beacon pings settling onto pulsing Maze Meadow + hopping Moy marker.

### Next production steps

Everything below builds directly against the locked `12 fps` timing grid and
safe box (`x=38..348, y=26..214`), using the derived asset inventory in
`docs/design/moy_island_coldopen_script_2026-12.md` §4:

- **Backgrounds (11 layered `MOY64` sets):** Rework Castle Hill terrace and
  deck-A Game Machine on `BG-ISLAND-WIDE` (from `docs/design/moy_island_look/README.md`),
  paint the 10 new scene backdrops (`BG-TERRACE-MED` through `BG-ISLAND-MAP`),
  and preserve §1's zone layout across Shots 01, 07, and 16.
- **Character sprites (`32×32` & `48×48`, `12 fps`):** Author the 23 move sets
  from `docs/design/moy_island_characters/README.md` (updating Moy's prototype
  cloth to white-and-lavender check and keeping characters exempt from
  power-out/overcast sky ramps).
- **FX & palette lighting ramps:** Author the 14 FX sheets (including Shot 10's
  puddle swirl, Shot 12's sliding stone tiles, Shot 13's 5-gem blueprint panel,
  Shot 14's 2-frame socket ghosts, and Shot 15's Moy-face bubble) and bake the
  authored `MOY64` lighting LUTs.
- **Audio & music (`M1..M6` + wordless SFX/vocalisations):** Produce the six
  music cues and SFX stems to exact lock timestamps (preserving the Shot 06
  `16.42 s` dry click, Shot 08 empty-road silence, and Shot 11 `1.7 s` vacuum
  silence).
- **On-device playback:** Wire the runtime sequencer on the `384×240` canvas
  with Desk (`340×200`) and T-Deck (`320×240`) crops and the immediate `1.0 s`
  hold-any-button skip ring jumping straight to Shot 16.
