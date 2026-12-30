// moy_backdrop: a theme's backdrop rasterised (moy_backdrop.h).
//
// Integer only, so the host, the boards and the browser draw the same pixels.
// Geometry is in FX units (1/256 px). A shape's coverage of a pixel is its
// exact horizontal coverage averaged over four sub-rows (a wave's: its exact
// vertical coverage over four sub-columns), quantised to 16 levels. It runs once per theme load and mode switch, so it
// takes the build's optimisation, not the compositor's -O3.

#include <math.h>
#include <string.h>

#include "moy_backdrop.h"
#include "moy_gfx_base.h"
#include "moy_path.h"

// The outline letters: an image or a harness without them draws no text.
#pragma weak mg_path_text
#pragma weak moy_path_width
#pragma weak moy_path_metrics

#define FX 256
#define STRIP 64      // a wave's columns evaluated at once
#define SEG 24        // a wave's samples per segment between two points

static const uint8_t BAYER[16] = {0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5};
static const int8_t AT[MG_BD_KINDS] = {0, 2, 3, 4, 5, 5, -1, -1, -1};

// sin(d) for d in 0..90 degrees, x16384.
static const int16_t SIN[91] = {
    0, 286, 572, 857, 1143, 1428, 1713, 1997, 2280, 2563, 2845, 3126, 3406, 3686, 3964,
    4240, 4516, 4790, 5063, 5334, 5604, 5872, 6138, 6402, 6664, 6924, 7182, 7438, 7692,
    7943, 8192, 8438, 8682, 8923, 9162, 9397, 9630, 9860, 10087, 10311, 10531, 10749,
    10963, 11174, 11381, 11585, 11786, 11982, 12176, 12365, 12551, 12733, 12911, 13085,
    13255, 13421, 13583, 13741, 13894, 14044, 14189, 14330, 14466, 14598, 14726, 14849,
    14968, 15082, 15191, 15296, 15396, 15491, 15582, 15668, 15749, 15826, 15897, 15964,
    16026, 16083, 16135, 16182, 16225, 16262, 16294, 16322, 16344, 16362, 16374, 16382,
    16384,
};

typedef struct {
    int kind, mode, steps, alpha, ns, nat;
    int32_t t[MG_BD_STOPS];               // 0..65536 of the shape's rows
    uint8_t rgb[MG_BD_STOPS][3];          // each stop as its RGB565 shows it
    const uint8_t *at;
} shape_t;

typedef struct {
    uint16_t *px;
    int stride, ox, oy, w, h, swap;
    int x0, y0, x1, y1;                   // the clip, in surface coordinates
} dst_t;

typedef struct {
    uint8_t a[3], b[3];
    int f, dither;                        // 1: a and b by f; 2: `four`, a colour a column of 4
    uint8_t four[4][3];
} rowp_t;

static int rd16(const uint8_t *p) {
    return (int16_t)(p[0] | p[1] << 8);
}

static uint8_t q5(int v) {
    v = v < 0 ? 0 : v > 255 ? 255 : v;
    return (uint8_t)((v >> 3) << 3 | v >> 5);
}

static uint8_t q6(int v) {
    v = v < 0 ? 0 : v > 255 ? 255 : v;
    return (uint8_t)((v >> 2) << 2 | v >> 6);
}

// The record at p (n bytes left) into *s where s is given: its length, or 0
// where it is malformed.
static int at_ok(int kind, int nat) {
    switch (kind) {
        case MG_BD_WAVE:
            return nat >= 4 && nat <= 2 * MG_BD_POINTS && !(nat & 1);
        case MG_BD_POLY:
            return nat >= 6 && nat <= 2 * MG_BD_POINTS && !(nat & 1);
        case MG_BD_TEXT:
            return nat > 5 && nat <= 5 + MG_BD_CHARS;
        default:
            return nat == AT[kind];
    }
}

static size_t bd_read(const uint8_t *p, size_t n, shape_t *s) {
    if (n < 6) {
        return 0;
    }
    int kind = p[0], mode = p[1], steps = p[2], ns = p[4], nat = p[5];
    if (kind >= MG_BD_KINDS || mode > 3 || ns < 1 || ns > MG_BD_STOPS
        || (mode == 1 && (steps < 2 || steps > 64))
        || !at_ok(kind, nat)) {
        return 0;
    }
    size_t len = 6 + 5 * (size_t)ns + 2 * (size_t)nat;
    if (len > n) {
        return 0;
    }
    if (s != NULL) {
        s->kind = kind;
        s->mode = mode;
        s->steps = steps;
        s->alpha = p[3];
        s->ns = ns;
        s->nat = nat;
        for (int i = 0; i < ns; i++) {
            const uint8_t *c = p + 6 + 5 * i;
            int t = rd16(c);
            t = t < 0 ? 0 : t > 1000 ? 1000 : t;
            s->t[i] = (int32_t)((int64_t)t * 65536 / 1000);
            s->rgb[i][0] = mode == 3 ? c[2] : q5(c[2]);
            s->rgb[i][1] = mode == 3 ? c[3] : q6(c[3]);
            s->rgb[i][2] = mode == 3 ? c[4] : q5(c[4]);
        }
        s->at = p + 6 + 5 * ns;
    }
    return len;
}

