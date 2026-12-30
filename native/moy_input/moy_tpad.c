// moy_tpad: the touch pad's one body. moy_tpad.h has the contract.

#include "moy_platform.h"

#include "moy_tpad.h"
#include "moy_kmem.h"

#include <math.h>
#include <string.h>

// A pad's few controls a frame and its faces' few hundred pixels: built
// for size, which the P4 images are short of, not speed.
#pragma GCC optimize("Os")

// The buttons the pad presses: bit i of a mask is MOY_INPUT_NAMES[i].
enum { BTN_LEFT = 0, BTN_RIGHT = 1, BTN_UP = 2, BTN_DOWN = 3, BTN_A = 4, BTN_B = 5 };
// ...and the pills', in their order: x y l r select start.
static const uint8_t PILL_BTN[MOY_TPAD_PILLS] = { 8, 9, 16, 17, 13, 14 };

static const uint8_t DIRS[4][2] = {
    { MOY_TPAD_LEFT, BTN_LEFT }, { MOY_TPAD_RIGHT, BTN_RIGHT },
    { MOY_TPAD_UP, BTN_UP }, { MOY_TPAD_DOWN, BTN_DOWN },
};

// The outlines on top (moy_ring.h's parts): the stick's, and A's and B's.
#define STICK ((1 << MOY_RING_RING) | (1 << MOY_RING_KNOB))
#define MARKS ((1 << MOY_RING_A) | (1 << MOY_RING_B))
#define FOUR_FACES ((3u << MOY_TPAD_F_B) | (3u << MOY_TPAD_F_A) | (15u << MOY_TPAD_F_PILL))
#define FACES_BASE ((1u << MOY_TPAD_F_PILL) - 1u)
#define NOT_OWED 255u
#define RINGS 3                         // the buffers a compositor keeps, at most

static struct {
    int16_t g[MOY_TPAD_GEO];
    uint8_t *block;                     // the faces, one block
    size_t cap;
    uint16_t *face[MOY_TPAD_FACES];
    uint32_t faced;                     // the faces taken since the geometry
    bool armed;
    bool alone;                         // a start with no console: Start's pill is the pad's
    moy_tpad_hold_t h;                  // the front's holds (touch_pad.py's grab, _sec, ...)
    uint8_t paints[MOY_TPAD_CONTROLS];  // presents since the control changed
    int16_t at[RINGS][2];               // the ring's centre in the last presents that drew it
    uint16_t pen[4];                    // the outlines on top: their line, light, dark and hot
    int16_t laid;                       // ...in the console's frame: which, which held,
    int16_t lit;                        // and where the stick's are
    int16_t lay[4];
} P;

_Static_assert(sizeof(moy_tpad_hold_t) == MOY_TPAD_KEPT * 4, "the holds' words");
_Static_assert(MOY_TPAD_START == MOY_TPAD_CONTROLS - 1, "start is the last pill");
_Static_assert(MOY_TPAD_FACES <= 32, "a bit a face");

// A contact a control holds: the pad's, never the game's.
#define OURS(f) ((uint8_t)(((f) | MOY_INPUT_C_OUT) & ~MOY_INPUT_C_EDGE))

// Control g's holding contact, and where it was (g 1..MOY_TPAD_CONTROLS - 1).
#define SEC(g) P.h.sec[(g) - 1]
#define SX(g) P.h.sx[(g) - 1]
#define SY(g) P.h.sy[(g) - 1]

// -- where it stands --------------------------------------------------------------

// Whether the front can take it: a full pad, or what lies over the game (pause
// alone among it).
static bool fronted(void) {
    return P.g[MOY_TPAD_G_FITS] && (P.g[MOY_TPAD_G_FULL] || P.g[MOY_TPAD_G_OVER]);
}

// Whether pill `i` stands, and its x, y and width in the geometry.
static bool pill_on(int i) {
    return (P.g[MOY_TPAD_G_PILLS] >> i) & 1;
}

static const int16_t *pill_at(int i) {
    return &P.g[MOY_TPAD_G_PILL + 4 * i];
}

// THE FACES (moy_tpad.h): A, B, and X's and Y's pills, and whether they stand as one group.
static const uint8_t GROUP[4] = { MOY_TPAD_A, MOY_TPAD_B, MOY_TPAD_X, MOY_TPAD_Y };

static bool grouped(int g) {
    return (P.g[MOY_TPAD_G_PILLS] & 3) != 0
           && (g == MOY_TPAD_A || g == MOY_TPAD_B || g == MOY_TPAD_X || g == MOY_TPAD_Y);
}

// Whether control `c` is one the compositor draws over the game's edge.
static bool outlined(int c) {
    return P.g[MOY_TPAD_G_LINED]
           && (c == MOY_TPAD_A || c == MOY_TPAD_B || c == MOY_TPAD_X || c == MOY_TPAD_Y);
}

// The faces a full pad beside a game needs: the stick's, A's, B's and each standing pill's two.
static uint32_t faces_wanted(void) {
    if (P.g[MOY_TPAD_G_OVER]) {
        return 0;                       // the compositor's outlines alone
    }
    uint32_t m = FACES_BASE;
    for (int i = 0; i < MOY_TPAD_PILLS; i++) {
        if (pill_on(i)) {
            m |= 3u << (MOY_TPAD_F_PILL + 2 * i);
        }
    }
    return P.g[MOY_TPAD_G_LINED] ? m & ~FOUR_FACES : m;
}

