/* Filled paths and the outline faces: moy_path.h says what is here. Integer
 * throughout. The -O3 pragma comes before the includes for
 * moy_gfx_kernels.c's reason. */

#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC optimize("O3")
#endif

#include "moy_platform.h"

#include "moy_codec.h"
#include "moy_path.h"
#include "moy_gfx_base.h"
#include "moy_text.h"

#include <stdlib.h>
#include <string.h>

#include "moy_path_faces.h"

// The scratch (a row's coverage and a glyph's edges) is PSRAM where the
// board has it, as moy_shape's caches are: kept, grown on need, in the region
// (moy_kmem.h), since its first use and each growth come while a VM runs.
#include "moy_kmem.h"
#include "moy_mem.h"

#define PATH_ALLOC(n) moy_kalloc((n), MOY_LIFE_BOARD, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK)
#define PATH_FREE(p) moy_kfree(p)

#define ONE 64                  // 26.6: a pixel
#define FULL (2 * ONE * ONE)    // a covered pixel's area, doubled (the half is kept whole)
#define CURVE_STEPS 16          // the most lines a quadratic curve flattens into

// -- the scratch ------------------------------------------------------------------

typedef struct {
    int32_t x0, y0, x1, y1;     // an edge, 26.6, y0 < y1
    int32_t dir;                // +1 down the path, -1 up it
} edge_t;

// Each task's own: the kernel's boot animation draws its wordmark on core 0
// through a lent scratch while the booting VM draws text on core 1 through
// its grown one.
static _Thread_local edge_t *s_edges;
static _Thread_local int s_edge_cap;
static _Thread_local int32_t *s_acc;
static _Thread_local int s_acc_cap;

static _Thread_local int s_lent; // the scratch is a lent block: it never grows
static _Thread_local edge_t *s_own_edges;
static _Thread_local int s_own_edge_cap;
static _Thread_local int32_t *s_own_acc;
static _Thread_local int s_own_acc_cap;

static int edges_room(int n) {
    if (n <= s_edge_cap) {
        return 1;
    }
    if (s_lent) {
        return 0;
    }
    int cap = n < 256 ? 256 : n + n / 2;
    edge_t *e = PATH_ALLOC((size_t)cap * sizeof(edge_t));
    if (e == NULL) {
        return 0;
    }
    if (s_edges != NULL) {
        memcpy(e, s_edges, (size_t)s_edge_cap * sizeof(edge_t));
        PATH_FREE(s_edges);
    }
    s_edges = e;
    s_edge_cap = cap;
    return 1;
}

static int acc_room(int n) {
    if (n <= s_acc_cap) {
        return 1;
    }
    if (s_lent) {
        return 0;
    }
    int cap = n < 512 ? 512 : n;
    int32_t *a = PATH_ALLOC((size_t)cap * sizeof(int32_t));
    if (a == NULL) {
        return 0;
    }
    if (s_acc != NULL) {
        PATH_FREE(s_acc);
    }
    s_acc = a;
    s_acc_cap = cap;
    return 1;
}

void moy_path_lend(void *mem, size_t n) {
    if (mem != NULL && !s_lent) {
        s_own_edges = s_edges;
        s_own_edge_cap = s_edge_cap;
        s_own_acc = s_acc;
        s_own_acc_cap = s_acc_cap;
    }
    if (mem == NULL) {
        if (s_lent) {
            s_edges = s_own_edges;
            s_edge_cap = s_own_edge_cap;
            s_acc = s_own_acc;
            s_acc_cap = s_own_acc_cap;
            s_lent = 0;
        }
        return;
    }
    // a quarter for a row's coverage, the rest the edges
    uintptr_t at = ((uintptr_t)mem + 7u) & ~(uintptr_t)7u;
    size_t room = n > (size_t)(at - (uintptr_t)mem) ? n - (size_t)(at - (uintptr_t)mem) : 0;
    size_t acc_n = room / 4 / sizeof(int32_t);
    s_acc = (int32_t *)at;
    s_acc_cap = (int)acc_n;
    s_edges = (edge_t *)(at + acc_n * sizeof(int32_t));
    s_edge_cap = (int)((room - acc_n * sizeof(int32_t)) / sizeof(edge_t));
    s_lent = 1;
}

