// moy_stamp: see moy_stamp.h.

#include "moy_stamp.h"

#include <string.h>

// One pixel of the picture in its buffer, cut at the buffer's edges.
static inline void block(const moy_stamp_pic_t *p, int x, int y, uint8_t c) {
    int sc = p->scale, x0 = x * sc - p->ox, y0 = y * sc - p->oy, x1 = x0 + sc, y1 = y0 + sc;
    x0 = x0 > 0 ? x0 : 0;
    y0 = y0 > 0 ? y0 : 0;
    x1 = x1 < p->gw ? x1 : p->gw;
    y1 = y1 < p->gh ? y1 : p->gh;
    uint8_t *to = p->px + (size_t)y0 * p->gw + x0;
    for (int j = y0; j < y1; j++, to += p->gw) {
        for (int i = 0; i < x1 - x0; i++) {
            to[i] = c;
        }
    }
}

static inline uint8_t at(const moy_stamp_pic_t *p, int x, int y) {
    x = x * p->scale - p->ox;           // (a pixel cut at an edge keeps its last column)
    y = y * p->scale - p->oy;
    return p->px[(size_t)(y > 0 ? y : 0) * p->gw + (x > 0 ? x : 0)];
}

int mg_stamp_pic(moy_stamp_pic_t *p, uint8_t *px, size_t len, const int16_t geo[7]) {
    *p = (moy_stamp_pic_t){px, geo[0], geo[1], geo[2], geo[3], geo[4], geo[5], geo[6]};
    return p->gw > 0 && p->gh > 0 && (size_t)p->gw * (size_t)p->gh <= len && p->scale > 0 && p->w > 0 && p->h > 0
        && p->ox >= 0 && p->ox < p->scale && p->oy >= 0 && p->oy < p->scale
        && (p->w - 1) * p->scale - p->ox < p->gw && (p->h - 1) * p->scale - p->oy < p->gh;
}

void mg_stamp_put(const moy_stamp_pic_t *p, const moy_stamp_t *s, int x, int y, uint8_t *under) {
    int w = s->w * s->zoom, h = s->h * s->zoom;
    for (int j = 0; j < h; j++, under += w) {
        if (y + j < 0 || y + j >= p->h) {
            continue;
        }
        int v = j / s->zoom;
        const uint8_t *row = s->src + (size_t)(s->flip & 2 ? s->h - 1 - v : v) * s->stride;
        for (int i = x < 0 ? -x : 0; i < w && x + i < p->w; i++) {
            int u = i / s->zoom;
            uint8_t c = row[s->flip & 1 ? s->w - 1 - u : u], was = at(p, x + i, y + j);
            under[i] = was;
            if (s->glow != NULL) {
                if (c == 0) {
                    continue;
                }
                c = s->glow[(c - 1) * 256 + was];
            } else {
                if ((c & 15) == s->key || was >= s->near) {
                    continue;
                }
                c = s->look[c & 15];
                if (c == MOY_STAMP_NONE) {
                    continue;
                }
            }
            if (c != was) {
                block(p, x + i, y + j, c);
            }
        }
    }
}

void mg_stamp_back(const moy_stamp_pic_t *p, int x, int y, int w, int h, const uint8_t *under) {
    for (int j = 0; j < h; j++, under += w) {
        if (y + j < 0 || y + j >= p->h) {
            continue;
        }
        for (int i = x < 0 ? -x : 0; i < w && x + i < p->w; i++) {
            if (at(p, x + i, y + j) != under[i]) {
                block(p, x + i, y + j, under[i]);
            }
        }
    }
}

int mg_stamp_spot(const moy_stamp_pic_t *p, int16_t *to, int x0, int y0, int x1, int y1) {
    x0 = x0 > 0 ? x0 : 0;
    y0 = y0 > 0 ? y0 : 0;
    x1 = x1 < p->w ? x1 : p->w;
    y1 = y1 < p->h ? y1 : p->h;
    if (x1 <= x0 || y1 <= y0) {
        return 0;
    }
    to[0] = (int16_t)x0;
    to[1] = (int16_t)y0;
    to[2] = (int16_t)(x1 - x0);
    to[3] = (int16_t)(y1 - y0);
    return 1;
}

typedef struct {
    int16_t n;
    int16_t was[MOY_SPRITES_MOST][MOY_SPRITE];
    uint8_t looks[MOY_SPRITES_MOST][16];
    int32_t room[MOY_SPRITES_MOST];     // the bytes a place in the list has for what it covers
    uint8_t under[MOY_SPRITES_UNDER];
} sprites_t;

size_t mg_sprites_bytes(void) {
    return sizeof(sprites_t);
}

static int32_t covers(const int16_t *r) {
    return (int32_t)r[SPR_W] * r[SPR_H] * r[SPR_ZOOM] * r[SPR_ZOOM];
}

static int meet(const int16_t *a, const int16_t *b) {
    return a[SPR_X] < b[SPR_X] + b[SPR_W] * b[SPR_ZOOM] && b[SPR_X] < a[SPR_X] + a[SPR_W] * a[SPR_ZOOM]
        && a[SPR_Y] < b[SPR_Y] + b[SPR_H] * b[SPR_ZOOM] && b[SPR_Y] < a[SPR_Y] + a[SPR_H] * a[SPR_ZOOM];
}

