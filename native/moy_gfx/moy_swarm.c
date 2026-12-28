// moy_swarm: see moy_swarm.h.

#include "moy_swarm.h"

#include <math.h>
#include <string.h>

#include "moy_table.h"

#define SIDE 8                   // the largest light's square
#define PIC_S (1 / 15.0f)        // the speeds below are a picture's, at fifteen a second

typedef struct {
    float x, y, vx, vy, gx, gy;  // where it is, how it flies, where it wants to be
    float road[2][2];            // the turns on the way to the drawing
    float beat, tempo;
    int16_t dot_x, dot_y, wait, dim;
    uint8_t turns, home, ink, dot_ink, near;
    uint8_t seen;                // the size and level it was drawn in, 0 not at all
    uint8_t seen_ink;
    int16_t seen_x, seen_y;
    uint8_t under[SIDE * SIDE];
} light_t;

typedef struct {
    uint32_t rng;
    int16_t w, h, scale, place[7];
    int16_t many, phase, gathered;
    float left, k;
    uint8_t art[MOY_SWARM_ART * MOY_SWARM_ART];
    light_t all[MOY_SWARM_MOST];
} swarm_t;

enum { WANDER, GATHER, HOLD };

// A light's sizes: its square's side, where its middle lies in it, and each
// pixel's level, 1 the faint ring to 4 the lamp.
static const struct {
    uint8_t side, mid;
    uint8_t level[SIDE * SIDE];
} SIZES[4] = {
    {3, 1, {0, 1, 0, 1, 3, 1, 0, 1, 0}},
    {5, 2, {0, 0, 1, 0, 0, 0, 1, 2, 1, 0, 1, 2, 4, 2, 1, 0, 1, 2, 1, 0, 0, 0, 1, 0, 0}},
    {6, 2, {0, 1, 1, 1, 1, 0, 1, 1, 2, 2, 1, 1, 1, 2, 4, 4, 2, 1,
            1, 2, 4, 4, 2, 1, 1, 1, 2, 2, 1, 1, 0, 1, 1, 1, 1, 0}},
    {8, 3, {0, 0, 1, 1, 1, 1, 0, 0, 0, 1, 1, 1, 1, 1, 1, 0, 1, 1, 2, 2, 2, 2, 1, 1,
            1, 1, 2, 4, 4, 2, 1, 1, 1, 1, 2, 4, 4, 2, 1, 1, 1, 1, 2, 2, 2, 2, 1, 1,
            0, 1, 1, 1, 1, 1, 1, 0, 0, 0, 1, 1, 1, 1, 0, 0}},
};
static const uint8_t DIM[5] = {0, 1, 1, 3, 3};

static float rnd(swarm_t *s) {
    s->rng += 0x6D2B79F5u;
    uint32_t t = (s->rng ^ s->rng >> 15) * (1 | s->rng);
    t = (t + (t ^ t >> 7) * (61 | t)) ^ t;
    return (float)((t ^ t >> 14) >> 8) / 16777216.0f;
}

size_t mg_swarm_bytes(void) {
    return sizeof(swarm_t);
}

int mg_swarm_phase(const void *mem) {
    return ((const swarm_t *)mem)->phase;
}

static void somewhere(swarm_t *s, float *x, float *y) {
    const int16_t *p = s->place;
    *x = p[0] + rnd(s) * (p[2] - p[0]);
    *y = p[1] + powf(rnd(s), .8f) * (p[3] - p[1]) - (rnd(s) < .18f ? rnd(s) * 50 * s->k : 0);
}

static void wild(swarm_t *s, light_t *f) {
    somewhere(s, &f->gx, &f->gy);
    f->turns = f->home = f->ink = 0;
    f->wait = 0;
}

static void born(swarm_t *s, light_t *f) {
    memset(f, 0, sizeof(*f));
    f->beat = rnd(s) * 6.28f;
    f->tempo = .5f + rnd(s) * .9f;
    f->near = rnd(s) < .22f ? 2 : rnd(s) < .5f ? 1 : 0;
    wild(s, f);
    somewhere(s, &f->x, &f->y);
}