// One edge from (x0, y0) to (x1, y1); a level one adds nothing. 0 when the
// scratch could not grow.
static int edge_add(int *n, int32_t x0, int32_t y0, int32_t x1, int32_t y1) {
    if (y0 == y1) {
        return 1;
    }
    if (!edges_room(*n + 1)) {
        return 0;
    }
    edge_t *e = &s_edges[(*n)++];
    if (y0 < y1) {
        e->x0 = x0; e->y0 = y0; e->x1 = x1; e->y1 = y1; e->dir = 1;
    } else {
        e->x0 = x1; e->y0 = y1; e->x1 = x0; e->y1 = y0; e->dir = -1;
    }
    return 1;
}

// -- coverage ---------------------------------------------------------------------
//
// An edge crossing a row covers, to its right, the part of each pixel the
// edge leaves there. With the edge's x uniform over [xa, xb] down the row,
// the area a column X (26.6) has to its left of the edge is dy * phi(X),
// phi the expected positive part of X - x: 0 left of xa, (X - xa)^2 / 2L
// across it, X - (xa + xb) / 2 right of it. A pixel's share is the
// difference at its two sides, and the accumulator holds each pixel's share
// less its left neighbour's, so the sum across the row is the coverage.
// phi is kept doubled: no half is ever rounded.

static inline int64_t phi2(int64_t X, int64_t xa, int64_t xb) {
    if (X <= xa) {
        return 0;
    }
    if (X >= xb) {
        return 2 * X - xa - xb;
    }
    // d < xb - xa: under 2^16 the square fits 32 bits, and the 32-bit
    // divide is the 64-bit one's answer without libgcc's call.
    int64_t d = X - xa, L = xb - xa;
    if (L <= 0xffff) {
        uint32_t u = (uint32_t)d;
        return (int64_t)(u * u / (uint32_t)L);
    }
    return d * d / L;
}

// y lies on the edge's rows (0 <= y - y0 <= y1 - y0): under 46341 a side,
// the product fits 32 bits and truncates as the 64-bit divide does.
static inline int64_t x_at(const edge_t *e, int64_t y) {
    int32_t dx = e->x1 - e->x0, dy = e->y1 - e->y0;
    if (dx > -46341 && dx < 46341 && dy < 46341) {
        return (int64_t)e->x0 + dx * (int32_t)(y - e->y0) / dy;
    }
    return e->x0 + (int64_t)dx * (y - e->y0) / dy;
}

// One pixel of the target in the colour (cr, cg, cb), `al` of 256.
static inline uint16_t mixed(uint16_t was, int cr, int cg, int cb, int al) {
    uint16_t p = moy_gfx_order(was);
    int pr = p >> 11, pg = (p >> 5) & 63, pb = p & 31;
    pr += ((cr - pr) * al + 128) >> 8;
    pg += ((cg - pg) * al + 128) >> 8;
    pb += ((cb - pb) * al + 128) >> 8;
    return moy_gfx_order((uint16_t)((pr << 11) | (pg << 5) | pb));
}

