# #82 — P4: audio — ES8311 codec bring-up (sfx/music are silent on the desktop board)

- **State:** CLOSED
- **Labels:** maturity:idea, area:audio, area:p4, build:device
- **Author:** nikola-j
- **Created:** 2026-07-12
- **Updated:** 2026-11-01
- **Closed:** 2026-11-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/82

## Description

Split out of #58 (the port ledger) so the non-perf tail has its own trackable items.

## Problem

The console runs on the P4 glass but is **silent** — `sfx()`/`music()` have no audio backend on this board. The Waveshare 7B has a real codec path: **ES8311 codec @ I2C 0x18** (+ ES7210 quad-mic @ 0x40 on the same bus), **I2S MCLK=13 / WS=10 / BCLK=12 / DIN=11 / DOUT=9, PA enable = GPIO53** (board map in `firmware/esp32_p4_wifi6_touch_lcd_7b/README.md`, from the factory xiaozhi sources).

## Work

1. **Codec init**: ES8311 register bring-up over I2C (clocking for the chosen sample rate, DAC path, volume), PA enable on GPIO53. The factory xiaozhi firmware + Waveshare demos are the reference for a known-good register sequence.
2. **PCM feed**: wire the existing `AudioEngine` software synth into `machine.I2S`. Mainline MicroPython supports non-blocking I2S with an IRQ callback — that may make the S3's core-1 feeder design (#49) unnecessary here; measure against the frame loop before copying it.
3. **Console wiring**: the P4 `make_api` grows the same `sfx`/`music`/`volume` backend the T-Deck has; the seed carts' sounds are the acceptance test.
4. **Frame-budget check on glass**: the feed must not eat the ~60fps the #58 async-overlap path just bought.

## Acceptance

Seed carts' `sfx()`/`music()` audible on glass; the music editor's (#50) PLAY preview works; no measurable fps regression on the #58 roster.

Later/maybe: mic input via the ES7210 — recording ties into #70 (sound packs / voice clips), which would make the P4 the natural recording desk.

Refs: #58 (port ledger), #49 (S3 I2S feed design), #50 (music editor), #70 (voice clips).

## Comments (2)

### nikola-j — 2026-11-01

Done: the ES8311 codec is up on both P4s (9c67cb3ab, da703624e, d8c9845d5; native/moy_audio/moy_codec_es8311.c). #224's P4 audio gate shows it RUNNING on both P4s: codec 0x8311 with 0/23 registers differing, ratio 1.0000, 0 underruns.

### nikola-j — 2026-11-01

To be precise: it has been heard on the Waveshare P4. On the Guition P4 the codec answers and the stream runs clean, but our unit has no speaker, so nobody has listened to it.
