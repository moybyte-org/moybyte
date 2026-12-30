// moy_game_view: see moy_game_view.h.
#include "moy_platform.h"

#include "moy_l2.h"

#ifdef MOY_GAME_STARTS
#include <string.h>
#include "esp_cache.h"
#include "moy_boot.h"
#include "moy_game_view.h"
#include "moy_kernel_int.h"
#include "moy_kmem.h"
#include "../moy_glass/moy_ring.h"
#include "../moy_input/moy_tpad.h"
#include "../moy_ppa/moy_ppa.h"

int moy_dsi_kshow(const uint16_t *fb);
uint16_t *moy_dsi_kfbn(int n);

static void *room(size_t n) {
    return moy_kalloc(n, MOY_LIFE_BOARD, MOY_KMEM_PSRAM);
}

bool moy_view_up(moy_view_t *v, uint32_t pid, int w, int h, uint16_t bezel,
                 const moy_game_place_t at[MOY_GAME_PLACES]) {
    moy_rgeom_t g;
    moy_k_geom(&g);
    memset(v, 0, sizeof *v);
    v->pid = pid;
    v->w = w;
    v->h = h;
    v->gw = g.w;
    v->gh = g.h;
    v->fw = g.fb_w;
    v->fh = g.fb_h;
    v->rot = g.rot;
    v->bezel = bezel;
    v->g[0] = v->g[4] = w, v->g[1] = v->g[5] = h;
    v->back = 1;
    v->last = v->held = -1;
    memcpy(v->at, at, sizeof v->at);
    for (int i = 0; i < MOY_GAME_PLACES; i++) {
        if (at[i].x < 0 || at[i].y < 0 || at[i].s16 < 16 || at[i].x + w * at[i].s16 / 16 > g.w
            || at[i].y + h * at[i].s16 / 16 > g.h) {
            return false;
        }
    }
    v->rgb = room((size_t)w * (size_t)h * 2u);
    v->around = room((size_t)v->gw * (size_t)v->gh * 2u);
    if (v->rgb == NULL || v->around == NULL) {
        return false;
    }
    moy_view_pad(v, false, false);
    return true;
}

// -- what is owed -------------------------------------------------------------------

static void owe(moy_view_t *v, int x, int y, int w, int h) {
    int mid = v->gw / 2;
    for (int half = 0; half < MOY_VIEW_HALVES; half++) {
        int x0 = half ? (x < mid ? mid : x) : x < 0 ? 0 : x;
        int x1 = half ? (x + w > v->gw ? v->gw : x + w) : (x + w > mid ? mid : x + w);
        int y0 = y < 0 ? 0 : y, y1 = y + h > v->gh ? v->gh : y + h;
        if (x1 <= x0 || y1 <= y0) {
            continue;
        }
        for (int b = 0; b < MOY_VIEW_BUFS; b++) {
            moy_view_rect_t *r = &v->owe[b][half];
            if (r->x1 <= r->x0) {
                *r = (moy_view_rect_t){ (int16_t)x0, (int16_t)y0, (int16_t)x1, (int16_t)y1 };
                continue;
            }
            r->x0 = (int16_t)(x0 < r->x0 ? x0 : r->x0);
            r->y0 = (int16_t)(y0 < r->y0 ? y0 : r->y0);
            r->x1 = (int16_t)(x1 > r->x1 ? x1 : r->x1);
            r->y1 = (int16_t)(y1 > r->y1 ? y1 : r->y1);
        }
    }
}

// A rect of the glass as it is seen, in the panel's buffer.
static moy_view_rect_t turned(const moy_view_t *v, int x, int y, int w, int h) {
    int px = x, py = y, pw = w, ph = h;
    if (v->rot == 90) {
        px = y, py = v->gw - x - w, pw = h, ph = w;
    } else if (v->rot == 270) {
        px = v->gh - y - h, py = x, pw = h, ph = w;
    }
    return (moy_view_rect_t){ (int16_t)px, (int16_t)py, (int16_t)(px + pw), (int16_t)(py + ph) };
}

