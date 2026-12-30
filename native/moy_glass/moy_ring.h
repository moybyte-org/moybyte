// moy_ring: the touch pad's outlines on top of a game (runtime/shell/touch_pad.py,
// ON TOP), as every compositor draws them: the stick's ring and the knob in
// it, where the game fills the glass A, B and pause, and where it leaves the
// four of A, B, X and Y no room beside it those. Each line is `w`
// pixels of `light` between two single ones of `dark`, so it shows over any
// picture; a held button's is twice as wide, inward, and all of it `hot`.
// moy_tpad.c says where they are (moy_tpad_ring); the DSI and rotated
// compositors stamp them into the buffer they show (moy_cursor.h), the banded
// flush draws their rows into each band (moy_fold.h), and a canvas that is the
// glass takes them whole (moy_tpad_over).

#ifndef MOY_RING_H
#define MOY_RING_H

#include <math.h>
#include <stdbool.h>
#include <stdint.h>

// The parts, in the order they are drawn.
enum { MOY_RING_RING, MOY_RING_KNOB, MOY_RING_A, MOY_RING_B, MOY_RING_PAUSE, MOY_RING_X, MOY_RING_Y,
       MOY_RING_PARTS };

typedef struct {
    uint8_t parts;              // which stand, a bit each
    uint8_t lit;                // which a finger holds: in `hot` for `light`
    int16_t x, y;               // the ring's centre, glass pixels
    int16_t kx, ky;             // the knob's, from it
    int16_t r, k, w;            // the two radii, and the light line's width
    int16_t ax, ay, bx, by, br; // A's and B's centres and radius
    int16_t xx, xy, yx, yy;     // X's and Y's
    uint16_t names;             // what A, B, X and Y print, a nibble each from the low one: 0 its own
                                // letter, else a place in MOY_RING_GLYPH and one
    int16_t px, py, pw, ph;     // pause's two bars: the box they stand in
    int16_t game[4];            // the game under them: x, y, w, h
    uint16_t light, dark, hot;  // in the picture's own byte order
} moy_ring_t;

// A row's spans, at most: a circle's three outlines, a left and a right one
// each, and a letter's.
#define MOY_RING_RUNS 14
typedef struct {
    int16_t x0, x1;             // x0 <= x < x1
    uint16_t c;
} moy_ring_run_t;

// A circle's half width `dy` rows off its middle, plus one: 0 past it.
static inline int moy_ring_half(int r, int dy) {
    int n = r * r + r - dy * dy;
    return r < 0 || n < 0 ? 0 : (int)sqrtf((float)n) + 1;
}

// ...of a circle inside one of half width `h` there: some steps in, and no
// root, which an S3 has no instruction for.
static inline int moy_ring_in(int r, int dy, int h) {
    int n = r * r + r - dy * dy;
    if (r < 0 || n < 0) {
        return 0;
    }
    while (h > 1 && (h - 1) * (h - 1) > n) {
        h--;
    }
    return h;
}

