// The public UI API's engine (moy_ui_api.h; docs/history/ui_api_2026-10.md §2).

#include "moy_ui_api_int.h"

// The main instance (moy_ui_api.h): the shell's, its Python apps' and the
// console's run's.
static moy_ui_inst_t s_main;

moy_ui_inst_t *moy_ui_inst_main(void) {
    return &s_main;
}

size_t moy_ui_inst_size(void) {
    return sizeof(moy_ui_inst_t);
}

void moy_ui_inst_init(moy_ui_inst_t *I) {
    memset(I, 0, sizeof(*I));
}

void moy_ui_inst_free(moy_ui_inst_t *I) {
    for (int i = 0; i < MOY_UI_API_SPILLS; i++) {
        KEPT_FREE(I->spill[i]);
    }
    for (int i = 0; i < MOY_UI_API_KEPTS; i++) {
        KEPT_FREE(I->more[i]);
    }
    KEPT_FREE(I->kept);
    KEPT_FREE(I->text);
    KEPT_FREE(I->blocks);
    KEPT_FREE(I->edits);
    KEPT_FREE(I->lent);
    moy_ui_inst_init(I);
}

uint32_t mua_hash(const uint8_t *p, size_t n, uint32_t salt) {
    uint32_t h = 2166136261u ^ salt;
    for (size_t i = 0; i < n; i++) {
        h = (h ^ p[i]) * 16777619u;
    }
    return h ? h : 1u;
}

int mua_kmetric(int kind, int slot) {
    int n = 0;
    const int16_t *m = moy_ui_metrics(kind, &n);
    return m != NULL && slot < n ? m[slot] : 0;
}

static int metric(int slot) {
    return mua_kmetric(MOY_UI_K_ROW, slot);
}

int mua_row_h(const moy_ui_ctx_t *c) {
    return metric(c->cls ? MOY_UI_M_ROW_STACK_DESK : MOY_UI_M_ROW_STACK) * c->fs;
}

static int large_unit(const moy_ui_ctx_t *c) {
    return c->cls ? 2 : c->fs;
}

// A value row's height (an info, a link, a toggle, a slider, a cycle, a seg,
// swatches, tabs), and a menu's row's: the stacked row's, MOY_UI_TAP_ROW at least under the board's tap
// floor, as a list's rows are, so a card's rows keep one rhythm.
int mua_vrow_h(const moy_ui_ctx_t *c) {
    int h = mua_row_h(c);
    int least = c->large ? MOY_UI_LARGE_ROW * large_unit(c)
                : !c->tap ? 0 : c->tap_row ? c->tap_row : MOY_UI_TAP_ROW;
    return h < least ? least : h;
}

// A button's and a field's height: the stacked row's, a finger's at least under the board's tap floor.
int mua_ctl_h(const moy_ui_ctx_t *c) {
    int h = mua_row_h(c);
    if (c->large) {
        int least = (c->dlg.ctl ? MOY_UI_LARGE_DLG : MOY_UI_LARGE_CTL) * large_unit(c);
        return h < least ? least : h;
    }
    return c->tap && !c->cls && h < MOY_UI_TAP_CTL ? MOY_UI_TAP_CTL : h;
}

int moy_ui_api_seek_row(const moy_ui_ctx_t *c) {
    return c->large ? MOY_UI_SEEK_ROW_TAP * (c->cls ? 2 : 1)
           : c->cls ? MOY_UI_SEEK_ROW_DESK : c->tap ? MOY_UI_SEEK_ROW_TAP : MOY_UI_SEEK_ROW;
}

int moy_ui_api_large(moy_ui_ctx_t *c, int on) {
    int was = c->large;
    c->large = (uint8_t)(on != 0);
    return was;
}

void moy_ui_api_still(moy_ui_ctx_t *c, int on) {
    c->still = (uint8_t)(on != 0);
}

int mua_inside(moy_ui_box_t b, int x, int y) {
    return x >= b.x && y >= b.y && x < b.x + b.w && y < b.y + b.h;
}

static void name_copy(char *dst, moy_ui_span_t t) {
    size_t n = t.n < MOY_UI_API_NAME - 1 ? t.n : MOY_UI_API_NAME - 1;
    if (t.p != NULL && n) {
        memcpy(dst, t.p, n);
    }
    dst[n] = 0;
}

size_t moy_ui_over_size(void) {
    return sizeof(moy_ui_over_t);
}

void moy_ui_over_none(moy_ui_over_t *o) {
    o->fill = o->ink = o->border = MOY_UI_O_NONE;
    o->id.p = NULL;
    o->id.n = 0;
    o->current = o->disabled = o->nav = o->mark = o->steps = -1;
    o->hint.p = NULL;
    o->hint.n = 0;
    o->wash = o->lead = -1;
    o->has_gen = 0;
    o->gen = 0;
    o->has_part = 0;
    o->part_w = o->part_h = 0;
    o->bar = -1;
    o->small = 0;
    o->axis_x = o->snap = o->has_offset = 0;
    o->offset = 0;
    o->spill = 0;
    o->has_keep = o->whole = 0;
    o->keep = 0;
    o->has_across = 0;
    o->across_first = o->across_pitch = o->at = 0;
    o->over_x = o->over_y = o->over_w = o->over_h = 0;
    o->shift = 0;
    o->fade = 0;
    o->signal = 0;
    o->values.p = NULL;
    o->values.n = 0;
    o->check = 0;
    moy_ui_span_t *rows[] = {&o->subs, &o->icons, &o->counts, &o->tags, &o->marks};
    for (int i = 0; i < 5; i++) {
        rows[i]->p = NULL;
        rows[i]->n = 0;
    }
    o->card = 0;
    o->tag.p = NULL;
    o->tag.n = 0;
    o->focus.p = NULL;
    o->focus.n = 0;
    o->flags2 = 0;
}

const moy_ui_over_key_t moy_ui_over_keys[MOY_UI_OV_COUNT] = MOY_UI_OVER_KEYS;

static int16_t clamp16(int32_t v, int32_t lo, int32_t hi) {
    return (int16_t)(v < lo ? lo : v > hi ? hi : v);
}

void moy_ui_over_put(moy_ui_over_t *o, int k, const int32_t *v) {
    switch (k) {
        case MOY_UI_OV_FILL: o->fill = v[0]; break;
        case MOY_UI_OV_INK: o->ink = v[0]; break;
        case MOY_UI_OV_BORDER: o->border = v[0]; break;
        case MOY_UI_OV_CURRENT: o->current = (int8_t)v[0]; break;
        case MOY_UI_OV_DISABLED: o->disabled = (int8_t)v[0]; break;
        case MOY_UI_OV_NAV: o->nav = (int8_t)v[0]; break;
        case MOY_UI_OV_MARK: o->mark = (int8_t)v[0]; break;
        case MOY_UI_OV_STEPS: o->steps = (int8_t)v[0]; break;
        case MOY_UI_OV_WASH: o->wash = (int8_t)v[0]; break;
        case MOY_UI_OV_LEAD: o->lead = (int8_t)v[0]; break;
        case MOY_UI_OV_GEN:
            o->has_gen = 1;
            o->gen = v[0];
            break;
        case MOY_UI_OV_PART:
            o->has_part = 1;
            o->part_w = (int16_t)v[0];
            o->part_h = (int16_t)v[1];
            break;
        case MOY_UI_OV_BAR: o->bar = (int8_t)v[0]; break;
        case MOY_UI_OV_AXIS: o->axis_x = (int8_t)v[0]; break;
        case MOY_UI_OV_SNAP: o->snap = (int8_t)v[0]; break;
        case MOY_UI_OV_OFFSET:
            o->has_offset = 1;
            o->offset = v[0];
            break;
        case MOY_UI_OV_SPILL: o->spill = clamp16(v[0], 0, 4096); break;
        case MOY_UI_OV_KEEP:
            o->has_keep = 1;
            o->keep = v[0];
            break;
        case MOY_UI_OV_OVER:
            if (v[2] > 0 && v[3] > 0) {
                o->over_x = (int16_t)v[0];
                o->over_y = (int16_t)v[1];
                o->over_w = clamp16(v[2], 0, 0x7fff);
                o->over_h = clamp16(v[3], 0, 0x7fff);
            }
            break;
        case MOY_UI_OV_WHOLE: o->whole = (int8_t)v[0]; break;
        case MOY_UI_OV_ACROSS:
            o->has_across = 1;
            o->across_first = (int16_t)v[0];
            o->across_pitch = (int16_t)v[1];
            break;
        case MOY_UI_OV_AT: o->at = (int16_t)v[0]; break;
        case MOY_UI_OV_SHIFT: o->shift = (int8_t)v[0]; break;
        case MOY_UI_OV_FADE: o->fade = clamp16(v[0], 0, 4096); break;
        case MOY_UI_OV_SIGNAL: o->signal = (int8_t)(v[0] < 0 ? 0 : v[0] > 4 ? 5 : v[0] + 1); break;
        case MOY_UI_OV_CHECK: o->check = (int8_t)v[0]; break;
        case MOY_UI_OV_CARD: o->card = (int8_t)v[0]; break;
        case MOY_UI_OV_FOLLOW:
            o->flags2 = v[0] ? o->flags2 | MOY_UI_O2_FOLLOW : o->flags2 & ~MOY_UI_O2_FOLLOW;
            break;
        case MOY_UI_OV_SECRET:
            o->flags2 = v[0] ? o->flags2 | MOY_UI_O2_SECRET : o->flags2 & ~MOY_UI_O2_SECRET;
            break;
        case MOY_UI_OV_FIT:
            o->flags2 = v[0] ? o->flags2 | MOY_UI_O2_FIT : o->flags2 & ~MOY_UI_O2_FIT;
            break;
        case MOY_UI_OV_BARE:
            o->flags2 = v[0] ? o->flags2 | MOY_UI_O2_BARE : o->flags2 & ~MOY_UI_O2_BARE;
            break;
        case MOY_UI_OV_TYPING:
            o->flags2 = v[0] ? o->flags2 | MOY_UI_O2_TYPING : o->flags2 & ~MOY_UI_O2_TYPING;
            break;
        case MOY_UI_OV_NAME:
            o->flags2 = v[0] ? o->flags2 | MOY_UI_O2_NAME : o->flags2 & ~MOY_UI_O2_NAME;
            break;
        case MOY_UI_OV_NUMBER:
            o->flags2 = v[0] ? o->flags2 | MOY_UI_O2_NUMBER : o->flags2 & ~MOY_UI_O2_NUMBER;
            break;
        case MOY_UI_OV_PEEK:
            o->flags2 = v[0] ? o->flags2 | MOY_UI_O2_PEEK : o->flags2 & ~MOY_UI_O2_PEEK;
            break;
        case MOY_UI_OV_TRAIL:
            o->flags2 = v[0] ? o->flags2 | MOY_UI_O2_TRAIL : o->flags2 & ~MOY_UI_O2_TRAIL;
            break;
        case MOY_UI_OV_PICKED:
            o->flags2 = v[0] ? o->flags2 | MOY_UI_O2_PICKED : o->flags2 & ~MOY_UI_O2_PICKED;
            break;
        default: break;
    }
}

void moy_ui_over_text(moy_ui_over_t *o, int k, moy_ui_span_t s) {
    moy_ui_span_t *at = k == MOY_UI_OV_ID ? &o->id : k == MOY_UI_OV_HINT ? &o->hint
        : k == MOY_UI_OV_VALUES ? &o->values : k == MOY_UI_OV_SUBS ? &o->subs
        : k == MOY_UI_OV_ICONS ? &o->icons : k == MOY_UI_OV_COUNTS ? &o->counts
        : k == MOY_UI_OV_TAGS ? &o->tags : k == MOY_UI_OV_MARKS ? &o->marks
        : k == MOY_UI_OV_TAG ? &o->tag : k == MOY_UI_OV_FOCUS ? &o->focus : NULL;
    if (at != NULL) {
        *at = s;
    }
}

int32_t mua_word(const uint8_t *w, int i) {
    int32_t v;
    memcpy(&v, w + 4 * i, 4);      // the app's block need not be aligned
    return v;
}

// A text's length word at `*at` and its text into key `k`; MOY_UI_BAD where
// the word is missing or below 0, or the text overruns the block.
static int block_text(moy_ui_over_t *o, int k, const uint8_t *w, size_t n, size_t *at) {
    int32_t tn = n - *at >= 4u ? mua_word(w + *at, 0) : -1;
    *at += 4u;
    if (tn < 0 || (size_t)tn > n - *at || tn > 0xffff) {
        return MOY_UI_BAD;
    }
    moy_ui_span_t s = {w + *at, (uint16_t)tn};
    moy_ui_over_text(o, k, s);
    *at += (size_t)tn;
    return MOY_UI_OK;
}

static const uint8_t kind_words[] = {
    [MOY_UI_KIND_INT] = 1, [MOY_UI_KIND_INDEX] = 1, [MOY_UI_KIND_PAIR] = 2, [MOY_UI_KIND_QUAD] = 4,
    [MOY_UI_KIND_TEXTS] = 0,
};

int moy_ui_over_block(moy_ui_over_t *o, const uint8_t *w, size_t n) {
    moy_ui_over_none(o);
    if (w == NULL || n == 0) {
        return MOY_UI_OK;
    }
    if (n < 4u * MOY_UI_O_WORDS) {
        return MOY_UI_BAD;
    }
    size_t at = 4u * MOY_UI_O_WORDS;
    int32_t fl = -1, rows = -1;
    for (int k = 0; k < MOY_UI_OV_COUNT; k++) {
        const moy_ui_over_key_t *key = &moy_ui_over_keys[k];
        int32_t v[4] = {1, 0, 0, 0};
        if (key->where == MOY_UI_AT_HEAD) {
            v[0] = mua_word(w, k);
            if (key->kind == MOY_UI_KIND_TEXT) {
                if (v[0] >= 0) {
                    if ((size_t)v[0] > n - at || v[0] > 0xffff) {
                        return MOY_UI_BAD;
                    }
                    moy_ui_span_t s = {w + at, (uint16_t)v[0]};
                    moy_ui_over_text(o, k, s);
                    at += (size_t)v[0];
                }
                continue;
            }
            if (key->kind == MOY_UI_KIND_TRI) {
                v[0] = v[0] < 0 ? -1 : v[0] != 0;
            }
            moy_ui_over_put(o, k, v);
            continue;
        }
        if (key->where == MOY_UI_AT_HINT) {
            // the block may go on: the hint's length as a word and its text,
            // then a word of flags
            if (n - at < 4u) {
                return MOY_UI_OK;
            }
            if (mua_word(w + at, 0) < 0) {
                at += 4u;
            } else if (block_text(o, k, w, n, &at) != MOY_UI_OK) {
                return MOY_UI_BAD;
            }
            if (n - at < 4u) {
                return MOY_UI_OK;
            }
            fl = mua_word(w + at, 0);
            at += 4u;
            if (fl < 0) {
                return MOY_UI_OK;
            }
            continue;
        }
        if (key->where == MOY_UI_AT_FLAGS2) {
            continue;                   // the second word is o->flags2, read after
        }
        if (key->where == MOY_UI_AT_ROWS) {
            if (rows < 0) {
                rows = 0;
                if ((fl & MOY_UI_O_ROWS) && n - at >= 4u) {
                    rows = mua_word(w + at, 0);
                    at += 4u;
                }
            }
            if ((rows & (1 << key->bit)) && block_text(o, k, w, n, &at) != MOY_UI_OK) {
                return MOY_UI_BAD;
            }
            continue;
        }
        if (key->kind == MOY_UI_KIND_WASH) {
            if (!(fl & MOY_UI_O_NO_WASH)) {
                v[0] = !(fl & (1 << key->bit)) ? 0 : (fl & MOY_UI_O_WASH_VIEW) ? 2 : 1;
                moy_ui_over_put(o, k, v);
            }
            continue;
        }
        if (!(fl & (1 << key->bit))) {
            continue;
        }
        if (key->kind == MOY_UI_KIND_TEXT || key->kind == MOY_UI_KIND_TEXTS) {
            if (n - at >= 4u && block_text(o, k, w, n, &at) != MOY_UI_OK) {
                return MOY_UI_BAD;
            }
            continue;
        }
        size_t nw = key->kind < sizeof(kind_words) ? kind_words[key->kind] : 0;
        if (nw > 0) {
            if (n - at < 4u * nw) {
                continue;
            }
            for (size_t i = 0; i < nw; i++) {
                v[i] = mua_word(w + at, (int)i);
            }
            at += 4u * nw;
        }
        moy_ui_over_put(o, k, v);
    }
    if (fl >= 0 && (fl & MOY_UI_O_MORE) && n - at >= 4u) {
        int32_t fl2 = mua_word(w + at, 0);
        o->flags2 = fl2 < 0 ? 0 : fl2;
    }
    return MOY_UI_OK;
}

const moy_ui_over_t *mua_over(const moy_ui_over_t *o) {
    static const moy_ui_over_t none = {MOY_UI_O_NONE, MOY_UI_O_NONE, MOY_UI_O_NONE, {NULL, 0},
                                       -1, -1, -1, -1, -1, {NULL, 0}, -1, -1, 0, 0, 0, 0, 0, -1, 0, 0, 0, 0, 0,
                                       0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, {NULL, 0},
                                       0, {NULL, 0}, {NULL, 0}, {NULL, 0}, {NULL, 0}, {NULL, 0},
                                       0, {NULL, 0}, {NULL, 0}, 0, 0};
    return o != NULL ? o : &none;
}

// An override colour as the primitives take it: a role is the look's token,
// a raw colour its nearest MOY64 index.
static int16_t colour(int look, int32_t v) {
    if (v < 0) {
        return MOY_UI_FROM_STYLE;
    }
    if (v >= MOY_UI_O_ROLE) {
        int t = moy_ui_token(look, v - MOY_UI_O_ROLE);
        return t < 0 ? MOY_UI_FROM_STYLE : (int16_t)t;
    }
    return (int16_t)moy_theme_nearest(MOY_THEME_RGB | (v & 0xffffff));
}

static void colours(const moy_ui_sink_t *s, const moy_ui_over_t *o, int16_t out[3]) {
    out[0] = colour(s->look, o->fill);
    out[1] = colour(s->look, o->ink);
    out[2] = colour(s->look, o->border);
}

size_t moy_ui_api_size(void) {
    return sizeof(moy_ui_ctx_t);
}

// -- the stops' tables (moy_ui_ctx_t's prev and cur) --------------------------------

// A spill: the two tables a context's frames record their stops in while
// they record more than its own hold, lent by its instance to one context
// at a time (owner, NULL lent to none).
struct mua_spill {
    const moy_ui_ctx_t *owner;
    uint32_t used;                  // the instance's spill_used at the owner's last begin
    moy_ui_stop_t t[2][MOY_UI_API_STOPS];
};

static void stops_own(moy_ui_ctx_t *c) {
    c->prev = c->own[0];
    c->cur = c->own[1];
    c->spill = NULL;
    c->room = MOY_UI_API_OWN;
}

// The spill lent to context c, at its bytes' address, goes back (a context
// whose bytes are reset, or whose bytes another context's now are).
static void stops_return(moy_ui_inst_t *I, const moy_ui_ctx_t *c) {
    for (int i = 0; i < MOY_UI_API_SPILLS; i++) {
        if (I->spill[i] != NULL && I->spill[i]->owner == c) {
            I->spill[i]->owner = NULL;
        }
    }
}

// Context c's tables are its own or the spill lent to it: one given to
// another context since (or tables that point into another context's
// bytes, where c's were copied from it) leave it its own tables, empty,
// and its next begin counts what it held lost.
static void stops_check(moy_ui_ctx_t *c) {
    if (c->spill != NULL ? c->spill->owner == c : c->cur == c->own[1]) {
        return;
    }
    c->spill_gone = 1;
    c->n_prev = c->n_cur = 0;
    stops_own(c);
}

// A frame that has filled the room its tables hold takes a spill: one lent
// to none, else a new one, else the one whose context began least
// recently, and moves its stops there. 0: no spill could be had.
static int stops_spill(moy_ui_ctx_t *c) {
    moy_ui_inst_t *I = c->inst;
    struct mua_spill *s = NULL, *old = NULL;
    int empty = -1;
    for (int i = 0; i < MOY_UI_API_SPILLS && s == NULL; i++) {
        struct mua_spill *b = I->spill[i];
        if (b == NULL) {
            empty = empty < 0 ? i : empty;
        } else if (b->owner == NULL) {
            s = b;
        } else if (old == NULL || b->used < old->used) {
            old = b;
        }
    }
    if (s == NULL && empty >= 0) {
        s = I->spill[empty] = (struct mua_spill *)KEPT_ALLOC(I, sizeof(struct mua_spill));
    }
    s = s != NULL ? s : old;
    if (s == NULL) {
        return 0;
    }
    s->owner = c;
    s->used = ++I->spill_used;
    memcpy(s->t[0], c->prev, c->n_prev * sizeof(moy_ui_stop_t));
    memcpy(s->t[1], c->cur, c->n_cur * sizeof(moy_ui_stop_t));
    c->prev = s->t[0];
    c->cur = s->t[1];
    c->spill = s;
    c->room = MOY_UI_API_STOPS;
    return 1;
}

// At a frame's begin the stops the frame before recorded become the last
// frame's, in the context's own tables where they fit (its spill goes
// back), else in its spill.
static void stops_turn(moy_ui_ctx_t *c) {
    if (c->spill != NULL && c->n_cur <= MOY_UI_API_OWN) {
        memcpy(c->own[0], c->cur, c->n_cur * sizeof(moy_ui_stop_t));
        c->spill->owner = NULL;
        stops_own(c);
    } else {
        memcpy(c->prev, c->cur, c->n_cur * sizeof(moy_ui_stop_t));
        if (c->spill != NULL) {
            c->spill->used = ++c->inst->spill_used;
        }
    }
    c->n_prev = c->n_cur;
    c->n_cur = 0;
}

// -- the kept states past a context's own (moy_ui_ctx_t's more) ---------------------

// A block of them, lent by its instance to one context at a time (owner, NULL lent to
// none). One given to another context since takes its states with it: its owner's are new.
struct mua_more {
    const moy_ui_ctx_t *owner;
    uint32_t used;                  // the instance's spill_used at the owner's last begin
    moy_ui_keep_t k[MOY_UI_API_KEPT - MOY_UI_API_KEEP];
};

int mua_kept_n(const moy_ui_ctx_t *c) {
    return c->more != NULL && c->more->owner == c ? MOY_UI_API_KEPT : MOY_UI_API_KEEP;
}

int moy_ui_api_robbed(const moy_ui_ctx_t *c) {
    return c->more_gone != 0;
}

moy_ui_keep_t *mua_kept(const moy_ui_ctx_t *c, int i) {
    return i < MOY_UI_API_KEEP ? (moy_ui_keep_t *)&c->keep[i] : &c->more->k[i - MOY_UI_API_KEEP];
}

// The index of state `k` of c's.
static int8_t kept_at(const moy_ui_ctx_t *c, const moy_ui_keep_t *k) {
    int i = 0;
    while (mua_kept(c, i) != k) {
        i++;
    }
    return (int8_t)i;
}

static void kept_return(moy_ui_inst_t *I, const moy_ui_ctx_t *c) {
    for (int i = 0; i < MOY_UI_API_KEPTS; i++) {
        if (I->more[i] != NULL && I->more[i]->owner == c) {
            I->more[i]->owner = NULL;
        }
    }
}

// A block for context c, whose own states are all held: one lent to none, else a new one,
// else the one whose context began least recently. 0: none could be had.
static int kept_more(moy_ui_ctx_t *c) {
    moy_ui_inst_t *I = c->inst;
    struct mua_more *m = NULL, *old = NULL;
    int empty = -1;
    for (int i = 0; i < MOY_UI_API_KEPTS && m == NULL; i++) {
        struct mua_more *b = I->more[i];
        if (b == NULL) {
            empty = empty < 0 ? i : empty;
        } else if (b->owner == NULL) {
            m = b;
        } else if (old == NULL || b->used < old->used) {
            old = b;
        }
    }
    if (m == NULL && empty >= 0) {
        m = I->more[empty] = (struct mua_more *)KEPT_ALLOC(I, sizeof(struct mua_more));
    }
    m = m != NULL ? m : old;
    if (m == NULL) {
        return 0;
    }
    memset(m->k, 0, sizeof(m->k));
    m->owner = c;
    m->used = ++I->spill_used;
    c->more = m;
    return 1;
}

// At a frame's begin: a state the frame before asked for stays, the rest go, and the block
// goes back once it holds none. Over the frames that look at the page beside (moy_ui_api_peek)
// the shown page's stay, and what those frames asked for goes.
static void kept_turn(moy_ui_ctx_t *c) {
    int n = mua_kept_n(c), far = 0;
    const int stays = c->pan.peeked ? MOY_UI_SEEN_SHOWN : MOY_UI_SEEN_NOW;
    const uint8_t next = moy_ui_api_peek(c) ? MOY_UI_SEEN_SHOWN : 0;
    c->more_gone = c->more == NULL || c->more->owner == c ? 0 : c->more_gone < 2 ? c->more_gone + 1 : 2;
    for (int i = 0; i < n; i++) {
        moy_ui_keep_t *k = mua_kept(c, i);
        if (k->id && !(k->seen & stays)) {
            if (k->kind == MOY_UI_KEEP_FIELD) {
                mua_edits_drop(c->inst, c, k->id);      // its edit goes with it
            }
            k->id = 0;
        }
        k->seen = next;
        far += i >= MOY_UI_API_KEEP && k->id != 0;
    }
    if (n > MOY_UI_API_KEEP) {
        c->more->used = ++c->inst->spill_used;
        if (!far) {
            c->more->owner = NULL;
        }
    }
    if (!far) {
        c->more = NULL;
    }
}

void moy_ui_api_reset_in(moy_ui_ctx_t *c, moy_ui_inst_t *I) {
    if (I == NULL) {
        I = &s_main;
    }
    c->inst = I;
    moy_ui_text_views_drop(I, c);
    mua_kept_drop(c);
    mua_edits_drop(I, c, 0);        // its fields' edits go with it
    stops_return(I, c);
    kept_return(I, c);
    memset(c, 0, sizeof(*c));
    c->magic = MAGIC;
    c->inst = I;
    stops_own(c);
    c->fs = 1;
    c->page_keep = -1;
    c->page_stop = NO_PAGE;
    c->icon_slot = c->icon_glyph = c->row_slot = c->row_glyph = -1;
    c->icon_pic = c->row_pic = 0;
    c->dlg.pick = -1;
}

void moy_ui_api_reset(moy_ui_ctx_t *c) {
    moy_ui_api_reset_in(c, c->magic == MAGIC ? c->inst : NULL);
}

moy_ui_ctx_t *moy_ui_api_ctx_in(moy_ui_inst_t *I, void *p, size_t n) {
    if (p == NULL || n < sizeof(moy_ui_ctx_t) || ((uintptr_t)p & 3u) != 0u) {
        return NULL;
    }
    moy_ui_ctx_t *c = (moy_ui_ctx_t *)p;
    if (c->magic != MAGIC) {
        moy_ui_api_reset_in(c, I);
    } else {
        stops_check(c);
    }
    return c;
}

moy_ui_ctx_t *moy_ui_api_ctx(void *p, size_t n) {
    return moy_ui_api_ctx_in(NULL, p, n);
}

// -- the previous frame's stops ------------------------------------------------------

int mua_find(const moy_ui_stop_t *v, int n, uint32_t id) {
    for (int i = 0; i < n; i++) {
        if (v[i].id == id && !(v[i].flags & STOP_PAGE)) {
            return i;
        }
    }
    return -1;
}

// Whether stop i is clipped to its page's view: a page's stacked stop to its
// page, a dialog's to its body (a page of its own); one placed by ui.at (a
// foot's button in the page's dock) stands where it was placed, and a
// dialog's or a popover's over a page lies over every page's view.
static int clipped(const moy_ui_stop_t *v, int n, int i) {
    int p = v[i].page;
    return !(v[i].flags & STOP_PAGE) && (!(v[i].flags & STOP_AT) || v[i].cut) && p != NO_PAGE && p < n
           && (!(v[i].flags & STOP_MODAL) || (v[p].flags & STOP_MODAL));
}

// Whether (x, y) lies where stop i shows: inside its page's view where it is
// clipped to it (a row scrolled under the page's tabs or past its foot, or
// past a dialog's body, is not there to press).
static int in_view(const moy_ui_stop_t *v, int n, int i, int x, int y) {
    return !clipped(v, n, i) || mua_inside(v[v[i].page].b, x, y);
}

// The stop under (x, y), the last drawn winning (it is on top).
static int stop_at(const moy_ui_stop_t *v, int n, int x, int y) {
    for (int i = n - 1; i >= 0; i--) {
        if (!(v[i].flags & STOP_PAGE) && mua_inside(v[i].b, x, y) && in_view(v, n, i, x, y)) {
            return i;
        }
    }
    return -1;
}

// The stop at x, y a press or a hover marks, else -1.
static int mark_at(const moy_ui_stop_t *v, int n, int x, int y) {
    int i = stop_at(v, n, x, y);
    return i >= 0 && !v[i].quiet ? i : -1;
}

// The row of stop s's rows under (x, y) -- its rows record, moy_ui_stop_t's
// r_* -- else -1 (its ground: before its first row, past its last).
static int rows_at(const moy_ui_stop_t *s, int x, int y) {
    int t = s->r_x ? x : y;
    if (t < s->r_from) {
        return -1;
    }
    int r = moy_ui_fdiv(t - s->r_org, s->r_h);
    return r >= 0 && r < s->r_n ? r : -1;
}

// The deck (moy_ui_deck_t) of cards table i among d[0..nd), else NULL.
static const moy_ui_deck_t *deck_of(const moy_ui_deck_t *d, int nd, int i) {
    for (int j = 0; j < nd; j++) {
        if (d[j].stop == i) {
            return &d[j];
        }
    }
    return NULL;
}

// What a hover at (x, y) marks among the stops v[0..n) and the greyed
// boxes g[0..ng) (`live` 0: nothing): 0 nothing, a stop's own key, with its
// list row or whether its table's row lies under it, or a greyed box's;
// HOVER_EVERY where it moves with every sample (no key equals it: a cards
// table no deck of d[0..nd) records).
#define HOVER_EVERY INT32_MIN
static int32_t hover_key(const moy_ui_stop_t *v, int n, const moy_ui_box_t *g, int ng,
                         const moy_ui_deck_t *d, int nd, int live, int x, int y) {
    if (!live) {
        return 0;
    }
    int i = stop_at(v, n, x, y);
    if (i < 0) {
        for (int j = ng - 1; j >= 0; j--) {
            if (mua_inside(g[j], x, y)) {
                return -1 - j;      // its tooltip
            }
        }
        return 0;
    }
    const moy_ui_stop_t *s = &v[i];
    if (s->quiet || (s->r_h < 0 && deck_of(d, nd, i) != NULL)) {
        // it marks nothing (a cards table draws no card a hover is over);
        // its cursor is moy_ui_api_cursor's
        return 0;
    }
    if (s->r_h < 0) {
        return HOVER_EVERY;         // a cards table no deck records
    }
    int32_t k = (int32_t)(i + 1) << 16;
    if (s->r_h > 0) {
        int r = rows_at(s, x, y);
        k |= s->r_kind == 1 ? (r + 1) & 0xffff : r >= 0;
    }
    return k;
}

static int hover_keys_same(int32_t a, int32_t b) {
    return a == b && a != HOVER_EVERY;
}

int moy_ui_api_hover_same(const moy_ui_ctx_t *c, int x, int y, int live) {
    int was = (c->last_ptr & MOY_UI_P_LIVE) != 0;
    if (was && (c->last_ptr & MOY_UI_P_HELD)) {
        return 0;
    }
    return hover_keys_same(hover_key(c->cur, c->n_cur, c->grey_cur, c->n_grey_cur, c->deck_cur,
                                     c->n_deck_cur, live, x, y),
                           hover_key(c->cur, c->n_cur, c->grey_cur, c->n_grey_cur, c->deck_cur,
                                     c->n_deck_cur, was, c->last_x, c->last_y));
}

// Stop i (-1: none) lays its rows out along its box: its rows record
// (moy_ui_stop_t's r_*). `rh` < 0: a cards table, which a hover marks
// nothing on where its deck (mua_deck_note) answers the card under the
// cursor, and with none what it marks moves with every sample.
void mua_rows_pitch(moy_ui_ctx_t *c, int i, int kind, int across, int org, int from, int rh, int n) {
    if (i >= 0 && i < c->n_cur) {
        moy_ui_stop_t *s = &c->cur[i];
        s->r_kind = (uint8_t)kind;
        s->r_x = (uint8_t)(across != 0);
        s->r_org = (int16_t)org;
        s->r_from = (int16_t)from;
        s->r_h = (int16_t)(rh < 0 ? -1 : rh);
        s->r_n = (int16_t)(n < 0 ? 0 : n > INT16_MAX ? INT16_MAX : n);
    }
}

// The card of a cards table in look `look` (moy_ui_car_t's `on`), geometry g
// and band b, scrolled to `off`, at (x, y), else -1.
int mua_cards_at(int look, const int32_t *g, const int32_t *b, int32_t off, int n, int x, int y) {
    if (look == MOY_UI_LOOK_DESK) {
        return moy_ui_api_desk_at(g, b, off, n, x, y);
    }
    if (look >= MOY_UI_LOOK_SHELF) {
        return moy_ui_api_cells_at(g, b, off, n, x, y);
    }
    return moy_ui_api_carousel_at(g, b, off, n, x, y);
}

// Stop i's cards table (its look the one c->car holds) drew its n cards
// scrolled to `off`: the card under the cursor between passes.
void mua_deck_note(moy_ui_ctx_t *c, int i, int32_t off, int n) {
    if (i >= 0 && i < c->n_cur && c->n_deck_cur < MOY_UI_API_DECKS) {
        moy_ui_deck_t *d = &c->deck_cur[c->n_deck_cur++];
        d->stop = (uint8_t)i;
        d->look = c->car.on;
        d->n = (int16_t)n;
        d->off = off;
        memcpy(d->g, c->car.g, sizeof d->g);
        memcpy(d->band, c->car.band, sizeof d->band);
    }
}

// A greyed control, no stop, drew at b: a resting pointer over it hangs its
// tooltip on the desk.
void mua_grey_note(moy_ui_ctx_t *c, moy_ui_box_t b) {
    // one scrolled out of its page's view hangs none: the record holds what shows
    int pg = c->page_stop;
    if (pg != NO_PAGE && pg < c->n_cur && !(c->cur[pg].flags & STOP_AT)
        && !mua_rc_meets(mua_rc_of(b), mua_rc_of(c->cur[pg].b))) {
        return;
    }
    if (c->cls && c->n_grey_cur < MOY_UI_API_GREYS) {
        c->grey_cur[c->n_grey_cur++] = b;
    }
}

int mua_page_at(const moy_ui_stop_t *v, int n, int x, int y) {
    for (int i = n - 1; i >= 0; i--) {
        if ((v[i].flags & STOP_PAGE) && mua_inside(v[i].b, x, y)) {
            return i;
        }
    }
    return -1;
}

// The topmost page at (x, y) that scrolls across (`across`), or down: its
// stop's index, or -1.
static int page_on(moy_ui_ctx_t *c, const moy_ui_stop_t *v, int n, int x, int y, int across) {
    for (int i = n - 1; i >= 0; i--) {
        if ((v[i].flags & STOP_PAGE) && mua_inside(v[i].b, x, y)) {
            const moy_ui_keep_t *k = mua_keep_of(c, v[i].id);
            if ((k != NULL && (k->kd & MOY_UI_KD_X)) == (across != 0)) {
                return i;
            }
        }
    }
    return -1;
}

static void span_of(const moy_ui_stop_t *p, const moy_ui_keep_t *k, int32_t *content,
                    int32_t *extent);

// The topmost page at (x, y) along `across` (0 = down, 1 = across) that has
// room to scroll in `dir` (>0 toward end, <0 toward 0, 0 = any overflow);
// falls through a nested non-overflowing or edge-clamped view (such as a code
// block inside a scrolling chapter) to its enclosing scroll page.
static int page_scroll_at(moy_ui_ctx_t *c, const moy_ui_stop_t *v, int n,
                          int x, int y, int across, int dir) {
    int fallback = -1;
    for (int i = n - 1; i >= 0; i--) {
        if ((v[i].flags & STOP_PAGE) && mua_inside(v[i].b, x, y)) {
            const moy_ui_keep_t *k = mua_keep_of(c, v[i].id);
            if (k == NULL || ((k->kd & MOY_UI_KD_X) != 0) != (across != 0)) {
                continue;
            }
            if (fallback < 0) {
                fallback = i;
            }
            if (k->car) {
                continue;
            }
            int32_t content, extent;
            span_of(&v[i], k, &content, &extent);
            int32_t max_off = content - extent;
            if (max_off <= 0) {
                continue;
            }
            int32_t cur = (k->sc.flags & MOY_UI_SCROLL_GLIDE) ? k->sc.target : k->scroll;
            if (dir == 0 || (dir > 0 && cur < max_off) || (dir < 0 && cur > 0)) {
                return i;
            }
        }
    }
    return fallback;
}

static int overflows(const moy_ui_stop_t *p, const moy_ui_keep_t *k) {
    int32_t content, extent;
    span_of(p, k, &content, &extent);
    return content > extent;
}

// Whether the pointer is further than `far` from the stop it pressed.
static int left_press(const moy_ui_ctx_t *c, const moy_ui_stop_t *v, int n, int x, int y, int far) {
    for (int i = 0; i < n; i++) {
        if (v[i].id == c->press && !(v[i].flags & STOP_PAGE)) {
            const moy_ui_box_t b = v[i].b;
            return x < b.x - far || y < b.y - far || x >= b.x + b.w + far || y >= b.y + b.h + far;
        }
    }
    return 1;
}

int mua_gap(int a0, int a1, int b0, int b1) {
    int lo = a0 > b0 ? a0 : b0, hi = a1 < b1 ? a1 : b1;
    return lo < hi ? 0 : lo - hi;
}

// The gap across an arrow between spans a and b: 0 only where they overlap,
// so a stop that just touches f's edge (a row above or beside it, its edge on
// f's) is off to the side, not in line.
static int across_gap(int a0, int a1, int b0, int b1) {
    int g = mua_gap(a0, a1, b0, b1);
    return g == 0 && (a1 <= b0 || b1 <= a0) ? 1 : g;
}

