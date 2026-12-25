// The UI engine's wasm rows (moy_uitree_wasm.h): each a compiled app's
// `moybyte.app` import, over the run's one store.

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "moy_uitree.h"
#include "moy_uitree_int.h"
#include "moy_uitree_wasm.h"
#include "moy_ui_run.h"
#include "moy.h"

#if defined(__has_include) && __has_include("moy_log.h")
#include "moy_log.h"
#pragma weak moy_log_write
#define LOG(level, text, n) \
    do { if (moy_log_write != NULL) moy_log_write((level), MOY_LOG_CURRENT, (text), (n)); } while (0)
#else
#define LOG(level, text, n) ((void)(level), (void)(text), (void)(n))
#endif
enum { LOG_ERR = 3, LOG_INFO = 6 };

// The module that drives a compiled run (none in a library with no compiled run).
#pragma weak moycore_ui_target
#pragma weak moycore_ui_snap
#pragma weak moycore_ui_draw_call
#pragma weak moycore_ui_keys_call

// A store file the run's grant reads, for an `image.store` picture: native/moy_app's (weak, so
// an image without the app ABI reads none).
#if __has_include("moy_app_wasm.h")
#include "moy_app_wasm.h"
#else
int32_t moy_app_wasm_files_load(void *e, const char *kind, const char *name, uint8_t *data, uint32_t data_cap);
#endif
#pragma weak moy_app_wasm_files_load
#if !__has_include("moy_app_wasm.h")
#define MOY_APP_FULL 2          // moy_app_err.h's: the answer does not fit its buffer
#endif

#define DEPTH 8                 // the pages a stack remembers a focus for
#define CANVASES 8              // the canvases of a page a pointer is routed to
#define BACK_EV 0x10000         // `next`'s answer for the bar's back with a page to pop (UT_BACK)
#define STORE_MAX (4u << 20)    // the largest store file a picture is read from

// An action owed to the app, handed out by `next` in the order the frame took it.
typedef struct {
    int act;                    // its index; -1: the bar's back pops the page
    int32_t ev[5];              // its model slot, row, and a pointer's kind, x, y
    uint32_t src;               // where it came from, in `qtext`
    int32_t arg;                // what it hands its handler (a node's arg=, a typed key), in `qtext`; -1 none
} owed_t;

// A picture the app put (pictures_put), copied: its key, then its bytes (w 0) or w x h indices.
typedef struct {
    char *key;                  // NUL-terminated, its bytes after it
    uint32_t n;
    int32_t w, h;
} own_t;

// What a run's app keeps beside its store.
typedef struct {
    uit_t *e;
    uint32_t serial;            // the run it is of
    int live;                   // a run made it
    int err;                    // the run's first refusal (0 none), latched
    char errline[320];
    int handler;                // the action whose handler runs (handed out by next), -1 none
    int built_from;             // what ran where the build began (uit_run), run again at its end
    int32_t arg;                // ...what it was handed, in `qtext` (`uitree_arg`); -1 none
    int opened;                 // the visit is open: a write is traced from here on
    int hook_open;              // the `opened` hook, owed to the next `next` (-1 none)
    uint32_t frames;
    int page;                   // the page node of the build, -1 none
    int gen;                    // the build's number, 1 to 0x7FFF, in its nodes' handles (`handle`)
    int building;               // between `build` and `build_end`
    uit_buf_t when;             // each action's when= source, NUL-terminated, by `when_at`
    uint32_t *when_at;
    int nwhen, cwhen;
    uit_buf_t tmp;              // the call's texts, NUL-terminated
    int depth;                  // the page stack's depth: the leading number of the page's id
    char refocus[DEPTH][48];    // the key focused on each page as the next was pushed
    int refocus_due;            // build_end puts the focus back on this depth's key (-1 none)
    int shown_due;              // the build is of a page pushed or shown again by Back: build_end owes its shown=
    char title[64];             // the page's title, for a trace's "on 'TITLE'"
    struct {                    // each canvas of the page a pointer is routed to: its pointer= action,
        int node, act;          // the rect the last frame drew it at and that frame
        int32_t r[4];
        uint32_t frame;
        char key[32];
    } ptr[CANVASES];
    int nptr;
    int keyed[CANVASES];        // the page's canvases with a keys= (the module's `_uitree_keys`)
    int nkeyed;
    int held;                   // the canvas a press started on (its `ptr`), held until release; -1 none
    int32_t hx, hy;             // ...the press's last point
    int32_t hr[4];              // ...where it was drawn (its row's cell in a list)
    int hm, hrow;               // ...the model and row it stands in (-1 none)
    int trapped;                // the app's draw trapped in this frame
    int draw_row;               // the model row the canvas being drawn stands in (draw_row()); -1 none
    owed_t *q;                  // the actions owed, [qat, qn)
    int qn, qat, qcap;
    own_t *own;                 // the pictures the app put
    int nown, cown;
    uint8_t *file;              // the store file the picture body asked for, `fcap` bytes, held for one step
    uint32_t fcap, fhint;       // ...and the room the last one needed
    void *call;                 // the frame row's handle on the call while the body steps (a store read's run)
    int budgeted;               // the body's budget is set (from the first canvas a frame draws on)
    uit_buf_t qtext;
} app_t;

// Made by a compiled run's first row through the engine's allocator (PSRAM on
// a board) and freed as the run ends, so an image costs no internal SRAM for it.
static app_t *s_app;

// A node as the app holds it: its number in the page, and the build's above it.
static int32_t handle(const app_t *a, int node) {
    return (int32_t)a->gen << 16 | node;
}

// A canvas's draw: its rect kept for the pointer, and the app's draw called.
static void drawn(void *ud, int node, int model, int row, int x, int y, int w, int h) {
    app_t *a = ud;
    for (int i = 0; i < a->nptr; i++) {
        if (a->ptr[i].node == node) {
            a->ptr[i].r[0] = x, a->ptr[i].r[1] = y, a->ptr[i].r[2] = w, a->ptr[i].r[3] = h;
            a->ptr[i].frame = a->frames;
        }
    }
    a->draw_row = model >= 0 ? row : -1;
    int ran = uit_run(a->e, UIT_RUN_DRAW, node);     // its reads are a draw's: R01 off its reads=
    if (moycore_ui_draw_call != NULL && !a->trapped && moycore_ui_draw_call(handle(a, node), x, y, w, h) < 0) {
        a->trapped = 1;
    }
    uit_run(a->e, ran, -1);
    a->draw_row = -1;
}

static void pic_src(void *ud, const char *pic, size_t n, int w, int h, int lend, uit_pic_src_t *out);

static void app_drop(app_t *a) {
    if (a->e != NULL) {
        uit_free(a->e);
    }
    for (int i = 0; i < a->nown; i++) {
        UIT_FREE(a->own[i].key);
    }
    UIT_FREE(a->own);
    UIT_FREE(a->file);
    uit_buf_free(&a->when);
    uit_buf_free(&a->tmp);
    uit_buf_free(&a->qtext);
    UIT_FREE(a->when_at);
    UIT_FREE(a->q);
    memset(a, 0, sizeof *a);
}

void moy_uitree_wasm_end(void) {
    if (s_app != NULL) {
        app_drop(s_app);
        UIT_FREE(s_app);
        s_app = NULL;
    }
}

