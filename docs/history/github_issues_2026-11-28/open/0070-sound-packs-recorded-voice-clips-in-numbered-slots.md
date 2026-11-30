# #70 — Sound packs: recorded voice clips in numbered slots any cart can play (recorder cart + engine PCM voice)

- **State:** OPEN
- **Labels:** maturity:idea, area:audio, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-07-04
- **Updated:** 2026-07-23
- **URL:** https://github.com/moybyte-org/moybyte/issues/70

## Description

## What

A **sound pack** system: a named set of short RECORDED clips in numbered slots (`0, 1, 2, …`) that any cart can load and play — plus the two pieces that make it real: a PCM **sample voice** in the shared AudioEngine (today the engine is chip-tune synth only — square/triangle/noise note steps, no sample playback anywhere in the stack), and a **recorder cart** ("Voice Box") so a parent/kid fills the slots fast.

First user: **Letter Blitz** says the letter in the parent's recorded voice on every pop and on the FIND cue — real phonics; a parent's voice beats any TTS for a child. But packs are general: numbers, color names, animal sounds, "GREAT!"/"WOW" cheers, a pet cart's reactions…

## Why

Sound is half the charm (see #16 / #50 for the chiptune half), and recorded *voice* is the one thing the synth can never do. A slot-indexed pack keeps it dead simple for carts (play slot `n`) and dead simple for recording (walk the slots in order).

## Design: packs, slots, scripts

- A pack is a folder: `sound_packs/<name>/` with `pack.json` + one clip per slot (`000.pcm`, `001.pcm`, …).
- `pack.json` carries the **script**: an ordered list of labels, one per slot — `{"name": "alphabet", "labels": ["A", "B", …, "Z"], "rate": 8000}`. The labels ARE the recording prompts: the recorder cart walks the script (record → instant playback → auto-advance to the next slot), so filling all 26 letters takes a couple of minutes.
- The console ships pack **templates** (alphabet, numbers 0–9, colors, cheers): a `pack.json` with labels but no clips. A template is also the contract a cart codes against — Letter Blitz plays `slot = letter index`, always.
- Cart API sketch: `pk = load_pack("alphabet")` → `pk.play(0)`; returns `None` when the pack isn't recorded, so carts degrade gracefully (Letter Blitz keeps its per-letter note arpeggio as the fallback and layers the voice on top when present).
- **Recording is privileged**: a `microphone` manifest permission, capability-gated exactly like `network` (#38 pattern). Playback is unprivileged.
- **Privacy**: packs are the family's actual voice. They live on SD / in the local store, default `safe_to_share: false`, and sharing a cart shares the slot *contract* (the template), never the recordings.

## Phases

1. **Engine PCM voice + pack playback** (host + device + web): add a sample voice type to `runtime/audio.py`. The host SDL path, headless tests, and the web view all consume `engine.render()` PCM already, so samples reach the browser for free; the device's core-1 C mixer (`moy_audio`) needs a PCM voice added (legacy python-feed fallback covers old builds). `load_pack`/`play` in both `make_api`s + Letter Blitz integration + a starter alphabet pack recorded on the PC to prove the loop end-to-end.
2. **Voice Box recorder cart**: template picker → script walk → record / playback / redo per slot, colored tiles showing progress. Capture first via the **web view** (browser `getUserMedia` on the parent's phone → downsampled PCM up the existing WebSocket) and/or the host PC mic; writes the pack to the store/SD.
3. **On-device mic**: the T-Deck has an onboard I2S microphone per LilyGO's schematic; nothing in our firmware drives it yet. It would be a second I2S channel (ESP32-S3 has two peripherals) — needs the usual on-hardware spike, and must not fight the speaker's core-1 task or the SD/display SPI constraints.

## Docs deliverable

A "sound packs" section in `docs/moy_cart_api.md` plus a short authoring guide: how a cart declares which template it plays from, and how a family records a pack. (The "future guide" home for this feature.)

## Open questions

- Clip format: 8 kHz s16 mono (~16 KB/s, ~400 KB for a full alphabet)? 8-bit/µ-law to halve it? Max clip length (1–1.5 s)?
- Pack location: global store shared by all carts (proposal) vs per-cart assets.
- Mixing: does a voice clip duck the chiptune SFX, or take a dedicated channel?
- Web-view capture transport: binary WS frames vs base64 event messages.

Relates: #16 (audio playback, closed), #50 (music editor), #38 (capability gating), #22 (web view).
