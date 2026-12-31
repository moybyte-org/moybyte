// The run's context and its RUN sink (moy_ui_run.h).

#include "moy_platform.h"

#include <stdlib.h>
#include <string.h>

#include "moy_kmem.h"

#define CTX_ALLOC(n) moy_kalloc((n), MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK)

#include "moy.h"
#include "moy_canvas.h"
#include "moy_theme.h"
#include "moy_ui_run.h"
#include "moycore_run.h"
#include "moy_gfx_kernels.h"

// The RUN sink lends an RGB565 canvas as a row (a compile-time check, not a
// preprocessor one: MicroPython's qstr pass preprocesses without the build's
// definitions).
_Static_assert(sizeof(moy_pixel) == sizeof(uint16_t), "the RUN sink lends an RGB565 canvas");

// The generation the run's look was built under (0: none yet, which no live
// theme has), and the run's serial it was built for. A generation is counted
// by one console from its own start, so a later console (or run) can reach the
// same number on another theme: the look is rebuilt for each run.
static uint32_t s_gen, s_gen_serial;
static uint32_t s_ink_serial;           // the run whose inks (moy_ui_run_inks) s_ink are
static int16_t s_ink[3];

// The live theme's token row and its name, copied when the generation differs
// from `have`: native/moy_app/moy_app_wasm.c's. Answers the generation, 0
// while no run is bound; weak, so an image without the app ABI draws no rows.
#if __has_include("moy_app_wasm.h")
#include "moy_app_wasm.h"
#else
uint32_t moy_app_wasm_theme(int32_t *out, uint32_t have, char *name, uint32_t cap);
#endif
#pragma weak moy_app_wasm_theme

// The slots an app's ui frame reads (moy_ui_run.h's MOYCORE_UI_SNAP_*) are
// moycore_run.h's: every input the engine takes from a Python app's
// frame reaches a Lua or compiled app's through one of them
// (tests/test_uitree_api_parity.py's input tests).
_Static_assert((int)MOYCORE_UI_SNAP_BTN == (int)SNAP_BTN
               && (int)MOYCORE_UI_SNAP_BTNP == (int)SNAP_BTNP
               && (int)MOYCORE_UI_SNAP_X == (int)SNAP_TOUCH_X
               && (int)MOYCORE_UI_SNAP_Y == (int)SNAP_TOUCH_Y
               && (int)MOYCORE_UI_SNAP_PTR == (int)SNAP_TOUCH_DOWN
               && (int)MOYCORE_UI_SNAP_KEY == (int)SNAP_KEY
               && (int)MOYCORE_UI_SNAP_FACE == (int)SNAP_FACE
               && (int)MOYCORE_UI_SNAP_ROOM_X == (int)SNAP_ROOM_X
               && (int)MOYCORE_UI_SNAP_ROOM_H == (int)SNAP_ROOM_H
               && (int)MOYCORE_UI_SNAP_MODS == (int)SNAP_MODS
               && (int)MOYCORE_UI_SNAP_KEY_PRESS == (int)SNAP_KEY_PRESS
               && (int)MOYCORE_UI_SNAP_WHEEL_X == (int)SNAP_WHEEL_X
               && (int)MOYCORE_UI_SNAP_WHEEL_Y == (int)SNAP_WHEEL_Y,
               "moy_ui_run.h's snapshot slots are moycore_run.h's");

// What every drawing row opens with: the RUN sink over the run's target, lent
// as `row`, the look current, the run's draw state saved in `saved` and reset.
typedef struct {
    moy_ui_sink_t s;
    moy_canvas_row_t row;
    moy_canvas *c;
    moy_canvas saved;
} run_t;

// The snapshot's face word (MOYCORE_UI_FACE_*), 0 with no run.
static int32_t run_face(void) {
    uint32_t tick = 0, serial = 0;
    const int32_t *snap = moycore_ui_snap(&tick, &serial);
    return snap != NULL ? snap[MOYCORE_UI_SNAP_FACE] : 0;
}

static int face_fs(int32_t face) {
    int fs = (face >> MOYCORE_UI_FACE_FS_SHIFT) & 0xFF;
    return fs > 1 ? fs : 1;
}

