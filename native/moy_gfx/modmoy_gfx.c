// Moybyte moy_gfx: VM-neutral RGB565 pixel kernel for the native compositor.
//
// Operates on caller-provided RGB565 buffers (bytearray/memoryview) with plain
// integer args -- no framebuf/LVGL/MicroPython-object dependency in the hot path,
// so the same C is reusable from a future Lua binding. Every op is fully
// bounds-clamped: a bad coordinate clips rather than overrunning the buffer.
//
// Used by device/device_canvas.py for fast clear/fill/blit and by the banded
// compositors (device/banded_panel.py + native/moy_flush) for packing bands into
// the DMA bounce slots. docs/surface_model_v1.md is the presentation contract.

#include "moy_platform.h"

#include <string.h>
#include <math.h>
#include "py/obj.h"
#include "py/runtime.h"
#include "py/mphal.h"        // mp_hal_ticks_us -- the draw gates' DRAW2 timers

// libmoy -- moy-spec's own raster, vendored into libmoy/ and compiled in with
// MOY_PIXEL_RGB565 (see libmoy/UPSTREAM.md). Some verbs below are thin wrappers
// over it; the rest are still moybyte's own, for reasons that file records.
#include "moy.h"

// The C draw API exported to sibling native modules (moy_lua's libmoy-direct
// verbs, #189) -- declarations only; the definitions sit with the DrawCtx
// machinery they wrap, below.
#include "moy_gfx_base.h"
#include "moy_gfx_capi.h"

// The draw gates read their canvas's row (native/moy_glass): its pixels, its
// draw state and its colour table.
#include "moy_canvas.h"

// #77: build the pixel kernel at -O3 (the ports default to -O2). In-source
// pragma, NOT cmake: source-file properties are directory-scoped and the linked
// object is compiled by the micropython.elf target, which never sees them
// (verified via build.ninja -- the cmake route left the linked object at -O2).
// -O3 not -Ofast: -ffast-math reassociates float arithmetic, and this kernel's
// job is to agree with the goldens pixel for pixel. (The specific reason used
// to be circ's sqrt; that is now an integer walk, so the raster is integer
// throughout and -Ofast would have nothing left to perturb -- the rule stands
// because "no float rewriting in a conformance-checked raster" is the rule,
// not because of one call site.) Measured NULL on the P4 (render slice is MP
// dispatch, not C compute); kept as the S3 experiment -- its slower PSRAM
// (120MHz OCT vs 200MHz HEX) and smaller flash cache make the
// compute/bandwidth split land differently there.
#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC optimize("O3")
#endif

// The COMPOSITOR, which this file and the host's ctypes binding both run and
// once both CONTAINED: fill/fill_rect/blit565/blit565_scale/blit_window/
// scroll_rect/blit_indices(_scale)/text plus the fill-run and libmoy-bridge helpers.
// One copy now; that header says why, and why nothing may be forked back in
// here. INCLUDED AFTER THE PRAGMA on purpose -- its mg_fill_run and canvas
// helpers are `static inline` and are inlined into gate_fill/fill_spans below,
// and GCC refuses to inline across a mismatch in optimization attributes, so a
// header pulled in at -O2 would turn the per-row fill into a per-row call.
#include "moy_gfx_kernels.h"
#include "moy_gfx_dma.h"
#include "moy_canvas.h"
#include "moy_text.h"
#include "moy_backdrop.h"
#include "moy_table.h"
#include "moy_stamp.h"
#include "moy_swarm.h"
#include "moy_shape.h"
#include "moy_path.h"
#include "moy_scr.h"

// The layer restore's copies on a P4 (native/p4/moy_ppa/modmoy_ppa.c), absent
// from every other image; an S3's are moy_gfx_dma.h's, on the pair its fills
// share.
bool moy_ppa_k_layer(uint16_t *dst, const uint16_t *src, size_t npix);
bool moy_ppa_k_layer_land(void);
#pragma weak moy_ppa_k_layer
#pragma weak moy_ppa_k_layer_land

static inline uint16_t *moy_gfx_buf_w(mp_obj_t obj, size_t *npix) {
    mp_buffer_info_t bi;
    moy_fill_door();
    mp_get_buffer_raise(obj, &bi, MP_BUFFER_WRITE);
    *npix = bi.len / 2u;
    return (uint16_t *)bi.buf;
}

static inline const uint16_t *moy_gfx_buf_r(mp_obj_t obj, size_t *npix) {
    mp_buffer_info_t bi;
    moy_fill_door();
    mp_get_buffer_raise(obj, &bi, MP_BUFFER_READ);
    *npix = bi.len / 2u;
    return (const uint16_t *)bi.buf;
}

