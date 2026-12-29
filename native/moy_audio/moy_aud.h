// moy_aud: the kernel's audio -- sessions over libmoy's synth, the one mix
// the speaker plays, and the sample voice (docs/history/kernel_survival_2026-10.md
// section 5). libmoy/ is the synth and is vendored; this is ours.
//
// A SESSION is a row of kind AUDIO in a table of MOY_AUD_SESSIONS, owned by an
// OWNER id (a cart run, the wallpaper, the Music editor): an owner holds at most
// one, and opening another for it closes the old one first. Each session has its
// own bank and its own libmoy state, both in PSRAM. FOCUS names the audible one;
// the others are muted, not stopped: their verbs change their state and nothing
// of it reaches the mix until they are focused. With no session focused the mix
// is silence (plus the render-ahead streams).
//
// The LEVEL a session plays at is the lower of the console's (moy_aud_volume,
// the Settings row) and the session's own (moy_aud_level, SPEC.md 8.2's
// volume() verb), so a cart can turn itself down but never past the console.
//
// THE MIX (moy_aud_render) is the focused session's synth, then its sample
// voices, then every open render-ahead stream at the console's level
// (moy_audio_snd.h), then the background stream (the media service,
// native/moy_media), under the one lock; where the board's output is stereo
// at twice the mix's rate (moy_aud_render_st) the streams are added after the
// upsampling. What
// pulls it is the board's feeder task (moy_aud_out.c) or, where there is
// none, the host's or the browser's per-frame pull.
//
// A bank is parsed OUTSIDE the lock into a fresh bank and swapped in under it,
// so the feeder never waits on a parse: the lock is held for a pointer swap and
// the play's carry onto it, microseconds, whatever the bank's size.
//
// Every call returns MOY_AUD_OK or a code; a handle that names no live row is
// MOY_AUD_STALE and changes nothing.

#ifndef MOY_AUD_H
#define MOY_AUD_H

#include "moy_platform.h"

#include <stddef.h>
#include <stdint.h>


#define MOY_AUD_SESSIONS 4u     // sessions at once: cart runs, the editor, the wallpaper
#define MOY_AUD_CLIPS 32u       // sample clips loaded at once
#define MOY_AUD_SAMPLE_VOICES 4 // per session, one per channel

enum {
    MOY_AUD_OK = 0,
    MOY_AUD_STALE = 1,      // the handle names no live session or clip
    MOY_AUD_FULL = 2,       // every row is taken
    MOY_AUD_NOMEM = 3,      // the allocator refused; nothing changed
    MOY_AUD_BANK = 4,       // the bank text was refused: the session plays a silent bank
    MOY_AUD_BAD = 5,        // an argument out of range
};

// -- sessions ---------------------------------------------------------------

// A session for `owner` (nonzero) over `bank_json` (`n` bytes, NULL for a
// silent bank). OK and BANK both leave `*s` live; it is not focused.
int moy_aud_open(uint32_t *s, uint32_t owner, const char *bank_json, size_t n);
// The bytes a session takes: its mixer and its bank.
size_t moy_aud_session_bytes(void);
// Replace the session's bank: an edit of it. What plays goes on where it is,
// over the new bank's sounds and songs at the same indices (a step or a row
// keeps its place as a fraction of its length, so a tempo change keeps the
// beat); a lane of the playing row whose sound changed plays the new one from
// where the row is, and a sound or song the new bank lacks stops.
int moy_aud_bank(uint32_t s, const char *bank_json, size_t n);
// How many distinct clip files (SPEC.md 8.4) the session's bank names, whose
// PCM its host hands over with moy_aud_clip; -1 for a stale handle.
int moy_aud_clips(uint32_t s);
// A clip file of the session's cart (SPEC.md 8.4): `frames` signed 16-bit
// frames at MOY_A_CLIP_RATE, copied, kept under `name` and attached to this
// bank and every one the session parses after, until the same name comes
// again or the session closes. Past MOY_A_CLIP_FRAMES only 2 s are kept. At
// most MOY_A_CLIP_FILES names: past that FULL, unless one is no longer in the
// bank, whose slot it takes.
int moy_aud_clip(uint32_t s, const char *name, const int16_t *pcm, size_t frames);
// Make `s` the audible session; 0 focuses none. The first focus of a live
// session, or the first stream (moy_audio_snd.h), starts the board's output
// (moy_aud_out_start), never earlier.
int moy_aud_focus(uint32_t s);
uint32_t moy_aud_focused(void);
// Voices silenced, bank and state freed; a focused session leaves the mix.
int moy_aud_close(uint32_t s);
// A VM's sessions end with it: the binding marks each it opens, and the
// kernel closes them all when a VM ends (a soft reset or a stop), so none is
// left inside the free run a stop gives the next run. The count closed.
int moy_aud_vm_owned(uint32_t s);
int moy_aud_close_vm(void);