int mg_sprites(void *mem, const moy_stamp_pic_t *p, const uint8_t *sheet, int sw, int sh,
               const int16_t *list, int n, const uint8_t *looks, int anew, int16_t *spots, int cap) {
    sprites_t *s = mem;
    int had = s->n, most = n > had ? n : had, tight = 0;
    int32_t all = 0;
    for (int i = 0; i < n; i++) {
        const int16_t *r = list + i * MOY_SPRITE;
        if (r[SPR_SX] < 0 || r[SPR_SY] < 0 || r[SPR_W] < 1 || r[SPR_H] < 1 || r[SPR_SX] + r[SPR_W] > sw
            || r[SPR_SY] + r[SPR_H] > sh || r[SPR_ZOOM] < 1 || r[SPR_ZOOM] > 16 || r[SPR_LOOK] < 0
            || r[SPR_LOOK] >= MOY_SPRITES_LOOKS) {
            return -3;
        }
    }
    for (int i = 0; i < MOY_SPRITES_MOST; i++) {
        int32_t c = i < n ? covers(list + i * MOY_SPRITE) : 0;
        tight |= c > s->room[i];
        all += c > s->room[i] ? c : s->room[i];
    }
    if (tight && all > MOY_SPRITES_UNDER) {     // what each needs now, and no more
        all = 0;
        for (int i = 0; i < n; i++) {
            all += covers(list + i * MOY_SPRITE);
        }
        if (all > MOY_SPRITES_UNDER) {
            return -2;
        }
        all = -1;
    }
    // what changed, and what lies on something that did, until no more does
    uint8_t moved[MOY_SPRITES_MOST], again[MOY_SPRITES_MOST];
    for (int i = 0; i < most; i++) {
        const int16_t *r = list + i * MOY_SPRITE;
        moved[i] = i >= n || i >= had || anew || memcmp(r, s->was[i], 2 * SPR_LOOK) != 0
            || memcmp(looks + r[SPR_LOOK] * 16, s->looks[i], 16) != 0;
        again[i] = moved[i] || tight;
    }
    for (int more = !tight; more;) {
        more = 0;
        for (int i = 0; i < most; i++) {
            if (again[i]) {
                continue;
            }
            for (int k = 0; k < most && !again[i]; k++) {
                again[i] = again[k] && ((k < had && meet(s->was[i], s->was[k]))
                                        || (k < n && meet(s->was[i], list + k * MOY_SPRITE)));
            }
            more |= again[i];
        }
    }
    int32_t to = 0;
    for (int i = 0; i < had; i++) {
        to += s->room[i];
    }
    for (int i = had - 1; i >= 0; i--) {
        const int16_t *r = s->was[i];
        to -= s->room[i];
        if (again[i]) {
            mg_stamp_back(p, r[SPR_X], r[SPR_Y], r[SPR_W] * r[SPR_ZOOM], r[SPR_H] * r[SPR_ZOOM], s->under + to);
        }
    }
    int c = 0, full = 0;
    for (int i = 0; i < most; i++) {
        if (!moved[i]) {
            continue;
        }
        const int16_t *two[2] = {i < had ? s->was[i] : NULL, i < n ? list + i * MOY_SPRITE : NULL};
        int o[2][4], k = 0;
        for (int j = 0; j < 2; j++) {
            const int16_t *r = two[j];
            if (r != NULL) {
                o[k][0] = r[SPR_X];
                o[k][1] = r[SPR_Y];
                o[k][2] = r[SPR_X] + r[SPR_W] * r[SPR_ZOOM];
                o[k++][3] = r[SPR_Y] + r[SPR_H] * r[SPR_ZOOM];
            }
        }
        if (k == 2 && meet(two[0], two[1])) {
            for (int j = 0; j < 4; j++) {
                o[0][j] = (o[0][j] < o[1][j]) == (j < 2) ? o[0][j] : o[1][j];
            }
            k = 1;
        }
        for (int j = 0; j < k; j++) {
            full |= c >= cap;
            c += !full && mg_stamp_spot(p, spots + c * MOY_STAMP_SPOT, o[j][0], o[j][1], o[j][2], o[j][3]);
        }
    }
    if (tight) {
        for (int i = 0; i < MOY_SPRITES_MOST; i++) {
            int32_t need = i < n ? covers(list + i * MOY_SPRITE) : 0;
            s->room[i] = all >= 0 && s->room[i] > need ? s->room[i] : need;
        }
    }
    to = 0;
    for (int i = 0; i < n; i++) {
        const int16_t *r = list + i * MOY_SPRITE;
        if (again[i]) {
            memcpy(s->was[i], r, sizeof(s->was[i]));
            memcpy(s->looks[i], looks + r[SPR_LOOK] * 16, 16);
            moy_stamp_t one = {sheet + (size_t)r[SPR_SY] * sw + r[SPR_SX], sw, r[SPR_W], r[SPR_H], r[SPR_ZOOM],
                               r[SPR_FLIP], r[SPR_KEY], r[SPR_NEAR], s->looks[i], NULL};
            mg_stamp_put(p, &one, r[SPR_X], r[SPR_Y], s->under + to);
        }
        to += s->room[i];
    }
    s->n = (int16_t)n;
    return full ? -1 : c;
}