// -- paint and plot ---------------------------------------------------------------

// Row y's colour v (8 bits a channel, 8 more under them) as the 4x4 order's four columns show it.
static void row_fine(const int32_t *v, int y, rowp_t *rp) {
    rp->dither = 2;
    for (int x = 0; x < 4; x++) {
        int t = BAYER[(y & 3) * 4 + x];
        for (int k = 0; k < 3; k++) {
            int bits = k == 1 ? 6 : 5, top = (1 << bits) - 1;
            int32_t all = v[k] * (top * 16) / 255 + (t * 256 + 128);    // sixteenths, 8 bits under
            int n = (int)(all >> 12);
            n = n < 0 ? 0 : n > top ? top : n;
            rp->four[x][k] = (uint8_t)(k == 1 ? n << 2 | n >> 4 : n << 3 | n >> 2);
        }
    }
    memcpy(rp->a, rp->four[0], 3);
}

// Row y's paint over the shape's rows gy0 .. gy0 + gh.
static void row_paint(const shape_t *s, int y, int gy0, int gh, rowp_t *rp) {
    rp->dither = 0;
    if (s->ns == 1) {
        memcpy(rp->a, s->rgb[0], 3);
        if (s->mode == 3) {
            int32_t v[3] = {s->rgb[0][0] << 8, s->rgb[0][1] << 8, s->rgb[0][2] << 8};
            row_fine(v, y, rp);
        }
        return;
    }
    int64_t T = (int64_t)(y - gy0) * 65536 / (gh > 1 ? gh - 1 : 1);
    T = T < 0 ? 0 : T > 65536 ? 65536 : T;
    if (s->mode == 1) {
        int n = s->steps;
        int64_t k = (T * n) >> 16;
        k = k > n - 1 ? n - 1 : k;
        T = k * 65536 / (n - 1);
    }
    int i = 0;
    while (i < s->ns - 1 && T > s->t[i + 1]) {
        i++;
    }
    if (i == s->ns - 1) {
        memcpy(rp->a, s->rgb[i], 3);
        if (s->mode == 3) {
            int32_t v[3] = {rp->a[0] << 8, rp->a[1] << 8, rp->a[2] << 8};
            row_fine(v, y, rp);
        }
        return;
    }
    int64_t span = s->t[i + 1] - s->t[i];
    int64_t F = span ? (T - s->t[i]) * 65536 / span : 0;
    F = F < 0 ? 0 : F > 65536 ? 65536 : F;
    const uint8_t *a = s->rgb[i], *b = s->rgb[i + 1];
    if (s->mode == 3) {
        int32_t v[3];
        for (int k = 0; k < 3; k++) {
            v[k] = (a[k] << 8) + (int32_t)(((int64_t)(b[k] - a[k]) * F) >> 8);
        }
        row_fine(v, y, rp);
        return;
    }
    if (s->mode == 2) {
        memcpy(rp->a, a, 3);
        memcpy(rp->b, b, 3);
        rp->f = (int)((F * 255 + 32768) >> 16);
        rp->dither = 1;
        return;
    }
    for (int k = 0; k < 3; k++) {
        int v = a[k] + (int)(((int64_t)(b[k] - a[k]) * F + 32768) >> 16);
        rp->a[k] = k == 1 ? q6(v) : q5(v);
    }
}

static uint16_t wire(const dst_t *d, uint16_t w) {
    return d->swap ? (uint16_t)(w << 8 | w >> 8) : w;
}

static uint16_t pack(const uint8_t *c) {
    return (uint16_t)((c[0] >> 3) << 11 | (c[1] >> 2) << 5 | c[2] >> 3);
}

// Pixel (x, y) of the surface under coverage m (0..255, its alpha applied).
static void plot(const dst_t *d, const rowp_t *rp, int x, int y, int m) {
    if (m <= 0) {
        return;
    }
    const uint8_t *c = rp->a;
    if (rp->dither == 2) {
        c = rp->four[x & 3];
    } else if (rp->dither && rp->f > BAYER[(y & 3) * 4 + (x & 3)] * 16 + 8) {
        c = rp->b;
    }
    uint16_t *p = d->px + (size_t)(d->oy + y) * (size_t)d->stride + (size_t)(d->ox + x);
    if (m >= 255) {
        *p = wire(d, pack(c));
        return;
    }
    uint16_t v = wire(d, *p);
    uint8_t o[3];
    o[0] = q5((v >> 11) << 3);
    o[1] = q6(((v >> 5) & 63) << 2);
    o[2] = q5((v & 31) << 3);
    for (int k = 0; k < 3; k++) {
        o[k] = (uint8_t)((c[k] * m + o[k] * (255 - m) + 127) / 255);
    }
    *p = wire(d, pack(o));
}