// SPEC.md 8.2, one entry per verb, addressed to a session.
// sfx(n, chan, offset, length): libmoy's moy_audio_sfx, chan -1 its round-robin
int moy_aud_sfx(uint32_t s, int n, int chan, int offset, int length);
int moy_aud_beep(uint32_t s, float freq_hz, float dur_s);
int moy_aud_music(uint32_t s, int track, int loop);
int moy_aud_music_stop(uint32_t s);
int moy_aud_stop(uint32_t s, int chan);                // chan < 0: everything
int moy_aud_level(uint32_t s, int level);              // the cart's volume(), 0..7

// Bit c per sounding voice, bit 4 a music track, bit 5 the beep, bit 7 a
// sample voice; bit 6 a compiled cart's stream holding frames. `s` 0: the
// focused session.
int moy_aud_active(uint32_t s, uint32_t *mask);

// The console's level, 0..7: every session plays at most this loud.
void moy_aud_volume(int level);
int moy_aud_console_level(void);
// Every session, every sample voice and the stream silent from the next
// chunk the mix renders. Nothing is closed.
void moy_aud_hush(void);

// -- the sample voice (#70) ---------------------------------------------------

// A clip of `frames` signed 16-bit mono frames at `rate` Hz, copied into PSRAM
// resampled to the mix's rate. The caller frees it; a playing voice stops then.
int moy_aud_sample_load(uint32_t *h, const int16_t *pcm, size_t frames, int rate);
// Play clip `h` on the session's sample channel `chan` (0..3; < 0 the first
// idle one, else channel 0), replacing what that channel played.
int moy_aud_sample_play(uint32_t s, uint32_t h, int chan);
int moy_aud_sample_free(uint32_t h);

// -- the mix ------------------------------------------------------------------