// Half the side of the stick's ground: the ring's, or, on top of a game, the
// knob's, which alone stands beside it.
static int ground_r(void) {
    return P.g[P.g[MOY_TPAD_G_TOP] ? MOY_TPAD_G_KNOB : MOY_TPAD_G_RING];
}

// Face `f`'s rect on the glass: x, y, width and height (0 by 0: the face of
// a pill that does not stand).
static void face_rc(int f, int *x, int *y, int *w, int *h) {
    const int16_t *g = P.g;
    if (f >= MOY_TPAD_F_PILL) {
        int i = (f - MOY_TPAD_F_PILL) / 2;
        const int16_t *p = pill_at(i);
        *x = p[0];
        *y = p[1];
        *w = pill_on(i) ? p[2] : 0;
        *h = pill_on(i) ? p[3] : 0;
        return;
    }
    int s;
    switch (f) {
    case MOY_TPAD_F_GROUND:
        s = ground_r();
        *x = g[MOY_TPAD_G_CX] - s;
        *y = g[MOY_TPAD_G_CY] - s;
        s = 2 * s + 1;
        break;
    case MOY_TPAD_F_KNOB:
    case MOY_TPAD_F_KNOB_HOT:
        *x = g[MOY_TPAD_G_CX] - g[MOY_TPAD_G_KNOB];
        *y = g[MOY_TPAD_G_CY] - g[MOY_TPAD_G_KNOB];
        s = 2 * g[MOY_TPAD_G_KNOB] + 1;
        break;
    case MOY_TPAD_F_B:
    case MOY_TPAD_F_B_HOT:
        *x = g[MOY_TPAD_G_BX];
        *y = g[MOY_TPAD_G_BY];
        s = g[MOY_TPAD_G_BS];
        break;
    default:
        *x = g[MOY_TPAD_G_AX];
        *y = g[MOY_TPAD_G_AY];
        s = g[MOY_TPAD_G_AS];
        break;
    }
    *w = *h = s;
}

static void changed(int g);

// Whether the primary finger holds control `g`.
static bool prime(int g) {
    return P.h.grab == g || P.h.also == g;
}

static bool lit(int g) {
    return prime(g) || SEC(g) != 0;
}

static int32_t within(int32_t v, int32_t at, int32_t size, int32_t rest) {
    int32_t r = P.g[MOY_TPAD_G_RING], lo = at + r, hi = at + size - 1 - r;
    return hi < lo ? rest : v < lo ? lo : v > hi ? hi : v;
}

// The ring's centre with the stick's origin at (ox, oy) (moy_tpad.h's THE RING).
static void ring_at(int32_t ox, int32_t oy, int16_t *o) {
    const int16_t *g = P.g;
    o[0] = (int16_t)within(ox, g[MOY_TPAD_G_ZX], g[MOY_TPAD_G_ZW], g[MOY_TPAD_G_CX]);
    o[1] = (int16_t)within(oy, g[MOY_TPAD_G_ZY], g[MOY_TPAD_G_ZH], g[MOY_TPAD_G_CY]);
}

// ...and as the front holds it now.
static void ring_now(int16_t *o) {
    if (lit(MOY_TPAD_STICK)) {
        ring_at(P.h.ox, P.h.oy, o);
    } else {
        o[0] = P.g[MOY_TPAD_G_CX];
        o[1] = P.g[MOY_TPAD_G_CY];
    }
}

static void hold_clear(void) {
    memset(&P.h, 0, sizeof(P.h));
    memset(P.paints, NOT_OWED, sizeof(P.paints));
}

int moy_tpad_geo(const uint8_t *geo, size_t n) {
    if (n < sizeof(P.g)) {
        return -1;
    }
    memcpy(P.g, geo, sizeof(P.g));
    P.faced = 0;
    P.armed = false;
    P.alone = false;
    hold_clear();
    if (!P.g[MOY_TPAD_G_FITS] || !P.g[MOY_TPAD_G_FULL] || P.g[MOY_TPAD_G_OVER]) {
        // No faces to draw (pause alone, outlines alone, or no pad): their block goes, made
        // again at the next geometry that shows the stick, A and B.
        moy_kfree(P.block);
        P.block = NULL;
        P.cap = 0;
        memset(P.face, 0, sizeof(P.face));
        return 0;
    }
    size_t need = 0;
    size_t off[MOY_TPAD_FACES];
    uint32_t wanted = faces_wanted();
    for (int f = 0; f < MOY_TPAD_FACES; f++) {
        int x, y, w, h;
        face_rc(f, &x, &y, &w, &h);
        if (((wanted >> f) & 1u) && (w < 1 || h < 1)) {
            return -1;
        }
        off[f] = need;
        need += (size_t)w * (size_t)h * 2u;
    }
    if (need > P.cap) {
        moy_kfree(P.block);
        P.cap = 0;
        P.block = moy_kalloc(need, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK);
        if (P.block == NULL) {
            return -1;
        }
        P.cap = need;
    }
    for (int f = 0; f < MOY_TPAD_FACES; f++) {
        P.face[f] = (uint16_t *)(void *)(P.block + off[f]);
    }
    return 0;
}