// The edges into the rows [by0, by1) over columns [bx0, bx1) of the target,
// blended in `col` (a wire word), or where `keep` is given their coverage
// alone, a byte a pixel (255 a covered one: `mixed` takes it to the colour),
// into its rows of bx1 - bx0. The pixels touched.
static int raster(uint16_t *dst, size_t cap, int dw, int n, int bx0, int by0, int bx1, int by1,
                  uint16_t col, uint8_t *keep) {
    int w = bx1 - bx0;
    if (w <= 0 || by1 <= by0 || n <= 0) {
        return 0;
    }
    // its own block for the target's whole width at once: the block is the board's
    if (!acc_room((s_lent ? w : dw) + 2)) {
        return -1;
    }
    int touched = 0;
    uint16_t cc = moy_gfx_order(col);    // the colour's channels, canonical
    int cr = cc >> 11, cg = (cc >> 5) & 63, cb = cc & 31;
    for (int ry = by0; ry < by1; ry++) {
        int64_t top = (int64_t)ry * ONE, bot = top + ONE;
        int any = 0;
        int lo = w, hi = 0;
        for (int i = 0; i < n; i++) {
            const edge_t *e = &s_edges[i];
            if (e->y1 <= top || e->y0 >= bot) {
                continue;
            }
            if (!any) {
                memset(s_acc, 0, (size_t)(w + 2) * sizeof(int32_t));
                any = 1;
            }
            int64_t ya = e->y0 > top ? e->y0 : top;
            int64_t yb = e->y1 < bot ? e->y1 : bot;
            int64_t d = (yb - ya) * e->dir;
            int64_t xa = x_at(e, ya), xb = x_at(e, yb);
            if (xa > xb) {
                int64_t t = xa; xa = xb; xb = t;
            }
            int64_t c0 = xa >> 6, c1 = (xb >> 6) + 1;
            int64_t prev = 0;
            for (int64_t c = c0; c <= c1; c++) {
                int64_t cov = d * (phi2((c + 1) * ONE, xa, xb) - phi2(c * ONE, xa, xb));
                int64_t at = c - bx0;
                if (at >= w) {
                    break;
                }
                if (at < 0) {
                    at = 0;
                }
                s_acc[at] += (int32_t)(cov - prev);
                if ((int)at < lo) {
                    lo = (int)at;
                }
                if ((int)at > hi) {
                    hi = (int)at;
                }
                prev = cov;
            }
        }
        if (!any) {
            continue;
        }
        int32_t sum = 0;
        size_t row = (size_t)ry * (size_t)dw;
        for (int x = lo; x < w; x++) {
            sum += s_acc[x];
            if (x > hi && sum == 0) {
                break;
            }
            int32_t a = sum < 0 ? -sum : sum;
            if (a == 0) {
                continue;
            }
            if (keep != NULL) {
                keep[(size_t)(ry - by0) * (size_t)w + (size_t)x] = a >= FULL ? 255 : (uint8_t)((a * 256) / FULL);
                continue;
            }
            size_t at = row + (size_t)(bx0 + x);
            if (at >= cap) {
                break;
            }
            touched++;
            if (a >= FULL) {
                dst[at] = col;
                continue;
            }
            dst[at] = mixed(dst[at], cr, cg, cb, (int)((a * 256) / FULL));      // 0..255
        }
    }
    return touched;
}

// The rows and columns the edges reach, inside the clip and the buffer.
static int bounds(int n, int dw, size_t cap, int cx0, int cy0, int cx1, int cy1, int *bx0,
                  int *by0, int *bx1, int *by1) {
    if (n <= 0 || dw <= 0) {
        return 0;
    }
    int32_t xmin = s_edges[0].x0, xmax = xmin, ymin = s_edges[0].y0, ymax = s_edges[0].y1;
    for (int i = 0; i < n; i++) {
        const edge_t *e = &s_edges[i];
        int32_t a = e->x0 < e->x1 ? e->x0 : e->x1, b = e->x0 < e->x1 ? e->x1 : e->x0;
        xmin = a < xmin ? a : xmin;
        xmax = b > xmax ? b : xmax;
        ymin = e->y0 < ymin ? e->y0 : ymin;
        ymax = e->y1 > ymax ? e->y1 : ymax;
    }
    int rows = (int)(cap / (size_t)dw);
    int x0 = (int)(xmin >> 6), x1 = (int)((xmax + ONE - 1) >> 6) + 1;
    int y0 = (int)(ymin >> 6), y1 = (int)((ymax + ONE - 1) >> 6);
    (void)x0;
    // the coverage starts at the clip's left: what lies left of it sums in
    x0 = cx0 > 0 ? cx0 : 0;
    if (x1 > cx1) {
        x1 = cx1;
    }
    if (x1 > dw) {
        x1 = dw;
    }
    if (y0 < cy0) {
        y0 = cy0;
    }
    if (y0 < 0) {
        y0 = 0;
    }
    if (y1 > cy1) {
        y1 = cy1;
    }
    if (y1 > rows) {
        y1 = rows;
    }
    *bx0 = x0; *bx1 = x1; *by0 = y0; *by1 = y1;
    return x1 > x0 && y1 > y0;
}

