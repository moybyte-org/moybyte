# #35 — Brick Siege — replicate Battle City (NES)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-26
- **Updated:** 2026-07-29
- **Closed:** 2026-06-26
- **URL:** https://github.com/moybyte-org/moybyte/issues/35

## Description

Replicate it, will at one point make it multiplayer

## Comments (2)

### nikola-j — 2026-06-26

**Implemented + on master.** Battle City clone as `system_carts/battle_city.kcart`: 4-dir tank combat (one bullet at a time), enemy wave with simple AI, **walls as a tilemap drawn in one native `map()` blit** (#32) — brick crumbles (`mset -1`), steel stops, base = eagle fortress; win = clear wave, lose = base/lives; NES-style HUD; fire/explosion SFX. `cfg("autoplay",0)` attract mode. **Multiplayer-ready** (player state is a `players` list; a 2nd co-op tank is append + a 2nd pad read — networking #7 deliberately deferred). 237 tests; host-rendered and reads clearly.

Rough edges (honest): enemy AI is simple (wanders/clumps near walls, probabilistic shooting, not line-of-sight); tank *facing* is a subtle cue (barrel pips), player/enemy distinguished by color. No on-device test yet. Left OPEN for your hardware test.

### nikola-j — 2026-06-26

✅ Verified on device — Battle City renders and plays on hardware (owner measured ~14–15 fps and played it). Host controls noted: move = WASD, fire = Z (arrows are the cursor/trackball). Closing the game; any perf headroom is tracked under the engine/perf work (#43/#44).