static bool hit(int x, int y, int w, int h, int32_t px, int32_t py, int out) {
    return x - out <= px && px < x + w + out && y - out <= py && py < y + h + out;
}

static bool theirs(int32_t px, int32_t py) {
    const int16_t *g = P.g;
    return g[MOY_TPAD_G_THEIRS] && hit(g[MOY_TPAD_G_GX], g[MOY_TPAD_G_GY], g[MOY_TPAD_G_GW],
                                       g[MOY_TPAD_G_GH], px, py, 0);
}

// The grouped buttons a finger at (px, py) holds: the nearest, and into `also` the next
// where the finger lies about as near to it, each MOY_TPAD_NONE for none.
static int group_at(int32_t px, int32_t py, int *also) {
    const int16_t *g = P.g;
    int s = g[MOY_TPAD_G_AS], at[2] = { MOY_TPAD_NONE, MOY_TPAD_NONE };
    float d[2] = { 1e9f, 1e9f };
    *also = MOY_TPAD_NONE;
    if (!grouped(MOY_TPAD_A) || theirs(px, py)) {
        return MOY_TPAD_NONE;
    }
    for (int i = 0; i < 4; i++) {
        const int16_t *r = i == 0 ? &g[MOY_TPAD_G_AX] : i == 1 ? &g[MOY_TPAD_G_BX] : pill_at(i - 2);
        if (i > 1 && !pill_on(i - 2)) {
            continue;
        }
        float dx = (float)(2 * (px - r[0]) - s) / 2.0f, dy = (float)(2 * (py - r[1]) - s) / 2.0f;
        float n = sqrtf(dx * dx + dy * dy);
        int to = n < d[0] ? 0 : 1;
        if (n >= d[1]) {
            continue;
        }
        if (to == 0) {
            d[1] = d[0];
            at[1] = at[0];
        }
        d[to] = n;
        at[to] = GROUP[i];
    }
    // the reach: the middle of the diamond, as far from all four
    float ax = (float)(g[MOY_TPAD_G_AX] - g[MOY_TPAD_G_BX]);
    float ay = (float)(g[MOY_TPAD_G_AY] - g[MOY_TPAD_G_BY]);
    if (d[0] * d[0] * 2.0f > ax * ax + ay * ay + 2.0f * (float)s) {
        return MOY_TPAD_NONE;
    }
    if (d[1] - d[0] < (float)g[MOY_TPAD_G_BOTH]) {
        *also = at[1];
    }
    return at[0];
}

int moy_tpad_also(int32_t px, int32_t py) {
    int also, g = moy_tpad_at(px, py);
    return grouped(g) && group_at(px, py, &also) == g ? also : MOY_TPAD_NONE;
}

int moy_tpad_at(int32_t px, int32_t py) {
    const int16_t *g = P.g;
    int m = g[MOY_TPAD_G_GAP], also;
    int ps = g[MOY_TPAD_G_PS];
    if (!g[MOY_TPAD_G_FULL]) {
        return hit(g[MOY_TPAD_G_PX], g[MOY_TPAD_G_PY], ps, ps, px, py, m / 2) ? MOY_TPAD_PAUSE
                                                                               : MOY_TPAD_NONE;
    }
    bool four = grouped(MOY_TPAD_A);
    if (!four && hit(g[MOY_TPAD_G_AX], g[MOY_TPAD_G_AY], g[MOY_TPAD_G_AS], g[MOY_TPAD_G_AS],
                     px, py, m)) {
        return MOY_TPAD_A;
    }
    if (!four && hit(g[MOY_TPAD_G_BX], g[MOY_TPAD_G_BY], g[MOY_TPAD_G_BS], g[MOY_TPAD_G_BS],
                     px, py, m)) {
        return MOY_TPAD_B;
    }
    if (hit(g[MOY_TPAD_G_PX], g[MOY_TPAD_G_PY], ps, ps, px, py, m / 2)) {
        return MOY_TPAD_PAUSE;
    }
    for (int i = 2; i < MOY_TPAD_PILLS; i++) {
        const int16_t *p = pill_at(i);
        if (pill_on(i) && hit(p[0], p[1], p[2], p[3], px, py, 0)) {
            return MOY_TPAD_PILL + i;
        }
    }
    int f = group_at(px, py, &also);
    if (f == MOY_TPAD_NONE && !theirs(px, py)
            && hit(g[MOY_TPAD_G_ZX], g[MOY_TPAD_G_ZY], g[MOY_TPAD_G_ZW], g[MOY_TPAD_G_ZH],
                   px, py, 0)) {
        f = MOY_TPAD_STICK;
    }
    return f;
}

