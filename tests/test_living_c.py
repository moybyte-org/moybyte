"""What a moving wallpaper's cart may say (native/moy_gfx/moy_swarm.c,
moy_stamp.c), any of it, against a sanitizer: no light and no sprite reads or
writes past its own memory or the picture's."""

import shutil
import subprocess
from pathlib import Path

import pytest

GFX = Path(__file__).resolve().parent.parent / "native" / "moy_gfx"
CC = shutil.which("cc")

SRC = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "moy_swarm.h"

static unsigned seed = 1;
static int r(int a, int b) {            // from a to b
    seed = seed * 1103515245u + 12345u;
    return a + (int)((seed >> 12) % (unsigned)(b - a + 1));
}

// A number in its range, and now and then any a file may hold.
static int odd(int a, int b) {
    return r(0, 30) ? r(a, b) : r(-32768, 32767);
}

static void lights(void) {
    int w = r(60, 200), h = r(60, 200), sc = r(1, 3);
    int16_t place[7] = {(int16_t)r(0, w / 2), (int16_t)r(0, h / 2), (int16_t)r(w / 2, w), (int16_t)r(h / 2, h),
                        0, 0, (int16_t)r(1, 3)};
    int left = w - place[6] * MOY_SWARM_ART, top = h - place[6] * MOY_SWARM_ART;
    place[4] = (int16_t)(left > 0 ? r(0, left) : 0);
    place[5] = (int16_t)(top > 0 ? r(0, top) : 0);
    if (!r(0, 5)) place[r(0, 6)] = (int16_t)odd(-3, 300);
    void *mem = malloc(mg_swarm_bytes());
    if (mg_swarm_start(mem, w, h, sc, place, (uint32_t)r(1, 1 << 19)) == 0) {
        size_t n = (size_t)w * h * sc * sc;
        uint8_t *pix = malloc(n), *was = malloc(n), *glow = malloc(6 * 4 * 256), *art = calloc(1, 32 * 32);
        int16_t *spots = malloc(40 * 4 * sizeof(int16_t));
        for (size_t i = 0; i < n; i++) was[i] = pix[i] = (uint8_t)r(0, 255);
        for (int i = 0; i < 6 * 4 * 256; i++) glow[i] = (uint8_t)r(0, 255);
        uint8_t inks[16];
        for (int i = 0; i < 16; i++) inks[i] = (uint8_t)(i ? r(0, 6) : 255);
        int16_t nums[4] = {(int16_t)odd(1, 240), (int16_t)odd(1, 20), (int16_t)r(0, 1), (int16_t)r(0, 1)};
        for (int k = 0; k < 60; k++) {
            if (!r(0, 6)) {
                for (int i = 0; i < 32 * 32; i++) art[i] = (uint8_t)(r(0, 3) ? 0 : r(0, 15));
            }
            if (!r(0, 9)) nums[0] = (int16_t)odd(1, 240);
            mg_swarm_step(mem, pix, glow, art, 32, inks, nums, r(1, 400) / 1000.0f, spots, 40);
        }
        free(pix), free(was), free(glow), free(art), free(spots);
    }
    free(mem);
}

static void sprites(void) {
    int w = r(20, 120), h = r(20, 120), sc = r(1, 3), ox = r(0, sc - 1), oy = r(0, sc - 1);
    int16_t geo[7] = {(int16_t)(w * sc - ox), (int16_t)(h * sc - oy), (int16_t)sc, (int16_t)r(0, ox), (int16_t)r(0, oy),
                      (int16_t)w, (int16_t)h};
    if (!r(0, 5)) geo[r(0, 6)] = (int16_t)odd(-3, 300);
    size_t n = (size_t)(w * sc - ox) * (size_t)(h * sc - oy);
    uint8_t *pix = malloc(n), *was = malloc(n), *sheet = malloc(128 * 128);
    moy_stamp_pic_t pic;
    for (size_t i = 0; i < n; i++) pix[i] = (uint8_t)r(0, 255);
    for (int i = 0; i < 128 * 128; i++) sheet[i] = (uint8_t)r(0, 63);
    if (mg_stamp_pic(&pic, pix, n, geo)) {
        void *mem = calloc(1, mg_sprites_bytes());
        int16_t *list = calloc(MOY_SPRITES_MOST, MOY_SPRITE * sizeof(int16_t)), *spots = malloc(128 * 4 * sizeof(int16_t));
        uint8_t *looks = malloc(16 * MOY_SPRITES_LOOKS);
        for (int i = 0; i < 16 * MOY_SPRITES_LOOKS; i++) looks[i] = (uint8_t)r(0, 255);
        // (a picture of whole squares: what a sprite covered comes back)
        for (int y = 0; y < pic.gh; y++) {
            for (int x = 0; x < pic.gw; x++) {
                pix[y * pic.gw + x] = (uint8_t)((x + pic.ox) / pic.scale * 7 + (y + pic.oy) / pic.scale * 13);
            }
        }
        memcpy(was, pix, n);
        for (int k = 0; k < 40; k++) {
            int many = r(0, r(0, MOY_SPRITES_MOST));
            for (int i = 0; i < many; i++) {
                int16_t *q = list + i * MOY_SPRITE;
                if (r(0, 2)) continue;
                int16_t one[MOY_SPRITE] = {(int16_t)(r(0, 12) * 8), (int16_t)(r(0, 12) * 8), (int16_t)(r(1, 3) * 8),
                                           (int16_t)(r(1, 3) * 8), (int16_t)r(-40, 140), (int16_t)r(-40, 140), (int16_t)r(0, 3),
                                           (int16_t)r(1, 3), (int16_t)r(-1, 15), (int16_t)r(1, 256),
                                           (int16_t)r(0, MOY_SPRITES_LOOKS - 1)};
                if (!r(0, 60)) one[r(0, 10)] = (int16_t)odd(-3, 300);
                one[6] &= 3;
                memcpy(q, one, sizeof(one));
            }
            for (int i = 0; i < many; i++) {
                if (list[i * MOY_SPRITE + 2] < 1) list[i * MOY_SPRITE + 2] = 8, list[i * MOY_SPRITE + 3] = 8, list[i * MOY_SPRITE + 7] = 1;
            }
            mg_sprites(mem, &pic, sheet, 128, 128, list, many, looks, !r(0, 9), spots, r(1, 128));
        }
        mg_sprites(mem, &pic, sheet, 128, 128, list, 0, looks, 0, spots, 128);
        if (memcmp(pix, was, n) != 0) {
            puts("the picture did not come back");
            exit(1);
        }
        free(mem), free(list), free(spots), free(looks);
    }
    free(pix), free(was), free(sheet);
}

int main(void) {
    for (int i = 0; i < 250; i++) lights();
    for (int i = 0; i < 250; i++) sprites();
    puts("ok");
    return 0;
}
"""


@pytest.mark.skipif(CC is None, reason="no C compiler")
def test_no_light_and_no_sprite_leaves_its_memory(tmp_path):
    (tmp_path / "t.c").write_text(SRC)
    subprocess.run([CC, "-std=gnu11", "-g", "-O1", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                    "-I", str(GFX), str(tmp_path / "t.c"), str(GFX / "moy_swarm.c"), str(GFX / "moy_stamp.c"),
                    "-lm", "-o", str(tmp_path / "t")], check=True)
    got = subprocess.run([str(tmp_path / "t")], capture_output=True, text=True, timeout=120)
    assert (got.returncode, got.stdout) == (0, "ok\n"), got.stderr[-3000:]
