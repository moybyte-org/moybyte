// A game's item grids (`ui.items`, moy_uitree.h's ITEM GRIDS): the cell each
// grid's keys are on, the item lifted, and the input that moves them, taken
// before the frame (as a canvas's keys= are) so a host knows which cells a
// step owes. The walk draws a grid (moy_uitree_walk.c's draw_items) and says
// where it stands (uit_items_at). Also the page's digest, which a match
// compares.

#include <stdlib.h>
#include <string.h>

#include "moy_uitree.h"
#include "moy_uitree_int.h"

#define CELL 24                 // a cell's side, at scale 1
#define RAISED 2                // how far a carried item stands over its cell's top

static uint32_t key_hash(const char *s)
{
    uint32_t h = 2166136261u;
    for (; *s; s++)
        h = (h ^ (uint8_t)*s) * 16777619u;
    return h;
}

static uit_items_t *items_of(uit_t *e)
{
    if (!e->items && (e->items = UIT_MALLOC(sizeof *e->items))) {
        memset(e->items, 0, sizeof *e->items);
        e->items->lift = -1;
    }
    return e->items;
}

// Node `k`'s grid as the store keeps it, made where it has none yet.
static uit_grid_t *grid_of(uit_t *e, int k, int make)
{
    uit_items_t *it = make ? items_of(e) : e->items;
    if (!it)
        return NULL;
    uint32_t h = key_hash(uit_str(e, e->nodes[k].key));
    for (int i = 0; i < it->n; i++)
        if (it->g[i].key == h)
            return &it->g[i];
    if (!make || it->n == UIT_GRIDS)
        return NULL;
    uit_grid_t *g = &it->g[it->n++];
    memset(g, 0, sizeof *g);
    g->key = h;
    g->node = -1;
    return g;
}

int uit_items_cell(uit_t *e, int k, int i, int *count)
{
    const uit_node_t *N = &e->nodes[k];
    *count = 0;
    if (i < 0 || N->slot < 0 || i >= e->slots[N->slot].nrows)
        return -1;
    const char *t = uit_get_cell(e, N->slot, i, N->cur), *n = uit_get_cell(e, N->slot, i, N->mark);
    *count = n ? (int)strtol(n, NULL, 10) : 0;
    return t ? (int)strtol(t, NULL, 10) : -1;
}

void uit_items_frame(uit_t *e)
{
    uit_items_t *it = e->items;
    for (int i = 0; it && i < it->n; i++)
        it->g[i].node = -1;
}

const uit_grid_t *uit_items_at(uit_t *e, int k, int x, int y)
{
    uit_grid_t *g = grid_of(e, k, 1);
    if (g) {
        g->node = (int16_t)k;
        g->x = (int16_t)x;
        g->y = (int16_t)y;
        int n = e->nodes[k].btn * e->nodes[k].nbtn;
        if (g->cur >= n)
            g->cur = (int16_t)(n - 1);
    }
    return g;
}

// The cell of drawn grid `g` at (x, y), else -1.
static int cell_at(const uit_t *e, const uit_grid_t *g, int x, int y)
{
    if (g->node < 0)
        return -1;
    const uit_node_t *N = &e->nodes[g->node];
    int side = CELL * e->fs, dx = x - g->x, dy = y - g->y;
    if (dx < 0 || dy < 0 || dx / side >= N->btn || dy / side >= N->nbtn)
        return -1;
    return dy / side * N->btn + dx / side;
}

// The item lifted dropped on cell `k` of grid `g`: the move= action owed, with the two cells.
static void drop(uit_t *e, uit_grid_t *g, int k)
{
    uit_items_t *it = e->items;
    uit_grid_t *from = &it->g[it->lift];
    int was = it->cell;
    it->lift = -1;
    it->drag = 0;
    if ((from == g && was == k) || from->node < 0)
        return;
    int a = e->nodes[g->node].changed;
    if (a < 0)
        a = e->nodes[from->node].changed;
    if (a < 0 || !uit_act_can(e, a, -1, -1))
        return;
    uit_buf_t b = {0};
    uit_buf_printf(&b, "items '%s'\x02%s\x02%s", uit_str(e, e->nodes[g->node].key),
                   uit_str(e, e->nodes[from->node].key), uit_str(e, e->nodes[g->node].key));
    uit_event(e, UIT_EV_CELLS, a, was, k, b.p, b.n);
    uit_buf_free(&b);
}

static void grow_box(const uit_t *e, const uit_grid_t *g, int k, int32_t box[4])
{
    int side = CELL * e->fs, cols = e->nodes[g->node].btn;
    int32_t x0 = g->x + k % cols * side, y0 = g->y + k / cols * side - RAISED * e->fs;
    int32_t x1 = x0 + side, y1 = y0 + side + RAISED * e->fs;
    if (box[2] <= box[0]) {
        box[0] = x0, box[1] = y0, box[2] = x1, box[3] = y1;
        return;
    }
    box[0] = x0 < box[0] ? x0 : box[0];
    box[1] = y0 < box[1] ? y0 : box[1];
    box[2] = x1 > box[2] ? x1 : box[2];
    box[3] = y1 > box[3] ? y1 : box[3];
}

