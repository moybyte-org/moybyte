// The Game Boy (Color) core's entry on a Moybyte compiled cart: Retro-Go's
// system up, then its gnuboy front end (retro-core/main/main_gbc.c) as is.
#include "rg_system.h"

#ifndef MOY_RG_ROM
#define MOY_RG_ROM "rom.gbc"
#endif

void gbc_main(void);

void moy_rg_main(void) {
    rg_app_t *app = rg_system_init(32000, NULL, NULL);
    app->configNs = "gbc";
    app->romPath = MOY_RG_ROM;
    app->frameskip = 0;                 // the console paces the frames
    gbc_main();
}