// The run's app: made by the run's first row, dropped when another run opens.
static app_t *app(void) {
    uit_use(NULL);              // a run's app is MOY_LIFE_KEPT's
    if (s_app == NULL) {
        s_app = UIT_MALLOC(sizeof *s_app);
        if (s_app == NULL) {
            return NULL;
        }
        memset(s_app, 0, sizeof *s_app);
    }
    app_t *a = s_app;
    uint32_t tick = 0, serial = 0;
    if (moycore_ui_snap != NULL) {
        (void)moycore_ui_snap(&tick, &serial);
    }
    if (a->live && a->serial != serial) {
        app_drop(a);
    }
    if (!a->live) {
        a->e = uit_new(0);
        if (a->e == NULL) {
            return NULL;
        }
        uit_set_app(a->e, 1);
        a->live = 1;
        a->serial = serial;
        a->handler = -1;
        a->hook_open = -1;
        a->page = -1;
        a->refocus_due = -1;
        a->held = -1;
        a->draw_row = -1;
        uit_on_draw(a->e, drawn, a);
        uit_pics_on(a->e, pic_src, a, 0);
    }
    return a;
}

// -- refusals ------------------------------------------------------------------

static const char *code_of(const app_t *a, int r) {
    switch (r) {
    case UIT_E_CHECK: {
        const char *c = uit_error_code(a->e);
        return c != NULL && c[0] ? c : "E00";
    }
    case UIT_E_NAME: return "NAME";
    case UIT_E_LANG: return "LANG";
    case UIT_E_KIND: return "KIND";
    case UIT_E_NOMEM: return "NOMEM";
    case UIT_E_BLOB: return "BLOB";
    default: return "ARG";
    }
}

// A refusal of row `row`: latched, logged once, answered.
static int refuse(app_t *a, int r, const char *row, const char *where, const char *msg) {
    if (a->err == 0) {
        a->err = r;
        snprintf(a->errline, sizeof a->errline, "%s uitree_%s(%s): %s", code_of(a, r), row, where,
                 msg != NULL && msg[0] ? msg : uit_error(a->e));
        LOG(LOG_ERR, a->errline, strlen(a->errline));
    }
    return r;
}

static int check(app_t *a, int r, const char *row, const char *where) {
    return r < 0 ? refuse(a, r, row, where, NULL) : r;
}

// The row's app, or below 0: none could be made, or the run's refusal again.
#define APP(a)                                  \
    app_t *a = app();                           \
    if (a == NULL) {                            \
        return UIT_E_NOMEM;                     \
    }                                           \
    if (a->err != 0) {                          \
        return a->err;                          \
    }

// The node of the page being built that handle `h` names; a refusal of row `row` where it is of
// another build, or its build ended (M01).
static int node_of(app_t *a, int32_t h, const char *row) {
    if (h >= 0 && a->building && h >> 16 == a->gen) {
        return (int)(h & 0xFFFF);
    }
    return refuse(a, uit_check_fail(a->e, "M01", "node %d is not of the page being built; fix: use the "
                                    "node uitree_node answered in this build", (int)h), row, "", NULL);
}

// Node `n`'s key path from the page ("page/group#0/info#0") into buf.
static void key_path(const app_t *a, int n, char *buf, size_t cap) {
    int chain[16], k = 0;
    while (n >= 0 && n < a->e->nnodes && k < 16) {
        chain[k++] = n;
        uint16_t p = a->e->nodes[n].parent;
        n = p == UIT_NONE ? -1 : (int)p;
    }
    size_t at = 0;
    buf[0] = 0;
    while (k-- > 0 && at + 1 < cap) {
        int w = snprintf(buf + at, cap - at, "%s%s", at ? "/" : "", uit_str(a->e, a->e->nodes[chain[k]].key));
        at += w > 0 ? (size_t)w : 0;
    }
}

// -- texts across the line --------------------------------------------------------

// The call's texts: each put NUL-terminated into the scratch (its offset),
// read back as pointers once every one is in (a put may move the scratch).
static int put(app_t *a, const uint8_t *p, uint32_t n) {
    return uit_buf_put(&a->tmp, (const char *)p, n);
}

static const char *at(const app_t *a, int off) {
    return off < 0 ? NULL : a->tmp.p + off;
}

#define TEXTS_BEGIN(a) ((a)->tmp.n = 0)

// -- the trace ------------------------------------------------------------------

static void trace(app_t *a, const char *kind, const char *name, const char *fmt, ...) {
    char line[600];
    uint32_t ms = a->frames * 1000u / 30u;
    int n = snprintf(line, sizeof line, "[trace] %02u:%02u:%02u.%03u  %-6s  %-8s ", (unsigned)(ms / 3600000u),
                     (unsigned)(ms / 60000u % 60u), (unsigned)(ms / 1000u % 60u), (unsigned)(ms % 1000u),
                     kind, name);
    if (n < 0 || n >= (int)sizeof line) {
        return;
    }
    va_list ap;
    va_start(ap, fmt);
    int m = vsnprintf(line + n, sizeof line - (size_t)n, fmt, ap);
    va_end(ap);
    n += m < 0 ? 0 : m;
    if (n >= (int)sizeof line) {
        n = (int)sizeof line - 1;
    }
    LOG(LOG_INFO, line, (size_t)n);
}

// A write's trace: the slot's value before (`was`), the value now, and the
// handler it was made in. Nothing is traced before the first frame (the
// values the app starts with) nor where the value did not move.
static void traced_write(app_t *a, int slot, const char *was) {
    if (!a->opened) {
        return;
    }
    uit_buf_t now = {0};
    uit_slot_repr(a->e, &now, slot);
    if (now.p != NULL && strcmp(now.p, was) != 0) {
        const char *in = a->handler >= 0 ? uit_str(a->e, a->e->acts[a->handler].name) : "the app";
        trace(a, "state", uit_str(a->e, a->e->slots[slot].name), "%s -> %s   (in %s)", was, now.p, in);
    }
    uit_buf_free(&now);
}

static int slot_ok(const app_t *a, int slot) {
    return slot >= 0 && slot < a->e->nslots;
}

// The value a write moves, as the trace spells it, into `b` (a model's is its row count).
static void was_of(app_t *a, int slot, uit_buf_t *b) {
    b->n = 0;
    uit_slot_repr(a->e, b, slot);
    if (b->p == NULL) {
        uit_buf_puts(b, "");
    }
}

// -- declare -------------------------------------------------------------------

int32_t moy_uitree_wasm_state(void *x, const uint8_t *name, uint32_t name_n, int32_t type,
                              const uint8_t *values, uint32_t values_n) {
    (void)x;
    APP(a);
    TEXTS_BEGIN(a);
    int n = put(a, name, name_n), v = values_n ? put(a, values, values_n) : -1;
    return check(a, uit_state(a->e, at(a, n), (int)type, at(a, v), values_n), "state", at(a, n));
}

int32_t moy_uitree_wasm_model(void *x, int32_t slot, const uint8_t *names, uint32_t names_n,
                              const uint8_t *types, uint32_t types_n, int32_t key) {
    (void)x;
    APP(a);
    char where[24];
    snprintf(where, sizeof where, "slot %d", (int)slot);
    return check(a, uit_model(a->e, (int)slot, (const char *)names, names_n, types, (int)types_n, (int)key),
                 "model", where);
}

int32_t moy_uitree_wasm_field_enum(void *x, int32_t slot, int32_t f, const uint8_t *values, uint32_t values_n) {
    (void)x;
    APP(a);
    char where[32];
    snprintf(where, sizeof where, "slot %d, field %d", (int)slot, (int)f);
    return check(a, uit_field_enum(a->e, (int)slot, (int)f, (const char *)values, values_n), "field_enum", where);
}

