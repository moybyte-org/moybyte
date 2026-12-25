// The console a cart runs against (moycore_run.h has the contract).

#include "moy_kmem.h"

#include "moy_platform.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "moycore_run.h"

// native/moy_store/moy_save.h's, where the image links the saver.
int moy_save_pmem(const char *path, const int32_t *cells);
int32_t moy_pmem_get(const int32_t *cells, int64_t i);
int moy_pmem_set(int32_t *cells, int64_t i, int64_t v);
void moy_save_wait(const char *path);
#pragma weak moy_save_pmem
#pragma weak moy_save_wait
#define SAVE_NOT_HERE 19            // MOY_ENODEV: a volume this task does not reach

moycore_run_t *moycore_run_cur;

static uint32_t g_tick_ms;

uint32_t moycore_run_now_ms(void) {
    return (uint32_t)moy_now_ms();
}

// The ticks begun and the runs opened: what the run's context begins a frame
// and resets on (native/moy_ui/moy_ui_run.h).
static uint32_t g_ticks, g_serial;

void moycore_run_tick_begin(void) {
    g_tick_ms = moycore_run_now_ms();
    g_ticks++;
}

uint32_t moycore_run_ticks(void) {
    return g_ticks;
}

// The ticks' dt since the RUN face last began a frame, in ms (a tick that
// drew no verbs still moves the clock on).
static float g_ui_dt;

void moycore_run_tick_dt(float dt) {
    if (dt > 0.0f) {
        g_ui_dt += dt * 1000.0f;
    }
}

int32_t moycore_ui_dt_take(void);
int32_t moycore_ui_dt_take(void) {
    int32_t ms = (int32_t)g_ui_dt;
    g_ui_dt -= (float)ms;
    return ms;
}

const int32_t *moycore_ui_snap(uint32_t *tick, uint32_t *serial);
const int32_t *moycore_ui_snap(uint32_t *tick, uint32_t *serial) {
    *tick = g_ticks;
    *serial = g_serial;
    return moycore_run_cur != NULL ? moycore_run_cur->snap : NULL;
}

uint32_t moycore_run_now_us(void) {
    return (uint32_t)moy_now_us();
}

static uint32_t g_split[2];

void moycore_run_set_split(uint32_t update_us, uint32_t draw_us) {
    g_split[0] = update_us;
    g_split[1] = draw_us;
}

void moycore_run_split(uint32_t *update_us, uint32_t *draw_us) {
    *update_us = g_split[0];
    *draw_us = g_split[1];
}

#define CUR moycore_run_cur

// Player `p`'s controller; below 0, any of them (moycore_lua.c's btn(name)).
static int h_btn(void *u, moy_button b, int p) {
    (void)u;
    return CUR && CUR->snap
        ? (CUR->snap[p > 0 ? SNAP_BTN_P1 : p < 0 ? SNAP_BTN : SNAP_BTN_P0] >> (int)b) & 1 : 0;
}

static int h_btnp(void *u, moy_button b, int p) {
    (void)u;
    return CUR && CUR->snap
        ? (CUR->snap[p > 0 ? SNAP_BTNP_P1 : p < 0 ? SNAP_BTNP : SNAP_BTNP_P0] >> (int)b) & 1 : 0;
}

static int h_players(void *u) {
    (void)u;
    int n = CUR && CUR->snap ? (int)CUR->snap[SNAP_PLAYERS] : 1;
    return n < 1 ? 1 : n;
}

// time(): the snapshot's frame base PLUS the milliseconds elapsed inside this
// tick. Input is frozen for a frame (a cart polling btn() 60 times gets one
// answer), and the base alone froze the clock with it: anything measuring its
// own work inside a frame read zero forever (Bench Lua grows a batch until it
// costs TARGET_MS, so it grew without bound). The host keeps authority over
// the base; C adds only what the host cannot see.
static uint32_t h_time(void *u) {
    (void)u;
    uint32_t base = CUR && CUR->snap ? (uint32_t)CUR->snap[SNAP_TIME_MS] : 0;
    return base + (moycore_run_now_ms() - g_tick_ms);
}

static int32_t h_pget(void *u, int s) {
    (void)u;
    return CUR ? moy_pmem_get(CUR->pmem, s) : 0;
}

