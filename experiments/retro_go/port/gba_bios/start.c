// What the open BIOS does at a reset before it starts the game (core.s's
// reset_vector): the memory and the registers cleared, and no picture. Its
// own logo.c, which drew one, is not built.
#include <tonc.h>

extern void swi_RegisterRamReset(u32 flags);

void DrawLogo(void) {
    swi_RegisterRamReset(0xFF);
}