int uit_items_keys(uit_t *e, int dx, int dy, int confirm, int32_t box[4])
{
    memset(box, 0, 4 * sizeof *box);
    if (!e->items || (!dx && !dy && !confirm) || !e->has_focused || e->focused.gen != e->gen
        || e->focused.kind != UIT_ITEMS || uit_dialog(e) >= 0)
        return 0;
    uit_items_t *it = e->items;
    uit_grid_t *g = grid_of(e, e->focused.node, 0);
    if (!g || g->node < 0)
        return 0;
    const uit_node_t *N = &e->nodes[g->node];
    int cols = N->btn, rows = N->nbtn, x = g->cur % cols, y = g->cur / cols, n;
    if (confirm) {
        if (it->lift >= 0)
            drop(e, g, g->cur);
        else if (uit_items_cell(e, g->node, g->cur, &n) >= 0)
            it->lift = (int8_t)(g - it->g), it->cell = g->cur, it->drag = 0;
        return 1;
    }
    x += dx, y += dy;
    if (x < 0 || x >= cols || y < 0 || y >= rows)
        return 0;                       // past its edge: focus goes on
    grow_box(e, g, g->cur, box);
    g->cur = (int16_t)(y * cols + x);
    grow_box(e, g, g->cur, box);
    return 1;
}

int uit_items_point(uit_t *e, int x, int y, int press, int down)
{
    uit_items_t *it = e->items;
    if (!it)
        return 0;
    if (press && !it->drag && uit_dialog(e) < 0) {
        int n;
        for (int i = 0; i < it->n; i++) {
            int k = cell_at(e, &it->g[i], x, y);
            if (k < 0 || uit_items_cell(e, it->g[i].node, k, &n) < 0)
                continue;
            it->lift = (int8_t)i, it->cell = (int16_t)k, it->drag = 1;
            it->px = (int16_t)x, it->py = (int16_t)y;
            return 1;
        }
        return 0;
    }
    if (!it->drag)
        return 0;
    if (down) {
        it->px = (int16_t)x, it->py = (int16_t)y;
    } else {                            // let go where it last was: a pointer that is up may have no place
        for (int i = 0; i < it->n; i++) {
            int k = cell_at(e, &it->g[i], it->px, it->py);
            if (k >= 0) {
                drop(e, &it->g[i], k);
                return 1;
            }
        }
        it->lift = -1;                  // let go off every grid: it goes back
        it->drag = 0;
    }
    return 1;
}

int uit_items_back(uit_t *e)
{
    if (!e->items || e->items->lift < 0)
        return 0;
    e->items->lift = -1;
    e->items->drag = 0;
    return 1;
}

int uit_page_game(uit_t *e, int32_t out[6])
{
    static const char *const NAMES[] = {"world", "back", "rect"};
    memset(out, 0, 6 * sizeof *out);
    out[1] = 1;
    if (!e->nnodes)
        return 0;
    for (int p = e->nodes[0].props; p != (int)UIT_NONE; p = e->props[p].next) {
        const char *nm = uit_str(e, e->props[p].name), *v = uit_str(e, e->props[p].src);
        if (!strcmp(nm, NAMES[0]))
            out[0] = !strcmp(v, "run");
        else if (!strcmp(nm, NAMES[1]))
            out[1] = strcmp(v, "False") != 0;
        else if (!strcmp(nm, NAMES[2]))
            for (int i = 2; i < 6; i++) {
                char *end;
                out[i] = (int32_t)strtol(v, &end, 10);
                v = end;
            }
    }
    return 1;
}

static uint32_t mix(uint32_t h, const void *p, size_t n)
{
    for (const uint8_t *b = p; n; n--)
        h = (h ^ *b++) * 16777619u;
    return h;
}

static uint32_t mix_int(uint32_t h, int32_t v)
{
    uint8_t b[4] = {(uint8_t)v, (uint8_t)(v >> 8), (uint8_t)(v >> 16), (uint8_t)(v >> 24)};
    return mix(h, b, 4);
}

uint32_t uit_digest(const uit_t *e, uint32_t h)
{
    // the slots in their names' order, which no front's declaring order moves
    for (int prev = -1, n = 0; n < e->nslots; n++) {
        int at = -1;
        for (int i = 0; i < e->nslots; i++) {
            const char *nm = uit_str(e, e->slots[i].name);
            if ((prev < 0 || strcmp(nm, uit_str(e, e->slots[prev].name)) > 0)
                && (at < 0 || strcmp(nm, uit_str(e, e->slots[at].name)) < 0))
                at = i;
        }
        if (at < 0)
            break;
        prev = at;
        const uit_slot_t *S = &e->slots[at];
        h = mix_int(h, S->absent);
        if (S->type == UIT_MODEL)
            h = mix(mix_int(h, S->nrows), S->cells, S->cells ? S->cells_n : 0);
        else if (S->type == UIT_TEXT)
            h = mix(h, S->s, S->s ? S->sn : 0);
        else if (S->type == UIT_NUM)
            h = mix(h, &S->f, sizeof S->f);
        else if (S->type == UIT_ENUM || S->type == UIT_ROWOF)
            h = mix(h, S->s, S->s ? S->sn : 0);
        else
            h = mix_int(h, S->i);
    }
    h = mix(h, e->focus_key, strlen(e->focus_key));
    if (e->items) {
        const uit_items_t *it = e->items;
        h = mix_int(mix_int(h, it->lift), it->lift >= 0 ? it->cell : 0);
        for (int i = 0; i < it->n; i++)
            h = mix_int(mix_int(h, (int32_t)it->g[i].key), it->g[i].cur);
    }
    return h;
}
