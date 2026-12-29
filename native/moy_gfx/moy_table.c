// moy_table: see moy_table.h.

#include "moy_table.h"

#include <math.h>
#include <string.h>

#include "moy_gfx_base.h"

static inline int widen5(int v) {
    return v << 3 | v >> 2;
}

static inline int widen6(int v) {
    return v << 2 | v >> 4;
}

int mg_table(uint32_t out[256], const uint8_t *lights, size_t len, const int16_t *mix,
             int n_mix, const int16_t *tints, int n_tints, const int16_t *lamps, int n_lamps,
             const int16_t *moves, int n_moves) {
    uint8_t base[MOY_TABLE_LIGHT], tab[MOY_TABLE_LIGHT];
    int n = (int)(len / MOY_TABLE_LIGHT);
    for (int k = 0; k < n_mix; k++) {
        if (mix[2 * k] < 0 || mix[2 * k] >= n) {
            return -1;
        }
    }
    for (int k = 0; k < n_moves; k++) {
        const int16_t *m = moves + k * MOY_TABLE_MOVE;
        if (m[0] < 0 || m[1] < 1 || m[0] + m[1] > 256) {
            return -1;
        }
    }
    for (int k = 0; k < n_tints; k++) {
        const int16_t *t = tints + k * MOY_TABLE_TINT;
        if (t[0] < 0 || t[1] < 1 || t[0] + t[1] > 256 || t[5] < 0 || t[5] > 256) {
            return -1;
        }
    }
    for (int k = 0; k < n_lamps; k++) {
        const int16_t *l = lamps + k * MOY_TABLE_LAMP;
        if (l[0] < 0 || l[1] < 1 || l[0] + l[1] > 256 || l[2] < 0 || l[2] >= n || l[3] < 0 || l[3] > 256) {
            return -1;
        }
    }
    for (int i = 0; i < MOY_TABLE_LIGHT; i++) {
        int v = 128;
        for (int k = 0; k < n_mix; k++) {
            v += lights[mix[2 * k] * MOY_TABLE_LIGHT + i] * mix[2 * k + 1];
        }
        v >>= 8;
        base[i] = (uint8_t)(v < 0 ? 0 : v > 255 ? 255 : v);
    }
    for (int k = 0; k < n_tints; k++) {
        const int16_t *t = tints + k * MOY_TABLE_TINT;
        for (int i = t[0]; i < t[0] + t[1] && t[5] > 0; i++) {
            uint8_t *p = base + i * 3;
            int y = (p[0] * 77 + p[1] * 150 + p[2] * 29) >> 8;
            for (int j = 0; j < 3; j++) {
                // black to the colour to white, as the entry was dark or light
                int c = t[2 + j] & 255;
                int v = y < 128 ? c * y / 128 : c + (255 - c) * (y - 128) / 127;
                p[j] = (uint8_t)((p[j] * (256 - t[5]) + v * t[5] + 128) >> 8);
            }
        }
    }
    for (int k = 0; k < n_lamps; k++) {
        const int16_t *l = lamps + k * MOY_TABLE_LAMP;
        for (int i = l[0] * 3; i < (l[0] + l[1]) * 3 && l[3] > 0; i++) {
            base[i] = (uint8_t)((base[i] * (256 - l[3]) + lights[l[2] * MOY_TABLE_LIGHT + i] * l[3] + 128) >> 8);
        }
    }
    memcpy(tab, base, sizeof(tab));
    for (int k = 0; k < n_moves; k++) {
        const int16_t *m = moves + k * MOY_TABLE_MOVE;
        int c = m[1], whole = m[2] >> 8, f = m[3] ? m[2] & 255 : 0;
        for (int i = 0; i < c; i++) {
            int a = ((i - whole) % c + c) % c, b = (a + c - 1) % c;
            const uint8_t *pa = base + (m[0] + a) * 3, *pb = base + (m[0] + b) * 3;
            uint8_t *to = tab + (m[0] + i) * 3;
            for (int j = 0; j < 3; j++) {
                to[j] = (uint8_t)((pa[j] * (256 - f) + pb[j] * f + 128) >> 8);
            }
        }
    }
    for (int i = 0; i < 256; i++) {
        const uint8_t *p = tab + i * 3;
        out[i] = 0xFF000000u | (uint32_t)widen5(p[0] >> 3) << 16
                 | (uint32_t)widen6(p[1] >> 2) << 8 | (uint32_t)widen5(p[2] >> 3);
    }
    return 0;
}

int mg_spin(int16_t *moves, float *spins, int n_moves, float dt) {
    for (int k = 0; k < n_moves; k++) {
        int16_t *m = moves + k * MOY_TABLE_MOVE;
        float *s = spins + k * MOY_TABLE_SPIN, c = m[1];
        if (m[1] < 1) {
            return -1;
        }
        // (whole rounds dropped, but a sway's, which its phase counts)
        float t = s[0] + s[1] * dt;
        s[0] = t - floorf(t / (c * 64)) * (c * 64);
        float o = s[0] + (s[2] != 0 ? s[2] * sinf(s[0] / 3) : 0);
        int at = (int)((o - floorf(o / c) * c) * 256);
        m[2] = (int16_t)(at < 0 || at >= m[1] * 256 ? 0 : at);
    }
    return 0;
}

