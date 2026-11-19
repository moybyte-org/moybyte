"""The crisp composite (`moy_ppa_k_crisp`) and the desk's cover through it.

The P4's PPA scaler is bilinear, and the cover (`blit_cover`, a live
wallpaper's frame scaled over the whole desk) is the CPU kernel's
nearest-neighbour pixels on every tier. The crisp composite keeps those
bytes: the kernel expands each band of rows into internal SRAM and the PPA
ships the band 1:1, clipped as the kernel clips. Two halves are held here.

The C body runs on the host, COMPILED from modmoy_ppa.c rather than
transcribed (tests/test_moy_flush_c.py says why): the function is cut out of
the file and built against stub ESP-IDF types whose submit does what the
engine does with a 1:1 block, a copy, and checks what the driver checks
(the out picture's alignment and size, the block inside it). Every geometry
-- a game composite that fits, a cover that overflows every edge, offsets
that split a source pixel -- must give the kernel's bytes.

P4SystemCanvas's routing runs on the host canvas with a fake engine whose
`crisp` is the kernel itself: what it pins is which source and geometry the
cover hands the engine (a palette frame's visible rect resolved into 565
first), and that the bytes are the CPU cover's.
"""

import importlib.util as ilu
import os
import random
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PPA_C = ROOT / "native" / "p4" / "moy_ppa" / "modmoy_ppa.c"
GFX = ROOT / "native" / "moy_gfx"

_STUBS = r'''
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MOY_CACHE_MASK ((uintptr_t)63)
#define MALLOC_CAP_INTERNAL 1
#define MALLOC_CAP_DMA 2
#define ESP_OK 0
#define ESP_CACHE_MSYNC_FLAG_DIR_C2M 1
#define ESP_CACHE_MSYNC_FLAG_UNALIGNED 2
typedef int esp_err_t;
enum { PPA_SRM_COLOR_MODE_RGB565, PPA_SRM_ROTATION_ANGLE_0, PPA_ALPHA_NO_CHANGE,
       PPA_TRANS_MODE_NON_BLOCKING };
typedef struct {
    const void *buffer;
    uint32_t pic_w, pic_h, block_w, block_h, block_offset_x, block_offset_y;
    int srm_cm;
} ppa_in_pic_blk_config_t;
typedef struct {
    void *buffer;
    uint32_t buffer_size, pic_w, pic_h, block_offset_x, block_offset_y;
    int srm_cm;
} ppa_out_pic_blk_config_t;
typedef struct {
    ppa_in_pic_blk_config_t in;
    ppa_out_pic_blk_config_t out;
    int rotation_angle;
    float scale_x, scale_y;
    bool mirror_x, mirror_y, rgb_swap, byte_swap;
    int alpha_update_mode, mode;
} ppa_srm_oper_config_t;

void mg_blit565_scale(uint16_t *dst, size_t dcap, int dw, int dh, int dx, int dy,
                      const uint16_t *src, size_t scap, int sw, int sh, int scale);

static void *s_srm = (void *)1;
static volatile uint32_t s_submitted;
static int s_ships;
static bool ppa_wait(uint32_t keep) { (void)keep; return true; }
static void *heap_caps_aligned_alloc(size_t a, size_t n, int caps) {
    (void)caps;
    return aligned_alloc(a, n);
}
static void heap_caps_free(void *p) { free(p); }
static esp_err_t esp_cache_msync(void *p, size_t n, int flags) {
    (void)p; (void)n; (void)flags;
    return ESP_OK;
}
static esp_err_t ppa_submit_srm(const ppa_srm_oper_config_t *op) {
    const ppa_out_pic_blk_config_t *o = &op->out;
    const ppa_in_pic_blk_config_t *i = &op->in;
    if (((uintptr_t)o->buffer & 63u) != 0 || (o->buffer_size & 63u) != 0
            || (size_t)o->pic_w * o->pic_h * 2u > o->buffer_size
            || o->block_offset_x + i->block_w > o->pic_w
            || o->block_offset_y + i->block_h > o->pic_h
            || op->scale_x != 1.0f || op->scale_y != 1.0f) {
        fprintf(stderr, "driver refuses the op\n");
        exit(3);
    }
    for (uint32_t r = 0; r < i->block_h; r++) {
        memcpy((uint16_t *)o->buffer + (size_t)(o->block_offset_y + r) * o->pic_w
                   + o->block_offset_x,
               (const uint16_t *)i->buffer + (size_t)(i->block_offset_y + r) * i->pic_w
                   + i->block_offset_x,
               (size_t)i->block_w * 2u);
    }
    s_ships++;
    s_submitted--;
    return ESP_OK;
}
'''