// A run of full coverage (alpha applied) on row y.
static void run(const dst_t *d, const rowp_t *rp, int xa, int xb, int y, int alpha) {
    if (alpha >= 255 && !rp->dither) {
        uint16_t w = wire(d, pack(rp->a));
        uint16_t *p = d->px + (size_t)(d->oy + y) * (size_t)d->stride + (size_t)(d->ox + xa);
        for (int x = xa; x < xb; x++) {
            *p++ = w;
        }
        return;
    }
    if (alpha >= 255 && rp->dither == 2) {
        uint16_t w[4];
        for (int k = 0; k < 4; k++) {
            w[k] = wire(d, pack(rp->four[k]));
        }
        uint16_t *p = d->px + (size_t)(d->oy + y) * (size_t)d->stride + (size_t)(d->ox + xa);
        for (int x = xa; x < xb; x++) {
            *p++ = w[x & 3];
        }
        return;
    }
    for (int x = xa; x < xb; x++) {
        plot(d, rp, x, y, alpha);
    }
}

// 0..256 coverage to 16 levels, then the alpha.
static int level(int cov, int alpha) {
    int a = (cov * 255 + 128) >> 8;
    int m = ((a * 15 + 127) / 255) * 17;
    return (m * alpha + 127) / 255;
}

// -- geometry ---------------------------------------------------------------------

static int32_t floor_fx(int32_t v) {
    return v >> 8;
}

static int32_t ceil_fx(int32_t v) {
    return -((-v) >> 8);
}

// sin and cos of `deg`, x16384.
static void sincos16(int deg, int32_t *s, int32_t *c) {
    deg %= 360;
    deg += deg < 0 ? 360 : 0;
    int q = deg / 90, r = deg % 90;
    int32_t sn = SIN[r], cs = SIN[90 - r];
    static const int8_t ss[4][2] = {{1, 1}, {1, -1}, {-1, -1}, {-1, 1}};
    if (q & 1) {
        int32_t t = sn;
        sn = cs;
        cs = t;
    }
    *s = ss[q][0] * sn;
    *c = ss[q][1] * cs;
}

typedef struct {
    int kind;
    int32_t cx, cy, rx, ry, x0, y0, x1, y1, r;   // FX
    int32_t ax, ay, bx, by;                       // a pie's two edges, x16384
    int np;                                       // a polygon's corners
    int32_t px[MG_BD_POINTS], py[MG_BD_POINTS];
    int ne;                                       // the edges row y crosses, by their second corner
    uint8_t edge[MG_BD_POINTS];
    int pie;                                      // 0 none, 1 the wedge, 2 all but the wedge, 3 the circle
} geo_t;

// a * b / d towards zero, and floor(sqrt(r * r - y * y)), exact: a float's guess, put right. The chips
// have a float unit and no 64-bit division, and a drawing asks these for every quarter of a row.
static int32_t muldiv(int32_t a, int32_t b, int32_t d) {
    int minus = ((a < 0) ^ (b < 0)) ^ (d < 0);
    a = a < 0 ? -a : a;
    b = b < 0 ? -b : b;
    d = d < 0 ? -d : d;
    int32_t q = (int32_t)((float)a * (float)b / (float)d);
    int64_t left = (int64_t)a * b - (int64_t)q * d;
    for (; left < 0; left += d) {
        q--;
    }
    for (; left >= d; left -= d) {
        q++;
    }
    return minus ? -q : q;
}
static int32_t leg(int32_t r, int32_t y) {
    int64_t v = (int64_t)(r - y) * (r + y);
    int32_t s = (int32_t)sqrtf((float)(r - y) * (float)(r + y));
    while ((int64_t)s * s > v) {
        s--;
    }
    while ((int64_t)(s + 1) * (s + 1) <= v) {
        s++;
    }
    return s;
}

// The interval of the line y = cy + dy where cross((vx, vy), p) >= 0 (sign
// `s` 1) or <= 0 (s -1), within [*l, *r).
static void half(const geo_t *g, int32_t dy, int32_t vx, int32_t vy, int s, int32_t *l, int32_t *r) {
    vx *= s;
    vy *= s;
    if (vy == 0) {
        if ((int64_t)vx * dy < 0) {
            *r = *l;
        }
        return;
    }
    int32_t b = g->cx + (int32_t)((int64_t)vx * dy / vy);
    if (vy > 0) {
        *r = *r < b ? *r : b;
    } else {
        *l = *l > b ? *l : b;
    }
}

static void row_edges(geo_t *g, int32_t top) {
    g->ne = 0;
    for (int i = 0, j = g->np - 1; i < g->np; j = i++) {
        int32_t a = g->py[j], b = g->py[i], lo = a < b ? a : b, hi = a < b ? b : a;
        if (lo < top + FX && hi > top && lo != hi) {
            g->edge[g->ne++] = (uint8_t)i;
        }
    }
}

