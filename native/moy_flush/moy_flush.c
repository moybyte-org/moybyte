// moy_flush: the shared banded-flush engine. See moy_flush.h for the split,
// the handoff protocol and the reset-order invariant -- every paragraph of it
// was learned on one of the two boards this file now serves, and this .c is
// only the mechanism those paragraphs describe.

#include "py/runtime.h"
#include "py/objtuple.h"
#include "py/mphal.h"
#include "py/mpthread.h"

#include "freertos/idf_additions.h"   // xTaskCreatePinnedToCore

#include "esp_heap_caps.h"

#include "moy_flush.h"

moy_flush_state_t moy_flush = { .frame_clean = true, .feed_us = -1,
                                .feed_last_us = -1 };

static const moy_flush_ops_t *s_ops;

// THE LEND (moy_flush.h): the task the engine is lent to (NULL: the VM's),
// and the frame another task kicked meanwhile.
static TaskHandle_t volatile s_lend_to;
static const uint8_t *s_lend_src;
static int s_lend_rows;
static portMUX_TYPE s_lend_mux = portMUX_INITIALIZER_UNLOCKED;

// Whether the engine is lent to a task other than the caller.
static inline bool lent_away(void) {
    TaskHandle_t t = s_lend_to;
    return t != NULL && t != xTaskGetCurrentTaskHandle();
}

void moy_flush_lend(void) {
    portENTER_CRITICAL(&s_lend_mux);
    s_lend_src = NULL;
    s_lend_rows = 0;
    s_lend_to = xTaskGetCurrentTaskHandle();
    portEXIT_CRITICAL(&s_lend_mux);
}

const uint8_t *moy_flush_lend_back(int *rows) {
    portENTER_CRITICAL(&s_lend_mux);
    const uint8_t *src = s_lend_src;
    *rows = s_lend_rows;
    s_lend_src = NULL;
    if (src == NULL) {
        s_lend_to = NULL;
    }
    portEXIT_CRITICAL(&s_lend_mux);
    return src;
}

uint8_t *moy_flush_slot(int i, size_t *n) {
    if (s_ops == NULL || i < 0 || i >= s_ops->bounce_slots) {
        return NULL;
    }
    *n = s_ops->band_bytes;
    return moy_flush.bounce[i];
}

// A kick while the engine is lent away: the frame owed to the glass.
static bool lend_keep(const uint8_t *src, int frame_rows) {
    if (s_lend_to == NULL) {
        return false;
    }
    bool kept = false;
    portENTER_CRITICAL(&s_lend_mux);
    if (lent_away()) {
        s_lend_src = src;
        s_lend_rows = frame_rows;
        kept = true;
    }
    portEXIT_CRITICAL(&s_lend_mux);
    return kept;
}

// THE BAND-GAP GATE (moy_flush.h): a mutex the feeder holds for its frame
// and steps out of between bands while another device's transaction waits,
// made when a device first opens it.
typedef struct {
    SemaphoreHandle_t mx;
    volatile uint32_t want;
    volatile uint32_t held;             // frames the feeder ran holding it
    volatile uint32_t n, us;
} gate_t;
static gate_t *volatile s_gate;

static void gate_wake(void) {
    TaskHandle_t t = (TaskHandle_t)moy_flush.task;
    if (t != NULL) {
        xTaskNotifyGive(t);
    }
}

bool moy_flush_gate_open(void) {
    if (s_gate != NULL) {
        return true;
    }
    if (moy_flush.task == NULL) {
        return false;
    }
    gate_t *g = heap_caps_calloc(1, sizeof(*g), MALLOC_CAP_SPIRAM);
    if (g == NULL) {
        return false;
    }
    static StaticSemaphore_t mx;        // a heap block here would be made in mid session
    g->mx = xSemaphoreCreateBinaryStatic(&mx);  // no mutex: moy_platform.h, THE TURN
    xSemaphoreGive(g->mx);
    MOY_FLUSH_HANDOFF_BARRIER();
    s_gate = g;
    // A frame the feeder began before the gate existed runs without it: wait
    // for it to end, or for a frame that holds the gate to begin.
    for (int i = 0; i < 200 && moy_flush.frame_busy && g->held == 0; i++) {
        vTaskDelay(1);
    }
    return true;
}

