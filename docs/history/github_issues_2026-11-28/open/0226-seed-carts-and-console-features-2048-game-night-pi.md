# #226 — Seed carts and console features: 2048, Game Night, Piano, time-aware carts, idle screensaver, pin lab

- **State:** OPEN
- **Labels:** maturity:idea, area:carts, area:apps, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-09-28
- **Updated:** 2026-11-19
- **URL:** https://github.com/moybyte-org/moybyte/issues/226

## Description

The owner's picks (2026-09-28) for new seed carts and console features, kept as ONE issue on purpose. An item splits out into its own issue when somebody starts it. Each remaining item is direction only. Relates to #95 (parent), #144 (celebrations), #145 (time and seasons), #130, #9, #124, #158, #196, #82.

**Landed:** the screensaver (the idle ladder's SAVER rung, e916fd875), `moybyte.clock` with NTP on every tier, and Pin Light (`system_carts/moybyte.pin_light.moy`).

**What's left:**
- [ ] **2048, then one more puzzle** (Lights Out, Minesweeper, Simon or the 15-puzzle). Every seed game is action or arcade; there is no turn-based puzzle. 2048 is the owner's favourite.
  - Input: swipe on touch, D-pad, arrows/WASD.
  - The animation is the game: tiles slide, merged tiles pop (overshoot, then settle), new tiles grow in. Turn-based, so it only draws while something moves.
  - `pmem`: best score and best tile. A #144 celebration the first time a kid reaches 2048. "Make it mine": board size (4x4 / 5x5), target tile.
- [ ] **Game Night**: dice, coin, spinner, sand timer and scorekeeper. It needs only `rnd`/`beep`/`pmem`; the work is making each a pleasure to watch (owner call: it needs cool animations).
  - Dice (1-6) tumble through their faces while bouncing, with squash, stretch and a shadow, and land with a thud.
  - Coin arcs up, flips by squashing its width through heads and tails, lands; keeps a tally.
  - Spinner with kid-edited segments eases out with a tick per segment, the ticks slowing as it stops.
  - Sand timer: grains fall and pile up; tap flips it with a rotate; it beeps when done.
  - Scorekeeper for 2-6 players: odometer-rolling numbers, #144 confetti for the winner.
  - Config: player names and colours, spinner labels, timer length.
- [ ] **Piano, played from the keyboard** (owner call: the keyboard is the instrument).
  - Two rows are two octaves, tracker-style: `Z S X D C V G B H N J M` and `Q 2 W 3 E R 5 T 6 Y 7 U`. It needs `textmode(True)` so every letter reaches `key()`, so the cart supplies its own `quit()` exit.
  - Touch keys on the touch boards; the D-pad shifts octave.
  - In text mode the T-Deck reports one key per frame and no holds, so there a note is a fixed-length `beep` and chords are out; #196 (always-raw keyboard) would change that.
  - The note source sits behind one function so the planned sound revamp swaps it without touching the cart. The Waveshare P4 is silent until #82.
  - Not taking a melody-as-text import (Nokia-style `4g1 8e1 ...`); it waits for the sound revamp. v2: record a short tune and play it back.
- [ ] **A clock verb for game carts.** The owner's call: games and apps react to time and season. `moybyte.clock()` exists for apps (`docs/app_api_v1.md` section 9), but `docs/moy_cart_api.md` has no clock verb, so a `.moy` game cart cannot read it. Add one so Pixel Pet can sleep at night, a sky can follow the real one, petals fall in spring. This supersedes #145's non-goal "no per-cart season API".
  - Shape: a verb returning the local date and time, or `None` when the time is unknown, never a 1970 or 2000 date (a lever a board lacks is ABSENCE). A cart verb is public spec: `docs/moy_cart_api.md` plus SPEC.md in moy-spec, Python and Lua agreeing verbatim. Check what `moybyte.clock` already gives before designing a second shape.
  - The wallpaper half (day/night pair, seasonal particles) is #145's plan.
- [ ] **A pin lab beyond Pin Light** (#9; owner: "a very cool idea"). A cart that turns the Zero's pins into instruments.
  - Buildable on `pin_read`/`pin_write`: a live trace of a pin (a slow logic analyser), a reaction timer on a wired button, an LED sequencer.
  - A voltmeter or slow scope needs an analog-read verb under the same `pins` permission. The board side exists: all of the Zero's published pins (1, 2, 4-9) are ADC1 channels.
  - Rate limit: pin values reach the cart about 30 times a second, queued through the browser. Enough for a voltmeter and a slow trace, not an oscilloscope; a real scope would need the board to sample a burst and ship the buffer. Open design question.
- [ ] **New screensaver or wallpaper carts**: starfield, Matrix rain, forest fire, and a mood lamp (a slow colour wash that doubles as a night light). The saver shows a cover cycle on the S3s and a wallpaper cart on the P4s, so a wallpaper cart is what a new one is; add a `"type": "screensaver"` only if that proves too little.

**Not now: CHIP-8.** Owner call (2026-09-28): a cool thing, but not a seed cart and not a cart per game. When it comes, it is most likely a WASM app (#158) that plays `.ch8` files from the SD card, the shape of #158's Doom, so it needs that tier's file-read import. A `.moy` wrap would leave the Code tab showing an emulator and a hex blob, breaking the promise that every cart opens and changes; as a player app a ROM is a file, never a cart. Whoever picks it up inherits:
- Keys map onto the console's buttons (no on-screen hex pad); a `.ch8` carries no keymap, so a default mapping plus a remap screen.
- Quirks differ per ROM (shift, load/store, jump, display-wait); the Chip8 Community Archive's `programs.json` records Octo's quirk flags per program.
- ROM licensing: [JohnEarnest/chip8Archive](https://github.com/JohnEarnest/chip8Archive) has no archive-wide licence; three programs state CC0 in their sources, one of them (Mato8) plain CHIP-8. The player arrives with files people bring, not a bundled library.
- A scratch Python spike ran Mato8 on the host Player using the sprite sheet as the 64x32 display (`sset` on changed pixels, one `sspr` stretching it 5x), no new verb needed, at 0.24 us per emulated instruction on CPython; most ROMs want 7-30 instructions per 60 Hz tick, the Octo-jam ROMs 1000 per frame.

**Not taking:** code-art carts and Flashcards (left to the community); "Surprise me" (belongs in the store, #124); Breathe; PIM, crypto and network apps (the wrong fit for a kids' console).

## Comments (1)

### nikola-j — 2026-11-19

Seed set update on dev (f63755a38): Tap Only Red is rebuilt as a blocks teaching cart (docs/blocks_tap_only_red.md) and replaces Tap Game, which retires (RETIRED_GEN 10). Bullet Storm stays official but no image seeds it (`"seed": false`); Get Carts installs it.