// The shape's intervals [l, r) on the line y = yc (FX): their count, 0..2.
static int spans(const geo_t *g, int32_t yc, int32_t *l, int32_t *r) {
    switch (g->kind) {
        case MG_BD_FILL:
        case MG_BD_BAND:
            if (yc < g->y0 || yc >= g->y1) {
                return 0;
            }
            l[0] = g->x0;
            r[0] = g->x1;
            return 1;
        case MG_BD_RRECT: {
            if (yc < g->y0 || yc >= g->y1) {
                return 0;
            }
            int32_t dy = 0, in = 0;
            if (yc < g->y0 + g->r) {
                dy = g->y0 + g->r - yc;
            } else if (yc > g->y1 - g->r) {
                dy = yc - (g->y1 - g->r);
            }
            if (dy) {
                in = g->r - leg(g->r, dy);
            }
            l[0] = g->x0 + in;
            r[0] = g->x1 - in;
            return l[0] < r[0];
        }
        case MG_BD_POLY: {
            int32_t x[MG_BD_POINTS];
            int n = 0;
            for (int e = 0; e < g->ne; e++) {
                int i = g->edge[e], j = i ? i - 1 : g->np - 1;
                int32_t y0 = g->py[j], y1 = g->py[i];
                if ((yc < y0) == (yc < y1)) {
                    continue;
                }
                int32_t v = g->px[j] + muldiv(g->px[i] - g->px[j], yc - y0, y1 - y0);
                int k = n++;
                for (; k > 0 && x[k - 1] > v; k--) {
                    x[k] = x[k - 1];
                }
                x[k] = v;
            }
            n = n > 4 ? 4 : n;
            for (int i = 0; i + 1 < n; i += 2) {
                l[i / 2] = x[i];
                r[i / 2] = x[i + 1];
            }
            return n / 2;
        }
        default: {
            int32_t dy = yc - g->cy;
            if (g->ry <= 0 || g->rx <= 0 || dy <= -g->ry || dy >= g->ry) {
                return 0;
            }
            int32_t s = leg(g->ry, dy), hw = g->rx == g->ry ? s : muldiv(g->rx, s, g->ry);
            int32_t cl = g->cx - hw, cr = g->cx + hw;
            if (g->kind != MG_BD_PIE || g->pie == 3) {
                l[0] = cl;
                r[0] = cr;
                return cl < cr;
            }
            if (g->pie == 0) {
                return 0;
            }
            int32_t wl = cl, wr = cr;
            if (g->pie == 1) {
                half(g, dy, g->ax, g->ay, 1, &wl, &wr);
                half(g, dy, g->bx, g->by, -1, &wl, &wr);
                l[0] = wl;
                r[0] = wr;
                return wl < wr;
            }
            half(g, dy, g->bx, g->by, 1, &wl, &wr);
            half(g, dy, g->ax, g->ay, -1, &wl, &wr);
            if (wl >= wr) {
                l[0] = cl;
                r[0] = cr;
                return cl < cr;
            }
            int k = 0;
            if (cl < wl) {
                l[k] = cl;
                r[k++] = wl;
            }
            if (wr < cr) {
                l[k] = wr;
                r[k++] = cr;
            }
            return k;
        }
    }
}

static int32_t over(int32_t a0, int32_t a1, int32_t b0, int32_t b1) {
    int32_t lo = a0 > b0 ? a0 : b0, hi = a1 < b1 ? a1 : b1;
    return hi > lo ? hi - lo : 0;
}

// Rows ya .. yb of a span shape.
static void draw_spans(const dst_t *d, const shape_t *s, geo_t *g,
                       int gy0, int gh, int ya, int yb) {
    ya = ya > d->y0 ? ya : d->y0;
    yb = yb < d->y1 ? yb : d->y1;
    for (int y = ya; y < yb; y++) {
        int32_t L[4][2], R[4][2];
        int cnt[4], one = 1;
        if (g->kind == MG_BD_POLY) {
            row_edges(g, y * FX);
        }
        int32_t minl = INT32_MAX, maxr = INT32_MIN, inl = INT32_MIN, inr = INT32_MAX;
        for (int k = 0; k < 4; k++) {
            cnt[k] = spans(g, y * FX + (2 * k + 1) * FX / 8, L[k], R[k]);
            for (int i = 0; i < cnt[k]; i++) {
                minl = L[k][i] < minl ? L[k][i] : minl;
                maxr = R[k][i] > maxr ? R[k][i] : maxr;
            }
            if (cnt[k] == 1) {
                inl = L[k][0] > inl ? L[k][0] : inl;
                inr = R[k][0] < inr ? R[k][0] : inr;
            } else {
                one = 0;
            }
        }
        if (minl >= maxr) {
            continue;
        }
        int32_t xa = floor_fx(minl), xb = ceil_fx(maxr);
        xa = xa > d->x0 ? xa : d->x0;
        xb = xb < d->x1 ? xb : d->x1;
        int32_t il = xb, ir = xb;
        if (one && inl < inr) {
            il = ceil_fx(inl);
            ir = floor_fx(inr);
            il = il > xa ? il : xa;
            ir = ir < xb ? ir : xb;
            if (il >= ir) {
                il = ir = xb;
            }
        }
        rowp_t rp;
        row_paint(s, y, gy0, gh, &rp);
        for (int32_t x = xa; x < xb;) {
            if (x == il) {
                run(d, &rp, il, ir, y, s->alpha);
                x = ir;
                continue;
            }
            int32_t cov = 0, p0 = x * FX, p1 = p0 + FX;
            for (int k = 0; k < 4; k++) {
                for (int i = 0; i < cnt[k]; i++) {
                    cov += over(p0, p1, L[k][i], R[k][i]);
                }
            }
            plot(d, &rp, x, y, level(cov / 4, s->alpha));
            x++;
        }
    }
}

// -- the wave ---------------------------------------------------------------------

