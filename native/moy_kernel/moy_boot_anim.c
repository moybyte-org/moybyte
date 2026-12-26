// moy_boot_anim: Concept 6 (Kinetic Block Bridge) 3D boot animation renderer.
// The header has the API and timeline contract.

#include "moy_boot_anim.h"

#include <stddef.h>
#include <stdint.h>

uint32_t moy_boot_anim_duration_ms(void) {
    return MOY_BOOT_ANIM_DURATION_MS;
}

bool moy_boot_anim_done(uint32_t t_ms) {
    return t_ms >= MOY_BOOT_ANIM_DURATION_MS;
}

#if MOY_KERNEL_SCR

#include <math.h>
#include <string.h>

#include "moy.h"
#include "moy_pixel.h"

// MicroPython's qstr pass (NO_QSTR) preprocesses without the module's defines.
#if !defined(MOY_PIXEL_RGB565) && !defined(NO_QSTR)
#error "moy_boot_anim.c requires libmoy built with MOY_PIXEL_RGB565"
#endif

// ---- constants & palette -------------------------------------------------------

#define ANIM_PI      3.14159265358979323846f
#define ANIM_HALF_PI 1.57079632679489661923f
#define ANIM_TWO_PI  6.28318530717958647692f

#define T_DA 0.80f
#define T_E3 (T_DA + 0.36f)
#define T_G3 (T_DA + 0.49f)
#define T_B3 (T_DA + 0.62f)
#define HANDOVER_MS MOY_BOOT_ANIM_STILL_MS

#define MOY_PX_SIZE 0.116f
#define MOY_DEPTH   0.36f
#define MOY_W_HALF  (7.0f * MOY_PX_SIZE)
#define MOY_H_HALF  (7.5f * MOY_PX_SIZE)
#define STEP_DIST   (MOY_W_HALF + MOY_H_HALF)

// RGB565 literals (canonical high-bits-red order).
#define C565_BLACK   0x0000u
#define C565_WHITE   0xFFFFu
#define C565_PLUM    0x792Au   // MOY64 '2' #7e2553
#define C565_SILVER  0xC618u   // MOY64 '6' #c2c3c7
#define C565_CREAM   0xFF9Du   // MOY64 '7' #fff1e8
#define C565_GRAPE   0x83B3u   // MOY64 'd' #83769c
#define C565_RED     0xF809u   // #ff004d
#define C565_ORANGE  0xFD00u   // #ffa300
#define C565_YELLOW  0xFF64u   // #ffec27
#define C565_LIME    0x0726u   // #00e436
#define C565_SKY     0x2D7Fu   // #29adff
#define C565_PINK    0xFBB5u   // #ff77a8
#define C565_DAY_C1  0xE73Du   // #e2e5ee
#define C565_DAY_C2  0xE71Eu   // #e5e3f1
#define C565_DAY_SH  0xCE9Cu   // #cfd3e2

// Canonical 16x16 Moy colour table matching moy_scr.c's art_colour.
static const uint16_t MOY_COL[5] = {
    C565_BLACK, C565_PLUM, C565_SILVER, C565_CREAM, C565_GRAPE
};

// ---- static scene tables -------------------------------------------------------

// 2D greedy-merged rectangles of canonical 16x16 MOY_ART (39 rects).
// col: 0=black, 1=plum, 2=silver, 3=cream, 4=grape.
typedef struct {
    uint8_t c, r, w, h, col;
} moy_rect_t;

static const moy_rect_t MOY_RECTS[39] = {
    { 3,  1,  7,  1, 0}, { 2,  2,  1,  1, 0}, { 3,  2,  7,  1, 4},
    {10,  2,  1,  4, 0}, { 1,  3,  1, 10, 0}, { 2,  3,  1, 10, 4},
    { 3,  3,  2,  1, 2}, { 5,  3,  5,  3, 4}, { 3,  4,  2,  2, 4},
    {11,  5,  3,  1, 0}, { 3,  6,  1,  7, 4}, { 4,  6,  2,  1, 3},
    { 6,  6,  1,  4, 4}, { 7,  6,  2,  1, 3}, { 9,  6,  5,  7, 4},
    {14,  6,  1,  7, 0}, { 4,  7,  1,  1, 3}, { 5,  7,  1,  1, 0},
    { 7,  7,  1,  1, 3}, { 8,  7,  1,  1, 0}, { 4,  8,  2,  1, 4},
    { 7,  8,  2,  1, 4}, { 4,  9,  1,  1, 0}, { 5,  9,  1,  1, 4},
    { 7,  9,  1,  1, 4}, { 8,  9,  1,  1, 0}, { 4, 10,  1,  3, 4},
    { 5, 10,  3,  1, 0}, { 8, 10,  1,  3, 4}, { 5, 11,  3,  2, 4},
    { 2, 13,  1,  2, 0}, { 3, 13, 10,  1, 1}, {13, 13,  1,  1, 0},
    { 3, 14,  3,  1, 1}, { 6, 14,  3,  1, 0}, { 9, 14,  3,  1, 1},
    {12, 14,  1,  1, 0}, { 3, 15,  3,  1, 0}, { 9, 15,  3,  1, 0},
};

// Outer perimeter extrusion segments of MOY_ART (28 quads, all black outline).
// dir: 0=top(+Y), 1=bot(-Y), 2=left(-X), 3=right(+X).
// For top/bot: a=col0, b=row, len=width. For left/right: a=col, b=row0, len=height.
typedef struct {
    uint8_t dir, a, b, len;
} moy_rim_t;

static const moy_rim_t MOY_RIMS[28] = {
    {0,  3,  1,  7}, {0,  2,  2,  1}, {0, 10,  2,  1}, {0,  1,  3,  1},
    {0, 11,  5,  3}, {0, 14,  6,  1},
    {1,  1, 13,  1}, {1, 14, 13,  1}, {1, 13, 14,  1}, {1,  2, 15,  1},
    {1,  6, 15,  3}, {1, 12, 15,  1}, {1,  3, 16,  3}, {1,  9, 16,  3},
    {2,  1,  3, 10}, {2,  2,  2,  1}, {2,  2, 13,  2}, {2,  3,  1,  1},
    {2,  3, 15,  1}, {2,  9, 15,  1},
    {3,  6, 15,  1}, {3, 10,  1,  1}, {3, 11,  2,  3}, {3, 12, 15,  1},
    {3, 13, 14,  1}, {3, 14,  5,  1}, {3, 14, 13,  1}, {3, 15,  6,  7},
};

// Four self-building bridge blocks that re-stack into flanking towers on E3.
typedef struct {
    uint16_t col;
    float bx, by, bz;
    float tx, ty, tz;
    float w, h, d, sy, rot_y;
    float t_flip, t_hit;
} bridge_spec_t;

static const bridge_spec_t BRIDGE_SPECS[4] = {
    {C565_RED,    -3.0f * STEP_DIST, -0.26f, 0.0f, -2.95f, 0.14f, -0.58f,
     1.48f, 0.52f, 0.92f, 1.00f,  0.16f, -0.08f, 0.000f},
    {C565_ORANGE, -2.0f * STEP_DIST, -0.26f, 0.0f, -2.55f, 0.66f, -0.68f,
     1.48f, 0.52f, 0.92f, 1.00f,  0.10f,  0.10f, 0.267f},
    {C565_YELLOW, -1.0f * STEP_DIST, -0.26f, 0.0f, -2.28f, 1.15f, -0.78f,
     1.48f, 0.52f, 0.92f, 0.88f,  0.06f,  0.34f, 0.533f},
    {C565_LIME,    1.0f * STEP_DIST, -0.26f, 0.0f,  2.72f, 0.20f, -0.58f,
     1.48f, 0.52f, 0.92f, 1.12f, -0.16f,  0.56f, 0.800f},
};

// Six pop-out maker creations (E3 left halo, G3 right halo).
enum {
    CRE_STAR = 0, CRE_OCTA = 1, CRE_HEART = 2,
    CRE_NOTE = 3, CRE_BRICK = 4, CRE_CUBE = 5,
};

typedef struct {
    uint8_t kind;
    uint16_t col;
    float t0;
    float sx, sy;
    float tx, ty, tz;
    float rx, ry;
} creation_spec_t;

static const creation_spec_t CREATION_SPECS[6] = {
    {CRE_STAR,  C565_YELLOW, T_E3,         -2.2f, 1.2f, -2.72f, 2.74f, -0.10f,  0.16f,  0.60f},
    {CRE_OCTA,  C565_SKY,    T_E3 + 0.04f, -1.8f, 1.3f, -1.45f, 2.92f, -0.30f,  0.50f,  2.10f},
    {CRE_HEART, C565_RED,    T_E3 + 0.07f, -2.5f, 0.8f, -3.72f, 1.75f,  0.25f,  0.10f, -0.50f},
    {CRE_NOTE,  C565_ORANGE, T_G3,          2.2f, 1.2f,  2.65f, 2.62f, -0.10f, -0.12f, -0.60f},
    {CRE_BRICK, C565_LIME,   T_G3 + 0.04f,  2.5f, 0.8f,  3.62f, 1.72f,  0.25f,  0.30f,  0.85f},
    {CRE_CUBE,  C565_PINK,   T_G3 + 0.07f,  1.8f, 1.3f,  1.45f, 2.92f, -0.30f,  0.55f, -2.00f},
};

