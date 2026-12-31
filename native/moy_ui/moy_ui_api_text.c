// The public UI API's text view (ui.text_view): its lines, wrapped rows and
// marks drawn, and the queries an app asks of a view (moy_ui_api.h).

#include "moy_ui_api_int.h"

// -- ui.text_view ------------------------------------------------------------------------

static int16_t s_tones[6] = {-1, -1, -1, -1, -1, -1};

static void moy_ui_text_tones_w(const int16_t tones[6]) {
    memcpy(s_tones, tones, sizeof(s_tones));
}

void moy_ui_text_tones(const int16_t tones[6]) {
    moy_ui_text_tones_w(tones);
}

// Line i's rows at `cols` columns: its breaks into starts (the first
// TEXT_WRAP_ROWS of them), the count answered.
static int text_line_rows(uint32_t *starts, const moy_ui_lines_t *L, int32_t i, int wrap,
                          int cols, int sgr, const uint8_t **p, size_t *n) {
    *p = L->get(L->src, i, n);
    if (*p == NULL) {
        *n = 0;
        *p = (const uint8_t *)"";
    }
    if (!wrap) {
        starts[0] = 0;
        return 1;
    }
    return moy_ui_text_wrap(*p, *n, cols, sgr, starts, TEXT_WRAP_ROWS);
}

static int tone_of(int look, int tt) {
    static const uint8_t token[MOY_UI_TT_N] = {
        MOY_UI_T_INK, MOY_UI_T_VALUE, MOY_UI_T_INK, MOY_UI_T_INK, MOY_UI_T_INK_DIM,
        MOY_UI_T_INK_ACCENT, MOY_UI_T_VALUE, MOY_UI_T_DANGER, MOY_UI_T_INK_DIM,
    };
    if (tt < 6 && s_tones[tt] >= 0) {
        return s_tones[tt];
    }
    return moy_ui_token(look, token[tt]);
}

// The visual row line `line` starts on, where each line wraps at `cols`.
static int32_t text_row_of(uint32_t *starts, const moy_ui_lines_t *L, int32_t line, int cols,
                           int sgr) {
    int32_t row = 0;
    for (int32_t i = 0; i < line && i < L->n; i++) {
        const uint8_t *p;
        size_t n;
        row += text_line_rows(starts, L, i, 1, cols, sgr, &p, &n);
    }
    return row;
}

// The view's rows in box b through the pieces the frame draws. The view
// grounds all of b itself, so a floor rect inside b takes no page ground
// first; and pieces that stack into one band (the same columns, rows
// touching) clip as one, so a row that crosses from one into the next is
// laid out and drawn once.
static void text_paint(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t b, int32_t *v,
                       const moy_ui_trow_t *trows, int nrows, moy_ui_span_t err,
                       moy_ui_span_t find) {
    rc_t in = mua_rc_of(b);
    uint32_t bit = 1;
    for (int i = 0; i < c->fl.n; i++, bit <<= 1) {
        rc_t f = mua_rc_of(c->fl.box[i]);
        if (f.x0 >= in.x0 && f.y0 >= in.y0 && f.x1 <= in.x1 && f.y1 <= in.y1) {
            c->fl.pend &= ~bit;
        }
    }
    int32_t *st = ((moy_canvas_row_t *)s->dst)->st;
    rc_t q[4 + MOY_UI_API_FLOOR];
    int nq = 0;
    clip_t k;
    for (int ok = mua_clip_row(c, &k, s, b, 0, b); ok; ok = mua_clip_next(&k)) {
        if (k.c == NULL) {
            // no pieces: the one clip there is
            moy_ui_text_paint(NULL, s, v, trows, nrows, err, find, 1);
            continue;
        }
        rc_t p = {st[MOY_ST_CX0], st[MOY_ST_CY0], st[MOY_ST_CX1], st[MOY_ST_CY1]};
        rc_t bb = {in.x0 - st[MOY_ST_CAM_X], in.y0 - st[MOY_ST_CAM_Y], in.x1 - st[MOY_ST_CAM_X],
                   in.y1 - st[MOY_ST_CAM_Y]};
        if (!mua_rc_meets(p, bb)) {
            continue;                   // a piece beside the view (its mark's reach)
        }
        for (int i = 0; i < nq; i++) {
            if (q[i].x0 == p.x0 && q[i].x1 == p.x1 && q[i].y0 <= p.y1 && p.y0 <= q[i].y1) {
                // one band with p: p takes it in and looks again from the
                // first, grown
                p.y0 = p.y0 < q[i].y0 ? p.y0 : q[i].y0;
                p.y1 = p.y1 > q[i].y1 ? p.y1 : q[i].y1;
                q[i] = q[--nq];
                i = -1;
            }
        }
        if (nq < (int)(sizeof(q) / sizeof(q[0]))) {
            q[nq++] = p;
        }
    }
    if (nq == 0) {
        return;
    }
    int32_t saved[4];
    memcpy(saved, &st[MOY_ST_CX0], sizeof(saved));
    for (int i = 0; i < nq; i++) {
        st[MOY_ST_CX0] = q[i].x0;
        st[MOY_ST_CY0] = q[i].y0;
        st[MOY_ST_CX1] = q[i].x1;
        st[MOY_ST_CY1] = q[i].y1;
        moy_ui_text_paint(NULL, s, v, trows, nrows, err, find, 1);
    }
    memcpy(&st[MOY_ST_CX0], saved, sizeof(saved));
}

// A text view's paper (sheet `b`, corners `r`): its bands `mua_band` tall at
// its top and foot, through every piece of the frame they reach.
static void text_paper(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t b, int r,
                       int band) {
    int ci = moy_ui_token(s->look, MOY_UI_T_SURFACE);
    for (int i = 0; i < 2; i++) {
        moy_ui_box_t e = {b.x, (int16_t)(i ? b.y + b.h - band : b.y), b.w, (int16_t)band};
        clip_t k;
        EACH_ROW(c, k, s, e, 1, e) {
            moy_ui_paper(s, b, r, ci);
        }
    }
}

// The view's box: ui.at's, or `rows` rows `lh` tall of the page (the rest
// of it). *used the page's room it takes, *placed whether ui.at's.
static moy_ui_box_t view_box(moy_ui_ctx_t *c, const int32_t *opt, int lh, int *used,
                             int *placed) {
    moy_ui_box_t b;
    *used = 0;
    *placed = c->has_at;
    if (c->has_at) {
        b = c->at;
        c->has_at = 0;
    } else {
        int top = c->page.y + c->y - c->scroll, bottom = c->page.y + c->page.h;
        int h = opt[MOY_UI_TXO_ROWS] > 0 ? opt[MOY_UI_TXO_ROWS] * lh : bottom - top;
        b = (moy_ui_box_t){c->page.x, (int16_t)top, c->page.w, (int16_t)(h > 0 ? h : 0)};
        *used = b.h;
    }
    return b;
}

