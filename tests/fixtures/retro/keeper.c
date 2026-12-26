// The cart tests/test_retro_leave.py plays: a game with battery memory over
// Retro's own save and pause row (experiments/retro_go/port/moy_rg_save.c,
// moy_rg_match.c) and no emulator. Run with a ROM (the console's `opened`)
// it is the game: a press of A adds one to every byte of its 32 KB, which cell
// 7 of its pmem counts too, and its frame's first pixel is that count. Run with
// none it is the library, whose first pixel is 15, and whose second says a save
// was not kept (moy_rg.h).
#include <stdint.h>
#include <string.h>

#include "moybyte/cart.h"
#include "moy_rg.h"

#ifdef __wasm__
// moy_wasi.c's abort, which the port's Retro-Go modules show the log at.
void moy_rg_halt(int32_t code) {
    (void)code;
    __builtin_trap();
}
#endif

static uint8_t mem[32768];
static int game, unkept;

void init(void) {
    char name[64];
    game = moy_cfg("opened", 6, name, sizeof name) > 0;
    if (game) {
        moy_rg_save_t s = {mem, sizeof mem, NULL, 0, NULL};
        moy_rg_save_open("open.gb", &s);
    }
    unkept = UNKEPT_IS_THERE();
}

void update(float dt) {
    (void)dt;
    if (!game) {
        return;
    }
    moy_rg_update();
    if (moy_btnp(MOY_A, 0)) {
        memset(mem, mem[0] + 1, sizeof mem);
        moy_pmem(7, mem[0], 1);
    }
    moy_rg_save_frame();
}

void draw(void) {
    moy_cls(0);
    moy_pix(0, 0, game ? mem[0] : 15);
    moy_pix(1, 0, unkept);
}