// A wave's curve: Catmull-Rom through its np points, SEG samples a segment and the
// last point, `n` in all, each made as it is read. The two about the x asked for
// last are kept.
typedef struct {
    int32_t qx[MG_BD_POINTS + 2], qy[MG_BD_POINTS + 2];     // the points, each end twice
    int np, n;
    int j;                                                  // the kept samples: j and j + 1
    int32_t x[2], y[2];
} curve_t;

static int32_t curve_at(const int32_t *q, int k) {
    const int64_t N = SEG, N2 = N * N, N3 = N2 * N;
    int64_t p0 = q[0], p1 = q[1], p2 = q[2], p3 = q[3];
    int64_t v = 2 * p1 * N3 + (p2 - p0) * k * N2
                + (2 * p0 - 5 * p1 + 4 * p2 - p3) * k * k * N
                + (3 * p1 - p0 - 3 * p2 + p3) * k * k * k;
    return (int32_t)(v / (2 * N3));
}

static void curve_sample(const curve_t *c, int i, int32_t *x, int32_t *y) {
    if (i == c->n - 1) {
        *x = c->qx[c->np];
        *y = c->qy[c->np];
        return;
    }
    *x = curve_at(c->qx + i / SEG, i % SEG);
    *y = curve_at(c->qy + i / SEG, i % SEG);
}

// The curve's y at x (FX), asked for from left to right: between the kept samples,
// moved on to the last that lies at or before x.
static int32_t curve_y(curve_t *c, int32_t x) {
    if (x <= c->qx[1]) {
        return c->qy[1];
    }
    if (x >= c->qx[c->np]) {
        return c->qy[c->np];
    }
    while (c->j < c->n - 2 && c->x[1] <= x) {
        c->j++;
        c->x[0] = c->x[1];
        c->y[0] = c->y[1];
        curve_sample(c, c->j + 1, &c->x[1], &c->y[1]);
    }
    int32_t dx = c->x[1] - c->x[0];
    if (dx <= 0) {
        return c->y[0];
    }
    return c->y[0] + (int32_t)((int64_t)(c->y[1] - c->y[0]) * (x - c->x[0]) / dx);
}

static void draw_wave(const dst_t *d, const shape_t *s) {
    int np = s->nat / 2;
    curve_t c = { .np = np, .n = (np - 1) * SEG + 1 };
    int32_t *qx = c.qx, *qy = c.qy;
    for (int i = 0; i < np; i++) {
        qx[i + 1] = (int32_t)((int64_t)rd16(s->at + 4 * i) * d->w * FX / 1000);
        qy[i + 1] = (int32_t)((int64_t)rd16(s->at + 4 * i + 2) * d->h * FX / 1000);
    }
    int32_t lo = qy[1], hi = qy[1];
    for (int i = 2; i <= np; i++) {
        lo = qy[i] < lo ? qy[i] : lo;
        hi = qy[i] > hi ? qy[i] : hi;
    }
    if (floor_fx(lo - (hi - lo) / 4) >= d->y1) {
        return;                         // the clip lies above it: the curve passes its points by an eighth at most
    }
    qx[0] = qx[1];
    qy[0] = qy[1];
    qx[np + 1] = qx[np];
    qy[np + 1] = qy[np];
    int32_t top = qy[1];
    for (int i = 0; i < c.n; i++) {
        int32_t x, y;
        curve_sample(&c, i, &x, &y);
        top = y < top ? y : top;
    }
    curve_sample(&c, 0, &c.x[0], &c.y[0]);
    curve_sample(&c, 1, &c.x[1], &c.y[1]);
    int gy0 = top / FX, gh = d->h - gy0;
    for (int xs = d->x0; xs < d->x1; xs += STRIP) {
        int xe = xs + STRIP < d->x1 ? xs + STRIP : d->x1;
        int32_t yt[STRIP][4];
        int full[STRIP];
        int32_t ymin = INT32_MAX;
        int fmax = 0;
        for (int x = xs; x < xe; x++) {
            int32_t hi = INT32_MIN;
            for (int j = 0; j < 4; j++) {
                int32_t v = curve_y(&c, x * FX + (2 * j + 1) * FX / 8);
                yt[x - xs][j] = v;
                ymin = v < ymin ? v : ymin;
                hi = v > hi ? v : hi;
            }
            full[x - xs] = ceil_fx(hi);
            fmax = full[x - xs] > fmax ? full[x - xs] : fmax;
        }
        int ya = floor_fx(ymin);
        ya = ya > d->y0 ? ya : d->y0;
        for (int y = ya; y < d->y1; y++) {
            rowp_t rp;
            row_paint(s, y, gy0, gh, &rp);
            if (y >= fmax) {
                run(d, &rp, xs, xe, y, s->alpha);
                continue;
            }
            for (int x = xs; x < xe; x++) {
                if (y >= full[x - xs]) {
                    plot(d, &rp, x, y, s->alpha);
                    continue;
                }
                int32_t cov = 0;
                for (int j = 0; j < 4; j++) {
                    int32_t v = (y + 1) * FX - yt[x - xs][j];
                    cov += v < 0 ? 0 : v > FX ? FX : v;
                }
                plot(d, &rp, x, y, level(cov / 4, s->alpha));
            }
        }
    }
}

