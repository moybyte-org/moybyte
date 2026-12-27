// moy_l2: which of a P4's two starts this is, and the L2 cache line it has. A
// console's has 256 KB of L2 cache in 64-byte lines, and the SRAM beside it in
// the heap; a game's (moy_game_boot.c) has the whole 512 KB, in 128-byte lines,
// and no console. What aligns a buffer for the PPA, the GDMA or a cache
// write-back goes by the start's line, and not by ESP-IDF's config, which names
// the one the image is linked for. A board whose image has one start is always
// a console's.
#ifndef MOY_L2_H
#define MOY_L2_H

#include <stdbool.h>

// Its own: a file that took them after this one would get the board with one start.
#include "moy_platform.h"
#ifdef MOY_ON_BOARD
#include "sdkconfig.h"
#endif

#define MOY_L2_LINE 64                  // a console's start
#define MOY_L2_GAME_LINE 128            // a game's

#if defined(MOY_ON_BOARD) && CONFIG_IDF_TARGET_ESP32P4 && CONFIG_CACHE_L2_CACHE_512KB
#define MOY_GAME_STARTS 1
// This start runs one game.
bool moy_l2_is_game(void);
// The next start runs one game. Spent as that start begins: what ends it, a
// crash, a hang or a restart, is followed by a console's.
void moy_l2_ask_game(void);
#else
static inline bool moy_l2_is_game(void) {
    return false;
}
#endif

#endif // MOY_L2_H
