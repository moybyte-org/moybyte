/* moy_gfx's COMPOSITOR, once -- the pixel loops both the MicroPython usermod
 * and the host's ctypes shim run.
 *
 * WHAT LIVES HERE AND WHY IT IS NOT libmoy. The nine SPEC.md verbs (tri, circ,
 * circb, line, sspr, tline, blit_map, blit_batch, print) are libmoy's and both
 * sides CALL them -- see libmoy/UPSTREAM.md. What libmoy has no counterpart for
 * is this console's compositor: a viewport-aware fill and fill_rect, the RGB565
 * blit with its opaque memcpy lane, the integer-upscale blit the windowed WM
 * composites through, the any-ratio resize the home's cards scale by,
 * blit_window, scroll_rect and shift_rect, copy_block, blit_indices and its scaled source-rect form
 * (the sprite pickers'), the system-font (scale > 1) text rasterizer, and
 * the one-byte-a-pixel ops Paint's drawings are marked with (ifill, iline,
 * icopy, iflood), and a sheet's decode out of its .moygfx text. These loops were once written twice (a host shim and modmoy_gfx.c) and had already drifted; this file is
 * the one copy.
 *
 * WHY IT MATTERS MORE THAN A TIDY-UP. The goldens
 * (tests/test_spec_conformance.py) replay CART draws, and a cart's coordinates
 * reach these loops already camera-shifted and clip-intersected by
 * DeviceCanvas._fill, in Python. So conformance only ever exercises the
 * clipped, positive, in-bounds regime; the CLAMPING branches -- the ones that
 * stop a bad call scribbling over the framebuffer -- were covered on each side
 * separately and agreed only by hand. The failure shape that arrangement
 * produces is a host-green build whose board writes past a framebuffer edge.
 *
 * THE SPLIT BETWEEN THIS FILE AND moy_gfx_kernels.c. Everything here is
 * `static inline` because it has HOT callers that must keep inlining it:
 * mg_fill_run is called per ROW by modmoy_gfx.c's fill_spans and gate_fill,
 * mg_clip/mg_canvas/mg_canvas_solid once per verb by ~20 call sites across both
 * files. The big loops are in the .c, which carries the -O3 pragma; that file's
 * header explains why the pragma has to be where it is, and why every TU that
 * includes THIS header must have the same optimization level as the functions
 * it inlines these into (GCC refuses to inline across an optimize-attribute
 * mismatch, which would turn mg_fill_run back into a per-row call).
 *
 * TYPES ARE PLAIN C. The device used mp_int_t throughout; that is MicroPython's
 * word type, and on both boards it is exactly int32_t. Plain `int` here is
 * therefore identical on glass, and on the 64-bit unix build it makes the two
 * sides agree MORE closely -- gfx_binding.py already marshals every one of
 * these through ctypes.c_int.
 */

#ifndef MOY_GFX_KERNELS_H
#define MOY_GFX_KERNELS_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "moy.h"        /* built MOY_PIXEL_RGB565 on every tier that sees this */

/* ---- inline helpers: hot callers on both sides ------------------------ */

/* A run of `n` RGB565 pixels set to `c`, written 32 bits at a time.
 *
 * WHY (measured on P4 glass 2026-07-26): a full-screen 1.2MB fill through the
 * naive uint16 loop took 18.8ms -- while memcpy moved TWICE the bytes (a 1.2MB
 * read plus a 1.2MB write) in 26.9ms, i.e. ~40% less time per byte. A copy
 * cannot beat a fill on a memory-bound path, so the loop was the bottleneck,
 * not the bus: one 16-bit store per pixel leaves half of every 32-bit bus beat
 * unused and pays full loop overhead per pixel. Pairing the pixels into 32-bit
 * stores and unrolling by four fixes both. (RV32 has no wider scalar store, so
 * 32 bits is the ceiling here.) */
static inline void mg_fill_run(uint16_t *px, size_t n, uint16_t c)
{
    if (n == 0) return;
    /* Align to a 4-byte boundary so the 32-bit stores never straddle one. */
    if (((uintptr_t)px & 2u) != 0) {
        *px++ = c;
        n--;
    }
    uint32_t c2 = ((uint32_t)c << 16) | c;
    uint32_t *w = (uint32_t *)px;
    size_t pairs = n >> 1;
    while (pairs >= 4) {
        w[0] = c2; w[1] = c2; w[2] = c2; w[3] = c2;
        w += 4;
        pairs -= 4;
    }
    while (pairs--) *w++ = c2;
    if (n & 1) *((uint16_t *)w) = c;
}

/* Clamp the clip rect to the buffer (cols to dw, rows to capacity/dw). Callers
 * then test cx0 <= x < cx1 && cy0 <= y < cy1. */
