// moy_aud: sessions, the mix and the sample voice. moy_aud.h has the contract.
//
// Who touches what: the VM's thread makes every session call; the feeder task
// (moy_aud_out.c) calls moy_aud_render; a compiled cart's thread writes its
// stream (moy_audio_snd.h). The table's rows are reserved at init, so a row
// never moves; only the VM adds or releases one, so the VM reads rows without
// the lock. What the feeder reads -- the focused row's synth and sample voices,
// the console level, the streams -- changes only under the lock.

#include "moy_kmem.h"

#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

#include "moy_aud.h"
#include "moy_audio.h"
#include "moy_audio_snd.h"
#include "moy_htab.h"

#if MOY_ON_BOARD
#include "esp_heap_caps.h"
#include "py/mpconfig.h"        // the board's MOY_AUDIO_STEREO (mpconfigboard.h)
#endif

#if defined(MOY_AUDIO_STEREO) && MOY_AUDIO_STEREO
#define AUD_STEREO 1
#endif
#if defined(AUD_STEREO) || !MOY_ON_BOARD
#define AUD_UP2 1
#endif

#if !MOY_ON_BOARD
#define OUT_PIECE 64            // the output-rate render's upsampled source, frames
// The output-rate render (moy_aud_render_out): the sessions' mix upsampled
// 2x, then carried linearly to the output's rate, `pos` the place between
// `prev` and `cur` in Q16 of a source frame.
typedef struct {
    int rate;                   // the output's, 0: the mix's own
    moy_aud_up_t up;
    int16_t src[OUT_PIECE];
    int have, at;
    uint32_t pos;
    int16_t prev, cur;
} aud_out_t;
#endif

typedef struct {
    const int16_t *pcm;         // a clip's frames, or NULL: idle
    uint32_t frames, pos;
    uint32_t clip;              // the clip's handle, for free to find it
} aud_voice_t;

// A clip file of the session's cart (SPEC.md 8.4), by name: its frames in
// PSRAM, attached to every bank the session parses until it is replaced or
// the session closes.
typedef struct {
    char name[MOY_A_CLIP_NAME + 1];     // "": a free slot
    int16_t *pcm;
    uint32_t frames;
} aud_bclip_t;

typedef struct {
    uint32_t owner;
    bool vm;                    // a VM opened it (moy_aud_vm_owned): it ends with the VM
    int level;                  // the session's own, 0..7
    moy_bank *bank;
    moy_audio *a;
    aud_voice_t sv[MOY_AUD_SAMPLE_VOICES];
    aud_bclip_t bc[MOY_A_CLIP_FILES];
} aud_sess_t;

typedef struct {
    int16_t *pcm;
    uint32_t frames;
} aud_clip_t;

// A render-ahead stream (moy_audio_snd.h): its id is its index plus one.
typedef struct {
    moy_stream st;
    uint8_t open;               // the id is taken, until the close
    uint8_t on;                 // the feeder mixes it
    uint8_t made;               // opened once: its counters are readable
} aud_snd_t;

typedef struct {
    moy_htab_t *sess;
    moy_htab_t *clips;
    aud_sess_t *focus;
    uint32_t focus_h;
    int rate;
    int console;                // 0..7
    // the background stream (the media service)
    moy_aud_bg_fn bg;
    // the render-ahead streams (moy_audio_snd.h)
    aud_snd_t snd[MOY_AUDIO_SND_STREAMS];
    int16_t *pcm_ring;          // the reserved ring
    // counters
    moy_aud_stats_t st;
    uint64_t trig_at;           // a verb waiting for its first mixed chunk, us
    // the trace
    int32_t *trace;
    uint32_t trace_n;
    int trace_on;
#ifdef AUD_STEREO
    moy_aud_up_t up;            // the stereo output's upsampler
    int up_still;               // the frames of silence it has had in a row, to its history's length
#endif
#if !MOY_ON_BOARD
    aud_out_t out;
#endif
} aud_t;

static aud_t A = {.rate = 22050, .console = 7};
#define ONE16 65536u

// -- memory: PSRAM on a board, the C heap elsewhere ----------------------------

// PSRAM, zeroed.
static void *aud_alloc(size_t n) {
    return moy_kalloc(n, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK | MOY_KMEM_ZERO);
}

// The mixer's trace and the render-ahead ring, kept from their first use:
// the region (moy_kmem.h).
static void *aud_alloc_lasting(size_t n) {
    return moy_kalloc(n, MOY_LIFE_BOARD, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK | MOY_KMEM_ZERO);
}

static void aud_release(void *p, size_t n) {
    (void)n;
    moy_kfree(p);
}

static const moy_htab_mem_t aud_mem = {aud_alloc, aud_release};

static int aud_init(void) {
    if (A.sess != NULL) {
        return MOY_AUD_OK;
    }
    moy_htab_t *s = moy_htab_new(&aud_mem, MOY_KIND_AUDIO, MOY_AUD_SESSIONS,
                                 sizeof(aud_sess_t));
    moy_htab_t *c = moy_htab_new(&aud_mem, MOY_KIND_CLIP, MOY_AUD_CLIPS,
                                 sizeof(aud_clip_t));
    if (s == NULL || c == NULL || moy_htab_reserve(s) != MOY_HTAB_OK
        || moy_htab_reserve(c) != MOY_HTAB_OK) {
        moy_htab_free(s);
        moy_htab_free(c);
        return MOY_AUD_NOMEM;
    }
    A.sess = s;
    A.clips = c;
    return MOY_AUD_OK;
}

static aud_sess_t *sess_of(uint32_t h) {
    void *row;
    if (A.sess == NULL || moy_htab_get(A.sess, h, &row) != MOY_HTAB_OK) {
        return NULL;
    }
    return (aud_sess_t *)row;
}

static aud_clip_t *clip_of(uint32_t h) {
    void *row;
    if (A.clips == NULL || moy_htab_get(A.clips, h, &row) != MOY_HTAB_OK) {
        return NULL;
    }
    return (aud_clip_t *)row;
}