// The nearest stop from `f` in direction `dir` (an arrow's bit), of page
// `pg`'s stops (NO_PAGE: any): the least gap along the arrow, then across
// it, then between the centres.
static int nearest_of(const moy_ui_stop_t *v, int n, const moy_ui_stop_t *f, int dir, int pg) {
    moy_ui_box_t a = f->b;
    int acx = 2 * a.x + a.w, acy = 2 * a.y + a.h;
    int best = -1;
    int32_t score = INT32_MAX;
    for (int i = 0; i < n; i++) {
        const moy_ui_stop_t *s = &v[i];
        if ((s->flags & STOP_PAGE) || s->id == f->id || (pg != NO_PAGE && s->page != pg)) {
            continue;
        }
        moy_ui_box_t b = s->b;
        int cx = 2 * b.x + b.w, cy = 2 * b.y + b.h;
        int along, across, off;
        if (dir == MOY_UI_B_DOWN || dir == MOY_UI_B_UP) {
            if (dir == MOY_UI_B_DOWN ? cy <= acy : cy >= acy) {
                continue;
            }
            along = dir == MOY_UI_B_DOWN ? b.y - (a.y + a.h) : a.y - (b.y + b.h);
            across = across_gap(a.x, a.x + a.w, b.x, b.x + b.w);
            off = cx > acx ? cx - acx : acx - cx;
        } else {
            if (dir == MOY_UI_B_RIGHT ? cx <= acx : cx >= acx) {
                continue;
            }
            along = dir == MOY_UI_B_RIGHT ? b.x - (a.x + a.w) : a.x - (b.x + b.w);
            across = across_gap(a.y, a.y + a.h, b.y, b.y + b.h);
            off = cy > acy ? cy - acy : acy - cy;
        }
        if (along < 0) {
            along = 0;
        }
        int32_t sc = (int32_t)along * 1024 + (int32_t)across * 2048 + off;
        if (across > 0) {
            sc += 1 << 24;          // a stop in line comes before one off to the side
        }
        if (sc < score) {
            score = sc;
            best = i;
        }
    }
    return best;
}

// The stop an arrow steps to from `f`: the nearest of f's page where that
// one lies out of the page's view (a row scrolled under what borders the
// page, which the step scrolls in), else the nearest of all.
static int nearest(const moy_ui_stop_t *v, int n, const moy_ui_stop_t *f, int dir) {
    if (f->page != NO_PAGE && f->page < n) {
        int t = nearest_of(v, n, f, dir, f->page);
        moy_ui_box_t b = t >= 0 ? v[t].b : (moy_ui_box_t){0, 0, 0, 0}, p = v[f->page].b;
        if (t >= 0 && (b.y < p.y || b.y + b.h > p.y + p.h || b.x < p.x || b.x + b.w > p.x + p.w)) {
            return t;
        }
    }
    return nearest_of(v, n, f, dir, NO_PAGE);
}

// Whether a step from stop `a` to stop `b` the way `dir` goes crosses stops
// the frame drew past its view and gave up (mua_beyond): `b` is no neighbour
// of `a`, and the stops between are the next frame's to keep.
static int gap_between(const moy_ui_stop_t *a, const moy_ui_stop_t *b, int dir) {
    return (dir & (MOY_UI_B_DOWN | MOY_UI_B_RIGHT)) ? b->gap : a->gap;
}

// The next or previous stop in call order, wrapping.
static int step_order(const moy_ui_stop_t *v, int n, int from, int back) {
    for (int k = 1; k <= n; k++) {
        int i = ((from + (back ? -k : k)) % n + n) % n;
        if (!(v[i].flags & STOP_PAGE)) {
            return i;
        }
    }
    return -1;
}

// -- kept state ----------------------------------------------------------------------

moy_ui_keep_t *mua_keep(moy_ui_ctx_t *c, uint32_t id, int kind) {
    moy_ui_keep_t *free_ = NULL;
    for (int i = 0; i < mua_kept_n(c); i++) {
        moy_ui_keep_t *k = mua_kept(c, i);
        if (k->id == id) {
            k->seen |= MOY_UI_SEEN_NOW;
            return k;
        }
        if (k->id == 0 && free_ == NULL) {
            free_ = k;
        }
    }
    if (!kind) {
        return NULL;
    }
    if (free_ == NULL && mua_kept_n(c) == MOY_UI_API_KEEP && kept_more(c)) {
        free_ = mua_kept(c, MOY_UI_API_KEEP);
    }
    if (free_ == NULL) {
        if (c->keep_lost < 0xff && c->keep_last != id) {
            c->keep_lost++;             // drawn with no kept state: said once (moy_ui_api_lost)
        }
        c->keep_last = id;
        return NULL;
    }
    memset(free_, 0, sizeof(*free_));
    free_->id = id;
    free_->kind = (uint8_t)kind;
    free_->seen = MOY_UI_SEEN_NOW;
    return free_;
}

moy_ui_keep_t *mua_keep_of(moy_ui_ctx_t *c, uint32_t id) {
    for (int i = 0; i < mua_kept_n(c); i++) {
        if (mua_kept(c, i)->id == id) {
            return mua_kept(c, i);
        }
    }
    return NULL;
}

// Scroll the page `p` stop holds so box `b` (as drawn last frame) shows.
// Scroll page p (stop index `page`) to show box b, keeping each group
// caption on it wholly in view or wholly out: a scroll down that would cut
// one at the page's top goes on past it, a scroll up brings it in, and a
// group's first row brings its caption. Where rows run on below what shows,
// the page's foot fades (mua_foot_fade): the box stands above that fade, as far
// as the rows go on.
// The span page `p`'s scroll ranges over: its rows' height (and the room a
// scroll into view past its rows keeps) and what shows of them, the page's
// stop, which a hint band at its foot has already given up (hints).
static void span_of(const moy_ui_stop_t *p, const moy_ui_keep_t *k, int32_t *content,
                    int32_t *extent) {
    *content = k->rows + (k->over > 0 ? k->over : 0);
    *extent = (k->kd & MOY_UI_KD_X) ? p->b.w : p->b.h;
}

// The page stop kept as `k` among the frame's stops, or NULL.
const moy_ui_stop_t *mua_page_of_keep(const moy_ui_stop_t *v, int n,
                                      const moy_ui_keep_t *k) {
    for (int i = 0; i < n; i++) {
        if (v[i].id == k->id && (v[i].flags & STOP_PAGE)) {
            return &v[i];
        }
    }
    return NULL;
}

// The row a placed table's key step lands on (`t` the table's stop as the
// last frame drew it), its rows' scroll aimed there at begin as the table's
// pass would aim it, so the frame's plan knows the move.
static void table_reveal(moy_ui_ctx_t *c, const moy_ui_stop_t *v, int n,
                         const moy_ui_stop_t *t) {
    moy_ui_keep_t *k = mua_keep_of(c, t->id);
    if (k == NULL || !(k->kd & MOY_UI_KD_TABLE) || k->rh <= 0 || k->car) {
        return;
    }
    const moy_ui_stop_t *p = mua_page_of_keep(v, n, k);
    if (p == NULL) {
        return;
    }
    int rh = k->rh, count = k->rows / rh;
    int cur = t->row + c->step_y;
    cur = cur >= count ? count - 1 : cur;
    cur = cur < 0 ? 0 : cur;
    int glide = (k->sc.flags & MOY_UI_SCROLL_GLIDE) != 0;
    int to = glide ? k->sc.target : k->scroll;
    int was = to;
    if (cur * rh < to) {
        to = cur * rh;
    } else if ((cur + 1) * rh > to + p->b.h) {
        to = (cur + 1) * rh - p->b.h;
    }
    if (to == was) {
        return;                         // the motion under way, if any, steps with every page's
    }
    int32_t offset = k->scroll;
    if (c->in[MOY_UI_IN_DT] <= 0) {
        int most = k->rows - p->b.h;
        to = to > most ? most : to;
        k->scroll = to < 0 ? 0 : to;
        moy_ui_scroll_land(&k->sc, &offset);
        return;
    }
    if (moy_ui_scroll_moving(&k->sc)) {
        // the motion under way takes this frame's step first, as every
        // page's does; the new glide takes its own with them
        moy_ui_scroll_tick(&k->sc, (float)c->in[MOY_UI_IN_DT], &offset, k->rows, p->b.h);
        k->scroll = offset;
    }
    moy_ui_scroll_glide_to(&k->sc, offset, to, 0, k->rows, p->b.h);
}

// Glide page `p`'s scroll to `to`: 1 where that moves it.
int mua_aim(moy_ui_keep_t *k, const moy_ui_stop_t *p, int32_t to) {
    int32_t content, extent;
    span_of(p, k, &content, &extent);
    moy_ui_scroll_glide_to(&k->sc, k->scroll, to, 0, content, extent);
    return moy_ui_scroll_moving(&k->sc);
}

// Scroll page `p` so box `b` (as drawn last frame) shows where the page's
// scroll is going (its glide's target while one is live): the glide aims
// there (aim). 1 where the target moved.
static int reveal(moy_ui_ctx_t *c, const moy_ui_stop_t *p, int page, moy_ui_box_t b) {
    moy_ui_keep_t *k = mua_keep_of(c, p->id);
    if (k == NULL) {
        return 0;
    }
    int32_t base = (k->sc.flags & MOY_UI_SCROLL_GLIDE) ? k->sc.target : k->scroll;
    int32_t to = base;
    int sh = (int)(base - k->scroll);        // the page's window, moved to where it is going
    int top = p->b.y + sh, bottom = p->b.y + p->b.h + sh, d = 0;
    int32_t more = k->rows - (base + p->b.h);       // the rows below what shows
    int fade = more > 0 ? FADE_H * c->fs : 0;
    if (b.y < top) {
        d = b.y - top;
    } else if (b.y + b.h > bottom - fade) {
        d = (b.y + b.h) - (bottom - fade);
        if (b.y + b.h <= bottom && d > more) {
            d = (int)more;                       // no further than the rows go
        }
    }
    if (d != 0) {
        int t = top + d;                // the page's top after, in this frame's pixels
        for (int i = 0; i < c->n_cap_prev; i++) {
            const moy_ui_cap_t *cp = &c->cap_prev[i];
            int cy = cp->y, ce = cp->y + cp->h;
            if (cp->page != page) {
                continue;
            }
            if (d > 0 && cy < t && t < ce && ce <= b.y) {
                t = ce;                 // down: past the caption, the row still in
            } else if (d < 0 && cy < t && (t < ce || (ce <= b.y && b.y - ce <= c->fs))
                       && b.y + b.h - cy <= p->b.h) {
                t = cy;                 // up: the caption in, with the row
            }
        }
        to += t - top;
        // a scroll down past a caption may go past the rows' end by as
        // much: the page keeps that room while the scroll stays there
        k->over = (int16_t)(d > 0 ? t - top - d : 0);
    }
    if (to < 0) {
        to = 0;
    }
    if (to == base) {
        return 0;
    }
    mua_aim(k, p, to);
    return 1;
}

// -- a frame -------------------------------------------------------------------------

static void floor_build(moy_ui_ctx_t *c, int p0, int n, int of);
static int floor_reach(moy_ui_ctx_t *c, int p0, int n, int base, int rh, int pic);

// A placed table's own stop (not its rows' view) among the frame's stops.
const moy_ui_stop_t *mua_table_of(const moy_ui_stop_t *v, int n, uint32_t id) {
    for (int i = 0; i < n; i++) {
        if (v[i].id == id && !(v[i].flags & STOP_PAGE)) {
            return &v[i];
        }
    }
    return NULL;
}

int mua_same_box(moy_ui_box_t a, moy_ui_box_t b) {
    return a.x == b.x && a.y == b.y && a.w == b.w && a.h == b.h;
}

// The innermost page holding the last frame's stop `ts` (the table or the
// text view kept as `t`) that may be R around it: drawn under its gen with
// no picture of no gen, its own scroll still.
static moy_ui_keep_t *view_holder(moy_ui_ctx_t *c, const moy_ui_stop_t *v, int n,
                                  const moy_ui_keep_t *t, const moy_ui_stop_t *ts) {
    if (ts == NULL) {
        return NULL;
    }
    int ti = (int)(ts - v);
    moy_ui_keep_t *got = NULL;
    int32_t area = 0;
    for (int i = 0; i < mua_kept_n(c); i++) {
        moy_ui_keep_t *k = mua_kept(c, i);
        if (k->id == 0 || k == t || (k->kd & (MOY_UI_KD_PAGE | MOY_UI_KD_TABLE)) != MOY_UI_KD_PAGE
            || (k->kd & (MOY_UI_KD_DRAWN | MOY_UI_KD_GEN | MOY_UI_KD_BAD))
                   != (MOY_UI_KD_DRAWN | MOY_UI_KD_GEN)
            || k->scroll != k->drawn || moy_ui_scroll_moving(&k->sc) || ti < k->s0
            || ti >= k->s0 + k->sn) {
            continue;
        }
        const moy_ui_stop_t *p = mua_page_of_keep(v, n, k);
        int32_t a = p != NULL ? (int32_t)p->b.w * p->b.h : 0;
        if (p != NULL && (got == NULL || a < area)) {
            got = k;
            area = a;
        }
    }
    return got;
}

// Rows y0..y1 of the carried table's view inside R (sh.in) join the floor,
// as whole rows from `base` (`rh` high), so a part lies in one rect of the
// floor or in none.
static void in_rows(moy_ui_ctx_t *c, int y0, int y1, int base, int rh);

// The frame begin just resolved, as a shift frame (docs/scroll_and_text_
// 2026-10.md §3.3): which page R it moves and by how much, where the input
// it applied and the last pass license one. `owed` the last pass owed this
// frame, `mua_over` it drew something over its page, `flags` begin's.
static void dialog_plan(moy_ui_ctx_t *c, int owed, int same);

static void shift_plan(moy_ui_ctx_t *c, int owed, int over) {
    c->sh.plan = MOY_UI_SHIFT_NONE;
    c->sh.id = 0;
    c->sh.rows = c->sh.pics = 0;
    c->sh.dlg = 0;
    c->sh.in_id = 0;
    c->sh.in_dy = 0;
    c->sh.in_tv = 0;
    c->sh.view = 0;
    c->sh.over.w = 0;
    int p = c->in[MOY_UI_IN_PTR];
    int live = p & MOY_UI_P_LIVE, held = live && (p & MOY_UI_P_HELD);
    if (c->modal) {
        dialog_plan(c, owed, c->alike);
        return;
    }

    // a press, an activation, a stepped value, a hover, an overlay: whole.
    // A press that went down on no stop and rests over none (`hover_off`:
    // a finger on a text view's rows, placing its caret) marks nothing
    // while held or let go: the rows the input changes are the floor's.
    // Enter in a field activates it, and its row is the floor's (typed_box).
    int bare = c->hover_off;
    int act = c->act && !(c->typed_box.w > 0 && c->act == c->focus);
    if (!c->alike || owed || over || c->modal || c->pop.prev.w > 0 || c->pop.gone || act
        || c->step_x || c->tab_step || ((p & MOY_UI_P_EDGE) && !bare) || (live && !held && !bare)
        || (held && c->gesture != 2 && !bare) || (p & MOY_UI_P_MIDDLE)) {
        return;
    }
    const moy_ui_stop_t *v = c->prev;
    int n = c->n_prev;
    // the one page whose scroll moved, else (a rows frame) the largest page
    // that may be R
    moy_ui_keep_t *r = NULL;
    int moved = 0;
    int32_t area = -1;
    moy_ui_keep_t *best = NULL;
    for (int i = 0; i < mua_kept_n(c); i++) {
        moy_ui_keep_t *k = mua_kept(c, i);
        if (k->id == 0 || !(k->kd & MOY_UI_KD_PAGE)) {
            continue;
        }
        if (k->scroll != k->drawn) {
            moved++;
            r = k;
        }
        int ok = (k->kd & (MOY_UI_KD_DRAWN | MOY_UI_KD_GEN | MOY_UI_KD_BAD | MOY_UI_KD_AT))
                 == (MOY_UI_KD_DRAWN | MOY_UI_KD_GEN);
        const moy_ui_stop_t *ps = ok ? mua_page_of_keep(v, n, k) : NULL;
        if (ps != NULL && (int32_t)ps->b.w * ps->b.h > area) {
            area = (int32_t)ps->b.w * ps->b.h;
            best = k;
        }
    }
    if (moved > 1) {
        return;
    }
    // The table carrying its rows, moved or not, inside the page that holds
    // it: that page is R, the table's move inside it (the page's placed
    // stops lie still, so they are no bar), where it is the page R would be
    moy_ui_keep_t *in = NULL;
    moy_ui_keep_t *t = c->tc.id ? mua_keep_of(c, c->tc.id) : NULL;
    if (t != NULL && (t->kd & MOY_UI_KD_TABLE) && (r == NULL || r == t)) {
        moy_ui_keep_t *h = view_holder(c, v, n, t, mua_table_of(v, n, t->id));
        const moy_ui_stop_t *hp = h != NULL ? mua_page_of_keep(v, n, h) : NULL;
        const moy_ui_stop_t *bp = best != NULL ? mua_page_of_keep(v, n, best) : NULL;
        if (hp != NULL && (r == t || bp == NULL || (int32_t)hp->b.w * hp->b.h >= area)) {
            in = t;
            r = h;
        }
    }
    // A text view (a page of rows `rh` high, not a table's) that moved, or
    // the page a rows frame would take, inside the page that holds it: that
    // page is R and the view moves inside it, so the stops placed round the
    // view keep their pixels
    moy_ui_keep_t *tv = r != NULL ? r : best;
    if (in == NULL && tv != NULL && !(tv->kd & MOY_UI_KD_TABLE) && tv->rh > 0
        && (tv->kd & (MOY_UI_KD_DRAWN | MOY_UI_KD_GEN | MOY_UI_KD_BAD | MOY_UI_KD_AT))
               == (MOY_UI_KD_DRAWN | MOY_UI_KD_GEN)) {
        moy_ui_keep_t *h = view_holder(c, v, n, tv, mua_page_of_keep(v, n, tv));
        if (h != NULL && mua_page_of_keep(v, n, h) != NULL) {
            in = tv;
            r = h;
        }
    }
    if (r == NULL) {
        r = best;
    }
    if (r == NULL || (r->kd & (MOY_UI_KD_DRAWN | MOY_UI_KD_GEN | MOY_UI_KD_BAD
                               | (in != NULL ? 0 : MOY_UI_KD_AT)))
                         != (MOY_UI_KD_DRAWN | MOY_UI_KD_GEN)) {
        return;
    }
    uint32_t mover = in != NULL ? in->id : r->id;
    if (held && c->gesture == 2 && c->drag_page != mover && moved) {
        return;                         // a drag of another page (one that moves none changes nothing)
    }
    int table = (r->kd & MOY_UI_KD_TABLE) != 0;
    if (c->step_y && !((table || in != NULL) && c->focus == mover)) {
        return;                         // a row step but a placed table's on its own rows
    }
    const moy_ui_stop_t *rp = mua_page_of_keep(v, n, r);
    int dy = (int)(r->drawn - r->scroll);
    if (rp == NULL || rp->b.w <= 0 || rp->b.h <= 0 || (dy < 0 ? -dy : dy) >= rp->b.h
        || r->s0 + r->sn > n) {
        return;
    }
    if (live && !held && dy
        && mark_at(v, n, c->in[MOY_UI_IN_X], c->in[MOY_UI_IN_Y] - dy) >= 0) {
        return;                         // the move slides a marked stop under the pointer: its hover mark
    }
    const moy_ui_stop_t *ip = NULL;
    int idy = 0;
    if (in != NULL) {
        ip = mua_page_of_keep(v, n, in);
        idy = (int)(in->drawn - in->scroll);
        if (ip == NULL || in->rh <= 0 || (idy < 0 ? -idy : idy) >= ip->b.h) {
            return;
        }
        if (live && !held && idy && mua_inside(ip->b, c->in[MOY_UI_IN_X], c->in[MOY_UI_IN_Y])
            && mark_at(v, n, c->in[MOY_UI_IN_X], c->in[MOY_UI_IN_Y] - idy) >= 0) {
            return;                     // the move slides a stop under the pointer
        }
        c->sh.in_id = in->id;
        c->sh.in = ip->b;
        c->sh.in_dy = (int16_t)idy;
        c->sh.in_tv = !(in->kd & MOY_UI_KD_TABLE);
    }
    c->sh.id = r->id;
    c->sh.r = rp->b;
    c->sh.dy = (int16_t)dy;
    c->sh.head = 0;
    c->fl.early = 0;
    // the floor this input asks for, as R's opening will build it: where it
    // is most of R, moving the rest costs more than it saves
    c->fl.n = 0;
    const moy_ui_stop_t *tp = table ? mua_table_of(v, n, r->id) : NULL;
    if (table && (tp == NULL || r->rh <= 0)) {
        c->sh.in_id = 0;
        return;
    }
    int pic = tp != NULL && (tp->flags & STOP_PIC);
    if (in != NULL) {
        // the page's floor, then the table's inside it, as its pass finds them
        floor_build(c, r->s0, r->sn, rp->b.y + rp->b.h);
        const moy_ui_stop_t *ts = mua_table_of(v, n, in->id);
        if (ts != NULL) {
            int count = in->rows / in->rh, now = ts->row;
            int mark = (ts->st & MOY_UI_ST_FOCUS) != 0, will = c->focus == in->id && !c->elsewhere;
            if (c->step_y && now >= 0) {
                now += c->step_y;
                now = now >= count ? count - 1 : now;
                now = now < 0 ? 0 : now;
            }
            mua_table_in_floor(c, ip->b.y - in->scroll, in->rh, ts->row, mark, now, will,
                               rp->b.y + rp->b.h);
        }
    } else if (tp != NULL) {
        // the rows the step lands on, as the table's pass will find them
        int count = r->rows / r->rh, now = tp->row;
        int mark = (tp->st & MOY_UI_ST_FOCUS) != 0, will = c->focus == r->id && !c->elsewhere;
        if (c->step_y && now >= 0) {
            now += c->step_y;
            now = now >= count ? count - 1 : now;
            now = now < 0 ? 0 : now;
        }
        mua_table_floor(c, rp->b.y - r->scroll, r->rh, tp->row, mark, now, will, pic,
                        rp->b.y + rp->b.h);
    } else {
        floor_build(c, r->s0, r->sn, rp->b.y + rp->b.h);
    }
    int32_t rows = 0;
    for (int i = 0; i < c->fl.n; i++) {
        rows += c->fl.box[i].h;
    }
    // the rows of R's pictures, where they lie this frame, the floor leaves
    // undrawn: what the move saves beyond plain rows (moy_ui_api_shift_plan)
    int32_t pics = 0;
    int top = rp->b.y, foot = rp->b.y + rp->b.h;
    if (pic) {
        pics = rp->b.h - rows;      // a picture on every row
    }
    for (int i = r->s0; i < r->s0 + r->sn; i++) {
        if ((v[i].flags & (STOP_PIC | STOP_GEN)) != (STOP_PIC | STOP_GEN)) {
            continue;               // (a picture with no gen draws again)
        }
        int y0 = v[i].b.y + dy, y1 = y0 + v[i].b.h;
        y0 = y0 < top ? top : y0;
        y1 = y1 > foot ? foot : y1;
        int out = y1 - y0;
        for (int k = 0; k < c->fl.n && out > 0; k++) {
            int a = c->fl.box[k].y > y0 ? c->fl.box[k].y : y0;
            int b = c->fl.box[k].y + c->fl.box[k].h < y1 ? c->fl.box[k].y + c->fl.box[k].h : y1;
            out -= b > a ? b - a : 0;
        }
        pics += out > 0 ? out : 0;
    }
    // a stop drawn before R opens draws its part of R through the floor,
    // which is then the pass's from its start (floor_reach)
    if (!c->fl.early) {
        c->fl.n = 0;
        c->fl.pend = 0;
    }
    if (rows * 5 > (int32_t)rp->b.h * 3) {
        c->fl.n = 0;
        c->fl.pend = 0;
        c->fl.early = 0;
        c->sh.in_id = 0;
        return;
    }
    c->sh.rows = (int16_t)rows;
    c->sh.pics = (int16_t)(pics > 32767 ? 32767 : pics);
    c->sh.plan = dy || idy ? MOY_UI_SHIFT_MOVE : MOY_UI_SHIFT_ROWS;
}

// The frame begin just resolved under a dialog, as a dialog's rows frame:
// the last frame's dialog stood over a held page under its app's gen with
// nothing over it, and this frame's input typed into its field or moved its
// focus and nothing else. R is its card and the drop under it; the floor,
// built now and kept for the dialog's opening, the rows of the stops whose
// marks change and of the field typed into, every one inside the card's
// safe band (the rows its rounded corners leave whole: a corner or the drop
// drawn again would blend over itself).
static void dialog_plan(moy_ui_ctx_t *c, int owed, int same) {
    int p = c->in[MOY_UI_IN_PTR];
    if (!same || owed || !c->dw.ok || c->pop.prev.w > 0 || c->pop.gone || c->act || c->step_x
        || c->step_y || (p & (MOY_UI_P_LIVE | MOY_UI_P_EDGE | MOY_UI_P_MIDDLE))) {
        return;
    }
    for (int i = 0; i < mua_kept_n(c); i++) {
        const moy_ui_keep_t *k = mua_kept(c, i);
        if (k->id && (k->kd & MOY_UI_KD_PAGE) && k->scroll != k->drawn) {
            return;                     // its body scrolled
        }
    }
    moy_ui_box_t card = c->dw.card;
    int rad = moy_ui_modal_round(c->fs, c->cls);
    c->sh.r = (moy_ui_box_t){card.x, card.y, card.w, (int16_t)(card.h + MOY_UI_DROP * c->fs)};
    c->dlg.s0 = (int16_t)(card.y + rad);
    c->dlg.s1 = (int16_t)(card.y + card.h - rad);
    c->sh.dy = 0;
    c->sh.head = 0;
    c->fl.n = 0;
    c->fl.lost = 0;
    floor_build(c, 0, c->n_prev, card.y + card.h);
    int32_t rows = 0;
    int ok = !c->fl.lost;
    for (int i = 0; i < c->fl.n && ok; i++) {
        ok = c->fl.box[i].y >= c->dlg.s0 && c->fl.box[i].y + c->fl.box[i].h <= c->dlg.s1;
        rows += c->fl.box[i].h;
    }
    c->fl.pend = 0;                     // the card is the floor's ground: it draws first
    if (!ok) {
        c->fl.n = 0;
        return;
    }
    c->sh.id = c->dw.id;
    c->sh.rows = (int16_t)rows;
    c->sh.pics = 0;
    c->sh.dlg = 1;
    c->sh.plan = MOY_UI_SHIFT_ROWS;
}

// The keys entering the page from a side (moy_ui_api_enter): focus on its stop nearest that
// side, of the stops the last frame drew (a page that drew none keeps the first one drawn).
static void enter_land(moy_ui_ctx_t *c) {
    int best = -1;
    int32_t score = 0;
    for (int i = 0; i < c->n_prev; i++) {
        const moy_ui_stop_t *s = &c->prev[i];
        if (s->flags & STOP_PAGE) {
            continue;
        }
        moy_ui_box_t b = s->b;
        int32_t sc;
        switch (c->enter) {
        case MOY_UI_EDGE_DOWN:          // its first stop: the topmost, the leftmost of those
            sc = -((int32_t)b.y * 4096 + b.x);
            break;
        case MOY_UI_EDGE_UP:            // its last: the lowest, the leftmost of those
            sc = (int32_t)(b.y + b.h) * 4096 - b.x;
            break;
        case MOY_UI_EDGE_LEFT:          // from its right: the rightmost, the topmost of those
            sc = (int32_t)(b.x + b.w) * 4096 - b.y;
            break;
        default:                        // from its left: the leftmost, the topmost of those
            sc = -((int32_t)b.x * 4096 + b.y);
            break;
        }
        if (best < 0 || sc > score) {
            best = i;
            score = sc;
        }
    }
    if (best < 0) {
        c->focus = 0;
        return;
    }
    c->focus = c->prev[best].id;
    c->focus_box = c->prev[best].b;
    c->focus_name[0] = 0;
    c->reveal = 1;
    c->jump = 1;
}

// Focus on an id stops `v` (n of them) do not hold passes to the one of them nearest where it
// drew, which the next begin keeps in view for keys, else to none: the index it lands on, -1 none.
static int focus_pass(moy_ui_ctx_t *c, const moy_ui_stop_t *v, int n) {
    int best = -1;
    int32_t bd = INT32_MAX;
    moy_ui_box_t a = c->focus_box;
    for (int i = 0; i < n; i++) {
        if (v[i].flags & STOP_PAGE) {
            continue;
        }
        int dx = (2 * v[i].b.x + v[i].b.w) - (2 * a.x + a.w);
        int dy = (2 * v[i].b.y + v[i].b.h) - (2 * a.y + a.h);
        int32_t d = (dx < 0 ? -dx : dx) + (dy < 0 ? -dy : dy);
        if (d < bd) {
            bd = d;
            best = i;
        }
    }
    if (best < 0) {
        c->focus = 0;
        return -1;
    }
    c->focus = v[best].id;
    c->focus_box = v[best].b;
    c->focus_name[0] = 0;
    if (moy_ui_input() != MOY_UI_INPUT_TOUCH) {
        c->reveal = 1;              // (a finger shows no focus: the page stays where it is)
    }
    return best;
}

// What a pass over the page builds from nothing: its row cursor, its nests and cells, the
// input its stops take, and what its draws note for the host (the floor, the kept table, the
// band, the bar it lends). A frame's begin clears it before it reads the input, and a page that
// runs its pass again in the frame (moy_ui_api_page_again) clears it after the first.
static void pass_clear(moy_ui_ctx_t *c) {
    c->tp.id = 0;                       // the parts a last frame left open are done
    c->tp.open = 0;
    c->tp.keep = 0;
    c->scope = 0;
    c->y = c->grp_end = 0;
    c->scroll = 0;
    c->has_at = 0;
    c->page_keep = -1;
    c->page_stop = NO_PAGE;
    c->act = 0;
    c->keys = 0;
    c->edge = 0;
    c->step_x = c->step_y = 0;
    c->dup = 0;
    c->lost = c->keep_lost = 0;
    c->keep_last = 0;
    c->grp_open = c->grp_n = c->grp_any = 0;
    c->icon_slot = c->icon_glyph = c->row_slot = c->row_glyph = -1;
    c->icon_pic = c->row_pic = 0;
    c->n_nest = 0;
    c->grid_open = 0;
    c->fin_on = 0;
    c->card_slot = c->card_glyph = c->card_blank = c->card_blank_glyph = -1;
    c->card_lead = c->card_lead_glyph = -1;
    c->card_tone = 0;
    c->spread.cols = 0;
    c->spread.foot = c->spread.top = c->spread.margin = 0;
    c->txt.lines = c->txt.centre = c->txt.tone = c->txt.scale = 0;
    c->txt.w = 0;
    c->txt.role = -1;
    c->dlg.pick = -1;
    c->typed = 0;
    c->paste_n = 0;
    c->pop.card.w = 0;
    c->pop.gone = 0;
    c->pop.id = 0;
    c->pop.hide = 0;
    c->pa_box.w = 0;
    c->pa_st = 0;
    c->pa_none = 0;
    c->sp_n = 0;
    c->sp_pn = 0;
    c->sp_cut = 0;
    c->sp_cur = -1;
    c->sp_was = c->sp_held;
    c->sp_held = 0;
    c->dlg.id = 0;
    c->dlg.held = 0;
    c->typed_box.w = 0;
    c->hint_band.h = 0;
    c->over_band.w = 0;
    c->cut_on = 0;
    c->tip_at.w = 0;
    c->tip_shown = 0;
    c->grey_at.w = 0;
    c->way_was = c->way_on;
    c->way_on = 0;
    memcpy(c->title_was, c->page_title, sizeof(c->title_was));
    if (!moy_ui_api_peek(c)) {
        c->page_title[0] = 0;
    }
    c->kf.k = 0;                        // (a host's begin says what its canvas keeps)
    c->kf.n = c->kf.i = c->kf.copy = c->kf.took = c->kf.ci = 0;
    c->kf.held = MOY_UI_KF_HELD;
    c->pieced = (uint8_t)((c->pieced & 1) << 1);
    c->fl.top = c->fl.mute = 0;
    c->fl.on = c->fl.stage = c->fl.n = c->fl.unlike = c->fl.dirty = c->fl.susp = 0;
    c->fl.lost = c->at_last = c->fl.cast = c->fl.early = 0;
    c->fl.loose = (moy_ui_box_t){0, 0, 0, 0};
    c->pic_clip = (moy_ui_box_t){0, 0, 0, 0};
    c->pic_tbl = 0;
    c->fl.pend = 0;
    c->step_rev = 0;
}