void moy_aud_set_rate(int rate);
int moy_aud_rate(void);
// Mix `n` frames into `out` (overwritten): what the speaker plays next.
void moy_aud_render(int16_t *out, int n);
// THE BACKGROUND STREAM: `fn` adds `n` frames in the output's format
// (moy_aud_out_rate and _channels: stereo interleaved where the output is)
// into the mix at the console's level, ducked while the focused session
// sounds (`duck`); it runs on the feeder's task under the lock. NULL: none.
// The media service sets it.
typedef void (*moy_aud_bg_fn)(int16_t *out, int n, int console, int duck);
void moy_aud_bg(moy_aud_bg_fn fn);
// The stream let go if it is still `fn` (another may have taken its place).
void moy_aud_bg_end(moy_aud_bg_fn fn);
// The output frames the mix has rendered: inside a background stream's call,
// the place in the output of the call's first frame (moy_aud_out_clock's
// count).
uint32_t moy_aud_rendered(void);
// THE STEREO OUTPUT (a board's MOY_AUDIO_STEREO: the P4s'). The sessions mix
// at the mix's rate, mono, as on every board; the feeder takes `n` frames (n
// even) of 16-bit stereo, interleaved, at twice that rate: the sessions'
// mix upsampled once, 2x (moy_aud_up2), the render-ahead streams added at the
// output's rate, both channels the same, then the background stream added in
// stereo. Absent where the board's output is mono.
void moy_aud_render_st(int16_t *out, int n);
// The 2x upsampler: a half-band FIR, its interpolated phase
// 2 x MOY_AUD_UP_TAPS taps (Kaiser, beta 7.5, Q14, summed in 32 bits), so
// flat to 10 kHz and -6 dB at 11,025 Hz, with an image at or above 12.05 kHz
// 74 dB down by its design (tests/test_audio_upsample.py holds 70 on what it
// plays). `n` frames
// of `in` become 2n of `out`, MOY_AUD_UP_TAPS frames late; `u` carries the
// history from one call to the next, zeroed to start.
#define MOY_AUD_UP_TAPS 28
typedef struct {
    int16_t h[4 * MOY_AUD_UP_TAPS];     // the last 2 x TAPS frames, twice over
    uint32_t at;
} moy_aud_up_t;
void moy_aud_up2(moy_aud_up_t *u, const int16_t *in, int n, int16_t *out);
// THE OUTPUT RATE WHERE NO FEEDER RUNS (the host, the browser's page, whose
// AudioContext names it): the sessions still mix at the mix's rate, so a cart
// sounds as it does on every board, and moy_aud_render_out upsamples that mix
// once -- 2x through moy_aud_up2, then linearly to `rate` (exactly the 2x at
// twice the mix's rate) -- before the render-ahead streams and the background
// stream are added at `rate`. moy_aud_out_rate() is then `rate`, which the
// media service resamples to. 0, or the mix's own rate: render_out is
// moy_aud_render. Set before a stream opens; setting it starts the
// upsampler from silence. Absent on a board, whose feeder is the output.
void moy_aud_out_rate_set(int rate);
int moy_aud_out_rate_get(void);
void moy_aud_render_out(int16_t *out, int n);

// The self-dump: `n` frames of session `s`'s synth alone, rendered from its
// state into `out` without the speaker's mix. STALE, or BAD for the focused
// session, whose state the feeder is advancing.
int moy_aud_dump(uint32_t s, int16_t *out, int n);

// What the mix and the output have done since boot. The seam is rendered_out
// against written: a ratio above 1 is mixer time that never reached the
// speaker (a frame rendered by anything but the feeder, or a block it dropped).
typedef struct {
    uint32_t rendered;          // frames moy_aud_render mixed
    uint32_t written;           // frames the output accepted (the feeder task)
    uint32_t underruns;         // the output ring ran a whole ring behind
    uint32_t verbs;             // verb calls on any session
    uint32_t trig;              // sfx and music verbs counted for latency
    uint32_t trig_us_last;      // verb to the first chunk that mixed it, us
    uint32_t trig_us_max;
    uint32_t lock_wait_us_max;  // the longest the feeder waited for the lock
    uint32_t lock_hold_us_max;  // the longest a verb or a bank swap held it
    uint32_t bank_parse_us_max; // the longest parse, outside the lock
    uint32_t hush_at;           // `rendered` when the last hush came
    uint32_t loud_at;           // `rendered` at the end of the last chunk with a non-zero sample
    uint32_t rendered_out;      // `rendered` as the feeder's last write completed
} moy_aud_stats_t;

void moy_aud_stats(moy_aud_stats_t *st);
// Zero the latency and lock maxima (the counters keep counting).
void moy_aud_stats_reset_max(void);

// -- the trace ------------------------------------------------------------------