void moy_flush_gate_take(void) {
    gate_t *g = s_gate;
    if (g == NULL) {
        return;
    }
    __atomic_add_fetch(&g->want, 1u, __ATOMIC_SEQ_CST);
    gate_wake();
    xSemaphoreTake(g->mx, portMAX_DELAY);
}

void moy_flush_gate_give(void) {
    gate_t *g = s_gate;
    if (g == NULL) {
        return;
    }
    xSemaphoreGive(g->mx);
    __atomic_sub_fetch(&g->want, 1u, __ATOMIC_SEQ_CST);
    gate_wake();
}

void moy_flush_gate_stats(uint32_t *n, uint32_t *us) {
    gate_t *g = s_gate;
    *n = g != NULL ? g->n : 0;
    *us = g != NULL ? g->us : 0;
}

// The feeder steps aside, every band it queued done: the waiters run their
// transactions, then it takes the bus back.
static void gate_yield(gate_t *g, int64_t deadline) {
    uint32_t t0 = (uint32_t)esp_timer_get_time();
    xSemaphoreGive(g->mx);
    while (g->want != 0 && esp_timer_get_time() < deadline) {
        ulTaskNotifyTake(pdTRUE, 1);
    }
    xSemaphoreTake(g->mx, portMAX_DELAY);
    g->n++;
    g->us += (uint32_t)esp_timer_get_time() - t0;
}

// ---------------------------------------------------------------------------
// The feeder
// ---------------------------------------------------------------------------

// Synthesize + queue every band whose bounce slot has freed. One board-side
// band synthesis (a memcpy on the T-Deck, a rotate/fold gather on the
// Guition) and one transport queue call per band, neither of which may block:
// the whole point of the split is that the feeder returns to its wait between
// bands so the done-ISR paces it.
//
// Runs on the FEEDER task only. Errors LATCH instead of raising -- this task
// has no MP context (an nlr raise here would abort) -- and the latch also
// disarms the guard below, so a failed queue stops the feed for this frame.
static void moy_flush_pump(void) {
    if (moy_flush.in_pump || moy_flush.bnc_total == 0
            || moy_flush.bnc_next >= moy_flush.bnc_total
            || moy_flush.tx_err != ESP_OK) {
        return;
    }
    moy_flush.in_pump = true;
    uint32_t p0 = (uint32_t)esp_timer_get_time();
    const int slots = s_ops->bounce_slots;
    const int band_rows = s_ops->band_rows;
    const int total = moy_flush.bnc_total;
    int k = moy_flush.bnc_next;
    while (k < total && (int32_t)moy_flush.done >= k - (slots - 1)) {
        // Pacing probe: about to feed band k while everything already queued
        // has COMPLETED means the transport has been idle since that last
        // completion. Band 0 follows a drained bus by design, never a gap.
        if (k > 0 && moy_flush.done >= moy_flush.target) {
            uint32_t gap = (uint32_t)esp_timer_get_time() - moy_flush.done_us;
            if (gap > 0 && gap < 1000000u) {   // a torn/absurd read is not a gap
                moy_flush.idle_us += gap;
                moy_flush.idle_n++;
            }
        }
        int y = k * band_rows;
        int rows = (y + band_rows <= moy_flush.frame_rows)
                   ? band_rows : (moy_flush.frame_rows - y);
        esp_err_t err = s_ops->queue_band(moy_flush.bounce[k % slots],
                                          moy_flush.bnc_src, k, y, rows,
                                          k == total - 1);
        if (err != ESP_OK) {
            moy_flush.tx_err = err;
            moy_flush.tx_errs++;
            break;
        }
        moy_flush.target++;
        k++;
        moy_flush.bnc_next = k;
    }
    uint32_t now = (uint32_t)esp_timer_get_time();
    moy_flush.pump_us += now - p0;
    if (moy_flush.bnc_next >= moy_flush.bnc_total && moy_flush.feed_us < 0) {
        moy_flush.feed_us = (int32_t)(now - moy_flush.kick_us);
    }
    moy_flush.in_pump = false;
}