// Where `keys` and its rows (`content` tall, as the last frame left its
// scroll `k0`) run past box b, the view is a focus stop: the move its keys
// ask of its scroll this frame, in pixels -- the arrows' while it is
// focused, PgUp's and PgDn's where it is the key view focused, else the
// first drawn.
static int32_t view_keys(moy_ui_ctx_t *c, moy_ui_span_t id, const moy_ui_over_t *o,
                         moy_ui_box_t b, int placed, const moy_ui_keep_t *k0, int32_t content,
                         int lh, const int32_t *opt) {
    if (!opt[MOY_UI_TXO_KEYS] || content <= b.h) {
        return 0;
    }
    int32_t scroll = k0 != NULL ? k0->scroll : 0, most = content - b.h;
    int fl = STOP_KEEP_UD | STOP_QUIET | (scroll <= 0 ? STOP_AT_TOP : 0)
             | (scroll >= most ? STOP_AT_END : 0);
    c->at_last = (uint8_t)placed;
    uint32_t sid = mua_id_of(c, o, id);     // ui.focus names it as any stop
    int st = mua_stop(c, sid, b, fl, mua_name_of(o, id));
    int focused = st > 0 && (st & MOY_UI_ST_FOCUS);
    int place = c->kv_n < 0x7f ? ++c->kv_n : 0;
    if (st >= 0 && place && !(c->kv_next & 0x80) && (focused || c->kv_next == 0)) {
        c->kv_next = (uint8_t)(place | (focused ? 0x80 : 0));
    }
    int32_t move = focused ? c->step_y * lh : 0;
    if (c->page_y && place && c->kv == place) {
        move += c->page_y * (b.h - lh > lh ? b.h - lh : lh);
        c->keys = 1;
    }
    return move;
}

// The view's scroll `k` (the frame's `scroll`) aimed at `aim` (-1: none):
// a view's first frame (k0 NULL) or a frame with no time lands there,
// another glides there from the next frame, its pixels moved for it.
static void view_aim(moy_ui_ctx_t *c, moy_ui_keep_t *k, const moy_ui_keep_t *k0,
                     int32_t *scroll, int32_t aim, int32_t content, int h) {
    if (aim < 0 || aim == *scroll || (k->sc.flags & MOY_UI_SCROLL_DRAG)) {
        return;
    }
    if (k0 == NULL || c->in[MOY_UI_IN_DT] <= 0) {
        k->scroll = aim;
        moy_ui_scroll_land(&k->sc, &k->scroll);
        c->scroll = *scroll = aim;
        // the frame draws it at `aim`: the next frame's move starts there, and
        // a move this frame planned from the scroll it held is no longer its
        k->drawn = aim;
        k->kd &= (uint8_t)~MOY_UI_KD_HELD;
        if (mua_armed(c) && (c->sh.in_id == k->id || c->sh.id == k->id)) {
            moy_ui_api_shift_break(c);
        }
    } else {
        moy_ui_scroll_glide_to(&k->sc, *scroll, aim, 0, content, h);
    }
}

// The columns cut off at the left after `notches` of the wheel across from
// `left`: MOY_UI_WHEEL_COLS a notch, never past where the longest of the
// lines `L` shows its end in `cols` columns, nor before the first.
static int32_t view_pan(const moy_ui_lines_t *L, int32_t left, int32_t notches, int cols, int sgr) {
    int32_t most = 0;
    for (int32_t i = 0; i < L->n; i++) {
        size_t n = 0;
        const uint8_t *p = L->get(L->src, i, &n);
        int32_t k = p != NULL ? moy_ui_text_cols(p, (uint32_t)n, sgr) : 0;
        most = k > most ? k : most;
    }
    most -= cols;
    int32_t to = left + notches * MOY_UI_WHEEL_COLS;
    to = to > most ? most : to;
    return to < 0 ? 0 : to;
}

// A paragraph of a prose view: line `i` of L, and where it marks links
// (MOY_UI_LINK_OPEN ... MOY_UI_LINK_CLOSE) or inline code (MOY_UI_CODE_OPEN
// ... MOY_UI_CODE_CLOSE) its text with the marks taken out into `buf` (`cap`
// bytes) and every link's span after it, then every code span's: P->at and
// P->code pointing there, P->n and P->nc their counts. A paragraph whose
// text and spans pass `buf` shows as it is.
static int is_mark(uint8_t ch) {
    return ch == MOY_UI_LINK_OPEN || ch == MOY_UI_LINK_CLOSE || ch == MOY_UI_CODE_OPEN
           || ch == MOY_UI_CODE_CLOSE;
}

static moy_ui_span_t prose_para(const moy_ui_lines_t *L, int32_t i, uint8_t *buf, size_t cap,
                                moy_ui_plinks_t *P) {
    size_t n = 0;
    const uint8_t *p = L->get(L->src, i, &n);
    moy_ui_span_t t = {p != NULL ? p : (const uint8_t *)"", (uint16_t)(p != NULL ? n : 0)};
    P->n = P->nc = 0;
    if (buf == NULL || (memchr(t.p, MOY_UI_LINK_OPEN, t.n) == NULL
                        && memchr(t.p, MOY_UI_CODE_OPEN, t.n) == NULL)) {
        return t;
    }
    size_t marks = 0, links = 0, codes = 0;
    for (size_t k = 0; k < t.n; k++) {
        marks += is_mark(t.p[k]);
        links += t.p[k] == MOY_UI_LINK_OPEN;
        codes += t.p[k] == MOY_UI_CODE_OPEN;
    }
    size_t spans = (t.n - marks + 1) & ~(size_t)1;     // the spans' place, after the text
    if (spans + 4 * (links + codes) > cap) {
        return t;
    }
    uint16_t *at = (uint16_t *)(void *)(buf + spans), *code = at + 2 * links;
    P->at = at;
    P->code = code;
    size_t o = 0;
    int open = -1, copen = -1;
    for (size_t k = 0; k < t.n; k++) {
        uint8_t ch = t.p[k];
        if (ch == MOY_UI_LINK_OPEN) {
            open = (int)o;
        } else if (ch == MOY_UI_LINK_CLOSE) {
            if (open >= 0 && (size_t)open < o) {
                at[2 * P->n] = (uint16_t)open;
                at[2 * P->n + 1] = (uint16_t)o;
                P->n++;
            }
            open = -1;
        } else if (ch == MOY_UI_CODE_OPEN) {
            copen = (int)o;
        } else if (ch == MOY_UI_CODE_CLOSE) {
            if (copen >= 0 && (size_t)copen < o) {
                code[2 * P->nc] = (uint16_t)copen;
                code[2 * P->nc + 1] = (uint16_t)o;
                P->nc++;
            }
            copen = -1;
        } else {
            buf[o++] = ch;
        }
    }
    return (moy_ui_span_t){buf, (uint16_t)o};
}

// Whether a prose view's lines mark a link or inline code: its paragraphs
// then take the marks out into the row scratch (prose_para).
static int prose_marked(const moy_ui_lines_t *L) {
    for (int32_t i = 0; i < L->n; i++) {
        size_t n = 0;
        const uint8_t *p = L->get(L->src, i, &n);
        if (p != NULL && (memchr(p, MOY_UI_LINK_OPEN, n) != NULL || memchr(p, MOY_UI_CODE_OPEN, n) != NULL)) {
            return 1;
        }
    }
    return 0;
}

// The links a prose view's lines mark.
static int32_t prose_links(const moy_ui_lines_t *L) {
    int32_t got = 0;
    for (int32_t i = 0; i < L->n; i++) {
        size_t n = 0;
        const uint8_t *p = L->get(L->src, i, &n);
        for (size_t j = 0; p != NULL && j < n; j++) {
            got += p[j] == MOY_UI_LINK_OPEN;
        }
    }
    return got;
}

