// The picture body (moy_uitree.h's THE PICTURE BODY): an app's pictures found through the front,
// decoded, kept under a byte budget and drawn into the frame's canvas, for every front.

#include <stdio.h>
#include <string.h>

#include "moy_uitree_int.h"
#include "moy_canvas.h"
#include "moy_gfx_base.h"
#include "moy_gfx_kernels.h"
#include "moy_backdrop.h"
#include "moy_shape.h"
#include "moy_img.h"
#include "moy_png.h"
#include "moy_uitree_jpeg.h"
#include "moy_mem.h"

// The decoders are other modules': an image without one draws no picture of its kind.
#pragma weak moy_png_begin
#pragma weak moy_png_rows
#pragma weak moy_img_stream_size
#pragma weak moy_img_stream_head
#pragma weak moy_img_stream_cover_begin
#pragma weak moy_img_stream_cover_rows

#define DRAW_W_MAX 1024u        // the largest drawing a tile reads: the desk boards' (paint_doc.py)
#define DRAW_H_MAX 600u
#define STEP_WORK (512u * 1024u)    // a step's share of a drawing (moy_img.h's work): about 20 ms on a P4

enum { F_NONE = 0, F_COVER, F_LAYER, F_CLEAR, F_BMP, F_LENT, F_SHAPES };

typedef struct {
    char *s;                    // the picture's text, "kind:key"
    uint16_t n;
    uint8_t lent;               // a cart's cover: the lender's pixels
    int32_t gen;                // moves with its pixels: its source's changes, a lent picture's takes
    int32_t fail_gen;           // the gen it failed at, -1 none
    int64_t none_gen;           // lent: the lender's gen when it had none, -1 none
    uint8_t on;                 // the pages it shows on, a bit each (uit_pics_note)
} pic_t;

// What lies under a drawing's shapes from `first` on, as a picture of the place they come to (x0, y0, x1, y1).
typedef struct {
    uint16_t *px;
    int16_t first;              // 0 not known, -1 no such shape or no room
    int16_t r[4];
} under_t;

typedef struct {
    int16_t pic;
    int16_t w, h;               // the size it is asked at
    uint8_t form;               // F_NONE where none is held
    uint8_t seen;               // the frame drew it
    uint8_t refused;            // the pictures in view fill the budget
    uint8_t tried;              // no memory for it once: the caches made room, or could not
    uint8_t stays;              // the shown page's, while the frames are peeks at the one beside it
    uint32_t owed;              // 0, else its place in the owed order
    int16_t pw, ph;             // the pixels' size
    uint16_t *px;
    uint8_t *file;              // F_SHAPES: the drawing the pixels are of, `nfile` bytes
    uint32_t nfile;
    uint8_t moves;              // ...and holds moves: its pixels stand at `ms` of the pictures' time
    uint32_t ms;
    uint32_t born;              // the pictures' time its eases began at
    uint8_t *cells;             // a move's: which CELLs of it show on the canvas as they are (CELL_*)
    mg_placed_t *placed;        // ...and where its shapes stand at `ms`, `nplaced` of them (0: not known)
    int16_t nplaced;
    uint8_t ahead;              // ...and, behind those, where they stand at `now_ms`
    uint32_t now_ms;
    uint8_t behind;             // its pixels are still of the file before: the drift brings them on
    under_t under[2];           // what lies under the shapes that move quickly, and under those that ease
    uint8_t late;               // ...which they have left
    uint8_t moved;              // its source moved, its pixels shown until they follow
    uint8_t nat;                // the places it shows at (255 at most, 0 none known), what they
    uint8_t fresh;              // span (x0, y0, x1, y1), and whether this frame drew them
    int16_t at[4];
    int16_t from[2];            // ...the last of them's corner, and whether it was drawn at its size
    uint8_t whole;
    uint32_t bytes;
    uint32_t tick;              // the last draw (the least recent let go first)
} ent_t;

#define CELL 16
#define LOOSE 24
#define UNDER_MORE 16            // the pixels a kept picture grows by past what outgrew it
enum { CELL_UNKNOWN = 0, CELL_BARE, CELL_COVERED };

typedef struct {
    const uint8_t *p;
    size_t n, at;
} mem_rd_t;

// A drawing whose decode takes more steps than one: the entry it is for, and what it has.
typedef struct {
    int16_t pic, w, h;
    int32_t gen;                // its source's as it was read
    int16_t pw, ph;
    uint8_t *raw;               // the file: the reader holds `rd`, and `rd` this
    mem_rd_t rd;
    void *st;                   // the reader's state, NULL where no job is under way
    uint8_t *row, *idx;
} job_t;

// Made at the first picture a card asks for: an engine whose pages show none holds none of it.
typedef struct uit_pics {
    uint32_t used;
    pic_t *pics;
    int npics, cpics;
    ent_t *ents;
    int nents, cents;
    int16_t (*wh)[2];           // a node's unfocused tile's size as it last drew, -1 none
    int nwh;
    uint32_t seq, tick;
    uint32_t refused_view;      // the view the refusals were made in
    int beside;                 // the last frame was a peek (UIT_F_PEEK)
    uit_besides_t *besides;
    int32_t stats[4];
    job_t job;
    uint32_t ms;                // the time the moves of the drawings that show are at
    int16_t loose[LOOSE][4];    // where a picture moved that shows on the canvas as it is: the place
    int nloose;                 // on the canvas, copied there without the page's walk
} pics_t;

#define PICS_BESIDE (128u * 1024u)      // what a decode holds beside its picture

// MOY64 in the wire order, into pal.
static void palette(uint16_t pal[64])
{
    for (int i = 0; i < 64; i++) {
        const uint8_t *c = &moy_palette_default[i * 3];
        pal[i] = moy_gfx_order((uint16_t)((c[0] >> 3) << 11 | (c[1] >> 2) << 5 | c[2] >> 3));
    }
}

static int fdiv2(int v)
{
    return v >= 0 ? v / 2 : -((1 - v) / 2);
}

// -- the tables -------------------------------------------------------------------------

static int pic_find(pics_t *P, const char *s, size_t n, int add)
{
    for (int i = 0; i < P->npics; i++)
        if (P->pics[i].n == n && !memcmp(P->pics[i].s, s, n))
            return i;
    if (!add || n > 0xffff)
        return -1;
    if (P->npics == P->cpics) {
        int c = P->cpics ? P->cpics * 2 : 8;
        pic_t *g = UIT_REALLOC(P->pics, (size_t)c * sizeof *g);
        if (!g)
            return -1;
        P->pics = g, P->cpics = c;
    }
    char *t = UIT_MALLOC(n + 1);
    if (!t)
        return -1;
    memcpy(t, s, n);
    t[n] = 0;
    pic_t *p = &P->pics[P->npics];
    p->s = t, p->n = (uint16_t)n;
    p->lent = n >= 5 && !memcmp(s, "cart:", 5);
    p->gen = 0, p->fail_gen = -1, p->none_gen = -1;
    return P->npics++;
}

static ent_t *ent_find(pics_t *P, int pi, int w, int h)
{
    for (int i = 0; i < P->nents; i++) {
        ent_t *E = &P->ents[i];
        if (E->pic == pi && E->w == w && E->h == h)
            return E;
    }
    return NULL;
}

static ent_t *ent_add(pics_t *P, int pi, int w, int h)
{
    ent_t *E = ent_find(P, pi, w, h);
    if (E)
        return E;
    if (P->nents == P->cents) {
        int c = P->cents ? P->cents * 2 : 16;
        ent_t *g = UIT_REALLOC(P->ents, (size_t)c * sizeof *g);
        if (!g)
            return NULL;
        P->ents = g, P->cents = c;
    }
    E = &P->ents[P->nents++];
    memset(E, 0, sizeof *E);
    E->pic = (int16_t)pi, E->w = (int16_t)w, E->h = (int16_t)h;
    return E;
}

static int living(const ent_t *E)
{
    return E->moves && E->nat && E->form == F_SHAPES;
}

static void under_go(ent_t *E, int i)
{
    if (E->under[i].px)
        UIT_FREE(E->under[i].px);
    memset(&E->under[i], 0, sizeof E->under[i]);
}