// 5-point star perimeter contour (10 vertices, R=0.46, r=0.21, CCW).
static const float STAR_XY[10][2] = {
    { 0.0000f,  0.4600f}, {-0.1234f,  0.1699f}, {-0.4375f,  0.1421f},
    {-0.1997f, -0.0649f}, {-0.2704f, -0.3721f}, { 0.0000f, -0.2100f},
    { 0.2704f, -0.3721f}, { 0.1997f, -0.0649f}, { 0.4375f,  0.1421f},
    { 0.1234f,  0.1699f},
};

// Regular hexagon unit circle (CCW from +Y in XZ plane: cos, -sin).
static const float HEX_XZ[6][2] = {
    { 1.0000f,  0.0000f}, { 0.5000f, -0.8660f}, {-0.5000f, -0.8660f},
    {-1.0000f,  0.0000f}, {-0.5000f,  0.8660f}, { 0.5000f,  0.8660f},
};

// Non-overlapping box sub-parts: (cx, cy, cz, hx, hy, hz).
typedef struct {
    float cx, cy, cz, hx, hy, hz;
} part_box_t;

// Voxel heart: 5 non-overlapping boxes matching makeHeart3D silhouette.
static const part_box_t HEART_BOXES[5] = {
    {-0.20f,  0.165f, 0.0f, 0.10f, 0.085f, 0.10f},
    { 0.20f,  0.165f, 0.0f, 0.10f, 0.085f, 0.10f},
    { 0.00f,  0.000f, 0.0f, 0.39f, 0.080f, 0.10f},
    { 0.00f, -0.160f, 0.0f, 0.30f, 0.080f, 0.10f},
    { 0.00f, -0.320f, 0.0f, 0.10f, 0.080f, 0.10f},
};

// Musical note: 3 abutting non-overlapping boxes (stem, head, flag).
static const part_box_t NOTE_BOXES[3] = {
    { 0.04f,  0.08f, 0.0f, 0.055f, 0.33f, 0.10f},
    {-0.14f, -0.23f, 0.0f, 0.125f, 0.115f, 0.10f},
    { 0.205f, 0.33f, 0.0f, 0.110f, 0.070f, 0.10f},
};

// ---- math & easing helpers -----------------------------------------------------

typedef struct {
    float x, y, z;
} vec3_t;

static inline float clampf(float x, float a, float b) {
    return x < a ? a : (x > b ? b : x);
}

static inline float clamp01(float x) {
    return x < 0.0f ? 0.0f : (x > 1.0f ? 1.0f : x);
}

static inline float lerpf(float a, float b, float t) {
    return a + (b - a) * t;
}

static inline float ease_out_cubic(float x) {
    float t = 1.0f - clamp01(x);
    return 1.0f - t * t * t;
}

static inline float ease_in_cubic(float x) {
    float t = clamp01(x);
    return t * t * t;
}

static inline float ease_in_out_cubic(float x) {
    float t = clamp01(x);
    if (t < 0.5f) {
        return 4.0f * t * t * t;
    }
    float u = -2.0f * t + 2.0f;
    return 1.0f - (u * u * u) * 0.5f;
}

static inline float ease_out_back(float x) {
    const float c1 = 1.70158f;
    const float c3 = c1 + 1.0f;
    float t = clamp01(x) - 1.0f;
    return 1.0f + c3 * t * t * t + c1 * t * t;
}

static inline vec3_t v3_sub(vec3_t a, vec3_t b) {
    return (vec3_t){a.x - b.x, a.y - b.y, a.z - b.z};
}

static inline float v3_dot(vec3_t a, vec3_t b) {
    return a.x * b.x + a.y * b.y + a.z * b.z;
}

static inline vec3_t v3_cross(vec3_t a, vec3_t b) {
    return (vec3_t){
        a.y * b.z - a.z * b.y,
        a.z * b.x - a.x * b.z,
        a.x * b.y - a.y * b.x,
    };
}

static inline vec3_t v3_norm(vec3_t v) {
    float len = sqrtf(v.x * v.x + v.y * v.y + v.z * v.z);
    if (len < 1e-6f) {
        return (vec3_t){0.0f, 0.0f, 1.0f};
    }
    float inv = 1.0f / len;
    return (vec3_t){v.x * inv, v.y * inv, v.z * inv};
}

// 3x3 rotation matrix R = Rx(rx) * Ry(ry) * Rz(rz) (Three.js 'XYZ' Euler order).
typedef struct {
    float m[9];
    float tx, ty, tz;
    float sx, sy, sz;
} xform_t;

static void xform_set(xform_t *xf, float tx, float ty, float tz,
                      float rx, float ry, float rz, float sx, float sy, float sz) {
    float cx = cosf(rx), sxr = sinf(rx);
    float cy = cosf(ry), syr = sinf(ry);
    float cz = cosf(rz), szr = sinf(rz);
    // R = Rx * Ry * Rz
    xf->m[0] = cy * cz;
    xf->m[1] = -cy * szr;
    xf->m[2] = syr;
    xf->m[3] = cx * szr + sxr * syr * cz;
    xf->m[4] = cx * cz - sxr * syr * szr;
    xf->m[5] = -sxr * cy;
    xf->m[6] = sxr * szr - cx * syr * cz;
    xf->m[7] = sxr * cz + cx * syr * szr;
    xf->m[8] = cx * cy;
    xf->tx = tx; xf->ty = ty; xf->tz = tz;
    xf->sx = sx; xf->sy = sy; xf->sz = sz;
}

static inline vec3_t xform_pt(const xform_t *xf, float lx, float ly, float lz) {
    float x = lx * xf->sx, y = ly * xf->sy, z = lz * xf->sz;
    return (vec3_t){
        xf->m[0] * x + xf->m[1] * y + xf->m[2] * z + xf->tx,
        xf->m[3] * x + xf->m[4] * y + xf->m[5] * z + xf->ty,
        xf->m[6] * x + xf->m[7] * y + xf->m[8] * z + xf->tz,
    };
}

// ---- colour helpers (integer RGB565) -------------------------------------------

static inline uint16_t wire565(uint16_t c, int swap) {
    return swap ? (uint16_t)((c >> 8) | (c << 8)) : c;
}

static inline int luma565(uint16_t c) {
    int r = (c >> 11) & 31;
    int g = (c >> 5) & 63;
    int b = c & 31;
    return r * 2 + g * 5 + b; // 0..408
}

// Scale RGB565 channels by k/256 (k in 0..256).
static inline uint16_t shade565(uint16_t c, int k) {
    if (k >= 256) {
        return c;
    }
    if (k <= 0) {
        return 0;
    }
    int r = (((c >> 11) & 31) * k + 128) >> 8;
    int g = (((c >> 5) & 63) * k + 128) >> 8;
    int b = ((c & 31) * k + 128) >> 8;
    if (r > 31) r = 31;
    if (g > 63) g = 63;
    if (b > 31) b = 31;
    return (uint16_t)((r << 11) | (g << 5) | b);
}

// ---- frame scene buffer (stack-allocated, ~6.5 KB) -----------------------------

#define MAX_TRIS 384

typedef struct {
    int16_t x0, y0, x1, y1, x2, y2;     // top to bottom: y0 <= y1 <= y2
    uint16_t wire_col;
    int16_t zkey;
} anim_tri_t;

typedef struct {
    // Camera
    vec3_t eye, right, up, fwd;
    float focal, half_w, half_h;
    int w, h, swap;

    // Theme colours (canonical RGB565)
    uint16_t bg, ink, accent, white_surf, shadow_col;
    uint16_t c1_col, c2_col;
    int c1_x, c1_y, c1_r;
    int c2_x, c2_y, c2_r;
    int draw_circles;

    // Wordmark state
    int show_word;
    int word_fw, word_x, word_base_y, word_w;
    int stripe_x, stripe_y, stripe_w, stripe_h;

    // Flat-shaded triangle list
    int ntris;
    anim_tri_t tris[MAX_TRIS];
} anim_frame_t;

// Normalized key light direction from (5, 11, 8).
static const vec3_t KEY_LIGHT = {0.3441236f, 0.7570719f, 0.5505978f};