// -- one shape --------------------------------------------------------------------

static int32_t fx_of(int v, int dim) {
    return (int32_t)((int64_t)v * dim * FX / 1000);
}

// round(v * dim / 1000), half up; v and dim are 16-bit, which 32 bits hold.
static int px_of(int v, int dim) {
    int32_t a = v * dim * 2 + 1000;
    return a >= 0 ? a / 2000 : -((-a + 1999) / 2000);
}

// A text shape's line, placed (26.6) and measured in pixels: 0 where none can be drawn.
typedef struct {
    int face, size, x, y, n;
    int box[4];
    uint8_t c[2 * MG_BD_CHARS];           // UTF-8
} line_t;

static int text_line(const shape_t *s, int w, int h, line_t *t) {
    if (mg_path_text == NULL || moy_path_width == NULL || moy_path_metrics == NULL) {
        return 0;
    }
    int m[3];
    t->face = rd16(s->at + 8);
    t->size = fx_of(rd16(s->at + 4), h) / (FX / 64);
    t->n = 0;
    for (int i = 5; i < s->nat; i++) {
        int c = rd16(s->at + 2 * i) & 0xff;
        if (c >= 0x80) {
            t->c[t->n++] = (uint8_t)(0xc0 | c >> 6);
            c = 0x80 | (c & 0x3f);
        }
        t->c[t->n++] = (uint8_t)c;
    }
    int wide = moy_path_width(t->face, t->size, t->c, (size_t)t->n), align = rd16(s->at + 6);
    if (wide < 0 || !moy_path_metrics(t->face, m)) {
        return 0;
    }
    t->x = fx_of(rd16(s->at), w) / (FX / 64) - (align == 1 ? wide / 2 : align == 2 ? wide : 0);
    t->y = fx_of(rd16(s->at + 2), h) / (FX / 64);
    t->box[0] = t->x / 64 - 2;
    t->box[1] = (t->y - (int)((int64_t)m[1] * t->size / m[0])) / 64 - 2;
    t->box[2] = (t->x + wide) / 64 + 2;
    t->box[3] = (t->y - (int)((int64_t)m[2] * t->size / m[0])) / 64 + 2;
    return 1;
}

static void swap_box(const dst_t *d, const int *box) {
    for (int y = box[1] > d->y0 ? box[1] : d->y0; y < box[3] && y < d->y1; y++) {
        for (int x = box[0] > d->x0 ? box[0] : d->x0; x < box[2] && x < d->x1; x++) {
            uint16_t *p = d->px + (size_t)(d->oy + y) * (size_t)d->stride + (size_t)(d->ox + x);
            *p = (uint16_t)(*p << 8 | *p >> 8);
        }
    }
}

// The letters blend in the wire order (moy_gfx_base.h): their box is turned to it and back.
static void draw_text(const dst_t *d, const shape_t *s) {
    line_t t;
    if (!text_line(s, d->w, d->h, &t)) {
        return;
    }
    if (!d->swap != !moy_gfx_swapped) {
        swap_box(d, t.box);
    }
    int x0 = d->x0 > t.box[0] ? d->x0 : t.box[0], x1 = d->x1 < t.box[2] ? d->x1 : t.box[2];
    int y0 = d->y0 > t.box[1] ? d->y0 : t.box[1], y1 = d->y1 < t.box[3] ? d->y1 : t.box[3];
    if (x0 < x1 && y0 < y1) {
        mg_path_text(d->px, (size_t)d->stride * (size_t)(d->oy + d->y1), d->stride, t.face, t.size,
                     t.x + d->ox * 64, t.y + d->oy * 64, t.c, (size_t)t.n, moy_gfx_order(pack(s->rgb[0])), 0, 0,
                     d->ox + x0, d->oy + y0, d->ox + x1, d->oy + y1);
    }
    if (!d->swap != !moy_gfx_swapped) {
        swap_box(d, t.box);
    }
}

