// moy_game_card: see moy_game_card.h. Plain C, no board in it: the host tests
// compile this file (tests/test_game_boot.py).
#include "moy_game_card.h"

#include <string.h>

enum { LEFT = 1, RIGHT = 2, UP = 4, DOWN = 8, A = 16, B = 32, RUN = 64 };

bool moy_card_read(moy_card_t *c, const void *b, size_t n) {
    memset(c, 0, sizeof *c);
    const moy_card_head_t *h = b;
    if (b == NULL || n < sizeof *h || h->w < 1 || h->h < 1 || h->w > MOY_CARD_SIDE
        || h->h > MOY_CARD_SIDE || h->n < 1 || h->n > MOY_CARD_ROWS || h->step < 0
        || h->step > h->w) {
        return false;
    }
    size_t rows = (size_t)h->n * sizeof(moy_card_row_t);
    size_t px = (size_t)h->w * (size_t)h->h * 2u;
    if (n != sizeof *h + rows + 2u * px) {
        return false;
    }
    const moy_card_row_t *r = (const void *)(h + 1);
    for (int i = 0; i < h->n; i++) {
        const moy_card_row_t *o = r + i;
        if (o->id < 0 || o->id >= MOY_CARD_IDS || o->y < 0 || o->h < 1 || o->y + o->h > h->h
            || o->steps < 0 || o->steps > 16 || o->x < 0 || o->bw < 0 || o->bh < 0 || o->by < 0
            || o->by + o->bh > h->h
            || (o->steps > 0 && o->x + (o->steps - 1) * h->step + o->bw > h->w)) {
            return false;
        }
    }
    c->head = h;
    c->row = r;
    c->dim = (const void *)((const uint8_t *)(h + 1) + rows);
    c->lit = c->dim + (size_t)h->w * (size_t)h->h;
    return true;
}

void moy_card_draw(const moy_card_t *c, uint16_t *px, int sel, const uint8_t *level) {
    const moy_card_head_t *h = c->head;
    size_t w = (size_t)h->w;
    memcpy(px, c->dim, w * (size_t)h->h * 2u);
    if (sel >= 0 && sel < h->n) {
        size_t at = (size_t)c->row[sel].y * w;
        memcpy(px + at, c->lit + at, w * (size_t)c->row[sel].h * 2u);
    }
    for (int i = 0; i < h->n; i++) {
        const moy_card_row_t *r = c->row + i;
        for (int s = 0; s < r->steps; s++) {
            uint16_t ink = s < level[r->id] ? h->on : h->off;
            for (int y = r->by; y < r->by + r->bh; y++) {
                uint16_t *d = px + (size_t)y * w + (size_t)(r->x + s * h->step);
                for (int x = 0; x < r->bw; x++) {
                    d[x] = ink;
                }
            }
        }
    }
}

int moy_card_at(const moy_card_t *c, int x, int y) {
    for (int i = 0; x >= 0 && x < c->head->w && i < c->head->n; i++) {
        if (y >= c->row[i].y && y < c->row[i].y + c->row[i].h) {
            return i;
        }
    }
    return -1;
}

static int level_to(const moy_card_row_t *r, uint8_t *level, int to) {
    to = to < 0 ? 0 : to > r->steps ? r->steps : to;
    if (level[r->id] == to) {
        return MOY_CARD_DRAW;
    }
    level[r->id] = (uint8_t)to;
    return r->id;
}

int moy_card_key(const moy_card_t *c, uint32_t pressed, int *sel, uint8_t *level) {
    int n = c->head->n;
    if (pressed & B) {
        return MOY_CARD_RESUME;
    }
    int to = *sel + ((pressed & DOWN) != 0) - ((pressed & UP) != 0);
    to = to < 0 ? n - 1 : to >= n ? 0 : to;
    bool moved = to != *sel;
    *sel = to;
    const moy_card_row_t *r = c->row + to;
    if (moved) {
        return MOY_CARD_DRAW;
    }
    int way = ((pressed & RIGHT) != 0) - ((pressed & LEFT) != 0);
    if (r->steps > 0 && way != 0) {
        return level_to(r, level, level[r->id] + way);
    }
    if (pressed & (A | RUN)) {
        return r->steps == 1 ? level_to(r, level, !level[r->id])
               : r->steps == 0 ? r->id : MOY_CARD_SAME;
    }
    return MOY_CARD_SAME;
}

int moy_card_tap(const moy_card_t *c, int x, int y, int *sel, uint8_t *level) {
    int i = moy_card_at(c, x, y);
    if (i < 0) {
        return MOY_CARD_SAME;
    }
    *sel = i;
    const moy_card_row_t *r = c->row + i;
    if (r->steps == 0) {
        return r->id;
    }
    if (r->steps == 1) {
        return level_to(r, level, !level[r->id]);
    }
    int step = c->head->step;
    if (step < 1 || x < r->x - 2 * step) {
        return MOY_CARD_DRAW;           // its words
    }
    return level_to(r, level, x < r->x ? 0 : (x - r->x) / step + 1);
}