// Project and append one CCW triangle if front-facing and inside the screen.
// `unlit`: skip Lambert shading. `flat_blend`: blend lit shade toward 1.0.
// `z_bias`: view-space depth offset (negative pulls closer in sort order).
static void emit_tri(anim_frame_t *f, vec3_t p0, vec3_t p1, vec3_t p2,
                     uint16_t col, int unlit, float flat_blend, float z_bias) {
    if (f->ntris >= MAX_TRIS) {
        return;
    }
    vec3_t e1 = v3_sub(p1, p0);
    vec3_t e2 = v3_sub(p2, p0);
    vec3_t n = v3_cross(e1, e2);
    // Perspective backface cull in world space: outward normal must face eye.
    if (v3_dot(n, v3_sub(f->eye, p0)) <= 0.0f) {
        return;
    }

    vec3_t d0 = v3_sub(p0, f->eye);
    vec3_t d1 = v3_sub(p1, f->eye);
    vec3_t d2 = v3_sub(p2, f->eye);
    float vz0 = v3_dot(d0, f->fwd);
    float vz1 = v3_dot(d1, f->fwd);
    float vz2 = v3_dot(d2, f->fwd);
    if (vz0 < 0.25f || vz1 < 0.25f || vz2 < 0.25f) {
        return;
    }

    float inv0 = f->focal / vz0;
    float inv1 = f->focal / vz1;
    float inv2 = f->focal / vz2;

    float sx0 = f->half_w + v3_dot(d0, f->right) * inv0;
    float sy0 = f->half_h - v3_dot(d0, f->up) * inv0;
    float sx1 = f->half_w + v3_dot(d1, f->right) * inv1;
    float sy1 = f->half_h - v3_dot(d1, f->up) * inv1;
    float sx2 = f->half_w + v3_dot(d2, f->right) * inv2;
    float sy2 = f->half_h - v3_dot(d2, f->up) * inv2;

    // Quick screen-bounds reject.
    float minx = sx0 < sx1 ? (sx0 < sx2 ? sx0 : sx2) : (sx1 < sx2 ? sx1 : sx2);
    float maxx = sx0 > sx1 ? (sx0 > sx2 ? sx0 : sx2) : (sx1 > sx2 ? sx1 : sx2);
    float miny = sy0 < sy1 ? (sy0 < sy2 ? sy0 : sy2) : (sy1 < sy2 ? sy1 : sy2);
    float maxy = sy0 > sy1 ? (sy0 > sy2 ? sy0 : sy2) : (sy1 > sy2 ? sy1 : sy2);
    if (maxx < 0.0f || minx >= (float)f->w || maxy < 0.0f || miny >= (float)f->h) {
        return;
    }

    // Clamp extreme off-screen coordinates so int16_t and moy_tri edge loops stay bounded.
    int x0 = (int)floorf(clampf(sx0, -2048.0f, 4095.0f) + 0.5f);
    int y0 = (int)floorf(clampf(sy0, -2048.0f, 4095.0f) + 0.5f);
    int x1 = (int)floorf(clampf(sx1, -2048.0f, 4095.0f) + 0.5f);
    int y1 = (int)floorf(clampf(sy1, -2048.0f, 4095.0f) + 0.5f);
    int x2 = (int)floorf(clampf(sx2, -2048.0f, 4095.0f) + 0.5f);
    int y2 = (int)floorf(clampf(sy2, -2048.0f, 4095.0f) + 0.5f);

    uint16_t lit = col;
    if (!unlit && col != C565_BLACK) {
        vec3_t nn = v3_norm(n);
        float ndl = v3_dot(nn, KEY_LIGHT);
        if (ndl < 0.0f) ndl = 0.0f;
        float shade = 0.66f + 0.38f * ndl;
        if (shade > 1.0f) shade = 1.0f;
        if (flat_blend > 0.0f) {
            shade = lerpf(shade, 1.0f, flat_blend);
        }
        int k = (int)(shade * 256.0f + 0.5f);
        lit = shade565(col, k);
    }

    float zavg = (vz0 + vz1 + vz2) * (1.0f / 3.0f) + z_bias;
    int zk = (int)(clampf(zavg, -30.0f, 30.0f) * 512.0f);

    // Its corners top to bottom, as moy_tri orders them, so a band finds
    // the rows it spans in y0 and y2.
    int tt;
    if (y0 > y1) { tt = x0; x0 = x1; x1 = tt; tt = y0; y0 = y1; y1 = tt; }
    if (y0 > y2) { tt = x0; x0 = x2; x2 = tt; tt = y0; y0 = y2; y2 = tt; }
    if (y1 > y2) { tt = x1; x1 = x2; x2 = tt; tt = y1; y1 = y2; y2 = tt; }
    anim_tri_t *t = &f->tris[f->ntris++];
    t->x0 = (int16_t)x0; t->y0 = (int16_t)y0;
    t->x1 = (int16_t)x1; t->y1 = (int16_t)y1;
    t->x2 = (int16_t)x2; t->y2 = (int16_t)y2;
    t->wire_col = wire565(lit, f->swap);
    t->zkey = (int16_t)zk;
}

static inline void emit_quad(anim_frame_t *f, vec3_t p0, vec3_t p1, vec3_t p2, vec3_t p3,
                             uint16_t col, int unlit, float flat_blend, float z_bias) {
    emit_tri(f, p0, p1, p2, col, unlit, flat_blend, z_bias);
    emit_tri(f, p0, p2, p3, col, unlit, flat_blend, z_bias);
}

// Sort slice [lo, hi) back-to-front (largest zkey drawn first).
static void sort_tris(anim_tri_t *tris, int lo, int hi) {
    for (int i = lo + 1; i < hi; i++) {
        anim_tri_t key = tris[i];
        int j = i - 1;
        while (j >= lo && tris[j].zkey < key.zkey) {
            tris[j + 1] = tris[j];
            j--;
        }
        tris[j + 1] = key;
    }
}

// ---- primitive emitters --------------------------------------------------------

static void emit_box(anim_frame_t *f, const xform_t *xf,
                     float cx, float cy, float cz, float hx, float hy, float hz,
                     uint16_t col, int unlit, float z_bias) {
    vec3_t v[8];
    float xs[2] = {cx - hx, cx + hx};
    float ys[2] = {cy - hy, cy + hy};
    float zs[2] = {cz - hz, cz + hz};
    for (int i = 0; i < 8; i++) {
        v[i] = xform_pt(xf, xs[i & 1], ys[(i >> 1) & 1], zs[(i >> 2) & 1]);
    }
    // +Z front (4,5,7,6), -Z back (1,0,2,3), +X right (5,1,3,7),
    // -X left (0,4,6,2), +Y top (6,7,3,2), -Y bottom (0,1,5,4).
    emit_quad(f, v[4], v[5], v[7], v[6], col, unlit, 0.0f, z_bias);
    emit_quad(f, v[1], v[0], v[2], v[3], col, unlit, 0.0f, z_bias);
    emit_quad(f, v[5], v[1], v[3], v[7], col, unlit, 0.0f, z_bias);
    emit_quad(f, v[0], v[4], v[6], v[2], col, unlit, 0.0f, z_bias);
    emit_quad(f, v[6], v[7], v[3], v[2], col, unlit, 0.0f, z_bias);
    emit_quad(f, v[0], v[1], v[5], v[4], col, unlit, 0.0f, z_bias);
}