static void trace_row(uint32_t h, int verb, int32_t a, int32_t b, int32_t c, int32_t d) {
    if (!A.trace_on || A.trace == NULL || A.trace_n >= MOY_AUD_TRACE_ROWS) {
        return;
    }
    int32_t *r = A.trace + MOY_AUD_TRACE_COLS * A.trace_n++;
    r[0] = h ? (int32_t)(h & 0xffu) : -1;
    r[1] = verb;
    r[2] = a;
    r[3] = b;
    r[4] = c;
    r[5] = d;
}

static void trace(uint32_t h, int verb, int32_t a, int32_t b) {
    trace_row(h, verb, a, b, 0, 0);
}

static int effective(const aud_sess_t *s) {
    return s->level < A.console ? s->level : A.console;
}

// The lock, timed: the longest any caller held it is the bound on how long the
// feeder could have waited for it.
static uint64_t lock_timed(void) {
    moy_aud_lock();
    return moy_aud_now_us();
}

static void unlock_timed(uint64_t t0) {
    uint64_t held = moy_aud_now_us() - t0;
    if (held > A.st.lock_hold_us_max) {
        A.st.lock_hold_us_max = (uint32_t)held;
    }
    moy_aud_unlock();
}

// A bank parsed from `json` into fresh memory, outside the lock. *rc is OK or
// BANK (a refused text leaves a valid, silent bank).
static moy_bank *bank_new(const char *json, size_t n, int *rc) {
    moy_bank *b = aud_alloc(sizeof(moy_bank));
    if (b == NULL) {
        *rc = MOY_AUD_NOMEM;
        return NULL;
    }
    char *text = NULL;
    if (json != NULL && n > 0) {
        text = aud_alloc(n + 1);
        if (text == NULL) {
            aud_release(b, sizeof(moy_bank));
            *rc = MOY_AUD_NOMEM;
            return NULL;
        }
        memcpy(text, json, n);
    }
    uint64_t t0 = moy_aud_now_us();
    *rc = moy_bank_parse(b, text) ? MOY_AUD_BANK : MOY_AUD_OK;
    uint64_t took = moy_aud_now_us() - t0;
    if (took > A.st.bank_parse_us_max) {
        A.st.bank_parse_us_max = (uint32_t)took;
    }
    if (text != NULL) {
        aud_release(text, n + 1);
    }
    return b;
}

// -- the play across a bank swap ---------------------------------------------------
//
// A swap is an edit of the bank the session plays (the Music editor's, Editor
// Junior's), so what plays goes on where it is over the new definitions: the
// voices, the sequencer and the filters' state are libmoy's own fields, kept,
// with the three pointers into the old bank (the state's bank, its track, a
// voice's sound) moved to the same index in the new one.

// A length of `secs` in samples as libmoy's sequencers count it: a step or a
// row ends at the first sample at or past it.
static int carry_len(float secs, int rate) {
    float len = secs * (float)rate;
    int n = (int)len;
    if ((float)n < len) {
        n++;
    }
    return n > 0 ? n : 1;
}

// `at` samples into a length of `from`, as far into one of `to`: a tempo
// change keeps the place in the beat.
static int carry_scale(int at, int from, int to) {
    int n = (int)((float)at * (float)to / (float)from);
    return n < to ? n : to - 1;
}

static void carry_quiet(moy_voice *v) {
    v->owner = 0;
    v->s = NULL;
}

// The track's lane on channel `chan` taking sound `id` `pos` samples into its
// row, where it would be had the row begun with it.
static void carry_start(moy_audio *a, int chan, int id, int pos) {
    moy_audio_sfx(a, id, chan, 0, 0);
    moy_voice *v = &a->v[chan];
    const moy_sfx_def *s = v->s;
    v->owner = 2;
    if (s->is_clip) {
        float at = (float)pos * (float)MOY_A_CLIP_RATE / (float)a->rate;
        v->cpos = (at < 65535.0f ? (uint32_t)at : 65535u) << 16;
        return;
    }
    if (!s->nsteps || s->speed <= 0.0f) {
        return;
    }
    int n = carry_len(1.0f / s->speed, a->rate);
    int step = pos / n;
    if (step >= s->nsteps) {
        if (!s->loop || s->loop_start >= s->nsteps) {
            carry_quiet(v);
            return;
        }
        step = s->loop_start + (step - s->loop_start) % (s->nsteps - s->loop_start);
    }
    v->step = step;
    v->samp = pos % n;
}