static inline void mg_clip(int dw, size_t cap, int *cx0, int *cy0,
                           int *cx1, int *cy1)
{
    int max_rows = (int)(cap / (size_t)dw);
    if (*cx0 < 0) *cx0 = 0;
    if (*cy0 < 0) *cy0 = 0;
    if (*cx1 > dw) *cx1 = dw;
    if (*cy1 > max_rows) *cy1 = max_rows;
}

/* libmoy addresses a sheet with SPEC.md 3.2's FIXED geometry (128 x 256, 16
 * tiles per row) rather than a width passed per call, so handing it anything
 * else would read at the wrong stride or past the end. A cart sheet is exactly
 * that shape -- Project._build_sheet makes a 16x32 SpriteSheet and from_hex
 * pads a short (pre-512) blob into the top half -- so this is a guard against a
 * wrong caller, not a case that happens. Silent rather than raising, like the
 * other malformed-input guards: a draw verb that throws mid-frame takes the
 * cart down. */
static inline int mg_is_moy_sheet(int w, int h, size_t len)
{
    return w == MOY_SHEET_W && h == MOY_SHEET_H &&
           len >= (size_t)(MOY_SHEET_W * MOY_SHEET_H);
}

/* A .moygfx text into the w x h palette-index sheet `pix` (`cap` bytes),
 * by moy_codec.h's moy_sheet_hex: the rows read. */
int mg_sheet_hex(uint8_t *pix, size_t cap, int w, int h, const char *s, size_t n, int clear);
/* A map.moymap text's `w h` head and its rows into a w x h map's cells, by
 * moy_codec.h's moy_map_head (the offset the rows start at; *w, *h set only
 * by a head) and moy_map_hex (the rows read). */
size_t mg_map_head(const char *s, size_t n, int *w, int *h);
int mg_map_hex(uint8_t *cells, size_t cap, int w, int h, const char *s, size_t n);
/* A flags.moyflags text into the tile flag table `out` (`cap` bytes), by
 * moy_codec.h's moy_flags_hex: the pairs read, or -1 (all zero) for a text
 * that is something else. */
int mg_flags_hex(uint8_t *out, size_t cap, const char *s, size_t n);

/* -- the libmoy bridge -------------------------------------------------------
 *
 * libmoy holds camera, clip and the index->pixel table in a moy_canvas; both
 * moy_gfx surfaces pass them as scalars on every call. Rather than invert
 * either side, a canvas is BORROWED for the duration of one call: it points at
 * the caller's buffer and is filled in from the same arguments the hand-written
 * kernels use.
 *
 * The cost is the store[] copy -- 128 bytes for the 64-entry table. That is the
 * whole bridge, and it is why this is affordable per call: no allocation, no
 * palette rebuild (the LUT arrives already folded through `pal`, which is
 * exactly what libmoy's store[] is), nothing that scales with the pixels drawn.
 *
 * `h` is DERIVED from the buffer capacity rather than trusted, the same way
 * mg_clip does it: a canvas whose h exceeds its buffer would let libmoy's own
 * clamping write past the end. */
static inline void mg_canvas(moy_canvas *c, uint16_t *dst, int dw, size_t cap,
                             const uint16_t *lut, const uint8_t *palt,
                             int cam_x, int cam_y,
                             int cx0, int cy0, int cx1, int cy1)
{
    c->pix = dst;
    c->w = dw;
    c->h = (int)(cap / (size_t)dw);
    c->cam_x = cam_x;
    c->cam_y = cam_y;
    c->clip_x0 = cx0;
    c->clip_y0 = cy0;
    c->clip_x1 = cx1;
    // The fill pattern every libmoy shape kernel reads: a canvas built here by
    // hand rather than through moy_canvas_init must say "solid" itself, or the
    // kernel reads a stack pattern and draws holes. (It did: the semantic pin
    // caught a circle with 383 of them.)
    c->fillp = 0;
    c->fillp_col = -1;
    c->clip_y1 = cy1;
    /* BOTH palettes are already folded into `lut` by the Python side (its
     * _wire carries the screen palette, _wire_pal the draw one), so store[] IS
     * that table and pal[]/spal[] stay identity -- libmoy reads store[] on
     * every pixel and the two maps only when rebuilding, which never happens
     * on a borrowed canvas. */
    for (int i = 0; i < MOY_PALETTE; i++) {
        c->pal[i] = (uint8_t)i;
        c->spal[i] = (uint8_t)i;
        c->store[i] = lut[i];
        c->wire[i] = lut[i];
    }
    if (palt != NULL) {
        memcpy(c->palt, palt, MOY_PALETTE);
    } else {
        memset(c->palt, 0, MOY_PALETTE);
    }
}