static void emit_moy_slab(anim_frame_t *f, const xform_t *xf, float flat_blend) {
    const float zf = MOY_DEPTH * 0.5f;
    const float zb = -zf;

    // A planar extrusion has an exact painter order with no per-triangle sort:
    // whenever the front (or back) face faces the eye, every perimeter rim wall
    // lies strictly behind that face plane along every view ray, so emitting
    // (1) visible black rim walls, (2) interior grape backing quads (closing any
    // 1-px T-junction cracks at diagonal roll angles), then (3) the 39 coplanar
    // detail rects is exact at every roll and 360-deg twirl angle.

    // 1. Outer perimeter extrusion walls (28 quads, solid black).
    for (int i = 0; i < 28; i++) {
        const moy_rim_t *rm = &MOY_RIMS[i];
        vec3_t p0, p1, p2, p3;
        if (rm->dir == 0 || rm->dir == 1) {
            float x0 = ((float)rm->a - 8.0f) * MOY_PX_SIZE;
            float x1 = ((float)(rm->a + rm->len) - 8.0f) * MOY_PX_SIZE;
            float y  = (8.0f - (float)rm->b) * MOY_PX_SIZE;
            if (rm->dir == 0) {
                p0 = xform_pt(xf, x0, y, zf); p1 = xform_pt(xf, x1, y, zf);
                p2 = xform_pt(xf, x1, y, zb); p3 = xform_pt(xf, x0, y, zb);
            } else {
                p0 = xform_pt(xf, x0, y, zb); p1 = xform_pt(xf, x1, y, zb);
                p2 = xform_pt(xf, x1, y, zf); p3 = xform_pt(xf, x0, y, zf);
            }
        } else {
            float x  = ((float)rm->a - 8.0f) * MOY_PX_SIZE;
            float yt = (8.0f - (float)rm->b) * MOY_PX_SIZE;
            float yb = (8.0f - (float)(rm->b + rm->len)) * MOY_PX_SIZE;
            if (rm->dir == 2) {
                p0 = xform_pt(xf, x, yb, zb); p1 = xform_pt(xf, x, yb, zf);
                p2 = xform_pt(xf, x, yt, zf); p3 = xform_pt(xf, x, yt, zb);
            } else {
                p0 = xform_pt(xf, x, yb, zf); p1 = xform_pt(xf, x, yb, zb);
                p2 = xform_pt(xf, x, yt, zb); p3 = xform_pt(xf, x, yt, zf);
            }
        }
        emit_quad(f, p0, p1, p2, p3, C565_BLACK, 1, 0.0f, 0.0f);
    }

    // Determine whether front (+Z) or back (-Z) faces the camera once.
    vec3_t fc = xform_pt(xf, 0.0f, 0.0f, zf);
    vec3_t fx = xform_pt(xf, 1.0f, 0.0f, zf);
    vec3_t fy = xform_pt(xf, 0.0f, 1.0f, zf);
    vec3_t fn = v3_cross(v3_sub(fx, fc), v3_sub(fy, fc));
    int front_vis = v3_dot(fn, v3_sub(f->eye, fc)) > 0.0f;

    // 2. Interior grape backing quads.
    static const uint8_t backing[2][4] = {{2, 2, 8, 11}, {10, 6, 4, 7}};
    for (int i = 0; i < 2; i++) {
        float x0 = ((float)backing[i][0] - 8.0f) * MOY_PX_SIZE;
        float x1 = ((float)(backing[i][0] + backing[i][2]) - 8.0f) * MOY_PX_SIZE;
        float yt = (8.0f - (float)backing[i][1]) * MOY_PX_SIZE;
        float yb = (8.0f - (float)(backing[i][1] + backing[i][3])) * MOY_PX_SIZE;
        if (front_vis) {
            emit_quad(f, xform_pt(xf, x0, yb, zf), xform_pt(xf, x1, yb, zf),
                      xform_pt(xf, x1, yt, zf), xform_pt(xf, x0, yt, zf),
                      C565_GRAPE, 0, flat_blend, 0.0f);
        } else {
            emit_quad(f, xform_pt(xf, x1, yb, zb), xform_pt(xf, x0, yb, zb),
                      xform_pt(xf, x0, yt, zb), xform_pt(xf, x1, yt, zb),
                      C565_GRAPE, 0, 0.0f, 0.0f);
        }
    }

    // 3. Coplanar 16x16 detail rects.
    for (int i = 0; i < 39; i++) {
        const moy_rect_t *r = &MOY_RECTS[i];
        float x0 = ((float)r->c - 8.0f) * MOY_PX_SIZE;
        float x1 = ((float)(r->c + r->w) - 8.0f) * MOY_PX_SIZE;
        float yt = (8.0f - (float)r->r) * MOY_PX_SIZE;
        float yb = (8.0f - (float)(r->r + r->h)) * MOY_PX_SIZE;
        uint16_t col = MOY_COL[r->col];
        if (front_vis) {
            emit_quad(f, xform_pt(xf, x0, yb, zf), xform_pt(xf, x1, yb, zf),
                      xform_pt(xf, x1, yt, zf), xform_pt(xf, x0, yt, zf),
                      col, 0, flat_blend, 0.0f);
        } else {
            emit_quad(f, xform_pt(xf, x1, yb, zb), xform_pt(xf, x0, yb, zb),
                      xform_pt(xf, x0, yt, zb), xform_pt(xf, x1, yt, zb),
                      col, 0, 0.0f, 0.0f);
        }
    }
}

static void emit_star(anim_frame_t *f, const xform_t *xf, uint16_t col) {
    const float hz = 0.10f;
    vec3_t cf = xform_pt(xf, 0.0f, 0.0f,  hz);
    vec3_t cb = xform_pt(xf, 0.0f, 0.0f, -hz);
    vec3_t pf[10], pb[10];
    for (int i = 0; i < 10; i++) {
        pf[i] = xform_pt(xf, STAR_XY[i][0], STAR_XY[i][1],  hz);
        pb[i] = xform_pt(xf, STAR_XY[i][0], STAR_XY[i][1], -hz);
    }
    int start = f->ntris;
    for (int i = 0; i < 10; i++) {
        int j = (i + 1) % 10;
        emit_tri(f, cf, pf[i], pf[j], col, 0, 0.0f, 0.0f);
        emit_tri(f, cb, pb[j], pb[i], col, 0, 0.0f, 0.0f);
        emit_quad(f, pf[i], pb[i], pb[j], pf[j], col, 0, 0.0f, 0.0f);
    }
    sort_tris(f->tris, start, f->ntris);
}

static void emit_octahedron(anim_frame_t *f, const xform_t *xf, uint16_t col) {
    const float r = 0.35f;
    vec3_t px = xform_pt(xf,  r, 0, 0), nx = xform_pt(xf, -r, 0, 0);
    vec3_t py = xform_pt(xf, 0,  r, 0), ny = xform_pt(xf, 0, -r, 0);
    vec3_t pz = xform_pt(xf, 0, 0,  r), nz = xform_pt(xf, 0, 0, -r);
    emit_tri(f, pz, px, py, col, 0, 0.0f, 0.0f);
    emit_tri(f, px, nz, py, col, 0, 0.0f, 0.0f);
    emit_tri(f, nz, nx, py, col, 0, 0.0f, 0.0f);
    emit_tri(f, nx, pz, py, col, 0, 0.0f, 0.0f);
    emit_tri(f, px, pz, ny, col, 0, 0.0f, 0.0f);
    emit_tri(f, nz, px, ny, col, 0, 0.0f, 0.0f);
    emit_tri(f, nx, nz, ny, col, 0, 0.0f, 0.0f);
    emit_tri(f, pz, nx, ny, col, 0, 0.0f, 0.0f);
}

static void emit_brick(anim_frame_t *f, const xform_t *xf, uint16_t col) {
    int start = f->ntris;
    emit_box(f, xf, 0.0f, 0.0f, 0.0f, 0.32f, 0.165f, 0.175f, col, 0, 0.0f);
    const float r = 0.095f, y0 = 0.165f, y1 = 0.275f;
    static const float stud_x[2] = {-0.18f, 0.18f};
    for (int s = 0; s < 2; s++) {
        float sx = stud_x[s];
        vec3_t top_c = xform_pt(xf, sx, y1, 0.0f);
        vec3_t b[6], t[6];
        for (int k = 0; k < 6; k++) {
            b[k] = xform_pt(xf, sx + HEX_XZ[k][0] * r, y0, HEX_XZ[k][1] * r);
            t[k] = xform_pt(xf, sx + HEX_XZ[k][0] * r, y1, HEX_XZ[k][1] * r);
        }
        for (int k = 0; k < 6; k++) {
            int j = (k + 1) % 6;
            emit_tri(f, top_c, t[k], t[j], col, 0, 0.0f, -0.02f);
            emit_quad(f, b[k], b[j], t[j], t[k], col, 0, 0.0f, -0.02f);
        }
    }
    sort_tris(f->tris, start, f->ntris);
}

static void emit_creation(anim_frame_t *f, const xform_t *xf, uint8_t kind, uint16_t col) {
    switch (kind) {
        case CRE_STAR:
            emit_star(f, xf, col);
            break;
        case CRE_OCTA:
            emit_octahedron(f, xf, col);
            break;
        case CRE_HEART: {
            int start = f->ntris;
            for (int i = 0; i < 5; i++) {
                const part_box_t *b = &HEART_BOXES[i];
                emit_box(f, xf, b->cx, b->cy, b->cz, b->hx, b->hy, b->hz, col, 0, 0.0f);
            }
            sort_tris(f->tris, start, f->ntris);
            break;
        }
        case CRE_NOTE: {
            int start = f->ntris;
            for (int i = 0; i < 3; i++) {
                const part_box_t *b = &NOTE_BOXES[i];
                emit_box(f, xf, b->cx, b->cy, b->cz, b->hx, b->hy, b->hz, col, 0, 0.0f);
            }
            sort_tris(f->tris, start, f->ntris);
            break;
        }
        case CRE_BRICK:
            emit_brick(f, xf, col);
            break;
        default:
            emit_box(f, xf, 0.0f, 0.0f, 0.0f, 0.21f, 0.21f, 0.21f, col, 0, 0.0f);
            break;
    }
}