#define MOY_UI_LINK_NAME 48

// What a prose view's link stops share across its paragraphs: the view's
// key, its box, links and scroll, and what its links' stops answered -- the
// links lit (focused where focus draws, held: their count in the view, -1
// none) and the scroll the last link's Up or Down asks.
typedef struct {
    moy_ui_span_t id;
    moy_ui_box_t b;
    int32_t linked, content, scroll, most, lit_f, lit_p, lstep;
    int marks, lh, fs, gnd;
    moy_ui_tview_t *w;
    moy_ui_box_t box[MOY_UI_PROSE_LINKS];
} prose_stops_t;

// Link k's name, "KEY.N" (the view's key `id`, N its count in the whole
// view), into nm (MOY_UI_LINK_NAME bytes).
static moy_ui_span_t link_name(moy_ui_span_t id, int32_t k, uint8_t *nm) {
    size_t nn = id.n < MOY_UI_LINK_NAME - 12 ? id.n : MOY_UI_LINK_NAME - 12;
    memcpy(nm, id.p, nn);
    nm[nn++] = '.';
    char dg[11];
    int nd = 0;
    for (uint32_t v = (uint32_t)k; nd == 0 || v > 0; v /= 10) {
        dg[nd++] = (char)('0' + v % 10);
    }
    while (nd > 0) {
        nm[nn++] = (uint8_t)dg[--nd];
    }
    return (moy_ui_span_t){nm, (uint16_t)nn};
}

// Paragraph t's links P (the view's link `nk` its first), laid out at pb: a
// stop each where its first line lies, named "KEY.N", N its count in the
// whole view, so a link keeps its name however the view scrolls. Their
// boxes come MOY_UI_PROSE_LINKS at a time.
static void prose_stops(moy_ui_ctx_t *c, const moy_ui_sink_t *s, prose_stops_t *x,
                        moy_ui_box_t pb, moy_ui_span_t t, const moy_ui_plinks_t *P, int32_t nk) {
    for (int w0 = 0; w0 < P->n; w0 += MOY_UI_PROSE_LINKS) {
        moy_ui_plinks_t W = {P->at + 2 * w0, P->n - w0, {-1, -1}, x->box, NULL, 0};
        W.n = W.n > MOY_UI_PROSE_LINKS ? MOY_UI_PROSE_LINKS : W.n;
        moy_ui_prose_links(s, pb, t, MOY_UI_FONT_UI, 0, 0, 0, x->fs, x->gnd, 0, NULL, &W);
        for (int j = 0; j < W.n; j++) {
            int32_t k = nk + w0 + j;
            moy_ui_box_t lb = x->box[j];
            if (lb.h == 0) {
                continue;
            }
            uint8_t nm[MOY_UI_LINK_NAME];
            moy_ui_span_t name = link_name(x->id, k, nm);
            int fl = 0;
            if (k == x->linked - 1 && x->content > x->b.h) {
                fl = STOP_KEEP_UD | (x->scroll >= x->most ? STOP_AT_END : 0)
                     | (lb.y >= x->b.y ? STOP_AT_TOP : 0);
            }
            int st = mua_stop(c, mua_hash(name.p, name.n, c->scope), lb, fl, name);
            if (fl && st > 0 && (st & MOY_UI_ST_FOCUS)
                && ((c->step_y > 0 && !(fl & STOP_AT_END)) || (c->step_y < 0 && !(fl & STOP_AT_TOP)))) {
                x->lstep = c->step_y * x->lh;
            }
            // lit while held, or focused where focus draws (never under touch)
            if (st > 0 && (st & MOY_UI_ST_PRESSED)) {
                x->lit_p = k;
            }
            if (st > 0 && (st & MOY_UI_ST_FOCUS) && x->marks) {
                x->lit_f = k;
            }
            if (st > 0 && (st & MOY_UI_ST_ACTIVATED) && x->w != NULL) {
                x->w->link = k + 1;
            }
        }
    }
}

