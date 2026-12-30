// buttons: a native game that plays on whatever is pressed: a row of its 13
// buttons, each lit while it is held. It returns 0 at the stop.
#include <stdint.h>

#include "moybyte/game.h"

int main(int argc, char **argv) {
    (void)argc;
    (void)argv;
    moy_canvas c;
    uint8_t *px = moy_game_screen(&c);
    if (px == NULL) {
        return 2;
    }
    moy_frame_t f;
    while (moy_game_frame(&f, NULL)) {
        moy_cls(&c, 1);
        for (int i = 0; i < 13; i++) {
            moy_rect(&c, 8 + i * 24, 112, 16, 16, f.held & MOY_BIT(i) ? 11 : 5);
        }
        moy_present(px, (size_t)c.w * (size_t)c.h);
    }
    return 0;
}