static void h_pset(void *u, int s, int32_t v) {
    (void)u;
    if (CUR && moy_pmem_set(CUR->pmem, s, v)) {
        CUR->pmem_dirty = 1;
        CUR->pmem_unsaved = 1;
    }
}

static void aq_push(int op, int a, int b, int c, int d) {
    if (!CUR || !CUR->aq || CUR->aq_cap < 1 + AQ_SLOTS) {
        return;
    }
    int n = CUR->aq[0];
    if (n < 0) {
        n = 0;
    }
    if (1 + (n + 1) * AQ_SLOTS > CUR->aq_cap || n >= AQ_MAX) {
        return;
    }
    int32_t *p = CUR->aq + 1 + n * AQ_SLOTS;
    p[0] = op;
    p[1] = a;
    p[2] = b;
    p[3] = c;
    p[4] = d;
    CUR->aq[0] = n + 1;
}

static void h_sfx(void *u, int n, int ch, int off, int len) {
    (void)u;
    aq_push(AQ_SFX, n, ch, off, len);
}
static void h_music(void *u, int t, int l) { (void)u; aq_push(AQ_MUSIC, t, l, 0, 0); }
static void h_mstop(void *u) { (void)u; aq_push(AQ_MUSIC_STOP, 0, 0, 0, 0); }
static void h_sstop(void *u, int ch) { (void)u; aq_push(AQ_SOUND_STOP, ch, 0, 0, 0); }
static void h_vol(void *u, int l) { (void)u; aq_push(AQ_VOLUME, l, 0, 0, 0); }

// Whole hertz and milliseconds, each clamped to 0..32000: a beep's precision
// beyond that is inaudible, and ~32 s is longer than any beep anybody meant.
static void h_beep(void *u, float freq_hz, float dur_s) {
    (void)u;
    int ms = (int)(dur_s * 1000.0f);
    int hz = (int)freq_hz;
    ms = ms < 0 ? 0 : ms > 32000 ? 32000 : ms;
    hz = hz < 0 ? 0 : hz > 32000 ? 32000 : hz;
    aq_push(AQ_BEEP, hz, ms, 0, 0);
}

// A touch slot is FLAGS, not a level: it is the only word touch(i) has, and
// it answers three things out of it. 0 is nothing in the slot, which reads as
// nil. Slot 0 is the pointer; 1..4 the run's cart slots (SNAP_SLOT).
static int h_touch(void *u, int i, int out[4]) {
    (void)u;
    int st;
    int at = i == 0 ? SNAP_TOUCH_X : SNAP_SLOT + (i - 1) * 3;
    if (i < 0 || i > 4 || !CUR || !CUR->snap || !(st = CUR->snap[at + 2])) {
        return 0;
    }
    out[0] = CUR->snap[at];
    out[1] = CUR->snap[at + 1];
    out[2] = (st & 4) != 0;     // tapped: the press edge
    out[3] = (st & 2) != 0;     // held
    return 1;
}

static int h_key(void *u, int code) {
    (void)u;
    if (!CUR || !CUR->snap) {
        return 0;
    }
    return code < 0 ? CUR->snap[SNAP_KEY] : CUR->snap[SNAP_KEY] == code;
}

static int h_keyp(void *u, int code) {
    (void)u;
    if (!CUR || !CUR->snap) {
        return 0;
    }
    return code < 0 ? CUR->snap[SNAP_KEYP] : CUR->snap[SNAP_KEYP] == code;
}

static void h_textmode(void *u, int on) {
    (void)u;
    if (CUR && CUR->snap) {
        CUR->snap[SNAP_TEXTMODE] = on ? 1 : 0;
    }
}

static void h_quit(void *u) {
    (void)u;
    if (CUR && CUR->snap) {
        CUR->snap[SNAP_QUIT] = 1;
    }
}