// MOY_UI_TXF_UI: the lines as paragraphs of prose in the ui face; a link a
// paragraph marks is a stop of its own ("KEY.N"), drawn as a link, lit while held or
// focused where focus draws, its activation the view's (moy_ui_api_text_link).
static int32_t text_prose(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_span_t id,
                          const moy_ui_lines_t *L, const int32_t *opt, const moy_ui_over_t *o,
                          int32_t out[2]) {
    int fs = c->fs, gnd = mua_ground_of(c), lh;
    moy_ui_span_t none = {(const uint8_t *)"", 0};
    moy_ui_box_t z = {0, 0, 0, 0};
    moy_ui_prose(s, z, none, MOY_UI_FONT_UI, 0, 0, 0, fs, gnd, 0, &lh);
    if (opt[MOY_UI_TXO_ROWS] < 0) {
        int32_t linked = prose_links(L);
        uint8_t *buf = prose_marked(L) ? (uint8_t *)moy_ui_text_scratch(c->inst) : NULL;
        size_t cap = MOY_UI_TEXT_ROWS * sizeof(moy_ui_trow_t);
        moy_ui_plinks_t P = {NULL, 0, {-1, -1}, NULL, NULL, 0};
        int pad = c->has_at ? 0
                  : ((c->grp_open && c->cls)
                         ? mua_kmetric(MOY_UI_K_GROUP, MOY_UI_M_GROUP_PAD) * fs
                         : TEXT_PAD * fs);
        int vpad = c->has_at ? 0 : (c->cls ? 8 : 4) * fs;
        int gap = lh / 2;
        int32_t rw = c->has_at ? c->at.w : c->page.w;
        if (!c->has_at && c->grp_open) {
            int32_t m[5];
            moy_ui_api_measure(c, s, MOY_UI_MEASURE_PROGRESS, none, NULL, m);
            if (m[2] > 0) {
                rw = m[2];
            }
        }
        moy_ui_box_t tb = {0, 0, (int16_t)(rw - 2 * pad > 1 ? rw - 2 * pad : 1), 0};
        int32_t content = 0;
        for (int32_t i = 0; i < L->n; i++) {
            moy_ui_span_t t = prose_para(L, i, buf, cap, &P);
            content += i ? gap : 0;
            content += moy_ui_prose(s, tb, t, MOY_UI_FONT_UI, 0, 0, 0, fs, gnd, 0, NULL);
        }
        if (content <= 0) {
            if (c->has_at) {
                c->has_at = 0;
            }
            return 0;
        }
        int stacked = 0;
        moy_ui_box_t b = mua_place(c, content + 2 * vpad, &stacked);
        if (stacked && c->grp_open) {
            clip_t kg;
            EACH_ROW(c, kg, s, b, stacked, c->page) {
                mua_band(c, s, b, stacked);
                mua_clip_out(&kg);
            }
        }
        tb.x = (int16_t)(b.x + pad);
        tb.w = (int16_t)(b.w - 2 * pad > 1 ? b.w - 2 * pad : 1);
        moy_ui_tview_t *w = moy_ui_text_view_of(c->inst, c, mua_hash(id.p, id.n, TEXT_SALT), 1);
        prose_stops_t x;
        memset(&x, 0, sizeof(x));
        x.id = id;
        x.b = c->page;
        x.linked = linked;
        x.content = content;
        x.lit_f = x.lit_p = -1;
        x.marks = moy_ui_sink_marks(s);
        x.lh = lh;
        x.fs = fs;
        x.gnd = gnd;
        x.w = w;
        if (linked) {
            int32_t y = b.y + vpad, nk = 0;
            for (int32_t i = 0; i < L->n; i++) {
                moy_ui_span_t t = prose_para(L, i, buf, cap, &P);
                int32_t ph = moy_ui_prose(s, tb, t, MOY_UI_FONT_UI, 0, 0, 0, fs, gnd, 0, NULL);
                if (P.n > 0) {
                    moy_ui_box_t pbx = tb;
                    pbx.y = (int16_t)y;
                    prose_stops(c, s, &x, pbx, t, &P, nk);
                }
                nk += P.n;
                y += ph + gap;
            }
        }
        clip_t kc;
        EACH_ROW(c, kc, s, b, stacked, c->page) {
            int32_t at_y = b.y + vpad, nk = 0;
            for (int32_t i = 0; i < L->n; i++) {
                moy_ui_span_t t = prose_para(L, i, buf, cap, &P);
                int32_t ph = moy_ui_prose(s, tb, t, MOY_UI_FONT_UI, 0, 0, 0, fs, gnd, 0, NULL);
                if (at_y + ph > c->page.y && at_y < c->page.y + c->page.h) {
                    moy_ui_box_t pb = tb;
                    pb.y = (int16_t)at_y;
                    P.lit[0] = x.lit_f >= nk && x.lit_f - nk < P.n ? (int)(x.lit_f - nk) : -1;
                    P.lit[1] = x.lit_p >= nk && x.lit_p - nk < P.n ? (int)(x.lit_p - nk) : -1;
                    moy_ui_prose_links(s, pb, t, MOY_UI_FONT_UI, 0, c->page.y, c->page.y + c->page.h,
                                       fs, gnd, 1, NULL, &P);
                }
                at_y += ph + gap;
                nk += P.n;
            }
        }
        out[0] = 0;
        out[1] = L->n;
        return 0;
    }
    int used, placed;
    moy_ui_box_t b = view_box(c, opt, lh, &used, &placed);
    if (mua_armed(c) && c->sh.in_id == mua_hash(id.p, id.n, TEXT_SALT) && c->fl.stage != 1) {
        moy_ui_api_shift_break(c);
    }
    // its links and code: the marks taken out into the instance's row scratch, which prose
    // leaves unused
    int32_t linked = prose_links(L);
    uint8_t *buf = prose_marked(L) ? (uint8_t *)moy_ui_text_scratch(c->inst) : NULL;
    size_t cap = MOY_UI_TEXT_ROWS * sizeof(moy_ui_trow_t);
    moy_ui_plinks_t P = {NULL, 0, {-1, -1}, NULL, NULL, 0};
    // MOY_UI_TXO_PAPER: the view on a part's well, in from the page's sides and clear of what
    // follows it, its paragraphs one under the next, its foot fading where they run on
    int well = opt[MOY_UI_TXO_PAPER] >= 0, desk = c->cls != 0;
    int pad = TEXT_PAD * fs, gap = lh / 2, in = 0;
    if (well) {
        int mx = desk ? 24 : 6 * fs;
        b.x = (int16_t)(b.x + mx);
        b.w = (int16_t)(b.w - 2 * mx);
        b.h = (int16_t)(b.h - (desk ? 8 : 4 * fs));
        pad = desk ? 8 : 6 * fs;
        gap = 0;
        in = pad / 2;
    }
    moy_ui_box_t tb = {(int16_t)(b.x + pad), 0, (int16_t)(b.w - 2 * pad), 0};
    uint32_t rid = mua_hash(id.p, id.n, TEXT_SALT);
    moy_ui_keep_t *k0 = mua_keep_of(c, rid);
    moy_ui_tview_t *w = moy_ui_text_view_of(c->inst, c, rid, 1);
    if (w != NULL && k0 == NULL) {
        memset(&w->gen, 0, sizeof(*w) - offsetof(moy_ui_tview_t, gen));
        moy_ui_text_reset(&w->t);
    }
    // its height: its paragraphs' and the gaps between, kept against the gen
    int32_t gen = opt[MOY_UI_TXO_GEN], content = 0, top_y = -1;
    int32_t top = opt[MOY_UI_TXO_TOP];
    // (`alike`: at the size it was measured in)
    int same = c->alike && w != NULL && gen != 0 && w->gen == gen && w->cols == tb.w && w->n == L->n
               && top < 0;
    if (same) {
        content = w->total;
    } else {
        for (int32_t i = 0; i < L->n; i++) {
            moy_ui_span_t t = prose_para(L, i, buf, cap, &P);
            content += i ? gap : 0;
            if (i == top) {
                top_y = content;
            }
            content += moy_ui_prose(s, tb, t, MOY_UI_FONT_UI, 0, 0, 0, fs, gnd, 0, NULL);
        }
        content += 2 * in;
        if (w != NULL) {
            w->gen = gen;
            w->cols = tb.w;
            w->n = L->n;
            w->total = content;
        }
    }
    content = content > 32767 ? 32767 : content;
    int32_t was_b = k0 != NULL ? k0->rows : 0;
    int was_foot = k0 != NULL && was_b > 0 && k0->scroll >= was_b - b.h;
    // a view with links takes no keys of its own: its links are its stops
    int32_t step = linked ? 0 : view_keys(c, id, o, b, placed, k0, content, lh, opt);
    moy_ui_over_t og = *o;
    if (!og.has_gen) {
        og.has_gen = 1;
        og.gen = 0;
    }
    mua_nest_open(c, 1, rid, b, used, (o->nav == 0 ? STOP_NAV_OFF : 0) | (placed ? STOP_AT : 0),
                  &og);
    moy_ui_keep_t *k = mua_page_keep(c);
    int32_t scroll = c->scroll;
    if (k != NULL) {
        k->rh = (int16_t)lh;
        int32_t most = content - b.h, aim = -1;
        most = most < 0 ? 0 : most;
        if (step) {
            aim = scroll + step;
            aim = aim < 0 ? 0 : aim > most ? most : aim;
        } else if (top_y >= 0) {
            aim = top_y > most ? most : top_y;
        } else if (opt[MOY_UI_TXO_FOLLOW] && (k0 == NULL || (was_foot && content > was_b))
                   && scroll < most) {
            aim = most;
        }
        view_aim(c, k, k0, &scroll, aim, content, b.h);
    }
    if (mua_armed(c) && c->fl.stage == 1) {
        int dy = c->sh.in_id == rid ? c->sh.in_dy : 0;
        rc_t bare = mua_rc_of(b);           // the rows the move uncovered; else the view whole
        if (c->sh.in_id == rid) {
            mua_view_in_floor(c, c->sh.r.y + c->sh.r.h);
        }
        if (same && !linked && !well && c->sh.view != rid) {
            bare.y0 = dy < 0 ? bare.y1 + dy : bare.y0;
            bare.y1 = dy < 0 ? bare.y1 : bare.y0 + dy;
        }
        if (bare.y1 > bare.y0) {
            mua_floor_add(c, bare, 1);
        }
    }
    // its links, each a stop where its first line lies (the reveal scrolls the view to one off
    // it): lit while held, or focused where focus draws, activated the view's to answer. Only the
    // paragraphs the view shows lay their links out for stops, with the nearest that has links
    // past it on each side (mua_stop keeps of those the line nearest the view), so the stops
    // are bounded by the view, never by how many links the text holds. The last keeps Up and
    // Down while the view runs on past it: Down scrolls on to the view's end, and Up back until
    // the link shows again, before either leaves it
    prose_stops_t x;
    x.id = id;
    x.b = b;
    x.linked = linked;
    x.content = content;
    x.scroll = scroll;
    x.most = content - b.h > 0 ? content - b.h : 0;
    x.lit_f = x.lit_p = -1;
    x.lstep = 0;
    x.marks = moy_ui_sink_marks(s);
    x.lh = lh;
    x.fs = fs;
    x.gnd = gnd;
    x.w = w;
    if (linked) {
        // the link focus is on, wherever it lies (-1 none): it and the links on each side of it
        // take stops, the next a key steps onto
        int32_t kf = -1, nk = 0;
        for (int32_t i = 0; c->focus != 0 && kf < 0 && i < L->n; i++) {
            prose_para(L, i, buf, cap, &P);
            for (int j = 0; j < P.n && kf < 0; j++) {
                uint8_t nm[MOY_UI_LINK_NAME];
                moy_ui_span_t name = link_name(id, nk + j, nm);
                kf = mua_hash(name.p, name.n, c->scope) == c->focus ? nk + j : -1;
            }
            nk += P.n;
        }
        // the paragraphs with links that take stops: those the view shows, the nearest past it on
        // each side, and the focused link's with the nearest on each side of it; a paragraph
        // left out is the last before the next one taken, kept as `pb` until then
        int32_t y = b.y + in - scroll, pb = -1, pb_y = 0, pb_k = 0;
        int past = 0, due = 0;
        nk = 0;
        for (int32_t i = 0; i < L->n; i++) {
            moy_ui_span_t t = prose_para(L, i, buf, cap, &P);
            int32_t ph = moy_ui_prose(s, tb, t, MOY_UI_FONT_UI, 0, 0, 0, fs, gnd, 0, NULL);
            int n = P.n, below = y >= b.y + b.h, shows = !below && y + ph > b.y;
            int foc = kf >= nk && kf < nk + n;
            if (n > 0 && (shows || foc || due || (below && !past))) {
                moy_ui_box_t pbx = tb;
                if (pb >= 0 && !due) {
                    moy_ui_span_t tp = prose_para(L, pb, buf, cap, &P);
                    pbx.y = (int16_t)pb_y;
                    prose_stops(c, s, &x, pbx, tp, &P, pb_k);
                    t = prose_para(L, i, buf, cap, &P);
                }
                pb = -1;
                pbx.y = (int16_t)y;
                prose_stops(c, s, &x, pbx, t, &P, nk);
                due = foc;
                past |= below;
            } else if (n > 0) {
                pb = i;
                pb_y = y;
                pb_k = nk;
            }
            nk += n;
            y += ph + gap;
            if (past && !due && (kf < 0 || nk > kf)) {
                break;                          // no later link takes a stop
            }
        }
        if (pb >= 0 && !past && pb_y < b.y) {
            moy_ui_box_t pbx = tb;              // the last before the view, which showed none
            moy_ui_span_t tp = prose_para(L, pb, buf, cap, &P);
            pbx.y = (int16_t)pb_y;
            prose_stops(c, s, &x, pbx, tp, &P, pb_k);
        }
    }
    int32_t most = x.most;
    if (x.lstep && k != NULL) {
        int32_t aim = scroll + x.lstep;
        view_aim(c, k, k0, &scroll, aim < 0 ? 0 : aim > most ? most : aim, content, b.h);
    }
    // the paragraphs that show: the first, and where it starts, and the links before it
    int32_t first = 0, y = b.y + in - scroll, k_first = 0;
    for (; first < L->n; first++) {
        moy_ui_span_t t = prose_para(L, first, buf, cap, &P);
        int ph = moy_ui_prose(s, tb, t, MOY_UI_FONT_UI, 0, 0, 0, fs, gnd, 0, NULL);
        if (y + ph > b.y) {
            break;
        }
        y += ph + gap;
        k_first += P.n;
    }
    int shown = 0;
    clip_t kc;
    EACH_ROW(c, kc, s, b, 1, b) {        // its rows clipped to its box
        int32_t at_y = y, nk = k_first;
        shown = 0;
        if (well) {
            moy_ui_well(s, b, 0, -1, fs, desk);
        }
        for (int32_t i = first; i < L->n && at_y < b.y + b.h; i++, shown++) {
            moy_ui_span_t t = prose_para(L, i, buf, cap, &P);
            moy_ui_box_t pb = tb;
            pb.y = (int16_t)at_y;
            P.lit[0] = x.lit_f >= nk && x.lit_f - nk < P.n ? (int)(x.lit_f - nk) : -1;
            P.lit[1] = x.lit_p >= nk && x.lit_p - nk < P.n ? (int)(x.lit_p - nk) : -1;
            at_y += moy_ui_prose_links(s, pb, t, MOY_UI_FONT_UI, 0, b.y, b.y + b.h, fs, gnd, 1, NULL,
                                       &P)
                    + gap;
            nk += P.n;
        }
        if (well && content - scroll > b.h) {
            moy_ui_box_t f = {(int16_t)(b.x + 1), (int16_t)(b.y + b.h - 12 * fs), (int16_t)(b.w - 2),
                              (int16_t)(12 * fs - 1)};
            moy_ui_fade(s, f, MOY_UI_FADE_WELL, 0, fs, desk);
        }
    }
    out[0] = first < L->n ? first : 0;
    out[1] = shown;
    if (w != NULL) {
        w->wrap = 1;                    // no line to aim, reveal or hit: its rows are prose
        w->lh = 0;
        w->x = b.x;
        w->y = b.y;
        w->w = b.w;
        w->h = b.h;
        w->rows = 0;
    }
    c->y = (int16_t)content;
    if (k != NULL) {
        k->rows = content;
    }
    mua_nest_close(c, s, 1);
    return 0;
}