// `a`, playing over `old`, carried onto `b`. A sound or a song `b` lacks stops;
// a step past a shortened sound's end goes on at its loop or stops; a lane of
// the playing row whose sound changed plays the new one from where the row is.
static void carry_play(moy_audio *a, const moy_bank *old, const moy_bank *b) {
    int rate = a->rate;
    a->bank = b;
    for (int i = 0; i < MOY_A_CHANNELS; i++) {
        moy_voice *v = &a->v[i];
        if (!v->owner || v->s == NULL) {
            continue;
        }
        int k = (int)(v->s - old->sfx);
        if (k < 0 || k >= b->nsfx) {
            carry_quiet(v);
            continue;
        }
        const moy_sfx_def *s = &b->sfx[k];
        if (!s->is_clip && !v->s->is_clip && s->speed != v->s->speed
                && s->speed > 0.0f && v->s->speed > 0.0f) {
            v->samp = carry_scale(v->samp, carry_len(1.0f / v->s->speed, rate),
                                  carry_len(1.0f / s->speed, rate));
        }
        v->s = s;
        if (!s->is_clip && v->step >= s->nsteps) {
            if (s->loop && s->loop_start < s->nsteps) {
                v->step = s->loop_start;
            } else {
                carry_quiet(v);
            }
        }
    }
    const moy_music_def *om = a->track;
    if (om == NULL) {
        return;
    }
    int t = (int)(om - old->music);
    const moy_music_def *m = t >= 0 && t < b->nmusic ? &b->music[t] : NULL;
    if (m == NULL || !m->nrows) {
        moy_audio_music_stop(a);
        return;
    }
    int row = a->mrow;
    if (row >= m->nrows) {
        if (a->mloop) {
            moy_audio_music(a, t, 1);
        } else {
            moy_audio_music_stop(a);
        }
        return;
    }
    float od = om->has_row_secs ? om->row_secs[row] : 1.0f / om->speed;
    float nd = m->has_row_secs ? m->row_secs[row] : 1.0f / m->speed;
    if (od > 0.0f && nd > 0.0f && od != nd) {
        a->msamp = carry_scale(a->msamp, carry_len(od, rate), carry_len(nd, rate));
    }
    a->track = m;
    for (int j = 0; j < MOY_A_CHANNELS; j++) {
        int was = j < om->width ? om->rows[row][j] : -1;
        int now = j < m->width ? m->rows[row][j] : -1;
        was = was < old->nsfx ? was : -1;
        now = now < b->nsfx ? now : -1;
        if (was == now) {
            continue;
        }
        int chan = MOY_A_CHANNELS - 1 - j;
        if (now >= 0) {
            carry_start(a, chan, now, a->msamp);
        } else if (a->v[chan].owner == 2) {
            carry_quiet(&a->v[chan]);
        }
    }
}

// -- sessions ---------------------------------------------------------------------

size_t moy_aud_session_bytes(void) {
    return sizeof(moy_audio) + sizeof(moy_bank);
}

int moy_aud_open(uint32_t *s, uint32_t owner, const char *bank_json, size_t n) {
    if (owner == 0u) {
        return MOY_AUD_BAD;
    }
    int rc = aud_init();
    if (rc != MOY_AUD_OK) {
        return rc;
    }
    for (uint32_t i = 0; i < moy_htab_slots(A.sess); i++) {
        uint32_t h = moy_htab_at(A.sess, i);
        if (h && ((aud_sess_t *)moy_htab_row(A.sess, i))->owner == owner) {
            moy_aud_close(h);
        }
    }
    if (moy_htab_full(A.sess)) {
        return MOY_AUD_FULL;
    }
    moy_audio *a = aud_alloc(sizeof(moy_audio));
    moy_bank *b = a ? bank_new(bank_json, n, &rc) : NULL;
    if (a == NULL || b == NULL) {
        if (a != NULL) {
            aud_release(a, sizeof(moy_audio));
        }
        return MOY_AUD_NOMEM;
    }
    uint32_t h;
    void *row;
    if (moy_htab_add(A.sess, &h, &row) != MOY_HTAB_OK) {
        aud_release(a, sizeof(moy_audio));
        aud_release(b, sizeof(moy_bank));
        return MOY_AUD_NOMEM;
    }
    aud_sess_t *r = row;
    r->owner = owner;
    r->level = 7;
    r->bank = b;
    r->a = a;
    moy_audio_init(a, b, A.rate);
    a->master = effective(r);
    *s = h;
    trace(h, MOY_AUD_T_OPEN, (int32_t)owner, rc);
    return rc;
}

int moy_aud_bank(uint32_t s, const char *bank_json, size_t n) {
    aud_sess_t *r = sess_of(s);
    if (r == NULL) {
        return MOY_AUD_STALE;
    }
    int rc;
    moy_bank *b = bank_new(bank_json, n, &rc);
    if (b == NULL) {
        return rc;
    }
    for (int i = 0; i < (int)MOY_A_CLIP_FILES; i++) {
        if (r->bc[i].name[0]) {
            moy_bank_clip(b, r->bc[i].name, r->bc[i].pcm, r->bc[i].frames);
        }
    }
    uint64_t t0 = lock_timed();
    moy_bank *old = r->bank;
    r->bank = b;
    carry_play(r->a, old, b);
    r->a->master = effective(r);
    unlock_timed(t0);
    aud_release(old, sizeof(moy_bank));
    trace(s, MOY_AUD_T_BANK, rc, 0);
    return rc;
}

int moy_aud_clips(uint32_t s) {
    aud_sess_t *r = sess_of(s);
    if (r == NULL) {
        return -1;
    }
    const char *names[MOY_A_CLIP_FILES];
    return moy_bank_clips(r->bank, names, (int)MOY_A_CLIP_FILES);
}

int moy_aud_clip(uint32_t s, const char *name, const int16_t *pcm, size_t frames) {
    aud_sess_t *r = sess_of(s);
    if (r == NULL) {
        return MOY_AUD_STALE;
    }
    size_t len = name ? strlen(name) : 0;
    if (len == 0 || len > MOY_A_CLIP_NAME) {
        return MOY_AUD_BAD;
    }
    if (frames > MOY_A_CLIP_FRAMES) {
        frames = MOY_A_CLIP_FRAMES;
    }
    // Its slot: the one holding the name, else a free one, else one the
    // bank no longer names.
    int at = -1;
    for (int i = 0; i < (int)MOY_A_CLIP_FILES && at < 0; i++) {
        if (!strcmp(r->bc[i].name, name)) {
            at = i;
        }
    }
    for (int i = 0; i < (int)MOY_A_CLIP_FILES && at < 0; i++) {
        if (!r->bc[i].name[0]) {
            at = i;
        }
    }
    for (int i = 0; i < (int)MOY_A_CLIP_FILES && at < 0; i++) {
        int named = 0;
        for (int k = 0; k < r->bank->nsfx && !named; k++) {
            named = r->bank->sfx[k].is_clip && !strcmp(r->bank->sfx[k].clip, r->bc[i].name);
        }
        if (!named) {
            at = i;
        }
    }
    if (at < 0) {
        return MOY_AUD_FULL;
    }
    int16_t *copy = NULL;
    if (frames > 0) {
        copy = aud_alloc(frames * sizeof(int16_t));
        if (copy == NULL) {
            return MOY_AUD_NOMEM;
        }
        memcpy(copy, pcm, frames * sizeof(int16_t));
    }
    aud_bclip_t *c = &r->bc[at];
    aud_bclip_t old = *c;
    uint64_t t0 = lock_timed();
    if (old.name[0] && strcmp(old.name, name)) {
        moy_bank_clip(r->bank, old.name, NULL, 0);
    }
    memcpy(c->name, name, len + 1);
    c->pcm = copy;
    c->frames = (uint32_t)frames;
    moy_bank_clip(r->bank, name, copy, (uint32_t)frames);
    unlock_timed(t0);
    if (old.pcm != NULL) {
        aud_release(old.pcm, old.frames * sizeof(int16_t));
    }
    return MOY_AUD_OK;
}