static int open_run(run_t *r, moy_canvas *c) {
    if (c == NULL || moy_app_wasm_theme == NULL) {
        return -MOY_UI_STALE;
    }
    uint32_t tick = 0, serial = 0;
    const int32_t *snap = moycore_ui_snap(&tick, &serial);
    int32_t face = snap != NULL ? snap[MOYCORE_UI_SNAP_FACE] : 0;
    int fs = face_fs(face);
    if (serial != s_gen_serial) {
        s_gen = 0;
        s_gen_serial = serial;
    }
    int32_t tok[MOY_UI_TOKENS];
    char name[MOY_UI_SHAPE_NAME];
    uint32_t gen = moy_app_wasm_theme(tok, s_gen, name, sizeof(name));
    if (gen == 0u) {
        return -MOY_UI_STALE;
    }
    if (gen != s_gen) {
        const moy_ui_shape_t *now = moy_ui_shape();
        // The live theme names another shape than the shell installed: it
        // is resolved into a block of its own (PSRAM), which the UI copies.
        moy_ui_shape_t *sh = name[0] && now != NULL && strcmp(name, now->name) != 0
            ? CTX_ALLOC(sizeof(*sh)) : NULL;
        if (sh != NULL) {
            moy_theme_shape(name, strlen(name), sh);
            moy_ui_shape_use(sh);
            moy_kfree(sh);
        }
        if (serial == s_ink_serial) {
            static const uint8_t INKS[][2] = {      // the skin's ink, dim ink and focus ink
                {MOY_UI_T_INK, 0}, {MOY_UI_T_CHROME_INK, 0}, {MOY_UI_T_TITLE_INK, 0}, {MOY_UI_T_VALUE_INK, 0},
                {MOY_UI_T_INK_DIM, 1}, {MOY_UI_T_CHROME_INK_DIM, 1}, {MOY_UI_T_SELECTION_INK, 2}, {MOY_UI_T_FOCUS, 2},
            };
            for (size_t i = 0; i < sizeof INKS / sizeof INKS[0]; i++) {
                if (s_ink[INKS[i][1]] >= 0) {
                    tok[INKS[i][0]] = s_ink[INKS[i][1]];
                }
            }
        }
        moy_ui_look_set(MOY_UI_LOOK_RUN, tok);
        s_gen = gen;
    }
    r->c = c;
    r->saved = *c;
    moy_reset_state(c);
    memset(&r->row, 0, sizeof(r->row));
    r->row.px = (uint16_t *)c->pix;
    r->row.cap = (uint32_t)(c->w * c->h);
    r->row.w = (uint16_t)c->w;
    r->row.h = (uint16_t)c->h;
    r->row.st[MOY_ST_CX1] = r->row.st[MOY_ST_W] = c->w;
    r->row.st[MOY_ST_CY1] = r->row.st[MOY_ST_H] = c->h;
    r->row.st[MOY_ST_FONT_SCALE] = fs;
    memcpy(r->row.pal, c->store, MOY_CANVAS_BLOCK * sizeof(uint16_t));
    r->s.fs = (uint8_t)fs;
    r->s.dst = &r->row;
    if (face & MOYCORE_UI_FACE_LOOK) {
        // A responsive app's page is the shell's: the theme's block at
        // 64..127, as every glass row holds it, and outside the boundary.
        moy_ui_theme_pal(&r->row.pal[MOY_CANVAS_BLOCK]);
        r->s.kind = MOY_UI_SINK_ROW;
        r->s.look = MOY_UI_LOOK_APP;
        r->s.cart = 0;
    } else {
        // A cart's colours are MOY64 (its theme imports answer each role's
        // nearest index), so both halves are the canvas's.
        memcpy(&r->row.pal[MOY_CANVAS_BLOCK], c->store, MOY_CANVAS_BLOCK * sizeof(uint16_t));
        r->s.kind = MOY_UI_SINK_RUN;
        r->s.look = MOY_UI_LOOK_RUN;
        r->s.cart = (uint8_t)moy_ui_cart_on();
    }
    r->s.shown = (uint8_t)moy_ui_marks_shown();
    r->s.large = 0;
    r->s.pale = 0;
    return 0;
}

static int close_run(run_t *r, int rc) {
    *r->c = r->saved;
    return rc == MOY_UI_OK ? 0 : -rc;
}