// Flat opaque indigo diamond shock-frame expanding beneath the stage on "da".
static void emit_diamond_ring(anim_frame_t *f, float y, float sc) {
    float ri = 1.48f * sc;
    float ro = 1.72f * sc;
    vec3_t o[4] = {
        {0.0f, y,  ro}, { ro, y, 0.0f}, {0.0f, y, -ro}, {-ro, y, 0.0f}
    };
    vec3_t in[4] = {
        {0.0f, y,  ri}, { ri, y, 0.0f}, {0.0f, y, -ri}, {-ri, y, 0.0f}
    };
    for (int k = 0; k < 4; k++) {
        int j = (k + 1) & 3;
        emit_quad(f, o[k], o[j], in[j], in[k], f->accent, 1, 0.0f, 0.0f);
    }
}

// ---- scene evaluation at time t ------------------------------------------------

static void build_frame(anim_frame_t *f, int w, int h, int swap,
                        const uint16_t *pal, uint32_t t_ms) {
    memset(f, 0, sizeof(*f));
    f->w = w;
    f->h = h;
    f->swap = swap;
    f->half_w = (float)w * 0.5f;
    f->half_h = (float)h * 0.5f;

    float t = (float)t_ms * 0.001f;
    if (t > 3.80f) t = 3.80f;

    // Theme palette derivation: Moy Day uses exact prototype tones; any other
    // stored palette (e.g. Moy Night, Blocks, Contrast) derives matching circles,
    // contact shadow and keyframe surface from pal[].
    f->bg = pal[MOY_SPLASH_BG];
    f->ink = pal[MOY_SPLASH_INK];
    f->accent = pal[MOY_SPLASH_VALUE];
    int light = luma565(f->bg) > 190;
    uint16_t c1_base, c2_base;
    if (f->bg == moy_splash_day[MOY_SPLASH_BG]) {
        c1_base = C565_DAY_C1;
        c2_base = C565_DAY_C2;
        f->shadow_col = C565_DAY_SH;
        f->white_surf = C565_WHITE;
    } else if (light) {
        c1_base = moy_scr_mix(f->bg, pal[MOY_SPLASH_DIM], 16);
        c2_base = moy_scr_mix(f->bg, f->accent, 14);
        f->shadow_col = moy_scr_mix(f->bg, pal[MOY_SPLASH_DIM], 48);
        f->white_surf = C565_WHITE;
    } else {
        c1_base = moy_scr_mix(f->bg, pal[MOY_SPLASH_DIM], 24);
        c2_base = moy_scr_mix(f->bg, f->accent, 20);
        f->shadow_col = moy_scr_mix(f->bg, f->accent, 64);
        f->white_surf = moy_scr_mix(f->bg, f->ink, 52);
    }

    // Exact splash layout metrics (matching moy_scr.c's splash_paint).
    int desk = moy_scr_desk(w, h);
    int sp_scale = (w < h ? w : h) / 56;
    if (sp_scale < 3) sp_scale = 3;
    int sp_n = 16 * sp_scale;
    int sp_fw = desk ? 40 : (w > 320 ? 26 : 22);
    int sp_cap = moy_scr_cap(MOY_SCR_BOLD, sp_fw);
    int sp_gap = sp_n / 4;
    int sp_block = sp_n + sp_gap + sp_cap;
    int sp_top = (h - sp_block) / 2;
    int sp_word_y = sp_top + sp_n + sp_gap + sp_cap;

    // Aspect-adaptive FOV: exact 28 deg at 1024x600, exact 34 deg at 320x240,
    // preserving horizontal framing on portrait or unusual logical geometries.
    float aspect = (float)w / (float)(h > 0 ? h : 1);
    float tan_half_v;
    if (aspect >= 1.7066f) {
        tan_half_v = tanf(28.0f * (ANIM_PI / 360.0f));
    } else if (aspect >= 1.3333f) {
        float u = (aspect - 1.3333f) / (1.7066f - 1.3333f);
        float fov_deg = lerpf(34.0f, 28.0f, u);
        tan_half_v = tanf(fov_deg * (ANIM_PI / 360.0f));
    } else {
        float safe_a = aspect > 0.25f ? aspect : 0.25f;
        tan_half_v = (tanf(34.0f * (ANIM_PI / 360.0f)) * 1.3333f) / safe_a;
    }
    f->focal = f->half_h / tan_half_v;

    // Camera timeline.
    float roll_u = clamp01(t / T_DA);
    float flatten = ease_in_out_cubic((t - 2.55f) / 0.95f);
    float track_x = lerpf(-2.4f, 0.0f, ease_out_cubic(roll_u));
    float cam_x = lerpf(lerpf(track_x - 0.6f, 1.35f, ease_in_out_cubic(roll_u)), 0.0f, flatten);
    float cam_y = lerpf(lerpf(1.75f, 2.35f, ease_in_out_cubic(roll_u)), 1.05f, flatten);
    float cam_z = lerpf(lerpf(10.8f, 12.6f, ease_in_out_cubic(roll_u)), 10.6f, flatten);
    float look_x = lerpf(track_x * 0.72f, 0.0f, flatten);
    float look_y = lerpf(0.85f, 1.05f, flatten);

    f->eye = (vec3_t){cam_x, cam_y, cam_z};
    vec3_t target = {look_x, look_y, 0.0f};
    f->fwd = v3_norm(v3_sub(target, f->eye));
    f->right = v3_norm(v3_cross(f->fwd, (vec3_t){0.0f, 1.0f, 0.0f}));
    f->up = v3_cross(f->right, f->fwd);

    // Backdrop circles attached to camera far plane, dissolving cleanly into bg on handover.
    int c_mix = (int)(flatten * 256.0f + 0.5f);
    f->c1_col = moy_scr_mix(c1_base, f->bg, c_mix);
    f->c2_col = moy_scr_mix(c2_base, f->bg, c_mix);
    f->draw_circles = (c_mix < 252) && (f->c1_col != f->bg || f->c2_col != f->bg);
    {
        // Where they are drawn, and where they were once no longer.
        float ps = f->focal / 26.0f;
        f->c1_x = (int)floorf(f->half_w + 5.4f * ps + 0.5f);
        f->c1_y = (int)floorf(f->half_h + 3.2f * ps + 0.5f);
        f->c1_r = (int)floorf(4.9f * ps + 0.5f);
        float ps2 = f->focal / 25.9f;
        f->c2_x = (int)floorf(f->half_w - 5.7f * ps2 + 0.5f);
        f->c2_y = (int)floorf(f->half_h + 2.8f * ps2 + 0.5f);
        f->c2_r = (int)floorf(3.8f * ps2 + 0.5f);
    }

    float stage_out = ease_in_cubic((t - 2.55f) / 0.55f);
    float kb_recoil = 0.0f;
    if (t >= T_DA) {
        float dt = t - T_DA;
        kb_recoil = -0.24f * expf(-dt * 10.5f) * sinf(dt * 26.0f);
    }

    // ---- Ground shock-frame (beneath bridge & keyframe blocks on "da") ----
    if (t >= T_DA && t < T_DA + 0.34f) {
        float u = (t - T_DA) / 0.34f;
        float ring_sc = 0.82f + ease_out_cubic(u) * 1.05f;
        emit_diamond_ring(f, -0.42f + kb_recoil, ring_sc);
    }

    // ---- Layer 0: Bridge blocks / flanking towers & capstones ----
    float morph_u = ease_out_back(clamp01((t - T_E3) / 0.36f));
    float morph_lin = ease_in_out_cubic(clamp01((t - T_E3) / 0.34f));

    // Draw bridge blocks bottom-to-top (red, orange, yellow, lime) so stacked
    // tower blocks paint cleanly over the tops of blocks below them.
    if (stage_out < 0.99f) {
        int b_start = f->ntris;
        for (int i = 0; i < 4; i++) {
            const bridge_spec_t *sp = &BRIDGE_SPECS[i];
            if (t < sp->t_flip) continue;
            float flip_u = ease_out_back(clamp01((t - sp->t_flip) / 0.24f));
            float dip = 0.0f;
            if (t >= sp->t_hit && t < T_E3) {
                float dt = t - sp->t_hit;
                dip = -0.18f * expf(-dt * 12.0f) * sinf(dt * 28.0f);
            }
            float flip_y = lerpf(-2.2f, sp->by, clampf(flip_u, 0.0f, 1.08f));
            float flip_rx = lerpf(ANIM_PI * 0.65f, 0.0f, clamp01(flip_u));
            float bx = lerpf(sp->bx, sp->tx, morph_lin);
            float by = lerpf(flip_y + dip, sp->ty, morph_lin) - stage_out * 3.8f;
            float bz = lerpf(sp->bz, sp->tz, morph_lin);
            float sy = lerpf(1.0f, sp->sy, clampf(morph_u, 0.0f, 1.08f));
            float sc = 1.0f - stage_out * 0.7f;
            if (sc < 0.01f) sc = 0.01f;

            xform_t xf;
            xform_set(&xf, bx, by, bz, flip_rx * (1.0f - morph_lin),
                      sp->rot_y * morph_lin, 0.0f, sc, sy * sc, sc);
            // Bias slightly per stack level during morph so upper blocks stay on top.
            float bias = -(float)i * 0.04f * morph_lin;
            emit_box(f, &xf, 0.0f, 0.0f, 0.0f,
                     sp->w * 0.5f, sp->h * 0.5f, sp->d * 0.5f, sp->col, 0, bias);
            // Crisp white maker inlay strip on the front face.
            float ihw = sp->w * 0.21f, ihh = 0.035f, iz = sp->d * 0.5f + 0.015f;
            emit_quad(f, xform_pt(&xf, -ihw, -ihh, iz), xform_pt(&xf,  ihw, -ihh, iz),
                      xform_pt(&xf,  ihw,  ihh, iz), xform_pt(&xf, -ihw,  ihh, iz),
                      C565_WHITE, 1, 0.0f, bias - 0.08f);
        }
        // Only sort bridge blocks when still in a horizontal row (during towers
        // bottom-to-top emission order is already exact!).
        if (morph_lin < 0.5f) {
            sort_tris(f->tris, b_start, f->ntris);
        }

        // G3 Architectural Capstones (dropped onto flanking towers).
        if (t >= T_G3) {
            float u = ease_out_back(clamp01((t - T_G3) / 0.28f));
            float cy = lerpf(3.4f, 0.49f, clampf(u, 0.0f, 1.04f)) - stage_out * 4.0f;
            float sc = 1.0f - stage_out * 0.75f;
            if (sc < 0.01f) sc = 0.01f;
            xform_t xf;
            xform_set(&xf, 2.52f, cy, -0.68f, 0.0f, -0.10f, 0.0f, sc, sc, sc);
            // Lower sky box then upper accent box (non-intersecting stack).
            emit_box(f, &xf,  0.00f, 0.31f, 0.0f, 0.59f, 0.31f, 0.41f, C565_SKY, 0, 0.0f);
            emit_box(f, &xf, -0.22f, 0.83f, 0.0f, 0.38f, 0.21f, 0.36f, f->accent, 0, 0.0f);
        }
        if (t >= T_G3 + 0.04f) {
            float u = ease_out_back(clamp01((t - (T_G3 + 0.04f)) / 0.28f));
            float cy = lerpf(4.1f, 1.38f, clampf(u, 0.0f, 1.04f)) - stage_out * 4.0f;
            float sc = 1.0f - stage_out * 0.75f;
            if (sc < 0.01f) sc = 0.01f;
            xform_t xf;
            xform_set(&xf, -2.45f, cy, -0.78f, 0.0f, 0.08f, 0.0f, sc, sc, sc);
            emit_box(f, &xf, 0.0f, 0.28f, 0.0f, 0.36f, 0.28f, 0.36f, f->accent, 0, 0.0f);
            emit_box(f, &xf, 0.0f, 0.63f, 0.0f, 0.39f, 0.07f, 0.38f, f->white_surf, 0, 0.0f);
        }
    }

    // ---- Layer 1: Central Keyframe Block ----
    if (t >= 0.50f && stage_out < 0.99f) {
        float kb_flip = ease_out_back(clamp01((t - 0.50f) / 0.24f));
        float ky = lerpf(-2.2f, 0.0f, clampf(kb_flip, 0.0f, 1.08f)) + kb_recoil - stage_out * 3.8f;
        float krx = lerpf(ANIM_PI * 0.6f, 0.0f, clamp01(kb_flip));
        xform_t xf;
        xform_set(&xf, 0.0f, ky, 0.0f, krx, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f);
        // Non-intersecting stacked body (y=-0.54..-0.11) + accent collar (y=-0.11..+0.01).
        emit_box(f, &xf, 0.0f, -0.325f, 0.0f, 0.94f, 0.215f, 0.59f, f->white_surf, 0, 0.0f);
        emit_box(f, &xf, 0.0f, -0.050f, 0.0f, 0.96f, 0.060f, 0.61f, f->accent, 1, 0.0f);
    }

    // Golden missing-byte block state (behind Moy initially, pops forward to z=+0.05).
    float bite_out = ease_in_cubic((t - 2.55f) / 0.45f);
    int show_bite = (t >= T_B3 && bite_out < 0.99f);
    float bite_x = 0.0f, bite_y = 0.0f, bite_z = 0.0f, bite_sc = 0.0f, bite_dt = 0.0f;
    if (show_bite) {
        bite_dt = t - T_B3;
        float u = clamp01(bite_dt / 0.34f);
        float hop = sinf(u * ANIM_PI) * 0.62f;
        float bob = sinf(bite_dt * 5.0f) * 0.06f;
        bite_x = lerpf(0.0f, 0.72f, ease_out_cubic(u));
        bite_y = lerpf(1.4f, 2.38f, ease_out_back(u)) + hop + bob;
        bite_z = lerpf(-0.4f, 0.05f, ease_out_cubic(u));
        bite_sc = ease_out_back(clamp01(bite_dt / 0.18f)) * (1.0f - bite_out);
        if (bite_sc < 0.01f) bite_sc = 0.01f;
    }

    // If bite cube is still behind Moy (z < 0), emit before Moy.
    if (show_bite && bite_z < 0.0f) {
        xform_t xf;
        xform_set(&xf, bite_x, bite_y, bite_z, bite_dt * 1.6f, bite_dt * 2.4f, 0.0f,
                  bite_sc, bite_sc, bite_sc);
        emit_box(f, &xf, 0.0f, 0.0f, 0.0f, 0.18f, 0.18f, 0.18f, C565_YELLOW, 0, 0.0f);
    }

    // ---- Layer 2: Contact Shadow + Hero Thin-Slab 3D Moy ----
    float moy_x = 0.0f, moy_y = 0.0f, moy_rz = 0.0f, moy_ry = 0.0f;
    float moy_sx = 1.0f, moy_sy = 1.0f, moy_sz = 1.0f;
    int show_shadow = 0;
    float sh_x = 0.0f, sh_y = 0.02f, sh_sc = 1.0f;

    if (t < T_DA) {
        float step_dur = T_DA / 3.0f;
        int step = (int)(t / step_dur);
        if (step > 2) step = 2;
        float local_u = clamp01((t - (float)step * step_dur) / step_dur);
        static const float a_list[3] = {MOY_H_HALF, MOY_W_HALF, MOY_H_HALF};
        static const float b_list[3] = {MOY_W_HALF, MOY_H_HALF, MOY_W_HALF};
        float start_x = -(float)(3 - step) * STEP_DIST;
        float a = a_list[step], b = b_list[step];
        float pivot_x = start_x + a;
        float theta = ease_in_out_cubic(local_u) * ANIM_HALF_PI;
        float ct = cosf(theta), st = sinf(theta);
        moy_x = pivot_x + (-a * ct + b * st);
        float hop = sinf(local_u * ANIM_PI) * 0.16f;
        moy_y = (a * st + b * ct) + hop;
        moy_rz = (float)(3 - step) * ANIM_HALF_PI - theta;
        show_shadow = 1;
        sh_x = moy_x;
        sh_y = 0.02f;
        sh_sc = 1.0f - hop * 1.5f;
        if (sh_sc < 0.65f) sh_sc = 0.65f;
    } else {
        float dt = t - T_DA;
        if (dt < 0.42f) {
            float env = expf(-dt * 9.5f);
            float wave = cosf(dt * 24.0f);
            moy_sy = 1.0f - 0.25f * env * wave;
            moy_sx = 1.0f + 0.17f * env * wave;
            moy_sz = 1.0f + 0.11f * env * wave;
        }
        float lift_y = 0.0f;
        if (t >= T_B3) {
            float bdt = t - T_B3;
            float bob_t = bdt > 0.36f ? bdt - 0.36f : 0.0f;
            lift_y = ease_out_back(clamp01(bdt / 0.36f)) * 0.56f
                   + sinf(bob_t * 4.2f) * 0.05f * (1.0f - flatten);
            moy_ry = ease_out_cubic(clamp01(bdt / 0.54f)) * ANIM_TWO_PI;
        }
        float base_y = MOY_H_HALF + kb_recoil * (1.0f - stage_out) + lift_y;

        // Exact inverse projection of moy_boot_logo_render's Moy box at flatten == 1.
        float final_sc = ((float)sp_scale * 10.6f)
                       / (f->focal * MOY_PX_SIZE + (float)sp_scale * (MOY_DEPTH * 0.5f));
        float dz = 10.6f - (MOY_DEPTH * 0.5f) * final_sc;
        float target_cx = (float)((w - sp_n) / 2) + 8.0f * (float)sp_scale;
        float target_cy = (float)sp_top + 8.0f * (float)sp_scale;
        float final_x = (target_cx - f->half_w) * dz / f->focal;
        float final_y = 1.05f + (f->half_h - target_cy) * dz / f->focal;

        float sc = lerpf(1.0f, final_sc, flatten);
        moy_x = lerpf(0.0f, final_x, flatten);
        moy_y = lerpf(base_y, final_y, flatten);
        moy_sx *= sc;
        moy_sy *= sc;
        moy_sz *= sc;

        if (flatten < 0.65f && stage_out < 0.85f) {
            show_shadow = 1;
            sh_x = 0.0f;
            sh_y = 0.02f + kb_recoil;
            sh_sc = (1.0f - flatten) * (1.0f - lift_y * 0.45f) * (1.0f - stage_out);
            if (sh_sc < 0.01f) show_shadow = 0;
        }
    }

    if (show_shadow) {
        float hx = 0.74f * sh_sc, hz = 0.24f * sh_sc;
        emit_quad(f, (vec3_t){sh_x - hx, sh_y, sh_sc * 0.0f + hz},
                  (vec3_t){sh_x + hx, sh_y, hz},
                  (vec3_t){sh_x + hx, sh_y, -hz},
                  (vec3_t){sh_x - hx, sh_y, -hz},
                  f->shadow_col, 1, 0.0f, 0.0f);
    }

    {
        xform_t xf;
        xform_set(&xf, moy_x, moy_y, 0.0f, 0.0f, moy_ry, moy_rz, moy_sx, moy_sy, moy_sz);
        emit_moy_slab(f, &xf, flatten);
    }

    // ---- Layer 3: Six Pop-Out Creations + Golden Missing-Byte Block ----
    float items_out = ease_in_cubic((t - 2.52f) / 0.48f);
    if (items_out < 0.99f) {
        for (int i = 0; i < 6; i++) {
            const creation_spec_t *sp = &CREATION_SPECS[i];
            if (t < sp->t0) continue;
            float dt = t - sp->t0;
            float u = clamp01(dt / 0.34f);
            float pop = ease_out_back(u);
            float arc_y = sinf(u * ANIM_PI) * 0.68f;
            float bob = sinf(dt * 4.4f + (float)i * 1.2f) * 0.08f;
            float shrink = 1.0f - items_out;
            float px = lerpf(sp->sx, sp->tx, pop) * (1.0f - items_out * 0.30f);
            float py = lerpf(sp->sy, sp->ty, pop) + arc_y + bob - items_out * 1.4f;
            float pz = sp->tz * pop;
            float sc = clampf(pop, 0.01f, 1.12f) * shrink;
            if (sc < 0.01f) continue;

            xform_t xf;
            xform_set(&xf, px, py, pz,
                      sp->rx + dt * 0.85f, sp->ry * dt * 0.8f,
                      sinf(dt * 2.0f + (float)i) * 0.14f, sc, sc, sc);
            emit_creation(f, &xf, sp->kind, sp->col);
        }
    }

    if (show_bite && bite_z >= 0.0f) {
        xform_t xf;
        xform_set(&xf, bite_x, bite_y, bite_z, bite_dt * 1.6f, bite_dt * 2.4f, 0.0f,
                  bite_sc, bite_sc, bite_sc);
        emit_box(f, &xf, 0.0f, 0.0f, 0.0f, 0.18f, 0.18f, 0.18f, C565_YELLOW, 0, 0.0f);
    }

    // ---- Wordmark (`moybyte` + accent stripe) ----
    if (t >= T_B3 + 0.04f) {
        static const char word[] = "moybyte";
        float u_in = ease_out_back(clamp01((t - (T_B3 + 0.04f)) / 0.25f));
        int ww = moy_scr_width(MOY_SCR_BOLD, sp_fw, word, sizeof(word) - 1);
        int y_climax = h - (desk ? 58 : (h > 240 ? 32 : 24));
        if (y_climax < sp_word_y) y_climax = sp_word_y;
        float y_enter = (float)y_climax + (1.0f - u_in) * (float)(sp_cap + 12);
        int base_y = (int)floorf(lerpf(y_enter, (float)sp_word_y, flatten) + 0.5f);

        f->show_word = 1;
        f->word_fw = sp_fw;
        f->word_x = (w - ww) / 2;
        f->word_w = ww;
        f->word_base_y = base_y;

        int smax = desk ? 88 : (w > 320 ? 52 : 40);
        int sw = (int)floorf((float)smax * clamp01(u_in) * (1.0f - flatten) + 0.5f);
        if (sw > 0) {
            f->stripe_w = sw;
            f->stripe_h = desk ? 4 : 2;
            f->stripe_x = (w - sw) / 2;
            f->stripe_y = base_y + (desk ? 12 : 6);
        }
    }
}