// fill(buf, npix, color) -- set the first `npix` pixels (clamped to capacity).
static mp_obj_t moy_gfx_fill(mp_obj_t buf_obj, mp_obj_t npix_obj, mp_obj_t color_obj) {
    size_t cap;
    uint16_t *px = moy_gfx_buf_w(buf_obj, &cap);
    mg_fill(px, cap, mp_obj_get_int(npix_obj), mp_obj_get_int(color_obj));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(moy_gfx_fill_obj, moy_gfx_fill);

// fill_start(buf, npix, color) -> True when the fill is on its way by DMA
// (moy_gfx_dma.h), False when it is done; fill_land() waits for it. Every verb
// here waits for it itself.
static mp_obj_t moy_gfx_fill_start(mp_obj_t buf_obj, mp_obj_t npix_obj, mp_obj_t color_obj) {
    size_t cap;
    uint16_t *px = moy_gfx_buf_w(buf_obj, &cap);
    int n = mp_obj_get_int(npix_obj);
    int c = mp_obj_get_int(color_obj);
    if (n > 0 && moy_gfx_dma_fill(px, (size_t)n < cap ? (size_t)n : cap, (uint16_t)c)) {
        return mp_const_true;
    }
    mg_fill(px, cap, n, c);
    return mp_const_false;
}
static MP_DEFINE_CONST_FUN_OBJ_3(moy_gfx_fill_start_obj, moy_gfx_fill_start);

static mp_obj_t moy_gfx_fill_land(void) {
    moy_fill_door();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_gfx_fill_land_obj, moy_gfx_fill_land);

#ifndef MOY_ON_BOARD
void moy_gfx_dma_defer(bool on);
static mp_obj_t moy_gfx_fill_defer(mp_obj_t on) {       // for the tests (moy_gfx_dma.c)
    moy_gfx_dma_defer(mp_obj_is_true(on));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(moy_gfx_fill_defer_obj, moy_gfx_fill_defer);
#endif

// fill_rect(buf, stride_px, x, y, w, h, color) in an RGB565 buffer.
static mp_obj_t moy_gfx_fill_rect(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap;
    uint16_t *px = moy_gfx_buf_w(a[0], &cap);
    mg_fill_rect(px, cap, mp_obj_get_int(a[1]),
                 mp_obj_get_int(a[2]), mp_obj_get_int(a[3]),
                 mp_obj_get_int(a[4]), mp_obj_get_int(a[5]),
                 mp_obj_get_int(a[6]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_fill_rect_obj, 7, 7, moy_gfx_fill_rect);

#ifndef MOY_GFX_NO_TOOLKIT
// backdrop(buf, stride, ox, oy, w, h, rec, bg, swap, cx0, cy0, cx1, cy1) -> the
// shapes drawn, or -1: a theme's backdrop records over the bg fill
// (moy_backdrop.h).
static mp_obj_t moy_gfx_backdrop(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap;
    uint16_t *px = moy_gfx_buf_w(a[0], &cap);
    mp_buffer_info_t rec;
    mp_get_buffer_raise(a[6], &rec, MP_BUFFER_READ);
    int got = mg_backdrop(px, cap, mp_obj_get_int(a[1]), mp_obj_get_int(a[2]),
                          mp_obj_get_int(a[3]), mp_obj_get_int(a[4]), mp_obj_get_int(a[5]),
                          rec.buf, rec.len, (uint16_t)mp_obj_get_int(a[7]),
                          mp_obj_is_true(a[8]), mp_obj_get_int(a[9]), mp_obj_get_int(a[10]),
                          mp_obj_get_int(a[11]), mp_obj_get_int(a[12]));
    return MP_OBJ_NEW_SMALL_INT(got);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_backdrop_obj, 13, 13, moy_gfx_backdrop);

// table(words, lights, mix, tints, moves) -> whether it was made: a moving picture's
// 256 colours as 0xFFRRGGBB words (moy_table.h).
static mp_obj_t moy_gfx_table(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    mp_buffer_info_t out, lights, mix, tints, moves, lamps;
    mp_get_buffer_raise(a[0], &out, MP_BUFFER_WRITE);
    mp_get_buffer_raise(a[1], &lights, MP_BUFFER_READ);
    mp_get_buffer_raise(a[2], &mix, MP_BUFFER_READ);
    mp_get_buffer_raise(a[3], &tints, MP_BUFFER_READ);
    mp_get_buffer_raise(a[4], &lamps, MP_BUFFER_READ);
    mp_get_buffer_raise(a[5], &moves, MP_BUFFER_READ);
    return mp_obj_new_bool(out.len >= 1024
                           && mg_table(out.buf, lights.buf, lights.len, mix.buf,
                                       (int)(mix.len / 4), tints.buf,
                                       (int)(tints.len / (2 * MOY_TABLE_TINT)), lamps.buf,
                                       (int)(lamps.len / (2 * MOY_TABLE_LAMP)), moves.buf,
                                       (int)(moves.len / (2 * MOY_TABLE_MOVE))) == 0);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_table_obj, 6, 6, moy_gfx_table);

// spin(moves, spins, dt) -> whether they turned: table()'s `moves`, dt seconds
// on (moy_table.h).
static mp_obj_t moy_gfx_spin(mp_obj_t moves_in, mp_obj_t spins_in, mp_obj_t dt_in) {
    mp_buffer_info_t moves, spins;
    mp_get_buffer_raise(moves_in, &moves, MP_BUFFER_RW);
    mp_get_buffer_raise(spins_in, &spins, MP_BUFFER_RW);
    int n = (int)(moves.len / (2 * MOY_TABLE_MOVE));
    return mp_obj_new_bool(spins.len / (4 * MOY_TABLE_SPIN) >= (size_t)n
                           && mg_spin(moves.buf, spins.buf, n, mp_obj_get_float_to_f(dt_in)) == 0);
}
static MP_DEFINE_CONST_FUN_OBJ_3(moy_gfx_spin_obj, moy_gfx_spin);

// A plane: None, or (words, x, y, w, h).
static moy_table_plane_t *plane_of(mp_obj_t o, moy_table_plane_t *p, mp_uint_t flags) {
    if (o == mp_const_none) {
        return NULL;
    }
    mp_obj_t *v;
    mp_obj_get_array_fixed_n(o, 5, &v);
    mp_buffer_info_t b;
    mp_get_buffer_raise(v[0], &b, flags);
    p->px = b.buf;
    p->x = mp_obj_get_int(v[1]);
    p->y = mp_obj_get_int(v[2]);
    p->w = mp_obj_get_int(v[3]);
    p->h = mp_obj_get_int(v[4]);
    if (p->w <= 0 || p->h <= 0 || b.len / 4 < (size_t)p->w * (size_t)p->h) {
        mp_raise_ValueError(MP_ERROR_TEXT("plane"));
    }
    return p;
}

// strokes(dst, dw, dh, pix, words, strokes, n, over, edge) -> whether they
// were laid: a picture's blocks through its colours onto a dw x dh RGB565
// one, on the CPU (moy_table.h). moy_ppa.strokes is the P4's.
static mp_obj_t moy_gfx_strokes(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &cap);
    int dw = mp_obj_get_int(a[1]), dh = mp_obj_get_int(a[2]), n = mp_obj_get_int(a[6]);
    mp_buffer_info_t pix, words, st;
    mp_get_buffer_raise(a[3], &pix, MP_BUFFER_READ);
    mp_get_buffer_raise(a[4], &words, MP_BUFFER_READ);
    mp_get_buffer_raise(a[5], &st, MP_BUFFER_READ);
    moy_table_plane_t po, pe, *over = plane_of(a[7], &po, MP_BUFFER_READ),
                      *edge = plane_of(a[8], &pe, MP_BUFFER_READ);
    if (words.len < 1024 || n < 0 || st.len / (2 * MOY_TABLE_STROKE) < (size_t)n || dw <= 0
        || dh <= 0 || pix.len < (size_t)dw * (size_t)dh || cap < (size_t)dw * (size_t)dh
        || !mg_strokes_ok(st.buf, n, dw, dh, pix.buf, over, edge)) {
        return mp_const_false;
    }
    const int16_t *s = st.buf;
    for (int k = 0; k < n; k++, s += MOY_TABLE_STROKE) {
        mg_stroke(dst, dw, pix.buf, words.buf, over, edge, s);
    }
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_strokes_obj, 9, 9, moy_gfx_strokes);

// swarm_start(mem, w, h, scale, place, seed) -> whether it stands; swarm_start()
// -> the bytes `mem` holds. Small lights over a moving picture (moy_swarm.h).
static mp_obj_t moy_gfx_swarm_start(size_t n_args, const mp_obj_t *a) {
    if (n_args < 6) {
        return MP_OBJ_NEW_SMALL_INT(mg_swarm_bytes());
    }
    mp_buffer_info_t mem, place;
    mp_get_buffer_raise(a[0], &mem, MP_BUFFER_RW);
    mp_get_buffer_raise(a[4], &place, MP_BUFFER_READ);
    return mp_obj_new_bool(mem.len >= mg_swarm_bytes() && ((uintptr_t)mem.buf & 7) == 0
                           && place.len >= 14
                           && mg_swarm_start(mem.buf, mp_obj_get_int(a[1]), mp_obj_get_int(a[2]),
                                             mp_obj_get_int(a[3]), place.buf,
                                             (uint32_t)mp_obj_get_int_truncated(a[5])) == 0);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_swarm_start_obj, 0, 6, moy_gfx_swarm_start);

// swarm_step(mem, pix, size, glow, art, stride, inks, nums, dt, spots) -> how
// many places changed, -1 more than `spots` holds. `size` is the bytes of
// the picture `mem` was started for.
static mp_obj_t moy_gfx_swarm_step(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    mp_buffer_info_t mem, pix, glow, art, inks, nums, spots;
    mp_get_buffer_raise(a[0], &mem, MP_BUFFER_RW);
    mp_get_buffer_raise(a[1], &pix, MP_BUFFER_RW);
    mp_get_buffer_raise(a[3], &glow, MP_BUFFER_READ);
    mp_get_buffer_raise(a[4], &art, MP_BUFFER_READ);
    int stride = mp_obj_get_int(a[5]);
    mp_get_buffer_raise(a[6], &inks, MP_BUFFER_READ);
    mp_get_buffer_raise(a[7], &nums, MP_BUFFER_READ);
    mp_get_buffer_raise(a[9], &spots, MP_BUFFER_WRITE);
    if (mem.len < mg_swarm_bytes() || pix.len < (size_t)mp_obj_get_int(a[2])
        || glow.len < MOY_SWARM_GLOW || stride < MOY_SWARM_ART
        || art.len < (size_t)stride * MOY_SWARM_ART || inks.len < 16
        || nums.len < 2 * MOY_SWARM_NUMS) {
        mp_raise_ValueError(MP_ERROR_TEXT("swarm"));
    }
    return MP_OBJ_NEW_SMALL_INT(mg_swarm_step(mem.buf, pix.buf, glow.buf, art.buf, stride, inks.buf,
                                              nums.buf, mp_obj_get_float_to_f(a[8]), spots.buf,
                                              (int)(spots.len / (2 * MOY_STAMP_SPOT))));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_swarm_step_obj, 10, 10, moy_gfx_swarm_step);

// sprites() -> the bytes `mem` holds; sprites(mem) empties it, for a new
// picture; sprites(mem, pix, geo, sheet, sw, sh, list, n, looks, anew, spots)
// -> how many places changed (moy_stamp.h's mg_sprites, whose -1 and -2 it
// answers too, and -3 for a sprite outside its sheet). `geo`: int16 each, the
// buffer's width and height, the picture's scale, ox, oy, width and height.
static mp_obj_t moy_gfx_sprites(size_t n_args, const mp_obj_t *a) {
    if (n_args == 0) {
        return MP_OBJ_NEW_SMALL_INT(mg_sprites_bytes());
    }
    mp_buffer_info_t mem, pix, geo, sheet, list, looks, spots;
    mp_get_buffer_raise(a[0], &mem, MP_BUFFER_RW);
    if (mem.len < mg_sprites_bytes() || ((uintptr_t)mem.buf & 7) != 0 || (n_args > 1 && n_args < 11)) {
        mp_raise_ValueError(MP_ERROR_TEXT("sprites"));
    }
    if (n_args == 1) {
        memset(mem.buf, 0, mg_sprites_bytes());
        return MP_OBJ_NEW_SMALL_INT(0);
    }
    mp_get_buffer_raise(a[1], &pix, MP_BUFFER_RW);
    mp_get_buffer_raise(a[2], &geo, MP_BUFFER_READ);
    mp_get_buffer_raise(a[3], &sheet, MP_BUFFER_READ);
    int sw = mp_obj_get_int(a[4]), sh = mp_obj_get_int(a[5]), n = mp_obj_get_int(a[7]);
    mp_get_buffer_raise(a[6], &list, MP_BUFFER_READ);
    mp_get_buffer_raise(a[8], &looks, MP_BUFFER_READ);
    mp_get_buffer_raise(a[10], &spots, MP_BUFFER_WRITE);
    const int16_t *g = geo.buf;
    moy_stamp_pic_t pic;
    if (geo.len < 14 || n < 0 || n > MOY_SPRITES_MOST || list.len < (size_t)n * 2 * MOY_SPRITE
        || looks.len < MOY_SPRITES_LOOKS * 16 || sw < 1 || sh < 1 || sheet.len < (size_t)sw * (size_t)sh
        || !mg_stamp_pic(&pic, pix.buf, pix.len, g)) {
        mp_raise_ValueError(MP_ERROR_TEXT("sprites"));
    }
    return MP_OBJ_NEW_SMALL_INT(mg_sprites(mem.buf, &pic, sheet.buf, sw, sh, list.buf, n, looks.buf,
                                           mp_obj_is_true(a[9]), spots.buf,
                                           (int)(spots.len / (2 * MOY_STAMP_SPOT))));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_sprites_obj, 0, 11, moy_gfx_sprites);

// spots(rows, plan, n, spots, m, scale, at) -> how many strokes, from `rows`' stroke `at`: each of the m places,
// `scale` times as large, cut by each of the plan's n strokes it meets
// (moy_table.h). -1: `rows` holds fewer.
static mp_obj_t moy_gfx_spots(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    mp_buffer_info_t rows, plan, spots;
    mp_get_buffer_raise(a[0], &rows, MP_BUFFER_WRITE);
    mp_get_buffer_raise(a[1], &plan, MP_BUFFER_READ);
    int n = mp_obj_get_int(a[2]), m = mp_obj_get_int(a[4]), at = mp_obj_get_int(a[6]);
    int room = (int)(rows.len / (2 * MOY_TABLE_STROKE));
    mp_get_buffer_raise(a[3], &spots, MP_BUFFER_READ);
    if (n < 0 || m < 0 || at < 0 || at > room || plan.len / (2 * MOY_TABLE_STROKE) < (size_t)n
        || spots.len / (2 * MOY_STAMP_SPOT) < (size_t)m) {
        mp_raise_ValueError(MP_ERROR_TEXT("spots"));
    }
    return MP_OBJ_NEW_SMALL_INT(mg_spots((int16_t *)rows.buf + at * MOY_TABLE_STROKE, room - at, plan.buf,
                                         n, spots.buf, m, mp_obj_get_int(a[5])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_spots_obj, 7, 7, moy_gfx_spots);

// plane_take(plane, src, dw, dh, x, y, w, h, second): a plane's block read
// out of what was drawn over black, then over white (moy_table.h).
static mp_obj_t moy_gfx_plane_take(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap;
    moy_table_plane_t p;
    if (plane_of(a[0], &p, MP_BUFFER_WRITE) == NULL) {
        return mp_const_none;
    }
    const uint16_t *src = moy_gfx_buf_r(a[1], &cap);
    int dw = mp_obj_get_int(a[2]), dh = mp_obj_get_int(a[3]);
    if (dw <= 0 || dh <= 0 || cap < (size_t)dw * (size_t)dh) {
        mp_raise_ValueError(MP_ERROR_TEXT("plane"));
    }
    mg_plane_take((uint32_t *)p.px, &p, src, dw, dh, mp_obj_get_int(a[4]), mp_obj_get_int(a[5]),
                  mp_obj_get_int(a[6]), mp_obj_get_int(a[7]), mp_obj_is_true(a[8]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_plane_take_obj, 9, 9, moy_gfx_plane_take);
#endif

// blit565(dst, dw, dh, dx, dy, src, sw, sh, key[, cx0, cy0, cx1, cy1]) -- key=-1
// opaque, else skip source pixels equal to `key` (transparent color). The optional
// clip rect [cx0,cy0)..[cx1,cy1) (screen space, #11) further bounds the write region;
// when omitted it defaults to the full destination (cx0=cy0=0, cx1=dw, cy1=dh), so
// pre-#11 9-arg call sites are byte-for-byte unchanged.
static mp_obj_t moy_gfx_blit565(size_t n_args, const mp_obj_t *a) {
    size_t dcap, scap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &dcap);
    mp_int_t dw = mp_obj_get_int(a[1]);
    mp_int_t dh = mp_obj_get_int(a[2]);
    mp_int_t dx = mp_obj_get_int(a[3]);
    mp_int_t dy = mp_obj_get_int(a[4]);
    const uint16_t *src = moy_gfx_buf_r(a[5], &scap);
    mp_int_t sw = mp_obj_get_int(a[6]);
    mp_int_t sh = mp_obj_get_int(a[7]);
    mp_int_t key = mp_obj_get_int(a[8]);
    // Clip rect: defaults to the whole destination (the kernel intersects it
    // with the buffer). dw/dh here are the ARGUMENTS, not the kernel's clamped
    // values -- which is what a pre-#11 9-arg call site got and must keep.
    mg_blit565(dst, dcap, dw, dh, dx, dy, src, scap, sw, sh, key,
               (n_args > 9) ? mp_obj_get_int(a[9]) : 0,
               (n_args > 10) ? mp_obj_get_int(a[10]) : 0,
               (n_args > 11) ? mp_obj_get_int(a[11]) : dw,
               (n_args > 12) ? mp_obj_get_int(a[12]) : dh);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_blit565_obj, 9, 13, moy_gfx_blit565);

// blit565_scale(dst, dw, dh, dx, dy, src, sw, sh, scale) -- integer-upscale an
// RGB565 source into dst with its top-left at (dx, dy). dx/dy may be NEGATIVE
// (the cover-crop wallpaper backdrop overhangs the desktop); writes clamp to the
// destination. Opaque, no colorkey. This is the P4 windowed composite primitive
// (#58/#73): the 320x240 game frame -> its window viewport, and the wallpaper
// frame -> the full-desktop cover backdrop, each in ONE C call (the host does
// these with Python index-buffer loops; an RGB565 device canvas has no index
// buffer, and a per-frame Python expansion of ~600k pixels is unusable). Each
// expanded source row is built once, then memcpy'd to its scale-1 duplicates.
static mp_obj_t moy_gfx_blit565_scale(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t dcap, scap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &dcap);
    mp_int_t dw = mp_obj_get_int(a[1]);
    mp_int_t dh = mp_obj_get_int(a[2]);
    mp_int_t dx = mp_obj_get_int(a[3]);
    mp_int_t dy = mp_obj_get_int(a[4]);
    const uint16_t *src = moy_gfx_buf_r(a[5], &scap);
    mp_int_t sw = mp_obj_get_int(a[6]);
    mp_int_t sh = mp_obj_get_int(a[7]);
    mp_int_t scale = mp_obj_get_int(a[8]);
    mg_blit565_scale(dst, dcap, dw, dh, dx, dy, src, scap, sw, sh, scale);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_blit565_scale_obj, 9, 9, moy_gfx_blit565_scale);

// blit565_resize(dst, dw, dh, dx, dy, tw, th, src, sw, sh[, cx0, cy0, cx1, cy1])
// -- scale an RGB565 sw x sh source to a tw x th rect at (dx, dy), nearest-
// neighbour at any ratio, opaque, clipped (moy_gfx_kernels.h). A home card's
// cover at its scale, one call per card.
static mp_obj_t moy_gfx_blit565_resize(size_t n_args, const mp_obj_t *a) {
    size_t dcap, scap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &dcap);
    mp_int_t dw = mp_obj_get_int(a[1]);
    mp_int_t dh = mp_obj_get_int(a[2]);
    const uint16_t *src = moy_gfx_buf_r(a[7], &scap);
    mg_blit565_resize(dst, dcap, dw, dh,
                      mp_obj_get_int(a[3]), mp_obj_get_int(a[4]),
                      mp_obj_get_int(a[5]), mp_obj_get_int(a[6]),
                      src, scap, mp_obj_get_int(a[8]), mp_obj_get_int(a[9]),
                      (n_args > 10) ? mp_obj_get_int(a[10]) : 0,
                      (n_args > 11) ? mp_obj_get_int(a[11]) : 0,
                      (n_args > 12) ? mp_obj_get_int(a[12]) : dw,
                      (n_args > 13) ? mp_obj_get_int(a[13]) : dh);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_blit565_resize_obj, 10, 14, moy_gfx_blit565_resize);

// blit_map(dst, dw, dh, sx, sy, cells, map_w, map_h, mx, my, rw, rh,
//          sheet, sheetw, sheeth, lut, palt, colorkey, scale, cx0, cy0, cx1, cy1)
// -- blit a (rw x rh) cell region of a tilemap in ONE C call (issue #32), through
// libmoy's moy_map_draw (#97). `cells` is a byte grid holding tile_id + 1 (0 =
// empty, skipped, leaving whatever was underneath -- which is what makes a
// tilemap composable with a background).
//
// IT READS THE SHEET, not a pre-baked RGB565 atlas. That atlas was this verb's
// whole design: bake the sheet once with pal and colorkey folded in, then copy
// 16-bit words. Re-measured on real glass, libmoy reading the 4-bit sheet and
// resolving through store[] is FASTER on both boards -- 0.78x on an ESP32-S3,
// 0.92x on a P4 -- because moy_spr's scale-1 path resolves the clip into loop
// bounds once per tile and the atlas never removed the per-pixel loop, only its
// lookups. map is the console's most expensive verb (640us/op, four times the
// next), so this is the largest single raster gain on either board.
static mp_obj_t moy_gfx_blit_map(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t dcap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &dcap);
    mp_int_t dw = mp_obj_get_int(a[1]);
    mp_int_t dsx = mp_obj_get_int(a[3]), dsy = mp_obj_get_int(a[4]);
    mp_buffer_info_t cb, sb, pb, lb;
    mp_get_buffer_raise(a[5], &cb, MP_BUFFER_READ);
    mp_int_t mw = mp_obj_get_int(a[6]), mh = mp_obj_get_int(a[7]);
    mp_int_t mx = mp_obj_get_int(a[8]), my = mp_obj_get_int(a[9]);
    mp_int_t rw = mp_obj_get_int(a[10]), rh = mp_obj_get_int(a[11]);
    mp_get_buffer_raise(a[12], &sb, MP_BUFFER_READ);
    mp_int_t sheetw = mp_obj_get_int(a[13]), sheeth = mp_obj_get_int(a[14]);
    mp_get_buffer_raise(a[15], &lb, MP_BUFFER_READ);
    const uint16_t *lut = (const uint16_t *)lb.buf;
    const uint8_t *palt = NULL;
    if (a[16] != mp_const_none) {
        mp_get_buffer_raise(a[16], &pb, MP_BUFFER_READ);
        palt = (const uint8_t *)pb.buf;
    }
    mp_int_t ck = mp_obj_get_int(a[17]);
    mp_int_t scale = mp_obj_get_int(a[18]);
    int cx0 = mp_obj_get_int(a[19]), cy0 = mp_obj_get_int(a[20]);
    int cx1 = mp_obj_get_int(a[21]), cy1 = mp_obj_get_int(a[22]);
    mg_blit_map(dst, dcap, (int)dw, (int)dsx, (int)dsy,
                (const uint8_t *)cb.buf, cb.len, (int)mw, (int)mh,
                (int)mx, (int)my, (int)rw, (int)rh,
                (const uint8_t *)sb.buf, sb.len, (int)sheetw, (int)sheeth,
                lut, palt, (int)ck, (int)scale, cx0, cy0, cx1, cy1);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_blit_map_obj, 23, 23, moy_gfx_blit_map);

// map_covers(cells, map_w, map_h, mx, my, rw, rh, scale, sx, sy, cx0, cy0, cx1,
// cy1, w, h) -> whether that blit_map, with no transparent colour, paints
// every pixel of a w x h surface (mg_map_covers).
static mp_obj_t moy_gfx_map_covers(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    mp_buffer_info_t cb;
    mp_get_buffer_raise(a[0], &cb, MP_BUFFER_READ);
    int v[15];
    for (int i = 0; i < 15; i++) {
        v[i] = mp_obj_get_int(a[i + 1]);
    }
    return mp_obj_new_bool(mg_map_covers(cb.buf, cb.len, v[0], v[1], v[2], v[3], v[4], v[5],
                                         v[6], v[7], v[8], v[9], v[10], v[11], v[12], v[13],
                                         v[14]));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_map_covers_obj, 16, 16, moy_gfx_map_covers);


// blit_batch(dst, dw, dh, items, sheet, sheetw, sheeth, lut, palt, key, scale,
//            cam_x, cam_y, cx0, cy0, cx1, cy1) -- draw N sprite tiles in ONE C call
// (issue #43): the sprite analogue of blit_map (#32). `items` is a list/tuple of
// (tile, x, y) or (tile, x, y, flip) tuples; each is drawn from the INDEX sheet
// through libmoy's moy_spr (#97), resolving colour via `lut` (the 64-entry table
// with pal folded in) and treating a pixel as transparent if it equals `key` or
// its `palt` entry is set. `flip` is TIC-80's (0=none, 1=h, 2=v, 3=both).
// Collapses N per-sprite MicroPython->C calls into one walk, which is the
// device's draw-call bottleneck -- that part is unchanged and is the whole
// reason the verb exists.
//
// ARRAY MODE (#63 spr_gate): `items` may instead be the canvas batch array -- an
// array('h') laid out [next, colorkey, scale, token, (tile x y flip)*N...] with
// items starting at index 4 and `next` = 4 + 4*N. This is the queue the spr_gate
// fast path fills from C with ZERO Python-object churn; passing it here draws the
// whole run without ever materialising tuples. Detected via the buffer protocol
// (a list/tuple of tuples has no buffer -> classic mode).
static mp_obj_t moy_gfx_blit_batch(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t dcap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &dcap);
    mp_int_t dw = mp_obj_get_int(a[1]);
    mp_int_t dh = mp_obj_get_int(a[2]);
    size_t n_items;
    mp_obj_t *item_arr = NULL;
    const int16_t *qitems = NULL;          // array-mode int16 quads (or NULL)
    mp_buffer_info_t qbi;
    if (mp_get_buffer(a[3], &qbi, MP_BUFFER_READ) && qbi.len >= 2 * 4) {
        const int16_t *q = (const int16_t *)qbi.buf;
        size_t qlen = qbi.len / 2u;
        mp_int_t next = q[0];
        if (next < 4) next = 4;
        if ((size_t)next > qlen) next = (mp_int_t)qlen;
        n_items = (size_t)(next - 4) / 4u;
        qitems = q + 4;
    } else {
        mp_obj_get_array(a[3], &n_items, &item_arr);  // list or tuple of item tuples
    }
    mp_buffer_info_t sb, lb, pb;
    mp_get_buffer_raise(a[4], &sb, MP_BUFFER_READ);
    mp_int_t sheetw = mp_obj_get_int(a[5]), sheeth = mp_obj_get_int(a[6]);
    mp_get_buffer_raise(a[7], &lb, MP_BUFFER_READ);
    const uint16_t *lut = (const uint16_t *)lb.buf;
    const uint8_t *palt = NULL;
    if (a[8] != mp_const_none) {
        mp_get_buffer_raise(a[8], &pb, MP_BUFFER_READ);
        palt = (const uint8_t *)pb.buf;
    }
    mp_int_t key = mp_obj_get_int(a[9]);
    mp_int_t scale = mp_obj_get_int(a[10]);
    mp_int_t cam_x = mp_obj_get_int(a[11]);
    mp_int_t cam_y = mp_obj_get_int(a[12]);
    int cx0 = mp_obj_get_int(a[13]);
    int cy0 = mp_obj_get_int(a[14]);
    int cx1 = mp_obj_get_int(a[15]);
    int cy1 = mp_obj_get_int(a[16]);
    if (qitems != NULL) {
        // The hot shape: the walk is the kernels' (mg_blit_quads), the one
        // body the host's binding calls too.
        mg_blit_quads(dst, dcap, (int)dw, (int)dh, qitems, (int)n_items,
                      (const uint8_t *)sb.buf, sb.len, (int)sheetw, (int)sheeth,
                      lut, palt, (int)key, (int)scale, (int)cam_x, (int)cam_y,
                      cx0, cy0, cx1, cy1);
        return mp_const_none;
    }
    if (dw <= 0 || dh <= 0) return mp_const_none;
    if (scale < 1) scale = 1;
    if (!mg_is_moy_sheet(sheetw, sheeth, sb.len)) return mp_const_none;
    mg_clip(dw, dcap, &cx0, &cy0, &cx1, &cy1);
    {
        // ONE canvas for the whole batch -- which is the point of this verb. The
        // #43 protocol exists because N per-sprite MicroPython->C calls were the
        // device's draw-call bottleneck; that is unchanged, and what moved is
        // only what happens inside: libmoy's moy_spr reading the INDEX sheet,
        // rather than a copy out of a pre-baked RGB565 atlas.
        //
        // Re-measured on real glass, the atlas LOSES: 0.79x on an ESP32-S3 and
        // 0.83x on a P4. It never removed the per-pixel loop, only its two
        // lookups, and moy_spr's scale-1 path buys more back by resolving the
        // clip into loop bounds once per sprite. Losing it also hands back its
        // 64 KB, which on the S3 is the scarcest memory there is.
        //
        // The camera goes in the CANVAS rather than being subtracted per item:
        // moy_spr applies it, and its fast path hoists it out of the pixel loop.
        moy_canvas c;
        moy_sheet sh;
        mg_canvas(&c, dst, dw, dcap, lut, palt,
                       cam_x, cam_y, cx0, cy0, cx1, cy1);
        moy_sheet_init(&sh, (uint8_t *)sb.buf);
        for (size_t i = 0; i < n_items; i++) {
            size_t ilen;
            mp_obj_t *ielem;
            mp_obj_get_array(item_arr[i], &ilen, &ielem);  // (tile, x, y[, flip])
            if (ilen < 3) continue;
            mp_int_t tid = mp_obj_get_int(ielem[0]);
            mp_int_t ix = mp_obj_get_int(ielem[1]);
            mp_int_t iy = mp_obj_get_int(ielem[2]);
            mp_int_t flip = (ilen > 3) ? mp_obj_get_int(ielem[3]) : 0;
            // moy_spr refuses an out-of-range tile itself (SPEC.md: a blank tile
            // is legal, a bad id is not an error), so no guard is needed here.
            moy_spr(&c, &sh, (int)tid, (int)ix, (int)iy,
                    (int)key, (int)scale, (int)flip);
        }
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_blit_batch_obj, 17, 17, moy_gfx_blit_batch);

// --- spr_gate: the kid-facing native spr() fast path (#63) -------------------
//
// WHY THIS EXISTS (measured on ESP32-S3, warm 1MB heap): a MicroPython function
// whose call frame exceeds ~11 machine words (params + locals + VM stack) heap-
// allocates that frame on EVERY call, and finding a contiguous multi-block hole
// in a warm, fragmented gc heap costs ~1.5ms PER CALL. The kid API's 8-param
// `spr` closure and `spr_tile` both spill, so a kid's innocent
// `for e in enemies: spr(...)` loop over 120 objects costs ~150ms/frame once the
// heap warms up (sakura's 29->12fps collapse). A native callable has NO Python
// frame at all: the same loop lands here at ~2-5us per call, allocation-free.
//
// The gate wraps ONE cart sheet + the canvas batch array (array('h'):
// [next, colorkey, scale, token, (tile x y flip)*N]). The hot path parses
// (n, x, y[, colorkey[, scale[, flip]]]) -- ints or floats -- clamps to int16
// and appends a quad; blit_batch (array mode) later draws the whole run in one
// call. Anything unusual (kwargs, w/h spans, an Image `n`, a weird type) is
// delegated verbatim to `fallback`, the original Python spr closure, so
// semantics are IDENTICAL -- this is purely the fast lane. Run state breaks
// (first item, colorkey/scale change, another writer's token, full queue) call
// the canvas's Python begin_batch, which flushes any pending run and
// re-registers -- rare, so its cost is irrelevant.
typedef struct _moy_gfx_spr_gate_obj_t {
    mp_obj_base_t base;
    mp_obj_t canvas;     // DeviceCanvas (begin_batch/flush_batch on rare paths)
    mp_obj_t sheet;      // the cart's SpriteSheet (registered on run start)
    mp_obj_t arr;        // the batch array('h') -- held so gc keeps the buffer
    mp_obj_t fallback;   // the Python spr closure (full semantics)
    int16_t *q;          // arr's int16 data (stable: MicroPython gc never moves)
    size_t qlen;         // arr length in int16 elements
    mp_int_t token;      // unique per-gate run tag, mirrored in q[3]
} moy_gfx_spr_gate_obj_t;

static mp_obj_t spr_gate_call(mp_obj_t self_in, size_t n_args, size_t n_kw,
                              const mp_obj_t *args) {
    moy_gfx_spr_gate_obj_t *g = MP_OBJ_TO_PTR(self_in);
    if (n_kw != 0 || n_args < 3 || n_args > 6) {
        // kwargs / w,h span args -> full Python semantics
        return mp_call_function_n_kw(g->fallback, n_args, n_kw, args);
    }
    mp_int_t v[6] = {0, 0, 0, -1, 1, 0};   // n, x, y, colorkey, scale, flip
    for (size_t i = 0; i < n_args; i++) {
        mp_obj_t o = args[i];
        if (mp_obj_is_small_int(o)) {
            v[i] = MP_OBJ_SMALL_INT_VALUE(o);
        } else if (mp_obj_is_float(o)) {
            v[i] = (mp_int_t)mp_obj_get_float(o);   // kid float coords: truncate
        } else {
            // an Image (ASCII-art sprite) or anything exotic -> Python path
            return mp_call_function_n_kw(g->fallback, n_args, n_kw, args);
        }
    }
    int16_t *q = g->q;
    mp_int_t k = q[0];
    if (k < 4) k = 4;
    if (k == 4 || (size_t)(k + 4) > g->qlen
        || q[3] != (int16_t)g->token
        || q[1] != (int16_t)v[3] || q[2] != (int16_t)v[4]) {
        // run break (first item / state change / foreign run / full queue):
        // canvas.begin_batch flushes any pending run and registers this one.
        mp_obj_t dest[2 + 4];
        mp_load_method(g->canvas, MP_QSTR_begin_batch, dest);
        dest[2] = g->sheet;
        dest[3] = MP_OBJ_NEW_SMALL_INT(v[3]);
        dest[4] = MP_OBJ_NEW_SMALL_INT(v[4]);
        dest[5] = MP_OBJ_NEW_SMALL_INT(g->token);
        mp_call_method_n_kw(4, 0, dest);
        k = q[0];
        if (k < 4 || (size_t)(k + 4) > g->qlen) {
            return mp_const_none;          // defensive: queue unusable, drop
        }
    }
    // clamp to int16: an off-screen coord clamps to a still-off-screen value
    // (blit_batch clips), an out-of-range tile id becomes invalid (skipped).
    mp_int_t tid = v[0];
    if (tid < -32768 || tid > 32767) tid = -1;
    mp_int_t x = v[1];
    if (x < -32768) x = -32768; else if (x > 32767) x = 32767;
    mp_int_t y = v[2];
    if (y < -32768) y = -32768; else if (y > 32767) y = 32767;
    q[k] = (int16_t)tid;
    q[k + 1] = (int16_t)x;
    q[k + 2] = (int16_t)y;
    q[k + 3] = (int16_t)(v[5] & 3);
    q[0] = (int16_t)(k + 4);
    return mp_const_none;
}

static MP_DEFINE_CONST_OBJ_TYPE(
    moy_gfx_spr_gate_type,
    MP_QSTR_spr_gate,
    MP_TYPE_FLAG_NONE,
    call, spr_gate_call
);

// make_spr_gate(canvas, sheet, arr, token, fallback) -> spr_gate callable.
static mp_obj_t moy_gfx_make_spr_gate(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    mp_buffer_info_t bi;
    mp_get_buffer_raise(a[2], &bi, MP_BUFFER_RW);
    if (bi.len < 2 * 8) {
        mp_raise_ValueError(MP_ERROR_TEXT("batch array too small"));
    }
    moy_gfx_spr_gate_obj_t *g = mp_obj_malloc(moy_gfx_spr_gate_obj_t,
                                              &moy_gfx_spr_gate_type);
    g->canvas = a[0];
    g->sheet = a[1];
    g->arr = a[2];
    g->fallback = a[4];
    g->q = (int16_t *)bi.buf;
    g->qlen = bi.len / 2u;
    g->token = mp_obj_get_int(a[3]);
    return MP_OBJ_FROM_PTR(g);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_make_spr_gate_obj, 5, 5,
                                           moy_gfx_make_spr_gate);

// --- the layer restore's engine and verbs (moy_gfx_kernels.h, mg_lr_*) -------
// The board's GDMA as the restore's engine; where there is none it refuses, and
// the restore latches synchronous at its first kick.
static bool lr_start(uint16_t *dst, const uint16_t *src, size_t npix) {
    if (moy_ppa_k_layer != NULL) {
        return moy_ppa_k_layer(dst, src, npix);
    }
    return moy_gfx_dma_copy(dst, src, npix);
}

static bool lr_wait(void) {
    if (moy_ppa_k_layer_land != NULL) {
        return moy_ppa_k_layer_land();
    }
    return moy_gfx_dma_land();
}

static uint32_t lr_now(void) {
    return (uint32_t)mp_hal_ticks_us();
}

static const mg_copy_engine_t LR_ENGINE = { lr_start, lr_wait, lr_now };

static mg_lrestore_t *lr_of(mp_obj_t o) {
    mp_buffer_info_t bi;
    mp_get_buffer_raise(o, &bi, MP_BUFFER_RW);
    if (bi.len < MG_LR_SIZE || ((uintptr_t)bi.buf & 3u) != 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("layer restore: short or unaligned state"));
    }
    return (mg_lrestore_t *)bi.buf;
}

// layer_init(state, async_ok): a canvas's restore state, zeroed.
static mp_obj_t moy_gfx_layer_init(mp_obj_t st, mp_obj_t on) {
    mg_lr_init(lr_of(st), mp_obj_is_true(on));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(moy_gfx_layer_init_obj, moy_gfx_layer_init);

// layer_kick(state, back) -> True while a predicted copy is in flight: the
// frame's start (sync_back).
static mp_obj_t moy_gfx_layer_kick(mp_obj_t st, mp_obj_t buf) {
    size_t cap;
    uint16_t *dst = moy_gfx_buf_w(buf, &cap);
    return mp_obj_new_bool(mg_lr_kick(lr_of(st), &LR_ENGINE, dst, cap));
}
static MP_DEFINE_CONST_FUN_OBJ_2(moy_gfx_layer_kick_obj, moy_gfx_layer_kick);

// layer_drain(state[, forget]): a copy in flight waited out; `forget` also
// drops the prediction, whose layer is going.
static mp_obj_t moy_gfx_layer_drain(size_t n_args, const mp_obj_t *a) {
    mg_lrestore_t *s = lr_of(a[0]);
    if (n_args > 1 && mp_obj_is_true(a[1])) {
        mg_lr_forget(s, &LR_ENGINE);
    } else {
        mg_lr_drain(s, &LR_ENGINE);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_layer_drain_obj, 1, 2, moy_gfx_layer_drain);

// layer_blit(state, dst, dw, dh, src, src_w, src_h, cam_x, cam_y, edited):
// draw_layer.
static mp_obj_t moy_gfx_layer_blit(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t dcap, scap;
    mg_lrestore_t *s = lr_of(a[0]);
    uint16_t *dst = moy_gfx_buf_w(a[1], &dcap);
    const uint16_t *src = moy_gfx_buf_r(a[4], &scap);
    mg_lr_blit(s, &LR_ENGINE, dst, dcap, mp_obj_get_int(a[2]), mp_obj_get_int(a[3]),
               src, scap, mp_obj_get_int(a[5]), mp_obj_get_int(a[6]),
               mp_obj_get_int(a[7]), mp_obj_get_int(a[8]), mp_obj_is_true(a[9]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_layer_blit_obj, 10, 10, moy_gfx_layer_blit);

// layer_meter(state[, zero]) -> (us, trips, async_ok); `zero` zeroes the time.
static mp_obj_t moy_gfx_layer_meter(size_t n_args, const mp_obj_t *a) {
    uint32_t m[3];
    mg_lr_meter(lr_of(a[0]), m, n_args > 1 && mp_obj_is_true(a[1]));
    mp_obj_t t[3] = { mp_obj_new_int_from_uint(m[0]), mp_obj_new_int_from_uint(m[1]),
                      mp_obj_new_bool(m[2]) };
    return mp_obj_new_tuple(3, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_layer_meter_obj, 1, 2, moy_gfx_layer_meter);

// The C door a Lua run's native draw_layer takes (moy_gfx_capi.h).
void moy_gfx_k_layer_blit(void *st, uint16_t *dst, size_t dcap, int dw, int dh,
                          const uint16_t *src, size_t scap, int sw, int sh,
                          int cam_x, int cam_y, bool edited) {
    mg_lr_blit((mg_lrestore_t *)st, &LR_ENGINE, dst, dcap, dw, dh, src, scap, sw, sh,
               cam_x, cam_y, edited);
}

size_t moy_gfx_k_layer_size(void) {
    return MG_LR_SIZE;
}

void moy_gfx_k_layer_forget(void *st) {
    mg_lr_forget((mg_lrestore_t *)st, &LR_ENGINE);
}

// The same engine for the banded compositor's copies of a run's picture
// (native/moy_glass/moy_present.h, THE RUN'S GROUND): `npix` pixels on their
// way, false when the engine does not take them.
bool moy_gfx_k_copy(uint16_t *dst, const uint16_t *src, size_t npix) {
    return lr_start(dst, src, npix);
}

// The kernel's teardown (native/moy_glass): no async copy still writes a
// buffer the VM is about to free. True when none is in flight.
bool moy_gfx_k_copy_wait(void) {
    return lr_wait();
}

// Moybyte #66: synchronous byte copy between buffer-protocol objects at byte
// offsets -- copy(dst, dst_off, src, src_off, nbytes). The SRAM-bounce flush
// pump copies 30KB bands PSRAM->internal per call; MicroPython's memoryview
// slice-assign for that costs ~1ms+ (measured as FLUSHBRK setup=2.5ms for two
// bands), a plain memcpy ~0.15ms. VM-neutral, no esp-idf dependency.
static mp_obj_t moy_gfx_copy(size_t n_args, const mp_obj_t *args) {
    mp_buffer_info_t dst, src;
    moy_fill_door();
    mp_get_buffer_raise(args[0], &dst, MP_BUFFER_WRITE);
    mp_int_t dst_off = mp_obj_get_int(args[1]);
    mp_get_buffer_raise(args[2], &src, MP_BUFFER_READ);
    mp_int_t src_off = mp_obj_get_int(args[3]);
    mp_int_t nbytes = mp_obj_get_int(args[4]);
    if (nbytes < 0 || dst_off < 0 || src_off < 0
        || (size_t)dst_off + (size_t)nbytes > dst.len
        || (size_t)src_off + (size_t)nbytes > src.len) {
        mp_raise_ValueError(MP_ERROR_TEXT("copy out of range"));
    }
    memcpy((uint8_t *)dst.buf + dst_off,
           (const uint8_t *)src.buf + src_off, (size_t)nbytes);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_copy_obj, 5, 5, moy_gfx_copy);

// sheet_hex(pix, w, h, text, clear) -> rows: a .moygfx blob decoded into a
// w x h palette-index sheet (mg_sheet_hex). `text` is a str or bytes.
static mp_obj_t moy_gfx_sheet_hex(size_t n_args, const mp_obj_t *a) {
    mp_buffer_info_t pix, src;
    mp_get_buffer_raise(a[0], &pix, MP_BUFFER_WRITE);
    mp_get_buffer_raise(a[3], &src, MP_BUFFER_READ);
    return MP_OBJ_NEW_SMALL_INT(mg_sheet_hex(pix.buf, pix.len, mp_obj_get_int(a[1]),
                                             mp_obj_get_int(a[2]), src.buf, src.len,
                                             mp_obj_get_int(a[4])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_sheet_hex_obj, 5, 5, moy_gfx_sheet_hex);

// map_hex(text, w, h) -> (w, h, cells): a map.moymap text decoded (mg_map_head,
// mg_map_hex), its head's size, else `w` x `h`, and a new bytearray of cells.
static mp_obj_t moy_gfx_map_hex(mp_obj_t text, mp_obj_t w_obj, mp_obj_t h_obj) {
    mp_buffer_info_t src;
    mp_get_buffer_raise(text, &src, MP_BUFFER_READ);
    int w = mp_obj_get_int(w_obj), h = mp_obj_get_int(h_obj);
    size_t at = mg_map_head(src.buf, src.len, &w, &h);
    if (w < 0 || h < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("map_hex: a negative size"));
    }
    size_t n = (size_t)w * (size_t)h;
    uint8_t *cells = m_new0(uint8_t, n ? n : 1);
    mg_map_hex(cells, n, w, h, (const char *)src.buf + at, src.len - at);
    mp_obj_t t[3] = { MP_OBJ_NEW_SMALL_INT(w), MP_OBJ_NEW_SMALL_INT(h),
                      mp_obj_new_bytearray_by_ref(n, cells) };
    return mp_obj_new_tuple(3, t);
}
static MP_DEFINE_CONST_FUN_OBJ_3(moy_gfx_map_hex_obj, moy_gfx_map_hex);

// flags_hex(text) -> bytearray: a flags.moyflags text decoded (mg_flags_hex)
// into a new 512-byte tile flag table (SPEC.md 3.5); ValueError for a text
// that is something else.
static mp_obj_t moy_gfx_flags_hex(mp_obj_t text) {
    mp_buffer_info_t src;
    mp_get_buffer_raise(text, &src, MP_BUFFER_READ);
    uint8_t *out = m_new(uint8_t, 512);
    if (mg_flags_hex(out, 512, src.buf, src.len) < 0) {
        m_del(uint8_t, out, 512);
        mp_raise_ValueError(MP_ERROR_TEXT("flags_hex: not a tile flags text"));
    }
    return mp_obj_new_bytearray_by_ref(512, out);
}
static MP_DEFINE_CONST_FUN_OBJ_1(moy_gfx_flags_hex_obj, moy_gfx_flags_hex);

// --- native vector primitives (#43 follow-up) -------------------------------
//
// circ/circb/line move the per-scanline / per-pixel rasterizers out of the cart's
// MicroPython loop (one MP->C call each instead of N) -- the same draw-call win as
// blit_batch/blit_map, for the carts built from shapes (tap_red etc.). They take a
// pre-resolved RGB565 `color`, the camera offset (cam_x, cam_y), and the screen-space
// clip rect [cx0,cy0)..[cx1,cy1), and reproduce the host canvas rasterizers pixel-
// for-pixel (circ = scanline spans like rect(); circb/line = Bresenham through a
// clipped pixel put). The clip rect is intersected with the buffer so a bad
// coordinate clips rather than overrunning.

// The libmoy bridge verbs (line/circ/circb/tri/sspr/tline/blit_map and
// blit_batch's quad walk) are moy_gfx_kernels.c's: the wrappers here only
// marshal, and the host's ctypes binding calls the same functions. The guards
// they run (mg_clip, mg_solid_prologue, mg_map_ok, mg_is_moy_sheet) and the
// canvas borrow (mg_canvas / mg_canvas_solid) are moy_gfx_kernels.h's, which
// carries their reasoning, including the `dh` decision the two sides once
// disagreed about.

// fill_spans(dst, dw, dh, arr, n, ox, oy, col, pal, cam_x, cam_y, cx0, cy0, cx1, cy1)
// -- the #163 span batch WITHOUT a DrawCtx (#167).
//
// Why this exists next to DrawCtx.fill_rects: a canvas without a DrawCtx (one
// whose _install_draw_gates probe failed) would otherwise fall back to ONE
// INTERPRETER rect() PER SPAN -- precisely the dispatch cost the batch exists
// to delete. Measured on glass when a board's root canvas had no gates: a
// 160-span software-3D frame cost ~10ms of Python where the gated P4 ran the
// same batch in ~1ms.
//
// So this takes the buffer, camera and clip as plain arguments exactly like
// circ/line above, which makes it work on EVERY canvas, gated or not.
// `col` >= 0 is an already-resolved RGB565 override for every quad; otherwise
// quad slot 4 is a palette index into `pal` (a 64-entry RGB565 table).
static mp_obj_t moy_gfx_fill_spans(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &cap);
    mp_int_t dw = mp_obj_get_int(a[1]);
    mp_int_t dh = mp_obj_get_int(a[2]);
    mp_buffer_info_t bi;
    mp_get_buffer_raise(a[3], &bi, MP_BUFFER_READ);
    const int16_t *q = (const int16_t *)bi.buf;
    mp_int_t nmax = (mp_int_t)(bi.len / (2 * 5));
    mp_int_t n = mp_obj_get_int(a[4]);
    if (n < 0 || n > nmax) n = nmax;
    mp_int_t ox = mp_obj_get_int(a[5]);
    mp_int_t oy = mp_obj_get_int(a[6]);
    mp_int_t cov = mp_obj_get_int(a[7]);
    const uint16_t *pal = NULL;
    if (a[8] != mp_const_none) {
        mp_buffer_info_t pb;
        mp_get_buffer_raise(a[8], &pb, MP_BUFFER_READ);
        pal = (const uint16_t *)pb.buf;
    }
    mp_int_t cam_x = mp_obj_get_int(a[9]);
    mp_int_t cam_y = mp_obj_get_int(a[10]);
    int cx0 = mp_obj_get_int(a[11]);
    int cy0 = mp_obj_get_int(a[12]);
    int cx1 = mp_obj_get_int(a[13]);
    int cy1 = mp_obj_get_int(a[14]);
    (void)dh;
    mg_fill_spans(dst, cap, (int)dw, q, (int)n, (int)ox, (int)oy, (int)cov, pal,
                  (int)cam_x, (int)cam_y, cx0, cy0, cx1, cy1);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_fill_spans_obj, 15, 15,
                                           moy_gfx_fill_spans);

// --- the SPEC.md 6.1 3D verbs (#167, shape B) --------------------------------
//
// The geometry below is line-for-line libmoy's (moy-spec/libmoy/src/), which is
// what the conformance goldens pin; only the WRITE differs -- these resolve the
// palette index at draw time and store RGB565, which is this canvas's format.
// Same standalone shape as circ/fill_spans: buffer, camera and clip as plain
// args, so they work on every canvas, gated or not.

// tri(dst, dw, dh, x1, y1, x2, y2, x3, y3, color, cam_x, cam_y, cx0, cy0, cx1, cy1)
// -- FILLED triangle, whole scanline walk in C: sort by y, walk both edges with
// FLOOR division (C truncation differs by one for negative numerators -- a whole
// column on a leaning edge), one clipped span per scanline. Replaces the Python
// tri_spans walk that measured 7.5ms/op on this board's bench (#66) -- the span
// ARITHMETIC was the cost, not the fill, which is why the kernel owns both.
static mp_obj_t moy_gfx_tri(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &cap);
    mp_int_t dw = mp_obj_get_int(a[1]);
    mp_int_t x1 = mp_obj_get_int(a[3]), y1 = mp_obj_get_int(a[4]);
    mp_int_t x2 = mp_obj_get_int(a[5]), y2 = mp_obj_get_int(a[6]);
    mp_int_t x3 = mp_obj_get_int(a[7]), y3 = mp_obj_get_int(a[8]);
    uint16_t col = (uint16_t)mp_obj_get_int(a[9]);
    mp_int_t cam_x = mp_obj_get_int(a[10]), cam_y = mp_obj_get_int(a[11]);
    int cx0 = mp_obj_get_int(a[12]), cy0 = mp_obj_get_int(a[13]);
    int cx1 = mp_obj_get_int(a[14]), cy1 = mp_obj_get_int(a[15]);
    // libmoy's moy_tri (#97). This verb used to be a hand transcription of it;
    // the transcription is gone rather than kept beside it, because two copies
    // that have to agree is the arrangement this is replacing.
    //
    // The colour arrives already resolved to a 565 word, so the canvas gets a
    // one-entry table and index 0 -- libmoy writes store[col & 63] per span and
    // does not care that the other 63 slots are the same word.
    mg_tri(dst, cap, (int)dw, (int)x1, (int)y1, (int)x2, (int)y2, (int)x3, (int)y3,
           col, (int)cam_x, (int)cam_y, cx0, cy0, cx1, cy1);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_tri_obj, 16, 16, moy_gfx_tri);

// sspr(dst, dw, dh, sheet, sheetw, sheeth, sx, sy, sw, sh, dx, dy, ddw, ddh,
//      colorkey, flip, lut, palt, cam_x, cam_y, cx0, cy0, cx1, cy1)
// -- stretch a sheet PIXEL region to an arbitrary rect, nearest-neighbour,
// source texel (i*sw)//dw exactly as the host canvas computes it. `sheet` is
// the INDEX bytearray (SpriteSheet.pix); `lut` the 64-entry RGB565 table with
// pal already folded in (_wire_pal); `palt` the 64-byte transparency mask or
// None. colorkey compares against the RAW sheet index, before masking, exactly
// like the Python lane. Out-of-range sheet reads sample 0, like pget.
static mp_obj_t moy_gfx_sspr(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &cap);
    mp_int_t dw = mp_obj_get_int(a[1]);
    mp_buffer_info_t sb, pb, lb;
    mp_get_buffer_raise(a[3], &sb, MP_BUFFER_READ);
    const uint8_t *sheet = (const uint8_t *)sb.buf;
    mp_int_t sheetw = mp_obj_get_int(a[4]), sheeth = mp_obj_get_int(a[5]);
    mp_int_t sx = mp_obj_get_int(a[6]), sy = mp_obj_get_int(a[7]);
    mp_int_t sw = mp_obj_get_int(a[8]), sh = mp_obj_get_int(a[9]);
    mp_int_t dx = mp_obj_get_int(a[10]), dy = mp_obj_get_int(a[11]);
    mp_int_t ddw = mp_obj_get_int(a[12]), ddh = mp_obj_get_int(a[13]);
    mp_int_t ck = mp_obj_get_int(a[14]);
    mp_int_t flip = mp_obj_get_int(a[15]);
    mp_get_buffer_raise(a[16], &lb, MP_BUFFER_READ);
    const uint16_t *lut = (const uint16_t *)lb.buf;
    const uint8_t *palt = NULL;
    if (a[17] != mp_const_none) {
        mp_get_buffer_raise(a[17], &pb, MP_BUFFER_READ);
        palt = (const uint8_t *)pb.buf;
    }
    mp_int_t cam_x = mp_obj_get_int(a[18]), cam_y = mp_obj_get_int(a[19]);
    int cx0 = mp_obj_get_int(a[20]), cy0 = mp_obj_get_int(a[21]);
    int cx1 = mp_obj_get_int(a[22]), cy1 = mp_obj_get_int(a[23]);
    // libmoy's moy_sspr (#97).
    mg_sspr(dst, cap, (int)dw, sheet, sb.len, (int)sheetw, (int)sheeth,
            (int)sx, (int)sy, (int)sw, (int)sh, (int)dx, (int)dy, (int)ddw, (int)ddh,
            (int)ck, (int)flip, lut, palt, (int)cam_x, (int)cam_y, cx0, cy0, cx1, cy1);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_sspr_obj, 24, 24, moy_gfx_sspr);

// A picture's number: an int, or a float truncated toward zero as int()
// does (a cart's coordinates are often floats), so the canvas passes a
// cart's values through without an int() a value.
static mp_int_t image_num(mp_obj_t o) {
    if (mp_obj_is_small_int(o)) return MP_OBJ_SMALL_INT_VALUE(o);
    if (mp_obj_is_float(o)) {
        mp_float_t f = mp_obj_get_float(o);
        if (!(f > (mp_float_t)-2147483648.0 && f < (mp_float_t)2147483647.0))
            mp_raise_msg(&mp_type_OverflowError, MP_ERROR_TEXT("picture coordinate out of range"));
        return (mp_int_t)f;
    }
    return mp_obj_get_int(o);
}

// image(dst, dw, dh, pix, pw, ph, sx, sy, sw, sh, dx, dy, ddw, ddh,
//       colorkey, transparent, flip, lut, palt, cam_x, cam_y, cx0, cy0, cx1, cy1)
// -- a cart's picture: the sw x sh region at (sx, sy) of a pw x ph index
// bitmap stretched to ddw x ddh at (dx, dy), sspr's pixels (libmoy's
// moy_bitmap_sspr). `lut` and `palt` as sspr's; `transparent` the Image's
// own key, an int in 0..63 or anything else for none. Every number may be
// a float (image_num). False, drawing nothing, when `pix` is not a buffer:
// the canvas passes an Image built from a list as its converted indices
// (device_canvas._indices), so a draw is one call.
// moy_gfx_kernels.c's mg_image.
static mp_obj_t moy_gfx_image(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &cap);
    mp_buffer_info_t ib, pb, lb;
    if (!mp_get_buffer(a[3], &ib, MP_BUFFER_READ)) return mp_const_false;
    mp_get_buffer_raise(a[17], &lb, MP_BUFFER_READ);
    const uint8_t *palt = NULL;
    if (a[18] != mp_const_none) {
        mp_get_buffer_raise(a[18], &pb, MP_BUFFER_READ);
        if (pb.len >= 64) palt = (const uint8_t *)pb.buf;
    }
    if (lb.len < 64 * 2) return mp_const_none;
    mp_int_t ck2 = mp_obj_is_small_int(a[15]) ? MP_OBJ_SMALL_INT_VALUE(a[15]) : -1;
    if (ck2 < 0 || ck2 >= 64) ck2 = -1;
    mg_image(dst, cap, mp_obj_get_int(a[1]), (const uint8_t *)ib.buf, ib.len,
             image_num(a[4]), image_num(a[5]),
             image_num(a[6]), image_num(a[7]),
             image_num(a[8]), image_num(a[9]),
             image_num(a[10]), image_num(a[11]),
             image_num(a[12]), image_num(a[13]),
             image_num(a[14]), (int)ck2, image_num(a[16]),
             (const uint16_t *)lb.buf, palt,
             mp_obj_get_int(a[19]), mp_obj_get_int(a[20]),
             mp_obj_get_int(a[21]), mp_obj_get_int(a[22]),
             mp_obj_get_int(a[23]), mp_obj_get_int(a[24]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_image_obj, 25, 25, moy_gfx_image);

// tline(dst, dw, dh, cells, mw, mh, sheet, sheetw, sheeth, x0, y0, x1, y1,
//       u, v, du, dv, colorkey, lut, palt, cam_x, cam_y, cx0, cy0, cx1, cy1)
// -- SPEC.md 6.1's textured line: exactly line()'s Bresenham pixels, sampling
// the MAP as a virtual texture in 16.16 fixed point. The start and step are
// reduced ONCE ((a + n*b) mod T == ((a mod T) + n*(b mod T)) mod T) so the
// loop needs no division at all -- the naive per-texel modulo measured
// ~660ns/texel on this board (moy-spec 06fe1ba) and this shape ~210ns. `cells`
// is the TileMap bytearray (id+1, 0 = empty); coordinates wrap modulo the
// map's pixel size; the cursor advances for EVERY walked pixel, drawn or not.
static mp_obj_t moy_gfx_tline(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &cap);
    mp_int_t dw = mp_obj_get_int(a[1]);
    mp_buffer_info_t cb, sb, pb, lb;
    mp_get_buffer_raise(a[3], &cb, MP_BUFFER_READ);
    const uint8_t *cells = (const uint8_t *)cb.buf;
    mp_int_t mw = mp_obj_get_int(a[4]), mh = mp_obj_get_int(a[5]);
    mp_get_buffer_raise(a[6], &sb, MP_BUFFER_READ);
    const uint8_t *sheet = (const uint8_t *)sb.buf;
    mp_int_t sheetw = mp_obj_get_int(a[7]), sheeth = mp_obj_get_int(a[8]);
    mp_int_t x0 = mp_obj_get_int(a[9]), y0 = mp_obj_get_int(a[10]);
    mp_int_t x1 = mp_obj_get_int(a[11]), y1 = mp_obj_get_int(a[12]);
    int32_t u = (int32_t)mp_obj_get_int(a[13]), v = (int32_t)mp_obj_get_int(a[14]);
    int32_t du = (int32_t)mp_obj_get_int(a[15]), dv = (int32_t)mp_obj_get_int(a[16]);
    mp_int_t ck = mp_obj_get_int(a[17]);
    mp_get_buffer_raise(a[18], &lb, MP_BUFFER_READ);
    const uint16_t *lut = (const uint16_t *)lb.buf;
    const uint8_t *palt = NULL;
    if (a[19] != mp_const_none) {
        mp_get_buffer_raise(a[19], &pb, MP_BUFFER_READ);
        palt = (const uint8_t *)pb.buf;
    }
    mp_int_t cam_x = mp_obj_get_int(a[20]), cam_y = mp_obj_get_int(a[21]);
    int cx0 = mp_obj_get_int(a[22]), cy0 = mp_obj_get_int(a[23]);
    int cx1 = mp_obj_get_int(a[24]), cy1 = mp_obj_get_int(a[25]);
    // libmoy's moy_tline (#97). The hand transcription this replaces passed
    // every conformance scene on the HOST and failed provisional_tline on the
    // board by 2773 pixels -- which is the whole argument for calling the
    // spec's raster instead of keeping a copy of it in step by hand.
    mg_tline(dst, cap, (int)dw, cells, cb.len, (int)mw, (int)mh,
             sheet, sb.len, (int)sheetw, (int)sheeth,
             (int)x0, (int)y0, (int)x1, (int)y1, u, v, du, dv, (int)ck,
             lut, palt, (int)cam_x, (int)cam_y, cx0, cy0, cx1, cy1);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_tline_obj, 26, 26, moy_gfx_tline);

// shape(dst, dw, dh, kind, a0..a5, color, pat, hole, cam_x, cam_y, cx0, cy0,
// cx1, cy1) -- SPEC.md 6's nine shape verbs behind one entry point. The body is
// mg_shape in moy_gfx_kernels.c; see its header note for why one and not nine.
// The canvas reaches for it only when a fill pattern is set and for oval/ovalb,
// so no solid draw pays the extra marshalling.
static mp_obj_t moy_gfx_shape(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &cap);
    mp_int_t dw = mp_obj_get_int(a[1]);
    (void)mp_obj_get_int(a[2]);                    // dh: derived from cap
    mg_shape(dst, cap, (int)dw, mp_obj_get_int(a[3]),
             mp_obj_get_int(a[4]), mp_obj_get_int(a[5]), mp_obj_get_int(a[6]),
             mp_obj_get_int(a[7]), mp_obj_get_int(a[8]), mp_obj_get_int(a[9]),
             mp_obj_get_int(a[10]), mp_obj_get_int(a[11]), mp_obj_get_int(a[12]),
             mp_obj_get_int(a[13]), mp_obj_get_int(a[14]),
             mp_obj_get_int(a[15]), mp_obj_get_int(a[16]),
             mp_obj_get_int(a[17]), mp_obj_get_int(a[18]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_shape_obj, 19, 19, moy_gfx_shape);

// -- the 2026-10 look's shapes (moy_shape.h) --------------------------------------
//
// rrect(dst, dw, x, y, w, h, r, opts, hi, lo, fill, cam_x, cam_y, cx0, cy0,
// cx1, cy1[, hole]): `fill` is None, a wire colour, or a paint as a flat tuple
// (mode, steps, y0, h, t0, c0, t1, c1, ...); `hole` None or (x, y, w, h, r),
// left alone and not counted.
static int shape_paint(mp_obj_t o, moy_shape_paint_t *p) {
    if (o == mp_const_none) {
        return 0;
    }
    memset(p, 0, sizeof(*p));
    if (mp_obj_is_int(o)) {
        p->n = 1;
        p->c[0] = (uint16_t)mp_obj_get_int(o);
        return 1;
    }
    size_t n;
    mp_obj_t *it;
    mp_obj_get_array(o, &n, &it);
    if (n < 6) {
        return 0;
    }
    p->mode = (uint8_t)mp_obj_get_int(it[0]);
    p->steps = (uint8_t)mp_obj_get_int(it[1]);
    p->y0 = mp_obj_get_int(it[2]);
    p->h = mp_obj_get_int(it[3]);
    size_t k = (n - 4) / 2;
    k = k > MOY_SHAPE_STOPS ? MOY_SHAPE_STOPS : k;
    for (size_t i = 0; i < k; i++) {
        p->t[i] = (int16_t)mp_obj_get_int(it[4 + 2 * i]);
        p->c[i] = (uint16_t)mp_obj_get_int(it[5 + 2 * i]);
    }
    p->n = (uint8_t)k;
    return 1;
}

static mp_obj_t moy_gfx_rrect(size_t n_args, const mp_obj_t *a) {
    size_t cap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &cap);
    moy_shape_paint_t p;
    int has = shape_paint(a[10], &p);
    moy_shape_hole_t hole = {0, 0, 0, 0, 0}, *hp = NULL;
    if (n_args > 17 && a[17] != mp_const_none) {
        mp_obj_t *it;
        mp_obj_get_array_fixed_n(a[17], 5, &it);
        hole.x = mp_obj_get_int(it[0]);
        hole.y = mp_obj_get_int(it[1]);
        hole.w = mp_obj_get_int(it[2]);
        hole.h = mp_obj_get_int(it[3]);
        hole.r = mp_obj_get_int(it[4]);
        hp = &hole;
    }
    int n = mg_rrect(dst, cap, mp_obj_get_int(a[1]), mp_obj_get_int(a[2]), mp_obj_get_int(a[3]),
                     mp_obj_get_int(a[4]), mp_obj_get_int(a[5]), mp_obj_get_int(a[6]),
                     mp_obj_get_int(a[7]), mp_obj_get_int(a[8]), mp_obj_get_int(a[9]),
                     has ? &p : NULL, mp_obj_get_int(a[11]), mp_obj_get_int(a[12]),
                     mp_obj_get_int(a[13]), mp_obj_get_int(a[14]), mp_obj_get_int(a[15]),
                     mp_obj_get_int(a[16]), hp);
    return MP_OBJ_NEW_SMALL_INT(n);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_rrect_obj, 17, 18, moy_gfx_rrect);

// shadow(dst, dw, x, y, w, h, r, blur, dx, dy, col, alpha, stepped, hole,
// cam_x, cam_y, cx0, cy0, cx1, cy1): `hole` None or (x, y, w, h, r).
static mp_obj_t moy_gfx_shadow(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &cap);
    moy_shape_hole_t hole = {0, 0, 0, 0, 0}, *hp = NULL;
    if (a[13] != mp_const_none) {
        mp_obj_t *it;
        mp_obj_get_array_fixed_n(a[13], 5, &it);
        hole.x = mp_obj_get_int(it[0]);
        hole.y = mp_obj_get_int(it[1]);
        hole.w = mp_obj_get_int(it[2]);
        hole.h = mp_obj_get_int(it[3]);
        hole.r = mp_obj_get_int(it[4]);
        hp = &hole;
    }
    int n = mg_shadow(dst, cap, mp_obj_get_int(a[1]), mp_obj_get_int(a[2]),
                      mp_obj_get_int(a[3]), mp_obj_get_int(a[4]), mp_obj_get_int(a[5]),
                      mp_obj_get_int(a[6]), mp_obj_get_int(a[7]), mp_obj_get_int(a[8]),
                      mp_obj_get_int(a[9]), mp_obj_get_int(a[10]), mp_obj_get_int(a[11]),
                      mp_obj_get_int(a[12]), hp, mp_obj_get_int(a[14]), mp_obj_get_int(a[15]),
                      mp_obj_get_int(a[16]), mp_obj_get_int(a[17]), mp_obj_get_int(a[18]),
                      mp_obj_get_int(a[19]));
    return MP_OBJ_NEW_SMALL_INT(n);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_shadow_obj, 20, 20, moy_gfx_shadow);

// cover(dst, dw, x, y, w, h, src, sw, sx, sy, cw, ch, r, stepped, cam_x, cam_y,
// cx0, cy0, cx1, cy1): a picture's sub-rect scaled into a rect with rounded
// corners (moy_shape.h). Answers the pixels written.
static mp_obj_t moy_gfx_cover(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap, scap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &cap);
    const uint16_t *src = moy_gfx_buf_r(a[6], &scap);
    int v[20];
    for (int i = 1; i < 20; i++) {
        v[i] = i == 6 ? 0 : (i == 13 ? mp_obj_is_true(a[i]) : mp_obj_get_int(a[i]));
    }
    int n = mg_cover(dst, cap, v[1], v[2], v[3], v[4], v[5], src, scap, v[7], v[8], v[9],
                     v[10], v[11], v[12], v[13], v[14], v[15], v[16], v[17], v[18], v[19]);
    return MP_OBJ_NEW_SMALL_INT(n);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_cover_obj, 20, 20, moy_gfx_cover);

// face(dst, dw, x, y, w, h, face, fw, fy0, src, sw, cw, ch, fill, quads, r,
// stepped, ring, cam_x, cam_y, cx0, cy0, cx1, cy1): a home card out of its
// kept face, the pixels its corners blend drawn over what is there
// (moy_shape.h's mg_face); `src` None: the solid `fill`'s picture, under the
// array('h') of (x, y, w, h, ink) `quads` (None: none). The pixels written.
static mp_obj_t moy_gfx_face(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap, fcap, scap = 0;
    uint16_t *dst = moy_gfx_buf_w(a[0], &cap);
    const uint16_t *face = moy_gfx_buf_r(a[6], &fcap);
    const uint16_t *src = a[9] == mp_const_none ? NULL : moy_gfx_buf_r(a[9], &scap);
    const int16_t *q = NULL;
    int nq = 0;
    if (a[14] != mp_const_none) {
        mp_buffer_info_t qi;
        mp_get_buffer_raise(a[14], &qi, MP_BUFFER_READ);
        q = (const int16_t *)qi.buf;
        nq = (int)(qi.len / (5 * sizeof(int16_t)));
    }
    int v[24];
    for (int i = 1; i < 24; i++) {
        v[i] = (i == 6 || i == 9 || i == 14) ? 0
               : (i == 16 ? mp_obj_is_true(a[i]) : mp_obj_get_int(a[i]));
    }
    int n = mg_face(dst, cap, v[1], v[2], v[3], v[4], v[5], face, fcap, v[7], v[8], src, scap,
                    v[10], v[11], v[12], v[13], q, nq, v[15], v[16], v[17], v[18], v[19],
                    v[20], v[21], v[22], v[23]);
    return MP_OBJ_NEW_SMALL_INT(n);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_face_obj, 24, 24, moy_gfx_face);

// tint(dst, src, sw, sx, sy, w, h, col, alpha[, dw, dx, dy]): a picture's
// sub-rect copied into dst (at (dx, dy), dw words a row; else a picture of
// its own) with `col` over it at `alpha` (moy_shape.h). Answers the pixels.
static mp_obj_t moy_gfx_tint(size_t n_args, const mp_obj_t *a) {
    size_t cap, scap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &cap);
    const uint16_t *src = moy_gfx_buf_r(a[1], &scap);
    int dw = 0, dx = 0, dy = 0;
    if (n_args >= 12) {
        dw = mp_obj_get_int(a[9]);
        dx = mp_obj_get_int(a[10]);
        dy = mp_obj_get_int(a[11]);
    }
    int n = mg_tint(dst, cap, src, scap, mp_obj_get_int(a[2]), mp_obj_get_int(a[3]),
                    mp_obj_get_int(a[4]), mp_obj_get_int(a[5]), mp_obj_get_int(a[6]),
                    (uint16_t)mp_obj_get_int(a[7]), mp_obj_get_int(a[8]), dw, dx, dy);
    return MP_OBJ_NEW_SMALL_INT(n);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_tint_obj, 9, 12, moy_gfx_tint);

// shape_stats() -> moy_shape.h's counters; shape_reset(caches).
static mp_obj_t moy_gfx_shape_stats(void) {
    uint32_t st[MOY_SHAPE_STATS];
    moy_shape_stats(st);
    mp_obj_t o[MOY_SHAPE_STATS];
    for (int i = 0; i < MOY_SHAPE_STATS; i++) {
        o[i] = mp_obj_new_int_from_uint(st[i]);
    }
    return mp_obj_new_tuple(MOY_SHAPE_STATS, o);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_gfx_shape_stats_obj, moy_gfx_shape_stats);

static mp_obj_t moy_gfx_shape_reset(mp_obj_t caches) {
    moy_shape_reset(mp_obj_is_true(caches));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(moy_gfx_shape_reset_obj, moy_gfx_shape_reset);

// wire() -> bool: whether text, shapes and paths write byte-swapped words;
// wire(swapped) sets it for all three (moy_gfx_base.h) and answers what it was.
static mp_obj_t moy_gfx_wire_fn(size_t n_args, const mp_obj_t *a) {
    return mp_obj_new_bool(moy_gfx_wire(n_args > 0 ? mp_obj_is_true(a[0]) : -1));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_wire_obj, 0, 1, moy_gfx_wire_fn);

// -- paths and the outline faces (moy_path.h) --------------------------------------
//
// path_fill(dst, dw, pts, ends, col, cam_x, cam_y, cx0, cy0, cx1, cy1): `pts`
// and `ends` are int32 buffers (array('i')): x, y pairs in 26.6 and each
// contour's end. path_text(dst, dw, face, size, x, y, s, col, cam_x, cam_y,
// cx0, cy0, cx1, cy1) -> the advance; path_width(face, size, s);
// path_metrics(face) -> (em, ascent, descent).
static mp_obj_t moy_gfx_path_fill(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &cap);
    mp_buffer_info_t pb, eb;
    mp_get_buffer_raise(a[2], &pb, MP_BUFFER_READ);
    mp_get_buffer_raise(a[3], &eb, MP_BUFFER_READ);
    int n = mg_path_fill(dst, cap, mp_obj_get_int(a[1]), (const int32_t *)pb.buf,
                         (int)(pb.len / 8), (const int32_t *)eb.buf, (int)(eb.len / 4),
                         mp_obj_get_int(a[4]), mp_obj_get_int(a[5]), mp_obj_get_int(a[6]),
                         mp_obj_get_int(a[7]), mp_obj_get_int(a[8]), mp_obj_get_int(a[9]),
                         mp_obj_get_int(a[10]));
    return MP_OBJ_NEW_SMALL_INT(n);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_path_fill_obj, 11, 11, moy_gfx_path_fill);

static mp_obj_t moy_gfx_path_text(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &cap);
    mp_buffer_info_t sb;
    mp_get_buffer_raise(a[6], &sb, MP_BUFFER_READ);
    int n = mg_path_text(dst, cap, mp_obj_get_int(a[1]), mp_obj_get_int(a[2]),
                         mp_obj_get_int(a[3]), mp_obj_get_int(a[4]), mp_obj_get_int(a[5]),
                         (const uint8_t *)sb.buf, sb.len, mp_obj_get_int(a[7]),
                         mp_obj_get_int(a[8]), mp_obj_get_int(a[9]), mp_obj_get_int(a[10]),
                         mp_obj_get_int(a[11]), mp_obj_get_int(a[12]), mp_obj_get_int(a[13]));
    return MP_OBJ_NEW_SMALL_INT(n);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_path_text_obj, 14, 14, moy_gfx_path_text);

// splash(dst, stride, x0, y0, w, h, swap, pal, permille, status) -> the
// draws that failed: the boot splash (moy_scr.h) into the w x h window at
// (x0, y0); `pal` the palette's six words (bytes, native order), `permille`
// -1 for no track, `status` bytes (empty for none).
static mp_obj_t moy_gfx_splash(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &cap);
    mp_buffer_info_t pb, sb;
    mp_get_buffer_raise(a[7], &pb, MP_BUFFER_READ);
    mp_get_buffer_raise(a[9], &sb, MP_BUFFER_READ);
    if (pb.len != MOY_SPLASH_PAL * sizeof(uint16_t)) {
        mp_raise_ValueError(MP_ERROR_TEXT("splash palette"));
    }
    int n = moy_splash_buf(dst, cap, mp_obj_get_int(a[1]), mp_obj_get_int(a[2]),
                           mp_obj_get_int(a[3]), mp_obj_get_int(a[4]), mp_obj_get_int(a[5]),
                           mp_obj_is_true(a[6]), (const uint16_t *)pb.buf, mp_obj_get_int(a[8]),
                           (const char *)sb.buf, sb.len);
    return MP_OBJ_NEW_SMALL_INT(n);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_splash_obj, 10, 10, moy_gfx_splash);