int moy_ui_api_begin(moy_ui_ctx_t *c, const int32_t *in, moy_ui_box_t surface, int flags,
                     int fs) {
    static const int32_t none[MOY_UI_IN_LEN] = {0};
    if (in == NULL) {
        in = none;
    }
    c->inst->dims |= MOY_UI_DIMS_BEGUN;
    int was_held = (c->last_ptr & MOY_UI_P_LIVE) && (c->last_ptr & MOY_UI_P_HELD);
    memcpy(c->in, in, sizeof(c->in));
    kept_turn(c);
    if (!c->pan.peeked) {
        c->focus_shown = moy_ui_api_peek(c) ? c->focus : 0;
    }
    stops_turn(c);
    c->bey_pg = NO_PAGE;
    c->bey_gap = 0;
    memcpy(c->bey_was, c->bey_ids, sizeof(c->bey_was));
    memset(c->bey_ids, 0, sizeof(c->bey_ids));
    c->twin_prev = c->twin_cur;
    c->twin_cur.w = 0;
    c->twin_next = c->twin_hit = 0;
    memcpy(c->grey_prev, c->grey_cur, c->n_grey_cur * sizeof(moy_ui_box_t));
    c->n_grey_prev = c->n_grey_cur;
    c->n_grey_cur = 0;
    memcpy(c->deck_prev, c->deck_cur, c->n_deck_cur * sizeof(moy_ui_deck_t));
    c->n_deck_prev = c->n_deck_cur;
    c->n_deck_cur = 0;
    memcpy(c->cap_prev, c->cap_cur, c->n_cap_cur * sizeof(moy_ui_cap_t));
    c->n_cap_prev = c->n_cap_cur;
    c->n_cap_cur = 0;
    c->surface = surface;
    c->page = surface;
    c->wide_x = surface.x;
    c->wide_w = surface.w;
    c->page_new = 0;
    c->cls = (uint8_t)((flags & MOY_UI_DESK) ? 1 : 0);
    c->win = (uint8_t)((flags & MOY_UI_WINDOW) ? 1 : (flags & MOY_UI_PANEL) ? 2 : 0);
    c->elsewhere = (uint8_t)((flags & MOY_UI_ELSEWHERE) ? 1 : 0);
    c->tap = (uint8_t)((flags & MOY_UI_TAP) ? 1 : 0);
    c->tap_row = 0;
    c->large = c->still = c->dlg.ctl = 0;
    if (c->elsewhere) {
        // the keys another surface's (the shell's bar): no stop holds focus, and the one that
        // held it takes it back when they come back while it still draws
        if (c->focus) {
            c->away = c->focus;
        }
        c->focus = 0;
    } else if (c->away) {
        int i = c->focus == 0 ? mua_find(c->prev, c->n_prev, c->away) : -1;
        if (i >= 0) {
            c->focus = c->away;
            c->focus_box = c->prev[i].b;
            c->focus_name[0] = 0;
        }
        c->away = 0;
    }
    c->app = (uint8_t)((flags >> MOY_UI_APP_SHIFT) & 0xff);
    if (flags & MOY_UI_KEY_EDGE) {
        c->last_key = c->last_typed = 0;    // whatever came before, this key is a press
    }
    c->fs = (uint8_t)(fs > 0 ? fs : 1);
    int settled = 1;
    int owed_last = c->owe;
    int over_last = c->fl.dirty;
    c->host.drew_over = (uint8_t)(over_last != 0);
    int moved = 0;
    int dt = in[MOY_UI_IN_DT];
    c->clock += dt > 0 ? dt : 0;
    // the dialog the last frame drew, for this frame's plan, and the frames
    // it has stood as it is
    int dw = c->dlg.id != 0 && c->dlg.held && !c->fl.top && !c->fl.mute;
    int stood = dw && c->dw.n > 0 && c->dlg.id == c->dw.id && mua_same_box(c->dlg.card, c->dw.card)
                && c->dlg.gen == c->dw.gen && c->dlg.btn == c->dw.btn;
    c->dw.n = (uint8_t)(!dw ? 0 : stood ? (c->dw.n < 255 ? c->dw.n + 1 : 255) : 1);
    c->dw.ok = (uint8_t)dw;
    c->dw.id = c->dlg.id;
    c->dw.card = c->dlg.card;
    c->dw.gen = c->dlg.gen;
    c->dw.btn = c->dlg.btn;
    c->pop.prev = c->pop.card;
    mua_lent_drop(c);                   // a first frame's card its pass never closed
    pass_clear(c);
    c->lost = c->spill_gone;            // the last frame's stops, gone with its spill
    c->spill_gone = 0;
    if (c->enter && !c->elsewhere) {
        enter_land(c);
    }
    c->pk = c->pick;                    // a secondary press's row or card, this frame's
    c->pk_x = c->pick_x;
    c->pk_y = c->pick_y;
    c->pick = 0;
    c->enter = 0;
    c->kv = c->kv_next & 0x7f;          // the key view PgUp and PgDn page this frame
    c->kv_next = c->kv_n = 0;
    c->owe = 0;
    uint32_t focus0 = c->focus;
    moy_ui_stop_t *v = c->prev;
    int n = c->n_prev;

    // A dialog drawn last frame takes the input: only its stops are kept.
    uint32_t open_on = c->dlg.open;
    c->dlg.open = 0;
    c->modal = 0;
    for (int i = 0; i < n && !c->modal; i++) {
        c->modal = (v[i].flags & STOP_MODAL) != 0;
    }
    if (c->modal) {
        uint8_t to[MOY_UI_API_STOPS];
        int k = 0;
        for (int i = 0; i < n; i++) {
            to[i] = NO_PAGE;
            if (v[i].flags & STOP_MODAL) {
                to[i] = (uint8_t)k;
                v[k] = v[i];
                v[k].page = v[k].page < n ? to[v[k].page] : NO_PAGE;
                k++;
            }
        }
        n = c->n_prev = (uint8_t)k;
        if (!c->elsewhere && (c->focus == 0 || mua_find(v, n, c->focus) < 0)) {
            if (c->focus && !c->modal_from) {
                c->modal_from = c->focus;
            }
            int first = open_on ? mua_find(v, n, open_on) : -1;
            for (int i = 0; i < n && first < 0; i++) {
                if (!(v[i].flags & (STOP_PAGE | STOP_DLG_BTN))) {
                    first = i;
                }
            }
            for (int i = 0; i < n && first < 0; i++) {
                if (!(v[i].flags & STOP_PAGE)) {
                    first = i;
                }
            }
            if (first >= 0) {
                c->focus = v[first].id;
                c->focus_box = v[first].b;
                c->focus_name[0] = 0;
            }
        }
    } else if (c->modal_from) {
        // the focus a dialog took comes back when it closes, unless the keys
        // are another surface's now
        if (!c->elsewhere && (c->focus == 0 || mua_find(v, n, c->focus) < 0)) {
            int i = mua_find(v, n, c->modal_from);
            if (i >= 0) {
                c->focus = v[i].id;
                c->focus_box = v[i].b;
                c->focus_name[0] = 0;
            }
        }
        c->modal_from = 0;
    }

    // Focus on an id no longer drawn passes to the nearest stop -- but for one an app just moved
    // it onto that the last frame drew past its view (mua_beyond), and so recorded no stop of:
    // this frame records it, focused
    int fi = c->focus ? mua_find(v, n, c->focus) : -1;
    int ahead = c->focus_new;
    c->focus_new = 0;
    if (c->focus && fi < 0 && !ahead) {
        fi = focus_pass(c, v, n);
    }

    // The keys, over the focused stop.
    int pressed = in[MOY_UI_IN_BTNP];
    int key = in[MOY_UI_IN_KEY];
    int tab = key == MOY_UI_KEY_TAB && c->last_key != MOY_UI_KEY_TAB;
    if (c->modal && c->pop.prev.w > 0
        && ((key == MOY_UI_KEY_ESC && c->last_key != key) || c->pop.back)) {
        c->pop.gone = 1;            // Esc or the host's back dismisses a popover
        settled = 0;
    }
    c->pop.back = 0;
    int qe = key == c->last_key ? 0 : (key | 0x20) == 'q' ? -1 : (key | 0x20) == 'e' ? 1 : 0;
    // a pad's shoulders, which type nothing: the tab keys in a field's edit too
    int lr = pressed & MOY_UI_B_L ? -1 : pressed & MOY_UI_B_R ? 1 : 0;
    c->page_y = (int8_t)(key == c->last_key ? 0 : key == MOY_UI_KEY_PGDN ? 1
                         : key == MOY_UI_KEY_PGUP ? -1 : 0);
    int ends = key == c->last_key ? 0 : key == MOY_UI_KEY_END ? 1 : key == MOY_UI_KEY_HOME ? -1 : 0;
    // PgUp and PgDn page the text view with keys where one drew last frame,
    // else they step the focused list or page of stops a view at a time
    int pg = c->kv ? 0 : c->page_y;
    c->last_key = key;
    const moy_ui_stop_t *f = fi >= 0 ? &v[fi] : NULL;
    // A field's edit lasts while the field is drawn (its record); a cancel
    // taken over the frame drawn last ends the focused field's edit, giving
    // it the text the edit began from this pass, and focus stays on it.
    moy_ui_keep_t *fk = f != NULL && (f->flags & STOP_FIELD) ? mua_keep_of(c, f->id) : NULL;
    fk = fk != NULL && fk->kind == MOY_UI_KEEP_FIELD ? fk : NULL;
    if (fk != NULL && fk->cancel) {
        fk->cancel = fk->live ? 2 : 0;  // 2: this pass's field fk->id takes its text back
        fk->edit = 0;
        settled = 0;
    }
    int off = f == NULL || (f->flags & STOP_HOLD)
              || (f->page != NO_PAGE && f->page < n && (v[f->page].flags & STOP_NAV_OFF));
    // a focused field is a stop the keys move past; they type in it while its edit is open
    int field = f != NULL && mua_field_types(f, fk);
    // Q and E step the tabs wherever the keys do not type or belong to a
    // part of the app's, or to a dialog or a popover over the page
    c->tab_step = (int8_t)(c->modal || c->elsewhere || (f != NULL && (f->flags & STOP_HOLD)) ? 0
                           : lr ? lr : field ? 0 : qe);
    c->typed_n = 0;
    // a typed Enter on a field whose edit is closed opens it, as `run` does
    int enter = f != NULL && (f->flags & STOP_FIELD) && !field && (key == 13 || key == 10)
                && key != c->last_typed;
    if (!field && fk != NULL && key == 0x1A && key != c->last_typed) {
        c->typed = key;             // Ctrl+Z on a field whose edit a cancel ended: the typing back
    } else if (field && key != c->last_typed && key != 0 && key != MOY_UI_KEY_TAB && key < 0x100) {
        c->typed = key;             // a typed key, once per press
        c->typed_n = 1;
        c->keys = 1;
        settled = 0;
    }
    c->last_typed = key;
    int krep = in[MOY_UI_IN_KEYREP];
    int kbyte = krep & 0xFFFF, kn = (krep >> 16) & 0xFF;
    if (field && kn && (kbyte == 8 || kbyte == 127 || (kbyte >= 32 && kbyte < 127))
        && (c->typed == 0 || c->typed == kbyte)) {
        c->typed = kbyte;           // a held key types again: a step, never Enter
        c->typed_n += kn;
        c->keys = 1;
        settled = 0;
    }
    if (field && c->typed) {
        c->typed_box = f->b;        // its row joins a shift frame's floor
    }
    // the secret field's character the on-screen keyboard typed: plain until
    // its clock runs out; the next key typed takes the keyboard's mark
    c->peek_ms = (uint16_t)(dt > 0 && dt < c->peek_ms ? c->peek_ms - dt : 0);
    int glass = key != 0 && key == c->glass_key;
    if (key != 0) {
        c->glass_key = 0;
    }
    if (field && glass && c->typed >= 32 && c->typed < 127 && f->id == c->secret && !c->show_secret
        && dt > 0) {
        c->peek = f->id;
        c->peek_at = MOY_UI_PEEK_NONE;
        c->peek_ms = MOY_UI_PEEK_MS;
    }
    int carry_x = c->carry_x, carry_y = c->carry_y;
    c->carry_x = c->carry_y = 0;
    if (c->walk && !ends && !c->page_y && !in[MOY_UI_IN_BTNP]) {
        ends = c->walk;                 // Home or End still on its way past the stops drawn
    }
    c->walk = 0;
    // PgUp or PgDn still owed the steps the last frame had no stops for: the stops it asked
    // past the view (mua_beyond's reach) are this frame's to take
    int pwalk = 0;
    if (c->pwalk && !ends && !pg && !in[MOY_UI_IN_BTNP]) {
        pwalk = c->pwalk;
        pg = pwalk < 0 ? -1 : 1;
    }
    c->pwalk = 0;
    c->reach = 0;
    if (!off) {
        // the steps each direction makes: its press edge, its repeats and
        // the steps last frame's roll had no stop for yet, which a step the
        // other way drops
        uint32_t rw = (uint32_t)in[MOY_UI_IN_REP];
        int sx = ((pressed & MOY_UI_B_RIGHT) ? 1 : 0) + (int)((rw >> 8) & 0xFFu)
                 - ((pressed & MOY_UI_B_LEFT) ? 1 : 0) - (int)(rw & 0xFFu);
        int sy = ((pressed & MOY_UI_B_DOWN) ? 1 : 0) + (int)((rw >> 24) & 0xFFu)
                 - ((pressed & MOY_UI_B_UP) ? 1 : 0) - (int)((rw >> 16) & 0xFFu);
        carry_x = (sx > 0 && carry_x < 0) || (sx < 0 && carry_x > 0) ? 0 : carry_x;
        carry_y = (sy > 0 && carry_y < 0) || (sy < 0 && carry_y > 0) ? 0 : carry_y;
        sx += carry_x;
        sy += carry_y;
        int dir = (sx < 0 ? MOY_UI_B_LEFT : sx > 0 ? MOY_UI_B_RIGHT : 0)
                  | (sy < 0 ? MOY_UI_B_UP : sy > 0 ? MOY_UI_B_DOWN : 0);
        const moy_ui_keep_t *fck = f != NULL ? mua_keep_of(c, f->id) : NULL;
        if (fck != NULL && (fck->car == MOY_UI_LOOK_CAROUSEL || fck->car == MOY_UI_LOOK_DESK)) {
            // a carousel's: the wheel's notches, across or down, step it as its arrows do
            sx += in[MOY_UI_IN_WHEEL_X] + in[MOY_UI_IN_WHEEL_Y];
            dir = (dir & ~(MOY_UI_B_LEFT | MOY_UI_B_RIGHT))
                  | (sx < 0 ? MOY_UI_B_LEFT : sx > 0 ? MOY_UI_B_RIGHT : 0);
        } else if (fck != NULL && fck->car) {
            // a shelf's or icons': the wheel's notches step it down, Shift's across
            int wx = in[MOY_UI_IN_WHEEL_X], wy = in[MOY_UI_IN_WHEEL_Y];
            if (in[MOY_UI_IN_MODS] & MOY_UI_MOD_SHIFT) {
                wx += wy;
                wy = 0;
            }
            sx += wx;
            sy += wy;
            dir = (sx < 0 ? MOY_UI_B_LEFT : sx > 0 ? MOY_UI_B_RIGHT : 0)
                  | (sy < 0 ? MOY_UI_B_UP : sy > 0 ? MOY_UI_B_DOWN : 0);
        }
        sx = sx < -127 ? -127 : sx > 127 ? 127 : sx;
        sy = sy < -127 ? -127 : sy > 127 ? 127 : sy;
        int go = pressed & (field ? MOY_UI_B_RUN : (MOY_UI_B_A | MOY_UI_B_RUN));
        if ((field && (c->typed == 13 || c->typed == 10)) || enter) {
            go = MOY_UI_B_RUN;
        }
        if (dir || go || tab || ends || pg) {
            c->keys = 1;
        }
        int to = -1;
        // Enter or A on a field begins its edit (its record made here where focus came onto it
        // with no frame drawn since)
        moy_ui_keep_t *ek = go && !field && f != NULL && (f->flags & STOP_FIELD)
                            ? (fk != NULL ? fk : mua_keep(c, f->id, MOY_UI_KEEP_FIELD)) : NULL;
        if (ek != NULL && ek->kind == MOY_UI_KEEP_FIELD) {
            ek->edit = 1;
            settled = 0;
        } else if (field && dir && !tab && fk != NULL) {
            // in an edit the directions move its caret, with Shift its selection's end
            int cx = fk->cx + sx, cy = fk->cy + sy;
            fk->cx = (int8_t)(cx < -127 ? -127 : cx > 127 ? 127 : cx);
            fk->cy = (int8_t)(cy < -127 ? -127 : cy > 127 ? 127 : cy);
            fk->ext = (uint8_t)((in[MOY_UI_IN_MODS] & MOY_UI_MOD_SHIFT) != 0);
            settled = 0;
        } else if (field && ends && fk != NULL) {
            fk->cx = (int8_t)(ends * 127);  // Home and End: the caret to the text's ends
            fk->ext = (uint8_t)((in[MOY_UI_IN_MODS] & MOY_UI_MOD_SHIFT) != 0);
            settled = 0;
        } else if ((ends || pg) && (f->flags & STOP_KEEP_UD)) {
            // Home and End: a list's or a table's first and last row, a text
            // view's top and foot; PgUp and PgDn a list's view of rows less one
            int rh = mua_row_h(c), page = f->b.h / (rh > 0 ? rh : 1) - 1;
            int to_y = ends ? ends * 0x3FFF : pg * (page > 1 ? page : 1);
            if (f->r_n > 0 && f->row >= 0) {
                int last = f->r_n - 1 - f->row;
                to_y = to_y < -f->row ? -f->row : to_y > last ? last : to_y;
            }
            c->step_y = (int16_t)to_y;
        } else if (ends || pg) {
            // a page of stops: Home and End walk to its first and last, PgUp
            // and PgDn a view of them less one
            int one = (ends ? ends : pg) < 0 ? MOY_UI_B_UP : MOY_UI_B_DOWN;
            int k = n;
            if (pwalk) {
                k = pwalk < 0 ? -pwalk : pwalk;
            } else if (!ends) {
                int h = f->page != NO_PAGE && f->page < n ? v[f->page].b.h : 2 * f->b.h;
                k = h / (f->b.h > 0 ? f->b.h : 1) - 1;
                k = k > 1 ? k : 1;
            }
            int in_pg = f->page != NO_PAGE && f->page < n;
            for (const moy_ui_stop_t *at = f; k > 0; k--) {
                int t = nearest_of(v, n, at, one, f->page);
                if (t < 0 || (!ends && gap_between(at, &v[t], one))) {
                    break;
                }
                to = t;
                at = &v[t];
            }
            if (!ends && !pwalk && k > 0 && in_pg) {
                // a page of stops runs past the ones the frame kept past its view: the next
                // frame keeps the k stops on from there (mua_beyond), and the one after takes them
                c->pwalk = (int16_t)(pg * k);
                c->reach = (int16_t)(pg * k);
                c->reach_pg = v[f->page].id;
                c->owe = 1;
            }
            if (ends && f->page != NO_PAGE && (to >= 0 || moy_ui_api_moving(c))) {
                // the page's stops past the ones drawn are the next frame's,
                // once the step's reveal scrolled them in: it walks on
                c->walk = (int8_t)ends;
                c->owe = 1;
            }
        } else if (go) {
            c->act = c->focus;
            if (field && (f->flags & STOP_MODAL)) {
                // Enter in a dialog's field is its last button, where it has one
                for (int i = n - 1; i >= 0; i--) {
                    if (v[i].flags & STOP_DLG_BTN) {
                        c->act = v[i].id;
                        break;
                    }
                }
            }
            c->tap_x = c->tap_y = INT16_MIN;
        } else if (tab) {
            to = step_order(v, n, fi, (in[MOY_UI_IN_MODS] & MOY_UI_MOD_SHIFT) != 0);
        } else if ((dir & (MOY_UI_B_LEFT | MOY_UI_B_RIGHT)) && (f->flags & STOP_KEEP_LR)) {
            c->step_x = (int8_t)sx;
        } else if ((dir & MOY_UI_B_UP) && (f->flags & STOP_KEEP_UD) && !(f->flags & STOP_AT_TOP)) {
            c->step_y = (int8_t)sy;
        } else if ((dir & MOY_UI_B_DOWN) && (f->flags & STOP_KEEP_UD)
                   && !(f->flags & STOP_AT_END)) {
            c->step_y = (int8_t)sy;
        } else if (dir) {
            // a step a stop, over last frame's stops: n steps walk n of them
            int one = (dir & MOY_UI_B_UP) ? MOY_UI_B_UP : (dir & MOY_UI_B_DOWN) ? MOY_UI_B_DOWN
                      : (dir & MOY_UI_B_LEFT) ? MOY_UI_B_LEFT : MOY_UI_B_RIGHT;
            int k = (one & (MOY_UI_B_UP | MOY_UI_B_DOWN)) ? (sy < 0 ? -sy : sy)
                                                          : (sx < 0 ? -sx : sx);
            const moy_ui_stop_t *at = f;
            int in_pg = f->page != NO_PAGE && f->page < n, gap = 0;
            for (; k > 0; k--) {
                int t = nearest(v, n, at, one);
                if (t < 0 || (gap = gap_between(at, &v[t], one)) != 0) {
                    break;
                }
                to = t;
                at = &v[t];
            }
            // a roll faster than the view: the stops past the last one laid
            // out (while a step landed, or a roll's page still glides to
            // them) are the next frame's, which walks the rest; a press
            // that finds no stop is the page's edge
            int rolling = rw != 0 || carry_x != 0 || carry_y != 0;
            int carry = k > 0 && (to >= 0 || gap || (rolling && !c->modal && moy_ui_api_moving(c)));
            if (carry) {
                int8_t rest = (int8_t)((one & (MOY_UI_B_UP | MOY_UI_B_LEFT)) ? -k : k);
                if (one & (MOY_UI_B_UP | MOY_UI_B_DOWN)) {
                    c->carry_y = rest;
                } else {
                    c->carry_x = rest;
                }
                if (in_pg) {
                    // the frame keeps the stops the rest walks onto past the view (mua_beyond)
                    c->reach = rest;
                    c->reach_pg = v[f->page].id;
                }
                c->owe = 1;
            }
            if (to < 0 && !carry && !c->modal) {
                c->edge = (uint8_t)(one == MOY_UI_B_UP ? MOY_UI_EDGE_UP : one == MOY_UI_B_DOWN ? MOY_UI_EDGE_DOWN
                                    : one == MOY_UI_B_LEFT ? MOY_UI_EDGE_LEFT : MOY_UI_EDGE_RIGHT);
            }
            moy_ui_keep_t *body = to < 0 && c->modal && c->dw.id ? mua_keep_of(c, c->dw.id) : NULL;
            if (body != NULL && (one & (MOY_UI_B_UP | MOY_UI_B_DOWN))) {
                // no stop that way in a dialog: its body scrolls a row (its page clamps it)
                body->scroll += (one == MOY_UI_B_UP ? -k : k) * mua_row_h(c);
                body->scroll = body->scroll < 0 ? 0 : body->scroll;
                settled = 0;
            }
        }
        if (to >= 0) {
            c->focus = v[to].id;
            c->focus_box = v[to].b;
            c->focus_name[0] = 0;
            c->reveal = 1;
        }
        if (c->step_y && !(f->flags & (STOP_ROWS | STOP_PAGE)) && f->row >= 0) {
            table_reveal(c, v, n, f);
        }
        if (c->step_y && (f->flags & STOP_ROWS) && f->row >= 0) {
            // a row step on a list or a table on its page: the row's box is
            // last frame's at the next index, so the page scrolls to it now
            int rh = mua_row_h(c);
            c->step_rev = f->id;
            c->step_row = (int16_t)(f->row + c->step_y);
            c->reveal = 1;
            c->reveal_box = (moy_ui_box_t){f->b.x, (int16_t)(f->top + c->step_row * rh), f->b.w,
                                           (int16_t)rh};
        }
        if (c->step_y) {
            moved = 1;
        }
        if (c->act || c->step_x) {
            settled = 0;
        }
    }

    // The pointer: a press, a drag that scrolls its page, a release that taps.
    // A drag's direction is decided once, when it first passes the slop: a
    // mostly-vertical one scrolls the page from any row, a slider's and a
    // stepper's included; a mostly-horizontal one on a slider drags its knob.
    mua_pan_tick(c, dt);
    int x = in[MOY_UI_IN_X], y = in[MOY_UI_IN_Y];
    int p = mua_pan_late(c, in[MOY_UI_IN_PTR], &x, &y);
    int live = p & MOY_UI_P_LIVE, held = live && (p & MOY_UI_P_HELD);
    int slop = moy_ui_slop(c->fs);
    if (live && (p & MOY_UI_P_EDGE)) {
        if (c->modal && c->pop.prev.w > 0 && !mua_inside(c->pop.prev, x, y)) {
            c->pop.gone = 1;        // a press outside a popover dismisses it
        }
        int h = stop_at(v, n, x, y);
        c->press = h >= 0 ? v[h].id : 0;
        c->press_bare = (uint8_t)(mark_at(v, n, x, y) < 0);
        c->twin_at = c->twin_prev;
        if (c->twin_at.w > 0 && mua_inside(c->twin_at, x, y)) {
            c->press = 0;           // the menu button's: no stop under it takes the press
        } else {
            c->twin_at.w = 0;
        }
        for (int i = n - 1; i >= 0; i--) {
            if ((v[i].flags & STOP_PAGE) && mua_inside(v[i].b, x, y)) {
                moy_ui_keep_t *pk = mua_keep_of(c, v[i].id);
                if (pk != NULL && (pk->sc.flags & MOY_UI_SCROLL_FLING)) {
                    moy_ui_scroll_stop(&pk->sc);
                    c->press = 0;   // a press that catches a fling taps nothing
                }
            }
        }
        if (c->pan.late == 2) {
            c->press = 0;           // ...nor one that caught a page's glide
        }
        c->pan.late = 0;
        c->press_x = (int16_t)x;
        c->press_y = c->drag_y = (int16_t)y;
        c->gesture = 1;
        c->drag_page = 0;
        c->roll = 0;
        c->roll_ms = c->clock;
        c->roll_far = 0;
        settled = 0;
    } else if (held && was_held && c->gesture) {
        const uint32_t pressed = c->press;
        int far = x > c->press_x ? x - c->press_x : c->press_x - x;
        int fy = y > c->press_y ? y - c->press_y : c->press_y - y;
        far = fy > far ? fy : far;
        c->roll_far = (int16_t)(far > c->roll_far ? far : c->roll_far);
        if (c->gesture == 1) {
            int h = c->press ? mua_find(v, n, c->press) : -1;
            int keep_lr = h >= 0 && (v[h].flags & STOP_KEEP_LR);
            int own = h >= 0 && ((v[h].flags & STOP_HOLD) || (v[h].part && v[h].page == NO_PAGE));
            int dx = x - c->press_x, dy = y - c->press_y;
            dx = dx < 0 ? -dx : dx;
            dy = dy < 0 ? -dy : dy;
            int across = !own && dx > slop && dx > dy
                             ? page_on(c, v, n, c->press_x, c->press_y, 1) : -1;
            moy_ui_keep_t *ck = h >= 0 ? mua_keep_of(c, v[h].id) : NULL;
            int down = -1;
            if (ck != NULL && ck->car) {
                // a carousel's, a shelf's, icons': travel past its slop either way drags it
                // along its axis
                int far = dx > slop + 2 || dy > slop + 2;
                across = far && (ck->kd & MOY_UI_KD_X) ? h : -1;
                down = far && !(ck->kd & MOY_UI_KD_X) ? h : -1;
                own = 0;
                keep_lr = 0;
            }
            if (own) {
                // a part with nav off, or with no page under it to drag,
                // keeps its press: the pointer held on it is the part's
                // (ui.part_at)
            } else if (across >= 0) {
                // a mostly-horizontal drag over rows side by side scrolls them
                c->drag_page = v[across].id;
                c->drag_x = 1;
                c->drag_y = (int16_t)x;
                c->press = 0;
                c->gesture = 2;
                moy_ui_keep_t *k = mua_keep_of(c, c->drag_page);
                if (k != NULL) {
                    moy_ui_scroll_drag_start(&k->sc, c->press_x);
                }
            } else if (!keep_lr && down < 0 && dx > slop && dx > dy && mua_pan_can(c, x - c->press_x)) {
                mua_pan_take(c, x);
                c->gesture = 4;         // the page goes along (THE PAGES' SLIDE)
                c->press = 0;
                c->twin_at.w = 0;
            } else if (keep_lr && dx > 4 * c->fs && dx > dy) {      // (its own way: from the first pixels)
                c->gesture = 3;         // a slider's knob follows it; a stepper's release taps
                settled = 0;
            } else if ((dy > slop && !(c->swipes && dx > dy)) || down >= 0) {
                int dir = y < c->press_y ? 1 : (y > c->press_y ? -1 : 0);
                int pg = down >= 0 ? down : page_scroll_at(c, v, n, c->press_x, c->press_y, 0, dir);
                moy_ui_keep_t *k = pg >= 0 ? mua_keep_of(c, v[pg].id) : NULL;
                int goes = down >= 0 || (k != NULL && overflows(&v[pg], k));
                if (goes || left_press(c, v, n, x, y, slop)) {
                    c->drag_page = pg >= 0 ? v[pg].id : 0;
                    c->drag_x = 0;
                    c->press = 0;
                    c->gesture = 2;
                    if (k != NULL) {
                        moy_ui_scroll_drag_start(&k->sc, c->drag_y);
                    }
                }                       // (nothing under it scrolls: it taps where it lifts, by what it pressed)
            }
        }
        if (pressed && !c->press) {
            moy_ui_keep_t *k = c->drag_page ? mua_keep_of(c, c->drag_page) : NULL;
            c->roll = pressed;
            c->roll_from = k != NULL ? k->scroll : 0;
        }
        if (c->gesture == 4) {
            mua_pan_move(c, x, dt);
        }
        if (c->gesture == 2 && c->drag_page) {
            // the page follows the finger; every sample, a still one too,
            // feeds the release velocity
            moy_ui_keep_t *k = mua_keep_of(c, c->drag_page);
            const moy_ui_stop_t *pp = k != NULL ? mua_page_of_keep(v, n, k) : NULL;
            int at = c->drag_x ? x : y;
            if (pp != NULL) {
                int32_t content, extent, off = k->scroll;
                if (at != c->drag_y) {
                    k->over = 0;
                }
                span_of(pp, k, &content, &extent);
                moy_ui_scroll_drag_move(&k->sc, at, (float)dt, &off, content, extent);
                if (off != k->scroll) {
                    k->scroll = off;
                    moved = 1;
                }
            }
            c->drag_y = (int16_t)at;
        }
    } else if (!held && c->gesture) {
        if (c->gesture == 1) {
            c->roll = c->press;         // (it may lift beside a small key)
        }
        if (c->roll && live) {
            moy_ui_keep_t *k = c->gesture == 2 && c->drag_page ? mua_keep_of(c, c->drag_page) : NULL;
            float vel = c->gesture == 4 ? c->pan.vel : k != NULL ? k->sc.vel : 0.0f;
            if (c->clock > c->roll_ms && moy_ui_rolled(c->fs, c->roll_far, c->clock - c->roll_ms, vel)) {
                // what it dragged goes back, and what it pressed is tapped where it was pressed
                if (k != NULL) {
                    moy_ui_scroll_stop(&k->sc);
                    k->sc.flags &= ~MOY_UI_SCROLL_DRAG;
                    k->scroll = c->roll_from;
                    moved = 1;
                } else if (c->gesture == 4) {
                    mua_pan_back(c);
                }
                c->gesture = 1;
                c->press = c->roll;
                x = c->press_x;
                y = c->press_y;
            } else {
                c->roll = 0;
            }
        }
        if (c->gesture == 2 && c->drag_page) {
            // a release flings the page on at the finger's speed
            moy_ui_keep_t *k = mua_keep_of(c, c->drag_page);
            const moy_ui_stop_t *pp = k != NULL ? mua_page_of_keep(v, n, k) : NULL;
            if (pp != NULL) {
                int32_t content, extent;
                span_of(pp, k, &content, &extent);
                moy_ui_scroll_drag_end(&k->sc, k->scroll, content, extent);
            } else if (k != NULL) {
                k->sc.flags &= ~MOY_UI_SCROLL_DRAG;
            }
        }
        if (c->gesture == 4) {
            mua_pan_let(c);
        }
        if (c->gesture == 1 && c->swipes && live) {
            int h = c->press ? mua_find(v, n, c->press) : -1;
            int own = h >= 0 && ((v[h].flags & (STOP_HOLD | STOP_KEEP_LR))
                                 || (v[h].part && v[h].page == NO_PAGE));
            int dx = x - c->press_x;
            if (!own && moy_ui_swipe(dx, y - c->press_y, c->fs)) {
                c->swiped = dx < 0 ? 1 : 2;
                c->press = 0;
                c->twin_at.w = 0;
            }
        }
        if (c->gesture != 2 && c->twin_at.w > 0 && live && mua_inside(c->twin_at, x, y)) {
            c->twin_hit = 1;
        }
        c->twin_at.w = 0;
        if (c->gesture != 2 && c->press && live) {
            int h = c->roll ? mua_find(v, n, c->press) : stop_at(v, n, x, y);
            if (h >= 0 && v[h].id == c->press) {
                c->act = c->press;
                if (!c->elsewhere) {        // keys another surface's: the tap acts, focus stays off
                    c->focus = c->press;
                    c->focus_box = v[h].b;
                    c->focus_name[0] = 0;
                }
                c->tap_x = (int16_t)x;
                c->tap_y = (int16_t)y;
                int tol = MOY_UI_DOUBLE_SLOP * c->fs;
                int run = c->tap_id == c->press && c->clock - c->tap_ms <= MOY_UI_DOUBLE_MS
                          && x - c->tap_lx <= tol && c->tap_lx - x <= tol
                          && y - c->tap_ly <= tol && c->tap_ly - y <= tol;
                c->taps = (uint8_t)(run && c->taps < 255 ? c->taps + 1 : 1);
                c->tap_id = c->press;
                c->tap_ms = c->clock;
                c->tap_lx = (int16_t)x;
                c->tap_ly = (int16_t)y;
            }
        }
        c->gesture = 0;
        c->press = 0;
        c->roll = 0;
        c->drag_page = 0;
        c->drag_x = 0;
        settled = 0;
    }
    // The wheel scrolls the page under the pointer; Shift turns it across.
    int wy = (in[MOY_UI_IN_MODS] & MOY_UI_MOD_SHIFT) ? 0 : in[MOY_UI_IN_WHEEL_Y];
    if (live && wy) {
        int pg = page_scroll_at(c, v, n, x, y, 0, wy);
        moy_ui_keep_t *k = pg >= 0 ? mua_keep_of(c, v[pg].id) : NULL;
        if (k != NULL && !k->car) {         // (a carousel's notches are its steps)
            int32_t content, extent;
            k->over = 0;
            span_of(&v[pg], k, &content, &extent);
            int step = !(k->kd & MOY_UI_KD_TABLE) && k->rh > 0 ? k->rh : mua_row_h(c);
            moy_ui_scroll_step(&k->sc, k->scroll, wy, MOY_UI_WHEEL_ROWS * step, content, extent);
            moved = 1;
        }
    }
    // The wheel across (Shift's, which turns it across) pans the columns of
    // the text view under the pointer where that view pans, at its pass; a
    // pan moves every row, so the frame draws whole.
    int wx = in[MOY_UI_IN_WHEEL_X] + ((in[MOY_UI_IN_MODS] & MOY_UI_MOD_SHIFT) ? in[MOY_UI_IN_WHEEL_Y] : 0);
    if (live && wx) {
        int pg = mua_page_at(v, n, x, y);
        moy_ui_tview_t *tw = pg >= 0 ? moy_ui_text_view_of(c->inst, c, v[pg].id, 0) : NULL;
        if (tw != NULL && tw->pan) {
            tw->wheel_x += wx;
            c->host.again = 1;
            moved = 1;
        }
    }
    // The middle button held drags the page it went down on by its travel.
    if (live && (p & MOY_UI_P_MIDDLE)) {
        if (!c->mid_page) {
            int pg = page_scroll_at(c, v, n, x, y, 0, 0);
            c->mid_page = pg >= 0 ? v[pg].id : 0xFFFFFFFFu;
        } else if (y != c->mid_y) {
            moy_ui_keep_t *k = mua_keep_of(c, c->mid_page);
            if (k != NULL) {
                moy_ui_scroll_stop(&k->sc);
                k->scroll -= y - c->mid_y;
                k->over = 0;
                if (k->scroll < 0) {
                    k->scroll = 0;
                }
                moved = 1;
            }
        }
        c->mid_y = (int16_t)y;
    } else {
        c->mid_page = 0;
    }
    // A finger that is up hovers over nothing, though its pointer lingers: what
    // lies there now may be another page's. Nor does anything where a page
    // coasts: its rows slide by, and move with no mark among them.
    int bare = live && !held && !(p & MOY_UI_P_EDGE) && moy_ui_input() == MOY_UI_INPUT_TOUCH;
    for (int i = 0; live && !held && !bare && i < mua_kept_n(c); i++) {
        bare = mua_kept(c, i)->id && (mua_kept(c, i)->sc.flags & MOY_UI_SCROLL_FLING);
    }
    if (bare) {
        live = 0;
        p &= ~MOY_UI_P_LIVE;
        c->in[MOY_UI_IN_PTR] &= ~MOY_UI_P_LIVE;
    }
    // A hover that moved, came or went owes a frame only where what it marks
    // changed (hover_key): a stop's hover mark, a list's row, a greyed
    // control's tooltip are all a hover draws, so a hover along one row, or
    // a touch's linger running out over the page's ground, draws nothing.
    int was_live = c->last_ptr & MOY_UI_P_LIVE;
    // a hover over no stop, then or now, draws nothing (a host's rows
    // frame), nor does a press held, or let go, that went down on none
    c->hover_off = (uint8_t)((c->press_bare || (!held && !was_held))
                             && (!live || mark_at(v, n, x, y) < 0)
                             && (!was_live || mark_at(v, n, c->last_x, c->last_y) < 0));
    if (!held && !was_held) {
        c->press_bare = 0;
    }
    if ((live && (x != c->last_x || y != c->last_y)) || live != was_live) {
        if (held || was_held
            || !hover_keys_same(hover_key(v, n, c->grey_prev, c->n_grey_prev, c->deck_prev,
                                          c->n_deck_prev, live, x, y),
                                hover_key(v, n, c->grey_prev, c->n_grey_prev, c->deck_prev,
                                          c->n_deck_prev, was_live, c->last_x, c->last_y))) {
            settled = 0;
        }
    }
    c->last_x = (int16_t)x;
    c->last_y = (int16_t)y;
    c->last_ptr = p;

    // Keep the focused stop (or the list row it moved to) in view -- or the
    // stop a reveal names (a table on its page's first frame).
    uint32_t rid = c->reveal_id ? c->reveal_id : c->focus;
    int wait = 0;
    if (c->reveal && rid) {
        int i = mua_find(v, n, rid);
        // a focus moved onto a stop the last frame drew past its view, and so
        // recorded none of (mua_beyond): this frame records it, focused, and
        // the next reveals it
        wait = i < 0 && !c->reveal_id && !c->reveal_wait;
        if (i >= 0 && v[i].page != NO_PAGE && v[i].page < n) {
            moy_ui_box_t b = c->reveal_box.w ? c->reveal_box : v[i].b;
            int first = !c->reveal_box.w;
            for (int j = 0; first && j < n; j++) {
                first = j == i || v[j].page != v[i].page || (v[j].flags & STOP_PAGE)
                        || v[j].b.y >= b.y;
            }
            moy_ui_keep_t *pk = first ? mua_keep_of(c, v[v[i].page].id) : NULL;
            if (pk != NULL && pk->scroll > 0
                && b.y + b.h + pk->scroll <= v[v[i].page].b.y + v[v[i].page].b.h) {
                mua_aim(pk, &v[v[i].page], 0);   // the page's first stop shows the page's top
                moved = 1;
            } else if (reveal(c, &v[v[i].page], v[i].page, b)) {
                moved = 1;
            }
            // an app's focus move, and a card's body (a dialog, a popover: an
            // overlay over the page), show at once
            moy_ui_keep_t *rk = c->jump || (v[v[i].page].flags & STOP_CARD)
                                ? mua_keep_of(c, v[v[i].page].id) : NULL;
            if (rk != NULL && (rk->sc.flags & MOY_UI_SCROLL_GLIDE)) {
                moy_ui_scroll_land(&rk->sc, &rk->scroll);
            }
        }
    }
    c->reveal_wait = (uint8_t)wait;
    if (wait) {
        c->owe = 1;
    } else {
        c->reveal = 0;
        c->jump = 0;
    }
    c->reveal_box.w = 0;
    c->reveal_id = 0;
    // Every page's motion steps on the frame's clock; with none, it lands. A carousel that
    // a step or a tap re-aims this frame takes its one step from where it is, in its pass.
    for (int i = 0; i < mua_kept_n(c); i++) {
        moy_ui_keep_t *k = mua_kept(c, i);
        if (k->id == 0 || !moy_ui_scroll_moving(&k->sc)
            || (k->car && ((c->focus == k->id && (c->step_x || c->step_y)) || c->act == k->id))) {
            continue;
        }
        int fling = k->car && (k->sc.flags & MOY_UI_SCROLL_FLING);
        const moy_ui_stop_t *pp = mua_page_of_keep(v, n, k);
        int32_t off = k->scroll;
        if (dt <= 0 || pp == NULL) {
            moy_ui_scroll_land(&k->sc, &off);
        } else {
            int32_t content, extent;
            span_of(pp, k, &content, &extent);
            moy_ui_scroll_tick(&k->sc, (float)dt, &off, content, extent);
        }
        if (fling && !moy_ui_scroll_moving(&k->sc)) {
            k->car_fling = 1;
        }
        if (off != k->scroll) {
            k->scroll = off;
            moved = 1;
        }
    }
    if (c->focus != focus0) {
        moved = 1;
    }
    c->moved = (uint8_t)moved;
    c->settled = (uint8_t)(settled && !c->pan.state && !c->pan.late);
    c->owed = (uint8_t)(owed_last != 0);
    c->idle_was = c->idle;
    c->idle = c->gesture == 2 || (c->gesture == 1 && !c->press) ? c->gesture : 0;
    c->alike = c->was_flags == (uint16_t)(flags & ~MOY_UI_KEY_EDGE) && c->was_fs == c->fs
               && c->was_hint == (uint8_t)moy_ui_hint_word() && mua_same_box(c->was_surface, c->surface);
    shift_plan(c, owed_last, over_last);
    c->was_flags = (uint16_t)(flags & ~MOY_UI_KEY_EDGE);
    c->was_fs = c->fs;
    c->was_hint = (uint8_t)moy_ui_hint_word();
    c->was_surface = surface;
    return settled;
}

// -- layout --------------------------------------------------------------------------

// The parts' `desk` for what lies on the page's ground: the size class and
// whether the page is a window's body.
int mua_ground_of(const moy_ui_ctx_t *c) {
    return (c->cls ? MOY_UI_DESK : 0) | (c->win == 1 ? MOY_UI_WINDOW : 0)
           | (c->win == 2 ? MOY_UI_PANEL : 0);
}

moy_ui_keep_t *mua_page_keep(moy_ui_ctx_t *c) {
    return c->page_keep >= 0 && c->page_keep < mua_kept_n(c) ? mua_kept(c, c->page_keep) : NULL;
}

// A row of an open popover's body laid out at `t`, `h` tall, where the
// body is cut: whether the cut falls inside it at least half the fade
// under its middle (a part taller than a row: a row's middle down it), so
// the top of its words reads above the fade's dense half, and the deepest
// such cut at or above the cut. A rule is no row to peek: what shows of
// one is not a row running on.
static void peek_note(moy_ui_ctx_t *c, int t, int h) {
    int cut = c->pop.cut;
    if (cut <= 0 || c->n_nest == 0 || c->nest[c->n_nest - 1].kind != 3) {
        return;
    }
    int rh = mua_row_h(c);
    int at = t + (h < rh ? h : rh) / 2 + FADE_H * c->fs / 2;
    if (at <= cut && cut < t + h) {
        c->pop.inside = 1;
    }
    if (at <= cut && at > c->pop.peek) {
        c->pop.peek = (int16_t)at;
    }
}

// Where the next stacked row stands, none placed: its x, y and w (an open
// group's card inset in), h 0.
static moy_ui_box_t stack_row(const moy_ui_ctx_t *c) {
    moy_ui_box_t b = {c->page.x, (int16_t)(c->page.y + c->y - c->scroll), c->page.w, 0};
    if (c->grp_open && (!c->cls || c->grp_card)) {
        int in = mua_kmetric(MOY_UI_K_GROUP, MOY_UI_M_GROUP_INSET) * c->fs;
        b.x = (int16_t)(b.x + in);
        b.w = (int16_t)(b.w - 2 * in);
    }
    return b;
}

// The stack's gap under a stacked row: none between a group's rows.
static int stack_gap(const moy_ui_ctx_t *c) {
    return c->grp_open ? 0 : metric(MOY_UI_M_ROW_STACK_GAP) * c->fs;
}

void mua_page_fit(moy_ui_ctx_t *c) {
    moy_ui_keep_t *k = mua_page_keep(c);
    if (k != NULL && k->rows > c->page.h && k->rows - c->page.h <= stack_gap(c)) {
        k->rows = c->page.h;
    }
}