int32_t moy_uitree_wasm_row_of(void *x, int32_t slot, int32_t model) {
    (void)x;
    APP(a);
    char where[32];
    snprintf(where, sizeof where, "slot %d, model %d", (int)slot, (int)model);
    return check(a, uit_row_of(a->e, (int)slot, (int)model), "row_of", where);
}

int32_t moy_uitree_wasm_labels(void *x, const uint8_t *name, uint32_t name_n, const uint8_t *keys,
                               uint32_t keys_n, const uint8_t *words, uint32_t words_n) {
    (void)x;
    APP(a);
    TEXTS_BEGIN(a);
    int n = put(a, name, name_n);
    return check(a, uit_labels(a->e, at(a, n), (const char *)keys, keys_n, (const char *)words, words_n),
                 "labels", at(a, n));
}

int32_t moy_uitree_wasm_action(void *x, const uint8_t *name, uint32_t name_n, const uint8_t *label,
                               uint32_t label_n, const uint8_t *hint, uint32_t hint_n,
                               const uint8_t *when, uint32_t when_n, int32_t off, int32_t flags,
                               const uint8_t *letters, uint32_t letters_n, const uint8_t *icon,
                               uint32_t icon_n) {
    (void)x;
    APP(a);
    TEXTS_BEGIN(a);
    // no hint: its label, as every front's action (uit_action)
    int n = put(a, name, name_n), l = put(a, label, label_n), h = hint_n ? put(a, hint, hint_n) : -1;
    int w = when_n ? put(a, when, when_n) : -1, k = put(a, letters, letters_n), i = put(a, icon, icon_n);
    int r = uit_action(a->e, at(a, n), at(a, l), at(a, h), at(a, w), (int)off, (int)flags, at(a, k), at(a, i));
    if (r < 0) {
        return refuse(a, r, "action", at(a, n), NULL);
    }
    if (r >= a->cwhen) {
        int c = a->cwhen ? a->cwhen * 2 : 8;
        while (c <= r) {
            c *= 2;
        }
        uint32_t *g = UIT_REALLOC(a->when_at, (size_t)c * sizeof *g);
        if (g == NULL) {
            return refuse(a, UIT_E_NOMEM, "action", at(a, n), "no memory for the action's when=");
        }
        a->when_at = g;
        a->cwhen = c;
    }
    int off_w = uit_buf_put(&a->when, w >= 0 ? at(a, w) : "", w >= 0 ? when_n : 0);
    if (off_w < 0) {
        return refuse(a, UIT_E_NOMEM, "action", at(a, n), "no memory for the action's when=");
    }
    a->when_at[r] = (uint32_t)off_w;
    if (r >= a->nwhen) {
        a->nwhen = r + 1;
    }
    return r;
}

int32_t moy_uitree_wasm_action_row(void *x, int32_t act, int32_t slot) {
    (void)x;
    APP(a);
    char where[32];
    snprintf(where, sizeof where, "action %d, slot %d", (int)act, (int)slot);
    return check(a, uit_action_row(a->e, (int)act, (int)slot), "action_row", where);
}

int32_t moy_uitree_wasm_action_chars(void *x, int32_t act, const uint8_t *chars, uint32_t chars_n) {
    (void)x;
    APP(a);
    char where[24];
    snprintf(where, sizeof where, "action %d", (int)act);
    TEXTS_BEGIN(a);
    int c = put(a, chars, chars_n);
    return check(a, uit_action_chars(a->e, (int)act, at(a, c)), "action_chars", where);
}

// -- build ---------------------------------------------------------------------

int32_t moy_uitree_wasm_build(void *x, const uint8_t *page, uint32_t page_n) {
    (void)x;
    APP(a);
    TEXTS_BEGIN(a);
    int p = put(a, page, page_n);
    if (p < 0) {
        return refuse(a, UIT_E_NOMEM, "build", "", "no memory for the page's id");
    }
    int depth = 0;
    for (const char *d = at(a, p); *d >= '0' && *d <= '9'; d++) {
        depth = depth * 10 + (*d - '0');
    }
    if (a->opened && depth > a->depth && depth <= DEPTH) {
        char *f = a->refocus[depth - 2 < 0 ? 0 : depth - 2];
        if (uit_focused(a->e, f, sizeof a->refocus[0]) < 0) {
            f[0] = 0;
        }
        trace(a, "page", "push", "page %d%s%s%s", depth, f[0] ? ", opened from '" : "", f, f[0] ? "'" : "");
        a->shown_due = 1;
    } else if (a->opened && depth < a->depth && depth >= 1) {
        const char *f = a->refocus[depth - 1];
        trace(a, "page", "back", "page %d%s%s%s", depth, f[0] ? ", focus back to '" : "", f, f[0] ? "'" : "");
        a->refocus_due = depth - 1;
        a->shown_due = 1;
    }
    a->depth = depth;
    uit_build_begin(a->e, at(a, p));
    a->built_from = uit_run(a->e, UIT_RUN_BUILD, -1);
    a->gen = a->gen % 0x7FFF + 1;
    a->building = 1;
    a->page = -1;
    a->title[0] = 0;
    a->nptr = a->nkeyed = 0;
    a->held = -1;
    return 0;
}

int32_t moy_uitree_wasm_node(void *x, int32_t kind, const uint8_t *key, uint32_t key_n, int32_t parent) {
    (void)x;
    APP(a);
    if (parent >= 0 && (parent = node_of(a, parent, "node")) < 0) {
        return parent;
    }
    TEXTS_BEGIN(a);
    int k = put(a, key, key_n);
    int r = uit_node(a->e, (int)kind, at(a, k), (int)parent);
    if (r < 0) {
        char where[160];
        key_path(a, (int)parent, where, sizeof where);
        size_t w = strlen(where);
        snprintf(where + w, sizeof where - w, "%s%s", w ? "/" : "", at(a, k));
        return refuse(a, r, "node", where, NULL);
    }
    if (kind == UIT_PAGE) {
        a->page = r;
    }
    return handle(a, r);
}

int32_t moy_uitree_wasm_prop(void *x, int32_t node, const uint8_t *name, uint32_t name_n,
                             const uint8_t *src, uint32_t src_n) {
    (void)x;
    APP(a);
    if ((node = node_of(a, node, "prop")) < 0) {
        return node;
    }
    TEXTS_BEGIN(a);
    int n = put(a, name, name_n), s = put(a, src, src_n);
    int r = uit_prop(a->e, (int)node, at(a, n), at(a, s), NULL);
    if (r >= 0 && a->e->nodes[node].kind == UIT_CANVAS && strcmp(at(a, n), "keys") == 0) {
        if (a->nkeyed == CANVASES) {
            char where[200];
            key_path(a, (int)node, where, sizeof where);
            return refuse(a, UIT_E_NOMEM, "prop", where, "keys=: a page holds 8 canvases with keys at most");
        }
        a->keyed[a->nkeyed++] = (int)node;
    }
    if (r >= 0 && node == a->page && strcmp(at(a, n), "title") == 0) {
        snprintf(a->title, sizeof a->title, "%s", at(a, s));
    }
    if (r >= 0 && a->e->nodes[node].kind == UIT_CANVAS && strcmp(at(a, n), "pointer") == 0 && a->nptr < CANVASES) {
        for (int k = 0; k < a->e->nacts; k++) {
            if (strcmp(uit_str(a->e, a->e->acts[k].name), at(a, s)) == 0) {
                a->ptr[a->nptr].node = (int)node;
                a->ptr[a->nptr].act = k;
                a->ptr[a->nptr].frame = 0;
                snprintf(a->ptr[a->nptr++].key, sizeof a->ptr[0].key, "%s", uit_str(a->e, a->e->nodes[node].key));
            }
        }
    }
    if (r < 0) {
        char where[200];
        key_path(a, (int)node, where, sizeof where);
        size_t w = strlen(where);
        snprintf(where + w, sizeof where - w, " %s=", at(a, n));
        return refuse(a, r, "prop", where, NULL);
    }
    return r;
}

