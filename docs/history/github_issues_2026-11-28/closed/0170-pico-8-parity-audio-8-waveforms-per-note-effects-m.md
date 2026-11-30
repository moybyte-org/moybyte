# #170 — PICO-8-parity audio: 8 waveforms, per-note effects, multi-channel music

- **State:** CLOSED
- **Labels:** maturity:host, area:audio
- **Author:** nikola-j
- **Created:** 2026-07-28
- **Updated:** 2026-07-29
- **Closed:** 2026-07-29
- **URL:** https://github.com/moybyte-org/moybyte/issues/170

## Description

Owner's call: **p8 is the least amount of fidelity we should offer.** The current model (4 waves, no effects, 1-channel music) makes ported p8 carts audibly wrong even after the #151 melody/tempo fixes — the flatten throws away 3 of 4 music channels and every effect column.

## Scope
- **8 waveforms**: keep 0–3 frozen (square/tri/saw/noise), add 4 pulse, 5 organ, 6 tilted saw, 7 phaser — a 1:1 cover of the p8 instrument set.
- **Effect column**: note grows an optional 4th field, p8 numbering (1 slide, 2 vibrato, 3 drop, 4 fade-in, 5 fade-out, 6/7 arpeggio fast/slow). 3-element notes stay valid and serialize unchanged.
- **Multi-channel music**: a pattern row may be a list of up to 4 SFX ids. Music claims voices from the top (voice 3 = row channel 0, so legacy 1-channel tracks behave identically); SFX round-robin across the remainder.
- **C mixer parity** (`moy_audio`): same math byte-for-byte on the S3's core-1 task; `voice_set`/`voice_read` grow the new per-voice state (phase2/prev-note) behind optional args.
- **Importer goes lossless**: `tools/import_p8.py` maps all 8 instruments 1:1, keeps the effect nibble, and imports `__music__` rows verbatim (fixed channel positions) — the melody-channel flatten is deleted.
- Spec §8 + docs/moy_cart_api.md updated; wasm runner rebuilt for moy-spec.

## Non-goals (follow-ups)
- Multi-channel authoring in the on-device music editor (it stays single-channel-safe: edits channel 0 of a list row, cycles all 8 waves).
- p8 custom instruments (SFX-as-instrument), per-channel music speeds, SFX-internal loop ranges.
- Bit-exact p8 waveform shapes — ours are engine-native approximations; host==device parity is the invariant, p8 parity is musical, not sample-exact.

---

## Status (2026-07-29) — web player DONE, owner-verified "perfect"

Shipped across four rounds (see comments for the per-round forensics):

1. `19c390e` — the model: 8 waves, effect column, multi-channel music; C mixer parity (byte-identical harness); lossless importer; spec §8.
2. `decb87d` — SFX **loop ranges** (`loop_start`) + **per-row pattern lengths** (`row_secs`) by the zepto8-verified rule (first non-looping channel; all-looping → slowest). This was the audible "half the music / cuts off" fix.
3. `10f8b85` — web transport: ~120ms top-up **cushion** (page reports queue depth) + the **`moy_audio` C mixer compiled into the wasm** as a usermod (step median 6.5→3.2ms; headless probe 152→535fps).
4. `37ee946` — **AudioWorklet ring** playback: one continuous stream, no per-chunk resample seams (the residual clicking).

Owner verdict in the web player: **faithful, no crackle, no slowdown — "now it's perfect."**

### Remaining before close
- [x] **S3 on-glass listen** — owner-confirmed 2026-07-29: the board plays correctly with the full #170 mixer.
- [x] Multi-channel **authoring** in the music editor — split out as #171 (was a declared non-goal here).

**All done — closing.**

## Comments (6)

### nikola-j — 2026-07-28

Shipped in `19c390e` (kidcode) + `0888219` (moy-spec). Everything in scope except the on-glass listen:

- **Engine** (`runtime/audio.py`): 8 waves, effect column (p8 numbering, optional 4th note field — 3-element steps serialize byte-identically), multi-channel music rows claiming voices from the top. Worst case (4 voices, all effects) renders a 60fps frame of 11kHz PCM in **1.56ms CPython**.
- **C mixer** (`moy_audio`): ported byte-for-byte — a new standalone parity harness compiles the real `modmoy_audio.c` against stub MP headers and proves **38k frames byte-identical** to the Python engine across all 8 waves + 7 effects at 8000/11025Hz. `voice_set` grew 3 optional trailing args (phase2/prev-note), the core-1 fold-back carries them.
- **Importer**: lossless — 8→8 instrument map, effect nibble verbatim, all 4 `__music__` channels at fixed positions (melody flatten deleted). Celeste imports with 611 effect notes, organ/phaser-heavy waves, 2–3 channel rows on all 5 tracks.
- **Spec §8 + RATIONALE** updated and pushed; the vendored converters + the rebuilt runner wasm shipped in moy-spec. Wasm probe: celeste title plays 3 voices, PCM on 240/240 frames, 155fps headless, boot 134ms.
- **Editor**: safe over imported tracks (edits channel 0 of a list row, shows `SFX n+2ch`, deep-copies rows in undo/dup paths), cycles all 8 waves.

