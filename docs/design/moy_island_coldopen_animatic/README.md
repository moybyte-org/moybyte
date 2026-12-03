# Moy Island Cold Open — Storyboard & Stand-In Animatic

Self-contained timing and staging animatic for the Moy Island cold open, built
straight from `docs/design/moy_island_coldopen_script_2026-12.md`. Every
character, prop, and location is drawn as a flat `MOY64` colour stand-in
(function over art: owner, 2026-12-03) so staging, eye-lines, camera framing,
whole-palette lighting beats, and comedy holds can be verified before final
pixel art is drawn.

## Files

- `index.html` — offline browser player (no CDN, opens directly over `file://`)
  running the scripted `45.0 s` reel (`540 frames` at `12 fps`) on the shared
  `384×240` world canvas, with Desk (`340×200`) and T-Deck (`320×240`) integer
  crops, a Safe Box guide (`x=38..348, y=26..214`), procedural WebAudio SFX and
  `M1..M6` cue beds, a proportional 16-shot scrubber, per-shot loop, and the
  1-second hold-any-button skip ring (active immediately from `0.0 s`).
- `boards.png` — 2× contact sheet (`680×400` per panel, `28` key frames in a
  `4×7` grid across all 16 shots, covering every gem arrival, live zone break,
  and guardian beat) rendered directly from `index.html`'s indexed `MOY64`
  engine for quick review without playback.
- `build_boards.py` — syntax-checks `index.html`, verifies shot/beat timing
  invariants on the `0.25 s` grid, regenerates `boards.png`, and checks zero
  off-palette pixels.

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

## Remaining Timing Notes (for Rounds 2–3)

Watching the `45.0 s` cut highlights smaller polish candidates outside the
Round 1 restructure (all on the `0.25 s` / 3-frame grid):

- **Shot 01 tail (`2.65–3.50 s`, `0.85 s` post-gag hold):** After Zip's faster
  reverse pass finishes at `2.65 s`, holding the wide terrace for nearly a full
  second softens the cut into Moy polishing; trimming to `3.00 s` (`-0.50 s`)
  keeps the opening brisk.
- **Shot 02 boot sag (`7.35–8.00 s`, `0.65 s`):** Tight — the audio droop must
  begin immediately after the `7.20 s` A-click so the sagging boot registers
  before cutting to the CRT close-up.
- **Shot 06 Burst exit (`18.85–20.00 s`, `1.15 s`):** The `0.75 s` Beat
  (`17.00–17.75 s`) lands cleanly — do not trim it. Starting Zip's shocked
  double-take slightly earlier (`18.65 s`, overlapping Moy's cloth settling)
  gives the gulp an extra 2–3 frames before Zip bolts right.
- **Shot 13 walk-in (`36.00–36.55 s`):** Starting Cog already mid-stride on cut
  (`-0.25 s`) gets to the endless blueprint gag sooner without touching Shot
  14's `1.0 s` empty-socket hold.
- **Shot 15 (`40.00–42.75 s`, `2.75 s`):** Stoop + cloth shake (`0.75 s`),
  camera turn + picture bubble (`1.20 s`), and step-off (`0.80 s`) is brisk for
  a four-year-old reading the 5-gem arrow bubble; adding `+0.25 s` (`3.00 s`)
  would let the emotional turn sit warmer.
