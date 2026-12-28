// moy_fold: the game fold. See moy_fold.h for the latch, the fences, the
// snapshot and what is shared with the boards and what is not -- this file is
// only the mechanism those paragraphs describe.

#include <string.h>

#include "py/mpthread.h"

#include "esp_async_memcpy.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

#include "moy_flush.h"
#include "moy_fold.h"

moy_fold_t moy_fold;

// The touch pad's held stick (native/moy_input's moy_tpad.h).
bool moy_tpad_ring(moy_ring_t *o);
#pragma weak moy_tpad_ring

// ---------------------------------------------------------------------------
// The snapshot engine
// ---------------------------------------------------------------------------

static async_memcpy_handle_t s_snap;     // installed on a run's first snapshot
static bool s_snap_dead;                 // never installed, or a copy that never landed
static SemaphoreHandle_t s_snap_sem;     // the landing's wake (NULL: the waits poll)
static volatile uint32_t s_snap_parked;  // waiters parked on it

static bool moy_fold_snap_done(async_memcpy_handle_t h, async_memcpy_event_t *e,
                               void *arg) {
    (void)h; (void)e; (void)arg;
    moy_fold.copying = false;
    __atomic_thread_fence(__ATOMIC_SEQ_CST);
    BaseType_t hp = pdFALSE;
    if (s_snap_sem != NULL && s_snap_parked != 0) {
        xSemaphoreGiveFromISR(s_snap_sem, &hp);
    }
    return hp == pdTRUE;
}

// The FEEDER parks on the landing's wake. A waiter counts itself parked
// BEFORE it checks the latch and the ISR clears the latch before it reads the
// count, so one of the two always sees the other; a binary give that two
// waiters share is passed on, and a tick bounds a wake lost anyway. The VM
// side POLLS the latch instead: a copy in flight while the VM task was parked
// here, with the feeder parked on the same copy and both cores idle, landed
// on the next FreeRTOS tick rather than after its residue, so on the Guition
// S3 a frame of 17.5 ms or more of work took exactly 20 ms; with the VM core
// polling it lands on time (#249). Both are bounded by the flush deadline.
// The feeder has no GIL to release; the VM's fence wraps this in an
// exit/enter pair.
static void moy_fold_snap_wait(bool park) {
    if (!moy_fold.copying) {
        return;
    }
    int64_t deadline = esp_timer_get_time() + MOY_FLUSH_TIMEOUT_US;
    while (moy_fold.copying && esp_timer_get_time() < deadline) {
        if (!park || s_snap_sem == NULL) {
            esp_rom_delay_us(20);
            continue;
        }
        __atomic_fetch_add(&s_snap_parked, 1u, __ATOMIC_SEQ_CST);
        if (moy_fold.copying) {
            xSemaphoreTake(s_snap_sem, 1);
        }
        __atomic_fetch_sub(&s_snap_parked, 1u, __ATOMIC_SEQ_CST);
    }
    if (s_snap_sem != NULL && s_snap_parked != 0) {
        xSemaphoreGive(s_snap_sem);      // the wake this wait took may be another's
    }
    if (moy_fold.copying) {
        // The bug fence, once: a copy that never signals would otherwise hold
        // every later frame for a whole deadline. The scratch may be torn for
        // this one frame; from here on every snapshot is a memcpy.
        moy_fold.copying = false;
        moy_fold.snap_timeouts++;
        s_snap_dead = true;
    }
}

// Start the DMA, or say why not. False means the caller memcpys instead --
// and never that anything went wrong the caller must report.
static bool moy_fold_snap_start(uint8_t *dst, const uint8_t *src, size_t len) {
    if (s_snap_dead) {
        return false;
    }
    if ((((uintptr_t)dst | (uintptr_t)src | (uintptr_t)len)
            & (MOY_FOLD_SNAP_ALIGN - 1)) != 0) {
        return false;                    // the engine would refuse, loudly
    }
    if (s_snap == NULL) {
        async_memcpy_config_t cfg = ASYNC_MEMCPY_DEFAULT_CONFIG();
        cfg.backlog = 2;                 // the fence keeps it to one in flight
        cfg.dma_burst_size = 64;         // the widest AHB burst: PSRAM throughput
        if (esp_async_memcpy_install(&cfg, &s_snap) != ESP_OK) {
            s_snap = NULL;
            s_snap_dead = true;
            return false;
        }
        s_snap_sem = xSemaphoreCreateBinary();
    }
    moy_fold.copying = true;             // BEFORE the submit: the ISR clears it
    esp_err_t err = esp_async_memcpy(s_snap, dst, (void *)src, len,
                                     moy_fold_snap_done, NULL);
    if (err != ESP_OK) {
        moy_fold.copying = false;
        if (err == ESP_ERR_INVALID_ARG) {
            s_snap_dead = true;          // a rule the pre-check missed: stop asking
        }
        return false;                    // a full queue is transient: memcpy this frame
    }
    return true;
}

// ---------------------------------------------------------------------------
// The latch (VM side, except moy_fold_end)
// ---------------------------------------------------------------------------

// Everything the synthesis assumes, checked ONCE: it runs on the feeder with
// no MP context, so a geometry it cannot express has to be refused here or it
// becomes an out-of-bounds read on core 0.
static bool moy_fold_geometry_ok(int vw, int vh, int ox, int oy, int scale,
                                 int fb_w, int fb_h) {
    return !(vw <= 0 || vh <= 0 || ox < 0 || oy < 0
             || scale < 1 || scale > MOY_FOLD_MAX_SCALE
             || vw > fb_w || vh > fb_h
             || ox + vw * scale > fb_w || oy + vh * scale > fb_h);
}