static void let_go(pics_t *P, ent_t *E)
{
    if (E->px)
        UIT_FREE(E->px);
    if (E->file)
        UIT_FREE(E->file);
    if (E->cells)
        UIT_FREE(E->cells);
    if (E->placed)
        UIT_FREE(E->placed);
    under_go(E, 0);
    under_go(E, 1);
    E->cells = NULL, E->placed = NULL, E->nplaced = 0, E->ahead = 0, E->behind = 0, E->moves = 0, E->late = 0;
    E->file = NULL, E->nfile = 0, E->moved = 0;
    P->used -= E->bytes;
    E->px = NULL, E->bytes = 0, E->form = F_NONE;
}

static int held_count(const pics_t *P)
{
    int n = 0;
    for (int i = 0; i < P->nents; i++)
        n += P->ents[i].form != F_NONE && P->ents[i].form != F_LENT;
    return n;
}

// -- the lender -------------------------------------------------------------------------

// A lent picture's pixels now (its size into E), else NULL: the lender let them go.
static const uint16_t *lent_px(uit_t *e, ent_t *E)
{
    pics_t *P = e->pics;
    pic_t *p = &P->pics[E->pic];
    uit_pic_src_t s;
    memset(&s, 0, sizeof s);
    e->pics_src(e->pics_ud, p->s, p->n, E->w, E->h, 1, &s);
    if (s.form != UIT_PIC_LENT || !s.p || s.w <= 0 || s.h <= 0)
        return NULL;
    E->pw = (int16_t)s.w, E->ph = (int16_t)s.h;
    return (const uint16_t *)s.p;
}

// -- the frame's side -------------------------------------------------------------------

// A frame begins: nothing seen or owed; a picture neither held nor refused forgotten. A peek's keeps
// what the shown page has, which is drawn again after it.
static void pics_begin(pics_t *P, int beside)
{
    int k = 0;
    for (int i = 0; i < P->nents; i++) {
        ent_t *E = &P->ents[i];
        if (!beside || !P->beside)
            E->stays = beside && (E->seen || E->nat);
        E->seen = 0, E->owed = 0, E->fresh = 0;
        if (E->form != F_NONE || E->refused || E->nat)
            P->ents[k++] = *E;
    }
    P->nents = k;
    P->beside = beside;
}

static void owe(pics_t *P, ent_t *E)
{
    if (!E->owed)
        E->owed = ++P->seq;
}

// Picture pi at w x h as a frame draws it: the entry that holds it (its pixels in *px), else NULL
// and it is owed.
static ent_t *peek(uit_t *e, int pi, int w, int h, const uint16_t **px)
{
    pics_t *P = e->pics;
    pic_t *p = &P->pics[pi];
    ent_t *E = ent_add(P, pi, w, h);
    if (!E)
        return NULL;
    E->seen = 1;
    if (p->lent) {
        if (E->form == F_LENT) {
            const uint16_t *got = lent_px(e, E);
            if (got) {
                *px = got;
                return E;
            }
            E->form = F_NONE;
        }
        if (p->none_gen != (int64_t)e->pics_lender)
            owe(P, E);
        return NULL;
    }
    if (E->form != F_NONE) {
        E->tick = ++P->tick;
        *px = E->px;
        if (E->moved && p->fail_gen != p->gen)
            owe(P, E);
        return E;
    }
    if (p->fail_gen != p->gen)
        owe(P, E);
    return NULL;
}

static int shown(uit_t *e, int pi, int w, int h)
{
    ent_t *E = ent_find(e->pics, pi, w, h);
    if (!E || E->form == F_NONE)
        return 0;
    return E->form != F_LENT || lent_px(e, E) != NULL;
}

// The picture held in E drawn over (x, y, w, h) of the frame's canvas, clipped to clip (x, y, w, h),
// its corners rounded to rad where it is a cover.
static void draw(uit_t *e, const ent_t *E, const uint16_t *src, const int32_t *r, const int32_t *clip)
{
    const moy_ui_sink_t *s = e->sink;
    if (!s || !src)
        return;
    moy_canvas_row_t *row = (moy_canvas_row_t *)s->dst;
    const int32_t *st = row->st;
    int dw = (int)st[MOY_ST_W];
    if (dw <= 0 || !row->px)
        return;
    int dh = (int)(row->cap / (uint32_t)dw);
    int cam_x = (int)st[MOY_ST_CAM_X], cam_y = (int)st[MOY_ST_CAM_Y];
    int cx0 = clip[0] - cam_x, cy0 = clip[1] - cam_y;
    int cx1 = cx0 + clip[2], cy1 = cy0 + clip[3];
    cx0 = cx0 > st[MOY_ST_CX0] ? cx0 : (int)st[MOY_ST_CX0];
    cy0 = cy0 > st[MOY_ST_CY0] ? cy0 : (int)st[MOY_ST_CY0];
    cx1 = cx1 < st[MOY_ST_CX1] ? cx1 : (int)st[MOY_ST_CX1];
    cy1 = cy1 < st[MOY_ST_CY1] ? cy1 : (int)st[MOY_ST_CY1];
    if (cx0 >= cx1 || cy0 >= cy1)
        return;
    int x = r[0], y = r[1], w = r[2], h = r[3], rad = r[9];
    int pw = E->pw, ph = E->ph;
    size_t scap = (size_t)pw * (size_t)ph;
    const moy_ui_depth_t *dp = moy_ui_depth();
    int stepped = rad && dp && dp->stepped;
    switch (E->form) {
    case F_COVER:
    case F_LENT:
        mg_cover(row->px, row->cap, dw, x, y, w, h, src, scap, pw, 0, 0, pw, ph, rad, stepped,
                 cam_x, cam_y, cx0, cy0, cx1, cy1);
        break;
    case F_LAYER:
    case F_SHAPES:
        mg_blit565_resize(row->px, row->cap, dw, dh, x - cam_x, y - cam_y, w, h, src, scap, pw, ph,
                          cx0, cy0, cx1, cy1);
        break;
    case F_CLEAR:               // its corner's colour left out: the tile under it shows there
        mg_blit565(row->px, row->cap, dw, dh, x + fdiv2(w - pw) - cam_x, y + fdiv2(h - ph) - cam_y,
                   src, scap, pw, ph, src[0], cx0, cy0, cx1, cy1);
        break;
    case F_BMP:                 // a drawing: centred in its tile at its own aspect
        mg_cover(row->px, row->cap, dw, x + fdiv2(w - pw), y + fdiv2(h - ph), pw, ph, src, scap, pw,
                 0, 0, pw, ph, 0, 0, cam_x, cam_y, cx0, cy0, cx1, cy1);
        break;
    }
    if (E->form == F_COVER || E->form == F_LENT) {   // a drawing keeps its colours
        const int32_t in[4] = {cx0 + cam_x, cy0 + cam_y, cx1 - cx0, cy1 - cy0};
        moy_ui_picture_dim(s, (moy_ui_box_t){(int16_t)x, (int16_t)y, (int16_t)w, (int16_t)h}, rad, in);
    }
}

// The node's size it decodes at (moy_uitree.h's uit_pic_fn): NULL where it never drew.
static int16_t *node_wh(pics_t *P, int node, int grow)
{
    if (node < 0)
        return NULL;
    if (node >= P->nwh) {
        if (!grow)
            return NULL;
        int c = node + 16;
        int16_t (*g)[2] = UIT_REALLOC(P->wh, (size_t)c * sizeof *g);
        if (!g)
            return NULL;
        for (int i = P->nwh; i < c; i++)
            g[i][0] = g[i][1] = -1;
        P->wh = g, P->nwh = c;
    }
    return P->wh[node];
}

static pics_t *made(uit_t *e)
{
    if (!e->pics && e->pics_src) {
        e->pics = UIT_MALLOC(sizeof(pics_t));
        if (e->pics)
            memset(e->pics, 0, sizeof(pics_t));
    }
    return e->pics;
}

