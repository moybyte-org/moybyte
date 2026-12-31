// moy_ppa: ESP32-P4 Pixel-Processing Accelerator (PPA) bindings (#58).
//
// The P4 has a dedicated 2D DMA engine (the PPA) that scales/rotates/mirrors,
// blends (alpha + color-key) and fills image blocks between PSRAM buffers with
// ZERO CPU involvement -- exactly the write-bound composite ops that dominate
// the desktop frame (game->window scale blit, wallpaper cover-crop, fills) and
// that the CPU moy_gfx kernel pays PSRAM-bandwidth-bound against the continuous
// DSI scan-out. This module is the thin MicroPython surface over the ESP-IDF
// esp_driver_ppa; the driver writes back the input window and INVALIDATES the
// output window (both row-scoped: pic_w x block_h from block_offset_y), so the
// caller has to hand it a cache-aligned OUTPUT buffer -- which the DSI
// framebuffer from esp_lcd_dpi_panel_get_frame_buffer already is -- and to
// write back its own dirty CPU lines in that window first, since the
// invalidate discards them.
//
// SRM = Scale-Rotate-Mirror. blit_scale() is the integer-upscale composite that
// mirrors moy_gfx.blit565_scale so run_ppa_smoke can A/B them on glass.

#include "moy_ppa.h"
#include "moy_ppa_lines.h"
#include "moy_present.h"
#include "moy_table.h"
#include "moy_tasks.h"

#include <string.h>
#include "py/obj.h"
#include "py/runtime.h"
#include "py/mpthread.h"

#include "driver/ppa.h"
#include "hal/ppa_ll.h"
#include "esp_cache.h"
#include "esp_heap_caps.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"
#include "esp_async_memcpy.h"
#include "esp_async_fbcpy.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "freertos/idf_additions.h"

// The ONE nearest-neighbour expand kernel (moy_ppa_k_crisp below). Staged sibling:
// build.sh places the shared moy_gfx at ../.staged/moy_gfx, and this module's
// micropython.cmake adds that include dir -- so the compiler checks the
// signature and the linker joins the single body; no transcribed twin.
#include "moy_gfx_kernels.h"
#include "moy_text.h"

_Static_assert(MOY_ROT_ALIGN_PX == MOY_L2_LINE / 2, "the rotated compositor lays rows out on this line");

// The least block the DMA fill takes from moy_gfx's target: P4SystemCanvas's
// PPA_FILL_MIN_PX, below which the submit costs more than the CPU's fill.
#define MOY_PPA_FILL_LEAST 16384
static int ppa_target_fill(uint16_t *px, size_t cap, int dw, int x, int y, int w, int h,
                           uint16_t col);

static ppa_client_handle_t s_srm = NULL;
static ppa_client_handle_t s_fill = NULL;

// Async fence (the composite-overlap lever): every submitted transaction bumps
// s_submitted; the PPA's done ISR bumps s_done. sync() waits until they meet.
// Single-writer per counter (main thread writes s_submitted, ISR writes s_done),
// so no atomics needed -- just volatile for fresh reads across the wait.
static volatile uint32_t s_submitted = 0;
static volatile uint32_t s_done = 0;

// A fence BLOCKS: its task parks on s_fence_sem, which every retirement gives
// while a fence is parked, and re-checks its count when woken. A fence that
// polled the clock instead held its core for the whole composite. BINARY, as
// s_rb_ppa_sem below is: a banked give costs a waiter one extra check, never
// a missed retirement, because the waiter counts itself parked BEFORE its
// last check.
static SemaphoreHandle_t s_fence_sem = NULL;
static volatile uint32_t s_fence_parked = 0;

// The retirement's store is ordered before the parked count's load, as the
// waiter's count is before its check: one of the two always sees the other.
static void fence_wake_from_isr(BaseType_t *hp) {
    __atomic_thread_fence(__ATOMIC_SEQ_CST);
    if (s_fence_parked && s_fence_sem != NULL) {
        xSemaphoreGiveFromISR(s_fence_sem, hp);
    }
}

static void fence_wake(void) {
    __atomic_thread_fence(__ATOMIC_SEQ_CST);
    if (s_fence_parked && s_fence_sem != NULL) {
        xSemaphoreGive(s_fence_sem);
    }
}

// Park until `done()` or the deadline, woken by fence_wake*. False: the
// deadline passed first.
static bool fence_park(bool (*done)(const void *arg), const void *arg, int64_t deadline) {
    while (!done(arg)) {
        int64_t left = deadline - esp_timer_get_time();
        if (left <= 0) {
            return false;
        }
        if (s_fence_sem == NULL) {
            continue;                             // no semaphore: the poll
        }
        __atomic_fetch_add(&s_fence_parked, 1, __ATOMIC_SEQ_CST);
        if (!done(arg)) {
            xSemaphoreTake(s_fence_sem, 1);       // a tick: the bound on a lost wake
        }
        __atomic_fetch_sub(&s_fence_parked, 1, __ATOMIC_SEQ_CST);
    }
    // A wake this fence took may have been another's: pass it on.
    fence_wake();
    return true;
}

static volatile uint32_t s_timeouts = 0;

// A real op is microseconds; this is a bug fence, not a knob.
#define PPA_FENCE_TIMEOUT_US 500000

static SemaphoreHandle_t s_rb_ppa_sem = NULL;   // the bounce worker's wake-up
static volatile uint32_t s_rb_pending = 0;      // the worker's jobs queued or running
// Every engine submit from this module takes this. The IDF driver guards its
// queues with spinlocks but the submit -> engine-start handoff is not one
// critical section; with the bounce worker and the console submitting to the
// same client from two cores, transactions were lost -- never completed,
// never recycled -- until the client's 24-element pool was empty and every
// later submit was refused for the session (Guition P4, 2026-09-09).
static SemaphoreHandle_t s_submit_lock = NULL;

static esp_err_t ppa_submit_srm(ppa_srm_oper_config_t *op) {
    if (s_submit_lock != NULL) {
        xSemaphoreTake(s_submit_lock, portMAX_DELAY);
    }
    esp_err_t err = ppa_do_scale_rotate_mirror(s_srm, op);
    if (s_submit_lock != NULL) {
        xSemaphoreGive(s_submit_lock);
    }
    return err;
}
static volatile uint32_t s_rb_cb_flagged;

static bool ppa_trans_done_cb(ppa_client_handle_t client,
                              ppa_event_data_t *edata, void *user_data) {
    // Atomic: the bounce worker also retires a transaction it could not
    // submit (see rb_worker), so this counter has two writers now.
    __atomic_fetch_add(&s_done, 1, __ATOMIC_RELAXED);
    BaseType_t hp = pdFALSE;
    fence_wake_from_isr(&hp);
    if (user_data != NULL) {
        // A bounce band: the SRAM band it read is free again, and the worker
        // may be blocked on exactly that.
        *(volatile bool *)user_data = false;
        s_rb_cb_flagged++;
    }
    // The worker waits on a band or on its job's fence: any completion may
    // be the one, while it has a job.
    if (s_rb_ppa_sem != NULL && (user_data != NULL || s_rb_pending > 0)) {
        xSemaphoreGiveFromISR(s_rb_ppa_sem, &hp);
    }
    return hp == pdTRUE;
}

// In-flight transactions. SIGNED difference on purpose: a completion landing
// after a fence gave up pushes s_done PAST s_submitted, and an unsigned compare
// would then read as billions in flight and wedge every later fence for good.
static inline uint32_t ppa_inflight(void) {
    int32_t d = (int32_t)(s_submitted - s_done);
    return d > 0 ? (uint32_t)d : 0;
}

// Wait until at most `keep` transactions remain. False = it gave up.
//
// Every fence in this module goes through here, because a completion that never
// fires would otherwise park the frame loop forever. Giving up cannot
// raise -- a fence runs where a throw would take the desktop down -- so
// s_timeouts is the only place such a failure is ever visible.
static bool inflight_at_most(const void *keep) {
    return ppa_inflight() <= *(const uint32_t *)keep;
}

static bool ppa_wait(uint32_t keep) {
    if (ppa_inflight() <= keep) {
        return true;
    }
    if (!fence_park(inflight_at_most, &keep, esp_timer_get_time() + PPA_FENCE_TIMEOUT_US)) {
        s_timeouts++;
        // Counters bankrupt, rather than leave a phantom in flight that
        // every LATER fence waits out too. Safe only because a failed
        // fence's caller always bails instead of reusing the buffer it
        // waited on -- a new caller that reuses it breaks this.
        s_done = s_submitted;
        return false;
    }
    return true;
}

// -- a picture through a table of colours (moy_table.h) -------------------------------
//
// The blend engine reads 8-bit pixels through a table of its own (the
// `p4_ppa_blend_l8` patch), beside the scaler and counted apart from it: a
// frame's fence on its own scaled picture never waits for a wallpaper's.

static ppa_client_handle_t s_blend = NULL;
static volatile uint32_t s_table_sub = 0;
static volatile uint32_t s_table_done = 0;

static bool table_landed(const void *arg) {
    (void)arg;
    return (int32_t)(s_table_sub - s_table_done) <= 0;
}

// Every stroke has landed, or the fence gave up as ppa_wait's does.
static bool table_wait(void) {
    if (table_landed(NULL)) {
        return true;
    }
    if (!fence_park(table_landed, NULL, esp_timer_get_time() + PPA_FENCE_TIMEOUT_US)) {
        s_timeouts++;
        s_table_done = s_table_sub;
        return false;
    }
    return true;
}

static bool rb_task_make(void);
static bool fb_make(void);
static void table_begin(void);

// init() -> True once the SRM client is registered (idempotent). False on
// failure (no PPA / OOM), so the caller can fall back to the CPU kernel.
bool moy_ppa_k_init(void) {
    if (s_srm != NULL) {
        return true;
    }
    ppa_client_config_t cfg = {
        .oper_type = PPA_OPERATION_SRM,
        // Pending slots for TWO frames of the rotated compositor's queued ops
        // (a drag frame is a stamp, up to six stale copies, three rects and
        // the strip, and the frame before it may still be flying at submit).
        // A full queue does NOT block: the driver fails the submit outright
        // (xQueueReceive with no wait, "exceed maximum pending transactions"),
        // which this module raises and the compositor answers with a fence
        // and a blocking retry -- correct, and a meter says it happened.
        // Sprite BATCHING via the queue was measured a dead end
        // -- 64x 16x16 queued = 4.57ms vs 0.70ms for the CPU (~10x vs spr_batch);
        // per-op submit overhead dwarfs a tiny blit. The PPA is a SCALE
        // accelerator (the upscale composite), not a sprite compositor.
        .max_pending_trans_num = 24,
    };
    esp_err_t err = ppa_register_client(&cfg, &s_srm);
    if (err != ESP_OK) {
        s_srm = NULL;
        return false;
    }
    if (s_submit_lock == NULL) {
        s_submit_lock = xSemaphoreCreateMutex();
    }
    if (s_fence_sem == NULL) {
        s_fence_sem = xSemaphoreCreateBinary();
    }
    ppa_event_callbacks_t cbs = { .on_trans_done = ppa_trans_done_cb };
    ppa_client_register_event_callbacks(s_srm, &cbs);
    // A separate FILL client (#155). Why a DMA fill is worth having when a DMA
    // 1:1 COPY measured a wash against the CPU: a CPU write to PSRAM goes
    // through the cache with WRITE-ALLOCATE, so the line is READ IN before it
    // is written and a "pure write" actually moves twice its bytes. The PPA
    // writes PSRAM directly, without the allocate read -- so unlike a copy,
    // where both engines move the same bytes, a fill should cost the DMA half
    // what it costs the CPU.
    ppa_client_config_t fcfg = {
        .oper_type = PPA_OPERATION_FILL,
        .max_pending_trans_num = 1,
    };
    if (ppa_register_client(&fcfg, &s_fill) != ESP_OK) {
        s_fill = NULL;            // fill unavailable; the CPU path still works
    } else {
        // the C draws' big fills too (the canvas's PPA_FILL_MIN_PX)
        moy_target_dma(ppa_target_fill, MOY_PPA_FILL_LEAST);
    }
    table_begin();
    s_submitted = 0;
    s_done = 0;
    rb_task_make();
    fb_make();
    return mp_const_true;
    return true;
}
static mp_obj_t moy_ppa_init(void) {
    return mp_obj_new_bool(moy_ppa_k_init());
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_ppa_init_obj, moy_ppa_init);

static void crisp_free_bands(void);
static void rb_free_bands(void);
static void table_end(void);

static mp_obj_t moy_ppa_deinit(void) {
    crisp_free_bands();
    rb_free_bands();
    if (s_srm != NULL) {
        ppa_unregister_client(s_srm);
        s_srm = NULL;
    }
    table_end();
    if (s_fill != NULL) {
        moy_target_dma(NULL, 0);
        ppa_unregister_client(s_fill);
        s_fill = NULL;
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_ppa_deinit_obj, moy_ppa_deinit);

// Read an optional source BLOCK -- (bx, by, bw, bh) of the sw x sh picture --
// from args[i..i+3], or the whole picture when the caller passed none.
static void srm_block(size_t n_args, const mp_obj_t *args, size_t i,
                      mp_int_t sw, mp_int_t sh, mp_int_t *b) {
    b[0] = 0;
    b[1] = 0;
    b[2] = sw;
    b[3] = sh;
    if (n_args < i + 4) {
        return;
    }
    for (int k = 0; k < 4; k++) {
        b[k] = mp_obj_get_int(args[i + k]);
    }
    if (b[0] < 0 || b[1] < 0 || b[2] <= 0 || b[3] <= 0
            || b[0] + b[2] > sw || b[1] + b[3] > sh) {
        mp_raise_ValueError(MP_ERROR_TEXT("source block"));
    }
}

// blit_scale(dst, dw, dh, dx, dy, src, sw, sh, scale[, bx, by, bw, bh])
//   Integer-upscale the sw x sh RGB565 source into dst at (dx, dy) by
//   `scale` -- the hardware sibling of moy_gfx.blit565_scale. Blocking: returns
//   after the DMA completes (the driver has synced caches), so the framebuffer
//   is ready to scan out. dst must be the full-picture buffer (dw x dh); the
//   scaled block must land inside it (no clip). The source is the whole
//   picture, or its (bx, by, bw, bh) block: a compiled cart's view of its
//   frame, or a rect the console painted over one, read where it sits.
// The scale itself, shared by the binding and the kernel's C callers.
static esp_err_t srm_do(void *dbuf, size_t dlen, mp_int_t dw, mp_int_t dh, mp_int_t dx,
                        mp_int_t dy, const void *sbuf, mp_int_t sw, mp_int_t sh,
                        mp_int_t s16, const mp_int_t blk[4], ppa_trans_mode_t mode) {
    // The out picture is the ROWS the scaled block lands on, not the whole
    // framebuffer -- the same scoping rotate()/rotate_scale() do. The driver's
    // own invalidate is ALREADY row-scoped (ppa_srm.c syncs an "out_buffer
    // extended window" of pic_w * block_h from block_offset_y, not the buffer),
    // so the only whole-picture cache walk left per submit was the writeback
    // below: the entire framebuffer, per game composite and per drag stamp, for
    // a block that is a fraction of it. Rows OUTSIDE the block keep their dirty
    // CPU lines -- nothing invalidates them -- and moy_dsi.show() msyncs the
    // whole framebuffer before the scan-out switch, so they still reach memory.
    // The driver rejects an out buffer whose ADDRESS or SIZE is not cache-line
    // aligned, so the span is widened to whole lines (moy_ppa_lines.h), and a
    // picture that does not start on one keeps the whole buffer.
    mp_int_t ow = blk[2] * s16 / 16, oh = blk[3] * s16 / 16;
    uint8_t *out = (uint8_t *)dbuf;
    size_t out_len = dlen;
    mp_int_t out_h = dh, out_y = dy;
    if (dw > 0 && dh > 0 && dx >= 0 && dy >= 0
            && dx + ow <= dw && dy + oh <= dh
            && (mp_int_t)dlen >= dw * dh * 2
            && (((uintptr_t)dbuf | (size_t)(dw * dh * 2)) & MOY_CACHE_MASK) == 0) {
        int32_t r0 = (int32_t)dy, r1 = (int32_t)(dy + oh);
        moy_line_span(moy_line_rows((int32_t)dw, MOY_CACHE_LINE), (int32_t)dh, &r0, &r1);
        out = (uint8_t *)dbuf + (size_t)r0 * (size_t)dw * 2u;
        out_len = (size_t)(r1 - r0) * (size_t)dw * 2u;
        out_h = r1 - r0;
        out_y = dy - r0;
    }

    ppa_srm_oper_config_t op = {
        .in = {
            .buffer = sbuf,
            .pic_w = (uint32_t)sw,
            .pic_h = (uint32_t)sh,
            .block_w = (uint32_t)blk[2],
            .block_h = (uint32_t)blk[3],
            .block_offset_x = (uint32_t)blk[0],
            .block_offset_y = (uint32_t)blk[1],
            .srm_cm = PPA_SRM_COLOR_MODE_RGB565,
        },
        .out = {
            .buffer = out,
            .buffer_size = (uint32_t)out_len,
            .pic_w = (uint32_t)dw,
            .pic_h = (uint32_t)out_h,
            .block_offset_x = (uint32_t)dx,
            .block_offset_y = (uint32_t)out_y,
            .srm_cm = PPA_SRM_COLOR_MODE_RGB565,
        },
        .rotation_angle = PPA_SRM_ROTATION_ANGLE_0,
        .scale_x = (float)s16 / 16.0f,
        .scale_y = (float)s16 / 16.0f,
        .mirror_x = false,
        .mirror_y = false,
        // Both source and destination are canonical little-endian RGB565 (the
        // moy_dsi PAL565_WIRE order), so no swap -- pass the bytes through.
        .rgb_swap = false,
        .byte_swap = false,
        .alpha_update_mode = PPA_ALPHA_NO_CHANGE,
        .mode = mode,
    };
    // WRITE BACK the destination's dirty CPU cache lines BEFORE submitting: the
    // IDF driver INVALIDATES the out window at submit, which otherwise DISCARDS
    // every not-yet-flushed CPU write of the current frame that falls in it
    // (glass-confirmed 2026-07-10: drag frames draw strips/chrome/bar/cursor by
    // CPU and then kick the deferred window stamp -- those writes vanished and
    // the pixels reverted two frames, leaving speed-scaled desktop trails). The
    // quiet-game composite never hit this because nothing else CPU-draws on
    // those frames. Scoped to the block's rows, which is exactly what the
    // driver invalidates (see the out picture above).
    esp_err_t err = esp_cache_msync(out, out_len,
                                    ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_UNALIGNED);
    if (err != ESP_OK) {
        return err;
    }
    s_submitted++;
    err = ppa_submit_srm(&op);
    if (err != ESP_OK) {
        s_submitted--;   // no transaction queued -> no done callback will fire
    }
    return err;
}

// The kernel's scale (a run in the loop's foreground, native/moy_play): the
// whole `src` picture, scaled by `s16` sixteenths (the engine's step), into
// `dst` at (dx, dy), blocking and
// bilinear (the PPA's scaler). 0, or the driver's error; MOY_PPA_K_OFF before
// init.
int moy_ppa_k_scale(uint16_t *dst, int dw, int dh, int dx, int dy, const uint16_t *src,
                    int sw, int sh, int s16) {
    if (s_srm == NULL) {
        return MOY_PPA_K_OFF;
    }
    mp_int_t blk[4] = {0, 0, sw, sh};
    return (int)srm_do(dst, (size_t)dw * (size_t)dh * 2u, dw, dh, dx, dy, src, sw, sh,
                       s16 < 1 ? 16 : s16, blk, PPA_TRANS_MODE_BLOCKING);
}

static mp_obj_t srm_blit(size_t n_args, const mp_obj_t *args, ppa_trans_mode_t mode) {
    if (s_srm == NULL) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("moy_ppa not init"));
    }
    mp_buffer_info_t dst, src;
    mp_get_buffer_raise(args[0], &dst, MP_BUFFER_WRITE);
    mp_int_t dw = mp_obj_get_int(args[1]);
    mp_int_t dh = mp_obj_get_int(args[2]);
    mp_int_t dx = mp_obj_get_int(args[3]);
    mp_int_t dy = mp_obj_get_int(args[4]);
    mp_get_buffer_raise(args[5], &src, MP_BUFFER_READ);
    mp_int_t sw = mp_obj_get_int(args[6]);
    mp_int_t sh = mp_obj_get_int(args[7]);
    // a whole scale, or a fraction of whole sixteenths (a float)
    mp_int_t s16 = mp_obj_is_float(args[8]) ? (mp_int_t)(mp_obj_get_float(args[8]) * 16)
                                            : mp_obj_get_int(args[8]) * 16;
    if (s16 < 1) {
        s16 = 16;
    }
    mp_int_t blk[4];
    srm_block(n_args, args, 9, sw, sh, blk);
    if ((mp_int_t)src.len < sw * sh * 2) {
        mp_raise_ValueError(MP_ERROR_TEXT("source picture"));
    }

    esp_err_t err = srm_do(dst.buf, dst.len, dw, dh, dx, dy, src.buf, sw, sh, s16, blk,
                           mode);
    if (err != ESP_OK) {
        mp_raise_msg_varg(&mp_type_OSError,
                          MP_ERROR_TEXT("ppa srm failed: %d"), (int)err);
    }
    return mp_const_none;
}

