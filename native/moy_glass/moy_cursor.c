// moy_cursor: the pointer as a compositor plane. moy_cursor.h says what each
// call is for and the rules they keep.

#include <string.h>

#include "moy_cursor.h"

void moy_cursor_init(moy_cursor_t *c, int lw, int lh) {
    c->lw = (int16_t)lw;
    c->lh = (int16_t)lh;
    c->sw = c->sh = 0;
    c->hx = c->hy = 0;
    c->gen = 0;
    c->on = true;
    c->sync = NULL;
    c->swap = false;
    for (int i = 0; i < MOY_CURSOR_SLOTS; i++) {
        c->slot[i].w = 0;
        c->slot[i].gen = 0;
        c->slot[i].fresh = false;
        c->slot[i].shown = false;
        c->slot[i].nring = 0;
    }
    c->ring_on = false;
}

void moy_cursor_sprite(moy_cursor_t *c, const uint16_t *over0, const uint16_t *over1,
                       int stride, int w, int h, int hx, int hy, bool swap) {
    if (w > MOY_CURSOR_SIDE) {
        w = MOY_CURSOR_SIDE;
    }
    if (h > MOY_CURSOR_SIDE) {
        h = MOY_CURSOR_SIDE;
    }
    if (w < 0 || h < 0) {
        w = h = 0;
    }
    for (int y = 0; y < h; y++) {
        memcpy(c->o0 + y * w, over0 + y * stride, (size_t)w * 2u);
        memcpy(c->o1 + y * w, over1 + y * stride, (size_t)w * 2u);
    }
    c->sw = (int16_t)w;
    c->sh = (int16_t)h;
    c->hx = (int16_t)-hx;
    c->hy = (int16_t)-hy;
    c->swap = swap;
    c->gen++;
}

static inline uint16_t sw16(uint16_t v, bool s) {
    return s ? (uint16_t)(v << 8 | v >> 8) : v;
}

// The ground `g` under sprite pixel (o0, o1), all in the pictures' order.
static uint16_t blend(uint16_t o0, uint16_t o1, uint16_t g, bool s) {
    if (o0 == o1) {
        return o0;                          // covered
    }
    if (o0 == 0x0000 && o1 == 0xFFFF) {
        return g;                           // clear
    }
    uint32_t a = sw16(o0, s), b = sw16(o1, s), q = sw16(g, s);
    uint32_t r0 = a >> 11, g0 = a >> 5 & 63, b0 = a & 31;
    uint32_t r1 = b >> 11, g1 = b >> 5 & 63, b1 = b & 31;
    uint32_t rq = q >> 11, gq = q >> 5 & 63, bq = q & 31;
    uint32_t r = r0 + (rq * (r1 > r0 ? r1 - r0 : 0) + 15) / 31;
    uint32_t gg = g0 + (gq * (g1 > g0 ? g1 - g0 : 0) + 31) / 63;
    uint32_t bb = b0 + (bq * (b1 > b0 ? b1 - b0 : 0) + 15) / 31;
    r = r > 31 ? 31 : r;
    gg = gg > 63 ? 63 : gg;
    bb = bb > 31 ? 31 : bb;
    return sw16((uint16_t)(r << 11 | gg << 5 | bb), s);
}

// Desk pixel (x, y) in a buffer scanned at `angle`.
static inline size_t at(const moy_cursor_t *c, int angle, int x, int y) {
    if (angle == 90) {                      // landscape (x, y) -> portrait (y, lw - 1 - x)
        return (size_t)(c->lw - 1 - x) * (size_t)c->lh + (size_t)y;
    }
    if (angle == 270) {                     // landscape (x, y) -> portrait (lh - 1 - y, x)
        return (size_t)x * (size_t)c->lh + (size_t)(c->lh - 1 - y);
    }
    return (size_t)y * (size_t)c->lw + (size_t)x;
}