// -- the run's context ------------------------------------------------------------
//
// One run at a time, so one context: begun lazily by the first frame of each
// tick, over the run's snapshot, and reset when a new run opens. The first
// frame any run draws allocates it (the region, moy_kmem.h: PSRAM where the
// board has it) and it is kept: a static would hold its size in internal SRAM from boot on
// a console that never runs an app on the UI tree. NULL: none could be had.

static moy_ui_ctx_t *s_ctx;
static uint32_t s_tick, s_serial;
static int s_live;
static uint8_t s_paste[MOY_UI_API_PASTE];  // moy_ui_run_paste's, for the frame begun next
static size_t s_paste_n;
static int32_t s_rep, s_keyrep;            // moy_ui_run_steps', likewise
static int s_taken;                        // moy_ui_run_keys_taken's, likewise
static int32_t s_pad;                      // moy_ui_run_pad's, likewise
static int32_t s_pf[MOY_UI_PF_LEN];        // moy_ui_run_keeps': the console's frame words,
static int s_keeps, s_cost;                // ...whether the canvas keeps the page, what a move costs it
static int s_turns;                        // moy_ui_run_turns' buffers, for the frame begun next
static const void *s_kept_pix;             // the canvas the frame begun last drew on,
static uint32_t s_kept_gen;                // ...and the theme's gen it drew under
static int s_pans;                         // moy_ui_run_pans' word
static int s_holds;                        // moy_ui_run_holds' answer
static int (*s_due_fn)(void *);            // moy_ui_run_duer's
static void *s_due_e;
static uint32_t s_due_serial;
static int s_moved;                        // moy_ui_run_moved's: the next frame takes it
static int s_acts;                         // the frame begun last took input that acts after its pass
static int s_own;                          // moy_ui_run_own's, likewise: 1 its pass is owed
static int32_t s_own_in[3];
static int32_t s_role[2];                  // the frame's role keys (moy_ui_run_role_keys)
static int (*s_hint_fn)(void *, char *, size_t);  // moy_ui_run_hinter's
static void *s_hint_e;
static uint32_t s_hint_serial;
static char s_hints[256];                  // moy_ui_run_hints' answer
static int (*s_key_fn)(void *, const int32_t *, int32_t);  // moy_ui_run_keyer's
static void *s_key_e;
static uint32_t s_key_serial;

// The role key a pressed key event is (uit_role_keys' `key`): the byte it
// types, a Ctrl+letter's control byte, or for a key that types none its event
// with Shift alone kept (F2, Shift+F10, the Menu key); 0 for an Alt or Super
// chord.
static int32_t role_key_of(int32_t ev) {
    int32_t code = ev & 0xFFFF, mods = (ev >> 16) & 0xFF;
    if (code >= 0x100) {
        return code | ((mods & 2) << 16);
    }
    if (mods & (4 | 8)) {
        return 0;
    }
    if (mods & 1) {
        return (code | 0x20) >= 'a' && (code | 0x20) <= 'z' ? code & 0x1F : 0;
    }
    return code;
}

// The board's engine for a move inside one picture; 0 where it takes none.
#if __has_include("moy_ppa.h")
#include "moy_ppa.h"         // the P4s' PPA
#else
int moy_ppa_k_shift(uint16_t *px, size_t bytes, int stride, int x, int y, int w, int h, int dy);
#endif
#pragma weak moy_ppa_k_shift

// The run's last frame still flying onto the glass out of its canvas, landed and shown
// (modmoy_glass.c); an image with no such glass has none.
void moy_glass_page_land(void);
#pragma weak moy_glass_page_land

