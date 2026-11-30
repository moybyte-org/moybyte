# #19 — Seed games: a platformer + a touchscreen mini-game (tap-only-red / memorize-order / fruit ninja)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-24
- **Updated:** 2026-06-25
- **Closed:** 2026-06-25
- **URL:** https://github.com/moybyte-org/moybyte/issues/19

## Description

Two new seed cartridges to grow the gallery and exercise input modes that aren't represented yet: a **platformer** (gravity + jump + tile collision, driven by D-pad / trackball / keyboard) and a **touchscreen mini-game** that puts the new GT911 touch input (added in `da62e4f`) to real use.

Both ship as `system_carts/*.kcart` (folder = `manifest.json` + `main.py` + `config.json`) and must run identically on the host sim and on-device, using only the indexed v0.4 canvas API (`cls/pset/line/rect/rectfill/circ/circfill/spr/print` over `KID64`). Use `star_catcher.kcart` as the structural reference.

### 1. Platformer

A small single-screen (or few-screen) platformer.

- Gravity, jump, and horizontal movement on a tile/solid grid with collision.
- A goal (reach the flag / collect all coins) and a fail/respawn.
- Input: left/right + jump, mapped across trackball, keyboard, and on-screen.
- Keeps an attract/auto-play idle behavior like `star_catcher` so the sim GIF stays lively.

### 2. Touchscreen mini-game

A game built around tapping/dragging the touchscreen, so we have a cartridge that actually depends on touch. Pick one (rough order of effort):

- **Tap only red** — reaction game: shapes appear, tap the red ones, avoid the rest; score + miss penalty.
- **Memorize square order** — Simon-style: a sequence of squares lights up, kid taps them back in order; sequence grows each round.
- **Fruit Ninja** (adventurous) — objects toss up across the screen, swipe (drag) to slice them; needs touch-drag/velocity tracking.

"Tap only red" or the Simon clone are the safe first picks; Fruit Ninja is the stretch goal since it needs gesture/swipe tracking.

### Notes / acceptance
- Drawing features used by these carts must exist in **both** backends (`runtime/canvas.py` and the device `kc_compositor` path) with an identical API.
- Touch should degrade gracefully: on host the mouse stands in for touch (per the `ConsoleDriver`), so both games should be playable in `tools/simulate_desktop.py`.
- Add the new carts to the gallery alongside the existing seeds.

## Comments (1)

### nikola-j — 2026-06-25

Resolved on the `fleet-integration` branch (not yet merged to `master` / no PR).

Added both seed games, drawing only with the shared indexed v0.4 canvas API (host == device):
- **Hop Quest** (platformer) — gravity, jump, horizontal movement on a solid tile grid with collision, coins + a goal flag, fall-off respawn, and an attract auto-play. (Review fix: the attract auto-pilot was a dead vertical limit-cycle collecting 0 coins; it now climbs the level and completes — verified 9/9 coins and 20 round-wins over a 3000-frame headless run.)
- **Tap Only Red** (touch mini-game) — bubbles rise, tap the red ones, avoid the rest; score + miss penalty. On host the mouse stands in for touch via the ConsoleDriver, so it's playable in `simulate_desktop.py`. (Fruit Ninja was the stretch goal and was intentionally not attempted.)

A new `touch()` API global was added to both backends to support the touch game. Both carts are registered as system carts (host + embedded device CARTS, parity-enforced). Covered by `tests/test_seed_carts.py`.