int32_t moy_uitree_wasm_node_action(void *x, int32_t node, int32_t act) {
    (void)x;
    APP(a);
    if ((node = node_of(a, node, "node_action")) < 0) {
        return node;
    }
    int r = uit_node_action(a->e, (int)node, (int)act);
    if (r < 0) {
        char where[160];
        key_path(a, (int)node, where, sizeof where);
        size_t w = strlen(where);
        snprintf(where + w, sizeof where - w, " action %d", (int)act);
        return refuse(a, r, "node_action", where, "no such node or action");
    }
    return r;
}

static owed_t *owe(app_t *a, int act, int m, int row, const int32_t *pev, const char *src, int placed);

int32_t moy_uitree_wasm_build_end(void *x) {
    (void)x;
    APP(a);
    a->building = 0;
    uit_run(a->e, a->built_from, -1);
    int r = check(a, uit_build_end(a->e), "build_end", "");
    if (r >= 0 && a->refocus_due >= 0) {
        if (a->refocus[a->refocus_due][0]) {
            uit_want_focus(a->e, a->refocus[a->refocus_due]);
        }
        a->refocus_due = -1;
    }
    int shown = r >= 0 && a->shown_due ? uit_page_shown(a->e) : -1;
    a->shown_due = 0;
    if (shown >= 0) {
        owe(a, shown, -1, -1, NULL, "the page shown", 1);     // run before the frame that draws it
    }
    return r;
}

// -- visit and frame --------------------------------------------------------------

int32_t moy_uitree_wasm_open(void *x) {
    (void)x;
    APP(a);
    uit_open(a->e);
    a->opened = 1;
    a->hook_open = -1;
    for (int k = 0; k < a->e->nacts; k++) {
        if ((a->e->acts[k].flags & UIT_A_HOOK) && strcmp(uit_str(a->e, a->e->acts[k].name), "opened") == 0) {
            a->hook_open = k;
        }
    }
    return 0;
}

int32_t moy_uitree_wasm_focus(void *x, const uint8_t *key, uint32_t key_n) {
    (void)x;
    APP(a);
    TEXTS_BEGIN(a);
    int k = key_n ? put(a, key, key_n) : -1;
    uit_want_focus(a->e, at(a, k));
    return 0;
}

// An action owed to the app from `src`; a non-placed one names the page it
// is on, as the layers' queue does (" on 'TITLE'", not for a dialog's).
static owed_t *owe(app_t *a, int act, int m, int row, const int32_t *pev, const char *src, int placed) {
    if (a->qn >= a->qcap) {
        int c = a->qcap ? a->qcap * 2 : 8;
        owed_t *q = UIT_REALLOC(a->q, (size_t)c * sizeof *q);
        if (q == NULL) {
            return NULL;
        }
        a->q = q;
        a->qcap = c;
    }
    int off = (int)a->qtext.n;
    int w = placed || strstr(src, " dialog ") != NULL || strncmp(src, "the ", 4) == 0
                ? uit_buf_puts(&a->qtext, src) : uit_buf_printf(&a->qtext, "%s on '%s'", src, a->title);
    if (w < 0 || uit_buf_put(&a->qtext, "", 0) < 0) {
        return NULL;
    }
    owed_t *o = &a->q[a->qn++];
    o->act = act;
    o->ev[0] = m;
    o->ev[1] = row;
    o->ev[2] = pev ? pev[0] : 0;
    o->ev[3] = pev ? pev[1] : 0;
    o->ev[4] = pev ? pev[2] : 0;
    o->src = (uint32_t)off;
    o->arg = -1;
    return o;
}

// What owed action `o` hands its handler: `n` bytes of `p`.
static void owe_arg(app_t *a, owed_t *o, const char *p, size_t n) {
    int off = (int)a->qtext.n;
    if (o != NULL && uit_buf_put(&a->qtext, p, n) >= 0 && uit_buf_put(&a->qtext, "", 1) >= 0) {
        o->arg = off;
    }
}

static int with_flag(const app_t *a, int flag) {
    for (int k = 0; k < a->e->nacts; k++) {
        if (a->e->acts[k].flags & flag) {
            return k;
        }
    }
    return -1;
}

static void pointed(app_t *a, int i, int kind, int32_t x, int32_t y) {
    static const char *const what[] = {"", "down", "drag", "up"};
    char src[80];
    int32_t pev[3] = {kind, x - a->hr[0], y - a->hr[1]};
    snprintf(src, sizeof src, "pointer %s on canvas '%s'", what[kind], a->ptr[i].key);
    owe(a, a->ptr[i].act, a->hm, a->hrow, pev, src, 1);
}

// Where canvas `i` was drawn under (tx, ty) by the last frame, into a->hr, and the list row it
// stands in (a rows list's body, a table's rows) into a->hm and a->hrow: whether it was.
static int ptr_at(app_t *a, int i, int32_t tx, int32_t ty) {
    const uit_t *e = a->e;
    int m = -1, lst = -1;
    for (int p = e->nodes[a->ptr[i].node].parent; p >= 0 && p != (int)UIT_NONE; p = e->nodes[p].parent) {
        if (e->nodes[p].kind == UIT_ROWS || e->nodes[p].kind == UIT_TABLE) {
            lst = p, m = e->nodes[p].slot;
            break;
        }
    }
    a->hm = a->hrow = -1;
    if (m < 0) {
        const int32_t *r = a->ptr[i].r;
        if (a->ptr[i].frame != a->frames || tx < r[0] || tx >= r[0] + r[2] || ty < r[1] || ty >= r[1] + r[3]) {
            return 0;
        }
        memcpy(a->hr, r, sizeof a->hr);
        return 1;
    }
    int32_t v[4], c[4];
    if (uit_rect(e, uit_str(e, e->nodes[lst].key), v) &&
        (tx < v[0] || tx >= v[0] + v[2] || ty < v[1] || ty >= v[1] + v[3])) {
        return 0;               // a row the list's view cuts takes no press past it
    }
    char id[UIT_ID_MAX + 1];
    for (int r = 0; r < e->slots[m].nrows; r++) {
        snprintf(id, sizeof id, "%s/%s", uit_cell(e, m, r, e->slots[m].key), a->ptr[i].key);
        if (uit_rect(e, id, c) && tx >= c[0] && tx < c[0] + c[2] && ty >= c[1] && ty < c[1] + c[3]) {
            memcpy(a->hr, c, sizeof a->hr);
            a->hm = m, a->hrow = r;
            return 1;
        }
    }
    return 0;
}

// Whether node `k` stands in a popover or a dialog.
static int in_modal(const uit_t *e, int k) {
    for (int p = e->nodes[k].parent; p >= 0 && p != (int)UIT_NONE; p = e->nodes[p].parent) {
        if (e->nodes[p].kind == UIT_POPOVER || e->nodes[p].kind == UIT_DIALOG) {
            return 1;
        }
    }
    return 0;
}