// Begin the run's frame as an app host's (moy_ui_api_host_begin): where its canvas keeps the
// page as the last frame drew it (moy_ui_run_keeps), a scroll's frame moves those pixels and
// draws the floor alone. Whether it is settled.
static int run_begin(const moy_canvas *c, int32_t *in, moy_ui_box_t surf, int flags) {
    int32_t hp[MOY_UI_HP_LEN];
    int keeps = s_keeps && c != NULL && !s_own;
    memset(hp, 0, MOY_UI_HP_MOVES * sizeof *hp);
    hp[MOY_UI_HP_RETAINED] = 1;
    hp[MOY_UI_HP_COST] = s_cost;
    hp[MOY_UI_HP_SAME] = (c != NULL && c->pix == s_kept_pix) | (s_kept_gen == s_gen) << 1;
    s_kept_pix = c != NULL ? c->pix : NULL;
    s_kept_gen = s_gen;
    s_pf[MOY_UI_PF_WIN] = keeps && (hp[MOY_UI_HP_SAME] & 1) ? 2 : 1;
    s_holds = keeps && hp[MOY_UI_HP_SAME] == 3;
    s_pf[MOY_UI_PF_DT] = in[MOY_UI_IN_DT];
    moy_ui_api_host_takes(s_ctx, c != NULL && !s_own ? s_turns : 0);
    s_keeps = s_turns = 0;
    int fs = face_fs(run_face());
    moy_ui_api_pans(s_ctx, s_pans);
    if (moy_ui_api_peek(s_ctx)) {
        int32_t dt = in[MOY_UI_IN_DT];
        memset(in, 0, MOY_UI_IN_LEN * sizeof *in);
        in[MOY_UI_IN_DT] = dt;
    }
    s_pans = 0;
    int r = moy_ui_api_host_begin(s_ctx, in, surf, flags, fs, s_pf, hp);
    if (r & MOY_UI_HB_DUP) {
        (void)moy_ui_api_dup(s_ctx);
        r = moy_ui_api_host_begin(s_ctx, in, surf, flags, fs, s_pf, hp);
    }
    if (moy_glass_page_land != NULL) {
        moy_glass_page_land();              // what follows writes the canvas
    }
    if ((r & MOY_UI_HB_SHIFT) && !(r & MOY_UI_HB_HELD)) {
        const int32_t *m = hp + MOY_UI_HP_MOVES;
        for (int i = 0; i < hp[MOY_UI_HP_N]; i++, m += 5) {
            if (m[4] == 0) {
                continue;               // in place: it stands where it is
            }
            if (moy_ppa_k_shift == NULL
                || !moy_ppa_k_shift((uint16_t *)c->pix, (size_t)c->w * (size_t)c->h * 2u, c->w, m[0], m[1],
                                    m[2], m[3], m[4])) {
                mg_scroll_rect((uint16_t *)c->pix, (size_t)c->w * (size_t)c->h, c->w, m[0], m[1], m[2], m[3],
                               0, m[4]);
            }
        }
        moy_ui_api_host_arm(s_ctx);
    }
    return (r & MOY_UI_HB_SETTLED) != 0;
}