static void moy_fold_latch(const uint8_t *src, int vw, int vh, int sx,
                           int sstride, int ox, int oy, int scale, int fmt,
                           const uint16_t *lut) {
    moy_fold.src = src;
    moy_fold.own = NULL;
    moy_fold.vw = vw;
    moy_fold.vh = vh;
    moy_fold.sx = sx;
    moy_fold.sstride = sstride;
    moy_fold.ox = ox;
    moy_fold.oy = oy;
    moy_fold.scale = scale;
    moy_fold.fmt = fmt;
    moy_fold.lut = lut;
    moy_fold.sy = 0;
    moy_fold.npatch = 0;
    moy_fold.around = NULL;
    moy_fold.around_w = 0;
    moy_fold.around_changed = false;
    moy_fold.ringed = moy_tpad_ring != NULL && moy_tpad_ring(&moy_fold.ring);
    moy_fold.armed = true;
}

bool moy_fold_keep(const uint16_t *around, int fb_w, bool changed) {
    if (!moy_fold.armed || around == NULL || fb_w < moy_fold.ox + moy_fold.vw * moy_fold.scale) {
        return false;
    }
    moy_fold.around = around;
    moy_fold.around_w = fb_w;
    moy_fold.around_changed = changed;
    return true;
}

void moy_fold_bezel(uint16_t wire) {
    moy_fold.bezel = wire;
}

bool moy_fold_arm(const uint8_t *src, size_t len, int vw, int vh,
                  int ox, int oy, int scale, int fb_w, int fb_h) {
    if (src == NULL || !moy_fold_geometry_ok(vw, vh, ox, oy, scale, fb_w, fb_h)
            || len < (size_t)vw * (size_t)vh * 2u) {
        return false;
    }
    moy_fold_latch(src, vw, vh, 0, vw, ox, oy, scale, MOY_FOLD_WIRE, NULL);
    return true;
}

bool moy_fold_arm_snap(const uint8_t *live, size_t live_len, size_t live_off,
                       uint8_t *scratch, size_t scratch_len,
                       int vw, int vh, int sx, int sstride,
                       int ox, int oy, int scale, int fb_w, int fb_h,
                       bool *async_out) {
    *async_out = false;
    const bool shown = moy_fold.shown;
    moy_fold.shown = false;             // refused, the caller may have let the last snapshot go
    if (live == NULL || scratch == NULL || sx < 0 || sstride < sx + vw
            || !moy_fold_geometry_ok(vw, vh, ox, oy, scale, fb_w, fb_h)) {
        return false;
    }
    size_t len = (size_t)vh * (size_t)sstride * 2u;
    if (live_off > live_len || live_len - live_off < len || scratch_len < len) {
        return false;
    }
    // The caller fenced; this is the belt for a caller that did not, and it is
    // one compare when they did.
    moy_fold_snap_fence();
    moy_fold.shown = shown;
    if (scratch == live) {              // LENT: read where it lies
        moy_fold_latch(live + live_off, vw, vh, sx, sstride, ox, oy, scale,
                       MOY_FOLD_WIRE, NULL);
        return true;
    }
    if (moy_fold_snap_start(scratch, live + live_off, len)) {
        moy_fold.snaps++;
        *async_out = true;
    } else {
        memcpy(scratch, live + live_off, len);
        moy_fold.snaps_sync++;
    }
    moy_fold_latch(scratch, vw, vh, sx, sstride, ox, oy, scale, MOY_FOLD_WIRE,
                   NULL);
    return true;
}

