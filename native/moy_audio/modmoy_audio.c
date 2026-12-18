// moy_audio: the MicroPython binding for the kernel's audio (moy_aud.h). One
// call per verb, nothing held between calls: a session is an integer handle.
//
// The synth is libmoy/ (vendored, libmoy/UPSTREAM.md), the sessions and the mix
// moy_aud.c, the speaker moy_aud_out.c. This file converts arguments. A stale
// handle raises ValueError; a full table MemoryError.
//
// The same binding builds for the desktop MicroPython (tests/test_audio_parity.py
// drives it against libmoy sample for sample) and the browser, where nothing
// feeds a speaker and the page pulls render() once a frame.

#include <stdio.h>
#include <string.h>

#include "py/obj.h"
#include "py/runtime.h"

#include "moy_aud.h"
#include "moy_audio.h"
#include "moy_audio_snd.h"
#include "../moy_store/moy_fs.h"

void moy_store_unwind(void);

#if MOY_ON_BOARD && defined(MOY_HAS_SPEAKER_BCK)
#include "moy_board.h"
#include "moy_codec_es8311.h"
#endif

static mp_int_t check(int rc) {
    switch (rc) {
        case MOY_AUD_OK:
        case MOY_AUD_BANK:
            return rc;
        case MOY_AUD_STALE:
            mp_raise_ValueError(MP_ERROR_TEXT("stale audio handle"));
        case MOY_AUD_FULL:
            mp_raise_msg(&mp_type_MemoryError, MP_ERROR_TEXT("the audio table is full"));
        case MOY_AUD_NOMEM:
            mp_raise_type(&mp_type_MemoryError);
        default:
            mp_raise_ValueError(MP_ERROR_TEXT("audio: bad argument"));
    }
}

static uint32_t h_of(mp_obj_t o) {
    return (uint32_t)mp_obj_get_int_truncated(o);
}

static int opt_int(size_t n_args, const mp_obj_t *a, size_t i, int dflt) {
    return (n_args > i && a[i] != mp_const_none) ? (int)mp_obj_get_int(a[i]) : dflt;
}

// open(owner, bank=None) -> handle. The bank is sounds.json text; a refused
// one leaves the session open on a silent bank (bank() says which).
static mp_obj_t mod_open(size_t n_args, const mp_obj_t *a) {
    uint32_t h = 0;
    const char *text = NULL;
    size_t n = 0;
    if (n_args > 1 && a[1] != mp_const_none) {
        text = mp_obj_str_get_data(a[1], &n);
    }
    check(moy_aud_open(&h, (uint32_t)mp_obj_get_int(a[0]), text, n));
    moy_aud_vm_owned(h);
    return mp_obj_new_int_from_uint(h);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_open_obj, 1, 2, mod_open);

// bank(h, json) -> bool: True when the bank took the text.
static mp_obj_t mod_bank(mp_obj_t h, mp_obj_t text) {
    size_t n;
    const char *s = mp_obj_str_get_data(text, &n);
    return mp_obj_new_bool(check(moy_aud_bank(h_of(h), s, n)) == MOY_AUD_OK);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_bank_obj, mod_bank);

