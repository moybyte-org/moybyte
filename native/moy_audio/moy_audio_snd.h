// The render-ahead streams (docs/os_2026-11/hardware.md section 2) into this
// board's speaker: each open compiled run's `snd` (moy-spec SPEC.md 16.9),
// which moycore reaches from the engine's thread or its timed audio lane
// (native/moy_wasm/moy_wasm_session.h), a native game's (moy_os.h) and a
// Python process's `moybyte.snd`, each its own stream with its own ring. Each
// stream is libmoy's moy_stream, and the feeder adds every open one after the
// synth in every block it renders, saturating, at the console's level; a
// stream plays whether its run has the focus or not.
//
// Built when moy_audio is in the image, whose cmake defines MOY_AUDIO_SND. A
// board without it has no speaker to reach, and moycore leaves the binding's
// `snd` callback NULL: the binding drains the stream by the clock instead.

#ifndef MOY_AUDIO_SND_H
#define MOY_AUDIO_SND_H

#include <stdint.h>

// moy_wasm.h's MOY_WASM_SND_RATE and MOY_WASM_SND_DEPTH; moycore checks that
// they agree.
#define MOY_AUDIO_SND_RATE  22050
#define MOY_AUDIO_SND_DEPTH 2048

// The ring's depth in frames an app may choose (hardware.md section 2's
// render-ahead ring): shallower is lower latency, deeper outlasts a longer
// stall. MOY_AUDIO_SND_DEPTH is moy-spec's and the default.
#define MOY_AUDIO_SND_MIN 64
#define MOY_AUDIO_SND_MAX 65536

// The streams open at once: moycore's four runs, a native game and a process.
#define MOY_AUDIO_SND_STREAMS 6

// Open an empty stream `depth` frames deep (0: MOY_AUDIO_SND_DEPTH), its
// counters at zero, the output started for it: its id,
// 1..MOY_AUDIO_SND_STREAMS, when the feeder is running and will play it; 0 when nothing would, the depth is outside
// MIN..MAX or every stream is open; -1 when its ring does not fit THE SHARES'
// RINGS cap (native/moy_play/moy_play.h) or PSRAM. One ring of the default
// depth is reserved, and the first open of that depth or shallower takes it
// while no other stream holds it; any other ring is the open's, taken from
// the ledger's RINGS row (native/moy_kernel/moy_mem.h) and given back at the
// close.
int moy_audio_snd_open(uint32_t depth);

// Make the reserved ring ahead of the first open (the board's kernel, before
// the VM's first area); the first open makes it otherwise.
void moy_aud_reserve(void);

// Queue up to `n` frames of little-endian signed 16-bit mono into stream `s`
// and return how many fitted; with `n` 0, the room. 0 for a stream not open.
// Any thread.
uint32_t moy_audio_snd(int s, const uint8_t *pcm, uint32_t n);

// Drop what stream `s` queued, stop mixing it and give its ring back. Its
// counters stay readable until the id opens again.
void moy_audio_snd_close(int s);

// Every stream closed: a soft reset's, which ends every run that has one with
// no VM left to close it (a VM stop's run plays on, and keeps its own).
void moy_audio_snd_close_all(void);

// Drop what stream `s` queued and stop mixing it, from any task, the ring
// kept until the close: what a struck timed lane's monitor calls
// (native/moy_wasm/moy_wasm_session.h).
void moy_audio_snd_mute(int s);

#endif
