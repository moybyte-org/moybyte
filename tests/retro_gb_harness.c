// gnuboy with no console, for tests/test_retro_gb_line.py: ROM FRAMES OUT,
// each frame's RGB565 to OUT.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#include "gnuboy.h"

static uint8_t g_picture[160 * 144 * 2];
static int16_t g_sound[4096];

static void shown(void *buffer) {
    (void)buffer;
}

static void heard(void *buffer, size_t n) {
    (void)buffer, (void)n;
}

// What the port gives the core (experiments/retro_go/port/).
void *moy_rg_room_try(size_t n) {
    return malloc(n);
}

int moy_rg_opened_kib(void) {
    return -1;
}

int main(int argc, char **argv) {
    if (argc != 4) {
        return 2;
    }
    gnuboy_init(32000, GB_AUDIO_STEREO_S16, GB_PIXEL_565_LE, shown, heard);
    gnuboy_set_framebuffer(g_picture);
    gnuboy_set_soundbuffer(g_sound, 2048);
    if (gnuboy_load_rom_file(argv[1]) < 0) {
        return 1;
    }
    FILE *out = fopen(argv[3], "wb");
    if (out == NULL) {
        return 1;
    }
    gnuboy_set_palette(GB_PALETTE_DMG);
    gnuboy_reset(true);
    for (int i = atoi(argv[2]); i > 0; i--) {
        gnuboy_run(true);
        fwrite(g_picture, sizeof g_picture, 1, out);
    }
    return fclose(out) == 0 ? 0 : 1;
}