int mg_path_fill(uint16_t *dst, size_t cap, int dw, const int32_t *pts, int npts,
                 const int32_t *ends, int nends, int col, int cam_x, int cam_y,
                 int cx0, int cy0, int cx1, int cy1) {
    int n = 0;
    int start = 0;
    int32_t ox = (int32_t)cam_x * ONE, oy = (int32_t)cam_y * ONE;
    for (int c = 0; c < nends; c++) {
        int end = (int)ends[c];
        if (end < start || end > npts) {
            return -1;
        }
        for (int i = start; i < end; i++) {
            int j = i + 1 < end ? i + 1 : start;
            if (!edge_add(&n, pts[2 * i] - ox, pts[2 * i + 1] - oy, pts[2 * j] - ox,
                          pts[2 * j + 1] - oy)) {
                return -1;
            }
        }
        start = end;
    }
    int bx0, by0, bx1, by1;
    if (!bounds(n, dw, cap, cx0, cy0, cx1, cy1, &bx0, &by0, &bx1, &by1)) {
        return 0;
    }
    return raster(dst, cap, dw, n, bx0, by0, bx1, by1, (uint16_t)col, NULL);
}

// -- the faces --------------------------------------------------------------------

#pragma weak moy_path_ui

static const moy_path_face_t *face_of(int face, int size) {
    if (face < 0 || face >= MOY_PATH_FACES || size <= 0 || size > MOY_PATH_SIZE_MAX) {
        return NULL;
    }
    if (face >= MOY_PATH_FIGURES) {
        const moy_path_face_t *lent = moy_path_ui;
        lent = lent == NULL ? NULL : lent + (face - MOY_PATH_FIGURES);
        return lent == NULL || lent->glyphs == NULL ? NULL : lent;
    }
    return &PF_FACES[face];
}

static const uint16_t BYTE_MAP[] = MOY_FONT_BYTE_MAP;

// The next byte a glyph draws at: Latin-1 at its value, moy_text.h's byte map at 0x80
// up as a version 2 font has it, else `?`. *i moves
// past the codepoint. The outline text keeps a rule of its own for what the
// strict decoder refuses: a sequence whose continuation bytes are whole is
// taken whole (an overlong form draws as what it spells), and anything else
// is its lead byte alone, drawn as `?`.
static int next_byte(const uint8_t *s, size_t n, size_t *i) {
    size_t at = *i;
    int32_t cp = moy_utf8_next(s, n, i);
    if (cp >= 0 && cp < 0x80) {
        return cp < 0x20 ? '?' : cp;
    }
    if (cp < 0) {
        uint8_t b = s[at];
        size_t len = (b & 0xE0) == 0xC0 ? 2 : (b & 0xF0) == 0xE0 ? 3 : (b & 0xF8) == 0xF0 ? 4 : 1;
        if (len == 1 || at + len > n) {
            return '?';
        }
        cp = b & (0x7F >> len);
        for (size_t k = 1; k < len; k++) {
            if ((s[at + k] & 0xC0) != 0x80) {
                return '?';
            }
            cp = (cp << 6) | (s[at + k] & 0x3F);
        }
        *i = at + len;
    }
    if (cp >= 0xA0 && cp <= 0xFF) {
        return (int)cp;
    }
    for (size_t k = 0; k < sizeof(BYTE_MAP) / sizeof(BYTE_MAP[0]); k++) {
        if (BYTE_MAP[k] == cp) {
            return 0x80 + (int)k;
        }
    }
    return '?';
}

static int kern(const moy_path_face_t *f, int a, int b) {
    if (f->kern_at == NULL || a > 0x7E || b > 0x7E) {
        return 0;
    }
    int lo = f->kern_at[a - 0x20], hi = (int)f->kern_at[a - 0x20 + 1] - 1;
    while (lo <= hi) {
        int mid = (lo + hi) / 2;
        int cmp = f->kern_b[mid] - b;
        if (cmp == 0) {
            return f->kern_dx[mid];
        }
        if (cmp < 0) {
            lo = mid + 1;
        } else {
            hi = mid - 1;
        }
    }
    return 0;
}

static inline int32_t scale(int32_t v, int size, int upm) {
    return (int32_t)((int64_t)v * size / upm);
}

// a / n rounded down (n > 0): a curve's points move with the camera exactly,
// whatever their sign.
static inline int32_t fdiv(int64_t a, int64_t n) {
    return (int32_t)(a >= 0 ? a / n : -((-a + n - 1) / n));
}