static void stick_of(int32_t x, int32_t y, int32_t ox, int32_t oy, int16_t *o) {
    int32_t dx = x - ox, dy = y - oy;
    int32_t travel = P.g[MOY_TPAD_G_RING] - P.g[MOY_TPAD_G_KNOB];
    if (travel < 1) {
        travel = 1;
    }
    int32_t d2 = dx * dx + dy * dy;
    if (d2 > travel * travel) {
        float dist = sqrtf((float)d2);
        dx = (int32_t)((float)dx * (float)travel / dist);
        dy = (int32_t)((float)dy * (float)travel / dist);
        d2 = dx * dx + dy * dy;
        ox = x - dx;
        oy = y - dy;
    }
    int32_t mag = (int32_t)(sqrtf((float)d2) * 1000.0f / (float)travel);
    int bits = 0;
    int angle = -1;
    if (mag >= MOY_TPAD_DEAD) {
        angle = (int)(atan2f((float)-dy, (float)dx) * 57.29578f) % 360;
        if (angle < 0) {
            angle += 360;
        }
        int32_t ax = dx >= 0 ? dx : -dx;
        int32_t ay = dy >= 0 ? dy : -dy;
        if (ay * 1000 < ax * MOY_TPAD_TAN675) {
            bits |= dx > 0 ? MOY_TPAD_RIGHT : MOY_TPAD_LEFT;
        }
        if (ax * 1000 < ay * MOY_TPAD_TAN675) {
            bits |= dy > 0 ? MOY_TPAD_DOWN : MOY_TPAD_UP;
        }
    }
    o[MOY_TPAD_S_KX] = (int16_t)dx;
    o[MOY_TPAD_S_KY] = (int16_t)dy;
    o[MOY_TPAD_S_DIRS] = (int16_t)bits;
    o[MOY_TPAD_S_MAG] = (int16_t)mag;
    o[MOY_TPAD_S_ANGLE] = (int16_t)angle;
    o[MOY_TPAD_S_OX] = (int16_t)ox;
    o[MOY_TPAD_S_OY] = (int16_t)oy;
    ring_at(ox, oy, o + MOY_TPAD_S_CX);
}

int moy_tpad_stick(int32_t x, int32_t y, int32_t ox, int32_t oy, uint8_t *out, size_t n) {
    if (n < MOY_TPAD_STICK_OUT * sizeof(int16_t) || ((uintptr_t)out & 1u)) {
        return -1;
    }
    stick_of(x, y, ox, oy, (int16_t *)(void *)out);
    return 0;
}

// -- the faces --------------------------------------------------------------------

// Face `f`'s rect in a buffer of `n` bytes: its first pixel, or NULL.
static uint16_t *in_buf(int f, uint8_t *buf, size_t n, int stride, int dx, int dy, int *w,
                        int *h) {
    int x, y;
    face_rc(f, &x, &y, w, h);
    x += dx;
    y += dy;
    if (P.block == NULL || *w < 1 || x < 0 || y < 0 || stride < 1 || x + *w > stride
            || ((size_t)(y + *h - 1) * (size_t)stride + (size_t)(x + *w)) * 2u > n) {
        return NULL;
    }
    return (uint16_t *)(void *)buf + (size_t)y * (size_t)stride + (size_t)x;
}

void moy_tpad_pen(int w, int light, int dark, int hot) {
    P.pen[0] = (uint16_t)w;
    P.pen[1] = (uint16_t)light;
    P.pen[2] = (uint16_t)dark;
    P.pen[3] = (uint16_t)hot;
}

void moy_tpad_lay(int parts, int lit, int x, int y, int kx, int ky) {
    P.laid = (int16_t)parts;
    P.lit = (int16_t)lit;
    P.lay[0] = (int16_t)x;
    P.lay[1] = (int16_t)y;
    P.lay[2] = (int16_t)kx;
    P.lay[3] = (int16_t)ky;
}

bool moy_tpad_ring(moy_ring_t *o) {
    const int16_t *g = P.g;
    if (!g[MOY_TPAD_G_TOP] || !fronted()) {
        return false;
    }
    int16_t at[4] = {0, 0, 0, 0};
    int parts = P.laid, hot = P.lit;
    if (P.armed) {
        parts = !g[MOY_TPAD_G_OVER] ? 0 : (g[MOY_TPAD_G_FULL] ? MARKS : 0)
                | (g[MOY_TPAD_G_PS] ? 1 << MOY_RING_PAUSE : 0);
        if (g[MOY_TPAD_G_LINED]) {
            parts |= MARKS | (pill_on(0) ? 1 << MOY_RING_X : 0) | (pill_on(1) ? 1 << MOY_RING_Y : 0);
        }
        hot = (lit(MOY_TPAD_A) ? 1 << MOY_RING_A : 0) | (lit(MOY_TPAD_B) ? 1 << MOY_RING_B : 0)
              | (lit(MOY_TPAD_X) ? 1 << MOY_RING_X : 0) | (lit(MOY_TPAD_Y) ? 1 << MOY_RING_Y : 0);
        if (lit(MOY_TPAD_STICK)) {
            parts |= STICK;
            ring_at(P.h.ox, P.h.oy, at);
            at[2] = (int16_t)P.h.kx;
            at[3] = (int16_t)P.h.ky;
        }
    } else {
        memcpy(at, P.lay, sizeof(at));
    }
    if (parts == 0) {
        return false;
    }
    const int16_t *x = pill_at(0), *y = pill_at(1);
    int r = g[MOY_TPAD_G_AS] / 2, ps = g[MOY_TPAD_G_PS], pw = ps * 2 / 7, ph = ps / 3;
    *o = (moy_ring_t){
        .parts = (uint8_t)parts, .lit = (uint8_t)hot,
        .x = at[0], .y = at[1], .kx = at[2], .ky = at[3],
        .r = g[MOY_TPAD_G_RING], .k = g[MOY_TPAD_G_KNOB], .w = (int16_t)P.pen[0],
        .ax = (int16_t)(g[MOY_TPAD_G_AX] + r), .ay = (int16_t)(g[MOY_TPAD_G_AY] + r),
        .bx = (int16_t)(g[MOY_TPAD_G_BX] + r), .by = (int16_t)(g[MOY_TPAD_G_BY] + r),
        .br = (int16_t)(r - 1), .names = (uint16_t)g[MOY_TPAD_G_NAMES],
        .xx = (int16_t)(x[0] + r), .xy = (int16_t)(x[1] + r),
        .yx = (int16_t)(y[0] + r), .yy = (int16_t)(y[1] + r),
        // at its square's side by the glass's edge
        .px = (int16_t)(g[MOY_TPAD_G_PX] + (g[MOY_TPAD_G_PX] > g[MOY_TPAD_G_GX] + g[MOY_TPAD_G_GW] / 2
                                            ? ps - pw - pw / 4 : pw / 4)),
        .py = (int16_t)(g[MOY_TPAD_G_PY] + (ps - ph) / 2),
        .pw = (int16_t)pw, .ph = (int16_t)ph,
        .game = {g[MOY_TPAD_G_GX], g[MOY_TPAD_G_GY], g[MOY_TPAD_G_GW], g[MOY_TPAD_G_GH]},
        .light = P.pen[1], .dark = P.pen[2], .hot = P.pen[3],
    };
    return true;
}