// The frame drew (or owes) E at r, the part of it in r's clip.
static void place(ent_t *E, const int32_t *r)
{
    if (!E)
        return;
    int32_t x0 = r[0] > r[4] ? r[0] : r[4], y0 = r[1] > r[5] ? r[1] : r[5];
    int32_t x1 = r[0] + r[2] < r[4] + r[6] ? r[0] + r[2] : r[4] + r[6];
    int32_t y1 = r[1] + r[3] < r[5] + r[7] ? r[1] + r[3] : r[5] + r[7];
    if (x0 >= x1 || y0 >= y1)
        return;
    int16_t *at = E->at;
    if (!E->fresh)
        E->nat = 0, E->fresh = 1;
    if (!E->nat)
        at[0] = (int16_t)x0, at[1] = (int16_t)y0, at[2] = (int16_t)x1, at[3] = (int16_t)y1;
    else
        at[0] = (int16_t)(x0 < at[0] ? x0 : at[0]), at[1] = (int16_t)(y0 < at[1] ? y0 : at[1]),
        at[2] = (int16_t)(x1 > at[2] ? x1 : at[2]), at[3] = (int16_t)(y1 > at[3] ? y1 : at[3]);
    if (!E->nat || E->from[0] != r[0] || E->from[1] != r[1])        // (one place, drawn in pieces, is one)
        E->nat += E->nat < 255;
    E->from[0] = (int16_t)r[0], E->from[1] = (int16_t)r[1];
    E->whole = r[2] == E->w && r[3] == E->h;
}

// Whether `box` of E shows on the canvas as E has it, nothing over it: each cell it meets that no
// one looked at since the page was walked there is looked at, where the canvas `on` holds E as it is.
static int bare(uit_t *e, ent_t *E, const int box[4], int on)
{
    if (!E->cells || !E->whole || E->nat != 1)
        return 0;
    const moy_canvas_row_t *row = on ? (const moy_canvas_row_t *)e->sink->dst : NULL;
    on = on && row->px;
    const int cols = (E->pw + CELL - 1) / CELL, dw = on ? (int)row->st[MOY_ST_W] : 0;
    const int ox = on ? E->from[0] - (int)row->st[MOY_ST_CAM_X] : 0;
    const int oy = on ? E->from[1] - (int)row->st[MOY_ST_CAM_Y] : 0, dh = dw > 0 ? (int)(row->cap / (uint32_t)dw) : 0;
    for (int cy = box[1] / CELL; cy * CELL < box[3]; cy++)
        for (int cx = box[0] / CELL; cx * CELL < box[2]; cx++) {
            uint8_t *c = &E->cells[cy * cols + cx];
            if (*c == CELL_UNKNOWN && on) {
                int x0 = cx * CELL, y0 = cy * CELL, x1 = x0 + CELL, y1 = y0 + CELL;
                x1 = x1 < E->pw ? x1 : E->pw, y1 = y1 < E->ph ? y1 : E->ph;
                *c = CELL_BARE;
                if (ox + x0 < 0 || ox + x1 > dw || oy + y0 < 0 || oy + y1 > dh)
                    *c = CELL_COVERED;
                for (int y = y0; y < y1 && *c == CELL_BARE; y++)
                    if (memcmp(row->px + (size_t)(oy + y) * (size_t)dw + (size_t)(ox + x0),
                               E->px + (size_t)y * (size_t)E->pw + (size_t)x0, (size_t)(x1 - x0) * 2u))
                        *c = CELL_COVERED;
            }
            if (*c != CELL_BARE)
                return 0;
        }
    return 1;
}

// Room for E's cells, all unknown: a drawing that holds moves has them.
static void cells_new(ent_t *E)
{
    size_t n = (size_t)((E->pw + CELL - 1) / CELL) * (size_t)((E->ph + CELL - 1) / CELL);
    if (E->moves && !E->cells)
        E->cells = UIT_MALLOC(n);
    if (E->cells)
        memset(E->cells, CELL_UNKNOWN, n);
}

// The page was drawn within `clip` of the canvas (x0, y0, x1, y1): what shows there is looked at again.
static void cells_drop(const uit_t *e, ent_t *E, const int32_t clip[4])
{
    const int32_t *st = ((const moy_canvas_row_t *)e->sink->dst)->st;
    const int cols = (E->pw + CELL - 1) / CELL, rows = (E->ph + CELL - 1) / CELL;
    const int ox = E->from[0] - (int)st[MOY_ST_CAM_X], oy = E->from[1] - (int)st[MOY_ST_CAM_Y];
    for (int cy = 0; cy < rows; cy++)
        for (int cx = 0; cx < cols; cx++)
            if (ox + cx * CELL < clip[2] && ox + (cx + 1) * CELL > clip[0]
                && oy + cy * CELL < clip[3] && oy + (cy + 1) * CELL > clip[1])
                E->cells[cy * cols + cx] = CELL_UNKNOWN;
}

// E's pixels moved, inside `box` of it (x0, y0, x1, y1, NULL all of it): the page's next frame
// draws where they lie, and the page whole where that isn't known.
static void moved_at(uit_t *e, const ent_t *E, const int *box)
{
    if (!E->nat) {
        uit_pics_moved(e);
        return;
    }
    int16_t b[4];
    memcpy(b, E->at, sizeof b);
    if (box && E->nat == 1 && E->whole) {
        int x0 = E->from[0] + box[0], y0 = E->from[1] + box[1], x1 = E->from[0] + box[2], y1 = E->from[1] + box[3];
        b[0] = (int16_t)(x0 > b[0] ? x0 : b[0]), b[1] = (int16_t)(y0 > b[1] ? y0 : b[1]);
        b[2] = (int16_t)(x1 < b[2] ? x1 : b[2]), b[3] = (int16_t)(y1 < b[3] ? y1 : b[3]);
        if (b[0] >= b[2] || b[1] >= b[3])
            return;                         // what moved lies out of the page's view
        pics_t *P = e->pics;
        if (P->nloose < LOOSE && bare(e, (ent_t *)E, box, 0)) {
            memcpy(P->loose[P->nloose++], b, sizeof b);
            return;
        }
    }
    int16_t *s = e->spot;
    if (!e->spotted)
        memcpy(s, b, sizeof b);
    else
        s[0] = b[0] < s[0] ? b[0] : s[0], s[1] = b[1] < s[1] ? b[1] : s[1],
        s[2] = b[2] > s[2] ? b[2] : s[2], s[3] = b[3] > s[3] ? b[3] : s[3];
    e->spotted = 1;
}

static int pics_fn(void *ud, int node, const char *pic, size_t n, const int32_t *r)
{
    uit_t *e = (uit_t *)ud;
    pics_t *P = made(e);
    if (!P)
        return 0;
    int pi = pic_find(P, pic, n, 1);
    if (pi < 0)
        return 0;
    int16_t *wh = node_wh(P, node, r != NULL);
    if (!r)
        return wh && wh[0] >= 0 && shown(e, pi, wh[0], wh[1]) ? P->pics[pi].gen + 1 : 0;
    if (wh) {
        if (r[8] & 2) {
            if (wh[0] != r[10] || wh[1] != r[11])
                wh[0] = (int16_t)r[10], wh[1] = (int16_t)r[11];
        } else if (!r[8] && (wh[0] != r[2] || wh[1] != r[3])) {
            wh[0] = (int16_t)r[2], wh[1] = (int16_t)r[3];
        }
    }
    int qw = wh && wh[0] >= 0 ? wh[0] : r[2], qh = wh && wh[0] >= 0 ? wh[1] : r[3];
    const uint16_t *px = NULL;
    ent_t *E = peek(e, pi, qw, qh, &px);
    place(ent_find(P, pi, qw, qh), r);
    if (!E)
        return 0;
    draw(e, E, px, r, r + 4);
    return 1;
}

// -- decoding ---------------------------------------------------------------------------

static int mem_read(void *ctx, uint8_t *buf, size_t n)
{
    mem_rd_t *m = (mem_rd_t *)ctx;
    if (!buf) {
        m->at = 0;
        return 0;
    }
    size_t k = m->n - m->at < n ? m->n - m->at : n;
    memcpy(buf, m->p + m->at, k);
    m->at += k;
    return (int)k;
}