// A quadratic curve from (lx, ly) by (mx, my) to (tx, ty), 26.6, as lines:
// more of them the more it bends.
static int quad(int *n, int32_t lx, int32_t ly, int32_t mx, int32_t my, int32_t tx, int32_t ty) {
    int64_t ddx = (int64_t)lx - 2 * mx + tx, ddy = (int64_t)ly - 2 * my + ty;
    int64_t dd = (ddx < 0 ? -ddx : ddx) + (ddy < 0 ? -ddy : ddy);
    int steps = 1;
    while (steps < CURVE_STEPS && (int64_t)steps * steps * 16 < dd) {
        steps++;
    }
    int32_t ax = lx, ay = ly;
    int64_t nn = (int64_t)steps * steps;
    for (int i = 1; i <= steps; i++) {
        int64_t t = i, u = steps - i;
        int32_t bx = fdiv(u * u * lx + 2 * t * u * mx + t * t * tx, nn);
        int32_t by = fdiv(u * u * ly + 2 * t * u * my + t * t * ty, nn);
        if (!edge_add(n, ax, ay, bx, by)) {
            return 0;
        }
        ax = bx;
        ay = by;
    }
    return 1;
}

// One coordinate's delta in a glyph's program (make_outline_faces._program):
// a byte's magnitude, signed by `same`, or nothing (a repeat), or an int16.
static const uint8_t *delta(const uint8_t *d, uint8_t fl, uint8_t shrt, uint8_t same,
                            int32_t *v) {
    if (fl & shrt) {
        *v += (fl & same) ? (int32_t)d[0] : -(int32_t)d[0];
        return d + 1;
    }
    if (!(fl & same)) {
        *v += (int16_t)(uint16_t)(d[0] | (d[1] << 8));
        return d + 2;
    }
    return d;
}

// A glyph's points (x * 2 + the on-curve bit, y; font units) and its
// contours' ends (one past each contour's last point), from its program.
// The number of contours.
static int glyph_load(const moy_path_face_t *f, int g, int16_t *pt, uint16_t *ends) {
    const uint8_t *p = f->data + f->glyphs[g - 0x20].at;
    int nend = *p++, npt = 0;
    for (int c = 0; c < nend; c++) {
        npt += *p++;
        ends[c] = (uint16_t)npt;
    }
    const uint8_t *fl = p, *d = p + npt;
    int32_t v = 0;
    for (int i = 0; i < npt; i++) {
        d = delta(d, fl[i], 0x02, 0x10, &v);
        pt[2 * i] = (int16_t)(v * 2 + (fl[i] & 1));
    }
    v = 0;
    for (int i = 0; i < npt; i++) {
        d = delta(d, fl[i], 0x04, 0x20, &v);
        pt[2 * i + 1] = (int16_t)v;
    }
    return nend;
}

// A glyph's contours as edges, its origin at (x, y) (26.6, y down). A
// contour starts on its first on-curve point, else midway between its first
// two off-curve ones; two off-curve points in a row imply the on-curve one
// between them (TrueType's quadratic outlines).
static int glyph_edges(const moy_path_face_t *f, int g, int size, int32_t x, int32_t y, int *n) {
    int16_t pt[2 * PF_MOST_POINTS];
    uint16_t ends[PF_MOST_CONTOURS];
    int nend = glyph_load(f, g, pt, ends);
    int upm = f->upm;
    int start = 0;
    for (int c = 0; c < nend; c++) {
        int end = ends[c];
        int cnt = end - start;
        if (cnt < 2) {
            start = end;
            continue;
        }
        int k0 = -1;
        for (int k = 0; k < cnt; k++) {
            if (pt[2 * (start + k)] & 1) {
                k0 = k;
                break;
            }
        }
        int32_t sx, sy;
        if (k0 >= 0) {
            sx = pt[2 * (start + k0)] >> 1;
            sy = pt[2 * (start + k0) + 1];
        } else {
            k0 = 0;
            sx = ((pt[2 * start] >> 1) + (pt[2 * (start + 1)] >> 1)) / 2;
            sy = (pt[2 * start + 1] + pt[2 * (start + 1) + 1]) / 2;
        }
        int32_t fx = x + scale(sx, size, upm), fy = y - scale(sy, size, upm);
        int32_t lx = fx, ly = fy;
        int has_ctl = 0;
        int32_t qx = 0, qy = 0;         // the pending off-curve point, font units
        for (int s = 1; s <= cnt; s++) {
            int k = (k0 + s) % cnt;
            int16_t raw = pt[2 * (start + k)];
            int32_t vx = raw >> 1, vy = pt[2 * (start + k) + 1];
            if (!(raw & 1)) {
                if (has_ctl) {
                    int32_t ex = (qx + vx) / 2, ey = (qy + vy) / 2;
                    int32_t tx = x + scale(ex, size, upm), ty = y - scale(ey, size, upm);
                    if (!quad(n, lx, ly, x + scale(qx, size, upm), y - scale(qy, size, upm),
                              tx, ty)) {
                        return 0;
                    }
                    lx = tx;
                    ly = ty;
                }
                qx = vx;
                qy = vy;
                has_ctl = 1;
                continue;
            }
            int32_t tx = x + scale(vx, size, upm), ty = y - scale(vy, size, upm);
            int ok = has_ctl ? quad(n, lx, ly, x + scale(qx, size, upm),
                                    y - scale(qy, size, upm), tx, ty)
                             : edge_add(n, lx, ly, tx, ty);
            if (!ok) {
                return 0;
            }
            lx = tx;
            ly = ty;
            has_ctl = 0;
        }
        if (has_ctl) {
            if (!quad(n, lx, ly, x + scale(qx, size, upm), y - scale(qy, size, upm), fx, fy)) {
                return 0;
            }
        } else if (!edge_add(n, lx, ly, fx, fy)) {
            return 0;
        }
        start = end;
    }
    return 1;
}

