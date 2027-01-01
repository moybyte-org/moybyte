// The public UI API's shift frames and an app's host (moy_ui_api.h): the
// plan a shift frame draws, and the begin an app host makes in one call.

#include "moy_ui_api_int.h"

// -- shift frames (docs/history/scroll_and_text_2026-10.md §3.3) ---------------------------

int moy_ui_api_shift_plan(const moy_ui_ctx_t *c, int32_t out[8]) {
    out[0] = c->sh.r.x;
    out[1] = c->sh.r.y;
    out[2] = c->sh.r.w;
    out[3] = c->sh.r.h;
    out[4] = c->sh.dy;
    out[5] = c->sh.rows;
    out[6] = c->sh.pics;
    out[7] = c->sh.dlg ? c->dw.n : 0;
    return c->sh.plan;
}

void moy_ui_api_shift_arm(moy_ui_ctx_t *c) {
    if (c->sh.plan != MOY_UI_SHIFT_NONE) {
        c->fl.on = 1;
    }
}

int moy_ui_api_shift_drawn(const moy_ui_ctx_t *c, int *clean) {
    if (clean != NULL) {
        // a dialog over a held page leaves R (its card) its own where
        // nothing drew over it
        *clean = c->dlg.id ? c->dlg.held && !c->fl.top && !c->fl.mute : !c->fl.dirty;
    }
    if (!c->fl.on || c->fl.stage == 0) {
        return MOY_UI_SHIFT_NONE;
    }
    return c->sh.plan | (c->fl.unlike ? MOY_UI_SHIFT_WIDE : 0);
}

void moy_ui_api_shift_break(moy_ui_ctx_t *c) {
    c->fl.on = 0;
}

int moy_ui_api_shift_over(moy_ui_ctx_t *c, const int16_t b[4]) {
    rc_t q = {b[0], b[1], b[2], b[3]}, r = mua_rc_of(c->sh.r);
    if (!c->fl.on || c->sh.plan == MOY_UI_SHIFT_NONE || c->sh.in_id || c->sh.dlg || q.x0 < r.x0
        || q.x1 > r.x1 || q.y0 < r.y0 || q.y1 > r.y1) {
        return 0;
    }
    q.y0 += c->sh.dy;
    q.y1 += c->sh.dy;
    if (!mua_rc_cut(&q, r)) {
        return 1;                           // the move took it out of the region
    }
    if (c->fl.early) {
        mua_floor_add(c, q, 1);
    }
    if (c->sh.over.w > 0) {
        rc_t o = mua_rc_of(c->sh.over);
        q = (rc_t){q.x0 < o.x0 ? q.x0 : o.x0, q.y0 < o.y0 ? q.y0 : o.y0, q.x1 > o.x1 ? q.x1 : o.x1,
                   q.y1 > o.y1 ? q.y1 : o.y1};
    }
    c->sh.over = mua_box_of(q);
    return 1;
}

int moy_ui_api_floor(const moy_ui_ctx_t *c, int32_t *out, int cap) {
    if (!c->fl.on || c->fl.stage == 0) {
        return -1;
    }
    for (int i = 0; i < c->fl.n && i < cap; i++) {
        out[4 * i] = c->fl.box[i].x;
        out[4 * i + 1] = c->fl.box[i].y;
        out[4 * i + 2] = c->fl.box[i].w;
        out[4 * i + 3] = c->fl.box[i].h;
    }
    return c->fl.n;
}

int moy_ui_api_pop_box(const moy_ui_ctx_t *c, int32_t out[4]) {
    moy_ui_box_t b = c->tip_shown ? c->surface
                     : c->pop.id ? c->pop.card : (moy_ui_box_t){0, 0, 0, 0};
    out[0] = b.x;
    out[1] = b.y;
    out[2] = b.w;
    out[3] = b.h;
    return b.w > 0 && b.h > 0;
}

// Rows [y0, y1) join the `cap` bands at a (pairs y0, y1 in order, an empty
// pair unused): merged with the bands they meet or touch, and where all are
// taken, with the nearest.
static void band_add(int32_t *a, int cap, int32_t y0, int32_t y1) {
    int end = 2 * cap, i = 0;
    while (i < end && a[i + 1] > a[i] && a[i + 1] < y0) {
        i += 2;
    }
    if (i < end && a[i + 1] > a[i] && a[i] <= y1) {
        // it meets the band at i: grow that one, then fold the next ones in
        if (y0 < a[i]) {
            a[i] = y0;
        }
        if (y1 > a[i + 1]) {
            a[i + 1] = y1;
        }
        int j = i + 2;
        while (j < end && a[j + 1] > a[j] && a[j] <= a[i + 1]) {
            if (a[j + 1] > a[i + 1]) {
                a[i + 1] = a[j + 1];
            }
            j += 2;
        }
        int k = i + 2;
        for (; j < end; j += 2, k += 2) {
            a[k] = a[j];
            a[k + 1] = a[j + 1];
        }
        for (; k < end; k += 2) {
            a[k] = a[k + 1] = 0;
        }
        return;
    }
    if (a[end - 1] > a[end - 2]) {
        // every band taken: the rows join the band before or after them
        if (i >= end || (i > 0 && y0 - a[i - 1] <= a[i] - y1)) {
            i -= 2;
        }
        if (y0 < a[i]) {
            a[i] = y0;
        }
        if (y1 > a[i + 1]) {
            a[i + 1] = y1;
        }
        return;
    }
    // a free pair: the bands from i on move down one, and i takes the rows
    for (int k = end - 2; k > i; k -= 2) {
        a[k] = a[k - 2];
        a[k + 1] = a[k - 1];
    }
    a[i] = y0;
    a[i + 1] = y1;
}

