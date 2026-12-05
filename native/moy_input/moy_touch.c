// moy_touch: the mapping and the no-news contract. moy_touch.h has the contract.

#include "moy_touch.h"

#include <string.h>

#include "moy_input.h"

// A point `d` counts from an edge, as the edge's bands move it (THE EDGES).
static int32_t edge_out(const moy_touch_edge_t *e, int32_t d) {
    int n = 0;
    while (n < MOY_TOUCH_EDGE_BANDS && e->at[n]) {
        n++;
    }
    if (n == 0 || d >= e->at[n - 1]) {
        return d;
    }
    int32_t moved = 0;          // 1/128 count
    for (int i = n - 1; i >= 0; i--) {
        int32_t lo = i ? e->at[i - 1] : INT32_MIN;
        int32_t from = d > lo ? d : lo;
        moved += (e->at[i] - from) * (int32_t)e->gain[i];
        if (d >= lo) {
            break;
        }
    }
    int32_t out = (int32_t)e->at[n - 1] * 128 - moved;
    return out >= 0 ? out / 128 : -((-out + 127) / 128);
}

static int32_t edge_axis(const moy_touch_edge_t *lo, const moy_touch_edge_t *hi, int32_t span,
                         int32_t v) {
    if (v < span / 2) {
        return edge_out(lo, v);
    }
    return span - edge_out(hi, span - v);
}

void moy_touch_map(const moy_touch_map_t *m, int32_t rx, int32_t ry, int32_t *x, int32_t *y) {
    if (m->edge_w) {
        rx = edge_axis(&m->edges[0], &m->edges[1], m->edge_w, rx);
    }
    if (m->edge_h) {
        ry = edge_axis(&m->edges[2], &m->edges[3], m->edge_h, ry);
    }
    int32_t px = m->swap ? ry : rx;
    int32_t py = m->swap ? rx : ry;
    if (m->raw_w) {
        int64_t v = (int64_t)(px - m->raw_x0) * m->w;
        px = (int32_t)(v >= 0 ? v / m->raw_w : -((-v + m->raw_w - 1) / m->raw_w));
    }
    if (m->raw_h) {
        int64_t v = (int64_t)(py - m->raw_y0) * m->h;
        py = (int32_t)(v >= 0 ? v / m->raw_h : -((-v + m->raw_h - 1) / m->raw_h));
    }
    if (m->flip_x) {
        px = m->w - 1 - px;
    }
    if (m->flip_y) {
        py = m->h - 1 - py;
    }
    px = px < 0 ? 0 : (px >= m->w ? m->w - 1 : px);
    py = py < 0 ? 0 : (py >= m->h ? m->h - 1 : py);
    *x = px;
    *y = py;
}

void moy_touch_held_init(moy_touch_held_t *hp, bool extrapolate, int32_t w, int32_t h, float damp,
                         int32_t hold_ms) {
    memset(hp, 0, sizeof(*hp));
    hp->hold_ms = hold_ms;
    hp->fresh = true;
    hp->extrapolate = extrapolate;
    hp->w = w;
    hp->h = h;
    hp->damp = damp;
}

#define VEL_EMA 0.5f

void moy_touch_sample(moy_touch_held_t *hp, int32_t x, int32_t y, uint32_t now, moy_touch_pt_t *out) {
    bool edge = !hp->down;
    int32_t ox = x;
    int32_t oy = y;
    if (hp->extrapolate) {
        if (edge || !hp->has_last) {
            hp->vx = 0.0f;
            hp->vy = 0.0f;
        } else {
            int32_t dt = moy_input_ticks_diff(now, hp->ms);
            if (dt > 0 && dt <= 100) {
                hp->vx += ((float)(x - hp->lx) / (float)dt - hp->vx) * VEL_EMA;
                hp->vy += ((float)(y - hp->ly) / (float)dt - hp->vy) * VEL_EMA;
            }
        }
        if (hp->gliding && !edge) {
            int32_t bx = hp->gx - x;
            int32_t by = hp->gy - y;
            float behind = (float)bx * hp->vx + (float)by * hp->vy;
            if (behind > 0.0f && bx * bx + by * by <= 1024) {
                ox = hp->gx;
                oy = hp->gy;
            }
        }
        hp->gliding = false;
    }
    hp->down = true;
    hp->has_last = true;
    hp->lx = x;
    hp->ly = y;
    hp->ms = now;
    hp->fresh = true;
    out->down = true;
    out->edge = edge;
    out->x = ox;
    out->y = oy;
}