bool moy_fold_arm_frame(const uint8_t *frame, size_t frame_len, int fmt,
                        const uint16_t *lut, uint8_t *scratch,
                        size_t scratch_len, int gw, int gh, int sx, int sy,
                        int vw, int vh, int ox, int oy, int scale, int fb_w,
                        int fb_h, const int16_t *rects, int nrects,
                        const uint8_t *canvas, size_t canvas_len,
                        size_t *kept_off, bool *async_out) {
    *async_out = false;
    *kept_off = 0;
    if (frame == NULL || scratch == NULL
            || (fmt != MOY_FOLD_LE565 && fmt != MOY_FOLD_IDX8)
            || (fmt == MOY_FOLD_IDX8 && lut == NULL)
            || gw <= 0 || gh <= 0 || sx < 0 || sy < 0
            || sx + vw > gw || sy + vh > gh
            || nrects < 0 || nrects > MOY_FOLD_MAX_PATCHES
            || (nrects > 0 && (rects == NULL || canvas == NULL
                               || canvas_len < (size_t)gw * (size_t)gh * 2u))
            || !moy_fold_geometry_ok(vw, vh, ox, oy, scale, fb_w, fb_h)) {
        return false;
    }
    const size_t bpp = (fmt == MOY_FOLD_IDX8) ? 1u : 2u;
    const size_t n = (size_t)gw * (size_t)gh * bpp;
    const uintptr_t a0 = (uintptr_t)frame & ~(uintptr_t)(MOY_FOLD_SNAP_ALIGN - 1);
    const size_t off = (size_t)((uintptr_t)frame - a0);
    const size_t span = (off + n + MOY_FOLD_SNAP_ALIGN - 1)
                        & ~(size_t)(MOY_FOLD_SNAP_ALIGN - 1);
    // The patches, clipped to the frame: a rect off it is no patch at all.
    moy_fold_patch_t patch[MOY_FOLD_MAX_PATCHES];
    int np = 0;
    size_t pbytes = 0;
    for (int i = 0; i < nrects; i++) {
        int x0 = rects[4 * i], y0 = rects[4 * i + 1];
        int x1 = x0 + rects[4 * i + 2], y1 = y0 + rects[4 * i + 3];
        if (x0 < 0) x0 = 0;
        if (y0 < 0) y0 = 0;
        if (x1 > gw) x1 = gw;
        if (y1 > gh) y1 = gh;
        if (x1 <= x0 || y1 <= y0) {
            continue;
        }
        patch[np].x = x0;
        patch[np].y = y0;
        patch[np].w = x1 - x0;
        patch[np].h = y1 - y0;
        pbytes += (size_t)patch[np].w * (size_t)patch[np].h * 2u;
        np++;
    }
    if (frame_len < n || (scratch_len & 1u) != 0 || pbytes > MOY_FOLD_PATCH_BYTES
            || scratch_len < span + MOY_FOLD_LUT_BYTES + pbytes) {
        return false;
    }
    moy_fold_snap_fence();
    // The engine takes 64-aligned ends, and what it takes is written back from
    // the cache first. A line another core is at work in while that goes on is
    // spoilt on an ESP32-S3 (esp_rom's ESP_ROM_HAS_CACHE_WRITEBACK_BUG): a word
    // written there reads back as what it was before, or as bytes of the frame
    // (tests/fixtures/elf/elf_frame_edge.moy). A cart's data may share the
    // frame's first line and its last with a thread at work, so the engine has
    // the lines that are all the frame's and the CPU copies the bytes either
    // side of them. A frame already where the copy would land -- the last
    // frame shown, shown again -- is not copied at all.
    const uintptr_t end = (uintptr_t)frame + n;
    const uintptr_t lo = ((uintptr_t)frame + MOY_FOLD_SNAP_ALIGN - 1)
                         & ~(uintptr_t)(MOY_FOLD_SNAP_ALIGN - 1);
    const uintptr_t hi = end & ~(uintptr_t)(MOY_FOLD_SNAP_ALIGN - 1);
    if (frame == scratch + off) {
        // in place
    } else if (hi > lo && moy_fold_snap_start(scratch + (lo - a0), (const uint8_t *)lo, hi - lo)) {
        memcpy(scratch + off, frame, lo - (uintptr_t)frame);
        memcpy(scratch + (hi - a0), (const void *)hi, end - hi);
        moy_fold.snaps++;
        *async_out = true;
    } else {
        memcpy(scratch + off, frame, n);
        moy_fold.snaps_sync++;
    }
    const size_t tail = (span + 1u) & ~(size_t)1u;
    uint16_t *lut_copy = NULL;
    if (fmt == MOY_FOLD_IDX8) {
        lut_copy = (uint16_t *)(scratch + tail);
        memcpy(lut_copy, lut, MOY_FOLD_LUT_BYTES);
    }
    uint16_t *pp = (uint16_t *)(scratch + tail + MOY_FOLD_LUT_BYTES);
    const uint16_t *cv = (const uint16_t *)canvas;
    for (int i = 0; i < np; i++) {
        moy_fold.patch[i] = patch[i];
        moy_fold.patch[i].pix = pp;
        for (int r = 0; r < patch[i].h; r++) {
            memcpy(pp, cv + (size_t)(patch[i].y + r) * (size_t)gw + patch[i].x,
                   (size_t)patch[i].w * 2u);
            pp += patch[i].w;
        }
    }
    moy_fold_latch(scratch + off + (size_t)sy * (size_t)gw * bpp, vw, vh, sx,
                   gw, ox, oy, scale, fmt, lut_copy);
    moy_fold.sy = sy;
    moy_fold.npatch = np;
    moy_fold.frame_arms++;
    *kept_off = off;
    return true;
}

bool moy_fold_arm_held(const uint8_t *frame, size_t frame_len, int fmt,
                       const uint16_t *lut, uint8_t *scratch,
                       size_t scratch_len, int gw, int gh, int sy, int vh,
                       int ox, int oy, int scale, int fb_w, int fb_h) {
    if (frame == NULL || scratch == NULL
            || (fmt != MOY_FOLD_LE565 && fmt != MOY_FOLD_IDX8)
            || (fmt == MOY_FOLD_IDX8 && lut == NULL)
            || gw <= 0 || gh <= 0 || sy < 0 || sy + vh > gh
            || !moy_fold_geometry_ok(gw, vh, ox, oy, scale, fb_w, fb_h)) {
        return false;
    }
    const size_t bpp = (fmt == MOY_FOLD_IDX8) ? 1u : 2u;
    const size_t n = ((size_t)gw * (size_t)gh * bpp + 1u) & ~(size_t)1u;
    if (frame_len < (size_t)gw * (size_t)gh * bpp || scratch_len < n + MOY_FOLD_LUT_BYTES) {
        return false;
    }
    uint16_t *lut_copy = NULL;
    if (fmt == MOY_FOLD_IDX8) {
        lut_copy = (uint16_t *)(scratch + n);
        memcpy(lut_copy, lut, MOY_FOLD_LUT_BYTES);
    }
    const size_t top = (size_t)sy * (size_t)gw * bpp;
    moy_fold_latch(frame + top, gw, vh, 0, gw, ox, oy, scale, fmt, lut_copy);
    moy_fold.own = scratch + top;
    moy_fold.sy = sy;
    moy_fold.frame_arms++;
    return true;
}

void moy_fold_let_go(void) {
    if (moy_fold.own == NULL) {
        return;
    }
    moy_fold_fence();
    moy_fold.src = moy_fold.own;         // a feed that did not end reads no more of it
    moy_fold.own = NULL;
}

bool moy_fold_consume(void) {
    // The feeder is idle here (every caller drains first), which is what makes
    // this pair of stores race-free against a band that reads `inflight`.
    moy_fold.inflight = moy_fold.armed;
    moy_fold.armed = false;
    moy_fold.shown = moy_fold.inflight;
    if (moy_fold.inflight) {
        moy_fold.frames++;
    }
    return moy_fold.inflight;
}

void moy_fold_end(void) {
    moy_fold.inflight = false;
}

bool moy_fold_disarm(void) {
    if (!moy_fold.armed) {
        return false;
    }
    moy_fold.armed = false;
    moy_fold_snap_fence();               // the caller composites from `src` next
    return true;
}

void moy_fold_snap_fence(void) {
    if (!moy_fold.copying) {
        return;
    }
    int64_t t0 = esp_timer_get_time();
    MP_THREAD_GIL_EXIT();
    moy_fold_snap_wait(false);
    MP_THREAD_GIL_ENTER();
    moy_fold.snap_wait_us = (uint32_t)(esp_timer_get_time() - t0);
}

