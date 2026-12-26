// Moy on a 128x64 screen of one colour, as an SSD1306 holds it: eight rows a
// page, a byte a column, the top row its low bit.
#pragma once

#include <stdint.h>
#include <string.h>

#include "moy_scr.h"

enum { OLED_W = 128, OLED_H = 64 };

static void oled_paint(moy_scr_t *s, const void *line) {
    moy_scr_fill(s, 0, 0, OLED_W, OLED_H, 0);
    moy_scr_moy(s, 0, 8, 3);
    moy_scr_text(s, MOY_SCR_BOLD, 17, 52, 34, "moybyte", 7, 0xFFFF);
    // The revision on a line of its own, then the two sizes.
    const char *l = line, *rest = strchr(l, ' ');
    if (rest != NULL) {
        moy_scr_text(s, MOY_SCR_SANS, 12, 52, 62, rest + 1, strlen(rest + 1), 0xFFFF);
        moy_scr_text(s, MOY_SCR_SANS, 12, 52, 49, l, (size_t)(rest - l) - 1u, 0xFFFF);
    }
}

// The draws that failed.
static int oled_picture(uint8_t pages[OLED_W * OLED_H / 8], const char *line) {
    static uint16_t px[OLED_W * OLED_H];
    moy_scr_t s = { .fb = px, .fb_w = OLED_W, .w = OLED_W, .h = OLED_H };
    int bad = moy_scr_draw(&s, oled_paint, line);
    memset(pages, 0, OLED_W * OLED_H / 8);
    for (int i = 0; i < OLED_W * OLED_H; i++) {
        // lit from a fifth of full brightness: his coat and feet, not his outline
        int r = px[i] >> 11, g = px[i] >> 5 & 63, b = px[i] & 31;
        if (4 * r + 4 * g + 2 * b > 90) {
            pages[i / OLED_W / 8 * OLED_W + i % OLED_W] |= (uint8_t)(1u << (i / OLED_W % 8));
        }
    }
    return bad;
}