static int inside(const int16_t *s, const moy_table_plane_t *p) {
    return p != NULL && p->px != NULL && s[1] >= p->x && s[2] >= p->y
           && s[1] + s[3] <= p->x + p->w && s[2] + s[4] <= p->y + p->h;
}

int mg_strokes_ok(const int16_t *strokes, int n, int dw, int dh, const uint8_t *pix,
                  const moy_table_plane_t *over, const moy_table_plane_t *edge) {
    if (pix == NULL || dw <= 0 || dh <= 0) {
        return 0;
    }
    for (int k = 0; k < n; k++) {
        const int16_t *s = strokes + k * MOY_TABLE_STROKE;
        if (s[1] < 0 || s[2] < 0 || s[3] <= 0 || s[4] <= 0 || s[1] + s[3] > dw
            || s[2] + s[4] > dh || ((s[0] & MOY_TABLE_OVER) && !inside(s, over))
            || ((s[0] & MOY_TABLE_EDGE) && !inside(s, edge))) {
            return 0;
        }
    }
    return 1;
}

static inline uint32_t on(uint32_t under, uint32_t p) {
    uint32_t a = p >> 24;
    if (a == 0) {
        return under;
    }
    if (a == 255) {
        return p;
    }
    uint32_t q = 255 - a;
    uint32_t r = ((p >> 16 & 255) * a + (under >> 16 & 255) * q + 127) / 255;
    uint32_t g = ((p >> 8 & 255) * a + (under >> 8 & 255) * q + 127) / 255;
    uint32_t b = ((p & 255) * a + (under & 255) * q + 127) / 255;
    return 0xFF000000u | r << 16 | g << 8 | b;
}

static inline uint16_t word565(uint32_t c) {
    return (uint16_t)((c >> 8 & 0xF800) | (c >> 5 & 0x07E0) | (c >> 3 & 0x001F));
}

void mg_stroke(uint16_t *dst, int dw, const uint8_t *pix, const uint32_t words[256],
               const moy_table_plane_t *over, const moy_table_plane_t *edge,
               const int16_t s[MOY_TABLE_STROKE]) {
    int x = s[1], y = s[2], w = s[3], h = s[4];
    if (!(s[0] & (MOY_TABLE_OVER | MOY_TABLE_EDGE)) && w * h >= 1024) {
        uint16_t wire[256];             // under no plane a pixel is its colour's word
        for (int i = 0; i < 256; i++) {
            wire[i] = moy_gfx_order(word565(words[i]));
        }
        for (int j = y; j < y + h; j++) {
            uint16_t *to = dst + (size_t)j * dw + x;
            const uint8_t *from = pix + (size_t)j * dw + x;
            for (int i = 0; i < w; i++) {
                to[i] = wire[from[i]];
            }
        }
        return;
    }
    for (int j = y; j < y + h; j++) {
        uint16_t *to = dst + (size_t)j * dw + x;
        const uint8_t *from = pix + (size_t)j * dw + x;
        const uint32_t *o = s[0] & MOY_TABLE_OVER
                                ? over->px + (size_t)(j - over->y) * over->w + (x - over->x)
                                : NULL;
        const uint32_t *e = s[0] & MOY_TABLE_EDGE
                                ? edge->px + (size_t)(j - edge->y) * edge->w + (x - edge->x)
                                : NULL;
        for (int i = 0; i < w; i++) {
            uint32_t c = words[from[i]];
            if (o != NULL) {
                c = on(c, o[i]);
            }
            if (e != NULL) {
                c = on(c, e[i]);
            }
            to[i] = moy_gfx_order(word565(c));
        }
    }
}

void mg_plane_take(uint32_t *px, const moy_table_plane_t *at, const uint16_t *src, int dw,
                   int dh, int x, int y, int w, int h, int second) {
    int x1 = x + w, y1 = y + h;
    x = x > at->x ? x : at->x;
    y = y > at->y ? y : at->y;
    x = x > 0 ? x : 0;
    y = y > 0 ? y : 0;
    x1 = x1 < at->x + at->w ? x1 : at->x + at->w;
    y1 = y1 < at->y + at->h ? y1 : at->y + at->h;
    x1 = x1 < dw ? x1 : dw;
    y1 = y1 < dh ? y1 : dh;
    for (int j = y; j < y1; j++) {
        const uint16_t *from = src + (size_t)j * dw;
        uint32_t *to = px + (size_t)(j - at->y) * at->w - at->x;
        for (int i = x; i < x1; i++) {
            uint32_t c = moy_gfx_order(from[i]);
            if (!second) {
                to[i] = c;
                continue;
            }
            uint32_t k = to[i];
            // over black it is c*a, over white c*a + (1 - a): the green, with
            // the most levels, says how much showed through
            int through = (int)(c >> 5 & 63) - (int)(k >> 5 & 63);
            through = through < 0 ? 0 : through;
            int a = 63 - through;
            if (a == 0) {
                to[i] = 0;
                continue;
            }
            int r = (widen5(k >> 11 & 31) * 63 + a / 2) / a;
            int g = (widen6(k >> 5 & 63) * 63 + a / 2) / a;
            int b = (widen5(k & 31) * 63 + a / 2) / a;
            to[i] = (uint32_t)widen6(a) << 24 | (uint32_t)(r > 255 ? 255 : r) << 16
                    | (uint32_t)(g > 255 ? 255 : g) << 8 | (uint32_t)(b > 255 ? 255 : b);
        }
    }
}