// rotate(dst, dw, dh, dx, dy, src, sw, sh, sx, sy, w, h, angle[, nb[, wb]])
//   Copy the w x h block at (sx, sy) of the sw x sh RGB565 source into dst
//   (dw x dh) at (dx, dy), ROTATED by `angle` degrees counter-clockwise (0,
//   90, 180, 270 -- the PPA's own convention) at 1:1 scale. The output block
//   is h x w for 90/270 and (dx, dy) is its top-left. Blocking unless `nb`
//   is true, when it is queued and returns at once (the caller fences with
//   wait()/sync() before touching either buffer). `wb` (default true) writes
//   the destination rows' CPU cache back before the submit; see the msync
//   below for when a caller may drop it. The landscape
//   console on a portrait DSI panel (the Guition P4, device/dsi_panel.py's
//   RotatedCompositor) is the consumer: the whole paint buffer per full
//   frame, one game rect per quiet frame, and angle 0 to bring a ping-pong
//   framebuffer up to date from its sibling.
static mp_obj_t moy_ppa_rotate(size_t n_args, const mp_obj_t *args) {
    if (s_srm == NULL) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("moy_ppa not init"));
    }
    mp_buffer_info_t dst, src;
    mp_get_buffer_raise(args[0], &dst, MP_BUFFER_WRITE);
    mp_int_t dw = mp_obj_get_int(args[1]);
    mp_int_t dh = mp_obj_get_int(args[2]);
    mp_int_t dx = mp_obj_get_int(args[3]);
    mp_int_t dy = mp_obj_get_int(args[4]);
    mp_get_buffer_raise(args[5], &src, MP_BUFFER_READ);
    mp_int_t sw = mp_obj_get_int(args[6]);
    mp_int_t sh = mp_obj_get_int(args[7]);
    mp_int_t sx = mp_obj_get_int(args[8]);
    mp_int_t sy = mp_obj_get_int(args[9]);
    mp_int_t w = mp_obj_get_int(args[10]);
    mp_int_t h = mp_obj_get_int(args[11]);
    mp_int_t angle = mp_obj_get_int(args[12]);
    bool nb = n_args > 13 && mp_obj_is_true(args[13]);
    bool wb = n_args <= 14 || mp_obj_is_true(args[14]);
    ppa_srm_rotation_angle_t rot;
    switch (angle) {
        case 0: rot = PPA_SRM_ROTATION_ANGLE_0; break;
        case 90: rot = PPA_SRM_ROTATION_ANGLE_90; break;
        case 180: rot = PPA_SRM_ROTATION_ANGLE_180; break;
        case 270: rot = PPA_SRM_ROTATION_ANGLE_270; break;
        default:
            mp_raise_ValueError(MP_ERROR_TEXT("angle 0/90/180/270"));
    }
    if (w <= 0 || h <= 0 || sx < 0 || sy < 0 || sx + w > sw || sy + h > sh
            || dx < 0 || dy < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("rotate block"));
    }
    mp_int_t ow = (angle == 90 || angle == 270) ? h : w;
    mp_int_t oh = (angle == 90 || angle == 270) ? w : h;
    if (dx + ow > dw || dy + oh > dh || (mp_int_t)dst.len < dw * dh * 2) {
        mp_raise_ValueError(MP_ERROR_TEXT("rotate dst block"));
    }
    // The out picture is the ROWS the block lands on, not the whole dst: the
    // driver writes back and invalidates the whole out picture per submit,
    // and so does the msync below, so a 2MB scan buffer cost ~2MB of cache
    // walking per op whatever the block, widened to whole cache lines
    // (moy_ppa_lines.h).
    int32_t r0 = (int32_t)dy, r1 = (int32_t)(dy + oh);
    moy_line_span(moy_line_rows((int32_t)dw, MOY_CACHE_LINE), (int32_t)dh, &r0, &r1);
    uint8_t *rows = (uint8_t *)dst.buf + (size_t)r0 * (size_t)dw * 2;
    size_t rows_len = (size_t)(r1 - r0) * (size_t)dw * 2;
    wb |= r1 - r0 != oh;                        // rows this op does not write
    ppa_srm_oper_config_t op = {
        .in = {
            .buffer = src.buf,
            .pic_w = (uint32_t)sw,
            .pic_h = (uint32_t)sh,
            .block_w = (uint32_t)w,
            .block_h = (uint32_t)h,
            .block_offset_x = (uint32_t)sx,
            .block_offset_y = (uint32_t)sy,
            .srm_cm = PPA_SRM_COLOR_MODE_RGB565,
        },
        .out = {
            .buffer = rows,
            .buffer_size = (uint32_t)rows_len,
            .pic_w = (uint32_t)dw,
            .pic_h = (uint32_t)(r1 - r0),
            .block_offset_x = (uint32_t)dx,
            .block_offset_y = (uint32_t)(dy - r0),
            .srm_cm = PPA_SRM_COLOR_MODE_RGB565,
        },
        .rotation_angle = rot,
        .scale_x = 1.0f,
        .scale_y = 1.0f,
        .mirror_x = false,
        .mirror_y = false,
        .rgb_swap = false,
        .byte_swap = false,
        .alpha_update_mode = PPA_ALPHA_NO_CHANGE,
        .mode = nb ? PPA_TRANS_MODE_NON_BLOCKING : PPA_TRANS_MODE_BLOCKING,
    };
    // The same dst writeback srm_blit does (the driver invalidates the out
    // rows at submit, which DISCARDS a dirty CPU line there); the driver
    // writes back the in block itself.
    //
    // `wb` false skips it, and a caller may say so ONLY for a destination the
    // CPU never writes -- the rotated compositor's scan buffers (CPU-filled
    // once at init, and moy_dsi.show() msyncs the whole buffer at every
    // present) and its game-copy scratch (written by this engine alone). The
    // invalidate is what makes that safe rather than merely likely: it also
    // drops any dirty line a previous owner of the memory left behind, so
    // nothing can evict over the DMA's pixels afterwards. It must NOT be
    // skipped for a CPU-painted destination -- the paint buffer the drag
    // stamp lands in -- or that frame's chrome is discarded (the 2026-07-10
    // desktop trails this msync was added for).
    esp_err_t err = ESP_OK;
    if (wb) {
        err = esp_cache_msync(rows, rows_len,
                              ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_UNALIGNED);
    }
    if (err == ESP_OK) {
        s_submitted++;
        err = ppa_submit_srm(&op);
        if (err != ESP_OK) {
            s_submitted--;
        }
    }
    if (err != ESP_OK) {
        mp_raise_msg_varg(&mp_type_OSError,
                          MP_ERROR_TEXT("ppa rotate failed: %d"), (int)err);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_ppa_rotate_obj, 13, 15, moy_ppa_rotate);

// rotate_bounce(dst, dw, dh, dx, dy, src, sw, sh, sx, sy, w, h, angle[, nb])
//   rotate() with the SOURCE bounced through internal SRAM, off the CPU: a
//   worker task on the other core has the AXI GDMA copy the block's rows a
//   band at a time into one of two SRAM bands while the engine rotates the
//   previous band from the other. Returns the number of engine transactions
//   the job will submit (the caller's op count for its fences -- they are
//   counted as submitted HERE, so wait()/done()/sync() see the job's work
//   before the worker has started it), 0 when the queue is full this once,
//   or -1 when the pipeline is not to be had (the caller uses rotate()).
//
//   Why: the SRM engine reads PSRAM at ~40MB/s and internal SRAM at ~4x
//   that, while it writes PSRAM at ~140MB/s and the AXI GDMA reads PSRAM
//   into SRAM at ~130MB/s -- measured on the Guition P4 (2026-09-09): a
//   1092x559 block rotated from the paint buffer took 29ms of engine time,
//   and the rotated compositor's damage frames (a drag, a scroll, a
//   keystroke) were bound by it. The first cut copied the bands with the
//   CPU inside the call and made the frame SLOWER (a scroll 18 -> 29ms): the
//   engine's time used to overlap the next frame's draw, and a synchronous
//   copy took that overlap away. So the copy is DMA and the driver is a
//   task; the calling frame pays one cache writeback of the block's rows
//   and an enqueue.
//
//   The copy takes FULL ROWS of the source (the engine then reads its block
//   at an x offset inside the band): a per-row DMA transfer costs ~80us of
//   setup against ~15us of transfer, so rows are moved as one contiguous
//   span. A job is fenced behind every transaction submitted before it
//   (the drag stamp writes the very rows it reads), the source is written
//   back from the CPU cache at enqueue, and `dst` is a PPA-owned buffer
//   (the scan buffers): no destination writeback, exactly rotate()'s
//   wb=False. Two bands of RB_BAND_BYTES of internal SRAM, allocated on
//   first use and released with the crisp bands; a refusal latches.
#define RB_BAND_BYTES (40 * 1024)
#define RB_QUEUE_LEN 8

// A job is a bounced rotate (RB_BANDS) or a copy_scale (RB_COPY_SCALE):
// `src` copied whole into `scr` by the GDMA, then `scr` rotate-scaled by
// `scale` into dst at (dx, dy).
enum { RB_BANDS = 0, RB_COPY_SCALE = 1 };

typedef struct {
    uint8_t *dst;
    int32_t dw, dh, dx, dy;
    const uint8_t *src;
    int32_t sw, sh, sx, sy, w, h;
    int32_t angle;
    int32_t band_rows;
    int32_t nbands;
    uint32_t fence;      // s_submitted before this job: what must land first
    int32_t kind;
    uint8_t *scr;        // RB_COPY_SCALE: the copy's destination, sw x h
    int32_t scale;
    uint32_t span, off;  // ...or `span` bytes of it, the picture `off` in (0: sw x h)
    int32_t s16x, s16y;  // ...scaled by these sixteenths (0: by `scale`)
} rb_job_t;

static uint8_t *s_rb[2] = { NULL, NULL };
static volatile bool s_rb_busy[2] = { false, false };   // a band still feeding a rotate
static bool s_rb_failed = false;
static QueueHandle_t s_rb_q = NULL;
static SemaphoreHandle_t s_rb_dma_sem = NULL;
static TaskHandle_t s_rb_task = NULL;
static volatile uint32_t s_rb_fallbacks = 0;             // bands the CPU copied
// The pipeline's own meters: where a wait gave up, and how many completions
// carried a band flag. A pipeline that KEEPS stalling disables itself
// (rotate_bounce answers -1 while s_rb_stalls exceeds RB_MAX_STALLS) rather
// than turning the desk into a slideshow of fence timeouts; a job that runs
// clean pays a stall back, so the handful a first boot's flash writes cost
// (a non-IRAM completion ISR waits out a flash op) does not retire it for
// the session -- measured 5 at boot on the Guition P4, 2026-09-09, and none
// after.
static volatile uint32_t s_rb_t_fence = 0, s_rb_t_flag = 0, s_rb_t_dma = 0, s_rb_t_submit = 0;
static volatile uint32_t s_rb_stalls = 0;
#define RB_MAX_STALLS 4
static async_memcpy_handle_t s_mcp = NULL;
static bool s_mcp_dead = false;

static bool rb_dma_done_cb(async_memcpy_handle_t h, async_memcpy_event_t *e, void *arg) {
    (void)h; (void)e; (void)arg;
    BaseType_t hp = pdFALSE;
    xSemaphoreGiveFromISR(s_rb_dma_sem, &hp);
    return hp == pdTRUE;
}

static bool rb_dma_install(void) {
    if (s_mcp != NULL) {
        return true;
    }
    if (s_mcp_dead) {
        return false;
    }
    // The AXI engine: the AHB one the generic installer picks cannot reach
    // PSRAM on this chip.
    async_memcpy_config_t cfg = ASYNC_MEMCPY_DEFAULT_CONFIG();
    // Each transaction keeps its last copy's descriptors in internal SRAM, 32
    // bytes for 4 KB copied. Three are the most in use at once: snap's copy,
    // the worker's, and one whose callback has run and which the driver has
    // not taken back yet.
    cfg.backlog = 3;
    cfg.dma_burst_size = 64;
    if (esp_async_memcpy_install_gdma_axi(&cfg, &s_mcp) != ESP_OK) {
        s_mcp = NULL;
        s_mcp_dead = true;
        return false;
    }
    return true;
}

static void rb_free_bands(void) {
    // A queued job would read a freed band: drain the worker first.
    int64_t deadline = esp_timer_get_time() + PPA_FENCE_TIMEOUT_US;
    while (s_rb_pending > 0 && esp_timer_get_time() < deadline) {
        vTaskDelay(1);
    }
    ppa_wait(0);
    for (int i = 0; i < 2; i++) {
        if (s_rb[i] != NULL) {
            heap_caps_free(s_rb[i]);
            s_rb[i] = NULL;
        }
        s_rb_busy[i] = false;
    }
    s_rb_failed = false;
}

static void rb_worker(void *arg);

// The worker and its queue, made at the boot (moy_ppa_init): the task's
// control block is internal SRAM kept to the reboot, and made by a session's
// first frame it parts the free space there. A failure latches for the session.
static bool s_rb_task_dead = false;