int32_t moy_ui_api_text_link(const moy_ui_ctx_t *c, moy_ui_span_t id) {
    moy_ui_tview_t *w = moy_ui_text_view_of(c->inst, c, mua_hash(id.p, id.n, TEXT_SALT), 0);
    if (w == NULL || w->link <= 0) {
        return -1;
    }
    int32_t k = w->link - 1;
    w->link = 0;
    return k;
}

uint32_t moy_ui_api_text_face(const moy_ui_sink_t *s, uint32_t font, int fs, int32_t out[3]) {
    moy_font_info_t fi;
    // the caller's font where it names a loaded one, outside a cart's code
    if (font == 0 || s->cart || !moy_font_info(font, &fi)) {
        font = moy_ui_font(s->cart, MOY_UI_FONT_MONO, &fi);
    }
    out[0] = (fi.w > 0 ? fi.w : 8) * fs;
    if (font != 0 && fi.first == 0) {
        out[1] = out[2] = fi.h * fs;
    } else {
        out[1] = 8 * fs;
        out[2] = ((fi.line > 0 ? fi.line : 8) + 2) * fs;
    }
    return font;
}

int32_t moy_ui_api_text_view(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_span_t id,
                             const moy_ui_lines_t *L, const int32_t *opt,
                             const moy_ui_span_t *marks, const moy_ui_over_t *o,
                             int32_t out[2]) {
    o = mua_over(o);
    out[0] = out[1] = 0;
    moy_ui_trow_t *trows = moy_ui_text_scratch(c->inst);
    uint32_t *starts = moy_ui_text_breaks(c->inst);
    if (c->n_nest >= MOY_UI_API_NEST) {
        return MOY_UI_API_DEEP;
    }
    if (id.n == 0 || trows == NULL) {
        return 0;
    }
    if (!(opt[MOY_UI_TXO_FACE] == MOY_UI_TXF_UI && opt[MOY_UI_TXO_ROWS] < 0)) {
        mua_group_close(c, s);
    }
    if (opt[MOY_UI_TXO_FACE] == MOY_UI_TXF_UI) {
        return text_prose(c, s, id, L, opt, o, out);
    }
    int fs = c->fs;
    int32_t m[3];
    uint32_t font = moy_ui_api_text_face(s, (uint32_t)opt[MOY_UI_TXO_FONT], fs, m);
    int cell = m[0], th = m[1], lh = m[2];
    int used, placed;
    moy_ui_box_t b = view_box(c, opt, lh, &used, &placed);
    if (mua_armed(c) && c->sh.in_id == mua_hash(id.p, id.n, TEXT_SALT) && c->fl.stage != 1) {
        moy_ui_api_shift_break(c);      // planned inside a page this pass did not draw round it
    }
    int pad = TEXT_PAD * fs;
    if (opt[MOY_UI_TXO_PAPER] >= 0) {
        // its paper: the bands above and under the rows drawn through the
        // frame's pieces, so a frame that keeps them draws neither
        int r = opt[MOY_UI_TXO_PAPER], band = r > pad ? r : pad;
        if (2 * band < b.h) {
            moy_ui_box_t sheet = b;
            b.y = (int16_t)(b.y + band);
            b.h = (int16_t)(b.h - 2 * band);
            mua_floor_late(c, mua_hash(id.p, id.n, TEXT_SALT), STOP_PAGE, 0, b, sheet);
            text_paper(c, s, sheet, r, band);
        }
    }
    int wrap = opt[MOY_UI_TXO_WRAP] != 0, syn = opt[MOY_UI_TXO_SYNTAX];
    int sgr = syn == MOY_UI_SYN_SGR;
    int gc = 0;
    if (opt[MOY_UI_TXO_GUTTER]) {
        for (int32_t n = L->n > 0 ? L->n : 1; n > 0; n /= 10) {
            gc++;
        }
        gc++;
    }
    // a cut line runs on to the view's right edge, where it fades; a
    // wrapped one breaks the inset in from it
    int cols = (b.w - (wrap ? 2 : 1) * pad - gc * cell) / (cell > 0 ? cell : 1);
    cols = cols < 1 ? 1 : cols;
    uint32_t rid = mua_hash(id.p, id.n, TEXT_SALT);
    moy_ui_keep_t *k0 = mua_keep_of(c, rid);
    // the view's record: a view new to the context starts a fresh one
    moy_ui_tview_t *w = moy_ui_text_view_of(c->inst, c, rid, 1);
    if (w != NULL && k0 == NULL) {
        memset(&w->gen, 0, sizeof(*w) - offsetof(moy_ui_tview_t, gen));
        moy_ui_text_reset(&w->t);
    }
    // its rows: a line each, or each line's wrapped rows (kept against the
    // caller's gen)
    int32_t gen = opt[MOY_UI_TXO_GEN];
    int32_t total = 0;
    if (!wrap) {
        total = L->n;
    } else if (w != NULL && gen != 0 && w->gen == gen && w->cols == cols && w->n == L->n) {
        total = w->total;
    } else {
        for (int32_t i = 0; i < L->n; i++) {
            const uint8_t *p;
            size_t n;
            total += text_line_rows(starts, L, i, 1, cols, sgr, &p, &n);
        }
        if (w != NULL) {
            w->gen = gen;
            w->cols = cols;
            w->n = L->n;
            w->total = total;
        }
    }
    if (w != NULL) {
        w->wrap = wrap;                 // a wrapped view's rows are its pass's to aim
        w->at_cols = cols;              // ...and moy_ui_api_text_reveal's to find
        w->sgr = sgr;
    }
    int32_t content = total * lh;
    content = content > 32767 ? 32767 : content;
    int32_t was_b = k0 != NULL ? k0->rows : 0;
    int was_foot = k0 != NULL && was_b > 0 && k0->scroll >= was_b - b.h;
    int32_t step = view_keys(c, id, o, b, placed, k0, content, lh, opt);
    // its rows are its own gens (the view's record): the region carries a
    // gen whatever the app gives, so its frames may move and draw rows
    moy_ui_over_t og = *o;
    if (!og.has_gen) {
        og.has_gen = 1;
        og.gen = 0;
    }
    mua_nest_open(c, 1, rid, b, used, (o->nav == 0 ? STOP_NAV_OFF : 0) | (placed ? STOP_AT : 0), &og);
    moy_ui_keep_t *k = mua_page_keep(c);
    int32_t scroll = c->scroll;
    if (k != NULL) {
        k->rh = (int16_t)lh;            // the wheel's step is its lines
        int32_t most = content - b.h;
        most = most < 0 ? 0 : most;
        int32_t aim_to = -1;
        if (step) {
            aim_to = scroll + step;
            aim_to = aim_to < 0 ? 0 : aim_to > most ? most : aim_to;
        } else if (opt[MOY_UI_TXO_TOP] >= 0) {
            int32_t row = wrap ? text_row_of(starts, L, opt[MOY_UI_TXO_TOP], cols, sgr)
                               : opt[MOY_UI_TXO_TOP];
            aim_to = row * lh;
            aim_to = aim_to > most ? most : aim_to;
        } else if (opt[MOY_UI_TXO_FOLLOW] && (k0 == NULL || (was_foot && content > was_b))
                   && scroll < most) {
            aim_to = most;              // a view that follows its foot starts there
        }
        // a host that lands it aims before its frame (moy_ui_api_text_aim)
        view_aim(c, k, k0, &scroll, aim_to, content, b.h);
    }
    // the rows R shows
    int32_t v[MOY_UI_TV_LEN];
    memset(v, 0, sizeof(v));
    v[MOY_UI_TV_X] = b.x;
    v[MOY_UI_TV_Y] = b.y;
    v[MOY_UI_TV_W] = b.w;
    v[MOY_UI_TV_H] = b.h;
    v[MOY_UI_TV_LH] = lh;
    v[MOY_UI_TV_CELL] = cell;
    v[MOY_UI_TV_TEXT_H] = th;
    v[MOY_UI_TV_FS] = fs;
    v[MOY_UI_TV_FONT] = (int32_t)font;
    v[MOY_UI_TV_TX] = b.x + pad;
    v[MOY_UI_TV_MARK] = opt[MOY_UI_TXO_MARK] ? b.x + TEXT_MARK * fs : -1;
    v[MOY_UI_TV_GUTTER] = gc;
    v[MOY_UI_TV_COLS] = cols;
    v[MOY_UI_TV_TOP] = scroll / lh;
    v[MOY_UI_TV_OFF] = scroll % lh;
    v[MOY_UI_TV_LEFT] = wrap || opt[MOY_UI_TXO_LEFT] < 0 ? 0 : opt[MOY_UI_TXO_LEFT];
    if (w != NULL) {
        w->pan = opt[MOY_UI_TXO_PAN] && !wrap;
        if (w->wheel_x && w->pan) {
            v[MOY_UI_TV_LEFT] = view_pan(L, v[MOY_UI_TV_LEFT], w->wheel_x, cols, sgr);
        }
        w->wheel_x = 0;
    }
    v[MOY_UI_TV_CARET_ROW] = opt[MOY_UI_TXO_CARET_LINE];
    v[MOY_UI_TV_CARET_COL] = opt[MOY_UI_TXO_CARET_COL];
    v[MOY_UI_TV_SEL_R0] = opt[MOY_UI_TXO_SEL_R0];
    v[MOY_UI_TV_SEL_C0] = opt[MOY_UI_TXO_SEL_C0];
    v[MOY_UI_TV_SEL_R1] = opt[MOY_UI_TXO_SEL_R1];
    v[MOY_UI_TV_SEL_C1] = opt[MOY_UI_TXO_SEL_C1];
    v[MOY_UI_TV_ERR_ROW] = opt[MOY_UI_TXO_ERR_LINE];
    v[MOY_UI_TV_FIND_CI] = opt[MOY_UI_TXO_FIND_CI] != 0;
    v[MOY_UI_TV_SYNTAX] = syn;
    v[MOY_UI_TV_FLAGS] = MOY_UI_TVF_GROUND | MOY_UI_TVF_CLIP | (wrap ? 0 : MOY_UI_TVF_FADE);
    v[MOY_UI_TV_LINES] = L->n;
    int look = s->look;
    int bg = opt[MOY_UI_TXO_BG] >= 0 ? moy_ui_token(look, opt[MOY_UI_TXO_BG]) : -1;
    v[MOY_UI_TV_BG] = bg >= 0 ? bg : moy_ui_token(look, MOY_UI_T_SURFACE);
    v[MOY_UI_TV_CARET] = moy_ui_token(look, MOY_UI_T_INK_ACCENT);
    v[MOY_UI_TV_SEL] = moy_ui_token(look, MOY_UI_T_HILITE);
    v[MOY_UI_TV_GUT] = moy_ui_token(look, MOY_UI_T_INK_DIM);
    v[MOY_UI_TV_GUT_CUR] = moy_ui_token(look, MOY_UI_T_INK);
    v[MOY_UI_TV_VALUE] = moy_ui_token(look, MOY_UI_T_VALUE);
    v[MOY_UI_TV_ERR] = moy_ui_token(look, MOY_UI_T_DANGER);
    for (int i = 0; i < MOY_UI_TT_N; i++) {
        v[MOY_UI_TV_TONE0 + i] = tone_of(look, i);
    }
    v[MOY_UI_TV_KEY] = (int32_t)(c->cls | (c->win << 1));
    if (w != NULL) {
        v[MOY_UI_TV_OVER_Y0] = w->over0;
        v[MOY_UI_TV_OVER_Y1] = w->over1;
        w->over0 = w->over1 = 0;
    }
    moy_ui_span_t none = {(const uint8_t *)"", 0};
    moy_ui_span_t err = marks != NULL && v[MOY_UI_TV_ERR_ROW] >= 0 ? marks[0] : none;
    moy_ui_span_t find = marks != NULL ? marks[1] : none;
    err = err.p == NULL ? none : err;
    find = find.p == NULL ? none : find;
    int nrows = moy_ui_text_rows(&v[0]);
    nrows = nrows < MOY_UI_TEXT_ROWS ? nrows : MOY_UI_TEXT_ROWS;
    int32_t top = v[MOY_UI_TV_TOP];
    if (!wrap) {
        for (int i = 0; i < nrows; i++) {
            moy_ui_trow_t *r = &trows[i];
            int32_t ln = top + i;
            r->ca = 0;
            r->a = 0;
            size_t n = 0;
            r->p = ln < L->n ? L->get(L->src, ln, &n) : NULL;
            r->line = ln;
            r->n = r->b = (uint32_t)n;
        }
        out[0] = top;
    } else {
        int32_t row = 0;
        int got = 0;
        out[0] = -1;
        for (int32_t i = 0; i < L->n && got < nrows; i++) {
            const uint8_t *p;
            size_t n;
            int m = text_line_rows(starts, L, i, 1, cols, sgr, &p, &n);
            if (row + m <= top) {
                row += m;
                continue;
            }
            for (int j = 0; j < m && got < nrows; j++, row++) {
                if (row < top) {
                    continue;
                }
                moy_ui_trow_t *r = &trows[got++];
                uint32_t a = j < TEXT_WRAP_ROWS ? starts[j] : (uint32_t)n;
                uint32_t e = j + 1 < m && j + 1 < TEXT_WRAP_ROWS ? starts[j + 1] : (uint32_t)n;
                r->p = p;
                r->n = (uint32_t)n;
                r->a = a;
                r->b = e;
                r->ca = moy_ui_text_cols(p, a, sgr);
                r->line = i;
                if (out[0] < 0) {
                    out[0] = i;
                }
            }
        }
        for (; got < nrows; got++) {
            trows[got].p = NULL;
            trows[got].line = -1;
        }
        out[0] = out[0] < 0 ? 0 : out[0];
    }
    out[1] = nrows;
    moy_ui_text_t *t = w != NULL ? &w->t : NULL;
    if (mua_armed(c) && c->fl.stage == 1) {
        if (c->sh.in_id == rid) {
            mua_view_in_floor(c, c->sh.r.y + c->sh.r.h);    // its move inside R
        }
        // a floor frame: the rows whose gen moved join the floor
        // the foot's fade, where the rows' height moved under it this frame
        if (!opt[MOY_UI_TXO_MARK] && content != was_b
            && (content > scroll + b.h || was_b > scroll + b.h)) {
            int fh = FADE_H * fs;
            mua_floor_add(c, (rc_t){b.x, b.y + b.h - fh, b.x + b.w, b.y + b.h}, 1);
        }
        int planned = t != NULL && moy_ui_text_plan(t, v, trows, nrows, err, find);
        if (!planned || c->sh.view == rid) {
            // no record to say which rows moved, or a move drawn as rows: all of them
            mua_floor_add(c, mua_rc_of(b), 1);
        } else {
            // each run of rows whose gen moved, one band
            for (int i = 0; i < nrows;) {
                if (!((t->floor[i >> 3] >> (i & 7)) & 1)) {
                    i++;
                    continue;
                }
                int j = i + 1;
                while (j < nrows && ((t->floor[j >> 3] >> (j & 7)) & 1)) {
                    j++;
                }
                int y = b.y + i * lh - v[MOY_UI_TV_OFF];
                rc_t q = {b.x, y, b.x + b.w, y + (j - i) * lh};
                if (mua_rc_cut(&q, mua_rc_of(b))) {
                    mua_floor_add(c, q, 1);     // (its rows cut at its box: its paper is R's)
                }
                i = j;
            }
        }
        if (c->fl.lost) {
            moy_ui_api_shift_break(c);  // a floor too broken up to hold: the pass draws whole
        }
    }
    int64_t was = moy_text_print_font_use(font);
    text_paint(c, s, b, v, trows, nrows, err, find);
    if (was >= 0) {
        moy_text_print_font_use((uint32_t)was);
    }
    if (t != NULL) {
        moy_ui_text_note(t, v, trows, nrows, err, find);
        // where its rows lay, for a hit test
        w->x = b.x;
        w->y = b.y;
        w->w = b.w;
        w->h = b.h;
        w->lh = lh;
        w->cell = cell;
        w->tx = b.x + pad + gc * cell;
        w->left = v[MOY_UI_TV_LEFT];
        w->off = v[MOY_UI_TV_OFF];
        w->rows = nrows;
        for (int i = 0; i < nrows; i++) {
            const moy_ui_trow_t *r = &trows[i];
            w->line[i] = r->line;
            w->ca[i] = r->p != NULL ? r->ca : 0;
            w->cb[i] = r->p == NULL ? 0 : !wrap ? -1
                       : r->ca + moy_ui_text_cols(r->p + r->a, r->b - r->a, sgr);
        }
    }
    // its rows' height, the scroll's range; an editor's view (`mark`) keeps
    // its caret's line in view, and its foot draws no fade over the code
    c->y = (int16_t)content;
    if (k != NULL) {
        k->rows = content;
    }
    c->no_foot = opt[MOY_UI_TXO_MARK] != 0;
    mua_nest_close(c, s, 1);
    c->no_foot = 0;
    return 0;
}