static void draw_shape(const dst_t *d, const shape_t *s) {
    if (s->alpha == 0) {
        return;
    }
    if (s->kind == MG_BD_TEXT) {
        draw_text(d, s);
        return;
    }
    if (s->kind == MG_BD_WAVE) {
        draw_wave(d, s);
        return;
    }
    geo_t g;
    memset(&g, 0, sizeof(g));
    g.kind = s->kind;
    int a[5] = {0, 0, 0, 0, 0};
    for (int i = 0; i < s->nat && i < 5; i++) {
        a[i] = rd16(s->at + 2 * i);
    }
    int gy0 = 0, gh = d->h, ya = 0, yb = d->h;
    switch (s->kind) {
        case MG_BD_FILL:
            g.x1 = d->w * FX;
            g.y1 = d->h * FX;
            break;
        case MG_BD_BAND:
            gy0 = px_of(a[0], d->h);
            gh = px_of(a[1], d->h) - gy0;
            g.x1 = d->w * FX;
            g.y0 = gy0 * FX;
            g.y1 = (gy0 + gh) * FX;
            ya = gy0;
            yb = gy0 + gh;
            break;
        case MG_BD_RRECT: {
            int x0 = px_of(a[0], d->w), w = px_of(a[2], d->w);
            gy0 = px_of(a[1], d->h);
            gh = px_of(a[3], d->h);
            g.x0 = x0 * FX;
            g.x1 = (x0 + w) * FX;
            g.y0 = gy0 * FX;
            g.y1 = (gy0 + gh) * FX;
            int32_t r = fx_of(a[4], d->h), m = (w < gh ? w : gh) * FX / 2;
            g.r = r < 0 ? 0 : r > m ? m : r;
            ya = gy0;
            yb = gy0 + gh;
            break;
        }
        case MG_BD_POLY: {
            int32_t top = INT32_MAX, foot = INT32_MIN;
            g.np = s->nat / 2;
            for (int i = 0; i < g.np; i++) {
                g.px[i] = fx_of(rd16(s->at + 4 * i), d->w);
                g.py[i] = fx_of(rd16(s->at + 4 * i + 2), d->h);
                top = g.py[i] < top ? g.py[i] : top;
                foot = g.py[i] > foot ? g.py[i] : foot;
            }
            ya = floor_fx(top);
            yb = ceil_fx(foot);
            gy0 = ya;
            gh = yb - ya;
            break;
        }
        default: {
            g.cx = fx_of(a[0], d->w);
            g.cy = fx_of(a[1], d->h);
            g.rx = s->kind == MG_BD_ELLIPSE ? fx_of(a[2], d->w) : fx_of(a[2], d->h);
            g.ry = s->kind == MG_BD_ELLIPSE ? fx_of(a[3], d->h) : fx_of(a[2], d->h);
            if (g.rx <= 0 || g.ry <= 0) {
                return;
            }
            gy0 = (g.cy - g.ry) / FX;
            gh = 2 * g.ry / FX + 2;
            ya = floor_fx(g.cy - g.ry);
            yb = ceil_fx(g.cy + g.ry);
            if (s->kind == MG_BD_PIE) {
                int sweep = a[4] - a[3];
                while (sweep < 0) {
                    sweep += 360;
                }
                g.pie = sweep >= 360 ? 3 : sweep == 0 ? 0 : sweep <= 180 ? 1 : 2;
                sincos16(a[3], &g.ay, &g.ax);
                sincos16(a[4], &g.by, &g.bx);
            }
            break;
        }
    }
    draw_spans(d, s, &g, gy0, gh, ya, yb);
}

// The records' shapes counted, or -1: malformed, or more than `most`.
static int shapes(const uint8_t *rec, size_t n, int most) {
    int count = 0;
    for (size_t k = 0; k < n; count++) {
        size_t len = bd_read(rec + k, n - k, NULL);
        if (len == 0 || count >= most) {
            return -1;
        }
        k += len;
    }
    return count;
}

int mg_backdrop(uint16_t *px, size_t cap, int stride, int ox, int oy, int w, int h,
                const uint8_t *rec, size_t n, uint16_t bg, int swap,
                int cx0, int cy0, int cx1, int cy1) {
    if (px == NULL || stride <= 0 || w <= 0 || h <= 0) {
        return -1;
    }
    int rows = (int)(cap / (size_t)stride);
    dst_t d = {px, stride, ox, oy, w, h, swap, 0, 0, w, h};
    d.x0 = cx0 - ox > 0 ? cx0 - ox : 0;
    d.y0 = cy0 - oy > 0 ? cy0 - oy : 0;
    d.x1 = cx1 - ox < w ? cx1 - ox : w;
    d.y1 = cy1 - oy < h ? cy1 - oy : h;
    d.x0 = d.x0 > -ox ? d.x0 : -ox;
    d.y0 = d.y0 > -oy ? d.y0 : -oy;
    d.x1 = d.x1 < stride - ox ? d.x1 : stride - ox;
    d.y1 = d.y1 < rows - oy ? d.y1 : rows - oy;
    if (d.x0 >= d.x1 || d.y0 >= d.y1) {
        return 0;
    }
    for (int y = d.y0; y < d.y1; y++) {
        uint16_t *p = px + (size_t)(oy + y) * (size_t)stride + (size_t)(ox + d.x0);
        for (int x = d.x0; x < d.x1; x++) {
            *p++ = bg;
        }
    }
    int count = shapes(rec, n, MG_BD_SHAPES);
    if (count < 0) {
        return -1;
    }
    for (size_t k = 0; k < n;) {
        shape_t s;
        k += bd_read(rec + k, n - k, &s);
        if (s.kind == MG_BD_POLY && h > w) {
            // upright a polygon keeps its shape: laid on a 5:3 surface half as wide again as
            // this one, whose bottom right corner is this one's
            dst_t v = d;
            v.w = w * 3 / 2;
            v.h = v.w * 3 / 5;
            int dx = w - v.w, dy = h - v.h;
            v.ox += dx, v.x0 -= dx, v.x1 -= dx;
            v.oy += dy, v.y0 -= dy, v.y1 -= dy;
            v.y0 = v.y0 > 0 ? v.y0 : 0;
            if (v.y0 < v.y1) {
                draw_shape(&v, &s);
            }
            continue;
        }
        draw_shape(&d, &s);
    }
    return count;
}

// -- a drawing --------------------------------------------------------------------