// The w by h block at (bx, by) of `src`, `sw` a row, at (x, y) of the glass.
static bool put(const moy_view_t *v, uint16_t *fb, const uint16_t *src, int sw, int sh, int bx,
                int by, int w, int h, int x, int y, int s16x, int s16y) {
    const int blk[4] = { bx, by, w, h };
    moy_view_rect_t r = turned(v, x, y, w * s16x / 16, h * s16y / 16);
    return moy_ppa_k_place(fb, v->fw, v->fh, r.x0, r.y0, src, sw, sh, blk, s16x, s16y,
                           v->rot) == 0;
}

// -- the pad ---------------------------------------------------------------------------

void moy_view_pads(moy_view_t *v, const uint8_t *beside, uint32_t nb, const uint8_t *top,
                   uint32_t nt) {
    v->pads[0] = beside;
    v->pad_n[0] = nb;
    v->pads[1] = top;
    v->pad_n[1] = nt;
}

static bool pad_load(moy_view_t *v, bool on, bool top);

void moy_view_pad(moy_view_t *v, bool on, bool top) {
    v->pad_on = pad_load(v, on, top);
    const moy_game_place_t *p = &v->at[!v->pad_on ? MOY_GAME_ALONE : top ? MOY_GAME_TOP
                                                                         : MOY_GAME_BESIDE];
    v->ox = p->x, v->oy = p->y, v->s16 = p->s16;
    v->bw = v->w * v->s16 / 16, v->bh = v->h * v->s16 / 16;
    v->moved = true;
    moy_screen_slot_glass(v->pid, v->s16);
}

static bool pad_load(moy_view_t *v, bool on, bool top) {
    int32_t held[MOY_TPAD_KEPT] = { 0 };
    uint8_t *none = (uint8_t *)held;
    size_t all = (size_t)v->gw * (size_t)v->gh;
    for (size_t i = 0; i < all; i++) {
        v->around[i] = v->bezel;
    }
    owe(v, 0, 0, v->gw, v->gh);
    moy_tpad_hand(0, none, sizeof held);
    v->pad_top = top;
    const uint8_t *b = v->pads[top];
    if (!on || b == NULL) {
        return false;
    }
    // Its block, then beside a game pause's picture, a square of the geometry's side.
    int16_t g[MOY_TPAD_GEO];
    memcpy(g, b, sizeof g);             // moy_view_pads' caller checked the length
    int s = g[MOY_TPAD_G_PS], px = g[MOY_TPAD_G_PX], py = g[MOY_TPAD_G_PY];
    bool over = g[MOY_TPAD_G_OVER];     // outlines alone: no picture of it
    size_t pic = !over && s > 0 && s <= v->gh ? (size_t)s * (size_t)s * 2u : 0;
    if ((!over && (pic == 0 || pic >= v->pad_n[top] || px < 0 || py < 0 || px + s > v->gw
                   || py + s > v->gh))
        || moy_tpad_load(b, v->pad_n[top] - pic, v->gw, v->gh) != 0) {
        v->pads[top] = NULL;            // none to show, and none to ask for again
        return false;
    }
    memset(held, 0, sizeof held);
    if (moy_tpad_hand(1, none, sizeof held) != 1) {
        v->pads[top] = NULL;
        return false;
    }
    if (over) {
        return true;                    // outlines alone
    }
    for (int y = 0; y < s; y++) {
        memcpy(v->around + (size_t)(py + y) * (size_t)v->gw + (size_t)px,
               b + v->pad_n[top] - pic + (size_t)y * (size_t)s * 2u, (size_t)s * 2u);
    }
    moy_tpad_owe();
    return true;
}

// What the pad drew since the last frame, into `around`, and into `fb` at once
// where one is given.
static void pad_draw(moy_view_t *v, uint16_t *fb) {
    int16_t r[4 * MOY_TPAD_RECTS];
    int n;
    while (v->pad_on && (n = moy_tpad_paint(v->around, v->gw, v->gh, 1, r)) > 0) {
        for (int i = 0; i < n; i++) {
            const int16_t *q = r + 4 * i;
            owe(v, q[0], q[1], q[2], q[3]);
            if (fb != NULL) {
                (void)put(v, fb, v->around, v->gw, v->gh, q[0], q[1], q[2], q[3], q[0], q[1], 16, 16);
            }
        }
    }
}