// -- a text view's queries -----------------------------------------------------------

int moy_ui_api_text_at(const moy_ui_ctx_t *c, moy_ui_span_t id, int px, int py,
                       int32_t out[2]) {
    out[0] = out[1] = 0;
    const moy_ui_tview_t *w =
        moy_ui_text_view_of(c->inst, c, mua_hash(id.p, id.n, TEXT_SALT), 0);
    if (w == NULL || w->lh <= 0 || px < w->x || px >= w->x + w->w || py < w->y
        || py >= w->y + w->h) {
        return 0;
    }
    int i = (py - w->y + w->off) / w->lh;
    if (i < 0 || i >= w->rows || w->line[i] < 0) {
        return 0;
    }
    int col = px < w->tx ? 0 : (px - w->tx) / (w->cell > 0 ? w->cell : 1);
    col += w->cb[i] < 0 ? w->left : w->ca[i];
    if (w->cb[i] >= 0 && col > w->cb[i]) {
        col = w->cb[i];
    }
    out[0] = w->line[i];
    out[1] = col;
    return 1;
}

int32_t moy_ui_api_text_left(const moy_ui_ctx_t *c, moy_ui_span_t id) {
    const moy_ui_tview_t *w =
        moy_ui_text_view_of(c->inst, c, mua_hash(id.p, id.n, TEXT_SALT), 0);
    return w != NULL && w->lh > 0 ? w->left : -1;
}