/* A canvas for the verbs that take ONE already-resolved colour. moybyte's
 * kernels are handed a 565 word; libmoy's take an index and look it up. Filling
 * the table with that one word and passing index 0 bridges the two exactly --
 * libmoy reads store[col & 63] and cannot tell that the other 63 slots agree. */
static inline void mg_canvas_solid(moy_canvas *c, uint16_t *dst, int dw,
                                   size_t cap, uint16_t col,
                                   int cam_x, int cam_y,
                                   int cx0, int cy0, int cx1, int cy1)
{
    uint16_t lut[MOY_PALETTE];
    for (int i = 0; i < MOY_PALETTE; i++) lut[i] = col;
    mg_canvas(c, dst, dw, cap, lut, NULL, cam_x, cam_y, cx0, cy0, cx1, cy1);
}

/* ---- the PRE-KERNEL GUARDS, once ---------------------------------------
 *
 * These ran twice -- modmoy_gfx.c and a host shim -- and drifted, in exactly
 * the way that arrangement drifts. `dh` IS DELIBERATELY NOT TESTED: the board
 * marks the argument `(void)dh` and takes its row count from the buffer
 * capacity, which is the only number that can be trusted, while the host used
 * to refuse `dh <= 0` on line/circ/circb/tri/sspr/tline -- so a zero-height
 * canvas drew NOTHING on the host and fourteen pixels on glass, and no test
 * could see it (the goldens only ever replay a real canvas). Pinned by the
 * `dh = 0` ops in tests/test_gfx_binding.py's clamp script.
 */

/* A canvas for one shape verb under a FILL PATTERN (SPEC.md 6). Same bridge as
 * mg_canvas_solid, plus the two fields libmoy's shape kernels read per pixel.
 *
 * The hole COLOUR arrives already resolved, like `col`, so it needs somewhere
 * in store[] to live: index 0 is the draw colour every caller passes and index
 * 1 is the hole, which the 63 identical entries around them make unambiguous.
 * `hole` < 0 means a hole pixel is left untouched, which is fillp_col's own
 * convention. */
static inline void mg_canvas_shape(moy_canvas *c, uint16_t *dst, int dw,
                                   size_t cap, uint16_t col, int pat, int hole,
                                   int cam_x, int cam_y,
                                   int cx0, int cy0, int cx1, int cy1)
{
    uint16_t lut[MOY_PALETTE];
    for (int i = 0; i < MOY_PALETTE; i++) lut[i] = col;
    if (hole >= 0) lut[1] = (uint16_t)(hole & 0xFFFF);
    mg_canvas(c, dst, dw, cap, lut, NULL, cam_x, cam_y, cx0, cy0, cx1, cy1);
    c->fillp = (uint16_t)(pat & 0xFFFF);
    c->fillp_col = hole >= 0 ? 1 : -1;
}

/* The solid-colour verbs' whole prologue (line/circ/circb/tri): refuse a
 * degenerate width, clamp the clip to the buffer, borrow a one-colour canvas.
 * 0 = nothing to draw. A function and not a macro so neither surface has to
 * name its locals to match the other's. */
static inline int mg_solid_prologue(moy_canvas *c, uint16_t *dst, int dw,
                                    size_t cap, int col, int cam_x, int cam_y,
                                    int *cx0, int *cy0, int *cx1, int *cy1)
{
    if (dw <= 0) return 0;
    mg_clip(dw, cap, cx0, cy0, cx1, cy1);
    mg_canvas_solid(c, dst, dw, cap, (uint16_t)col, cam_x, cam_y,
                    *cx0, *cy0, *cx1, *cy1);
    return 1;
}

/* The map verbs' cells guard (tline/blit_map). SPEC.md 3.3's bound is checked
 * BEFORE the area, so mw * mh cannot overflow on the way to being compared. */
static inline int mg_map_ok(int mw, int mh, size_t cells_len)
{
    return mw > 0 && mh > 0 && mw <= MOY_MAP_MAX && mh <= MOY_MAP_MAX
           && (size_t)(mw * mh) <= cells_len;
}

/* ---- the libmoy bridge (moy_gfx_kernels.c) ---------------------------- */
/* The verbs that are not pure compositing: they draw shapes, sprites and
 * maps, and those are libmoy's. Each refuses what the guards above refuse,
 * borrows a moy_canvas for the one call and calls the spec's raster. The
 * usermod's wrappers (modmoy_gfx.c) and the host's ctypes binding
 * (runtime/host/gfx_binding.py) both call these, so the guards and the borrow are
 * one body; the arguments are the native verbs' own, in their order, with
 * the buffers' lengths beside them. `col` is a resolved pixel word; `lut` the
 * 64-entry table with pal already folded in (libmoy's store[], so pal[] stays
 * identity), `palt` the 64-byte transparency mask or NULL. */
