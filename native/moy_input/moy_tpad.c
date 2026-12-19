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

static const uint8_t DIRS[4][2] = {
    { MOY_TPAD_LEFT, BTN_LEFT }, { MOY_TPAD_RIGHT, BTN_RIGHT },
    { MOY_TPAD_UP, BTN_UP }, { MOY_TPAD_DOWN, BTN_DOWN },
};

#define FACES_ALL ((1u << MOY_TPAD_FACES) - 1u)
#define NOT_OWED 255u

static struct {
    int16_t g[MOY_TPAD_GEO];
    uint8_t *block;                     // the faces, one block
    size_t cap;
    uint16_t *face[MOY_TPAD_FACES];
    uint32_t faced;                     // the faces taken since the geometry
    bool armed;
    moy_tpad_hold_t h;                  // the front's holds (touch_pad.py's grab, _sec, ...)
    uint8_t paints[MOY_TPAD_CONTROLS];  // presents since the control changed
} P;

_Static_assert(sizeof(moy_tpad_hold_t) == MOY_TPAD_KEPT * 4, "the holds' words");
_Static_assert(MOY_TPAD_B - MOY_TPAD_STICK + 1 == MOY_TPAD_RECTS, "a rect a control painted");

// A contact a control holds: the pad's, never the game's.
#define OURS(f) ((uint8_t)(((f) | MOY_INPUT_C_OUT) & ~MOY_INPUT_C_EDGE))

// Control g's holding contact, and where it was (g 1..4).
#define SEC(g) P.h.sec[(g) - 1]
#define SX(g) P.h.sx[(g) - 1]
#define SY(g) P.h.sy[(g) - 1]

// -- where it stands --------------------------------------------------------------