// bank_file(h, folder) -> int: the session's bank out of the sounds.json of
// the cart in `folder`, read in C inside the bus gate, so the text never
// reaches the heap: -2 when the file does not read (the bank unchanged), -1
// when the bank refused it (a silent bank, as bank()'s False), else how many
// clip files the bank names (moy_aud_clips), whose PCM clip() hands over.
static mp_obj_t mod_bank_file(mp_obj_t h, mp_obj_t folder) {
    char path[288];
    int pn = snprintf(path, sizeof path, "%s/sounds.json", mp_obj_str_get_str(folder));
    if (pn <= 0 || (size_t)pn >= sizeof path) {
        return MP_OBJ_NEW_SMALL_INT(-2);
    }
    moy_buf_t b = { NULL, 0 };
    int rc;
    int gated = moy_vol_gate_enter(path);
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        rc = moy_fs_read_file(path, (size_t)-1, &b);
        nlr_pop();
    } else {
        moy_store_unwind();
        b.p = NULL;
        rc = -1;
    }
    moy_vol_gate_leave(gated);
    if (rc != 0 || b.p == NULL) {
        moy_buf_free(&b);
        return MP_OBJ_NEW_SMALL_INT(-2);
    }
    int took = moy_aud_bank(h_of(h), b.p, b.n);
    moy_buf_free(&b);
    if (took != MOY_AUD_OK) {
        check(took == MOY_AUD_BANK ? MOY_AUD_OK : took);
        return MP_OBJ_NEW_SMALL_INT(-1);
    }
    return MP_OBJ_NEW_SMALL_INT(moy_aud_clips(h_of(h)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_bank_file_obj, mod_bank_file);

// clip(h, name, pcm): a clip file of the session's cart (SPEC.md 8.4), signed
// 16-bit little-endian mono at 11,025 Hz, kept under `name` (moy_aud_clip).
static mp_obj_t mod_clip(mp_obj_t h, mp_obj_t name, mp_obj_t pcm) {
    mp_buffer_info_t bi;
    mp_get_buffer_raise(pcm, &bi, MP_BUFFER_READ);
    check(moy_aud_clip(h_of(h), mp_obj_str_get_str(name), (const int16_t *)bi.buf,
                       bi.len / 2u));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(mod_clip_obj, mod_clip);

static mp_obj_t mod_focus(mp_obj_t h) {
    check(moy_aud_focus(h_of(h)));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_focus_obj, mod_focus);

static mp_obj_t mod_focused(void) {
    return mp_obj_new_int_from_uint(moy_aud_focused());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_focused_obj, mod_focused);

static mp_obj_t mod_close(mp_obj_t h) {
    check(moy_aud_close(h_of(h)));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_close_obj, mod_close);

// -- SPEC.md 8.2, one entry per verb -----------------------------------------------

static mp_obj_t mod_sfx(size_t n_args, const mp_obj_t *a) {
    check(moy_aud_sfx(h_of(a[0]), (int)mp_obj_get_int(a[1]), opt_int(n_args, a, 2, -1),
                      opt_int(n_args, a, 3, 0), opt_int(n_args, a, 4, 0)));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_sfx_obj, 2, 5, mod_sfx);

static mp_obj_t mod_beep(size_t n_args, const mp_obj_t *a) {
    float dur = n_args > 2 ? (float)mp_obj_get_float(a[2]) : 0.15f;
    check(moy_aud_beep(h_of(a[0]), (float)mp_obj_get_float(a[1]), dur));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_beep_obj, 2, 3, mod_beep);

static mp_obj_t mod_music(size_t n_args, const mp_obj_t *a) {
    int loop = n_args > 2 ? (mp_obj_is_true(a[2]) ? 1 : 0) : 1;
    check(moy_aud_music(h_of(a[0]), (int)mp_obj_get_int(a[1]), loop));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_music_obj, 2, 3, mod_music);

static mp_obj_t mod_music_stop(mp_obj_t h) {
    check(moy_aud_music_stop(h_of(h)));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_music_stop_obj, mod_music_stop);

static mp_obj_t mod_stop(size_t n_args, const mp_obj_t *a) {
    check(moy_aud_stop(h_of(a[0]), opt_int(n_args, a, 1, -1)));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_stop_obj, 1, 2, mod_stop);

static mp_obj_t mod_level(mp_obj_t h, mp_obj_t level) {
    check(moy_aud_level(h_of(h), (int)mp_obj_get_int(level)));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_level_obj, mod_level);

// active(h=0) -> mask (moy_aud_active's bits); 0, the focused session.
static mp_obj_t mod_active(size_t n_args, const mp_obj_t *a) {
    uint32_t m = 0;
    check(moy_aud_active(n_args > 0 ? h_of(a[0]) : 0u, &m));
    return mp_obj_new_int_from_uint(m);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_active_obj, 0, 1, mod_active);

// -- the console's -------------------------------------------------------------------

// The kernel's copy of the level, which the next boot's chime plays at
// (native/moy_kernel/moy_boot.h): a board's, weak for one without the kernel.
#if MOY_ON_BOARD
bool moy_kernel_volume_keep(int level);
#pragma weak moy_kernel_volume_keep
#define KEEP_VOLUME(level) (moy_kernel_volume_keep != NULL ? (void)moy_kernel_volume_keep(level) : (void)0)
#else
#define KEEP_VOLUME(level) ((void)(level))
#endif

static mp_obj_t mod_volume(size_t n_args, const mp_obj_t *a) {
    if (n_args > 0) {
        moy_aud_volume((int)mp_obj_get_int(a[0]));
        KEEP_VOLUME(moy_aud_console_level());
    }
    return MP_OBJ_NEW_SMALL_INT(moy_aud_console_level());
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_volume_obj, 0, 1, mod_volume);

static mp_obj_t mod_hush(void) {
    moy_aud_hush();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_hush_obj, mod_hush);

// -- the sample voice ------------------------------------------------------------------

// sample_load(pcm, rate) -> clip: signed 16-bit little-endian mono.
static mp_obj_t mod_sample_load(mp_obj_t pcm, mp_obj_t rate) {
    mp_buffer_info_t bi;
    mp_get_buffer_raise(pcm, &bi, MP_BUFFER_READ);
    uint32_t h = 0;
    check(moy_aud_sample_load(&h, (const int16_t *)bi.buf, bi.len / 2u,
                              (int)mp_obj_get_int(rate)));
    return mp_obj_new_int_from_uint(h);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_sample_load_obj, mod_sample_load);

static mp_obj_t mod_sample_play(size_t n_args, const mp_obj_t *a) {
    check(moy_aud_sample_play(h_of(a[0]), h_of(a[1]), opt_int(n_args, a, 2, -1)));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_sample_play_obj, 2, 3, mod_sample_play);

static mp_obj_t mod_sample_free(mp_obj_t h) {
    check(moy_aud_sample_free(h_of(h)));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_sample_free_obj, mod_sample_free);

// -- the mix --------------------------------------------------------------------------

static mp_obj_t mod_set_rate(mp_obj_t rate) {
    moy_aud_set_rate((int)mp_obj_get_int(rate));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_set_rate_obj, mod_set_rate);

static mp_obj_t mod_rate(void) {
    return MP_OBJ_NEW_SMALL_INT(moy_aud_rate());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_rate_obj, mod_rate);

// render(buf, n) -> frames: the next `n` frames of the mix, as the speaker
// would take them. What the browser and the desktop pull; on a board the
// feeder task is the only caller, and a second one shows as seam= above 1.
static mp_obj_t mod_render(mp_obj_t buf, mp_obj_t nobj) {
    mp_buffer_info_t bi;
    mp_int_t n = mp_obj_get_int(nobj);
    mp_get_buffer_raise(buf, &bi, MP_BUFFER_WRITE);
    if ((size_t)n * 2u > bi.len) {
        n = (mp_int_t)(bi.len / 2u);
    }
    if (n <= 0) {
        return MP_OBJ_NEW_SMALL_INT(0);
    }
    moy_aud_render((int16_t *)bi.buf, (int)n);
    return MP_OBJ_NEW_SMALL_INT(n);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_render_obj, mod_render);

#if !MOY_ON_BOARD
// set_out_rate(rate): the output's rate where no feeder runs (moy_aud.h, THE
// OUTPUT RATE), the browser's AudioContext's; render_out(buf, n) -> frames:
// the next `n` frames of the mix at it.
static mp_obj_t mod_set_out_rate(mp_obj_t rate) {
    moy_aud_out_rate_set((int)mp_obj_get_int(rate));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_set_out_rate_obj, mod_set_out_rate);

static mp_obj_t mod_render_out(mp_obj_t buf, mp_obj_t nobj) {
    mp_buffer_info_t bi;
    mp_int_t n = mp_obj_get_int(nobj);
    mp_get_buffer_raise(buf, &bi, MP_BUFFER_WRITE);
    if ((size_t)n * 2u > bi.len) {
        n = (mp_int_t)(bi.len / 2u);
    }
    if (n <= 0) {
        return MP_OBJ_NEW_SMALL_INT(0);
    }
    moy_aud_render_out((int16_t *)bi.buf, (int)n);
    return MP_OBJ_NEW_SMALL_INT(n);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_render_out_obj, mod_render_out);
#endif

// dump(h, buf, n) -> frames: the self-dump, `n` frames of an unfocused
// session's synth alone into `buf` (signed 16-bit mono), no speaker involved.
static mp_obj_t mod_dump(mp_obj_t h, mp_obj_t buf, mp_obj_t nobj) {
    mp_buffer_info_t bi;
    mp_int_t n = mp_obj_get_int(nobj);
    mp_get_buffer_raise(buf, &bi, MP_BUFFER_WRITE);
    if ((size_t)n * 2u > bi.len) {
        n = (mp_int_t)(bi.len / 2u);
    }
    check(moy_aud_dump(h_of(h), (int16_t *)bi.buf, (int)n));
    return MP_OBJ_NEW_SMALL_INT(n);
}
static MP_DEFINE_CONST_FUN_OBJ_3(mod_dump_obj, mod_dump);

// -- the output and its meters -----------------------------------------------------------

// start() -> (state, why): start the speaker now (the first focus does).
static mp_obj_t out_tuple(int st) {
    const char *why = "";
    st = moy_aud_out_state(&why);
    mp_obj_t t[2] = {MP_OBJ_NEW_SMALL_INT(st), mp_obj_new_str(why, strlen(why))};
    return mp_obj_new_tuple(2, t);
}

static mp_obj_t mod_start(void) {
    return out_tuple(moy_aud_out_start());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_start_obj, mod_start);

// out() -> (state, why): OUT_NONE, OUT_RUNNING, OUT_FAILED or OUT_ABSENT.
static mp_obj_t mod_out(void) {
    return out_tuple(0);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_out_obj, mod_out);

// stats(reset_max=False) -> (rendered, written, underruns, verbs, trig,
// trig_us_last, trig_us_max, lock_wait_us_max, lock_hold_us_max,
// bank_parse_us_max, hush_at, loud_at, rendered_out).
static mp_obj_t mod_stats(size_t n_args, const mp_obj_t *a) {
    moy_aud_stats_t st;
    moy_aud_stats(&st);
    if (n_args > 0 && mp_obj_is_true(a[0])) {
        moy_aud_stats_reset_max();
    }
    uint32_t v[13] = {st.rendered, st.written, st.underruns, st.verbs, st.trig,
                      st.trig_us_last, st.trig_us_max, st.lock_wait_us_max,
                      st.lock_hold_us_max, st.bank_parse_us_max, st.hush_at,
                      st.loud_at, st.rendered_out};
    mp_obj_t t[13];
    for (int i = 0; i < 13; i++) {
        t[i] = mp_obj_new_int_from_uint(v[i]);
    }
    return mp_obj_new_tuple(13, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_stats_obj, 0, 1, mod_stats);

// probe() -> the AUDIORATE line, or None when there is nothing new.
static mp_obj_t mod_probe(void) {
    char buf[200];
    size_t n = moy_aud_out_probe(buf, sizeof buf);
    return n ? mp_obj_new_str(buf, n) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_probe_obj, mod_probe);

// trace(on) starts or stops the session trace; trace() reads and clears it:
// a list of (slot, verb, a, b, c, d), slot -1 for a console-wide call.
static mp_obj_t mod_trace(size_t n_args, const mp_obj_t *a) {
    if (n_args > 0) {
        moy_aud_trace_on(mp_obj_is_true(a[0]));
        return mp_const_none;
    }
    int32_t rows[MOY_AUD_TRACE_ROWS * MOY_AUD_TRACE_COLS];
    size_t n = moy_aud_trace_read(rows, MOY_AUD_TRACE_ROWS);
    mp_obj_t l = mp_obj_new_list(0, NULL);
    for (size_t i = 0; i < n; i++) {
        mp_obj_t t[MOY_AUD_TRACE_COLS];
        for (size_t k = 0; k < MOY_AUD_TRACE_COLS; k++) {
            t[k] = mp_obj_new_int(rows[MOY_AUD_TRACE_COLS * i + k]);
        }
        mp_obj_list_append(l, mp_obj_new_tuple(MOY_AUD_TRACE_COLS, t));
    }
    return l;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_trace_obj, 0, 1, mod_trace);

// codec() -> (chip_id, mismatches) on a board with the ES8311, else None.
static mp_obj_t mod_codec(void) {
#if MOY_ON_BOARD && defined(MOY_HAS_SPEAKER_BCK)
    if (moy_board()->speaker.codec != MOY_BOARD_CODEC_ES8311) {
        return mp_const_none;
    }
    uint16_t id = 0;
    int bad = -1;
    moy_es8311_check(&id, &bad);
    mp_obj_t t[2] = {MP_OBJ_NEW_SMALL_INT(id), MP_OBJ_NEW_SMALL_INT(bad)};
    return mp_obj_new_tuple(2, t);
#else
    return mp_const_none;
#endif
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_codec_obj, mod_codec);

// snd_counts(s=0) -> (queued, played, starved, room, open, depth) of stream
// `s`, or with `s` 0 every open stream summed, `open` the streams mixed (one
// closed keeps its counters until its id opens again); None before
// the stream (any, with `s` 0) was first opened.
static mp_obj_t mod_snd_counts(size_t n_args, const mp_obj_t *args) {
    uint32_t c[5];
    int open = 0;
    if (!moy_aud_snd_counts(n_args > 0 ? (int)mp_obj_get_int(args[0]) : 0, c, &open)) {
        return mp_const_none;
    }
    mp_obj_t t[6];
    for (int i = 0; i < 4; i++) {
        t[i] = mp_obj_new_int_from_uint(c[i]);
    }
    t[4] = MP_OBJ_NEW_SMALL_INT(open);
    t[5] = mp_obj_new_int_from_uint(c[4]);
    return mp_obj_new_tuple(6, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_snd_counts_obj, 0, 1, mod_snd_counts);

// snd_open(depth=0) -> the stream's id (1..SND_STREAMS), 0 nothing would play
// it (a depth outside SND_MIN..SND_MAX, or every stream open), -1 the RINGS
// row or PSRAM refused its ring: a render-ahead stream of its own
// (moy_audio_snd.h), `depth` frames at 22,050 Hz mono, 0 for the default,
// mixed beside every other open one. The output is started first, as a
// focused session would.
static mp_obj_t mod_snd_open(size_t n_args, const mp_obj_t *args) {
    mp_int_t depth = n_args > 0 ? mp_obj_get_int(args[0]) : 0;
    if (depth < 0) {
        return MP_OBJ_NEW_SMALL_INT(0);
    }
    moy_aud_out_start();
    return MP_OBJ_NEW_SMALL_INT(moy_audio_snd_open((uint32_t)depth));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_snd_open_obj, 0, 1, mod_snd_open);

// snd(s, buf=None) -> frames queued into stream `s` from `buf` (signed 16-bit
// mono, little endian: a bytearray, bytes or array('h')), or the room with no
// buffer; 0 for a stream not open. Allocates nothing.
static mp_obj_t mod_snd(size_t n_args, const mp_obj_t *args) {
    int s = (int)mp_obj_get_int(args[0]);
    if (n_args == 1 || args[1] == mp_const_none) {
        return MP_OBJ_NEW_SMALL_INT(moy_audio_snd(s, NULL, 0));
    }
    mp_buffer_info_t b;
    mp_get_buffer_raise(args[1], &b, MP_BUFFER_READ);
    uint32_t n = (uint32_t)(b.len / 2u);
    return MP_OBJ_NEW_SMALL_INT(n ? moy_audio_snd(s, (const uint8_t *)b.buf, n) : 0);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_snd_obj, 1, 2, mod_snd);

// snd_close(s): stream `s` stopped and its ring given back.
static mp_obj_t mod_snd_close(mp_obj_t s) {
    moy_audio_snd_close((int)mp_obj_get_int(s));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_snd_close_obj, mod_snd_close);

static const mp_rom_map_elem_t moy_audio_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__),     MP_ROM_QSTR(MP_QSTR_moy_audio) },
    { MP_ROM_QSTR(MP_QSTR_CHANNELS),     MP_ROM_INT(MOY_A_CHANNELS) },
    { MP_ROM_QSTR(MP_QSTR_OUT_NONE),     MP_ROM_INT(MOY_AUD_OUT_NONE) },
    { MP_ROM_QSTR(MP_QSTR_OUT_RUNNING),  MP_ROM_INT(MOY_AUD_OUT_RUNNING) },
    { MP_ROM_QSTR(MP_QSTR_OUT_FAILED),   MP_ROM_INT(MOY_AUD_OUT_FAILED) },
    { MP_ROM_QSTR(MP_QSTR_OUT_ABSENT),   MP_ROM_INT(MOY_AUD_OUT_ABSENT) },
    // sessions
    { MP_ROM_QSTR(MP_QSTR_open),         MP_ROM_PTR(&mod_open_obj) },
    { MP_ROM_QSTR(MP_QSTR_bank),         MP_ROM_PTR(&mod_bank_obj) },
    { MP_ROM_QSTR(MP_QSTR_bank_file),    MP_ROM_PTR(&mod_bank_file_obj) },
    { MP_ROM_QSTR(MP_QSTR_clip),         MP_ROM_PTR(&mod_clip_obj) },
    { MP_ROM_QSTR(MP_QSTR_focus),        MP_ROM_PTR(&mod_focus_obj) },
    { MP_ROM_QSTR(MP_QSTR_focused),      MP_ROM_PTR(&mod_focused_obj) },
    { MP_ROM_QSTR(MP_QSTR_close),        MP_ROM_PTR(&mod_close_obj) },
    // SPEC.md 8.2
    { MP_ROM_QSTR(MP_QSTR_sfx),          MP_ROM_PTR(&mod_sfx_obj) },
    { MP_ROM_QSTR(MP_QSTR_beep),         MP_ROM_PTR(&mod_beep_obj) },
    { MP_ROM_QSTR(MP_QSTR_music),        MP_ROM_PTR(&mod_music_obj) },
    { MP_ROM_QSTR(MP_QSTR_music_stop),   MP_ROM_PTR(&mod_music_stop_obj) },
    { MP_ROM_QSTR(MP_QSTR_stop),         MP_ROM_PTR(&mod_stop_obj) },
    { MP_ROM_QSTR(MP_QSTR_level),        MP_ROM_PTR(&mod_level_obj) },
    { MP_ROM_QSTR(MP_QSTR_active),       MP_ROM_PTR(&mod_active_obj) },
    // the console's
    { MP_ROM_QSTR(MP_QSTR_volume),       MP_ROM_PTR(&mod_volume_obj) },
    { MP_ROM_QSTR(MP_QSTR_hush),         MP_ROM_PTR(&mod_hush_obj) },
    // the sample voice (#70)
    { MP_ROM_QSTR(MP_QSTR_sample_load),  MP_ROM_PTR(&mod_sample_load_obj) },
    { MP_ROM_QSTR(MP_QSTR_sample_play),  MP_ROM_PTR(&mod_sample_play_obj) },
    { MP_ROM_QSTR(MP_QSTR_sample_free),  MP_ROM_PTR(&mod_sample_free_obj) },
    // the mix, the output, the meters
    { MP_ROM_QSTR(MP_QSTR_set_rate),     MP_ROM_PTR(&mod_set_rate_obj) },
    { MP_ROM_QSTR(MP_QSTR_rate),         MP_ROM_PTR(&mod_rate_obj) },
    { MP_ROM_QSTR(MP_QSTR_render),       MP_ROM_PTR(&mod_render_obj) },
#if !MOY_ON_BOARD
    { MP_ROM_QSTR(MP_QSTR_set_out_rate), MP_ROM_PTR(&mod_set_out_rate_obj) },
    { MP_ROM_QSTR(MP_QSTR_render_out),   MP_ROM_PTR(&mod_render_out_obj) },
#endif
    { MP_ROM_QSTR(MP_QSTR_dump),         MP_ROM_PTR(&mod_dump_obj) },
    { MP_ROM_QSTR(MP_QSTR_start),        MP_ROM_PTR(&mod_start_obj) },
    { MP_ROM_QSTR(MP_QSTR_out),          MP_ROM_PTR(&mod_out_obj) },
    { MP_ROM_QSTR(MP_QSTR_stats),        MP_ROM_PTR(&mod_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_probe),        MP_ROM_PTR(&mod_probe_obj) },
    { MP_ROM_QSTR(MP_QSTR_trace),        MP_ROM_PTR(&mod_trace_obj) },
    { MP_ROM_QSTR(MP_QSTR_codec),        MP_ROM_PTR(&mod_codec_obj) },
    { MP_ROM_QSTR(MP_QSTR_snd_counts),   MP_ROM_PTR(&mod_snd_counts_obj) },
    // the render-ahead streams (moy_audio_snd.h)
    { MP_ROM_QSTR(MP_QSTR_snd_open),     MP_ROM_PTR(&mod_snd_open_obj) },
    { MP_ROM_QSTR(MP_QSTR_snd),          MP_ROM_PTR(&mod_snd_obj) },
    { MP_ROM_QSTR(MP_QSTR_snd_close),    MP_ROM_PTR(&mod_snd_close_obj) },
    { MP_ROM_QSTR(MP_QSTR_SND_DEPTH),    MP_ROM_INT(MOY_AUDIO_SND_DEPTH) },
    { MP_ROM_QSTR(MP_QSTR_SND_MIN),      MP_ROM_INT(MOY_AUDIO_SND_MIN) },
    { MP_ROM_QSTR(MP_QSTR_SND_MAX),      MP_ROM_INT(MOY_AUDIO_SND_MAX) },
    { MP_ROM_QSTR(MP_QSTR_SND_STREAMS),  MP_ROM_INT(MOY_AUDIO_SND_STREAMS) },
};
static MP_DEFINE_CONST_DICT(moy_audio_globals, moy_audio_globals_table);

const mp_obj_module_t mp_module_moy_audio = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&moy_audio_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_audio, mp_module_moy_audio);