int moy_tpad_over(uint8_t *buf, size_t n, int stride) {
    moy_ring_t g;
    if (stride <= 0 || ((uintptr_t)buf & 1u) || !moy_tpad_ring(&g)) {
        return 0;
    }
    int rows = (int)(n / 2u / (size_t)stride), b[4];
    for (int part = 0; part < MOY_RING_PARTS; part++) {
        moy_ring_part(&g, part, b);
        for (int y = b[1] < 0 ? 0 : b[1]; y < b[1] + b[3] && y < rows; y++) {
            uint16_t *row = (uint16_t *)(void *)buf + (size_t)y * (size_t)stride;
            moy_ring_run_t o[MOY_RING_RUNS];
            int m = moy_ring_row(&g, part, y, o);
            for (int i = 0; i < m; i++) {
                for (int x = o[i].x0 < 0 ? 0 : o[i].x0; x < o[i].x1 && x < stride; x++) {
                    row[x] = o[i].c;
                }
            }
        }
    }
    return 1;
}

int moy_tpad_face(int face, int op, uint8_t *buf, size_t n, int stride, int dx, int dy) {
    int w, h;
    uint16_t *p = face < 0 || face >= MOY_TPAD_FACES ? NULL
                  : in_buf(face, buf, n, stride, dx, dy, &w, &h);
    if (p == NULL) {
        return -1;
    }
    uint16_t *f = P.face[face];
    for (int r = 0; r < h; r++, p += stride, f += w) {
        for (int i = 0; i < w; i++) {
            if (op < 2) {
                p[i] = op ? 0xffffu : 0u;
            } else {
                f[i] = p[i];
            }
        }
    }
    if (op < 2) {
        return 0;
    }
    P.faced |= 1u << face;
    f = P.face[face];
    return f[(h / 2) * w + w / 2] == f[0];
}

// -- as one block ---------------------------------------------------------------------

size_t moy_tpad_pack(uint8_t *out, size_t cap) {
    uint32_t wanted = fronted() ? faces_wanted() : 0;
    if ((P.faced & wanted) != wanted) {
        return 0;
    }
    size_t n = sizeof(P.g) + sizeof(P.pen);
    for (int pass = 0; pass < 2; pass++) {
        size_t at = sizeof(P.g) + sizeof(P.pen);
        for (int f = 0; f < MOY_TPAD_FACES; f++) {
            int x, y, w, h;
            if ((wanted >> f) & 1u) {
                face_rc(f, &x, &y, &w, &h);
                size_t size = (size_t)w * (size_t)h * 2u;
                if (pass) {
                    memcpy(out + at, P.face[f], size);
                }
                at += size;
            }
        }
        n = at;
        if (out == NULL || n > cap) {
            return n;
        }
    }
    memcpy(out, P.g, sizeof(P.g));
    memcpy(out + sizeof(P.g), P.pen, sizeof(P.pen));
    return n;
}

int moy_tpad_load(const uint8_t *b, size_t n, int gw, int gh) {
    static const uint8_t none[sizeof(P.g)];
    size_t at = sizeof(P.g) + sizeof(P.pen);
    if (b == NULL || n < at || gw < 1 || gh < 1) {
        moy_tpad_geo(none, sizeof none);
        return -1;
    }
    memcpy(P.g, b, sizeof(P.g));
    bool ok = P.g[MOY_TPAD_G_FITS] == 1 && (P.g[MOY_TPAD_G_FULL] == 1 || P.g[MOY_TPAD_G_OVER] == 1);
    uint32_t wanted = faces_wanted();
    for (int f = 0; ok && f < MOY_TPAD_FACES; f++) {
        int x, y, w, h;
        if ((wanted >> f) & 1u) {
            face_rc(f, &x, &y, &w, &h);
            ok = w > 0 && h > 0 && x >= 0 && y >= 0 && x + w <= gw && y + h <= gh;
            at += ok ? (size_t)w * (size_t)h * 2u : 0;
        }
    }
    if (!ok || at != n || moy_tpad_geo(b, n) != 0) {
        moy_tpad_geo(none, sizeof none);
        return -1;
    }
    memcpy(P.pen, b + sizeof(P.g), sizeof(P.pen));
    at = sizeof(P.g) + sizeof(P.pen);
    for (int f = 0; f < MOY_TPAD_FACES; f++) {
        int x, y, w, h;
        if ((wanted >> f) & 1u) {
            face_rc(f, &x, &y, &w, &h);
            size_t size = (size_t)w * (size_t)h * 2u;
            memcpy(P.face[f], b + at, size);
            at += size;
        }
    }
    P.faced = wanted;
    P.alone = true;
    return 0;
}