static bool rb_task_make(void) {
    if (s_rb_task_dead) {
        return false;
    }
    if (s_rb_q == NULL) {
        // in PSRAM as the worker's stack is (moy_tasks.h): only tasks touch it
        s_rb_q = xQueueCreateWithCaps(RB_QUEUE_LEN, sizeof(rb_job_t),
                                      MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        static StaticSemaphore_t dma, ppa;      // no heap block made in mid session
        s_rb_dma_sem = xSemaphoreCreateBinaryStatic(&dma);
        // BINARY, not counting: a completion the worker was not waiting for
        // must not bank a wake-up, or a backlog of them makes every later
        // wait return at once -- the first cut counted tries, saw twenty
        // instant returns as a timeout, ran ahead until the engine queue was
        // full and then slept a 10ms tick per refused submit (2026-09-09).
        s_rb_ppa_sem = xSemaphoreCreateBinaryStatic(&ppa);
        if (s_rb_q == NULL) {
            s_rb_task_dead = true;
            return false;
        }
    }
    if (s_rb_task == NULL) {
        if (!moy_task_spawn(MOY_TASK_BOUNCE, rb_worker, NULL, &s_rb_task)) {
            s_rb_task = NULL;
            s_rb_task_dead = true;
            return false;
        }
    }
    return true;
}

// ...and the GDMA, which copy_scale needs without the bands.
static bool rb_task_setup(void) {
    if (!rb_task_make()) {
        return false;
    }
    rb_dma_install();                                 // absent -> CPU copies, still off the frame
    return true;
}

static bool rb_setup(void) {
    if (s_rb_failed) {
        return false;
    }
    for (int i = 0; i < 2; i++) {
        if (s_rb[i] == NULL) {
            s_rb[i] = heap_caps_aligned_alloc(
                64, RB_BAND_BYTES, MALLOC_CAP_INTERNAL | MALLOC_CAP_DMA);
            if (s_rb[i] == NULL) {
                rb_free_bands();
                s_rb_failed = true;                   // latch: never re-probe per frame
                return false;
            }
        }
    }
    return rb_task_setup();
}

// Wait for the ISR-cleared flag / the fence count, waking on completions,
// by DEADLINE: a wake-up that arrives for another band just re-checks.
#define RB_WAIT_US 500000
// A wait's take blocks for at least one tick, the bound on a lost wake: the
// completion ISR gives the semaphore while a job runs, so the worker wakes
// on the completion, not the tick. The worker runs above the VM on the VM's
// core, so a take of 0 ticks, which returns at once, spins it there and the
// console stops until the engine reaches the fence; pdMS_TO_TICKS(5) is 0 at
// the boards' 100 Hz tick.
#define RB_WAKE_TICKS 1

static bool rb_wait_flag(volatile bool *flag) {
    int64_t deadline = esp_timer_get_time() + RB_WAIT_US;
    while (*flag) {
        if (esp_timer_get_time() > deadline) {
            return false;                             // a completion that never came
        }
        xSemaphoreTake(s_rb_ppa_sem, RB_WAKE_TICKS);
    }
    return true;
}

static bool rb_wait_fence(uint32_t fence) {
    int64_t deadline = esp_timer_get_time() + RB_WAIT_US;
    while ((int32_t)(s_done - fence) < 0) {
        if (esp_timer_get_time() > deadline) {
            return false;
        }
        xSemaphoreTake(s_rb_ppa_sem, RB_WAKE_TICKS);
    }
    return true;
}

static ppa_srm_rotation_angle_t rb_angle(int32_t angle) {
    return angle == 90 ? PPA_SRM_ROTATION_ANGLE_90
           : angle == 180 ? PPA_SRM_ROTATION_ANGLE_180
           : angle == 270 ? PPA_SRM_ROTATION_ANGLE_270 : PPA_SRM_ROTATION_ANGLE_0;
}

// Submit a transaction counted as submitted at enqueue: a full engine queue
// drains at completion rate, so wait for one; one never submitted is retired
// so no fence waits on it.
static void rb_submit(ppa_srm_oper_config_t *op, volatile bool *busy) {
    esp_err_t err = ppa_submit_srm(op);
    if (err != ESP_OK) {
        int64_t deadline = esp_timer_get_time() + RB_WAIT_US;
        while (err != ESP_OK && esp_timer_get_time() < deadline) {
            xSemaphoreTake(s_rb_ppa_sem, RB_WAKE_TICKS);
            err = ppa_submit_srm(op);
        }
    }
    if (err != ESP_OK) {
        if (busy != NULL) {
            *busy = false;
        }
        __atomic_fetch_add(&s_done, 1, __ATOMIC_RELAXED);
        fence_wake();
        s_timeouts++;
        s_rb_t_submit++;
    }
}

// snap_stats()'s counts: a frame's snapshot by the GDMA, and by the CPU. The
// kernel's frame job (moy_ppa_k_copy_scale) is a snapshot as snap()'s is.
static uint32_t s_snaps, s_snaps_sync;

// The rows a CPU copy reads for the engine that did not: this core's cache may
// hold them from an earlier job, so what it holds goes. Written back first: the
// span is rounded out to whole lines, whose ends are other blocks' too.
static bool rb_src_fresh(const uint8_t *src, size_t n) {
    return esp_cache_msync((void *)src, n, ESP_CACHE_MSYNC_FLAG_DIR_C2M
                           | ESP_CACHE_MSYNC_FLAG_INVALIDATE) == ESP_OK;
}

// RB_COPY_SCALE: the copy, then the scale from it. The copy's transaction is
// retired once the scale is in the engine's queue, so a wait(1) behind the
// job returns when the source may be written again, and nothing the caller
// submits after that lands in the engine ahead of the scale.
static void rb_copy_scale(const rb_job_t *job) {
    size_t n = job->span != 0u ? job->span : (size_t)job->sw * (size_t)job->h * 2u;
    bool copied = false;
    if (s_mcp != NULL
            && esp_async_memcpy(s_mcp, job->scr, (void *)job->src, n,
                                rb_dma_done_cb, NULL) == ESP_OK) {
        copied = xSemaphoreTake(s_rb_dma_sem, pdMS_TO_TICKS(100)) == pdTRUE;
        if (!copied) {
            s_timeouts++;
            s_rb_t_dma++;
            s_rb_stalls++;
        }
    }
    if (!copied) {
        // As a band's, and the engine reads the copy from memory.
        if (!rb_src_fresh(job->src, n)) {
            s_rb_stalls++;
        }
        memcpy(job->scr, job->src, n);
        if (esp_cache_msync(job->scr, n, ESP_CACHE_MSYNC_FLAG_DIR_C2M
                            | ESP_CACHE_MSYNC_FLAG_INVALIDATE) != ESP_OK) {
            s_rb_stalls++;
        }
        s_rb_fallbacks++;
    }
    if (job->span != 0u) {
        if (copied) {
            s_snaps++;
        } else {
            s_snaps_sync++;
        }
    }
    bool turned = job->angle == 90 || job->angle == 270;
    int32_t oh = job->s16y != 0 ? job->h * job->s16y / 16
                                : (turned ? job->sw : job->h) * job->scale;
    ppa_srm_oper_config_t op = {
        .in = {
            .buffer = job->scr + job->off,
            .pic_w = (uint32_t)job->sw,
            .pic_h = (uint32_t)job->h,
            .block_w = (uint32_t)job->sw,
            .block_h = (uint32_t)job->h,
            .block_offset_x = 0,
            .block_offset_y = 0,
            .srm_cm = PPA_SRM_COLOR_MODE_RGB565,
        },
        .out = {
            .buffer = job->dst + (size_t)job->dy * (size_t)job->dw * 2u,   // see rotate()
            .buffer_size = (uint32_t)((size_t)oh * (size_t)job->dw * 2u),
            .pic_w = (uint32_t)job->dw,
            .pic_h = (uint32_t)oh,
            .block_offset_x = (uint32_t)job->dx,
            .block_offset_y = 0,
            .srm_cm = PPA_SRM_COLOR_MODE_RGB565,
        },
        .rotation_angle = rb_angle(job->angle),
        .scale_x = job->s16x != 0 ? (float)job->s16x / 16.0f : (float)job->scale,
        .scale_y = job->s16y != 0 ? (float)job->s16y / 16.0f : (float)job->scale,
        .mirror_x = false,
        .mirror_y = false,
        .rgb_swap = false,
        .byte_swap = false,
        .alpha_update_mode = PPA_ALPHA_NO_CHANGE,
        .mode = PPA_TRANS_MODE_NON_BLOCKING,
    };
    rb_submit(&op, NULL);
    __atomic_fetch_add(&s_done, 1, __ATOMIC_RELAXED);    // the copy's transaction
    fence_wake();
}

static void rb_worker(void *arg) {
    (void)arg;
    rb_job_t job;
    for (;;) {
        if (xQueueReceive(s_rb_q, &job, portMAX_DELAY) != pdTRUE) {
            continue;
        }
        uint32_t stalls_before = s_rb_stalls;
        // Everything submitted before this job lands first: the drag stamp
        // writes the paint-buffer rows this job is about to read.
        if (!rb_wait_fence(job.fence)) {
            s_timeouts++;
            s_rb_t_fence++;
            s_rb_stalls++;
        }
        if (job.kind == RB_COPY_SCALE) {
            rb_copy_scale(&job);
        }
        size_t sstride = (size_t)job.sw * 2u;
        ppa_srm_rotation_angle_t rot = rb_angle(job.angle);
        int32_t lines = moy_line_rows(job.sw, MOY_CACHE_LINE);
        for (int32_t i = 0, y0 = 0; job.kind == RB_BANDS && y0 < job.h;
             i++, y0 += job.band_rows) {
            int32_t bh = job.h - y0 < job.band_rows ? job.h - y0 : job.band_rows;
            if (bh < job.band_rows && job.h >= job.band_rows) {
                // NEVER A SLIVER: the last band overlaps the previous one so
                // it is a whole band too (the same rows rotated twice are
                // the same pixels). A 7-row tail -- a 7px-wide rotated
                // output block -- never completed in the engine: the 487-row
                // Settings window wedged every transaction behind it, the
                // same (1 fence, 23 flag, 9 submit) timeouts on every build,
                // while 800-, 559- and 201-row blocks ran clean (2026-09-09).
                y0 = job.h - job.band_rows;
                bh = job.band_rows;
            }
            int k = i & 1;
            uint8_t *band = s_rb[k];
            // The rotate that last read this band must be done with it.
            if (!rb_wait_flag(&s_rb_busy[k])) {
                s_rb_busy[k] = false;
                s_timeouts++;
                s_rb_t_flag++;
                s_rb_stalls++;
            }
            // The rows as whole lines, the band's block inside them.
            int32_t r0 = job.sy + y0, r1 = r0 + bh;
            moy_line_span(lines, job.sh, &r0, &r1);
            const uint8_t *from = job.src + (size_t)r0 * sstride;
            size_t n = (size_t)(r1 - r0) * sstride;
            bool copied = false;
            if (s_mcp != NULL
                    && esp_async_memcpy(s_mcp, band, (void *)from, n,
                                        rb_dma_done_cb, NULL) == ESP_OK) {
                copied = xSemaphoreTake(s_rb_dma_sem, pdMS_TO_TICKS(100)) == pdTRUE;
                if (!copied) {
                    s_timeouts++;
                    s_rb_t_dma++;
                    s_rb_stalls++;
                }
            }
            if (!copied) {
                if (!rb_src_fresh(from, n)) {
                    s_rb_stalls++;
                }
                memcpy(band, from, n);
                s_rb_fallbacks++;
            }
            // Where this band's rotated image lands inside the rotated block:
            // the engine turns counter-clockwise, so for 90 the block's top
            // row becomes its LEFT column (source rows walk right), for 270
            // its RIGHT column (rows walk left), for 180 the rows reverse.
            int32_t bx, by, bhh;
            switch (job.angle) {
                case 90:  bx = job.dx + y0;                    by = job.dy;                        bhh = job.w; break;
                case 270: bx = job.dx + (job.h - y0 - bh);     by = job.dy;                        bhh = job.w; break;
                case 180: bx = job.dx;                         by = job.dy + (job.h - y0 - bh);    bhh = bh;    break;
                default:  bx = job.dx;                         by = job.dy + y0;                   bhh = bh;    break;
            }
            uint8_t *rows = job.dst + (size_t)by * (size_t)job.dw * 2u;
            size_t rows_len = (size_t)bhh * (size_t)job.dw * 2u;
            s_rb_busy[k] = true;
            ppa_srm_oper_config_t op = {
                .in = {
                    .buffer = band,
                    .pic_w = (uint32_t)job.sw,
                    .pic_h = (uint32_t)(r1 - r0),
                    .block_w = (uint32_t)job.w,
                    .block_h = (uint32_t)bh,
                    .block_offset_x = (uint32_t)job.sx,
                    .block_offset_y = (uint32_t)(job.sy + y0 - r0),
                    .srm_cm = PPA_SRM_COLOR_MODE_RGB565,
                },
                .out = {
                    .buffer = rows,
                    .buffer_size = (uint32_t)rows_len,
                    .pic_w = (uint32_t)job.dw,
                    .pic_h = (uint32_t)bhh,
                    .block_offset_x = (uint32_t)bx,
                    .block_offset_y = 0,
                    .srm_cm = PPA_SRM_COLOR_MODE_RGB565,
                },
                .rotation_angle = rot,
                .scale_x = 1.0f,
                .scale_y = 1.0f,
                .mirror_x = false,
                .mirror_y = false,
                .rgb_swap = false,
                .byte_swap = false,
                .alpha_update_mode = PPA_ALPHA_NO_CHANGE,
                .mode = PPA_TRANS_MODE_NON_BLOCKING,
                .user_data = (void *)&s_rb_busy[k],
            };
            rb_submit(&op, &s_rb_busy[k]);
        }
        if (s_rb_stalls > 0 && s_rb_stalls == stalls_before) {
            s_rb_stalls--;                            // a clean job pays one back
        }
        __atomic_fetch_sub(&s_rb_pending, 1, __ATOMIC_RELAXED);
    }
}

static mp_obj_t moy_ppa_rotate_bounce(size_t n_args, const mp_obj_t *args) {
    if (s_srm == NULL) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("moy_ppa not init"));
    }
    mp_buffer_info_t dst, src;
    mp_get_buffer_raise(args[0], &dst, MP_BUFFER_WRITE);
    mp_int_t dw = mp_obj_get_int(args[1]);
    mp_int_t dh = mp_obj_get_int(args[2]);
    mp_int_t dx = mp_obj_get_int(args[3]);
    mp_int_t dy = mp_obj_get_int(args[4]);
    mp_get_buffer_raise(args[5], &src, MP_BUFFER_READ);
    mp_int_t sw = mp_obj_get_int(args[6]);
    mp_int_t sh = mp_obj_get_int(args[7]);
    mp_int_t sx = mp_obj_get_int(args[8]);
    mp_int_t sy = mp_obj_get_int(args[9]);
    mp_int_t w = mp_obj_get_int(args[10]);
    mp_int_t h = mp_obj_get_int(args[11]);
    mp_int_t angle = mp_obj_get_int(args[12]);
    bool nb = n_args > 13 && mp_obj_is_true(args[13]);
    if (angle != 0 && angle != 90 && angle != 180 && angle != 270) {
        mp_raise_ValueError(MP_ERROR_TEXT("angle 0/90/180/270"));
    }
    if (w <= 0 || h <= 0 || sx < 0 || sy < 0 || sx + w > sw || sy + h > sh
            || dx < 0 || dy < 0 || (mp_int_t)src.len < sw * sh * 2) {
        mp_raise_ValueError(MP_ERROR_TEXT("rotate block"));
    }
    bool turned = (angle == 90 || angle == 270);
    mp_int_t ow = turned ? h : w;
    mp_int_t oh = turned ? w : h;
    if (dx + ow > dw || dy + oh > dh || (mp_int_t)dst.len < dw * dh * 2) {
        mp_raise_ValueError(MP_ERROR_TEXT("rotate dst block"));
    }
    // A band is whole source rows in whole lines: the picture must be those
    // itself, and a span of them fit a band.
    // -1: this picture never bounces (the caller stops asking); 0: not this
    // time (the queue is full), rotate() it and ask again next frame.
    mp_int_t band_rows = moy_line_band((int32_t)sw, (int32_t)sy, (int32_t)h, RB_BAND_BYTES,
                                       MOY_CACHE_LINE);
    if (band_rows < 1 || (((uintptr_t)src.buf | (size_t)(sw * sh * 2)) & MOY_CACHE_MASK) != 0
            || !rb_setup()) {
        return MP_OBJ_NEW_SMALL_INT(-1);
    }
    if (h < band_rows) {
        return MP_OBJ_NEW_SMALL_INT(0);               // a sliver: rotate() it
    }
    if (s_rb_stalls > RB_MAX_STALLS) {
        return MP_OBJ_NEW_SMALL_INT(-1);              // a stalled pipeline retires itself
    }
    if (s_rb_pending >= RB_QUEUE_LEN) {
        return MP_OBJ_NEW_SMALL_INT(0);
    }
    mp_int_t nbands = (h + band_rows - 1) / band_rows;
    // The CPU's paints of these rows reach memory before the DMA reads them.
    if (esp_cache_msync((uint8_t *)src.buf + (size_t)sy * (size_t)sw * 2u,
                        (size_t)h * (size_t)sw * 2u,
                        ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_UNALIGNED) != ESP_OK) {
        return MP_OBJ_NEW_SMALL_INT(-1);
    }
    rb_job_t job = {
        .dst = (uint8_t *)dst.buf, .dw = (int32_t)dw, .dh = (int32_t)dh,
        .dx = (int32_t)dx, .dy = (int32_t)dy,
        .src = (const uint8_t *)src.buf, .sw = (int32_t)sw, .sh = (int32_t)sh,
        .sx = (int32_t)sx, .sy = (int32_t)sy, .w = (int32_t)w, .h = (int32_t)h,
        .angle = (int32_t)angle, .band_rows = (int32_t)band_rows,
        .nbands = (int32_t)nbands,
        .fence = s_submitted,
    };
    __atomic_fetch_add(&s_rb_pending, 1, __ATOMIC_RELAXED);
    s_submitted += (uint32_t)nbands;                  // planned: the fences see them now
    if (xQueueSend(s_rb_q, &job, 0) != pdTRUE) {
        s_submitted -= (uint32_t)nbands;
        __atomic_fetch_sub(&s_rb_pending, 1, __ATOMIC_RELAXED);
        return MP_OBJ_NEW_SMALL_INT(0);
    }
    if (!nb) {
        ppa_wait(0);
    }
    return MP_OBJ_NEW_SMALL_INT(nbands);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_ppa_rotate_bounce_obj, 13, 14,
                                           moy_ppa_rotate_bounce);

