// moy_ppa: the PPA's C entries the kernel's compositors take (modmoy_ppa.c).

#ifndef MOY_PPA_H
#define MOY_PPA_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "moy_l2.h"
#include "sdkconfig.h"

// The PSRAM cache line (the L2's): what every DMA end, every strict
// esp_cache_msync range and every PPA out picture is aligned to.
#define MOY_CACHE_LINE (moy_l2_is_game() ? MOY_L2_GAME_LINE : MOY_L2_LINE)
#define MOY_CACHE_MASK ((uintptr_t)MOY_CACHE_LINE - 1u)
#define MOY_LINE_PX (MOY_CACHE_LINE / 2)   // the RGB565 pixels a line holds

// What a k entry answers before init(): no PPA to be had, which is not an
// error (the driver's errors are ESP_FAIL, -1, and the positive ESP_ERR_*).
#define MOY_PPA_K_OFF (-2)

bool moy_ppa_k_init(void);      // init()'s, with no VM: whether the engine is there
// `s16`: the scale in sixteenths, the engine's step.
int moy_ppa_k_scale(uint16_t *dst, int dw, int dh, int dx, int dy, const uint16_t *src, int sw,
                    int sh, int s16);
int moy_ppa_k_scale_nb(uint16_t *dst, int dw, int dh, int dx, int dy, const void *src, int sw,
                       int sh, int s16);
// The game composite's crisp path (native/moy_glass/moy_present_game.c).
int moy_ppa_k_crisp(uint16_t *dst, int dw, int dh, int dx, int dy, const uint16_t *src, int sw,
                    int sh, int scale, bool defer);
long moy_ppa_k_snap(uint8_t *scr, size_t len, const uint8_t *frame, size_t n);
long moy_ppa_k_copy_scale(uint16_t *dst, int dw, int dh, int dx, int dy, uint8_t *scr,
                          size_t len, const uint8_t *frame, int sw, int sh, int s16x,
                          int s16y);
int moy_ppa_k_rotate_sized(uint16_t *dst, int dw, int dh, int dx, int dy, const uint16_t *src,
                           int sw, int sh, int s16x, int s16y, int angle, bool nb);
// Move a box inside one picture by dy rows; 0 where it takes none.
int moy_ppa_k_shift(uint16_t *px, size_t bytes, int stride, int x, int y, int w, int h, int dy);
// The block `blk` (x, y, w, h) of the sw by sh picture `src`, scaled and turned by `angle`
// (0, 90 or 270 counter-clockwise), at (dx, dy) of `dst`; done when it returns.
int moy_ppa_k_place(uint16_t *dst, int dw, int dh, int dx, int dy, const uint16_t *src, int sw,
                    int sh, const int *blk, int s16x, int s16y, int angle);
void moy_ppa_k_copied(void);
void moy_ppa_k_sync(void);
void moy_ppa_k_snap_wait(void);
// The layer restore's copy (native/moy_gfx's lr_start and lr_wait).
bool moy_ppa_k_layer(uint16_t *dst, const uint16_t *src, size_t npix);
bool moy_ppa_k_layer_land(void);

#endif // MOY_PPA_H
