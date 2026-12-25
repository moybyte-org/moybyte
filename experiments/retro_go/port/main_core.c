// A Retro-Go core's entry on a Moybyte compiled cart: Retro-Go's system up
// on the file the run was opened with, then the core's front end
// (retro-core/main/main_<core>.c) as is. build.py names the core:
// MOY_RG_CORE its config namespace, MOY_RG_ENTRY its front end.
#include <string.h>

#include "moybyte/cart.h"
#include "moy_rg.h"
#include "rg_system.h"

void MOY_RG_ENTRY(void);

// The file the console opened the cart with, `open.<ext>`
// (runtime/system/cart_modules.py); `rom.<core>` where none (run_host.py).
static char rom[64] = "rom." MOY_RG_CORE;

// A match's emulator reads its ROM and nothing else: no save, no state, no
// settings, no BIOS a console happens to hold (moy_rg.h).
int moy_rg_readable(const char *name) {
    return !moy_rg_match() || strcmp(name, rom) == 0;
}

void moy_rg_main(void) {
    int32_t n = moy_list("open.", 5, 0, rom, sizeof(rom) - 1);
    rom[n > 0 && n < (int32_t)sizeof(rom) ? n : (int32_t)strlen(rom)] = 0;
    rg_app_t *app = rg_system_init(32000, NULL, NULL);
    app->configNs = MOY_RG_CORE;
    app->romPath = rom;
    app->frameskip = 0;                 // unused: moy_rg_draws says which frame is drawn
    MOY_RG_ENTRY();
}