int moy_ui_api_text_aim(moy_ui_ctx_t *c, moy_ui_span_t id, int32_t line, int32_t lines) {
    uint32_t rid = mua_hash(id.p, id.n, TEXT_SALT);
    moy_ui_keep_t *k = mua_keep_of(c, rid);
    const moy_ui_tview_t *w = moy_ui_text_view_of(c->inst, c, rid, 0);
    if (k == NULL || w == NULL || w->wrap || w->lh <= 0 || w->h <= 0
        || (k->sc.flags & MOY_UI_SCROLL_DRAG)) {
        return 0;                       // its pass aims it (a wrapped view's rows are its pass's)
    }
    int32_t content = lines * w->lh;
    content = content > 32767 ? 32767 : content;
    int32_t most = content - w->h;
    most = most < 0 ? 0 : most;
    int32_t aim;
    if (line < 0) {
        // the foot, where the view stood at it and the lines grew
        if (!(k->rows > 0 && k->scroll >= k->rows - w->h) || content <= k->rows) {
            return 0;
        }
        aim = most;
    } else {
        aim = line * w->lh;
        aim = aim > most ? most : aim;
    }
    if (aim == k->scroll) {
        return 0;
    }
    k->rows = content;
    k->scroll = aim;
    k->over = 0;
    moy_ui_scroll_land(&k->sc, &k->scroll);
    return 1;
}

