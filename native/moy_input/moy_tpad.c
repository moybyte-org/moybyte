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
    moy_tpad_hold_t h;                  // the front's holds (touch_pad.py's grab, _sec, ...)
    uint8_t paints[MOY_TPAD_CONTROLS];  // presents since the control changed
    int16_t at[RINGS][2];               // the ring's centre in the last presents that drew it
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

// Whether pill `i` stands, and its x, y and width in the geometry.
static bool pill_on(int i) {
    return (P.g[MOY_TPAD_G_PILLS] >> i) & 1;
}

static const int16_t *pill_at(int i) {
    return &P.g[MOY_TPAD_G_PILL + 3 * i];
}

// The faces a full pad needs: the stick's, A's, B's and each standing pill's two.
static uint32_t faces_wanted(void) {
    uint32_t m = FACES_BASE;
    for (int i = 0; i < MOY_TPAD_PILLS; i++) {
        if (pill_on(i)) {
            m |= 3u << (MOY_TPAD_F_PILL + 2 * i);
        }
    }
    return m;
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
        *h = pill_on(i) ? g[MOY_TPAD_G_PILL_H] : 0;
        return;
    }
    int s;
    switch (f) {
    case MOY_TPAD_F_GROUND:
        *x = g[MOY_TPAD_G_CX] - g[MOY_TPAD_G_RING];
        *y = g[MOY_TPAD_G_CY] - g[MOY_TPAD_G_RING];
        s = 2 * g[MOY_TPAD_G_RING] + 1;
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

static bool lit(int g) {
    return P.h.grab == g || SEC(g) != 0;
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
    hold_clear();
    if (!P.g[MOY_TPAD_G_FITS] || !P.g[MOY_TPAD_G_FULL]) {
        // No faces to draw (pause alone, or no pad): their block goes, made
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

int moy_tpad_at(int32_t px, int32_t py) {
    const int16_t *g = P.g;
    int m = g[MOY_TPAD_G_GAP];
    int ps = g[MOY_TPAD_G_PS];
    if (!g[MOY_TPAD_G_FULL]) {
        return hit(g[MOY_TPAD_G_PX], g[MOY_TPAD_G_PY], ps, ps, px, py, m / 2) ? MOY_TPAD_PAUSE
                                                                               : MOY_TPAD_NONE;
    }
    if (hit(g[MOY_TPAD_G_AX], g[MOY_TPAD_G_AY], g[MOY_TPAD_G_AS], g[MOY_TPAD_G_AS], px, py, m)) {
        return MOY_TPAD_A;
    }
    if (hit(g[MOY_TPAD_G_BX], g[MOY_TPAD_G_BY], g[MOY_TPAD_G_BS], g[MOY_TPAD_G_BS], px, py, m)) {
        return MOY_TPAD_B;
    }
    if (hit(g[MOY_TPAD_G_PX], g[MOY_TPAD_G_PY], ps, ps, px, py, m / 2)) {
        return MOY_TPAD_PAUSE;
    }
    if (hit(g[MOY_TPAD_G_ZX], g[MOY_TPAD_G_ZY], g[MOY_TPAD_G_ZW], g[MOY_TPAD_G_ZH], px, py, 0)
            && !hit(g[MOY_TPAD_G_GX], g[MOY_TPAD_G_GY], g[MOY_TPAD_G_GW], g[MOY_TPAD_G_GH], px,
                    py, 0)) {
        return MOY_TPAD_STICK;
    }
    for (int i = 0; i < MOY_TPAD_PILLS; i++) {
        const int16_t *p = pill_at(i);
        if (pill_on(i) && hit(p[0], p[1], p[2], g[MOY_TPAD_G_PILL_H], px, py, 0)) {
            return MOY_TPAD_PILL + i;
        }
    }
    return MOY_TPAD_NONE;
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

static void run(uint16_t *row, int stride, int x0, int x1, uint16_t c) {
    for (int x = x0 < 0 ? 0 : x0; x < x1 && x < stride; x++) {
        row[x] = c;
    }
}

// A circle's half width `dy` rows off its middle, plus one: 0 past it.
static int half(int r, int dy) {
    int n = r * r + r - dy * dy, x = r;
    if (r < 0 || n < 0) {
        return 0;
    }
    while (x * x > n) {
        x--;
    }
    return x + 1;
}

static void outline(uint16_t *px, int stride, int rows, int cx, int cy, int r, int w,
                    uint16_t light, uint16_t dark) {
    const int in[4] = {r, r - 1, r - 1 - w, r - 2 - w};
    for (int dy = -r; dy <= r; dy++) {
        int y = cy + dy;
        if (y < 0 || y >= rows) {
            continue;
        }
        uint16_t *row = px + (size_t)y * (size_t)stride;
        int out = half(in[0], dy);
        for (int i = 0; i < 3; i++) {
            int inner = half(in[i + 1], dy);
            uint16_t c = i == 1 ? light : dark;
            run(row, stride, cx - out + 1, cx - inner + 1, c);
            run(row, stride, cx + inner, cx + out, c);
            out = inner;
        }
    }
}

int moy_tpad_over(uint8_t *buf, size_t n, int stride, int x, int y, int kx, int ky, int w,
                  int light, int dark) {
    if (stride <= 0 || ((uintptr_t)buf & 1u) || !P.g[MOY_TPAD_G_FITS] || !P.g[MOY_TPAD_G_FULL]) {
        return -1;
    }
    uint16_t *px = (uint16_t *)(void *)buf;
    int rows = (int)(n / 2u / (size_t)stride);
    outline(px, stride, rows, x, y, P.g[MOY_TPAD_G_RING], w, (uint16_t)light, (uint16_t)dark);
    outline(px, stride, rows, x + kx, y + ky, P.g[MOY_TPAD_G_KNOB], w, (uint16_t)light,
            (uint16_t)dark);
    return 0;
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

int moy_tpad_hand(int arm, uint8_t *kept, size_t n) {
    if (n < sizeof(P.h)) {
        return -1;
    }
    int was = P.armed;
    if (!arm) {
        memcpy(kept, &P.h, sizeof(P.h));
    }
    hold_clear();
    P.armed = arm && P.g[MOY_TPAD_G_FITS] && P.g[MOY_TPAD_G_FULL]
              && (P.faced & faces_wanted()) == faces_wanted();
    if (P.armed) {
        memcpy(&P.h, kept, sizeof(P.h));
        for (int i = 0; i < RINGS; i++) {
            ring_now(P.at[i]);          // the console painted it into every buffer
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
    changed(MOY_TPAD_STICK);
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

// A press there is the console's: pause, and Start's pill.
static bool consoles(int g) {
    return g == MOY_TPAD_PAUSE || g == MOY_TPAD_START
           || (g == MOY_TPAD_STICK && P.g[MOY_TPAD_G_TOP]);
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
            letgo(t, h, g, P.h.grab == g);
            continue;
        }
        SX(g) = c[i].x;
        SY(g) = c[i].y;
        c[i].flags = OURS(c[i].flags);
        if (g == MOY_TPAD_STICK && P.h.grab != MOY_TPAD_STICK) {
            stick_to(t, h, c[i].x, c[i].y);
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
        grip(t, h, g, c[i].x, c[i].y, P.h.grab == g);
        changed(g);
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
        return MOY_TPAD_MINE;
    }
    if (p->down) {
        if (g == MOY_TPAD_STICK && !SEC(MOY_TPAD_STICK)) {
            stick_to(t, h, p->x, p->y);
        }
        return MOY_TPAD_MINE;
    }
    P.h.grab = MOY_TPAD_NONE;
    changed(g);
    letgo(t, h, g, SEC(g) != 0);
    return MOY_TPAD_MINE;
}

// -- the front's pixels ---------------------------------------------------------------

// Face `f` at glass (x, y); a `keyed` one (a knob) leaves the pixels its
// corner's colour, the ground it was drawn over.
static bool put(uint16_t *fb, int stride, int rows, int f, bool keyed, int x, int y) {
    int fx, fy, w, h;
    face_rc(f, &fx, &fy, &w, &h);
    if (x < 0 || y < 0 || x + w > stride || y + h > rows) {
        return false;
    }
    const uint16_t *src = P.face[f];
    uint16_t key = src[0];
    uint16_t *dst = fb + (size_t)y * (size_t)stride + (size_t)x;
    for (int r = 0; r < h; r++, dst += stride, src += w) {
        for (int i = 0; i < w; i++) {
            if (!keyed || src[i] != key) {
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
    int r = g[MOY_TPAD_G_RING], k = g[MOY_TPAD_G_KNOB], s = 2 * r + 1;
    int16_t now[2];
    ring_now(now);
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
    put(fb, stride, rows, MOY_TPAD_F_GROUND, false, x, y);
    put(fb, stride, rows, lit(MOY_TPAD_STICK) ? MOY_TPAD_F_KNOB_HOT : MOY_TPAD_F_KNOB, true,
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
    if (!put(fb, stride, rows, f, false, x, y)) {
        return false;
    }
    o[0] = (int16_t)x;
    o[1] = (int16_t)y;
    o[2] = (int16_t)w;
    o[3] = (int16_t)h;
    return true;
}

int moy_tpad_paint(uint16_t *fb, int stride, int rows, int nbufs, int16_t *out) {
    if (!P.armed || fb == NULL) {
        return 0;
    }
    int n = 0;
    // The controls a present began drawing first, then the ones changed
    // since: a control's presents are `nbufs` in a row, one a kept buffer.
    for (int begun = 1; begun >= 0; begun--) {
        for (int c = MOY_TPAD_STICK; c < MOY_TPAD_CONTROLS && n < MOY_TPAD_RECTS; c++) {
            bool drawn = c != MOY_TPAD_PAUSE && (c < MOY_TPAD_PILL || pill_on(c - MOY_TPAD_PILL));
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