// The pointer before the keys: a canvas with pointer= is handed down, drag
// and up in its own coordinates, at the rect the last frame drew it at; the
// press that starts on it holds it until release; while a popover or a dialog
// is up, only a canvas in it takes a press.
static void pointers(app_t *a, const int32_t *snap) {
    int st = snap[MOYCORE_UI_SNAP_PTR];
    int32_t tx = snap[MOYCORE_UI_SNAP_X], ty = snap[MOYCORE_UI_SNAP_Y];
    if (a->held >= 0) {
        int i = a->held;
        if (st && (st & 2)) {
            if (tx != a->hx || ty != a->hy) {
                a->hx = tx, a->hy = ty;
                pointed(a, i, 2, tx, ty);
            }
            return;
        }
        a->held = -1;
        pointed(a, i, 3, st ? tx : a->hx, st ? ty : a->hy);
        return;
    }
    if (!(st & 4)) {
        return;
    }
    int up = uit_dialog(a->e) >= 0 || uit_back_popover(a->e, NULL, 0) != -2;
    for (int i = 0; i < a->nptr; i++) {
        if (up && !in_modal(a->e, a->ptr[i].node)) {
            continue;
        }
        if (ptr_at(a, i, tx, ty)) {
            pointed(a, i, 1, tx, ty);
            if (st & 2) {
                a->held = i, a->hx = tx, a->hy = ty;
            } else {
                pointed(a, i, 3, tx, ty);
            }
            return;
        }
    }
}

// The keys before the page: a typed key an action's chars= holds or a letter
// it declares, where the engine gives it to that action (not into a focused
// field), the key handed to it; and the confirm role's key (A, Enter) where
// nothing is focused and no dialog shows.
static void keys(app_t *a, const int32_t *snap) {
    char src[16];
    int k = snap[MOYCORE_UI_SNAP_KEY], act;
    if (k > 0 && k < 0x80 && (act = uit_letter(a->e, k)) >= 0) {
        char ch = (char)k;
        snprintf(src, sizeof src, k >= ' ' && k < 0x7f ? "key '%c'" : "key '\\x%02x'", k);     // as Python's repr
        owe_arg(a, owe(a, act, -1, -1, NULL, src, 1), &ch, 1);
    }
    act = with_flag(a, UIT_A_ROLE_CONFIRM);
    if (act >= 0 && (((snap[MOYCORE_UI_SNAP_BTNP] >> 4) & 1) || k == 13) && uit_unfocused(a->e) &&
        uit_dialog(a->e) < 0) {
        owe(a, act, -1, -1, NULL, "role confirm", 1);
    }
}

// The tick's keys to the focused canvas's keys= first: the module's `_uitree_keys(node)`, its row
// what uitree_draw_row answers inside it. Where it answers non-zero it took them: the frame and
// the page's letters see none (uit_run_keys_taken), as the Lua layer's canvas_keys. 1 taken, 0
// not, -1 it trapped.
static int canvas_keys(app_t *a) {
    const uit_id_t *F = &a->e->focused;
    if (!a->nkeyed || moycore_ui_keys_call == NULL || !a->e->has_focused || F->gen != a->e->gen) {
        return 0;
    }
    int on = 0;
    for (int i = 0; i < a->nkeyed && !on; i++) {
        on = a->keyed[i] == F->node;
    }
    if (!on) {
        return 0;
    }
    a->draw_row = F->row;
    int ran = uit_run(a->e, UIT_RUN_HANDLER, -1);    // a canvas's keys handle the keys: its writes are a handler's
    int took = moycore_ui_keys_call(handle(a, F->node));
    uit_run(a->e, ran, -1);
    a->draw_row = -1;
    if (took > 0) {
        uit_run_keys_taken();
    }
    return took;
}

// The host's back (the bar's chevron, Esc, B), which the frame before offered
// (UIT_F_BACK): a shown dialog's first button, a shown popover's close=, the
// page under this one, else the app's back role.
static void back(app_t *a) {
    char key[64], src[96];
    int act;
    if (uit_dialog(a->e) >= 0) {
        if ((act = uit_back_dialog(a->e, key, sizeof key)) >= 0) {
            snprintf(src, sizeof src, "back on dialog '%s'", key);
            owe(a, act, -1, -1, NULL, src, 0);
        }
        return;
    }
    if ((act = uit_back_popover(a->e, key, sizeof key)) != -2) {
        if (act >= 0) {
            snprintf(src, sizeof src, "back on popover '%s'", key);
            owe(a, act, -1, -1, NULL, src, 0);
        }
        return;
    }
    if (a->depth > 1) {
        owe(a, -1, -1, -1, NULL, "the bar's back", 1);
    } else if ((act = with_flag(a, UIT_A_ROLE_BACK)) >= 0 && uit_can(a->e, act, -1)) {
        owe(a, act, -1, -1, NULL, "role back", 0);
    }
}

int32_t moy_uitree_wasm_frame(void *x, int32_t flags) {
    APP(a);
    if (flags != 0) {
        return refuse(a, UIT_E_ARG, "frame", "flags", "flags is 0: no frame flag is defined yet");
    }
    if (a->page < 0) {
        return refuse(a, UIT_E_ARG, "frame", "", "no page is built: uitree_build, the nodes, uitree_build_end, "
                      "then uitree_open, before the first frame");
    }
    void *target = moycore_ui_target != NULL ? moycore_ui_target() : NULL;
    uint32_t tick, serial;
    const int32_t *snap = moycore_ui_snap != NULL ? moycore_ui_snap(&tick, &serial) : NULL;
    if (a->qat >= a->qn) {
        a->qn = a->qat = 0;
        a->qtext.n = 0;
    }
    if (snap != NULL) {
        pointers(a, snap);
        int took = canvas_keys(a);
        if (took < 0) {
            return refuse(a, UIT_E_ARG, "frame", "", "the app's _uitree_keys trapped");
        }
        if (!took) {
            keys(a, snap);
        }
    }
    if (target != NULL && uit_run_backed()) {
        back(a);
    }
    a->handler = -1;
    uit_run(a->e, UIT_RUN_NONE, -1);
    a->frames++;
    a->trapped = 0;
    if (target != NULL && !a->budgeted) {       // two glasses of RGB565, as every front's
        const moy_canvas *c = target;
        uit_pics_budget(a->e, (uint32_t)c->w * (uint32_t)c->h * 4u);
        a->budgeted = 1;
    }
    if (uit_pics_owed(a->e)) {                  // one owed picture a frame, before it paints
        a->call = x;
        (void)uit_pics_step(a->e);
        a->call = NULL;
        UIT_FREE(a->file);                      // the body copied what it keeps
        a->file = NULL, a->fcap = 0;
    }
    int depth = a->depth < 1 ? 1 : a->depth > 255 ? 255 : a->depth;
    int r = uit_run_frame(a->e, target, UIT_F_BAND | UIT_F_TRACE | UIT_F_BACK | depth << UIT_F_PAGES_SHIFT);
    if (r < 0) {
        return refuse(a, r, "frame", "", "no compiled run is open");
    }
    if (a->trapped) {
        return refuse(a, UIT_E_ARG, "frame", "", "the app's _uitree_draw trapped");
    }
    char line[600];
    while (uit_trace_next(a->e, line, sizeof line) >= 0) {
        char *name = strchr(line, '\x01');
        char *text = name != NULL ? strchr(name + 1, '\x01') : NULL;
        if (text == NULL) {
            continue;
        }
        *name++ = 0;
        *text++ = 0;
        trace(a, line, name, "%s", text);
    }
    // the engine's events after the keys and the bar, each an action placed on the page
    char src[200];
    int32_t w[3];
    int k;
    while ((k = uit_next(a->e, w, src, sizeof src)) != UIT_EV_NONE) {
        if (k == UIT_EV_ACTION) {
            char *cut = strchr(src, '\x02'), *arg = NULL;
            if (cut != NULL) {
                *cut = 0;
                arg = strpbrk(cut + 1, "\x03\x04");     // the node's arg=, a text or an int's digits
            }
            owed_t *o = owe(a, w[0], w[1], w[2], NULL, src, 1);
            if (arg != NULL) {
                owe_arg(a, o, arg + 1, strlen(arg + 1));
            }
        }                           // a control's write: the slot holds it
    }
    return r;
}