int moy_aud_focus(uint32_t s) {
    aud_sess_t *r = NULL;
    if (s != 0u) {
        r = sess_of(s);
        if (r == NULL) {
            return MOY_AUD_STALE;
        }
    }
    trace(s, MOY_AUD_T_FOCUS, 0, 0);
    if (r != NULL) {
        moy_aud_out_start();        // the lazy start: the first audible session
    }
    uint64_t t0 = lock_timed();
    A.focus = r;
    A.focus_h = s;
    unlock_timed(t0);
    return MOY_AUD_OK;
}

uint32_t moy_aud_focused(void) {
    return A.focus_h;
}

int moy_aud_close(uint32_t s) {
    aud_sess_t *r = sess_of(s);
    if (r == NULL) {
        return MOY_AUD_STALE;
    }
    trace(s, MOY_AUD_T_CLOSE, 0, 0);
    uint64_t t0 = lock_timed();
    if (A.focus == r) {
        A.focus = NULL;
        A.focus_h = 0u;
    }
    unlock_timed(t0);
    aud_release(r->a, sizeof(moy_audio));
    aud_release(r->bank, sizeof(moy_bank));
    for (int i = 0; i < (int)MOY_A_CLIP_FILES; i++) {
        if (r->bc[i].pcm != NULL) {
            aud_release(r->bc[i].pcm, r->bc[i].frames * sizeof(int16_t));
        }
    }
    moy_htab_release(A.sess, s);
    return MOY_AUD_OK;
}

int moy_aud_vm_owned(uint32_t s) {
    aud_sess_t *r = sess_of(s);
    if (r == NULL) {
        return MOY_AUD_STALE;
    }
    r->vm = true;
    return MOY_AUD_OK;
}

int moy_aud_close_vm(void) {
    int n = 0;
    if (A.sess == NULL) {
        return 0;
    }
    for (uint32_t i = 0; i < moy_htab_slots(A.sess); i++) {
        uint32_t h = moy_htab_at(A.sess, i);
        if (h && ((aud_sess_t *)moy_htab_row(A.sess, i))->vm) {
            moy_aud_close(h);
            n++;
        }
    }
    return n;
}

// One verb on a live session, under the lock.
#define VERB(s, r)                                  \
    aud_sess_t *r = sess_of(s);                     \
    if (r == NULL) {                                \
        return MOY_AUD_STALE;                       \
    }                                               \
    A.st.verbs++;                                   \
    uint64_t t0_ = lock_timed()

#define VERB_END() unlock_timed(t0_); return MOY_AUD_OK

static void trig_mark(const aud_sess_t *r) {
    if (r == A.focus && A.trig_at == 0u) {
        A.trig_at = moy_aud_now_us();
    }
}

int moy_aud_sfx(uint32_t s, int n, int chan, int offset, int length) {
    trace_row(s, MOY_AUD_T_SFX, n, chan, offset, length);
    VERB(s, r);
    moy_audio_sfx(r->a, n, chan, offset, length);
    trig_mark(r);
    VERB_END();
}

int moy_aud_beep(uint32_t s, float freq_hz, float dur_s) {
    trace(s, MOY_AUD_T_BEEP, (int32_t)(freq_hz * 1000.0f), (int32_t)(dur_s * 1000.0f));
    VERB(s, r);
    moy_audio_beep(r->a, freq_hz, dur_s);
    VERB_END();
}

int moy_aud_music(uint32_t s, int track, int loop) {
    trace(s, MOY_AUD_T_MUSIC, track, loop);
    VERB(s, r);
    moy_audio_music(r->a, track, loop);
    trig_mark(r);
    VERB_END();
}

int moy_aud_music_stop(uint32_t s) {
    trace(s, MOY_AUD_T_MUSIC_STOP, 0, 0);
    VERB(s, r);
    moy_audio_music_stop(r->a);
    VERB_END();
}

int moy_aud_stop(uint32_t s, int chan) {
    trace(s, MOY_AUD_T_STOP, chan, 0);
    VERB(s, r);
    moy_audio_sound_stop(r->a, chan);
    for (int i = 0; i < MOY_AUD_SAMPLE_VOICES; i++) {
        if (chan < 0 || chan == i) {
            r->sv[i].pcm = NULL;
        }
    }
    VERB_END();
}

int moy_aud_level(uint32_t s, int level) {
    trace(s, MOY_AUD_T_LEVEL, level, 0);
    VERB(s, r);
    r->level = level < 0 ? 0 : (level > 7 ? 7 : level);
    r->a->master = effective(r);
    VERB_END();
}

int moy_aud_active(uint32_t s, uint32_t *mask) {
    aud_sess_t *r;
    if (s == 0u) {
        r = A.focus;
    } else {
        r = sess_of(s);
        if (r == NULL) {
            return MOY_AUD_STALE;
        }
    }
    uint32_t m = 0;
    moy_aud_lock();
    if (r != NULL) {
        for (int i = 0; i < MOY_A_CHANNELS; i++) {
            if (r->a->v[i].owner) {
                m |= 1u << i;
            }
        }
        if (r->a->track != NULL) {
            m |= 1u << 4;
        }
        if (r->a->bleft > 0) {
            m |= 1u << 5;
        }
        for (int i = 0; i < MOY_AUD_SAMPLE_VOICES; i++) {
            if (r->sv[i].pcm != NULL) {
                m |= 1u << 7;
            }
        }
    }
    for (int i = 0; i < MOY_AUDIO_SND_STREAMS; i++) {
        if (A.snd[i].on && A.snd[i].st.count > 0) {
            m |= 1u << 6;
        }
    }
    moy_aud_unlock();
    *mask = m;
    return MOY_AUD_OK;
}