void moy_touch_release(moy_touch_held_t *hp, moy_touch_pt_t *out) {
    hp->down = false;
    hp->has_last = false;
    hp->gliding = false;
    hp->fresh = true;
    memset(out, 0, sizeof(*out));
}

static int32_t clamp_to(int32_t v, int32_t n) {
    return v < 0 ? 0 : (v >= n ? n - 1 : v);
}

void moy_touch_hold(moy_touch_held_t *hp, uint32_t now, moy_touch_pt_t *out) {
    memset(out, 0, sizeof(*out));
    if (hp->down && hp->has_last) {
        int32_t dt = moy_input_ticks_diff(now, hp->ms);
        if (dt < hp->hold_ms) {
            hp->fresh = false;
            int32_t x = hp->lx;
            int32_t y = hp->ly;
            if (hp->extrapolate && dt > 0) {
                x = (int32_t)((float)x + hp->vx * hp->damp * (float)dt);
                y = (int32_t)((float)y + hp->vy * hp->damp * (float)dt);
                if (hp->w) {
                    x = clamp_to(x, hp->w);
                }
                if (hp->h) {
                    y = clamp_to(y, hp->h);
                }
                hp->gx = x;
                hp->gy = y;
                hp->gliding = true;
            }
            out->down = true;
            out->x = x;
            out->y = y;
            return;
        }
        hp->down = false;
        hp->has_last = false;
    }
    hp->fresh = true;
}

// -- the contacts ------------------------------------------------------------------

void moy_touch_set_init(moy_touch_set_t *s, uint8_t max, int32_t reach) {
    memset(s, 0, sizeof(*s));
    s->max = max > MOY_TOUCH_CONTACTS ? MOY_TOUCH_CONTACTS : max;
    s->reach = reach;
}

static int64_t dist2(int32_t ax, int32_t ay, int32_t bx, int32_t by) {
    int64_t dx = (int64_t)ax - bx;
    int64_t dy = (int64_t)ay - by;
    return dx * dx + dy * dy;
}

// Which old contact each raw point continues, -1 for a new press: the chip's
// track id where both have one, else the nearest unclaimed id-less contact
// within reach, closest pairs first.
static void match(const moy_touch_set_t *s, const moy_touch_raw_t *raw, uint8_t n, int8_t *to) {
    bool used[MOY_TOUCH_CONTACTS] = {false};
    for (uint8_t i = 0; i < n; i++) {
        to[i] = -1;
        if (raw[i].chip_id == MOY_TOUCH_ID_NONE) {
            continue;
        }
        for (uint8_t j = 0; j < s->n; j++) {
            if (!used[j] && s->c[j].chip_id == raw[i].chip_id) {
                to[i] = (int8_t)j;
                used[j] = true;
                break;
            }
        }
    }
    int64_t reach2 = (int64_t)s->reach * s->reach;
    for (;;) {
        int64_t best = -1;
        int bi = -1, bj = -1;
        for (uint8_t i = 0; i < n; i++) {
            if (to[i] >= 0 || raw[i].chip_id != MOY_TOUCH_ID_NONE) {
                continue;
            }
            for (uint8_t j = 0; j < s->n; j++) {
                if (used[j] || s->c[j].chip_id != MOY_TOUCH_ID_NONE) {
                    continue;
                }
                int64_t d = dist2(raw[i].x, raw[i].y, s->c[j].x, s->c[j].y);
                if (d <= reach2 && (best < 0 || d < best)) {
                    best = d;
                    bi = i;
                    bj = j;
                }
            }
        }
        if (bi < 0) {
            return;
        }
        to[bi] = (int8_t)bj;
        used[bj] = true;
    }
}