// copy_scale(dst, dw, dh, dx, dy, scr, src, sw, sh, scale, angle) -> the
//   transactions it plans: rotate_scale(dst, dw, dh, dx, dy, scr, sw, sh,
//   scale, angle, True, False) from a copy of the sw x sh `src` that the
//   worker's GDMA makes into `scr` first, queued. 2 (the copy's, which lands
//   first, then the scale's, counted as submitted HERE like rotate_bounce's,
//   so wait(1) is the copy's fence); 0 when this picture or this frame does
//   not take it (an unaligned buffer, a full queue): the caller copies on the
//   engine; -1 when the pipeline is not to be had.
//
//   Why: the rotated compositor's quiet game frame copies the game canvas
//   before the cart's next tick may draw into it, so the copy is on the
//   frame's critical path beside the cart's own work, and the engine reads
//   PSRAM at a third of the AXI GDMA's rate (rotate_bounce's note). On the
//   engine, a cart whose tick filled most of its slot spent the rest waiting
//   at that fence instead of asleep (#354 has the measurements).
static mp_obj_t moy_ppa_copy_scale(size_t n_args, const mp_obj_t *args) {
    (void)n_args;
    if (s_srm == NULL) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("moy_ppa not init"));
    }
    mp_buffer_info_t dst, scr, src;
    mp_get_buffer_raise(args[0], &dst, MP_BUFFER_WRITE);
    mp_int_t dw = mp_obj_get_int(args[1]);
    mp_int_t dh = mp_obj_get_int(args[2]);
    mp_int_t dx = mp_obj_get_int(args[3]);
    mp_int_t dy = mp_obj_get_int(args[4]);
    mp_get_buffer_raise(args[5], &scr, MP_BUFFER_WRITE);
    mp_get_buffer_raise(args[6], &src, MP_BUFFER_READ);
    mp_int_t sw = mp_obj_get_int(args[7]);
    mp_int_t sh = mp_obj_get_int(args[8]);
    mp_int_t scale = mp_obj_get_int(args[9]);
    mp_int_t angle = mp_obj_get_int(args[10]);
    if (angle != 0 && angle != 90 && angle != 180 && angle != 270) {
        mp_raise_ValueError(MP_ERROR_TEXT("angle 0/90/180/270"));
    }
    size_t n = (size_t)sw * (size_t)sh * 2u;
    bool turned = (angle == 90 || angle == 270);
    mp_int_t ow = (turned ? sh : sw) * scale;
    mp_int_t oh = (turned ? sw : sh) * scale;
    if (sw <= 0 || sh <= 0 || scale < 1 || src.len < n || scr.len < n
            || dx < 0 || dy < 0 || dx + ow > dw || dy + oh > dh
            || (mp_int_t)dst.len < dw * dh * 2) {
        mp_raise_ValueError(MP_ERROR_TEXT("copy_scale block"));
    }
    // The GDMA moves whole cache lines of PSRAM.
    if ((((uintptr_t)src.buf | (uintptr_t)scr.buf | n) & MOY_CACHE_MASK) != 0) {
        return MP_OBJ_NEW_SMALL_INT(0);
    }
    if (!rb_task_setup() || s_rb_stalls > RB_MAX_STALLS) {
        return MP_OBJ_NEW_SMALL_INT(-1);
    }
    if (s_rb_pending >= RB_QUEUE_LEN) {
        return MP_OBJ_NEW_SMALL_INT(0);
    }
    // The cart's paints reach memory before the GDMA reads them, and no line
    // of `scr` this core holds is written back over the copy.
    if (esp_cache_msync(src.buf, n, ESP_CACHE_MSYNC_FLAG_DIR_C2M) != ESP_OK
            || esp_cache_msync(scr.buf, n, ESP_CACHE_MSYNC_FLAG_DIR_C2M
                               | ESP_CACHE_MSYNC_FLAG_INVALIDATE) != ESP_OK) {
        return MP_OBJ_NEW_SMALL_INT(0);
    }
    rb_job_t job = {
        .dst = (uint8_t *)dst.buf, .dw = (int32_t)dw, .dh = (int32_t)dh,
        .dx = (int32_t)dx, .dy = (int32_t)dy,
        .src = (const uint8_t *)src.buf, .sw = (int32_t)sw,
        .w = (int32_t)sw, .h = (int32_t)sh, .angle = (int32_t)angle,
        .fence = s_submitted, .kind = RB_COPY_SCALE,
        .scr = (uint8_t *)scr.buf, .scale = (int32_t)scale,
    };
    __atomic_fetch_add(&s_rb_pending, 1, __ATOMIC_RELAXED);
    s_submitted += 2u;
    if (xQueueSend(s_rb_q, &job, 0) != pdTRUE) {
        s_submitted -= 2u;
        __atomic_fetch_sub(&s_rb_pending, 1, __ATOMIC_RELAXED);
        return MP_OBJ_NEW_SMALL_INT(0);
    }
    return MP_OBJ_NEW_SMALL_INT(2);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_ppa_copy_scale_obj, 11, 11,
                                           moy_ppa_copy_scale);