void mg_line(uint16_t *dst, size_t cap, int dw, int x0, int y0, int x1, int y1,
             int col, int cam_x, int cam_y, int cx0, int cy0, int cx1, int cy1);
void mg_circ(uint16_t *dst, size_t cap, int dw, int ccx, int ccy, int r, int col,
             int cam_x, int cam_y, int cx0, int cy0, int cx1, int cy1);
void mg_circb(uint16_t *dst, size_t cap, int dw, int ccx, int ccy, int r, int col,
              int cam_x, int cam_y, int cx0, int cy0, int cx1, int cy1);
void mg_tri(uint16_t *dst, size_t cap, int dw, int x1, int y1, int x2, int y2,
            int x3, int y3, int col, int cam_x, int cam_y,
            int cx0, int cy0, int cx1, int cy1);
void mg_sspr(uint16_t *dst, size_t cap, int dw,
             const uint8_t *sheet, size_t sheet_len, int sheetw, int sheeth,
             int sx, int sy, int sw, int sh, int dx, int dy, int ddw, int ddh,
             int ck, int flip, const uint16_t *lut, const uint8_t *palt,
             int cam_x, int cam_y, int cx0, int cy0, int cx1, int cy1);
void mg_image(uint16_t *dst, size_t cap, int dw,
              const uint8_t *pix, size_t pix_len, int pw, int ph,
              int sx, int sy, int sw, int sh, int dx, int dy, int ddw, int ddh,
              int ck, int ck2, int flip, const uint16_t *lut, const uint8_t *palt,
              int cam_x, int cam_y, int cx0, int cy0, int cx1, int cy1);
/* u/v/du/dv are 16.16 fixed point. */
void mg_tline(uint16_t *dst, size_t cap, int dw,
              const uint8_t *cells, size_t cells_len, int mw, int mh,
              const uint8_t *sheet, size_t sheet_len, int sheetw, int sheeth,
              int x0, int y0, int x1, int y1, int32_t u, int32_t v,
              int32_t du, int32_t dv, int ck,
              const uint16_t *lut, const uint8_t *palt,
              int cam_x, int cam_y, int cx0, int cy0, int cx1, int cy1);
/* The camera is the caller's: the region's screen position arrives resolved
 * in (dsx, dsy). */
void mg_blit_map(uint16_t *dst, size_t cap, int dw, int dsx, int dsy,
                 const uint8_t *cells, size_t cells_len, int mw, int mh,
                 int mx, int my, int rw, int rh,
                 const uint8_t *sheet, size_t sheet_len, int sheetw, int sheeth,
                 const uint16_t *lut, const uint8_t *palt, int ck, int scale,
                 int cx0, int cy0, int cx1, int cy1);
/* Whether mg_blit_map with no transparent colour paints every pixel of the
 * dw x dh surface: the region over all of it, unclipped, every cell in view
 * inside the map and holding a tile. */
bool mg_map_covers(const uint8_t *cells, size_t cells_len, int mw, int mh,
                   int mx, int my, int rw, int rh, int scale, int dsx, int dsy,
                   int cx0, int cy0, int cx1, int cy1, int dw, int dh);

/* blit_batch's walk: n (tile, x, y, flip) int16 quads, one canvas for all. */
void mg_blit_quads(uint16_t *dst, size_t cap, int dw, int dh,
                   const int16_t *quads, int n,
                   const uint8_t *sheet, size_t sheet_len, int sheetw, int sheeth,
                   const uint16_t *lut, const uint8_t *palt, int key, int scale,
                   int cam_x, int cam_y, int cx0, int cy0, int cx1, int cy1);

/* ---- the compositor loops (moy_gfx_kernels.c) ------------------------- */

/* fill(px, cap, npix, color) -- the first `npix` pixels, clamped to capacity. */
void mg_fill(uint16_t *px, size_t cap, int npix, int color);

/* fill_rect in an RGB565 buffer of `stride` px/row, every edge clamped. */
void mg_fill_rect(uint16_t *px, size_t cap, int stride,
                  int x, int y, int w, int h, int color);

/* SPEC.md 6's nine shape verbs behind ONE entry point, chosen by `kind`.
 *
 * WHY ONE AND NOT NINE. Only two things need it: the fill pattern, which every
 * shape verb honours and no other verb does, and `oval`/`ovalb`, which had no
 * binding at all. A patterned twin of each verb would have been nine more
 * marshalling bodies per surface for a state carts set rarely -- so the solid
 * calls stay exactly the calls they were (mg_fill_rect, moy_gfx.line, .circ,
 * .tri...), and everything else arrives here. The cost of the generality is
 * one switch on an int, against a verb that is about to walk a shape.
 *
 * a0..a5 are the verb's own arguments, unused ones ignored: line takes
 * (x0,y0,x1,y1), rect/rectb/oval/ovalb (x,y,w,h), circ/circb (cx,cy,r), and
 * tri/trib all six. `col` and `hole` are resolved pixel words, not indices;
 * `pat` of 0 is solid, and `hole` < 0 leaves hole pixels untouched. */