// The next call's box: ui.at's, or the next row of the page. *stacked says
// which (a row clips to the page); a row a popover's cut may peek is `row`.
moy_ui_box_t mua_place_row(moy_ui_ctx_t *c, int h, int *stacked, int row) {
    c->brow = 0;                        // a popover's button row ends at any other row
    c->row_slot = c->icon_slot;
    c->row_glyph = c->icon_glyph;
    c->icon_slot = c->icon_glyph = -1;
    c->row_pic = c->icon_pic;
    c->icon_pic = 0;
    c->at_last = c->has_at;
    if (c->has_at) {
        c->has_at = 0;
        *stacked = 0;
        return c->at;
    }
    *stacked = 1;
    moy_ui_box_t b = stack_row(c);
    b.h = (int16_t)h;
    int gap = stack_gap(c);
    if (c->grp_open) {
        // a group's rows sit on its card, one under the next
        if (c->ring.due == 1) {
            c->ring.cut = b;            // the row under a focused button: its ring's foot is cut there
            c->ring.cut.h = (int16_t)h;
            c->ring.due = 2;
        }
        c->grp_first = c->grp_n == 0;
        if (c->grp_n < 255) {
            c->grp_n++;
        }
        c->grp_last = b;
        c->grp_flags = 0;
        c->grp_note = 0;
    }
    if (row) {
        peek_note(c, c->y, h);
    }
    c->y = (int16_t)(c->y + h + gap);
    moy_ui_keep_t *k = mua_page_keep(c);
    if (k != NULL) {
        k->rows = c->y;
    }
    return b;
}

moy_ui_box_t mua_place(moy_ui_ctx_t *c, int h, int *stacked) {
    return mua_place_row(c, h, stacked, 1);
}

// -- the floor (docs/history/scroll_and_text_2026-10.md §3.3) ---------------------------------
//
// On a shift frame a host has moved the pixels the last frame drew in R by
// the scroll's move, and the pass draws only what that leaves wrong: the
// FLOOR, a list of disjoint rects inside R. Every draw goes through the
// frame's PIECES -- everything outside R (four rects about it), and the
// floor's rects once R is open -- once per piece it touches, clipped to it,
// so a pixel in the floor takes every draw over it in the order a whole
// frame draws them, and a pixel of R outside it keeps what the move left.

rc_t mua_rc_of(moy_ui_box_t b) {
    return (rc_t){b.x, b.y, b.x + b.w, b.y + b.h};
}

int mua_rc_cut(rc_t *a, rc_t b) {
    a->x0 = a->x0 > b.x0 ? a->x0 : b.x0;
    a->y0 = a->y0 > b.y0 ? a->y0 : b.y0;
    a->x1 = a->x1 < b.x1 ? a->x1 : b.x1;
    a->y1 = a->y1 < b.y1 ? a->y1 : b.y1;
    return a->x0 < a->x1 && a->y0 < a->y1;
}

int mua_rc_meets(rc_t a, rc_t b) {
    return mua_rc_cut(&a, b);
}

moy_ui_box_t mua_box_of(rc_t r) {
    return (moy_ui_box_t){(int16_t)r.x0, (int16_t)r.y0, (int16_t)(r.x1 - r.x0),
                          (int16_t)(r.y1 - r.y0)};
}

// Whether the pass draws through the pieces now: a host armed the floor,
// and no dialog's or popover's body (an overlay, drawn whole) is open.
int mua_armed(const moy_ui_ctx_t *c) {
    return c->fl.on && !c->fl.susp;
}

// The pieces there are: four about R, then the floor once R is open (from
// the pass's start where a stop drawn before R reaches into it).
static int pieces(const moy_ui_ctx_t *c) {
    return 4 + (c->fl.stage || c->fl.early ? c->fl.n : 0);
}

static rc_t piece(const moy_ui_ctx_t *c, int i) {
    const int32_t big = 1 << 20;
    rc_t r = mua_rc_of(c->sh.r);
    switch (i) {
        case 0:
            return (rc_t){-big, -big, big, r.y0};
        case 1:
            return (rc_t){-big, r.y1, big, big};
        case 2:
            return (rc_t){-big, r.y0, r.x0, r.y1};
        case 3:
            return (rc_t){r.x1, r.y0, big, r.y1};
        default:
            return mua_rc_of(c->fl.box[i - 4]);
    }
}

// Whether box b lies wholly in the floor (its part inside R does).
int mua_floor_holds(const moy_ui_ctx_t *c, moy_ui_box_t b) {
    rc_t q = mua_rc_of(b);
    if (!mua_rc_cut(&q, mua_rc_of(c->sh.r))) {
        return 1;
    }
    int32_t want = (q.x1 - q.x0) * (q.y1 - q.y0), got = 0;
    for (int i = 0; i < c->fl.n; i++) {
        rc_t f = mua_rc_of(c->fl.box[i]);
        if (mua_rc_cut(&f, q)) {
            got += (f.x1 - f.x0) * (f.y1 - f.y0);
        }
    }
    return got >= want;
}

int mua_floor_meets(const moy_ui_ctx_t *c, moy_ui_box_t b) {
    rc_t q = mua_rc_of(b);
    for (int i = 0; i < c->fl.n; i++) {
        if (mua_rc_meets(mua_rc_of(c->fl.box[i]), q)) {
            return 1;
        }
    }
    return 0;
}

// The rect of the floor an app's picture in box b draws through: the one
// holding it, else the one it meets (R opening made a picture meet no more
// than one); w 0 where the frame draws it whole, w 0 and h -1 where it
// draws none of it.
moy_ui_box_t mua_floor_of(const moy_ui_ctx_t *c, moy_ui_box_t b) {
    moy_ui_box_t none = {0, 0, 0, 0};
    if (!mua_armed(c) || c->fl.stage != 1 || !mua_rc_meets(mua_rc_of(b), mua_rc_of(c->sh.r))) {
        return none;
    }
    moy_ui_box_t met = {0, 0, 0, -1};
    for (int i = 0; i < c->fl.n; i++) {
        rc_t f = mua_rc_of(c->fl.box[i]), q = mua_rc_of(b);
        if (!mua_rc_cut(&q, f)) {
            continue;
        }
        rc_t inr = mua_rc_of(b);
        mua_rc_cut(&inr, mua_rc_of(c->sh.r));
        if (q.x0 == inr.x0 && q.y0 == inr.y0 && q.x1 == inr.x1 && q.y1 == inr.y1) {
            return c->fl.box[i];
        }
        met = c->fl.box[i];
    }
    if (mua_floor_holds(c, b)) {
        rc_t q = mua_rc_of(b);
        mua_rc_cut(&q, mua_rc_of(c->sh.r));
        return mua_box_of(q);           // a picture drawn again: all of it, in pieces
    }
    return met;
}

moy_ui_box_t mua_pic_clip(const moy_ui_ctx_t *c, moy_ui_box_t b) {
    moy_ui_box_t f = mua_armed(c) && c->fl.stage == 1 ? mua_floor_of(c, b) : c->page;
    if (f.w <= 0 && f.h < 0) {
        return f;                       // a shift frame's floor holds none of it
    }
    if (f.w <= 0) {
        return c->page;                 // nothing of the floor's says: all it shows of the page
    }
    rc_t q = mua_rc_of(f);
    if (!mua_rc_cut(&q, mua_rc_of(c->page))) {
        return (moy_ui_box_t){0, 0, 0, -1};
    }
    return mua_box_of(q);
}

// A picture in box b this frame's pass leaves as the move left it: inside R
// on a shift frame, and no rect of the floor reaches it.
int mua_outside_floor(const moy_ui_ctx_t *c, moy_ui_box_t b) {
    return mua_armed(c) && c->fl.stage == 1 && mua_rc_meets(mua_rc_of(b), mua_rc_of(c->sh.r))
           && !mua_floor_meets(c, b);
}

// Box b, inside R, joins the floor: what of it the floor does not hold yet,
// as rects; `ground` marks them for the page's ground before anything draws
// over them.
void mua_floor_add(moy_ui_ctx_t *c, rc_t b, int ground) {
    rc_t q[32];
    int n = 0;
    if (!mua_rc_cut(&b, mua_rc_of(c->sh.r))) {
        return;
    }
    q[n++] = b;
    for (int i = 0; i < c->fl.n && n > 0; i++) {
        rc_t e = mua_rc_of(c->fl.box[i]);
        rc_t out[32];
        int m = 0;
        for (int j = 0; j < n; j++) {
            rc_t a = q[j], x = a;
            if (!mua_rc_cut(&x, e)) {
                if (m < 32) {
                    out[m++] = a;
                }
                continue;
            }
            rc_t parts[4] = {{a.x0, a.y0, a.x1, x.y0}, {a.x0, x.y1, a.x1, a.y1},
                             {a.x0, x.y0, x.x0, x.y1}, {x.x1, x.y0, a.x1, x.y1}};
            for (int k = 0; k < 4; k++) {
                if (parts[k].x0 < parts[k].x1 && parts[k].y0 < parts[k].y1 && m < 32) {
                    out[m++] = parts[k];
                }
            }
        }
        memcpy(q, out, (size_t)m * sizeof(rc_t));
        n = m;
    }
    for (int j = 0; j < n; j++) {
        if (c->fl.n >= MOY_UI_API_FLOOR) {
            c->fl.lost = 1;
            return;
        }
        if (ground) {
            c->fl.pend |= 1u << c->fl.n;
        }
        c->fl.box[c->fl.n++] = mua_box_of(q[j]);
    }
}

// The rows y0..y1 of R, across it.
void mua_floor_rows(moy_ui_ctx_t *c, int y0, int y1, int ground) {
    moy_ui_box_t r = c->sh.r;
    mua_floor_add(c, (rc_t){r.x, y0, r.x + r.w, y1}, ground);
}

// Rows y0..y1 of a dialog's card join its rows frame's floor during the
// pass, each wanting the card under it (`mua_ground_fill`), cut to its body's
// foot: a widening the card's safe band cannot hold mutes the dialog (it
// draws nothing more this frame and owes the next).
void mua_dlg_widen(moy_ui_ctx_t *c, int y0, int y1) {
    y1 = y1 < c->dlg.foot ? y1 : c->dlg.foot;
    if (y1 <= y0) {
        return;
    }
    if (y0 < c->dlg.s0 || y1 > c->dlg.s1) {
        c->fl.mute = 1;
        c->owe = 1;
        return;
    }
    moy_ui_box_t r = c->sh.r;
    mua_floor_add(c, (rc_t){r.x, y0, r.x + r.w, y1}, 1);
}

// Rows y0..y1 of R join the floor as R opens: one strip across R, merged
// with every strip it meets or touches, every one wanting its ground.
static void floor_strip(moy_ui_ctx_t *c, int y0, int y1) {
    moy_ui_box_t r = c->sh.r;
    y0 = y0 > r.y ? y0 : r.y;
    y1 = y1 < r.y + r.h ? y1 : r.y + r.h;
    if (y0 >= y1) {
        return;
    }
    for (int i = 0; i < c->fl.n;) {
        moy_ui_box_t f = c->fl.box[i];
        if (f.y <= y1 && f.y + f.h >= y0) {
            y0 = f.y < y0 ? f.y : y0;
            y1 = f.y + f.h > y1 ? f.y + f.h : y1;
            c->fl.box[i] = c->fl.box[--c->fl.n];
            i = 0;
            continue;
        }
        i++;
    }
    if (c->fl.n >= MOY_UI_API_FLOOR) {
        c->fl.lost = 1;
        return;
    }
    c->fl.box[c->fl.n++] = (moy_ui_box_t){r.x, (int16_t)y0, r.w, (int16_t)(y1 - y0)};
    c->fl.pend = c->fl.n >= 32 ? 0xffffffffu : (1u << c->fl.n) - 1;
}

// How many of the floor's rects box b meets.
static int floor_count(const moy_ui_ctx_t *c, moy_ui_box_t b) {
    rc_t q = mua_rc_of(b);
    int n = 0;
    for (int i = 0; i < c->fl.n; i++) {
        n += mua_rc_meets(mua_rc_of(c->fl.box[i]), q);
    }
    return n;
}

// The page's ground over box b, clipped to it.
void mua_ground_fill(const moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t b) {
    moy_canvas_row_t *row = (moy_canvas_row_t *)s->dst;
    int32_t *st = row->st, saved[4];
    memcpy(saved, &st[MOY_ST_CX0], sizeof(saved));
    rc_t q = mua_rc_of(b);
    q.x0 -= st[MOY_ST_CAM_X];
    q.x1 -= st[MOY_ST_CAM_X];
    q.y0 -= st[MOY_ST_CAM_Y];
    q.y1 -= st[MOY_ST_CAM_Y];
    if (mua_rc_cut(&q, (rc_t){saved[0], saved[1], saved[2], saved[3]})) {
        st[MOY_ST_CX0] = q.x0;
        st[MOY_ST_CY0] = q.y0;
        st[MOY_ST_CX1] = q.x1;
        st[MOY_ST_CY1] = q.y1;
        static const uint8_t none[1] = {0};
        if (c->sh.dlg) {
            // a dialog's body lies on its card: the card again, under the cut
            moy_ui_modal(s, c->dw.card, (moy_ui_span_t){none, 0}, c->fs, c->cls, mua_row_h(c));
        } else {
            moy_ui_page_ground(s, b, (moy_ui_span_t){none, 0}, c->fs,
                               mua_ground_of(c), NULL);
        }
    }
    memcpy(&st[MOY_ST_CX0], saved, sizeof(saved));
}

// A box the pass draws before R opens, half of it or more in R: the layout moved under the
// plan (a split's sizes changed with no input), so R's opening would ground what this pass
// drew there before it. The frame draws whole from here, R grounded first. A sliver in R
// is a mark's reach or a card's spill, which the pieces clip. `leaf`: b is a part's or a
// canvas's own; else a row's, which may hold R (the page's ground does).
void mua_plan_moved(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t b, int leaf) {
    if (!mua_armed(c) || c->fl.stage != 0 || c->sh.dlg) {
        return;
    }
    rc_t q = mua_rc_of(b), r = mua_rc_of(c->sh.r), in = q;
    if (!mua_rc_cut(&in, r)
        || 2 * (int32_t)(in.x1 - in.x0) * (in.y1 - in.y0) < (int32_t)(q.x1 - q.x0) * (q.y1 - q.y0)
        || (!leaf && q.x0 <= r.x0 && q.y0 <= r.y0 && q.x1 >= r.x1 && q.y1 >= r.y1)) {
        return;
    }
    mua_ground_fill(c, s, c->sh.r);
    c->fl.on = 0;
}

void moy_ui_api_own_draw(moy_ui_ctx_t *c, const moy_ui_sink_t *s, int32_t x, int32_t y, int32_t w,
                         int32_t h) {
    mua_plan_moved(c, s, (moy_ui_box_t){(int16_t)x, (int16_t)y, (int16_t)w, (int16_t)h}, 1);
}

// The floor's rects that want their ground get it.
void mua_ground_due(moy_ui_ctx_t *c, const moy_ui_sink_t *s) {
    uint32_t m = c->fl.pend;
    c->fl.pend = 0;
    for (int i = 0; m && i < c->fl.n; i++, m >>= 1) {
        if (m & 1u) {
            mua_ground_fill(c, s, c->fl.box[i]);
        }
    }
}

int mua_clip_in(clip_t *k, const moy_ui_sink_t *s, moy_ui_box_t b) {
    moy_canvas_row_t *row = (moy_canvas_row_t *)s->dst;
    int32_t *st = row->st;
    k->row = row;
    k->on = 1;
    k->c = NULL;
    memcpy(k->saved, &st[MOY_ST_CX0], sizeof(k->saved));
    int x0 = b.x - st[MOY_ST_CAM_X], y0 = b.y - st[MOY_ST_CAM_Y];
    int x1 = x0 + b.w, y1 = y0 + b.h;
    st[MOY_ST_CX0] = x0 > k->saved[0] ? x0 : k->saved[0];
    st[MOY_ST_CY0] = y0 > k->saved[1] ? y0 : k->saved[1];
    st[MOY_ST_CX1] = x1 < k->saved[2] ? x1 : k->saved[2];
    st[MOY_ST_CY1] = y1 < k->saved[3] ? y1 : k->saved[3];
    return st[MOY_ST_CX0] < st[MOY_ST_CX1] && st[MOY_ST_CY0] < st[MOY_ST_CY1];
}

void mua_clip_out(clip_t *k) {
    if (k->on) {
        memcpy(&k->row->st[MOY_ST_CX0], k->saved, sizeof(k->saved));
        k->on = 0;
    }
}

// Whether rows y..y+h on screen, with a mark's reach about them, meet the
// clip a draw holds now.
int mua_clip_meets(const moy_ui_sink_t *s, int y, int h, int m) {
    const int32_t *st = ((const moy_canvas_row_t *)s->dst)->st;
    int y0 = y - st[MOY_ST_CAM_Y];
    return y0 + h + m > st[MOY_ST_CY0] && y0 - m < st[MOY_ST_CY1];
}

// The next piece the draw reaches, its clip set: 0 where none is left.
static int clip_piece(clip_t *k) {
    const moy_ui_ctx_t *c = k->c;
    int32_t *st = k->row->st;
    int32_t cx = st[MOY_ST_CAM_X], cy = st[MOY_ST_CAM_Y];
    int n = pieces(c);
    // a dialog on its rows frame draws through its floor alone: what lies
    // outside R is the page under it, the host's
    int floor_only = c->sh.dlg && c->fl.stage == 1;
    while (++k->i < n) {
        if (floor_only && k->i < 4) {
            continue;
        }
        rc_t p = piece(c, k->i);
        if ((k->stacked && !mua_rc_cut(&p, k->in)) || !mua_rc_meets(p, k->ext)) {
            continue;
        }
        p.x0 -= cx;
        p.x1 -= cx;
        p.y0 -= cy;
        p.y1 -= cy;
        if (!mua_rc_cut(&p, (rc_t){k->saved[0], k->saved[1], k->saved[2], k->saved[3]})) {
            continue;
        }
        st[MOY_ST_CX0] = p.x0;
        st[MOY_ST_CY0] = p.y0;
        st[MOY_ST_CX1] = p.x1;
        st[MOY_ST_CY1] = p.y1;
        k->on = 1;
        return 1;
    }
    return 0;
}

// Notes a page's draw of b that shows over the hints band: b inside `in` where it stacks, inside
// the clip the canvas holds (moy_ui_api_over_band).
static void over_band(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t b, int stacked,
                      moy_ui_box_t in) {
    const int32_t *st = ((const moy_canvas_row_t *)s->dst)->st;
    rc_t r = mua_rc_of(b);
    rc_t clip = {st[MOY_ST_CX0] + st[MOY_ST_CAM_X], st[MOY_ST_CY0] + st[MOY_ST_CAM_Y],
                 st[MOY_ST_CX1] + st[MOY_ST_CAM_X], st[MOY_ST_CY1] + st[MOY_ST_CAM_Y]};
    if ((!stacked || mua_rc_cut(&r, mua_rc_of(in))) && mua_rc_cut(&r, clip)
        && mua_rc_cut(&r, mua_rc_of(c->hint_band))) {
        c->over_band = mua_box_of(r);
    }
}

// Clip a box's draw to `in` when it stacks; answers whether any of it
// shows. On a shift frame it answers once per piece the box reaches (with
// what draws past its edges -- a mark's reach, a card's shadow), and
// mua_clip_next moves to the next: a draw is `for (ok = mua_clip_row(..); ok; ok =
// mua_clip_next(&k))`.
int mua_clip_row(moy_ui_ctx_t *c, clip_t *k, const moy_ui_sink_t *s, moy_ui_box_t b,
                 int stacked, moy_ui_box_t in) {
    k->on = 0;
    k->c = NULL;
    mua_plan_moved(c, s, b, 0);
    int cast = c->fl.cast;
    c->fl.cast = 0;
    if (c->pop.hide) {
        return 0;                   // a popover sizing itself draws nothing
    }
    if (!stacked && c->cut_on && c->n_nest == c->cut_nest) {
        rc_t v = mua_rc_of(in);     // a flowing row's placed cell: clipped to its view, as the row
        if (!mua_rc_cut(&v, mua_rc_of(c->cut))) {
            return 0;
        }
        in = mua_box_of(v);
        stacked = 1;
    }
    if (stacked && (b.y + b.h <= in.y || b.y >= in.y + in.h)) {
        return 0;
    }
    if (c->n_nest == 0 && c->hint_band.h > 0 && c->over_band.w == 0
        && memcmp(&b, &c->hint_band, sizeof b) != 0) {
        over_band(c, s, b, stacked, in);
    }
    if (!mua_armed(c)) {
        if (!stacked || mua_clip_in(k, s, in)) {
            return 1;
        }
        mua_clip_out(k);            // none of it shows in the clip the canvas holds
        return 0;
    }
    if (c->fl.mute && c->fl.stage == 1) {
        return 0;                   // a dialog unlike the one planned draws nothing
    }
    mua_ground_due(c, s);
    moy_canvas_row_t *row = (moy_canvas_row_t *)s->dst;
    k->row = row;
    memcpy(k->saved, &row->st[MOY_ST_CX0], sizeof(k->saved));
    k->c = c;
    k->i = -1;
    k->stacked = stacked;
    k->in = mua_rc_of(in);
    // what draws past its box: a mark's reach, where the stop drawn last
    // carries one, and a card's shadow; a pixel's rounding otherwise
    int m = cast || (c->n_cur > 0 && (c->cur[c->n_cur - 1].st & MARKS)) ? 8 * c->fs : c->fs;
    k->ext = (rc_t){b.x - m, b.y - m, b.x + b.w + m, b.y + b.h + m};
    return clip_piece(k);
}

int mua_clip_next(clip_t *k) {
    mua_clip_out(k);
    return k->c != NULL && clip_piece(k);
}

// -- groups (ui.group) ---------------------------------------------------------------

// The open group's card: its x and width, its top on screen. A desk's card
// rings its rows a pixel out.
moy_ui_box_t mua_card_of(const moy_ui_ctx_t *c) {
    int in = c->cls && !c->grp_card ? 0 : mua_kmetric(MOY_UI_K_GROUP, MOY_UI_M_GROUP_INSET) * c->fs;
    int out = c->grp_card ? c->fs : 0;
    return (moy_ui_box_t){(int16_t)(c->page.x + in - out),
                          (int16_t)(c->page.y + c->grp_top - c->scroll - out),
                          (int16_t)(c->page.w - 2 * in + 2 * out), 0};
}

int mua_card_flags(const moy_ui_ctx_t *c) {
    if (!c->grp_card) {
        return mua_ground_of(c);
    }
    return (mua_ground_of(c) | MOY_UI_CARDED) & ~(moy_ui_depth()->card_cast ? MOY_UI_DESK : 0);
}

// A stacked row b of an open group shows: its marks (MOY_UI_F_FOCUS,
// MOY_UI_F_ON) are kept for the card's foot -- whether or not a shift
// frame's floor draws the row.
void mua_band_mark(moy_ui_ctx_t *c, moy_ui_box_t b, int stacked, int marks) {
    if (stacked && c->grp_open && b.y + b.h > c->page.y && b.y < c->page.y + c->page.h) {
        c->grp_flags = (uint16_t)(marks & (MOY_UI_F_FOCUS | MOY_UI_F_ON | MOY_UI_F_PRESSED
                                           | MOY_UI_F_HOT));
    }
}

// The card behind stacked row b, drawn under the row's clip (mua_band_mark
// keeps its marks).
void mua_band(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t b, int stacked) {
    if (!stacked || !c->grp_open) {
        return;
    }
    // a row the page's foot cuts inside its fade draws no rule: the fade
    // says the rows run on, and a rule there reads as a second foot line
    int foot = c->page.y + c->page.h;
    int cut = b.y + b.h > foot && b.y >= foot - FADE_H * c->fs;
    moy_ui_group_band(s, mua_card_of(c), b, c->grp_first ? 1 : cut ? 2 : 0, c->fs, mua_card_flags(c));
}

static int ring_reach(const moy_ui_ctx_t *c);

// Whether the page is a popover's body, its own (`win`) or one opened in it.
static int in_popover(const moy_ui_ctx_t *c) {
    return c->win == 2 || (c->n_nest && c->nest[c->n_nest - 1].kind == 3);
}

// `b` less what the page scrolled off: what a group's end draws again stays in its view.
static moy_ui_box_t view_cut(const moy_ui_ctx_t *c, moy_ui_box_t b) {
    int y0 = b.y > c->page.y ? b.y : c->page.y, y1 = b.y + b.h;
    y1 = y1 < c->page.y + c->page.h ? y1 : c->page.y + c->page.h;
    b.y = (int16_t)y0;
    b.h = (int16_t)(y1 > y0 ? y1 - y0 : 0);
    return b;
}

// The open group ends: its card's foot under its last row, and the gap the
// next group's caption keeps.
void mua_group_close(moy_ui_ctx_t *c, const moy_ui_sink_t *s) {
    if (!c->grp_open) {
        return;
    }
    c->grp_open = 0;
    c->grp_any = 1;
    if (c->grp_n) {
        clip_t k;
        EACH_ROW(c, k, s, c->grp_last, 1, c->page) {
            moy_ui_group_end(s, mua_card_of(c), c->grp_last, c->grp_flags, c->fs,
                             mua_card_flags(c));
            mua_clip_out(&k);
        }
        moy_ui_box_t fb = c->foot.b, last = c->grp_last;
        if (c->foot.on && fb.y >= last.y && fb.y + fb.h <= last.y + last.h) {
            // a button the group's last row: the foot's rounded corners cut
            // its edge and its ring, so it is drawn again over them, there alone (its picture, its
            // caller's, stands clear of them)
            int reach = ring_reach(c), r = moy_ui_group_r(c->fs), bottom = last.y + last.h;
            if (c->foot.bt.pic != NULL && fb.y + fb.h - c->pic_b.y - c->pic_b.h < r) {
                r = fb.y + fb.h - c->pic_b.y - c->pic_b.h;
            }
            moy_ui_box_t in = {(int16_t)(fb.x - reach), (int16_t)(bottom - r), (int16_t)(fb.w + 2 * reach),
                               (int16_t)(r + reach)};
            in = view_cut(c, in);
            EACH_ROW(c, k, s, in, 1, in) {
                moy_ui_button(s, fb, c->foot.kind, c->foot.flags, c->foot.interact, &c->foot.bt,
                              MOY_UI_PHASE_ALL | MOY_UI_PHASE_AGAIN);
                mua_clip_out(&k);
            }
        }
    }
    if (c->ring.due == 2) {
        // a focused button's ring over the row drawn flush under it, there alone
        int reach = ring_reach(c);
        moy_ui_box_t rb = c->ring.b, cut = c->ring.cut;
        int y0 = rb.y + rb.h > cut.y ? rb.y + rb.h : cut.y, y1 = rb.y + rb.h + reach;
        y1 = y1 < cut.y + cut.h ? y1 : cut.y + cut.h;
        if (y1 > y0) {
            moy_ui_box_t in = {(int16_t)(rb.x - reach), (int16_t)y0, (int16_t)(rb.w + 2 * reach), (int16_t)(y1 - y0)};
            in = view_cut(c, in);
            clip_t k;
            EACH_ROW(c, k, s, in, 1, in) {
                moy_ui_button_ring(s, rb, c->ring.kind, c->ring.flags, c->ring.interact, &c->ring.bt);
                mua_clip_out(&k);
            }
        }
    }
    c->ring.due = 0;
    c->foot.on = 0;
    // a desk's card keeps its ring's foot below its last row
    c->y = (int16_t)(c->y + (mua_kmetric(MOY_UI_K_GROUP, MOY_UI_M_GROUP_GAP) + c->grp_card) * c->fs);
    c->grp_card = 0;
    c->grp_end = c->y;
}

// Whether a dialog's or a popover's body (or a dialog's buttons) is being
// laid out: its stops are modal.
int mua_stop_room(moy_ui_ctx_t *c) {
    if (c->n_cur >= MOY_UI_API_STOPS - (mua_in_dialog(c) ? 0 : MOY_UI_API_MODAL)) {
        return 0;
    }
    return c->n_cur < c->room || stops_spill(c);
}

int mua_in_dialog(const moy_ui_ctx_t *c) {
    for (int i = 0; i < c->n_nest; i++) {
        if (c->nest[i].kind >= 2) {
            return 1;
        }
    }
    return 0;
}

// A stop recorded for the next frame's navigation: its state bits, or -1
// where it is no stop (a duplicate id, or a full frame).
// R's foot on screen.
static int r_foot(const moy_ui_ctx_t *c) {
    return c->sh.r.y + c->sh.r.h;
}

// A stop `ui.at` placed both frames that moved where the floor holds both
// its boxes (the last frame's moved with R, and its mark's reach where it
// carries one): it moves nothing else, and the floor already redraws it.
static int placed_move(const moy_ui_ctx_t *c, const moy_ui_stop_t *q, const moy_ui_stop_t *s) {
    if (q->id != s->id || !(q->flags & STOP_AT) || !(s->flags & STOP_AT)) {
        return 0;
    }
    int m = ((q->st | s->st) & MARKS) ? mua_mark_room(c) : 0;
    moy_ui_box_t a = {(int16_t)(q->b.x - m), (int16_t)(q->b.y + c->sh.dy - m),
                      (int16_t)(q->b.w + 2 * m), (int16_t)(q->b.h + 2 * m)};
    moy_ui_box_t b = {(int16_t)(s->b.x - m), (int16_t)(s->b.y - m), (int16_t)(s->b.w + 2 * m),
                      (int16_t)(s->b.h + 2 * m)};
    return mua_floor_holds(c, a) && mua_floor_holds(c, b);
}

// A stop drawn in a part of the table carrying its rows inside R: it moves
// with its row, so R's other stops are matched with the last frame's past it.
static int in_part(const moy_ui_ctx_t *c, const moy_ui_stop_t *s) {
    return c->sh.in_id && s->top == INT16_MIN;
}

// The last frame's stop R's stop i is matched with, past the parts' stops
// of both frames (fl.ci, fl.pi: the next of each); NULL for a part's.
static const moy_ui_stop_t *in_match(moy_ui_ctx_t *c, int i) {
    int end = c->fl.p0 + c->fl.pn;
    const moy_ui_stop_t *q = NULL;
    while (c->fl.ci <= i) {
        q = NULL;
        if (!in_part(c, &c->cur[c->fl.ci])) {
            while (c->fl.pi < end && in_part(c, &c->prev[c->fl.pi])) {
                c->fl.pi++;
            }
            q = c->fl.pi < end ? &c->prev[c->fl.pi] : NULL;
            if (c->fl.pi < end) {
                c->fl.pi++;
            }
        }
        c->fl.ci++;
    }
    return q;
}

// The stops of `v` (n of them) but the parts' (in_part).
static int in_count(const moy_ui_ctx_t *c, const moy_ui_stop_t *v, int n) {
    int k = 0;
    for (int i = 0; i < n; i++) {
        k += !in_part(c, &v[i]);
    }
    return k;
}

// Stop i was just recorded inside R on a shift frame: where it is not the
// last frame's stop of its id (none, another box once moved, a mark of
// another state), the floor takes R from its top down -- the floor
// only widens, and every stop after it draws whole -- but for a placed
// stop that moved inside the floor (`placed_move`).
static void floor_check(moy_ui_ctx_t *c, int i) {
    if (!mua_armed(c) || c->fl.stage != 1 || c->fl.unlike || i < c->fl.s0) {
        return;
    }
    const moy_ui_stop_t *s = &c->cur[i];
    const moy_ui_stop_t *q = mua_r_prev(c, i);
    if (c->sh.in_id) {
        if (in_part(c, s)) {
            in_match(c, i);
            return;                     // it moves with its row, which the table's floor holds
        }
        q = in_match(c, i);
    }
    if (q == NULL) {
        // new to R: one wholly past R's view (the line a key steps onto next) draws nothing there
        int m = (s->st & MARKS) ? mua_mark_room(c) : 0;
        moy_ui_box_t g = {(int16_t)(s->b.x - m), (int16_t)(s->b.y - m), (int16_t)(s->b.w + 2 * m),
                          (int16_t)(s->b.h + 2 * m)};
        if (!mua_rc_meets(mua_rc_of(g), mua_rc_of(c->sh.r))) {
            return;
        }
    }
    if (q == NULL || q->id != s->id || q->b.x != s->b.x || q->b.w != s->b.w
        || q->b.h != s->b.h || q->b.y + c->sh.dy != s->b.y
        || (((q->st ^ s->st) & MARKS) && !mua_floor_holds(c, s->b))) {
        if (q != NULL && placed_move(c, q, s)) {
            return;
        }
        c->fl.unlike = 1;
        if (c->sh.dlg) {
            mua_dlg_widen(c, s->b.y, c->dlg.foot);
        } else {
            mua_floor_rows(c, s->b.y, r_foot(c), 1);
        }
    }
}

// What a stop or a page `id` (STOP_PAGE in `flags` for a page) recorded at
// box b draws before R opens on a shift frame, its marks `st`, reaching `in`
// (b and what it draws past it: a mark's reach, a view's paper). Where that
// meets R and the last frame drew no stop of its id at b (the layout moved
// one into R, or showed one again there), R's pixels hold none of what it
// draws into R, which the floor's pieces would clip away. So all of R joins
// the floor, wanting its ground before this draws, and the floor is the
// pass's from here (`early`): what the stops before drew into R the floor
// held, and what R's opening adds to it the floor holds already. A page
// holding R draws its ground about R and is no such thing.
void mua_floor_late(moy_ui_ctx_t *c, uint32_t id, int flags, int st, moy_ui_box_t b,
                    moy_ui_box_t in) {
    if (!mua_armed(c) || c->fl.stage != 0 || c->sh.dlg || id == c->sh.id) {
        return;
    }
    int m = (st & MARKS) ? mua_mark_room(c) : 0;
    rc_t rr = mua_rc_of(c->sh.r);
    rc_t q = {in.x - m, in.y - m, in.x + in.w + m, in.y + in.h + m};
    if (!mua_rc_meets(q, rr) || (c->fl.early && mua_floor_holds(c, mua_box_of(q)))) {
        return;
    }
    if ((flags & STOP_PAGE) && q.x0 <= rr.x0 && q.y0 <= rr.y0 && q.x1 >= rr.x1 && q.y1 >= rr.y1) {
        return;
    }
    for (int j = 0; j < c->n_prev; j++) {
        const moy_ui_stop_t *p = &c->prev[j];
        if (p->id == id && ((p->flags ^ flags) & STOP_PAGE) == 0) {
            if (mua_same_box(p->b, b)) {
                return;                 // floor_reach's: the last frame drew it there
            }
            break;
        }
    }
    moy_ui_box_t r = c->sh.r;
    mua_floor_rows(c, r.y, r.y + r.h, 1);
    c->fl.early = 1;
    c->fl.unlike = 1;
}

static void floor_late(moy_ui_ctx_t *c, int i) {
    const moy_ui_stop_t *s = &c->cur[i];
    mua_floor_late(c, s->id, s->flags, s->st, s->b, s->b);
}

// Stop i was just recorded outside R on a shift frame (before R opens or
// after it closes), its marks set. The pieces clip its draw to what lies
// outside R and the floor, so where its box or its mark's reach meets R the
// floor must be a piece as it draws (floor_reach: from the pass's start for
// a stop before R) and, where R moved or its marks changed, hold that part
// of R. The audit (tests only) counts a failure otherwise.
static void reach_check(const moy_ui_ctx_t *c, int i) {
    const moy_ui_stop_t *s = &c->cur[i];
    // a dialog's rows frame: what lies outside its card is the page under
    // it, which the card covers where they meet
    if (!c->inst->audit_on || !mua_armed(c) || c->fl.stage == 1 || (s->flags & STOP_PAGE)
        || s->id == c->sh.id || c->sh.dlg) {
        return;
    }
    int was = 0;
    for (int j = 0; j < c->n_prev; j++) {
        if (c->prev[j].id == s->id && !(c->prev[j].flags & STOP_PAGE)) {
            was = c->prev[j].st & MARKS;
            break;
        }
    }
    int m = (s->st & MARKS) || was ? mua_mark_room(c) : 0;
    moy_ui_box_t b = {(int16_t)(s->b.x - m), (int16_t)(s->b.y - m), (int16_t)(s->b.w + 2 * m),
                      (int16_t)(s->b.h + 2 * m)};
    if (!mua_rc_meets(mua_rc_of(b), mua_rc_of(c->sh.r))) {
        return;
    }
    if ((c->fl.stage == 0 && !c->fl.early)
        || ((c->sh.dy || (s->st & MARKS) != was) && !mua_floor_holds(c, b))) {
        c->inst->audit_fail++;
    }
}

// The L8 record (tests only): what the stop just recorded draws, mixed in.
void mua_sig_mix(moy_ui_ctx_t *c, const void *p, size_t n) {
    if (c->inst->audit_on && c->n_cur > 0) {
        moy_ui_stop_t *s = &c->cur[c->n_cur - 1];
        s->sig = mua_hash((const uint8_t *)p, n, s->sig);
    }
}

void mua_sig_int(moy_ui_ctx_t *c, int32_t v) {
    mua_sig_mix(c, &v, sizeof(v));
}

// A stop asked for at box b: whether it lies wholly past the view of the
// page it is clipped to (as `clipped` judges it), and if so whether it takes
// a stop. Of those only the stops a key steps onto next do, which the reveal
// then scrolls in: the line nearest the view on each side (an arrow's, Tab's),
// the page's first stop and its last line (Home's, End's), the focused stop
// and the line on each side of it, the activated and the pressed stop (and
// the first drawn while focus is free), and for a PgUp or PgDn the last
// frame's walk ran out on, a page of stops past the view its way (`reach`,
// the steps owed, which the next frame's begin takes: `pwalk`). So the
// stops one frame records are bounded by what its views show, never by how
// long a page runs. BEY_RUN: it is of the run of stops the frame recorded
// last past the view, which a later line replaces (the line before the
// view, or before the focus, is the one left; past the page's last stop its
// last line); else it is recorded as any stop.
enum { BEY_IN = 0, BEY_RUN = 1 };

// Stop `id` was drawn past its view and its stop given up: noted, so an app's focus
// moved onto it waits for the frame that records it (moy_ui_api_focus).
static void bey_note(moy_ui_ctx_t *c, uint32_t id) {
    c->bey_ids[(id >> 5) % MOY_UI_API_BEYOND] |= 1u << (id & 31);
}
static int spans_meet(int lo, int hi, int16_t a, int16_t b) {
    return lo < b && hi > a;
}

