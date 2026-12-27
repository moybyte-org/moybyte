// The start this harness stands for (native/moy_kernel/moy_l2.h): a console's,
// or with H_GAME a game's own.
#ifndef MOY_L2_H
#define MOY_L2_H

#include <stdbool.h>

static inline bool moy_l2_is_game(void) {
#ifdef H_GAME
    return true;
#else
    return false;
#endif
}

#endif