void moy_fold_fence(void) {
    // The scratch is about to be overwritten: no snapshot may still be
    // landing in it, and no flush may still be reading it. `src` is read
    // during SYNTHESIS only, and the feeder finishes that before the last
    // band ships -- so this waits for the FEED to complete, not for the
    // transfer, which is strictly earlier than a drain and is a few volatile
    // reads on the ordinary cadence.
    moy_fold_snap_fence();
    if (!moy_fold.inflight || !moy_flush.frame_busy
            || moy_flush.bnc_next >= moy_flush.bnc_total) {
        return;
    }
    int64_t t0 = esp_timer_get_time();
    int64_t deadline = t0 + MOY_FLUSH_TIMEOUT_US;
    moy_fold.fence_waits++;
    MP_THREAD_GIL_EXIT();
    while (moy_flush.frame_busy
            && moy_flush.bnc_next < moy_flush.bnc_total
            && esp_timer_get_time() < deadline) {
        esp_rom_delay_us(20);
    }
    MP_THREAD_GIL_ENTER();
    moy_fold.fence_wait_us += (uint32_t)(esp_timer_get_time() - t0);
}

void moy_fold_snap_release(void) {
    moy_fold_snap_fence();
    moy_fold.shown = false;              // the snapshot goes
    // The landing's interrupt clears `copying` before the driver is idle
    // again, so an uninstall straight after the fence may be refused once.
    for (int i = 0; i < 50 && s_snap != NULL; i++) {
        if (esp_async_memcpy_uninstall(s_snap) == ESP_OK) {
            s_snap = NULL;
        } else {
            esp_rom_delay_us(20);
        }
    }
    if (s_snap == NULL && s_snap_sem != NULL && s_snap_parked == 0) {
        vSemaphoreDelete(s_snap_sem);
        s_snap_sem = NULL;
    }
}

static const uint16_t *s_foot;          // THE FOOT of the next flush
static int s_foot_y;
static bool s_foot_changed;

void moy_fold_reset(void) {
    moy_fold_snap_fence();               // the buffers are about to be freed
    moy_fold.armed = false;
    moy_fold.inflight = false;
    moy_fold.shown = false;
    moy_fold.src = NULL;
    moy_fold.around = NULL;
    moy_fold.foot = s_foot = NULL;
}

// ---------------------------------------------------------------------------
// The pixels
// ---------------------------------------------------------------------------

// `n` pixels of the bezel colour from `d`: a memset where both bytes are one
// (black, white), else word stores -- `d` is a bounce slot or a frame, 2-byte
// aligned, and the S3 faults on a misaligned word.
static void moy_fold_fill(uint16_t *d, size_t n, uint16_t c) {
    if ((c >> 8) == (c & 0xFFu)) {
        memset(d, c & 0xFF, n * 2u);
        return;
    }
    if (n > 0 && ((uintptr_t)d & 2u) != 0) {
        *d++ = c;
        n--;
    }
    const uint32_t w = (uint32_t)c * 0x10001u;
    uint32_t *o = (uint32_t *)d;
    for (size_t i = n >> 1; i > 0; i--) {
        *o++ = w;
    }
    if ((n & 1u) != 0) {
        *(uint16_t *)o = c;
    }
}

// A source row -- `gy` of the rectangle -- and one pixel of it, in wire order.
static inline const uint8_t *moy_fold_row(const moy_fold_t *f, int gy) {
    const size_t bpp = (f->fmt == MOY_FOLD_IDX8) ? 1u : 2u;
    return f->src + ((size_t)gy * (size_t)f->sstride + (size_t)f->sx) * bpp;
}

static inline uint16_t moy_fold_px(const moy_fold_t *f, const uint8_t *row,
                                   int gx) {
    if (f->fmt == MOY_FOLD_IDX8) {
        return f->lut[row[gx]];
    }
    if (f->fmt == MOY_FOLD_LE565) {
        return (uint16_t)((row[2 * gx] << 8) | row[2 * gx + 1]);
    }
    return ((const uint16_t *)row)[gx];
}

// A little-endian RGB565 row into wire order: two pixels a word when both ends
// allow it, which a cart's frame on a 4-byte boundary does. Byte loads
// otherwise -- the S3 faults on a misaligned word, and a cart may hand over a
// frame at any address.
static void moy_fold_swap_row(uint16_t *d, const uint8_t *row, int n) {
    int i = 0;
    if ((((uintptr_t)d | (uintptr_t)row) & 3u) == 0) {
        const uint32_t *s = (const uint32_t *)row;
        uint32_t *o = (uint32_t *)d;
        for (; i + 1 < n; i += 2) {
            uint32_t w = *s++;
            *o++ = ((w & 0x00FF00FFu) << 8) | ((w >> 8) & 0x00FF00FFu);
        }
    }
    for (; i < n; i++) {
        d[i] = (uint16_t)((row[2 * i] << 8) | row[2 * i + 1]);
    }
}

// The patches over view row `gy`: each overwrites its columns of `d` (the
// row as expanded, `sc`x across) with its own pixels.
static void moy_fold_patch_row(uint16_t *d, const moy_fold_t *f, int gy,
                               int sc) {
    const int y = f->sy + gy;
    for (int i = 0; i < f->npatch; i++) {
        const moy_fold_patch_t *p = &f->patch[i];
        if (y < p->y || y >= p->y + p->h) {
            continue;
        }
        int x0 = p->x > f->sx ? p->x : f->sx;
        int x1 = p->x + p->w < f->sx + f->vw ? p->x + p->w : f->sx + f->vw;
        const uint16_t *src = p->pix + (size_t)(y - p->y) * (size_t)p->w;
        for (int x = x0; x < x1; x++) {
            uint16_t v = src[x - p->x];
            uint16_t *o = d + (size_t)(x - f->sx) * (size_t)sc;
            for (int s = 0; s < sc; s++) {
                o[s] = v;
            }
        }
    }
}