// The letterbox: a pw x ph picture's size standing whole in a w x h tile.
static void letterbox(int pw, int ph, int *w, int *h)
{
    int fw = *w, fh = (int)((int64_t)ph * *w / pw);
    if (fh > *h)
        fw = (int)((int64_t)pw * *h / ph), fh = *h;
    *w = fw > 1 ? fw : 1, *h = fh > 1 ? fh : 1;
}

// A sw x sh picture of indices cover-sampled into dst (dw x dh): moy_img_stream_cover's formula.
static void cover_idx(const uint8_t *src, int sw, int sh, uint8_t *dst, int dw, int dh)
{
    uint32_t w = (uint32_t)sw, h = (uint32_t)sh, cw, ch, sx0, sy0;
    if ((uint64_t)w * (uint32_t)dh > (uint64_t)h * (uint32_t)dw) {
        ch = h, cw = (uint32_t)((uint64_t)h * (uint32_t)dw / (uint32_t)dh), cw = cw ? cw : 1u;
        sx0 = (w - cw) / 2u, sy0 = 0;
    } else {
        cw = w, ch = (uint32_t)((uint64_t)w * (uint32_t)dh / (uint32_t)dw), ch = ch ? ch : 1u;
        sx0 = 0, sy0 = (h - ch) / 2u;
    }
    for (int y = 0; y < dh; y++) {
        const uint8_t *row = src + (size_t)(sy0 + (uint32_t)((uint64_t)(uint32_t)y * ch / (uint32_t)dh)) * w + sx0;
        for (int x = 0; x < dw; x++)
            dst[(size_t)y * (size_t)dw + (size_t)x] = row[(uint64_t)(uint32_t)x * cw / (uint32_t)dw];
    }
}

// Indices baked to RGB565 in the console palette: the pixels, or NULL with no memory.
static uint16_t *bake(const uint8_t *idx, size_t n)
{
    uint16_t *px = UIT_MALLOC(n ? n * 2 : 2);
    if (!px)
        return NULL;
    uint16_t pal[64];
    palette(pal);
    for (size_t i = 0; i < n; i++)
        px[i] = idx[i] < 64 ? pal[idx[i]] : 0;
    return px;
}

enum { D_OK = 0, D_FAIL = 1, D_ROOM = 2, D_MORE = 3 };

static int decode_png(ent_t *E, const uint8_t *raw, size_t n, char *why, size_t wn)
{
    int side = MOY_PNG_SIDE, big = E->w > E->h ? E->w : E->h;
    while (side / 2 >= big && MOY_PNG_SIDE / (side / 2) <= 8)
        side /= 2;
    if (!moy_png_begin || !moy_png_rows) {
        snprintf(why, wn, "not a cover PNG");
        return D_FAIL;
    }
    void *work = UIT_MALLOC(MOY_PNG_WORK);
    size_t out_n = (size_t)side * (size_t)side * 2u;
    uint16_t *out = UIT_MALLOC(out_n);
    int rc = D_ROOM;
    if (work && out) {
        int fmt = moy_gfx_swapped ? MOY_PNG_RGB565_SW : MOY_PNG_RGB565;
        rc = moy_png_begin(work, MOY_PNG_WORK, raw, n, MOY_PNG_SIDE / side, fmt, NULL, 0) == 1 &&
             moy_png_rows(work, raw, n, (uint8_t *)out, out_n, side) == 1 ? D_OK : D_FAIL;
        if (rc == D_FAIL)
            snprintf(why, wn, "not a cover PNG");
    }
    UIT_FREE(work);
    if (rc != D_OK) {
        UIT_FREE(out);
        return rc;
    }
    E->form = F_COVER, E->pw = E->ph = (int16_t)side, E->px = out, E->bytes = (uint32_t)out_n;
    return D_OK;
}

static void job_drop(pics_t *P)
{
    job_t *J = &P->job;
    UIT_FREE(J->raw);
    UIT_FREE(J->st);
    UIT_FREE(J->row);
    UIT_FREE(J->idx);
    memset(J, 0, sizeof *J);
}

// The drawing `raw` begun for E: D_MORE, its steps to come, or why there are none.
static int job_begin(pics_t *P, const ent_t *E, int pi, const uint8_t *raw, size_t n)
{
    job_t *J = &P->job;
    job_drop(P);
    if (!moy_img_stream_size || !moy_img_stream_head || !moy_img_stream_cover_begin || !moy_img_stream_cover_rows)
        return D_FAIL;
    J->raw = UIT_MALLOC(n ? n : 1);
    J->st = UIT_MALLOC(moy_img_stream_size());
    if (!J->raw || !J->st) {
        job_drop(P);
        return D_ROOM;
    }
    memcpy(J->raw, raw, n);
    J->rd = (mem_rd_t){J->raw, n, 0};
    uint32_t pw = 0, ph = 0;
    int w = E->w, h = E->h, rc = D_FAIL;
    if (moy_img_stream_head(J->st, mem_read, &J->rd, &pw, &ph) == MOY_IMG_OK && pw && ph && pw <= DRAW_W_MAX &&
        ph <= DRAW_H_MAX) {
        letterbox((int)pw, (int)ph, &w, &h);
        J->row = UIT_MALLOC(pw);
        J->idx = UIT_MALLOC((size_t)w * (size_t)h);
        if (!J->row || !J->idx)
            rc = D_ROOM;
        else if (moy_img_stream_cover_begin(J->st, (uint32_t)w, (uint32_t)h) == MOY_IMG_OK)
            rc = D_MORE;
    }
    if (rc != D_MORE) {
        job_drop(P);
        return rc;
    }
    J->pic = (int16_t)pi, J->w = E->w, J->h = E->h, J->gen = P->pics[pi].gen;
    J->pw = (int16_t)w, J->ph = (int16_t)h;
    return rc;
}

// The job's next step: D_MORE, or its picture in E.
static int job_step(pics_t *P, ent_t *E)
{
    job_t *J = &P->job;
    int got = moy_img_stream_cover_rows(J->st, J->row, J->idx, STEP_WORK), rc = D_FAIL;
    if (got == MOY_IMG_MORE)
        return D_MORE;
    if (got == MOY_IMG_OK) {
        size_t n = (size_t)J->pw * (size_t)J->ph;
        uint16_t *px = bake(J->idx, n);
        if (px) {
            E->form = F_BMP, E->pw = J->pw, E->ph = J->ph, E->px = px;
            E->bytes = (uint32_t)n * 2u;
        }
        rc = px ? D_OK : D_ROOM;
    }
    job_drop(P);
    return rc;
}

static int decode_idx(ent_t *E, const uint8_t *src, int sw, int sh)
{
    int w = E->w, h = E->h;
    letterbox(sw, sh, &w, &h);
    uint8_t *idx = UIT_MALLOC((size_t)w * (size_t)h);
    if (!idx)
        return D_ROOM;
    cover_idx(src, sw, sh, idx, w, h);
    uint16_t *px = bake(idx, (size_t)w * (size_t)h);
    UIT_FREE(idx);
    if (!px)
        return D_ROOM;
    E->form = F_BMP, E->pw = (int16_t)w, E->ph = (int16_t)h, E->px = px;
    E->bytes = (uint32_t)w * (uint32_t)h * 2u;
    return D_OK;
}

// E's shapes up to `to` as they stand at `p` into px, whose corner is E's (ox, oy), `stride` words a row,
// within `box`: over the last of its first `n` pictures of what lies under that holds all of the box.
static void lay(const ent_t *E, uint16_t *px, int stride, int ox, int oy, const mg_placed_t *p, int to, int n,
                const int box[4])
{
    int from = 0;
    for (int i = n - 1; i >= 0 && !from; i--) {
        const under_t *U = &E->under[i];
        const int16_t *r = U->r;
        if (!U->px || U->first > to || box[0] < r[0] || box[1] < r[1] || box[2] > r[2] || box[3] > r[3])
            continue;
        const int uw = r[2] - r[0];
        for (int y = box[1]; y < box[3]; y++)
            memcpy(px + (size_t)(y - oy) * (size_t)stride + (size_t)(box[0] - ox),
                   U->px + (size_t)(y - r[1]) * (size_t)uw + (size_t)(box[0] - r[0]), (size_t)(box[2] - box[0]) * 2u);
        from = U->first;
    }
    mg_drawing_at(px, stride, -ox, -oy, E->pw, E->ph, E->file, E->nfile, moy_gfx_order(1) != 1, p, from, to, box);
}