// One whole flush, on core 0: arm the panel, then feed every band as its slot
// frees -- SLEEPING on the completion ISR's task notify rather than spinning
// or waiting out a timer -- then wait the tail out, then release.
static void moy_flush_run_frame(void) {
    bool ok = true;
    gate_t *g = s_gate;                 // this frame's: one made mid-frame waits for the next
    if (g != NULL) {
        xSemaphoreTake(g->mx, portMAX_DELAY);
        g->held++;
    }
    esp_err_t err = s_ops->frame_begin();
    if (err != ESP_OK) {
        moy_flush.tx_err = err;
        moy_flush.tx_errs++;
        ok = false;
        goto done;
    }
    // THE RESET-ORDER INVARIANT (moy_flush.h): the counters restart here,
    // after the arm, never at kick.
    moy_flush.done = 0;
    moy_flush.target = 0;
    moy_flush.flush_t0 = esp_timer_get_time();
    moy_flush.kick_us = (uint32_t)moy_flush.flush_t0;
    int64_t deadline = moy_flush.flush_t0 + MOY_FLUSH_TIMEOUT_US;
    // A queue error stops the FEED (there is no point synthesizing more bands
    // into a stream the transport refused) but the tail wait below still
    // runs: already-queued bands are unaffected and still reading a slot.
    while (moy_flush.bnc_next < moy_flush.bnc_total
            && moy_flush.tx_err == ESP_OK) {
        if (g != NULL && g->want != 0) {
            // A transaction waits for the bus: queue nothing more, let the
            // bands in flight finish, then step aside.
            if (moy_flush.done >= moy_flush.target) {
                gate_yield(g, deadline);
                continue;
            }
            if (esp_timer_get_time() > deadline) {
                ok = false;
                break;
            }
            ulTaskNotifyTake(pdTRUE, 2);
            continue;
        }
        int before = moy_flush.bnc_next;
        moy_flush_pump();
        if (moy_flush.bnc_next == before && moy_flush.tx_err == ESP_OK) {
            if (esp_timer_get_time() > deadline) {
                ok = false;
                break;
            }
            // The done-ISR's notify is the wake; the tick timeout is only
            // insurance. 2 ticks, NOT pdMS_TO_TICKS(a small ms): FREERTOS_HZ
            // is 100 on these builds, so pdMS_TO_TICKS(5) is ZERO ticks -- a
            // busy spin (moy_axs's lesson, kept).
            ulTaskNotifyTake(pdTRUE, 2);
        }
    }
    // Whatever was QUEUED must finish before this frame may be handed back as
    // done -- this is the promise the T-Deck's SD fence relies on.
    //
    // IT HOLDS ON A LATCHED ERROR TOO, and did not until 2026-08-28: this
    // condition carried `tx_err == ESP_OK`, so the ONE path the comment above
    // singles out as leaving bands on the wire was the one path that did not
    // wait for them. A failed queue refuses ONE band; every band already
    // handed to the transport is still shipping out of a bounce slot, and
    // returning here told the VM the bus was quiet. What the VM does next with
    // a quiet-looking bus is the hazard: moy_lcd_sd_guard(on) drains and then
    // opens an sdspi session on the shared host (the documented hang -- gray
    // screen, dead USB, no panic), and moy_axs's frame_end closes the CS
    // chain and releases the bus on the strength of this promise -- its own
    // bounded wait on done/target is a fence for the FAILURE paths, not a
    // substitute for it.
    //
    // The wait costs nothing it could not already cost: the deadline is the
    // frame's ONE absolute fence (flush_t0 + MOY_FLUSH_TIMEOUT_US), shared
    // with the feed loop above, so a transport that has stopped completing
    // gives up here exactly where a timeout does -- and is counted as one.
    while (ok && moy_flush.done < moy_flush.target) {
        if (esp_timer_get_time() > deadline) {
            ok = false;
            break;
        }
        ulTaskNotifyTake(pdTRUE, 2);
    }
    if (ok && moy_flush.tx_err == ESP_OK) {
        moy_flush.flushes++;
        // kick -> LAST COMPLETION, taken from the ISR's own stamp, not from
        // the clock now: this task is reached late under the overlap, so
        // `now - flush_t0` would fold in scheduling latency. (The original
        // form of this lesson: tdeck_smoke.panel() sleeps 120ms between
        // flushes and would have reported the transfer as 120ms.)
        moy_flush.last_flush_us =
            moy_flush.done_us - (uint32_t)moy_flush.flush_t0;
        moy_flush.frame_clean = true;
    } else if (!ok) {
        moy_flush.timeouts++;
    }
done:
    // Runs on EVERY handoff, including a failed frame_begin.
    s_ops->frame_end(ok);
    if (g != NULL) {
        xSemaphoreGive(g->mx);
    }
    moy_flush.bnc_total = 0;
    moy_flush.bnc_next = 0;
    moy_flush.bnc_src = NULL;
    // LAST: hand the frame back (THE HANDOFF PROTOCOL in moy_flush.h).
    MOY_FLUSH_HANDOFF_BARRIER();
    moy_flush.frame_busy = false;
    xSemaphoreGive(moy_flush.done_sem);
}

