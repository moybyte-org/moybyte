# #97 — [tracker] Audio engine — sfx/music playback + samples

- **State:** OPEN
- **Labels:** tracker, area:audio, maturity:device
- **Author:** nikola-j
- **Created:** 2026-07-14
- **Updated:** 2026-11-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/97

## Description

**Living tracker** for the shared audio engine (sfx/music) and sample/voice work. Authoring lives in the Music editor (#92).

**Maturity:** ⑤ device; sfx/music play on the T-Deck. There is one synth on every tier: libmoy, vendored from moy-spec (`native/moy_audio/libmoy/`), which the host binds too (`runtime/audio_binding.py`). A compiled cart's `snd` PCM stream is mixed in after it (265175a0).

**Known gaps / wishlist** (add freely):
- [ ] Sound packs: recorded PCM clips in numbered slots + a recorder cart + engine PCM voice (#70)
- [x] P4 audio backend: ES8311 codec bring-up (#82, closed). Both P4s play sound.
- [x] More waveforms / effects: 8 waveforms, per-note effects and four-channel music shipped in the engine (#170, 974a4c2f). Authoring them is #171.
- [ ] Music Player app + internet radio (#110)

**Member issues:** #70 · #110 (nested below).

## Comments (2)

### nikola-j — 2026-08-09

**Heard on a T-Deck — owner-verified 2026-08-09, firmware 0.9 over OTA.**

The vendored libmoy synth shipped in v0.9 with host evidence only: `tests/test_audio_parity.py` diffs every sample against the vendored C, which proves the Python twin faithful and says nothing about whether I2S comes up on glass. It does, on a board that took the update over the air.

**The game sounds changed audibly, and the change has a direction worth recording.** `_sample_wave` before `c5d594e` returned ±1.0 for *both* square and triangle — equal peaks (organ reached 1.5, phaser was halved back to 1.0). SPEC.md §8.3 pins the synth to PICO-8's measured output instead, whose instrument loudness is deliberately unequal, with the triangle family peaking at about twice the square family. So triangle-family parts now sit roughly twice as loud against a square lead as they used to.

That is the intended behaviour, not a regression — but the seed carts were authored against the old balance, so **a cart whose lead has gone quiet under its accompaniment is a cart mix to fix in its `sounds.json` vol column**, never a synth to 'correct' locally. Nothing will catch it automatically: §8.3 exempts audio from pixel conformance, so there is no golden to drift from.

Recorded in CLAUDE.md's audio section (`4780f6f`), which had no on-glass data point for the synth until now.

### nikola-j — 2026-08-11

moycore stage 0 landed (`ff69071`): the host now binds the vendored libmoy audio through ctypes (`runtime/audio_binding.py` + `runtime/moyhost_audio.c`, double-widened build cached under `.build/host_audio/`, pre-built by `make setup`). The hand-maintained Python twin synth is DELETED — the strict parity suite had proven it bit-identical to the double-widened C, so the swap moved no sample the host plays. No fallback synth anywhere now (owner call, KISS): a build without moy_audio, or a host without a compiler, plays silence. `AudioEngine` survives as the bank/model holder on every tier; `test_audio_parity` re-pointed at the binding (strict pass = marshalling pin); twin-internal voice tests re-expressed via an `active_channels()` mask. One synthesizer, every tier — the twin's drift class (equal-loudness, truncated fractional speeds) dies with it.