int mg_path_text(uint16_t *dst, size_t cap, int dw, int face, int size, int x, int y,
                 const uint8_t *s, size_t n, int col, int cam_x, int cam_y,
                 int cx0, int cy0, int cx1, int cy1) {
    const moy_path_face_t *f = face_of(face, size);
    if (f == NULL) {
        return -1;
    }
    int32_t pen = 0;
    int prev = 0;
    size_t i = 0;
    int32_t ox = (int32_t)x - cam_x * ONE, oy = (int32_t)y - cam_y * ONE;
    int32_t top = (int32_t)cy0 * ONE, bottom = (int32_t)cy1 * ONE;
    int32_t asc = scale(f->ascent, size, f->upm), desc = scale(-f->descent, size, f->upm);
    int visible = oy + desc + ONE > top && oy - asc - ONE < bottom;
    while (i < n) {
        int b = next_byte(s, n, &i);
        if (prev) {
            pen += scale(kern(f, prev, b), size, f->upm);
        }
        int32_t gx = ox + pen;
        int32_t adv = scale(f->glyphs[b - 0x20].adv, size, f->upm);
        if (visible && gx + adv + 2 * ONE > (int32_t)cx0 * ONE && gx - 2 * ONE < (int32_t)cx1 * ONE) {
            int ne = 0;
            if (!glyph_edges(f, b, size, gx, oy, &ne)) {
                return -1;
            }
            int bx0, by0, bx1, by1;
            if (bounds(ne, dw, cap, cx0, cy0, cx1, cy1, &bx0, &by0, &bx1, &by1)
                    && raster(dst, cap, dw, ne, bx0, by0, bx1, by1, (uint16_t)col, NULL) < 0) {
                return -1;
            }
        }
        pen += adv;
        prev = b;
    }
    return pen;
}

// -- the kept glyphs ----------------------------------------------------------------
//
// A console at text size 2 or 3 draws its words from these outlines, the same few letters
// each frame: each is rasterised once, into its coverage, and blended from it after. The
// coverage of a glyph on whole pixels is the same wherever it stands (the edges move with
// it exactly), so what is drawn is what the outline draws.
//
// They are the ledger's (moy_mem.h's THE CACHES, order LETTERS): blocks of KEPT_BLOCK made as
// letters come, KEPT_BLOCKS at most, the first with the table of them at its head. One the
// ledger drops takes every letter with it, and so does the last one's end: the letters in use
// come again. PSRAM alone, and where the ledger refuses a block the outline draws. Nothing is
// allocated between a letter's lookup and its draw, so no drop falls there (a drop is made by
// an allocation on the VM's task, which waits while a compiled frame draws on its own). The
// first task that draws one owns them; another draws from the outline.
#define KEPT_BLOCK (32 * 1024)
#define KEPT_BLOCKS 5
#define KEPT_MOST 512           // letters, a power of two

typedef struct {
    const uint8_t *px;          // its coverage, w bytes a row; NULL an empty slot
    int32_t size;               // its em, 26.6
    int16_t x, y, w, h;         // its box, from its origin
    uint8_t face, b;
} kept_t;