static void moy_flush_task_fn(void *arg) {
    (void)arg;
    for (;;) {
        if (xSemaphoreTake(moy_flush.kick_sem, portMAX_DELAY) != pdTRUE) {
            continue;
        }
        if (moy_flush.task_exit) {
            break;
        }
        MOY_FLUSH_HANDOFF_BARRIER();
        moy_flush_run_frame();
    }
    moy_flush.task = NULL;
    vTaskDelete(NULL);
}

// ---------------------------------------------------------------------------
// Lifecycle
// ---------------------------------------------------------------------------

static void moy_flush_free_bounce(void) {
    for (int i = 0; i < MOY_FLUSH_MAX_SLOTS; i++) {
        if (moy_flush.bounce[i]) {
            heap_caps_free(moy_flush.bounce[i]);
            moy_flush.bounce[i] = NULL;
        }
    }
}

size_t moy_flush_sram(void) {
    size_t n = 0;
    for (int i = 0; i < MOY_FLUSH_MAX_SLOTS; i++) {
        if (moy_flush.bounce[i]) {
            n += heap_caps_get_allocated_size(moy_flush.bounce[i]);
        }
    }
    return n;
}

bool moy_flush_start(const moy_flush_ops_t *ops) {
    if (ops == NULL || ops->bounce_slots < 1
            || ops->bounce_slots > MOY_FLUSH_MAX_SLOTS) {
        return false;
    }
    // A stop that was never acknowledged leaves the old feeder alive with its
    // exit latch armed, still holding the OLD ops. Re-arming over it would
    // publish s_ops out from under a running frame and then hand the zombie
    // the next kick, which it would answer by exiting.
    if (moy_flush.task != NULL && moy_flush.task_exit) {
        return false;
    }
    s_ops = ops;
    for (int i = 0; i < ops->bounce_slots; i++) {
        if (moy_flush.bounce[i] == NULL) {
            moy_flush.bounce[i] = heap_caps_malloc(
                ops->band_bytes, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
            if (moy_flush.bounce[i] == NULL) {
                moy_flush_free_bounce();
                return false;
            }
        }
    }
    if (moy_flush.kick_sem == NULL) {
        moy_flush.kick_sem = xSemaphoreCreateBinary();
    }
    if (moy_flush.done_sem == NULL) {
        moy_flush.done_sem = xSemaphoreCreateBinary();
    }
    if (moy_flush.kick_sem == NULL || moy_flush.done_sem == NULL) {
        moy_flush_free_bounce();
        return false;
    }
    if (moy_flush.task == NULL) {
        moy_flush.task_exit = false;
        if (xTaskCreatePinnedToCore(moy_flush_task_fn, ops->task_name,
                                    MOY_FLUSH_FEED_STACK, NULL,
                                    MOY_FLUSH_FEED_PRIO,
                                    (TaskHandle_t *)&moy_flush.task,
                                    MOY_FLUSH_FEED_CORE) != pdPASS) {
            moy_flush_free_bounce();
            return false;
        }
    }
    return true;
}

bool moy_flush_stop(void) {
    if (lent_away()) {
        return false;
    }
    if (moy_flush.task != NULL) {
        moy_flush.task_exit = true;
        xSemaphoreGive(moy_flush.kick_sem);
        for (int i = 0; i < MOY_FLUSH_STOP_TIMEOUT_MS
                        && moy_flush.task != NULL; i++) {
            mp_hal_delay_ms(1);
        }
        if (moy_flush.task != NULL) {
            // GIVING UP FREES NOTHING. That task's queue_band still writes the
            // bounce slots and its done-ISR still notifies its handle, so the
            // slots stay allocated, the bookkeeping stays as the feeder left
            // it, and the exit latch stays ARMED so the task leaves whenever it
            // reaches its loop top. start() refuses to re-arm until it has.
            moy_flush.stop_fails++;
            return false;
        }
        moy_flush.task_exit = false;
    }
    moy_flush_free_bounce();
    moy_flush_reset();
    return true;
}

void moy_flush_reset(void) {
    if (lent_away()) {
        return;
    }
    moy_flush.bnc_total = 0;
    moy_flush.bnc_next = 0;
    moy_flush.bnc_src = NULL;
    moy_flush.frame_rows = 0;
    moy_flush.done = 0;
    moy_flush.target = 0;
    moy_flush.tx_err = ESP_OK;
    moy_flush.frame_busy = false;
}

// ---------------------------------------------------------------------------
// The VM side
// ---------------------------------------------------------------------------

void moy_flush_kick(const uint8_t *src, int frame_rows) {
    if (lend_keep(src, frame_rows)) {
        return;
    }
    // Latch the pacing of the frame that just finished (drain ran before this).
    moy_flush.pump_last_us = moy_flush.pump_us;
    moy_flush.idle_last_us = moy_flush.idle_us;
    moy_flush.idle_last_n = moy_flush.idle_n;
    moy_flush.feed_last_us = moy_flush.feed_us;
    moy_flush.block_last_us = moy_flush.block_us;
    moy_flush.pump_us = 0;
    moy_flush.idle_us = 0;
    moy_flush.idle_n = 0;
    moy_flush.feed_us = -1;
    moy_flush.block_us = 0;
    // A new frame starts on a clean error slate -- the previous one's latched
    // error has done its jobs by now (it disarmed the pump and stopped the
    // feeder's loop, it is counted in tx_errs, and the caller raised it before
    // calling here). Leaving it set would keep the pump disarmed.
    moy_flush.tx_err = ESP_OK;
    moy_flush.bnc_next = 0;
    moy_flush.bnc_src = src;
    moy_flush.frame_rows = frame_rows;
    moy_flush.bnc_total =
        (frame_rows + s_ops->band_rows - 1) / s_ops->band_rows;
    // done/target are NOT reset here -- see THE RESET-ORDER INVARIANT.
    moy_flush.frame_clean = false;
    // A stale done credit survives when drain's fast path never took the
    // semaphore; clear it so the next give is THIS frame's.
    xSemaphoreTake(moy_flush.done_sem, 0);
    MOY_FLUSH_HANDOFF_BARRIER();
    moy_flush.frame_busy = true;
    xSemaphoreGive(moy_flush.kick_sem);
}

// THE BATON. Two tasks may wait one frame out at once: the console's loop
// before its next kick, and a store op's gate on another task (the T-Deck's
// card shares the panel's bus: moy_lcd's sd_gate drains). The feeder gives
// done_sem once and the binary semaphore wakes one waiter, so the waiter
// that took the give to a frame handed back gives it on to the next; kick
// clears whatever credit the last one leaves (THE HANDOFF PROTOCOL).
static void moy_flush_wait(void) {
    bool took = false;
    for (int i = 0; moy_flush.frame_busy && i < 4; i++) {
        took |= xSemaphoreTake(moy_flush.done_sem, pdMS_TO_TICKS(300)) == pdTRUE;
    }
    MOY_FLUSH_HANDOFF_BARRIER();
    if (took && !moy_flush.frame_busy) {
        xSemaphoreGive(moy_flush.done_sem);
    }
}

bool moy_flush_drain(void) {
    if (lent_away()) {
        return true;
    }
    if (!moy_flush.frame_busy) {
        MOY_FLUSH_HANDOFF_BARRIER();
        return moy_flush.frame_clean;
    }
    uint32_t b0 = (uint32_t)esp_timer_get_time();
    MP_THREAD_GIL_EXIT();
    moy_flush_wait();
    MP_THREAD_GIL_ENTER();
    MOY_FLUSH_HANDOFF_BARRIER();
    moy_flush.block_us += (uint32_t)esp_timer_get_time() - b0;
    return moy_flush.frame_clean && !moy_flush.frame_busy;
}

bool moy_flush_kdrain(void) {
    if (lent_away()) {
        return true;
    }
    moy_flush_wait();
    MOY_FLUSH_HANDOFF_BARRIER();
    return moy_flush.frame_clean && !moy_flush.frame_busy;
}

esp_err_t moy_flush_take_err(void) {
    if (lent_away()) {
        return ESP_OK;
    }
    esp_err_t e = moy_flush.tx_err;
    moy_flush.tx_err = ESP_OK;
    return e;
}

// ---------------------------------------------------------------------------
// The meters
// ---------------------------------------------------------------------------

// stats() -> (flushes, last_flush_us). `last_flush_us` is the kick ->
// fully-out WALL span of the last completed frame, i.e. the real cost of
// moving the bytes. It does NOT shrink when the overlap lands -- the transfer
// still takes what it takes; what shrinks is how much of it the CPU waits
// for. That number is pump_stats()[5].
mp_obj_t moy_flush_stats_tuple(void) {
    mp_obj_t t[2] = {
        mp_obj_new_int_from_uint(moy_flush.flushes),
        mp_obj_new_int_from_uint(moy_flush.last_flush_us),
    };
    return mp_obj_new_tuple(2, t);
}

// pump_stats() -> (pump_us, idle_us, idle_n, feed_us, bands, blocked_us,
// timeouts, errs, stop_fails) for the last fully-shipped frame.
// `BandedCompositor.bounce_stats()` hands ALL NINE up -- to the PUMP diag line
// (#66 lever 4) on a board that has one, and to the dev channel's `state`
// snapshot on a board that does not (the Guition denies device_diag):
//   pump    CPU us inside the band feed -- the synthesis. Since the CORE-0
//           FEEDER this runs on core 0 and is NOT billed to the frame; it
//           stays reported because a rising value still means real work (and
//           a zero means the feeder never ran)
//   idle    us the transport sat starved because a band was fed after the
//           previous one had already finished. THE pacing number: ~0 means
//           the ceiling is real transfer time and a faster feeder buys nothing
//   gaps    how many bands were fed that late
//   feed    frame start -> last band queued
//   blocked us the VM CPU actually spent waiting in drain -- what the feeder
//           is supposed to drive toward ~0
//   timeouts / errs  both must stay 0. A queue error that happens during a
//           drain cannot be raised (drain must not throw into the frame loop),
//           so `errs` is the only place it is visible at all.
//   stopfails  deinit gave up waiting for the feeder and left the bounce slots
//           allocated rather than free memory an ISR may still touch. Also
//           must stay 0, and also cannot be raised: deinit refuses to tear the
//           transport down after one, so the console keeps running.
mp_obj_t moy_flush_pump_stats_tuple(int bands) {
    mp_obj_t t[9] = {
        mp_obj_new_int_from_uint(moy_flush.pump_last_us),
        mp_obj_new_int_from_uint(moy_flush.idle_last_us),
        mp_obj_new_int_from_uint(moy_flush.idle_last_n),
        mp_obj_new_int(moy_flush.feed_last_us),
        MP_OBJ_NEW_SMALL_INT(bands),
        mp_obj_new_int_from_uint(moy_flush.block_last_us),
        mp_obj_new_int_from_uint(moy_flush.timeouts),
        mp_obj_new_int_from_uint(moy_flush.tx_errs),
        mp_obj_new_int_from_uint(moy_flush.stop_fails),
    };
    return mp_obj_new_tuple(9, t);
}