// ---- integer scanline raster pass (invoked per band by moy_scr_draw) -----------

// A shape is raster per band, and a band is 16 rows of a shape hundreds of
// rows tall: libmoy's moy_circ and moy_tri walk every row of the shape and
// clip, so each band paid for the whole shape. These walk only the band's
// rows, starting each edge where moy_tri's stepping would stand on the
// band's first row, to the same pixels.

// The inclusive span xa..xb of `v` on row `y` of the band, clipped to its
// drawn columns.
static inline void band_span(moy_scr_t *s, int y, int xa, int xb, uint16_t v) {
    if (xa < s->dx0) xa = s->dx0;
    if (xb >= s->dx1) xb = s->dx1 - 1;
    if (xb >= xa) {
        moy_fill(s->px + (size_t)(y - s->y0) * (size_t)s->stride + xa, v, (size_t)(xb - xa + 1));
    }
}

// floor(a / d) for d > 0.
static inline int floor_div(int a, int d) {
    return a >= 0 ? a / d : -((-a + d - 1) / d);
}

// An edge of `inc` over `d` rows stood at row `k`: x off its start is
// floor(k * inc / d), as moy_edge_step reaches it one row at a time.
typedef struct { int q, rem, iq, ir, d; } band_edge_t;

static inline void band_edge_at(band_edge_t *e, int d, int inc, int k) {
    e->d = d;
    e->iq = floor_div(inc, d);
    e->ir = inc - e->iq * d;
    e->q = floor_div(k * inc, d);
    e->rem = k * inc - e->q * d;
}