**Remaining before close:**
- [ ] S3 on-glass listen of the new C mixer (flash + play a ported cart; the parity harness covers the math, not the I2S path)
- [ ] Multi-channel authoring in the music editor (follow-up per the issue's non-goals)
- [ ] Web player worth a browser listen of celeste vs real p8 for a musical verdict on the approximated waveshapes

### nikola-j — 2026-07-28

**Round 2** (`decb87d` / moy-spec `HEAD`) — owner report: "only half the music, cuts off randomly then continues." Both causes found in the celeste data and fixed:

1. **SFX loop ranges were dropped.** Most p8 accompaniment sfx are loop-flagged (`[0,32)`, `[0,16)`) and repeat until the row ends; played one-shot they died mid-row. → `SFX.loop_start` + voice wrap in engine **and** C mixer (parity harness re-run: still byte-identical). The loop-end-0 length trick imports too.
2. **Row tempo followed ch0 blindly.** The real p8 rule (read out of zepto8's source — the wiki's "all-looping = infinite" is wrong; celeste's title would stall): pattern length = first **non-looping** channel's notes at its own tick rate; all-looping → the **slowest** channel. Rows with a fast looping arp on ch0 under a slow melody advanced 4× early. → `MusicTrack.row_secs` (per-row seconds, 0 = hold), computed from raw sfx ticks at import.

Celeste now: rows last their true 4.27/8.53 s, all three voices sound together, and a 40 s trace shows channels entering/leaving with the arrangement. 1845 tests green; spec §8.1 documents both fields; runner wasm + vendored importer shipped.

### nikola-j — 2026-07-28

**Round 3** (`10f8b85` / moy-spec `18a29fa`) — owner verdict after round 2: *faithful, but "a bit of crackle and slowdown."* Both were web-player pipeline issues, not model issues:

- **Crackle** — the page scheduled each frame's PCM with a 20ms margin, i.e. no cushion at all; any late frame under-ran it. Now the page reports its scheduled-ahead depth (`MOY.step(dt, ahead)`) and `_RunnerAudio` tops a ~120ms cushion back up each frame — the browser twin of `device_audio`'s ring top-up.
- **Slowdown** — the Python per-sample synth costs whole milliseconds per frame under wasm. The **`moy_audio` C mixer now compiles into the wasm as a usermod** (no-IDF kernel half, same single source as the T-Deck — the "one synth, three targets" plan realized) and the runner uses the device legacy feed's `voice_set`/`render`/`voice_read` block pattern. Probe: step median **6.5 → 3.2 ms**, cushion steady at target, native path confirmed in the shipped wasm.

Cost: sfx triggered during play are mixed ~120ms ahead, so effect latency rose from ~20ms to ~120–140ms. If that reads as laggy blips in playtesting, the knob is `web_boot._AUDIO_TARGET`.

### nikola-j — 2026-07-28

**Round 4** (`37ee946` / moy-spec `dfc8668`) — owner: still some clicking after round 3. The residual source was the *playback* path: every frame's PCM chunk became its own `AudioBufferSource` at 11025Hz in a 48kHz context, so the browser resampled each ~184-sample chunk independently (edge artifact per boundary) and rounded each `start()` to the context's sample grid — a seam ~60×/second that no cushion can mask.

`playPCM` now feeds **one AudioWorklet** pulling from a sample ring with continuous linear resampling across chunk boundaries; starvation decays to zero instead of hard-cutting; the worklet reports queue depth for the cushion feedback; the chunk scheduler stays as the no-worklet fallback (swap only at a stream gap). Lives in the shared `PAGE_CORE`, so the host web console and device webview inherit it.

Bonus from round 3's native mixer measured properly: headless probe 152 → **535 fps** (the Python synth really was the frame cost).

If any clicking *still* survives this, it's no longer transport — it's the synth's own phase-reset steps on note triggers (real p8 has a soft attack), and the fix would be a 1–2ms attack/release ramp in the mixer (needs the usual three-target parity pass).

### nikola-j — 2026-07-29

Owner verdict on the web player after round 4: **"ok now its perfect"** — faithful arrangement, no crackle, no slowdown, no clicking. Body updated with the final status; staying open only for the S3 on-glass listen (+ the editor-authoring follow-up).

### nikola-j — 2026-07-29

Owner flashed the S3: **"s3 worked with new audio"** — the upgraded C mixer (8 waves, effects, loop ranges, multi-channel music) is hardware-confirmed on the MAX98357/core-1 path. That was the last open item; the music-editor authoring follow-up is split out as #171. Closing — the full p8-parity audio chain (host reference == S3 C mixer == wasm runner) is shipped, owner-verified on both the web player and the board.