void moy_tpad_owe(void) {
    for (int g = MOY_TPAD_STICK; g < MOY_TPAD_CONTROLS; g++) {
        if (g != MOY_TPAD_PAUSE) {
            changed(g);
        }
    }
}

int moy_tpad_hand(int arm, uint8_t *kept, size_t n) {
    if (n < sizeof(P.h)) {
        return -1;
    }
    int was = P.armed;
    if (!arm) {
        memcpy(kept, &P.h, sizeof(P.h));
    }
    hold_clear();
    P.armed = arm && fronted() && (P.faced & faces_wanted()) == faces_wanted();
    if (P.armed) {
        memcpy(&P.h, kept, sizeof(P.h));
        for (int i = 0; i < RINGS; i++) {
            if (P.g[MOY_TPAD_G_TOP]) {
                memcpy(P.at[i], &P.g[MOY_TPAD_G_CX], sizeof(P.at[i]));
            } else {
                ring_now(P.at[i]);      // the console painted it into every buffer
            }
        }
    }
    return arm ? P.armed : was;
}

// -- the front's fingers ------------------------------------------------------------

static void set(moy_input_t *t, uint32_t h, int button, bool held) {
    moy_input_set_held(t, h, (uint8_t)button, held);
}

static void changed(int g) {
    P.paints[g] = 0;
}

static void hold_dirs(moy_input_t *t, uint32_t h, int bits) {
    int old = P.h.dirs;
    if (bits == old) {
        return;
    }
    P.h.dirs = bits;
    for (int i = 0; i < 4; i++) {
        if ((bits ^ old) & DIRS[i][0]) {
            set(t, h, DIRS[i][1], (bits & DIRS[i][0]) != 0);
        }
    }
}

// The stick's finger at (x, y).
static void stick_to(moy_input_t *t, uint32_t h, int32_t x, int32_t y) {
    int16_t o[MOY_TPAD_STICK_OUT];
    stick_of(x, y, P.h.ox, P.h.oy, o);
    if (o[MOY_TPAD_S_KX] == P.h.kx && o[MOY_TPAD_S_KY] == P.h.ky
            && o[MOY_TPAD_S_OX] == P.h.ox && o[MOY_TPAD_S_OY] == P.h.oy) {
        return;
    }
    P.h.ox = o[MOY_TPAD_S_OX];
    P.h.oy = o[MOY_TPAD_S_OY];
    P.h.kx = o[MOY_TPAD_S_KX];
    P.h.ky = o[MOY_TPAD_S_KY];
    if (!P.g[MOY_TPAD_G_TOP]) {
        changed(MOY_TPAD_STICK);
    }
    P.h.mag = o[MOY_TPAD_S_MAG];
    if (o[MOY_TPAD_S_ANGLE] >= 0) {
        P.h.angle = o[MOY_TPAD_S_ANGLE];
    }
    hold_dirs(t, h, o[MOY_TPAD_S_DIRS]);
}

static void grip(moy_input_t *t, uint32_t h, int g, int32_t x, int32_t y, bool held) {
    if (held) {
        return;
    }
    if (g == MOY_TPAD_A || g == MOY_TPAD_B) {
        set(t, h, g == MOY_TPAD_A ? BTN_A : BTN_B, true);
    } else if (g >= MOY_TPAD_PILL) {
        set(t, h, PILL_BTN[g - MOY_TPAD_PILL], true);
    } else if (g == MOY_TPAD_STICK) {
        P.h.ox = x;
        P.h.oy = y;
        P.h.kx = P.h.ky = 0;
    }
}

static void letgo(moy_input_t *t, uint32_t h, int g, bool held) {
    if (held) {
        return;
    }
    if (g == MOY_TPAD_STICK) {
        P.h.kx = P.h.ky = P.h.mag = 0;
        hold_dirs(t, h, 0);
    } else if (g == MOY_TPAD_A || g == MOY_TPAD_B) {
        set(t, h, g == MOY_TPAD_A ? BTN_A : BTN_B, false);
    } else if (g >= MOY_TPAD_PILL) {
        set(t, h, PILL_BTN[g - MOY_TPAD_PILL], false);
    }
}