static void under_at(ent_t *E, int i, const mg_placed_t *p, const int box[4])
{
    const under_t *U = &E->under[i];
    const int16_t *r = U->r;
    const int b[4] = {box[0] > r[0] ? box[0] : r[0], box[1] > r[1] ? box[1] : r[1],
                      box[2] < r[2] ? box[2] : r[2], box[3] < r[3] ? box[3] : r[3]};
    if (b[0] < b[2] && b[1] < b[3])
        lay(E, U->px, r[2] - r[0], r[0], r[1], p, U->first, i, b);
}

// What lies under the shapes that move quickly, and under those that ease, as pictures of their own that
// follow what drifts in them: made where there are none and there is room for them.
static void under(ent_t *E, const mg_placed_t *was, const mg_placed_t *now)
{
    for (int i = 0; i < 2; i++) {
        under_t *U = &E->under[i];
        if (U->px) {
            int box[LOOSE][4], n = mg_drawing_drift(was, now, U->first, box, LOOSE);
            for (int k = 0; k < n; k++)
                under_at(E, i, now, box[k]);
            continue;
        }
        if (U->first < 0)
            continue;
        int r[4], first = mg_drawing_quick(E->file, E->nfile, E->pw, E->ph, E->nplaced, i, r);
        U->first = -1;
        if (first <= 0 || first >= E->nplaced || r[0] >= r[2] || r[1] >= r[3])
            continue;
        for (int k = 0; k < 4 && i && U->r[2]; k++) {   // (the poses before may have gone further...)
            const int d = k < 2 ? U->r[k] - r[k] : r[k] - U->r[k], far = k & 1 ? E->ph : E->pw;
            r[k] = U->r[k];
            if (d > 0)                          // ...and the next go on the way this one went
                r[k] += k < 2 ? -(d + UNDER_MORE) : d + UNDER_MORE;
            r[k] = r[k] < 0 ? 0 : r[k] > far ? far : r[k];
        }
        U->px = UIT_MALLOC((size_t)(r[2] - r[0]) * (size_t)(r[3] - r[1]) * 2u);
        if (!U->px)
            continue;
        U->first = (int16_t)first;
        for (int k = 0; k < 4; k++)
            U->r[k] = (int16_t)r[k];
        under_at(E, i, now, r);
    }
}

// Whether what lies under E's shapes stands in the new file: it is the same up to them, and they stay
// where its picture is.
static int under_holds(ent_t *E, int i, const uint8_t *raw, size_t n, size_t old, size_t at)
{
    under_t *U = &E->under[i];
    if (!U->px || E->nplaced <= U->first)
        return 0;
    size_t up = E->placed[U->first].k;
    up = old && old < up ? old : up;            // (an eased one: up to its ease)
    if (n <= up || memcmp(E->file, raw, up) || (up == old && at != old))
        return 0;
    int r[4];
    if (!i)
        return 1;
    if (mg_drawing_quick(raw, n, E->pw, E->ph, E->nplaced, 1, r) < U->first)
        return 0;
    if (r[0] >= U->r[0] && r[1] >= U->r[1] && r[2] <= U->r[2] && r[3] <= U->r[3])
        return 1;
    UIT_FREE(U->px);                    // made again, larger
    U->px = NULL, U->first = 0;
    return 0;
}

// Whether what lies under E's shapes can follow the new file, whose shapes are the old one's one for one: the
// same ones come after it, and they stay where its picture is.
static int under_follows(const ent_t *E, int i, const uint8_t *raw, size_t n)
{
    const under_t *U = &E->under[i];
    int r[4];
    return U->px && U->first > 0 && mg_drawing_quick(raw, n, E->pw, E->ph, E->nplaced, i, r) == U->first
        && r[0] >= U->r[0] && r[1] >= U->r[1] && r[2] <= U->r[2] && r[3] <= U->r[3];
}

// E's pixels within `box` as its shapes stand at `p`.
static void paint(ent_t *E, const mg_placed_t *p, const int box[4])
{
    lay(E, E->px, E->pw, 0, 0, p, E->nplaced, 2, box);
}

// A drawing (moy_backdrop.h). Into pixels E already holds of one (`moved`): where the two files
// differ, and nothing else. `box`: what of it was drawn.
static int decode_shapes(ent_t *E, const uint8_t *raw, size_t n, uint32_t ms, int box[4], char *why, size_t wn)
{
    int w = E->w, h = E->h, swap = moy_gfx_order(1) != 1;
    uint32_t nb = (uint32_t)w * (uint32_t)h * 2u;
    uint8_t *file = UIT_MALLOC(n);
    if (!file)
        return D_ROOM;
    memcpy(file, raw, n);
    uint16_t *px = E->px;
    if (!px)
        E->ms = ms;
    // its eases begin now, or go on where they are the same as before
    const size_t old = px ? mg_drawing_eases(E->file, E->nfile) : 0, at = mg_drawing_eases(raw, n);
    const uint32_t born = old && at && E->nfile - old == n - at && !memcmp(E->file + old, raw + at, n - at) ? E->born : ms;
    int holds[2] = {0, 0};
    if (px && living(E) && E->nplaced && at && at == old && n > at && !memcmp(E->file, raw, at)
        && mg_drawing_follow(E->file, E->nfile, E->placed, E->nplaced, raw, n, w, h, E->placed + MG_DRAWING_SHAPES)) {
        // only what eases is new: painted with what drifts, in the places that differ
        for (int i = 0; i < 2; i++) {
            holds[i] = under_holds(E, i, raw, n, old, at);
            if (!holds[i] && E->under[i].px)
                under_go(E, i);
        }
        memcpy(E->placed, E->placed + MG_DRAWING_SHAPES, (size_t)E->nplaced * sizeof *E->placed);
        UIT_FREE(E->file);
        E->file = file, E->nfile = (uint32_t)n, E->born = born;
        E->moved = E->ahead = 0, E->behind = E->late = 1;
        E->bytes = nb + (uint32_t)n;
        return D_OK;
    }
    if (!px || E->behind || !mg_drawing_moved(E->file, E->nfile, E->born, raw, n, born, w, h, E->ms, box))
        box[0] = box[1] = 0, box[2] = w, box[3] = h;
    if (!px)
        px = UIT_MALLOC(nb);
    if (!px) {
        UIT_FREE(file);
        return D_ROOM;
    }
    for (int i = 0; i < 2; i++)
        holds[i] = under_holds(E, i, raw, n, old, at);
    // where some of what stands is another, the pictures of it are painted again in those places alone
    mg_placed_t *was = E->placed ? E->placed + MG_DRAWING_SHAPES : NULL;
    int follows[2] = {0, 0};
    const int known = (E->under[0].px || E->under[1].px) && E->nplaced
        && mg_drawing_follow(E->file, E->nfile, E->placed, E->nplaced, raw, n, w, h, was);
    for (int i = 0; known && i < 2; i++)
        follows[i] = !holds[i] && under_follows(E, i, raw, n);
    const int same = holds[0] || holds[1] || follows[0] || follows[1], apart = known && !E->behind;
    int np = same ? mg_drawing_place(raw, n, w, h, E->ms, born, E->placed, MG_DRAWING_SHAPES) : 0;
    if (np < 0 || (!same && mg_drawing(px, w, h, raw, n, swap, E->ms, born, box[0], box[1], box[2], box[3]) < 0)) {
        snprintf(why, wn, "not a drawing of 1 to %d shapes", MG_DRAWING_SHAPES);
        UIT_FREE(file);
        if (px != E->px)
            UIT_FREE(px);
        return D_FAIL;
    }
    if (E->file)
        UIT_FREE(E->file);
    E->form = F_SHAPES, E->pw = (int16_t)w, E->ph = (int16_t)h, E->px = px, E->file = file;
    E->nfile = (uint32_t)n, E->moved = 0, E->born = born, E->ahead = 0, E->behind = 0;
    E->moves = (uint8_t)mg_drawing_moves(raw, n), E->nplaced = (int16_t)np;
    int places[LOOSE][4];
    for (int i = 0; i < 2; i++) {
        const int many = follows[i] ? mg_drawing_drift(was, E->placed, E->under[i].first, places, LOOSE) : 0;
        for (int k = 0; k < many; k++)
            under_at(E, i, E->placed, places[k]);
        if (!holds[i] && !follows[i] && (E->under[i].px || box[2] - box[0] == w || at != old))
            under_go(E, i);
    }
    const int many = same && apart ? mg_drawing_drift(was, E->placed, np, places, LOOSE) : 0;
    for (int k = 0; k < many; k++)
        paint(E, E->placed, places[k]);
    if (same && !apart)
        paint(E, E->placed, box);
    if (E->moves && !E->cells)
        cells_new(E);
    E->bytes = nb + (uint32_t)n;
    return D_OK;
}