void moy_ui_api_lag_note(const moy_ui_ctx_t *c, int32_t *hist, int slots, int bands,
                         int f, int kind) {
    if (slots <= 0 || bands <= 0 || f < 0) {
        return;
    }
    int32_t *h = hist + (f % slots) * MOY_UI_LAG_SLOT(bands);
    h[0] = f;
    h[1] = kind;
    for (int k = 2; k < MOY_UI_LAG_SLOT(bands); k++) {
        h[k] = 0;
    }
    if (kind == 0 || !c->fl.on) {
        return;                         // (a pass that broke its shift drew whole: no R)
    }
    // R: outside it the frame drew whole
    h[2] = c->sh.r.x;
    h[3] = c->sh.r.y;
    h[4] = c->sh.r.x + c->sh.r.w;
    h[5] = c->sh.r.y + c->sh.r.h;
    if (c->fl.stage == 0) {
        return;
    }
    for (int i = 0; i < c->fl.n; i++) {
        if (c->fl.box[i].h > 0) {
            band_add(h + 6, bands, c->fl.box[i].y, c->fl.box[i].y + c->fl.box[i].h);
        }
    }
}

int moy_ui_api_lag(const int32_t *hist, int slots, int bands, int f, int n, const int32_t r[4],
                   int32_t *out, int cap) {
    if (n > slots || cap <= 0) {
        return -1;
    }
    for (int k = 0; k < 2 * cap; k++) {
        out[k] = 0;
    }
    int stride = MOY_UI_LAG_SLOT(bands);
    for (int b = 1; b < n; b++) {
        int g = f - b;
        const int32_t *h = hist + (((g % slots) + slots) % slots) * stride;
        if (h[0] != g) {
            continue;                   // the page drew nothing that frame
        }
        if (h[1] != 1 || r[0] < h[2] || r[1] < h[3] || r[0] + r[2] > h[4]
            || r[1] + r[3] > h[5]) {
            return -1;                  // (a rows frame drew whole outside its R)
        }
        for (int k = 0; k < bands; k++) {
            if (h[7 + 2 * k] > h[6 + 2 * k]) {
                band_add(out, cap, h[6 + 2 * k], h[7 + 2 * k]);
            }
        }
    }
    int m = 0;
    while (m < cap && out[2 * m + 1] > out[2 * m]) {
        m++;
    }
    return m;
}

// -- an app's host (runtime/toolkit/ui_draw.py's AppHost) ------------------------------------

static int host_slot(const moy_ui_host_t *h, int back) {
    int i = h->ri - back;
    return i < 0 ? i + MOY_UI_HOST_RING : i;
}

// How many paints back the paint is whose pixels the buffer frame f draws
// into holds, `k` buffers presented in turn: k - 1, where the frames between
// were this host's paints, one after another, and that paint left the page
// whole; else -1.
static int host_held(const moy_ui_host_t *h, int f, int k) {
    if (k < 1 || k > h->rn) {
        return -1;
    }
    for (int b = 0; b < k; b++) {
        if (h->f[host_slot(h, b)] != f - 1 - b) {
            return -1;
        }
    }
    return h->whole[host_slot(h, k - 1)] ? k - 1 : -1;
}

// Whether what the console drew over the page after any of the last `n`
// paints meets rect x, y, w, h: a move of it out of those buffers would
// carry it.
static int host_over_meets(const moy_ui_host_t *h, int x, int y, int w, int ht, int n) {
    for (int b = 0; b < n && b < h->rn; b++) {
        int i = host_slot(h, b);
        const int32_t *o = h->over[i];
        if (h->over_on[i] && o[0] < x + w && x < o[0] + o[2] && o[1] < y + ht
            && y < o[1] + o[3]) {
            return 1;
        }
    }
    return 0;
}

// What the console drew over R after the passes whose pixels R keeps (the
// last `n` buffers' slots), where R does not move and the view inside it
// meets none of it: the floor draws it again (sh.over), and 1. 0 where it
// must draw whole.
static int host_over_floor(moy_ui_ctx_t *c, int ox, int oy, int n) {
    if (c->sh.dy || c->sh.dlg) {
        return 0;
    }
    rc_t u = {0, 0, 0, 0};
    int any = 0;
    for (int b = 0; b < n && b < c->host.rn; b++) {
        int i = host_slot(&c->host, b);
        const int32_t *o = c->host.over[i];
        if (!c->host.over_on[i] || o[2] <= 0 || o[3] <= 0) {
            continue;
        }
        rc_t q = {o[0] - ox, o[1] - oy, o[0] - ox + o[2], o[1] - oy + o[3]};
        if (c->sh.in_id && mua_rc_meets(q, mua_rc_of(c->sh.in))) {
            return 0;                   // (a view draws the rows its own record says)
        }
        if (!any) {
            u = q;
            any = 1;
            continue;
        }
        u.x0 = q.x0 < u.x0 ? q.x0 : u.x0;
        u.y0 = q.y0 < u.y0 ? q.y0 : u.y0;
        u.x1 = q.x1 > u.x1 ? q.x1 : u.x1;
        u.y1 = q.y1 > u.y1 ? q.y1 : u.y1;
    }
    if (!any || !mua_rc_cut(&u, mua_rc_of(c->sh.r))) {
        return any ? 1 : 0;
    }
    c->sh.over = (moy_ui_box_t){(int16_t)u.x0, (int16_t)u.y0, (int16_t)(u.x1 - u.x0),
                                (int16_t)(u.y1 - u.y0)};
    if (c->fl.early) {
        mua_floor_add(c, u, 1);             // begin's floor is the pass's: it joins it now
    }
    return 1;
}