// The outlines over the game: the stick under a thumb, or the whole pad. The
// buttons in `lit` as held ones, whether or not a finger still holds them.
static void ring_draw(moy_view_t *v, uint16_t *fb, uint8_t lit) {
    moy_ring_t g;
    v->ring.parts = 0;
    if (!v->pad_on || !moy_tpad_ring(&g)) {
        return;
    }
    g.lit |= lit;
    v->ring = g;
    int y0 = v->gh, y1 = 0;
    for (int y = 0; y < v->gh; y++) {
        int x0 = v->gw, x1 = 0;
        for (int part = 0; part < MOY_RING_PARTS; part++) {
            moy_ring_run_t o[MOY_RING_RUNS];
            int n = moy_ring_row(&g, part, y, o);
            for (int i = 0; i < n; i++) {
                int a = o[i].x0 < 0 ? 0 : o[i].x0, b = o[i].x1 > v->gw ? v->gw : o[i].x1;
                for (int x = a; x < b; x++) {
                    int dx = v->rot == 90 ? y : v->rot == 270 ? v->gh - 1 - y : x;
                    int dy = v->rot == 90 ? v->gw - 1 - x : v->rot == 270 ? x : y;
                    fb[(size_t)dy * (size_t)v->fw + (size_t)dx] = o[i].c;
                }
                x0 = a < x0 ? a : x0;
                x1 = b > x1 ? b : x1;
            }
        }
        if (x1 > x0) {                  // the border under it, back at the next frame
            owe(v, x0, y, x1 - x0, 1);
            y0 = y < y0 ? y : y0;
            y1 = y + 1;
        }
    }
    if (y1 > y0) {
        esp_cache_msync(fb, (size_t)v->fw * (size_t)v->fh * 2u,
                        ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_UNALIGNED);
    }
}

// -- a frame ------------------------------------------------------------------------------

void moy_view_card_at(const moy_view_t *v, int *x, int *y) {
    *x = (v->gw - v->card.head->w) / 2;
    *y = (v->gh - v->card.head->h) / 2;
}

// The picture of the held buffer into `fb`, where the game stands now, by the
// nearest pixel, each channel halved under the card.
static void held_draw(moy_view_t *v, uint16_t *fb, bool dim) {
    (void)moy_sized_place(v->g, v->ox, v->oy, v->s16, &v->place);
    moy_view_rect_t r = turned(v, v->place.x, v->place.y, v->place.w, v->place.h);
    moy_view_rect_t o = turned(v, v->from.x, v->from.y, v->from.w, v->from.h);
    int w = r.x1 - r.x0, h = r.y1 - r.y0, ow = o.x1 - o.x0, oh = o.y1 - o.y0;
    const uint16_t *held = moy_dsi_kfbn(v->held);
    for (int y = 0; y < h; y++) {
        const uint16_t *in = held + (size_t)(o.y0 + y * oh / h) * (size_t)v->fw + (size_t)o.x0;
        uint16_t *to = fb + (size_t)(r.y0 + y) * (size_t)v->fw + (size_t)r.x0;
        for (int x = 0, n = 0; x < w; x++) {
            uint16_t c = *in;
            to[x] = dim ? (c >> 1) & 0x7befu : c;
            for (n += ow; n >= w; n -= w) {
                in++;
            }
        }
    }
    esp_cache_msync(fb, (size_t)v->fw * (size_t)v->fh * 2u,
                    ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_UNALIGNED);
}

// What the drawn buffer is owed of `around`.
static bool owed_draw(moy_view_t *v, uint16_t *fb) {
    bool ok = true;
    pad_draw(v, NULL);
    for (int half = 0; half < MOY_VIEW_HALVES; half++) {
        moy_view_rect_t *r = &v->owe[v->back][half];
        if (r->x1 > r->x0) {
            ok &= put(v, fb, v->around, v->gw, v->gh, r->x0, r->y0, r->x1 - r->x0,
                      r->y1 - r->y0, r->x0, r->y0, 16, 16);
        }
        r->x1 = r->x0 = 0;
    }
    return ok;
}