static int mua_beyond(moy_ui_ctx_t *c, uint32_t id, moy_ui_box_t b, int flags) {
    int pg = c->page_stop;
    if (pg == NO_PAGE || pg >= c->n_cur || c->tp.open || (c->focus == 0 && !c->elsewhere)) {
        return BEY_IN;
    }
    if (((flags & STOP_AT) || c->at_last) && !(c->at_last && c->cut_on && c->n_nest == c->cut_nest)) {
        return BEY_IN;                  // placed: it stands where it was placed
    }
    if (mua_in_dialog(c) && !(c->cur[pg].flags & STOP_MODAL)) {
        return BEY_IN;
    }
    moy_ui_box_t v = c->cur[pg].b;
    int before_y = b.y + b.h <= v.y, after_y = b.y >= v.y + v.h;
    int before_x = b.x + b.w <= v.x, after_x = b.x >= v.x + v.w;
    if (!before_y && !after_y && !before_x && !after_x) {
        return BEY_IN;
    }
    int vert = before_y || after_y;
    int lo = vert ? b.y : b.x, hi = vert ? b.y + b.h : b.x + b.w;
    if (c->bey_pg != pg) {
        c->bey_pg = (uint8_t)pg;
        c->bey_bn = NO_PAGE;
        c->bey_a = c->bey_k = c->bey_r = 0;
    }
    if (id == c->focus) {
        c->bey_k = 1;                   // the line after it is the next it steps onto
        return BEY_IN;
    }
    if (id == c->act || id == c->press) {
        return BEY_IN;
    }
    int reach = c->reach != 0 && c->cur[pg].id == c->reach_pg ? c->reach : 0;
    if (!(vert ? after_y : after_x) && c->n_cur == pg + 1) {
        return BEY_IN;                  // the page's first stop: where Home goes
    }
    if (vert ? after_y : after_x) {
        if (reach > 0 && c->bey_a == 1 && !spans_meet(lo, hi, c->bey_alo, c->bey_ahi)
            && c->bey_r < reach) {
            c->bey_r++;
            return BEY_IN;              // PgDn's: the stops a page on past the view
        }
        if (!c->bey_a) {
            c->bey_a = 1;
            c->bey_alo = (int16_t)lo;
            c->bey_ahi = (int16_t)hi;
            return BEY_IN;
        }
        if (spans_meet(lo, hi, c->bey_alo, c->bey_ahi)) {
            return BEY_IN;
        }
    }
    if (c->bey_k == 1) {
        c->bey_k = 2;
        c->bey_klo = (int16_t)lo;
        c->bey_khi = (int16_t)hi;
        return BEY_IN;
    }
    if (c->bey_k == 2 && spans_meet(lo, hi, c->bey_klo, c->bey_khi)) {
        return BEY_IN;
    }
    c->bey_k = 0;
    // the run recorded last, still the frame's last stops, is this line's
    // where it meets it, else a later line replaces it
    int run = c->bey_bn != NO_PAGE && c->bey_bn == c->n_cur;
    if (run && spans_meet(lo, hi, c->bey_blo, c->bey_bhi)) {
        return BEY_RUN;
    }
    int deck = c->n_deck_cur == 0 || c->deck_cur[c->n_deck_cur - 1].stop < c->bey_b0;
    if (run && deck && reach < 0 && !(vert ? after_y : after_x)) {
        // PgUp's: the run keeps the last stops before the view, a page of them
        int len = c->n_cur - c->bey_b0, drop = len - (-reach - 1);
        if (drop > 0) {
            for (int i = 0; i < drop; i++) {
                bey_note(c, c->cur[c->bey_b0 + i].id);
            }
            memmove(&c->cur[c->bey_b0], &c->cur[c->bey_b0 + drop],
                    (size_t)(len - drop) * sizeof(moy_ui_stop_t));
            c->n_cur = (uint8_t)(c->n_cur - drop);
            if (len > drop) {
                c->cur[c->bey_b0].gap = 1;
            } else {
                c->bey_gap = 1;
            }
        }
        c->bey_blo = (int16_t)lo;
        c->bey_bhi = (int16_t)hi;
        return BEY_RUN;
    }
    if (run && deck) {
        while (c->n_cur > c->bey_b0) {
            bey_note(c, c->cur[--c->n_cur].id);
            c->bey_gap = 1;
        }
    }
    c->bey_b0 = c->n_cur;
    c->bey_blo = (int16_t)lo;
    c->bey_bhi = (int16_t)hi;
    return BEY_RUN;
}

int mua_stop(moy_ui_ctx_t *c, uint32_t id, moy_ui_box_t b, int flags, moy_ui_span_t name) {
    if (c->still) {
        return -1;
    }
    int bey = mua_beyond(c, id, b, flags);
    for (int i = 0; i < c->n_cur; i++) {
        if (c->cur[i].id == id && !(c->cur[i].flags & STOP_PAGE)) {
            if (c->dup != id) {
                c->dup = id;
                name_copy(c->dup_name, name);
            }
            return -1;
        }
    }
    if (!mua_stop_room(c)) {
        if (c->lost < 0xffff) {
            c->lost++;                  // drawn, but no stop: said once (moy_ui_api_lost)
        }
        return -1;
    }
    int dlg = mua_in_dialog(c);
    moy_ui_stop_t *s = &c->cur[c->n_cur++];
    if (bey == BEY_RUN) {
        c->bey_bn = c->n_cur;
    }
    s->id = id;
    s->b = b;
    s->flags = (uint16_t)((flags & 0xFFFF) | (dlg ? STOP_MODAL : 0) | (c->at_last ? STOP_AT : 0));
    s->page = c->page_stop;
    s->cut = (uint8_t)(c->at_last && c->cut_on && c->n_nest == c->cut_nest);
    s->part = 0;
    s->row = -1;
    s->top = 0;
    if (c->tp.open) {
        s->row = c->tp.row;             // drawn in a table's part: carried with its row
        s->top = INT16_MIN;
    }
    s->st = 0;
    s->quiet = (flags & STOP_QUIET) != 0;
    s->bare = 0;
    s->open = 0;
    s->gap = c->bey_gap;            // stops given up between it and the one before it
    c->bey_gap = 0;
    s->gen = 0;
    s->r_org = s->r_from = s->r_h = s->r_n = 0;
    s->r_x = s->r_kind = 0;
    // (where its keys stop, STOP_AT_TOP and STOP_AT_END, draws nothing)
    s->sig = c->inst->audit_on
                 ? mua_hash(name.p, name.n, (uint32_t)(s->flags & ~(STOP_AT_TOP | STOP_AT_END)))
                 : 0;
    if (c->modal && !dlg) {
        floor_late(c, c->n_cur - 1);
        reach_check(c, c->n_cur - 1);
        floor_check(c, c->n_cur - 1);
        return 0;                   // under a dialog: drawn, and no input reaches it
    }
    // focus free takes the first stop drawn -- in a dialog its body's, not
    // a button its card draws first
    if (c->focus == 0 && !c->elsewhere && !(flags & STOP_DLG_BTN)) {
        c->focus = id;
        c->focus_name[0] = 0;
    }
    int st = 0;
    if (c->focus == id) {
        c->focus_box = b;
        if (c->focus_name[0] == 0) {
            name_copy(c->focus_name, name);
        }
        // a popover's or a dialog's first frame shows no focus in it: the
        // surface the keys were on still shows its own this frame
        if (mua_lent(c) == NULL) {
            st |= MOY_UI_ST_FOCUS;
        }
    }
    if (c->act == id) {
        st |= MOY_UI_ST_ACTIVATED;
    }
    int p = c->in[MOY_UI_IN_PTR];
    if ((p & MOY_UI_P_LIVE) && mua_inside(b, c->in[MOY_UI_IN_X], c->in[MOY_UI_IN_Y])) {
        if (p & MOY_UI_P_HELD) {
            if (c->press == id && c->gesture == 1) {
                st |= MOY_UI_ST_PRESSED;
            }
        } else {
            st |= MOY_UI_ST_HOVER;
        }
    }
    if (c->act == id && c->tap_id == id && moy_ui_input() == MOY_UI_INPUT_TOUCH) {
        st |= MOY_UI_ST_PRESSED;        // a finger's tap: what it opens may be long in coming, and this frame stands
    }
    if (s->quiet) {
        st &= MOY_UI_ST_FOCUS;
    }
    s->st = (uint8_t)st;
    mua_sig_int(c, st);
    floor_late(c, c->n_cur - 1);
    reach_check(c, c->n_cur - 1);
    floor_check(c, c->n_cur - 1);
    return st;
}

// A greyed control's hover: it is no stop (no focus, no press), but a
// mouse resting over its box b hovers it as a stop's would, where the
// input reaches it (not under a dialog it is outside): MOY_UI_ST_HOVER,
// which earns it its tooltip and nothing else.
int mua_grey_hover(const moy_ui_ctx_t *c, moy_ui_box_t b) {
    int p = c->in[MOY_UI_IN_PTR];
    if ((c->modal && !mua_in_dialog(c)) || !(p & MOY_UI_P_LIVE) || (p & MOY_UI_P_HELD)) {
        return 0;
    }
    return mua_inside(b, c->in[MOY_UI_IN_X], c->in[MOY_UI_IN_Y]) ? MOY_UI_ST_HOVER : 0;
}

// The stop just recorded is a card or a part: with `gen` the app says what
// it shows there is a function of it. `pic`: the app draws the picture (a
// card with no tile of the engine's, a part), which a shift frame's floor
// holds whole or not at all, and which in R with no gen moves with no
// shift (MOY_UI_KD_BAD). Answers whether, on a shift frame, its gen moved:
// it then draws again.
const moy_ui_stop_t *mua_r_prev(const moy_ui_ctx_t *c, int i) {
    int end = c->fl.p0 + c->fl.pn;
    end = end < c->n_prev ? end : c->n_prev;
    for (int j = c->fl.p0; j < end; j++) {
        if (c->prev[j].id == c->cur[i].id && !(c->prev[j].flags & STOP_PAGE)) {
            return &c->prev[j];
        }
    }
    return NULL;
}

int mua_pic_note(moy_ui_ctx_t *c, const moy_ui_over_t *o, int pic) {
    if (c->n_cur == 0) {
        return 0;
    }
    int i = c->n_cur - 1;
    moy_ui_stop_t *s = &c->cur[i];
    s->flags |= (pic ? STOP_PIC : 0) | (o->has_gen ? STOP_GEN : 0);
    s->gen = o->gen;
    if (!mua_armed(c) || c->fl.stage != 1 || c->fl.unlike || i < c->fl.s0) {
        return 0;
    }
    const moy_ui_stop_t *q = mua_r_prev(c, i);
    return q != NULL && (!(q->flags & STOP_GEN) || !o->has_gen || q->gen != o->gen);
}

// A picture whose gen moved draws again: the rect it shows in, where its
// mark puts it (a lift) -- inside it what the card draws over the app's
// picture, around it the mark, which the gen does not move.
void mua_pic_redraw(moy_ui_ctx_t *c, moy_ui_box_t r) {
    if (!mua_floor_holds(c, r)) {
        mua_floor_add(c, mua_rc_of(r), 1);
    }
}

int mua_interact(int st) {
    return (st & MOY_UI_ST_PRESSED) ? MOY_UI_PRESSED : (st & MOY_UI_ST_HOVER) ? MOY_UI_HOVER : -1;
}

int mua_mark_flags(int st, const moy_ui_over_t *o) {
    int f = 0;
    if ((st & MOY_UI_ST_FOCUS) && o->mark != 0) {
        f |= MOY_UI_F_FOCUS;
    }
    if (o->current == 1) {
        f |= MOY_UI_F_ON;
    }
    return f;
}

uint32_t mua_id_of(const moy_ui_ctx_t *c, const moy_ui_over_t *o, moy_ui_span_t label) {
    return o->id.p != NULL ? mua_hash(o->id.p, o->id.n, c->scope)
                           : mua_hash(label.p, label.n, c->scope);
}

moy_ui_span_t mua_name_of(const moy_ui_over_t *o, moy_ui_span_t label) {
    return o->id.p != NULL ? o->id : label;
}

static void row_init(moy_ui_row_t *r, moy_ui_span_t label, int fs, const int16_t colors[3]) {
    memset(r, 0, sizeof(*r));
    r->label = label;
    r->glyph = -1;
    r->glyph_size = r->pad = r->pad_right = r->text_dy = MOY_UI_DEFAULT;
    r->glyph_ink = r->value_ink = MOY_UI_FROM_STYLE;
    r->scale = 1;
    r->fs = (int16_t)fs;
    memcpy(r->colors, colors, sizeof(r->colors));
}

// A value row (moy_ui.h, the parts) in box b, its marks from the stop's state.
void mua_vrow_init(const moy_ui_ctx_t *c, moy_ui_vrow_t *r, moy_ui_span_t label) {
    memset(r, 0, sizeof(*r));
    r->label = label;
    r->cur = -1;
    r->fs = c->fs;
    r->desk = (int16_t)mua_ground_of(c);
    r->card = c->grp_open;
    r->first = c->grp_open && c->grp_first;
    r->icon_slot = c->row_slot;
    r->icon_glyph = c->row_glyph;
}

void mua_vrow_draw(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t b, int stacked,
                   int kind, int st, const moy_ui_over_t *o, const moy_ui_vrow_t *r) {
    clip_t k;
    int f = mua_mark_flags(st, o) | ((st & MOY_UI_ST_PRESSED) ? MOY_UI_F_PRESSED : 0);
    int danger = r->kind == MOY_UI_VROW_DANGER ? MOY_UI_F_HOT : 0;
    if (c->inst->audit_on && c->n_cur > 0) {
        const moy_ui_box_t sb = c->cur[c->n_cur - 1].b;
        if (sb.x == b.x && sb.y == b.y && sb.w == b.w && sb.h == b.h) {
            int32_t w[5] = {kind, r->cur, r->v, r->lo, r->hi};
            mua_sig_mix(c, w, sizeof(w));
            mua_sig_mix(c, r->value.p, r->value.n);
        }
    }
    mua_band_mark(c, b, stacked, f | danger);
    EACH_ROW(c, k, s, b, stacked, c->page) {
        mua_band(c, s, b, stacked);
        moy_ui_vrow(s, b, kind, f | (o->disabled == 1 ? MOY_UI_F_DISABLED : 0), r);
        mua_clip_out(&k);
    }
}

// The stop a value row is, with its state bits (0: none, or a disabled row).
int mua_vrow_stop(moy_ui_ctx_t *c, uint32_t id, moy_ui_box_t b, int flags,
                  const moy_ui_over_t *o, moy_ui_span_t label) {
    if (o->disabled == 1) {
        return 0;
    }
    int st = mua_stop(c, id, b, flags, mua_name_of(o, label));
    return st < 0 ? 0 : st;
}

// -- the verbs -----------------------------------------------------------------------

// How far a focus mark reaches past its box, any class, at the scale.
int mua_mark_room(const moy_ui_ctx_t *c) {
    int r = 0;
    for (int i = 0; i < 3; i++) {
        int m = moy_ui_mark_reach(i);
        r = m > r ? m : r;
    }
    return (r + 2) * c->fs;
}

// R opens on a shift frame: its floor, from the stops the last frame drew
// in it and this frame's input -- the band the move exposed, the fades at
// either end and the outer page's foot fade over it, the rows of every stop
// whose marks may move (the last frame's marked stops, the stop focus is
// on) with the row after each, and every picture the floor reaches, whole.
// Where R is not what the last frame drew (its box, its scroll, its gen),
// the floor is all of R. Every rect wants the page's ground first.
// The floor R's opening builds, from the last frame's stops (`p0`, `n` of
// them) and this frame's input: the band the move uncovered, the fades at
// either end and the outer page's foot (`of`, its bottom), the rows of
// every stop whose marks change and the row after each, a row's mark R's
// edge cuts while it moves, and the rows between two strips a picture
// reaches, but a card's whose pictures draw in pieces (moy_ui_api_card_piece).
static void floor_build(moy_ui_ctx_t *c, int p0, int n, int of) {
    moy_ui_box_t r = c->sh.r;
    int top = r.y, foot = r.y + r.h, dy = c->sh.dy;
    if (c->sh.over.w > 0) {
        mua_floor_add(c, mua_rc_of(c->sh.over), 1);     // what the console drew over R
    }
    if (dy < 0) {
        floor_strip(c, foot + dy, foot);
    } else if (dy > 0) {
        floor_strip(c, top, top + dy);
    }
    if (dy) {
        // R's edges, where it holds cards: a card's text a whole frame
        // cuts there draws otherwise than the moved one, so what moved
        // across an edge is drawn again
        int cards = 0;
        for (int j = 0; j < n && !cards; j++) {
            cards = (c->prev[p0 + j].flags & STOP_GRID) != 0;
        }
        if (cards) {
            int e = 12 * c->fs;
            floor_strip(c, top, top + e);
            floor_strip(c, foot - e, foot);
        }
        int f = FADE_H * c->fs;
        floor_strip(c, foot - f + (dy < 0 ? dy : 0), foot);
        if (c->sh.head) {
            floor_strip(c, top, top + f + (dy > 0 ? dy : 0));
        }
        floor_strip(c, of - f, of);
    }
    int reach = mua_mark_room(c);
    const moy_ui_stop_t *v = &c->prev[p0];
    for (int j = 0; j < n; j++) {
        if (c->sh.in_id && v[j].top == INT16_MIN) {
            continue;                   // a part's stop moves with its row (the table's floor)
        }
        // a mark drawn last frame this one does not draw, or the other way:
        // the frame's press, hover and activation are none (the plan)
        // (a page's stop wears none: a table's rows' view shares its id)
        int now = c->focus != 0 && v[j].id == c->focus && !c->elsewhere
                          && !(v[j].flags & STOP_PAGE)
                      ? MOY_UI_ST_FOCUS : 0;
        // a row's mark R's edge cuts is drawn to the edge: it moves with no
        // shift; a grid's card draws its own whole and the edge clips it, so
        // it moves, but for the strips at R's edges
        int cut = dy && !(v[j].flags & STOP_GRID) && (now || (v[j].st & MARKS))
                  && (v[j].b.y - reach < top || v[j].b.y + v[j].b.h + reach > foot
                      || v[j].b.y + dy - reach < top || v[j].b.y + v[j].b.h + dy + reach > foot);
        if ((v[j].st & MARKS) == now && !cut) {
            continue;
        }
        int y0 = v[j].b.y - reach, y1 = v[j].b.y + v[j].b.h;
        if (j + 1 < n && v[j + 1].b.y + v[j + 1].b.h > y1) {
            y1 = v[j + 1].b.y + v[j + 1].b.h;
        }
        floor_strip(c, y0 + dy, y1 + reach + dy);
    }
    if (c->typed_box.w > 0) {
        // the field typed into: its text and its caret
        floor_strip(c, c->typed_box.y + dy, c->typed_box.y + c->typed_box.h + dy);
    }
    c->fl.early = (uint8_t)floor_reach(c, p0, n, 0, 1, 0);
    for (int pass = 0; pass < 4; pass++) {
        int grew = 0;
        for (int j = 0; j < n; j++) {
            if (!(v[j].flags & STOP_PIC) || v[j].id == c->sh.in_id
                || ((c->pieced & 2) && (v[j].flags & STOP_GRID))) {
                continue;               // (the carried table's parts each lie in their row, and a
                                        // card's picture may be drawn in pieces)
            }
            moy_ui_box_t b = v[j].b;
            b.y = (int16_t)(b.y + dy);
            // a picture the app draws clips to the one rect it lies in
            // (ui.card_clip); one two rects reach takes their rows between
            if (floor_count(c, b) > 1) {
                floor_strip(c, b.y, b.y + b.h);
                grew = 1;
            }
        }
        if (!grew) {
            break;
        }
    }
}

// Rows y0..y1 of a placed table's view join the floor; where the app draws
// a picture on its rows, as whole rows (row 0's top at `base`), so a
// picture lies in one rect of the floor or in none (ui.card_clip).
void mua_table_strip(moy_ui_ctx_t *c, int y0, int y1, int base, int rh, int pic) {
    if (pic) {
        y0 = base + moy_ui_fdiv(y0 - base, rh) * rh;
        y1 = base + moy_ui_fdiv(y1 - base + rh - 1, rh) * rh;
    }
    floor_strip(c, y0, y1);
}

static void in_rows(moy_ui_ctx_t *c, int y0, int y1, int base, int rh) {
    y0 = base + moy_ui_fdiv(y0 - base, rh) * rh;
    y1 = base + moy_ui_fdiv(y1 - base + rh - 1, rh) * rh;
    rc_t q = {c->sh.in.x, y0, c->sh.in.x + c->sh.in.w, y1};
    if (mua_rc_cut(&q, mua_rc_of(c->sh.in))) {
        mua_floor_add(c, q, 1);
    }
}

// The table carrying its rows moves inside R (its view sh.in, by
// sh.in_dy): its floor -- the band the move uncovered, the rows its edges
// fade over (a row tall, the last frame's moved and this one's) and the
// outer page's foot fade (`of`, its bottom), and where the focused row or
// its mark moved (`was`, `was_mark` the last frame's; `now`, `mark` this
// one's), each row reached a mark's reach about it. `base` is row 0's top
// on screen this frame.
void mua_table_in_floor(moy_ui_ctx_t *c, int base, int rh, int was, int was_mark, int now,
                        int mark, int of) {
    int top = c->sh.in.y, foot = c->sh.in.y + c->sh.in.h, dy = c->sh.in_dy;
    if (dy < 0) {
        in_rows(c, foot + dy, foot, base, rh);
    } else if (dy > 0) {
        in_rows(c, top, top + dy, base, rh);
    }
    if (dy) {
        int f = rh < c->sh.in.h ? rh : c->sh.in.h;
        in_rows(c, top, top + f + (dy > 0 ? dy : 0), base, rh);
        in_rows(c, foot - f + (dy < 0 ? dy : 0), foot, base, rh);
        in_rows(c, of - FADE_H * c->fs, of, base, rh);
    }
    if (was != now || was_mark != mark) {
        int reach = mua_mark_room(c);
        if (was >= 0) {
            in_rows(c, base + was * rh - reach, base + (was + 1) * rh + reach, base, rh);
        }
        if (now >= 0) {
            in_rows(c, base + now * rh - reach, base + (now + 1) * rh + reach, base, rh);
        }
    }
}

// The text view moving inside R (its view sh.in, by sh.in_dy): the fades
// the move carries join the floor -- its foot's and the outer page's (`of`,
// its bottom) over it. The band the move uncovers and the rows whose gens
// moved are the view's pass's own (moy_ui_text_plan).
void mua_view_in_floor(moy_ui_ctx_t *c, int of) {
    int dy = c->sh.in_dy;
    if (!dy) {
        return;
    }
    int foot = c->sh.in.y + c->sh.in.h, f = FADE_H * c->fs;
    rc_t a = {c->sh.in.x, foot - f + (dy < 0 ? dy : 0), c->sh.in.x + c->sh.in.w, foot};
    rc_t b = {c->sh.in.x, of - f, c->sh.in.x + c->sh.in.w, of};
    if (mua_rc_cut(&a, mua_rc_of(c->sh.in))) {
        mua_floor_add(c, a, 1);
    }
    if (mua_rc_cut(&b, mua_rc_of(c->sh.in))) {
        mua_floor_add(c, b, 1);
    }
}

// What the last frame drew into R from outside it -- a stop's box reaching
// into R, a mark's reach about a stop beside it -- joins the floor where R's
// pixels no longer hold it: on a move, the rows it drew and the rows the
// move carried them to; on a rows frame, the rows of a stop whose marks
// change. `p0`, `n`: R's own stops among the last frame's; on a placed
// table's view, rows whole from `base` (`rh` high) where it draws pictures.
// Answers whether such a stop was drawn before R opened: its part of R
// the floor takes draws through it, which is then the pass's from its start.
static int floor_reach(moy_ui_ctx_t *c, int p0, int n, int base, int rh, int pic) {
    moy_ui_box_t r = c->sh.r;
    int dy = c->sh.dy, reach = mua_mark_room(c), early = 0, at = c->n_prev;
    for (int i = 0; i < c->n_prev; i++) {
        if (c->prev[i].id == c->sh.id && (c->prev[i].flags & STOP_PAGE)) {
            at = i;
            break;
        }
    }
    for (int i = 0; i < c->n_prev; i++) {
        const moy_ui_stop_t *v = &c->prev[i];
        if ((i >= p0 && i < p0 + n) || (v->flags & STOP_PAGE) || v->id == c->sh.id
            || (v->top == INT16_MIN && c->tc.id == c->sh.id)) {
            continue;                   // R's own (a part's stop moves with its row)
        }
        int now = c->focus != 0 && v->id == c->focus && !c->elsewhere ? MOY_UI_ST_FOCUS : 0;
        int m = now || (v->st & MARKS) ? reach : 0;
        int x0 = v->b.x - m, x1 = v->b.x + v->b.w + m;
        int y0 = v->b.y - m, y1 = v->b.y + v->b.h + m;
        if (x1 <= r.x || x0 >= r.x + r.w || y1 <= r.y || y0 >= r.y + r.h) {
            continue;
        }
        early |= i < at;            // whatever of it the floor takes, it draws
        if (dy || (v->st & MARKS) != now) {
            mua_table_strip(c, y0, y1, base, rh, pic);
        }
        if (dy) {
            mua_table_strip(c, y0 + dy, y1 + dy, base, rh, pic);
        }
    }
    return early;
}

// A placed table's view R opens on a shift frame: its floor -- the band
// the move uncovered, the fades a row tall at either end (the last frame's
// moved and this one's) and the outer page's foot fade (`of`, its bottom),
// and where the focused row or its mark moved (`was`, `was_mark` the last
// frame's; `now`, `mark` this one's), each row reached a mark's reach
// about it. `base` is row 0's top on screen this frame.
void mua_table_floor(moy_ui_ctx_t *c, int base, int rh, int was, int was_mark, int now,
                     int mark, int pic, int of) {
    moy_ui_box_t r = c->sh.r;
    int top = r.y, foot = r.y + r.h, dy = c->sh.dy;
    if (dy < 0) {
        mua_table_strip(c, foot + dy, foot, base, rh, pic);
    } else if (dy > 0) {
        mua_table_strip(c, top, top + dy, base, rh, pic);
    }
    if (dy) {
        int f = rh < r.h ? rh : r.h;
        mua_table_strip(c, top, top + f + (dy > 0 ? dy : 0), base, rh, pic);
        mua_table_strip(c, foot - f + (dy < 0 ? dy : 0), foot, base, rh, pic);
        mua_table_strip(c, of - FADE_H * c->fs, of, base, rh, pic);
    }
    if (was != now || was_mark != mark) {
        int reach = mua_mark_room(c);
        if (was >= 0) {
            mua_table_strip(c, base + was * rh - reach, base + (was + 1) * rh + reach, base, rh, pic);
        }
        if (now >= 0) {
            mua_table_strip(c, base + now * rh - reach, base + (now + 1) * rh + reach, base, rh, pic);
        }
    }
    c->fl.early = (uint8_t)floor_reach(c, 0, 0, base, rh, pic);
}

// Whether a stop this pass drew before R opened reaches into R with its marks where the floor then
// held none of R for it to draw through.
static int cut_reach(const moy_ui_ctx_t *c) {
    int reach = mua_mark_room(c);
    for (int i = 0; i < c->n_cur; i++) {
        const moy_ui_stop_t *v = &c->cur[i];
        moy_ui_box_t b = {(int16_t)(v->b.x - reach), (int16_t)(v->b.y - reach),
                          (int16_t)(v->b.w + 2 * reach), (int16_t)(v->b.h + 2 * reach)};
        if ((v->st & MARKS) && !(v->flags & STOP_PAGE) && mua_rc_meets(mua_rc_of(b), mua_rc_of(c->sh.r))
            && !mua_floor_holds(c, b)) {
            return 1;
        }
    }
    return 0;
}

static void floor_open(moy_ui_ctx_t *c, const moy_ui_keep_t *k, moy_ui_box_t ct, int scroll,
                       const moy_ui_over_t *o, moy_ui_box_t outer) {
    moy_ui_box_t r = c->sh.r;
    int top = r.y, foot = r.y + r.h, dy = c->sh.dy;
    int early = c->fl.early;
    c->fl.stage = 1;
    if (!early) {
        c->fl.n = 0;
        c->fl.pend = 0;
    }
    c->fl.p0 = k->s0;
    c->fl.pn = k->sn;
    if (c->fl.unlike || o == NULL || !o->has_gen || !(k->kd & MOY_UI_KD_GEN) || o->gen != k->gen
        || ct.x != r.x || ct.y != r.y || ct.w != r.w || ct.h != r.h
        || scroll - k->drawn != -dy || c->fl.p0 + c->fl.pn > c->n_prev) {
        c->fl.unlike = 1;
        if (cut_reach(c)) {
            c->fl.dirty = 1;        // it is grounded over: the next frame draws whole
            c->owe = 1;
        }
        mua_floor_rows(c, top, foot, 1);
        return;
    }
    if (early) {
        return;                     // begin's floor, which the stops before R drew through
    }
    floor_build(c, c->fl.p0, c->fl.pn, outer.y + outer.h);
}

// Make `ct` the page the rows stack in: its scroll kept by `id` (clamped by
// the rows it held last frame) and its stop, which a drag scrolls; `o` its
// override block (its gen), `outer` the page it lies in.
static void open_page(moy_ui_ctx_t *c, uint32_t id, moy_ui_box_t ct, int flags,
                      const moy_ui_over_t *o, moy_ui_box_t outer) {
    c->page_new = (uint8_t)(mua_keep_of(c, id) == NULL);
    moy_ui_keep_t *k = mua_keep(c, id, MOY_UI_KEEP_PAGE);
    c->page = ct;
    c->wide_x = ct.x;
    c->wide_w = ct.w;
    c->y = c->grp_end = 0;
    c->scroll = 0;
    c->page_keep = -1;
    if (k != NULL) {
        // the rows' height less what shows of them: the page less the hint
        // band its foot gave up last frame
        int16_t foot = k->foot;
        int32_t most = k->rows - (ct.h - k->foot);
        k->foot = 0;
        if (k->scroll <= most && !(k->sc.flags & MOY_UI_SCROLL_GLIDE)) {
            k->over = 0;            // (a glide past the rows keeps its room until it lands)
        }
        most += k->over;
        // under `follow` a page that rests on its foot (or opens) is there
        int follow = o != NULL && (o->flags2 & MOY_UI_O2_FOLLOW);
        if (follow && c->page_new) {
            k->rest = 1;
        }
        if (follow && k->rest
            && !(k->sc.flags & (MOY_UI_SCROLL_DRAG | MOY_UI_SCROLL_FLING | MOY_UI_SCROLL_GLIDE))) {
            k->scroll = most;
        }
        if ((k->rows > 0 || k->scroll <= 0) && k->scroll > most) {
            k->scroll = most;
        }
        if (k->scroll > 32767) {
            k->scroll = 32767;
        }
        if (k->scroll < 0) {
            k->scroll = 0;
        }
        k->rest = (uint8_t)(follow && k->scroll >= most);
        c->scroll = (int16_t)k->scroll;
        k->rows = 0;
        c->page_keep = kept_at(c, k);
        if (mua_armed(c) && c->fl.stage == 0 && id == c->sh.id) {
            moy_ui_box_t r = ct;
            r.h = (int16_t)(r.h - foot);
            floor_open(c, k, r, c->scroll, o, outer);
        }
        int held = o != NULL && o->has_gen && o->gen == k->gen && k->drawn == c->scroll
                   && (k->kd & (MOY_UI_KD_DRAWN | MOY_UI_KD_GEN))
                          == (MOY_UI_KD_DRAWN | MOY_UI_KD_GEN);
        k->drawn = c->scroll;
        k->gen = o != NULL ? o->gen : 0;
        k->kd = (uint8_t)(MOY_UI_KD_PAGE | (o != NULL && o->has_gen ? MOY_UI_KD_GEN : 0)
                          | (held ? MOY_UI_KD_HELD : 0));
    }
    c->page_stop = NO_PAGE;
    if (mua_stop_room(c)) {
        moy_ui_stop_t *p = &c->cur[c->n_cur];
        memset(p, 0, sizeof(*p));
        p->id = id;
        p->b = ct;
        p->flags = (uint16_t)(STOP_PAGE | flags);
        p->page = NO_PAGE;
        p->row = -1;
        c->page_stop = c->n_cur++;
        floor_late(c, c->page_stop);
    }
    if (c->fl.stage == 1 && id == c->sh.id) {
        c->fl.s0 = c->n_cur;
        c->fl.ci = c->fl.s0;
        c->fl.pi = c->fl.p0;
    }
}

// Whether R, its stops now cur[s0..s0+sn), lost one of its tail: one the last frame drew after
// what is now R's last, which the move left in R's view. One the move took out of the view stands
// in no frame's stops, and nothing lies where it was.
static int tail_gone(const moy_ui_ctx_t *c, int s0, int sn) {
    if (c->sh.in_id || c->sh.dlg) {
        return 1;
    }
    const moy_ui_stop_t *p = &c->prev[c->fl.p0];
    int j = c->fl.pn - 1, foot = r_foot(c);
    for (; j >= 0 && (sn <= 0 || p[j].id != c->cur[s0 + sn - 1].id); j--) {
        int y = p[j].b.y + c->sh.dy;
        if (y < foot && y + p[j].b.h > c->sh.r.y) {
            return 1;
        }
    }
    return 0;
}

// The open page is done (its nest closes, ui.end, the next page): what it
// holds, for the next frame's plan -- the stops drawn in it and whether any
// is one no shift may move: a stop ui.at placed, a table's or a part's
// picture with no gen (a card's with none draws again on every shift
// frame, mua_pic_note, and one out of view draws nothing to go stale; the
// page then holds no claim that it draws as it did, MOY_UI_KD_HELD). R
// closing on a shift frame: the ground under the stops its tail lost, the
// ground its floor still wants, and under the audit its stops' records
// against the last frame's.
void mua_page_close(moy_ui_ctx_t *c, const moy_ui_sink_t *s) {
    moy_ui_keep_t *k = mua_page_keep(c);
    if (k == NULL || c->page_stop == NO_PAGE || c->cur[c->page_stop].id != k->id) {
        return;
    }
    if (k->rest && !(k->sc.flags & (MOY_UI_SCROLL_DRAG | MOY_UI_SCROLL_FLING | MOY_UI_SCROLL_GLIDE))) {
        // `follow`: rows measured as they came into view moved its foot, where the next frame stands
        int32_t most = k->rows - (c->page.h - k->foot) + k->over;
        if (most > 0 && most != k->scroll) {
            c->owe = 1;
        }
    }
    int s0 = c->page_stop + 1, sn = c->n_cur - s0;
    int bad = 0, at = 0, owed = 0;
    for (int i = s0; i < c->n_cur; i++) {
        uint16_t f = c->cur[i].flags;
        at |= (f & STOP_AT) && !c->cur[i].cut;      // (placed in the page's flow, it moves with it)
        if ((f & STOP_PIC) && !(f & STOP_GEN)) {
            bad |= !(f & STOP_GRID);
            owed = 1;
        }
    }
    if (mua_armed(c) && c->fl.stage == 1 && k->id == c->sh.id) {
        int cn = c->sh.in_id ? in_count(c, &c->cur[s0], sn) : sn;
        int pn = c->sh.in_id ? in_count(c, &c->prev[c->fl.p0], c->fl.pn) : c->fl.pn;
        if (!c->fl.unlike && !c->fl.mute && cn < pn && tail_gone(c, s0, sn)) {
            int y = sn > 0 ? c->cur[c->n_cur - 1].b.y + c->cur[c->n_cur - 1].b.h
                           : (c->sh.dlg ? c->page.y : c->sh.r.y);
            if (c->sh.dlg) {
                mua_dlg_widen(c, y, c->dlg.foot);
            } else {
                mua_floor_rows(c, y, r_foot(c), 1);
            }
        }
        mua_ground_due(c, s);
        if (c->inst->audit_on && !c->fl.unlike && !c->fl.mute) {
            for (int j = 0; j < sn; j++) {
                const moy_ui_stop_t *a = &c->cur[s0 + j];
                const moy_ui_stop_t *q = in_part(c, a) ? NULL : mua_r_prev(c, s0 + j);
                // (a part's row's floor holds it; a stop new to R came into view on the floor)
                if (q != NULL && a->sig != q->sig && !mua_floor_holds(c, a->b)) {
                    c->inst->audit_fail++;
                }
            }
        }
        if (c->fl.lost && c->inst->audit_on) {
            c->inst->audit_fail++;
        }
        c->fl.stage = 2;
    }
    k->s0 = (uint8_t)s0;
    k->sn = (uint8_t)(sn > 0 ? sn : 0);
    k->kd |= MOY_UI_KD_DRAWN | (bad ? MOY_UI_KD_BAD : 0) | (at ? MOY_UI_KD_AT : 0);
    if (owed) {
        k->kd &= (uint8_t)~MOY_UI_KD_HELD;
    }
}

// What the open page (or region) shows, across: a page whose rows stand in a column scrolls
// under its whole width, which its fade and its thumb are drawn in.
moy_ui_box_t mua_page_view(const moy_ui_ctx_t *c) {
    return (moy_ui_box_t){c->wide_x, c->page.y, c->wide_w, c->page.h};
}

void moy_ui_api_page(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_span_t title,
                     const moy_ui_over_t *o, moy_ui_box_t *content) {
    o = mua_over(o);
    mua_grid_end(c, s);
    mua_group_close(c, s);
    if (c->n_nest == 0) {
        mua_page_close(c, s);
    }
    c->grp_any = 0;
    moy_ui_box_t b = c->surface;
    if (c->has_at) {
        b = c->at;
        c->has_at = 0;
    }
    moy_ui_box_t ct = b;
    clip_t k;
    int drew = 0;
    // a page's id is its title, or `o.id` where two pages share one
    moy_ui_span_t pid = o->id.p != NULL ? o->id : title;
    uint32_t page_id = mua_hash(pid.p, pid.n, PAGE_SALT);
    if (c->n_nest == 0 && mua_armed(c) && c->fl.stage == 0) {
        // a shift planned over last frame's page draws only about its R:
        // a page last frame did not hold (a page pushed, one popped to)
        // draws whole
        int held = 0;
        for (int j = 0; j < c->n_prev && !held; j++) {
            held = (c->prev[j].flags & STOP_PAGE) && c->prev[j].id == page_id;
        }
        if (!held) {
            c->fl.on = 0;
        }
    }
    if (c->n_nest == 0 && !moy_ui_api_peek(c)) {
        // the title is the bar's, never drawn in the page (rows scroll under no head)
        size_t tn = title.n < MOY_UI_API_TIP - 1 ? title.n : MOY_UI_API_TIP - 1;
        if (tn) {
            memcpy(c->page_title, title.p, tn);
        }
        c->page_title[tn] = 0;
    }
    static const uint8_t untitled[1] = {0};
    moy_ui_span_t head = {untitled, 0};
    if (o->flags2 & MOY_UI_O2_BARE) {
        drew = 1;           // its host painted its ground: untitled, its content is its box
    } else {
        EACH_PIECE(c, k, s, b) {
            moy_ui_page_ground(s, b, head, c->fs, mua_ground_of(c), &ct);
            drew = 1;
        }
    }
    if (!drew) {
        // nothing of it is drawn this frame: its content rect all the same
        moy_canvas_row_t *row = (moy_canvas_row_t *)s->dst;
        int32_t saved[4];
        memcpy(saved, &row->st[MOY_ST_CX0], sizeof(saved));
        row->st[MOY_ST_CX1] = row->st[MOY_ST_CX0];
        moy_ui_page_ground(s, b, head, c->fs, mua_ground_of(c), &ct);
        memcpy(&row->st[MOY_ST_CX0], saved, sizeof(saved));
    }
    open_page(c, page_id, ct, o->nav == 0 ? STOP_NAV_OFF : 0, o, ct);
    if (c->n_nest == 0 && c->column && ct.w >= MOY_UI_COLUMN_FROM * c->fs) {
        c->page.w = (int16_t)(MOY_UI_COLUMN * c->fs);
        c->page.x = (int16_t)(ct.x + (ct.w - c->page.w) / 2);
    }
    if (content != NULL) {
        *content = c->page;
    }
}