int mg_swarm_start(void *mem, int w, int h, int scale, const int16_t place[7], uint32_t seed) {
    swarm_t *s = mem;
    int side = place[6] * MOY_SWARM_ART;
    if (w < 64 || h < 64 || scale < 1 || place[0] < 0 || place[1] < 0 || place[2] > w
        || place[3] > h || place[0] >= place[2] || place[1] >= place[3] || place[6] < 1
        || place[4] < 0 || place[5] < 0 || place[4] + side > w || place[5] + side > h) {
        return -1;
    }
    memset(s, 0, sizeof(*s));
    s->rng = seed;
    s->w = (int16_t)w;
    s->h = (int16_t)h;
    s->scale = (int16_t)scale;
    memcpy(s->place, place, sizeof(s->place));
    s->k = (float)(w < h ? w : h) / 300;
    memset(s->art, MOY_SWARM_NO_DOT, sizeof(s->art));
    s->phase = -1;
    return 0;
}

// The lights sent to the drawing as it is: one that has its dot keeps it, a
// new dot takes one that has none, and what is left over is wild. By a winding
// road where they come from the meadow (`far`): over it, then up in a bend.
static void call(swarm_t *s, int far) {
    const int n = MOY_SWARM_ART * MOY_SWARM_ART;
    int dots = 0, step = s->place[6], took = 0;
    uint8_t kept[(MOY_SWARM_ART * MOY_SWARM_ART + 7) / 8] = {0};
    for (int i = 0; i < n; i++) {
        dots += s->art[i] != MOY_SWARM_NO_DOT;
    }
    // more dots than lights: every so many go without, evenly
    int go = dots < s->many ? dots : s->many;
    uint8_t wanted[(MOY_SWARM_ART * MOY_SWARM_ART + 7) / 8] = {0};
    for (int i = 0, at = 0; i < n; i++) {
        if (s->art[i] != MOY_SWARM_NO_DOT) {
            if ((at + 1) * go / dots != at * go / dots) {
                wanted[i >> 3] |= (uint8_t)(1 << (i & 7));
            }
            at++;
        }
    }
    for (int k = 0; k < s->many; k++) {
        light_t *f = &s->all[k];
        if (!f->home) {
            continue;
        }
        int i = (f->dot_y - s->place[5]) / step * MOY_SWARM_ART + (f->dot_x - s->place[4]) / step;
        if (wanted[i >> 3] >> (i & 7) & 1 && !(kept[i >> 3] >> (i & 7) & 1)) {
            kept[i >> 3] |= (uint8_t)(1 << (i & 7));
            f->dot_ink = s->art[i];
            if (!f->turns && f->vx == 0 && f->vy == 0) {
                f->ink = f->dot_ink;
            }
        } else {
            wild(s, f);
        }
    }
    // from a random dot on, by a stride that meets each once
    int i = (int)(rnd(s) * n), k = 0;
    float side = (float)step * MOY_SWARM_ART, x = s->place[4], y = s->place[5] + side;
    float down = s->place[1] - y;
    for (int c = 0; c < n; c++, i = (i + 229) % n) {
        if (!(wanted[i >> 3] >> (i & 7) & 1) || kept[i >> 3] >> (i & 7) & 1) {
            continue;
        }
        while (k < s->many && s->all[k].home) {
            k++;
        }
        if (k >= s->many) {
            break;
        }
        light_t *f = &s->all[k];
        f->home = 1;
        f->dot_x = (int16_t)(s->place[4] + i % MOY_SWARM_ART * step + (step >> 1) - 1);
        f->dot_y = (int16_t)(s->place[5] + i / MOY_SWARM_ART * step + (step >> 1) - 1);
        f->dot_ink = s->art[i];
        f->gx = f->dot_x;
        f->gy = f->dot_y;
        if (far) {
            f->wait = (int16_t)(took++ * 39 / (go > 0 ? go : 1));   // 2.6 s from the first to the last
            f->turns = 2;
            f->road[0][0] = x + side * .86f + (rnd(s) - .5f) * 24 * s->k;
            f->road[0][1] = y + down * 1.15f + (rnd(s) - .5f) * 24 * s->k;
            f->road[1][0] = x + side * .10f + (rnd(s) - .5f) * 20 * s->k;
            f->road[1][1] = y + down * .30f + (rnd(s) - .5f) * 20 * s->k;
        }
    }
}