// What a canvas says its copy costs, at the frame's font scale: a row's raster
// grows with it (larger letters), its copy does not.
static int copy_cost(const moy_ui_ctx_t *c, int cost) {
    return cost > 0 && c->fs > 1 ? cost / c->fs : cost;
}

// Whether moving region R (plan p) out of the last frame costs the canvas
// less than drawing what of R the floor does not: `cost` per mille of a
// plain row's raster each row it copies costs at font scale 1 (-1 unknown: it
// moves; copy_cost). A picture's rows cost more to draw than any copy, so a
// move that leaves one undrawn pays. A rows frame moves nothing (at most the
// bands the rows frames since drew, which a whole frame draws again too): it
// pays.
static int host_pays(int cost, const int32_t *p, int moves) {
    return cost < 0 || !moves || p[6] > 0 || p[5] * 1000 + cost * p[3] < 1000 * p[3];
}

// Whether moving the text view inside a still R (sh.in, by sh.in_dy) costs
// the canvas less than drawing every row of the view: the move copies the
// view's rows and leaves the band it uncovers and the two fades over the
// view to draw. -1 unknown: it moves.
static int view_pays(const moy_ui_ctx_t *c, int cost) {
    int dy = c->sh.in_dy < 0 ? -c->sh.in_dy : c->sh.in_dy, h = c->sh.in.h;
    int left = dy + 2 * FADE_H * c->fs;
    return cost < 0 || left * 1000 + cost * h < 1000 * h;
}

static void host_move(int32_t *hp, int x, int y, int w, int h, int dy) {
    int32_t *m = hp + MOY_UI_HP_MOVES + 5 * hp[MOY_UI_HP_N]++;
    m[0] = x;
    m[1] = y;
    m[2] = w;
    m[3] = h;
    m[4] = dy;
}

// `k` where a full screen's `k` buffers in turn each hold a paint of this host's, frame f to be
// painted on the oldest, with nothing over any; else 0.
static int host_turns(const moy_ui_host_t *h, int f, int k) {
    if (host_held(h, f, k) < 0) {
        return 0;
    }
    for (int b = 0; b < k; b++) {
        if (h->over_on[host_slot(h, b)]) {
            return 0;
        }
    }
    return k;
}

// The copy of (x0, y0)-(x1, y1) unmoved, where it holds any pixel.
static void host_move_rect(int32_t *hp, int ox, int oy, int x0, int y0, int x1, int y1) {
    if (x1 > x0 && y1 > y0) {
        host_move(hp, x0 + ox, y0 + oy, x1 - x0, y1 - y0, 0);
    }
}

