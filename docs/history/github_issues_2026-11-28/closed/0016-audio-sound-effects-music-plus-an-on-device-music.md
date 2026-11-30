# #16 — Audio: sound effects + music, plus an on-device music editor

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-24
- **Updated:** 2026-06-27
- **Closed:** 2026-06-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/16

## Description

## What

Add audio to the v0.4 `.kcart` console: a sound-effects + music **playback API** that cartridges can call, and an on-device **music editor** so kids can author tunes/SFX the same way they edit code and sprites. Music was explicitly deferred when scoping the TIC-80-style workstation — this tracks bringing it in.

## Why

Sound is half of what makes a fantasy console feel alive, and a music/SFX editor rounds out the "everything is a cartridge, everything is editable on-device" goal (alongside the code and sprite/paint editors). TIC-80 / PICO-8 both treat SFX + music tracker as first-class editor tabs.

## Scope / sketch

- **Playback API** in the portable drawing-API style (plain functions, no backend dependency), so the *same* `.kcart` plays on host and device — e.g. `sfx(id)`, `music(track)`, `music_stop()`. Keep it indexed/data-driven like the canvas palette so SFX/patterns are just cart data.
- **Storage**: SFX + music patterns saved inside the `.kcart` (next to `main.py` / sprites), via `runtime/kid_carts.py`.
- **Editor**: a Music/SFX view in the workstation (`runtime/console.py` + `runtime/editors.py`), tabbed alongside Code / Sprite / Paint.
- **Host backend**: synth/playback in the host glue (`runtime/host_app.py`) for the fast PC dev loop.
- **Device backend**: T-Deck Plus audio output (I2S speaker) wired through `kid_runtime.py`. Needs a hardware spike to confirm the path and that it doesn't fight the SD/display SPI takeover constraints.

## Open questions

- Synth model: simple tracker (note + instrument + volume) vs. raw waveform SFX vs. both.
- Does audio playback need a background task on-device, or can it be serviced between frames in the single-threaded desktop loop (same constraint that governs SD ops today)?
- How much should this mirror TIC-80's SFX/music format vs. a simpler kid-first design.

Related: #11 (TIC-80-compatible Game Lab API/runtime), #13 (PICO-8 compatibility).

PS: im addicted to pico8 soundtrack its been stuck in my mind

## Comments (6)

### nikola-j — 2026-06-26

**Implemented + on master.** Audio: `sfx/beep/music/...` API, a pure-Python AudioEngine synth/mixer, host playback (SdlAudio via pygame) + device I2S backend (DeviceAudio), `sounds.json` storage, and a `beeper.kcart` demo. Host-verified (tests/test_audio.py). **Device I2S playback is UNVERIFIED on hardware** — needs your on-device test.

_Status by the autonomous build loop — left OPEN intentionally; close only after on-device testing._

### nikola-j — 2026-06-26

⚠️ **On-device finding: audio tears and slows the game.** Host playback (SDL) is fine, but on hardware the I2S path produces audible tearing/crackle **and drags the frame rate down** while sound plays (beeper is the worst case). Keeping this OPEN.

Likely cause: the pure-Python AudioEngine mixer runs **inline on the single-threaded desktop loop** (same loop that renders + flushes), so every audio frame steals from the render budget, and any underrun in the I2S feed = tearing. Probable fixes (device side, not host-testable):
- Feed I2S from a **DMA ring buffer** sized so the loop only tops it up occasionally (don't synthesize per-frame in the hot path).
- Pre-render/întern SFX to PCM once (not re-synth every frame); mix fewer voices.
- Possibly drive audio off a timer/second core so it doesn't share the render budget.
This is real device-audio work — parking it as a known limitation until we do an audio-perf pass (relates to the perf levers in #43/#44). Sound effects in games (e.g. Battle City fire/explosion) currently cost FPS, so carts may want them sparing until this lands.

### nikola-j — 2026-06-26

⚠️ Device update: after reflash, **no sound at all** on hardware (host SDL audio still fine). So the device I2S path is silent, on top of the earlier tearing/FPS-drop. Starting a device-audio investigation+fix pass: check DeviceAudio/I2S init (pins, init order, whether `audio.tick` actually feeds the I2S buffer), and move toward a DMA-fed / pre-rendered path so audio doesn't steal the render budget or underrun. Device-unverifiable from here, so the owner will verify on hardware.

### nikola-j — 2026-06-27

⚠️ Device retest: still **crackles + drops FPS (beeper ~12 fps)** even with the non-blocking I2S feed at 8 kHz. Confirms the bottleneck is the **MicroPython per-frame PCM mixer** (synthesizing samples in Python eats the frame), not the write path.

**Decision (answering "do we need a native driver?"): yes — a native C mixer, our own focused `kc_audio` module** (mirrors `render_into`), not the full TulipCC/AMY synth (too heavy for our simple SFX model). Python sets voice params; C does the per-sample oscillator/envelope/mix. Keeps the `render_into` seam + host audio, with a Python fallback if the module is absent. Dispatched + build-verified.

### nikola-j — 2026-06-27

🔊 Audio status: the native `kc_audio` mixer + the feed-cap/ring fix made it "a bit better" but it **still crackles**. Root cause confirmed: the I2S feed is COUPLED to the render loop (`tick()` once per ~50–60 ms frame on core 0) → the DMA ring drains during long draws → under-run.

**Fix in progress (owner's call, matches research §5.3 / PixelRoot):** move the I2S feed to a **dedicated core-1 native task** so audio is topped up continuously, decoupled from rendering. MicroPython's VM stays on core 0; the C task runs on core 1. I2S is on its own pins (no #40 shared-bus issue). Tracked in the new core-1-audio issue.

### nikola-j — 2026-06-27

✅ Verified on device (owner: "sound is fine") — closing. Final state: native `kc_audio` C mixer; **core-1 I2S feeder** (default, decoupled from the render loop → no FPS cost) with a **hardened single-core fallback** (`KC_AUDIO_CORE1=False`, top-up-ring → also crackle-free); both play looping `music()` + rapid overlapping `sfx()` correctly (the Battle City rapid-sfx regression — a GC `id()`-reuse bug — fixed via a monotonic gen counter). 8 kHz mono.

"Maybe could be better" (owner) — future polish, not blockers: higher sample rate / stereo, more channels. The **on-device music *editor*** (compose tunes on the device — part of this issue's original title) was NOT built; the audio *playback/API* + an SFX demo cart are. Tracking the editor separately so closing this doesn't drop it.