static inline void band_edge_step(band_edge_t *e) {
    e->q += e->iq;
    e->rem += e->ir;
    if (e->rem >= e->d) {
        e->rem -= e->d;
        e->q++;
    }
}

// moy_circ's disc, the band's rows of it.
static void circ_band(moy_scr_t *s, int cx, int cy, int r, uint16_t v) {
    int ya = cy - r > s->y0 ? cy - r : s->y0;
    int yb = cy + r < s->y1 - 1 ? cy + r : s->y1 - 1;
    if (r < 0 || ya > yb) {
        return;
    }
    int span = (int)sqrtf((float)(r * r - (ya - cy) * (ya - cy)));
    for (int y = ya; y <= yb; y++) {
        int t = r * r - (y - cy) * (y - cy);
        while ((span + 1) * (span + 1) <= t) span++;
        while (span > 0 && span * span > t) span--;
        band_span(s, y, cx - span, cx + span, v);
    }
}

// moy_tri's triangle, the band's rows of it.
static void tri_band(moy_scr_t *s, int x1, int y1, int x2, int y2, int x3, int y3, uint16_t v) {
    int t;
    if (y1 > y2) { t = x1; x1 = x2; x2 = t; t = y1; y1 = y2; y2 = t; }
    if (y1 > y3) { t = x1; x1 = x3; x3 = t; t = y1; y1 = y3; y3 = t; }
    if (y2 > y3) { t = x2; x2 = x3; x3 = t; t = y2; y2 = y3; y3 = t; }
    int ya = y1 > s->y0 ? y1 : s->y0;
    int yb = y3 < s->y1 - 1 ? y3 : s->y1 - 1;
    if (ya > yb) {
        return;
    }
    if (y3 == y1) {
        int lo = x1 < x2 ? x1 : x2, hi = x1 > x2 ? x1 : x2;
        band_span(s, y1, x3 < lo ? x3 : lo, x3 > hi ? x3 : hi, v);
        return;
    }
    int dy_top = y2 - y1, dy_bot = y3 - y2;
    band_edge_t ea, etop = {0}, ebot = {0};
    band_edge_at(&ea, y3 - y1, x3 - x1, ya - y1);
    if (dy_top) band_edge_at(&etop, dy_top, x2 - x1, ya < y2 ? ya - y1 : dy_top);
    if (dy_bot) band_edge_at(&ebot, dy_bot, x3 - x2, ya > y2 ? ya - y2 : 0);
    for (int y = ya; y <= yb; y++) {
        int xa = x1 + ea.q, xb;
        if (y < y2)      xb = x1 + etop.q;
        else if (dy_bot) xb = x2 + ebot.q;
        else             xb = x3;
        if (xa > xb) { t = xa; xa = xb; xb = t; }
        band_span(s, y, xa, xb, v);
        band_edge_step(&ea);
        if (y < y2) { if (dy_top) band_edge_step(&etop); }
        else if (dy_bot) band_edge_step(&ebot);
    }
}