enum {
    MG_SHAPE_LINE = 0, MG_SHAPE_RECT, MG_SHAPE_RECTB,
    MG_SHAPE_CIRC, MG_SHAPE_CIRCB, MG_SHAPE_TRI, MG_SHAPE_TRIB,
    MG_SHAPE_OVAL, MG_SHAPE_OVALB
};
void mg_shape(uint16_t *dst, size_t cap, int dw, int kind,
              int a0, int a1, int a2, int a3, int a4, int a5,
              int col, int pat, int hole,
              int cam_x, int cam_y, int cx0, int cy0, int cx1, int cy1);

/* fill_spans' walk: n packed (x, y, w, h, ci) int16 quads, offset, clipped,
 * filled with `cov` (an RGB565 word, >= 0) or pal[ci & 63]. */
void mg_fill_spans(uint16_t *dst, size_t cap, int dw, const int16_t *q, int n,
                   int ox, int oy, int cov, const uint16_t *pal,
                   int cam_x, int cam_y, int cx0, int cy0, int cx1, int cy1);

/* The pixels inside (rx, ry, rw, rh) of `src` moved by (dx, dy) into the
 * same rect of `dst`, both `stride` px a row and `cap` px: the scroll-as-blit
 * primitive (#113), across buffers (a canvas's `shift_last`) or IN PLACE when
 * dst is src. The rect is clipped to the buffer; pixels that would leave it
 * are dropped, and the band the move exposes keeps what `dst` held there. */
void mg_shift_rect(uint16_t *dst, const uint16_t *src, size_t cap, int stride,
                   int rx, int ry, int rw, int rh, int dx, int dy);
/* mg_shift_rect in place. */
void mg_scroll_rect(uint16_t *px, size_t cap, int stride,
                    int rx, int ry, int rw, int rh, int dx, int dy);
/* mg_shift_rect's block, for an engine that copies it: b = {x, y, sx, sy, w,
 * h}, the destination block and its source's top-left, in a buffer of
 * stride x rows. 0: nothing moves. */
int mg_shift_clip(int stride, int rows, int rx, int ry, int rw, int rh,
                  int dx, int dy, int *b);
/* A w x h block at (sx, sy) of `src` (sstride px a row) to (dx, dy) of `dst`
 * (dstride px a row), clipped to both buffers: what a canvas's
 * `copy_last_into` copies into a layer. */
void mg_copy_block(uint16_t *dst, size_t dcap, int dstride,
                   const uint16_t *src, size_t scap, int sstride,
                   int dx, int dy, int sx, int sy, int w, int h);
/* The w x h block at (x, y) of `px` (stride px a row) put back from `saved`
 * wherever it still holds `drawn` (both w x h, packed): what was under a
 * pointer drawn there, its pixels that something painted since kept. The
 * block must lie inside the buffer; one that does not is left alone. */
void mg_restore_under(uint16_t *px, size_t cap, int stride, int x, int y, int w, int h,
                      const uint16_t *saved, const uint16_t *drawn, size_t n);
/* mg_copy_block's clip: b = {dx, dy, sx, sy, w, h} in, the block inside a
 * dw x dh destination and an sw x sh source out. 0: empty. */
int mg_block_clip(int dw, int dh, int sw, int sh, int *b);

/* key < 0 opaque (memcpy lane), else source pixels equal to `key` are skipped.
 * The clip rect [cx0,cy0)..[cx1,cy1) is intersected with the destination. */
void mg_blit565(uint16_t *dst, size_t dcap, int dw, int dh, int dx, int dy,
                const uint16_t *src, size_t scap, int sw, int sh, int key,
                int cx0, int cy0, int cx1, int cy1);

/* Integer-upscale an RGB565 source into dst at (dx, dy), which may be NEGATIVE
 * (the cover-crop wallpaper backdrop overhangs the desktop on every side).
 * Opaque, no colorkey. The windowed composite primitive (#58/#73). */
void mg_blit565_scale(uint16_t *dst, size_t dcap, int dw, int dh,
                      int dx, int dy,
                      const uint16_t *src, size_t scap, int sw, int sh,
                      int scale);

/* Scale an RGB565 sw x sh source to a tw x th rect at (dx, dy), nearest-
 * neighbour at any ratio, up or down, in one call: a home card's cover at its
 * distance-from-centre scale (docs/theme_and_shell_2026-11.md §8.10). Opaque.
 * The target column i samples source column (i * sx + sx / 2) >> 16 with
 * sx = (sw << 16) / tw, rows alike -- tests/test_gfx_binding.py holds the
 * Python statement of it. The clip rect is intersected with the buffer; a
 * source shorter than `scap` holds leaves the rows that would sample past it
 * as they were; a side over MG_RESIZE_MAX draws nothing. */