int32_t moy_uitree_wasm_next(void *x, uint8_t *ev, uint32_t ev_cap) {
    (void)x;
    APP(a);
    if (ev_cap < 8u) {
        return refuse(a, UIT_E_ARG, "next", "ev", "ev holds two words (8 bytes): the model slot and the row");
    }
    a->handler = -1;
    a->arg = -1;
    uit_run(a->e, UIT_RUN_HANDLER, -1);     // the app's code runs till it asks again
    if (a->hook_open >= 0) {
        a->handler = a->hook_open;
        a->hook_open = -1;
        trace(a, "action", "opened", "from the engine (open)");
        memset(ev, 0xFF, 8);        // -1, -1: no model, no row
        return a->handler;
    }
    while (a->qat < a->qn) {
        const owed_t *o = &a->q[a->qat++];
        const char *src = a->qtext.p + o->src;
        if (o->act < 0) {
            memset(ev, 0xFF, 8);
            return BACK_EV;         // the app pops its page (a build of the page under it), its cursor written
        }
        const char *name = uit_str(a->e, a->e->acts[o->act].name);
        if (!uit_can(a->e, o->act, o->ev[1])) {
            const char *cond = o->act < a->nwhen ? a->when.p + a->when_at[o->act] : "";
            int16_t row = a->e->acts[o->act].row;
            if (cond[0]) {
                trace(a, "skip", name, "from %s (when %s is false)", src, cond);
            } else if (row >= 0) {
                trace(a, "skip", name, "from %s (%s holds no row)", src, uit_str(a->e, a->e->slots[row].name));
            }
            continue;
        }
        trace(a, "action", name, "from %s", src);
        a->handler = o->act;
        a->arg = o->arg;
        memcpy(ev, o->ev, ev_cap < sizeof o->ev ? 8u : sizeof o->ev);   // the app's buffer need not be aligned
        return o->act;
    }
    uit_run(a->e, UIT_RUN_NONE, -1);
    return -1;
}

// -- state -----------------------------------------------------------------------

#define SLOT(a, slot, row)                                                      \
    if (!slot_ok(a, slot)) {                                                    \
        char where_[24];                                                        \
        snprintf(where_, sizeof where_, "slot %d", (int)(slot));                \
        return refuse(a, UIT_E_ARG, row, where_, "no such slot");               \
    }

// A write the run rules refuse (uit_write: in a build, a draw or outside a handler, to a derive)
#define WRITABLE(a, slot, row)                                                  \
    if (uit_write(a->e, (int)(slot)) < 0) {                                     \
        return refuse(a, UIT_E_CHECK, row, uit_str(a->e, a->e->slots[slot].name), NULL); \
    }

int32_t moy_uitree_wasm_set_int(void *x, int32_t slot, int32_t v) {
    (void)x;
    APP(a);
    SLOT(a, slot, "set_int");
    WRITABLE(a, slot, "set_int");
    uit_buf_t was = {0};
    was_of(a, (int)slot, &was);
    int r = uit_set_int(a->e, (int)slot, v);
    if (r >= 0) {
        traced_write(a, (int)slot, was.p);
    }
    uit_buf_free(&was);
    return check(a, r, "set_int", uit_str(a->e, a->e->slots[slot].name));
}

int32_t moy_uitree_wasm_set_text(void *x, int32_t slot, const uint8_t *s, uint32_t s_n) {
    (void)x;
    APP(a);
    SLOT(a, slot, "set_text");
    WRITABLE(a, slot, "set_text");
    uit_buf_t was = {0};
    was_of(a, (int)slot, &was);
    int r;
    if (a->e->slots[slot].type == UIT_NUM) {        // a number crosses as its digits
        TEXTS_BEGIN(a);
        int t = put(a, s, s_n);
        char *end = NULL;
        double v = t >= 0 ? strtod(at(a, t), &end) : 0.0;
        if (t < 0 || end == at(a, t) || *end != 0) {
            uit_buf_free(&was);
            return refuse(a, UIT_E_ARG, "set_text", uit_str(a->e, a->e->slots[slot].name),
                          "a number state takes a number's digits (\"2.5\", \"-3\", \"1e3\")");
        }
        r = uit_set_num(a->e, (int)slot, v);
    } else {
        r = uit_set_text(a->e, (int)slot, (const char *)s, s_n);
    }
    if (r >= 0) {
        traced_write(a, (int)slot, was.p);
    }
    uit_buf_free(&was);
    return check(a, r, "set_text", uit_str(a->e, a->e->slots[slot].name));
}

int32_t moy_uitree_wasm_set_absent(void *x, int32_t slot) {
    (void)x;
    APP(a);
    SLOT(a, slot, "set_absent");
    WRITABLE(a, slot, "set_absent");
    return check(a, uit_set_absent(a->e, (int)slot), "set_absent", uit_str(a->e, a->e->slots[slot].name));
}

// A cell as the trace shows a value of field type `t`: a text quoted, a bool
// True or False, a number as it is.
static void show_cell(uit_buf_t *b, int t, const char *v) {
    if (t == UIT_BOOL) {
        uit_buf_printf(b, "%s", v[0] == '1' ? "True" : "False");
    } else if (t == UIT_INT || t == UIT_NUM) {
        uit_buf_printf(b, "%s", v);
    } else {
        uit_buf_printf(b, "\"%s\"", v);
    }
}

// A model's rows before a write: its cells and their offsets, copied.
typedef struct {
    int n, nf, key;
    char *cells;
    uint32_t *at;
} rows_t;

static const char *cell_of(const rows_t *r, int row, int f) {
    return r->cells + r->at[row * r->nf + f];
}

static int row_keyed(const rows_t *r, const char *key) {
    for (int i = 0; i < r->n; i++) {
        if (strcmp(cell_of(r, i, r->key), key) == 0) {
            return i;
        }
    }
    return -1;
}

