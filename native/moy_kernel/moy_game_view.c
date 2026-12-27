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

bool moy_view_up(moy_view_t *v, uint32_t pid, int w, int h, uint16_t bezel) {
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
    v->scale = g.w / w < g.h / h ? g.w / w : g.h / h;
    v->back = 1;
    v->snap_at = -1;
    if (v->scale < 1) {
        return false;
    }
    v->ox = (g.w - w * v->scale) / 2;
    v->oy = (g.h - h * v->scale) / 2;
    size_t px = (size_t)w * (size_t)h * 2u;
    size_t most = (size_t)MOY_SCREEN_SLOT_SIZED_MAX * 512u * 2u;
    v->snap_n = (px > most ? px : most) + 2u * MOY_CACHE_LINE;
    // on this start's own cache line, as the engine takes it
    uint8_t *snap = room(v->snap_n + MOY_CACHE_LINE);
    v->snap = snap == NULL ? NULL
              : (uint8_t *)(((uintptr_t)snap + MOY_CACHE_MASK) & ~MOY_CACHE_MASK);
    v->rgb = room(px);
    v->around = room((size_t)v->gw * (size_t)v->gh * 2u);
    if (v->snap == NULL || v->rgb == NULL || v->around == NULL) {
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

// The w by h block at (bx, by) of `src`, `sw` a row, at (x, y) of the glass.
static bool put(const moy_view_t *v, uint16_t *fb, const uint16_t *src, int sw, int sh, int bx,
                int by, int w, int h, int x, int y, int s16x, int s16y) {
    const int blk[4] = { bx, by, w, h };
    int ow = w * s16x / 16, oh = h * s16y / 16, dx = x, dy = y;
    if (v->rot == 90) {
        dx = y, dy = v->gw - x - ow;
    } else if (v->rot == 270) {
        dx = v->gh - y - oh, dy = x;
    }
    return moy_ppa_k_place(fb, v->fw, v->fh, dx, dy, src, sw, sh, blk, s16x, s16y, v->rot) == 0;
}

// -- the pad ---------------------------------------------------------------------------

void moy_view_pads(moy_view_t *v, const uint8_t *beside, uint32_t nb, const uint8_t *top,
                   uint32_t nt) {
    v->pads[0] = beside;
    v->pad_n[0] = nb;
    v->pads[1] = top;
    v->pad_n[1] = nt;
}

void moy_view_pad(moy_view_t *v, bool on, bool top) {
    int32_t held[MOY_TPAD_KEPT] = { 0 };
    uint8_t *none = (uint8_t *)held;
    size_t all = (size_t)v->gw * (size_t)v->gh;
    for (size_t i = 0; i < all; i++) {
        v->around[i] = v->bezel;
    }
    owe(v, 0, 0, v->gw, v->gh);
    moy_tpad_hand(0, none, sizeof held);
    v->pad_on = false;
    v->pad_top = top;
    const uint8_t *b = v->pads[top];
    if (!on || b == NULL) {
        return;
    }
    // Its block, then pause's picture, a square of the geometry's side.
    int16_t g[MOY_TPAD_GEO];
    memcpy(g, b, sizeof g);             // moy_view_pads' caller checked the length
    int s = g[MOY_TPAD_G_PS], px = g[MOY_TPAD_G_PX], py = g[MOY_TPAD_G_PY];
    size_t pic = s > 0 && s <= v->gh ? (size_t)s * (size_t)s * 2u : 0;
    if (pic == 0 || pic >= v->pad_n[top] || px < 0 || py < 0 || px + s > v->gw || py + s > v->gh
        || moy_tpad_load(b, v->pad_n[top] - pic, v->gw, v->gh) != 0) {
        v->pads[top] = NULL;            // none to show, and none to ask for again
        return;
    }
    memset(held, 0, sizeof held);
    v->pad_on = moy_tpad_hand(1, none, sizeof held) == 1;
    if (!v->pad_on) {
        v->pads[top] = NULL;
    }
    if (!v->pad_on || g[MOY_TPAD_G_OVER]) {
        return;                         // outlines alone, or none
    }
    for (int y = 0; y < s; y++) {
        memcpy(v->around + (size_t)(py + y) * (size_t)v->gw + (size_t)px,
               b + v->pad_n[top] - pic + (size_t)y * (size_t)s * 2u, (size_t)s * 2u);
    }
    moy_tpad_owe();
}

// What the pad drew since the last frame, into `around`.
static void pad_draw(moy_view_t *v) {
    int16_t r[4 * MOY_TPAD_RECTS];
    int n;
    while (v->pad_on && (n = moy_tpad_paint(v->around, v->gw, v->gh, 1, r)) > 0) {
        for (int i = 0; i < n; i++) {
            owe(v, r[4 * i], r[4 * i + 1], r[4 * i + 2], r[4 * i + 3]);
        }
    }
}

// The outlines over the game: the stick under a thumb, or the whole pad.
static void ring_draw(moy_view_t *v, uint16_t *fb) {
    moy_ring_t g;
    if (!v->pad_on || !moy_tpad_ring(&g)) {
        return;
    }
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

static bool flip(moy_view_t *v) {
    uint16_t *fb = moy_dsi_kfbn(v->back);
    bool ok = true;
    pad_draw(v);
    for (int half = 0; half < MOY_VIEW_HALVES; half++) {
        moy_view_rect_t *r = &v->owe[v->back][half];
        if (r->x1 > r->x0) {
            ok &= put(v, fb, v->around, v->gw, v->gh, r->x0, r->y0, r->x1 - r->x0,
                      r->y1 - r->y0, r->x0, r->y0, 16, 16);
        }
        r->x1 = r->x0 = 0;
    }
    if (v->snap_at >= 0) {
        ok &= put(v, fb, (const uint16_t *)(v->snap + v->snap_at), v->sw, v->sh, 0, 0, v->sw,
                  v->sh, v->place.x, v->place.y, v->place.sx, v->place.sy);
    }
    if (v->card_px != NULL) {
        int x, y, w = v->card.head->w, h = v->card.head->h;
        moy_view_card_at(v, &x, &y);
        ok &= put(v, fb, v->card_px, w, h, 0, 0, w, h, x, y, 16, 16);
        owe(v, x, y, w, h);
    } else {
        ring_draw(v, fb);
    }
    if (!ok || moy_dsi_kshow(fb) != 0) {
        return false;
    }
    v->back = (v->back + 1) % MOY_VIEW_BUFS;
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
        }
    }
    moy_sized_t p;
    long at = px == NULL || !moy_sized_place(g, v->ox, v->oy, v->scale * 16, &p) ? -1
              : moy_ppa_k_snap(v->snap, v->snap_n, px, (size_t)g[0] * (size_t)g[1] * 2u);
    if (at < 0) {
        v->why = px == NULL ? "no picture" : "its place";
        moy_screen_slot_shown(v->pid, NULL);
        return false;
    }
    moy_ppa_k_snap_wait();
    moy_screen_slot_shown(v->pid, v->snap + at);        // its pixels are the game's again
    if (memcmp(&v->place, &p, sizeof p) != 0) {
        owe(v, v->ox, v->oy, v->w * v->scale, v->h * v->scale);     // round a smaller picture
        v->place = p;
    }
    v->snap_at = at;
    v->sw = g[0];
    v->sh = g[1];
    if (!flip(v)) {
        v->why = "the engine";
        return false;
    }
    v->shown++;
    return true;
}

bool moy_view_card(moy_view_t *v, uint16_t *px) {
    if (px != NULL && v->card_px == NULL && v->snap_at >= 0) {
        uint16_t *d = (uint16_t *)(v->snap + v->snap_at);       // each channel halved
        for (size_t i = 0; i < (size_t)v->sw * (size_t)v->sh; i++) {
            d[i] = (d[i] >> 1) & 0x7befu;
        }
    }
    v->card_px = px;
    return flip(v);
}
#endif