// While on, every session call is recorded: (slot, verb, a, b, c, d), c and d
// sfx's offset and length and 0 for every other verb. The session
// trace in tests/test_semantic_traces.py and the drain's one-call-per-op count
// read it. Off by default; turning it on clears it.
enum {
    MOY_AUD_T_OPEN = 1, MOY_AUD_T_BANK, MOY_AUD_T_FOCUS, MOY_AUD_T_SFX,
    MOY_AUD_T_BEEP, MOY_AUD_T_MUSIC, MOY_AUD_T_MUSIC_STOP, MOY_AUD_T_STOP,
    MOY_AUD_T_LEVEL, MOY_AUD_T_CLOSE, MOY_AUD_T_VOLUME, MOY_AUD_T_HUSH,
    MOY_AUD_T_SAMPLE,
};
#define MOY_AUD_TRACE_ROWS 64u
#define MOY_AUD_TRACE_COLS 6u
void moy_aud_trace_on(int on);
// Copies up to `max` rows of MOY_AUD_TRACE_COLS int32 each into `rows`; returns the rows.
size_t moy_aud_trace_read(int32_t *rows, size_t max);

// -- the output (moy_aud_out.c on a board; absent elsewhere) --------------------

enum {
    MOY_AUD_OUT_NONE = 0,       // not started: no session has been focused, or the
                                // last start found no memory and the next asks again
    MOY_AUD_OUT_RUNNING = 1,
    MOY_AUD_OUT_FAILED = 2,     // the codec or the channel is dead: this board has no audio
    MOY_AUD_OUT_ABSENT = 3,     // this build has no output (host, browser)
};
int moy_aud_out_start(void);    // idempotent; the state it leaves
// What the speaker keeps for good, made at the boot where that matters
// (moy_aud_out.c, MADE AT THE BOOT), still silent and off.
void moy_aud_out_reserve(void);
int moy_aud_out_holds(void);    // whether that memory is taken, sounding or not
// What the output plays: its rate (the mix's where it has none) and channels.
int moy_aud_out_rate(void);
int moy_aud_out_channels(void);
int moy_aud_out_state(const char **why);
// How far ahead of the speaker the mix renders once the output runs, ms: its
// DMA ring and one block (0 where there is no output).
int moy_aud_out_lead_ms(void);
// THE SPEAKER'S CLOCK: output frame `*frame` (moy_aud_rendered's count) is
// heard at `*heard_us` (moy_now_us's clock), as of the feeder's last write:
// that write's end plus the DMA ring, which a frame written into a buffer
// the DMA has just sent waits out whole. False while no output runs.
bool moy_aud_out_clock(uint32_t *frame, int64_t *heard_us);
// The AUDIORATE line (the speaker's rate against the mix's, the seam, the
// ring's misses, the lock and the trigger latency, and the open render-ahead
// streams summed as queued/played/starved/room/depth), written into `buf`, once
// per call with at least a second since the last; 0 when there is nothing new.
size_t moy_aud_out_probe(char *buf, size_t cap);

// Between the mix and the output: the lock (a no-op until a feeder exists),
// the clock, whether anything plays a compiled cart's stream, the shallow ring
// that stream asks for, and what the output counts into moy_aud_stats.
void moy_aud_lock(void);
int moy_aud_trylock(void);      // 1: taken without waiting
void moy_aud_unlock(void);
uint64_t moy_aud_now_us(void);
int moy_aud_out_plays(void);    // the feeder runs, its speaker set up
void moy_aud_out_shallow(int on);
int moy_aud_out_is_shallow(void);   // a program's own stream plays, from a ring of some 23 ms
// The microphone's receive half where it shares the speaker's I2S (a P4's
// ES7210, moy_mic.h): enabled while the mic is held, its DMA ring held no
// longer, read by its task. -1 where this build has none.
int moy_aud_out_rx_enable(int on);
int moy_aud_out_rx_read(void *buf, size_t bytes, size_t *got, uint32_t timeout_ms);
void moy_aud_count_out(uint32_t written, uint32_t underruns);
// The render-ahead stream `s` (moy_audio_snd.h), or with `s` 0 every open
// stream summed: frames queued, played and starved since its open (a closed
// stream's until its id opens again), and an open stream's room and depth;
// `open` the streams the feeder mixes. 0 before the stream (or any, with `s`
// 0) was first opened.
int moy_aud_snd_counts(int s, uint32_t c[5], int *open);

#endif // MOY_AUD_H