void moy_aud_volume(int level) {
    trace(0, MOY_AUD_T_VOLUME, level, 0);
    level = level < 0 ? 0 : (level > 7 ? 7 : level);
    uint64_t t0 = lock_timed();
    A.console = level;
    if (A.sess != NULL) {
        for (uint32_t i = 0; i < moy_htab_slots(A.sess); i++) {
            if (moy_htab_live(A.sess, i)) {
                aud_sess_t *r = moy_htab_row(A.sess, i);
                r->a->master = effective(r);
            }
        }
    }
    unlock_timed(t0);
}

int moy_aud_console_level(void) {
    return A.console;
}

void moy_aud_hush(void) {
    trace(0, MOY_AUD_T_HUSH, 0, 0);
    uint64_t t0 = lock_timed();
    if (A.sess != NULL) {
        for (uint32_t i = 0; i < moy_htab_slots(A.sess); i++) {
            if (moy_htab_live(A.sess, i)) {
                aud_sess_t *r = moy_htab_row(A.sess, i);
                moy_audio_sound_stop(r->a, -1);
                for (int v = 0; v < MOY_AUD_SAMPLE_VOICES; v++) {
                    r->sv[v].pcm = NULL;
                }
            }
        }
    }
    for (int i = 0; i < MOY_AUDIO_SND_STREAMS; i++) {
        if (A.snd[i].on) {
            moy_stream_clear(&A.snd[i].st);
        }
    }
    A.trig_at = 0u;
    A.st.hush_at = A.st.rendered;
    unlock_timed(t0);
}

// -- the sample voice ---------------------------------------------------------------

int moy_aud_sample_load(uint32_t *h, const int16_t *pcm, size_t frames, int rate) {
    if (pcm == NULL || frames == 0u || rate <= 0 || frames > 0x7fffffffu / (size_t)A.rate) {
        return MOY_AUD_BAD;
    }
    int rc = aud_init();
    if (rc != MOY_AUD_OK) {
        return rc;
    }
    if (moy_htab_full(A.clips)) {
        return MOY_AUD_FULL;
    }
    // Resampled once, here, so the mix adds a clip frame for frame.
    uint32_t out = (uint32_t)(((uint64_t)frames * (uint64_t)A.rate) / (uint64_t)rate);
    if (out == 0u) {
        out = 1u;
    }
    int16_t *buf = aud_alloc((size_t)out * sizeof(int16_t));
    if (buf == NULL) {
        return MOY_AUD_NOMEM;
    }
    for (uint32_t i = 0; i < out; i++) {
        uint64_t p = ((uint64_t)i * (uint64_t)rate << 16) / (uint64_t)A.rate;
        uint32_t k = (uint32_t)(p >> 16);
        uint32_t f = (uint32_t)(p & 0xffffu);
        int32_t x0 = pcm[k < frames ? k : frames - 1u];
        int32_t x1 = pcm[k + 1u < frames ? k + 1u : frames - 1u];
        buf[i] = (int16_t)(x0 + (((x1 - x0) * (int32_t)f) >> 16));
    }
    void *row;
    if (moy_htab_add(A.clips, h, &row) != MOY_HTAB_OK) {
        aud_release(buf, (size_t)out * sizeof(int16_t));
        return MOY_AUD_NOMEM;
    }
    ((aud_clip_t *)row)->pcm = buf;
    ((aud_clip_t *)row)->frames = out;
    return MOY_AUD_OK;
}

int moy_aud_sample_play(uint32_t s, uint32_t h, int chan) {
    aud_clip_t *c = clip_of(h);
    if (c == NULL) {
        return MOY_AUD_STALE;
    }
    trace(s, MOY_AUD_T_SAMPLE, (int32_t)(h & 0xffu), chan);
    VERB(s, r);
    if (chan < 0 || chan >= MOY_AUD_SAMPLE_VOICES) {
        chan = 0;
        for (int i = 0; i < MOY_AUD_SAMPLE_VOICES; i++) {
            if (r->sv[i].pcm == NULL) {
                chan = i;
                break;
            }
        }
    }
    r->sv[chan].pcm = c->pcm;
    r->sv[chan].frames = c->frames;
    r->sv[chan].pos = 0;
    r->sv[chan].clip = h;
    trig_mark(r);
    VERB_END();
}

int moy_aud_sample_free(uint32_t h) {
    aud_clip_t *c = clip_of(h);
    if (c == NULL) {
        return MOY_AUD_STALE;
    }
    uint64_t t0 = lock_timed();
    for (uint32_t i = 0; A.sess != NULL && i < moy_htab_slots(A.sess); i++) {
        if (moy_htab_live(A.sess, i)) {
            aud_sess_t *r = moy_htab_row(A.sess, i);
            for (int v = 0; v < MOY_AUD_SAMPLE_VOICES; v++) {
                if (r->sv[v].clip == h) {
                    r->sv[v].pcm = NULL;
                    r->sv[v].clip = 0u;
                }
            }
        }
    }
    unlock_timed(t0);
    aud_release(c->pcm, (size_t)c->frames * sizeof(int16_t));
    moy_htab_release(A.clips, h);
    return MOY_AUD_OK;
}

