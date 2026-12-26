// moy_ring: the touch pad's stick on top of a game (runtime/shell/touch_pad.py,
// ON TOP), as every compositor draws it: the ring and the knob in it, each an
// outline of `w` pixels of `light` between two single ones of `dark`, so it
// shows over any picture. moy_tpad.c says where it is (moy_tpad_ring); the DSI
// and rotated compositors stamp it into the buffer they show (moy_cursor.h),
// the banded fold draws its rows into each band (moy_fold.h), and a canvas
// that is the glass takes it whole (moy_tpad_over).

#ifndef MOY_RING_H
#define MOY_RING_H

#include <math.h>
#include <stdbool.h>
#include <stdint.h>

typedef struct {
    int16_t x, y;               // the ring's centre, glass pixels
    int16_t kx, ky;             // the knob's, from it
    int16_t r, k, w;            // the two radii, and the light line's width
    uint16_t light, dark;       // in the picture's own byte order
} moy_ring_t;

// The two circles, in the order they are drawn: the knob over the ring.
enum { MOY_RING_RING, MOY_RING_KNOB, MOY_RING_PARTS };

// A row's spans, at most: three outlines, a left and a right one each.
#define MOY_RING_RUNS 6
typedef struct {
    int16_t x0, x1;             // x0 <= x < x1
    uint16_t c;
} moy_ring_run_t;

// A circle's half width `dy` rows off its middle, plus one: 0 past it.
static inline int moy_ring_half(int r, int dy) {
    int n = r * r + r - dy * dy;
    return r < 0 || n < 0 ? 0 : (int)sqrtf((float)n) + 1;
}

// Circle `part`'s spans on glass row `y`, their count: none overlaps another.
static inline int moy_ring_row(const moy_ring_t *g, int part, int y, moy_ring_run_t *o) {
    int r = part == MOY_RING_KNOB ? g->k : g->r;
    int cx = g->x + (part == MOY_RING_KNOB ? g->kx : 0);
    int dy = y - g->y - (part == MOY_RING_KNOB ? g->ky : 0);
    if (dy < -r || dy > r) {
        return 0;
    }
    const int in[3] = {r - 1, r - 1 - g->w, r - 2 - g->w};
    int n = 0, out = moy_ring_half(r, dy);
    for (int i = 0; i < 3; i++) {
        int inner = moy_ring_half(in[i], dy);
        uint16_t c = i == 1 ? g->light : g->dark;
        if (inner == 0) {
            if (out > 0) {
                o[n++] = (moy_ring_run_t){(int16_t)(cx - out + 1), (int16_t)(cx + out), c};
            }
        } else if (inner < out) {
            o[n++] = (moy_ring_run_t){(int16_t)(cx - out + 1), (int16_t)(cx - inner + 1), c};
            o[n++] = (moy_ring_run_t){(int16_t)(cx + inner), (int16_t)(cx + out), c};
        }
        out = inner;
    }
    return n;
}

// The rect it covers: x, y, w, h.
static inline void moy_ring_box(const moy_ring_t *g, int *b) {
    int x0 = g->x - g->r, y0 = g->y - g->r, x1 = g->x + g->r, y1 = g->y + g->r;
    int kx = g->x + g->kx, ky = g->y + g->ky;
    x0 = kx - g->k < x0 ? kx - g->k : x0;
    y0 = ky - g->k < y0 ? ky - g->k : y0;
    x1 = kx + g->k > x1 ? kx + g->k : x1;
    y1 = ky + g->k > y1 ? ky + g->k : y1;
    b[0] = x0;
    b[1] = y0;
    b[2] = x1 - x0 + 1;
    b[3] = y1 - y0 + 1;
}

#endif // MOY_RING_H