// What a write of `now` over `was` did, as the layers trace a model's set: up
// to two changed rows by field where only fields changed, else the counts
// "[N rows] +added -gone ~changed moved M". 0 where nothing moved.
static int model_detail(const uit_t *e, const uit_slot_t *S, const rows_t *was, const rows_t *now, uit_buf_t *b) {
    int add = 0, gone = 0, chg = 0, moved = 0, nch = 0;
    uit_buf_t ch = {0};
    for (int i = 0; i < now->n; i++) {
        int j = row_keyed(was, cell_of(now, i, now->key));
        if (j < 0) {
            add++;
            continue;
        }
        int first = 1;
        for (int f = 0; f < now->nf; f++) {
            const char *o = cell_of(was, j, f), *v = cell_of(now, i, f);
            if (strcmp(o, v) == 0) {
                continue;
            }
            if (first) {
                chg++;
                if (nch++) {
                    uit_buf_printf(&ch, "%s", "; ");
                }
                show_cell(&ch, S->mf->ftype[now->key], cell_of(now, i, now->key));
                uit_buf_printf(&ch, "%s", ": ");
                first = 0;
            } else {
                uit_buf_printf(&ch, "%s", ", ");
            }
            uit_buf_printf(&ch, "%s ", uit_str(e, S->mf->fname[f]));
            show_cell(&ch, S->mf->ftype[f], o);
            uit_buf_printf(&ch, "%s", " -> ");
            show_cell(&ch, S->mf->ftype[f], v);
        }
    }
    for (int j = 0; j < was->n; j++) {
        if (row_keyed(now, cell_of(was, j, was->key)) < 0) {
            gone++;
        }
    }
    // moved: kept rows whose place among the kept rows changed
    for (int i = 0, j = 0; i < now->n; i++) {
        if (row_keyed(was, cell_of(now, i, now->key)) < 0) {
            continue;
        }
        while (j < was->n && row_keyed(now, cell_of(was, j, was->key)) < 0) {
            j++;
        }
        if (j < was->n && strcmp(cell_of(was, j, was->key), cell_of(now, i, now->key)) != 0) {
            moved++;
        }
        j++;
    }
    int any = add || gone || chg || moved || now->n != was->n;
    if (any) {
        if (add + gone + moved == 0 && chg <= 2 && nch > 0) {
            uit_buf_printf(b, "%s", ch.p);
        } else {
            uit_buf_printf(b, "[%d rows] +%d -%d ~%d moved %d", now->n, add, gone, chg, moved);
        }
    }
    uit_buf_free(&ch);
    return any;
}

int32_t moy_uitree_wasm_set_model(void *x, int32_t slot, int32_t n, const uint8_t *cells, uint32_t cells_n) {
    (void)x;
    APP(a);
    SLOT(a, slot, "set_model");
    WRITABLE(a, slot, "set_model");
    uit_slot_t *S = &a->e->slots[slot];
    const char *name = uit_str(a->e, S->name);
    if (S->type != UIT_MODEL || S->mf == NULL) {
        return refuse(a, UIT_E_ARG, "set_model", name, "not a model state, or its fields are not declared "
                      "(uitree_model)");
    }
    rows_t was = {a->opened ? S->nrows : 0, S->nf, S->key, NULL, NULL};
    if (was.n > 0) {
        size_t cn = S->cells_n + 1, an = sizeof(uint32_t) * (size_t)(was.n * was.nf);
        was.cells = UIT_MALLOC(cn);
        was.at = UIT_MALLOC(an);
        if (was.cells == NULL || was.at == NULL) {
            UIT_FREE(was.cells);
            UIT_FREE(was.at);
            return refuse(a, UIT_E_NOMEM, "set_model", name, "no memory for the trace's copy of the rows");
        }
        memcpy(was.cells, S->cells, cn);
        memcpy(was.at, S->at, an);
    }
    int r = uit_set_model(a->e, (int)slot, (int)n, (const char *)cells, cells_n);
    if (r >= 0 && a->opened) {
        S = &a->e->slots[slot];
        rows_t now = {S->nrows, S->nf, S->key, S->cells, S->at};
        uit_buf_t d = {0};
        if (model_detail(a->e, S, &was, &now, &d)) {
            const char *in = a->handler >= 0 ? uit_str(a->e, a->e->acts[a->handler].name) : "the app";
            trace(a, "state", name, "%s   (in %s)", d.p, in);
        }
        uit_buf_free(&d);
    }
    UIT_FREE(was.cells);
    UIT_FREE(was.at);
    return check(a, r, "set_model", name);
}

// A read the run rules refuse (uit_read: in a build, or in a canvas's draw off its reads=)
#define READABLE(a, slot, row)                                                  \
    if (uit_read(a->e, (int)(slot)) < 0) {                                      \
        return refuse(a, UIT_E_CHECK, row, uit_str(a->e, a->e->slots[slot].name), NULL); \
    }

int32_t moy_uitree_wasm_get_int(void *x, int32_t slot) {
    (void)x;
    APP(a);
    SLOT(a, slot, "get_int");
    READABLE(a, slot, "get_int");
    return uit_get_int(a->e, (int)slot);
}

static int32_t copy_out(const char *p, size_t n, uint8_t *out, uint32_t cap) {
    memcpy(out, p, n < cap ? n : cap);
    return (int32_t)n;
}

int32_t moy_uitree_wasm_get_text(void *x, int32_t slot, uint8_t *out, uint32_t out_cap) {
    (void)x;
    APP(a);
    SLOT(a, slot, "get_text");
    READABLE(a, slot, "get_text");
    size_t n = 0;
    if (a->e->slots[slot].type == UIT_NUM) {        // a number: its digits, as the trace spells it
        uit_buf_t b = {0};
        uit_slot_repr(a->e, &b, (int)slot);
        int32_t r = b.p != NULL ? copy_out(b.p, b.n, out, out_cap) : refuse(a, UIT_E_NOMEM, "get_text", "", NULL);
        uit_buf_free(&b);
        return r;
    }
    const char *p = uit_get_text(a->e, (int)slot, &n);
    if (p == NULL) {
        return refuse(a, UIT_E_ARG, "get_text", uit_str(a->e, a->e->slots[slot].name),
                      "not a text, enum, number or row_of state: read it with uitree_get_int");
    }
    return copy_out(p, n, out, out_cap);
}

int32_t moy_uitree_wasm_get_cell(void *x, int32_t slot, int32_t row, int32_t f, uint8_t *out, uint32_t out_cap) {
    (void)x;
    APP(a);
    SLOT(a, slot, "get_cell");
    READABLE(a, slot, "get_cell");
    const char *p = uit_get_cell(a->e, (int)slot, (int)row, (int)f);
    if (p == NULL) {
        char where[64];
        snprintf(where, sizeof where, "%s row %d field %d", uit_str(a->e, a->e->slots[slot].name), (int)row,
                 (int)f);
        return refuse(a, UIT_E_ARG, "get_cell", where, "no such row or field in this model");
    }
    return copy_out(p, strlen(p), out, out_cap);
}

// -- pictures --------------------------------------------------------------------

static int own_find(const app_t *a, const char *key, size_t n) {
    for (int i = 0; i < a->nown; i++) {
        if (strlen(a->own[i].key) == n && !memcmp(a->own[i].key, key, n)) {
            return i;
        }
    }
    return -1;
}