static mp_obj_t moy_gfx_path_width(mp_obj_t face, mp_obj_t size, mp_obj_t s) {
    mp_buffer_info_t sb;
    mp_get_buffer_raise(s, &sb, MP_BUFFER_READ);
    return MP_OBJ_NEW_SMALL_INT(moy_path_width(mp_obj_get_int(face), mp_obj_get_int(size),
                                               (const uint8_t *)sb.buf, sb.len));
}
static MP_DEFINE_CONST_FUN_OBJ_3(moy_gfx_path_width_obj, moy_gfx_path_width);

static mp_obj_t moy_gfx_path_metrics(mp_obj_t face) {
    int m[3];
    moy_path_metrics(mp_obj_get_int(face), m);
    mp_obj_t o[3] = { MP_OBJ_NEW_SMALL_INT(m[0]), MP_OBJ_NEW_SMALL_INT(m[1]),
                      MP_OBJ_NEW_SMALL_INT(m[2]) };
    return mp_obj_new_tuple(3, o);
}
static MP_DEFINE_CONST_FUN_OBJ_1(moy_gfx_path_metrics_obj, moy_gfx_path_metrics);

// circ(dst, dw, dh, cx, cy, r, color, cam_x, cam_y, cx0, cy0, cx1, cy1) -- FILLED
// circle: each scanline a clipped, camera-offset span (matches host canvas circ()).
static mp_obj_t moy_gfx_circ(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &cap);
    mp_int_t dw = mp_obj_get_int(a[1]);
    mp_int_t dh = mp_obj_get_int(a[2]);
    mp_int_t cx = mp_obj_get_int(a[3]);
    mp_int_t cy = mp_obj_get_int(a[4]);
    mp_int_t r = mp_obj_get_int(a[5]);
    uint16_t col = (uint16_t)(mp_obj_get_int(a[6]) & 0xFFFF);
    mp_int_t cam_x = mp_obj_get_int(a[7]);
    mp_int_t cam_y = mp_obj_get_int(a[8]);
    int cx0 = mp_obj_get_int(a[9]);
    int cy0 = mp_obj_get_int(a[10]);
    int cx1 = mp_obj_get_int(a[11]);
    int cy1 = mp_obj_get_int(a[12]);
    (void)dh;
    // libmoy's moy_circ (#97). It walks the half-width as an integer rather
    // than calling sqrt per row -- which is where the 8.4x came from when that
    // algorithm was first adopted by hand here (10,880us -> 1,297us on a P4).
    // This is the same code, now as a call rather than a copy of it.
    mg_circ(dst, cap, (int)dw, (int)cx, (int)cy, (int)r, col,
            (int)cam_x, (int)cam_y, cx0, cy0, cx1, cy1);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_circ_obj, 13, 13, moy_gfx_circ);