// The shift frame the frame begun may be (docs/history/scroll_and_text_2026-10.md
// §3.3): the engine licenses it from the input it applied and the gens the
// last pass drew, the ring vouches that the frame before drew the page
// whole into the buffer the canvas's move reads, and the canvas moves that
// frame's pixels of the page's region R by the scroll's move; the pass then
// draws R's floor alone. Its moves into hp; the answer's MOY_UI_HB_* bits.
static int host_plan(moy_ui_ctx_t *c, const int32_t *pf, int32_t *hp) {
    moy_ui_host_t *h = &c->host;
    int32_t *p = hp + MOY_UI_HP_PLAN;
    int f = pf[MOY_UI_PF_FRAME], key = pf[MOY_UI_PF_KEY], w = pf[MOY_UI_PF_WIN];
    int same = hp[MOY_UI_HP_SAME], hh = hp[MOY_UI_HP_HOST];
    int ox = hp[MOY_UI_HP_OX], oy = hp[MOY_UI_HP_OY], cost = hp[MOY_UI_HP_COST];
    int again = h->again;
    h->again = 0;
    int i = h->ri, ok;
    cost = copy_cost(c, cost);
    if (w) {
        // the windowed WM's shown ring vouches for the buffer
        ok = w >= 2 && h->rn && h->whole[i] && (same & 2) && h->key[i] == key;
    } else {
        ok = (pf[MOY_UI_PF_ALONE] || pf[MOY_UI_PF_OVER]) && h->rn
             && hp[MOY_UI_HP_RETAINED] >= 1 && h->f[i] == f - 1 && (same & 3) == 3
             && h->whole[i] && h->key[i] == key;
    }
    // A pass that changed what it drew before the change (`again`) left the
    // last frame's page unlike the app's: this frame draws whole.
    if (!ok || again) {
        return 0;
    }
    // The engine's plan. A canvas whose copy costs about what the raster it
    // saves does draws the frame whole instead. A dialog's rows frame is the
    // host's to allow, and always pays: the frame it saves puts the page
    // under the dialog back too.
    if (moy_ui_api_shift_plan(c, p) == MOY_UI_SHIFT_NONE) {
        return 0;
    }
    if (c->sh.in_dy && c->sh.in_tv && !p[4] && !view_pays(c, cost)) {
        // R holds still and the text view draws its rows in place of its move
        c->sh.view = c->sh.in_id;
        c->sh.in_id = 0;
        c->sh.in_dy = 0;
        c->sh.plan = MOY_UI_SHIFT_ROWS;
        moy_ui_api_shift_plan(c, p);
    }
    int got = MOY_UI_HB_SHIFT;
    if (p[7]) {
        if (!(hh & MOY_UI_HH_HELD)) {
            return 0;
        }
        got |= MOY_UI_HB_HELD;
    } else if (!host_pays(cost, p, p[4] || c->sh.in_dy)) {
        return 0;
    }
    // Where the buffer this frame paints holds the page as the frames
    // RETAINED_FRAMES back left it -- the WM's word (3, a direct render's),
    // or this ring's on a full-screen tier -- a rows frame moves only the
    // band the rows frames since drew.
    int k = hp[MOY_UI_HP_RETAINED] > 0 ? hp[MOY_UI_HP_RETAINED] : 1;
    int lag = -1;
    if (!p[4] && !c->sh.in_dy && (w == 3 || (!w && k > 1 && host_held(h, f, k) == k - 1))) {
        int32_t band[2 * MOY_UI_HOST_BANDS * MOY_UI_HOST_HIST];
        lag = moy_ui_api_lag(h->hist, MOY_UI_HOST_HIST, MOY_UI_HOST_BANDS, f, k, p, band,
                             MOY_UI_HOST_BANDS * MOY_UI_HOST_HIST);
        for (int b = 0; b < lag; b++) {
            host_move(hp, p[0] + ox, band[2 * b] + oy, p[2], band[2 * b + 1] - band[2 * b], 0);
        }
    }
    if (!w && host_over_meets(h, p[0] + ox, p[1] + oy, p[2], p[3], k)
        && !host_over_floor(c, ox, oy, k)) {
        hp[MOY_UI_HP_N] = 0;
        return 0;
    }
    if (lag < 0 && c->sh.in_dy && !p[4]) {
        // R holds still around the view that moves inside it: what of R
        // lies outside the view comes over from the last frame's buffer,
        // the view's move bringing the rest
        rc_t r = {p[0], p[1], p[0] + p[2], p[1] + p[3]};
        rc_t v = mua_rc_of(c->sh.in);
        if (!mua_rc_cut(&v, r)) {
            v.x0 = v.x1 = r.x0;
            v.y0 = v.y1 = r.y0;
        }
        host_move_rect(hp, ox, oy, r.x0, r.y0, r.x1, v.y0);
        host_move_rect(hp, ox, oy, r.x0, v.y1, r.x1, r.y1);
        host_move_rect(hp, ox, oy, r.x0, v.y0, v.x0, v.y1);
        host_move_rect(hp, ox, oy, v.x1, v.y0, r.x1, v.y1);
    } else if (lag < 0) {
        host_move(hp, p[0] + ox, p[1] + oy, p[2], p[3], p[4]);
    }
    h->mv_dy = (int16_t)p[4];
    if (c->sh.in_dy) {
        // the table's move inside R, over R's copy
        host_move(hp, c->sh.in.x + ox, c->sh.in.y + oy, c->sh.in.w, c->sh.in.h, c->sh.in_dy);
        h->mv_dy = c->sh.in_dy;
    }
    // the floor draws over rows the move wrote
    return got | (lag != 0 ? MOY_UI_HB_FENCE : 0);
}

static int rep_dirs(uint32_t rw) {
    return ((rw & 0xFF) ? 1 : 0) | ((rw & 0xFF00) ? 2 : 0) | ((rw & 0xFF0000) ? 4 : 0)
           | ((rw >> 24) ? 8 : 0);
}

static void host_stood(moy_ui_ctx_t *c);

// What the buffer frame f draws into lacks of the page, `k` presented in turn: what each paint
// since its own changed, together, where all of them were this page alone on the glass.
static int host_lacks(moy_ui_host_t *h, int f, int k) {
    rc_t u = {0, 0, 0, 0};
    if (host_turns(h, f, k) != k) {
        return MOY_UI_LACKS_PAGE;
    }
    for (int b = 0; b < k; b++) {
        const int16_t *d = h->drew[host_slot(h, b)];
        if (!h->whole[host_slot(h, b)] || (b < k - 1 && d[2] < 0)) {
            return MOY_UI_LACKS_PAGE;
        }
        if (b == k - 1 || d[2] == 0) {
            continue;
        }
        const rc_t r = {d[0], d[1], d[0] + d[2], d[1] + d[3]};
        const int any = u.x1 > u.x0;
        u.x0 = any && u.x0 < r.x0 ? u.x0 : r.x0, u.y0 = any && u.y0 < r.y0 ? u.y0 : r.y0;
        u.x1 = any && u.x1 > r.x1 ? u.x1 : r.x1, u.y1 = any && u.y1 > r.y1 ? u.y1 : r.y1;
    }
    h->lack[0] = (int16_t)u.x0, h->lack[1] = (int16_t)u.y0;
    h->lack[2] = (int16_t)(u.x1 - u.x0), h->lack[3] = (int16_t)(u.y1 - u.y0);
    return u.x1 > u.x0 ? MOY_UI_LACKS_BOX : MOY_UI_LACKS_NOTHING;
}