// The span of buffer pixels a desk box covers at `angle`: rows run whole,
// so its first and last corner bound it.
static void span(const moy_cursor_t *c, int angle, int x, int y, int w, int h, size_t *lo,
                 size_t *hi) {
    size_t k[4] = { at(c, angle, x, y), at(c, angle, x + w - 1, y), at(c, angle, x, y + h - 1),
                    at(c, angle, x + w - 1, y + h - 1) };
    size_t a = k[0], b = k[0];
    for (int i = 1; i < 4; i++) {
        a = k[i] < a ? k[i] : a;
        b = k[i] > b ? k[i] : b;
    }
    *lo = a;
    *hi = b + 1u;
}

static void sync_box(const moy_cursor_t *c, uint16_t *fb, int angle, int x, int y, int w,
                     int h) {
    if (c->sync != NULL && w > 0 && h > 0) {
        size_t lo, hi;
        span(c, angle, x, y, w, h, &lo, &hi);
        c->sync(fb, lo, hi);
    }
}

// The runs `R` (moy_ring_run_t *) of part `PART` of the pad's outlines `G` on
// desk row `Y`, and their pixels (`X`, `Y`), the colour of each `COL`: in the
// one order every walk of them takes.
#define RING_RUNS(C, G, PART, Y, R)                                                           \
    for (int Y = ring_top(C, G, PART), y1_ = ring_end(C, G, PART), m_ = 0; Y < y1_; Y++)      \
        for (moy_ring_run_t o_[MOY_RING_RUNS], *R = (m_ = moy_ring_row(G, PART, Y, o_), o_);  \
             R < o_ + m_; R++)
#define RING_PIXELS(C, G, PART, X, Y, COL)                                                    \
    RING_RUNS(C, G, PART, Y, r_)                                                              \
        for (int X = r_->x0 < 0 ? 0 : r_->x0, COL = r_->c; X < r_->x1 && X < (C)->lw; X++)

static int ring_top(const moy_cursor_t *c, const moy_ring_t *g, int part) {
    int b[4];
    (void)c;
    moy_ring_part(g, part, b);
    return b[1] < 0 ? 0 : b[1];
}

static int ring_end(const moy_cursor_t *c, const moy_ring_t *g, int part) {
    int b[4];
    moy_ring_part(g, part, b);
    return b[1] + b[3] > c->lh ? c->lh : b[1] + b[3];
}

// The outlines' boxes, cut to the desk, through the CPU cache; the knob's is in the ring's.
static void ring_sync(const moy_cursor_t *c, uint16_t *fb, int angle, const moy_ring_t *g) {
    for (int part = 0; part < MOY_RING_PARTS; part++) {
        int b[4];
        moy_ring_part(g, part, b);
        int x0 = b[0] < 0 ? 0 : b[0], y0 = b[1] < 0 ? 0 : b[1];
        int x1 = b[0] + b[2] > c->lw ? c->lw : b[0] + b[2];
        int y1 = b[1] + b[3] > c->lh ? c->lh : b[1] + b[3];
        if (part != MOY_RING_KNOB && x1 > x0 && y1 > y0) {
            sync_box(c, fb, angle, x0, y0, x1 - x0, y1 - y0);
        }
    }
}

static void ring_stamp(moy_cursor_t *c, moy_cursor_slot_t *s, uint16_t *fb, int angle) {
    s->ring = c->ring;
    const moy_ring_t *g = &s->ring;
    unsigned k = 0;
    const ptrdiff_t step = angle == 90 ? -c->lh : angle == 270 ? c->lh : 1;
    ring_sync(c, fb, angle, g);
    for (int part = 0; part < MOY_RING_PARTS; part++) {
        RING_RUNS(c, g, part, y, r) {
            int x = r->x0 < 0 ? 0 : r->x0, x1 = r->x1 > c->lw ? c->lw : r->x1;
            const uint16_t v = r->c;
            for (uint16_t *p = fb + at(c, angle, x, y); x < x1 && k < MOY_CURSOR_RING_PX;
                 x++, p += step) {
                s->under[k++] = *p;
                *p = v;
            }
        }
        s->end[part] = (uint16_t)k;
    }
    s->nring = (uint16_t)k;
    ring_sync(c, fb, angle, g);
}