// The size classes: SMALL once its first run of sizes were all small, LARGE
// from its first large one, each for good.
static void classify(const moy_touch_palm_t *p, moy_touch_contact_t *c) {
    if (c->size == MOY_TOUCH_SIZE_STYLUS) {
        c->flags |= MOY_TOUCH_C_SMALL;
        return;
    }
    if (c->size == MOY_TOUCH_SIZE_NONE) {
        return;
    }
    if (p->large && c->size >= p->large) {
        c->flags |= MOY_TOUCH_C_LARGE;
    }
    if (p->small && c->samples < MOY_TOUCH_SMALL_RUN) {
        c->samples++;
        if (c->size < p->small) {
            c->smalls++;
        }
        if (c->samples == MOY_TOUCH_SMALL_RUN && c->smalls == MOY_TOUCH_SMALL_RUN
            && !(c->flags & MOY_TOUCH_C_LARGE)) {
            c->flags |= MOY_TOUCH_C_SMALL;
        }
    }
}

static bool near_rejected(const moy_touch_set_t *s, const moy_touch_contact_t *c, uint32_t now) {
    int64_t near2 = (int64_t)s->palm.near * s->palm.near;
    if (near2 == 0) {
        return false;
    }
    for (uint8_t j = 0; j < s->n; j++) {
        if (&s->c[j] != c && (s->c[j].flags & MOY_TOUCH_C_REJECT)
            && dist2(c->x, c->y, s->c[j].x, s->c[j].y) <= near2) {
            return true;
        }
    }
    return s->gone && moy_input_ticks_diff(now, s->gone_ms) < MOY_TOUCH_NEAR_MS
           && dist2(c->x, c->y, s->gone_x, s->gone_y) <= near2;
}

static int index_of(const moy_touch_set_t *s, uint32_t id) {
    for (uint8_t j = 0; j < s->n; j++) {
        if (s->c[j].id == id) {
            return j;
        }
    }
    return -1;
}

// THE HAND's bounce: a raw point no contact claimed, within `near` of a
// contact still bouncing, is that contact pressed again, nearest first.
static void rebound(moy_touch_set_t *s, const moy_touch_raw_t *raw, uint8_t n, int8_t *to) {
    bool used[MOY_TOUCH_CONTACTS] = {false};
    for (uint8_t i = 0; i < n; i++) {
        if (to[i] >= 0) {
            used[to[i]] = true;
        }
    }
    int64_t near2 = (int64_t)s->hand.near * s->hand.near;
    for (;;) {
        int64_t best = -1;
        int bi = -1, bj = -1;
        for (uint8_t i = 0; i < n; i++) {
            if (to[i] >= 0) {
                continue;
            }
            for (uint8_t j = 0; j < s->n; j++) {
                if (used[j] || !(s->c[j].flags & MOY_TOUCH_C_LOST)) {
                    continue;
                }
                int64_t d = dist2(raw[i].x, raw[i].y, s->c[j].x, s->c[j].y);
                if (d <= near2 && (best < 0 || d < best)) {
                    best = d;
                    bi = i;
                    bj = j;
                }
            }
        }
        if (bi < 0) {
            return;
        }
        to[bi] = (int8_t)bj;
        used[bj] = true;
    }
}