int moy_ui_api_host_begin(moy_ui_ctx_t *c, int32_t *in, moy_ui_box_t surface, int flags,
                          int fs, const int32_t *pf, int32_t *hp) {
    moy_ui_host_t *h = &c->host;
    int f = pf[MOY_UI_PF_FRAME];
    if (c->dup != 0 && c->dup != c->dup_told) {
        return MOY_UI_HB_DUP;           // the host logs it (moy_ui_api_dup), then begins
    }
    // the frame begun last, as its pass left it: whether it left the page
    // whole, what was drawn over it after, its kind and its floor's bands
    int clean = 0;
    int drawn = moy_ui_api_shift_drawn(c, &clean);
    if (h->rn) {
        int i = h->ri;
        if (!clean) {
            h->whole[i] = 0;
        }
        h->over_on[i] = h->began1 && pf[MOY_UI_PF_OVER_F] == h->began1 - 1;
        if (h->over_on[i]) {
            memcpy(h->over[i], pf + MOY_UI_PF_OVER_X, sizeof(h->over[i]));
        }
        if (h->only_on || h->spot[2] > 0) {
            memcpy(h->drew[i], h->only_on ? h->only : h->spot, sizeof(h->drew[i]));
        } else {
            h->drew[i][2] = h->stand == 2 ? 0 : -1;
        }
    }
    if (h->began1) {
        moy_ui_api_lag_note(c, h->hist, MOY_UI_HOST_HIST, MOY_UI_HOST_BANDS, h->began1 - 1,
                            h->shifting && (drawn || clean) ? (h->dy ? 2 : 1) : 0);
    }
    if (h->stand == 1 && c->n_cur == 0) {
        host_stood(c);
    }
    h->stand = h->kept = h->only_on = 0;
    h->spot[2] = 0;
    const int takes = h->takes;
    h->takes = 0;
    if (takes && !(hp[MOY_UI_HP_SAME] & 2)) {
        h->rn = 0;                      // another theme: no buffer holds the page
    }
    h->within = 0;
    in[MOY_UI_IN_DT] = pf[MOY_UI_PF_DT];
    int settled = moy_ui_api_begin(c, in, surface, flags, fs);
    int tr = hp[MOY_UI_HP_TAP_ROW];
    c->tap_row = (uint8_t)(tr < 0 ? 0 : tr > 255 ? 255 : tr);
    mua_kept_begin(c, f, hp[MOY_UI_HP_RETAINED]);
    h->shifting = 0;
    h->dy = 0;
    h->mv_dy = 0;
    hp[MOY_UI_HP_N] = 0;
    int got = host_plan(c, pf, hp);
    h->turns = (uint8_t)((got & MOY_UI_HB_SHIFT) && !pf[MOY_UI_PF_WIN] ? host_turns(h, f, hp[MOY_UI_HP_RETAINED]) : 0);
    h->lacks = (int8_t)(!takes ? MOY_UI_LACKS_NONE : pf[MOY_UI_PF_ALONE] ? host_lacks(h, f, takes) : MOY_UI_LACKS_PAGE);
    // this frame's paint
    int i = h->ri + 1 >= MOY_UI_HOST_RING ? 0 : h->ri + 1;
    h->ri = (uint8_t)i;
    h->f[i] = f;
    h->key[i] = pf[MOY_UI_PF_KEY];
    h->whole[i] = takes ? pf[MOY_UI_PF_ALONE] != 0
                        : pf[MOY_UI_PF_ALONE] || pf[MOY_UI_PF_OVER] || pf[MOY_UI_PF_WIN];
    h->over_on[i] = 0;
    if (h->rn < MOY_UI_HOST_RING) {
        h->rn++;
    }
    h->began1 = f + 1;
    int moving = moy_ui_api_moving(c);
    if (settled) {
        got |= MOY_UI_HB_SETTLED;
    }
    if (moving) {
        got |= MOY_UI_HB_MOVING;
    }
    if ((in[MOY_UI_IN_BTNP] & 4) && (c->edge & MOY_UI_EDGE_UP)) {
        got |= MOY_UI_HB_EDGE;
    }
    // The directions this frame's steps took, where they moved nothing and
    // the page owes nothing: a held key's further steps that way are no
    // frame, until a frame begins otherwise.
    int d = (in[MOY_UI_IN_BTNP] & 15) | rep_dirs((uint32_t)in[MOY_UI_IN_REP]);
    hp[MOY_UI_HP_DEAD] = d && !(in[MOY_UI_IN_BTNP] & ~15) && !in[MOY_UI_IN_KEY]
                                 && !hp[MOY_UI_HP_TAP] && !in[MOY_UI_IN_WHEEL_X]
                                 && !in[MOY_UI_IN_WHEEL_Y] && settled && !c->moved && !moving
                             ? d : 0;
    in[MOY_UI_IN_BTN] = in[MOY_UI_IN_BTNP] = in[MOY_UI_IN_KEY] = 0;
    in[MOY_UI_IN_WHEEL_X] = in[MOY_UI_IN_WHEEL_Y] = 0;
    return got;
}

int moy_ui_api_host_arm(moy_ui_ctx_t *c) {
    moy_ui_host_t *h = &c->host;
    moy_ui_api_shift_arm(c);
    h->shifting = 1;
    h->dy = h->mv_dy;
    return h->dy;
}

void moy_ui_api_host_whole(moy_ui_ctx_t *c) {
    c->host.again = 1;
}

void moy_ui_api_host_stand(moy_ui_ctx_t *c) {
    c->host.stand = 1;
}

// Nothing the frame took but, maybe, a scroll shows on its page.
static int quiet(const moy_ui_ctx_t *c) {
    const int32_t *in = c->in;
    if (in[MOY_UI_IN_BTNP] || in[MOY_UI_IN_KEY] || in[MOY_UI_IN_REP] || in[MOY_UI_IN_KEYREP]
        || in[MOY_UI_IN_WHEEL_X] || in[MOY_UI_IN_WHEEL_Y] || (in[MOY_UI_IN_PTR] & MOY_UI_P_EDGE)
        || c->act || c->press || c->owed || c->sp_was || !c->alike) {
        return 0;
    }
    return c->settled || (c->idle && c->idle == c->idle_was);
}

