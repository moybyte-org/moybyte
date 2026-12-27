// Held Frame: a game that draws in turn into three pictures and holds each
// (moy_cart_blit_hold): the one shown stays as it is until the next one is
// presented, so the console may show it from here. Every pixel of picture n
// is its number, 1 to 250 and round again.
//
// Right held: its frames are not held ones. A ends it as a crash does
// elsewhere than in U-mode: exit 139, from the thread that draws. B quits.
// pmem 0 counts the pictures, 1 is the last one's number.
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "moybyte/cart.h"

#define W 320
#define H 240
#define PICS 3
#define LAST 250

#ifndef __wasm__
static uint8_t g_pic[PICS][W * H], g_pal[256 * 3];
#endif
static int32_t g_n;

void init(void) {
    moy_pmem(0, 0, 1);
}

void update(float dt) {
    (void)dt;
#ifndef __wasm__
    if (moy_btnp(MOY_A, 0)) {
        exit(139);
    }
#endif
    if (moy_btnp(MOY_B, 0)) {
        moy_quit();
    }
#ifndef __wasm__
    moy_cart_blit_hold(!moy_btn(MOY_RIGHT, 0));
#endif
}

void draw(void) {
    int32_t number = 1 + g_n % LAST;
#ifndef __wasm__
    for (int i = 0; i < 256; i++) {
        g_pal[3 * i] = g_pal[3 * i + 1] = g_pal[3 * i + 2] = (uint8_t)i;
    }
    memset(g_pic[g_n % PICS], number, W * H);
    moy_blit(g_pic[g_n % PICS], g_pal);
#else
    moy_cls(number & 63);
#endif
    g_n++;
    moy_pmem(0, g_n, 1);
    moy_pmem(1, number, 1);
}