static moy_ui_ctx_t *run_ctx(const void *target) {
    const moy_canvas *c = (const moy_canvas *)target;
    uint32_t tick = 0, serial = 0;
    if (s_ctx == NULL && (s_ctx = moy_kalloc(sizeof(*s_ctx), MOY_LIFE_BOARD,
                                             MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK)) == NULL) {
        return NULL;
    }
    const int32_t *snap = moycore_ui_snap(&tick, &serial);
    if (!s_live || serial != s_serial) {
        moy_ui_api_reset_in(s_ctx, NULL);
        s_serial = serial;
        s_tick = tick - 1u;
        s_live = 1;
        (void)moycore_ui_dt_take();         // the clock starts with the run
    }
    if (tick != s_tick || s_own) {
        int32_t in[MOY_UI_IN_LEN] = {0};
        int32_t role = 0;
        int flags = 0;
        if (snap != NULL) {
            int32_t face = snap[MOYCORE_UI_SNAP_FACE];
            flags = ((face & MOYCORE_UI_FACE_WINDOW) ? MOY_UI_WINDOW : 0)
                    | ((face & MOYCORE_UI_FACE_DESK) ? MOY_UI_DESK : 0)
                    | ((face & MOYCORE_UI_FACE_TAP) ? MOY_UI_TAP : 0);
            in[MOY_UI_IN_BTN] = snap[MOYCORE_UI_SNAP_BTN];
            in[MOY_UI_IN_BTNP] = snap[MOYCORE_UI_SNAP_BTNP];
            in[MOY_UI_IN_X] = snap[MOYCORE_UI_SNAP_X];
            in[MOY_UI_IN_Y] = snap[MOYCORE_UI_SNAP_Y];
            in[MOY_UI_IN_PTR] = snap[MOYCORE_UI_SNAP_PTR];
            in[MOY_UI_IN_KEY] = snap[MOYCORE_UI_SNAP_KEY];
            role = role_key_of(snap[MOYCORE_UI_SNAP_KEY_PRESS]);
            in[MOY_UI_IN_MODS] = snap[MOYCORE_UI_SNAP_MODS];
            in[MOY_UI_IN_WHEEL_X] = snap[MOYCORE_UI_SNAP_WHEEL_X];
            in[MOY_UI_IN_WHEEL_Y] = snap[MOYCORE_UI_SNAP_WHEEL_Y];
        }
        in[MOY_UI_IN_REP] = s_rep;
        in[MOY_UI_IN_KEYREP] = s_keyrep;
        s_rep = s_keyrep = 0;
        if (s_own) {                        // a game's page's pass: what it takes alone
            s_own = 0;
            if (!(s_own_in[1] & MOY_UI_RUN_KEYS)) {
                memset(in, 0, sizeof in);
                role = 0;
            }
            in[MOY_UI_IN_BTN] = in[MOY_UI_IN_BTNP] = s_own_in[0];
            in[MOY_UI_IN_X] = snap != NULL ? snap[MOYCORE_UI_SNAP_X] : 0;
            in[MOY_UI_IN_Y] = snap != NULL ? snap[MOYCORE_UI_SNAP_Y] : 0;
            in[MOY_UI_IN_PTR] = (s_own_in[1] & MOY_UI_RUN_POINTER) && snap != NULL ? snap[MOYCORE_UI_SNAP_PTR] : 0;
            if (s_own_in[1] & MOY_UI_RUN_MATCH) {
                flags &= ~MOY_UI_TAP;
            }
        }
        if (!s_taken && s_key_fn != NULL && s_key_e != NULL && s_key_serial == s_serial
            && s_key_fn(s_key_e, in, snap != NULL ? snap[MOYCORE_UI_SNAP_KEY_PRESS] : 0)) {
            s_taken = 1;                    // a text editor's document took them
        }
        if (s_taken) {                      // the app's canvas took them
            in[MOY_UI_IN_BTNP] = in[MOY_UI_IN_KEY] = in[MOY_UI_IN_REP] = in[MOY_UI_IN_KEYREP] = 0;
            role = 0;
        }
        s_taken = 0;
        s_role[0] = role;
        s_role[1] = s_pad;
        s_pad = 0;
        in[MOY_UI_IN_DT] = moycore_ui_dt_take();   // the ticks' clock since the last frame
        // an app's frame is its content_rect() (the snapshot's room), a
        // game's the whole canvas
        moy_ui_box_t surf = s_ctx->surface;
        if (c != NULL) {
            surf.x = surf.y = 0;
            surf.w = (int16_t)c->w;
            surf.h = (int16_t)c->h;
            if (snap != NULL && snap[MOYCORE_UI_SNAP_ROOM_W] > 0
                && snap[MOYCORE_UI_SNAP_ROOM_H] > 0) {
                int x = snap[MOYCORE_UI_SNAP_ROOM_X], y = snap[MOYCORE_UI_SNAP_ROOM_Y];
                int x1 = x + snap[MOYCORE_UI_SNAP_ROOM_W], y1 = y + snap[MOYCORE_UI_SNAP_ROOM_H];
                x = x < 0 ? 0 : x;
                y = y < 0 ? 0 : y;
                x1 = x1 > c->w ? c->w : x1;
                y1 = y1 > c->h ? c->h : y1;
                if (x1 > x && y1 > y) {
                    surf.x = (int16_t)x;
                    surf.y = (int16_t)y;
                    surf.w = (int16_t)(x1 - x);
                    surf.h = (int16_t)(y1 - y);
                }
            }
        }
        s_moved = 0;
        s_acts = !run_begin(c, in, surf, flags);
        if (s_paste_n > 0) {
            moy_ui_api_paste(s_ctx, s_paste, s_paste_n);
            s_paste_n = 0;
        }
        s_tick = tick;
    }
    return s_ctx;
}

void moy_ui_run_own(int32_t btnp, int what) {
    s_own = 1;
    s_own_in[0] = btnp;
    s_own_in[1] = what;
}