typedef struct {
    const anim_frame_t *f;
    moy_boot_anim_keep_t *keep;     // NULL: every column drawn
} anim_pass_t;

static inline void span_or(int *lo, int *hi, int a, int b) {
    if (a < *lo) *lo = a;
    if (b > *hi) *hi = b;
}

// Whether the wordmark meets the band's rows: the outline face's box with
// room for its descender and its stroke.
static bool word_in_band(const moy_scr_t *s, const anim_frame_t *f) {
    int fw = f->word_fw;
    return f->word_base_y + fw / 2 + 4 >= s->y0 && f->word_base_y - fw - 4 < s->y1;
}

// The columns of the band's rows the frame's moving parts cover (lo > hi:
// none): the triangles' boxes, the wordmark's and the stripe's.
static void band_moved(const moy_scr_t *s, const anim_frame_t *f, int *lo, int *hi) {
    *lo = s->w;
    *hi = -1;
    for (int i = 0; i < f->ntris; i++) {
        const anim_tri_t *tr = &f->tris[i];
        if (tr->y2 < s->y0 || tr->y0 >= s->y1) {
            continue;
        }
        int x0 = tr->x0, x1 = tr->x1, x2 = tr->x2;
        span_or(lo, hi, x0 < x1 ? (x0 < x2 ? x0 : x2) : (x1 < x2 ? x1 : x2),
                x0 > x1 ? (x0 > x2 ? x0 : x2) : (x1 > x2 ? x1 : x2));
    }
    if (f->show_word) {
        if (word_in_band(s, f)) {
            span_or(lo, hi, f->word_x - 4, f->word_x + f->word_w + 4);
        }
        if (f->stripe_w > 0 && f->stripe_y + f->stripe_h > s->y0 && f->stripe_y < s->y1) {
            span_or(lo, hi, f->stripe_x, f->stripe_x + f->stripe_w - 1);
        }
    }
}

// The columns to draw of the band: what moves in it now and what moved in
// it when the target last got a frame, and a backdrop circle whose colour
// has changed since; the whole band where the target holds nothing of ours.
// On the 8-pixel grid, which a panel's window may need (moy_kernel_int.h).
static void band_damage(moy_scr_t *s, const anim_frame_t *f, moy_boot_anim_keep_t *keep) {
    int lo, hi;
    band_moved(s, f, &lo, &hi);
    int b = s->band_rows > 0 ? s->y0 / s->band_rows : 0;
    if (b >= MOY_BOOT_ANIM_KEEP_BANDS) {
        keep->held = false;
    }
    if (!keep->held) {
        if (b < MOY_BOOT_ANIM_KEEP_BANDS) {
            keep->lo[b] = (int16_t)lo;
            keep->hi[b] = (int16_t)hi;
        }
        return;
    }
    int d0 = lo, d1 = hi;
    span_or(&d0, &d1, keep->lo[b], keep->hi[b]);
    keep->lo[b] = (int16_t)lo;
    keep->hi[b] = (int16_t)hi;
    uint16_t c1 = f->draw_circles ? f->c1_col : f->bg;
    uint16_t c2 = f->draw_circles ? f->c2_col : f->bg;
    if (c1 != keep->c1 && f->c1_y + f->c1_r >= s->y0 && f->c1_y - f->c1_r < s->y1) {
        span_or(&d0, &d1, f->c1_x - f->c1_r, f->c1_x + f->c1_r);
    }
    if (c2 != keep->c2 && f->c2_y + f->c2_r >= s->y0 && f->c2_y - f->c2_r < s->y1) {
        span_or(&d0, &d1, f->c2_x - f->c2_r, f->c2_x + f->c2_r);
    }
    if (d0 < 0) d0 = 0;
    if (d1 >= s->w) d1 = s->w - 1;
    if (d1 < d0) {
        s->dx0 = s->dx1 = 0;
        return;
    }
    s->dx0 = d0 & ~7;
    s->dx1 = (d1 + 8) & ~7;
    if (s->dx1 > s->w) s->dx1 = s->w;
}

static void anim_paint(moy_scr_t *s, const void *ctx) {
    const anim_pass_t *pass = (const anim_pass_t *)ctx;
    const anim_frame_t *f = pass->f;
    int rows = s->y1 - s->y0;
    if (rows <= 0 || s->w <= 0) {
        return;
    }
    if (pass->keep != NULL) {
        band_damage(s, f, pass->keep);
        if (s->dx1 <= s->dx0) {
            return;
        }
    }

    // 1. Ground fill.
    uint16_t bg = wire565(f->bg, s->swap);
    for (int y = s->y0; y < s->y1; y++) {
        band_span(s, y, 0, s->w - 1, bg);
    }

    // 2. Flat pastel backdrop circles, moy_circ's discs.
    if (f->draw_circles) {
        if (f->c1_col != f->bg && f->c1_y + f->c1_r >= s->y0 && f->c1_y - f->c1_r < s->y1) {
            circ_band(s, f->c1_x, f->c1_y, f->c1_r, wire565(f->c1_col, s->swap));
        }
        if (f->c2_col != f->bg && f->c2_y + f->c2_r >= s->y0 && f->c2_y - f->c2_r < s->y1) {
            circ_band(s, f->c2_x, f->c2_y, f->c2_r, wire565(f->c2_col, s->swap));
        }
    }

    // 3. Flat-shaded 3D triangles, moy_tri's.
    for (int i = 0; i < f->ntris; i++) {
        const anim_tri_t *tr = &f->tris[i];
        if (tr->y2 < s->y0 || tr->y0 >= s->y1) {
            continue;
        }
        tri_band(s, tr->x0, tr->y0, tr->x1, tr->y1, tr->x2, tr->y2, tr->wire_col);
    }

    // 4. Crisp outline wordmark + accent stripe; the word's outlines are
    // built only for a band they meet.
    if (f->show_word) {
        static const char word[] = "moybyte";
        if (word_in_band(s, f)) {
            moy_scr_text(s, MOY_SCR_BOLD, f->word_fw, f->word_x, f->word_base_y,
                         word, sizeof(word) - 1, f->ink);
        }
        if (f->stripe_w > 0) {
            moy_scr_fill(s, f->stripe_x, f->stripe_y, f->stripe_w, f->stripe_h, f->accent);
        }
    }
}

// ---- public entry --------------------------------------------------------------

int moy_boot_anim_frame(uint16_t *fb, const moy_rgeom_t *g, const uint16_t *pal, uint32_t t_ms) {
    return moy_boot_anim_frame_kept(fb, g, pal, t_ms, NULL);
}

int moy_boot_anim_frame_kept(uint16_t *fb, const moy_rgeom_t *g, const uint16_t *pal, uint32_t t_ms,
                             moy_boot_anim_keep_t *keep) {
    if (g == NULL || (fb == NULL && g->band_out == NULL) || g->w <= 0 || g->h <= 0 || g->fb_w <= 0 || g->fb_h <= 0) {
        return 1;
    }
    int exp_fw = (g->rot == 90 || g->rot == 270) ? g->h : g->w;
    int exp_fh = (g->rot == 90 || g->rot == 270) ? g->w : g->h;
    if (exp_fw > g->fb_w || exp_fh > g->fb_h) {
        return 1;
    }

    moy_scr_t s;
    memset(&s, 0, sizeof(s));
    s.fb = fb;
    s.fb_w = g->fb_w;
    s.w = g->w;
    s.h = g->h;
    s.rot = g->rot;
    s.swap = g->swap;
    s.band = g->band;               // a turned screen's, or a fast one over a slow framebuffer
    s.band_rows = g->band_rows;
    s.out = g->band_out;
    s.out_ctx = g->band_ctx;
    s.scratch = g->scratch;
    s.scratch_n = g->scratch_n;

    // Exact handover lockup: pixel-identical to moy_boot_logo_render.
    if (t_ms >= HANDOVER_MS) {
        if (keep != NULL) {
            keep->held = false;
        }
        return moy_splash(&s, pal, -1, NULL, 0);
    }

    const uint16_t *p = pal != NULL ? pal : moy_splash_day;
    anim_frame_t frame;
    build_frame(&frame, g->w, g->h, g->swap, p, t_ms);
    anim_pass_t pass = {&frame, keep};
    int fails = moy_scr_draw(&s, anim_paint, &pass);
    if (keep != NULL) {
        keep->held = fails == 0;
        keep->c1 = frame.draw_circles ? frame.c1_col : frame.bg;
        keep->c2 = frame.draw_circles ? frame.c2_col : frame.bg;
    }
    return fails;
}

#endif // MOY_KERNEL_SCR
