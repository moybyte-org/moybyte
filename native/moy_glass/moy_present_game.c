// The game canvas composited onto a P4's glass (moy_present.h, THE GAME
// COMPOSITE): one body for the console's canvas (moy_glass.game_composite,
// device/p4_canvas.py), the rotated compositor's paint route and the
// kernel's front (modmoy_glass.c).
//
// The choice. CRISP PIXELS takes the PPA's banded nearest
// (moy_ppa_k_crisp, an SRAM bounce byte-exact against the CPU kernel);
// otherwise the PPA's bilinear scale (moy_ppa_k_scale, or _nb when the
// caller defers the show); and the CPU kernel's nearest (mg_blit565_scale)
// wherever the PPA does not take it. The PPA cannot clip, so a scaled block
// that does not fit inside the picture takes the CPU kernel: a normal
// per-call condition, never a demotion. An error on the bilinear scale
// demotes the composite to the CPU kernel for the kernel's life; a crisp
// refusal (no SRAM bands, a submit refused) takes the CPU kernel for that
// call alone and demotes nothing. A compiled cart's direct-colour frame
// (`frame`) keeps the bilinear scale whatever CRISP PIXELS says, as its
// quiet frames, scaled straight from the snapshot, do. A scale that is no
// whole number (a game on a glass too narrow for it twice) is the engine's
// sixteenths; under CRISP PIXELS it is the CPU's nearest (moy_sized_paint),
// whose uneven pixels stay sharp.

#include <string.h>

#include "moy_present.h"

#if __has_include("moy_ppa.h")
#include "moy_ppa.h"
#else
int moy_ppa_k_scale(uint16_t *dst, int dw, int dh, int dx, int dy, const uint16_t *src, int sw, int sh, int s16);
int moy_ppa_k_scale_nb(uint16_t *dst, int dw, int dh, int dx, int dy, const void *src, int sw, int sh, int s16);
int moy_ppa_k_crisp(uint16_t *dst, int dw, int dh, int dx, int dy, const uint16_t *src, int sw, int sh, int scale, bool defer);
#endif
#ifndef MOY_PPA_K_OFF
#define MOY_PPA_K_OFF (-2)              // moy_ppa.h's; moot where the entries are absent
#endif
#pragma weak moy_ppa_k_scale
#pragma weak moy_ppa_k_scale_nb
#pragma weak moy_ppa_k_crisp

// moy_gfx_kernels.h's nearest-neighbour upscale (moy_gfx is in every console).
void mg_blit565_scale(uint16_t *dst, size_t dcap, int dw, int dh, int dx, int dy,
                      const uint16_t *src, size_t scap, int sw, int sh, int scale);

static bool s_crisp;
static bool s_demoted;

void moy_game_crisp(bool on) {
    s_crisp = on;
}

static bool game_fits(int dw, int dh, int dx, int dy, int sw, int sh, int s16) {
    return s16 >= 16 && dx >= 0 && dy >= 0 && dx + sw * s16 / 16 <= dw
           && dy + sh * s16 / 16 <= dh;
}

bool moy_game_direct(int dw, int dh, int dx, int dy, int sw, int sh, int s16) {
    return !s_crisp && !s_demoted && moy_ppa_k_scale != NULL
           && game_fits(dw, dh, dx, dy, sw, sh, s16);
}

int moy_game_composite(uint16_t *dst, size_t dcap, int dw, int dh, int dx, int dy,
                       const uint16_t *src, size_t scap, int sw, int sh, int s16,
                       bool defer, bool frame) {
    int out = MOY_GAME_DONE, scale = s16 / 16;
    bool fits = game_fits(dw, dh, dx, dy, sw, sh, s16)
                && dcap >= (size_t)dw * (size_t)dh && scap >= (size_t)sw * (size_t)sh;
    if (!s_demoted && fits) {
        if (s_crisp && !frame) {
            if (moy_ppa_k_crisp != NULL && s16 % 16 == 0
                    && moy_ppa_k_crisp(dst, dw, dh, dx, dy, src, sw, sh, scale, defer) == 0) {
                return defer ? MOY_GAME_QUEUED : MOY_GAME_DONE;
            }
        } else if (moy_ppa_k_scale != NULL) {
            int e = defer ? moy_ppa_k_scale_nb(dst, dw, dh, dx, dy, src, sw, sh, s16)
                          : moy_ppa_k_scale(dst, dw, dh, dx, dy, src, sw, sh, s16);
            if (e == 0) {
                return defer ? MOY_GAME_QUEUED : MOY_GAME_DONE;
            }
            if (e != MOY_PPA_K_OFF) {
                s_demoted = true;
                out = MOY_GAME_DEMOTED;
            }
        }
    }
    if (s16 % 16 != 0 && fits) {
        moy_sized_paint(dst, dw, src, sw, sh, &(moy_sized_t){
            (int16_t)dx, (int16_t)dy, (int16_t)(sw * s16 / 16), (int16_t)(sh * s16 / 16),
            (int16_t)s16, (int16_t)s16 });
        return out;
    }
    mg_blit565_scale(dst, dcap, dw, dh, dx, dy, src, scap, sw, sh, scale);
    return out;
}

void moy_sized_box(uint16_t *dst, int stride, int x, int y, int w, int h, const moy_sized_t *p) {
    int x1 = x + w, px1 = p->x + p->w;
    for (int r = y; r < y + h; r++) {
        uint16_t *row = dst + (size_t)r * (size_t)stride;
        if (r < p->y || r >= p->y + p->h) {
            memset(row + x, 0, 2u * (size_t)w);
        } else {
            memset(row + x, 0, 2u * (size_t)(p->x - x));
            memset(row + px1, 0, 2u * (size_t)(x1 - px1));
        }
    }
}

void moy_sized_paint(uint16_t *dst, int stride, const uint16_t *src, int sw, int sh,
                     const moy_sized_t *p) {
    int last = -1;
    for (int y = 0; y < p->h; y++) {
        uint16_t *d = dst + (size_t)(p->y + y) * (size_t)stride + p->x;
        int at = y * 16 / p->sy;
        at = at < sh ? at : sh - 1;
        if (at == last) {
            memcpy(d, d - stride, 2u * (size_t)p->w);
            continue;
        }
        last = at;
        const uint16_t *in = src + (size_t)at * (size_t)sw;
        for (int x = 0, n = 0; x < p->w; x++) {
            d[x] = *in;
            for (n += 16; n >= p->sx; n -= p->sx) {
                in++;
            }
        }
    }
}