// Part `part`'s pixels in `under`.
static unsigned ring_from(const moy_cursor_slot_t *s, int part) {
    return part > 0 ? s->end[part - 1] : 0;
}

// The last drawn goes back first: the knob, then the ring it was drawn over.
// But for the pixels in `whole`, left as they are.
static void ring_put_back(moy_cursor_t *c, moy_cursor_slot_t *s, uint16_t *fb, int angle) {
    const moy_ring_t *g = &s->ring;
    const int16_t *w = c->whole;
    int b[4];
    moy_ring_box(g, b);
    s->nring = 0;
    if (b[0] >= w[0] && b[1] >= w[1] && b[0] + b[2] <= w[0] + w[2] && b[1] + b[3] <= w[1] + w[3]) {
        return;
    }
    ring_sync(c, fb, angle, g);
    for (int part = MOY_RING_PARTS - 1; part >= 0; part--) {
        unsigned k = ring_from(s, part), end = s->end[part];
        RING_PIXELS(c, g, part, x, y, v) {
            if (k < end && (y < w[1] || y >= w[1] + w[3] || x < w[0] || x >= w[0] + w[2])) {
                uint16_t *p = fb + at(c, angle, x, y);
                if (*p == (uint16_t)v) {
                    *p = s->under[k];
                }
            }
            k++;
        }
    }
    ring_sync(c, fb, angle, g);
}

static bool ringed(const moy_cursor_slot_t *s) {
    return s->nring > 0;
}

static void pointer_put_back(moy_cursor_t *c, moy_cursor_slot_t *s, uint16_t *fb, int angle);

void moy_cursor_put_back(moy_cursor_t *c, int n, uint16_t *fb, int angle) {
    if (n < 0 || n >= MOY_CURSOR_SLOTS || fb == NULL) {
        return;
    }
    moy_cursor_slot_t *s = &c->slot[n];
    s->fresh = false;
    pointer_put_back(c, s, fb, angle);
    if (ringed(s)) {
        ring_put_back(c, s, fb, angle);
    }
}

static void pointer_put_back(moy_cursor_t *c, moy_cursor_slot_t *s, uint16_t *fb, int angle) {
    if (s->w <= 0) {
        return;
    }
    sync_box(c, fb, angle, s->x, s->y, s->w, s->h);
    for (int y = 0; y < s->h; y++) {
        for (int x = 0; x < s->w; x++) {
            size_t i = at(c, angle, s->x + x, s->y + y);
            int k = y * s->w + x;
            if (fb[i] == s->drawn[k]) {
                fb[i] = s->saved[k];
            }
        }
    }
    sync_box(c, fb, angle, s->x, s->y, s->w, s->h);
    s->w = 0;
}