// The finger at (x, y), contact `cid` (0: the primary), on a grouped button: it holds
// what it lies on, one of the four or two, and off them what it held.
static void roll(moy_input_t *t, uint32_t h, uint32_t cid, int32_t x, int32_t y) {
    int a = moy_tpad_at(x, y), b = moy_tpad_also(x, y), was[2] = { P.h.grab, P.h.also };
    if (!grouped(a)) {
        return;
    }
    if (cid == 0) {
        P.h.grab = a;
        P.h.also = b;
    }
    for (int i = 0; i < 4; i++) {
        int g = GROUP[i];
        bool had = cid ? (uint32_t)SEC(g) == cid : was[0] == g || was[1] == g;
        bool now = g == a || g == b;
        if (had == now || (cid && now && SEC(g))) {
            continue;
        }
        if (cid) {
            SEC(g) = now ? (int32_t)cid : 0;
            SX(g) = x;
            SY(g) = y;
        }
        changed(g);
        if (now) {
            grip(t, h, g, x, y, cid ? prime(g) : SEC(g) != 0);
        } else {
            letgo(t, h, g, cid ? prime(g) : SEC(g) != 0);
        }
    }
}

// A press there is the console's: pause, and Start's pill where there is one.
static bool consoles(int g) {
    return g == MOY_TPAD_PAUSE || (g == MOY_TPAD_START && !P.alone);
}

int moy_tpad_front(moy_input_t *t, const moy_input_sample_t *p, moy_input_contact_t *c,
                   uint8_t nc) {
    uint32_t h;
    if (!P.armed || moy_input_source(t, "tpad", 0, &h) != MOY_INPUT_OK) {
        return MOY_TPAD_GAME;
    }
    // The other fingers first (touch_pad.py's `others`): a control a contact
    // holds follows it, and lets go when it lifts.
    for (int g = MOY_TPAD_STICK; g < MOY_TPAD_CONTROLS; g++) {
        uint32_t cid = (uint32_t)SEC(g);
        if (cid == 0) {
            continue;
        }
        uint8_t i = 0;
        while (i < nc && c[i].id != cid) {
            i++;
        }
        if (i == nc) {
            SEC(g) = 0;
            changed(g);
            letgo(t, h, g, prime(g));
            continue;
        }
        SX(g) = c[i].x;
        SY(g) = c[i].y;
        c[i].flags = OURS(c[i].flags);
        if (g == MOY_TPAD_STICK && P.h.grab != MOY_TPAD_STICK) {
            stick_to(t, h, c[i].x, c[i].y);
        } else if (grouped(g)) {
            roll(t, h, cid, c[i].x, c[i].y);
        }
    }
    for (uint8_t i = 0; i < nc; i++) {
        uint8_t f = c[i].flags;
        if ((f & MOY_INPUT_C_PRIMARY) || !(f & MOY_INPUT_C_EDGE)) {
            continue;
        }
        int g = moy_tpad_at(c[i].x, c[i].y);
        if (consoles(g)) {
            return MOY_TPAD_BACK;
        }
        if (g == MOY_TPAD_NONE || SEC(g) || (g == MOY_TPAD_STICK && P.h.grab == MOY_TPAD_STICK)) {
            continue;
        }
        SEC(g) = (int32_t)c[i].id;
        SX(g) = c[i].x;
        SY(g) = c[i].y;
        c[i].flags = OURS(c[i].flags);
        grip(t, h, g, c[i].x, c[i].y, prime(g));
        changed(g);
        if (grouped(g)) {
            roll(t, h, c[i].id, c[i].x, c[i].y);
        }
    }
    // The primary finger (touch_pad.py's `take`): a press on a control is the
    // pad's, and every frame of it to its release.
    if (!p->any) {
        return MOY_TPAD_GAME;
    }
    int g = P.h.grab;
    if (g == MOY_TPAD_NONE) {
        if (!p->edge) {
            return MOY_TPAD_GAME;
        }
        g = moy_tpad_at(p->x, p->y);
        if (consoles(g)) {
            return MOY_TPAD_BACK;
        }
        if (g == MOY_TPAD_NONE) {
            return MOY_TPAD_GAME;
        }
        P.h.grab = g;
        grip(t, h, g, p->x, p->y, SEC(g) != 0);
        changed(g);
        if (grouped(g)) {
            roll(t, h, 0, p->x, p->y);
        }
        return MOY_TPAD_MINE;
    }
    if (p->down) {
        if (g == MOY_TPAD_STICK && !SEC(MOY_TPAD_STICK)) {
            stick_to(t, h, p->x, p->y);
        } else if (grouped(g)) {
            roll(t, h, 0, p->x, p->y);
        }
        return MOY_TPAD_MINE;
    }
    int also = P.h.also;
    P.h.grab = P.h.also = MOY_TPAD_NONE;
    changed(g);
    letgo(t, h, g, SEC(g) != 0);
    if (also != MOY_TPAD_NONE) {
        changed(also);
        letgo(t, h, also, SEC(also) != 0);
    }
    return MOY_TPAD_MINE;
}

// -- the front's pixels ---------------------------------------------------------------

// How a face goes on: its whole square; KEYED (a knob) but the pixels its corner's
// colour, the ground it was drawn over; ROUND (one of THE FACES) its disc alone, as
// their squares overlap.
enum { WHOLE, KEYED, ROUND };