#define MG_RESIZE_MAX 32767
void mg_blit565_resize(uint16_t *dst, size_t dcap, int dw, int dh,
                       int dx, int dy, int tw, int th,
                       const uint16_t *src, size_t scap, int sw, int sh,
                       int cx0, int cy0, int cx1, int cy1);

/* Copy a dw x dh window from an RGB565 source into dst (dw px/row): the
 * scroll engine's core op (#43), clamped to BOTH buffers. A source narrower
 * or shorter than the window past (sx, sy) copies what it has into the
 * window's top-left and leaves the rest of dst as it was. */
void mg_blit_window(uint16_t *dst, size_t dcap, int dw, int dh,
                    const uint16_t *src, size_t scap, int src_w, int sx, int sy);

/* Place an iw x ih palette-INDEX bitmap (1 byte/pixel) at (dx, dy), resolving
 * through `pal`. Opaque; an index past the palette is skipped (#63 Fold 3). */
void mg_blit_indices(uint16_t *dst, size_t dcap, int dw, int dh, int dx, int dy,
                     const uint8_t *idx, size_t icap, int iw, int ih,
                     const uint16_t *pal, size_t pcap);

/* The sw x sh rect at (sx, sy) of an iw x ih palette-INDEX bitmap, each pixel
 * a `scale` x `scale` block at (dx, dy), inside the clip [cx0, cx1) x
 * [cy0, cy1): exactly sspr's pixels for a destination of sw*scale x sh*scale
 * (nearest-neighbour, texel i / scale), resolved per source pixel rather than
 * per destination pixel. A pixel whose index equals `colorkey`, is flagged in
 * `palt` (64 bytes, or NULL) or lies past the palette is left as it was; the
 * part of the rect outside the bitmap draws nothing. */
void mg_blit_indices_scale(uint16_t *dst, size_t dcap, int dw, int dh,
                           const uint8_t *idx, size_t icap, int iw, int ih,
                           int sx, int sy, int sw, int sh, int dx, int dy, int scale,
                           const uint16_t *pal, size_t pcap, const uint8_t *palt,
                           int colorkey, int cx0, int cy0, int cx1, int cy1);

/* ---- one byte a pixel: a drawing's palette indices (runtime/apps/artwork.py) --
 * A bw x bh buffer of `cap` bytes; every op clips to it (a cap short of
 * bw * bh shortens bh). Paint's marks are these calls, and the canvas bakes
 * what they changed (`blit_indices`). */

/* Fill the w x h rect at (x, y) with `v`. */
void mg_ifill(uint8_t *buf, size_t cap, int bw, int bh, int x, int y, int w, int h,
              uint8_t v);

/* A dot `d` pixels across at every point of the line from (x0, y0) to
 * (x1, y1), stepped as Bresenham steps it: a square, or a disc where `round`
 * and d > 2 (each row's half-width the floor of (d - 1 + isqrt(d^2 - R^2)) / 2,
 * R the row's centre offset doubled). A dot's top left is (x - d/2, y - d/2).
 * `d` is clamped to 1..MG_IDOT_MAX. */
#define MG_IDOT_MAX 512
void mg_iline(uint8_t *buf, size_t cap, int bw, int bh, int x0, int y0, int x1, int y1,
              int d, int round, uint8_t v);

/* Copy the w x h rect at (sx, sy) of `src` (sw x sh, `scap` bytes) to (dx, dy)
 * of `dst` (dw x dh), clipped to both. A pixel of value `from` (0..255) lands
 * as `to`; a negative `from` copies every value as it is. On one buffer at one
 * place it is a replace. */
void mg_icopy(uint8_t *dst, size_t dcap, int dw, int dh, int dx, int dy,
              const uint8_t *src, size_t scap, int sw, int sh, int sx, int sy,
              int w, int h, int from, int to);

/* Fill the 4-connected region of (x, y)'s value with `v`, a value no pixel
 * holds (the caller's marker), marking in `marks` (`mcap` bytes, one a `t` x
 * `t` tile, `tx` tiles a row) each tile a filled run crosses. `stack` is the
 * fill's scratch, `n` (x, y) pairs; a fill that outgrows it finishes by
 * sweeping the buffer until no pixel joins. out[] = the filled region's
 * bounds (x0, y0, x1, y1), exclusive; the pixels filled, 0 when (x, y) is off
 * the buffer or already `v`. */
int mg_iflood(uint8_t *buf, size_t cap, int bw, int bh, int x, int y, uint8_t v,
              uint8_t *marks, size_t mcap, int t, int tx, int16_t *stack, int n,
              int out[4]);