#define HEAD 8

int mg_is_drawing(const uint8_t *f, size_t n) {
    return n >= HEAD && memcmp(f, "MSHP\1", 5) == 0;
}

// The pixels shape `s` can touch on a w x h surface, grown into box.
static void grow(const shape_t *s, int w, int h, int box[4]) {
    int a[5] = {0, 0, 0, 0, 0}, x0 = 0, y0 = 0, x1 = w, y1 = h;
    for (int i = 0; i < s->nat && i < 5; i++) {
        a[i] = rd16(s->at + 2 * i);
    }
    switch (s->kind) {
        case MG_BD_FILL:
            break;
        case MG_BD_BAND:
            y0 = px_of(a[0], h);
            y1 = px_of(a[1], h);
            break;
        case MG_BD_RRECT:
            x0 = px_of(a[0], w);
            y0 = px_of(a[1], h);
            x1 = x0 + px_of(a[2], w);
            y1 = y0 + px_of(a[3], h);
            break;
        case MG_BD_TEXT: {
            line_t t;
            if (!text_line(s, w, h, &t)) {
                return;
            }
            x0 = t.box[0];
            y0 = t.box[1];
            x1 = t.box[2];
            y1 = t.box[3];
            break;
        }
        case MG_BD_WAVE:                // its curve may pass its points: the surface whole
            break;
        case MG_BD_POLY:
            x0 = y0 = 1 << 20;
            x1 = y1 = -(1 << 20);
            for (int i = 0; i < s->nat; i += 2) {
                int x = px_of(rd16(s->at + 2 * i), w), y = px_of(rd16(s->at + 2 * i + 2), h);
                x0 = x < x0 ? x : x0;
                x1 = x > x1 ? x : x1;
                y0 = y < y0 ? y : y0;
                y1 = y > y1 ? y : y1;
            }
            break;
        default: {
            int rx = s->kind == MG_BD_ELLIPSE ? px_of(a[2], w) : px_of(a[2], h);
            int ry = s->kind == MG_BD_ELLIPSE ? px_of(a[3], h) : rx, cx = px_of(a[0], w), cy = px_of(a[1], h);
            x0 = cx - rx;
            x1 = cx + rx;
            y0 = cy - ry;
            y1 = cy + ry;
            break;
        }
    }
    x0 -= 2;
    y0 -= 2;
    x1 += 2;
    y1 += 2;
    x0 = x0 < 0 ? 0 : x0;
    y0 = y0 < 0 ? 0 : y0;
    x1 = x1 > w ? w : x1;
    y1 = y1 > h ? h : y1;
    if (x0 >= x1 || y0 >= y1) {
        return;
    }
    int none = box[0] >= box[2];
    box[0] = none || x0 < box[0] ? x0 : box[0];
    box[1] = none || y0 < box[1] ? y0 : box[1];
    box[2] = none || x1 > box[2] ? x1 : box[2];
    box[3] = none || y1 > box[3] ? y1 : box[3];
}

int mg_drawing(uint16_t *px, int w, int h, const uint8_t *f, size_t n, int swap,
               int cx0, int cy0, int cx1, int cy1) {
    if (px == NULL || w <= 0 || h <= 0 || !mg_is_drawing(f, n)
        || shapes(f + HEAD, n - HEAD, MG_DRAWING_SHAPES) < 0) {
        return -1;
    }
    cx0 = cx0 < 0 ? 0 : cx0;
    cy0 = cy0 < 0 ? 0 : cy0;
    cx1 = cx1 > w ? w : cx1;
    cy1 = cy1 > h ? h : cy1;
    dst_t d = {px, w, 0, 0, w, h, swap, cx0, cy0, cx1, cy1};
    uint16_t bg = wire(&d, pack(f + 5));
    for (int y = cy0; y < cy1; y++) {
        for (int x = cx0; x < cx1; x++) {
            px[(size_t)y * (size_t)w + (size_t)x] = bg;
        }
    }
    int count = 0;
    for (size_t k = HEAD; k < n;) {
        shape_t s;
        int box[4] = {0, 0, 0, 0};
        k += bd_read(f + k, n - k, &s);
        grow(&s, w, h, box);
        if (box[0] < cx1 && box[2] > cx0 && box[1] < cy1 && box[3] > cy0) {
            draw_shape(&d, &s);
            count++;
        }
    }
    return count;
}

int mg_drawing_moved(const uint8_t *a, size_t an, const uint8_t *b, size_t bn,
                     int w, int h, int box[4]) {
    box[0] = box[1] = box[2] = box[3] = 0;
    if (!mg_is_drawing(a, an) || !mg_is_drawing(b, bn) || memcmp(a, b, HEAD) != 0) {
        return 0;
    }
    size_t i = HEAD, j = HEAD;
    while (i < an && j < bn) {
        shape_t s, t;
        size_t li = bd_read(a + i, an - i, &s), lj = bd_read(b + j, bn - j, &t);
        if (!li || !lj) {
            return 0;
        }
        if (li != lj || memcmp(a + i, b + j, li) != 0) {
            grow(&s, w, h, box);
            grow(&t, w, h, box);
        }
        i += li;
        j += lj;
    }
    return i == an && j == bn;
}