// rotate_bounce_stats() -> (pending jobs, CPU-copied bands, fence timeouts,
//   band-flag timeouts, DMA timeouts, submit failures, STALLS, flagged
//   completions, busy0, busy1): rotate_bounce's own meters.
//
//   `stalls` is the retirement gate and belongs in the tuple: rotate_bounce
//   answers -1 once it passes RB_MAX_STALLS, and -1 is also what it answers
//   for a picture that can never bounce. Without this counter a pipeline that
//   RETIRED reads exactly like one that was never eligible -- the whole lever
//   gone, and nothing on the board saying so.
//
//   Named for the verb it measures, and not `bounce_stats`: that name is
//   BandedCompositor's, a different 9-tuple (the moy_flush PUMP meters), and
//   one name over two unrelated meters is a meter nobody can ask for by name.
static mp_obj_t moy_ppa_rotate_bounce_stats(void) {
    mp_obj_t t[10] = {
        mp_obj_new_int_from_uint(s_rb_pending),
        mp_obj_new_int_from_uint(s_rb_fallbacks),
        mp_obj_new_int_from_uint(s_rb_t_fence),
        mp_obj_new_int_from_uint(s_rb_t_flag),
        mp_obj_new_int_from_uint(s_rb_t_dma),
        mp_obj_new_int_from_uint(s_rb_t_submit),
        mp_obj_new_int_from_uint(s_rb_stalls),
        mp_obj_new_int_from_uint(s_rb_cb_flagged),
        mp_obj_new_bool(s_rb_busy[0]),
        mp_obj_new_bool(s_rb_busy[1]),
    };
    return mp_obj_new_tuple(10, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_ppa_rotate_bounce_stats_obj,
                                 moy_ppa_rotate_bounce_stats);

static volatile uint32_t s_mcp_done = 0;

static bool rb_dma_diag_cb(async_memcpy_handle_t h, async_memcpy_event_t *e, void *arg) {
    (void)h; (void)e; (void)arg;
    s_mcp_done++;
    return false;
}

// dma_copy(dst, dst_off, src, src_off, nbytes) -> microseconds the copy took
//   (blocking), -1 when the engine is unavailable, -2 when it refused the
//   buffers (alignment: PSRAM ends want cache-line aligned address and size).
//   A measurement verb for the bounce pipeline's copy engine.
static mp_obj_t moy_ppa_dma_copy(size_t n_args, const mp_obj_t *args) {
    (void)n_args;
    mp_buffer_info_t dst, src;
    mp_get_buffer_raise(args[0], &dst, MP_BUFFER_WRITE);
    mp_int_t doff = mp_obj_get_int(args[1]);
    mp_get_buffer_raise(args[2], &src, MP_BUFFER_READ);
    mp_int_t soff = mp_obj_get_int(args[3]);
    mp_int_t n = mp_obj_get_int(args[4]);
    if (n <= 0 || doff < 0 || soff < 0 || doff + n > (mp_int_t)dst.len
            || soff + n > (mp_int_t)src.len) {
        mp_raise_ValueError(MP_ERROR_TEXT("dma_copy span"));
    }
    if (!rb_dma_install()) {
        return MP_OBJ_NEW_SMALL_INT(-1);
    }
    uint8_t *d = (uint8_t *)dst.buf + doff;
    uint8_t *sp = (uint8_t *)src.buf + soff;
    if (esp_cache_msync(sp, (size_t)n,
                        ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_UNALIGNED) != ESP_OK) {
        return MP_OBJ_NEW_SMALL_INT(-2);
    }
    uint32_t want = s_mcp_done + 1;
    int64_t t0 = esp_timer_get_time();
    esp_err_t err = esp_async_memcpy(s_mcp, d, sp, (size_t)n, rb_dma_diag_cb, NULL);
    if (err != ESP_OK) {
        return MP_OBJ_NEW_SMALL_INT(-2);
    }
    int64_t deadline = t0 + PPA_FENCE_TIMEOUT_US;
    while ((int32_t)(s_mcp_done - want) < 0 && esp_timer_get_time() < deadline) {
    }
    int64_t t1 = esp_timer_get_time();
    if ((int32_t)(s_mcp_done - want) < 0) {
        return MP_OBJ_NEW_SMALL_INT(-3);
    }
    return mp_obj_new_int((mp_int_t)(t1 - t0));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_ppa_dma_copy_obj, 5, 5, moy_ppa_dma_copy);

// copy(dst, src, off, n[, src_off]) -> True once the n bytes at `src_off`
//   (`off` where not given) of `src` are at `off` of `dst`, moved by the AXI
//   GDMA (blocking, the GIL released): a scan buffer's whole rows out of
//   another's (moy_glass.DsiCompositor.copy_last), a band of the glass into a
//   layer as wide,
//   at about twice the CPU's memcpy between the two on glass. The CPU's view
//   of both stays true: the source's lines are written back first, the
//   destination's written back and dropped before and dropped again after,
//   so no line this core painted outlives the copy and none from before it
//   is read. False when the engine is not to be had, the span is not
//   cache-line aligned at both ends, the engine refuses it or it does not land in time:
//   the caller copies on the CPU.
//
//   The copy has an engine of its own for the call, installed and removed
//   around it: the driver builds each transfer's descriptor lists in internal
//   DMA memory and keeps them until that transaction slot is used again. It
//   goes in pieces, the next queued behind the one on its way, so the lists
//   stay short: a whole scan buffer's are 9.7 KB in the middle of internal
//   SRAM, and what another task makes for good beside them (the USB host's
//   hub, found while the desk draws its first pictures) stood behind them
//   and parted the largest free block for the session (2026-12-31).
#define COPY_PIECE (64u * 1024u)
#define COPY_AHEAD 2                    // pieces with the engine at once
static volatile int s_copy_busy;        // ...and those that have not landed
static bool s_copy_dead;
static uint32_t s_copies, s_copy_refused;

static bool copy_done_cb(async_memcpy_handle_t h, async_memcpy_event_t *e, void *arg) {
    (void)h; (void)e; (void)arg;
    __atomic_sub_fetch(&s_copy_busy, 1, __ATOMIC_RELEASE);
    return false;
}

// The copy's engine and its lists, gone. The last landing's interrupt answers
// before the driver is idle again, so a removal straight after may be refused
// once, and a refused one keeps them for good.
static void copy_uninstall(async_memcpy_handle_t mcp) {
    for (int i = 0; i < 50 && esp_async_memcpy_uninstall(mcp) != ESP_OK; i++) {
        esp_rom_delay_us(20);
    }
}

static mp_obj_t moy_ppa_copy(size_t n_args, const mp_obj_t *args) {
    mp_buffer_info_t dst, src;
    mp_get_buffer_raise(args[0], &dst, MP_BUFFER_WRITE);
    mp_get_buffer_raise(args[1], &src, MP_BUFFER_READ);
    mp_int_t off = mp_obj_get_int(args[2]);
    mp_int_t n = mp_obj_get_int(args[3]);
    mp_int_t soff = n_args > 4 ? mp_obj_get_int(args[4]) : off;
    if (n <= 0 || off < 0 || soff < 0 || off + n > (mp_int_t)dst.len
            || soff + n > (mp_int_t)src.len) {
        mp_raise_ValueError(MP_ERROR_TEXT("copy span"));
    }
    uint8_t *d = (uint8_t *)dst.buf + off;
    uint8_t *sp = (uint8_t *)src.buf + soff;
    async_memcpy_handle_t mcp = NULL;
    async_memcpy_config_t cfg = ASYNC_MEMCPY_DEFAULT_CONFIG();
    cfg.backlog = COPY_AHEAD + 1;       // one more: landed, not taken back by the driver yet
    cfg.dma_burst_size = 64;
    if ((((uintptr_t)d | (uintptr_t)sp | (uintptr_t)n) & MOY_CACHE_MASK) != 0 || s_copy_dead
            || esp_async_memcpy_install_gdma_axi(&cfg, &mcp) != ESP_OK) {
        s_copy_refused++;
        return mp_const_false;
    }
    bool ok = esp_cache_msync(sp, (size_t)n, ESP_CACHE_MSYNC_FLAG_DIR_C2M) == ESP_OK
              && esp_cache_msync(d, (size_t)n,
                                 ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_INVALIDATE) == ESP_OK;
    int64_t deadline = esp_timer_get_time() + PPA_FENCE_TIMEOUT_US;
    MP_THREAD_GIL_EXIT();
    for (size_t at = 0; ok && at < (size_t)n; at += COPY_PIECE) {
        size_t k = (size_t)n - at < COPY_PIECE ? (size_t)n - at : COPY_PIECE;
        while (s_copy_busy >= COPY_AHEAD && esp_timer_get_time() < deadline) {
        }
        __atomic_add_fetch(&s_copy_busy, 1, __ATOMIC_RELAXED);
        if (esp_async_memcpy(mcp, d + at, sp + at, k, copy_done_cb, NULL) != ESP_OK) {
            __atomic_sub_fetch(&s_copy_busy, 1, __ATOMIC_RELAXED);
            ok = false;
        }
    }
    while (s_copy_busy > 0 && esp_timer_get_time() < deadline) {
    }
    MP_THREAD_GIL_ENTER();
    if (s_copy_busy > 0) {
        // It may still land: the engine stays installed for it, and the
        // copy is the CPU's from now on. What it writes late is what the
        // caller's CPU copy writes, and s_copy_busy counts it down still.
        s_copy_dead = true;
        s_timeouts++;
        s_copy_refused++;
        return mp_const_false;
    }
    copy_uninstall(mcp);
    if (!ok) {
        s_copy_refused++;
        return mp_const_false;
    }
    if (esp_cache_msync(d, (size_t)n, ESP_CACHE_MSYNC_FLAG_DIR_M2C) != ESP_OK) {
        s_copy_refused++;
        return mp_const_false;      // the caller's CPU copy writes the same bytes
    }
    s_copies++;
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_ppa_copy_obj, 4, 5, moy_ppa_copy);

// -- THE BLOCK COPY: a canvas's shift_last on the 2D-DMA -----------------------
//
// fbcpy moves a w x h block of one RGB565 picture into another on the DMA2D's
// M2M channels (ESP-IDF's esp_async_fbcpy, the engine esp_lcd's DPI panel
// copies a draw buffer with): a stride on either side, so a block inside a
// 1024- or 1280-px framebuffer is one transfer, where the AXI GDMA moves one
// contiguous span and a per-row transfer costs ~80 us of setup. It lands a
// window-sized block in a few ms against the CPU's 15-30 (#113's 2026-10-23
// comment has the per-board table), and its submit costs the CPU the cache
// work and an enqueue. Across buffers only: in place it copies forward and is
// exact only for a destination above its source.
//
// The cache rules are the PPA's, scoped to the ROWS the block spans: the
// source rows written back before the submit; the destination rows written
// back and dropped before it, so no line this core painted is evicted over
// the copy, and dropped again at the fence, so none pulled in during the
// flight is read. Between submit and fence the CPU writes no line of the
// destination rows -- its pixels beside the block share their lines. The
// destination rows must be whole cache lines (a framebuffer's are): a block
// whose rows are not, or a picture the engine refuses, answers False and the
// caller copies on the CPU.
//
// One copy flies at most: a submit fences the last one first. A copy that
// never lands trips the deadline once and retires the engine for the session.

static esp_async_fbcpy_handle_t s_fb = NULL;
static bool s_fb_dead;
static volatile bool s_fb_busy;
static uint8_t *s_fb_dst;               // the destination rows the fence drops
static size_t s_fb_dst_n;
static uint32_t s_fb_copies, s_fb_refused, s_fb_timeouts;
static uint32_t s_fb_submit_us, s_fb_wb_us, s_fb_wait_us, s_fb_inval_us;
static int64_t s_fb_t0;
static volatile int64_t s_fb_t_landed;  // the completion's time, taken in its ISR
static uint32_t s_fb_flight_us;         // the last copy's submit to landing

static bool fb_done_cb(esp_async_fbcpy_handle_t h, esp_async_fbcpy_event_data_t *e, void *arg) {
    (void)h; (void)e; (void)arg;
    s_fb_t_landed = esp_timer_get_time();
    s_fb_busy = false;
    return false;
}

static void fb_wait_inner(void) {
    if (s_fb_dst == NULL) {
        return;
    }
    int64_t t0 = esp_timer_get_time();
    if (s_fb_busy) {
        int64_t deadline = t0 + PPA_FENCE_TIMEOUT_US;
        MP_THREAD_GIL_EXIT();
        while (s_fb_busy && esp_timer_get_time() < deadline) {
        }
        MP_THREAD_GIL_ENTER();
        if (s_fb_busy) {
            // It may still land; the engine is the CPU's from now on.
            s_fb_busy = false;
            s_fb_dead = true;
            s_fb_timeouts++;
            s_timeouts++;
        }
    }
    int64_t t1 = esp_timer_get_time();
    s_fb_flight_us = s_fb_t_landed >= s_fb_t0 ? (uint32_t)(s_fb_t_landed - s_fb_t0) : 0;
    if (esp_cache_msync(s_fb_dst, s_fb_dst_n, ESP_CACHE_MSYNC_FLAG_DIR_M2C) != ESP_OK) {
        s_fb_dead = true;           // its rows could be read stale: the CPU's from now on
    }
    s_fb_dst = NULL;
    s_fb_wait_us = (uint32_t)(t1 - t0);
    s_fb_inval_us = (uint32_t)(esp_timer_get_time() - t1);
}

// The 2D-DMA's copy engine, made at the boot and kept, as the bounce worker.
static bool fb_make(void) {
    if (s_fb == NULL && !s_fb_dead) {
        esp_async_fbcpy_config_t cfg = {};
        if (esp_async_fbcpy_install(&cfg, &s_fb) != ESP_OK) {
            s_fb = NULL;
            s_fb_dead = true;
        }
    }
    return s_fb != NULL;
}

// fbcpy(dst, dw, dh, dx, dy, src, sw, sh, sx, sy, w, h[, nb]) -> True once
//   the w x h block at (sx, sy) of the sw x sh RGB565 picture `src` is copied
//   (blocking) or queued (`nb`; fence with fbcpy_wait()) to (dx, dy) of the
//   dw x dh picture `dst`. The block lies inside both. False: the engine is
//   not to be had, refused the block or its destination rows are not whole
//   cache lines -- the caller copies on the CPU.
static mp_obj_t moy_ppa_fbcpy(size_t n_args, const mp_obj_t *args) {
    mp_buffer_info_t dst, src;
    mp_get_buffer_raise(args[0], &dst, MP_BUFFER_WRITE);
    mp_get_buffer_raise(args[5], &src, MP_BUFFER_READ);
    mp_int_t dw = mp_obj_get_int(args[1]), dh = mp_obj_get_int(args[2]);
    mp_int_t dx = mp_obj_get_int(args[3]), dy = mp_obj_get_int(args[4]);
    mp_int_t sw = mp_obj_get_int(args[6]), sh = mp_obj_get_int(args[7]);
    mp_int_t sx = mp_obj_get_int(args[8]), sy = mp_obj_get_int(args[9]);
    mp_int_t w = mp_obj_get_int(args[10]), h = mp_obj_get_int(args[11]);
    bool nb = n_args > 12 && mp_obj_is_true(args[12]);
    if (w <= 0 || h <= 0 || dx < 0 || dy < 0 || sx < 0 || sy < 0
            || dx + w > dw || dy + h > dh || sx + w > sw || sy + h > sh
            || (size_t)(dw * dh * 2) > dst.len || (size_t)(sw * sh * 2) > src.len) {
        mp_raise_ValueError(MP_ERROR_TEXT("fbcpy block"));
    }
    fb_wait_inner();
    uint8_t *drow = (uint8_t *)dst.buf + (size_t)dy * (size_t)dw * 2u;
    size_t dn = (size_t)h * (size_t)dw * 2u;
    if (s_fb_dead || (((uintptr_t)drow | dn) & MOY_CACHE_MASK) != 0) {
        s_fb_refused++;
        return mp_const_false;
    }
    if (!fb_make()) {
        s_fb_refused++;
        return mp_const_false;
    }
    int64_t t0 = esp_timer_get_time();
    if (esp_cache_msync((uint8_t *)src.buf + (size_t)sy * (size_t)sw * 2u,
                        (size_t)h * (size_t)sw * 2u,
                        ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_UNALIGNED) != ESP_OK
            || esp_cache_msync(drow, dn,
                               ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_INVALIDATE) != ESP_OK) {
        s_fb_refused++;
        return mp_const_false;
    }
    int64_t t1 = esp_timer_get_time();
    esp_async_fbcpy_trans_desc_t tr = {
        .src_buffer = src.buf,
        .dst_buffer = dst.buf,
        .src_buffer_size_x = (size_t)sw,
        .src_buffer_size_y = (size_t)sh,
        .dst_buffer_size_x = (size_t)dw,
        .dst_buffer_size_y = (size_t)dh,
        .src_offset_x = (size_t)sx,
        .src_offset_y = (size_t)sy,
        .dst_offset_x = (size_t)dx,
        .dst_offset_y = (size_t)dy,
        .copy_size_x = (size_t)w,
        .copy_size_y = (size_t)h,
        .pixel_format_unique_id = {
            .color_type_id = COLOR_TYPE_ID(COLOR_SPACE_RGB, COLOR_PIXEL_RGB565),
        },
    };
    s_fb_busy = true;
    s_fb_dst = drow;
    s_fb_dst_n = dn;
    s_fb_t0 = t0;
    s_fb_t_landed = 0;
    if (esp_async_fbcpy(s_fb, &tr, fb_done_cb, NULL) != ESP_OK) {
        s_fb_busy = false;
        s_fb_dst = NULL;
        s_fb_refused++;
        return mp_const_false;
    }
    int64_t t2 = esp_timer_get_time();
    s_fb_wb_us = (uint32_t)(t1 - t0);
    s_fb_submit_us = (uint32_t)(t2 - t0);
    s_fb_copies++;
    if (!nb) {
        fb_wait_inner();
    }
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_ppa_fbcpy_obj, 12, 13, moy_ppa_fbcpy);

// fbcpy_wait(): the copy in flight has landed and its destination rows are
//   out of the cache (GIL released, bounded); one compare when none is.
static mp_obj_t moy_ppa_fbcpy_wait(void) {
    fb_wait_inner();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_ppa_fbcpy_wait_obj, moy_ppa_fbcpy_wait);

// fbcpy_busy() -> True while a copy flies (fbcpy_wait has not fenced it).
static mp_obj_t moy_ppa_fbcpy_busy(void) {
    return mp_obj_new_bool(s_fb_dst != NULL);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_ppa_fbcpy_busy_obj, moy_ppa_fbcpy_busy);

// fbcpy_stats() -> (copies, refused, timeouts, the last submit's us, of
//   which its cache writeback, the last fence's wait, its invalidate, and
//   the last copy's submit to landing in us, 0 where it never landed).
static mp_obj_t moy_ppa_fbcpy_stats(void) {
    const uint32_t v[8] = { s_fb_copies, s_fb_refused, s_fb_timeouts, s_fb_submit_us,
                            s_fb_wb_us, s_fb_wait_us, s_fb_inval_us, s_fb_flight_us };
    mp_obj_t t[8];
    for (int i = 0; i < 8; i++) {
        t[i] = mp_obj_new_int_from_uint(v[i]);
    }
    return mp_obj_new_tuple(8, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_ppa_fbcpy_stats_obj, moy_ppa_fbcpy_stats);

// -- THE FRAME SNAPSHOT: a compiled cart's frame, out of its memory ----------
//
// A compiled cart hands the console its frame where it made it, in its own
// linear memory (libmoy's frame hand-off), and the PPA scales it from there.
// What the console keeps of it is this copy: the frame shown again when the
// cart does not replace it, and written into the game canvas when something
// needs it there -- after the cart's next hook has run, by which time the
// cart's memory is the cart's again. The AXI GDMA makes it beside whatever
// the PPA is doing: a 320x240 frame in about 1.4 ms the VM core does not
// wait for, where the CPU's copy of it into the canvas costs that core about
// 2.4 ms. It shares PSRAM with the PPA's read of the same frame, and the
// engine's widest burst (rb_dma_install's 64) is the cheapest overlap: a
// narrower one stretched the copy over more of the scale and measured slower
// on glass (2026-10-01). The engine wants cache-line aligned ends and a frame
// sits wherever the cart's allocator put it, so the copy is the line-aligned span
// around the frame and the frame starts a few bytes into the scratch -- the
// same shape as moy_fold's snapshot on the S3 boards.
//
// One copy is in flight at most: `snap` fences the last one first, and
// `snap_wait` is what a caller runs before reading the scratch, freeing it,
// or letting the cart write the memory it was copied from. A copy that never
// lands trips the deadline once and retires the engine for the session;
// every later snapshot is a memcpy, as is any the engine refuses.

static volatile bool s_snap_busy;
static bool s_snap_dead;
static uint32_t s_snap_timeouts;
static uint32_t s_snap_wait_us;

static bool snap_done_cb(async_memcpy_handle_t h, async_memcpy_event_t *e, void *arg) {
    (void)h; (void)e; (void)arg;
    s_snap_busy = false;
    BaseType_t hp = pdFALSE;
    fence_wake_from_isr(&hp);
    return hp == pdTRUE;
}

static bool snap_landed(const void *arg) {
    (void)arg;
    return !s_snap_busy;
}

static void snap_wait_inner(void) {
    if (!s_snap_busy) {
        s_snap_wait_us = 0;
        return;
    }
    int64_t t0 = esp_timer_get_time();
    MP_THREAD_GIL_EXIT();
    fence_park(snap_landed, NULL, t0 + PPA_FENCE_TIMEOUT_US);
    MP_THREAD_GIL_ENTER();
    if (s_snap_busy) {
        s_snap_busy = false;
        s_snap_timeouts++;
        s_snap_dead = true;
    }
    s_snap_wait_us = (uint32_t)(esp_timer_get_time() - t0);
}

// snap(scratch, frame) -> where in `scratch` the frame's first byte lands.
//   Copy the cache-line aligned span around `frame` into the start of
//   `scratch` (line-aligned, at least the span long), by DMA when the engine takes it;
//   fence with snap_wait(). A frame that already sits where its copy would
//   land -- the last frame shown, shown again -- is not copied.
// snap's body, shared with the kernel's front: the frame's offset in `scr`,
// or -1 where `scr` cannot hold the span.
static long snap_do(uint8_t *dst, size_t len, const uint8_t *frame, size_t n) {
    uintptr_t a0 = (uintptr_t)frame & ~MOY_CACHE_MASK;
    size_t off = (size_t)((uintptr_t)frame - a0);
    size_t span = (off + n + MOY_CACHE_MASK) & ~(size_t)MOY_CACHE_MASK;
    if (n == 0 || len < span || ((uintptr_t)dst & MOY_CACHE_MASK) != 0) {
        return -1;
    }
    snap_wait_inner();
    if (frame == dst + off) {
        return (long)off;
    }
    if (!s_snap_dead && rb_dma_install()) {
        s_snap_busy = true;
        esp_err_t err = esp_async_memcpy(s_mcp, dst, (void *)a0, span, snap_done_cb, NULL);
        if (err == ESP_OK) {
            s_snaps++;
            return (long)off;
        }
        s_snap_busy = false;
        if (err == ESP_ERR_INVALID_ARG) {
            s_snap_dead = true;
        }
    }
    memcpy(dst + off, frame, n);
    s_snaps_sync++;
    return (long)off;
}

static mp_obj_t moy_ppa_snap(mp_obj_t scratch_in, mp_obj_t frame_in) {
    mp_buffer_info_t scr, fr;
    mp_get_buffer_raise(scratch_in, &scr, MP_BUFFER_WRITE);
    mp_get_buffer_raise(frame_in, &fr, MP_BUFFER_READ);
    long off = snap_do((uint8_t *)scr.buf, scr.len, (const uint8_t *)fr.buf, fr.len);
    if (off < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("snap scratch"));
    }
    return MP_OBJ_NEW_SMALL_INT(off);
}
static MP_DEFINE_CONST_FUN_OBJ_2(moy_ppa_snap_obj, moy_ppa_snap);

// snap_wait(): block until the snapshot in flight has landed (GIL released,
//   bounded); one compare when none is.
static mp_obj_t moy_ppa_snap_wait(void) {
    snap_wait_inner();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_ppa_snap_wait_obj, moy_ppa_snap_wait);

// copy_release() -> True where no copy engine is installed any more. A run's
//   end gives it back with its descriptors (up to ~7 KB of internal SRAM);
//   the next snap or worker's job installs it again. Whatever still copies is
//   waited out first. Its users submit under the GIL, which is kept from the
//   last check to the uninstall, so none starts between them.
static mp_obj_t moy_ppa_copy_release(void) {
    snap_wait_inner();
    ppa_wait(0);
    // A landing's interrupt answers before the driver is idle again, so an
    // uninstall straight after the wait may be refused once.
    for (int i = 0; i < 50 && s_mcp != NULL && !s_snap_busy && s_rb_pending == 0; i++) {
        if (esp_async_memcpy_uninstall(s_mcp) == ESP_OK) {
            s_mcp = NULL;
        } else {
            esp_rom_delay_us(20);
        }
    }
    s_mcp_dead = false;                 // an install refused is asked again by the next run
    return mp_obj_new_bool(s_mcp == NULL);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_ppa_copy_release_obj, moy_ppa_copy_release);

// snap_stats() -> (DMA snapshots, memcpy snapshots, timeouts, the last
//   snap_wait's microseconds).
static mp_obj_t moy_ppa_snap_stats(void) {
    mp_obj_t t[4] = {
        mp_obj_new_int_from_uint(s_snaps),
        mp_obj_new_int_from_uint(s_snaps_sync),
        mp_obj_new_int_from_uint(s_snap_timeouts),
        mp_obj_new_int_from_uint(s_snap_wait_us),
    };
    return mp_obj_new_tuple(4, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_ppa_snap_stats_obj, moy_ppa_snap_stats);

// The block `blk` of the sw x sh picture `src`, scaled and turned by `rot`
// into rows dy to dy + oh of `dst`, dw by dh pixels, at dx: the engine is given
// the whole cache lines those rows lie in.
static esp_err_t rs_do(void *dst, mp_int_t dw, mp_int_t dh, mp_int_t dx, mp_int_t dy, mp_int_t oh,
                       const void *src, mp_int_t sw, mp_int_t sh, const mp_int_t *blk,
                       float scale_x, float scale_y, ppa_srm_rotation_angle_t rot, bool nb,
                       bool wb) {
    int32_t r0 = (int32_t)dy, r1 = (int32_t)(dy + oh);
    moy_line_span(moy_line_rows((int32_t)dw, MOY_CACHE_LINE), (int32_t)dh, &r0, &r1);
    uint8_t *rows = (uint8_t *)dst + (size_t)r0 * (size_t)dw * 2;   // see rotate()
    size_t rows_len = (size_t)(r1 - r0) * (size_t)dw * 2;
    ppa_srm_oper_config_t op = {
        .in = {
            .buffer = src,
            .pic_w = (uint32_t)sw,
            .pic_h = (uint32_t)sh,
            .block_w = (uint32_t)blk[2],
            .block_h = (uint32_t)blk[3],
            .block_offset_x = (uint32_t)blk[0],
            .block_offset_y = (uint32_t)blk[1],
            .srm_cm = PPA_SRM_COLOR_MODE_RGB565,
        },
        .out = {
            .buffer = rows,
            .buffer_size = (uint32_t)rows_len,
            .pic_w = (uint32_t)dw,
            .pic_h = (uint32_t)(r1 - r0),
            .block_offset_x = (uint32_t)dx,
            .block_offset_y = (uint32_t)(dy - r0),
            .srm_cm = PPA_SRM_COLOR_MODE_RGB565,
        },
        .rotation_angle = rot,
        .scale_x = scale_x,
        .scale_y = scale_y,
        .mirror_x = false,
        .mirror_y = false,
        .rgb_swap = false,
        .byte_swap = false,
        .alpha_update_mode = PPA_ALPHA_NO_CHANGE,
        .mode = nb ? PPA_TRANS_MODE_NON_BLOCKING : PPA_TRANS_MODE_BLOCKING,
    };
    esp_err_t err = ESP_OK;
    if (wb) {                                     // see rotate()
        err = esp_cache_msync(rows, rows_len,
                              ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_UNALIGNED);
    }
    if (err == ESP_OK) {
        s_submitted++;
        err = ppa_submit_srm(&op);
        if (err != ESP_OK) {
            s_submitted--;
        }
    }
    return err;
}

// rotate_scale(dst, dw, dh, dx, dy, src, sw, sh, scale, angle[, nb[, wb[,
//              bx, by, bw, bh]]])
//   The sw x sh RGB565 source -- or its (bx, by, bw, bh) block --
//   scaled by `scale` (a float: whole sixteenths) AND rotated by `angle` degrees
//   counter-clockwise, into dst (dw x dh) at (dx, dy) -- the quiet game frame
//   of a landscape console on portrait glass in ONE PPA op: the game goes
//   straight to the scan buffer (150KB read, the scaled block written)
//   instead of through the 2MB paint buffer. Bilinear like blit_scale (the
//   PPA has no nearest mode; crisp mode takes the paint-buffer path).
//   Blocking unless `nb` (see rotate).
static mp_obj_t moy_ppa_rotate_scale(size_t n_args, const mp_obj_t *args) {
    if (s_srm == NULL) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("moy_ppa not init"));
    }
    mp_buffer_info_t dst, src;
    mp_get_buffer_raise(args[0], &dst, MP_BUFFER_WRITE);
    mp_int_t dw = mp_obj_get_int(args[1]);
    mp_int_t dh = mp_obj_get_int(args[2]);
    mp_int_t dx = mp_obj_get_int(args[3]);
    mp_int_t dy = mp_obj_get_int(args[4]);
    mp_get_buffer_raise(args[5], &src, MP_BUFFER_READ);
    mp_int_t sw = mp_obj_get_int(args[6]);
    mp_int_t sh = mp_obj_get_int(args[7]);
    mp_int_t s16 = mp_obj_is_float(args[8]) ? (mp_int_t)(mp_obj_get_float(args[8]) * 16)
                                            : mp_obj_get_int(args[8]) * 16;
    mp_int_t angle = mp_obj_get_int(args[9]);
    bool nb = n_args > 10 && mp_obj_is_true(args[10]);
    bool wb = n_args <= 11 || mp_obj_is_true(args[11]);
    if (s16 < 1) {
        s16 = 16;
    }
    mp_int_t blk[4];
    srm_block(n_args, args, 12, sw, sh, blk);
    if ((mp_int_t)src.len < sw * sh * 2) {
        mp_raise_ValueError(MP_ERROR_TEXT("source picture"));
    }
    ppa_srm_rotation_angle_t rot;
    switch (angle) {
        case 0: rot = PPA_SRM_ROTATION_ANGLE_0; break;
        case 90: rot = PPA_SRM_ROTATION_ANGLE_90; break;
        case 180: rot = PPA_SRM_ROTATION_ANGLE_180; break;
        case 270: rot = PPA_SRM_ROTATION_ANGLE_270; break;
        default:
            mp_raise_ValueError(MP_ERROR_TEXT("angle 0/90/180/270"));
    }
    mp_int_t ow = (angle == 90 || angle == 270) ? blk[3] * s16 / 16 : blk[2] * s16 / 16;
    mp_int_t oh = (angle == 90 || angle == 270) ? blk[2] * s16 / 16 : blk[3] * s16 / 16;
    if (dx < 0 || dy < 0 || dx + ow > dw || dy + oh > dh
            || (mp_int_t)dst.len < dw * dh * 2) {
        mp_raise_ValueError(MP_ERROR_TEXT("rotate_scale dst block"));
    }
    esp_err_t err = rs_do(dst.buf, dw, dh, dx, dy, oh, src.buf, sw, sh, blk, (float)s16 / 16.0f,
                          (float)s16 / 16.0f, rot, nb, wb);
    if (err != ESP_OK) {
        mp_raise_msg_varg(&mp_type_OSError,
                          MP_ERROR_TEXT("ppa rotate_scale failed: %d"), (int)err);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_ppa_rotate_scale_obj, 10, 16,
                                           moy_ppa_rotate_scale);

// wait(keep) -> bool: block until at most `keep` queued transactions remain
// in flight -- sync() with a tail left flying. Completion is FIFO, so a caller
// that submits the op it must not outrun FIRST and `keep` ops after it can
// fence that one op alone. False = the fence gave up (stats()[2] counts it).
static mp_obj_t moy_ppa_wait(mp_obj_t keep_in) {
    mp_int_t keep = mp_obj_get_int(keep_in);
    return mp_obj_new_bool(ppa_wait(keep < 0 ? 0 : (uint32_t)keep));
}
static MP_DEFINE_CONST_FUN_OBJ_1(moy_ppa_wait_obj, moy_ppa_wait);

// sync(): block until every submitted transaction has completed (the fence for a
// non-blocking composite). The PPA DMA runs on its own; the caller's task
// parks until it lands (fence_park).
static mp_obj_t moy_ppa_sync(void) {
    fb_wait_inner();
    ppa_wait(0);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_ppa_sync_obj, moy_ppa_sync);

// -- THE IN-PLACE SHIFT: a layer's shift_last on the 2D-DMA ---------------------
//
// A layer (a window's buffer, a run's canvas) is one persistent picture, so
// its shift_last moves a rect inside itself; the CPU's row memmove through
// PSRAM costs ~11 ms for a Notes view where the 2D-DMA lands it in ~3. The
// engine copies forward, which in place is exact for a destination above its
// source: that move is one transfer. A move down goes through a scratch
// picture in bands of SHIFT_BAND rows, the bottom band first, each into the
// scratch and back.
//
// Blocking, so no fence: the CPU writes nothing in the picture while it
// waits. The cache rules widen to whole lines because the picture's rows are
// not (a layer is as wide as its window): every line the moved rows touch is
// written back and dropped before the first transfer and dropped again after
// each, which is sound only because the picture starts on a line (the glass
// allocates it so) and the lines lie inside it -- a move whose last line
// would run past the picture is refused. Refused too while the PPA or a copy
// is in flight (a transfer queued behind a rotate would wait its 20-30 ms):
// the caller copies on the CPU.

#define SHIFT_BAND 64
#define SHIFT_STRAIGHT 8        // rows a move goes for its bands to be copied straight

static uint8_t *s_sh_scr;
static size_t s_sh_cap;
static uint32_t s_sh_moves, s_sh_refused;

// One blocking transfer: the w x h block at (sx, sy) of `src` (sw x sh) to
// (dx, dy) of `dst` (dw x dh). False where the engine refused it (nothing
// moved) or never landed it.
static bool sh_go(uint8_t *src, int sw, int sh, int sx, int sy, uint8_t *dst, int dw, int dh,
                  int dx, int dy, int w, int h) {
    uintptr_t a = ((uintptr_t)dst + (size_t)dy * (size_t)dw * 2u) & ~MOY_CACHE_MASK;
    uintptr_t e = ((uintptr_t)dst + (size_t)(dy + h) * (size_t)dw * 2u + MOY_CACHE_MASK)
                  & ~MOY_CACHE_MASK;
    esp_async_fbcpy_trans_desc_t tr = {
        .src_buffer = src,
        .dst_buffer = dst,
        .src_buffer_size_x = (size_t)sw,
        .src_buffer_size_y = (size_t)sh,
        .dst_buffer_size_x = (size_t)dw,
        .dst_buffer_size_y = (size_t)dh,
        .src_offset_x = (size_t)sx,
        .src_offset_y = (size_t)sy,
        .dst_offset_x = (size_t)dx,
        .dst_offset_y = (size_t)dy,
        .copy_size_x = (size_t)w,
        .copy_size_y = (size_t)h,
        .pixel_format_unique_id = {
            .color_type_id = COLOR_TYPE_ID(COLOR_SPACE_RGB, COLOR_PIXEL_RGB565),
        },
    };
    s_fb_busy = true;
    s_fb_dst = (uint8_t *)a;
    s_fb_dst_n = (size_t)(e - a);
    s_fb_t0 = esp_timer_get_time();
    s_fb_t_landed = 0;
    if (esp_async_fbcpy(s_fb, &tr, fb_done_cb, NULL) != ESP_OK) {
        s_fb_busy = false;
        s_fb_dst = NULL;
        s_fb_refused++;
        return false;
    }
    s_fb_copies++;
    fb_wait_inner();
    return !s_fb_dead;
}

// shift_in(buf, stride, x, y, w, h, dy) -> True once the rect (x, y, w, h) of
//   the RGB565 picture `buf` (`stride` px a row) holds its pixels moved by dy
//   inside it, moy_gfx's mg_shift_rect in place (dx 0): the band the move
//   exposes keeps what it held. False: nothing moved -- the engine is busy,
//   refused or not to be had -- and the caller copies on the CPU. A Lua run's
//   scroll asks for it in C (native/moy_ui/moy_ui_run.c).
int moy_ppa_k_shift(uint16_t *pic, size_t bytes, int W, int x, int y, int w, int h, int dy) {
    if (W <= 0 || dy == 0) {
        return 0;
    }
    int rows = (int)(bytes / 2u / (size_t)W);
    int b[6];
    if (!mg_shift_clip(W, rows, x, y, w, h, 0, dy, b)) {
        return 1;               // nothing of the rect moves
    }
    uint8_t *px = (uint8_t *)pic;
    size_t rb = (size_t)W * 2u;
    int r0 = b[1] < b[3] ? b[1] : b[3], r1 = (b[1] > b[3] ? b[1] : b[3]) + b[5];
    uintptr_t lo = ((uintptr_t)px + (size_t)r0 * rb) & ~MOY_CACHE_MASK;
    uintptr_t hi = ((uintptr_t)px + (size_t)r1 * rb + MOY_CACHE_MASK) & ~MOY_CACHE_MASK;
    fb_wait_inner();
    if (s_fb_dead || ((uintptr_t)px & MOY_CACHE_MASK) != 0
        || hi > (uintptr_t)px + (bytes & ~(size_t)MOY_CACHE_MASK)
        || ppa_inflight() != 0 || s_copy_busy || s_snap_busy) {
        s_sh_refused++;
        return 0;
    }
    int sw = (b[4] + MOY_LINE_PX - 1) & ~(MOY_LINE_PX - 1);  // the scratch's rows: whole lines
    if (dy > 0 && s_sh_cap < (size_t)sw * SHIFT_BAND * 2u) {
        heap_caps_free(s_sh_scr);
        s_sh_cap = 0;
        s_sh_scr = heap_caps_aligned_calloc(MOY_CACHE_LINE, 1, (size_t)sw * SHIFT_BAND * 2u,
                                            MALLOC_CAP_SPIRAM | MALLOC_CAP_DMA);
        if (s_sh_scr == NULL) {
            s_sh_refused++;
            return 0;
        }
        s_sh_cap = (size_t)sw * SHIFT_BAND * 2u;
    }
    if (!fb_make()) {
        s_sh_refused++;
        return 0;
    }
    if (esp_cache_msync((void *)lo, (size_t)(hi - lo),
                        ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_INVALIDATE) != ESP_OK) {
        s_sh_refused++;
        return 0;
    }
    if (dy < 0) {
        if (!sh_go(px, W, rows, b[2], b[3], px, W, rows, b[0], b[1], b[4], b[5])
            && s_fb_dst == NULL && !s_fb_dead) {
            s_sh_refused++;
            return 0;           // refused at its submit: nothing moved
        }
        s_sh_moves++;
        return 1;
    }
    // down: the bottom band first, a short move's through the scratch; a band the
    // engine fails is finished on the CPU with every band above it
    if (esp_cache_msync(s_sh_scr, s_sh_cap,
                        ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_INVALIDATE) != ESP_OK) {
        s_sh_refused++;
        return 0;
    }
    int top = b[5];
    // a move of SHIFT_STRAIGHT rows or more needs no scratch: a band no higher than the move lies
    // clear of where it lands
    int band = dy >= SHIFT_STRAIGHT ? dy : SHIFT_BAND;
    while (top > 0) {
        int n = top >= band ? band : top;
        top -= n;
        if (dy >= SHIFT_STRAIGHT) {
            if (!sh_go(px, W, rows, b[2], b[3] + top, px, W, rows, b[0], b[1] + top, b[4], n)) {
                top += n;
                break;
            }
            continue;
        }
        if (!sh_go(px, W, rows, b[2], b[3] + top, s_sh_scr, sw, SHIFT_BAND, 0, 0, b[4], n)) {
            top += n;
            break;
        }
        if (!sh_go(s_sh_scr, sw, SHIFT_BAND, 0, 0, px, W, rows, b[0], b[1] + top, b[4], n)) {
            esp_cache_msync(s_sh_scr, s_sh_cap, ESP_CACHE_MSYNC_FLAG_DIR_M2C);
            for (int r = n - 1; r >= 0; r--) {
                memcpy(px + (size_t)(b[1] + top + r) * rb + (size_t)b[0] * 2u,
                       s_sh_scr + (size_t)r * (size_t)sw * 2u, (size_t)b[4] * 2u);
            }
            break;
        }
    }
    for (int r = top - 1; r >= 0; r--) {
        memmove(px + (size_t)(b[1] + r) * rb + (size_t)b[0] * 2u,
                px + (size_t)(b[3] + r) * rb + (size_t)b[2] * 2u, (size_t)b[4] * 2u);
    }
    s_sh_moves++;
    return 1;
}

static mp_obj_t moy_ppa_shift_in(size_t n_args, const mp_obj_t *args) {
    (void)n_args;
    mp_buffer_info_t bi;
    mp_get_buffer_raise(args[0], &bi, MP_BUFFER_WRITE);
    int v[6];
    for (int i = 0; i < 6; i++) {
        v[i] = (int)mp_obj_get_int(args[1 + i]);
    }
    return mp_obj_new_bool(moy_ppa_k_shift((uint16_t *)bi.buf, bi.len, v[0], v[1], v[2], v[3], v[4], v[5]));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_ppa_shift_in_obj, 7, 7, moy_ppa_shift_in);

// shift_in_stats() -> (moves, refused).
static mp_obj_t moy_ppa_shift_in_stats(void) {
    mp_obj_t t[2] = { mp_obj_new_int_from_uint(s_sh_moves), mp_obj_new_int_from_uint(s_sh_refused) };
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_ppa_shift_in_stats_obj, moy_ppa_shift_in_stats);

// The kernel's front (native/moy_glass's front ops): a compiled cart's frame
// scaled from its memory, queued (moy_ppa_k_sync fences it); 0, the driver's
// error, or MOY_PPA_K_OFF before init.
int moy_ppa_k_scale_nb(uint16_t *dst, int dw, int dh, int dx, int dy, const void *src,
                       int sw, int sh, int s16) {
    if (s_srm == NULL) {
        return MOY_PPA_K_OFF;
    }
    mp_int_t blk[4] = {0, 0, sw, sh};
    return (int)srm_do(dst, (size_t)dw * (size_t)dh * 2u, dw, dh, dx, dy, src, sw, sh,
                       s16 < 1 ? 16 : s16, blk, PPA_TRANS_MODE_NON_BLOCKING);
}

// ...and its snapshot into `scr`: snap()'s copy, the frame's offset in
// `scr`, or -1 where `scr` cannot hold it.
long moy_ppa_k_snap(uint8_t *scr, size_t len, const uint8_t *frame, size_t n) {
    return snap_do(scr, len, frame, n);
}

void moy_ppa_k_snap_wait(void) {
    snap_wait_inner();
}

// A game's background layer on its way into its canvas while the game's update
// runs (moy_gfx's lr_start): snap's copy and its fence, both ends and the size
// whole cache lines. False: not taken. The driver writes the source's lines
// back and drops the destination's once it lands.
bool moy_ppa_k_layer(uint16_t *dst, const uint16_t *src, size_t npix) {
    size_t n = npix * 2u;
    snap_wait_inner();
    if (n == 0 || (((uintptr_t)dst | (uintptr_t)src | n) & MOY_CACHE_MASK) != 0 || s_snap_dead
            || !rb_dma_install()
            || esp_cache_msync(dst, n, ESP_CACHE_MSYNC_FLAG_DIR_M2C) != ESP_OK) {
        return false;
    }
    s_snap_busy = true;
    if (esp_async_memcpy(s_mcp, dst, (void *)src, n, snap_done_cb, NULL) != ESP_OK) {
        s_snap_busy = false;
        return false;
    }
    return true;
}

// ...and landed. False: it gave up, and the caller copies.
bool moy_ppa_k_layer_land(void) {
    snap_wait_inner();
    return !s_snap_dead;
}

// The frame by the worker (copy_scale's job): the cache-line span around
// `frame` copied into `scr` by the GDMA, then scaled from the COPY into
// `dst`, both queued. The frame's offset in `scr`, or -1 where this picture
// or this moment does not take it (no worker, its queue full, `scr` short, a
// destination the engine does not take by rows): the caller scales from the
// frame itself. The frame's memory is read until moy_ppa_k_copied() returns;
// `scr` and the rows of `dst` until moy_ppa_k_sync() does. `s16x` and `s16y`
// are the scales in sixteenths, the engine's step: the picture lands
// sw * s16x / 16 by sh * s16y / 16.
long moy_ppa_k_copy_scale(uint16_t *dst, int dw, int dh, int dx, int dy, uint8_t *scr,
                          size_t len, const uint8_t *frame, int sw, int sh, int s16x,
                          int s16y) {
    uintptr_t a0 = (uintptr_t)frame & ~MOY_CACHE_MASK;
    size_t off = (size_t)((uintptr_t)frame - a0);
    size_t span = (off + (size_t)sw * (size_t)sh * 2u + MOY_CACHE_MASK) & ~(size_t)MOY_CACHE_MASK;
    int ow = sw * s16x / 16, oh = sh * s16y / 16;
    if (s_srm == NULL || sw <= 0 || sh <= 0 || s16x < 1 || s16x > 255 || s16y < 1 || s16y > 255
            || ow < 1 || oh < 1
            || len < span
            || dx < 0 || dy < 0 || dx + ow > dw || dy + oh > dh
            || (((uintptr_t)scr | (uintptr_t)dst | ((size_t)dw * 2u)) & MOY_CACHE_MASK) != 0
            || !rb_task_setup() || s_rb_stalls > RB_MAX_STALLS || s_rb_pending >= RB_QUEUE_LEN) {
        return -1;
    }
    // The frame's paints reach memory before the GDMA reads them, no line of
    // `scr` this core holds is written back over the copy, and the rows the
    // scale lands on are written back before the engine's submit invalidates
    // them (srm_do's rule).
    uint8_t *rows = (uint8_t *)dst + (size_t)dy * (size_t)dw * 2u;
    if (esp_cache_msync((void *)a0, span, ESP_CACHE_MSYNC_FLAG_DIR_C2M) != ESP_OK
            || esp_cache_msync(scr, span, ESP_CACHE_MSYNC_FLAG_DIR_C2M
                               | ESP_CACHE_MSYNC_FLAG_INVALIDATE) != ESP_OK
            || esp_cache_msync(rows, (size_t)oh * (size_t)dw * 2u,
                               ESP_CACHE_MSYNC_FLAG_DIR_C2M) != ESP_OK) {
        return -1;
    }
    rb_job_t job = {
        .dst = (uint8_t *)dst, .dw = dw, .dh = dh, .dx = dx, .dy = dy,
        .src = (const uint8_t *)a0, .sw = sw, .w = sw, .h = sh, .angle = 0,
        .fence = s_submitted, .kind = RB_COPY_SCALE,
        .scr = scr, .scale = 1, .span = (uint32_t)span, .off = (uint32_t)off,
        .s16x = s16x, .s16y = s16y,
    };
    __atomic_fetch_add(&s_rb_pending, 1, __ATOMIC_RELAXED);
    s_submitted += 2u;
    if (xQueueSend(s_rb_q, &job, 0) != pdTRUE) {
        s_submitted -= 2u;
        __atomic_fetch_sub(&s_rb_pending, 1, __ATOMIC_RELAXED);
        return -1;
    }
    return (long)off;
}

// A game's frame of another size than its canvas onto the rotated compositor's
// scan buffer (moy_glass's rotate_sized op): `src`, sw x sh, scaled by s16x and
// s16y sixteenths, the engine's step, and turned by `angle` (90 or 270) into
// `dst` at (dx, dy); queued when `nb`. 0, the driver's error, or MOY_PPA_K_OFF
// before init.
int moy_ppa_k_rotate_sized(uint16_t *dst, int dw, int dh, int dx, int dy, const uint16_t *src,
                           int sw, int sh, int s16x, int s16y, int angle, bool nb) {
    if (s_srm == NULL) {
        return MOY_PPA_K_OFF;
    }
    int ow = sh * s16y / 16, oh = sw * s16x / 16;       // turned
    if ((angle != 90 && angle != 270) || sw < 1 || sh < 1 || s16x < 1 || s16y < 1 || s16x > 255
            || s16y > 255 || ow < 1 || oh < 1 || dx < 0 || dy < 0 || dx + ow > dw
            || dy + oh > dh) {
        return ESP_ERR_INVALID_ARG;
    }
    mp_int_t blk[4] = { 0, 0, sw, sh };
    return (int)rs_do(dst, dw, dh, dx, dy, oh, src, sw, sh, blk, (float)s16x / 16.0f,
                      (float)s16y / 16.0f, rb_angle(angle), nb, false);
}

int moy_ppa_k_place(uint16_t *dst, int dw, int dh, int dx, int dy, const uint16_t *src, int sw,
                    int sh, const int *blk, int s16x, int s16y, int angle) {
    if (s_srm == NULL) {
        return MOY_PPA_K_OFF;
    }
    bool turned = angle == 90 || angle == 270;
    int w = blk[2] * s16x / 16, h = blk[3] * s16y / 16, ow = turned ? h : w, oh = turned ? w : h;
    if ((angle != 0 && !turned) || blk[0] < 0 || blk[1] < 0 || blk[2] < 1 || blk[3] < 1
            || blk[0] + blk[2] > sw || blk[1] + blk[3] > sh || s16x < 1 || s16y < 1 || s16x > 255
            || s16y > 255 || ow < 1 || oh < 1 || dx < 0 || dy < 0 || dx + ow > dw || dy + oh > dh) {
        return ESP_ERR_INVALID_ARG;
    }
    mp_int_t b[4] = { blk[0], blk[1], blk[2], blk[3] };
    return (int)rs_do(dst, dw, dh, dx, dy, oh, src, sw, sh, b, (float)s16x / 16.0f,
                      (float)s16y / 16.0f, rb_angle(angle), false, false);
}

// The copy of moy_ppa_k_copy_scale's job has landed and its scale is the
// engine's (copy_scale's wait(1)).
void moy_ppa_k_copied(void) {
    ppa_wait(1);
}

// The kernel's teardown (native/moy_glass): no snapshot and no transaction
// still reads or writes a buffer the VM is about to free.
void moy_ppa_k_sync(void) {
    snap_wait_inner();
    fb_wait_inner();
    ppa_wait(0);
    table_wait();
}

// stats() -> (submitted, done, timeouts). timeouts must stay 0.
static mp_obj_t moy_ppa_stats(void) {
    mp_obj_t t[3] = {
        mp_obj_new_int_from_uint(s_submitted),
        mp_obj_new_int_from_uint(s_done),
        mp_obj_new_int_from_uint(s_timeouts),
    };
    return mp_obj_new_tuple(3, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_ppa_stats_obj, moy_ppa_stats);

// done() -> bool: True when every submitted transaction and the block copy in
// flight have completed -- the
// NON-BLOCKING probe of sync()'s fence (the triple-framebuffer present checks
// this per loop and shows the pending frame only once its DMA landed, instead
// of spinning; a caller that must wait still uses sync()).
static mp_obj_t moy_ppa_done(void) {
    return mp_obj_new_bool(ppa_inflight() == 0 && !s_fb_busy);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_ppa_done_obj, moy_ppa_done);

// blit_scale(...): blocking -- returns after the DMA + cache sync completes.
static mp_obj_t moy_ppa_blit_scale(size_t n_args, const mp_obj_t *args) {
    return srm_blit(n_args, args, PPA_TRANS_MODE_BLOCKING);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_ppa_blit_scale_obj, 9, 13,
                                           moy_ppa_blit_scale);

// blit_async(...): non-blocking -- enqueues and returns (blocks only if the
// pending queue is full). Drain with a following blocking blit_scale (FIFO), so
// N-1 async + 1 blocking = a batch fence. Measures whether queued submission
// beats the CPU batch blitter.
static mp_obj_t moy_ppa_blit_async(size_t n_args, const mp_obj_t *args) {
    return srm_blit(n_args, args, PPA_TRANS_MODE_NON_BLOCKING);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_ppa_blit_async_obj, 9, 13,
                                           moy_ppa_blit_async);


// -- CRISP composite: banded nearest-neighbour upscale over an SRAM bounce ----
// (#204 carries the full measurement ledger and the refuted alternatives.)
//
// The PPA's SRM scaler is fixed BILINEAR in silicon (no nearest mode, no
// flag), so a pixel-art cart composited by blit_scale comes out smeared. The
// pure-CPU alternative (moy_gfx.blit565_scale straight into the PSRAM
// framebuffer) measures 12.9ms at scale 2 on glass -- dominated not by the
// arithmetic but by the cache's WRITE-ALLOCATE on the PSRAM destination (the
// same mechanism the fill client's comment records: every "pure write" line
// is read in first). Probed on glass 2026-08-20: the same expansion into an
// internal-SRAM band costs 7.7ms, and a 1:1 PPA ship of the bands is
// ~100MB/s and byte-exact.
//
// So moy_ppa_k_crisp pipelines: expand band i on the CPU (into SRAM -- cheap
// writes) while band i-1's 1:1 PPA DMA ships to the framebuffer. The dest of
// each ship is a BAND-SCOPED picture (the strip's first row, not the whole
// framebuffer), because the driver invalidates the whole out-picture buffer
// per submit -- handing it 1.2MB per band cost ~0.5ms x N bands when this ran
// as Python moy_ppa calls, and scoping it is what a C body buys.
//
// Bands are allocated LAZILY on the first crisp composite and freed by
// crisp_release() (the Settings toggle turning crisp off): internal SRAM is
// the Lua allocator's preferred pool, so a mode nobody enabled must not tax
// it. Any refusal (no PPA / no SRAM / geometry) answers -1 and the caller
// falls back to the CPU kernel -- identical pixels, slower.

#define CRISP_BAND_BYTES (64 * 1024)
static uint16_t *s_band[2] = { NULL, NULL };
static bool s_band_failed = false;

static void crisp_free_bands(void) {
    // An in-flight ship still READS a band: fence everything first.
    ppa_wait(0);
    for (int i = 0; i < 2; i++) {
        if (s_band[i] != NULL) {
            heap_caps_free(s_band[i]);
            s_band[i] = NULL;
        }
    }
    s_band_failed = false;
}

// crisp_release(): return the bounce bands to the internal heap (crisp off).
static mp_obj_t moy_ppa_crisp_release(void) {
    crisp_free_bands();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_ppa_crisp_release_obj,
                                 moy_ppa_crisp_release);

// The kernel's crisp composite (moy_glass's game composite,
// native/moy_glass/moy_present_game.c): the whole `src` picture, `scale`
// times, nearest-neighbour, into `dst` at (dx, dy). With `defer` it returns
// with the LAST band's DMA still in flight (the caller holds the show for
// it, the blit_async contract); without, it fences before returning so
// following CPU chrome can never race the DMA. 0 when it took the
// composite; -1 on any refusal (no PPA, no SRAM bands, a block that does not
// fit, an engine error), and the caller takes the CPU kernel, whose bytes
// are the same.
int moy_ppa_k_crisp(uint16_t *dst_px, int dw, int dh, int dx, int dy, const uint16_t *src_px,
                    int sw, int sh, int scale, bool defer) {
    if (s_srm == NULL || s_band_failed) {
        return -1;
    }
    if (scale < 1 || sw <= 0 || sh <= 0) {
        return -1;
    }
    int out_w = sw * scale, out_h = sh * scale;
    // Same fit gate as the bilinear path: the scaled block must land inside
    // the picture (the PPA cannot clip); a non-fit falls to the CPU kernel.
    if (dx < 0 || dy < 0 || dx + out_w > dw || dy + out_h > dh) {
        return -1;
    }
    // Each ship's out picture is a span of dst's rows, and the driver takes
    // whole cache lines alone (moy_ppa_lines.h).
    int32_t lines = moy_line_rows(dw, MOY_CACHE_LINE);
    if ((((uintptr_t)dst_px | ((size_t)dw * (size_t)dh * 2u)) & MOY_CACHE_MASK) != 0) {
        return -1;
    }
    int band_rows = (int)(CRISP_BAND_BYTES / 2 / (size_t)out_w);
    band_rows -= band_rows % scale;          // bands align to whole src rows
    if (band_rows < scale) {
        return -1;
    }
    for (int i = 0; i < 2; i++) {
        if (s_band[i] == NULL) {
            s_band[i] = heap_caps_aligned_alloc(
                64, CRISP_BAND_BYTES, MALLOC_CAP_INTERNAL | MALLOC_CAP_DMA);
            if (s_band[i] == NULL) {
                crisp_free_bands();
                s_band_failed = true;        // latch: don't re-probe per frame
                return -1;
            }
        }
    }
    for (int y = 0, nb = 0; y < out_h; y += band_rows, nb++) {
        int bh = out_h - y < band_rows ? out_h - y : band_rows;
        uint16_t *band = s_band[nb & 1];
        // Reuse fence: this band buffer may still feed the ship submitted two
        // bands ago -- wait until at most ONE transaction is in flight. Giving
        // up must NOT overwrite a band still being read, so bail to the CPU.
        if (!ppa_wait(1)) {
            return -1;
        }
        mg_blit565_scale(band, CRISP_BAND_BYTES / 2, out_w, bh, 0, 0,
                         src_px + (size_t)(y / scale) * (size_t)sw,
                         (size_t)(bh / scale) * (size_t)sw,
                         sw, bh / scale, scale);
        int32_t r0 = dy + y, r1 = r0 + bh;
        moy_line_span(lines, dh, &r0, &r1);
        uint16_t *strip = dst_px + (size_t)r0 * (size_t)dw;
        size_t strip_len = (size_t)dw * (size_t)(r1 - r0) * 2u;
        ppa_srm_oper_config_t op = {
            .in = {
                .buffer = band,
                .pic_w = (uint32_t)out_w,
                .pic_h = (uint32_t)bh,
                .block_w = (uint32_t)out_w,
                .block_h = (uint32_t)bh,
                .block_offset_x = 0,
                .block_offset_y = 0,
                .srm_cm = PPA_SRM_COLOR_MODE_RGB565,
            },
            .out = {
                .buffer = strip,
                .buffer_size = (uint32_t)strip_len,
                .pic_w = (uint32_t)dw,
                .pic_h = (uint32_t)(r1 - r0),
                .block_offset_x = (uint32_t)dx,
                .block_offset_y = (uint32_t)(dy + y - r0),
                .srm_cm = PPA_SRM_COLOR_MODE_RGB565,
            },
            .rotation_angle = PPA_SRM_ROTATION_ANGLE_0,
            .scale_x = 1.0f,
            .scale_y = 1.0f,
            .mirror_x = false,
            .mirror_y = false,
            .rgb_swap = false,
            .byte_swap = false,
            .alpha_update_mode = PPA_ALPHA_NO_CHANGE,
            .mode = PPA_TRANS_MODE_NON_BLOCKING,
        };
        // srm_blit's cache contract, band-scoped: the driver invalidates the
        // whole out picture at submit, so any dirty CPU line in the strip
        // (window chrome beside the game content) must be written back first.
        if (esp_cache_msync(strip, strip_len,
                            ESP_CACHE_MSYNC_FLAG_DIR_C2M
                            | ESP_CACHE_MSYNC_FLAG_UNALIGNED) != ESP_OK) {
            ppa_wait(0);                        // fence what already flew
            return -1;              // caller repaints via the CPU
        }
        s_submitted++;
        if (ppa_submit_srm(&op) != ESP_OK) {
            s_submitted--;
            ppa_wait(0);                        // fence what already flew
            return -1;              // caller repaints via the CPU
        }
    }
    if (!defer && !ppa_wait(0)) {
        return -1;                  // incomplete -> CPU repaint
    }
    return 0;
}


// The (x, y, w, h) block of an RGB565 picture (`len` bytes, dw x dh) filled
// on the DMA engine, skipping the CPU cache's write-allocate read (see
// init): whether the PPA took it. Blocking: the caller wants the pixels
// before it draws over them.
static int ppa_fill_block(void *buf, size_t len, int dw, int dh, int x, int y, int w, int h,
                          uint32_t c565) {
    if (s_fill == NULL || dw <= 0 || dh <= 0 || w <= 0 || h <= 0
        || x < 0 || y < 0 || x + w > dw || y + h > dh) {
        return 0;
    }
    // The fill is the blend engine's too, and blocks: behind a wallpaper's
    // strokes it would wait them out, so the CPU's is the shorter.
    if (!table_landed(NULL)) {
        return 0;
    }
    // The IDF's fill validator requires the out-picture buffer's ADDRESS *and*
    // SIZE to be cache-line aligned, and rejects the op otherwise. Surfaces that
    // fail it (a window buffer / layer whose bytearray landed wherever the heap
    // had room) were reaching this and logging
    //   E ppa_fill: out.buffer addr or out.buffer_size not aligned
    // several times per gesture on glass (2026-07-26) -- the fill fell back to the
    // CPU correctly, but only after a pointless full-buffer writeback and a driver
    // error line. Decline here instead: the caller's CPU path is the same either
    // way, minus the noise. The PSRAM line is the test: internal SRAM's line
    // divides it.
    if (((uintptr_t)buf & MOY_CACHE_MASK) != 0 || (len & MOY_CACHE_MASK) != 0) {
        return 0;
    }
    // The PPA fill colour is ARGB8888; expand the RGB565 the console works in.
    uint32_t r = (c565 >> 11) & 0x1F, g = (c565 >> 5) & 0x3F, bch = c565 & 0x1F;
    color_pixel_argb8888_data_t argb = {
        .r = (uint8_t)((r << 3) | (r >> 2)),
        .g = (uint8_t)((g << 2) | (g >> 4)),
        .b = (uint8_t)((bch << 3) | (bch >> 2)),
        .a = 0xFF,
    };
    ppa_fill_oper_config_t op = {
        .out = {
            .buffer = buf,
            .buffer_size = (uint32_t)len,
            .pic_w = (uint32_t)dw,
            .pic_h = (uint32_t)dh,
            .block_offset_x = (uint32_t)x,
            .block_offset_y = (uint32_t)y,
            .fill_cm = PPA_FILL_COLOR_MODE_RGB565,
        },
        .fill_block_w = (uint32_t)w,
        .fill_block_h = (uint32_t)h,
        .fill_argb_color = argb,
        .mode = PPA_TRANS_MODE_BLOCKING,
    };
    // Same cache contract as the SRM path: the IDF driver INVALIDATES the whole
    // out-picture buffer at submit, so every dirty CPU line in it must be
    // written back first or this frame's CPU drawing is silently discarded. The
    // whole buffer, not just the block -- the invalidate is not block-scoped.
    if (esp_cache_msync(buf, len,
                        ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_UNALIGNED) != ESP_OK) {
        return 0;
    }
    return ppa_do_fill(s_fill, &op) == ESP_OK;
}

// The fill moy_gfx's target lends its big blocks (moy_target_dma): the
// toolkit's grounds and a text view's ground, which draw in C through no
// canvas method, fill as the canvas's own big rects do.
static int ppa_target_fill(uint16_t *px, size_t cap, int dw, int x, int y, int w, int h,
                           uint16_t col) {
    if (dw <= 0) {
        return 0;
    }
    return ppa_fill_block(px, cap * sizeof(uint16_t), dw, (int)(cap / (size_t)dw), x, y, w, h,
                          col);
}

static bool table_trans_done_cb(ppa_client_handle_t client, ppa_event_data_t *edata,
                                void *user_data) {
    (void)client;
    (void)edata;
    (void)user_data;
    __atomic_fetch_add(&s_table_done, 1, __ATOMIC_RELAXED);
    BaseType_t hp = pdFALSE;
    fence_wake_from_isr(&hp);
    return hp == pdTRUE;
}

// The strokes that wait at once: two buffers' of a desk round a window or two
// (a dozen each round Settings').
#define MOY_TABLE_PENDING 32
// Below this many pixels a stroke is the CPU's: its hand-over would cost more.
#define MOY_TABLE_LEAST 2048

// The blend engine's client, made at the boot with the others: made with the
// first moving picture it would stand in the middle of the internal heap.
static void table_begin(void) {
    ppa_client_config_t cfg = {
        .oper_type = PPA_OPERATION_BLEND,
        .max_pending_trans_num = MOY_TABLE_PENDING,
        .data_burst_length = PPA_DATA_BURST_LENGTH_128,
    };
    if (ppa_register_client(&cfg, &s_blend) != ESP_OK) {
        s_blend = NULL;         // the CPU lays the strokes
        return;
    }
    ppa_event_callbacks_t cbs = { .on_trans_done = table_trans_done_cb };
    ppa_client_register_event_callbacks(s_blend, &cbs);
}

static void table_end(void) {
    if (s_blend != NULL) {
        table_wait();
        ppa_unregister_client(s_blend);
        s_blend = NULL;
    }
}

// table(words) -> True once the engine's table holds them (moy_gfx.table's
// 256): every stroke that reads the table before has landed first.
static mp_obj_t moy_ppa_table(mp_obj_t words_in) {
    mp_buffer_info_t w;
    mp_get_buffer_raise(words_in, &w, MP_BUFFER_READ);
    if (w.len < 1024 || s_blend == NULL || !table_wait()) {
        return mp_const_false;
    }
    const uint32_t *p = w.buf;
    ppa_ll_blend_enable_clut_mem(&PPA);
    ppa_ll_configure_clut_access_mode(&PPA, false);
    for (uint32_t i = 0; i < 256; i++) {
        ppa_ll_blend_wr_rx_bg_clut_data_by_mem(&PPA, i, p[i]);
    }
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_1(moy_ppa_table_obj, moy_ppa_table);

// Block (x, y, w, h) of `dst`, dw x dh RGB565, queued: `pix` through the
// table (NULL: the block as it stands) under `plane` (NULL: under nothing,
// which reads the picture alone).
static bool table_stroke(uint16_t *dst, int dw, int dh, const uint8_t *pix,
                         const moy_table_plane_t *plane, int x, int y, int w, int h) {
    ppa_blend_oper_config_t op = {
        .in_bg = {.buffer = pix != NULL ? (const void *)pix : (const void *)dst,
                  .pic_w = (uint32_t)dw, .pic_h = (uint32_t)dh,
                  .block_w = (uint32_t)w, .block_h = (uint32_t)h,
                  .block_offset_x = (uint32_t)x, .block_offset_y = (uint32_t)y,
                  .blend_cm = pix != NULL ? PPA_BLEND_COLOR_MODE_L8
                                          : PPA_BLEND_COLOR_MODE_RGB565},
        .out = {.buffer = dst, .buffer_size = (uint32_t)dw * (uint32_t)dh * 2u,
                .pic_w = (uint32_t)dw, .pic_h = (uint32_t)dh,
                .block_offset_x = (uint32_t)x, .block_offset_y = (uint32_t)y,
                .blend_cm = PPA_BLEND_COLOR_MODE_RGB565},
        .bg_alpha_update_mode = PPA_ALPHA_FIX_VALUE,
        .bg_alpha_fix_val = 255,
        .mode = PPA_TRANS_MODE_NON_BLOCKING,
        .caches_synced = true,          // (strokes', and table_source's)
    };
    if (plane != NULL) {
        op.in_fg = (ppa_in_pic_blk_config_t){
            .buffer = plane->px, .pic_w = (uint32_t)plane->w, .pic_h = (uint32_t)plane->h,
            .block_w = (uint32_t)w, .block_h = (uint32_t)h,
            .block_offset_x = (uint32_t)(x - plane->x),
            .block_offset_y = (uint32_t)(y - plane->y),
            .blend_cm = PPA_BLEND_COLOR_MODE_ARGB8888};
        op.fg_alpha_update_mode = PPA_ALPHA_NO_CHANGE;
    } else {
        op.in_fg = op.in_bg;
        op.fg_alpha_update_mode = PPA_ALPHA_FIX_VALUE;
        op.fg_alpha_fix_val = 0;
    }
    // no room among the waiting: the ones ahead land first
    if (s_table_sub - s_table_done >= MOY_TABLE_PENDING && !table_wait()) {
        return false;
    }
    s_table_sub++;
    if (ppa_do_blend(s_blend, &op) != ESP_OK) {
        s_table_sub--;
        return false;
    }
    return true;
}

static moy_table_plane_t *table_plane(mp_obj_t o, moy_table_plane_t *p) {
    if (o == mp_const_none) {
        return NULL;
    }
    mp_obj_t *v;
    mp_obj_get_array_fixed_n(o, 5, &v);
    mp_buffer_info_t b;
    mp_get_buffer_raise(v[0], &b, MP_BUFFER_READ);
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

// strokes(dst, dw, dh, pix, words, strokes, n, over, edge) -> whether they are
// on their way: moy_gfx.strokes on the blend engine, through the table loaded
// last, but the small ones, which are done here. The CPU has drawn all it
// will of these rows of `dst` until table_done(): what its cache holds of them
// is written back and dropped once, for all the blocks (the driver's own sync
// goes over whole rows of each picture, for each block). `pix` and the planes are table_source's.
static mp_obj_t moy_ppa_strokes(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    mp_buffer_info_t dst, pix, words, st;
    mp_get_buffer_raise(a[0], &dst, MP_BUFFER_WRITE);
    int dw = mp_obj_get_int(a[1]), dh = mp_obj_get_int(a[2]), n = mp_obj_get_int(a[6]);
    mp_get_buffer_raise(a[3], &pix, MP_BUFFER_READ);
    mp_get_buffer_raise(a[4], &words, MP_BUFFER_READ);
    mp_get_buffer_raise(a[5], &st, MP_BUFFER_READ);
    moy_table_plane_t po, pe, *over = table_plane(a[7], &po), *edge = table_plane(a[8], &pe);
    if (s_blend == NULL || dw <= 0 || dh <= 0 || n < 0
        || dst.len < (size_t)dw * (size_t)dh * 2u || pix.len < (size_t)dw * (size_t)dh
        || words.len < 1024 || st.len / (2 * MOY_TABLE_STROKE) < (size_t)n
        || ((uintptr_t)dst.buf & MOY_CACHE_MASK) != 0
        || (((size_t)dw * 2u) & MOY_CACHE_MASK) != 0
        || !mg_strokes_ok(st.buf, n, dw, dh, pix.buf, over, edge)) {
        return mp_const_false;
    }
    int y0 = dh, y1 = 0;
    const int16_t *s = st.buf;
    for (int k = 0; k < n; k++, s += MOY_TABLE_STROKE) {
        if (s[3] * s[4] < MOY_TABLE_LEAST) {
            mg_stroke(dst.buf, dw, pix.buf, words.buf, over, edge, s);
        } else {
            y0 = s[2] < y0 ? s[2] : y0;
            y1 = s[2] + s[4] > y1 ? s[2] + s[4] : y1;
        }
    }
    if (y1 <= y0) {
        return mp_const_true;
    }
    size_t row = (size_t)dw * 2u;
    if (esp_cache_msync((uint8_t *)dst.buf + row * (size_t)y0, row * (size_t)(y1 - y0),
                        ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_INVALIDATE)
        != ESP_OK) {
        return mp_const_false;
    }
    s = st.buf;
    for (int k = 0; k < n; k++, s += MOY_TABLE_STROKE) {
        if (s[3] * s[4] < MOY_TABLE_LEAST) {
            continue;
        }
        const moy_table_plane_t *p = s[0] & MOY_TABLE_OVER   ? over
                                     : s[0] & MOY_TABLE_EDGE ? edge
                                                             : NULL;
        if (!table_stroke(dst.buf, dw, dh, pix.buf, p, s[1], s[2], s[3], s[4])
            || (s[0] == (MOY_TABLE_OVER | MOY_TABLE_EDGE)
                && !table_stroke(dst.buf, dw, dh, NULL, edge, s[1], s[2], s[3], s[4]))) {
            return mp_const_false;
        }
    }
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_ppa_strokes_obj, 9, 9, moy_ppa_strokes);

// table_source(buf): the CPU wrote these pixels, a picture's or a plane's, for
// strokes to read: what its cache holds of them goes to the memory.
static mp_obj_t moy_ppa_table_source(mp_obj_t buf_in) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(buf_in, &b, MP_BUFFER_READ);
    return mp_obj_new_bool(b.len == 0 || esp_cache_msync(b.buf, b.len, ESP_CACHE_MSYNC_FLAG_DIR_C2M
                                                     | ESP_CACHE_MSYNC_FLAG_UNALIGNED) == ESP_OK);
}
static MP_DEFINE_CONST_FUN_OBJ_1(moy_ppa_table_source_obj, moy_ppa_table_source);

// table_sync(): every stroke has landed. table_done(): whether they have.
static mp_obj_t moy_ppa_table_sync(void) {
    return mp_obj_new_bool(table_wait());
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_ppa_table_sync_obj, moy_ppa_table_sync);

static mp_obj_t moy_ppa_table_done(void) {
    return mp_obj_new_bool(table_landed(NULL));
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_ppa_table_done_obj, moy_ppa_table_done);

// fill(dst, dw, dh, x, y, w, h, rgb565) -> True when the PPA took it: the
// (x, y, w, h) block of an RGB565 picture, filled on the DMA engine.
static mp_obj_t moy_ppa_fill(size_t n_args, const mp_obj_t *args) {
    (void)n_args;
    mp_buffer_info_t dst;
    mp_get_buffer_raise(args[0], &dst, MP_BUFFER_WRITE);
    return mp_obj_new_bool(ppa_fill_block(dst.buf, dst.len, mp_obj_get_int(args[1]),
                                          mp_obj_get_int(args[2]), mp_obj_get_int(args[3]),
                                          mp_obj_get_int(args[4]), mp_obj_get_int(args[5]),
                                          mp_obj_get_int(args[6]),
                                          (uint32_t)(mp_obj_get_int(args[7]) & 0xFFFF)));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_ppa_fill_obj, 8, 8, moy_ppa_fill);

static const mp_rom_map_elem_t moy_ppa_module_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_ppa) },
    { MP_ROM_QSTR(MP_QSTR_init), MP_ROM_PTR(&moy_ppa_init_obj) },
    { MP_ROM_QSTR(MP_QSTR_deinit), MP_ROM_PTR(&moy_ppa_deinit_obj) },
    { MP_ROM_QSTR(MP_QSTR_CACHE_LINE), MP_ROM_INT(MOY_L2_LINE) },
    { MP_ROM_QSTR(MP_QSTR_blit_scale), MP_ROM_PTR(&moy_ppa_blit_scale_obj) },
    { MP_ROM_QSTR(MP_QSTR_fill), MP_ROM_PTR(&moy_ppa_fill_obj) },
    { MP_ROM_QSTR(MP_QSTR_blit_async), MP_ROM_PTR(&moy_ppa_blit_async_obj) },
    { MP_ROM_QSTR(MP_QSTR_table), MP_ROM_PTR(&moy_ppa_table_obj) },
    { MP_ROM_QSTR(MP_QSTR_strokes), MP_ROM_PTR(&moy_ppa_strokes_obj) },
    { MP_ROM_QSTR(MP_QSTR_table_source), MP_ROM_PTR(&moy_ppa_table_source_obj) },
    { MP_ROM_QSTR(MP_QSTR_table_sync), MP_ROM_PTR(&moy_ppa_table_sync_obj) },
    { MP_ROM_QSTR(MP_QSTR_table_done), MP_ROM_PTR(&moy_ppa_table_done_obj) },
    { MP_ROM_QSTR(MP_QSTR_rotate), MP_ROM_PTR(&moy_ppa_rotate_obj) },
    { MP_ROM_QSTR(MP_QSTR_rotate_scale), MP_ROM_PTR(&moy_ppa_rotate_scale_obj) },
    { MP_ROM_QSTR(MP_QSTR_rotate_bounce), MP_ROM_PTR(&moy_ppa_rotate_bounce_obj) },
    { MP_ROM_QSTR(MP_QSTR_copy_scale), MP_ROM_PTR(&moy_ppa_copy_scale_obj) },
    { MP_ROM_QSTR(MP_QSTR_dma_copy), MP_ROM_PTR(&moy_ppa_dma_copy_obj) },
    { MP_ROM_QSTR(MP_QSTR_copy), MP_ROM_PTR(&moy_ppa_copy_obj) },
    { MP_ROM_QSTR(MP_QSTR_fbcpy), MP_ROM_PTR(&moy_ppa_fbcpy_obj) },
    { MP_ROM_QSTR(MP_QSTR_fbcpy_wait), MP_ROM_PTR(&moy_ppa_fbcpy_wait_obj) },
    { MP_ROM_QSTR(MP_QSTR_fbcpy_busy), MP_ROM_PTR(&moy_ppa_fbcpy_busy_obj) },
    { MP_ROM_QSTR(MP_QSTR_fbcpy_stats), MP_ROM_PTR(&moy_ppa_fbcpy_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_shift_in), MP_ROM_PTR(&moy_ppa_shift_in_obj) },
    { MP_ROM_QSTR(MP_QSTR_shift_in_stats), MP_ROM_PTR(&moy_ppa_shift_in_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_snap), MP_ROM_PTR(&moy_ppa_snap_obj) },
    { MP_ROM_QSTR(MP_QSTR_snap_wait), MP_ROM_PTR(&moy_ppa_snap_wait_obj) },
    { MP_ROM_QSTR(MP_QSTR_snap_stats), MP_ROM_PTR(&moy_ppa_snap_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_copy_release), MP_ROM_PTR(&moy_ppa_copy_release_obj) },
    { MP_ROM_QSTR(MP_QSTR_rotate_bounce_stats), MP_ROM_PTR(&moy_ppa_rotate_bounce_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_crisp_release), MP_ROM_PTR(&moy_ppa_crisp_release_obj) },
    { MP_ROM_QSTR(MP_QSTR_sync), MP_ROM_PTR(&moy_ppa_sync_obj) },
    { MP_ROM_QSTR(MP_QSTR_wait), MP_ROM_PTR(&moy_ppa_wait_obj) },
    { MP_ROM_QSTR(MP_QSTR_done), MP_ROM_PTR(&moy_ppa_done_obj) },
    { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&moy_ppa_stats_obj) },
};
static MP_DEFINE_CONST_DICT(moy_ppa_module_globals, moy_ppa_module_globals_table);

const mp_obj_module_t moy_ppa_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&moy_ppa_module_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_ppa, moy_ppa_module);