/* The petme128 rasterizer behind the scale > 1 lane of `text` and behind the
 * print draw gate. The clip rect is intersected with the buffer here, so every
 * caller is bounds-safe. */
void mg_text_raw(uint16_t *dst, size_t dcap, int dw,
                 const uint8_t *s, size_t slen, int x, int y, uint16_t col,
                 const uint8_t *font, int nglyphs, int first, int scale,
                 int cam_x, int cam_y, int cx0, int cy0, int cx1, int cy1);

/* A loaded bitmap font as mg_text_font reads it: `count` glyphs from byte
 * `first`, each `w` columns of `bpc` bytes, bit 0 of a column's first byte its
 * top row; `adv` each glyph's advance in pixels. A byte outside the range
 * draws glyph 0. moy_text.c holds the rows and checks a loaded one. */
typedef struct {
    const uint8_t *glyphs;
    const uint8_t *adv;
    uint8_t w, h, bpc, first, count;
} mg_font_t;

/* mg_text_raw for a loaded font: every set pixel a scale x scale block, each
 * glyph advancing its own width. Bounds-safe as mg_text_raw is. */
void mg_text_font(uint16_t *dst, size_t dcap, int dw,
                  const uint8_t *s, size_t slen, int x, int y, uint16_t col,
                  const mg_font_t *f, int scale,
                  int cam_x, int cam_y, int cx0, int cy0, int cx1, int cy1);

/* The glyph lane's ink (docs/history/look_2026-10.md step 4): `col` at a weight for
 * each coverage value of a `bpp`-bit glyph, 0 (none) to 256 (all of it), and
 * `col` over a known solid background at each of those weights, the ramp.
 * mg_ink builds both: `alpha` (0..256, 256 opaque) scales every weight, and
 * a `bg` below 0 builds no ramp. `col`, `bg`, the ramp and the target are in
 * the buffer's wire order, byte-swapped RGB565 when `swap` is set (the S3
 * panels, the host and the browser; the P4's DPI scans canonical words);
 * every blend runs on the canonical channels. */
typedef struct {
    uint16_t col, colc;         // the ink in wire order, and canonical
    uint8_t swap;
    uint16_t wt[16];
    uint16_t ramp[16];
} mg_ink_t;

void mg_ink(mg_ink_t *k, uint16_t col, int bpp, int alpha, int32_t bg, int swap);

static inline uint16_t mg_bswap16(uint16_t v)
{
    return (uint16_t)((v << 8) | (v >> 8));
}

/* f over b at weight wt (0..256), each RGB565 channel apart:
 * (f * wt + b * (256 - wt) + 128) >> 8, computed as b + (((f - b) * wt +
 * 128) >> 8), one multiply a channel (the shift is arithmetic on every
 * compiler the tiers use). */
static inline uint16_t mg_blend565(uint16_t f, uint16_t b, int wt)
{
    int br = (b >> 11) & 31, bg = (b >> 5) & 63, bb = b & 31;
    int r = br + (((((f >> 11) & 31) - br) * wt + 128) >> 8);
    int g = bg + (((((f >> 5) & 63) - bg) * wt + 128) >> 8);
    int bl = bb + ((((f & 31) - bb) * wt + 128) >> 8);
    return (uint16_t)((r << 11) | (g << 5) | bl);
}

/* One glyph of a version 2 font (moy_text.c walks the string): a w x h box
 * of `bpp`-bit coverage, row-major, the first pixel in the high bits of its
 * byte, its top left at (x, y) in buffer space, every pixel a scale x scale
 * block. A pixel of weight 0 keeps what is under it. With `known` every
 * other pixel stores its ramp entry and the target is never read (the
 * caller holds that every pixel the glyph reaches is the ramp's
 * background); without it a pixel of weight 256 stores `col` and the rest
 * read the target and store `col` blended over it. Bounds-safe as
 * mg_text_raw is. */
void mg_glyph_cov(uint16_t *dst, size_t dcap, int dw, const uint8_t *cov, int w, int h,
                  int bpp, int x, int y, const mg_ink_t *k, int known, int scale,
                  int cx0, int cy0, int cx1, int cy1);

/* mg_glyph_cov at a scale of 2 up with the coverage between the box's pixels
 * drawn in and its slope steepened (1.6 about a third): an edge as sharp as a
 * mask of that size has, for no larger mask. The same box, bounds and ink. */
void mg_glyph_smooth(uint16_t *dst, size_t dcap, int dw, const uint8_t *cov, int w, int h,
                     int bpp, int x, int y, const mg_ink_t *k, int known, int scale,
                     int cx0, int cy0, int cx1, int cy1);