static void mix_samples(aud_sess_t *r, int16_t *out, int n) {
    int master = effective(r);
    int32_t gain = master <= 0 ? 0 : master >= 7 ? 32768 : master * 32768 / 7;
    for (int v = 0; v < MOY_AUD_SAMPLE_VOICES; v++) {
        aud_voice_t *sv = &r->sv[v];
        if (sv->pcm == NULL) {
            continue;
        }
        for (int f = 0; f < n && sv->pos < sv->frames; f++) {
            int32_t o = out[f] + (int32_t)(((int64_t)sv->pcm[sv->pos++] * gain) >> 15);
            out[f] = (int16_t)(o > 32767 ? 32767 : (o < -32768 ? -32768 : o));
        }
        if (sv->pos >= sv->frames) {
            sv->pcm = NULL;
        }
    }
}

// -- the mix ----------------------------------------------------------------------

void moy_aud_set_rate(int rate) {
    if (rate <= 0) {
        return;
    }
    moy_aud_lock();
    A.rate = rate;
    for (uint32_t i = 0; A.sess != NULL && i < moy_htab_slots(A.sess); i++) {
        if (moy_htab_live(A.sess, i)) {
            ((aud_sess_t *)moy_htab_row(A.sess, i))->a->rate = rate;
        }
    }
    moy_aud_unlock();
}

int moy_aud_rate(void) {
    return A.rate;
}

// Whether the focused session makes a sound: a voice, a track, the beep or a
// sample voice (moy_aud_active's mask, read under the lock the caller holds).
static int sounding(const aud_sess_t *r) {
    for (int i = 0; i < MOY_A_CHANNELS; i++) {
        if (r->a->v[i].owner) {
            return 1;
        }
    }
    if (r->a->track != NULL || r->a->bleft > 0) {
        return 1;
    }
    for (int i = 0; i < MOY_AUD_SAMPLE_VOICES; i++) {
        if (r->sv[i].pcm != NULL) {
            return 1;
        }
    }
    return 0;
}

void moy_aud_bg(moy_aud_bg_fn fn) {
    moy_aud_lock();
    A.bg = fn;
    moy_aud_unlock();
}

void moy_aud_bg_end(moy_aud_bg_fn fn) {
    moy_aud_lock();
    if (A.bg == fn) {
        A.bg = NULL;
    }
    moy_aud_unlock();
}

// The lock for a render, the longest wait for it counted.
static void render_lock(void) {
    if (!moy_aud_trylock()) {           // held: time how long for
        uint64_t t0 = moy_aud_now_us();
        moy_aud_lock();
        uint64_t wait = moy_aud_now_us() - t0;
        if (wait > A.st.lock_wait_us_max) {
            A.st.lock_wait_us_max = (uint32_t)wait;
        }
    }
}

// Whether the session's next frames are silence that moves nothing in it: no
// source, and no voice's reverb still ringing.
static int silent(const aud_sess_t *r) {
    for (int i = 0; i < MOY_A_CHANNELS; i++) {
        if (r->a->v[i].fxtail > 0) {
            return 0;
        }
    }
    return !sounding(r);
}

// What the mix's rate carries, `n` frames: the focused session's synth and
// sample voices, or silence, and whether it was silence (`silent`): a game
// that plays its own stream has the synth at rest all along.
static int render_sessions(aud_sess_t *r, int16_t *out, int n) {
    if (r != NULL && !silent(r)) {
        moy_audio_render(r->a, out, n);
        mix_samples(r, out, n);
        return 0;
    }
    memset(out, 0, (size_t)n * sizeof(int16_t));
    return 1;
}

// `n` output frames rendered, `samples` of them in `out`: the counters, and
// then the lock let go.
static void render_done(const int16_t *out, int samples, int n) {
    A.st.rendered += (uint32_t)n;
    for (int i = 0; i < samples; i++) {
        if (out[i] != 0) {
            A.st.loud_at = A.st.rendered;
            break;
        }
    }
    if (A.trig_at != 0u) {
        uint64_t lat = moy_aud_now_us() - A.trig_at;
        A.trig_at = 0u;
        A.st.trig++;
        A.st.trig_us_last = (uint32_t)lat;
        if (lat > A.st.trig_us_max) {
            A.st.trig_us_max = (uint32_t)lat;
        }
    }
    moy_aud_unlock();
}

// Every open stream added in, each saturating, at the console's level: a
// stream is its run's whether that run has the focus or not.
static void mix_streams(int16_t *out, int n, int rate) {
    for (int i = 0; i < MOY_AUDIO_SND_STREAMS; i++) {
        if (A.snd[i].on) {
            moy_stream_mix(&A.snd[i].st, out, n, rate, A.console);
        }
    }
}

void moy_aud_render(int16_t *out, int n) {
    if (n <= 0) {
        return;
    }
    render_lock();
    aud_sess_t *r = A.focus;
    render_sessions(r, out, n);
    mix_streams(out, n, A.rate);
    if (A.bg != NULL) {
        A.bg(out, n, A.console, r != NULL && sounding(r));
    }
    render_done(out, n, n);
}

#ifdef AUD_UP2

// The interpolated phase's taps, one side, nearest first: sinc at half an
// input frame and on, under a Kaiser window (beta 7.5) 2 x MOY_AUD_UP_TAPS
// frames wide, in Q14, the two sides summing to exactly 16384. Q14 keeps the
// sum in 32 bits whatever the input: |a pair| <= 65,535 and one side's |taps|
// sum to 22,666, so |acc| < 2^31.
static const int16_t UP_G[MOY_AUD_UP_TAPS] = {
    10419, -3442, 2029, -1411, 1058, -828, 663, -539, 442, -363, 299, -246,
    201, -163, 132, -106, 84, -65, 50, -38, 28, -21, 15, -10, 7, -4, 2, -1,
};

