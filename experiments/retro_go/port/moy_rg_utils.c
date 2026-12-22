// Retro-Go's rg_utils.c with its sleep a yield: it waits on rg_system_timer,
// the frames the emulator has run (moy_rg_system.c), which a frame inside
// never moves, and a core that paces itself by it (PC Engine's vsync) would
// spin there. The console paces the emulator (moy_rg.h).
#include "SDL2/SDL.h"

#define rg_usleep rg_usleep_timed
#include "rg_utils.c"
#undef rg_usleep

void rg_usleep(uint32_t us) {
    (void)us;
    SDL_Delay(0);
}
