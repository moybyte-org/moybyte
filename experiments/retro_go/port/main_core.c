// A Retro-Go core's entry on a Moybyte compiled cart: Retro-Go's system up
// on the file the run was opened with, then the core's front end
// (retro-core/main/main_<core>.c) as is. build.py names the core:
// MOY_RG_CORE its config namespace, MOY_RG_ENTRY its front end.
#include <string.h>

#include "moybyte/cart.h"
#include "rg_system.h"

void MOY_RG_ENTRY(void);

// The file the console opened the cart with, `open.<ext>`
// (runtime/system/cart_modules.py); `rom.<core>` where none (run_host.py).
static char rom[64] = "rom." MOY_RG_CORE;

void moy_rg_main(void) {
    int32_t n = moy_list("open.", 5, 0, rom, sizeof(rom) - 1);
    rom[n > 0 && n < (int32_t)sizeof(rom) ? n : (int32_t)strlen(rom)] = 0;
    rg_app_t *app = rg_system_init(32000, NULL, NULL);
    app->configNs = MOY_RG_CORE;
    app->romPath = rom;
    app->frameskip = 0;                 // the console paces the frames
    MOY_RG_ENTRY();
}