static void begin(swarm_t *s, int phase, const int16_t *nums) {
    s->phase = (int16_t)phase;
    s->left = phase == WANDER ? nums[MOY_SWARM_WANDER] : phase == HOLD ? nums[MOY_SWARM_HOLD] : 14;
    if (phase == GATHER) {
        call(s, 1);
    } else if (phase == WANDER) {
        for (int i = 0; i < s->many; i++) {
            light_t *f = &s->all[i];
            int was = f->home;
            wild(s, f);
            if (was) {
                f->vx += (rnd(s) - .5f) * 5 * s->k;
                f->vy += (rnd(s) - .6f) * 3 * s->k;
            }
        }
    }
}

// One light a picture on, `slow` pictures of a fifteenth. Whether it is at its dot.
static int fly(swarm_t *s, light_t *f, float top, float slow) {
    float k = s->k;
    f->beat += f->tempo * slow * .12f;
    if (f->beat > 628.3185f) {
        f->beat -= 628.3185f;
    }
    if (f->wait > 0) {
        f->wait--;
        f->vx += (sinf(f->beat * 2.1f) * .5f * k - f->vx) * .1f * slow;
        f->vy += (cosf(f->beat * 1.7f) * .4f * k - f->vy) * .1f * slow;
        f->x += f->vx * slow;
        f->y += f->vy * slow;
        return 0;
    }
    float tx = f->turns ? f->road[2 - f->turns][0] : f->gx;
    float ty = f->turns ? f->road[2 - f->turns][1] : f->gy;
    float dx = tx - f->x, dy = ty - f->y, d = sqrtf(dx * dx + dy * dy);
    int last = f->home && !f->turns;
    if (last && d < 1.1f) {
        f->x = tx;
        f->y = ty;
        f->vx = f->vy = 0;
        f->ink = f->dot_ink;
        return 1;
    }
    if (f->turns) {
        f->turns -= d < 14 * k;
    } else if (!f->home && d < 6 * k) {
        somewhere(s, &f->gx, &f->gy);
    }
    float go = f->home ? top * (1.2f + .6f * (f->tempo < 1 ? f->tempo : 1)) : top * .24f * f->tempo;
    float want = .6f + d * .16f;
    float by = (go < want ? go : want) / (d > 0 ? d : 1), e = (f->home ? .24f : .10f) * slow;
    float b = last && d < 40 * k ? d / (40 * k) : 1;
    f->vx += (dx * by - f->vx) * e + sinf(f->beat * 2.1f) * .10f * k * b * slow;
    f->vy += (dy * by - f->vy) * e + cosf(f->beat * 1.7f) * .10f * k * b * slow;
    if (last && d < 5) {
        f->vx = dx * .45f;
        f->vy = dy * .45f;
    }
    f->x += f->vx * slow;
    f->y += f->vy * slow;
    return 0;
}

// The square of a light seen so, its first pixel: size and level are `seen`'s.
#define SEEN(size, level) (uint8_t)((size) * 2 + (level))     // level 1 dim, 2 bright
#define SIZE_OF(seen) (((seen) - 1) / 2)

static void block(const swarm_t *s, uint8_t *pix, int x, int y, uint8_t c) {
    int sc = s->scale, pitch = s->w * sc;
    uint8_t *to = pix + (size_t)y * sc * pitch + (size_t)x * sc;
    for (int j = 0; j < sc; j++, to += pitch) {
        for (int i = 0; i < sc; i++) {
            to[i] = c;
        }
    }
}

static void put_back(const swarm_t *s, uint8_t *pix, const light_t *f) {
    if (f->seen == 0) {
        return;
    }
    int z = SIZE_OF(f->seen), n = SIZES[z].side, x0 = f->seen_x - SIZES[z].mid,
        y0 = f->seen_y - SIZES[z].mid;
    for (int j = 0; j < n; j++) {
        for (int i = 0; i < n; i++) {
            int x = x0 + i, y = y0 + j;
            if (SIZES[z].level[j * n + i] && x >= 0 && y >= 0 && x < s->w && y < s->h) {
                block(s, pix, x, y, f->under[j * n + i]);
            }
        }
    }
}