// circb(dst, dw, dh, cx, cy, r, color, cam_x, cam_y, cx0, cy0, cx1, cy1) -- circle
// OUTLINE: Bresenham midpoint circle, 8 octant points per step (matches host circb()).
static mp_obj_t moy_gfx_circb(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &cap);
    mp_int_t dw = mp_obj_get_int(a[1]);
    mp_int_t dh = mp_obj_get_int(a[2]);
    mp_int_t cx = mp_obj_get_int(a[3]);
    mp_int_t cy = mp_obj_get_int(a[4]);
    mp_int_t r = mp_obj_get_int(a[5]);
    uint16_t col = (uint16_t)(mp_obj_get_int(a[6]) & 0xFFFF);
    mp_int_t cam_x = mp_obj_get_int(a[7]);
    mp_int_t cam_y = mp_obj_get_int(a[8]);
    int cx0 = mp_obj_get_int(a[9]);
    int cy0 = mp_obj_get_int(a[10]);
    int cx1 = mp_obj_get_int(a[11]);
    int cy1 = mp_obj_get_int(a[12]);
    (void)dh;
    // libmoy's moy_circb (#97) -- the midpoint error term, eight octant points
    // per step. A fill and an outline are different rasterizations, which is
    // why the spec keeps them as separate verbs.
    mg_circb(dst, cap, (int)dw, (int)cx, (int)cy, (int)r, col,
             (int)cam_x, (int)cam_y, cx0, cy0, cx1, cy1);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_circb_obj, 13, 13, moy_gfx_circb);