_MAIN = r'''
static int one(int dw, int dh, int dx, int dy, int sw, int sh, int scale, unsigned seed) {
    size_t n = (size_t)dw * (size_t)dh;
    uint16_t *a = aligned_alloc(64, (n * 2u + 63u) & ~(size_t)63u);
    uint16_t *b = aligned_alloc(64, (n * 2u + 63u) & ~(size_t)63u);
    uint16_t *s = malloc((size_t)sw * (size_t)sh * 2u);
    for (size_t k = 0; k < n; k++) {
        a[k] = b[k] = (uint16_t)(k * 2654435761u >> 7);
    }
    srand(seed);
    for (int k = 0; k < sw * sh; k++) {
        s[k] = (uint16_t)rand();
    }
    mg_blit565_scale(a, n, dw, dh, dx, dy, s, (size_t)sw * sh, sw, sh, scale);
    int r = moy_ppa_k_crisp(b, dw, dh, dx, dy, s, sw, sh, scale, false);
    int same = memcmp(a, b, n * 2u) == 0;
    free(a);
    free(b);
    free(s);
    if (r != 0 || !same) {
        printf("FAIL %d %d %d %d %d %d %d r=%d same=%d\n", dw, dh, dx, dy, sw, sh, scale, r,
               same);
        return 1;
    }
    return 0;
}

int main(void) {
    int bad = 0, runs = 0;
    static const int pics[][2] = { { 1024, 600 }, { 1280, 800 }, { 800, 1280 }, { 96, 70 } };
    static const int srcs[][2] = { { 320, 240 }, { 128, 128 }, { 37, 23 }, { 300, 200 } };
    /* the bands' size and count crisp_release(bytes, count) sets */
    static const int bands[][2] = { { 64 * 1024, 2 }, { 32 * 1024, 2 }, { 64 * 1024, 1 },
                                    { 4096, 2 } };
    for (int g = 0; g < 4; g++) {
    crisp_free_bands();
    s_band_bytes = (size_t)bands[g][0];
    s_band_n = bands[g][1];
    for (int p = 0; p < 4; p++) {
        int dw = pics[p][0], dh = pics[p][1];
        for (int q = 0; q < 4; q++) {
            int sw = srcs[q][0], sh = srcs[q][1];
            int cover = (dw + sw - 1) / sw, c2 = (dh + sh - 1) / sh;
            if (c2 > cover) cover = c2;
            if (cover < 1) cover = 1;
            /* the cover: centred, cropped on every edge it overflows */
            bad += one(dw, dh, (dw - sw * cover) / 2, (dh - sh * cover) / 2, sw, sh, cover,
                       (unsigned)runs++);
            /* a fitting composite, and offsets that split a source pixel */
            for (int scale = 1; scale <= 5; scale++) {
                bad += one(dw, dh, (dw - sw * scale) / 2, (dh - sh * scale) / 2, sw, sh, scale,
                           (unsigned)runs++);
                bad += one(dw, dh, -3, -scale - 1, sw, sh, scale, (unsigned)runs++);
                bad += one(dw, dh, dw - 7, dh - 5, sw, sh, scale, (unsigned)runs++);
            }
        }
    }
    }
    /* nothing visible: drawn as nothing; a row off the cache line: refused */
    uint16_t *z = aligned_alloc(64, 1024 * 600 * 2);
    uint16_t s[4] = { 0 };
    if (moy_ppa_k_crisp(z, 1024, 600, 2000, 0, s, 2, 2, 3, false) != 0) bad++;
    if (moy_ppa_k_crisp(z, 1000, 600, 0, 0, s, 2, 2, 3, false) != -1) bad++;
    free(z);
    printf("runs %d ships %d bad %d\n", runs, s_ships, bad);
    return bad != 0;
}
'''


def _cut(src, head, tail):
    i = src.index(head)
    return src[i:src.index(tail, i)]


def _crisp_body():
    src = PPA_C.read_text(encoding="utf-8")
    bands = _cut(src, "#define CRISP_BAND_BYTES", "\n// crisp_release(")
    fn = _cut(src, "int moy_ppa_k_crisp(uint16_t *dst_px", "\n}\n") + "\n}\n"
    return bands + "\n" + fn