// A circle's spans `dy` rows off its middle.
static inline int moy_ring_circle(int cx, int r, int dy, int w, uint16_t light, uint16_t dark,
                                  moy_ring_run_t *o) {
    const int in[3] = {r - 1, r - 1 - w, r - 2 - w};
    int n = 0, out = moy_ring_half(r, dy);
    for (int i = 0; i < 3; i++) {
        int inner = moy_ring_in(in[i], dy, out);
        uint16_t c = i == 1 ? light : dark;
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

// What a button prints (touch_pad.py's NAMES): A B X Y C Z 1 2, then a circle, a cross, a
// triangle and a square (moy_ring_shape). A letter is 7 by 9 cells, a row a byte, the left
// cell the high bit of seven.
#define MOY_RING_LW 7
#define MOY_RING_LH 9
#define MOY_RING_GLYPHS 12
#define MOY_RING_SHAPE 8                // from here on a shape
static const uint8_t MOY_RING_GLYPH[MOY_RING_SHAPE][MOY_RING_LH] = {
    {0x1C, 0x3E, 0x63, 0x63, 0x7F, 0x7F, 0x63, 0x63, 0x63},
    {0x7E, 0x63, 0x63, 0x63, 0x7E, 0x63, 0x63, 0x63, 0x7E},
    {0x63, 0x63, 0x36, 0x36, 0x1C, 0x36, 0x36, 0x63, 0x63},
    {0x63, 0x63, 0x36, 0x36, 0x1C, 0x1C, 0x1C, 0x1C, 0x1C},
    {0x3E, 0x7F, 0x63, 0x60, 0x60, 0x60, 0x63, 0x7F, 0x3E},
    {0x7F, 0x7F, 0x06, 0x0C, 0x18, 0x30, 0x60, 0x7F, 0x7F},
    {0x0C, 0x1C, 0x3C, 0x0C, 0x0C, 0x0C, 0x0C, 0x3F, 0x3F},
    {0x3E, 0x7F, 0x63, 0x03, 0x0E, 0x38, 0x60, 0x7F, 0x7F},
};

// A button's part among A, B, X and Y, and its centre; -1 for another part.
static inline int moy_ring_button(const moy_ring_t *g, int part, int *x, int *y) {
    switch (part) {
    case MOY_RING_A: *x = g->ax, *y = g->ay; return 0;
    case MOY_RING_B: *x = g->bx, *y = g->by; return 1;
    case MOY_RING_X: *x = g->xx, *y = g->xy; return 2;
    case MOY_RING_Y: *x = g->yx, *y = g->yy; return 3;
    default: return -1;
    }
}

// A letter's cell, in pixels, in a circle of radius `r`.
static inline int moy_ring_cell(int r) {
    int s = r / 13;
    return s < 1 ? 1 : s > 6 ? 6 : s;
}

// A span from `a` to `b`, `b` in it, where it has a pixel.
static inline int moy_ring_span(moy_ring_run_t *o, int a, int b, uint16_t c) {
    if (b < a) {
        return 0;
    }
    *o = (moy_ring_run_t){(int16_t)a, (int16_t)(b + 1), c};
    return 1;
}

// A shape's spans on the row `dy` from the centre of its button of radius `r`: half as wide
// as the button, its line drawn on the glass's own pixels, a dark pixel along its outside
// alone. A row is told by three half widths, 0 for none: the dark edge's, the line's and
// the opening's in it.
static inline int moy_ring_shape(int k, int cx, int r, int w, int dy, uint16_t light,
                                 uint16_t dark, moy_ring_run_t *o) {
    const int room = (r - 4 - w) * 4 / 5;       // a triangle's corners clear of the ring
    const int h = room < r / 2 ? room : r / 2, t = r / 11 < 2 ? 2 : r / 11;
    int edge = 0, out = 0, in = 0, n = 0;
    if (k == 1) {                       // the cross: two arms a row, one where they meet
        const int a = h * 7 / 8, y = dy < 0 ? -dy : dy, q = t * 7 / 10 < 1 ? 1 : t * 7 / 10;
        if (y > a + 1) {
            return 0;
        }
        int x0 = y - q, x1 = y + q;     // the right arm; the left one is its mirror
        if (y == a + 1) {
            n += moy_ring_span(o + n, cx - x1, cx - x0, dark);
            return n + moy_ring_span(o + n, cx + x0, cx + x1, dark);
        }
        n += moy_ring_span(o + n, cx - x1 - 1, cx - x1 - 1, dark);
        if (x0 <= 0) {
            n += moy_ring_span(o + n, cx - x1, cx + x1, light);
        } else {
            n += moy_ring_span(o + n, cx - x1, cx - x0, light);
            if (x0 == 1) {
                n += moy_ring_span(o + n, cx, cx, dark);
            } else {
                n += moy_ring_span(o + n, cx - x0 + 1, cx - x0 + 1, dark);
                n += moy_ring_span(o + n, cx + x0 - 1, cx + x0 - 1, dark);
            }
            n += moy_ring_span(o + n, cx + x0, cx + x1, light);
        }
        return n + moy_ring_span(o + n, cx + x1 + 1, cx + x1 + 1, dark);
    }
    if (k == 0) {                       // the circle
        edge = moy_ring_half(h + 1, dy);
        out = moy_ring_half(h, dy);
        in = moy_ring_half(h - t, dy);
    } else if (k == 2) {                // the triangle, its sides 60 degrees steep
        const int top = -h, foot = top + h * 7 / 4;
        edge = dy >= top - 1 && dy <= foot + 1 ? (dy - top) * 4 / 7 + 2 : 0;
        out = dy >= top && dy <= foot ? (dy - top) * 4 / 7 + 1 : 0;
        in = dy <= foot - t && dy > top + 2 * t ? (dy - top - 2 * t) * 4 / 7 + 1 : 0;
    } else {                            // the square
        const int a = h * 7 / 8, y = dy < 0 ? -dy : dy;
        edge = y <= a + 1 ? a + 2 : 0;
        out = y <= a ? a + 1 : 0;
        in = y <= a - t ? a - t + 1 : 0;
    }
    // a half width of 1 is the middle pixel
    if (edge <= 0) {
        return 0;
    }
    if (out <= 0) {
        return moy_ring_span(o, cx - edge + 1, cx + edge - 1, dark);
    }
    n += moy_ring_span(o + n, cx - edge + 1, cx - out, dark);
    if (in <= 0) {
        n += moy_ring_span(o + n, cx - out + 1, cx + out - 1, light);
    } else {
        n += moy_ring_span(o + n, cx - out + 1, cx - in, light);
        n += moy_ring_span(o + n, cx + in, cx + out - 1, light);
    }
    return n + moy_ring_span(o + n, cx + out, cx + edge - 1, dark);
}

// Letter row `y` at `s` pixels a cell, a bit a pixel, the left one the highest of 7 * s.
static inline uint64_t moy_ring_cells(const uint8_t *l, int y, int s) {
    if (y < 0 || y >= MOY_RING_LH * s) {
        return 0;
    }
    uint64_t v = 0;
    for (int i = 0; i < MOY_RING_LW; i++) {
        v <<= s;
        if (l[y / s] >> (MOY_RING_LW - 1 - i) & 1) {
            v |= (1u << s) - 1u;
        }
    }
    return v;
}

// A letter's spans on row `y` from its top, `x` its left: light, a dark pixel around it.
static inline int moy_ring_letter(const uint8_t *l, int s, int x, int y, uint16_t light,
                                  uint16_t dark, moy_ring_run_t *o) {
    uint64_t in = moy_ring_cells(l, y, s) << 1, all = 0;    // a pixel's margin a side
    for (int d = -1; d <= 1; d++) {
        uint64_t v = moy_ring_cells(l, y + d, s) << 1;
        all |= v | v << 1 | v >> 1;
    }
    int n = 0, at = x - 1;
    for (int b = MOY_RING_LW * s + 1; b >= 0; b--, at++) {
        if (!(all >> b & 1)) {
            continue;
        }
        uint16_t c = in >> b & 1 ? light : dark;
        if (n > 0 && o[n - 1].x1 == at && o[n - 1].c == c) {
            o[n - 1].x1++;
        } else {
            o[n++] = (moy_ring_run_t){(int16_t)at, (int16_t)(at + 1), c};
        }
    }
    return n;
}

// Part `part`'s spans on glass row `y`, their count: none overlaps another.
static inline int moy_ring_row(const moy_ring_t *g, int part, int y, moy_ring_run_t *o) {
    if (!(g->parts >> part & 1)) {
        return 0;
    }
    const uint16_t light = g->lit >> part & 1 ? g->hot : g->light;
    if (part == MOY_RING_PAUSE) {
        int bar = g->pw / 3, dy = y - g->py, n = 0;
        if (dy < 0 || dy >= g->ph) {
            return 0;
        }
        for (int x = g->px; x <= g->px + g->pw - bar; x += g->pw - bar) {
            if (dy == 0 || dy == g->ph - 1) {
                o[n++] = (moy_ring_run_t){(int16_t)x, (int16_t)(x + bar), g->dark};
                continue;
            }
            o[n++] = (moy_ring_run_t){(int16_t)x, (int16_t)(x + 1), g->dark};
            o[n++] = (moy_ring_run_t){(int16_t)(x + 1), (int16_t)(x + bar - 1), light};
            o[n++] = (moy_ring_run_t){(int16_t)(x + bar - 1), (int16_t)(x + bar), g->dark};
        }
        return n;
    }
    int cx, cy, i = moy_ring_button(g, part, &cx, &cy);
    if (i >= 0) {
        int dy = y - cy, name = g->names >> (4 * i) & 15;
        int k = name > 0 && name <= MOY_RING_GLYPHS ? name - 1 : i;
        if (dy < -g->br || dy > g->br) {
            return 0;
        }
        int n = moy_ring_circle(cx, g->br, dy, g->w << (g->lit >> part & 1), light, g->dark, o);
        if (k >= MOY_RING_SHAPE) {
            return n + moy_ring_shape(k - MOY_RING_SHAPE, cx, g->br, g->w, dy, light, g->dark,
                                      o + n);
        }
        int s = moy_ring_cell(g->br);
        return n + moy_ring_letter(MOY_RING_GLYPH[k], s, cx - MOY_RING_LW * s / 2, dy + MOY_RING_LH * s / 2,
                                   light, g->dark, o + n);
    }
    const bool knob = part == MOY_RING_KNOB;
    int r = knob ? g->k : g->r, dy = y - g->y - (knob ? g->ky : 0);
    if (dy < -r || dy > r) {
        return 0;
    }
    return moy_ring_circle(g->x + (knob ? g->kx : 0), r, dy, g->w, light, g->dark, o);
}

// The rect part `part` covers: x, y, w, h; w 0 where it does not stand.
static inline void moy_ring_part(const moy_ring_t *g, int part, int *b) {
    int x = g->x, y = g->y, r = g->r;
    b[0] = b[1] = b[2] = b[3] = 0;
    if (!(g->parts >> part & 1)) {
        return;
    }
    if (part == MOY_RING_PAUSE) {
        b[0] = g->px;
        b[1] = g->py;
        b[2] = g->pw;
        b[3] = g->ph;
        return;
    }
    if (part == MOY_RING_KNOB) {
        x += g->kx;
        y += g->ky;
        r = g->k;
    } else if (moy_ring_button(g, part, &x, &y) >= 0) {
        r = g->br;
    }
    b[0] = x - r;
    b[1] = y - r;
    b[2] = b[3] = 2 * r + 1;
}

// The rect they all cover: x, y, w, h.
static inline void moy_ring_box(const moy_ring_t *g, int *b) {
    int x1 = 0, y1 = 0;
    b[0] = b[1] = b[2] = b[3] = 0;
    for (int part = 0; part < MOY_RING_PARTS; part++) {
        int q[4];
        moy_ring_part(g, part, q);
        if (q[2] <= 0) {
            continue;
        }
        bool first = x1 == 0 && y1 == 0;
        x1 = first || q[0] + q[2] > x1 ? q[0] + q[2] : x1;
        y1 = first || q[1] + q[3] > y1 ? q[1] + q[3] : y1;
        b[0] = first || q[0] < b[0] ? q[0] : b[0];
        b[1] = first || q[1] < b[1] ? q[1] : b[1];
    }
    b[2] = x1 - b[0];
    b[3] = y1 - b[1];
}

#endif // MOY_RING_H
