/* A compiled cart's covers, for the boards' runner (moycore_wasm.c) and the
 * host's (runtime/host/moyhost_wasm.c), each of which includes this once.
 *
 * A board whose games draw straight into its panel's buffers moves the run's
 * drawing at its first cover (native/moy_glass/moy_present.h, THE RUN'S
 * GROUND): the import table's rows that paint the whole screen, each asking
 * first. libmoy's function stays behind each. Include moy_wasm.h before. */
#ifndef MOYCORE_WASM_COVER_H
#define MOYCORE_WASM_COVER_H

#if MOY_WASM
#include <string.h>

#include "moycore_layers.h"

uint16_t *moy_glass_k_cover(const uint16_t *px);
#pragma weak moy_glass_k_cover

static struct {
    void (*cls)(wasm_exec_env_t, int32_t);
    void (*rect)(wasm_exec_env_t, int32_t, int32_t, int32_t, int32_t, int32_t);
    void (*layer)(wasm_exec_env_t, int32_t, int32_t, int32_t);
    void (*blit)(wasm_exec_env_t, uint32_t, uint32_t);
    void (*blit565)(wasm_exec_env_t, uint32_t);
} g_covers;

/* The run whose import this is, drawing on the screen, or NULL. */
static moy_wasm *cover_run(wasm_exec_env_t e)
{
    moy_wasm *w = (moy_wasm *)wasm_runtime_get_custom_data(wasm_runtime_get_module_inst(e));
    return w && !w->items && w->target == w->screen ? w : NULL;
}

static void moycore_wasm_cover(moy_wasm *w)
{
    if (w == NULL || moy_glass_k_cover == NULL) return;
    uint16_t *p = moy_glass_k_cover((const uint16_t *)w->screen->pix);
    if (p != NULL) w->screen->pix = (moy_pixel *)p;
}

static void x_cls(wasm_exec_env_t e, int32_t c)
{
    moycore_wasm_cover(cover_run(e));
    g_covers.cls(e, c);
}

static void x_rect(wasm_exec_env_t e, int32_t x, int32_t y, int32_t w, int32_t h, int32_t c)
{
    moy_wasm *r = cover_run(e);
    if (r != NULL && moycore_rect_covers(r->screen, x, y, w, h)) moycore_wasm_cover(r);
    g_covers.rect(e, x, y, w, h, c);
}

static void x_layer(wasm_exec_env_t e, int32_t h, int32_t x, int32_t y)
{
    moy_wasm *w = cover_run(e);
    if (w != NULL && h > 0 && h <= w->n_layers && w->layers[h - 1].w >= w->screen->w
        && w->layers[h - 1].h >= w->screen->h) {
        moycore_wasm_cover(w);
    }
    g_covers.layer(e, h, x, y);
}

static void x_blit(wasm_exec_env_t e, uint32_t f, uint32_t p)
{
    moycore_wasm_cover(cover_run(e));
    g_covers.blit(e, f, p);
}

static void x_blit565(wasm_exec_env_t e, uint32_t f)
{
    moycore_wasm_cover(cover_run(e));
    g_covers.blit565(e, f);
}

/* The rows of `t`, a registered copy of moy_wasm_natives. */
static void moycore_wasm_covers(NativeSymbol *t, uint32_t n)
{
    const struct { const char *name; void *fn; void **keep; } rows[] = {
        {"cls", (void *)x_cls, (void **)&g_covers.cls},
        {"rect", (void *)x_rect, (void **)&g_covers.rect},
        {"draw_layer", (void *)x_layer, (void **)&g_covers.layer},
        {"blit", (void *)x_blit, (void **)&g_covers.blit},
        {"blit565", (void *)x_blit565, (void **)&g_covers.blit565},
    };
    if (moy_glass_k_cover == NULL) return;
    for (uint32_t i = 0; i < n; i++) {
        for (size_t k = 0; k < sizeof rows / sizeof rows[0]; k++) {
            if (strcmp(t[i].symbol, rows[k].name) == 0) {
                *rows[k].keep = t[i].func_ptr;
                t[i].func_ptr = rows[k].fn;
            }
        }
    }
}
#endif

#endif