// What the front answered for E, decoded into it: D_OK, D_FAIL (why), D_ROOM (no memory), or
// D_MORE, a drawing's first step taken.
static int decode(pics_t *P, ent_t *E, int pi, const uit_pic_src_t *s, char *why, size_t wn)
{
    switch (s->form) {
    case UIT_PIC_BYTES: {
        const uint8_t *raw = (const uint8_t *)s->p;
        if (raw && mg_is_drawing(raw, s->n))
            return decode_shapes(E, raw, s->n, P->ms, (int[4]){0}, why, wn);
        if (raw && s->n >= 8 && !memcmp(raw, "\x89PNG\r\n\x1a\n", 8))
            return decode_png(E, raw, s->n, why, wn);
        if (raw && uit_jpeg_is(raw, s->n)) {
            int rc = uit_jpeg(raw, s->n, E->w, E->h, &E->px, why, wn);
            if (rc == D_OK) {
                E->form = F_COVER, E->pw = E->w, E->ph = E->h;
                E->bytes = (uint32_t)E->w * (uint32_t)E->h * 2u;
            }
            return rc;
        }
        snprintf(why, wn, "not a picture");
        int rc = raw ? job_begin(P, E, pi, raw, s->n) : D_FAIL;
        return rc == D_MORE ? job_step(P, E) : rc;
    }
    case UIT_PIC_IDX:
        if (!s->p || s->w <= 0 || s->h <= 0) {
            snprintf(why, wn, "not a picture");
            return D_FAIL;
        }
        return decode_idx(E, (const uint8_t *)s->p, s->w, s->h);
    case UIT_PIC_RGB: {
        if (!s->p || s->w != E->w || s->h != E->h) {
            snprintf(why, wn, "not drawn at %dx%d", E->w, E->h);
            return D_FAIL;
        }
        size_t nb = (size_t)E->w * (size_t)E->h * 2u;
        uint16_t *px = UIT_MALLOC(nb);
        if (!px)
            return D_ROOM;
        memcpy(px, s->p, nb);
        E->form = s->clear ? F_CLEAR : F_LAYER, E->pw = E->w, E->ph = E->h, E->px = px;
        E->bytes = (uint32_t)nb;
        return D_OK;
    }
    default:
        snprintf(why, wn, "%s", s->why[0] ? s->why : "none");
        return D_FAIL;
    }
}

// -- the idle side ----------------------------------------------------------------------

static uint32_t view_of(const pics_t *P)
{
    uint32_t v = 0x9e3779b9u;
    for (int i = 0; i < P->nents; i++) {
        const ent_t *E = &P->ents[i];
        if (E->seen)
            v += ((uint32_t)E->pic * 2654435761u) ^ ((uint32_t)E->w << 16 | (uint16_t)E->h) * 40503u;
    }
    return v;
}

// Room for n bytes: the least recently drawn picture out of view let go first; one in view never
// is, so a budget the view overfills keeps the rest veiled rather than thrash.
static int room(uit_t *e, uint32_t n)
{
    pics_t *P = e->pics;
    while (P->used + n > e->pics_budget) {
        ent_t *old = NULL;
        for (int i = 0; i < P->nents; i++) {
            ent_t *E = &P->ents[i];
            if (E->form != F_NONE && E->form != F_LENT && !E->seen && !E->stays && (!old || E->tick < old->tick))
                old = E;
        }
        if (!old)
            return 0;
        uint32_t b = old->bytes;
        let_go(P, old);
        P->stats[UIT_PICS_EVICTED]++;
        uit_trace(e, "image", "", "%s %dx%d evicted (least recently drawn, out of view), %u bytes back",
                  P->pics[old->pic].s, old->w, old->h, (unsigned)b);
    }
    return 1;
}

static ent_t *first_owed(pics_t *P)
{
    ent_t *best = NULL;
    for (int i = 0; i < P->nents; i++) {
        ent_t *E = &P->ents[i];
        if (E->owed && !E->refused && (!best || E->owed < best->owed))
            best = E;
    }
    return best;
}

static void refuse(uit_t *e, ent_t *E, const char *what)
{
    pics_t *P = e->pics;
    if (!E->refused) {
        E->refused = 1;
        P->stats[UIT_PICS_REFUSED]++;
        uit_trace(e, "image", "", "%s %dx%d not kept: %s (%u of %u bytes)", P->pics[E->pic].s, E->w, E->h,
                  what, (unsigned)P->used, (unsigned)e->pics_budget);
    }
}

int uit_pics_step(uit_t *e)
{
    pics_t *P = e->pics;
    if (!P)
        return 0;
    uint32_t view = view_of(P);
    if (view != P->refused_view) {
        for (int i = 0; i < P->nents; i++)
            P->ents[i].refused = P->ents[i].tried = 0;
        P->refused_view = view;
    }
    // the drawing under way, while the page still waits for it; else the first owed
    const job_t *J = &P->job;
    ent_t *E = J->st ? ent_find(P, J->pic, J->w, J->h) : NULL;
    int going = E && E->owed && !E->refused && P->pics[J->pic].gen == J->gen;
    if (!going) {
        job_drop(P);
        E = first_owed(P);
    }
    if (!E)
        return 0;
    uint32_t turn = E->owed;
    E->owed = 0;
    int pi = E->pic, w = E->w, h = E->h;
    pic_t *p = &P->pics[pi];
    ent_t got;
    memset(&got, 0, sizeof got);
    got.w = (int16_t)w, got.h = (int16_t)h;
    char why[96];
    int was = E->moved, rc;
    snprintf(why, sizeof why, "not a picture");
    if (going) {
        rc = job_step(P, &got);
        goto done;
    }
    uit_pic_src_t s;
    memset(&s, 0, sizeof s);
    e->pics_src(e->pics_ud, p->s, p->n, w, h, 0, &s);
    E = ent_find(P, pi, w, h);          // the front's call may have moved the tables
    p = &P->pics[pi];
    if (!E)
        return 0;
    if (p->lent) {
        // a slice of the cover's build in the lender: held once it has it; a build in flight stays
        // owed; a cart with none is not asked again until the lender moves
        if (s.form == UIT_PIC_LENT && s.p && s.w > 0 && s.h > 0) {
            E->form = F_LENT, E->pw = (int16_t)s.w, E->ph = (int16_t)s.h, E->tick = ++P->tick;
            p->gen++;
            moved_at(e, E, NULL);
            return 1;
        }
        if (s.form == UIT_PIC_WAIT) {
            E->owed = ++P->seq;
            return 0;
        }
        p->none_gen = (int64_t)e->pics_lender;
        P->stats[UIT_PICS_FAILED]++;
        uit_trace(e, "image", "", "%s has no cover", p->s);
        return 0;
    }
    if (s.form == UIT_PIC_WAIT) {
        E->owed = ++P->seq;
        return 0;
    }
    was = E->moved;
    if (was && E->form == F_SHAPES && s.form == UIT_PIC_BYTES && s.p && mg_is_drawing((const uint8_t *)s.p, s.n)) {
        uint32_t had = E->bytes;            // a drawing held: its own pixels follow it
        int box[4];
        int did = decode_shapes(E, (const uint8_t *)s.p, s.n, P->ms, box, why, sizeof why);
        if (did == D_FAIL) {
            let_go(P, E);
            p->fail_gen = p->gen;
            P->stats[UIT_PICS_FAILED]++;
            uit_trace(e, "image", "", "%s %dx%d failed: %s", p->s, w, h, why);
            uit_pics_moved(e);
        } else if (did == D_ROOM) {
            E->owed = ++P->seq;
            return 0;
        } else {
            P->used += E->bytes - had;
            if (!E->behind)
                moved_at(e, E, box);
        }
        return 1;
    }
    rc = decode(P, &got, pi, &s, why, sizeof why);
done:
    if (rc == D_MORE) {
        E->owed = turn;
        return 0;
    }
    if (was) {              // what it showed goes as the new one comes, or fails to
        let_go(P, E);
        if (rc == D_ROOM) {                 // without the old one there may be room
            E->owed = ++P->seq;
            uit_pics_moved(e);
            return 1;
        }
    }
    if (rc == D_FAIL) {
        p->fail_gen = p->gen;
        P->stats[UIT_PICS_FAILED]++;
        uit_trace(e, "image", "", "%s %dx%d failed: %s", p->s, w, h, why);
        uit_pics_moved(e);
        return 1;
    }
    if (rc == D_ROOM) {
        size_t n = (size_t)w * (size_t)h * 2u;
        if (!E->tried && moy_mem_room(n + PICS_BESIDE, n)) {     // a cache goes before a picture that shows
            E->tried = 1;
            E->owed = turn;
            return 0;
        }
        refuse(e, E, "no memory for it");
        return 0;
    }
    if (!room(e, got.bytes)) {
        UIT_FREE(got.px);
        if (got.file)
            UIT_FREE(got.file);
        if (got.cells)
            UIT_FREE(got.cells);
        refuse(e, E, "the pictures in view fill the budget");
        if (was)
            uit_pics_moved(e);              // what it showed went
        return was;
    }
    E = ent_find(P, pi, w, h);
    E->form = got.form, E->pw = got.pw, E->ph = got.ph, E->px = got.px, E->bytes = got.bytes;
    E->file = got.file, E->nfile = got.nfile;
    E->moves = got.moves, E->ms = got.ms, E->born = got.born, E->cells = got.cells;
    E->tried = 0;
    E->tick = ++P->tick;
    P->used += got.bytes;
    P->stats[UIT_PICS_DECODED]++;
    uit_trace(e, "image", "", "%s %dx%d decoded, %u bytes (cache %d, %u of %u bytes)", p->s, w, h,
              (unsigned)got.bytes, held_count(P), (unsigned)P->used, (unsigned)e->pics_budget);
    moved_at(e, E, NULL);
    return 1;
}