int moy_ui_api_page_again(moy_ui_ctx_t *c, int laid) {
    moy_ui_keep_t *k = mua_page_keep(c);
    if (c->n_nest != 0 || k == NULL || c->page_stop == NO_PAGE) {
        return 0;
    }
    int again = laid;
    if (c->scroll > 0) {
        // where the next frame's page opens its scroll (open_page): the rows it holds now,
        // less what shows of them (the page less what its docks took this pass, k->foot)
        int32_t most = k->rows - c->cur[c->page_stop].b.h;
        int glide = (k->sc.flags & MOY_UI_SCROLL_GLIDE) != 0;
        most += k->scroll <= most && !glide ? 0 : k->over;
        most = most > 0 ? most : 0;
        if (c->scroll > most) {
            if (k->scroll > most) {
                k->scroll = most;
            }
            again = 1;
        }
    }
    if (c->focus && !c->modal && !c->elsewhere && mua_find(c->cur, c->n_cur, c->focus) < 0) {
        // focus on a stop of the page the last frame drew and this pass drew none of: it
        // passes on now, as the next begin would pass it (where no dialog drew, whose
        // first frame's begin lands focus on the stop it names)
        int fi = mua_find(c->prev, c->n_prev, c->focus);
        uint32_t pid = c->cur[c->page_stop].id;
        int on = 0;
        for (int j = fi >= 0 ? c->prev[fi].page : NO_PAGE, hop = 0;
             j != NO_PAGE && j < c->n_prev && hop < MOY_UI_API_STOPS && !on; j = c->prev[j].page, hop++) {
            on = c->prev[j].id == pid && (c->prev[j].flags & STOP_PAGE);
        }
        for (int i = 0; i < c->n_cur && on; i++) {
            on = !(c->cur[i].flags & STOP_MODAL);   // a dialog drew: its begin lands focus
        }
        if (on) {
            focus_pass(c, c->cur, c->n_cur);
            again = 1;
        }
    }
    if (!again) {
        return 0;
    }
    c->n_cur = c->page_stop;
    while (c->n_cap_cur > 0 && c->cap_cur[c->n_cap_cur - 1].page >= c->page_stop) {
        c->n_cap_cur--;
    }
    // the input the first pass took is gone: the second draws, and no stop takes it again
    pass_clear(c);
    c->kv_next = c->kv_n = 0;
    c->page_y = 0;
    c->tab_step = 0;
    c->typed_n = 0;
    c->in[MOY_UI_IN_BTNP] = c->in[MOY_UI_IN_KEY] = c->in[MOY_UI_IN_REP] = 0;
    c->in[MOY_UI_IN_KEYREP] = c->in[MOY_UI_IN_WHEEL_X] = c->in[MOY_UI_IN_WHEEL_Y] = 0;
    c->in[MOY_UI_IN_DT] = 0;
    c->in[MOY_UI_IN_PTR] &= ~MOY_UI_P_EDGE;
    return 1;
}

// A label's text options (moy_ui_api_text, moy_ui_api_text_size), taken
// from the context: where its text lies across the row (`m`'s x and w), the
// sunk well's (`well`), the sink its text draws through (`ts`: the scale's).
typedef struct {
    int lines, align, tone, role, sunk, card;
    moy_ui_box_t m, well;
    moy_ui_sink_t ts;
} txt_plan_t;

static int txt_take(moy_ui_ctx_t *c, const moy_ui_sink_t *s, txt_plan_t *p) {
    if (!(c->txt.lines || c->txt.centre || c->txt.tone || c->txt.role >= 0 || c->txt.scale ||
          c->txt.w)) {
        return 0;
    }
    p->ts = *s;
    if (c->txt.scale) {
        p->ts.fs = c->txt.scale;
    }
    int cap = c->txt.w;
    p->lines = c->txt.lines;
    p->align = c->txt.centre == 1 ? 1 : c->txt.centre == 4 ? 2 : 0;
    p->tone = c->txt.tone;
    p->role = c->txt.role >= 0 ? c->txt.role : MOY_UI_FONT_UI;
    p->sunk = c->txt.centre == 3 ? (c->cls ? 10 : 8) * c->fs : 0;
    int pad = c->txt.centre == 2
                  ? (mua_kmetric(MOY_UI_K_GROUP, MOY_UI_M_GROUP_INSET)
                     + mua_kmetric(MOY_UI_K_GROUP, MOY_UI_M_GROUP_PAD)) * c->fs
                  : mua_kmetric(MOY_UI_K_ROW, MOY_UI_M_ROW_PAD) * c->fs;
    c->txt.lines = c->txt.centre = c->txt.tone = c->txt.scale = 0;
    c->txt.w = 0;
    c->txt.role = -1;
    p->card = !c->has_at && c->grp_open;
    moy_ui_box_t m = c->has_at ? c->at : c->page;
    if (p->card) {
        // a stacked row of an open group: on its card, a value row's pad in
        moy_ui_box_t r = stack_row(c);
        pad = mua_kmetric(MOY_UI_K_GROUP, MOY_UI_M_GROUP_PAD) * c->fs;
        m.x = (int16_t)(r.x + pad);
        m.w = (int16_t)(r.w - 2 * pad);
    } else if (!c->has_at) {
        m.x = (int16_t)(m.x + pad);
        m.w = (int16_t)(m.w - 2 * pad);
    }
    p->well = m;
    if (p->sunk) {
        // the inset across the row, its text `sunk` pixels inside it
        m.x = (int16_t)(m.x + p->sunk);
        m.w = (int16_t)(m.w - 2 * p->sunk);
    }
    if (cap > 0 && m.w > cap) {
        m.w = (int16_t)cap;
    }
    p->m = m;
    return 1;
}

// The ground a planned label's text lies on.
static int txt_ground(const moy_ui_ctx_t *c, const txt_plan_t *p) {
    return mua_ground_of(c) | (p->card ? MOY_UI_ON_CARD : 0);
}

// A wrapped label in an open group is a note: words about the row over it, or
// a paragraph of its own. It has no rule above it, its last line stands clear
// of what follows, and the group's first note clear of the card's top.
static int is_note(const txt_plan_t *p) {
    return p->card && !p->sunk && p->lines > 1;
}

static int note_top(const moy_ui_ctx_t *c) {
    return c->grp_n ? 0 : (c->cls ? 6 : 4) * c->fs;
}

// The height of a planned label's text, `h` its block's: a sunk well's, a
// one-line label's stacked row's at least, a note's with the room around it.
static int txt_row_h(const moy_ui_ctx_t *c, const txt_plan_t *p, int h) {
    if (p->sunk) {
        return h + 2 * p->sunk - (c->cls ? 0 : 2 * c->fs);
    }
    if (is_note(p)) {
        return h + note_top(c) + (c->cls ? 6 : 4) * c->fs;
    }
    return p->lines <= 1 && !c->has_at && h < mua_row_h(c) ? mua_row_h(c) : h;
}

static moy_ui_said_fn said;

// `v` in decimal into b at n: the length after it.
static size_t said_int(char *b, size_t n, int32_t v) {
    char d[12];
    int k = 0;
    uint32_t u = v < 0 ? 0u - (uint32_t)v : (uint32_t)v;
    if (v < 0) {
        b[n++] = '-';
    }
    do {
        d[k++] = (char)('0' + u % 10);
        u /= 10;
    } while (u);
    while (k) {
        b[n++] = d[--k];
    }
    return n;
}

void moy_ui_api_said(moy_ui_said_fn fn) {
    said = fn;
}

void moy_ui_api_label(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_span_t text,
                      const moy_ui_over_t *o) {
    if (said) {
        said(MOY_UI_SAID_LABEL, text.p, text.n, NULL, 0, c->txt.role);
    }
    o = mua_over(o);
    int stacked;
    txt_plan_t p;
    if (txt_take(c, s, &p)) {
        // the Python face's text options: lines wrapped, aligned, a tone, a role
        int gnd = txt_ground(c, &p);
        moy_ui_box_t m = p.m, well = p.well;
        int h = moy_ui_text_block(&p.ts, m, text, p.role, p.tone, p.lines, p.align, c->icon_slot,
                                  c->icon_glyph, c->fs, gnd, 0);
        int rh = txt_row_h(c, &p, h), note = is_note(&p), top = note ? note_top(c) : 0;
        moy_ui_box_t rb = mua_place(c, rh, &stacked);
        c->grp_note = (uint8_t)note;
        clip_t k;
        mua_band_mark(c, rb, stacked, 0);
        if (p.sunk) {
            well.y = rb.y;
            well.h = (int16_t)rh;
            EACH_ROW(c, k, s, p.card ? rb : well, stacked, c->page) {
                mua_band(c, s, rb, stacked);
                moy_ui_well(s, well, 0, moy_ui_token(s->look, MOY_UI_T_SUNK), c->fs,
                            mua_ground_of(c));
                m.y = (int16_t)(rb.y + p.sunk - (c->cls ? 0 : c->fs));
                m.h = (int16_t)h;
                moy_ui_text_block(&p.ts, m, text, p.role, p.tone, p.lines, p.align, c->row_slot,
                                  c->row_glyph, c->fs, gnd, 1);
                mua_clip_out(&k);
            }
            return;
        }
        // a one-line label centred down its row: a stacked one's (`rh`), or
        // the box it is placed at (a placed row's cell, between its controls)
        moy_ui_box_t b = rb;
        b.x = m.x;
        b.w = m.w;
        int row = !stacked && p.lines <= 1 ? rb.h : rh;
        if (row > h) {
            b.y = (int16_t)(b.y + (note ? top : (row - h) / 2));
            b.h = (int16_t)h;
        }
        EACH_ROW(c, k, s, p.card ? rb : b, stacked, c->page) {
            if (note && !c->grp_first) {
                moy_ui_group_band(s, mua_card_of(c), rb, 2, c->fs, mua_card_flags(c));
            } else {
                mua_band(c, s, rb, stacked);
            }
            moy_ui_text_block(&p.ts, b, text, p.role, p.tone, p.lines, p.align, c->row_slot,
                              c->row_glyph, c->fs, gnd, 1);
            mua_clip_out(&k);
        }
        return;
    }
    moy_ui_box_t b = mua_place(c, mua_row_h(c), &stacked);
    clip_t k;
    if ((stacked && c->grp_open) || o->ink == MOY_UI_O_NONE) {
        mua_band_mark(c, b, stacked, 0);
    }
    EACH_ROW(c, k, s, b, stacked, c->page) {
        // a group's row, or a label on the page's ground: the parts' ink
        if ((stacked && c->grp_open) || o->ink == MOY_UI_O_NONE) {
            mua_band(c, s, b, stacked);
            moy_ui_vrow_t r;
            mua_vrow_init(c, &r, text);
            moy_ui_vrow(s, b, MOY_UI_V_LABEL, 0, &r);
            continue;
        }
        int16_t pc[3];
        moy_ui_colors(s->look, MOY_UI_K_PANEL, MOY_UI_REST, pc);
        int16_t ink = colour(s->look, o->ink);
        int pad = mua_kmetric(MOY_UI_K_ROW, MOY_UI_M_ROW_PAD) * c->fs;
        moy_ui_box_t t = {(int16_t)(b.x + pad), b.y, (int16_t)(b.w - 2 * pad), b.h};
        int li = ink == MOY_UI_FROM_STYLE ? pc[1] : ink;
        if (c->row_slot >= 0 || c->row_glyph >= 0) {
            int side = 16 * c->fs;
            moy_ui_box_t ib = {t.x, (int16_t)(b.y + moy_ui_fdiv(b.h - side, 2)), (int16_t)side,
                               (int16_t)side};
            if (moy_ui_icon_in(s, c->row_slot, c->row_glyph, ib, li, c->fs)) {
                t.x = (int16_t)(t.x + side + 4 * c->fs);
                t.w = (int16_t)(t.w - side - 4 * c->fs);
            }
        }
        moy_ui_label(s, t, text, li, MOY_TEXT_LEFT);
    }
}

size_t moy_ui_api_label_fit(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_span_t text,
                            const moy_ui_over_t *o) {
    o = mua_over(o);
    int icon = c->icon_slot >= 0 || c->icon_glyph >= 0;
    moy_ui_txt_t keep = c->txt;
    txt_plan_t p;
    if (txt_take(c, s, &p)) {
        // the planned text's room (moy_ui_text_block's, its icon beside it)
        c->txt = keep;
        int w = p.m.w - (icon ? (16 + (c->cls ? 6 : 4)) * c->fs : 0);
        return moy_ui_role_fit(&p.ts, p.role, text, w);
    }
    moy_ui_box_t b = c->has_at ? c->at : stack_row(c);
    if ((!c->has_at && c->grp_open) || o->ink == MOY_UI_O_NONE) {
        moy_ui_vrow_t r;
        mua_vrow_init(c, &r, text);
        r.icon_slot = c->icon_slot;     // the label's icon, the row's once it is placed
        r.icon_glyph = c->icon_glyph;
        return moy_ui_role_fit(s, MOY_UI_FONT_UI, text, moy_ui_vrow_label_w(s, b, &r));
    }
    int pad = mua_kmetric(MOY_UI_K_ROW, MOY_UI_M_ROW_PAD) * c->fs;
    int w = b.w - 2 * pad - (icon ? (16 + 4) * c->fs : 0);
    return moy_ui_role_fit(s, MOY_UI_FONT_UI, text, w);
}

// A button's natural width: its label and a pad each side, a minimum (a
// dialog's, a popover's, a `fit` button's).
static int button_w(const moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_span_t label) {
    int bpad = (c->cls ? 16 : 12) * c->fs, minw = (c->cls ? 72 : 56) * c->fs;
    int bw = moy_ui_role_w(s, MOY_UI_FONT_UI, label) + 2 * bpad;
    return bw > minw ? bw : minw;
}

// A focus ring's reach past a button's edge.
static int ring_reach(const moy_ui_ctx_t *c) {
    return moy_ui_mark_reach(MOY_UI_ITEM_CELL) * c->fs;
}

// The stop `b` just made shows a picture of its caller's for its icon: its gen noted (it draws
// again where that moved), and where on it the picture may draw. Answers the box it gets.
static moy_ui_box_t *icon_pic(moy_ui_ctx_t *c, moy_ui_box_t b, int stacked, int stop, const moy_ui_over_t *o) {
    c->pic_b = (moy_ui_box_t){0, 0, 0, 0};
    if (!c->row_pic) {
        return NULL;
    }
    rc_t q = mua_rc_of(b);
    if (stop && mua_pic_note(c, o, 1) && (!stacked || mua_rc_cut(&q, mua_rc_of(c->page)))) {
        mua_pic_redraw(c, mua_box_of(q));
    }
    c->pic_clip = mua_pic_clip(c, b);
    c->pic_tbl = 0;
    return &c->pic_b;
}

int moy_ui_api_button(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_span_t label, int kind,
                      const moy_ui_over_t *o) {
    if (said) {
        said(MOY_UI_SAID_BUTTON, label.p, label.n, NULL, 0, -1);
    }
    o = mua_over(o);
    int bar = kind == MOY_UI_BUTTON_BAR;
    if (kind < 0 || kind >= 5) {
        kind = 0;
    }
    const char *kn = moy_ui_button_kinds[kind][0];
    int kid = moy_ui_button_kind(kn, strlen(kn));
    int stacked;
    moy_ui_box_t b, rb = {0, 0, 0, 0};       // rb: the row it stands in, where not b
    // a note over it; in a quiet look, whose rows have no plate, a row as well
    if (!c->has_at && c->grp_open && c->grp_n
        && (c->grp_note || (moy_ui_depth()->quiet && !in_popover(c)))) {
        moy_ui_api_gap(c, s, (c->cls ? 8 : 6) * c->fs);
    }
    if (!c->has_at && c->n_nest > 0 && c->nest[c->n_nest - 1].kind == 3) {
        // in a popover's body the buttons that follow one another are one
        // row, right-aligned inside the card's padding as a dialog's, a
        // focus ring's reach and 4 pixels between them, laid out by the
        // row's width the last frame drew
        int fs = c->fs, reach = ring_reach(c);
        int gap = (reach / fs + 4 > 8 ? reach / fs + 4 : 8) * fs;
        int bw = button_w(c, s, label);
        int lp = mua_kmetric(c->cls ? MOY_UI_K_GROUP : MOY_UI_K_ROW,
                             c->cls ? MOY_UI_M_GROUP_PAD : MOY_UI_M_ROW_PAD) * fs;
        int right = c->page.x + c->page.w - lp;
        // a row the last frame laid out wider than the card stacks instead,
        // each button a row of the card's width
        int as_row = c->brow_was <= c->page.w - 2 * lp;
        if (!c->brow) {
            c->brow_x = 0;
            if (as_row) {
                b = mua_place(c, mua_ctl_h(c) + reach, &stacked);
                c->brow_y = (int16_t)(b.y - c->page.y + c->scroll + reach);
            }
        }
        if (as_row) {
            b = (moy_ui_box_t){(int16_t)(right - c->brow_was + c->brow_x),
                               (int16_t)(c->page.y + c->brow_y - c->scroll), (int16_t)bw,
                               (int16_t)mua_ctl_h(c)};
            stacked = 1;
        } else {
            b = mua_place(c, mua_ctl_h(c), &stacked);
        }
        c->brow = 1;                    // placing a row ends a row: this one goes on
        c->brow_x = (int16_t)(c->brow_x + bw + gap);
        c->brow_w = (int16_t)(c->brow_x - gap);
    } else if (!c->has_at && (o->flags2 & MOY_UI_O2_FIT)) {
        // `fit`: its natural width at the row's start, its focus ring's
        // reach inside the row on every side but the foot
        int reach = ring_reach(c), bw = button_w(c, s, label);
        rb = mua_place(c, mua_ctl_h(c) + reach, &stacked);
        b = rb;
        b.x = (int16_t)(b.x + reach);
        b.y = (int16_t)(b.y + reach);
        b.h = (int16_t)mua_ctl_h(c);
        b.w = (int16_t)(bw < rb.w - 2 * reach ? bw : rb.w - 2 * reach);
    } else {
        rb = mua_place(c, mua_ctl_h(c), &stacked);
        b = rb;
        if (stacked) {
            // a row of the stack: its focus ring's reach inside the page's edges
            int reach = ring_reach(c), left = c->page.x + reach, right = c->page.x + c->page.w - reach;
            int x0 = b.x > left ? b.x : left, x1 = b.x + b.w < right ? b.x + b.w : right;
            b.x = (int16_t)x0;
            b.w = (int16_t)(x1 > x0 ? x1 - x0 : 0);
        }
    }
    if (rb.w == 0) {
        rb = b;
    }
    int disabled = o->disabled == 1;
    int st = disabled ? 0 : mua_stop(c, mua_id_of(c, o, label), b, 0, mua_name_of(o, label));
    moy_ui_box_t *pic = icon_pic(c, b, stacked, !disabled && st >= 0, o);
    if (st < 0) {
        st = 0;
    }
    if (disabled) {
        // greyed, no stop: where a resting mouse is over it, its tooltip
        // (moy_ui_api_tip) hangs from its box
        c->grey_at = mua_grey_hover(c, b) ? b : (moy_ui_box_t){0, 0, 0, 0};
        c->grey_id = mua_id_of(c, o, label);
        mua_grey_note(c, b);
    }
    clip_t k;
    mua_band_mark(c, rb, stacked, 0);   // no row's mark: a button marks itself (its ring, its plate)
    moy_ui_box_t view = c->page;
    if (c->brow && !c->pop.cut) {
        view.h = (int16_t)(view.h + ring_reach(c));     // a popover's last row: its ring in the card's band
    }
    EACH_ROW(c, k, s, rb, stacked, view) {
        mua_band(c, s, rb, stacked);
        moy_ui_button_t bt;
        bt.label = label;
        bt.glyph = -1;
        bt.fs = c->fs;
        colours(s, o, bt.colors);
        bt.app = (int16_t)(c->app - 1);
        bt.icon = -1;
        bt.trail = (int16_t)((o->flags2 & MOY_UI_O2_TRAIL) != 0);
        int fl = mua_mark_flags(st, o) | (disabled ? MOY_UI_F_DISABLED : 0);
        bt.pic = bar ? NULL : pic;
        if (c->row_slot >= 0 || c->row_glyph >= 0 || bt.pic != NULL) {
            fl |= MOY_UI_F_ICON;
            bt.icon = c->row_slot;
            bt.glyph = c->row_glyph;
        }
        if (bar) {
            // in a bar: its icon alone 16 units at the scale, as a labelled item's (Moy's tile, the
            // system button's, the largest its box holds)
            moy_ui_box_t ib = b;
            int side = 16 * c->fs;
            if (o->small && !label.n && (fl & MOY_UI_F_ICON) && bt.icon != MOY_UI_ICON_MOY && b.h >= 2 * side) {
                ib.y = (int16_t)(b.y + (b.h - side) / 2);
                ib.h = (int16_t)side;
            }
            moy_ui_bar_item(s, ib, fl, &bt);
        } else {
            moy_ui_button(s, b, kid, fl, mua_interact(st), &bt, MOY_UI_PHASE_ALL);
            if (stacked && c->grp_open) {
                // where it is the group's last row, it is drawn again over
                // its card's rounded foot as the group closes
                c->foot.b = b;
                c->foot.kind = (int16_t)kid;
                c->foot.flags = (int16_t)fl;
                c->foot.interact = (int8_t)mua_interact(st);
                c->foot.bt = bt;
                c->foot.on = 1;
            }
            if (stacked && c->grp_open && (fl & MOY_UI_F_FOCUS)) {
                // the group's next row stands flush under it and is drawn after it: its
                // ring's foot is drawn again over that row as the group closes
                c->ring.b = b;
                c->ring.kind = (int16_t)kid;
                c->ring.flags = (int16_t)fl;
                c->ring.interact = (int8_t)mua_interact(st);
                c->ring.bt = bt;
                c->ring.due = 1;
            }
        }
        mua_clip_out(&k);
    }
    return (st & MOY_UI_ST_ACTIVATED) != 0;
}

int moy_ui_api_toggle(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_span_t label, int on,
                      const moy_ui_over_t *o) {
    o = mua_over(o);
    int stacked;
    moy_ui_box_t b = mua_place(c, mua_vrow_h(c), &stacked);
    int st = mua_vrow_stop(c, mua_id_of(c, o, label), b, 0, o, label);
    moy_ui_box_t *pic = icon_pic(c, b, stacked, o->disabled != 1, o);
    on = on ? 1 : 0;
    if (st & MOY_UI_ST_ACTIVATED) {
        on = !on;
    }
    moy_ui_vrow_t r;
    mua_vrow_init(c, &r, label);
    r.cur = (int16_t)on;
    r.pic = pic;
    mua_vrow_draw(c, s, b, stacked, MOY_UI_V_TOGGLE, st, o, &r);
    return on;
}

int32_t moy_ui_api_slider(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_span_t label,
                          int32_t v, int32_t lo, int32_t hi, const moy_ui_over_t *o) {
    o = mua_over(o);
    if (said) {
        char b[40];
        size_t n = said_int(b, 0, lo);
        b[n++] = ' ';
        n = said_int(b, n, hi);
        b[n++] = ' ';
        b[n++] = o->steps == 1 ? '1' : '0';
        said(MOY_UI_SAID_SLIDER, label.p, label.n, (const uint8_t *)b, n, -1);
    }
    if (hi < lo) {
        int32_t t = lo;
        lo = hi;
        hi = t;
    }
    int stacked;
    moy_ui_box_t b = mua_place(c, o->steps == 3 ? moy_ui_api_seek_row(c) * c->fs : mua_vrow_h(c), &stacked);
    uint32_t id = mua_id_of(c, o, label);
    int st = mua_vrow_stop(c, id, b, STOP_KEEP_LR, o, label);
    if ((st & MOY_UI_ST_FOCUS) && c->step_x) {
        v += c->step_x;
    }
    moy_ui_vrow_t r;
    mua_vrow_init(c, &r, label);
    r.lo = lo;
    r.hi = hi;
    r.steps = o->steps >= 1 && o->steps <= 3 ? o->steps : 0;
    int p = c->in[MOY_UI_IN_PTR];
    if (o->disabled != 1 && c->press == id && c->gesture == 3 && (p & MOY_UI_P_LIVE)
        && (p & MOY_UI_P_HELD) && b.w > 0) {
        v = moy_ui_vrow_at(s, b, MOY_UI_V_SLIDER, &r, c->in[MOY_UI_IN_X]);
    } else if ((st & MOY_UI_ST_ACTIVATED) && c->tap_x != INT16_MIN && b.w > 0) {
        v = moy_ui_vrow_at(s, b, MOY_UI_V_SLIDER, &r, c->tap_x);
    }
    if (v < lo) {
        v = lo;
    }
    if (v > hi) {
        v = hi;
    }
    r.v = v;
    mua_vrow_draw(c, s, b, stacked, MOY_UI_V_SLIDER, st, o, &r);
    return v;
}

int moy_ui_api_stepper(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_span_t value, int can,
                       int tone, const moy_ui_over_t *o, int32_t box[4]) {
    o = mua_over(o);
    int stacked, at = c->has_at;
    moy_ui_box_t rb = mua_place(c, mua_ctl_h(c), &stacked), b = rb;
    int w = moy_ui_stepper_w(value, b.h, c->fs);
    if (!at && w < b.w) {
        b.x = (int16_t)(b.x + (b.w - w) / 2);
        b.w = (int16_t)w;
    }
    box[0] = b.x, box[1] = b.y, box[2] = b.w, box[3] = b.h;
    if (o->disabled == 1) {
        can = 0;
    }
    int st = can ? mua_stop(c, mua_id_of(c, o, value), b, STOP_KEEP_LR, mua_name_of(o, value)) : 0;
    if (st < 0) {
        st = 0;
    }
    int step = 0;
    if ((st & MOY_UI_ST_FOCUS) && c->step_x) {
        step = c->step_x > 0 ? 1 : -1;
    } else if (st & MOY_UI_ST_ACTIVATED) {
        step = c->tap_x != INT16_MIN && c->tap_x < b.x + b.w / 2 ? -1 : 1;
    }
    if (!(can & (step < 0 ? 1 : 2))) {
        step = 0;
    }
    int ink = moy_ui_token(s->look, tone == MOY_UI_TONE_DIM ? MOY_UI_T_INK_DIM : MOY_UI_T_INK);
    clip_t k;
    mua_band_mark(c, rb, stacked, mua_mark_flags(st, o));
    EACH_ROW(c, k, s, rb, stacked, c->page) {
        mua_band(c, s, rb, stacked);
        moy_ui_stepper(s, b, value, mua_mark_flags(st, o), can, ink, c->fs);
        mua_clip_out(&k);
    }
    return step;
}

void moy_ui_api_group_card(moy_ui_ctx_t *c, const moy_ui_sink_t *s) {
    mua_grid_end(c, s);
    mua_group_close(c, s);
    c->has_at = 0;
    c->grp_open = 1;
    c->ring.due = 0;
    c->grp_n = 0;
    // a card under the page's rows keeps the group gap above it, as it keeps it
    // below; on the desk a card is a ring round its rows: its top's room above them
    int above = c->y != c->grp_end ? mua_kmetric(MOY_UI_K_GROUP, MOY_UI_M_GROUP_GAP) : 0;
    // in a quiet look's popover its rows stand on the popover's own card
    c->grp_card = (uint8_t)(c->cls != 0 && !(moy_ui_depth()->quiet && in_popover(c)));
    c->y = (int16_t)(c->y + (above + c->grp_card) * c->fs);
    c->grp_top = c->y;
}

void moy_ui_api_group_rules(moy_ui_ctx_t *c, const moy_ui_sink_t *s) {
    mua_grid_end(c, s);
    mua_group_close(c, s);
    c->has_at = 0;
    c->grp_open = 1;
    c->ring.due = 0;
    c->grp_n = 0;
    c->grp_top = c->y;
}

int moy_ui_api_group_row(moy_ui_ctx_t *c, const moy_ui_sink_t *s, int h) {
    if (!c->grp_open) {
        return 0;
    }
    c->has_at = 0;                  // (a measure's rect: the row is the page's next)
    int stacked;
    clip_t k;
    moy_ui_box_t b = mua_place(c, h, &stacked);
    EACH_ROW(c, k, s, b, stacked, c->page) {
        mua_band(c, s, b, stacked);
        mua_clip_out(&k);
    }
    return 1;
}

void moy_ui_api_gap(moy_ui_ctx_t *c, const moy_ui_sink_t *s, int h) {
    if (c->has_at) {
        return;
    }
    if (c->grp_open && c->grp_n) {
        moy_ui_box_t b = stack_row(c);
        b.h = (int16_t)h;
        clip_t k;
        EACH_ROW(c, k, s, b, 1, c->page) {
            moy_ui_group_band(s, mua_card_of(c), b, 2, c->fs, mua_card_flags(c));
            mua_clip_out(&k);
        }
    }
    moy_ui_api_space(c, h - stack_gap(c));
}

// A group caption drawn at b on the open page: recorded for the reveal,
// which keeps a caption whole as it scrolls a row in. The captions a frame
// records are bounded by its views, never by how many groups a page holds:
// below the view only the two nearest are, and where the record is full the
// earliest that lies above its page's view gives way.
static void cap_note(moy_ui_ctx_t *c, moy_ui_box_t b) {
    int pg = c->page_stop;
    if (pg == NO_PAGE) {
        return;
    }
    moy_ui_box_t v = pg < c->n_cur ? c->cur[pg].b : b;
    if (b.y >= v.y + v.h) {
        int below = 0;
        for (int i = 0; i < c->n_cap_cur; i++) {
            below += c->cap_cur[i].page == pg && c->cap_cur[i].y >= v.y + v.h;
        }
        if (below >= 2) {
            return;
        }
    }
    for (int i = 0; c->n_cap_cur == MOY_UI_API_CAPS && i < c->n_cap_cur; i++) {
        if (c->cap_cur[i].page == pg && c->cap_cur[i].y + c->cap_cur[i].h <= v.y) {
            memmove(&c->cap_cur[i], &c->cap_cur[i + 1], (size_t)(c->n_cap_cur - i - 1) * sizeof(moy_ui_cap_t));
            c->n_cap_cur--;
        }
    }
    if (c->n_cap_cur < MOY_UI_API_CAPS) {
        c->cap_cur[c->n_cap_cur++] = (moy_ui_cap_t){b.y, b.h, (uint8_t)pg};
    }
}

void moy_ui_api_group(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_span_t caption,
                      const moy_ui_over_t *o) {
    if (said && caption.n) {
        said(MOY_UI_SAID_GROUP, caption.p, caption.n, NULL, 0, -1);
    }
    if (caption.n == 0 && o != NULL && o->card == 1) {
        moy_ui_api_group_card(c, s);
        return;
    }
    mua_grid_end(c, s);
    mua_group_close(c, s);
    c->has_at = 0;
    if (caption.n == 0) {
        return;
    }
    int h = mua_kmetric(MOY_UI_K_GROUP, c->cls ? MOY_UI_M_GROUP_CAPTION_DESK : MOY_UI_M_GROUP_CAPTION)
            * c->fs;
    moy_ui_box_t b = {c->page.x, (int16_t)(c->page.y + c->y - c->scroll), c->page.w, (int16_t)h};
    peek_note(c, c->y, h);
    c->y = (int16_t)(c->y + h);
    moy_ui_keep_t *k = mua_page_keep(c);
    if (k != NULL) {
        k->rows = c->y;
    }
    cap_note(c, b);
    clip_t cl;
    moy_ui_box_t cb = b;
    if (!c->cls) {
        int in = mua_kmetric(MOY_UI_K_GROUP, MOY_UI_M_GROUP_INSET) * c->fs;
        cb.x = (int16_t)(cb.x + in);
        cb.w = (int16_t)(cb.w - 2 * in);
    }
    EACH_ROW(c, cl, s, b, 1, c->page) {
        moy_ui_caption(s, cb, caption, c->fs, c->cls);
        mua_clip_out(&cl);
    }
    c->grp_open = 1;
    c->ring.due = 0;
    c->grp_n = 0;
    c->grp_top = c->y;
}

// The menu button on the link row whose box is b and whose stop's state is st, where the
// row is focused and moy_ui_api_twin asked for it: its box this frame's. 1 where it is.
static int twin_put(moy_ui_ctx_t *c, moy_ui_box_t b, int st) {
    int on = c->twin_next && (st & MOY_UI_ST_FOCUS);
    c->twin_next = 0;
    if (on) {
        moy_ui_twin_box(b, c->fs, 0, &c->twin_cur);
    }
    return on;
}

void moy_ui_api_twin(moy_ui_ctx_t *c) {
    c->twin_next = 1;
}

int moy_ui_swipe(int dx, int dy, int fs) {
    dx = dx < 0 ? -dx : dx;
    return dx >= 40 * fs && dx >= 2 * (dy < 0 ? -dy : dy);
}

void moy_ui_api_swipes(moy_ui_ctx_t *c, int on) {
    c->swipes = (uint8_t)(on & 3);
}

int moy_ui_api_swiped(moy_ui_ctx_t *c) {
    int s = c->swiped;
    c->swiped = 0;
    return s == 1 ? -1 : s == 2 ? 1 : 0;
}

int moy_ui_api_twin_taken(moy_ui_ctx_t *c) {
    int t = c->twin_hit;
    c->twin_hit = 0;
    return t;
}

int moy_ui_api_value(moy_ui_ctx_t *c, const moy_ui_sink_t *s, int kind, moy_ui_span_t label,
                     moy_ui_span_t value, const moy_ui_over_t *o) {
    if (said) {
        said(kind == MOY_UI_V_LINK ? MOY_UI_SAID_LINK : MOY_UI_SAID_INFO, label.p, label.n, value.p,
             value.n, -1);
    }
    o = mua_over(o);
    if (kind != MOY_UI_V_LINK) {
        kind = MOY_UI_V_INFO;
    }
    int stacked;
    moy_ui_box_t b = mua_place(c, mua_vrow_h(c), &stacked);
    int st = kind == MOY_UI_V_LINK ? mua_vrow_stop(c, mua_id_of(c, o, label), b, 0, o, label) : 0;
    moy_ui_vrow_t r;
    mua_vrow_init(c, &r, label);
    r.twin = (int16_t)twin_put(c, b, st);
    r.value = value;
    r.signal = o->signal;
    r.tag = o->tag;
    r.check = (int16_t)(o->check == 1 && kind == MOY_UI_V_LINK ? 1 + (o->current == 1) : 0);
    uint8_t chip[4];
    if (kind == MOY_UI_V_LINK && o->fill >= 0 && o->fill < MOY_UI_O_ROLE) {
        // a raw fill: the colour the link names, a chip before its value
        chip[0] = (uint8_t)o->fill, chip[1] = (uint8_t)(o->fill >> 8);
        chip[2] = (uint8_t)(o->fill >> 16), chip[3] = 0;
        r.colours = chip;
        r.n = 1;
    }
    mua_vrow_draw(c, s, b, stacked, kind, st, o, &r);
    return (st & MOY_UI_ST_ACTIVATED) != 0;
}

// The `i`th of a choice's NUL-separated options, empty where it has none.
static moy_ui_span_t mua_opt(const uint8_t *opts, size_t len, int32_t i) {
    moy_ui_span_t v = {opts, 0};
    for (size_t at = 0; i >= 0 && at <= len; i--) {
        size_t e = at;
        while (e < len && opts[e] != 0) {
            e++;
        }
        if (i == 0) {
            v.p = opts + at;
            v.n = (uint16_t)(e - at);
        }
        at = e + 1;
    }
    return v;
}

int32_t moy_ui_api_choice(moy_ui_ctx_t *c, const moy_ui_sink_t *s, int kind, moy_ui_span_t label,
                          const uint8_t *opts, size_t len, int32_t cur, const moy_ui_over_t *o) {
    o = mua_over(o);
    if (kind != MOY_UI_V_SEG && kind != MOY_UI_V_SWATCH && kind != MOY_UI_V_TABS) {
        kind = MOY_UI_V_CYCLE;
    }
    int n = 0;
    if (kind == MOY_UI_V_SWATCH) {
        n = (int)(len / 4);
    } else {
        for (size_t i = 0; i < len; i++) {
            n += opts[i] == 0;
        }
        if (len && opts[len - 1] != 0) {
            n++;
        }
    }
    if (n > 255) {
        n = 255;
    }
    int stacked;
    moy_ui_box_t b = mua_place(c, mua_vrow_h(c), &stacked);
    int st = mua_vrow_stop(c, mua_id_of(c, o, label), b, STOP_KEEP_LR, o, label);
    moy_ui_vrow_t r;
    mua_vrow_init(c, &r, label);
    r.n = (int16_t)n;
    if (kind == MOY_UI_V_SWATCH) {
        r.colours = opts;
    } else {
        r.value.p = opts;
        r.value.n = (uint16_t)(len > 0xffff ? 0xffff : len);
    }
    if (kind == MOY_UI_V_CYCLE) {
        r.value = mua_opt(opts, len, cur);
    }
    if (kind == MOY_UI_V_SEG || kind == MOY_UI_V_TABS) {
        r.icons = o->icons;             // each option's icon before its word (o.icons)
    }

    if (n > 0) {
        int step = (st & MOY_UI_ST_FOCUS) ? c->step_x : 0;
        if (kind == MOY_UI_V_TABS && c->tab_step && o->disabled != 1) {
            step = c->tab_step;         // Q or E: the first tab row drawn takes them
            c->tab_step = 0;
            c->keys = 1;
            c->owe = 1;
        }
        if (st & MOY_UI_ST_ACTIVATED) {
            int at = c->tap_x != INT16_MIN ? moy_ui_vrow_at(s, b, kind, &r, c->tap_x) : -1;
            if (c->tap_x == INT16_MIN) {
                step = 1;               // a key: the next
            } else if (kind == MOY_UI_V_CYCLE) {
                step = at == 0 ? -1 : 1;
            } else if (at >= 0) {
                cur = at;
                step = 0;
            }
        }
        if (step) {
            cur = cur < 0 ? (step > 0 ? 0 : n - 1) : cur + step;
            if (kind == MOY_UI_V_CYCLE || (st & MOY_UI_ST_ACTIVATED)) {
                cur = (cur % n + n) % n;
            } else {
                cur = cur < 0 ? 0 : cur >= n ? n - 1 : cur;
            }
        }
        if (cur >= n) {
            cur = n - 1;
        }
    } else {
        cur = -1;
    }
    r.cur = (int16_t)cur;
    if (kind == MOY_UI_V_CYCLE) {
        r.value = mua_opt(opts, len, cur);
    }
    mua_vrow_draw(c, s, b, stacked, kind, st, o, &r);
    c->tabs_r = r;
    c->tabs_b = kind == MOY_UI_V_TABS ? b : (moy_ui_box_t){0, 0, 0, 0};
    return cur;
}