int moy_ui_api_calm(const moy_ui_ctx_t *c) {
    return !moy_ui_api_robbed(c) && quiet(c) && !c->moved && !moy_ui_api_moving(c) && !moy_ui_api_owes(c);
}

int moy_ui_api_marked(const moy_ui_ctx_t *c, int32_t r[4]) {
    const int32_t *in = c->in;
    int p = in[MOY_UI_IN_PTR], live = p & MOY_UI_P_LIVE;
    if (!c->host.kept || c->host.drew_over || c->owed || c->sp_was || !c->alike || c->modal || c->pop.prev.w > 0 || c->pop.gone
        || c->step_x || c->step_y || c->tab_step || moy_ui_api_moving(c)
        || in[MOY_UI_IN_BTNP] || in[MOY_UI_IN_KEY] || in[MOY_UI_IN_REP] || in[MOY_UI_IN_KEYREP]
        || in[MOY_UI_IN_WHEEL_X] || in[MOY_UI_IN_WHEEL_Y] || (p & MOY_UI_P_MIDDLE)) {
        return -1;
    }
    for (int i = 0; i < mua_kept_n(c); i++) {
        const moy_ui_keep_t *k = mua_kept(c, i);
        if (k->id != 0 && k->scroll != k->drawn) {
            return -1;
        }
    }
    int shown = moy_ui_marks_shown() && moy_ui_input() != MOY_UI_INPUT_TOUCH, any = 0;
    int tips = c->cls && live && !(p & MOY_UI_P_HELD) && moy_ui_input() != MOY_UI_INPUT_TOUCH;
    int m = mua_mark_room(c), cast = 8 * c->fs;     // a mark's reach, or a lifted card's shadow
    m = m > cast ? m : cast;
    rc_t u = {0, 0, 0, 0};
    for (int i = 0; i < c->n_prev; i++) {
        const moy_ui_stop_t *q = &c->prev[i];
        if (q->flags & STOP_PAGE) {
            continue;
        }
        int st = q->st & (shown ? MARKS : MARKS & ~MOY_UI_ST_FOCUS);
        if (!st && q->id != c->press && q->id != c->act && !(shown && q->id == c->focus)
            && !(live && mua_inside(q->b, in[MOY_UI_IN_X], in[MOY_UI_IN_Y]))) {
            continue;
        }
        if (tips) {
            return -1;                  // a resting mouse's tooltip lies past its stop
        }
        rc_t b = {q->b.x - m, q->b.y - m, q->b.x + q->b.w + m, q->b.y + q->b.h + m};
        if (!any++) {
            u = b;
        } else {
            u.x0 = b.x0 < u.x0 ? b.x0 : u.x0;
            u.y0 = b.y0 < u.y0 ? b.y0 : u.y0;
            u.x1 = b.x1 > u.x1 ? b.x1 : u.x1;
            u.y1 = b.y1 > u.y1 ? b.y1 : u.y1;
        }
    }
    r[0] = u.x0;
    r[1] = u.y0;
    r[2] = u.x1 - u.x0;
    r[3] = u.y1 - u.y0;
    return any != 0;
}

int moy_ui_api_shifts(const moy_ui_ctx_t *c) {
    return c->fl.on && !c->sh.dlg && c->sh.plan != MOY_UI_SHIFT_NONE;
}

int moy_ui_api_scrolled(moy_ui_ctx_t *c, moy_ui_box_t *box) {
    moy_ui_host_t *h = &c->host;
    if ((!h->kept && !h->turns) || !moy_ui_api_shifts(c) || !quiet(c)) {
        return 0;
    }
    *box = c->sh.r;
    if (h->kept) {
        return 1;
    }
    const int16_t r[4] = {box->x, box->y, box->w, box->h};
    int on = h->round1 == h->began1 - 1 && memcmp(r, h->round, sizeof(r)) == 0;
    h->rounds = (uint8_t)(!on ? 1 : h->rounds < h->turns ? h->rounds + 1 : h->rounds);
    h->round1 = h->began1;
    memcpy(h->round, r, sizeof(r));
    return h->rounds >= h->turns;
}

// The frame begun last let its page stand and no pass of it drew the page:
// what the frame before left stands in its place.
static void host_stood(moy_ui_ctx_t *c) {
    memcpy(c->cur, c->prev, c->n_prev * sizeof(moy_ui_stop_t));
    c->n_cur = c->n_prev;
    memcpy(c->cap_cur, c->cap_prev, c->n_cap_prev * sizeof(moy_ui_cap_t));
    c->n_cap_cur = c->n_cap_prev;
    c->pieced |= c->pieced >> 1;
    memcpy(c->bey_ids, c->bey_was, sizeof(c->bey_ids));
    c->twin_cur = c->twin_prev;
    for (int i = 0; i < mua_kept_n(c); i++) {
        if (mua_kept(c, i)->id) {
            mua_kept(c, i)->seen |= MOY_UI_SEEN_NOW;
        }
    }
}

void moy_ui_api_host_rest(moy_ui_ctx_t *c) {
    c->host.stand = 2;
    host_stood(c);
    memcpy(c->page_title, c->title_was, sizeof(c->page_title));
    c->way_on = c->way_was;
}

void moy_ui_api_host_kept(moy_ui_ctx_t *c) {
    c->host.kept = 1;
}

void moy_ui_api_host_spot(moy_ui_ctx_t *c, const int32_t r[4]) {
    for (int i = 0; i < 4; i++) {
        c->host.spot[i] = (int16_t)r[i];
    }
}

void moy_ui_api_host_takes(moy_ui_ctx_t *c, int k) {
    c->host.takes = (uint8_t)(k > 0 && k <= MOY_UI_HOST_RING ? k : 0);
}