// One source row, all `vw` of it, into `d` at `sc`x across.
static void moy_fold_expand_row(uint16_t *d, const moy_fold_t *f,
                                const uint8_t *row, int sc) {
    const int n = f->vw;
    if (sc == 1) {
        if (f->fmt == MOY_FOLD_WIRE) {
            memcpy(d, row, (size_t)n * 2u);
        } else if (f->fmt == MOY_FOLD_LE565) {
            moy_fold_swap_row(d, row, n);
        } else {
            const uint16_t *lut = f->lut;
            for (int i = 0; i < n; i++) {
                d[i] = lut[row[i]];
            }
        }
        return;
    }
    if (f->fmt == MOY_FOLD_WIRE) {
        const uint16_t *g = (const uint16_t *)row;
        for (int gx = 0; gx < n; gx++) {
            uint16_t v = g[gx];
            for (int s = 0; s < sc; s++) {
                *d++ = v;
            }
        }
        return;
    }
    for (int gx = 0; gx < n; gx++) {
        uint16_t v = moy_fold_px(f, row, gx);
        for (int s = 0; s < sc; s++) {
            *d++ = v;
        }
    }
}

// View row `gy` into `d`, the frame's pixels and then any patch over them.
static void moy_fold_expand(uint16_t *d, const moy_fold_t *f, int gy, int sc) {
    moy_fold_expand_row(d, f, moy_fold_row(f, gy), sc);
    if (f->npatch > 0) {
        moy_fold_patch_row(d, f, gy, sc);
    }
}

// The pad's outlines over `rows` rows of the logical frame from `y`, `d`
// holding `w` pixels a row of them from column `x`.
static void moy_fold_stick(uint16_t *d, int x, int w, int y, int rows) {
    const moy_fold_t *f = &moy_fold;
    for (int part = 0; f->ringed && part < MOY_RING_PARTS; part++) {
        for (int r = 0; r < rows; r++) {
            moy_ring_run_t o[MOY_RING_RUNS];
            int n = moy_ring_row(&f->ring, part, y + r, o);
            for (int i = 0; i < n; i++) {
                int x0 = o[i].x0 < x ? x : o[i].x0, x1 = o[i].x1 > x + w ? x + w : o[i].x1;
                for (int k = x0; k < x1; k++) {
                    d[(size_t)r * (size_t)w + (size_t)(k - x)] = o[i].c;
                }
            }
        }
    }
}

// The composite the fold skips, and the reference every band below must
// reassemble into: `moy_gfx.fill(fb, bezel)` + `moy_gfx.blit565_scale(...)`, which
// is nearest-neighbour replication with no clipping to do (the arm refused any
// geometry that would need some).
void moy_fold_composite(uint8_t *fb, int fb_w, int fb_h) {
    const moy_fold_t *f = &moy_fold;
    const int sc = f->scale;
    if (f->src == NULL || sc < 1 || fb_w <= 0 || fb_h <= 0
            || f->ox + f->vw * sc > fb_w || f->oy + f->vh * sc > fb_h) {
        return;
    }
    moy_fold_snap_wait(false);           // reads the snapshot, like a band
    uint16_t *dst = (uint16_t *)fb;
    if (f->around != NULL && f->around_w == fb_w) {
        if (f->around != dst) {
            memcpy(dst, f->around, (size_t)fb_w * (size_t)fb_h * 2u);
        }
    } else {
        moy_fold_fill(dst, (size_t)fb_w * (size_t)fb_h, f->bezel);
    }
    for (int gy = 0; gy < f->vh; gy++) {
        uint16_t *first = dst + (size_t)(f->oy + gy * sc) * (size_t)fb_w + f->ox;
        moy_fold_expand(first, f, gy, sc);
        for (int r = 1; r < sc; r++) {   // the row, replicated down
            memcpy(first + (size_t)r * (size_t)fb_w, first,
                   (size_t)f->vw * (size_t)sc * 2u);
        }
    }
    moy_fold_stick(dst, 0, fb_w, 0, fb_h);
}

static void moy_fold_rows(uint8_t *slot, int dst_w, int y, int rows) {
    const moy_fold_t *f = &moy_fold;
    const int sc = f->scale;
    const int rw = f->vw * sc, rh = f->vh * sc;
    const size_t row_bytes = (size_t)dst_w * 2u;
    // KEPT GLASS: the pixels outside the game are the kept frame's.
    const uint16_t *kept = (f->around != NULL && f->around_w == dst_w) ? f->around : NULL;
    uint16_t *dst = (uint16_t *)slot;
    moy_fold_snap_wait(true);            // the first band pays the residue
    // At scale > 1 consecutive destination rows share a source row, so the
    // gather runs once and the duplicates are a memcpy inside the slot --
    // internal SRAM, and it halves the PSRAM reads at scale 2. Kept glass
    // beside the game differs row to row, so there each row gathers.
    int last_gy = -1;
    const uint16_t *last_row = NULL;
    for (int r = 0; r < rows; r++, dst += dst_w) {
        int dy = (y + r) - f->oy;
        const uint16_t *k = kept != NULL ? kept + (size_t)(y + r) * (size_t)dst_w : NULL;
        if (dy < 0 || dy >= rh) {
            if (k != NULL) {
                memcpy(dst, k, row_bytes);          // bezel row, kept
            } else {
                moy_fold_fill(dst, (size_t)dst_w, f->bezel);   // bezel row
            }
            continue;
        }
        int gy = dy / sc;
        if (gy == last_gy && (k == NULL || rw == dst_w)) {
            memcpy(dst, last_row, row_bytes);
            continue;
        }
        if (f->ox > 0) {
            if (k != NULL) {
                memcpy(dst, k, (size_t)f->ox * 2u);
            } else {
                moy_fold_fill(dst, (size_t)f->ox, f->bezel);
            }
        }
        moy_fold_expand(dst + f->ox, f, gy, sc);
        if (f->ox + rw < dst_w) {
            size_t n = (size_t)(dst_w - f->ox - rw) * 2u;
            if (k != NULL) {
                memcpy(dst + f->ox + rw, k + f->ox + rw, n);
            } else {
                moy_fold_fill(dst + f->ox + rw, n / 2u, f->bezel);
            }
        }
        last_gy = gy;
        last_row = dst;
    }
}