// A config value as its text: a string without its quotes, a number as
// config.json spells it, a boolean as 1 or 0 (lua_ext.cfg_blob writes the
// table). libmoy's cfg() turns a whole-number text back into a number.
const char *moycore_run_cfg(const moycore_run_t *c, const char *k) {
    if (!c || !c->cfg || !k) {
        return NULL;
    }
    const char *p = c->cfg, *end = c->cfg + c->cfg_len;
    while (p < end) {
        const char *v = p + strlen(p) + 1;
        if (v >= end) {
            break;
        }
        if (strcmp(p, k) == 0) {
            return v;
        }
        p = v + strlen(v) + 1;
    }
    return NULL;
}

static const char *h_cfg(void *u, const char *k) {
    (void)u;
    return moycore_run_cfg(CUR, k);
}

void moycore_run_open(moycore_run_t *c, int32_t *snap, int32_t *aq, int aq_cap) {
    moy_host *hs = &c->con.host;
    c->pmem_path[0] = 0;
    c->pmem_unsaved = 0;
    c->pmem_held = 0;
    c->pmem_dirty = 0;
    c->world = 0;
    memset(c->pmem, 0, sizeof c->pmem);
    g_serial++;
    c->snap = snap;
    c->aq = aq;
    c->aq_cap = aq_cap;
    if (aq && aq_cap > 0) {
        aq[0] = 0;
    }
    c->con.canvas = &c->canvas;
    c->con.flags = c->flags;
    hs->user = NULL;
    hs->btn = h_btn;
    hs->btnp = h_btnp;
    hs->players = h_players;
    hs->time_ms = h_time;
    hs->pmem_get = h_pget;
    hs->pmem_set = h_pset;
    hs->sfx = h_sfx;
    hs->music = h_music;
    hs->beep = h_beep;
    hs->music_stop = h_mstop;
    hs->sound_stop = h_sstop;
    hs->volume = h_vol;
    hs->touch = h_touch;
    hs->key = h_key;
    hs->keyp = h_keyp;
    hs->textmode = h_textmode;
    hs->quit = h_quit;
    hs->cfg = h_cfg;
    CUR = c;
}

void moycore_run_set_sheet(moycore_run_t *c, uint8_t *pix, size_t nbytes) {
    if (pix && nbytes >= (size_t)MOY_SHEET_W * MOY_SHEET_H) {
        moy_sheet_init(&c->sheet, pix);
        c->con.sheet = &c->sheet;
    } else {
        c->con.sheet = NULL;
    }
}