// line(dst, dw, dh, x0, y0, x1, y1, color, cam_x, cam_y, cx0, cy0, cx1, cy1) --
// Bresenham line through a clipped pixel put (matches host canvas line()).
static mp_obj_t moy_gfx_line(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &cap);
    mp_int_t dw = mp_obj_get_int(a[1]);
    mp_int_t dh = mp_obj_get_int(a[2]);
    mp_int_t x0 = mp_obj_get_int(a[3]);
    mp_int_t y0 = mp_obj_get_int(a[4]);
    mp_int_t x1 = mp_obj_get_int(a[5]);
    mp_int_t y1 = mp_obj_get_int(a[6]);
    uint16_t col = (uint16_t)(mp_obj_get_int(a[7]) & 0xFFFF);
    mp_int_t cam_x = mp_obj_get_int(a[8]);
    mp_int_t cam_y = mp_obj_get_int(a[9]);
    int cx0 = mp_obj_get_int(a[10]);
    int cy0 = mp_obj_get_int(a[11]);
    int cx1 = mp_obj_get_int(a[12]);
    int cy1 = mp_obj_get_int(a[13]);
    (void)dh;
    // libmoy's moy_line (#97): Bresenham, with its axis-aligned and
    // wholly-visible fast paths -- the shapes carts actually draw most.
    mg_line(dst, cap, (int)dw, (int)x0, (int)y0, (int)x1, (int)y1, col,
            (int)cam_x, (int)cam_y, cx0, cy0, cx1, cy1);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_line_obj, 14, 14, moy_gfx_line);

// blit_window(dst, dw, dh, src, src_w, sx, sy) -- copy a dw x dh window from an
// RGB565 `src` (src_w px/row) at (sx, sy) into `dst` (dw px/row, contiguous). The scroll
// engine's core op (#43): a flat per-row memcpy, no tile lookup / colorkey / scale, so
// it's far cheaper than re-running map() over a scrolling background -- the cart pre-
// renders the level into a wide buffer once, then each frame blits the camera window.
// Bounds-clamped to both buffers: where the source runs out before the window does,
// the rest of `dst` is left as it was.
static mp_obj_t moy_gfx_blit_window(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t dcap, scap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &dcap);
    mp_int_t dw = mp_obj_get_int(a[1]);
    mp_int_t dh = mp_obj_get_int(a[2]);
    const uint16_t *src = moy_gfx_buf_r(a[3], &scap);
    mp_int_t src_w = mp_obj_get_int(a[4]);
    mp_int_t sx = mp_obj_get_int(a[5]);
    mp_int_t sy = mp_obj_get_int(a[6]);
    mg_blit_window(dst, dcap, dw, dh, src, scap, src_w, sx, sy);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_blit_window_obj, 7, 7, moy_gfx_blit_window);

// scroll_rect(buf, stride_px, rx, ry, rw, rh, dx, dy) -- shift the pixels inside
// rect (rx, ry, rw, rh) of an RGB565 buffer by (dx, dy) IN PLACE: the #113
// scroll-as-blit primitive (a scrolled UI view keeps its already-correct pixels;
// the caller repaints only the exposed band). Pixels that would leave the rect
// are dropped; the strip shifted in from outside keeps its stale content. Rect
// clamped to the buffer. Per-row memmove (horizontal overlap safe); the vertical
// iteration order follows dy so rows are read before they are overwritten.
static mp_obj_t moy_gfx_scroll_rect(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap;
    uint16_t *px = moy_gfx_buf_w(a[0], &cap);
    mp_int_t stride = mp_obj_get_int(a[1]);
    mp_int_t rx = mp_obj_get_int(a[2]);
    mp_int_t ry = mp_obj_get_int(a[3]);
    mp_int_t rw = mp_obj_get_int(a[4]);
    mp_int_t rh = mp_obj_get_int(a[5]);
    mp_int_t dx = mp_obj_get_int(a[6]);
    mp_int_t dy = mp_obj_get_int(a[7]);
    mg_scroll_rect(px, cap, stride, rx, ry, rw, rh, dx, dy);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_scroll_rect_obj, 8, 8, moy_gfx_scroll_rect);