int moy_ui_api_host_lacks(const moy_ui_ctx_t *c, int32_t r[4]) {
    for (int i = 0; i < 4; i++) {
        r[i] = c->host.lack[i];
    }
    return c->host.lacks;
}

void moy_ui_api_host_only(moy_ui_ctx_t *c, const int32_t r[4]) {
    for (int i = 0; i < 4; i++) {
        c->host.only[i] = (int16_t)r[i];
    }
    c->host.only_on = 1;
}

void moy_ui_api_host_within(moy_ui_ctx_t *c) {
    c->host.within = 1;
}

int moy_ui_api_floor_box(const moy_ui_ctx_t *c, int32_t out[4]) {
    if (!c->fl.on || c->fl.stage == 0 || c->fl.n == 0) {
        return 0;
    }
    rc_t u = mua_rc_of(c->fl.box[0]);
    for (int i = 1; i < c->fl.n; i++) {
        rc_t f = mua_rc_of(c->fl.box[i]);
        u.x0 = f.x0 < u.x0 ? f.x0 : u.x0;
        u.y0 = f.y0 < u.y0 ? f.y0 : u.y0;
        u.x1 = f.x1 > u.x1 ? f.x1 : u.x1;
        u.y1 = f.y1 > u.y1 ? f.y1 : u.y1;
    }
    out[0] = u.x0;
    out[1] = u.y0;
    out[2] = u.x1 - u.x0;
    out[3] = u.y1 - u.y0;
    return 1;
}

// The innermost page this frame drew that holds R's page stop, where it
// drew under the gen it drew under the last frame, still, with no picture
// of no gen; NULL otherwise.
static const moy_ui_keep_t *holder_now(const moy_ui_ctx_t *c) {
    int ri = -1;
    for (int i = 0; i < c->n_cur; i++) {
        if (c->cur[i].id == c->sh.id && (c->cur[i].flags & STOP_PAGE)) {
            ri = i;
            break;
        }
    }
    const moy_ui_keep_t *got = NULL;
    int32_t area = 0;
    for (int i = 0; ri >= 0 && i < mua_kept_n(c); i++) {
        const moy_ui_keep_t *k = mua_kept(c, i);
        if (k->id == 0 || k->id == c->sh.id || !(k->kd & MOY_UI_KD_PAGE) || k->s0 < 1
            || ri < k->s0 || ri >= k->s0 + k->sn || k->s0 - 1 >= c->n_cur
            || c->cur[k->s0 - 1].id != k->id) {
            continue;
        }
        int32_t a = (int32_t)c->cur[k->s0 - 1].b.w * c->cur[k->s0 - 1].b.h;
        if (got == NULL || a < area) {
            got = k;
            area = a;
        }
    }
    if (got == NULL || (got->kd & (MOY_UI_KD_DRAWN | MOY_UI_KD_HELD | MOY_UI_KD_BAD
                                   | MOY_UI_KD_TABLE))
                           != (MOY_UI_KD_DRAWN | MOY_UI_KD_HELD)) {
        return NULL;
    }
    return got;
}

int moy_ui_api_change_box(const moy_ui_ctx_t *c, int32_t out[8]) {
    if (c->host.stand == 2 && c->host.spot[2] <= 0) {
        memset(out, 0, 6 * sizeof *out);        // nothing, anywhere on its canvas
        out[6] = out[7] = INT16_MAX;
        return 1;
    }
    if (c->host.spot[2] > 0) {
        const int16_t *s = c->host.spot;
        out[0] = s[0], out[1] = s[1], out[2] = s[0] + s[2], out[3] = s[1] + s[3];
        out[4] = out[5] = 0, out[6] = out[7] = INT16_MAX;
        return 1;
    }
    if (!c->fl.on || c->fl.stage == 0 || c->sh.plan == MOY_UI_SHIFT_NONE) {
        return 0;
    }
    rc_t u = {0, 0, 0, 0};
    int any = 0;
    for (int i = 0; i <= c->fl.n + 1; i++) {
        rc_t f;
        if (i < c->fl.n) {
            f = mua_rc_of(c->fl.box[i]);
        } else if (i == c->fl.n && c->sh.dy) {
            f = mua_rc_of(c->sh.r);         // the region moved
        } else if (i == c->fl.n + 1 && c->sh.in_dy) {
            f = mua_rc_of(c->sh.in);        // ...and the view moved inside it
        } else {
            continue;
        }
        if (f.x1 <= f.x0 || f.y1 <= f.y0) {
            continue;
        }
        if (!any) {
            u = f;
            any = 1;
            continue;
        }
        u.x0 = f.x0 < u.x0 ? f.x0 : u.x0;
        u.y0 = f.y0 < u.y0 ? f.y0 : u.y0;
        u.x1 = f.x1 > u.x1 ? f.x1 : u.x1;
        u.y1 = f.y1 > u.y1 ? f.y1 : u.y1;
    }
    out[0] = u.x0;
    out[1] = u.y0;
    out[2] = u.x1;
    out[3] = u.y1;
    // a dialog's rows frame draws through its floor alone; any other draws
    // what lies outside R whole, which the page holding R drew as it did
    // where it held its gen (the app's word that what it shows is the same)
    rc_t r = mua_rc_of(c->sh.dlg ? c->surface : c->sh.r);
    const moy_ui_keep_t *h = c->sh.dlg ? NULL : holder_now(c);
    if (h != NULL) {
        r = mua_rc_of(c->cur[h->s0 - 1].b);
    }
    out[4] = r.x0;
    out[5] = r.y0;
    out[6] = r.x1;
    out[7] = r.y1;
    if (c->host.within) {
        out[4] = out[5] = 0, out[6] = out[7] = INT16_MAX;
    }
    return 1;
}