void moy_fold_band(uint8_t *slot, int dst_w, int y, int rows) {
    moy_fold_rows(slot, dst_w, y, rows);
    moy_fold_stick((uint16_t *)slot, 0, dst_w, y, rows);
}

void moy_fold_band_game(uint8_t *slot, int y, int rows) {
    const moy_fold_t *f = &moy_fold;
    const int sc = f->scale;
    const int rw = f->vw * sc;
    uint16_t *dst = (uint16_t *)slot;
    moy_fold_snap_wait(true);            // the first band pays the residue
    int last_gy = -1;
    const uint16_t *last_row = NULL;
    for (int r = 0; r < rows; r++, dst += rw) {
        int gy = (y + r - f->oy) / sc;
        if (gy == last_gy) {
            memcpy(dst, last_row, (size_t)rw * 2u);
            continue;
        }
        moy_fold_expand(dst, f, gy, sc);
        last_gy = gy;
        last_row = dst;
    }
    moy_fold_stick((uint16_t *)slot, f->ox, rw, y, rows);
}

// Whether a patch covers view row `gy`, and view pixel (gx, gy) with patches
// applied: the rotated gather's walk for the few rows the console drew on.
static bool moy_fold_patched(const moy_fold_t *f, int gy) {
    const int y = f->sy + gy;
    for (int i = 0; i < f->npatch; i++) {
        if (y >= f->patch[i].y && y < f->patch[i].y + f->patch[i].h) {
            return true;
        }
    }
    return false;
}

static uint16_t moy_fold_px_patched(const moy_fold_t *f, const uint8_t *row,
                                    int gy, int gx) {
    const int x = f->sx + gx, y = f->sy + gy;
    for (int i = 0; i < f->npatch; i++) {
        const moy_fold_patch_t *p = &f->patch[i];
        if (x >= p->x && x < p->x + p->w && y >= p->y && y < p->y + p->h) {
            return p->pix[(size_t)(y - p->y) * (size_t)p->w + (x - p->x)];
        }
    }
    return moy_fold_px(f, row, gx);
}

// The rotated gather's inner walk, once per layout so that no pixel pays for
// the choice: `grow` is the source row, `gxmap` the band's source columns.
#define MOY_FOLD_ROT_WALK(FETCH)                                               \
    for (int r = 0; r < rows; r++) {                                           \
        int gx = gxmap[r];                                                     \
        *d = (gx >= 0) ? (FETCH) : (krow != NULL ? krow[lx0 + r * lxs] : bz); \
        d += stride;                                                           \
    }

void moy_fold_band_rot(uint8_t *slot, const moy_fold_rot_t *geom, int py0,
                       int rows) {
    const moy_fold_t *f = &moy_fold;
    const int sc = f->scale;
    const int rw = f->vw * sc, rh = f->vh * sc;
    const int stride = geom->win_w;
    uint16_t *dst = (uint16_t *)slot;
    if (rows > MOY_FOLD_MAX_BAND_ROWS) {
        rows = MOY_FOLD_MAX_BAND_ROWS;   // the board's _Static_assert prevents this
    }
    moy_fold_snap_wait(true);            // the first band pays the residue
    // The band's rows walk a LOGICAL COLUMN, so the source column is the same
    // for every px in the loop below: resolve it once per band into a map
    // rather than dividing per pixel. -1 is a bezel column.
    int16_t gxmap[MOY_FOLD_MAX_BAND_ROWS];
    const int lx0 = (geom->rot == 0) ? (geom->panel_h - 1 - py0) : py0;
    const int lxs = (geom->rot == 0) ? -1 : 1;
    for (int r = 0; r < rows; r++) {
        int dx = lx0 + r * lxs - f->ox;
        gxmap[r] = (dx >= 0 && dx < rw) ? (int16_t)(dx / sc) : (int16_t)-1;
    }
    const uint16_t *lut = f->lut;
    const uint16_t bz = f->bezel;
    // KEPT GLASS: the pixels outside the game are the kept frame's, logical
    // row `ly` of it (`krow`), column lx0 + r * lxs: a frame as wide as the
    // logical one, or none.
    const uint16_t *kept = (f->around != NULL && f->around_w == geom->panel_h) ? f->around : NULL;
    const size_t kw = (size_t)f->around_w;
    // Outer over px (= one LOGICAL ROW of the source, read sequentially in the
    // inner walk), inner over the band's physical rows: the same loop order the
    // root rotate uses, and for the same reason -- the scatter lands in
    // internal SRAM, where a 640 B stride is free.
    for (int px = geom->win_x; px < geom->win_x + stride; px++) {
        int ly = (geom->rot == 0) ? px : (geom->panel_w - 1 - px);
        uint16_t *d = dst + (px - geom->win_x);
        const uint16_t *krow = kept != NULL ? kept + (size_t)ly * kw : NULL;
        int dy = ly - f->oy;
        if (dy < 0 || dy >= rh) {
            for (int r = 0; r < rows; r++) {        // bezel row of the panel
                *d = krow != NULL ? krow[lx0 + r * lxs] : bz;
                d += stride;
            }
            continue;
        }
        const int gy = dy / sc;
        const uint8_t *row = moy_fold_row(f, gy);
        if (f->npatch > 0 && moy_fold_patched(f, gy)) {
            for (int r = 0; r < rows; r++) {
                int gx = gxmap[r];
                *d = (gx >= 0) ? moy_fold_px_patched(f, row, gy, gx)
                               : (krow != NULL ? krow[lx0 + r * lxs] : bz);
                d += stride;
            }
        } else if (f->fmt == MOY_FOLD_WIRE) {
            const uint16_t *grow = (const uint16_t *)row;
            MOY_FOLD_ROT_WALK(grow[gx])
        } else if (f->fmt == MOY_FOLD_IDX8) {
            MOY_FOLD_ROT_WALK(lut[row[gx]])
        } else {
            MOY_FOLD_ROT_WALK((uint16_t)((row[2 * gx] << 8) | row[2 * gx + 1]))
        }
    }
    // the stick, a logical row (one panel column) at a time, where its box
    // meets the band's logical columns, `lo` to `hi`
    const int lo = lxs > 0 ? lx0 : lx0 - rows + 1, hi = lo + rows;
    for (int part = 0; f->ringed && part < MOY_RING_PARTS; part++) {
        int b[4];
        moy_ring_part(&f->ring, part, b);
        if (b[0] >= hi || b[0] + b[2] <= lo) {
            continue;
        }
        for (int ly = b[1]; ly < b[1] + b[3]; ly++) {
            int at = (geom->rot == 0 ? ly : geom->panel_w - 1 - ly) - geom->win_x;
            if (at < 0 || at >= stride) {
                continue;
            }
            moy_ring_run_t o[MOY_RING_RUNS];
            int n = moy_ring_row(&f->ring, part, ly, o);
            for (int i = 0; i < n; i++) {
                int x0 = o[i].x0 < lo ? lo : o[i].x0, x1 = o[i].x1 > hi ? hi : o[i].x1;
                for (int lx = x0; lx < x1; lx++) {
                    dst[(size_t)((lx - lx0) * lxs) * (size_t)stride + (size_t)at] = o[i].c;
                }
            }
        }
    }
}