int uit_pics_owed(const uit_t *e)
{
    const pics_t *P = e->pics;
    if (!P)
        return 0;
    for (int i = 0; i < P->nents; i++)
        if (P->ents[i].owed && !P->ents[i].refused)
            return 1;
    return 0;
}

// -- the moves --------------------------------------------------------------------------


// E's shapes placed as its pixels have them, and at the pictures' time: where the two differ, into
// `box`, how many places. No memory for them: it stands.
static int went(const pics_t *P, ent_t *E, int box[LOOSE][4])
{
    if (!E->placed && !(E->placed = UIT_MALLOC(2 * MG_DRAWING_SHAPES * sizeof *E->placed)))
        return 0;
    mg_placed_t *was = E->placed, *now = was + MG_DRAWING_SHAPES;
    if (!E->nplaced)
        E->nplaced = (int16_t)mg_drawing_place(E->file, E->nfile, E->pw, E->ph, E->ms, E->born, was, MG_DRAWING_SHAPES);
    if (!E->ahead || E->now_ms != P->ms)
        mg_drawing_place(E->file, E->nfile, E->pw, E->ph, P->ms, E->born, now, MG_DRAWING_SHAPES);
    E->ahead = 1, E->now_ms = P->ms;
    return mg_drawing_drift(was, now, E->nplaced, box, LOOSE);
}

int uit_pics_alive(uit_t *e, uint32_t ms)
{
    pics_t *P = e->pics;
    int box[LOOSE][4], any = 0;
    if (P)
        P->ms += ms;
    for (int i = 0; P && i < P->nents; i++)
        if (living(&P->ents[i]) && went(P, &P->ents[i], box))
            P->ents[i].late = 1, any = 1;
    return any;
}

int uit_pics_late(const uit_t *e)
{
    const pics_t *P = e->pics;
    for (int i = 0; P && i < P->nents; i++)
        if (living(&P->ents[i]) && P->ents[i].late)
            return 1;
    return P && P->nloose;
}

static void lay_loose(uit_t *e, int32_t u[4])
{
    pics_t *P = e->pics;
    for (int k = 0; k < P->nloose; k++) {
        const int16_t *b = P->loose[k];
        for (int i = 0; i < P->nents; i++) {
            const ent_t *E = &P->ents[i];
            if (!E->cells || E->nat != 1 || !E->whole || b[0] < E->at[0] || b[1] < E->at[1] || b[2] > E->at[2] || b[3] > E->at[3])
                continue;
            const moy_canvas_row_t *row = (const moy_canvas_row_t *)e->sink->dst;
            const int32_t *st = row->st;
            int x0 = b[0] - (int)st[MOY_ST_CAM_X], y0 = b[1] - (int)st[MOY_ST_CAM_Y];
            const uint16_t *from = E->px + (size_t)(b[1] - E->from[1]) * (size_t)E->pw
                                   + (size_t)(b[0] - E->from[0]);
            uint16_t *to = row->px + (size_t)y0 * (size_t)st[MOY_ST_W] + (size_t)x0;
            for (int y = 0; y < b[3] - b[1]; y++, from += E->pw, to += st[MOY_ST_W])
                memcpy(to, from, (size_t)(b[2] - b[0]) * 2u);
            break;
        }
        const int none = u[0] >= u[2];
        for (int i = 0; i < 4; i++)
            u[i] = none || (i < 2 ? b[i] < u[i] : b[i] > u[i]) ? b[i] : u[i];
    }
    P->nloose = 0;
}

int uit_pics_lay(uit_t *e, const int32_t r[4])
{
    pics_t *P = e->pics;
    int32_t u[4] = {0, 0, 0, 0};
    for (int i = 0; P && !P->nloose && i < P->nents; i++) {
        ent_t *E = &P->ents[i];
        const int box[4] = {(int)r[0] - E->from[0], (int)r[1] - E->from[1], (int)(r[0] + r[2]) - E->from[0],
                            (int)(r[1] + r[3]) - E->from[1]};
        if (!living(E) || E->nat != 1 || r[0] < E->at[0] || r[1] < E->at[1] || r[0] + r[2] > E->at[2]
            || r[1] + r[3] > E->at[3] || !bare(e, E, box, 0))
            continue;
        for (int k = 0; k < 4; k++)
            P->loose[0][k] = (int16_t)(k < 2 ? r[k] : r[k - 2] + r[k]);
        P->nloose = 1;
        lay_loose(e, u);
        return 1;
    }
    return 0;
}

void uit_pics_learn(uit_t *e, const int32_t r[4])
{
    pics_t *P = e->pics;
    for (int i = 0; P && e->sink && i < P->nents; i++) {
        ent_t *E = &P->ents[i];
        if (!living(E) || E->nat != 1)
            continue;
        for (int y = 0; y < r[3]; y += CELL)        // (a covered cell ends a look: each its own)
            for (int x = 0; x < r[2]; x += CELL) {
                const int px = (int)r[0] + x - E->from[0], py = (int)r[1] + y - E->from[1];
                if (px >= 0 && py >= 0 && px < E->pw && py < E->ph)
                    bare(e, E, (const int[4]){px, py, px + 1, py + 1}, 1);
            }
    }
}