// The drawn buffer to the panel, and the next one to draw: never the held one.
static bool flip(moy_view_t *v, bool ok) {
    if (!ok || moy_dsi_kshow(moy_dsi_kfbn(v->back)) != 0) {
        return false;
    }
    v->last = v->back;
    v->moved = false;
    do {
        v->back = (v->back + 1) % MOY_VIEW_BUFS;
    } while (v->back == v->held);
    return true;
}

bool moy_view_frame(moy_view_t *v, int rc, const uint16_t *wire) {
    int g[6];
    const uint8_t *px = moy_screen_slot_sized_frame(v->pid, g);
    if (px == NULL) {
        int w, h, depth;
        g[0] = g[4] = v->w, g[1] = g[5] = v->h, g[2] = g[3] = 0;
        if (rc & MOY_SCREEN_SLOT_DIRECT) {
            px = moy_screen_slot_pixels(v->pid, &w, &h, &depth);
        } else if (moy_screen_slot_wire(v->pid, v->rgb, v->w, wire, 0) == 0) {
            px = (const uint8_t *)v->rgb;
            moy_screen_slot_let_go(v->pid);     // its indices are read
        }
    }
    moy_sized_t p;
    if (px == NULL || !moy_sized_place(g, v->ox, v->oy, v->s16, &p)) {
        v->why = px == NULL ? "no picture" : "its place";
        moy_screen_slot_let_go(v->pid);
        return false;
    }
    if (memcmp(&v->place, &p, sizeof p) != 0) {
        owe(v, v->ox, v->oy, v->bw, v->bh);     // round a smaller picture
        v->place = p;
    }
    memcpy(v->g, g, sizeof v->g);
    uint16_t *fb = moy_dsi_kfbn(v->back);
    bool ok = owed_draw(v, fb);
    int64_t t = moy_now_us();
    ok &= put(v, fb, (const uint16_t *)px, g[0], g[1], 0, 0, g[0], g[1], p.x, p.y, p.sx, p.sy);
    v->read_us += (uint32_t)(moy_now_us() - t);
    moy_screen_slot_let_go(v->pid);             // the engine is done: the game's again
    ring_draw(v, fb, 0);
    if (!flip(v, ok)) {
        v->why = "the engine";
        return false;
    }
    v->shown++;
    return true;
}

void moy_view_light(moy_view_t *v) {
    if (!v->pad_on || v->moved || v->held >= 0) {
        return;
    }
    uint16_t *fb = moy_dsi_kfbn(v->last);
    pad_draw(v, fb);
    // The outlines where they stand, a newly held button's lit. What leaves a
    // place waits for the next frame, which has the game's picture for it: ones
    // that moved, and a button let go, whose held line is the wider.
    moy_ring_t g, was = v->ring;
    if (was.parts == 0 || !moy_tpad_ring(&g) || (g.lit & ~was.lit) == 0) {
        return;
    }
    const uint8_t lit = was.lit;
    was.lit = g.lit;
    if (memcmp(&was, &g, sizeof g) == 0) {
        ring_draw(v, fb, lit);
    }
}

bool moy_view_card(moy_view_t *v, uint16_t *px) {
    if (v->held < 0) {
        v->held = v->last;
        v->from = v->place;
        if (v->back == v->held) {
            v->back = (v->back + 1) % MOY_VIEW_BUFS;
        }
    }
    uint16_t *fb = moy_dsi_kfbn(v->back);
    bool ok = owed_draw(v, fb);
    if (v->held >= 0) {
        held_draw(v, fb, px != NULL);
    }
    if (px != NULL) {
        int x, y, w = v->card.head->w, h = v->card.head->h;
        moy_view_card_at(v, &x, &y);
        ok &= put(v, fb, px, w, h, 0, 0, w, h, x, y, 16, 16);
        owe(v, x, y, w, h);
    } else {
        v->held = -1;
        ring_draw(v, fb, 0);
    }
    return flip(v, ok);
}
#endif