void moy_ui_api_cards_pieced(moy_ui_ctx_t *c) {
    c->pieced |= 1;
}

int moy_ui_api_card_piece(const moy_ui_ctx_t *c, int i, int32_t r[4]) {
    if (!mua_armed(c) || c->fl.stage != 1
        || !mua_rc_meets(mua_rc_of(c->fin_content), mua_rc_of(c->sh.r))) {
        return i == 0 && moy_ui_api_card_clip(c, r) && r[2] > 0 && r[3] > 0;
    }
    rc_t q = {r[0], r[1], r[0] + r[2], r[1] + r[3]};
    if (!mua_rc_cut(&q, mua_rc_of(c->page))) {
        return 0;
    }
    for (; i < c->fl.n; i++) {
        rc_t f = q;
        if (mua_rc_cut(&f, mua_rc_of(c->fl.box[i]))) {
            r[0] = f.x0, r[1] = f.y0, r[2] = f.x1 - f.x0, r[3] = f.y1 - f.y0;
            return i + 1;
        }
    }
    return 0;
}

int moy_ui_api_card_clip(const moy_ui_ctx_t *c, int32_t r[4]) {
    if (c->pic_tbl) {
        // a picture on a row of the table drawn last as R: the floor's rect
        // its row lies in, else none of it
        rc_t q = {r[0], r[1], r[0] + r[2], r[1] + r[3]};
        if (!mua_rc_meets(q, mua_rc_of(c->sh.r))) {
            return 1;
        }
        rc_t got = {q.x0, q.y0, q.x0, q.y0};
        for (int i = 0; i < c->fl.n; i++) {
            rc_t f = q;
            if (mua_rc_cut(&f, mua_rc_of(c->fl.box[i]))) {
                got = f;
                break;
            }
        }
        r[0] = got.x0;
        r[1] = got.y0;
        r[2] = got.x1 - got.x0;
        r[3] = got.y1 - got.y0;
        return 1;
    }
    moy_ui_box_t f = c->pic_clip;
    if (f.w <= 0 && f.h >= 0) {
        return 0;
    }
    rc_t q = {r[0], r[1], r[0] + r[2], r[1] + r[3]};
    if (f.w <= 0 || !mua_rc_cut(&q, mua_rc_of(f))) {
        q.x1 = q.x0;
        q.y1 = q.y0;
    }
    r[0] = q.x0;
    r[1] = q.y0;
    r[2] = q.x1 - q.x0;
    r[3] = q.y1 - q.y0;
    return 1;
}

int moy_ui_api_keep(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_span_t id, int h) {
    uint32_t sid = mua_hash(id.p, id.n, 0);
    int i = mua_find(c->prev, c->n_prev, sid);
    moy_ui_box_t b;
    int stacked;
    if (c->grid_open) {
        // a card of the open grid, where the next card would lie
        mua_card_finish(c, s);
        int col = c->grid_i % c->grid_cols;
        if (col == 0 && c->grid_i > 0) {
            c->grid_y = (int16_t)(c->grid_y + c->grid_row + c->grid_tall);
            c->grid_tall = 0;
        }
        if (col == 0 && c->grid_open == 1) {
            c->y = (int16_t)(c->grid_y + c->grid_row);
            moy_ui_keep_t *k = mua_page_keep(c);
            if (k != NULL) {
                k->rows = c->y;
            }
        }
        if (c->grid_i < 0xffff) {
            c->grid_i++;
        }
        int pad = mua_pmetric(c, MOY_UI_M_VALUE_ROW_CARD_PAD);
        stacked = c->grid_open == 1;
        int y = stacked ? c->page.y + c->grid_y - c->scroll : c->grid_y;
        b = (moy_ui_box_t){(int16_t)(c->grid_x + col * c->grid_pitch - pad), (int16_t)y,
                           (int16_t)(c->grid_w + 2 * pad),
                           (int16_t)(c->grid_row - mua_pmetric(c, MOY_UI_M_VALUE_ROW_GRID_GAP))};
        c->at_last = (uint8_t)!stacked;
    } else {
        b = mua_place(c, h > 0 ? h : mua_row_h(c), &stacked);
        if (i >= 0) {
            b.x = c->prev[i].b.x;
            b.w = c->prev[i].b.w;
        }
    }
    uint16_t flags = i >= 0 ? (uint16_t)(c->prev[i].flags
                                          & (STOP_KEEP_LR | STOP_KEEP_UD | STOP_AT_TOP
                                             | STOP_AT_END | STOP_HOLD | STOP_FIELD))
                            : 0;
    int st = mua_stop(c, sid, b, flags, id);
    if (st < 0) {
        return 0;
    }
    if (i >= 0) {
        moy_ui_stop_t *q = &c->cur[c->n_cur - 1];
        q->flags |= c->prev[i].flags & (STOP_PIC | STOP_GEN | STOP_GRID);
        q->gen = c->prev[i].gen;
        if (c->inst->audit_on) {
            q->sig = c->prev[i].sig;
        }
    }
    return st;
}

uint32_t moy_ui_api_audit(moy_ui_inst_t *I, int on) {
    if (I == NULL) {
        I = moy_ui_inst_main();
    }
    uint32_t n = I->audit_fail;
    I->audit_fail = 0;
    if (on >= 0) {
        I->audit_on = (uint32_t)(on != 0);
    }
    return n;
}