static void put(const swarm_t *s, uint8_t *pix, const uint8_t *glow, light_t *f) {
    if (f->seen == 0) {
        return;
    }
    int z = SIZE_OF(f->seen), dim = f->seen & 1, n = SIZES[z].side, x0 = f->seen_x - SIZES[z].mid,
        y0 = f->seen_y - SIZES[z].mid, sc = s->scale;
    size_t pitch = (size_t)s->w * sc;
    for (int j = 0; j < n; j++) {
        for (int i = 0; i < n; i++) {
            int x = x0 + i, y = y0 + j, l = SIZES[z].level[j * n + i];
            if (l == 0 || x < 0 || y < 0 || x >= s->w || y >= s->h) {
                continue;
            }
            l = dim ? DIM[l] : l;
            uint8_t was = pix[(size_t)y * sc * pitch + (size_t)x * sc];
            f->under[j * n + i] = was;
            block(s, pix, x, y, glow[(f->seen_ink * 4 + l - 1) * 256 + was]);
        }
    }
}

static int spot(const swarm_t *s, int16_t *to, int x0, int y0, int x1, int y1) {
    x0 = x0 > 0 ? x0 : 0;
    y0 = y0 > 0 ? y0 : 0;
    x1 = x1 < s->w ? x1 : s->w;
    y1 = y1 < s->h ? y1 : s->h;
    if (x1 <= x0 || y1 <= y0) {
        return 0;
    }
    to[0] = (int16_t)x0;
    to[1] = (int16_t)y0;
    to[2] = (int16_t)(x1 - x0);
    to[3] = (int16_t)(y1 - y0);
    return 1;
}

