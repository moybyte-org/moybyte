// Retro-Go's rg_input.c with its gamepad read the buttons the update took
// (moy_sdl.c's keyboard state, moy_rg.h), read as the emulator asks. Retro-Go's
// own read returns what its input task last polled (every 10 ms, debounced),
// which on two consoles is a different update's buttons: the console's
// buttons have no bounce to take out, and the task still polls the battery.
#include "moy_rg.h"

#define rg_input_read_gamepad rg_input_read_gamepad_polled
#include "rg_input.c"
#undef rg_input_read_gamepad

uint32_t rg_input_read_gamepad(void) {
    step_boundary();
    uint32_t state = 0;
    rg_input_read_gamepad_raw(&state);
    return state;
}