int moy_touch_track(moy_touch_set_t *s, const moy_touch_raw_t *raw, uint8_t n, bool large,
                    uint32_t now) {
    if (n > s->max) {
        n = s->max;
    }
    bool hand = s->hand.bounce_ms != 0;
    if (s->bare && moy_input_ticks_diff(now, s->bare_ms) >= s->hand.quiet_ms) {
        s->is_hand = false;
        s->bounced = 0;
    }
    int8_t to[MOY_TOUCH_CONTACTS];
    match(s, raw, n, to);
    if (hand) {
        rebound(s, raw, n, to);
    }
    bool kept[MOY_TOUCH_CONTACTS] = {false};
    bool stays[MOY_TOUCH_CONTACTS] = {false};
    for (uint8_t i = 0; i < n; i++) {
        if (to[i] >= 0) {
            kept[to[i]] = true;
            stays[to[i]] = true;
        }
    }
    // the lifts: under THE HAND a contact bounces before it lifts
    for (uint8_t j = 0; j < s->n; j++) {
        moy_touch_contact_t *c = &s->c[j];
        if (kept[j]) {
            if (c->flags & MOY_TOUCH_C_LOST) {
                c->flags &= (uint8_t)~MOY_TOUCH_C_LOST;
                s->bounced++;
            }
            continue;
        }
        if (hand) {
            if (!(c->flags & MOY_TOUCH_C_LOST)) {
                c->flags |= MOY_TOUCH_C_LOST;
                c->lost_ms = now;
                stays[j] = true;
                continue;
            }
            if (moy_input_ticks_diff(now, c->lost_ms) < s->hand.bounce_ms) {
                stays[j] = true;
                continue;
            }
        }
        if (c->flags & MOY_TOUCH_C_REJECT) {
            s->gone = true;
            s->gone_ms = now;
            s->gone_x = c->x;
            s->gone_y = c->y;
        }
        if (c->flags & MOY_TOUCH_C_SMALL) {
            s->drew = true;
            s->drew_ms = now;
        }
        if (c->id == s->primary) {
            s->primary = 0;
        }
    }
    // the contacts that stay, in press order, then the new presses
    moy_touch_contact_t next[MOY_TOUCH_CONTACTS] = {{0}};
    uint8_t m = 0;
    for (uint8_t j = 0; j < s->n; j++) {
        if (!stays[j]) {
            continue;
        }
        next[m] = s->c[j];
        next[m].flags &= (uint8_t)~MOY_TOUCH_C_NEW;
        for (uint8_t i = 0; i < n; i++) {
            if (to[i] == (int8_t)j) {
                next[m].x = raw[i].x;
                next[m].y = raw[i].y;
                next[m].size = raw[i].size;
                next[m].chip_id = raw[i].chip_id;
                break;
            }
        }
        m++;
    }
    for (uint8_t i = 0; i < n && m < MOY_TOUCH_CONTACTS; i++) {
        if (to[i] >= 0) {
            continue;
        }
        moy_touch_contact_t *c = &next[m++];
        memset(c, 0, sizeof(*c));
        c->x = raw[i].x;
        c->y = raw[i].y;
        c->size = raw[i].size;
        c->chip_id = raw[i].chip_id;
        c->id = moy_input_contact_id();
        c->flags = MOY_TOUCH_C_NEW;
    }
    memcpy(s->c, next, m * sizeof(next[0]));
    s->n = m;
    if (m == 0) {
        if (!s->bare) {
            s->bare = true;
            s->bare_ms = now;
        }
    } else {
        s->bare = false;
    }
    if (hand && ((s->hand.bounces && s->bounced >= s->hand.bounces)
                 || (s->hand.crowd && m >= s->hand.crowd))) {
        s->is_hand = true;
    }
    s->large = large;
    s->cancel = false;
    // the classes, and whether a stylus draws
    bool small_down = false;
    for (uint8_t j = 0; j < m; j++) {
        classify(&s->palm, &s->c[j]);
        if ((s->c[j].flags & (MOY_TOUCH_C_SMALL | MOY_TOUCH_C_REJECT)) == MOY_TOUCH_C_SMALL) {
            small_down = true;
        }
    }
    if (small_down) {
        s->drew = true;
        s->drew_ms = now;
    }
    bool drawing = small_down
                   || (s->drew && moy_input_ticks_diff(now, s->drew_ms) < MOY_TOUCH_DRAWING_MS);
    // the rejections
    for (uint8_t j = 0; j < m; j++) {
        moy_touch_contact_t *c = &s->c[j];
        if (c->flags & MOY_TOUCH_C_REJECT) {
            continue;
        }
        bool palm = s->is_hand || (c->flags & MOY_TOUCH_C_LARGE)
                    || (drawing && large && !(c->flags & MOY_TOUCH_C_SMALL));
        if (palm || ((c->flags & (MOY_TOUCH_C_NEW | MOY_TOUCH_C_SMALL)) == MOY_TOUCH_C_NEW
                     && near_rejected(s, c, now))) {
            c->flags |= MOY_TOUCH_C_REJECT;
        }
    }
    // the pointer's contact
    int p = s->primary ? index_of(s, s->primary) : -1;
    if (p >= 0 && (s->c[p].flags & MOY_TOUCH_C_REJECT)) {
        s->primary = 0;
        s->cancel = true;
        p = -1;
        for (uint8_t j = 0; j < m; j++) {
            if ((s->c[j].flags & (MOY_TOUCH_C_SMALL | MOY_TOUCH_C_REJECT)) == MOY_TOUCH_C_SMALL) {
                p = j;
                break;
            }
        }
    } else if (p < 0) {
        for (uint8_t j = 0; j < m; j++) {
            if ((s->c[j].flags & (MOY_TOUCH_C_NEW | MOY_TOUCH_C_REJECT)) == MOY_TOUCH_C_NEW) {
                p = j;
                break;
            }
        }
    }
    if (p >= 0) {
        s->primary = s->c[p].id;
    }
    return p;
}