int moycore_run_blank_sheet(moycore_run_t *c) {
    moy_kfree(c->sheet_own);
    c->sheet_own = moy_kalloc((size_t)MOY_SHEET_W * MOY_SHEET_H, MOY_LIFE_RUN, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
    if (c->sheet_own == NULL) {
        return -1;
    }
    moycore_run_set_sheet(c, c->sheet_own, (size_t)MOY_SHEET_W * MOY_SHEET_H);
    return 0;
}

int moycore_run_adopt_sheet(moycore_run_t *c, uint8_t *pix, size_t nbytes) {
    if (c->sheet_own == NULL || pix == NULL || nbytes < (size_t)MOY_SHEET_W * MOY_SHEET_H) {
        return -1;
    }
    memcpy(pix, c->sheet_own, (size_t)MOY_SHEET_W * MOY_SHEET_H);
    moycore_run_set_sheet(c, pix, nbytes);
    moy_kfree(c->sheet_own);
    c->sheet_own = NULL;
    return 0;
}

int moycore_run_own_map(moycore_run_t *c, int w, int h) {
    moy_kfree(c->map_own);
    c->map_own = NULL;
    c->con.map = NULL;
    if (w <= 0 || h <= 0 || (size_t)w * (size_t)h > MOYCORE_MAP_MAX) {
        return 0;
    }
    c->map_own = moy_kalloc((size_t)w * (size_t)h, MOY_LIFE_RUN, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
    if (c->map_own == NULL) {
        return -1;
    }
    moycore_run_set_map(c, c->map_own, (size_t)w * (size_t)h, w, h);
    return 0;
}

void moycore_run_set_map(moycore_run_t *c, uint8_t *cells, size_t nbytes, int w, int h) {
    if (cells && w > 0 && h > 0 && (size_t)w * (size_t)h <= nbytes) {
        moy_map_init(&c->map, cells, w, h);
        c->con.map = &c->map;
    } else {
        c->con.map = NULL;
    }
}

void moycore_run_set_flags(moycore_run_t *c, const uint8_t *flags, size_t nbytes) {
    if (nbytes > MOY_FLAGS) {
        nbytes = MOY_FLAGS;
    }
    memset(c->flags, 0, sizeof(c->flags));
    if (flags && nbytes > 0) {
        memcpy(c->flags, flags, nbytes);
    }
}

void moycore_run_flag_xor(moycore_run_t *c, int n, int mask) {
    if (n >= 0 && n < MOY_FLAGS) {
        c->flags[n] ^= (uint8_t)mask;
    }
}

int moycore_run_set_cfg(moycore_run_t *c, const char *blob, size_t len) {
    moy_kfree(c->cfg);
    c->cfg = NULL;
    c->cfg_len = 0;
    if (!blob || len == 0) {
        return 0;
    }
    c->cfg = (char *)moy_kalloc(len + 1, MOY_LIFE_RUN, MOY_KMEM_LIBC);
    if (c->cfg == NULL) {
        return -1;
    }
    memcpy(c->cfg, blob, len);
    c->cfg[len] = 0;
    c->cfg_len = (int)len;
    return 0;
}

int moycore_run_pmem_image(moycore_run_t *c, int32_t *out, int n) {
    if (n > 256) {
        n = 256;
    }
    memcpy(out, c->pmem, (size_t)n * sizeof(int32_t));
    int d = c->pmem_dirty;
    c->pmem_dirty = 0;
    return d;
}

int moycore_run_pmem_to(moycore_run_t *c, const char *path) {
    size_t n = path != NULL ? strlen(path) : 0;
    if (n >= sizeof c->pmem_path) {
        n = 0;
    }
    memcpy(c->pmem_path, path != NULL ? path : "", n);
    c->pmem_path[n] = 0;
    c->pmem_saved_ms = moycore_run_now_ms();
    c->pmem_held = 0;
    return n > 0 && moy_save_pmem != NULL;
}

void moycore_run_pmem_tick(moycore_run_t *c) {
    if (!c->pmem_unsaved || c->pmem_held || c->pmem_path[0] == 0 || moy_save_pmem == NULL) {
        return;
    }
    uint32_t now = moycore_run_now_ms();
    if (now - c->pmem_saved_ms < MOYCORE_PMEM_SAVE_MS) {
        return;
    }
    c->pmem_saved_ms = now;
    c->pmem_unsaved = 0;
    if (moy_save_pmem(c->pmem_path, c->pmem) == SAVE_NOT_HERE) {
        c->pmem_unsaved = 1;        // saved at the run's end (moycore_run_pmem_flush)
        c->pmem_held = 1;
    }
}

int moycore_run_pmem_flush(moycore_run_t *c) {
    if (c->pmem_path[0] == 0 || moy_save_pmem == NULL) {
        return 0;
    }
    int e = 0;
    if (c->pmem_unsaved) {
        if (moy_save_wait != NULL) {
            moy_save_wait(c->pmem_path);    // a save the run queued lands first
        }
        c->pmem_unsaved = 0;
        c->pmem_saved_ms = moycore_run_now_ms();
        e = moy_save_pmem(c->pmem_path, c->pmem);
        if (e != 0) {
            c->pmem_unsaved = 1;
        }
    }
    if (moy_save_wait != NULL) {
        moy_save_wait(c->pmem_path);
    }
    return e;
}

void moycore_run_pmem_load(moycore_run_t *c, const int32_t *in, int n) {
    if (n > 256) {
        n = 256;
    }
    memcpy(c->pmem, in, (size_t)n * sizeof(int32_t));
}

int moycore_run_view(const moycore_run_t *c, int *w, int *h) {
    if (c->con.view_w <= 0) {
        return 0;
    }
    *w = c->con.view_w;
    *h = c->con.view_h;
    return 1;
}

void moycore_run_close(moycore_run_t *c) {
    moy_kfree(c->sheet_own);
    c->sheet_own = NULL;
    moy_kfree(c->map_own);
    c->map_own = NULL;
    moy_kfree(c->cfg);
    c->cfg = NULL;
    c->cfg_len = 0;
    if (CUR == c) {
        CUR = NULL;
    }
}