#undef MOY_FOLD_ROT_WALK

// Logical rect `l` (x, y, w, h) turned onto the panel as moy_fold_turn maps it.
static void moy_fold_turn_rect(const moy_fold_rot_t *geom, int align, const int l[4],
                               int win[4]) {
    const int lw = l[2], lh = l[3];
    int px0, py0;
    if (geom->rot == MOY_FOLD_STRAIGHT) {
        px0 = l[0];
        py0 = l[1];
    } else if (geom->rot == 0) {
        px0 = l[1];
        py0 = geom->panel_h - l[0] - lw;
    } else {
        px0 = geom->panel_w - l[1] - lh;
        py0 = l[0];
    }
    const int m = align - 1;
    const bool straight = geom->rot == MOY_FOLD_STRAIGHT;
    int px1 = (px0 + (straight ? lw : lh) + m) & ~m;
    int py1 = (py0 + (straight ? lh : lw) + m) & ~m;
    px0 &= ~m;
    py0 &= ~m;
    if (px1 > geom->panel_w) {
        px1 = geom->panel_w;
    }
    if (py1 > geom->panel_h) {
        py1 = geom->panel_h;
    }
    win[0] = px0;
    win[1] = py0;
    win[2] = px1 - px0;
    win[3] = py1 - py0;
}

void moy_fold_window_rect(const moy_fold_rot_t *geom, int align, int win[4]) {
    const moy_fold_t *f = &moy_fold;
    // The LOGICAL rect the fold paints: the game at its scale.
    const int game[4] = {f->ox, f->oy, f->vw * f->scale, f->vh * f->scale};
    moy_fold_turn_rect(geom, align, game, win);
}

// Rect `l` grown to hold `b` (w 0: nothing). True where it grew.
static bool moy_fold_hold(int l[4], const int b[4]) {
    if (b[2] <= 0 || (b[0] >= l[0] && b[1] >= l[1] && b[0] + b[2] <= l[0] + l[2]
                      && b[1] + b[3] <= l[1] + l[3])) {
        return false;
    }
    int x1 = b[0] + b[2] > l[0] + l[2] ? b[0] + b[2] : l[0] + l[2];
    int y1 = b[1] + b[3] > l[1] + l[3] ? b[1] + b[3] : l[1] + l[3];
    l[0] = b[0] < l[0] ? b[0] : l[0];
    l[1] = b[1] < l[1] ? b[1] : l[1];
    l[2] = x1 - l[0];
    l[3] = y1 - l[1];
    return true;
}

// The stick's box on a `w` x `h` logical frame, or w 0.
static void moy_fold_stick_box(int w, int h, int b[4]) {
    if (!moy_fold.ringed) {
        b[0] = b[1] = b[2] = b[3] = 0;
        return;
    }
    moy_ring_box(&moy_fold.ring, b);
    int x1 = b[0] + b[2] > w ? w : b[0] + b[2], y1 = b[1] + b[3] > h ? h : b[1] + b[3];
    b[0] = b[0] < 0 ? 0 : b[0];
    b[1] = b[1] < 0 ? 0 : b[1];
    b[2] = x1 > b[0] ? x1 - b[0] : 0;
    b[3] = y1 > b[1] ? y1 - b[1] : 0;
}

void moy_fold_foot(const uint16_t *px, int y, bool changed) {
    s_foot_changed = changed || (s_foot != NULL && s_foot_changed);
    s_foot = px;
    s_foot_y = y;
}

void moy_fold_footless(void) {
    s_foot = NULL;
    moy_flush_drain();
    moy_fold.foot = NULL;
}

// The next flush's foot latched, and whether the glass has it as it is.
static bool moy_fold_foot_latch(moy_fold_glass_t *glass, bool folded) {
    const uint16_t *px = folded ? NULL : s_foot;
    bool same = px != NULL && !s_foot_changed && px == glass->foot && s_foot_y == glass->foot_y;
    s_foot = NULL;
    moy_fold.foot = glass->foot = px;
    moy_fold.foot_y = glass->foot_y = s_foot_y;
    return same;
}