void moy_cursor_stamp(moy_cursor_t *c, int n, uint16_t *fb, int angle, int x, int y, bool show) {
    if (n < 0 || n >= MOY_CURSOR_SLOTS || fb == NULL) {
        return;
    }
    moy_cursor_put_back(c, n, fb, angle);
    moy_cursor_slot_t *s = &c->slot[n];
    if (c->ring_on) {
        ring_stamp(c, s, fb, angle);
    }
    s->px = (int16_t)x;
    s->py = (int16_t)y;
    s->gen = c->gen;
    s->shown = show && c->on && c->sw > 0 && c->sh > 0;
    s->fresh = true;
    if (!s->shown) {
        return;
    }
    int x0 = x + c->hx, y0 = y + c->hy;
    int sx = 0, sy = 0, w = c->sw, h = c->sh;
    if (x0 < 0) {
        sx = -x0;
        w += x0;
        x0 = 0;
    }
    if (y0 < 0) {
        sy = -y0;
        h += y0;
        y0 = 0;
    }
    if (x0 + w > c->lw) {
        w = c->lw - x0;
    }
    if (y0 + h > c->lh) {
        h = c->lh - y0;
    }
    if (w <= 0 || h <= 0) {
        return;
    }
    sync_box(c, fb, angle, x0, y0, w, h);
    for (int j = 0; j < h; j++) {
        for (int i = 0; i < w; i++) {
            size_t p = at(c, angle, x0 + i, y0 + j);
            int k = (sy + j) * c->sw + (sx + i);
            uint16_t g = fb[p];
            uint16_t v = blend(c->o0[k], c->o1[k], g, c->swap);
            s->saved[j * w + i] = g;
            s->drawn[j * w + i] = v;
            fb[p] = v;
        }
    }
    sync_box(c, fb, angle, x0, y0, w, h);
    s->x = (int16_t)x0;
    s->y = (int16_t)y0;
    s->w = (int16_t)w;
    s->h = (int16_t)h;
}

bool moy_cursor_stale(const moy_cursor_t *c, int n, int x, int y, bool show) {
    if (n < 0 || n >= MOY_CURSOR_SLOTS) {
        return false;
    }
    const moy_cursor_slot_t *s = &c->slot[n];
    bool want = show && c->on && c->sw > 0 && c->sh > 0;
    if (!s->fresh) {
        return true;
    }
    if (want != s->shown) {
        return true;
    }
    return want && (s->px != x || s->py != y || s->gen != c->gen);
}

static void pointer_scrub(const moy_cursor_t *c, const moy_cursor_slot_t *s, uint16_t *dst,
                          int dstride, int drows, const int *b) {
    if (s->w <= 0) {
        return;
    }
    // the stamp's box inside the source block, then where the copy put it
    int x0 = s->x > b[2] ? s->x : b[2];
    int y0 = s->y > b[3] ? s->y : b[3];
    int x1 = s->x + s->w < b[2] + b[4] ? s->x + s->w : b[2] + b[4];
    int y1 = s->y + s->h < b[3] + b[5] ? s->y + s->h : b[3] + b[5];
    if (x0 >= x1 || y0 >= y1) {
        return;
    }
    int ly = y0 - b[3] + b[1], hy = y1 - 1 - b[3] + b[1];
    ly = ly < 0 ? 0 : ly;
    hy = hy >= drows ? drows - 1 : hy;
    if (ly > hy) {
        return;
    }
    size_t lo = (size_t)ly * (size_t)dstride, hi = (size_t)(hy + 1) * (size_t)dstride;
    if (c->sync != NULL) {
        c->sync(dst, lo, hi);
    }
    for (int y = y0; y < y1; y++) {
        int dy = y - b[3] + b[1];
        if (dy < 0 || dy >= drows) {
            continue;
        }
        for (int x = x0; x < x1; x++) {
            int dx = x - b[2] + b[0];
            if (dx < 0 || dx >= dstride) {
                continue;
            }
            int k = (y - s->y) * s->w + (x - s->x);
            uint16_t *p = dst + (size_t)dy * (size_t)dstride + (size_t)dx;
            if (*p == s->drawn[k]) {
                *p = s->saved[k];
            }
        }
    }
    if (c->sync != NULL) {
        c->sync(dst, lo, hi);
    }
}

