# Moy Island Cold Open — Storyboard & Stand-In Animatic

Self-contained timing and staging animatic for the Moy Island cold open, built
straight from `docs/design/moy_island_coldopen_script_2026-12.md`. Every
character, prop, and location is drawn as a flat `MOY64` colour stand-in
(function over art: owner, 2026-12-03) so staging, eye-lines, camera framing,
whole-palette lighting beats, and comedy holds can be verified before final
pixel art is drawn.

## Files

- `index.html` — offline browser player (no CDN, opens directly over `file://`)
  running the scripted 41.5 s reel (498 frames at 12 fps) on the shared
  `384×240` world canvas, with Desk (`340×200`) and T-Deck (`320×240`) integer
  crops, a Safe Box guide (`x=38..348, y=26..214`), procedural WebAudio SFX and
  `M1..M6` cue beds, a proportional 16-shot scrubber, per-shot loop, and the
  1-second hold-any-button skip ring (active immediately from `0.0 s`).
- `boards.png` — 2× contact sheet (`680×400` per panel, 24 key frames across
  all 16 shots, two frames for major two-beat actions) rendered directly from
  `index.html`'s indexed `MOY64` engine for quick review without playback.
- `build_boards.py` — regenerates `boards.png` from `index.html` and verifies
  zero off-palette pixels.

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

## Timing Notes

The animatic plays the script's exact 41.5 s timings verbatim. Timing every
beat at real speed surfaces a few pacing issues — most notably across the
consequence section (`24.0–36.5 s`):

### 1. Does the guardian montage + Cog block (`24.0–36.5 s`) drag?

**Yes — structurally, as a 12.5 s plateau right after Shot 07.** Shot 07
(`20.0–24.0 s`) already shows all five zones breaking one by one across the
bay. Immediately cutting through all five zones a second time (Shots 08–12,
`8.5 s`) and then Cog's arrival and empty sockets (Shots 13–14, `4.0 s`) keeps
Moy passive for **16.5 consecutive seconds** (`20.0–36.5 s`, 40% of the reel).
For ages 4–8 itching to press a button, this is where fingers reach for
hold-to-skip.

Inside that block, individual shots pull in opposite directions:

- **Shot 08 (Zip at Brick Valley, `1.50 s`) both repeats and rushes.** The
  audience already saw Zip streak twice in Shot 01, skid in Shot 04, mash in
  Shot 05, and bolt right in Shot 06. Cramming a third double-pass (`0.35 s`
  L→R, `0.15 s` gap, `0.40 s` skid R→L) plus a guilty stare (`0.60 s`) into
  1.5 s feels hectic while adding no new character information.
- **Shot 09 (Chill, `1.50 s`) has spare frames.** One lounging nod while notes
  and a backwards fish drift past reads cleanly in `1.25 s` (15 frames).
- **Shot 10 (Doodle, `1.75 s`) is cramped, not slow.** Four separate beats sit
  inside 21 frames: look down at grey belly (`0.45 s`) → horror gasp
  (`0.30 s`) → glare & brush whip (`0.30 s`) → splat stick (`0.35 s`) + wipe
  down (`0.35 s`). The gasp-to-glare snap barely lands before the brush whips,
  and the wiping splat collides with the hard silence cut into Shot 11.
- **Shots 11 & 12 (Boom `2.00 s` → Grim `1.75 s`) are the strongest comedic
  pair in the whole montage.** Boom's `0.35 s` silence → screen-shaking roar →
  cloud plop cutting straight to Grim's icy `0.50 s` deadpan hold and peeking
  pink bunny ear plays at exact comic pitch. Keep both intact.
- **Shot 13 (Cog, `2.50 s`) + Shot 14 (Empty sockets, `1.50 s`):** Shot 14's
  full `1.0 s` socket beat is essential for young children. In Shot 13, Cog's
  `0.55 s` walk-in from screen left can start mid-stride on cut (`-0.25 s`) so
  the endless blueprint hits sooner.

### 2. Other beats outside `24.0–36.5 s`

- **Shot 01 tail (`2.65–3.50 s`, `0.85 s` post-gag hold):** After Zip's faster
  reverse pass finishes at `2.65 s`, holding the wide terrace for nearly a full
  second softens the cut into Moy polishing. Cutting at `3.00 s` (`-0.50 s`)
  keeps the opening brisk without losing sunrise peace.
- **Shot 02 boot sag (`7.35–8.00 s`, `0.65 s`):** Tight — the audio droop must
  begin immediately after the `7.20 s` A-click so the sagging boot registers
  before cutting to the CRT close-up.
- **Shot 06 Burst exit (`18.85–20.00 s`, `1.15 s`):** The `0.75 s` Beat
  (`17.00–17.75 s`) lands cleanly — do not trim it. Starting Zip's shocked
  double-take slightly earlier (`18.65 s`, overlapping Moy's cloth settling)
  gives the gulp an extra 2–3 frames before Zip bolts right.
- **Shot 07 tail (`22.40–24.00 s`, `1.60 s` after impact #5):** Holding 1.6 s
  on the wide after Brick Valley's spaghetti-coil bounce drags right before
  entering the montage. Trimming `0.75 s` (`4.00 s → 3.25 s`) snaps straight
  from impact #5 into the montage.
- **Shot 15 (`2.75 s`):** Stoop + cloth shake (`0.75 s`) + camera turn, shrug,
  and picture bubble (`1.20 s`) + hop away (`0.80 s`) is brisk for a 4-year-old
  parsing the 5-gem arrow bubble. Giving Shot 15 `+0.25 s` (`3.00 s`) makes the
  heart of the cold open land warmer.

### 3. Proposed Cuts

Two concrete ways to tighten the reel (preserving the `0.25 s` / 3-frame grid):

- **Option A — Conservative trim (`-2.00 s` → `39.50 s`, keeps all 16 shots):**
  - Shot 01 `3.50 → 3.00 s` (`-0.50 s`: shorter tail after Zip's second pass).
  - Shot 07 `4.00 → 3.25 s` (`-0.75 s`: cut sooner after impact #5).
  - Shot 08 `1.50 → 1.00 s` (`-0.50 s`: drop the L→R streak; open straight on
    Zip skidding in R→L beside the coiled bricks and guilty-staring at the gem).
  - Shot 09 `1.50 → 1.25 s` (`-0.25 s`).
  - Shot 10 `1.75 → 2.00 s` (`+0.25 s`: lets Doodle's horror gasp and splat
    wipe breathe cleanly before Boom's silent hold).
  - Shot 13 `2.50 → 2.25 s` (`-0.25 s`: start Cog already entering left).
  - Shot 15 `2.75 → 3.00 s` (`+0.25 s`: extra breathing room on Moy's picture
    bubble).
  - Result: `24.0–36.5 s` drops from `12.50 s` to `11.75 s`, the two cramped
    beats (Doodle, Moy's bubble) gain air, and total runtime drops to `39.50 s`.

- **Option B — Bolder montage cut (`-3.00 s` → `38.50 s`, 15 shots):**
  - Everything in Option A, **plus cut Shot 08 entirely** (`-1.00 s` further):
    Zip has already starred in Shots 01, 04, 05, and 06. Ending Shot 07 on
    Brick Valley's spaghetti boing and cutting straight to the four unintroduced
    guardians (**Chill → Doodle → Boom → Grim**) removes the redundant Zip
    beat and trims Beat 4 from `12.50 s` down to `10.75 s`.