// The picture body's source (moy_uitree.h's uit_pic_src_fn), under the app's permissions as
// the Python and Lua fronts': its own puts; a store drawing through the files its run's grant
// holds (the files.load row, its folder's kinds alone); no cart's cover, which is the shell's.
static void pic_src(void *ud, const char *pic, size_t n, int w, int h, int lend, uit_pic_src_t *out) {
    app_t *a = ud;
    (void)w, (void)h;
    if (!lend && n > 4 && !memcmp(pic, "own:", 4)) {
        int i = own_find(a, pic + 4, n - 4);
        if (i < 0) {
            snprintf(out->why, sizeof out->why, "no picture '%.*s' put", (int)(n - 4), pic + 4);
            return;
        }
        const own_t *o = &a->own[i];
        out->p = o->key + strlen(o->key) + 1;
        out->n = o->n;
        out->w = o->w, out->h = o->h;
        out->form = o->w > 0 ? UIT_PIC_IDX : UIT_PIC_BYTES;
        return;
    }
    if (!lend && n > 6 && !memcmp(pic, "store:", 6)) {
        char kind[40], name[80];
        const char *path = pic + 6, *cut = memchr(path, '/', n - 6);
        size_t kn = cut != NULL ? (size_t)(cut - path) : 0, nn = cut != NULL ? n - 6 - kn - 1 : 0;
        int32_t got = -1;
        if (cut != NULL && kn > 0 && kn < sizeof kind && nn > 0 && nn < sizeof name
            && moy_app_wasm_files_load != NULL && a->call != NULL) {
            memcpy(kind, path, kn), kind[kn] = 0;
            memcpy(name, cut + 1, nn), name[nn] = 0;
            for (uint32_t cap = a->fhint ? a->fhint : 16384u; cap <= STORE_MAX; cap *= 2u) {
                if (cap > a->fcap) {
                    uint8_t *f = UIT_MALLOC(cap);
                    if (f == NULL) {
                        break;
                    }
                    UIT_FREE(a->file);
                    a->file = f, a->fcap = cap;
                }
                got = moy_app_wasm_files_load(a->call, kind, name, a->file, a->fcap);
                if (got != -MOY_APP_FULL) {
                    a->fhint = cap;
                    break;
                }
            }
        }
        if (got <= 0) {
            snprintf(out->why, sizeof out->why, "no file %.*s", (int)(n - 6), path);
            return;
        }
        out->p = a->file;
        out->n = (size_t)got;
        out->form = UIT_PIC_BYTES;
        return;
    }
    snprintf(out->why, sizeof out->why, "no cover");
}

// Picture KIND:KEY's source moved: the body lets its pixels and its failure go.
static int moved(app_t *a, const char *kind, const char *key, size_t n) {
    uit_buf_t t = {0};
    uit_buf_printf(&t, "%s%.*s", kind, (int)n, key);
    if (t.p != NULL) {
        uit_pics_changed(a->e, t.p, t.n);
    }
    uit_buf_free(&t);
    return 0;
}

// A put or a drop as the run rules take it (uit_command: in a handler alone, else S06).
static int in_handler(app_t *a, const char *row, const char *key) {
    char name[80];
    snprintf(name, sizeof name, "pictures.%s('%s')", row + 9, key);
    if (uit_command(a->e, UIT_OP_PICTURE, name) >= 0) {
        return 0;
    }
    return refuse(a, UIT_E_CHECK, row, key, NULL);
}

int32_t moy_uitree_wasm_pictures_put(void *x, const uint8_t *key, uint32_t key_n, int32_t w, int32_t h,
                                     const uint8_t *data, uint32_t data_n) {
    (void)x;
    APP(a);
    TEXTS_BEGIN(a);
    int k = put(a, key, key_n);
    if (k < 0) {
        return refuse(a, UIT_E_NOMEM, "pictures_put", "", "no memory for the key");
    }
    const char *kt = at(a, k);
    int r = in_handler(a, "pictures_put", kt);
    if (r < 0) {
        return r;
    }
    if (key_n == 0 || strlen(kt) != key_n) {
        return refuse(a, uit_check_fail(a->e, "S02", "pictures.put: a key is a non-empty text"), "pictures_put",
                      "", NULL);
    }
    if (w < 0 || h < 0 || (w == 0) != (h == 0) || (w > 0 && (int64_t)w * h != (int64_t)data_n)
        || (w == 0 && data_n == 0)) {
        return refuse(a, uit_check_fail(a->e, "S02", w > 0 || h > 0 ? "pictures.put('%s'): pixels are w * h palette "
                                        "indices (w=%d h=%d, %u bytes)" : "pictures.put('%s'): its bytes (a cover "
                                        "PNG or a .moyimg), or w x h palette indices", kt, (int)w, (int)h,
                                        (unsigned)data_n), "pictures_put", kt, NULL);
    }
    int i = own_find(a, kt, key_n);
    if (i < 0) {
        if (uit_grow((void **)&a->own, &a->cown, a->nown + 1, sizeof *a->own) < 0) {
            return refuse(a, UIT_E_NOMEM, "pictures_put", kt, "no memory for the picture");
        }
        i = a->nown++;
        a->own[i].key = NULL;
    }
    char *p = UIT_MALLOC(key_n + 1u + data_n);
    if (p == NULL) {
        if (a->own[i].key == NULL) {
            a->nown--;
        }
        return refuse(a, UIT_E_NOMEM, "pictures_put", kt, "no memory for the picture");
    }
    memcpy(p, kt, key_n + 1u);
    if (data_n) {
        memcpy(p + key_n + 1u, data, data_n);
    }
    UIT_FREE(a->own[i].key);
    a->own[i] = (own_t){ p, data_n, w, h };
    return moved(a, "own:", p, key_n);
}

int32_t moy_uitree_wasm_pictures_drop(void *x, const uint8_t *key, uint32_t key_n) {
    (void)x;
    APP(a);
    TEXTS_BEGIN(a);
    int k = put(a, key, key_n);
    if (k < 0) {
        return refuse(a, UIT_E_NOMEM, "pictures_drop", "", "no memory for the key");
    }
    int r = in_handler(a, "pictures_drop", at(a, k));
    if (r < 0) {
        return r;
    }
    int i = own_find(a, at(a, k), key_n);
    if (i >= 0) {
        UIT_FREE(a->own[i].key);
        a->own[i] = a->own[--a->nown];
    }
    return moved(a, "own:", (const char *)key, key_n);
}

int32_t moy_uitree_wasm_pictures_changed(void *x, const uint8_t *path, uint32_t path_n) {
    (void)x;
    APP(a);
    const uint8_t *cut = memchr(path, '/', path_n);
    if (cut == NULL || cut == path || cut + 1 == path + path_n || memchr(cut + 1, '/', path_n - (cut + 1 - path))) {
        return refuse(a, uit_check_fail(a->e, "S02", "pictures.changed('%.*s'): a store path is KIND/NAME",
                                        (int)path_n, (const char *)path), "pictures_changed", "", NULL);
    }
    return moved(a, "store:", (const char *)path, path_n);
}

// -- errors and the dump ------------------------------------------------------------

int32_t moy_uitree_wasm_error(void *x, uint8_t *out, uint32_t out_cap) {
    (void)x;
    app_t *a = app();
    if (a == NULL || a->err == 0) {
        return 0;
    }
    return copy_out(a->errline, strlen(a->errline), out, out_cap);
}

int32_t moy_uitree_wasm_arg(void *x, uint8_t *out, uint32_t out_cap) {
    (void)x;
    APP(a);
    if (a->handler < 0 || a->arg < 0) {
        return 0;
    }
    const char *p = a->qtext.p + a->arg;
    return copy_out(p, strlen(p), out, out_cap);
}

int32_t moy_uitree_wasm_draw_row(void *x) {
    (void)x;
    APP(a);
    return a->draw_row;
}

int32_t moy_uitree_wasm_dump(void *x, uint8_t *out, uint32_t out_cap) {
    (void)x;
    APP(a);
    return uit_dump(a->e, (char *)out, out_cap);
}