static void ring_scrub(const moy_cursor_t *c, const moy_cursor_slot_t *s, uint16_t *dst,
                       int dstride, int drows, const int *b) {
    const moy_ring_t *g = &s->ring;
    int q[4];
    moy_ring_box(g, q);
    int ly = q[1] - b[3] + b[1], hy = ly + q[3];
    ly = ly < b[1] ? b[1] : ly;
    hy = hy > b[1] + b[5] ? b[1] + b[5] : hy;
    ly = ly < 0 ? 0 : ly;
    hy = hy > drows ? drows : hy;
    if (ly >= hy) {
        return;
    }
    size_t lo = (size_t)ly * (size_t)dstride, hi = (size_t)hy * (size_t)dstride;
    if (c->sync != NULL) {
        c->sync(dst, lo, hi);
    }
    for (int part = MOY_RING_PARTS - 1; part >= 0; part--) {
        unsigned k = ring_from(s, part), end = s->end[part];
        RING_PIXELS(c, g, part, x, y, v) {
            if (k >= end) {
                continue;
            }
            uint16_t was = s->under[k++];
            int dx = x - b[2] + b[0], dy = y - b[3] + b[1];
            if (x < b[2] || x >= b[2] + b[4] || y < b[3] || y >= b[3] + b[5]
                    || dx < 0 || dx >= dstride || dy < 0 || dy >= drows) {
                continue;
            }
            uint16_t *p = dst + (size_t)dy * (size_t)dstride + (size_t)dx;
            if (*p == (uint16_t)v) {
                *p = was;
            }
        }
    }
    if (c->sync != NULL) {
        c->sync(dst, lo, hi);
    }
}

void moy_cursor_scrub(const moy_cursor_t *c, int n, uint16_t *dst, int dstride, int drows,
                      const int *b) {
    if (n < 0 || n >= MOY_CURSOR_SLOTS || dst == NULL) {
        return;
    }
    const moy_cursor_slot_t *s = &c->slot[n];
    pointer_scrub(c, s, dst, dstride, drows, b);
    if (ringed(s)) {
        ring_scrub(c, s, dst, dstride, drows, b);
    }
}

// Whether buffer pixel `i`, rows of `bw`, is in one of the `nr` rects `r` (NULL: all).
static bool in_rects(size_t i, int bw, const int16_t *r, int nr) {
    int px = (int)(i % (size_t)bw), py = (int)(i / (size_t)bw);
    for (int j = 0; r != NULL && j < nr; j++) {
        const int16_t *q = r + 4 * j;
        if (px >= q[0] && px < q[0] + q[2] && py >= q[1] && py < q[1] + q[3]) {
            return true;
        }
    }
    return r == NULL;
}

void moy_cursor_scrub_carried(const moy_cursor_t *c, int n, uint16_t *fb, int angle,
                              const int16_t *r, int nr) {
    if (n < 0 || n >= MOY_CURSOR_SLOTS || fb == NULL) {
        return;
    }
    const moy_cursor_slot_t *s = &c->slot[n];
    int bw = angle ? c->lh : c->lw;         // the buffer's own row
    sync_box(c, fb, angle, s->x, s->y, s->w, s->h);
    for (int y = 0; y < s->h && s->w > 0; y++) {
        for (int x = 0; x < s->w; x++) {
            size_t i = at(c, angle, s->x + x, s->y + y);
            int k = y * s->w + x;
            if (fb[i] == s->drawn[k] && in_rects(i, bw, r, nr)) {
                fb[i] = s->saved[k];
            }
        }
    }
    sync_box(c, fb, angle, s->x, s->y, s->w, s->h);
    if (!ringed(s)) {
        return;
    }
    const moy_ring_t *g = &s->ring;
    ring_sync(c, fb, angle, g);
    for (int part = MOY_RING_PARTS - 1; part >= 0; part--) {
        unsigned k = ring_from(s, part), end = s->end[part];
        RING_PIXELS(c, g, part, x, y, v) {
            if (k >= end) {
                continue;
            }
            uint16_t was = s->under[k++];
            size_t i = at(c, angle, x, y);
            if (fb[i] == (uint16_t)v && in_rects(i, bw, r, nr)) {
                fb[i] = was;
            }
        }
    }
    ring_sync(c, fb, angle, g);
}
