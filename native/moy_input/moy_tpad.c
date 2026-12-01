// moy_tpad: the touch pad's one body. moy_tpad.h has the contract.

#include "moy_platform.h"

#include "moy_tpad.h"
#include "moy_kmem.h"

#include <math.h>
#include <string.h>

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
    // the faces, one block: each face's pixels, and the knobs' masks
    uint8_t *block;
    size_t cap;
    uint16_t *face[MOY_TPAD_FACES];
    uint8_t *mask[2];                   // the dim knob's, the lit one's
    uint32_t faced;                     // the faces taken since the geometry
    bool armed;
    // the front's hold (touch_pad.py's grab, _sec, _sx, _sy, _ox, _oy, ...)
    uint8_t grab;
    uint32_t sec[MOY_TPAD_CONTROLS];
    int32_t sx[MOY_TPAD_CONTROLS], sy[MOY_TPAD_CONTROLS];
    int32_t ox, oy;
    int16_t kx, ky, mag, angle;
    uint8_t dirs, owe;
    uint8_t paints[MOY_TPAD_CONTROLS];  // presents since the control changed
} P;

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
    P.grab = MOY_TPAD_NONE;
    memset(P.sec, 0, sizeof(P.sec));
    P.kx = P.ky = P.mag = 0;
    P.dirs = 0;
    P.owe = 0;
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
    int x, y, k;
    face_sq(MOY_TPAD_F_KNOB, &x, &y, &k);
    size_t moff = need;
    need += 2u * (size_t)k * (size_t)k;
    if (need > P.cap) {
        moy_kfree(P.block);
        P.cap = 0;
        P.block = moy_kalloc(need, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK);
        if (P.block == NULL) {
            return -1;
        }
        P.cap = need;
    }
    for (int f = 0; f < MOY_TPAD_FACES; f++) {
        P.face[f] = (uint16_t *)(void *)(P.block + off[f]);
    }
    P.mask[0] = P.block + moff;
    P.mask[1] = P.mask[0] + (size_t)k * (size_t)k;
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
    int16_t o[MOY_TPAD_STICK_OUT];
    if (n < sizeof(o)) {
        return -1;
    }
    stick_of(dx, dy, o);
    memcpy(out, o, sizeof(o));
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

int moy_tpad_fill(int face, uint8_t *buf, size_t n, int stride, int dx, int dy, int v) {
    int s;
    if (face < 0 || face >= MOY_TPAD_FACES) {
        return -1;
    }
    uint16_t *p = in_buf(face, buf, n, stride, dx, dy, &s);
    if (p == NULL) {
        return -1;
    }
    for (int r = 0; r < s; r++, p += stride) {
        for (int i = 0; i < s; i++) {
            p[i] = (uint16_t)v;
        }
    }
    return 0;
}

int moy_tpad_face(int face, int second, uint8_t *buf, size_t n, int stride, int dx, int dy) {
    int s;
    if (face < 0 || face >= MOY_TPAD_FACES) {
        return -1;
    }
    const uint16_t *p = in_buf(face, buf, n, stride, dx, dy, &s);
    if (p == NULL) {
        return -1;
    }
    uint16_t *f = P.face[face];
    bool knob = face == MOY_TPAD_F_KNOB || face == MOY_TPAD_F_KNOB_HOT;
    if (knob && second) {
        // the mask: what both draws agree on is the knob, the ground differs
        uint8_t *m = P.mask[face == MOY_TPAD_F_KNOB_HOT];
        for (int r = 0; r < s; r++, p += stride) {
            for (int i = 0; i < s; i++) {
                *m++ = f[r * s + i] == p[i];
            }
        }
        P.faced |= 1u << face;
        return 0;
    }
    for (int r = 0; r < s; r++, p += stride) {
        memcpy(f + (size_t)r * (size_t)s, p, (size_t)s * 2u);
    }
    if (!knob) {
        P.faced |= 1u << face;
    }
    return 0;
}

int moy_tpad_arm(int on) {
    hold_clear();
    P.armed = on && P.g[MOY_TPAD_G_FITS] && P.g[MOY_TPAD_G_FULL] && P.faced == FACES_ALL;
    return P.armed ? 1 : 0;
}