int moy_ui_api_text_reveal(moy_ui_ctx_t *c, moy_ui_span_t id, const moy_ui_lines_t *L,
                           int32_t line, int32_t col) {
    uint32_t rid = mua_hash(id.p, id.n, TEXT_SALT);
    moy_ui_keep_t *k = mua_keep_of(c, rid);
    const moy_ui_tview_t *w = moy_ui_text_view_of(c->inst, c, rid, 0);
    if (k == NULL || w == NULL || w->lh <= 0 || w->h <= 0 || line < 0
        || (k->sc.flags & MOY_UI_SCROLL_DRAG)) {
        return 0;                       // a view new to the context, or held by a finger
    }
    // the visual row (line, col) lies on, and the rows the lines make
    int32_t row = line, total = L->n;
    if (w->wrap) {
        uint32_t *starts = moy_ui_text_breaks(c->inst);
        if (starts == NULL) {
            return 0;
        }
        total = 0;
        for (int32_t i = 0; i < L->n; i++) {
            const uint8_t *p;
            size_t n;
            int m = text_line_rows(starts, L, i, 1, w->at_cols, w->sgr, &p, &n);
            if (i == line) {
                row = total;
                // the last of its rows that starts at or before the column
                for (int j = 1; col >= 0 && j < m && j < TEXT_WRAP_ROWS
                                && moy_ui_text_cols(p, starts[j], w->sgr) <= col; j++) {
                    row = total + j;
                }
            }
            total += m;
        }
    }
    int32_t content = total * w->lh;
    content = content > 32767 ? 32767 : content;
    int32_t most = content - w->h;
    most = most < 0 ? 0 : most;
    int32_t y0 = row * w->lh, aim = k->scroll;
    if (col < 0 || y0 < aim) {
        aim = y0;                       // its line's top, or a row above the view
    } else if (y0 + w->lh > aim + w->h) {
        aim = y0 + w->lh - w->h;        // a row under it: as far as it shows
    }
    aim = aim > most ? most : aim;
    aim = aim < 0 ? 0 : aim;
    if (aim == k->scroll) {
        return 0;
    }
    k->rows = content;
    k->scroll = aim;
    k->over = 0;
    moy_ui_scroll_land(&k->sc, &k->scroll);
    return 1;
}

void moy_ui_api_text_cover(const moy_ui_ctx_t *c, moy_ui_span_t id, int y0, int y1) {
    moy_ui_tview_t *w = moy_ui_text_view_of(c->inst, c,
                                            mua_hash(id.p, id.n, TEXT_SALT), 0);
    if (w == NULL || y1 <= y0) {
        return;
    }
    if (w->over1 <= w->over0) {
        w->over0 = y0;
        w->over1 = y1;
        return;
    }
    w->over0 = y0 < w->over0 ? y0 : w->over0;
    w->over1 = y1 > w->over1 ? y1 : w->over1;
}

