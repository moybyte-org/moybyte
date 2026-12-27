// moy_game_back: what crosses the restarts into and out of a game's start
// (moy_game_boot.c), in LP memory: it outlives a restart, a crash and a
// watchdog's reset, and not a power cut, after which the console starts as
// ever. The state says how far the game's start came, so a console that finds
// ASKED or RUNS knows the game never ended by itself.
#ifndef MOY_GAME_BACK_H
#define MOY_GAME_BACK_H

#include <stdbool.h>
#include <stdint.h>
#include "moy_l2.h"

enum { MOY_BACK_NONE = 0, MOY_BACK_ASKED, MOY_BACK_RUNS, MOY_BACK_DONE };

typedef struct {
    uint32_t magic, sum;
    uint32_t file_n, file_crc;      // the launch file's (moy_game_file.h)
    uint32_t left_ms;               // the console's uptime at the ask, the game's at its end
    int32_t code;                   // the game's exit status
    uint8_t state, end, light;      // end: MOY_PLAY_END_*
    // What its pause card changed, each 1 more than what it is now, 0 where it is as it was: the
    // console takes them over (runtime/run/game_boot.py's settle).
    uint8_t volume, bright, pad;    // levels of 0 to 7, and the stick beside (1) or on top (2)
    uint8_t again;                  // its starts from the card's Restart
    uint8_t spare;
    char err[156];                  // why it failed, "" none
} moy_game_back_t;

#ifdef MOY_GAME_STARTS
// The record as this start found it, read once at its beginning; state NONE
// for none, one that does not sum up, or a power-on's.
const moy_game_back_t *moy_game_back(void);
// The next start runs the game of the launch file of `n` bytes and checksum
// `crc` (moy_game_file.h), its panel lit at `light`, once every queued save is
// written. Returns only while this image is an update not proved yet.
void moy_game_go(int light, uint32_t n, uint32_t crc);
// app_main's: the game's task made in place of the VM's.
bool moy_game_boot(void);
// This start is the console's from a game's: no animation, no chime.
bool moy_game_returning(void);
// The place the launcher lands on then: the launch file's resume record, "".
const char *moy_game_resume(void);
// The quiet screen, the game's name and cover, into the panel's buffer: false
// where there is no launch file to read them from.
bool moy_game_screen(uint16_t *fb);

// The kernel's half (moy_kernel.c): the serial port and the kernel's kept
// blocks, then the panel.
void moy_kernel_game_up(void);
void moy_kernel_game_light(void);
#else
static inline const moy_game_back_t *moy_game_back(void) {
    static const moy_game_back_t none;
    return &none;
}
static inline bool moy_game_boot(void) {
    return false;
}
static inline bool moy_game_returning(void) {
    return false;
}
static inline const char *moy_game_resume(void) {
    return "";
}
static inline bool moy_game_screen(uint16_t *fb) {
    (void)fb;
    return false;
}
#endif

#endif // MOY_GAME_BACK_H