// Face `f` at glass (x, y).
static bool put(uint16_t *fb, int stride, int rows, int f, int how, int x, int y) {
    int fx, fy, w, h;
    face_rc(f, &fx, &fy, &w, &h);
    if (x < 0 || y < 0 || x + w > stride || y + h > rows) {
        return false;
    }
    const uint16_t *src = P.face[f];
    uint16_t key = src[0];
    uint16_t *dst = fb + (size_t)y * (size_t)stride + (size_t)x;
    for (int r = 0; r < h; r++, dst += stride, src += w) {
        int dy = r - w / 2;
        for (int i = 0; i < w; i++) {
            int dx = i - w / 2;
            if (how == WHOLE || (how == KEYED ? src[i] != key
                                              : dx * dx + dy * dy <= (w / 2) * (w / 2))) {
                dst[i] = src[i];
            }
        }
    }
    return true;
}

static void take_in(int16_t *o, int x, int y, int s) {
    int x1 = o[0] + o[2], y1 = o[1] + o[3];
    x1 = x + s > x1 ? x + s : x1;
    y1 = y + s > y1 ? y + s : y1;
    o[0] = (int16_t)(x < o[0] ? x : o[0]);
    o[1] = (int16_t)(y < o[1] ? y : o[1]);
    o[2] = (int16_t)(x1 - o[0]);
    o[3] = (int16_t)(y1 - o[1]);
}

// The stick into `fb`: the squares the last presents drew it in, one of them
// this buffer's, back to its ground's colour, then the ring where it is.
static bool paint_stick(uint16_t *fb, int stride, int rows, int16_t *o) {
    const int16_t *g = P.g;
    bool top = g[MOY_TPAD_G_TOP] != 0;
    int r = ground_r(), k = g[MOY_TPAD_G_KNOB], s = 2 * r + 1;
    int16_t now[2] = {g[MOY_TPAD_G_CX], g[MOY_TPAD_G_CY]};
    if (!top) {
        ring_now(now);
    }
    int x = now[0] - r, y = now[1] - r;
    if (x < 0 || y < 0 || x + s > stride || y + s > rows) {
        return false;
    }
    o[0] = (int16_t)x;
    o[1] = (int16_t)y;
    o[2] = o[3] = (int16_t)s;
    uint16_t bg = P.face[MOY_TPAD_F_GROUND][0];
    for (int i = 0; i < RINGS; i++) {
        int ax = P.at[i][0] - r, ay = P.at[i][1] - r;
        if ((ax == x && ay == y) || ax < 0 || ay < 0 || ax + s > stride || ay + s > rows) {
            continue;
        }
        for (int j = 0; j < s; j++) {
            uint16_t *d = fb + (size_t)(ay + j) * (size_t)stride + (size_t)ax;
            for (int n = 0; n < s; n++) {
                d[n] = bg;
            }
        }
        take_in(o, ax, ay, s);
    }
    memmove(P.at[1], P.at[0], sizeof(P.at) - sizeof(P.at[0]));
    memcpy(P.at[0], now, sizeof(now));
    put(fb, stride, rows, MOY_TPAD_F_GROUND, WHOLE, x, y);
    if (top) {                          // under a thumb it is the compositor's (moy_tpad_ring)
        if (!lit(MOY_TPAD_STICK)) {
            put(fb, stride, rows, MOY_TPAD_F_KNOB, KEYED, x, y);
        }
        return true;
    }
    put(fb, stride, rows, lit(MOY_TPAD_STICK) ? MOY_TPAD_F_KNOB_HOT : MOY_TPAD_F_KNOB, KEYED,
        now[0] + P.h.kx - k, now[1] + P.h.ky - k);
    return true;
}

// Control `c` as it stands into `fb`, and its rect into `o`.
static bool paint_one(uint16_t *fb, int stride, int rows, int c, int16_t *o) {
    int f, x, y, w, h;
    if (c == MOY_TPAD_STICK) {
        return paint_stick(fb, stride, rows, o);
    }
    if (c == MOY_TPAD_A || c == MOY_TPAD_B) {
        f = (c == MOY_TPAD_A ? MOY_TPAD_F_A : MOY_TPAD_F_B) + lit(c);
    } else {
        f = MOY_TPAD_F_PILL + 2 * (c - MOY_TPAD_PILL) + lit(c);
    }
    face_rc(f, &x, &y, &w, &h);
    if (!put(fb, stride, rows, f, grouped(c) ? ROUND : WHOLE, x, y)) {
        return false;
    }
    o[0] = (int16_t)x;
    o[1] = (int16_t)y;
    o[2] = (int16_t)w;
    o[3] = (int16_t)h;
    return true;
}

int moy_tpad_paint(uint16_t *fb, int stride, int rows, int nbufs, int16_t *out) {
    if (!P.armed || fb == NULL || P.g[MOY_TPAD_G_OVER]) {
        return 0;
    }
    int n = 0;
    // The controls a present began drawing first, then the ones changed
    // since: a control's presents are `nbufs` in a row, one a kept buffer.
    for (int begun = 1; begun >= 0; begun--) {
        for (int c = MOY_TPAD_STICK; c < MOY_TPAD_CONTROLS && n < MOY_TPAD_RECTS; c++) {
            bool drawn = c != MOY_TPAD_PAUSE && (c < MOY_TPAD_PILL || pill_on(c - MOY_TPAD_PILL))
                         && !outlined(c);
            if (!drawn || P.paints[c] >= nbufs || (P.paints[c] > 0) != (begun != 0)) {
                continue;
            }
            P.paints[c]++;
            if (paint_one(fb, stride, rows, c, out + 4 * n)) {
                n++;
            }
        }
    }
    return n;
}