void moy_aud_up2(moy_aud_up_t *u, const int16_t *in, int n, int16_t *out) {
    const uint32_t span = 2u * MOY_AUD_UP_TAPS;
    for (int i = 0; i < n; i++) {
        u->h[u->at] = u->h[u->at + span] = in[i];
        u->at = u->at + 1u == span ? 0u : u->at + 1u;
        // The history, oldest first, is h[at .. at + span): the frame
        // MOY_AUD_UP_TAPS back plays as it was, then the point between it
        // and the next, its taps reaching out to both sides.
        const int16_t *lo = &u->h[u->at + MOY_AUD_UP_TAPS - 1u];
        const int16_t *hi = lo + 1;
        int32_t acc = 8192;
        for (int m = 0; m < MOY_AUD_UP_TAPS; m++) {
            acc += UP_G[m] * ((int32_t)lo[-m] + hi[m]);
        }
        acc >>= 14;
        out[2 * i] = *lo;
        out[2 * i + 1] = (int16_t)(acc > 32767 ? 32767 : acc < -32768 ? -32768 : acc);
    }
}

#endif

#ifdef AUD_STEREO

#define ST_PIECE 64             // output frames rendered under one hold of the lock

void moy_aud_render_st(int16_t *out, int n) {
    int16_t mono[ST_PIECE / 2], up[ST_PIECE];
    for (int off = 0; off + 1 < n; off += ST_PIECE) {
        int k = (n - off < ST_PIECE ? n - off : ST_PIECE) & ~1;
        int16_t *o = out + 2 * off;
        render_lock();
        aud_sess_t *r = A.focus;
        int still = render_sessions(r, mono, k / 2);
        if (still && A.up_still >= 2 * MOY_AUD_UP_TAPS) {
            memset(up, 0, (size_t)k * sizeof up[0]);    // a history of nothing but silence
        } else {
            moy_aud_up2(&A.up, mono, k / 2, up);
            A.up_still = still ? A.up_still + k / 2 : 0;
        }
        mix_streams(up, k, 2 * A.rate);
        for (int i = 0; i < k; i++) {
            o[2 * i] = o[2 * i + 1] = up[i];
        }
        if (A.bg != NULL) {
            A.bg(o, k, A.console, r != NULL && sounding(r));
        }
        render_done(o, 2 * k, k);
    }
}

#endif

#if !MOY_ON_BOARD

void moy_aud_out_rate_set(int rate) {
    moy_aud_lock();
    A.out.rate = rate > 0 && rate != A.rate ? rate : 0;
    memset(&A.out.up, 0, sizeof(A.out.up));
    A.out.have = A.out.at = 0;
    A.out.pos = 0;
    A.out.prev = A.out.cur = 0;
    moy_aud_unlock();
}

int moy_aud_out_rate_get(void) {
    return A.out.rate > 0 ? A.out.rate : A.rate;
}

// The next frame of the sessions' mix at twice its rate.
static int16_t out_src(aud_sess_t *r) {
    aud_out_t *o = &A.out;
    if (o->at >= o->have) {
        int16_t mono[OUT_PIECE / 2];
        render_sessions(r, mono, OUT_PIECE / 2);
        moy_aud_up2(&o->up, mono, OUT_PIECE / 2, o->src);
        o->have = OUT_PIECE;
        o->at = 0;
    }
    return o->src[o->at++];
}

void moy_aud_render_out(int16_t *out, int n) {
    if (A.out.rate == 0) {
        moy_aud_render(out, n);
        return;
    }
    if (n <= 0) {
        return;
    }
    render_lock();
    aud_out_t *o = &A.out;
    aud_sess_t *r = A.focus;
    uint32_t step = (uint32_t)(((uint64_t)(2u * (uint32_t)A.rate) << 16) / (uint32_t)o->rate);
    for (int i = 0; i < n; i++) {
        while (o->pos >= ONE16) {
            o->prev = o->cur;
            o->cur = out_src(r);
            o->pos -= ONE16;
        }
        out[i] = (int16_t)(o->prev + (int32_t)(((int64_t)(o->cur - o->prev) * o->pos) >> 16));
        o->pos += step;
    }
    mix_streams(out, n, o->rate);
    if (A.bg != NULL) {
        A.bg(out, n, A.console, r != NULL && sounding(r));
    }
    render_done(out, n, n);
}

#endif

int moy_aud_dump(uint32_t s, int16_t *out, int n) {
    aud_sess_t *r = sess_of(s);
    if (r == NULL) {
        return MOY_AUD_STALE;
    }
    if (r == A.focus || n <= 0) {
        return MOY_AUD_BAD;
    }
    moy_aud_lock();
    r->a->rate = A.rate;
    moy_audio_render(r->a, out, n);
    moy_aud_unlock();
    return MOY_AUD_OK;
}

uint32_t moy_aud_rendered(void) {
    return A.st.rendered;
}

void moy_aud_count_out(uint32_t written, uint32_t underruns) {
    moy_aud_lock();
    A.st.written += written;
    A.st.underruns += underruns;
    A.st.rendered_out = A.st.rendered;
    moy_aud_unlock();
}

void moy_aud_stats(moy_aud_stats_t *st) {
    *st = A.st;
}

void moy_aud_stats_reset_max(void) {
    A.st.trig_us_max = 0;
    A.st.lock_wait_us_max = 0;
    A.st.lock_hold_us_max = 0;
    A.st.bank_parse_us_max = 0;
}

// -- the trace ----------------------------------------------------------------------

void moy_aud_trace_on(int on) {
    if (on && A.trace == NULL) {
        A.trace = aud_alloc_lasting(MOY_AUD_TRACE_ROWS * MOY_AUD_TRACE_COLS * sizeof(int32_t));
    }
    A.trace_on = on && A.trace != NULL;
    A.trace_n = 0;
}

size_t moy_aud_trace_read(int32_t *rows, size_t max) {
    size_t n = A.trace_n < max ? A.trace_n : max;
    if (n) {
        memcpy(rows, A.trace, n * MOY_AUD_TRACE_COLS * sizeof(int32_t));
    }
    A.trace_n = 0;
    return n;
}

// -- the render-ahead streams (moy_audio_snd.h) ------------------------------------