int mg_swarm_step(void *mem, uint8_t *pix, const uint8_t *glow, const uint8_t *art, int stride,
                  const uint8_t *inks, const int16_t *nums, float dt, int16_t *spots, int cap) {
    swarm_t *s = mem;
    int many = nums[MOY_SWARM_MANY], was = s->many, moved = 0;
    many = many < 1 ? 1 : many > MOY_SWARM_MOST ? MOY_SWARM_MOST : many;
    float slow = dt / PIC_S;
    slow = slow < .25f ? .25f : slow > 1.6f ? 1.6f : slow;
    int fast = nums[MOY_SWARM_FAST];
    float top = (fast < 1 ? 1 : fast > 20 ? 20 : fast) * .62f * s->k;
    // everything put back, the last first: where two lie on each other, the
    // first of them covers the picture
    for (int i = was - 1; i >= 0; i--) {
        put_back(s, pix, &s->all[i]);
    }
    int n = 0, full = 0;
    for (int i = many; i < was; i++) {      // (a light that is gone leaves its place)
        light_t *f = &s->all[i];
        if (f->seen) {
            int z = SIZE_OF(f->seen), x = f->seen_x - SIZES[z].mid, y = f->seen_y - SIZES[z].mid;
            full |= n >= cap;
            n += !full && spot(s, spots + n * MOY_SWARM_SPOT, x, y, x + SIZES[z].side, y + SIZES[z].side);
        }
    }
    for (int i = was; i < many; i++) {
        born(s, &s->all[i]);
    }
    s->many = (int16_t)many;
    for (int j = 0; j < MOY_SWARM_ART; j++) {
        for (int i = 0; i < MOY_SWARM_ART; i++) {
            uint8_t c = inks[art[j * stride + i] & 15], *a = &s->art[j * MOY_SWARM_ART + i];
            c = c < MOY_SWARM_INKS ? c : MOY_SWARM_NO_DOT;
            moved |= *a != c;
            *a = c;
        }
    }
    if (s->phase < 0) {
        begin(s, WANDER, nums);
    } else if (moved && s->phase == WANDER) {
        begin(s, GATHER, nums);
    } else if (moved || (s->phase != WANDER && was != many)) {
        call(s, 0);
        s->left = s->phase == HOLD ? nums[MOY_SWARM_HOLD] : s->left;
    }
    int called = 0, there = 0;
    for (int i = 0; i < many; i++) {
        called += s->all[i].home;
        there += fly(s, &s->all[i], top, slow);
    }
    s->left -= dt;
    if (s->phase == WANDER ? s->left <= 0 : s->phase == GATHER ? there >= called || s->left <= 0
                                                               : s->left <= 0) {
        begin(s, s->phase == HOLD ? WANDER : s->phase + 1, nums);
    }
    for (int i = 0; i < many; i++) {
        light_t *f = &s->all[i];
        int at = f->home && !f->wait && !f->turns && f->vx == 0 && f->vy == 0, z = f->near, l;
        if (at) {
            z = s->place[6] < 8 ? 2 : 3;    // as wide as the way to the next dot
            l = 2;
            if (f->dim > 0) {
                f->dim--;
                l = 1;
            } else if (rnd(s) < .006f * slow) {
                f->dim = 4;
            }
        } else {
            float b = sinf(f->beat * 1.3f + f->near);
            l = f->home || b > -.1f ? 2 : b > -.62f ? 1 : 0;
        }
        uint8_t seen = l ? SEEN(z, l) : 0;
        int16_t x = (int16_t)lroundf(f->x), y = (int16_t)lroundf(f->y);
        if (seen != f->seen || (seen && (x != f->seen_x || y != f->seen_y || f->ink != f->seen_ink))) {
            int o[2][4], k = 0;
            for (int j = 0; j < 2; j++) {
                uint8_t e = j ? seen : f->seen;
                if (e) {
                    int q = SIZE_OF(e);
                    o[k][0] = (j ? x : f->seen_x) - SIZES[q].mid;
                    o[k][1] = (j ? y : f->seen_y) - SIZES[q].mid;
                    o[k][2] = o[k][0] + SIZES[q].side;
                    o[k][3] = o[k][1] + SIZES[q].side;
                    k++;
                }
            }
            if (k == 2) {                   // one place of two that lie near each other
                int a0 = o[0][0] < o[1][0] ? o[0][0] : o[1][0], b0 = o[0][1] < o[1][1] ? o[0][1] : o[1][1];
                int a1 = o[0][2] > o[1][2] ? o[0][2] : o[1][2], b1 = o[0][3] > o[1][3] ? o[0][3] : o[1][3];
                if ((a1 - a0) * (b1 - b0) <= (o[0][2] - o[0][0]) * (o[0][3] - o[0][1])
                                             + (o[1][2] - o[1][0]) * (o[1][3] - o[1][1])) {
                    o[0][0] = a0;
                    o[0][1] = b0;
                    o[0][2] = a1;
                    o[0][3] = b1;
                    k = 1;
                }
            }
            for (int j = 0; j < k; j++) {
                full |= n >= cap;
                n += !full && spot(s, spots + n * MOY_SWARM_SPOT, o[j][0], o[j][1], o[j][2], o[j][3]);
            }
            f->seen = seen;
            f->seen_x = x;
            f->seen_y = y;
            f->seen_ink = f->ink;
        }
        put(s, pix, glow, f);
    }
    return full ? -1 : n;
}

int mg_spots(int16_t *rows, int cap, const int16_t *plan, int n, const int16_t *spots, int m,
             int scale) {
    int c = 0;
    for (int i = 0; i < m; i++, spots += MOY_SWARM_SPOT) {
        int x0 = spots[0] * scale, y0 = spots[1] * scale;
        int x1 = x0 + spots[2] * scale, y1 = y0 + spots[3] * scale;
        const int16_t *p = plan;
        for (int k = 0; k < n; k++, p += MOY_TABLE_STROKE) {
            int a0 = x0 > p[1] ? x0 : p[1], b0 = y0 > p[2] ? y0 : p[2];
            int a1 = x1 < p[1] + p[3] ? x1 : p[1] + p[3], b1 = y1 < p[2] + p[4] ? y1 : p[2] + p[4];
            if (a1 <= a0 || b1 <= b0) {
                continue;
            }
            if (c >= cap) {
                return -1;
            }
            int16_t *r = rows + c++ * MOY_TABLE_STROKE;
            r[0] = p[0];
            r[1] = (int16_t)a0;
            r[2] = (int16_t)b0;
            r[3] = (int16_t)(a1 - a0);
            r[4] = (int16_t)(b1 - b0);
        }
    }
    return c;
}