int moy_tpad_back(uint8_t *out, size_t n) {
    int32_t k[MOY_TPAD_KEPT];
    if (n < sizeof(k)) {
        return -1;
    }
    k[MOY_TPAD_K_GRAB] = P.grab;
    for (int g = 1; g < MOY_TPAD_CONTROLS; g++) {
        k[MOY_TPAD_K_SEC + g - 1] = (int32_t)P.sec[g];
        k[MOY_TPAD_K_SX + g - 1] = P.sx[g];
        k[MOY_TPAD_K_SY + g - 1] = P.sy[g];
    }
    k[MOY_TPAD_K_OX] = P.ox;
    k[MOY_TPAD_K_OY] = P.oy;
    k[MOY_TPAD_K_KX] = P.kx;
    k[MOY_TPAD_K_KY] = P.ky;
    k[MOY_TPAD_K_DIRS] = P.dirs;
    k[MOY_TPAD_K_MAG] = P.mag;
    k[MOY_TPAD_K_ANGLE] = P.angle;
    k[MOY_TPAD_K_OWE] = P.owe;
    memcpy(out, k, sizeof(k));
    int was = P.armed ? 1 : 0;
    P.armed = false;
    hold_clear();
    return was;
}

// -- the front's fingers ------------------------------------------------------------

static void set(moy_input_t *t, uint32_t h, int button, bool held) {
    moy_input_set_held(t, h, (uint8_t)button, held);
}

static void changed(int g) {
    P.paints[g] = 0;
}

static void hold_dirs(moy_input_t *t, uint32_t h, int bits) {
    int old = P.dirs;
    if (bits == old) {
        return;
    }
    P.dirs = (uint8_t)bits;
    for (int i = 0; i < 4; i++) {
        if ((bits ^ old) & DIRS[i][0]) {
            set(t, h, DIRS[i][1], (bits & DIRS[i][0]) != 0);
        }
    }
}

static void stick_to(moy_input_t *t, uint32_t h, int32_t dx, int32_t dy) {
    int16_t o[MOY_TPAD_STICK_OUT];
    stick_of(dx, dy, o);
    if (o[MOY_TPAD_S_KX] == P.kx && o[MOY_TPAD_S_KY] == P.ky) {
        return;
    }
    P.kx = o[MOY_TPAD_S_KX];
    P.ky = o[MOY_TPAD_S_KY];
    changed(MOY_TPAD_STICK);
    P.mag = o[MOY_TPAD_S_MAG];
    if (o[MOY_TPAD_S_ANGLE] >= 0) {
        P.angle = o[MOY_TPAD_S_ANGLE];
    }
    hold_dirs(t, h, o[MOY_TPAD_S_DIRS]);
}

// A or B comes up, or, pressed and lifted between two merges, at the next
// frame, so the game reads its press (touch_pad.py's _lift).
static void lift(moy_input_t *t, uint32_t h, int button, uint8_t bit) {
    uint32_t held = 0, pressed = 0;
    moy_input_masks(t, MOY_INPUT_UNION, &held, &pressed);
    if (held & (1u << button)) {
        set(t, h, button, false);
    } else {
        P.owe |= bit;
    }
}

static void grip(moy_input_t *t, uint32_t h, int g, int32_t x, int32_t y, bool held) {
    if (held) {
        return;
    }
    if (g == MOY_TPAD_A) {
        set(t, h, BTN_A, true);
    } else if (g == MOY_TPAD_B) {
        set(t, h, BTN_B, true);
    } else if (g == MOY_TPAD_STICK) {
        P.ox = x;
        P.oy = y;
        P.kx = P.ky = 0;
    }
}

static void letgo(moy_input_t *t, uint32_t h, int g, bool held) {
    if (held) {
        return;
    }
    if (g == MOY_TPAD_STICK) {
        stick_to(t, h, 0, 0);
    } else if (g == MOY_TPAD_A) {
        lift(t, h, BTN_A, 1);
    } else if (g == MOY_TPAD_B) {
        lift(t, h, BTN_B, 2);
    }
}

