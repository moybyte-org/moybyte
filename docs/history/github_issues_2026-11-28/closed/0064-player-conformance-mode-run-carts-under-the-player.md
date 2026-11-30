# #64 — Player-conformance mode: run carts under the Player (floor) perf budget on every tier — carts never target the One

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-07-02
- **Updated:** 2026-07-29
- **Closed:** 2026-07-07
- **URL:** https://github.com/moybyte-org/moybyte/issues/64

## Description

## Problem

The hardware lineup (#59) now spans tiers of very different power: **Zero/Player = ESP32-S3** vs **One = ESP32-P4** (#58). The P4 has no SPI flush ceiling (MIPI-DSI continuous scanout), a faster CPU, and 32 MB PSRAM. That creates a **perf-drift trap**: a cart authored or tuned on the One runs great there but drops frames — or won't run at all — on the cheaper S3 Player. The moment a more powerful tier exists, "one cart runs everywhere" (the core v0.4 promise) is at risk.

## Decision: carts target the *floor*, never the ceiling

**Carts are always locked to the Player (S3) perf budget on every tier. There is no "One / unlocked" profile a cart can target.** The One's extra horsepower is spent **only** on the shell — desktop UI, editors, bigger/multi-panel chrome, snappier authoring — **never on what a cart is allowed to do.**

This makes "runs everywhere" true *by construction*: if it runs in the Player budget, it runs on every device. The One becomes a better *place to build and play*, not a more-powerful *thing to build for*. (It also keeps the 320×240 indexed KID64 canvas contract intact — carts already can't drift on resolution; this closes the remaining *temporal/capacity* drift axis.)

## Mechanism: Player-conformance mode

The console already runs the **shell** and a **running cart** as separate phases of one loop. So "full power for the desktop, capped for games" is a software policy on the cart phase — **not** a hardware downclock:

- **Instrument (reuse moybyte-org/moybyte#41):** the `TeeCanvas` + `DrawRecorder` already capture a cart's exact per-frame draw-call stream (call count + dirty region).
- **Cost model (reuse moybyte-org/moybyte#43):** S3 frame time ≈ `draw_calls × call_overhead + flush(dirty_area)`, draw-call-bound (interpreter is ~1–2 ms, not the wall). Calibrate the coefficients **once on the real T-Deck** via the existing `PERF`/`FLUSHBRK`/`DRAWBRK` serial lines.
- **Nerf = frame-pacing:** after each cart frame on the One, compute the modeled Player time and **sleep until that budget elapses**. A cart that would run 22 fps on the Player runs 22 fps on the One in conformance mode — stutters and all. The shell phase is never paced → full native speed.

## Levers (cheapest → most faithful)

1. **Hard FPS cap** to the Player's real ceiling (~30 fps). Trivial; catches gross drift.
2. **"Flush tax" pacing** — sleep the modeled ~20 ms × dirty-area each cart frame. Best bang-for-buck: flush is the S3's moybyte-org/moybyte#1 cost and the P4 doesn't have it.
3. **Draw-call ceiling + live "Player FPS" readout** while authoring — surface "this runs 22 fps on Player" in real time, warn when a frame blows the budget. This is the moybyte-org/moybyte#63 "fast-by-default" idea: the API folds should keep carts inside the floor budget automatically.
4. **Optional PSRAM cap** to the S3 budget (low priority — carts are KB-scale, canvas is fixed).
5. **Do not** downclock the CPU — it isn't the S3 bottleneck, so it'd nerf the wrong thing.

## Generalize: a `PerfProfile`

The cart runtime takes a profile, but **the only cart-facing target is `Player` (the floor).** `One`/`Zero` are *host/consumption* profiles (how the shell renders), not cart targets. Authoring on the One previews carts under the Player profile by default.

## Caveat

An emulated budget is a **model, not silicon** — only as accurate as the coefficients. Keep a real S3 (the T-Deck we already own, or a cheap S3 board) as **ground truth** to calibrate and spot-check. Net effect: with conformance mode + a real S3 on the desk, developing on the P4 is the *safe* choice, not the risky one.

## Refs

moybyte-org/moybyte#43 (perf cost model / flush ceiling) · moybyte-org/moybyte#58 (P4 port / the One) · moybyte-org/moybyte#63 (fast-by-default drawing) · moybyte-org/moybyte#41 (DrawRecorder/TeeCanvas) · moybyte-org/moybyte#39 (fixed-canvas vs responsive-shell split).

## Comments (2)

### nikola-j — 2026-07-06

Formalized by the v0.5 UX spec (`docs/shell_ux_v1.md` §2): the Player is a **black box** — `run(cart) → plays until exit → returns to the caller` — and knows nothing about launchers/editors/pause. A cart talks only to the frozen `make_api`. "Player conformance" = a cart runs identically under any tier's Player (S3 / webview-JS / P4), which is exactly this black-box contract; the exit guarantee (hold-BACKSPACE on the S3) is the Player's one host-provided affordance.

### nikola-j — 2026-07-07

Shipped: the Player is an extracted black box (`runtime/player.py`) — `run(cart) → plays → returns to caller`, with the frozen `make_api` as the sole cart contract, so a cart runs identically launched from the launcher or the Editor's PLAY. Merged to master (`f04b085`). The cross-tier conformance *suite* idea can be re-filed if pursued; the core 'run carts under the Player' is done. Closing.