static uint8_t *s_kept_px[KEPT_BLOCKS];         // the first one's head is the table
static int s_kept_n, s_kept_at, s_kept_used;    // letters; the block being filled, its bytes used
static _Thread_local char s_me;
static const char *s_kept_by;

#pragma weak moy_mem_cache
#pragma weak moy_mem_cache_fits

static void kept_none(void) {
    if (s_kept_px[0] != NULL) {
        memset(s_kept_px[0], 0, KEPT_MOST * sizeof(kept_t));
    }
    s_kept_n = s_kept_at = 0;
    s_kept_used = KEPT_MOST * sizeof(kept_t);
}

static void kept_dropped(void *ctx) {
    *(uint8_t **)ctx = NULL;
    kept_none();
}

static int kept_block(int i) {
    if (s_kept_px[i] == NULL && moy_mem_cache != NULL && moy_mem_cache_fits(KEPT_BLOCK)) {
        s_kept_px[i] = moy_mem_cache(MOY_MEM_LETTERS, KEPT_BLOCK, MOY_KMEM_PSRAM, kept_dropped, &s_kept_px[i]);
        if (i == 0) {
            kept_none();
        }
    }
    return s_kept_px[i] != NULL;
}

// The slot of a letter: its own, or the empty one it goes to.
static kept_t *kept_slot(int face, int size, int b) {
    kept_t *t = (kept_t *)s_kept_px[0];
    uint32_t at = ((uint32_t)size * 31u + (uint32_t)b * 7u + (uint32_t)face * 131u) & (KEPT_MOST - 1);
    while (t[at].px != NULL && (t[at].size != size || t[at].b != b || t[at].face != face)) {
        at = (at + 1) & (KEPT_MOST - 1);
    }
    return &t[at];
}

// The glyph's coverage, made where it is not held: NULL where it cannot be kept (the
// outline draws it).
static const kept_t *kept_glyph(const moy_path_face_t *f, int face, int size, int b) {
    if (s_kept_by == NULL) {
        s_kept_by = &s_me;
    }
    if (s_kept_by != &s_me || s_lent) {
        return NULL;
    }
    if (s_kept_px[0] != NULL) {
        const kept_t *k = kept_slot(face, size, b);
        if (k->px != NULL) {
            return k;
        }
    }
    int n = 0;
    if (!glyph_edges(f, b, size, 0, 0, &n) || n <= 0) {
        return NULL;
    }
    int32_t x0 = s_edges[0].x0, x1 = x0, y0 = s_edges[0].y0, y1 = s_edges[0].y1;
    for (int i = 0; i < n; i++) {
        const edge_t *e = &s_edges[i];
        int32_t lo = e->x0 < e->x1 ? e->x0 : e->x1, hi = e->x0 < e->x1 ? e->x1 : e->x0;
        x0 = lo < x0 ? lo : x0;
        x1 = hi > x1 ? hi : x1;
        y0 = e->y0 < y0 ? e->y0 : y0;
        y1 = e->y1 > y1 ? e->y1 : y1;
    }
    int bx0 = (int)(x0 >> 6), bx1 = (int)((x1 + ONE - 1) >> 6) + 1;
    int by0 = (int)(y0 >> 6), by1 = (int)((y1 + ONE - 1) >> 6);
    int need = (bx1 - bx0) * (by1 - by0);
    if (need <= 0 || need > KEPT_BLOCK - (int)(KEPT_MOST * sizeof(kept_t)) || !acc_room(bx1 - bx0 + 2)
        || !kept_block(0)) {
        return NULL;
    }
    // the scratch is grown and the table stands: a block more is a cache, which drops none
    if (s_kept_used + need > KEPT_BLOCK) {
        s_kept_at++;
        s_kept_used = 0;
    }
    if (s_kept_at == KEPT_BLOCKS || s_kept_n == KEPT_MOST * 3 / 4) {
        kept_none();
    }
    if (!kept_block(s_kept_at)) {
        kept_none();                    // refused: what there is, filled again
    }
    uint8_t *px = s_kept_px[s_kept_at] + s_kept_used;
    memset(px, 0, (size_t)need);
    raster(NULL, 0, bx1 - bx0, n, bx0, by0, bx1, by1, 0, px);
    s_kept_used += need;
    s_kept_n++;
    kept_t *k = kept_slot(face, size, b);
    *k = (kept_t){px, size, (int16_t)bx0, (int16_t)by0, (int16_t)(bx1 - bx0),
                  (int16_t)(by1 - by0), (uint8_t)face, (uint8_t)b};
    return k;
}