uint8_t moy_touch_contacts(const moy_touch_set_t *s, moy_input_contact_t *out) {
    uint8_t k = 0;
    for (uint8_t j = 0; j < s->n; j++) {
        const moy_touch_contact_t *c = &s->c[j];
        if (c->flags & MOY_TOUCH_C_REJECT) {
            continue;
        }
        out[k].x = c->x;
        out[k].y = c->y;
        out[k].id = c->id;
        out[k].flags = (uint8_t)(((c->flags & MOY_TOUCH_C_NEW) ? MOY_INPUT_C_EDGE : 0)
                                 | (c->id == s->primary ? MOY_INPUT_C_PRIMARY : 0));
        k++;
    }
    return k;
}

void moy_touch_set_hold(moy_touch_set_t *s) {
    for (uint8_t j = 0; j < s->n; j++) {
        s->c[j].flags &= (uint8_t)~MOY_TOUCH_C_NEW;
    }
}

// -- the page ------------------------------------------------------------------------

_Static_assert(sizeof(moy_touch_set_t) <= MOY_TOUCH_PAGE_BYTES, "a page's set outgrew its buffer");

static moy_touch_set_t *page_of(uint8_t *st, size_t n) {
    if (n < sizeof(moy_touch_set_t) || ((uintptr_t)st & 3u)) {
        return NULL;
    }
    return (moy_touch_set_t *)(void *)st;
}

int moy_touch_page_init(uint8_t *st, size_t n) {
    moy_touch_set_t *s = page_of(st, n);
    if (!s) {
        return -1;
    }
    moy_touch_set_init(s, MOY_TOUCH_CONTACTS, 0);
    s->palm.large = MOY_TOUCH_PAGE_LARGE;
    s->palm.near = MOY_TOUCH_PAGE_NEAR;
    return 0;
}

int moy_touch_page(uint8_t *st, size_t n, const uint8_t *rows, size_t rn, int count,
                   uint8_t *out, size_t on, int32_t now) {
    moy_touch_set_t *s = page_of(st, n);
    if (!s || count < 0 || count > MOY_TOUCH_CONTACTS
        || rn < (size_t)count * MOY_TOUCH_PAGE_ROW * sizeof(int32_t) || ((uintptr_t)rows & 3u)
        || on < MOY_INPUT_CONTACTS * 4 * sizeof(int32_t) || ((uintptr_t)out & 3u)) {
        return -1;
    }
    const int32_t *r = (const int32_t *)(const void *)rows;
    moy_touch_raw_t raw[MOY_TOUCH_CONTACTS];
    for (int i = 0; i < count; i++, r += MOY_TOUCH_PAGE_ROW) {
        if (r[0] < 0 || r[0] >= (int32_t)MOY_TOUCH_ID_NONE) {
            return -1;
        }
        raw[i].chip_id = (uint8_t)r[0];
        raw[i].x = r[1];
        raw[i].y = r[2];
        raw[i].size = r[4] ? MOY_TOUCH_SIZE_STYLUS
                      : r[3] <= 1 ? MOY_TOUCH_SIZE_NONE
                      : r[3] < (int32_t)MOY_TOUCH_SIZE_STYLUS ? (uint16_t)r[3]
                                                              : MOY_TOUCH_SIZE_STYLUS - 1;
    }
    moy_touch_track(s, raw, (uint8_t)count, false,
                    (uint32_t)now & (MOY_INPUT_TICKS_PERIOD - 1u));
    moy_input_contact_t c[MOY_TOUCH_CONTACTS];
    uint8_t k = moy_touch_contacts(s, c);
    int32_t *o = (int32_t *)(void *)out;
    for (uint8_t i = 0; i < k; i++, o += 4) {
        o[0] = c[i].x;
        o[1] = c[i].y;
        o[2] = (int32_t)c[i].id;
        o[3] = c[i].flags;
    }
    return k;
}