static void moy_fold_lay_foot(uint8_t *slot, int dst_w, int y, int rows) {
    const moy_fold_t *f = &moy_fold;
    if (f->foot != NULL && y + rows > f->foot_y) {
        int r = y > f->foot_y ? y : f->foot_y;
        memcpy((uint16_t *)slot + (size_t)(r - y) * (size_t)dst_w,
               f->foot + (size_t)(r - f->foot_y) * (size_t)dst_w,
               (size_t)(y + rows - r) * (size_t)dst_w * 2u);
    }
}

void moy_fold_over(uint8_t *slot, int dst_w, int y, int rows) {
    moy_fold_lay_foot(slot, dst_w, y, rows);
    moy_fold_stick((uint16_t *)slot, 0, dst_w, y, rows);
}

void moy_fold_last_into(uint16_t *dst, int stride, const uint16_t *fb, int fb_w,
                        const int b[6], bool marks) {
    const moy_fold_t *f = &moy_fold;
    uint16_t row[MOY_FOLD_MAX_ROW_PX];
    if (fb_w > MOY_FOLD_MAX_ROW_PX || !(f->shown || f->foot != NULL || (marks && f->ringed))) {
        return;
    }
    moy_fold_snap_fence();
    for (int r = 0; r < b[5]; r++) {
        const int y = b[3] + r;
        if (f->shown) {
            moy_fold_rows((uint8_t *)row, fb_w, y, 1);
        } else {
            memcpy(row, fb + (size_t)y * (size_t)fb_w, (size_t)fb_w * 2u);
            moy_fold_lay_foot((uint8_t *)row, fb_w, y, 1);
        }
        if (marks) {
            moy_fold_stick(row, 0, fb_w, y, 1);
        }
        memcpy(dst + (size_t)(b[1] + r) * (size_t)stride + b[0], row + b[2], (size_t)b[4] * 2u);
    }
}

bool moy_fold_window(moy_fold_glass_t *glass, bool folded,
                     const moy_fold_rot_t *geom, int align, int win[4]) {
    const moy_fold_t *f = &moy_fold;
    bool windowed = false;
    const bool stood = moy_fold_foot_latch(glass, folded);
    if (!folded) {
        // a whole frame, whose bands take the outlines all the same (moy_fold_over)
        moy_fold.ringed = moy_tpad_ring != NULL && moy_tpad_ring(&moy_fold.ring);
        glass->valid = false;
        if (stood && !f->ringed && !glass->ringed) {
            win[0] = win[1] = 0;
            win[2] = geom->panel_w;
            win[3] = f->foot_y;
            return true;
        }
    } else if (f->around != NULL) {
        windowed = !f->around_changed;
        glass->valid = false;
    } else if (glass->valid && glass->rot == geom->rot && glass->ox == f->ox
            && glass->oy == f->oy && glass->vw == f->vw && glass->vh == f->vh
            && glass->scale == f->scale && glass->bezel == f->bezel) {
        windowed = true;
    } else {
        glass->rot = geom->rot;
        glass->ox = f->ox;
        glass->oy = f->oy;
        glass->vw = f->vw;
        glass->vh = f->vh;
        glass->scale = f->scale;
        glass->bezel = f->bezel;
        glass->valid = true;            // this whole-panel flush lays them
    }
    const bool straight = geom->rot == MOY_FOLD_STRAIGHT;
    int now[4] = {0, 0, 0, 0}, l[4] = {f->ox, f->oy, f->vw * f->scale, f->vh * f->scale};
    if (folded) {
        moy_fold_stick_box(straight ? geom->panel_w : geom->panel_h,
                           straight ? geom->panel_h : geom->panel_w, now);
    }
    // Two rings are equal byte for byte: moy_ring_t has no padding.
    const bool same = folded && glass->known && f->ringed == glass->ringed
                      && (!f->ringed || memcmp(&f->ring, &glass->ring, sizeof(f->ring)) == 0);
    if (windowed) {
        bool past = !same && moy_fold_hold(l, now);
        past = (!same && moy_fold_hold(l, glass->stick)) || past;
        if (past && straight) {
            windowed = false;           // its bands draw the game's rect alone
        } else {
            moy_fold_turn_rect(geom, align, l, win);
        }
    }
    memcpy(glass->stick, now, sizeof(now));
    glass->known = folded;
    glass->ringed = f->ringed;
    glass->ring = f->ring;
    return windowed;
}

void moy_fold_turn(uint16_t *dst, const uint16_t *src, int x, int y, int w,
                   int rows, const moy_fold_rot_t *geom, int rect[4]) {
    // Outer over the window's logical rows, read sequentially; turned, the
    // writes walk a physical column, `rows` apart.
    if (geom->rot == MOY_FOLD_STRAIGHT) {
        rect[0] = x;
        rect[1] = y;
        rect[2] = w;
        rect[3] = rows;
        memcpy(dst, src, (size_t)w * (size_t)rows * 2u);
        return;
    }
    if (geom->rot == 0) {
        // px = ly, py = panel_h-1-lx
        rect[0] = y;
        rect[1] = geom->panel_h - x - w;
        for (int r = 0; r < rows; r++) {
            const uint16_t *s = src + (size_t)r * (size_t)w;
            uint16_t *d = dst + (size_t)(w - 1) * (size_t)rows + r;
            for (int c = 0; c < w; c++) {
                *d = s[c];
                d -= rows;
            }
        }
    } else {
        // px = panel_w-1-ly, py = lx
        rect[0] = geom->panel_w - y - rows;
        rect[1] = x;
        for (int r = 0; r < rows; r++) {
            const uint16_t *s = src + (size_t)r * (size_t)w;
            uint16_t *d = dst + (rows - 1 - r);
            for (int c = 0; c < w; c++) {
                *d = s[c];
                d += rows;
            }
        }
    }
    rect[2] = rows;
    rect[3] = w;
}