static void kept_draw(const kept_t *k, uint16_t *dst, size_t cap, int dw, int gx, int gy, uint16_t col,
                      int cx0, int cy0, int cx1, int cy1) {
    int rows = dw > 0 ? (int)(cap / (size_t)dw) : 0;
    int x0 = gx + k->x, y0 = gy + k->y, x1 = x0 + k->w, y1 = y0 + k->h;
    int fx = x0 > cx0 ? x0 : cx0, fy = y0 > cy0 ? y0 : cy0;
    fx = fx > 0 ? fx : 0;
    fy = fy > 0 ? fy : 0;
    x1 = x1 < cx1 ? x1 : cx1;
    x1 = x1 < dw ? x1 : dw;
    y1 = y1 < cy1 ? y1 : cy1;
    y1 = y1 < rows ? y1 : rows;
    uint16_t cc = moy_gfx_order(col);
    int cr = cc >> 11, cg = (cc >> 5) & 63, cb = cc & 31;
    for (int y = fy; y < y1; y++) {
        const uint8_t *a = k->px + (size_t)(y - y0) * (size_t)k->w - x0;
        uint16_t *out = dst + (size_t)y * (size_t)dw;
        for (int x = fx; x < x1; x++) {
            int al = a[x];
            if (al == 255) {
                out[x] = col;
            } else if (al) {
                out[x] = mixed(out[x], cr, cg, cb, al);
            }
        }
    }
}

int mg_path_glyph(uint16_t *dst, size_t cap, int dw, int face, int size, int x, int y, int b,
                  int col, int cam_x, int cam_y, int cx0, int cy0, int cx1, int cy1) {
    const moy_path_face_t *f = face_of(face, size);
    if (f == NULL) {
        return -1;
    }
    if (b < 0x20 || b > 0xff || f->glyphs[b - 0x20].adv == 0
            || (b != '?' && f->glyphs[b - 0x20].at == f->glyphs['?' - 0x20].at)) {     // none of its own
        return 0;
    }
    if (((x | y) & (ONE - 1)) == 0) {
        const kept_t *k = kept_glyph(f, face, size, b);
        if (k != NULL) {
            kept_draw(k, dst, cap, dw, x / ONE - cam_x, y / ONE - cam_y, (uint16_t)col, cx0, cy0, cx1, cy1);
            return 1;
        }
    }
    int ne = 0, bx0, by0, bx1, by1;
    if (!glyph_edges(f, b, size, x - cam_x * ONE, y - cam_y * ONE, &ne)) {
        return -1;
    }
    if (bounds(ne, dw, cap, cx0, cy0, cx1, cy1, &bx0, &by0, &bx1, &by1)
            && raster(dst, cap, dw, ne, bx0, by0, bx1, by1, (uint16_t)col, NULL) < 0) {
        return -1;
    }
    return 1;
}

int moy_path_width(int face, int size, const uint8_t *s, size_t n) {
    const moy_path_face_t *f = face_of(face, size);
    if (f == NULL) {
        return -1;
    }
    int32_t pen = 0;
    int prev = 0;
    size_t i = 0;
    while (i < n) {
        int b = next_byte(s, n, &i);
        if (prev) {
            pen += scale(kern(f, prev, b), size, f->upm);
        }
        pen += scale(f->glyphs[b - 0x20].adv, size, f->upm);
        prev = b;
    }
    return pen;
}

int moy_path_covers(int face, const uint8_t *s, size_t n) {
    const moy_path_face_t *f = face_of(face, 1);
    if (f == NULL) {
        return 0;
    }
    for (size_t i = 0; i < n;) {
        if (f->glyphs[next_byte(s, n, &i) - 0x20].adv == 0) {
            return 0;
        }
    }
    return 1;
}

int moy_path_metrics(int face, int out[3]) {
    const moy_path_face_t *f = face_of(face, 1);
    if (f == NULL) {
        out[0] = out[1] = out[2] = 0;
        return 0;
    }
    out[0] = f->upm;
    out[1] = f->ascent;
    out[2] = f->descent;
    return 1;
}
