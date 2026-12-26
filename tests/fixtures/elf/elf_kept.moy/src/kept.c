// kept: a native game with no wasm module that calls each of a game's channels
// (native/moy_elf/moy_os.h, A GAME'S CHANNELS). A press of A adds one to cell 7
// of its pmem, beeps, and writes the count to its file saves/n; B returns 0
// (it quits). Its frame's first three pixels are the cell as the run found or
// left it, the file's byte as the run found or left it, and what its last
// write answered (0: written). Its stream is a tone, as much as fits.
#include <stdint.h>

#include "moybyte/game.h"

static const char FILE_[] = "saves/n";

int main(int argc, char **argv) {
    (void)argc;
    (void)argv;
    moy_canvas c;
    uint8_t *px = moy_game_screen(&c);
    int32_t cells[256];
    uint8_t kept = 0;
    int wrote = 0;
    if (px == NULL || moy_game_cells(cells) != 0) {
        return 2;
    }
    moy_game_read(FILE_, sizeof FILE_ - 1, 0, &kept, 1);
    moy_frame_t f;
    while (moy_game_frame(&f, NULL)) {
        if (f.pressed & MOY_BIT(MOY_BTN_B)) {
            return 0;
        }
        if (f.pressed & MOY_BIT(MOY_BTN_A)) {
            cells[7]++;
            kept = (uint8_t)cells[7];
            moy_game_pmem(cells, 256);
            moy_game_sound(2, 440, 50);     // beep(440, 50)
            wrote = moy_game_write(FILE_, sizeof FILE_ - 1, &kept, 1);
        }
        int16_t pcm[256];
        for (int i = 0; i < 256; i++) {
            pcm[i] = (int16_t)(i & 32 ? 4000 : -4000);
        }
        moy_game_snd(pcm, 256);
        moy_cls(&c, 1);
        px[0] = (uint8_t)cells[7];
        px[1] = kept;
        px[2] = (uint8_t)-wrote;
        moy_present(px, (size_t)c.w * (size_t)c.h);
    }
    return 0;
}