int moy_ui_api_tab_icon(const moy_ui_ctx_t *c, const moy_ui_sink_t *s, int i, int32_t out[4]) {
    if (c->tabs_b.w <= 0 || i < 0 || i >= c->tabs_r.n) {
        return 0;
    }
    moy_ui_box_t ib = moy_ui_vrow_icon(s, c->tabs_b, &c->tabs_r, i);
    out[0] = ib.x, out[1] = ib.y, out[2] = ib.w, out[3] = ib.h;
    return ib.w > 0;
}

int32_t moy_ui_api_pics(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_span_t label, int n,
                        int32_t cur, const moy_ui_over_t *o, int32_t out[5]) {
    o = mua_over(o);
    n = n < 0 ? 0 : n > 255 ? 255 : n;
    moy_ui_vrow_t r;
    mua_vrow_init(c, &r, label);
    r.n = (int16_t)n;
    // a label the tiles would cut: on a line of its own over them
    r.two = (int16_t)(!c->has_at && moy_ui_pics_two(s, stack_row(c), &r));
    int stacked;
    moy_ui_box_t b = mua_place(c, moy_ui_pics_h(mua_ground_of(c), c->fs) + (r.two ? mua_row_h(c) : 0),
                               &stacked);
    int st = 0, moved = 0;
    if (o->disabled != 1) {
        st = mua_stop(c, mua_id_of(c, o, label), b, STOP_KEEP_LR, mua_name_of(o, label));
        if (st >= 0) {
            moved = mua_pic_note(c, o, 1);      // the tiles' pictures are the caller's
        }
        st = st < 0 ? 0 : st;
    }
    if (n > 0) {
        // left and right step it while focused, wrapping; activation takes the next, a tap
        // the tile tapped
        int step = (st & MOY_UI_ST_FOCUS) ? c->step_x : 0;
        if (st & MOY_UI_ST_ACTIVATED) {
            int at = c->tap_x != INT16_MIN ? moy_ui_vrow_at(s, b, MOY_UI_V_PICS, &r, c->tap_x) : -1;
            if (at >= 0) {
                cur = at;
                step = 0;
            } else if (c->tap_x == INT16_MIN) {
                step = 1;
            }
        }
        if (step) {
            cur = cur < 0 ? (step > 0 ? 0 : n - 1) : cur + step;
            cur = (cur % n + n) % n;
        }
        if (cur >= n) {
            cur = n - 1;
        }
    } else {
        cur = -1;
    }
    r.cur = (int16_t)cur;
    if (moved) {
        // a picture whose gen moved on a shift frame: the row draws again, its tiles with it
        rc_t q = mua_rc_of(b);
        if (!stacked || mua_rc_cut(&q, mua_rc_of(c->page))) {
            mua_pic_redraw(c, mua_box_of(q));
        }
    }
    mua_vrow_draw(c, s, b, stacked, MOY_UI_V_PICS, st, o, &r);
    // where the caller's pictures draw (moy_ui_api_card_clip): none where a shift frame's
    // floor misses the row
    int none = mua_outside_floor(c, b);
    c->pic_clip = mua_pic_clip(c, b);
    c->pic_tbl = 0;
    if (out != NULL) {
        out[0] = none ? 0 : b.x, out[1] = none ? 0 : b.y, out[2] = none ? 0 : b.w;
        out[3] = none ? 0 : b.h, out[4] = st;
    }
    return cur;
}

void moy_ui_api_pics_tile(const moy_ui_ctx_t *c, const int32_t row[4], int n, int i,
                          int32_t out[4]) {
    moy_ui_box_t b = {(int16_t)row[0], (int16_t)row[1], (int16_t)row[2], (int16_t)row[3]};
    moy_ui_box_t t = moy_ui_pics_tile(b, mua_ground_of(c), c->fs, n, i);
    out[0] = t.x, out[1] = t.y, out[2] = t.w, out[3] = t.h;
}

// The band a rule takes between a card's rows: the row stack's gap and a
// unit, twice over.
int mua_rule_h(const moy_ui_ctx_t *c) {
    return (2 * metric(MOY_UI_M_ROW_STACK_GAP) + (c->cls ? 9 : 5)) * c->fs;
}

void moy_ui_api_hints(moy_ui_ctx_t *c, const moy_ui_sink_t *s, const uint8_t *items, size_t len,
                      const moy_ui_over_t *o) {
    if (said) {
        said(MOY_UI_SAID_HINTS, items, len, NULL, 0, -1);
    }
    moy_ui_box_t b;
    if (moy_ui_hint_input() == MOY_UI_INPUT_TOUCH) {
        // touch alone shows no keys: no band, and the rows take its height
        c->has_at = 0;
        return;
    }
    if (c->has_at) {
        b = c->at;
        c->has_at = 0;
    } else if (c->n_nest && c->nest[c->n_nest - 1].kind >= 2) {
        // in a dialog's or a popover's body: a band at the row cursor, under a
        // rule that parts it from the rows above
        mua_group_close(c, s);
        int h = mua_kmetric(MOY_UI_K_VALUE_ROW, c->cls ? MOY_UI_M_VALUE_ROW_HINTS_DESK : MOY_UI_M_VALUE_ROW_HINTS)
                * c->fs;
        int stacked;
        moy_ui_box_t r = mua_place(c, mua_rule_h(c), &stacked);
        moy_ui_rule(s, r, c->fs, c->cls);
        b = mua_place(c, h, &stacked);
    } else {
        int h = mua_kmetric(MOY_UI_K_VALUE_ROW, c->cls ? MOY_UI_M_VALUE_ROW_HINTS_DESK : MOY_UI_M_VALUE_ROW_HINTS)
                * c->fs;
        if (h > c->page.h) {
            h = c->page.h;
        }
        b = (moy_ui_box_t){c->page.x, (int16_t)(c->page.y + c->page.h - h), c->page.w,
                           (int16_t)h};
        c->page.h = (int16_t)(c->page.h - h);
        if (c->page_stop != NO_PAGE) {
            c->cur[c->page_stop].b.h = c->page.h;
        }
        moy_ui_keep_t *k = mua_page_keep(c);
        if (k != NULL) {
            k->foot = (int16_t)h;
        }
    }
    if (c->n_nest == 0) {
        c->hint_band = b;
    }
    if (mua_armed(c) && c->fl.stage == 0 && mua_rc_meets(mua_rc_of(b), mua_rc_of(c->sh.r))) {
        // a band that takes rows of R before R opens (a placed page's, back
        // with its focus's hints): the page under it is not the one planned,
        // so R draws whole, and the band's part of it is the floor's from here
        mua_floor_add(c, mua_rc_of(b), 1);
        c->fl.early = 1;
        c->fl.unlike = 1;
    }
    moy_ui_span_t st = o != NULL ? o->hint : (moy_ui_span_t){NULL, 0};
    int lead = moy_ui_hints_status(s, b, st, c->fs, mua_ground_of(c), 0);
    moy_ui_box_t h = {(int16_t)(b.x + lead), b.y, (int16_t)(b.w - lead), b.h};
    clip_t k;
    EACH_PIECE(c, k, s, b) {
        moy_ui_hints_status(s, b, st, c->fs, mua_ground_of(c), 1);
        moy_ui_hints(s, h, items, len, c->fs, mua_ground_of(c));
    }
}

int moy_ui_api_hints_w(moy_ui_ctx_t *c, const moy_ui_sink_t *s, const uint8_t *items,
                       size_t len) {
    int16_t sp[32];
    moy_ui_box_t b = {0, 0, 0x3fff, 0};
    int n = moy_ui_hints_at(s, b, items, len, c->fs, mua_ground_of(c), 0, sp, 16);
    int w = 0;
    for (int k = 0; k < n && k < 16; k++) {
        w = sp[2 * k + 1] > w ? sp[2 * k + 1] : w;
    }
    return w ? w + MOY_UI_HINT_LEAD(c->cls) * c->fs : 0;
}

int moy_ui_api_hint_row(moy_ui_ctx_t *c, const moy_ui_sink_t *s, const uint8_t *items, size_t len,
                        int tail, uint32_t drop, int32_t *out, int cap) {
    moy_ui_box_t b;
    if (c->has_at) {
        b = c->at;
        c->has_at = 0;
    } else {
        int stacked;
        b = mua_place(c, mua_kmetric(MOY_UI_K_VALUE_ROW, c->cls ? MOY_UI_M_VALUE_ROW_HINTS_DESK
                                                                 : MOY_UI_M_VALUE_ROW_HINTS) * c->fs,
                      &stacked);
    }
    // each field's start: a pair is two fields
    enum { PAIRS = 16 };
    uint16_t at[2 * PAIRS + 1];
    int n = 0;
    for (size_t i = 0; i < len && n < 2 * PAIRS; n++) {
        at[n] = (uint16_t)i;
        while (i < len && items[i] != 0) {
            i++;
        }
        i++;
    }
    at[n] = (uint16_t)(len + 1);
    int pairs = n / 2;
    tail = tail < 0 ? 0 : tail > pairs ? pairs : tail;
    int lead = pairs - tail, desk = mua_ground_of(c), lm = MOY_UI_HINT_LEAD(c->cls) * c->fs;
    size_t mid = at[2 * lead];            // the tail's first byte (len + 1 where it has none)
    moy_ui_box_t wide = {b.x, b.y, 0x3fff, b.h};
    int16_t sp[2 * PAIRS];
    // the tail at the row's end: its last pair's end a margin in from the row's
    int dx = 0, tx = b.x + b.w - lm;
    if (tail) {
        int got = moy_ui_hints_at(s, wide, items + mid, len - mid, c->fs, desk, 0, sp, PAIRS);
        if (got > 0) {
            dx = b.x + b.w - lm - sp[2 * (got - 1) + 1];
            tx = sp[0] + dx;
        }
    }
    // the lead's pairs laid in a row: each one's start and width; the `drop` ones go first
    // where they run into the tail, the last first, then the others, the last first
    int16_t lx[PAIRS], lw[PAIRS];
    int got = lead ? moy_ui_hints_at(s, wide, items, mid - 1, c->fs, desk, 0, sp, PAIRS) : 0;
    got = got < lead ? got : lead;
    uint32_t keep = got ? (uint32_t)((1u << got) - 1) : 0;
    while (keep) {
        int x = sp[0], end = x;
        for (int k = 0; k < got; k++) {
            if (keep & (1u << k)) {
                lx[k] = (int16_t)x, lw[k] = (int16_t)(sp[2 * k + 1] - sp[2 * k]);
                end = x + lw[k];
                x += k + 1 < got ? sp[2 * k + 2] - sp[2 * k] : 0;
            }
        }
        if (tail ? end < tx : end <= tx) {
            break;
        }
        uint32_t from = keep & drop ? keep & drop : keep;
        int top = 31;
        while (!(from & (1u << top))) {
            top--;
        }
        keep &= ~(1u << top);
    }
    moy_ui_box_t tb = {(int16_t)(b.x + dx), b.y, (int16_t)(0x3fff - dx), b.h};
    int16_t ts[2 * PAIRS], one[2];
    int nt = 0;
    clip_t k;
    EACH_PIECE(c, k, s, b) {
        for (int i = 0; i < got; i++) {
            if (keep & (1u << i)) {
                moy_ui_box_t pb = {(int16_t)(lx[i] - lm), b.y, 0x3fff, b.h};
                moy_ui_hints_at(s, pb, items + at[2 * i], at[2 * i + 2] - 1 - at[2 * i], c->fs, desk, 1,
                                one, 1);
            }
        }
        nt = tail ? moy_ui_hints_at(s, tb, items + mid, len - mid, c->fs, desk, 1, ts, PAIRS) : 0;
    }
    // where each pair drew: the row's box, then each pair's x0 and x1 (both 0: not drawn)
    if (out != NULL && cap >= 4) {
        out[0] = b.x, out[1] = b.y, out[2] = b.w, out[3] = b.h;
        for (int i = 0; 4 + 2 * i + 1 < cap && i < pairs; i++) {
            int at_l = i < got && (keep & (1u << i)), at_t = i >= lead && i - lead < nt;
            out[4 + 2 * i] = at_l ? lx[i] : at_t ? ts[2 * (i - lead)] : 0;
            out[5 + 2 * i] = at_l ? lx[i] + lw[i] : at_t ? ts[2 * (i - lead) + 1] : 0;
        }
    }
    // a press on a pair: its index, the tail's counted after every lead pair
    int p = c->in[MOY_UI_IN_PTR];
    if ((p & MOY_UI_P_LIVE) && (p & MOY_UI_P_EDGE)) {
        int x = c->in[MOY_UI_IN_X], y = c->in[MOY_UI_IN_Y];
        if (mua_inside(b, x, y)) {
            for (int i = 0; i < got; i++) {
                if ((keep & (1u << i)) && lx[i] <= x && x < lx[i] + lw[i]) {
                    return i;
                }
            }
            for (int i = 0; i < nt; i++) {
                if (ts[2 * i] <= x && x < ts[2 * i + 1]) {
                    return lead + i;
                }
            }
        }
    }
    return -1;
}

// The stop `id` just drew is a list's or a table's: its focused row and row
// 0's top on screen, which a key step on its page reveals at the next begin.
void mua_rows_note(moy_ui_ctx_t *c, uint32_t id, int row, int top) {
    if (c->n_cur > 0 && c->cur[c->n_cur - 1].id == id) {
        c->cur[c->n_cur - 1].row = (int16_t)row;
        c->cur[c->n_cur - 1].top = (int16_t)top;
    }
}

// Field i of NUL-separated `t` (empty past its end).
static moy_ui_span_t list_field(moy_ui_span_t t, int i) {
    if (t.p == NULL) {
        return t;
    }
    size_t at = 0;
    int k = 0;
    for (size_t j = 0; j <= t.n; j++) {
        if (j == t.n || t.p[j] == 0) {
            if (k == i) {
                return (moy_ui_span_t){t.p + at, (uint16_t)(j - at)};
            }
            at = j + 1;
            k++;
        }
    }
    return (moy_ui_span_t){t.p, 0};
}

int32_t moy_ui_api_list(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_span_t label,
                        const uint8_t *items, size_t len, int32_t cur, const moy_ui_over_t *o) {
    o = mua_over(o);
    int count = 0;
    for (size_t i = 0; i < len; i++) {
        count += items[i] == 0;
    }
    if (len && items[len - 1] != 0) {
        count++;
    }
    int two = o->subs.p != NULL;
    int pflags = mua_ground_of(c) | (c->tap ? MOY_UI_TAP : 0);
    int rh = two ? moy_ui_row2_h(c->fs, pflags) : mua_row_h(c);
    if (c->tap && rh < MOY_UI_TAP_ROW) {
        rh = MOY_UI_TAP_ROW;        // a row a finger aims at meets the board's floor
    }
    if (c->large) {
        int least = two ? MOY_UI_LARGE_ROW2 * large_unit(c) : mua_vrow_h(c);
        rh = rh < least ? least : rh;
    }
    int placed = c->has_at;
    if (label.n && !placed) {
        moy_ui_api_label(c, s, label, NULL);
    }
    int stacked;
    moy_ui_box_t b = mua_place(c, (count ? count : 1) * rh, &stacked);
    uint32_t id = mua_id_of(c, o, label);
    int disabled = o->disabled == 1;
    moy_ui_keep_t *kp = disabled ? NULL : mua_keep(c, id, MOY_UI_KEEP_LIST);
    int row = kp != NULL ? kp->row : 0;
    if (kp != NULL && kp->off1 == 0 && kp->row == 0 && cur > 0) {
        row = cur;                  // a list first drawn starts on its current row
    }
    int focused = !disabled && c->focus == id;
    if (focused && c->step_y) {
        row += c->step_y;
    }
    if (row >= count) {
        row = count - 1;
    }
    if (row < 0) {
        row = 0;
    }
    int flags = STOP_KEEP_UD | (row == 0 ? STOP_AT_TOP : 0) | (row >= count - 1 ? STOP_AT_END : 0)
                | (placed ? 0 : STOP_ROWS);
    int st = disabled ? 0 : mua_stop(c, id, b, flags, mua_name_of(o, label));
    if (st < 0) {
        st = 0;
    }
    int offset = 0;
    if (placed && kp != NULL) {
        offset = kp->off1 - 1;      // off1 holds the offset + 1 (0: never drawn)
        if (offset < 0) {
            offset = 0;
        }
    }
    if ((st & MOY_UI_ST_ACTIVATED) && count) {
        if (c->tap_y != INT16_MIN) {
            int r = (c->tap_y - b.y + offset) / (rh > 0 ? rh : 1);
            if (r >= 0 && r < count) {
                row = r;
            }
        }
        cur = row;
    } else if (focused && c->pk && count && mua_inside(b, c->pk_x, c->pk_y)) {
        int r = (c->pk_y - b.y + offset) / (rh > 0 ? rh : 1);
        if (r >= 0 && r < count) {
            row = r;                    // a secondary press's row: current, not activated
        }
    }
    if (placed) {
        if (row * rh < offset) {
            offset = row * rh;
        } else if ((row + 1) * rh > offset + b.h) {
            offset = (row + 1) * rh - b.h;
        }
    }
    if (kp != NULL) {
        kp->row = row;
        kp->off1 = placed ? offset + 1 : 1;
    }
    moy_ui_box_t rb = {b.x, (int16_t)(b.y + row * rh - offset), b.w, (int16_t)rh};
    mua_rows_note(c, id, row, b.y);
    if (c->n_cur > 0 && c->cur[c->n_cur - 1].id == id) {
        mua_rows_pitch(c, c->n_cur - 1, 1, 0, b.y - offset, b.y, rh, count);
    }
    if (focused && c->step_y && !(c->step_rev == id && c->step_row == row)) {
        c->reveal = 1;              // a step begin did not reveal: the next frame does
        c->reveal_box = rb;
        c->owe = 1;
    }
    clip_t k;
    mua_band_mark(c, b, stacked, 0);
    EACH_ROW(c, k, s, b, stacked, c->page) {
        mua_band(c, s, b, stacked);
        clip_t kb;
        int any = mua_clip_in(&kb, s, b);
        int16_t col[3];
        colours(s, o, col);
        int px = c->in[MOY_UI_IN_X], py = c->in[MOY_UI_IN_Y], p = c->in[MOY_UI_IN_PTR];
        size_t at = 0;
        for (int i = 0; any && i < count && at <= len; i++) {
            size_t e = at;
            while (e < len && items[e] != 0) {
                e++;
            }
            int ry = b.y + i * rh - offset;
            if (ry + rh > b.y && ry < b.y + b.h) {
                moy_ui_span_t t = {items + at, (uint16_t)(e - at)};
                moy_ui_row_t r;
                row_init(&r, t, c->fs, col);
                moy_ui_box_t ib = {b.x, (int16_t)ry, b.w, (int16_t)rh};
                int rpad = mua_kmetric(MOY_UI_K_ROW, MOY_UI_M_ROW_PAD) * c->fs;
                int cs = (c->cls ? 14 : 12) * c->fs;
                if (two) {
                    r.label.n = 0;
                    if (i > 0 && stacked && c->grp_open) {
                        // a group's two-line rows are its rows: a rule heads each
                        moy_ui_group_band(s, mua_card_of(c), ib, 0, c->fs, mua_card_flags(c));
                    }
                } else if (o->values.p != NULL) {
                    r.value = list_field(o->values, i);
                    r.value_ink = (int16_t)moy_ui_token(s->look, MOY_UI_T_INK_DIM);
                }
                if (o->check == 1) {
                    r.pad_right = (int16_t)(rpad + cs + 6 * c->fs);   // the check's column
                }
                int f = MOY_UI_F_EDGE | (i == cur ? MOY_UI_F_ON : 0)
                        | (disabled ? MOY_UI_F_DISABLED : 0);
                if ((st & MOY_UI_ST_FOCUS) && o->mark != 0 && i == row) {
                    f |= MOY_UI_F_FOCUS;
                }
                int ia = -1;
                if ((p & MOY_UI_P_LIVE) && mua_inside(ib, px, py)) {
                    ia = (st & MOY_UI_ST_PRESSED) ? MOY_UI_PRESSED
                         : (st & MOY_UI_ST_HOVER) ? MOY_UI_HOVER : -1;
                }
                moy_ui_row(s, ib, MOY_UI_K_ROW_LIST, f, ia, &r, MOY_UI_PHASE_ALL);
                if (two) {
                    moy_ui_row2_t r2;
                    r2.title = t;
                    r2.lead = list_field(o->icons, i);
                    r2.person = (int16_t)(r2.lead.n > 0 && r2.lead.p[0] == '@');
                    if (r2.person) {
                        r2.lead.p++;
                        r2.lead.n--;
                    }
                    r2.tag = list_field(o->tags, i);
                    r2.mark = list_field(o->marks, i);
                    r2.value = list_field(o->values, i);
                    r2.sub = list_field(o->subs, i);
                    r2.count = list_field(o->counts, i);
                    r2.pad = (int16_t)rpad;
                    moy_ui_row2(s, ib, &r2, c->fs, pflags);
                }
                if (o->check == 1 && i == cur) {
                    moy_ui_box_t cb = {(int16_t)(ib.x + ib.w - rpad - cs),
                                       (int16_t)(ry + moy_ui_fdiv(rh - cs, 2)), (int16_t)cs,
                                       (int16_t)cs};
                    moy_ui_icon_in(s, moy_ui_icon_slot((const uint8_t *)"check", 5),
                                   moy_ui_icon_glyph((const uint8_t *)"check", 5), cb,
                                   moy_ui_token(s->look, MOY_UI_T_VALUE), c->fs);
                }
            }
            at = e + 1;
        }
        mua_clip_out(&kb);
        mua_clip_out(&k);
    }
    return cur < count ? cur : count - 1;
}

// How tall a link of two lines stands.
static int value2_h(const moy_ui_ctx_t *c) {
    int rh = moy_ui_row2_h(c->fs, mua_ground_of(c) | (c->tap ? MOY_UI_TAP : 0));
    int least = c->large ? MOY_UI_LARGE_ROW2 * large_unit(c) : 0;
    if (c->tap && least < MOY_UI_TAP_ROW) {
        least = MOY_UI_TAP_ROW;
    }
    return rh > least ? rh : least;
}

int moy_ui_api_value2(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_span_t label,
                      const moy_ui_row2_t *two, const moy_ui_over_t *o) {
    o = mua_over(o);
    int pflags = mua_ground_of(c) | (c->tap ? MOY_UI_TAP : 0);
    int rh = value2_h(c);
    int stacked;
    moy_ui_box_t b = mua_place(c, rh, &stacked);
    int st = mua_vrow_stop(c, mua_id_of(c, o, label), b, 0, o, label);
    int f = MOY_UI_F_EDGE | mua_mark_flags(st, o) | (o->disabled == 1 ? MOY_UI_F_DISABLED : 0);
    int ia = (st & MOY_UI_ST_PRESSED) ? MOY_UI_PRESSED : (st & MOY_UI_ST_HOVER) ? MOY_UI_HOVER : -1;
    int16_t col[3];
    colours(s, o, col);
    moy_ui_row_t r;
    row_init(&r, label, c->fs, col);
    r.label.n = 0;
    moy_ui_row2_t r2 = *two;
    r2.title = label;
    r2.tone = (int16_t)(col[1] >= 0 ? col[1] + 1 : 0);
    r2.pad = (int16_t)(mua_kmetric(MOY_UI_K_ROW, MOY_UI_M_ROW_PAD) * c->fs);
    int twin = twin_put(c, b, st);
    clip_t k;
    mua_band_mark(c, b, stacked, f);
    EACH_ROW(c, k, s, b, stacked, c->page) {
        mua_band(c, s, b, stacked);
        moy_ui_row(s, b, MOY_UI_K_ROW_LIST, f, ia, &r, MOY_UI_PHASE_ALL);
        moy_ui_row2(s, b, &r2, c->fs, pflags);
        if (twin) {
            moy_ui_twin(s, c->twin_cur, c->fs, mua_ground_of(c));
        }
        mua_clip_out(&k);
    }
    return (st & MOY_UI_ST_ACTIVATED) != 0;
}

void moy_ui_api_icon_pic(moy_ui_ctx_t *c) {
    c->icon_slot = c->icon_glyph = -1;
    c->icon_pic = 1;
}

int moy_ui_api_icon_box(const moy_ui_ctx_t *c, int32_t out[4]) {
    out[0] = c->pic_b.x, out[1] = c->pic_b.y, out[2] = c->pic_b.w, out[3] = c->pic_b.h;
    return c->pic_b.w > 0 && c->pic_b.h > 0;
}

int moy_ui_api_icon(moy_ui_ctx_t *c, moy_ui_span_t name) {
    c->icon_slot = (int16_t)moy_ui_icon_slot(name.p, name.n);
    c->icon_glyph = (int16_t)moy_ui_icon_glyph(name.p, name.n);
    if (said) {
        said(MOY_UI_SAID_ICON, name.p, name.n, NULL, 0, c->icon_slot >= 0 || c->icon_glyph >= 0);
    }
    return c->icon_slot >= 0 || c->icon_glyph >= 0;
}

void moy_ui_api_progress(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_span_t label, int32_t v,
                         int32_t hi, const moy_ui_over_t *o) {
    o = mua_over(o);
    if (said) {
        char b[40];
        size_t n = said_int(b, 0, v);
        b[n++] = ' ';
        n = said_int(b, n, hi);
        said(MOY_UI_SAID_PROGRESS, label.p, label.n, (const uint8_t *)b, n, -1);
    }
    int stacked;
    int count = o->steps == 1;
    // a count stacked: its label on a row and its bar under it, in from the
    // page's edges as a group's caption is
    int placed = c->has_at;
    int top = count && !placed ? (c->cls ? 14 : 6) * c->fs : 0;
    int h = count ? top + mua_row_h(c) + (c->cls ? 10 : 7) * c->fs : mua_row_h(c);
    moy_ui_box_t b = mua_place(c, h, &stacked);
    if (count && !placed) {
        int in = (mua_kmetric(MOY_UI_K_GROUP, MOY_UI_M_GROUP_INSET)
                  + mua_kmetric(MOY_UI_K_GROUP, MOY_UI_M_GROUP_PAD)) * c->fs;
        b.x = (int16_t)(b.x + in);
        b.w = (int16_t)(b.w - 2 * in);
        b.y = (int16_t)(b.y + top);
        b.h = (int16_t)(b.h - top);
    }
    moy_ui_vrow_t r;
    mua_vrow_init(c, &r, label);
    r.lo = 0;
    r.hi = hi > 0 ? hi : 1;
    r.v = v < 0 ? 0 : v > r.hi ? r.hi : v;
    r.steps = count;
    mua_vrow_draw(c, s, b, stacked, MOY_UI_V_PROGRESS, 0, o, &r);
}

void moy_ui_api_part(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_span_t id, int w, int h,
                     const moy_ui_over_t *o, int32_t out[5]) {
    o = mua_over(o);
    int stacked;
    int placed = c->has_at;
    moy_ui_box_t b = mua_place(c, h > 0 ? h : mua_row_h(c), &stacked);
    if (!placed && w > 0 && w < b.w) {
        b.w = (int16_t)w;
    }
    int disabled = o->disabled == 1;
    uint32_t pid = o->id.p != NULL ? mua_hash(o->id.p, o->id.n, 0) : mua_hash(id.p, id.n, 0);
    int st = disabled ? 0
                      : mua_stop(c, pid, b, o->nav == 0 ? STOP_HOLD : 0, o->id.p != NULL ? o->id : id);
    if (st >= 0 && !disabled && c->n_cur > 0 && c->cur[c->n_cur - 1].id == pid) {
        c->cur[c->n_cur - 1].part = 1;
    }
    rc_t q = mua_rc_of(b);
    if (!disabled && st >= 0 && mua_pic_note(c, o, 1)
        && (!stacked || mua_rc_cut(&q, mua_rc_of(c->page)))) {
        mua_pic_redraw(c, mua_box_of(q));   // (a stacked part's: what its region shows)
    }
    if (st < 0) {
        st = 0;
    }
    clip_t k;
    mua_plan_moved(c, s, b, 1);         // (a bare part draws no row through mua_clip_row)
    mua_band_mark(c, b, stacked, mua_mark_flags(st, o));
    if (!(o->flags2 & MOY_UI_O2_BARE)) {
        EACH_ROW(c, k, s, b, stacked, c->page) {
            mua_band(c, s, b, stacked);
            int16_t oc[3];
            colours(s, o, oc);
            moy_ui_well(s, b, mua_mark_flags(st, o), oc[0] == MOY_UI_FROM_STYLE ? -1 : oc[0],
                        c->fs, c->cls);
            mua_clip_out(&k);
        }
    }
    int none = mua_outside_floor(c, b);
    if (!none && mua_armed(c) && c->fl.stage == 1 && !mua_floor_holds(c, b)) {
        rc_t u = mua_rc_of(b);
        if (c->fl.loose.w > 0) {
            rc_t l = mua_rc_of(c->fl.loose);
            u = (rc_t){u.x0 < l.x0 ? u.x0 : l.x0, u.y0 < l.y0 ? u.y0 : l.y0,
                       u.x1 > l.x1 ? u.x1 : l.x1, u.y1 > l.y1 ? u.y1 : l.y1};
        }
        c->fl.loose = mua_box_of(u);
    }
    c->pic_clip = mua_pic_clip(c, b);
    c->pic_tbl = 0;
    out[0] = none ? 0 : b.x;
    out[1] = none ? 0 : b.y;
    out[2] = none ? 0 : b.w;
    out[3] = none ? 0 : b.h;
    out[4] = st;
    c->pa_box = b;
    c->pa_none = (uint8_t)none;
    c->pa_st = (uint8_t)st;
}

int moy_ui_api_part_at(const moy_ui_ctx_t *c, int32_t out[2]) {
    moy_ui_box_t b = c->pa_box;
    int x, y;
    if ((c->pa_st & MOY_UI_ST_ACTIVATED) && c->tap_x != INT16_MIN) {
        x = c->tap_x;
        y = c->tap_y;
    } else if (c->pa_st & (MOY_UI_ST_PRESSED | MOY_UI_ST_HOVER)) {
        x = c->in[MOY_UI_IN_X];
        y = c->in[MOY_UI_IN_Y];
    } else {
        return 0;
    }
    if (c->pa_none || b.w <= 0 || b.h <= 0 || !mua_inside(b, x, y)) {
        return 0;
    }
    out[0] = x - b.x;
    out[1] = y - b.y;
    return 1;
}

int moy_ui_api_measure(moy_ui_ctx_t *c, const moy_ui_sink_t *s, int kind, moy_ui_span_t text,
                       const moy_ui_over_t *o, int32_t out[5]) {
    o = mua_over(o);
    memset(out, 0, 5 * sizeof(int32_t));
    moy_ui_box_t r = c->has_at ? c->at : stack_row(c);
    int w, h;
    if (kind == MOY_UI_MEASURE_LABEL) {
        txt_plan_t p;
        if (txt_take(c, s, &p)) {
            int th = moy_ui_text_block(&p.ts, p.m, text, p.role, p.tone, p.lines, p.align,
                                       c->icon_slot, c->icon_glyph, c->fs, txt_ground(c, &p), 0);
            h = txt_row_h(c, &p, th);
            // the text, an icon before it, its inset from the row's either edge
            w = moy_ui_role_w(&p.ts, p.role, text) + 2 * (p.m.x - r.x);
            if (c->icon_slot >= 0 || c->icon_glyph >= 0) {
                w += (16 + (c->cls ? 6 : 4)) * c->fs;
            }
        } else {
            int pad = mua_kmetric(MOY_UI_K_ROW, MOY_UI_M_ROW_PAD) * c->fs;
            h = mua_row_h(c);
            w = moy_ui_role_w(s, MOY_UI_FONT_UI, text) + 2 * pad;
        }
    } else if (kind == MOY_UI_MEASURE_BUTTON) {
        int reach = (o->flags2 & MOY_UI_O2_FIT) && !c->has_at ? ring_reach(c) : 0;
        h = mua_ctl_h(c) + reach;
        w = button_w(c, s, text) + 2 * reach;
    } else if (kind == MOY_UI_MEASURE_PROGRESS) {
        h = moy_ui_vrow_tall_h(c->cls, c->fs);
        w = r.w;
    } else if (kind == MOY_UI_MEASURE_LINK2) {
        h = value2_h(c);
        w = r.w;
    } else if (kind == MOY_UI_MEASURE_LINK || kind == MOY_UI_MEASURE_SEG) {
        moy_ui_span_t label = text, value = {text.p, 0};
        for (uint16_t i = 0; i < text.n; i++) {
            if (text.p[i] == '\t') {
                label.n = i;
                value.p = text.p + i + 1;
                value.n = (uint16_t)(text.n - i - 1);
                break;
            }
        }
        moy_ui_vrow_t v;
        mua_vrow_init(c, &v, label);
        v.icon_slot = c->icon_slot;
        v.icon_glyph = c->icon_glyph;
        v.value = value;
        h = mua_vrow_h(c);
        if (kind == MOY_UI_MEASURE_SEG) {
            v.icon_slot = c->row_slot;      // as ui.choice's (mua_vrow_init)
            v.icon_glyph = c->row_glyph;
            for (uint16_t i = 0; i < value.n; i++) {
                v.n += value.p[i] == 0;
            }
            v.n += value.n && value.p[value.n - 1] != 0;     // as ui.choice counts them
        }
        w = moy_ui_vrow_w(s, kind == MOY_UI_MEASURE_SEG ? MOY_UI_V_SEG : MOY_UI_V_LINK, &v);
    } else {
        return 0;
    }
    out[0] = r.x;
    out[1] = r.y;
    out[2] = w < r.w ? w : r.w;
    out[3] = h;
    out[4] = c->has_at ? 0 : h + stack_gap(c);
    return 1;
}

int moy_ui_api_dock(moy_ui_ctx_t *c, int h, int32_t out[4]) {
    if (h <= 0 || c->page.h <= 0) {
        return 0;
    }
    if (h > c->page.h) {
        h = c->page.h;
    }
    moy_ui_box_t b = {c->page.x, (int16_t)(c->page.y + c->page.h - h), c->page.w, (int16_t)h};
    c->page.h = (int16_t)(c->page.h - h);
    if (c->page_stop != NO_PAGE) {
        c->cur[c->page_stop].b.h = c->page.h;
    }
    moy_ui_keep_t *k = mua_page_keep(c);
    if (k != NULL) {
        k->foot = (int16_t)(k->foot + h);
    }
    out[0] = b.x;
    out[1] = b.y;
    out[2] = b.w;
    out[3] = b.h;
    return 1;
}

void moy_ui_api_space(moy_ui_ctx_t *c, int h) {
    if (h <= 0) {
        return;
    }
    c->y = (int16_t)(c->y + h);
    moy_ui_keep_t *k = mua_page_keep(c);
    if (k != NULL) {
        k->rows = c->y;
    }
}

int moy_ui_api_view(const moy_ui_ctx_t *c, int32_t out[5]) {
    if (c->page_stop == NO_PAGE || (c->n_nest && c->nest[c->n_nest - 1].kind != 1)
        || c->grid_open || c->has_at || c->tp.open) {
        return 0;
    }
    out[0] = c->y;
    out[1] = c->scroll;
    out[2] = c->page.h;
    out[3] = c->page.w;
    out[4] = c->fs;
    return 1;
}

// -- ui.split ------------------------------------------------------------------------
//
// A split's kept state (its keep slot, by its id): `a` the divider held + 1
// (0 none), `b` where the press took it (along the split's axis), `gen` the
// size of the pane before it then, `mua_over` the position its gap is dragged
// to, `s0` whether the drag took (past the slop), `sn` the side it stops at
// + 1, `drawn` the focused id the split saw last.

// Divider gap `g`'s press box: `hw` across and `hl` along it, centred (0:
// the gap's).
static moy_ui_box_t split_hitbox(moy_ui_box_t g, int across, int hw, int hl) {
    moy_ui_box_t h = g;
    int16_t *ax = across ? &h.x : &h.y, *aw = across ? &h.w : &h.h;
    int16_t *lx = across ? &h.y : &h.x, *lw = across ? &h.h : &h.w;
    if (hw > 0) {
        *ax = (int16_t)(*ax + (*aw - hw) / 2);
        *aw = (int16_t)hw;
    }
    if (hl > 0) {
        *lx = (int16_t)(*lx + (*lw - hl) / 2);
        *lw = (int16_t)hl;
    }
    return h;
}

// The panes of split rect `r` at `sizes`: each one's start and length along
// the axis, and its rect at out.
static void split_lay(moy_ui_box_t r, int across, int gap, const int32_t *sizes, int n,
                      int32_t *at, int32_t *sz, int32_t *out) {
    int o0 = across ? r.x : r.y, len = across ? r.w : r.h;
    int p0 = o0;
    for (int i = 0; i < n; i++) {
        int v = i < n - 1 ? sizes[i] : o0 + len - p0;
        at[i] = p0;
        sz[i] = v < 0 ? 0 : v;
        moy_ui_box_t b = across ? (moy_ui_box_t){(int16_t)p0, r.y, (int16_t)sz[i], r.h}
                                : (moy_ui_box_t){r.x, (int16_t)p0, r.w, (int16_t)sz[i]};
        out[4 * i] = b.x;
        out[4 * i + 1] = b.y;
        out[4 * i + 2] = b.w;
        out[4 * i + 3] = b.h;
        p0 += sz[i] + gap;
    }
}

// The panes split `r` cuts, recorded for the split frame: a pane recorded
// before that holds `r` is cut again (a split inside it), no pane of its
// own; `cur` (-1 none) is the one the keys reach.
static void split_note(moy_ui_ctx_t *c, moy_ui_box_t r, int n, const int32_t *out, int cur) {
    for (int j = 0; j < c->sp_pn; j++) {
        moy_ui_box_t p = c->sp_pane[j];
        if (r.x >= p.x && r.y >= p.y && r.x + r.w <= p.x + p.w && r.y + r.h <= p.y + p.h) {
            c->sp_cut = (uint16_t)(c->sp_cut | (1u << j));
        }
    }
    for (int i = 0; i < n && c->sp_pn < MOY_UI_API_PANES; i++) {
        if (i == cur) {
            c->sp_cur = (int8_t)c->sp_pn;
        }
        c->sp_pane[c->sp_pn++] = (moy_ui_box_t){(int16_t)out[4 * i], (int16_t)out[4 * i + 1],
                                                (int16_t)out[4 * i + 2], (int16_t)out[4 * i + 3]};
    }
}