// The reserved ring, made ahead of the first compiled cart (the kernel calls
// it before the VM's first area, so a stopped run's ring is not left inside
// the free run the stop gave it).
void moy_aud_reserve(void) {
    if (A.pcm_ring == NULL) {
        A.pcm_ring = aud_alloc_lasting(MOY_AUDIO_SND_DEPTH * sizeof(int16_t));
    }
}

// Any ring but the reserved one is a take from the PSRAM ledger's RINGS row
// (native/moy_kernel/moy_mem.h, held to THE SHARES' RINGS cap,
// native/moy_play/moy_play.h; tests/test_audio_ring.py holds the two kinds
// equal). Weak: a build without the ledger (the audio's own host library)
// allocates the plain way and counts nothing.
#define AUD_RINGS_KIND 2
#if __has_include("moy_mem.h")
#include "moy_mem.h"
#else
uint32_t moy_mem_kind_row(uint8_t kind);
void *moy_mem_take(uint32_t row, size_t n, size_t align, unsigned kmem_flags);
int moy_mem_give(void *p);
#endif
#pragma weak moy_mem_kind_row
#pragma weak moy_mem_take
#pragma weak moy_mem_give

// PSRAM alone on a board.
static int16_t *ring_take(size_t bytes) {
    if (moy_mem_take != NULL) {
        return moy_mem_take(moy_mem_kind_row(AUD_RINGS_KIND), bytes, 0u,
                            MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
    }
    return moy_kalloc(bytes, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
}

static void ring_give(int16_t *ring) {
    if (ring == NULL || ring == A.pcm_ring) {
        return;
    }
    if (moy_mem_give != NULL) {
        (void)moy_mem_give(ring);
    } else {
        moy_kfree(ring);
    }
}

static aud_snd_t *snd_of(int s) {
    return s >= 1 && s <= MOY_AUDIO_SND_STREAMS && A.snd[s - 1].open ? &A.snd[s - 1] : NULL;
}

// Whether a stream holds the reserved ring; the VM's thread, which alone opens
// and closes streams.
static int reserved_held(void) {
    for (int i = 0; i < MOY_AUDIO_SND_STREAMS; i++) {
        if (A.snd[i].open && A.snd[i].st.ring == A.pcm_ring) {
            return 1;
        }
    }
    return 0;
}

int moy_audio_snd_open(uint32_t depth) {
    if (depth == 0u) {
        depth = MOY_AUDIO_SND_DEPTH;
    }
    if (depth < MOY_AUDIO_SND_MIN || depth > MOY_AUDIO_SND_MAX) {
        return 0;
    }
    moy_aud_out_start();            // as a focused session does
    if (!moy_aud_out_plays()) {
        return 0;
    }
    moy_aud_reserve();
    int at = -1;
    for (int i = 0; i < MOY_AUDIO_SND_STREAMS && at < 0; i++) {
        if (!A.snd[i].open) {
            at = i;
        }
    }
    if (at < 0) {
        return 0;
    }
    int16_t *ring = depth <= MOY_AUDIO_SND_DEPTH && A.pcm_ring != NULL && !reserved_held()
                        ? A.pcm_ring : NULL;
    if (ring == NULL) {
        ring = ring_take(depth * (uint32_t)sizeof(int16_t));
        if (ring == NULL) {
            return -1;
        }
    }
    aud_snd_t *d = &A.snd[at];
    moy_aud_lock();
    moy_stream_init(&d->st, ring, depth, MOY_AUDIO_SND_RATE);
    d->open = d->on = d->made = 1;
    moy_aud_unlock();
    return at + 1;
}

uint32_t moy_audio_snd(int s, const uint8_t *pcm, uint32_t n) {
    uint32_t r = 0;
    moy_aud_lock();
    aud_snd_t *d = snd_of(s);
    if (d != NULL && d->on) {
        r = n ? moy_stream_write(&d->st, pcm, n) : moy_stream_room(&d->st);
    }
    moy_aud_unlock();
    if (r && n) {
        moy_aud_out_shallow(1);
    }
    return r;
}

void moy_audio_snd_mute(int s) {
    moy_aud_lock();
    aud_snd_t *d = snd_of(s);
    if (d != NULL) {
        moy_stream_clear(&d->st);
        d->on = 0;
    }
    moy_aud_unlock();
}

void moy_audio_snd_close(int s) {
    int16_t *ring = NULL;
    int left = 0;
    moy_aud_lock();
    aud_snd_t *d = snd_of(s);
    if (d != NULL) {
        moy_stream_clear(&d->st);
        d->on = d->open = 0;
        ring = d->st.ring;
        d->st.ring = NULL;          // the counters stay; the feeder reads no ring
    }
    for (int i = 0; i < MOY_AUDIO_SND_STREAMS; i++) {
        left += A.snd[i].on;
    }
    moy_aud_unlock();
    ring_give(ring);
    if (!left) {
        moy_aud_out_shallow(0);
    }
}

void moy_audio_snd_close_all(void) {
    for (int s = 1; s <= MOY_AUDIO_SND_STREAMS; s++) {
        if (A.snd[s - 1].open) {
            moy_audio_snd_close(s);
        }
    }
}

int moy_aud_snd_counts(int s, uint32_t c[5], int *open) {
    int any = 0;
    memset(c, 0, 5 * sizeof(uint32_t));
    *open = 0;
    moy_aud_lock();
    for (int i = 0; i < MOY_AUDIO_SND_STREAMS; i++) {
        aud_snd_t *d = &A.snd[i];
        if (!d->made || (s != 0 && s != i + 1)) {
            continue;
        }
        any = 1;
        if (s == 0 && !d->open) {
            continue;
        }
        c[0] += d->st.in;
        c[1] += d->st.out;
        c[2] += d->st.starved;
        if (d->open) {
            c[3] += moy_stream_room(&d->st);
            c[4] += d->st.cap;
            *open += d->on;
        }
    }
    moy_aud_unlock();
    return any;
}
