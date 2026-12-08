// The installer's screen: the kernel's boot splash (native/moy_gfx's
// moy_splash, the picture the console boots to) with a status line and a
// track, drawn into the panel's framebuffer at the geometry the board gives
// the kernel's screens (MOY_KERNEL_PANEL_W, _H, _ROT, _SWAP).

#if MOY_INSTALLER_SCREEN

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "driver/usb_serial_jtag.h"
#include "esp_heap_caps.h"
#include "freertos/FreeRTOS.h"

#include "installer.h"
#include "moy_scr.h"

#define W MOY_KERNEL_PANEL_W
#define H MOY_KERNEL_PANEL_H
#define ROT MOY_KERNEL_PANEL_ROT
#define BAND_ROWS 8
#define SCRATCH 12288               // the kernel's: every printable byte at its sizes
#define FB_W ((ROT == 90 || ROT == 270) ? H : W)
#define FB_H ((ROT == 90 || ROT == 270) ? W : H)

static uint16_t *s_fb, *s_band;
static void *s_scratch;
static char s_status[96];
static int s_permille = -2;

int screen_up(const char **what) {
    s_scratch = heap_caps_malloc(SCRATCH, MALLOC_CAP_8BIT);
    s_band = heap_caps_malloc((size_t)W * BAND_ROWS * 2, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    if (s_scratch == NULL || s_band == NULL) {
        *what = "no memory";
        return -1;
    }
    return panel_up(&s_fb, what);
}

void screen_show(const char *status, int permille) {
    if (s_fb == NULL || (permille == s_permille && strcmp(status, s_status) == 0)) {
        return;
    }
    s_permille = permille;
    strncpy(s_status, status, sizeof(s_status) - 1);
    moy_scr_t s;
    memset(&s, 0, sizeof(s));
    s.fb = s_fb;
    s.fb_w = FB_W;
    s.w = W;
    s.h = H;
    s.rot = ROT;
    s.swap = MOY_KERNEL_PANEL_SWAP;
    if (ROT != 0) {
        s.band = s_band;
        s.band_rows = BAND_ROWS;
    }
    s.scratch = s_scratch;
    s.scratch_n = SCRATCH;
    moy_splash(&s, moy_splash_day, permille, status, strlen(status));
    panel_present();
}

// The framebuffer, every eighth pixel of every eighth row, panel-native and
// as the panel takes it: "MOYINST shot W H", then H lines of W four-digit hex
// pixels.
void screen_shot(void) {
    if (s_fb == NULL) {
        inst_log("shot none");
        return;
    }
    const int k = 8, w = FB_W / k, h = FB_H / k;
    inst_log("shot %d %d swap=%d", w, h, MOY_KERNEL_PANEL_SWAP);
    char *line = malloc((size_t)w * 4 + 2);
    if (line == NULL) {
        return;
    }
    static const char HEX[] = "0123456789abcdef";
    for (int y = 0; y < h; y++) {
        const uint16_t *row = s_fb + (size_t)y * k * FB_W;
        for (int x = 0; x < w; x++) {
            uint16_t v = row[x * k];
            for (int d = 0; d < 4; d++) {
                line[x * 4 + d] = HEX[(v >> (12 - 4 * d)) & 15];
            }
        }
        line[w * 4] = '\n';
        usb_serial_jtag_write_bytes(line, (size_t)w * 4 + 1, pdMS_TO_TICKS(1000));
    }
    free(line);
}

#endif
