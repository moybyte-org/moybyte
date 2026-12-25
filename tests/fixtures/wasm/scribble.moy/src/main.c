// Scribble: a frame is one colour, a green that steps each frame, blitted as
// RGB565 from one buffer, and the first thing the next update does is fill
// that buffer with SCRIBBLE. The console shows a frame it was handed at the
// present: whole greens, never SCRIBBLE and never two colours
// (tests/glass/test_compiled.py). cfg("sized") 1: the frame is 240x160,
// shown in the screen's rows 13 to 226 (cart.h's moy_cart_blit565_sized,
// a native module's), and the screen's size where the console takes none; 2: two
// such frames, then drawn ones, of one colour; 3: 512x240, a frame wider
// than the screen.
#include <stdint.h>

#include "moybyte/cart.h"

#define W 320
#define H 240
#define FW 240
#define FH 160
#define WIDE_W 512
#define WIDE_H 240
#define SCRIBBLE 0xF81Fu

static uint16_t buf[WIDE_W * WIDE_H];
static int32_t sized, frames;

static void fill(uint16_t c) {
    for (int i = 0; i < WIDE_W * WIDE_H; i++) {
        buf[i] = c;
    }
}

void init(void) {
    char b[4];
    sized = moy_cfg("sized", 5, b, sizeof b) > 0 ? b[0] - '0' : 0;
}

void update(float dt) {
    (void)dt;
    fill(SCRIBBLE);
}

void draw(void) {
    fill((uint16_t)((1 + frames++ % 62) << 5));
#ifndef __wasm__
    if (sized == 2 && frames > 2) {     // drawn, after two sized ones
        moy_cls(8);
        return;
    }
    if (sized && moy_cart_blit565_sized(buf, sized == 3 ? WIDE_W : FW, sized == 3 ? WIDE_H : FH, 0, 13, W, 213)) {
        return;
    }
#endif
    moy_blit565(buf);
}

void par_item(int32_t i, int32_t arg) {
    (void)i;
    (void)arg;
}