int moy_ui_api_split(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_span_t id, int32_t *sizes,
                     int n, const int32_t *mins, const int32_t *opt, int32_t *out) {
    if (n < 1 || n > MOY_UI_SPLIT_MAX) {
        return -1;
    }
    moy_ui_box_t r;
    if (c->has_at) {
        r = c->at;
        c->has_at = 0;
    } else {
        int top = c->page.y + c->y - c->scroll, bottom = c->page.y + c->page.h;
        r = (moy_ui_box_t){c->page.x, (int16_t)top, c->page.w,
                           (int16_t)(bottom > top ? bottom - top : 0)};
    }
    int flags = opt[MOY_UI_SPO_FLAGS];
    int across = !(flags & MOY_UI_SPLIT_Y);
    int drag = (flags & MOY_UI_SPLIT_DRAG) != 0, focus = (flags & MOY_UI_SPLIT_FOCUS) != 0;
    int gap = opt[MOY_UI_SPO_GAP] > 0 ? opt[MOY_UI_SPO_GAP] : drag ? 6 * c->fs : 0;
    int32_t at[MOY_UI_SPLIT_MAX], sz[MOY_UI_SPLIT_MAX];
    split_lay(r, across, gap, sizes, n, at, sz, out);
    int32_t *w = out + 4 * n;
    w[0] = -1;
    w[1] = 0;
    w[2] = -1;
    w[3] = 0;
    int cur = focus ? opt[MOY_UI_SPO_CUR] : -1;
    if (!drag && !focus) {
        return -1;
    }
    moy_ui_keep_t *k = mua_keep(c, mua_hash(id.p, id.n, 0x5911u), MOY_UI_KEEP_SPLIT);
    int p = c->in[MOY_UI_IN_PTR], px = c->in[MOY_UI_IN_X], py = c->in[MOY_UI_IN_Y];
    int live = (p & MOY_UI_P_LIVE) != 0, held = live && (p & MOY_UI_P_HELD);
    int press = held && (p & MOY_UI_P_EDGE) && !c->modal;
    int hw = opt[MOY_UI_SPO_HIT_W], hl = opt[MOY_UI_SPO_HIT_L];
    int took = 0;
    if (drag) {
        if (k != NULL && press && k->div == 0) {
            for (int i = 0; i < n - 1; i++) {
                int ga = at[i] + sz[i];
                moy_ui_box_t g = across ? (moy_ui_box_t){(int16_t)ga, r.y, (int16_t)gap, r.h}
                                        : (moy_ui_box_t){r.x, (int16_t)ga, r.w, (int16_t)gap};
                if (gap > 0 && mua_inside(split_hitbox(g, across, hw, hl), px, py)) {
                    k->div = i + 1;
                    k->grab = across ? px : py;
                    k->gen = sz[i];
                    k->over = (int16_t)ga;
                    k->s0 = (uint8_t)(opt[MOY_UI_SPO_SLOP] <= 0);
                    k->sn = 0;
                    took = 1;
                    break;
                }
            }
        }
        if (k != NULL && k->div > 0 && k->div < n) {
            int i = k->div - 1;
            int moved = (across ? px : py) - k->grab;
            if (!k->s0 && (moved >= opt[MOY_UI_SPO_SLOP] || -moved >= opt[MOY_UI_SPO_SLOP])) {
                k->s0 = 1;
            }
            int lo = mins != NULL ? mins[i] : 0;
            int hi = sz[i] + sz[i + 1] - (mins != NULL ? mins[i + 1] : 0);
            hi = hi > lo ? hi : lo;
            int want = k->gen + moved, size = want < lo ? lo : want > hi ? hi : want;
            if (live) {
                k->over = (int16_t)(at[i] + size);
                k->sn = (uint8_t)(want <= lo ? 1 : want >= hi ? 2 : 0);
            }
            w[0] = i;
            w[1] = k->over;
            w[2] = (int)k->sn - 1;
            w[3] = k->s0 ? MOY_UI_SPD_LIVE : 0;
            c->sp_held = (uint8_t)(c->sp_held | held);
            if (!held) {
                w[3] |= MOY_UI_SPD_LET_GO;
                if (k->s0) {
                    int pair = sz[i] + sz[i + 1];
                    int got = k->over - at[i];
                    sizes[i] = got;
                    sizes[i + 1] = pair - got;
                    split_lay(r, across, gap, sizes, n, at, sz, out);
                }
                k->div = 0;
            }
        } else if (k != NULL) {
            k->div = 0;
        }
    }
    split_note(c, r, n, out, cur);
    if (focus) {
        if (press && !took) {
            for (int i = 0; i < n; i++) {
                if (mua_inside((moy_ui_box_t){(int16_t)out[4 * i], (int16_t)out[4 * i + 1],
                                          (int16_t)out[4 * i + 2], (int16_t)out[4 * i + 3]},
                               px, py)) {
                    cur = i;
                    break;
                }
            }
        } else if (k != NULL && c->focus != 0 && (uint32_t)k->drawn != c->focus) {
            int fx = c->focus_box.x + c->focus_box.w / 2, fy = c->focus_box.y + c->focus_box.h / 2;
            for (int i = 0; i < n; i++) {
                if (mua_inside((moy_ui_box_t){(int16_t)out[4 * i], (int16_t)out[4 * i + 1],
                                          (int16_t)out[4 * i + 2], (int16_t)out[4 * i + 3]},
                               fx, fy)) {
                    cur = i;
                    break;
                }
            }
        }
        if (k != NULL) {
            k->drawn = (int32_t)c->focus;
        }
    }
    if (drag && gap > 0) {
        int dw = opt[MOY_UI_SPO_HANDLE_W] > 0 ? opt[MOY_UI_SPO_HANDLE_W] : gap;
        int dl = opt[MOY_UI_SPO_HANDLE_L] > 0 ? opt[MOY_UI_SPO_HANDLE_L] : 6 * gap;
        int line = opt[MOY_UI_SPO_LINE] > 0 ? opt[MOY_UI_SPO_LINE] : c->fs;
        for (int i = 0; i < n - 1; i++) {
            int ga = at[i] + sz[i];
            moy_ui_box_t g = across ? (moy_ui_box_t){(int16_t)ga, r.y, (int16_t)gap, r.h}
                                    : (moy_ui_box_t){r.x, (int16_t)ga, r.w, (int16_t)gap};
            if (c->sp_n < MOY_UI_API_DIVS) {
                c->sp_hit[c->sp_n++] = split_hitbox(g, across, hw, hl);
            }
            clip_t kc;
            EACH_PIECE(c, kc, s, g) {
                moy_ui_divider(s, g, across, dw, dl, 0, 0, line);
            }
            if (w[0] == i && (w[3] & MOY_UI_SPD_LIVE) && !(w[3] & MOY_UI_SPD_LET_GO)) {
                // the line where the drag takes the gap, which may lie past it
                int l0 = w[1] + ((across ? g.w : g.h) - line) / 2;
                moy_ui_box_t lb = across ? (moy_ui_box_t){(int16_t)l0, g.y, (int16_t)line, g.h}
                                         : (moy_ui_box_t){g.x, (int16_t)l0, g.w, (int16_t)line};
                EACH_PIECE(c, kc, s, lb) {
                    moy_ui_divider(s, g, across, 0, 0, 1, w[1], line);
                }
            }
        }
    }
    return cur;
}

void moy_ui_api_fill(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t b, int token) {
    clip_t k;
    EACH_PIECE(c, k, s, b) {
        moy_ui_fill_uncovered(s, b, (moy_ui_box_t){0, 0, 0, 0}, moy_ui_token(s->look, token));
    }
}

int moy_ui_api_split_at(const moy_ui_ctx_t *c, int x, int y) {
    for (int i = 0; i < c->sp_n; i++) {
        if (mua_inside(c->sp_hit[i], x, y)) {
            return 1;
        }
    }
    return 0;
}

int moy_ui_api_cursor(const moy_ui_ctx_t *c, int x, int y) {
    if (moy_ui_api_split_at(c, x, y)) {
        return MOY_UI_CURSOR_HAND;
    }
    int i = stop_at(c->cur, c->n_cur, x, y);
    if (i < 0) {
        return MOY_UI_CURSOR_ARROW;
    }
    if (c->cur[i].flags & STOP_FIELD) {
        return MOY_UI_CURSOR_TEXT;
    }
    const moy_ui_stop_t *t = &c->cur[i];
    // a table's ground where its rows or its deck say (a hover there owes no
    // pass), else as its pass saw the pointer
    const moy_ui_deck_t *d = t->r_h < 0 ? deck_of(c->deck_cur, c->n_deck_cur, i) : NULL;
    int bare = d != NULL ? mua_cards_at(d->look, d->g, d->band, d->off, d->n, x, y) < 0
             : t->r_kind == 2 && t->r_h > 0 ? rows_at(t, x, y) < 0 : t->bare;
    return t->quiet || bare ? MOY_UI_CURSOR_ARROW : MOY_UI_CURSOR_HAND;
}

int moy_ui_api_split_frame(moy_ui_ctx_t *c, int32_t gen, int known, int still, int top,
                           const int32_t lag[4], int32_t out[4]) {
    int whole = gen == MOY_UI_SPLIT_WHOLE;
    int same = !whole && gen == c->sf_gen;
    c->sf_gen = gen;
    int i = c->sp_cur;
    int32_t pop[4];
    if (!same || !known || !still || i < 0 || i >= c->sp_pn || (c->sp_cut & (1u << i))
        || c->sp_held || moy_ui_api_pop_box(c, pop) || moy_ui_api_owes(c)
        || moy_ui_api_moving(c)) {
        return MOY_UI_SF_WHOLE;
    }
    moy_ui_box_t p = c->sp_pane[i];
    int t = top < 0 ? 0 : top > p.h ? p.h : top;
    out[0] = p.x;
    out[1] = p.y + t;
    out[2] = p.w;
    out[3] = p.h - t;
    if (lag[2] > lag[0] && lag[3] > lag[1]
        && (lag[0] < out[0] || lag[1] < out[1] || lag[2] > out[0] + out[2]
            || lag[3] > out[1] + out[3])) {
        return MOY_UI_SF_LAGS;
    }
    return MOY_UI_SF_ALONE;
}

int moy_ui_api_split_toward(const moy_ui_ctx_t *c, int x, int y, int dx, int dy,
                            int32_t out[4]) {
    int i = -1;
    for (int j = 0; j < c->sp_pn && i < 0; j++) {
        if (!(c->sp_cut & (1u << j)) && mua_inside(c->sp_pane[j], x, y)) {
            i = j;
        }
    }
    if (i < 0) {
        return 0;
    }
    moy_ui_box_t f = c->sp_pane[i];
    int cx = f.x + f.w / 2, cy = f.y + f.h / 2;
    int best = -1, bk = 0;
    for (int j = 0; j < c->sp_pn; j++) {
        if (j == i || (c->sp_cut & (1u << j))) {
            continue;
        }
        moy_ui_box_t p = c->sp_pane[j];
        int px = p.x + p.w / 2 - cx, py = p.y + p.h / 2 - cy;
        int along = px * dx + py * dy, across = px * dy + py * dx;
        if (along <= 0) {
            continue;
        }
        int k = along + 2 * (across < 0 ? -across : across);
        if (best < 0 || k < bk) {
            best = j;
            bk = k;
        }
    }
    if (best < 0) {
        return 0;
    }
    moy_ui_box_t p = c->sp_pane[best];
    out[0] = p.x;
    out[1] = p.y;
    out[2] = p.w;
    out[3] = p.h;
    return 1;
}

int moy_ui_api_focus(moy_ui_ctx_t *c, moy_ui_span_t id, char *buf, size_t cap) {
    if (id.p != NULL) {
        uint32_t h = mua_hash(id.p, id.n, 0);
        if (c->modal || c->dlg.id != 0) {
            // a shown dialog's button, by its name: its stop is keyed in its dialog
            uint32_t in = mua_hash(id.p, id.n, c->dlg.id ? c->dlg.id : c->dlg.last);
            if (mua_find(c->cur, c->n_cur, in) >= 0 || mua_find(c->prev, c->n_prev, in) >= 0) {
                h = in;
            }
        }
        if (h != c->focus) {
            c->focus = h;
            if (h != c->focus_shown) {
                c->reveal = 1;
                c->jump = 1;            // an app's focus move is no step: it shows at once
            } else {
                c->reveal = 0;          // (back from a look beside: the page stays where it was)
            }
            c->owe = 1;                 // the next frame reveals it
            int i = mua_find(c->cur, c->n_cur, h);
            if (i < 0) {
                i = mua_find(c->prev, c->n_prev, h);
                if (i >= 0) {
                    c->focus_box = c->prev[i].b;
                }
                // one the last frame drew past its view, and so recorded no stop of (its id
                // among those mua_beyond gave up; a false hit costs a frame's wait)
                uint32_t w = (h >> 5) % MOY_UI_API_BEYOND, bit = 1u << (h & 31);
                c->focus_new = (uint8_t)(i < 0 && ((c->bey_was[w] | c->bey_ids[w]) & bit));
            } else {
                c->focus_box = c->cur[i].b;
            }
        }
        moy_ui_keep_t *k = mua_keep_of(c, h);
        if (k != NULL && k->kind == MOY_UI_KEEP_FIELD) {
            k->opened = 0;              // an edit="open" field the app focuses begins its edit again
        }
        name_copy(c->focus_name, id);
    }
    if (!c->focus) {
        if (cap) {
            buf[0] = 0;
        }
        return -1;
    }
    size_t n = strlen(c->focus_name);
    if (cap) {
        size_t m = n < cap - 1 ? n : cap - 1;
        memcpy(buf, c->focus_name, m);
        buf[m] = 0;
    }
    return (int)n;
}

void moy_ui_api_focus_ahead(moy_ui_ctx_t *c, moy_ui_span_t id) {
    uint8_t owe = c->owe;
    moy_ui_api_focus(c, id, NULL, 0);
    c->owe = owe;
}

int moy_ui_api_keys_taken(const moy_ui_ctx_t *c) {
    return c->keys;
}

static int typing(const moy_ui_ctx_t *c, int drawing) {
    if (c->focus == 0 || c->elsewhere) {
        return 0;
    }
    const moy_ui_stop_t *f = NULL;
    int i = mua_find(c->cur, c->n_cur, c->focus);
    if (i >= 0) {
        f = &c->cur[i];
    } else if (drawing && (i = mua_find(c->prev, c->n_prev, c->focus)) >= 0) {
        f = &c->prev[i];
    }
    return f != NULL && mua_field_types(f, mua_keep_of((moy_ui_ctx_t *)c, c->focus));
}

int moy_ui_api_typing(const moy_ui_ctx_t *c) {
    return typing(c, 0);
}

int moy_ui_api_typing_drawing(const moy_ui_ctx_t *c) {
    return typing(c, 1);
}

int moy_ui_api_typed(const moy_ui_ctx_t *c, int32_t out[2]) {
    if (c->focus == 0 || !typing(c, 0)) {
        return 0;
    }
    out[0] = (int32_t)c->focus;
    out[1] = (c->secret == c->focus ? MOY_UI_TYPED_SECRET : 0)
             | (c->number == c->focus ? MOY_UI_TYPED_NUMBER : 0);
    return 1;
}

void moy_ui_api_reveal(moy_ui_ctx_t *c, int on) {
    c->show_secret = on ? 1 : 0;
}

void moy_ui_api_glass_key(moy_ui_ctx_t *c, int key) {
    c->glass_key = key;
}

void moy_ui_api_show_focus(moy_ui_ctx_t *c) {
    if (c->focus != 0) {
        c->reveal = 1;
        c->jump = 1;
        c->owe = 1;
    }
}

int mua_field_types(const moy_ui_stop_t *f, const moy_ui_keep_t *k) {
    if (!(f->flags & STOP_FIELD)) {
        return 0;
    }
    if (k != NULL && k->kind == MOY_UI_KEEP_FIELD) {
        return k->edit || (f->open && !k->opened);
    }
    return f->open;                     // focus came onto an open field after it drew
}

int moy_ui_api_edit_cancel(moy_ui_ctx_t *c, int take) {
    moy_ui_keep_t *k = c->focus != 0 ? mua_keep_of(c, c->focus) : NULL;
    if (k == NULL || k->kind != MOY_UI_KEEP_FIELD || !moy_ui_api_typing(c)) {
        return 0;
    }
    // an edit="open" field's edit with nothing to give back is its page's: the key goes on
    int i = mua_find(c->cur, c->n_cur, c->focus);
    if (!k->live && i >= 0 && c->cur[i].open) {
        return 0;
    }
    if (take) {
        k->cancel = 1;
    }
    return 1;
}

int moy_ui_api_cancel(moy_ui_ctx_t *c, int take) {
    if (moy_ui_api_edit_cancel(c, take)) {
        return 1;
    }
    if (c->pop.card.w > 0) {
        if (take) {
            c->pop.back = 1;
        }
        return 1;
    }
    return 0;
}

void moy_ui_api_keys_back(moy_ui_ctx_t *c) {
    c->elsewhere = 0;
}

void moy_ui_api_paste(moy_ui_ctx_t *c, const uint8_t *text, size_t n) {
    size_t k = 0;
    for (size_t i = 0; i < n && k < MOY_UI_API_PASTE; i++) {
        uint8_t b = text[i];
        if (b == '\n' || b == '\r' || b == '\t') {
            b = ' ';
        } else if (b < 32 || b == 127) {
            continue;
        }
        c->paste[k++] = b;
    }
    // a last character cut short (the room ran out mid-way) is left out
    size_t i = k;
    while (i > 0 && (c->paste[i - 1] & 0xC0) == 0x80) {
        i--;
    }
    if (i > 0 && c->paste[i - 1] >= 0xC0) {
        size_t need = c->paste[i - 1] >= 0xF0 ? 4 : c->paste[i - 1] >= 0xE0 ? 3 : 2;
        if (k - (i - 1) < need) {
            k = i - 1;
        }
    }
    c->paste_n = (uint16_t)k;
}

void moy_ui_api_enter(moy_ui_ctx_t *c, int dir) {
    c->enter = (uint8_t)(dir & (MOY_UI_EDGE_UP | MOY_UI_EDGE_DOWN | MOY_UI_EDGE_LEFT | MOY_UI_EDGE_RIGHT));
}

int moy_ui_api_edge(const moy_ui_ctx_t *c) {
    return c->edge;
}

int moy_ui_api_focus_at(moy_ui_ctx_t *c, int x, int y) {
    int h = stop_at(c->prev, c->n_prev, x, y);
    if (h < 0) {
        return 0;
    }
    c->focus = c->prev[h].id;
    c->focus_box = c->prev[h].b;
    c->focus_name[0] = 0;
    c->reveal = 1;
    c->pick = 1;
    c->pick_x = (int16_t)x;
    c->pick_y = (int16_t)y;
    return 1;
}

void moy_ui_api_press_end(moy_ui_ctx_t *c) {
    c->press = 0;
}

int moy_ui_api_tap_armed(const moy_ui_ctx_t *c) {
    return c->press != 0 && c->gesture != 2;
}

void moy_ui_api_whole(moy_ui_ctx_t *c) {
    c->pop.whole_next = 1;
}

void moy_ui_api_at(moy_ui_ctx_t *c, int x, int y, int w, int h) {
    c->at.x = (int16_t)x;
    c->at.y = (int16_t)y;
    c->at.w = (int16_t)(w > 0 ? w : 0);
    c->at.h = (int16_t)(h > 0 ? h : 0);
    c->at_view = c->page;
    c->has_at = 1;
}

int moy_ui_api_cut(moy_ui_ctx_t *c, int on) {
    int was = c->cut_on;
    c->cut_on = (uint8_t)(on != 0);
    c->cut = c->page;
    c->cut_nest = c->n_nest;
    return was;
}

int moy_ui_api_over_band(const moy_ui_ctx_t *c, int32_t out[4]) {
    out[0] = c->over_band.x, out[1] = c->over_band.y, out[2] = c->over_band.w, out[3] = c->over_band.h;
    return c->over_band.w > 0;
}

int moy_ui_api_box(const moy_ui_ctx_t *c, moy_ui_span_t id, int32_t out[4]) {
    if (c->pop.id != 0 && c->pop.card.w > 0 && mua_hash(id.p, id.n, POPOVER_SALT) == c->pop.id) {
        out[0] = c->pop.card.x;
        out[1] = c->pop.card.y;
        out[2] = c->pop.card.w;
        out[3] = c->pop.card.h;
        return 1;
    }
    if (c->dlg.id != 0 && mua_hash(id.p, id.n, DIALOG_SALT) == c->dlg.id) {
        out[0] = c->dlg.card.x;
        out[1] = c->dlg.card.y;
        out[2] = c->dlg.card.w;
        out[3] = c->dlg.card.h;
        return 1;
    }
    int i = mua_find(c->cur, c->n_cur, mua_hash(id.p, id.n, 0));
    if (i < 0 && c->dlg.id != 0) {
        i = mua_find(c->cur, c->n_cur, mua_hash(id.p, id.n, c->dlg.id));   // a button at its foot
    }
    for (uint32_t h = mua_hash(id.p, id.n, SCROLL_SALT), j = 0; i < 0 && j < c->n_cur; j++) {
        if (c->cur[j].id == h && (c->cur[j].flags & STOP_PAGE)) {
            i = (int)j;                 // a scroll region's view
        }
    }
    if (i < 0) {
        return 0;
    }
    out[0] = c->cur[i].b.x;
    out[1] = c->cur[i].b.y;
    out[2] = c->cur[i].b.w;
    out[3] = c->cur[i].b.h;
    return 1;
}

// The part of stop i's box a press takes, at out: inside its page's view
// where it is clipped to it, 0 wide where none of it shows.
static void press_box(const moy_ui_ctx_t *c, int i, int32_t out[4]) {
    moy_ui_box_t b = c->cur[i].b;
    int p = c->cur[i].page;
    if (clipped(c->cur, c->n_cur, i)) {
        moy_ui_box_t w = c->cur[p].b;
        int x0 = b.x > w.x ? b.x : w.x, y0 = b.y > w.y ? b.y : w.y;
        int x1 = b.x + b.w < w.x + w.w ? b.x + b.w : w.x + w.w;
        int y1 = b.y + b.h < w.y + w.h ? b.y + b.h : w.y + w.h;
        b.x = (int16_t)x0, b.y = (int16_t)y0;
        b.w = (int16_t)(x1 > x0 ? x1 - x0 : 0), b.h = (int16_t)(y1 > y0 ? y1 - y0 : 0);
    }
    out[0] = b.x, out[1] = b.y, out[2] = b.w, out[3] = b.h;
}

int moy_ui_api_hit_box(const moy_ui_ctx_t *c, moy_ui_span_t id, int32_t out[4]) {
    int i = mua_find(c->cur, c->n_cur, mua_hash(id.p, id.n, 0));
    if (i < 0 && c->dlg.id != 0) {
        i = mua_find(c->cur, c->n_cur, mua_hash(id.p, id.n, c->dlg.id));   // a button at its foot
    }
    uint32_t hs = mua_hash(id.p, id.n, SCROLL_SALT), ht = mua_hash(id.p, id.n, TEXT_SALT);
    for (int j = 0; i < 0 && j < c->n_cur; j++) {
        if ((c->cur[j].id == hs || c->cur[j].id == ht) && (c->cur[j].flags & STOP_PAGE)) {
            i = j;                      // a scroll region's or a text view's view
        }
    }
    if (i < 0) {
        return 0;
    }
    press_box(c, i, out);
    return 1;
}

int moy_ui_api_stop_box(const moy_ui_ctx_t *c, int i, int32_t out[5]) {
    if (i < 0 || i >= (int)c->n_cur) {
        return 0;
    }
    press_box(c, i, out);
    out[4] = (int32_t)c->cur[i].flags;
    return 1;
}

int moy_ui_api_overfull(const moy_ui_ctx_t *c) {
    if (c->more_gone > 1) {
        return MOY_UI_KEPT_TAKEN;
    }
    if (c->keep_lost == 0) {
        return 0;
    }
    for (int i = 0; i < mua_kept_n(c); i++) {
        if (mua_kept(c, i)->id == 0 || !(mua_kept(c, i)->seen & MOY_UI_SEEN_NOW)) {
            return 0;                   // the frame before's: the next begin lets it go
        }
    }
    return mua_kept_n(c) == MOY_UI_API_KEEP ? MOY_UI_KEPT_NONE : MOY_UI_API_KEPT + c->keep_lost;
}

int moy_ui_api_lost(moy_ui_ctx_t *c) {
    if (c->lost == c->lost_told && c->keep_lost == c->keep_lost_told) {
        return 0;
    }
    c->lost_told = c->lost;
    c->keep_lost_told = c->keep_lost;
    return c->lost | (int)c->keep_lost << 16;
}

const char *moy_ui_api_dup(moy_ui_ctx_t *c) {
    if (c->dup == 0 || c->dup == c->dup_told) {
        return NULL;
    }
    c->dup_told = c->dup;
    return c->dup_name;
}

// -- nests and scroll regions (tables, fields, dialogs: moy_ui_api_table.c) -----------

int mua_pmetric(const moy_ui_ctx_t *c, int slot) {
    return mua_kmetric(MOY_UI_K_VALUE_ROW, slot + (c->cls ? 1 : 0)) * c->fs;
}

// Open a nested page (a scroll region, kind 1; a dialog's body, kind 2; a
// popover's, kind 3) in
// box b, the outer one kept until it closes.
void mua_nest_open(moy_ui_ctx_t *c, int kind, uint32_t id, moy_ui_box_t b, int used,
                   int flags, const moy_ui_over_t *o) {
    moy_ui_box_t outer = c->page;
    moy_ui_nest_t *n = &c->nest[c->n_nest++];
    n->page = c->page;
    n->wide_x = c->wide_x;
    n->wide_w = c->wide_w;
    n->y = c->y;
    n->scroll = c->scroll;
    n->keep = c->page_keep;
    n->stop = c->page_stop;
    n->kind = (uint8_t)kind;
    n->used = (int16_t)used;
    // a region as wide as the column scrolls under the page's whole width, as the page does
    moy_ui_box_t rows = b;
    if (kind == 1 && b.x == outer.x && b.w == outer.w) {
        b.x = c->wide_x;
        b.w = c->wide_w;
    }
    open_page(c, id, b, flags | (kind >= 2 || mua_in_dialog(c) ? STOP_MODAL : 0)
                        | (kind >= 2 ? STOP_CARD : 0), o, outer);
    c->page.x = rows.x;
    c->page.w = rows.w;
}

// A list's edges in view `v`: where rows `rows` high scrolled by `scroll`
// run on below it, a fade over its last `h` pixels toward colour `ci`;
// with `head`, where rows are scrolled off above it, one over its first.
uint32_t moy_ui_api_owed(moy_ui_inst_t *I, int reset) {
    if (I == NULL) {
        I = &s_main;
    }
    uint32_t n = I->owed;
    if (reset) {
        I->owed = 0;
    }
    return n;
}

uint32_t moy_ui_api_dims(moy_ui_inst_t *I, int reset) {
    if (I == NULL) {
        I = &s_main;
    }
    uint32_t n = I->dims;
    if (reset) {
        I->dims = 0;
    }
    return n;
}

uint32_t moy_ui_api_fades(moy_ui_inst_t *I, int reset) {
    if (I == NULL) {
        I = &s_main;
    }
    uint32_t n = I->fades;
    if (reset) {
        I->fades = 0;
    }
    return n;
}

void mua_edge_fades(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t v, int rows,
                    int scroll, int ci, int head, int h) {
    if (h > v.h) {
        h = v.h;
    }
    clip_t k;
    if (rows > scroll + v.h) {
        moy_ui_box_t b = {v.x, (int16_t)(v.y + v.h - h), v.w, (int16_t)h};
        EACH_PIECE(c, k, s, b) {
            moy_ui_fade(s, b, ci, 0, c->fs, mua_ground_of(c));
        }
        c->inst->fades++;
    }
    if (head && scroll > 0) {
        moy_ui_box_t b = {v.x, v.y, v.w, (int16_t)h};
        EACH_PIECE(c, k, s, b) {
            moy_ui_fade(s, b, ci, 1, c->fs, mua_ground_of(c));
        }
        c->inst->fades++;
    }
}

// The thumb page or placed table `k` draws in view `v` (rows `rows` high, at
// `scroll`): kept as its last frame drew it, and on a shift frame its track
// joins the floor where the view moves or the thumb is not the last frame's
// (a line added below a text view, a scroll a rows frame took) or a part
// drew over it outside the floor (fl.loose), so the thumb is drawn again
// along it. The thumb fills its whole track, so nothing under
// it draws there again but the rows the floor already held.
void mua_thumb_track(moy_ui_ctx_t *c, moy_ui_keep_t *k, moy_ui_box_t v, int rows, int scroll) {
    if (k == NULL) {
        return;
    }
    int32_t g[6] = {v.x, v.y, v.w, v.h, rows, scroll};
    uint32_t was = k->thumb, now = rows > v.h ? mua_hash((const uint8_t *)g, sizeof g, 1) | 1u : 0;
    k->thumb = now;
    if (!now || !mua_armed(c) || c->fl.stage != 1) {
        return;
    }
    int moved = (k->id == c->sh.id && c->sh.dy) || (k->id == c->sh.in_id && c->sh.in_dy);
    rc_t track = mua_rc_of(moy_ui_thumb_track(v, c->fs));
    if (moved || now != was || (c->fl.loose.w > 0 && mua_rc_meets(mua_rc_of(c->fl.loose), track))) {
        mua_floor_add(c, track, 0);
    }
}

void mua_thumb(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t v, int rows,
               int scroll) {
    if (rows <= v.h) {
        return;
    }
    clip_t k;
    EACH_PIECE(c, k, s, v) {
        moy_ui_thumb(s, v, rows, scroll, c->fs, mua_ground_of(c));
    }
}

// The page's (or a scroll region's) edges, its groups closed: where its rows
// run on below what shows, a fade over its last FADE_H rows of the scale,
// and where they are scrolled off above it, one over its first.

void mua_foot_fade(moy_ui_ctx_t *c, const moy_ui_sink_t *s) {
    moy_ui_keep_t *k = mua_page_keep(c);
    // under a dialog the wash lies over the foot: a fade would be lit on it
    if (k != NULL && !c->no_foot && (c->n_nest || c->dlg.id == 0)) {
        mua_edge_fades(c, s, mua_page_view(c), k->rows, c->scroll, MOY_UI_DEFAULT, 0, FADE_H * c->fs);
    }
}

// Close the innermost nested page where it is of `kind`: answers the height
// its rows took.
int mua_nest_close(moy_ui_ctx_t *c, const moy_ui_sink_t *s, int kind) {
    if (c->n_nest == 0 || c->nest[c->n_nest - 1].kind != kind) {
        return -1;
    }
    mua_group_close(c, s);
    if (kind == 1) {
        mua_foot_fade(c, s);
        moy_ui_keep_t *kk = mua_page_keep(c);
        if (kk != NULL && !c->no_foot) {
            mua_thumb_track(c, kk, mua_page_view(c), kk->rows, c->scroll);
            mua_thumb(c, s, mua_page_view(c), kk->rows, c->scroll);
        }
    } else if (((kind == 3 && !c->pop.hide) || kind == 2) && mua_page_keep(c) != NULL) {
        // a popover's or a dialog's body cut to its room: a fade toward the
        // card at each edge its rows run on past, inside the card's own edge
        int in = moy_ui_modal_band(c->fs, c->cls)
                 - (c->cls ? mua_kmetric(MOY_UI_K_GROUP, MOY_UI_M_GROUP_PAD)
                           : mua_kmetric(MOY_UI_K_ROW, MOY_UI_M_ROW_PAD)) * c->fs;
        in = in < c->fs ? c->fs - in : 0;
        moy_ui_box_t v = {(int16_t)(c->page.x + in), c->page.y, (int16_t)(c->page.w - 2 * in), c->page.h};
        mua_edge_fades(c, s, v, mua_page_keep(c)->rows, c->scroll, MOY_UI_FADE_CARD, 1,
                       FADE_H * c->fs);
    }
    mua_page_close(c, s);
    if (kind >= 2 && c->fl.susp) {
        c->fl.susp--;
    }
    int took = c->y;
    moy_ui_nest_t *n = &c->nest[--c->n_nest];
    c->page = n->page;
    c->wide_x = n->wide_x;
    c->wide_w = n->wide_w;
    c->y = (int16_t)(n->y + (kind == 1 ? n->used : 0));
    c->scroll = n->scroll;
    c->page_keep = n->keep;
    c->page_stop = n->stop;
    return took;
}

int32_t moy_ui_api_scroll(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_span_t id,
                          const moy_ui_over_t *o) {
    o = mua_over(o);
    if (id.n == 0) {
        mua_nest_close(c, s, 1);
        return 0;
    }
    if (c->n_nest >= MOY_UI_API_NEST) {
        return MOY_UI_API_DEEP;
    }
    mua_group_close(c, s);
    moy_ui_box_t b;
    int used = 0;
    int placed = c->has_at;
    if (c->has_at) {
        b = c->at;
        c->has_at = 0;
    } else {
        int top = c->page.y + c->y - c->scroll;
        int bottom = c->page.y + c->page.h;
        b = (moy_ui_box_t){c->page.x, (int16_t)top, c->page.w,
                           (int16_t)(bottom > top ? bottom - top : 0)};
        used = b.h;
    }
    mua_nest_open(c, 1, mua_hash(id.p, id.n, SCROLL_SALT), b, used,
                  (o->nav == 0 ? STOP_NAV_OFF : 0) | (placed ? STOP_AT : 0), o);
    return 0;
}

int32_t moy_ui_api_scroll_y(const moy_ui_ctx_t *c, moy_ui_span_t id) {
    if (c == NULL || id.n == 0) {
        return 0;
    }
    const moy_ui_keep_t *k = mua_keep_of((moy_ui_ctx_t *)c, mua_hash(id.p, id.n, SCROLL_SALT));
    return k != NULL ? k->scroll : 0;
}

int32_t moy_ui_api_scroll_rows(const moy_ui_ctx_t *c, moy_ui_span_t id) {
    if (c == NULL || id.n == 0) {
        return 0;
    }
    const moy_ui_keep_t *k = mua_keep_of((moy_ui_ctx_t *)c, mua_hash(id.p, id.n, SCROLL_SALT));
    return k != NULL ? k->rows : 0;
}

void moy_ui_api_scroll_to(moy_ui_ctx_t *c, moy_ui_span_t id, int32_t y) {
    if (c == NULL || id.n == 0) {
        return;
    }
    if (y < 0) {
        y = 0;
    }
    if (y > 32767) {
        y = 32767;
    }
    uint32_t rid = mua_hash(id.p, id.n, SCROLL_SALT);
    moy_ui_keep_t *k = mua_keep_of(c, rid);
    if (k == NULL) {
        if (y == 0) {
            return;                     // a fresh scroll region already opens at 0 (keep page_new = 1)
        }
        k = mua_keep(c, rid, MOY_UI_KEEP_PAGE);
    }
    if (k == NULL) {
        return;
    }
    moy_ui_scroll_stop(&k->sc);
    k->scroll = y;
    k->kd &= (uint8_t)~MOY_UI_KD_DRAWN;
    c->moved = 1;
}

int32_t moy_ui_api_cells(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_span_t id,
                         const moy_ui_cells_t *q, int32_t cur, const moy_ui_over_t *o, int *picked) {
    o = mua_over(o);
    *picked = 0;
    int count = q->count, cols = q->cols, side = q->side, gap = q->gap;
    if (count < 1) {
        count = 1;
    }
    if (cols < 1 || cols > count) {
        cols = count;
    }
    if (side < 1) {
        side = 1;
    }
    int rows = (count + cols - 1) / cols, h = q->h > 0 ? q->h : side;
    int stacked;
    moy_ui_box_t b = mua_place(c, rows * h, &stacked);
    if (!stacked) {
        // placed: the rows as tall as the box holds them, at most `h` (a square stays one)
        int fit = b.h / rows > 1 ? b.h / rows : 1;
        side = q->h <= 0 && fit < side ? fit : side;
        h = fit < h ? fit : h;
        gap = 2 * gap < h ? gap : h / 4;
    }
    moy_ui_cells_t at = *q;
    at.count = count, at.cols = cols, at.side = side, at.h = h, at.gap = gap;
    // the cells centred across the room they were given
    int gw = cols * side;
    moy_ui_box_t g = {(int16_t)(b.x + (b.w > gw ? (b.w - gw) / 2 : 0)), b.y, (int16_t)gw,
                      (int16_t)(rows * h)};
    int i = moy_ui_cells_index(&at, cur);
    int r0 = i >= 0 ? i / cols : -1;
    // the arrows are its own while they move the current cell: up at the top row, down at the
    // last, go on to the next stop
    int flags = STOP_KEEP_LR | STOP_KEEP_UD | (r0 <= 0 ? STOP_AT_TOP : 0)
                | (r0 < 0 || r0 >= rows - 1 ? STOP_AT_END : 0);
    uint32_t pid = o->id.p != NULL ? mua_hash(o->id.p, o->id.n, 0) : mua_hash(id.p, id.n, 0);
    int st = o->disabled == 1 ? 0 : mua_stop(c, pid, g, flags, o->id.p != NULL ? o->id : id);
    if (st < 0) {
        st = 0;
    }
    if ((st & MOY_UI_ST_FOCUS) && (c->step_x || c->step_y)) {
        if (i < 0) {
            i = 0;
        } else {
            int x = i % cols + c->step_x, y = i / cols + c->step_y;
            x = x < 0 ? 0 : x >= cols ? cols - 1 : x;
            y = y < 0 ? 0 : y >= rows ? rows - 1 : y;
            i = y * cols + x < count ? y * cols + x : count - 1;
        }
        cur = moy_ui_cells_colour(&at, i);
    }
    if (st & MOY_UI_ST_ACTIVATED) {
        *picked = 1;            // Enter on it, or a tap on a cell: that cell
        if (c->tap_x != INT16_MIN) {
            int x = c->tap_x - g.x, y = c->tap_y - g.y;
            if (x >= 0 && y >= 0 && x / side < cols && y / h < rows
                && (y / h) * cols + x / side < count) {
                cur = moy_ui_cells_colour(&at, (y / h) * cols + x / side);
            } else {
                *picked = 0;
            }
        }
    }
    clip_t k;
    // its focus is the ring on the current cell, whatever mark= says of a ring round the stop
    int ring = (st & MOY_UI_ST_FOCUS) && moy_ui_sink_marks(s);
    mua_band_mark(c, b, stacked, 0);
    EACH_ROW(c, k, s, b, stacked, c->page) {
        mua_band(c, s, b, stacked);
        moy_ui_cells_draw(s, g.x, g.y, &at, cur, ring);
        mua_clip_out(&k);
    }
    return cur;
}