def test_the_crisp_composite_is_the_kernels_bytes_on_every_geometry(tmp_path):
    cc = shutil.which(os.environ.get("CC", "cc"))
    if cc is None:
        pytest.skip("no C compiler")
    c = tmp_path / "crisp.c"
    c.write_text(_STUBS + _crisp_body() + _MAIN, encoding="utf-8")
    exe = str(tmp_path / "crisp")
    build = subprocess.run(
        [cc, "-std=c11", "-O1", "-g", "-Wall", "-Werror", "-Wno-unused-function",
         "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
         "-ffunction-sections", "-fdata-sections", "-Wl,--gc-sections",
         "-DMOY_PIXEL_RGB565", "-I", str(GFX), "-I", str(GFX / "libmoy"),
         str(c), str(GFX / "moy_gfx_kernels.c"), "-o", exe],
        capture_output=True, text=True)
    assert build.returncode == 0, build.stderr[-3000:]
    out = subprocess.run([exe], capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stdout[-2000:] + out.stderr[-2000:]
    assert "bad 0" in out.stdout


# -- the cover's routing ---------------------------------------------------------


class KernelPpa:
    """moy_ppa's `crisp` as the kernel draws it, recording each call."""

    def __init__(self, gfx, takes=True):
        self.gfx = gfx
        self.takes = takes
        self.calls = []

    def crisp(self, dst, dw, dh, dx, dy, src, sw, sh, scale):
        self.calls.append((dw, dh, dx, dy, sw, sh, scale, len(src)))
        if not self.takes:
            return False
        self.gfx.blit565_scale(dst, dw, dh, dx, dy, src, sw, sh, scale)
        return True


@pytest.fixture
def p4():
    from runtime import host_canvas
    host_canvas.install()
    spec = ilu.spec_from_file_location("p4_canvas_cover", ROOT / "device" / "p4_canvas.py")
    mod = ilu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    yield mod, host_canvas
    mod.P4SystemCanvas._ppa = None


def _covers(mod, host_canvas, w, h, frame_of, ppa):
    """The cover of one frame on a P4 canvas through `ppa`, and on one with
    no engine (the CPU kernel)."""
    out = []
    for engine in (ppa, None):
        mod.P4SystemCanvas._ppa = engine
        sc = mod.P4SystemCanvas(host_canvas.HostCompositor(w, h), font_scale=1)
        gc = host_canvas.make_canvas(320, 240)
        rnd = random.Random(7)
        gc._buf[:] = bytes(rnd.randrange(256) for _ in range(len(gc._buf)))
        sc.blit_cover(gc, frame_of(gc))
        out.append(bytes(sc._buf))
    return out


@pytest.mark.parametrize("size", [(1024, 600), (1280, 800), (1000, 590)])
def test_a_palette_frames_cover_is_its_visible_rect_through_the_engine(p4, size):
    mod, host_canvas = p4
    rnd = random.Random(3)
    idx = bytearray(rnd.randrange(64) for _ in range(320 * 240))
    ppa = KernelPpa(host_canvas.make_canvas(1, 1)._gfx)
    eng, cpu = _covers(mod, host_canvas, *size, lambda gc: (idx, 320, 240, 1), ppa)
    assert eng == cpu
    (dw, dh, dx, dy, sw, sh, scale, n), = ppa.calls
    w, h = size
    assert (dw, dh) == size and n == sw * sh * 2
    # the rect the desk shows, and no source column or row it does not
    assert dx <= 0 and dy <= 0 and dx > -scale and dy > -scale
    assert dx + sw * scale >= w and dx + (sw - 1) * scale < w
    assert dy + sh * scale >= h and dy + (sh - 1) * scale < h
    if size == (1024, 600):
        assert (dx, dy, sw, sh, scale) == (0, 0, 256, 150, 4)


@pytest.mark.parametrize("kind", ["canvas", "frame565"])
def test_a_direct_colour_cover_goes_to_the_engine_whole(p4, kind):
    mod, host_canvas = p4
    frame565 = bytearray(random.Random(5).randrange(256) for _ in range(320 * 240 * 2))
    ppa = KernelPpa(host_canvas.make_canvas(1, 1)._gfx)
    of = (lambda gc: None) if kind == "canvas" else (lambda gc: (frame565, 320, 240, 2))
    eng, cpu = _covers(mod, host_canvas, 1024, 600, of, ppa)
    assert eng == cpu
    assert ppa.calls == [(1024, 600, -128, -180, 320, 240, 4, 320 * 240 * 2)]


def test_a_refused_cover_is_drawn_by_the_cpu_kernel(p4):
    mod, host_canvas = p4
    idx = bytearray(random.Random(9).randrange(64) for _ in range(320 * 240))
    ppa = KernelPpa(host_canvas.make_canvas(1, 1)._gfx, takes=False)
    eng, cpu = _covers(mod, host_canvas, 1024, 600, lambda gc: (idx, 320, 240, 1), ppa)
    assert len(ppa.calls) == 1 and eng == cpu