// shift_rect(dst, src, stride_px, rx, ry, rw, rh, dx, dy) -- scroll_rect's
// pixels out of `src` into `dst` (both stride_px a row): the CPU's shift_last
// on a canvas whose last frame is another buffer, and scroll_rect itself when
// dst is src. The band the move exposes keeps what `dst` held.
static mp_obj_t moy_gfx_shift_rect(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap, scap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &cap);
    const uint16_t *src = moy_gfx_buf_r(a[1], &scap);
    if (scap < cap) {
        cap = scap;
    }
    mg_shift_rect(dst, src, cap, mp_obj_get_int(a[2]), mp_obj_get_int(a[3]),
                  mp_obj_get_int(a[4]), mp_obj_get_int(a[5]), mp_obj_get_int(a[6]),
                  mp_obj_get_int(a[7]), mp_obj_get_int(a[8]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_shift_rect_obj, 9, 9, moy_gfx_shift_rect);

// copy_block(dst, dstride, src, sstride, dx, dy, sx, sy, w, h) -- the w x h
// block at (sx, sy) of `src` to (dx, dy) of `dst`, clipped to both: a rect of
// the last frame's buffer into a layer (copy_last_into).
static mp_obj_t moy_gfx_copy_block(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t dcap, scap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &dcap);
    const uint16_t *src = moy_gfx_buf_r(a[2], &scap);
    mg_copy_block(dst, dcap, mp_obj_get_int(a[1]), src, scap, mp_obj_get_int(a[3]),
                  mp_obj_get_int(a[4]), mp_obj_get_int(a[5]), mp_obj_get_int(a[6]),
                  mp_obj_get_int(a[7]), mp_obj_get_int(a[8]), mp_obj_get_int(a[9]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_copy_block_obj, 10, 10, moy_gfx_copy_block);

// restore_under(buf, stride, x, y, w, h, saved, drawn) -- the w x h block at (x, y)
// put back from `saved` wherever it still holds `drawn` (mg_restore_under): a
// pointer's save-under, what something painted there since kept.
static mp_obj_t moy_gfx_restore_under(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap, scap, dcap;
    uint16_t *px = moy_gfx_buf_w(a[0], &cap);
    const uint16_t *saved = moy_gfx_buf_r(a[6], &scap);
    const uint16_t *drawn = moy_gfx_buf_r(a[7], &dcap);
    mg_restore_under(px, cap, mp_obj_get_int(a[1]), mp_obj_get_int(a[2]), mp_obj_get_int(a[3]),
                     mp_obj_get_int(a[4]), mp_obj_get_int(a[5]), saved, drawn,
                     scap < dcap ? scap : dcap);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_restore_under_obj, 8, 8,
                                           moy_gfx_restore_under);

// blit_indices(dst, dw, dh, dx, dy, indices, iw, ih, pal565) -- place an iw x ih palette-
// INDEX bitmap (1 byte/pixel, like blit_map's cells) at (dx, dy) into the RGB565 `dst` (dw
// px/row), converting each index through `pal565` (an index->RGB565 table, 1 uint16/entry).
// The "images are data, not draw calls" bake (#63 Fold 3): one C call turns a paint-app
// index bitmap into pixels, replacing the thousands of rect() replays the old background-
// paint anti-pattern used. Opaque (a painted background fills every pixel -- no colorkey);
// an index past the palette is skipped (leaves dst). Bounds-clamped to dst.
static mp_obj_t moy_gfx_blit_indices(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t dcap, pcap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &dcap);
    mp_int_t dw = mp_obj_get_int(a[1]);
    mp_int_t dh = mp_obj_get_int(a[2]);
    mp_int_t dx = mp_obj_get_int(a[3]);
    mp_int_t dy = mp_obj_get_int(a[4]);
    mp_buffer_info_t ibi;
    mp_get_buffer_raise(a[5], &ibi, MP_BUFFER_READ);
    const uint8_t *idx = (const uint8_t *)ibi.buf;   // index bytes (1 byte/pixel)
    size_t icap = ibi.len;
    mp_int_t iw = mp_obj_get_int(a[6]);
    mp_int_t ih = mp_obj_get_int(a[7]);
    const uint16_t *pal = moy_gfx_buf_r(a[8], &pcap); // index -> RGB565
    mg_blit_indices(dst, dcap, dw, dh, dx, dy, idx, icap, iw, ih, pal, pcap);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_blit_indices_obj, 9, 9, moy_gfx_blit_indices);

// blit_indices_scale(dst, dw, dh, indices, iw, ih, sx, sy, sw, sh, dx, dy, scale,
//                    pal565, palt, colorkey, cx0, cy0, cx1, cy1)
// -- the sw x sh rect at (sx, sy) of an iw x ih index bitmap, each pixel a
// scale x scale block at (dx, dy), clipped to [cx0, cx1) x [cy0, cy1): sspr's
// pixels at an integer scale, one palette lookup per SOURCE pixel. `palt` is
// the 64-byte transparency mask or None; colorkey compares the raw index (-1:
// none); an index past pal565 is skipped. moy_gfx_kernels.h has the contract.
static mp_obj_t moy_gfx_blit_indices_scale(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t dcap, pcap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &dcap);
    mp_buffer_info_t ibi;
    mp_get_buffer_raise(a[3], &ibi, MP_BUFFER_READ);
    const uint16_t *pal = moy_gfx_buf_r(a[13], &pcap);
    const uint8_t *palt = NULL;
    if (a[14] != mp_const_none) {
        mp_buffer_info_t tb;
        mp_get_buffer_raise(a[14], &tb, MP_BUFFER_READ);
        if (tb.len >= 64) palt = (const uint8_t *)tb.buf;
    }
    mg_blit_indices_scale(dst, dcap, mp_obj_get_int(a[1]), mp_obj_get_int(a[2]),
                          (const uint8_t *)ibi.buf, ibi.len,
                          mp_obj_get_int(a[4]), mp_obj_get_int(a[5]),
                          mp_obj_get_int(a[6]), mp_obj_get_int(a[7]),
                          mp_obj_get_int(a[8]), mp_obj_get_int(a[9]),
                          mp_obj_get_int(a[10]), mp_obj_get_int(a[11]),
                          mp_obj_get_int(a[12]), pal, pcap, palt,
                          mp_obj_get_int(a[15]),
                          mp_obj_get_int(a[16]), mp_obj_get_int(a[17]),
                          mp_obj_get_int(a[18]), mp_obj_get_int(a[19]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_blit_indices_scale_obj, 20, 20,
                                           moy_gfx_blit_indices_scale);

// One byte a pixel: a drawing's palette indices (moy_gfx_kernels.h has the
// contracts). The marks Paint makes (runtime/apps/artwork.py's PaintDocument).
static uint8_t *moy_gfx_ibuf(mp_obj_t obj, size_t *cap, mp_uint_t flags) {
    mp_buffer_info_t bi;
    mp_get_buffer_raise(obj, &bi, flags);
    *cap = bi.len;
    return (uint8_t *)bi.buf;
}

// ifill(buf, bw, bh, x, y, w, h, v)
static mp_obj_t moy_gfx_ifill(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap;
    uint8_t *buf = moy_gfx_ibuf(a[0], &cap, MP_BUFFER_WRITE);
    mg_ifill(buf, cap, mp_obj_get_int(a[1]), mp_obj_get_int(a[2]), mp_obj_get_int(a[3]),
             mp_obj_get_int(a[4]), mp_obj_get_int(a[5]), mp_obj_get_int(a[6]),
             (uint8_t)mp_obj_get_int(a[7]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_ifill_obj, 8, 8, moy_gfx_ifill);

// iline(buf, bw, bh, x0, y0, x1, y1, d, round, v)
static mp_obj_t moy_gfx_iline(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap;
    uint8_t *buf = moy_gfx_ibuf(a[0], &cap, MP_BUFFER_WRITE);
    mg_iline(buf, cap, mp_obj_get_int(a[1]), mp_obj_get_int(a[2]), mp_obj_get_int(a[3]),
             mp_obj_get_int(a[4]), mp_obj_get_int(a[5]), mp_obj_get_int(a[6]),
             mp_obj_get_int(a[7]), mp_obj_is_true(a[8]), (uint8_t)mp_obj_get_int(a[9]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_iline_obj, 10, 10, moy_gfx_iline);

// icopy(dst, dw, dh, dx, dy, src, sw, sh, sx, sy, w, h, frm, to)
static mp_obj_t moy_gfx_icopy(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t dcap, scap;
    uint8_t *dst = moy_gfx_ibuf(a[0], &dcap, MP_BUFFER_WRITE);
    const uint8_t *src = moy_gfx_ibuf(a[5], &scap, MP_BUFFER_READ);
    mg_icopy(dst, dcap, mp_obj_get_int(a[1]), mp_obj_get_int(a[2]), mp_obj_get_int(a[3]),
             mp_obj_get_int(a[4]), src, scap, mp_obj_get_int(a[6]), mp_obj_get_int(a[7]),
             mp_obj_get_int(a[8]), mp_obj_get_int(a[9]), mp_obj_get_int(a[10]),
             mp_obj_get_int(a[11]), mp_obj_get_int(a[12]), mp_obj_get_int(a[13]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_icopy_obj, 14, 14, moy_gfx_icopy);

// iflood(buf, bw, bh, x, y, v, marks, t, tx, stack) -> (n, x0, y0, x1, y1);
// `stack` a buffer of int16 (x, y) pairs.
static mp_obj_t moy_gfx_iflood(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t cap, mcap, scap;
    uint8_t *buf = moy_gfx_ibuf(a[0], &cap, MP_BUFFER_WRITE);
    uint8_t *marks = moy_gfx_ibuf(a[6], &mcap, MP_BUFFER_WRITE);
    int16_t *stack = (int16_t *)moy_gfx_ibuf(a[9], &scap, MP_BUFFER_WRITE);
    int out[4];
    int n = mg_iflood(buf, cap, mp_obj_get_int(a[1]), mp_obj_get_int(a[2]),
                      mp_obj_get_int(a[3]), mp_obj_get_int(a[4]),
                      (uint8_t)mp_obj_get_int(a[5]), marks, mcap, mp_obj_get_int(a[7]),
                      mp_obj_get_int(a[8]), stack, (int)(scap / 4u), out);
    mp_obj_t items[5] = {
        MP_OBJ_NEW_SMALL_INT(n), MP_OBJ_NEW_SMALL_INT(out[0]), MP_OBJ_NEW_SMALL_INT(out[1]),
        MP_OBJ_NEW_SMALL_INT(out[2]), MP_OBJ_NEW_SMALL_INT(out[3]),
    };
    return mp_obj_new_tuple(5, items);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_iflood_obj, 10, 10, moy_gfx_iflood);

// The petme128 rasterizer, shared by the `text` op and the print draw gate. The
// clip rect is intersected with the buffer here, so every caller is bounds-safe.
// The rasterizer itself is mg_text_raw in moy_gfx_kernels.c (the host draws the
// same chrome glyphs through it); what stayed here are its MicroPython callers.

// text(dst, dw, dh, s, x, y, color, font, first, scale, cam_x, cam_y,
//      cx0, cy0, cx1, cy1) -- render a whole string in ONE C call (issue #62), in
// the print font (moy_text.h) when the shell has named one, else as follows: the
// text analogue of blit_batch. `font` is a petme128-layout glyph blob (8 bytes per
// glyph, column-major, LSB = top row -- exactly runtime/toolkit/font.py's _FONT, the SAME
// bytes the host rasterizes), `first` its first codepoint. Each set glyph pixel
// becomes a `scale` x `scale` block of the pre-resolved RGB565 `color`; camera
// offset and the screen-space clip rect [cx0,cy0)..[cx1,cy1) are honoured per
// pixel like the other vector ops (framebuf.text could do neither). Glyph advance
// is 8*scale. The string is walked as BYTES (like framebuf.text); an out-of-range
// byte renders the font's first glyph (space), matching runtime/toolkit/font.py glyph().
static mp_obj_t moy_gfx_text(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t dcap;
    uint16_t *dst = moy_gfx_buf_w(a[0], &dcap);
    mp_int_t dw = mp_obj_get_int(a[1]);
    mp_buffer_info_t sbi;
    mp_get_buffer_raise(a[3], &sbi, MP_BUFFER_READ);
    mp_buffer_info_t fbi;
    mp_get_buffer_raise(a[7], &fbi, MP_BUFFER_READ);
    // THE CART's text is scale 1 and goes through libmoy (#97), the chrome's
    // scale > 1 through the hand-written rasterizer; mg_text is that fork, and
    // the reasoning for it lives with it in moy_gfx_kernels.c.
    mg_text(dst, dcap, dw, (const uint8_t *)sbi.buf, sbi.len,
            mp_obj_get_int(a[4]), mp_obj_get_int(a[5]), mp_obj_get_int(a[6]),
            (const uint8_t *)fbi.buf, (int)(fbi.len / 8u),
            mp_obj_get_int(a[8]), mp_obj_get_int(a[9]),
            mp_obj_get_int(a[10]), mp_obj_get_int(a[11]),
            mp_obj_get_int(a[12]), mp_obj_get_int(a[13]),
            mp_obj_get_int(a[14]), mp_obj_get_int(a[15]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_text_obj, 16, 16, moy_gfx_text);

// --- draw gates: the console CHROME's native fast path (#155) ----------------
//
// WHY (measured on P4 glass 2026-07-26, warm heap):
//     cv.rect(x, y, w, h, c)      50.2 us
//     moy_gfx.fill_rect(...)       5.2 us   <- the same pixels
//     an EMPTY 5-arg Python method 5.5 us   <- the dispatch floor
//     cv.print("Hello", ...)      71.1 us
//     moy_gfx.text(...)           31.9 us
// So ~90% of a chrome rect and ~55% of a chrome print is MicroPython wrapper --
// two Python frames (rect -> _fill), four int() calls, a palette double-index --
// around a kernel that is already fast. A windowed Settings scroll issues ~94
// rects + ~29 prints per frame, so that overhead alone is ~6ms of a ~70ms frame,
// and it scales with every new panel and every glyph a smaller font fits.
//
// NOT A DEFERRED QUEUE. The spr_gate (#63) batches because ITS win is amortising
// the MP->C boundary over a run of sprites. Here the boundary is only 5.2us while
// the Python frame is 45us, so a queue would buy ~0.3ms/frame more than drawing
// immediately -- and would cost a draw-ORDER contract across every other verb
// (cls/pix/line/circ/spr/map/blit_*/scroll_rect all read or write the same
// buffer). These gates therefore draw IMMEDIATELY: same pixels, same order, same
// frame, just without the Python frame. Nothing else in the canvas changes.
//
// A gate reads live canvas state through a shared `DrawCtx`, which holds the
// canvas's ROW in the glass (moy_canvas.h): its slot and the generation word it
// had when the ctx was made. Every op checks the two -- an index and a compare --
// and then reads the row: the pixels the canvas was last pointed at (the DPI
// ping-pong re-points it every frame), the draw state the Python side writes
// when camera/clip/font-scale change (rare) and the 64-entry table already
// resolved through pal(). A canvas released under a gate is refused, loudly.
// Anything unusual -- kwargs, a wrong arg count, a non-numeric coord, a
// non-string print -- delegates verbatim to `fallback`, the original bound Python
// method, so semantics are IDENTICAL and this is purely a fast lane.

enum {
    ST_CAM_X = 0, ST_CAM_Y,
    ST_CX0, ST_CY0, ST_CX1, ST_CY1,
    ST_W, ST_H,
    ST_FONT_SCALE,
    ST_PROF,                 // 1 = accumulate the DRAW2 timers below
    ST_N_FILL, ST_N_TEXT,    // call counts (always) -- proof the gate is live
    ST_T_FILL, ST_T_TEXT,    // microseconds (only while ST_PROF)
    ST_FILLP,                // 1 while a fill pattern is set (rect/rectb decline)
    ST_DMA_MIN,              // a rect this many pixels or more declines: the
                             // canvas's own verb hands it to a DMA fill (0: never)
    ST_LEN
};

enum { GATE_RECT = 0, GATE_RECTB, GATE_PRINT, GATE_PIX };

typedef struct _moy_gfx_draw_ctx_obj_t {
    mp_obj_base_t base;
    mp_obj_t canvas;         // for the rare flush_batch upcall
    mp_obj_t crow_obj;       // held: the moy_glass.Canvas the row is
    mp_obj_t batch_obj;      // held: the sprite queue array('h'), or None
    mp_obj_t font_obj;       // held: the petme128 blob
    const moy_htab_t *ctab;  // the canvas table, and the row's slot and word
    uint32_t slot;
    uint32_t word;
    uint16_t *px;            // the row's pixels, as of the last ctx_live
    size_t cap;              // ...their capacity in pixels
    int32_t *st;             // the row's draw state and table (the canvas
    uint16_t *pal;           // table is reserved whole: rows never move)
    size_t npal;
    int16_t *batch;          // sprite queue, or NULL
    size_t batch_len;        // queue capacity in int16 slots (clamps q[0])
    const uint8_t *font;
    mp_int_t nglyphs;
    mp_int_t first;
    // #67 stage-1 (moycore): the C-side batch source -- the cart's INDEXED
    // sheet + palt, registered by the Lua glue (set_batch_src) so a run break
    // or the #63 order-rule flush never upcalls (moy_gfx_capi_flush_batch).
    // Objects held so the gc keeps the buffers alive; set_batch_src(None)
    // clears. bpalt may be NULL (all-opaque), like blit_batch's None.
    mp_obj_t bsrc_obj;
    mp_obj_t bpalt_obj;
    const uint8_t *bsrc;
    const uint8_t *bpalt;
    // #67 stage-1b: the tilemap source for the direct tline (set_map_src) --
    // same live-read/held-object rules as the batch source above.
    mp_obj_t msrc_obj;
    const uint8_t *msrc;
    mp_int_t msrc_w, msrc_h;     // in TILES, like TileMap.w/h
} moy_gfx_draw_ctx_obj_t;

// The row the ctx draws into, checked: false when the canvas has been released
// (the ctx's view of it is then cleared) or never pointed at pixels.
static inline bool ctx_live(moy_gfx_draw_ctx_obj_t *c) {
    moy_canvas_row_t *r = moy_canvas_check(c->ctab, c->slot, c->word);
    if (r == NULL) {
        c->px = NULL;
        c->cap = 0;
        return false;
    }
    c->px = r->px;
    c->cap = r->cap;
    return c->px != NULL;
}

static MP_NORETURN void ctx_stale(void) {
    mp_raise_ValueError(MP_ERROR_TEXT("draw into a released canvas"));
}

static inline void gate_fill(moy_gfx_draw_ctx_obj_t *c, mp_int_t x, mp_int_t y,
                             mp_int_t w, mp_int_t h, uint16_t col);

// fill_rects(arr, n, ox, oy, c): the #163 span-batch verb -- draw n packed
// quads (x, y, w, h, ci as int16, 5 slots each) through the same gate_fill the
// rect gate uses (camera/clip/pal identical), in ONE MP->C call. ox/oy shift
// every quad (relative span lists -- chrome glyphs); c >= 0 overrides every
// quad's ci (one-color packs cached across theme changes). n < 0 means "the
// whole array". Counted as n fills in ST_N_FILL so DRAW2 gate liveness and the
// per-frame fill attribution stay honest.
static mp_obj_t moy_gfx_draw_ctx_fill_rects(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    moy_gfx_draw_ctx_obj_t *c = MP_OBJ_TO_PTR(a[0]);
    if (!ctx_live(c)) {
        if (moy_canvas_check(c->ctab, c->slot, c->word) == NULL) {
            ctx_stale();
        }
        mp_raise_msg(&mp_type_RuntimeError,
                     MP_ERROR_TEXT("fill_rects: no destination buffer"));
    }
    mp_buffer_info_t bi;
    mp_get_buffer_raise(a[1], &bi, MP_BUFFER_READ);
    const int16_t *q = (const int16_t *)bi.buf;
    mp_int_t nmax = (mp_int_t)(bi.len / (2 * 5));
    mp_int_t n = mp_obj_get_int(a[2]);
    if (n < 0 || n > nmax) n = nmax;
    mp_int_t ox = mp_obj_get_int(a[3]);
    mp_int_t oy = mp_obj_get_int(a[4]);
    mp_int_t cov = mp_obj_get_int(a[5]);
    // #63 order rule: a pending sprite run must land before any other primitive.
    if (c->batch != NULL && c->batch[0] > 4) {
        mp_obj_t dest[2];
        mp_load_method(c->canvas, MP_QSTR_flush_batch, dest);
        mp_call_method_n_kw(0, 0, dest);
    }
    int32_t *st = c->st;
    uint32_t t0 = st[ST_PROF] ? (uint32_t)mp_hal_ticks_us() : 0;
    uint16_t col = 0;
    bool have_col = false;
    if (cov >= 0) {
        col = c->pal[(size_t)(cov & moy_canvas_cmask)];
        have_col = true;
    }
    for (mp_int_t i = 0; i < n; i++) {
        const int16_t *p = q + i * 5;
        uint16_t cc = have_col
            ? col : c->pal[(size_t)(p[4] & moy_canvas_cmask)];
        gate_fill(c, (mp_int_t)p[0] + ox, (mp_int_t)p[1] + oy,
                  (mp_int_t)p[2], (mp_int_t)p[3], cc);
    }
    st[ST_N_FILL] += n;
    if (st[ST_PROF]) st[ST_T_FILL] += (int32_t)(mp_hal_ticks_us() - t0);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_draw_ctx_fill_rects_obj,
                                           6, 6, moy_gfx_draw_ctx_fill_rects);

// set_batch_src(sheet_pix, sheetw, sheeth, palt) / set_batch_src(None):
// register (or clear) the C-side sprite-batch source (#67 stage-1). The sheet
// must be moy-shaped (the same is_moy_sheet gate blit_batch applies -- a
// refusal raises so the caller can fall back to the upcall protocol); `palt`
// is the canvas's 64-byte transparency table or None. The registered OBJECTS
// are held on the ctx, so live in-place edits (a paint stroke mid-run) are
// seen by the very next flush -- the buffers are read fresh each time.
static mp_obj_t moy_gfx_draw_ctx_set_batch_src(size_t n_args, const mp_obj_t *a) {
    moy_gfx_draw_ctx_obj_t *c = MP_OBJ_TO_PTR(a[0]);
    if (n_args == 2 && a[1] == mp_const_none) {
        c->bsrc_obj = mp_const_none;
        c->bpalt_obj = mp_const_none;
        c->bsrc = NULL;
        c->bpalt = NULL;
        return mp_const_none;
    }
    if (n_args != 5) {
        mp_raise_TypeError(MP_ERROR_TEXT("set_batch_src(pix, w, h, palt)"));
    }
    mp_buffer_info_t sb;
    mp_get_buffer_raise(a[1], &sb, MP_BUFFER_READ);
    mp_int_t w = mp_obj_get_int(a[2]);
    mp_int_t h = mp_obj_get_int(a[3]);
    if (!mg_is_moy_sheet(w, h, sb.len)) {
        mp_raise_ValueError(MP_ERROR_TEXT("set_batch_src: not a moy sheet"));
    }
    const uint8_t *palt = NULL;
    mp_obj_t palt_obj = mp_const_none;
    if (a[4] != mp_const_none) {
        mp_buffer_info_t pb;
        mp_get_buffer_raise(a[4], &pb, MP_BUFFER_READ);
        if (pb.len < 64) {
            mp_raise_ValueError(MP_ERROR_TEXT("set_batch_src: palt too small"));
        }
        palt = (const uint8_t *)pb.buf;
        palt_obj = a[4];
    }
    c->bsrc_obj = a[1];
    c->bpalt_obj = palt_obj;
    c->bsrc = (const uint8_t *)sb.buf;
    c->bpalt = palt;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_draw_ctx_set_batch_src_obj,
                                           2, 5, moy_gfx_draw_ctx_set_batch_src);

// set_map_src(cells, mw, mh) / set_map_src(None): register (or clear) the
// tilemap the direct tline samples (#67 stage-1b). `cells` is the TileMap
// bytearray (id+1, 0 = empty), mw/mh in TILES -- the same shape the tline
// verb takes, with its guards applied at registration so the hot path never
// checks. Held + read live, like set_batch_src.
static mp_obj_t moy_gfx_draw_ctx_set_map_src(size_t n_args, const mp_obj_t *a) {
    moy_gfx_draw_ctx_obj_t *c = MP_OBJ_TO_PTR(a[0]);
    if (n_args == 2 && a[1] == mp_const_none) {
        c->msrc_obj = mp_const_none;
        c->msrc = NULL;
        c->msrc_w = 0;
        c->msrc_h = 0;
        return mp_const_none;
    }
    if (n_args != 4) {
        mp_raise_TypeError(MP_ERROR_TEXT("set_map_src(cells, mw, mh)"));
    }
    mp_buffer_info_t cb;
    mp_get_buffer_raise(a[1], &cb, MP_BUFFER_READ);
    mp_int_t mw = mp_obj_get_int(a[2]);
    mp_int_t mh = mp_obj_get_int(a[3]);
    if (!mg_map_ok((int)mw, (int)mh, cb.len)) {
        mp_raise_ValueError(MP_ERROR_TEXT("set_map_src: not a moy map"));
    }
    c->msrc_obj = a[1];
    c->msrc = (const uint8_t *)cb.buf;
    c->msrc_w = mw;
    c->msrc_h = mh;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_draw_ctx_set_map_src_obj,
                                           2, 4, moy_gfx_draw_ctx_set_map_src);

static const mp_rom_map_elem_t moy_gfx_draw_ctx_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_set_batch_src),
      MP_ROM_PTR(&moy_gfx_draw_ctx_set_batch_src_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_map_src),
      MP_ROM_PTR(&moy_gfx_draw_ctx_set_map_src_obj) },
    { MP_ROM_QSTR(MP_QSTR_fill_rects),
      MP_ROM_PTR(&moy_gfx_draw_ctx_fill_rects_obj) },
};
static MP_DEFINE_CONST_DICT(moy_gfx_draw_ctx_locals,
                            moy_gfx_draw_ctx_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    moy_gfx_draw_ctx_type,
    MP_QSTR_DrawCtx,
    MP_TYPE_FLAG_NONE,
    locals_dict, &moy_gfx_draw_ctx_locals
);

typedef struct _moy_gfx_draw_gate_obj_t {
    mp_obj_base_t base;
    moy_gfx_draw_ctx_obj_t *ctx;
    mp_obj_t fallback;
    uint8_t kind;
} moy_gfx_draw_gate_obj_t;

// A coordinate/colour arg: int or float (kid + layout code both produce floats).
static inline bool gate_num(mp_obj_t o, mp_int_t *out) {
    if (mp_obj_is_small_int(o)) {
        *out = MP_OBJ_SMALL_INT_VALUE(o);
        return true;
    }
    if (mp_obj_is_float(o)) {
        *out = (mp_int_t)mp_obj_get_float(o);
        return true;
    }
    return false;
}

// The _fill body: camera-offset, intersect with the clip rect, fill. Mirrors
// DeviceCanvas._fill exactly (same clamp order, same empty-rect early out) so
// gated and ungated pixels are identical.
static inline void gate_fill(moy_gfx_draw_ctx_obj_t *c, mp_int_t x, mp_int_t y,
                             mp_int_t w, mp_int_t h, uint16_t col) {
    const int32_t *st = c->st;
    mp_int_t stride = st[ST_W];
    if (stride <= 0) return;
    x -= st[ST_CAM_X];
    y -= st[ST_CAM_Y];
    mp_int_t x0 = st[ST_CX0], y0 = st[ST_CY0];
    if (x > x0) x0 = x;
    if (y > y0) y0 = y;
    mp_int_t x1 = x + w, y1 = y + h;
    if (x1 > st[ST_CX1]) x1 = st[ST_CX1];
    if (y1 > st[ST_CY1]) y1 = st[ST_CY1];
    if (x0 < 0) x0 = 0;
    if (y0 < 0) y0 = 0;
    if (x1 > stride) x1 = stride;
    mp_int_t rows = (mp_int_t)(c->cap / (size_t)stride);
    if (y1 > rows) y1 = rows;
    if (x1 <= x0 || y1 <= y0) return;
    for (mp_int_t row = y0; row < y1; row++) {
        mg_fill_run(c->px + (size_t)row * (size_t)stride + (size_t)x0,
                         (size_t)(x1 - x0), col);
    }
}

// The ctx's text target: its buffer, camera and clip (moy_text.h).
static moy_text_target_t ctx_text_target(const moy_gfx_draw_ctx_obj_t *c) {
    const int32_t *st = c->st;
    moy_text_target_t t = {c->px, (size_t)c->cap, (int)st[ST_W], (int)st[ST_CAM_X],
                           (int)st[ST_CAM_Y], (int)st[ST_CX0], (int)st[ST_CY0],
                           (int)st[ST_CX1], (int)st[ST_CY1], 0, 0};
    return t;
}

static mp_obj_t draw_gate_call(mp_obj_t self_in, size_t n_args, size_t n_kw,
                               const mp_obj_t *args) {
    moy_gfx_draw_gate_obj_t *g = MP_OBJ_TO_PTR(self_in);
    moy_gfx_draw_ctx_obj_t *c = g->ctx;
    uint8_t kind = g->kind;
    if (!ctx_live(c)) {
        if (moy_canvas_check(c->ctab, c->slot, c->word) == NULL) {
            ctx_stale();
        }
        return mp_call_function_n_kw(g->fallback, n_args, n_kw, args);
    }
    if (n_kw != 0) {
        return mp_call_function_n_kw(g->fallback, n_args, n_kw, args);
    }
    // A fill pattern (SPEC.md 6) is the shape verbs' two-colour lane, which
    // the solid fills below do not draw: rect and rectb go to the canvas's
    // own verbs while one is set. print and pix are not shape verbs.
    if (c->st[ST_FILLP] && (g->kind == GATE_RECT || g->kind == GATE_RECTB)) {
        return mp_call_function_n_kw(g->fallback, n_args, n_kw, args);
    }
    // A pending sprite run must land before any other primitive (#63 order).
    if (c->batch != NULL && c->batch[0] > 4) {
        mp_obj_t dest[2];
        mp_load_method(c->canvas, MP_QSTR_flush_batch, dest);
        mp_call_method_n_kw(0, 0, dest);
    }
    int32_t *st = c->st;
    uint32_t t0 = st[ST_PROF] ? (uint32_t)mp_hal_ticks_us() : 0;

    if (kind == GATE_PRINT) {
        // print(s, x, y, c[, scale]) -- the legacy per-call `scale` is IGNORED
        // (system-UI scaling is the #39 font_scale path), exactly like the
        // Python DeviceCanvas.print / P4SystemCanvas.print it replaces. It
        // draws in the print font (moy_text.h): petme128 unless the shell
        // named one, and petme128 while a cart's code runs.
        if (n_args < 4 || n_args > 5 || !mp_obj_is_str(args[0])) {
            return mp_call_function_n_kw(g->fallback, n_args, n_kw, args);
        }
        mp_int_t x, y, ci;
        if (!gate_num(args[1], &x) || !gate_num(args[2], &y)
            || !gate_num(args[3], &ci)) {
            return mp_call_function_n_kw(g->fallback, n_args, n_kw, args);
        }
        size_t slen;
        const char *s = mp_obj_str_get_data(args[0], &slen);
        moy_text_target_t tt = ctx_text_target(c);
        moy_text(&tt, moy_text_print_font(), MOY_TEXT_PY, (const uint8_t *)s, slen, x, y,
                 c->pal[(size_t)(ci & moy_canvas_cmask)], st[ST_FONT_SCALE],
                 MOY_TEXT_LEFT, -1);
        st[ST_N_TEXT]++;
        if (st[ST_PROF]) st[ST_T_TEXT] += (int32_t)(mp_hal_ticks_us() - t0);
        return mp_const_none;
    }

    if (kind == GATE_PIX) {
        // pix(x, y, c) writes; the 2-arg READ form returns a value -> Python.
        mp_int_t x, y, ci;
        if (n_args != 3 || !gate_num(args[0], &x) || !gate_num(args[1], &y)
            || !gate_num(args[2], &ci)) {
            return mp_call_function_n_kw(g->fallback, n_args, n_kw, args);
        }
        gate_fill(c, x, y, 1, 1, c->pal[(size_t)(ci & moy_canvas_cmask)]);
        st[ST_N_FILL]++;
        if (st[ST_PROF]) st[ST_T_FILL] += (int32_t)(mp_hal_ticks_us() - t0);
        return mp_const_none;
    }

    // rect / rectb (x, y, w, h, c)
    mp_int_t v[5];
    if (n_args != 5) {
        return mp_call_function_n_kw(g->fallback, n_args, n_kw, args);
    }
    for (size_t i = 0; i < 5; i++) {
        if (!gate_num(args[i], &v[i])) {
            return mp_call_function_n_kw(g->fallback, n_args, n_kw, args);
        }
    }
    if (kind == GATE_RECT && st[ST_DMA_MIN] > 0 && v[2] > 0 && v[3] > 0
        && v[2] * v[3] >= st[ST_DMA_MIN]) {
        return mp_call_function_n_kw(g->fallback, n_args, n_kw, args);
    }
    uint16_t col = c->pal[(size_t)(v[4] & moy_canvas_cmask)];
    if (kind == GATE_RECT) {
        gate_fill(c, v[0], v[1], v[2], v[3], col);
    } else {
        // rectb = outline: the same four clipped fills the Python path issues.
        gate_fill(c, v[0], v[1], v[2], 1, col);
        gate_fill(c, v[0], v[1] + v[3] - 1, v[2], 1, col);
        gate_fill(c, v[0], v[1], 1, v[3], col);
        gate_fill(c, v[0] + v[2] - 1, v[1], 1, v[3], col);
    }
    st[ST_N_FILL]++;
    if (st[ST_PROF]) st[ST_T_FILL] += (int32_t)(mp_hal_ticks_us() - t0);
    return mp_const_none;
}

static MP_DEFINE_CONST_OBJ_TYPE(
    moy_gfx_draw_gate_type,
    MP_QSTR_draw_gate,
    MP_TYPE_FLAG_NONE,
    call, draw_gate_call
);

// make_draw_ctx(canvas, crow, batch, font, first) -> DrawCtx.
//   crow  -- the canvas's moy_glass.Canvas: its row holds the pixels, the draw
//            state (ST_*) and the pal()-resolved colour table
//   batch -- the canvas's sprite queue array('h'), or None
//   font  -- the petme128 glyph blob; first -- its first codepoint
static mp_obj_t moy_gfx_make_draw_ctx(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    uint32_t ch = (uint32_t)mp_obj_get_int(mp_load_attr(a[1], MP_QSTR_h));
    moy_canvas_row_t *r;
    if (moy_canvas_get(ch, &r) != MOY_GLASS_OK) {
        ctx_stale();
    }
    mp_buffer_info_t fbi;
    mp_get_buffer_raise(a[3], &fbi, MP_BUFFER_READ);
    moy_gfx_draw_ctx_obj_t *c = mp_obj_malloc(moy_gfx_draw_ctx_obj_t,
                                              &moy_gfx_draw_ctx_type);
    c->canvas = a[0];
    c->crow_obj = a[1];
    c->batch_obj = a[2];
    c->font_obj = a[3];
    c->ctab = moy_canvas_table();
    c->slot = ch & 0xffu;
    c->word = moy_canvas_word(ch);
    c->px = r->px;
    c->cap = r->cap;
    c->st = r->st;
    c->pal = r->pal;
    c->npal = MOY_CANVAS_PAL;
    c->batch = NULL;
    c->batch_len = 0;
    if (a[2] != mp_const_none) {
        mp_buffer_info_t bbi;
        if (mp_get_buffer(a[2], &bbi, MP_BUFFER_RW) && bbi.len >= 2 * 4) {
            c->batch = (int16_t *)bbi.buf;
            c->batch_len = bbi.len / 2u;
        }
    }
    c->bsrc_obj = mp_const_none;
    c->bpalt_obj = mp_const_none;
    c->bsrc = NULL;
    c->bpalt = NULL;
    c->msrc_obj = mp_const_none;
    c->msrc = NULL;
    c->msrc_w = 0;
    c->msrc_h = 0;
    c->font = (const uint8_t *)fbi.buf;
    c->nglyphs = (mp_int_t)(fbi.len / 8u);
    c->first = mp_obj_get_int(a[4]);
    return MP_OBJ_FROM_PTR(c);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_make_draw_ctx_obj, 5, 5,
                                           moy_gfx_make_draw_ctx);

// make_draw_gate(ctx, kind, fallback) -> a callable replacing one canvas verb.
// kind: 0 rect, 1 rectb, 2 print, 3 pix.
static mp_obj_t moy_gfx_make_draw_gate(mp_obj_t ctx_in, mp_obj_t kind_in,
                                       mp_obj_t fallback) {
    if (!mp_obj_is_type(ctx_in, &moy_gfx_draw_ctx_type)) {
        mp_raise_TypeError(MP_ERROR_TEXT("need a DrawCtx"));
    }
    mp_int_t kind = mp_obj_get_int(kind_in);
    if (kind < 0 || kind > GATE_PIX) {
        mp_raise_ValueError(MP_ERROR_TEXT("bad gate kind"));
    }
    moy_gfx_draw_gate_obj_t *g = mp_obj_malloc(moy_gfx_draw_gate_obj_t,
                                               &moy_gfx_draw_gate_type);
    g->ctx = MP_OBJ_TO_PTR(ctx_in);
    g->fallback = fallback;
    g->kind = (uint8_t)kind;
    return MP_OBJ_FROM_PTR(g);
}
static MP_DEFINE_CONST_FUN_OBJ_3(moy_gfx_make_draw_gate_obj,
                                 moy_gfx_make_draw_gate);

// --- the exported C draw API (moy_gfx_capi.h -- moy_lua's direct verbs) -----
//
// Thin non-static wrappers over the SAME machinery the gates and MP verbs use:
// gate_fill for the fill family, mg_canvas_solid + the libmoy kernels for
// the shapes, mg_text_raw for print (the gate's lane -- at cart scale it
// and libmoy's moy_print are pinned byte-identical by the text conformance
// scenes). Nothing here parses args, upcalls, allocates, or raises: the
// callers run inside Lua C functions where an MP exception must not longjmp.

moy_gfx_draw_ctx_t *moy_gfx_capi_ctx(mp_obj_t obj) {
    if (!mp_obj_is_type(obj, &moy_gfx_draw_ctx_type)) {
        return NULL;
    }
    return MP_OBJ_TO_PTR(obj);
}

bool moy_gfx_capi_ready(moy_gfx_draw_ctx_t *c) {
    return ctx_live(c) && c->st[ST_W] > 0;
}

bool moy_gfx_capi_batch_pending(const moy_gfx_draw_ctx_t *c) {
    return c->batch != NULL && c->batch[0] > 4;
}

mp_obj_t moy_gfx_capi_canvas(const moy_gfx_draw_ctx_t *c) {
    return c->canvas;
}

bool moy_gfx_capi_prof(const moy_gfx_draw_ctx_t *c) {
    return c->st[ST_PROF] != 0;
}

static inline uint16_t capi_col(const moy_gfx_draw_ctx_t *c, int ci) {
    return c->pal[(size_t)(ci & 63)];   // the C API draws carts' colours
}

void moy_gfx_capi_fill(moy_gfx_draw_ctx_t *c, int x, int y, int w, int h, int ci) {
    if (!ctx_live(c)) {
        return;
    }
    gate_fill(c, x, y, w, h, capi_col(c, ci));
    c->st[ST_N_FILL]++;
}

void moy_gfx_capi_rectb(moy_gfx_draw_ctx_t *c, int x, int y, int w, int h, int ci) {
    if (!ctx_live(c)) {
        return;
    }
    // The same four clipped fills the rect gate and the Python path issue.
    uint16_t col = capi_col(c, ci);
    gate_fill(c, x, y, w, 1, col);
    gate_fill(c, x, y + h - 1, w, 1, col);
    gate_fill(c, x, y, 1, h, col);
    gate_fill(c, x + w - 1, y, 1, h, col);
    c->st[ST_N_FILL]++;
}

// Borrow a solid-colour libmoy canvas from the ctx state, exactly the way the
// MP shape verbs build one from their scalar args (clip clamped to the buffer
// first). False when the ctx has no usable destination.
static bool capi_solid(moy_gfx_draw_ctx_t *c, moy_canvas *mc, int ci) {
    const int32_t *st = c->st;
    mp_int_t dw = st[ST_W];
    if (dw <= 0 || !ctx_live(c)) {
        return false;
    }
    int cx0 = st[ST_CX0], cy0 = st[ST_CY0];
    int cx1 = st[ST_CX1], cy1 = st[ST_CY1];
    mg_clip(dw, c->cap, &cx0, &cy0, &cx1, &cy1);
    mg_canvas_solid(mc, c->px, dw, c->cap, capi_col(c, ci),
                         st[ST_CAM_X], st[ST_CAM_Y], cx0, cy0, cx1, cy1);
    return true;
}

void moy_gfx_capi_line(moy_gfx_draw_ctx_t *c, int x0, int y0, int x1, int y1,
                       int ci) {
    moy_canvas mc;
    if (capi_solid(c, &mc, ci)) {
        moy_line(&mc, x0, y0, x1, y1, 0);
    }
}

void moy_gfx_capi_circ(moy_gfx_draw_ctx_t *c, int cx, int cy, int r, int ci,
                       bool outline) {
    moy_canvas mc;
    if (r < 0 || !capi_solid(c, &mc, ci)) {
        return;
    }
    if (outline) {
        moy_circb(&mc, cx, cy, r, 0);
    } else {
        moy_circ(&mc, cx, cy, r, 0);
    }
}

void moy_gfx_capi_tri(moy_gfx_draw_ctx_t *c, int x1, int y1, int x2, int y2,
                      int x3, int y3, int ci) {
    moy_canvas mc;
    if (capi_solid(c, &mc, ci)) {
        moy_tri(&mc, x1, y1, x2, y2, x3, y3, 0);
    }
}

void moy_gfx_capi_print(moy_gfx_draw_ctx_t *c, const uint8_t *s, size_t slen,
                        int x, int y, int ci) {
    if (!ctx_live(c)) {
        return;
    }
    moy_text_target_t tt = ctx_text_target(c);
    moy_text(&tt, MOY_FONT_PETME128, MOY_TEXT_PY, s, slen, x, y, capi_col(c, ci),
             c->st[ST_FONT_SCALE], MOY_TEXT_LEFT, -1);
    c->st[ST_N_TEXT]++;
}

bool moy_gfx_capi_batch_src(const moy_gfx_draw_ctx_t *c) {
    return c->bsrc != NULL;
}

// The pending run, flushed in pure C (#67 stage-1): the SAME array-mode walk
// blit_batch performs -- header reset FIRST (flush_batch's re-entrancy rule),
// then libmoy's moy_spr per quad against the registered sheet, colour via the
// ctx's pal-resolved table, camera/clip from the state array. Token-guarded:
// a run stamped by another writer flushes against canvas._batch_sheet, which
// only the Python flush knows -- return false and let the caller upcall.
bool moy_gfx_capi_flush_batch(moy_gfx_draw_ctx_t *c, int token) {
    int16_t *q = c->batch;
    if (q == NULL) {
        return true;                   // no queue: nothing to own
    }
    mp_int_t next = q[0];
    if (next <= 4) {
        return true;                   // empty: done trivially
    }
    if (c->bsrc == NULL || !ctx_live(c) || q[3] != (int16_t)token) {
        return false;                  // caller must upcall canvas.flush_batch
    }
    mp_int_t dw = c->st[ST_W];
    if (dw <= 0) {
        return false;
    }
    if ((size_t)next > c->batch_len) {
        next = (mp_int_t)c->batch_len;
    }
    mp_int_t key = q[1];
    mp_int_t scale = q[2];
    if (scale < 1) {
        scale = 1;
    }
    int cx0 = c->st[ST_CX0], cy0 = c->st[ST_CY0];
    int cx1 = c->st[ST_CX1], cy1 = c->st[ST_CY1];
    mg_clip(dw, c->cap, &cx0, &cy0, &cx1, &cy1);
    q[0] = 4;                          // reset FIRST -- mirror flush_batch
    moy_canvas cv;
    moy_sheet sh;
    mg_canvas(&cv, c->px, dw, c->cap, c->pal, c->bpalt,
                   c->st[ST_CAM_X], c->st[ST_CAM_Y], cx0, cy0, cx1, cy1);
    moy_sheet_init(&sh, (uint8_t *)c->bsrc);
    for (mp_int_t i = 4; i + 4 <= next; i += 4) {
        moy_spr(&cv, &sh, (int)q[i], (int)q[i + 1], (int)q[i + 2],
                (int)key, (int)scale, (int)(q[i + 3] & 3));
    }
    return true;
}

bool moy_gfx_capi_map_src(const moy_gfx_draw_ctx_t *c) {
    return c->msrc != NULL;
}

const uint8_t *moy_gfx_capi_map_cells(const moy_gfx_draw_ctx_t *c,
                                      int *mw, int *mh) {
    if (c->msrc == NULL) {
        return NULL;
    }
    *mw = (int)c->msrc_w;
    *mh = (int)c->msrc_h;
    return c->msrc;
}

// Borrow a full libmoy canvas (pal LUT + palt, unlike capi_solid's one-colour
// table) from the ctx state -- what the sheet-sampling verbs need. False when
// the ctx has no usable destination.
static bool capi_texture_canvas(moy_gfx_draw_ctx_t *c, moy_canvas *mc) {
    const int32_t *st = c->st;
    mp_int_t dw = st[ST_W];
    if (dw <= 0 || !ctx_live(c)) {
        return false;
    }
    int cx0 = st[ST_CX0], cy0 = st[ST_CY0];
    int cx1 = st[ST_CX1], cy1 = st[ST_CY1];
    mg_clip(dw, c->cap, &cx0, &cy0, &cx1, &cy1);
    mg_canvas(mc, c->px, dw, c->cap, c->pal, c->bpalt,
                   st[ST_CAM_X], st[ST_CAM_Y], cx0, cy0, cx1, cy1);
    return true;
}

// sspr against the REGISTERED sheet (set_batch_src) -- the same moy_sspr call
// the MP verb makes, state from the ctx. Caller gates on capi_batch_src.
void moy_gfx_capi_sspr(moy_gfx_draw_ctx_t *c, int sx, int sy, int sw, int sh,
                       int dx, int dy, int ddw, int ddh, int ck, int flip) {
    moy_canvas mc;
    moy_sheet s;
    if (c->bsrc == NULL || sw <= 0 || sh <= 0 || ddw <= 0 || ddh <= 0
        || !capi_texture_canvas(c, &mc)) {
        return;
    }
    moy_sheet_init(&s, (uint8_t *)c->bsrc);
    moy_sspr(&mc, &s, sx, sy, sw, sh, dx, dy, ddw, ddh, ck, flip);
}

// tline against the registered sheet + map (set_batch_src + set_map_src).
// u/v/du/dv are 16.16 fixed-point ints, exactly the MP verb's contract.
void moy_gfx_capi_tline(moy_gfx_draw_ctx_t *c, int x0, int y0, int x1, int y1,
                        int32_t u, int32_t v, int32_t du, int32_t dv, int ck) {
    moy_canvas mc;
    moy_sheet s;
    moy_map m;
    if (c->bsrc == NULL || c->msrc == NULL || !capi_texture_canvas(c, &mc)) {
        return;
    }
    moy_sheet_init(&s, (uint8_t *)c->bsrc);
    moy_map_init(&m, (uint8_t *)c->msrc, (int)c->msrc_w, (int)c->msrc_h);
    moy_tline(&mc, &s, &m, x0, y0, x1, y1, u, v, du, dv, ck);
}

// pack_strip(fb, fb_w, x, y, w, rows, dst) -- copy a (w x rows) window of the
// framebuffer into dst contiguously (row-major). Full-width is one memcpy;
// cropped rects are packed row-by-row in C (the slow Stage 2 Python path).
static mp_obj_t moy_gfx_pack_strip(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t fbcap, dcap;
    const uint16_t *fb = moy_gfx_buf_r(a[0], &fbcap);
    mp_int_t fb_w = mp_obj_get_int(a[1]);
    mp_int_t x = mp_obj_get_int(a[2]);
    mp_int_t y = mp_obj_get_int(a[3]);
    mp_int_t w = mp_obj_get_int(a[4]);
    mp_int_t rows = mp_obj_get_int(a[5]);
    uint16_t *dst = moy_gfx_buf_w(a[6], &dcap);
    if (fb_w <= 0 || w <= 0 || rows <= 0 || x < 0 || y < 0) return mp_const_none;
    if (x + w > fb_w) return mp_const_none;
    if ((size_t)(y + rows) * (size_t)fb_w > fbcap) return mp_const_none;
    if ((size_t)w * (size_t)rows > dcap) return mp_const_none;
    if (x == 0 && w == fb_w) {
        memcpy(dst, fb + (size_t)y * (size_t)fb_w, (size_t)w * (size_t)rows * 2u);
    } else {
        for (mp_int_t row = 0; row < rows; row++) {
            memcpy(dst + (size_t)row * (size_t)w,
                   fb + (size_t)(y + row) * (size_t)fb_w + (size_t)x,
                   (size_t)w * 2u);
        }
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gfx_pack_strip_obj, 7, 7, moy_gfx_pack_strip);

// native_code_free_all() -> bool: reclaim the esp32 port's @micropython.native
// exec arena (#66 repeat-run cliff fix -- the arena is GROW-ONLY until soft
// reset; the cart loader frees it on a compile miss, when no cart native
// function objects are live). The symbol gains external linkage via the
// build's esp32_native_code_free.patch; declared WEAK here so this same file
// still links on builds without the patch (the unix bench port, the mainline
// P4 until its build.sh applies the twin patch) -- there the address is NULL
// and the call reports False (no reclaim available).
extern void esp_native_code_free_all(void) __attribute__((weak));

static mp_obj_t moy_gfx_native_code_free_all(void) {
    if (&esp_native_code_free_all == NULL) {
        return mp_const_false;
    }
    esp_native_code_free_all();
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_gfx_native_code_free_all_obj, moy_gfx_native_code_free_all);

// --- membench (#66/#67, 2026-08-10): price the indexed-SRAM-canvas idea ----
//
// The P4 A/B'd indexed-vs-RGB565 and declined indexed, but the T-Deck was
// recorded as "the untested opposite shape: it already pays an SRAM bounce
// copy the resolve could ride". This measures that shape's raw ingredients on
// whatever board runs it: per-pixel fill and tile-blit cost by destination
// REGION (internal SRAM vs PSRAM) and pixel WIDTH (8-bit index vs RGB565),
// plus the chunked 8->16 LUT resolve a bounce-riding flush would add and the
// chunked PSRAM->SRAM memcpy the flush pays TODAY. All kernels are plain
// per-pixel loops -- the raster's shape -- so the numbers compare shapes, not
// compiler tricks. Returns a 10-tuple of us (min of 3 passes), -1 where the
// buffer would not allocate (a 153KB internal RGB565 canvas is EXPECTED to
// fail on the S3 -- that failure is the point of the 8-bit candidate):
//   (fill16_sram, fill16_psram, fill8_sram, fill8_psram,
//    blit16_sram, blit16_psram, blit8_sram, blit8_psram, resolve, bounce)
#ifdef MOY_ON_BOARD
#include "moy_kmem.h"
#define MOY_GFX_HAS_MEMBENCH 1

#define MB_W 320
#define MB_H 240
#define MB_PX (MB_W * MB_H)
#define MB_TILE 16
#define MB_TILES 300             /* 300 x 16x16 = 76800 px = one frame */
#define MB_CHUNK_PX 9600         /* resolve/bounce chunk: 8 chunks a frame */
#define MB_REPS 3

static uint32_t mb_fill16(uint16_t *d) {
    uint32_t t0 = (uint32_t)mp_hal_ticks_us();
    for (int y = 0; y < MB_H; y++) {
        uint16_t *row = d + y * MB_W;
        for (int x = 0; x < MB_W; x++) row[x] = 0xAAAA;
    }
    return (uint32_t)mp_hal_ticks_us() - t0;
}

static uint32_t mb_fill8(uint8_t *d) {
    uint32_t t0 = (uint32_t)mp_hal_ticks_us();
    for (int y = 0; y < MB_H; y++) {
        uint8_t *row = d + y * MB_W;
        for (int x = 0; x < MB_W; x++) row[x] = 0x2A;
    }
    return (uint32_t)mp_hal_ticks_us() - t0;
}

static uint32_t mb_blit16(uint16_t *d, const uint16_t *src, size_t src_px) {
    uint32_t t0 = (uint32_t)mp_hal_ticks_us();
    uint32_t o = 12345;
    for (int t = 0; t < MB_TILES; t++) {
        o = o * 1103515245u + 12345u;            /* scattered dst + src reads */
        int dx = (int)(o % (MB_W - MB_TILE));
        int dy = (int)((o >> 8) % (MB_H - MB_TILE));
        const uint16_t *s = src + (o % (src_px - MB_TILE * MB_TILE));
        for (int y = 0; y < MB_TILE; y++) {
            uint16_t *dr = d + (dy + y) * MB_W + dx;
            const uint16_t *sr = s + y * MB_TILE;
            for (int x = 0; x < MB_TILE; x++) dr[x] = sr[x];
        }
    }
    return (uint32_t)mp_hal_ticks_us() - t0;
}

static uint32_t mb_blit8(uint8_t *d, const uint8_t *src, size_t src_px) {
    uint32_t t0 = (uint32_t)mp_hal_ticks_us();
    uint32_t o = 12345;
    for (int t = 0; t < MB_TILES; t++) {
        o = o * 1103515245u + 12345u;
        int dx = (int)(o % (MB_W - MB_TILE));
        int dy = (int)((o >> 8) % (MB_H - MB_TILE));
        const uint8_t *s = src + (o % (src_px - MB_TILE * MB_TILE));
        for (int y = 0; y < MB_TILE; y++) {
            uint8_t *dr = d + (dy + y) * MB_W + dx;
            const uint8_t *sr = s + y * MB_TILE;
            for (int x = 0; x < MB_TILE; x++) dr[x] = sr[x];
        }
    }
    return (uint32_t)mp_hal_ticks_us() - t0;
}

static uint32_t mb_resolve(const uint8_t *s8, uint16_t *chunk,
                           const uint16_t *lut) {
    uint32_t t0 = (uint32_t)mp_hal_ticks_us();
    for (int c = 0; c < MB_PX / MB_CHUNK_PX; c++) {
        const uint8_t *s = s8 + c * MB_CHUNK_PX;
        for (int i = 0; i < MB_CHUNK_PX; i++) chunk[i] = lut[s[i] & 63];
    }
    return (uint32_t)mp_hal_ticks_us() - t0;
}

static uint32_t mb_bounce(const uint16_t *s16, uint16_t *chunk) {
    uint32_t t0 = (uint32_t)mp_hal_ticks_us();
    for (int c = 0; c < MB_PX / MB_CHUNK_PX; c++) {
        memcpy(chunk, s16 + c * MB_CHUNK_PX, MB_CHUNK_PX * 2);
    }
    return (uint32_t)mp_hal_ticks_us() - t0;
}

#define MB_BEST(dst, call) do { \
        uint32_t best = 0xFFFFFFFFu; \
        for (int r = 0; r < MB_REPS; r++) { \
            uint32_t us = (call); \
            if (us < best) best = us; \
        } \
        (dst) = (mp_int_t)best; \
    } while (0)

static mp_obj_t moy_gfx_membench(void) {
    uint16_t *d16s = moy_kalloc(MB_PX * 2, MOY_LIFE_BRIEF, MOY_KMEM_INTERNAL);
    uint16_t *d16p = moy_kalloc(MB_PX * 2, MOY_LIFE_BRIEF, MOY_KMEM_PSRAM);
    uint8_t *d8s = moy_kalloc(MB_PX, MOY_LIFE_BRIEF, MOY_KMEM_INTERNAL);
    uint8_t *d8p = moy_kalloc(MB_PX, MOY_LIFE_BRIEF, MOY_KMEM_PSRAM);
    size_t src_px = 64 * 1024;               /* sprite caches live in PSRAM */
    uint16_t *src16 = moy_kalloc(src_px * 2, MOY_LIFE_BRIEF, MOY_KMEM_PSRAM);
    uint8_t *src8 = moy_kalloc(src_px, MOY_LIFE_BRIEF, MOY_KMEM_PSRAM);
    uint16_t *chunk = moy_kalloc(MB_CHUNK_PX * 2, MOY_LIFE_BRIEF, MOY_KMEM_INTERNAL);
    mp_int_t r[10];
    for (int i = 0; i < 10; i++) r[i] = -1;
    if (src16 != NULL) {
        for (size_t i = 0; i < src_px; i++) src16[i] = (uint16_t)(i * 2654435761u >> 8);
    }
    if (src8 != NULL) {
        for (size_t i = 0; i < src_px; i++) src8[i] = (uint8_t)(i * 2654435761u >> 8);
    }
    if (d16s) MB_BEST(r[0], mb_fill16(d16s));
    if (d16p) MB_BEST(r[1], mb_fill16(d16p));
    if (d8s) MB_BEST(r[2], mb_fill8(d8s));
    if (d8p) MB_BEST(r[3], mb_fill8(d8p));
    if (d16s && src16) MB_BEST(r[4], mb_blit16(d16s, src16, src_px));
    if (d16p && src16) MB_BEST(r[5], mb_blit16(d16p, src16, src_px));
    if (d8s && src8) MB_BEST(r[6], mb_blit8(d8s, src8, src_px));
    if (d8p && src8) MB_BEST(r[7], mb_blit8(d8p, src8, src_px));
    if (d8p && chunk) {
        // The SOURCE is the PSRAM index buffer, not the internal-SRAM one. A
        // resolve that rode the flush would read the CANVAS, and an 8-bit
        // canvas does not fit internal SRAM on an S3 -- which is what the
        // fill8_sram/blit8_sram rows above report as n/a. Sourcing from d8s
        // made this row n/a on every live console for the same reason, so the
        // one number the resolve idea needed was the one never measured.
        static uint16_t lut[64];
        for (int i = 0; i < 64; i++) lut[i] = (uint16_t)(i * 1031);
        MB_BEST(r[8], mb_resolve(d8p, chunk, lut));
    }
    if (d16p && chunk) MB_BEST(r[9], mb_bounce(d16p, chunk));
    moy_kfree(d16s); moy_kfree(d16p); moy_kfree(d8s); moy_kfree(d8p);
    moy_kfree(src16); moy_kfree(src8); moy_kfree(chunk);
    mp_obj_t items[10];
    for (int i = 0; i < 10; i++) items[i] = mp_obj_new_int(r[i]);
    return mp_obj_new_tuple(10, items);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_gfx_membench_obj, moy_gfx_membench);
#endif  // MOY_GFX_HAS_MEMBENCH

static const mp_rom_map_elem_t moy_gfx_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__),   MP_OBJ_NEW_QSTR(MP_QSTR_moy_gfx) },
    { MP_ROM_QSTR(MP_QSTR_native_code_free_all), MP_ROM_PTR(&moy_gfx_native_code_free_all_obj) },
    { MP_ROM_QSTR(MP_QSTR_fill),       MP_ROM_PTR(&moy_gfx_fill_obj) },
    { MP_ROM_QSTR(MP_QSTR_fill_start), MP_ROM_PTR(&moy_gfx_fill_start_obj) },
    { MP_ROM_QSTR(MP_QSTR_fill_land), MP_ROM_PTR(&moy_gfx_fill_land_obj) },
    #ifndef MOY_ON_BOARD
    { MP_ROM_QSTR(MP_QSTR_fill_defer), MP_ROM_PTR(&moy_gfx_fill_defer_obj) },
    #endif
    { MP_ROM_QSTR(MP_QSTR_fill_rect),  MP_ROM_PTR(&moy_gfx_fill_rect_obj) },
    #ifndef MOY_GFX_NO_TOOLKIT
    { MP_ROM_QSTR(MP_QSTR_backdrop),  MP_ROM_PTR(&moy_gfx_backdrop_obj) },
    { MP_ROM_QSTR(MP_QSTR_table), MP_ROM_PTR(&moy_gfx_table_obj) },
    { MP_ROM_QSTR(MP_QSTR_spin), MP_ROM_PTR(&moy_gfx_spin_obj) },
    { MP_ROM_QSTR(MP_QSTR_strokes), MP_ROM_PTR(&moy_gfx_strokes_obj) },
    { MP_ROM_QSTR(MP_QSTR_swarm_start), MP_ROM_PTR(&moy_gfx_swarm_start_obj) },
    { MP_ROM_QSTR(MP_QSTR_swarm_step), MP_ROM_PTR(&moy_gfx_swarm_step_obj) },
    { MP_ROM_QSTR(MP_QSTR_sprites), MP_ROM_PTR(&moy_gfx_sprites_obj) },
    { MP_ROM_QSTR(MP_QSTR_spots), MP_ROM_PTR(&moy_gfx_spots_obj) },
    { MP_ROM_QSTR(MP_QSTR_plane_take), MP_ROM_PTR(&moy_gfx_plane_take_obj) },
    #endif
    { MP_ROM_QSTR(MP_QSTR_blit565),    MP_ROM_PTR(&moy_gfx_blit565_obj) },
    { MP_ROM_QSTR(MP_QSTR_blit565_scale), MP_ROM_PTR(&moy_gfx_blit565_scale_obj) },
    { MP_ROM_QSTR(MP_QSTR_blit565_resize), MP_ROM_PTR(&moy_gfx_blit565_resize_obj) },
    { MP_ROM_QSTR(MP_QSTR_map_covers), MP_ROM_PTR(&moy_gfx_map_covers_obj) },
    { MP_ROM_QSTR(MP_QSTR_blit_map),   MP_ROM_PTR(&moy_gfx_blit_map_obj) },
    { MP_ROM_QSTR(MP_QSTR_blit_batch), MP_ROM_PTR(&moy_gfx_blit_batch_obj) },
    { MP_ROM_QSTR(MP_QSTR_make_spr_gate), MP_ROM_PTR(&moy_gfx_make_spr_gate_obj) },
    { MP_ROM_QSTR(MP_QSTR_make_draw_ctx), MP_ROM_PTR(&moy_gfx_make_draw_ctx_obj) },
    { MP_ROM_QSTR(MP_QSTR_make_draw_gate), MP_ROM_PTR(&moy_gfx_make_draw_gate_obj) },
    { MP_ROM_QSTR(MP_QSTR_copy),       MP_ROM_PTR(&moy_gfx_copy_obj) },
    { MP_ROM_QSTR(MP_QSTR_sheet_hex),  MP_ROM_PTR(&moy_gfx_sheet_hex_obj) },
    { MP_ROM_QSTR(MP_QSTR_map_hex),    MP_ROM_PTR(&moy_gfx_map_hex_obj) },
    { MP_ROM_QSTR(MP_QSTR_flags_hex),    MP_ROM_PTR(&moy_gfx_flags_hex_obj) },
    { MP_ROM_QSTR(MP_QSTR_fill_spans), MP_ROM_PTR(&moy_gfx_fill_spans_obj) },
    { MP_ROM_QSTR(MP_QSTR_tri),        MP_ROM_PTR(&moy_gfx_tri_obj) },
    { MP_ROM_QSTR(MP_QSTR_sspr),       MP_ROM_PTR(&moy_gfx_sspr_obj) },
    { MP_ROM_QSTR(MP_QSTR_image),      MP_ROM_PTR(&moy_gfx_image_obj) },
    { MP_ROM_QSTR(MP_QSTR_tline),      MP_ROM_PTR(&moy_gfx_tline_obj) },
    { MP_ROM_QSTR(MP_QSTR_shape),      MP_ROM_PTR(&moy_gfx_shape_obj) },
    { MP_ROM_QSTR(MP_QSTR_rrect),      MP_ROM_PTR(&moy_gfx_rrect_obj) },
    { MP_ROM_QSTR(MP_QSTR_shadow),     MP_ROM_PTR(&moy_gfx_shadow_obj) },
    { MP_ROM_QSTR(MP_QSTR_cover),      MP_ROM_PTR(&moy_gfx_cover_obj) },
    { MP_ROM_QSTR(MP_QSTR_face),       MP_ROM_PTR(&moy_gfx_face_obj) },
    { MP_ROM_QSTR(MP_QSTR_tint),       MP_ROM_PTR(&moy_gfx_tint_obj) },
    { MP_ROM_QSTR(MP_QSTR_shape_stats), MP_ROM_PTR(&moy_gfx_shape_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_shape_reset), MP_ROM_PTR(&moy_gfx_shape_reset_obj) },
    { MP_ROM_QSTR(MP_QSTR_wire), MP_ROM_PTR(&moy_gfx_wire_obj) },
    { MP_ROM_QSTR(MP_QSTR_path_fill),  MP_ROM_PTR(&moy_gfx_path_fill_obj) },
    { MP_ROM_QSTR(MP_QSTR_path_text),  MP_ROM_PTR(&moy_gfx_path_text_obj) },
    { MP_ROM_QSTR(MP_QSTR_path_width), MP_ROM_PTR(&moy_gfx_path_width_obj) },
    { MP_ROM_QSTR(MP_QSTR_splash),     MP_ROM_PTR(&moy_gfx_splash_obj) },
    { MP_ROM_QSTR(MP_QSTR_path_metrics), MP_ROM_PTR(&moy_gfx_path_metrics_obj) },
    { MP_ROM_QSTR(MP_QSTR_circ),       MP_ROM_PTR(&moy_gfx_circ_obj) },
    { MP_ROM_QSTR(MP_QSTR_circb),      MP_ROM_PTR(&moy_gfx_circb_obj) },
    { MP_ROM_QSTR(MP_QSTR_line),       MP_ROM_PTR(&moy_gfx_line_obj) },
    { MP_ROM_QSTR(MP_QSTR_blit_window), MP_ROM_PTR(&moy_gfx_blit_window_obj) },
    { MP_ROM_QSTR(MP_QSTR_LR_SIZE),    MP_ROM_INT(MG_LR_SIZE) },
    { MP_ROM_QSTR(MP_QSTR_layer_init), MP_ROM_PTR(&moy_gfx_layer_init_obj) },
    { MP_ROM_QSTR(MP_QSTR_layer_kick), MP_ROM_PTR(&moy_gfx_layer_kick_obj) },
    { MP_ROM_QSTR(MP_QSTR_layer_drain), MP_ROM_PTR(&moy_gfx_layer_drain_obj) },
    { MP_ROM_QSTR(MP_QSTR_layer_blit), MP_ROM_PTR(&moy_gfx_layer_blit_obj) },
    { MP_ROM_QSTR(MP_QSTR_layer_meter), MP_ROM_PTR(&moy_gfx_layer_meter_obj) },
    { MP_ROM_QSTR(MP_QSTR_scroll_rect), MP_ROM_PTR(&moy_gfx_scroll_rect_obj) },
    { MP_ROM_QSTR(MP_QSTR_shift_rect), MP_ROM_PTR(&moy_gfx_shift_rect_obj) },
    { MP_ROM_QSTR(MP_QSTR_copy_block), MP_ROM_PTR(&moy_gfx_copy_block_obj) },
    { MP_ROM_QSTR(MP_QSTR_restore_under), MP_ROM_PTR(&moy_gfx_restore_under_obj) },
    { MP_ROM_QSTR(MP_QSTR_blit_indices), MP_ROM_PTR(&moy_gfx_blit_indices_obj) },
    { MP_ROM_QSTR(MP_QSTR_blit_indices_scale), MP_ROM_PTR(&moy_gfx_blit_indices_scale_obj) },
    { MP_ROM_QSTR(MP_QSTR_ifill), MP_ROM_PTR(&moy_gfx_ifill_obj) },
    { MP_ROM_QSTR(MP_QSTR_iline), MP_ROM_PTR(&moy_gfx_iline_obj) },
    { MP_ROM_QSTR(MP_QSTR_icopy), MP_ROM_PTR(&moy_gfx_icopy_obj) },
    { MP_ROM_QSTR(MP_QSTR_iflood), MP_ROM_PTR(&moy_gfx_iflood_obj) },
    { MP_ROM_QSTR(MP_QSTR_text),       MP_ROM_PTR(&moy_gfx_text_obj) },
    { MP_ROM_QSTR(MP_QSTR_pack_strip), MP_ROM_PTR(&moy_gfx_pack_strip_obj) },
    #ifdef MOY_GFX_HAS_MEMBENCH
    { MP_ROM_QSTR(MP_QSTR_membench),   MP_ROM_PTR(&moy_gfx_membench_obj) },
    #endif
};
static MP_DEFINE_CONST_DICT(moy_gfx_globals, moy_gfx_globals_table);

const mp_obj_module_t mp_module_moy_gfx = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&moy_gfx_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_gfx, mp_module_moy_gfx);