void moy_ui_run_inks(const int16_t ink[3]) {
    uint32_t tick = 0;
    (void)moycore_ui_snap(&tick, &s_ink_serial);
    memcpy(s_ink, ink, sizeof s_ink);
    s_gen = 0;                              // the look is made again
}

void moy_ui_run_keys_taken(void) {
    s_taken = 1;
}

void moy_ui_run_steps(int32_t rep, int32_t keyrep) {
    s_rep = rep;
    s_keyrep = keyrep;
}

void moy_ui_run_pad(int32_t pressed) {
    s_pad = pressed;
}

void moy_ui_run_role_keys(int32_t out[2]) {
    out[0] = s_role[0];
    out[1] = s_role[1];
    s_role[0] = s_role[1] = 0;
}

void moy_ui_run_paste(const uint8_t *text, size_t n) {
    if (n > sizeof s_paste) {
        n = sizeof s_paste;         // moy_ui_api_paste keeps whole characters
    }
    memcpy(s_paste, text, n);
    s_paste_n = n;
}

int moy_ui_run_back(int take) {
    uint32_t tick = 0, serial = 0;
    (void)moycore_ui_snap(&tick, &serial);
    return s_ctx != NULL && s_live && serial == s_serial ? moy_ui_api_back(s_ctx, take) : 0;
}

int moy_ui_run_way_taken(void) {
    uint32_t tick = 0, serial = 0;
    (void)moycore_ui_snap(&tick, &serial);
    return s_ctx != NULL && s_live && serial == s_serial ? moy_ui_api_way_taken(s_ctx) : 0;
}

// The run's context while the run that drew in it is the one open, else NULL.
moy_ui_ctx_t *moy_ui_run_now(void) {
    uint32_t tick = 0, serial = 0;
    const int32_t *snap = moycore_ui_snap(&tick, &serial);
    return snap != NULL && s_ctx != NULL && s_live && serial == s_serial ? s_ctx : NULL;
}

int moy_ui_run_owes(void) {
    moy_ui_ctx_t *c = moy_ui_run_now();
    return c != NULL && (s_acts || moy_ui_api_owes(c));
}

void moy_ui_run_turns(const int32_t *pf, int k) {
    memcpy(s_pf, pf, sizeof s_pf);
    s_turns = k;
}

void moy_ui_run_keeps(const int32_t *pf, int cost) {
    memcpy(s_pf, pf, sizeof s_pf);
    s_cost = cost;
    s_keeps = 1;
}

int moy_ui_run_changed(int32_t out[8]) {
    moy_ui_ctx_t *c = moy_ui_run_now();
    return c != NULL ? moy_ui_api_change_box(c, out) : 0;
}

void moy_ui_run_moved(void) {
    s_moved = 1;
}

int moy_ui_run_due(void) {
    moy_ui_ctx_t *c = moy_ui_run_now();
    return c == NULL || s_moved || s_acts || moy_ui_api_owes(c) || moy_ui_api_moving(c)
           || s_due_fn == NULL || s_due_serial != s_serial || s_due_fn(s_due_e);
}

void moy_ui_run_duer(int (*fn)(void *e), void *e) {
    s_due_fn = fn;
    s_due_e = e;
    s_due_serial = s_serial;
}

int moy_ui_run_holds(void) {
    return s_holds;
}

void moy_ui_run_pans(int on) {
    s_pans = on;
}

int moy_ui_run_peek(void) {
    return s_pans & MOY_UI_PEEK_LEFT ? -1 : s_pans & MOY_UI_PEEK_RIGHT ? 1 : 0;
}

int moy_ui_run_pan(int32_t out[MOY_UI_PAN_LEN]) {
    moy_ui_ctx_t *c = moy_ui_run_now();
    if (c == NULL) {
        memset(out, 0, 7 * sizeof *out);
        return 0;
    }
    return moy_ui_api_pan(c, out);
}

const char *moy_ui_run_page_title(void) {
    moy_ui_ctx_t *c = moy_ui_run_now();
    return c == NULL ? NULL : moy_ui_api_page_title(c);
}

int moy_ui_run_page_barless(void) {
    moy_ui_ctx_t *c = moy_ui_run_now();
    return c != NULL && moy_ui_api_page_barless(c);
}