/* text (#62): a whole string in ONE call, camera and clip honoured per pixel.
 * Scale 1 is a CART's text, which SPEC.md 6 fixes at 8px, so it goes through
 * libmoy's moy_print and libmoy's own compiled-in font -- the `font` blob is
 * IGNORED on that lane. Scale > 1 is never a cart: it is this console's CHROME
 * at the #39 system font size, which is host business (SPEC.md 0) and stays in
 * mg_text_raw. */
void mg_text(uint16_t *dst, size_t dcap, int dw,
             const uint8_t *s, size_t slen, int x, int y, int col,
             const uint8_t *font, int nglyphs, int first, int scale,
             int cam_x, int cam_y, int cx0, int cy0, int cx1, int cy1);

/* THE LAYER RESTORE (#54 Stage 2): draw_layer's per-frame window copy, with
 * the predicted copy that rides a DMA engine while the cart's update runs.
 * One body for every caller: a canvas's blit_window_from and sync_back
 * (device_canvas.py, through the usermod or the host's ctypes) and a Lua
 * run's native draw_layer (native/moycore), so the two cannot disagree about
 * when a predicted copy is a hit.
 *
 * The state is PER DESTINATION CANVAS and the caller's to place
 * (MG_LR_SIZE bytes, zeroed; a canvas keeps it in a bytearray): the
 * prediction of next frame's restore, the copy in flight, whether the engine
 * may be used at all, and the meters. The engine is the caller's too: a board
 * hands its GDMA pair, the host one that refuses, which puts it on the
 * synchronous path a board takes when its driver declines.
 *
 * A prediction is armed only when the copy is ONE contiguous run covering the
 * whole destination (cam_x 0, the layer exactly as wide, the window inside
 * it), and kicked by mg_lr_kick at the frame's start into the new back
 * buffer. The next mg_lr_blit waits it out and takes it as the restore when
 * nothing moved -- same layer, same cam_y, not edited since -- and otherwise
 * copies synchronously over whatever the predicted copy painted. A layer the
 * prediction names must outlive it: mg_lr_forget before it is freed. */
typedef struct {
    bool (*start)(uint16_t *dst, const uint16_t *src, size_t npix);  /* started? */
    bool (*wait)(void);          /* false: the bounded wait tripped */
    uint32_t (*now_us)(void);    /* the meter's clock, or NULL */
} mg_copy_engine_t;

typedef struct {
    const uint16_t *src;         /* the prediction: the layer, NULL when none */
    int sw;
    int cam_y;
    int npix;
    const uint16_t *fl_src;      /* the copy in flight, NULL when none */
    int fl_cam_y;
    uint8_t async_ok;            /* the engine may be used; latches off on a refusal */
    uint32_t trips;              /* waits that tripped (#66 diagnostics) */
    uint32_t us;                 /* time inside mg_lr_blit since the meter was zeroed */
} mg_lrestore_t;

#define MG_LR_SIZE sizeof(mg_lrestore_t)

/* Two engines every tier has: NONE refuses every copy (an image with no DMA,
 * the host), so the restore latches synchronous at its first kick; NOW copies
 * at once on the calling thread, which the host's tests drive the predicted
 * path with. */
extern const mg_copy_engine_t mg_copy_none;
extern const mg_copy_engine_t mg_copy_now;

/* A zeroed state, with the engine allowed or not. */
void mg_lr_init(mg_lrestore_t *s, bool async_ok);
/* The frame's start, `dst` the back buffer it will draw into: a copy still in
 * flight is waited out, and the prediction, if any, is started. True when a
 * copy is now in flight (its layer must live until it is taken or drained). */
bool mg_lr_kick(mg_lrestore_t *s, const mg_copy_engine_t *e, uint16_t *dst, size_t dcap);
/* A copy in flight is waited out (a frame that does not draw the layer). */
void mg_lr_drain(mg_lrestore_t *s, const mg_copy_engine_t *e);
/* ...and the prediction dropped: its layer is about to go. */
void mg_lr_forget(mg_lrestore_t *s, const mg_copy_engine_t *e);
/* draw_layer: the dw x dh window of the sw x sh layer at (cam_x, cam_y), each
 * axis clamped into [0, max(0, layer - screen)] (SPEC.md 6), into dst.
 * `edited`: the layer's pixels moved since it was last drawn. */
void mg_lr_blit(mg_lrestore_t *s, const mg_copy_engine_t *e,
                uint16_t *dst, size_t dcap, int dw, int dh,
                const uint16_t *src, size_t scap, int sw, int sh,
                int cam_x, int cam_y, bool edited);
/* The state's size in bytes, for a caller that places it. */
size_t mg_lr_size(void);
/* The meters: out = (us, trips, async_ok); `zero` zeroes the time. */
void mg_lr_meter(mg_lrestore_t *s, uint32_t out[3], bool zero);

#endif /* MOY_GFX_KERNELS_H */
