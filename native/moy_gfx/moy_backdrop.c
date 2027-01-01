// moy_backdrop: a theme's backdrop rasterised (moy_backdrop.h).
//
// Integer only, so the host, the boards and the browser draw the same pixels.
// Geometry is in FX units (1/256 px). A shape's coverage of a pixel is its
// exact horizontal coverage averaged over four sub-rows (a wave's: its exact
// vertical coverage over four sub-columns), quantised to 16 levels. It runs once per theme load and mode switch, so it
// takes the build's optimisation, not the compositor's -O3.

#include <math.h>
#include <stdio.h>
#include <string.h>

#include "moy_backdrop.h"
#include "moy_gfx_base.h"
#include "moy_path.h"

// The outline letters: an image or a harness without them draws no text.
#pragma weak mg_path_text
#pragma weak moy_path_width
#pragma weak moy_path_metrics

#define FX 256
#define EASED 1024
#define STRIP 64      // a wave's columns evaluated at once
#define SEG 24        // a wave's samples per segment between two points

static const uint8_t BAYER[16] = {0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5};
static const int8_t AT[MG_BD_KINDS] = {0, 2, 3, 4, 5, 5, -1, -1, -1, 14, 6};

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
    uint8_t see[MG_BD_STOPS];             // ...and its alpha, a run's alone
    const uint8_t *at;
    const uint8_t *to, *turn;             // on its way to a shape with these numbers, or round (an ease's)
    int e;                                // ...so far of it, EASED all
} shape_t;

typedef struct {
    uint16_t *px;
    int stride, ox, oy, w, h, swap;
    int x0, y0, x1, y1;                   // the clip, in surface coordinates
    int32_t mx, my;                       // a move's way so far (FX)
    int layer;                            // which shape of its drawing this is, -1 a theme's
} dst_t;

#define RUN 64        // a colour run's steps

// A colour run over a shape's box, across it or round its middle: its colours in 1/256 of a RGB565 step, and
// how a pixel's place there gives its step.
typedef struct {
    uint16_t v[RUN][3];
    uint8_t a[RUN];
    int round;
    int64_t x0, y0;                       // 1/65536 of the run, or of the way to the rim, at pixel 0
    int32_t dx, dy;                       // ...and a pixel's
} grad_t;

typedef struct {
    uint8_t a[3], b[3];
    int f, dither;                        // 1: a and b by f; 2: `four`, a colour a column of 4
    uint8_t four[4][3];
    uint16_t v[3];                        // ...of 2, the colour itself in 1/256 of a RGB565 step
    const grad_t *g;                      // 3: a colour run, `at` its row's part of it
    int32_t at;
} rowp_t;

static void sincos16(int deg, int32_t *s, int32_t *c);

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
    if (kind >= MG_BD_KINDS || mode > MG_BD_ROUND || ns < 1 || ns > MG_BD_STOPS
        || (mode == 1 && (steps < 2 || steps > 64))
        || !at_ok(kind, nat)) {
        return 0;
    }
    const int runs = mode >= MG_BD_ACROSS;
    size_t len = 6 + (size_t)(5 + runs) * (size_t)ns + 2 * (size_t)nat;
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
            const uint8_t *c = p + 6 + (5 + runs) * i;
            int t = rd16(c);
            t = t < 0 ? 0 : t > 1000 ? 1000 : t;
            s->t[i] = (int32_t)((int64_t)t * 65536 / 1000);
            s->rgb[i][0] = mode >= 3 ? c[2] : q5(c[2]);
            s->rgb[i][1] = mode >= 3 ? c[3] : q6(c[3]);
            s->rgb[i][2] = mode >= 3 ? c[4] : q5(c[4]);
            s->see[i] = runs ? c[5] : 255;
        }
        s->at = p + 6 + (5 + runs) * ns;
        s->to = s->turn = NULL;
        s->e = 0;
    }
    return len;
}

static int is_shape(int kind) {
    return kind != MG_BD_MOVE && kind != MG_BD_EASE;
}

// -- paint and plot ---------------------------------------------------------------

