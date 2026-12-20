// The installer's screen: the kernel's boot splash (native/moy_gfx's
// moy_splash, the picture the console boots to) with a status line and a
// track, Moy and the wordmark standing where every state draws them
// (moy_splash_anchored), drawn into the panel's framebuffer at the geometry
// the board gives the kernel's screens (MOY_KERNEL_PANEL_W, _H, _ROT, _SWAP).
//
// The picture (screen_draw) and the status lines (screen_trouble) are
// portable C: tools/installer_screens.py builds this file on the host with
// MOY_INSTALLER_HOST at each board's geometry and renders every screen the
// installer shows.

#if MOY_INSTALLER_SCREEN

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "moy_scr.h"

#define W MOY_KERNEL_PANEL_W
#define H MOY_KERNEL_PANEL_H
#define ROT MOY_KERNEL_PANEL_ROT
#define BAND_ROWS 8
#define SCRATCH 12288               // the kernel's: every printable byte at its sizes
#define FB_W ((ROT == 90 || ROT == 270) ? H : W)
#define FB_H ((ROT == 90 || ROT == 270) ? W : H)

// The splash with `status` and, for `permille` >= 0, a track, into `fb`
// (FB_W x FB_H, panel-native), through `band` (W x BAND_ROWS) on a turned
// panel, the outline faces lent `scratch` (SCRATCH bytes). The failed draws.
int screen_draw(uint16_t *fb, uint16_t *band, void *scratch, const char *status, int permille) {
    moy_scr_t s;
    memset(&s, 0, sizeof(s));
    s.fb = fb;
    s.fb_w = FB_W;
    s.w = W;
    s.h = H;
    s.rot = ROT;
    s.swap = MOY_KERNEL_PANEL_SWAP;
    if (ROT != 0) {
        s.band = band;
        s.band_rows = BAND_ROWS;
    }
    s.scratch = scratch;
    s.scratch_n = SCRATCH;
    return moy_splash_anchored(&s, moy_splash_day, permille, status, strlen(status));
}

// The status line for a network that cannot be reached: what happened, and
// what else installs.
void screen_trouble(char *line, size_t cap, const char *why) {
    snprintf(line, cap, "%c%s\nUse a card or a cable", why[0] - 32 * (why[0] >= 'a'), why + 1);
}

#if !MOY_INSTALLER_HOST

#include "driver/usb_serial_jtag.h"
#include "freertos/FreeRTOS.h"

#include "installer.h"

static uint16_t *s_fb, *s_band;
static void *s_scratch;
static char s_status[96];
static int s_permille = -2;

int screen_up(const char **what) {
    s_scratch = moy_kalloc(SCRATCH, MOY_LIFE_KEPT, MOY_KMEM_LIBC);
    s_band = moy_kalloc((size_t)W * BAND_ROWS * 2, MOY_LIFE_KEPT, MOY_KMEM_INTERNAL);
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
    screen_draw(s_fb, s_band, s_scratch, status, permille);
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
    char *line = moy_kalloc((size_t)w * 4 + 2, MOY_LIFE_BRIEF, MOY_KMEM_LIBC);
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
    moy_kfree(line);
}

#endif // !MOY_INSTALLER_HOST

#endif // MOY_INSTALLER_SCREEN