int moy_ui_run_page_over(void) {
    moy_ui_ctx_t *c = moy_ui_run_now();
    return c != NULL ? moy_ui_api_page_over(c) : 0;
}

void moy_ui_run_hinter(int (*fn)(void *e, char *buf, size_t cap), void *e) {
    s_hint_fn = fn;
    s_hint_e = e;
    s_hint_serial = s_serial;
}

void moy_ui_run_keyer(int (*fn)(void *e, const int32_t *in, int32_t press), void *e) {
    s_key_fn = fn;
    s_key_e = e;
    s_key_serial = s_serial;
}

void moy_ui_run_forget(void *e) {
    if (s_due_e == e) {
        s_due_fn = NULL;
        s_due_e = NULL;
    }
    if (s_key_e == e) {
        s_key_fn = NULL;
        s_key_e = NULL;
    }
    if (s_hint_e == e) {
        s_hint_fn = NULL;
        s_hint_e = NULL;
    }
}

const char *moy_ui_run_hints(void) {
    if (moy_ui_run_now() == NULL) {
        return NULL;
    }
    s_hints[0] = 0;
    if (s_hint_fn == NULL || s_hint_e == NULL || s_hint_serial != s_serial) {
        return s_hints;
    }
    int n = s_hint_fn(s_hint_e, s_hints, sizeof s_hints - 1);
    if (n <= 0 || (size_t)n >= sizeof s_hints) {
        s_hints[0] = 0;
        return s_hints;
    }
    for (int i = 0; i < n; i++) {
        if (s_hints[i] == 0) {
            s_hints[i] = '\n';
        }
    }
    s_hints[n] = 0;
    return s_hints;
}

int moy_ui_run_typing(void) {
    uint32_t tick = 0, serial = 0;
    (void)moycore_ui_snap(&tick, &serial);
    return s_ctx != NULL && s_live && serial == s_serial ? moy_ui_api_typing(s_ctx) : 0;
}

void moy_ui_run_press_end(void) {
    uint32_t tick = 0, serial = 0;
    (void)moycore_ui_snap(&tick, &serial);
    if (s_ctx != NULL && s_live && serial == s_serial) {
        moy_ui_api_press_end(s_ctx);
    }
}

int moy_ui_run_typed(int32_t out[2]) {
    uint32_t tick = 0, serial = 0;
    (void)moycore_ui_snap(&tick, &serial);
    return s_ctx != NULL && s_live && serial == s_serial ? moy_ui_api_typed(s_ctx, out) : 0;
}

void moy_ui_run_reveal(int on) {
    if (s_ctx != NULL) {
        moy_ui_api_reveal(s_ctx, on);
    }
}

void moy_ui_run_glass_key(int key) {
    if (s_ctx != NULL) {
        moy_ui_api_glass_key(s_ctx, key);
    }
}

void moy_ui_run_show_focus(void) {
    if (s_ctx != NULL) {
        moy_ui_api_show_focus(s_ctx);
    }
}

int moy_ui_run_place(int32_t size[2]) {
    uint32_t tick = 0, serial = 0;
    const int32_t *snap = moycore_ui_snap(&tick, &serial);
    size[0] = snap != NULL ? snap[MOYCORE_UI_SNAP_ROOM_W] : 0;
    size[1] = snap != NULL ? snap[MOYCORE_UI_SNAP_ROOM_H] : 0;
    return snap != NULL && (snap[MOYCORE_UI_SNAP_FACE] & MOYCORE_UI_FACE_DESK) != 0;
}

// A drawing over the run's frame: the RUN sink over `target` and the run's context.
int moy_ui_run_with(void *target, moy_ui_run_fn fn, void *ud) {
    run_t r;
    moy_canvas *t = (moy_canvas *)target;
    if (t == NULL) {
        return -MOY_UI_STALE;
    }
    int rc = open_run(&r, t);
    if (rc != 0) {
        return rc;
    }
    moy_ui_ctx_t *c = run_ctx(t);
    if (c == NULL) {
        return close_run(&r, MOY_UI_NOMEM);
    }
    int v = fn(ud, c, &r.s, c->surface, run_face());
    close_run(&r, MOY_UI_OK);
    return v;
}
