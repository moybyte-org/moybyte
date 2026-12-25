// What a Super Nintendo cartridge has beside its ROM, by the header the ROM
// carries: the library asks before it opens a game (library.c), and the module
// again (port/faust/snes.c), which the Files app opens one with too.
#ifndef MOY_SNES_CHIP_H
#define MOY_SNES_CHIP_H

#include <stdint.h>
#include <string.h>

#include "moybyte/cart.h"

// Why this console does not play the ROM file `name`, in words for its player;
// NULL where it does. Two chips are whole computers beside the console's own
// and run too slowly to play; the clocks and a few chips of one or two games
// each the emulator does not have. The first two DSPs, the S-DD1 and the Cx4
// are played.
static const char *snes_unplayed(const char *name) {
    enum { SUB = 0x0F, MAP = 0x25, CHIPS = 0x26, ROM = 0x27, RAM = 0x28, MAKER = 0x2A, SUM = 0x2C };
    static const char NONE[] = "Retro does not play this game's chip.";
    int32_t len = (int32_t)strlen(name), size = moy_read(name, len, 0, NULL, 0);
    uint8_t h[48];
    // The header is at the end of the first 32 KB or of the second, after a
    // copier's 512 bytes where the file has them: where the ROM's sum and its
    // complement agree.
    for (int32_t at = (size & 0x3FF) == 0x200 ? 0x81B0 : 0x7FB0, i = 0;; i++, at += 0x8000) {
        if (i == 2 || moy_read(name, len, at, h, sizeof h) != sizeof h) return NULL;
        if ((h[SUM] ^ h[SUM + 2]) == 0xFF && (h[SUM + 1] ^ h[SUM + 3]) == 0xFF) break;
    }
    int with = h[CHIPS] & 15;
    if (with < 3) return NULL;                                  // a ROM, its RAM, a battery
    switch (h[CHIPS] >> 4) {
    case 0:                                                     // a DSP, the third and fourth not
        return (h[MAP] & 15) == 0 && h[ROM] == 0x0A &&
               ((h[RAM] == 3 && h[MAKER] == 0xB2) || (h[RAM] == 0 && h[MAKER] == 0x33)) ? NONE : NULL;
    case 1:
        return "Super FX game: needs a faster console.";
    case 3:
        return "SA-1 game: needs a faster console.";
    case 4:
        return NULL;
    case 15:
        return h[SUB] == 0x10 ? NULL : NONE;
    }
    return NONE;
}

#endif