int moy_tpad_front(moy_input_t *t, const moy_input_sample_t *p, moy_input_contact_t *c,
                   uint8_t nc) {
    uint32_t h;
    if (!P.armed || moy_input_source(t, "tpad", 0, &h) != MOY_INPUT_OK) {
        return MOY_TPAD_GAME;
    }
    if (P.owe) {
        if (P.owe & 1) {
            set(t, h, BTN_A, false);
        }
        if (P.owe & 2) {
            set(t, h, BTN_B, false);
        }
        P.owe = 0;
    }
    // The other fingers first (touch_pad.py's `others`): a control a contact
    // holds follows it, and lets go when it lifts.
    for (int g = MOY_TPAD_STICK; g < MOY_TPAD_CONTROLS; g++) {
        uint32_t cid = P.sec[g];
        if (cid == 0) {
            continue;
        }
        uint8_t i = 0;
        while (i < nc && c[i].id != cid) {
            i++;
        }
        if (i == nc) {
            P.sec[g] = 0;
            changed(g);
            letgo(t, h, g, P.grab == g);
            continue;
        }
        P.sx[g] = c[i].x;
        P.sy[g] = c[i].y;
        if (g == MOY_TPAD_STICK && P.grab != MOY_TPAD_STICK) {
            stick_to(t, h, c[i].x - P.ox, c[i].y - P.oy);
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
        if (g == MOY_TPAD_NONE || P.sec[g] || (g == MOY_TPAD_STICK && P.grab == MOY_TPAD_STICK)) {
            continue;
        }
        P.sec[g] = c[i].id;
        P.sx[g] = c[i].x;
        P.sy[g] = c[i].y;
        grip(t, h, g, c[i].x, c[i].y, P.grab == g);
        changed(g);
    }
    // ...each the pad's, never the game's.
    for (uint8_t i = 0; i < nc; i++) {
        for (int g = MOY_TPAD_STICK; g < MOY_TPAD_CONTROLS; g++) {
            if (P.sec[g] != 0 && P.sec[g] == c[i].id) {
                c[i].flags = (uint8_t)((c[i].flags | MOY_INPUT_C_OUT) & ~MOY_INPUT_C_EDGE);
            }
        }
    }
    // The primary finger (touch_pad.py's `take`): a press on a control is the
    // pad's, and every frame of it to its release.
    if (!p->any) {
        return MOY_TPAD_GAME;
    }
    int g = P.grab;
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
        P.grab = (uint8_t)g;
        grip(t, h, g, p->x, p->y, P.sec[g] != 0);
        changed(g);
        return MOY_TPAD_MINE;
    }
    if (p->down) {
        if (g == MOY_TPAD_STICK && !P.sec[MOY_TPAD_STICK]) {
            stick_to(t, h, p->x - P.ox, p->y - P.oy);
        }
        return MOY_TPAD_MINE;
    }
    P.grab = MOY_TPAD_NONE;
    changed(g);
    letgo(t, h, g, P.sec[g] != 0);
    return MOY_TPAD_MINE;
}

// -- the front's pixels ---------------------------------------------------------------

static bool lit(int g) {
    return P.grab == g || P.sec[g] != 0;
}

// Face `f` (a square of side `s`) at glass (x, y), through `mask` where given.
static bool put(uint16_t *fb, int stride, int rows, int f, const uint8_t *mask, int x, int y) {
    int fx, fy, s;
    face_sq(f, &fx, &fy, &s);
    if (x < 0 || y < 0 || x + s > stride || y + s > rows) {
        return false;
    }
    const uint16_t *src = P.face[f];
    uint16_t *dst = fb + (size_t)y * (size_t)stride + (size_t)x;
    for (int r = 0; r < s; r++, dst += stride, src += s) {
        if (mask == NULL) {
            memcpy(dst, src, (size_t)s * 2u);
            continue;
        }
        for (int i = 0; i < s; i++) {
            if (*mask++) {
                dst[i] = src[i];
            }
        }
    }
    return true;
}

int moy_tpad_paint(uint16_t *fb, int stride, int rows, int nbufs, moy_tpad_rect_t *out) {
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
            if (!put(fb, stride, rows, MOY_TPAD_F_GROUND, NULL, x, y)) {
                continue;
            }
            int k = g[MOY_TPAD_G_KNOB];
            bool hot = lit(MOY_TPAD_STICK);
            put(fb, stride, rows, hot ? MOY_TPAD_F_KNOB_HOT : MOY_TPAD_F_KNOB, P.mask[hot],
                g[MOY_TPAD_G_CX] + P.kx - k, g[MOY_TPAD_G_CY] + P.ky - k);
        } else {
            int f = c == MOY_TPAD_A ? (lit(c) ? MOY_TPAD_F_A_HOT : MOY_TPAD_F_A)
                                    : (lit(c) ? MOY_TPAD_F_B_HOT : MOY_TPAD_F_B);
            face_sq(f, &x, &y, &s);
            if (!put(fb, stride, rows, f, NULL, x, y)) {
                continue;
            }
        }
        out[n].x = (int16_t)x;
        out[n].y = (int16_t)y;
        out[n].w = (int16_t)s;
        out[n].h = (int16_t)s;
        n++;
    }
    return n;
}