int uit_pics_drift(uit_t *e, int as_was, int32_t u[4])
{
    pics_t *P = e->pics;
    u[0] = u[1] = u[2] = u[3] = 0;
    if (!P || !e->sink)
        return 0;
    if (as_was && P->nloose)
        lay_loose(e, u);
    for (int i = 0; i < P->nents; i++) {
        ent_t *E = &P->ents[i];
        if (!living(E) || !E->late)
            continue;
        E->late = 0;
        int box[LOOSE][4], n = went(P, E, box);
        if (!n) {
            E->ms = P->ms, E->behind = 0;
            continue;
        }
        mg_placed_t *was = E->placed, *now = was + MG_DRAWING_SHAPES;
        under(E, was, now);
        for (int k = 0; k < n; k++)             // (each looked at before a box beside it is drawn)
            if (as_was && !e->spotted)
                bare(e, E, box[k], 1);
        for (int k = 0; k < n; k++)
            paint(E, now, box[k]);
        memcpy(was, now, (size_t)E->nplaced * sizeof *was);
        E->ms = P->ms, E->behind = 0;
        for (int k = 0; k < n; k++) {
            if (as_was && P->nloose == LOOSE)
                lay_loose(e, u);
            moved_at(e, E, box[k]);
        }
    }
    if (as_was && P->nloose)
        lay_loose(e, u);
    for (int k = 0; k < P->nloose; k++) {       // the page is walked: they are places of it
        const int16_t *b = P->loose[k];
        for (int i = 0; i < 4; i++)
            e->spot[i] = !e->spotted || (i < 2 ? b[i] < e->spot[i] : b[i] > e->spot[i]) ? b[i] : e->spot[i];
        e->spotted = 1;
    }
    P->nloose = 0;
    return u[0] < u[2];
}

// -- the front's calls ------------------------------------------------------------------

int uit_pics_card(uit_t *e, int node, const char *pic, size_t n, const int32_t *r)
{
    return pics_fn(e, node, pic, n, r);
}

int uit_pics_on(uit_t *e, uit_pic_src_fn src, void *ud, uint32_t budget)
{
    e->pics_src = src, e->pics_ud = ud, e->pics_budget = budget;
    uit_on_pic(e, pics_fn, e);
    return 0;
}

void uit_pics_free(uit_t *e)
{
    pics_t *P = e->pics;
    if (!P)
        return;
    job_drop(P);
    for (int i = 0; i < P->nents; i++)
        let_go(P, &P->ents[i]);
    for (int i = 0; i < P->npics; i++)
        UIT_FREE(P->pics[i].s);
    UIT_FREE(P->ents);
    UIT_FREE(P->pics);
    UIT_FREE(P->wh);
    UIT_FREE(P->besides);
    UIT_FREE(P);
    e->pics = NULL;
}

void uit_pics_frame(uit_t *e)
{
    if (e->pics && e->pic_fn == pics_fn)
        pics_begin(e->pics, (e->flags & UIT_F_PEEK) != 0);
}

void uit_pics_framed(uit_t *e, int whole, const moy_ui_box_t *in)
{
    pics_t *P = e->pic_fn == pics_fn ? e->pics : NULL;
    for (int i = 0; P && e->sink && i < P->nents; i++)
        if (P->ents[i].cells)
            cells_drop(e, &P->ents[i], &((const moy_canvas_row_t *)e->sink->dst)->st[MOY_ST_CX0]);
    for (int i = 0; P && whole && i < P->nents; i++) {
        ent_t *E = &P->ents[i];
        int16_t *at = E->at;
        if (E->fresh && in && at[0] < in->x + in->w && at[2] > in->x && at[1] < in->y + in->h && at[3] > in->y) {
            // drawn where the move left it to draw: it shows in all of the region
            int y0 = E->from[1] > in->y ? E->from[1] : in->y, y1 = E->from[1] + E->h, foot = in->y + in->h;
            y1 = y1 < foot ? y1 : foot;
            if (E->nat != 1 || !E->whole)
                E->nat = 0;
            else
                at[1] = (int16_t)(y0 < at[1] ? y0 : at[1]), at[3] = (int16_t)(y1 > at[3] ? y1 : at[3]);
        }
        if (E->fresh)
            continue;
        E->nat = 0;
        if (E->moved && !E->seen && !E->stays)
            let_go(P, E);               // a picture of before, which nothing shows now
    }
}

uit_besides_t *uit_besides(uit_t *e, int make)
{
    if (!e->pics && (!make || !made(e)))
        return NULL;
    pics_t *P = e->pics;
    if (!P->besides && make && (P->besides = UIT_MALLOC(sizeof *P->besides)))
        memset(P->besides, 0, sizeof *P->besides);
    return P->besides;
}

void uit_pics_note(uit_t *e, int k)
{
    pics_t *P = e->pics;
    for (int i = 0; P && i < P->npics; i++)
        P->pics[i].on &= (uint8_t)~(1u << k);
    for (int i = 0; P && i < P->nents; i++)
        if (P->ents[i].seen || P->ents[i].nat)
            P->pics[P->ents[i].pic].on |= (uint8_t)(1u << k);
}

uint32_t uit_pics_sum(const uit_t *e, int k)
{
    const pics_t *P = e->pics;
    uint32_t sum = 0;
    for (int i = 0; P && i < P->npics; i++)
        if (P->pics[i].on >> k & 1)
            sum += (uint32_t)P->pics[i].gen + 1;
    return sum;
}

void uit_pics_budget(uit_t *e, uint32_t budget)
{
    e->pics_budget = budget;
}

void uit_pics_lender(uit_t *e, uint32_t gen)
{
    e->pics_lender = gen;
}

int uit_pics_changed(uit_t *e, const char *pic, size_t n)
{
    pics_t *P = e->pics;
    if (!P)
        return 0;
    int pi = pic_find(P, pic, n, 0);
    if (pi < 0)
        return 0;
    P->pics[pi].gen++;
    int held = 0, known = 0;
    for (int i = 0; i < P->nents; i++) {
        ent_t *E = &P->ents[i];
        if (E->pic != pi || E->form == F_LENT)
            continue;
        known |= E->nat != 0;
        if (E->form == F_NONE) {
            if (E->nat && !P->pics[pi].lent)
                owe(P, E);              // a place that showed none, a picture for it now
            continue;
        }
        held = 1;
        E->moved = 1;                   // shown as it was until the step has the new one
        E->refused = 0;
        if (E->nat)
            owe(P, E);
    }
    if (!known)                         // where it shows, if it does, only a page drawn whole says
        uit_pics_moved(e);
    return held;
}

int uit_pics_ask(uit_t *e, const char *pic, size_t n, int w, int h)
{
    if (!made(e))
        return 0;
    int pi = pic_find(e->pics, pic, n, 1);
    const uint16_t *px = NULL;
    return pi >= 0 && peek(e, pi, w, h, &px) != NULL;
}

int uit_pics_held(const uit_t *e, const char *pic, size_t n, int w, int h, int32_t out[4])
{
    pics_t *P = e->pics;
    int pi = P ? pic_find(P, pic, n, 0) : -1;
    const ent_t *E = pi >= 0 ? ent_find(P, pi, w, h) : NULL;
    if (!E || E->form == F_NONE)
        return 0;
    out[0] = E->pw, out[1] = E->ph, out[2] = (int32_t)E->bytes, out[3] = E->px ? E->px[0] : 0;
    return 1;
}

int uit_pics_sizes(const uit_t *e, int32_t *out, int cap)
{
    const pics_t *P = e->pics;
    int k = 0;
    for (int i = 0; P && i < P->nwh && k < cap; i++) {
        if (P->wh[i][0] < 0)
            continue;
        int dup = 0;
        for (int j = 0; j < k && !dup; j++)
            dup = out[2 * j] == P->wh[i][0] && out[2 * j + 1] == P->wh[i][1];
        if (!dup)
            out[2 * k] = P->wh[i][0], out[2 * k + 1] = P->wh[i][1], k++;
    }
    return k;
}

void uit_pics_stats(const uit_t *e, int32_t out[UIT_PICS_N])
{
    const pics_t *P = e->pics;
    memset(out, 0, UIT_PICS_N * sizeof *out);
    out[UIT_PICS_BUDGET] = (int32_t)e->pics_budget;
    if (!P)
        return;
    memcpy(out, P->stats, sizeof P->stats);
    out[UIT_PICS_USED] = (int32_t)P->used;
    out[UIT_PICS_BUDGET] = (int32_t)e->pics_budget;
    out[UIT_PICS_HELD] = held_count(P);
}