// Face `f`'s square on the glass: x, y and its side.
static void face_sq(int f, int *x, int *y, int *s) {
    const int16_t *g = P.g;
    switch (f) {
    case MOY_TPAD_F_GROUND:
        *x = g[MOY_TPAD_G_CX] - g[MOY_TPAD_G_RING];
        *y = g[MOY_TPAD_G_CY] - g[MOY_TPAD_G_RING];
        *s = 2 * g[MOY_TPAD_G_RING] + 1;
        return;
    case MOY_TPAD_F_KNOB:
    case MOY_TPAD_F_KNOB_HOT:
        *x = g[MOY_TPAD_G_CX] - g[MOY_TPAD_G_KNOB];
        *y = g[MOY_TPAD_G_CY] - g[MOY_TPAD_G_KNOB];
        *s = 2 * g[MOY_TPAD_G_KNOB] + 1;
        return;
    case MOY_TPAD_F_B:
    case MOY_TPAD_F_B_HOT:
        *x = g[MOY_TPAD_G_BX];
        *y = g[MOY_TPAD_G_BY];
        *s = g[MOY_TPAD_G_BS];
        return;
    default:
        *x = g[MOY_TPAD_G_AX];
        *y = g[MOY_TPAD_G_AY];
        *s = g[MOY_TPAD_G_AS];
        return;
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
    for (int f = 0; f < MOY_TPAD_FACES; f++) {
        int x, y, s;
        face_sq(f, &x, &y, &s);
        if (s < 1) {
            return -1;
        }
        off[f] = need;
        need += (size_t)s * (size_t)s * 2u;
    }
    if (need > P.cap) {
        moy_kfree(P.block);
        P.cap = 0;
        // Made at a game's start and given back at its end, game after
        // game: cut from the high end of PSRAM's largest free block (THE
        // HIGH END, moy_kmem.h), or a hole that holds it, never the low end
        // the session's lasting blocks grow from after it, where its free
        // would leave a hole under them each game.
        void *hold = moy_kmem_high_hold(need);
        P.block = moy_kalloc(need, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK);
        moy_kmem_high_release(hold);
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
    if (g[MOY_TPAD_G_ZX] <= px && px < g[MOY_TPAD_G_ZX] + g[MOY_TPAD_G_ZW]
            && g[MOY_TPAD_G_ZY] <= py && py < g[MOY_TPAD_G_ZY] + g[MOY_TPAD_G_ZH]) {
        return MOY_TPAD_STICK;
    }
    return MOY_TPAD_NONE;
}

static void stick_of(int32_t dx, int32_t dy, int16_t *o) {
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
}

int moy_tpad_stick(int32_t dx, int32_t dy, uint8_t *out, size_t n) {
    if (n < MOY_TPAD_STICK_OUT * sizeof(int16_t) || ((uintptr_t)out & 1u)) {
        return -1;
    }
    stick_of(dx, dy, (int16_t *)(void *)out);
    return 0;
}

// -- the faces --------------------------------------------------------------------

// Face `f`'s square in a buffer of `n` bytes: its first pixel, or NULL.
static uint16_t *in_buf(int f, uint8_t *buf, size_t n, int stride, int dx, int dy, int *s) {
    int x, y;
    face_sq(f, &x, &y, s);
    x += dx;
    y += dy;
    if (P.block == NULL || x < 0 || y < 0 || stride < 1 || x + *s > stride
            || ((size_t)(y + *s - 1) * (size_t)stride + (size_t)(x + *s)) * 2u > n) {
        return NULL;
    }
    return (uint16_t *)(void *)buf + (size_t)y * (size_t)stride + (size_t)x;
}

int moy_tpad_face(int face, int op, uint8_t *buf, size_t n, int stride, int dx, int dy) {
    int s;
    uint16_t *p = face < 0 || face >= MOY_TPAD_FACES ? NULL
                  : in_buf(face, buf, n, stride, dx, dy, &s);
    if (p == NULL) {
        return -1;
    }
    uint16_t *f = P.face[face];
    for (int r = 0; r < s; r++, p += stride, f += s) {
        for (int i = 0; i < s; i++) {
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
    return f[(s / 2) * s + s / 2] == f[0];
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
    P.armed = arm && P.g[MOY_TPAD_G_FITS] && P.g[MOY_TPAD_G_FULL] && P.faced == FACES_ALL;
    if (P.armed) {
        memcpy(&P.h, kept, sizeof(P.h));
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

static void stick_to(moy_input_t *t, uint32_t h, int32_t dx, int32_t dy) {
    int16_t o[MOY_TPAD_STICK_OUT];
    stick_of(dx, dy, o);
    if (o[MOY_TPAD_S_KX] == P.h.kx && o[MOY_TPAD_S_KY] == P.h.ky) {
        return;
    }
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
        stick_to(t, h, 0, 0);
    } else if (g == MOY_TPAD_A || g == MOY_TPAD_B) {
        set(t, h, g == MOY_TPAD_A ? BTN_A : BTN_B, false);
    }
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
            stick_to(t, h, c[i].x - P.h.ox, c[i].y - P.h.oy);
        }
    }
    for (uint8_t i = 0; i < nc; i++) {
        uint8_t f = c[i].flags;
        if ((f & MOY_INPUT_C_PRIMARY) || !(f & MOY_INPUT_C_EDGE)) {
            continue;
        }
        int g = moy_tpad_at(c[i].x, c[i].y);
        if (g == MOY_TPAD_PAUSE) {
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
        if (g == MOY_TPAD_PAUSE) {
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
            stick_to(t, h, p->x - P.h.ox, p->y - P.h.oy);
        }
        return MOY_TPAD_MINE;
    }
    P.h.grab = MOY_TPAD_NONE;
    changed(g);
    letgo(t, h, g, SEC(g) != 0);
    return MOY_TPAD_MINE;
}

// -- the front's pixels ---------------------------------------------------------------

static bool lit(int g) {
    return P.h.grab == g || SEC(g) != 0;
}

// Face `f` (a square of side `s`) at glass (x, y); a `keyed` one (a knob)
// leaves the pixels its corner's colour, the ground it was drawn over.
static bool put(uint16_t *fb, int stride, int rows, int f, bool keyed, int x, int y) {
    int fx, fy, s;
    face_sq(f, &fx, &fy, &s);
    if (x < 0 || y < 0 || x + s > stride || y + s > rows) {
        return false;
    }
    const uint16_t *src = P.face[f];
    uint16_t key = src[0];
    uint16_t *dst = fb + (size_t)y * (size_t)stride + (size_t)x;
    for (int r = 0; r < s; r++, dst += stride, src += s) {
        for (int i = 0; i < s; i++) {
            if (!keyed || src[i] != key) {
                dst[i] = src[i];
            }
        }
    }
    return true;
}

int moy_tpad_paint(uint16_t *fb, int stride, int rows, int nbufs, int16_t *out) {
    if (!P.armed || fb == NULL) {
        return 0;
    }
    const int16_t *g = P.g;
    int n = 0;
    for (int c = MOY_TPAD_STICK; c <= MOY_TPAD_B; c++) {
        if (P.paints[c] >= nbufs) {
            continue;
        }
        P.paints[c]++;
        int x, y, s;
        if (c == MOY_TPAD_STICK) {
            face_sq(MOY_TPAD_F_GROUND, &x, &y, &s);
            if (!put(fb, stride, rows, MOY_TPAD_F_GROUND, false, x, y)) {
                continue;
            }
            int k = g[MOY_TPAD_G_KNOB];
            bool hot = lit(MOY_TPAD_STICK);
            put(fb, stride, rows, hot ? MOY_TPAD_F_KNOB_HOT : MOY_TPAD_F_KNOB, true,
                g[MOY_TPAD_G_CX] + P.h.kx - k, g[MOY_TPAD_G_CY] + P.h.ky - k);
        } else {
            int f = c == MOY_TPAD_A ? (lit(c) ? MOY_TPAD_F_A_HOT : MOY_TPAD_F_A)
                                    : (lit(c) ? MOY_TPAD_F_B_HOT : MOY_TPAD_F_B);
            face_sq(f, &x, &y, &s);
            if (!put(fb, stride, rows, f, false, x, y)) {
                continue;
            }
        }
        int16_t *o = out + 4 * n++;
        o[0] = (int16_t)x;
        o[1] = (int16_t)y;
        o[2] = o[3] = (int16_t)s;
    }
    return n;
}