// Row y's colour v (8 bits a channel, 8 more under them) as the 4x4 order's four columns show it.
static void row_fine(const int32_t *v, int y, rowp_t *rp) {
    rp->dither = 2;
    for (int k = 0; k < 3; k++) {
        rp->v[k] = (uint16_t)(v[k] * (k == 1 ? 63 : 31) / 255);
    }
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

// The root of n / 256, in 256ths.
static const uint8_t ROOT[256] = {
    11, 19, 25, 29, 33, 37, 40, 43, 46, 49, 51, 54, 56, 58, 60, 62, 64, 66, 68, 70,
    72, 74, 75, 77, 79, 80, 82, 83, 85, 86, 88, 89, 91, 92, 93, 95, 96, 97, 99, 100,
    101, 103, 104, 105, 106, 107, 109, 110, 111, 112, 113, 114, 115, 117, 118, 119, 120, 121, 122, 123,
    124, 125, 126, 127, 128, 129, 130, 131, 132, 133, 134, 135, 136, 137, 138, 139, 139, 140, 141, 142,
    143, 144, 145, 146, 147, 147, 148, 149, 150, 151, 152, 153, 153, 154, 155, 156, 157, 157, 158, 159,
    160, 161, 161, 162, 163, 164, 165, 165, 166, 167, 168, 168, 169, 170, 171, 171, 172, 173, 174, 174,
    175, 176, 177, 177, 178, 179, 179, 180, 181, 182, 182, 183, 184, 184, 185, 186, 186, 187, 188, 188,
    189, 190, 190, 191, 192, 192, 193, 194, 194, 195, 196, 196, 197, 198, 198, 199, 200, 200, 201, 202,
    202, 203, 203, 204, 205, 205, 206, 207, 207, 208, 208, 209, 210, 210, 211, 211, 212, 213, 213, 214,
    214, 215, 216, 216, 217, 217, 218, 219, 219, 220, 220, 221, 221, 222, 223, 223, 224, 224, 225, 225,
    226, 227, 227, 228, 228, 229, 229, 230, 231, 231, 232, 232, 233, 233, 234, 234, 235, 235, 236, 237,
    237, 238, 238, 239, 239, 240, 240, 241, 241, 242, 242, 243, 243, 244, 245, 245, 246, 246, 247, 247,
    248, 248, 249, 249, 250, 250, 251, 251, 252, 252, 253, 253, 254, 254, 255, 255,
};

// The colour run of `s` over the box (FX) of what it paints.
static void grade(const shape_t *s, int32_t x0, int32_t y0, int32_t x1, int32_t y1, grad_t *g) {
    int k = 0;
    for (int i = 0; i < RUN; i++) {
        const int32_t t = i * 65536 / (RUN - 1);
        while (k < s->ns - 2 && t > s->t[k + 1]) {
            k++;
        }
        const int o = s->ns > 1 ? k + 1 : k;
        const int32_t far = s->t[o] - s->t[k];
        int32_t f = far > 0 ? (int32_t)((int64_t)(t - s->t[k]) * 256 / far) : t >= s->t[o] ? 256 : 0;
        f = f < 0 ? 0 : f > 256 ? 256 : f;
        for (int c = 0; c < 3; c++) {
            const int32_t v = s->rgb[k][c] * (256 - f) + s->rgb[o][c] * f;
            g->v[i][c] = (uint16_t)(v * (c == 1 ? 63 : 31) / 255);
        }
        g->a[i] = (uint8_t)((s->see[k] * (256 - f) + s->see[o] * f) >> 8);
    }
    const int64_t w = (int64_t)x1 - x0 > FX ? (int64_t)x1 - x0 : FX, h = (int64_t)y1 - y0 > FX ? (int64_t)y1 - y0 : FX;
    g->round = s->mode == MG_BD_ROUND;
    if (g->round) {                       // from -1 to 1 over the box, its middle where `steps` has it
        const int32_t mx = ((s->steps >> 4 ^ 8) - 8) * 8192, my = (((s->steps & 15) ^ 8) - 8) * 8192;
        g->dx = (int32_t)(131072 * FX / w);
        g->dy = (int32_t)(131072 * FX / h);
        g->x0 = -131072LL * x0 / w - 65536 - mx + g->dx / 2;
        g->y0 = -131072LL * y0 / h - 65536 - my + g->dy / 2;
    } else {
        int32_t sn, cs;
        sincos16(s->steps * 360 / 256, &sn, &cs);
        const int64_t all = (w * (cs < 0 ? -cs : cs) + h * (sn < 0 ? -sn : sn)) / 16384;
        g->dx = (int32_t)(65536LL * FX * cs / 16384 / all);
        g->dy = (int32_t)(65536LL * FX * sn / 16384 / all);
        g->x0 = -65536LL * (cs < 0 ? x1 : x0) * cs / 16384 / all + g->dx / 2;
        g->y0 = -65536LL * (sn < 0 ? y1 : y0) * sn / 16384 / all + g->dy / 2;
    }
}

static int32_t within(int64_t t) {
    return t > 131071 ? 131071 : t < -131071 ? -131071 : (int32_t)t;
}

// Its step where x has come to `t` and y to `at`.
static int grade_at(const grad_t *g, int32_t at, int32_t t) {
    if (g->round) {
        const int32_t v = within(t) >> 2;
        const uint32_t q = (uint32_t)(v * v) + (uint32_t)at;        // 1 << 28 at the rim
        return q >= 1u << 28 ? RUN - 1 : ROOT[q >> 20] >> 2;
    }
    t = (t + at) >> 10;
    return t < 0 ? 0 : t >= RUN ? RUN - 1 : t;
}

// Row y's paint over the shape's rows gy0 .. gy0 + gh, or its row of the colour run g.
static __attribute__((noinline)) void row_paint(const shape_t *s, const grad_t *g, int y, int gy0, int gh, rowp_t *rp) {
    rp->dither = 0;
    if (g != NULL) {
        const int32_t v = within(g->y0 + (int64_t)y * g->dy);
        rp->dither = 3;
        rp->g = g;
        rp->at = g->round ? (v >> 2) * (v >> 2) : v;
        return;
    }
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

// A drawing's colour `c` (1/256 of a RGB565 step) over what lies there: mixed in 1/65536 of a step, and
// what the step drops spread by the 4x4 order. A drawing lays many faint shapes on one pixel, so each shape's order stands
// a golden step from the one before: the pixel then rounds up as often as it should, and its error
// stays within a step or two whatever their number.
static uint16_t mix_fine(uint16_t v, const uint16_t c[3], int x, int y, int m, int layer) {
    const uint32_t a = (uint32_t)(m + (m >> 7)), b = 256 - a;
    const uint32_t t = (BAYER[(y & 3) * 4 + (x & 3)] * 4096u + 2048u + (uint32_t)layer * 40503u) & 0xffff;
    const uint32_t r = (c[0] * a + ((uint32_t)(v >> 11) << 8) * b + t) >> 16;
    const uint32_t g = (c[1] * a + ((uint32_t)((v >> 5) & 63) << 8) * b + t) >> 16;
    const uint32_t l = (c[2] * a + ((uint32_t)(v & 31) << 8) * b + t) >> 16;
    return (uint16_t)(r << 11 | g << 5 | l);
}

// Row y of a colour run from xa to xb, under coverage m.
static void run_graded(const dst_t *d, const rowp_t *rp, int xa, int xb, int y, int m) {
    const grad_t *g = rp->g;
    const int layer = d->layer < 0 ? 0 : d->layer;
    int64_t from = g->x0 + (int64_t)xa * g->dx;
    int32_t t = from > 1 << 29 ? 1 << 29 : from < -(1 << 29) ? -(1 << 29) : (int32_t)from;
    uint16_t *p = d->px + (size_t)(d->oy + y) * (size_t)d->stride + (size_t)(d->ox + xa);
    for (int x = xa; x < xb; x++, p++, t += g->dx) {
        const int i = grade_at(g, rp->at, t), a = m == 255 ? g->a[i] : m * g->a[i] / 255;
        if (a > 0) {
            *p = wire(d, mix_fine(wire(d, *p), g->v[i], x, y, a, layer));
        }
    }
}

// Pixel (x, y) of the surface under coverage m (0..255, its alpha applied).
static void plot(const dst_t *d, const rowp_t *rp, int x, int y, int m) {
    if (m <= 0) {
        return;
    }
    if (rp->dither == 3) {
        run_graded(d, rp, x, x + 1, y, m);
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
    if (d->layer >= 0) {
        const uint16_t own[3] = {(uint16_t)(c[0] >> 3 << 8), (uint16_t)(c[1] >> 2 << 8), (uint16_t)(c[2] >> 3 << 8)};
        *p = wire(d, mix_fine(v, rp->dither == 2 ? rp->v : own, x, y, m, d->layer));
        return;
    }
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
    if (rp->dither == 3) {
        run_graded(d, rp, xa, xb, y, alpha);
        return;
    }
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
static void draw_spans(const dst_t *d, const shape_t *s, geo_t *g, const grad_t *of,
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
        row_paint(s, of, y, gy0, gh, &rp);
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
            row_paint(s, NULL, y, gy0, gh, &rp);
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
    const int32_t a = v * dim;            // (v and dim are 16-bit; 32 bits hold each step)
    return a / 1000 * FX + a % 1000 * FX / 1000;
}

// round(v * dim / 1000), half up; v and dim are 16-bit, which 32 bits hold.
static int px_of(int v, int dim) {
    int32_t a = v * dim * 2 + 1000;
    return a >= 0 ? a / 2000 : -((-a + 1999) / 2000);
}

// Number `i` of shape `s` on an axis `dim` long (FX), where its ease has it.
static int32_t on_way(const shape_t *s, int i, int dim) {
    const int32_t a = fx_of(rd16(s->at + 2 * i), dim);
    if (s->to == NULL) {
        return a;
    }
    const int32_t d = fx_of(rd16(s->to + 2 * i), dim) - a;
    return a + d / EASED * s->e + d % EASED * s->e / EASED;
}

// ...the same in whole pixels.
static int px_way(const shape_t *s, int i, int dim) {
    return s->to == NULL ? px_of(rd16(s->at + 2 * i), dim) : (int)((on_way(s, i, dim) + FX / 2) >> 8);
}

// The point (*x, *y) (FX) of shape `s` taken round its ease's middle.
static void round_way(const shape_t *s, int w, int h, int32_t *x, int32_t *y) {
    if (s->turn == NULL) {
        return;
    }
    const uint8_t *m = s->turn;
    const float a = (float)rd16(m + 10) * (float)s->e / (float)EASED * 0.00174532925f, sn = sinf(a), cs = cosf(a);
    const float flat = (float)rd16(m + 8) / 1000.0f;
    const int32_t cx = fx_of(rd16(m + 4), w), cy = fx_of(rd16(m + 6), h);
    const float dx = (float)(*x - cx), dy = flat > 0 ? (float)(*y - cy) / flat : 0;
    *x = cx + (int32_t)(dx * cs - dy * sn);
    *y = cy + (int32_t)((dx * sn + dy * cs) * flat);
}

// A text shape's line, placed (26.6) and measured in pixels: 0 where none can be drawn.
// The offset (FX) of a move's shapes at `t` ms, to a quarter of a pixel: what goes slower than
// that is redrawn no more often than it shows.
__attribute__((noinline))
static void move_at(const shape_t *s, int w, int h, uint32_t t, int32_t *mx, int32_t *my) {
    int m[10];
    for (int i = 0; i < 10; i++) {
        m[i] = rd16(s->at + 2 * i);
    }
    const int64_t uw = (int64_t)w * FX, uh = (int64_t)h * FX;
    const int64_t sx = m[5] * uw / 1000, sy = m[6] * uh / 1000;
    int64_t x = m[1] * uw / 1000 + m[3] * uw * (int64_t)t / 10000000;
    int64_t y = m[2] * uh / 1000 + m[4] * uh * (int64_t)t / 10000000;
    if (sx > 0) {
        x %= sx;
        x += x < 0 ? sx : 0;
    }
    if (sy > 0) {
        y %= sy;
        y += y < 0 ? sy : 0;
    }
    if (sy > 0 && sx <= 0 && m[4] != 0) {
        x = m[1] * uw / 1000 + m[3] * uw * y / (m[4] * uh);
    } else if (sx > 0 && sy <= 0 && m[3] != 0) {
        y = m[2] * uh / 1000 + m[4] * uh * x / (m[3] * uw);
    }
    if (m[7] != 0 && m[8] > 0) {
        const uint32_t every = (uint32_t)m[8] * 100u;
        const uint32_t q = (uint32_t)((int64_t)(t % every) * (360 * 64) / (int64_t)every)
                           + (uint32_t)((m[9] % 1000 + 1000) % 1000) * (360u * 64u) / 1000u;
        int32_t a, b, c;
        sincos16((int)(q / 64u), &a, &c);
        sincos16((int)(q / 64u) + 1, &b, &c);
        x += m[7] * uw / 1000 * (a + (b - a) * (int32_t)(q % 64u) / 64) / 16384;
    }
    *mx = (int32_t)x & ~(FX / 4 - 1);
    *my = (int32_t)y & ~(FX / 4 - 1);
}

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

static int near_px(int32_t fx) {
    return floor_fx(fx + FX / 2);
}

// How far a rounded box is taken round by its middle's way: it stays upright.
static void corner_way(const shape_t *s, int w, int h, int *dx, int *dy) {
    const int32_t x0 = fx_of(rd16(s->at), w) + fx_of(rd16(s->at + 4), w) / 2;
    const int32_t y0 = fx_of(rd16(s->at + 2), h) + fx_of(rd16(s->at + 6), h) / 2;
    int32_t x = x0, y = y0;
    round_way(s, w, h, &x, &y);
    *dx = near_px(x - x0);
    *dy = near_px(y - y0);
}

// The spans of a shape that a colour run paints. Not inline: its colours are half a KB of stack.
static __attribute__((noinline)) void draw_graded(const dst_t *d, const shape_t *s, geo_t *g, int gy0, int gh,
                                                  int ya, int yb) {
    grad_t t;
    int32_t x0 = g->x0, y0 = g->y0, x1 = g->x1, y1 = g->y1;
    if (g->kind == MG_BD_POLY) {
        x0 = y0 = INT32_MAX, x1 = y1 = INT32_MIN;
        for (int i = 0; i < g->np; i++) {
            x0 = g->px[i] < x0 ? g->px[i] : x0;
            x1 = g->px[i] > x1 ? g->px[i] : x1;
            y0 = g->py[i] < y0 ? g->py[i] : y0;
            y1 = g->py[i] > y1 ? g->py[i] : y1;
        }
    } else if (g->rx > 0) {
        x0 = g->cx - g->rx, x1 = g->cx + g->rx, y0 = g->cy - g->ry, y1 = g->cy + g->ry;
    }
    grade(s, x0, y0, x1, y1, &t);
    draw_spans(d, s, g, &t, gy0, gh, ya, yb);
}

static void draw_shape(const dst_t *d, const shape_t *s) {
    if (s->alpha == 0 || !is_shape(s->kind)) {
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
        a[i] += s->to != NULL ? (rd16(s->to + 2 * i) - a[i]) * s->e / EASED : 0;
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
            int dx, dy;
            corner_way(s, d->w, d->h, &dx, &dy);
            int x0 = px_way(s, 0, d->w) + near_px(d->mx) + dx, w = px_way(s, 2, d->w);
            gy0 = px_way(s, 1, d->h) + near_px(d->my) + dy;
            gh = px_way(s, 3, d->h);
            g.x0 = x0 * FX;
            g.x1 = (x0 + w) * FX;
            g.y0 = gy0 * FX;
            g.y1 = (gy0 + gh) * FX;
            int32_t r = on_way(s, 4, d->h), m = (w < gh ? w : gh) * FX / 2;
            g.r = r < 0 ? 0 : r > m ? m : r;
            ya = gy0;
            yb = gy0 + gh;
            break;
        }
        case MG_BD_POLY: {
            int32_t top = INT32_MAX, foot = INT32_MIN;
            g.np = s->nat / 2;
            for (int i = 0; i < g.np; i++) {
                g.px[i] = on_way(s, 2 * i, d->w);
                g.py[i] = on_way(s, 2 * i + 1, d->h);
                round_way(s, d->w, d->h, &g.px[i], &g.py[i]);
                g.px[i] += d->mx;
                g.py[i] += d->my;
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
            g.cx = on_way(s, 0, d->w);
            g.cy = on_way(s, 1, d->h);
            round_way(s, d->w, d->h, &g.cx, &g.cy);
            g.cx += d->mx;
            g.cy += d->my;
            g.rx = on_way(s, 2, s->kind == MG_BD_ELLIPSE ? d->w : d->h);
            g.ry = s->kind == MG_BD_ELLIPSE ? on_way(s, 3, d->h) : g.rx;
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
    if (s->mode >= MG_BD_ACROSS) {
        draw_graded(d, s, &g, gy0, gh, ya, yb);
    } else {
        draw_spans(d, s, &g, NULL, gy0, gh, ya, yb);
    }
}

// The records' shapes counted, or -1: malformed, or more than `most`. What an ease's shapes become is
// none of its own.
static int shapes(const uint8_t *rec, size_t n, int most) {
    int count = 0, pairs = 0;             // `pairs`: the records of an ease still to come
    for (size_t k = 0; k < n;) {
        shape_t s;
        size_t len = bd_read(rec + k, n - k, &s);
        if (len == 0 || (pairs > 0 && !is_shape(s.kind))) {
            return -1;
        }
        if (s.kind == MG_BD_EASE) {
            const int all = rd16(s.at), turns = rd16(s.at + 10) != 0;
            pairs = all < 0 || all > MG_DRAWING_SHAPES ? -1 : turns ? all : 2 * all;
            if (pairs < 0) {
                return -1;
            }
            count += turns ? 0 : -all;
        } else {
            count += is_shape(s.kind);
            pairs -= pairs > 0;
        }
        if (count > most) {
            return -1;
        }
        k += len;
    }
    return pairs > 0 ? -1 : count;
}

int mg_backdrop(uint16_t *px, size_t cap, int stride, int ox, int oy, int w, int h,
                const uint8_t *rec, size_t n, uint16_t bg, int swap,
                int cx0, int cy0, int cx1, int cy1) {
    if (px == NULL || stride <= 0 || w <= 0 || h <= 0) {
        return -1;
    }
    int rows = (int)(cap / (size_t)stride);
    dst_t d = {px, stride, ox, oy, w, h, swap, 0, 0, w, h, 0, 0, -1};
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
#define QUICK 8               // pixels a second: a quarter of one each picture at 30 a second

int mg_is_drawing(const uint8_t *f, size_t n) {
    return n >= HEAD && memcmp(f, "MSHP\1", 5) == 0;
}

int mg_drawing_moves(const uint8_t *f, size_t n) {
    shape_t s;
    for (size_t k = HEAD, len; k < n && (len = bd_read(f + k, n - k, &s)) != 0; k += len) {
        if (!is_shape(s.kind)) {
            return 1;
        }
    }
    return 0;
}

void mg_drawing_fault(const uint8_t *f, size_t n, char *out, size_t cap) {
    if (!mg_is_drawing(f, n)) {
        snprintf(out, cap, "not a drawing of version 1");
        return;
    }
    int count = 0, pairs = 0, at = 1;
    for (size_t k = HEAD, len; k < n; k += len, at++) {
        shape_t s;
        const uint8_t *r = f + k;
        len = bd_read(r, n - k, &s);
        if (len == 0) {
            if (n - k < 6) {
                snprintf(out, cap, "the drawing is cut short in record %d", at);
            } else {
                snprintf(out, cap, "record %d of the drawing can't be read: kind %d, paint %d, %d stops, %d numbers",
                         at, r[0], r[1], r[4], r[5]);
            }
            return;
        }
        if (pairs > 0 && !is_shape(s.kind)) {
            break;
        }
        if (s.kind == MG_BD_EASE) {
            const int all = rd16(s.at), turns = rd16(s.at + 10) != 0;
            if (all < 0 || all > MG_DRAWING_SHAPES) {
                pairs = 1;
                break;
            }
            pairs = turns ? all : 2 * all;
            count -= turns ? 0 : all;
        } else {
            count += is_shape(s.kind);
            pairs -= pairs > 0;
        }
    }
    if (pairs > 0) {
        snprintf(out, cap, "an ease of the drawing lacks its shapes at record %d", at);
    } else {
        snprintf(out, cap, "%d shapes in the drawing, at most %d are drawn", count, MG_DRAWING_SHAPES);
    }
}

size_t mg_drawing_eases(const uint8_t *f, size_t n) {
    for (size_t k = HEAD, len; k < n && (len = bd_read(f + k, n - k, NULL)) != 0; k += len) {
        if (f[k] == MG_BD_EASE) {
            return k;
        }
    }
    return 0;
}

// The pixels shape `s` can touch, (mx, my) (FX) from its place on a w x h surface and past its edges:
// into `at`, 0 where there are none.
static int span(const shape_t *s, int w, int h, int32_t mx, int32_t my, int at[4]) {
    int a[5] = {0, 0, 0, 0, 0}, x0 = 0, y0 = 0, x1 = w, y1 = h;
    for (int i = 0; i < s->nat && i < 5; i++) {
        a[i] = rd16(s->at + 2 * i);
    }
    switch (s->kind) {
        case MG_BD_MOVE:
        case MG_BD_EASE:
            return 0;
        case MG_BD_FILL:
            break;
        case MG_BD_BAND:
            y0 = px_of(a[0], h);
            y1 = px_of(a[1], h);
            break;
        case MG_BD_RRECT: {
            int dx, dy;
            corner_way(s, w, h, &dx, &dy);
            x0 = px_way(s, 0, w) + dx;
            y0 = px_way(s, 1, h) + dy;
            x1 = x0 + px_way(s, 2, w);
            y1 = y0 + px_way(s, 3, h);
            break;
        }
        case MG_BD_TEXT: {
            line_t t;
            if (!text_line(s, w, h, &t)) {
                return 0;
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
                int32_t fx = on_way(s, i, w), fy = on_way(s, i + 1, h);
                round_way(s, w, h, &fx, &fy);
                int x = near_px(fx), y = near_px(fy);
                x0 = x < x0 ? x : x0;
                x1 = x > x1 ? x : x1;
                y0 = y < y0 ? y : y0;
                y1 = y > y1 ? y : y1;
            }
            break;
        default: {
            int rx = px_way(s, 2, s->kind == MG_BD_ELLIPSE ? w : h);
            int ry = s->kind == MG_BD_ELLIPSE ? px_way(s, 3, h) : rx;
            int32_t fx = on_way(s, 0, w), fy = on_way(s, 1, h);
            round_way(s, w, h, &fx, &fy);
            int cx = near_px(fx), cy = near_px(fy);
            x0 = cx - rx;
            x1 = cx + rx;
            y0 = cy - ry;
            y1 = cy + ry;
            break;
        }
    }
    if (s->kind != MG_BD_WAVE && s->kind != MG_BD_TEXT) {
        x0 += floor_fx(mx), x1 += ceil_fx(mx);
        y0 += floor_fx(my), y1 += ceil_fx(my);
    }
    x0 -= 2;
    y0 -= 2;
    x1 += 2;
    y1 += 2;
    at[0] = x0, at[1] = y0, at[2] = x1, at[3] = y1;
    return 1;
}

// ...those of them on the surface grown into box.
static void grow(const shape_t *s, int w, int h, int32_t mx, int32_t my, int box[4]) {
    int at[4];
    if (!span(s, w, h, mx, my, at)) {
        return;
    }
    int x0 = at[0], y0 = at[1], x1 = at[2], y1 = at[3];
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

// A drawing's records read one by one, each shape with its move's offset and as its ease has it at `t`,
// the eases' own time from `t0` on.
typedef struct {
    const uint8_t *f;
    size_t n, k;
    int w, h, left;
    int32_t mx, my;
    int in[4];                            // the move's own clip, none where in[2] is 0
    int pairs, turns, done;               // the shapes of the ease still to come, and how far it is (EASED)
    size_t ease;                          // ...and its record
    uint32_t t, t0;
} walk_t;

static void clip_of(const shape_t *s, int w, int h, int in[4]) {
    for (int i = 0; i < 4; i++) {
        in[i] = px_of(rd16(s->at + 20 + 2 * i), i & 1 ? h : w);
    }
}

// `box` cut to `in`, where that is one.
static void cut(int box[4], const int in[4]) {
    for (int i = 0; i < 4 && in[2] > 0; i++) {
        box[i] = i < 2 ? (box[i] > in[i] ? box[i] : in[i]) : (box[i] < in[i] ? box[i] : in[i]);
    }
}

static size_t next_shape(walk_t *v, shape_t *s) {
    size_t len = v->k < v->n ? bd_read(v->f + v->k, v->n - v->k, s) : 0;
    v->k += len;
    if (len != 0 && s->kind == MG_BD_MOVE) {
        v->left = rd16(s->at);
        move_at(s, v->w, v->h, v->t, &v->mx, &v->my);
        clip_of(s, v->w, v->h, v->in);
    } else if (len != 0 && s->kind == MG_BD_EASE) {
        const int all = rd16(s->at + 2);
        const uint32_t past = v->t - v->t0;
        v->ease = v->k - len;
        v->pairs = rd16(s->at);
        v->turns = rd16(s->at + 10) != 0;
        v->done = (int32_t)past < 0 ? 0 : all <= 0 || past >= (uint32_t)all ? EASED : (int)(past * EASED / (uint32_t)all);
    } else if (len != 0 && v->left-- <= 0) {
        v->left = 0;
        v->mx = v->my = v->in[2] = 0;
    }
    return len;
}

static int far_of(int32_t a, int32_t b, int32_t far) {
    const int32_t d = a < b ? b - a : a - b;
    return d > far ? d : far;
}

// Shape `s` can stand between itself and `o`.
static int eases(const shape_t *s, const shape_t *o) {
    return s->kind == o->kind && s->nat == o->nat && s->ns == o->ns && s->mode == o->mode
        && (s->mode < MG_BD_ACROSS || s->steps == o->steps)
        && (s->kind == MG_BD_CIRCLE || s->kind == MG_BD_ELLIPSE || s->kind == MG_BD_RRECT || s->kind == MG_BD_PIE
            || s->kind == MG_BD_POLY);
}

// `done` in steps of half a pixel of its way, or 4 levels of a colour, so that what goes slower than that
// is redrawn no more often than it shows; their count a power of two, so that shapes of other ways step
// at the same moments and the frames between draw none of them.
static int stepped(const shape_t *s, const shape_t *o, int w, int h, int done) {
    int32_t far = 0;
    for (int i = 0; i < s->nat; i++) {
        const int dim = s->kind == MG_BD_PIE && i > 2 ? 1000 : i & 1 ? h : w;
        far = far_of(fx_of(rd16(s->at + 2 * i), dim), fx_of(rd16(o->at + 2 * i), dim), far);
    }
    int32_t tint = far_of(s->alpha, o->alpha, 0);
    for (int i = 0; i < s->ns; i++) {
        tint = far_of(s->see[i], o->see[i], tint);
    }
    for (int i = 0; i < 3 * s->ns; i++) {
        tint = far_of(s->rgb[i / 3][i % 3], o->rgb[i / 3][i % 3], tint);
    }
    const int32_t a = (far + FX / 2 - 1) / (FX / 2), b = (tint + 3) / 4, want = a > b ? a : b;
    int steps = want > 0;
    while (steps < want && steps < EASED) {
        steps *= 2;
    }
    return done * steps / EASED * EASED / (steps ? steps : 1);
}

// *s, read, as its ease has it: `e` of its way to the record at `to`, or round the ease at `to`.
static void eased(const uint8_t *f, size_t n, shape_t *s, uint32_t to, int e) {
    shape_t o;
    if (e == 0 || bd_read(f + to, n - to, &o) == 0) {
        return;
    }
    s->e = e;
    if (o.kind == MG_BD_EASE) {
        s->turn = o.at;
        return;
    }
    s->to = o.at;
    s->alpha += (o.alpha - s->alpha) * e / EASED;
    for (int i = 0; i < s->ns; i++) {
        s->t[i] += (o.t[i] - s->t[i]) * e / EASED;
        s->see[i] = (uint8_t)(s->see[i] + (o.see[i] - s->see[i]) * e / EASED);
        for (int k = 0; k < 3; k++) {
            const int c = s->rgb[i][k] + (o.rgb[i][k] - s->rgb[i][k]) * e / EASED;
            s->rgb[i][k] = s->mode >= 3 ? (uint8_t)c : k == 1 ? q6(c) : q5(c);
        }
    }
}

// The next shape's place, its record read into *s as it stands: 1, or 0 past the last.
static int next_place(walk_t *v, shape_t *s, mg_placed_t *p) {
    do {
        p->k = (uint32_t)v->k;
        if (next_shape(v, s) == 0) {
            return 0;
        }
    } while (!is_shape(s->kind));
    p->mx = v->mx;
    p->my = v->my;
    p->to = 0;
    p->e = 0;
    if (v->pairs > 0) {
        v->pairs--;
        shape_t o;
        const size_t len = v->turns ? 0 : bd_read(v->f + v->k, v->n - v->k, &o);
        if (v->turns) {
            p->to = (uint32_t)v->ease;
            p->e = v->done;
        } else if (len == 0) {
            return 0;
        } else {
            const size_t mine = v->k - p->k;
            if (mine == len && memcmp(v->f + p->k, v->f + v->k, len) == 0) {     // it stays
            } else if (v->done == EASED) {  // there: it is that shape
                p->k = (uint32_t)v->k;
                *s = o;
            } else if (eases(s, &o)) {
                p->e = stepped(s, &o, v->w, v->h, v->done);
                p->to = p->e ? (uint32_t)v->k : 0;
            }
            v->k += len;
        }
        eased(v->f, v->n, s, p->to, p->e);
    }
    int box[4] = {0, 0, 0, 0};
    grow(s, v->w, v->h, v->mx, v->my, box);
    cut(box, v->in);
    for (int i = 0; i < 4; i++) {
        p->box[i] = (int16_t)box[i];
    }
    return 1;
}

static walk_t walk(const uint8_t *f, size_t n, int w, int h, uint32_t t, uint32_t t0) {
    walk_t v;
    memset(&v, 0, sizeof(v));
    v.f = f;
    v.n = n;
    v.k = HEAD;
    v.w = w;
    v.h = h;
    v.t = t;
    v.t0 = t0;
    return v;
}

int mg_drawing_place(const uint8_t *f, size_t n, int w, int h, uint32_t t, uint32_t t0, mg_placed_t *out, int most) {
    if (w <= 0 || h <= 0 || !mg_is_drawing(f, n) || shapes(f + HEAD, n - HEAD, MG_DRAWING_SHAPES) < 0) {
        return -1;
    }
    walk_t v = walk(f, n, w, h, t, t0);
    int count = 0;
    for (shape_t s; count < most && next_place(&v, &s, &out[count]);) {
        count++;
    }
    return count;
}

static void ground(const dst_t *d, const uint8_t *f) {
    const uint16_t bg = wire(d, pack(f + 5));
    for (int y = d->y0; y < d->y1; y++) {
        uint16_t *p = d->px + (size_t)(d->oy + y) * (size_t)d->stride + (size_t)(d->ox + d->x0);
        for (int x = d->x0; x < d->x1; x++) {
            *p++ = bg;
        }
    }
}

// Shape s, placed at p, within d's clip: whether any of it lies there.
static int draw_placed(const dst_t *in, const shape_t *s, const mg_placed_t *p) {
    dst_t d = *in;
    d.mx = p->mx, d.my = p->my;
    d.x0 = d.x0 > p->box[0] ? d.x0 : p->box[0];
    d.y0 = d.y0 > p->box[1] ? d.y0 : p->box[1];
    d.x1 = d.x1 < p->box[2] ? d.x1 : p->box[2];
    d.y1 = d.y1 < p->box[3] ? d.y1 : p->box[3];
    if (d.x0 >= d.x1 || d.y0 >= d.y1) {
        return 0;
    }
    draw_shape(&d, s);
    return 1;
}

void mg_drawing_at(uint16_t *px, int stride, int ox, int oy, int w, int h, const uint8_t *f, size_t n, int swap,
                   const mg_placed_t *p, int from, int to, const int box[4]) {
    dst_t d = {px, stride, ox, oy, w, h, swap, box[0] < 0 ? 0 : box[0], box[1] < 0 ? 0 : box[1],
               box[2] > w ? w : box[2], box[3] > h ? h : box[3], 0, 0, 0};
    if (from == 0) {
        ground(&d, f);
    }
    for (int i = from; i < to; i++) {
        const int16_t *b = p[i].box;
        if (b[0] < d.x1 && b[2] > d.x0 && b[1] < d.y1 && b[3] > d.y0) {
            shape_t s;
            bd_read(f + p[i].k, n - p[i].k, &s);
            eased(f, n, &s, p[i].to, p[i].e);
            d.layer = i;
            draw_placed(&d, &s, &p[i]);
        }
    }
}

// How far a move takes its shape on one axis, from out[0] to out[1]: `v` a second, `loop` after which it
// begins anew, `by` the way the other axis takes it meanwhile.
static void reach(int base, int v, int loop, int by, int all, int out[2]) {
    const int far = loop > 0 ? loop : by != 0 ? by : v != 0 ? all : 0;
    base = loop > 0 ? 0 : base;
    out[0] = base + (far < 0 || (loop <= 0 && by == 0 && v != 0) ? -(far < 0 ? -far : far) : 0);
    out[1] = base + (far > 0 ? far : 0);
}

// The pixels a second that move `s` goes at the most, and into `box` where a shape that is `at` without it
// may come.
static int goes(const shape_t *s, int w, int h, const int at[4], int box[4]) {
    int m[10], x[2], y[2];
    for (int i = 0; i < 10; i++) {
        m[i] = rd16(s->at + 2 * i);
    }
    const int vx = m[3] * w / 10000, vy = m[4] * h / 10000;
    const int sx = px_of(m[5], w), sy = px_of(m[6], h);
    const int sway = m[7] == 0 ? 0 : px_of(m[7] < 0 ? -m[7] : m[7], w) + 1;
    reach(px_of(m[1], w), vx, sx, sy > 0 && m[4] ? (int)((float)m[3] * w * sy / ((float)m[4] * h)) : 0, w, x);
    reach(px_of(m[2], h), vy, sy, sx > 0 && m[3] ? (int)((float)m[4] * h * sx / ((float)m[3] * w)) : 0, h, y);
    box[0] = at[0] + x[0] - 2 * sway - 4;
    box[1] = at[1] + y[0] - 4;
    box[2] = at[2] + x[1] + 2 * sway + 4;
    box[3] = at[3] + y[1] + 4;
    return (vx < 0 ? -vx : vx) + (vy < 0 ? -vy : vy) + (m[8] > 0 ? sway * 63 / m[8] : 0);
}

int mg_drawing_quick(const uint8_t *f, size_t n, int w, int h, int np, int eased_ones, int box[4]) {
    walk_t v = walk(f, n, w, h, 0, 0);
    shape_t s, m;
    int first = np, i = 0, left = 0, pairs = 0;
    box[0] = w, box[1] = h, box[2] = box[3] = 0;
    memset(&m, 0, sizeof(m));
    for (size_t len; (i < np || pairs > 0) && (len = bd_read(f + v.k, n - v.k, &s)) != 0; v.k += len) {
        if (s.kind == MG_BD_MOVE) {
            m = s;
            left = rd16(s.at);
            continue;
        }
        if (s.kind == MG_BD_EASE) {
            v.turns = rd16(s.at + 10) != 0;
            pairs = rd16(s.at) * (v.turns ? 1 : 2);
            v.ease = v.k;
            continue;
        }
        const int eases_ = pairs > 0, second = eases_ && !v.turns && (pairs & 1);
        int at[4], b[4], in[4] = {0, 0, 0, 0};
        const int there = span(&s, w, h, 0, 0, at);
        if (there && eases_ && eased_ones) {
            first = i - second < first ? i - second : first;
            memcpy(b, at, sizeof(b));
            if (v.turns) {                  // round its middle: as far as its far corner any way
                const uint8_t *a = f + v.ease + 11;
                const int cx = px_of(rd16(a + 4), w), cy = px_of(rd16(a + 6), h);
                const float flat = rd16(a + 8) > 0 ? (float)rd16(a + 8) / 1000.0f : 1.0f;
                const float x = (float)far_of(at[0], cx, far_of(at[2], cx, 0));
                const float y = (float)far_of(at[1], cy, far_of(at[3], cy, 0)) / flat;
                const float far = sqrtf(x * x + y * y);
                const int rx = (int)far + 3, ry = (int)(far * flat) + 3;
                b[0] = cx - rx, b[1] = cy - ry, b[2] = cx + rx, b[3] = cy + ry;
            }
        } else if (there && !eases_ && !eased_ones && left > 0 && (goes(&m, w, h, at, b) > QUICK || first < np)) {
            first = i < first ? i : first;
            clip_of(&m, w, h, in);
        } else {
            b[0] = w, b[1] = h, b[2] = b[3] = 0;
        }
        cut(b, in);
        for (int k = 0; k < 2; k++) {
            box[k] = b[k] < box[k] ? b[k] : box[k];
            box[k + 2] = b[k + 2] > box[k + 2] ? b[k + 2] : box[k + 2];
        }
        left -= left > 0 && !second;
        pairs -= eases_;
        i += !second;
    }
    box[0] = box[0] < 0 ? 0 : box[0];
    box[1] = box[1] < 0 ? 0 : box[1];
    box[2] = box[2] > w ? w : box[2];
    box[3] = box[3] > h ? h : box[3];
    return first;
}

int mg_drawing(uint16_t *px, int w, int h, const uint8_t *f, size_t n, int swap, uint32_t t, uint32_t t0,
               int cx0, int cy0, int cx1, int cy1) {
    if (px == NULL || w <= 0 || h <= 0 || !mg_is_drawing(f, n)
        || shapes(f + HEAD, n - HEAD, MG_DRAWING_SHAPES) < 0) {
        return -1;
    }
    dst_t d = {px, w, 0, 0, w, h, swap, cx0 < 0 ? 0 : cx0, cy0 < 0 ? 0 : cy0,
               cx1 > w ? w : cx1, cy1 > h ? h : cy1, 0, 0, 0};
    ground(&d, f);
    int count = 0;
    walk_t v = walk(f, n, w, h, t, t0);
    mg_placed_t p;
    for (shape_t s; next_place(&v, &s, &p);) {
        count += draw_placed(&d, &s, &p);
        d.layer++;
    }
    return count;
}

// Whether records `i` of a and `j` of b are the same bytes.
static int same_at(const uint8_t *a, size_t an, uint32_t i, const uint8_t *b, size_t bn, uint32_t j) {
    const size_t li = bd_read(a + i, an - i, NULL), lj = bd_read(b + j, bn - j, NULL);
    return li == lj && memcmp(a + i, b + j, li) == 0;
}

int mg_drawing_moved(const uint8_t *a, size_t an, uint32_t a0, const uint8_t *b, size_t bn, uint32_t b0,
                     int w, int h, uint32_t t, int box[4]) {
    box[0] = box[1] = box[2] = box[3] = 0;
    if (!mg_is_drawing(a, an) || !mg_is_drawing(b, bn) || memcmp(a, b, HEAD) != 0) {
        return 0;
    }
    walk_t v = walk(a, an, w, h, t, a0), u = walk(b, bn, w, h, t, b0);
    shape_t s, o;
    mg_placed_t p, q;
    for (;;) {
        const int one = next_place(&v, &s, &p), two = next_place(&u, &o, &q);
        if (!one || !two) {
            return one == two && v.k == an && u.k == bn;
        }
        if (p.mx != q.mx || p.my != q.my || p.e != q.e || !same_at(a, an, p.k, b, bn, q.k)
            || (p.e != 0 && !same_at(a, an, p.to, b, bn, q.to))) {
            grow(&s, w, h, v.mx, v.my, box);
            grow(&o, w, h, u.mx, u.my, box);
        }
    }
}

static int area(const int b[4]) {
    return (b[2] - b[0]) * (b[3] - b[1]);
}

// Box `b` into the list: joined with one where the two are no more to draw as one, or, the list full,
// with the one that grows least.
static int box_in(int (*boxes)[4], int count, int most, const int b[4]) {
    if (b[0] >= b[2] || b[1] >= b[3]) {
        return count;
    }
    int best = -1, grown = 0;
    for (int i = 0; i < count; i++) {
        const int *q = boxes[i];
        const int j[4] = {q[0] < b[0] ? q[0] : b[0], q[1] < b[1] ? q[1] : b[1],
                          q[2] > b[2] ? q[2] : b[2], q[3] > b[3] ? q[3] : b[3]};
        const int more = area(j) - area(q) - area(b);
        if (best < 0 || more < grown) {
            best = i;
            grown = more;
        }
    }
    if (best < 0 || (grown > 0 && count < most)) {
        memcpy(boxes[count], b, sizeof(boxes[0]));
        return count + 1;
    }
    int *q = boxes[best];
    q[0] = q[0] < b[0] ? q[0] : b[0];
    q[1] = q[1] < b[1] ? q[1] : b[1];
    q[2] = q[2] > b[2] ? q[2] : b[2];
    q[3] = q[3] > b[3] ? q[3] : b[3];
    return count;
}

int mg_drawing_follow(const uint8_t *a, size_t an, const mg_placed_t *was, int np, const uint8_t *b, size_t bn,
                      int w, int h, mg_placed_t *out) {
    if (!mg_is_drawing(b, bn) || memcmp(a, b, HEAD) != 0) {
        return 0;
    }
    walk_t v = walk(b, bn, w, h, 0, 0);
    shape_t s;
    mg_placed_t q;
    for (int i = 0; i < np; i++) {
        if (!next_place(&v, &s, &q)) {
            return 0;
        }
        out[i] = was[i];
        out[i].k = was[i].k != MG_NO_SHAPE && was[i].e == 0 && same_at(a, an, was[i].k, b, bn, q.k) ? q.k : MG_NO_SHAPE;
    }
    return !next_place(&v, &s, &q) && v.k == bn;
}

int mg_drawing_drift(const mg_placed_t *a, const mg_placed_t *b, int np, int (*boxes)[4], int most) {
    int count = 0;
    for (; np > 0 && most > 0; np--, a++, b++) {
        if (a->mx != b->mx || a->my != b->my || a->e != b->e || a->k != b->k) {
            count = box_in(boxes, count, most, (const int[4]){a->box[0], a->box[1], a->box[2], a->box[3]});
            count = box_in(boxes, count, most, (const int[4]){b->box[0], b->box[1], b->box[2], b->box[3]});
        }
    }
    return count;
}
