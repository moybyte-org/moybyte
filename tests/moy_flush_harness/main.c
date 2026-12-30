// The scenarios: native/moy_flush/moy_flush.c, EXECUTED (#208 rank 1).
//
// Each scenario runs in its own PROCESS (the pytest driver passes one name per
// run), because the engine's state is one file-scope struct plus a file-scope
// ops pointer -- sharing that between scenarios would make every one of them
// depend on the order of the others, which is the sort of coupling this file
// exists to catch, not to have.
//
// The board double below is the third consumer of moy_flush_ops_t, after
// moy_lcd and moy_axs. It keeps their shape (the three hooks run on the feeder
// and return esp_err_t; band geometry crosses in the ops struct) and adds the
// two things a real board cannot: it RECORDS every band it was handed, and it
// FAILS LOUDLY on the two hazards the engine's pacing exists to prevent -- a
// bounce slot rewritten while its DMA is still reading, and any write into a
// slot that has been handed back to the heap.
//
// WHAT THIS FILE DOES NOT REACH, so nobody reads its silence as coverage:
//   * the two HANDOFF BARRIERS. They are `__asm__ volatile ("" ::: "memory")`
//     -- a compile-time fence with no runtime behaviour at all, so no
//     scenario can distinguish their presence. What CAN be pinned is the
//     store ORDER either side of them, and both directions are
//     (frame_busy_clears_before_the_give, kick_marks_busy_before_the_give).
//   * the pump's `in_pump` reentrancy guard: moy_flush_pump is static and its
//     only caller is the feed loop, so there is no path that re-enters it.
//   * the feeder loop's `xSemaphoreTake(kick_sem, portMAX_DELAY) != pdTRUE`
//     continue: an infinite wait cannot time out.
//   * everything about a real transport -- band CONTENT, CS chains, DMA
//     alignment. That half is each board's, by design (moy_flush.h's split).
//
// MUTATION-CHECKED (2026-08-28): 42 perturbations of moy_flush.c/.h, 40 red.
// The two survivors are equivalent mutants and both are noted at their sites
// below -- the pump's absurd-gap ceiling (unreachable while the `k > 0` guard
// stands) and its write-once feed_us guard (the pump cannot re-enter the
// branch inside one frame). Anything else that survives a perturbation here is
// a hole in these scenarios, not a clause that does not matter.

#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "esp_heap_caps.h"
#include "freertos/idf_additions.h"
#include "harness.h"
#include "moy_flush.h"
#include "moy_fold.h"

// ---------------------------------------------------------------------------
// The board double
// ---------------------------------------------------------------------------

#define BAND_ROWS   40
#define BAND_W      480                       // the Guition's landscape width
#define BAND_BYTES  (BAND_ROWS * BAND_W * 2)
#define PANEL_ROWS  320
#define FULL_BANDS  (PANEL_ROWS / BAND_ROWS)  // 8

typedef struct {
    int k, y, rows;
    bool last;
    const uint8_t *slot;
    uint32_t done_at;                 // moy_flush.done when this band was fed
    int64_t t_in, t_out;
} band_rec_t;

static struct {
    // configuration
    esp_err_t begin_err;
    int64_t begin_block_us;
    int64_t end_block_us;
    bool begin_recycles;              // esp_lcd's tx_param, which recycles every
                                      // in-flight color transaction before its
                                      // command -- the T-Deck's recovery path
    esp_err_t queue_err;
    int queue_err_at;
    int64_t synth_us;                 // CPU the band synthesis costs
    int64_t tx_us;                    // one band on the wire; <0 = no completion
    bool tx_inline;                   // the completion ISR lands before
                                      // queue_band returns -- an interrupt is
                                      // allowed to arrive at any instruction
    int slots;
    const uint8_t *expect_src;
    bool fold_synth;                  // queue_band synthesizes a folded
                                      // band through moy_fold_band, the
                                      // way both boards do, and captures it

    // observation
    int begin_calls, end_calls;
    uint32_t done_at_begin[8], target_at_begin[8], done_after_begin[8];
    int64_t t_after_begin;
    bool end_ok[8];
    band_rec_t bands[FULL_BANDS * 4];
    int nbands;
    bool slot_busy[MOY_FLUSH_MAX_SLOTS];
    int slot_band[MOY_FLUSH_MAX_SLOTS];
    int stale[FULL_BANDS * 4];
    int nstale;
    int64_t bus_free_at;
} B;

static uint8_t g_fb[PANEL_ROWS * BAND_W * 2];

static void fold_capture(const uint8_t *slot, int y, int rows);

static void bd_complete(void *arg) {
    int k = (int)(intptr_t)arg;
    // Until this instant the DMA was READING that slot. Anything that handed
    // it back to the heap in the meantime -- moy_flush_stop() after a frame
    // that was returned with the bus still live -- is caught here, which is
    // how this file proves the hazard and not merely the patch.
    const uint8_t *slot = B.bands[k].slot;
    if (slot != NULL && h_is_freed(slot)) {
        h_fail("band %d's DMA completed out of a bounce slot that had already "
               "been freed -- the frame was handed back with the bus live", k);
    }
    B.slot_busy[k % B.slots] = false;         // the DMA has let the slot go
    moy_flush_band_done_from_isr();
}

static esp_err_t bd_frame_begin(void) {
    int n = B.begin_calls < 8 ? B.begin_calls : 7;
    B.done_at_begin[n] = moy_flush.done;
    B.target_at_begin[n] = moy_flush.target;
    B.begin_calls++;
    if (B.begin_block_us) { h_block_us(B.begin_block_us); }
    if (B.begin_recycles) {
        for (int i = 0; i < B.nstale; i++) {
            int k = B.stale[i];
            B.slot_busy[k % B.slots] = false;
            moy_flush_band_done_from_isr();
        }
        B.nstale = 0;
    }
    B.done_after_begin[n] = moy_flush.done;
    if (B.begin_err != ESP_OK) { return B.begin_err; }
    B.bus_free_at = h_now();
    B.t_after_begin = h_now();
    return ESP_OK;
}

static esp_err_t bd_queue_band(uint8_t *slot, const uint8_t *src, int k, int y,
                               int rows, bool last) {
    CHECK(slot != NULL);
    CHECK_EQ(k, B.nbands);                       // fed in order, one at a time
    CHECK(slot == moy_flush.bounce[k % B.slots]);   // the engine picks the slot
    if (h_is_freed(slot)) {
        h_fail("band %d was synthesized into a bounce slot that has been freed",
               k);
    }
    CHECK(src == B.expect_src);
    if (B.slot_busy[k % B.slots]) {
        h_fail("band %d overwrote bounce slot %d while band %d was still "
               "reading it", k, k % B.slots, B.slot_band[k % B.slots]);
    }
    band_rec_t *r = &B.bands[B.nbands++];
    r->k = k;
    r->y = y;
    r->rows = rows;
    r->last = last;
    r->slot = slot;
    r->done_at = moy_flush.done;
    r->t_in = h_now();
    if (B.fold_synth && moy_fold.inflight) {
        moy_fold_band(slot, BAND_W, y, rows);
        fold_capture(slot, y, rows);
    } else {
        memset(slot, 0xA5, (size_t)rows * BAND_W * 2);
    }
    h_advance(B.synth_us);
    r->t_out = h_now();
    if (B.queue_err != ESP_OK && k == B.queue_err_at) { return B.queue_err; }
    B.slot_busy[k % B.slots] = true;
    B.slot_band[k % B.slots] = k;
    if (B.tx_inline) {
        bd_complete((void *)(intptr_t)k);
    } else if (B.tx_us >= 0) {
        int64_t start = h_now() > B.bus_free_at ? h_now() : B.bus_free_at;
        B.bus_free_at = start + B.tx_us;         // one transport, bands serial
        h_at(B.bus_free_at, bd_complete, (void *)(intptr_t)k);
    } else {
        B.stale[B.nstale++] = k;                 // in flight, never completing
    }
    return ESP_OK;
}

static void bd_frame_end(bool ok) {
    if (B.end_calls < 8) { B.end_ok[B.end_calls] = ok; }
    B.end_calls++;
    // Both boards clear the fold's in-flight latch here, and the fence's
    // termination depends on it: model that, not a simplification of it.
    moy_fold_end();
    if (B.end_block_us) { h_block_us(B.end_block_us); }
}

static const moy_flush_ops_t OPS2 = {
    bd_frame_begin, bd_queue_band, bd_frame_end, "moyflush_feed",
    BAND_ROWS, BAND_BYTES, 2,
};

static const moy_flush_ops_t OPS1 = {
    bd_frame_begin, bd_queue_band, bd_frame_end, "moyflush_feed",
    BAND_ROWS, BAND_BYTES, 1,
};

static void bd_defaults(const moy_flush_ops_t *ops) {
    memset(&B, 0, sizeof B);
    B.slots = ops->bounce_slots;
    B.synth_us = 100;
    B.tx_us = 500;
    B.queue_err_at = -1;
    B.expect_src = g_fb;
}

static void bd_start(const moy_flush_ops_t *ops) {
    bd_defaults(ops);
    CHECK(moy_flush_start(ops));
}

static void bd_clear_bands(void) {
    B.nbands = 0;
    B.begin_calls = 0;
    B.end_calls = 0;
}

static bool run_frame(int rows) {
    B.expect_src = g_fb;
    moy_flush_kick(g_fb, rows);
    return moy_flush_drain();
}

// The band table, printed with any failure that reaches for it.
static void dump_bands(void) {
    for (int i = 0; i < B.nbands; i++) {
        band_rec_t *r = &B.bands[i];
        printf("  band %d y=%d rows=%d last=%d done_at=%u in=%lld out=%lld\n",
               r->k, r->y, r->rows, (int)r->last, r->done_at,
               (long long)r->t_in, (long long)r->t_out);
    }
    fflush(stdout);
}

// ---------------------------------------------------------------------------
// The feed
// ---------------------------------------------------------------------------

static void sc_normal_frame(void) {
    bd_start(&OPS2);
    CHECK(run_frame(PANEL_ROWS));

    CHECK_EQ(B.begin_calls, 1);
    CHECK_EQ(B.end_calls, 1);
    CHECK_EQ(B.end_ok[0], true);
    if (B.nbands != FULL_BANDS) { dump_bands(); }
    CHECK_EQ(B.nbands, FULL_BANDS);
    for (int k = 0; k < FULL_BANDS; k++) {
        CHECK_EQ(B.bands[k].k, k);
        CHECK_EQ(B.bands[k].y, k * BAND_ROWS);
        CHECK_EQ(B.bands[k].rows, BAND_ROWS);
        CHECK_EQ(B.bands[k].last, k == FULL_BANDS - 1);
        CHECK(B.bands[k].slot == moy_flush.bounce[k % 2]);
    }
    CHECK_EQ(moy_flush.flushes, 1);
    CHECK_EQ(moy_flush.timeouts, 0);
    CHECK_EQ(moy_flush.tx_errs, 0);
    CHECK_EQ(moy_flush.frame_clean, true);
    CHECK_EQ(moy_flush.frame_busy, false);
    CHECK_EQ(moy_flush.done, FULL_BANDS);
    CHECK_EQ(moy_flush.target, FULL_BANDS);
    // The bookkeeping is handed back with the frame: a leftover bnc_total would
    // re-feed a dead frame's bands into a window that no longer describes them.
    CHECK_EQ(moy_flush.bnc_total, 0);
    CHECK_EQ(moy_flush.bnc_next, 0);
    CHECK(moy_flush.bnc_src == NULL);
    CHECK_EQ(moy_flush_take_err(), ESP_OK);
    CHECK_EQ(h_pending_events(), 0);
}

// A gate opened while a frame runs without it: open returns only once that
// frame is done, so the device's first transaction never meets a band; and
// before it is opened take and give do nothing and cost no allocation.
static void sc_gate_opened_mid_frame_waits_it_out(void) {
    bd_start(&OPS2);
    uint32_t n, us;
    moy_flush_gate_stats(&n, &us);
    CHECK_EQ(n, 0u);
    B.expect_src = g_fb;
    moy_flush_kick(g_fb, PANEL_ROWS);
    h_block_us(1200);                             // the feeder is mid-frame, gateless
    CHECK(moy_flush.frame_busy);
    CHECK(moy_flush_gate_open());
    CHECK(!moy_flush.frame_busy);                 // that frame ran out first
    CHECK_EQ(B.nbands, FULL_BANDS);
    CHECK_EQ(moy_flush.frame_clean, true);
    moy_flush_gate_take();                        // between frames: at once
    moy_flush_gate_give();
    bd_clear_bands();
    CHECK(run_frame(PANEL_ROWS));
    CHECK_EQ(moy_flush.frame_clean, true);
}

// THE BAND-GAP GATE: a transaction asked for mid-frame runs only once every
// band the feeder queued is done, the feeder queues nothing while it waits,
// and the frame then finishes every band, clean.
static void sc_gate_runs_in_a_band_gap(void) {
    bd_start(&OPS2);
    CHECK(moy_flush_gate_open());
    B.expect_src = g_fb;
    moy_flush_kick(g_fb, PANEL_ROWS);
    h_block_us(1200);                             // the feeder is mid-frame
    CHECK(moy_flush.bnc_next > 0 && moy_flush.bnc_next < FULL_BANDS);
    moy_flush_gate_take();
    CHECK(moy_flush.done >= moy_flush.target);    // nothing on the wire
    int fed = moy_flush.bnc_next;
    CHECK(fed < FULL_BANDS);
    h_block_us(3000);                             // held: the feeder waits
    CHECK_EQ(moy_flush.bnc_next, fed);
    CHECK(moy_flush.done >= moy_flush.target);
    moy_flush_gate_give();
    CHECK(moy_flush_drain());
    if (B.nbands != FULL_BANDS) { dump_bands(); }
    CHECK_EQ(B.nbands, FULL_BANDS);
    CHECK_EQ(moy_flush.frame_clean, true);
    CHECK_EQ(moy_flush.timeouts, 0);
    uint32_t n, us;
    moy_flush_gate_stats(&n, &us);
    CHECK_EQ(n, 1u);
    CHECK(us >= 3000u);
    // Between frames the gate is free at once.
    moy_flush_gate_take();
    moy_flush_gate_give();
    bd_clear_bands();
    CHECK(run_frame(PANEL_ROWS));
    CHECK_EQ(moy_flush.frame_clean, true);
}

static void sc_partial_last_band(void) {
    bd_start(&OPS2);
    CHECK(run_frame(250));
    CHECK_EQ(B.nbands, 7);                        // ceil(250 / 40)
    for (int k = 0; k < 6; k++) { CHECK_EQ(B.bands[k].rows, BAND_ROWS); }
    CHECK_EQ(B.bands[6].y, 240);
    CHECK_EQ(B.bands[6].rows, 10);
    CHECK_EQ(B.bands[6].last, true);
    CHECK_EQ(moy_flush.flushes, 1);
}

static void sc_band_count_rounds_up(void) {
    bd_start(&OPS2);

    CHECK(run_frame(1));
    CHECK_EQ(B.nbands, 1);
    CHECK_EQ(B.bands[0].rows, 1);
    CHECK_EQ(B.bands[0].last, true);

    bd_clear_bands();
    CHECK(run_frame(BAND_ROWS));
    CHECK_EQ(B.nbands, 1);

    bd_clear_bands();
    CHECK(run_frame(BAND_ROWS + 1));
    CHECK_EQ(B.nbands, 2);
    CHECK_EQ(B.bands[1].rows, 1);

    // A zero-row frame is a NO-BAND frame, not a divide or a hang: the feed
    // loop and the tail wait both fall straight through and the frame is clean.
    bd_clear_bands();
    CHECK(run_frame(0));
    CHECK_EQ(B.nbands, 0);
    CHECK_EQ(moy_flush.frame_clean, true);
    CHECK_EQ(moy_flush.flushes, 4);
}

static void sc_slot_pacing_two_slots(void) {
    bd_start(&OPS2);
    B.synth_us = 0;
    B.tx_us = 2000;                                // the wire is the bottleneck
    CHECK(run_frame(PANEL_ROWS));
    CHECK_EQ(B.nbands, FULL_BANDS);
    int paced = 0;
    for (int k = 0; k < FULL_BANDS; k++) {
        // band k may reuse slot k % slots once done >= k - (slots - 1)
        if ((int32_t)B.bands[k].done_at < k - 1) {
            dump_bands();
            h_fail("band %d was fed at done=%u, before slot %d was free", k,
                   B.bands[k].done_at, k % 2);
        }
        if ((int32_t)B.bands[k].done_at == k - 1) { paced++; }
    }
    // ...and the predicate is LIVE: most of this frame waited on it.
    if (paced < FULL_BANDS - 2) {
        dump_bands();
        h_fail("only %d of %d bands were actually paced by a completion", paced,
               FULL_BANDS);
    }
}

static void sc_slot_pacing_one_slot(void) {
    // One slot: band k may not be fed until band k-1 has COMPLETED, so the
    // feeder is resumed at the exact microsecond of each completion and every
    // gap it measures is zero. That is what the pump's `gap > 0` guard is for
    // -- a zero-length gap is not a starved transport, and counting it would
    // put a non-zero `gaps` on the PUMP line of a perfectly fed frame.
    bd_start(&OPS1);
    B.synth_us = 0;
    CHECK(run_frame(PANEL_ROWS));
    CHECK_EQ(B.nbands, FULL_BANDS);
    for (int k = 0; k < FULL_BANDS; k++) { CHECK_EQ(B.bands[k].done_at, k); }
    CHECK_EQ(moy_flush.idle_n, 0);
    CHECK_EQ(moy_flush.idle_us, 0);
}

static void sc_reset_order(void) {
    // THE RESET-ORDER INVARIANT: done/target restart INSIDE the feeder, AFTER
    // frame_begin -- never at kick.
    bd_start(&OPS2);
    CHECK(run_frame(PANEL_ROWS));
    CHECK_EQ(B.done_at_begin[0], 0);
    bd_clear_bands();
    B.begin_calls = 1;                     // keep writing into slot [1]
    CHECK(run_frame(PANEL_ROWS));
    CHECK_EQ(B.done_at_begin[1], FULL_BANDS);
    CHECK_EQ(B.target_at_begin[1], FULL_BANDS);
    CHECK_EQ(moy_flush.done, FULL_BANDS);
}

static void sc_stale_completions_at_the_arm(void) {
    // The recovery the invariant is placed for. Frame 1 times out with two
    // bands still in flight; frame 2's arm recycles them (esp_lcd's tx_param
    // does exactly this), so their ISRs run BEFORE the counters restart and
    // cannot credit the new frame's pacing.
    bd_start(&OPS2);
    B.tx_us = -1;                                  // no completion ever comes
    B.begin_recycles = true;
    CHECK(!run_frame(PANEL_ROWS));
    CHECK_EQ(moy_flush.timeouts, 1);
    CHECK_EQ(B.nbands, 2);                         // both slots, then starved
    CHECK_EQ(B.nstale, 2);

    bd_clear_bands();
    B.begin_calls = 1;
    B.tx_us = 500;
    CHECK(run_frame(PANEL_ROWS));
    CHECK_EQ(B.done_after_begin[1], 2);            // the stale ISRs did run...
    CHECK_EQ(B.nbands, FULL_BANDS);                // ...and credited nothing
    CHECK_EQ(moy_flush.done, FULL_BANDS);
    CHECK_EQ(moy_flush.frame_clean, true);
    CHECK_EQ(moy_flush.timeouts, 1);
}

// ---------------------------------------------------------------------------
// The three bounded waits
// ---------------------------------------------------------------------------

static void sc_feed_timeout(void) {
    bd_start(&OPS2);
    B.tx_us = -1;
    int64_t t0 = h_now();
    CHECK(!run_frame(PANEL_ROWS));
    CHECK_EQ(B.nbands, 2);                         // the two slots, then starved
    CHECK_EQ(moy_flush.timeouts, 1);
    CHECK_EQ(moy_flush.tx_errs, 0);
    CHECK_EQ(moy_flush.flushes, 0);
    CHECK_EQ(moy_flush.frame_clean, false);
    CHECK_EQ(B.end_calls, 1);
    CHECK_EQ(B.end_ok[0], false);
    CHECK_EQ(moy_flush.frame_busy, false);
    if (h_now() - t0 < MOY_FLUSH_TIMEOUT_US) {
        h_fail("the feed gave up after %lld us, before its own deadline",
               (long long)(h_now() - t0));
    }
}

static void sc_tail_timeout(void) {
    // Everything QUEUED must finish before the frame may be handed back -- the
    // promise the T-Deck's SD fence stands on. One band, so the feed loop is
    // done immediately and only the tail wait is left.
    bd_start(&OPS2);
    B.tx_us = -1;
    int64_t t0 = h_now();
    CHECK(!run_frame(BAND_ROWS));
    CHECK_EQ(B.nbands, 1);
    CHECK_EQ(moy_flush.target, 1);
    CHECK_EQ(moy_flush.done, 0);
    CHECK_EQ(moy_flush.timeouts, 1);
    CHECK_EQ(moy_flush.flushes, 0);
    CHECK_EQ(moy_flush.frame_clean, false);
    CHECK_EQ(B.end_ok[0], false);
    if (h_now() - t0 < MOY_FLUSH_TIMEOUT_US) {
        h_fail("the tail wait gave up after %lld us", (long long)(h_now() - t0));
    }
}

static void sc_drain_fast_path(void) {
    bd_start(&OPS2);
    B.expect_src = g_fb;
    moy_flush_kick(g_fb, PANEL_ROWS);
    h_block_us(50000);                             // the frame finishes alone
    CHECK_EQ(moy_flush.frame_busy, false);
    CHECK(moy_flush_drain());
    // One volatile read: no GIL release, no semaphore, nothing billed.
    CHECK_EQ(h_gil_exits(), 0);
    CHECK_EQ(moy_flush.block_us, 0);
}

static void sc_drain_bounded_wait(void) {
    // drain's insurance loop: 4 waits of 300 ms. The feeder's own deadline is
    // what normally terminates it; this pins that a wedged feeder cannot hold
    // the VM forever.
    bd_start(&OPS2);
    B.begin_block_us = 2000000;
    B.expect_src = g_fb;
    moy_flush_kick(g_fb, PANEL_ROWS);
    CHECK(!moy_flush_drain());
    CHECK_EQ(moy_flush.block_us, 1200000);
    CHECK_EQ(moy_flush.frame_busy, true);
    CHECK_EQ(h_gil_exits(), 1);
    CHECK_EQ(h_gil_depth(), 0);

    h_block_us(3000000);                           // let the wedged arm finish
    CHECK(moy_flush_drain());
    CHECK_EQ(moy_flush.flushes, 1);
    CHECK_EQ(B.nbands, FULL_BANDS);
}

static void sc_drain_reports_busy_during_frame_end(void) {
    // frame_clean is set BEFORE frame_end runs, so between them a frame is
    // both clean and not yet handed back. drain answers about the HANDOFF.
    bd_start(&OPS2);
    B.end_block_us = 2000000;
    B.expect_src = g_fb;
    moy_flush_kick(g_fb, PANEL_ROWS);
    CHECK_EQ(moy_flush_drain(), false);
    CHECK_EQ(moy_flush.frame_clean, true);
    CHECK_EQ(moy_flush.frame_busy, true);
    CHECK_EQ(moy_flush.block_us, 1200000);

    h_block_us(2000000);
    CHECK(moy_flush_drain());
}

// ---------------------------------------------------------------------------
// The handoff
// ---------------------------------------------------------------------------

static void sc_kick_clears_a_stale_done_credit(void) {
    // A give that drain's fast path never took stays in the binary semaphore.
    // Carried into the next frame it spends one of drain's four waits, and the
    // frame that then needs all four is a frame drain gives up on.
    bd_start(&OPS2);
    B.synth_us = 0;
    B.tx_us = 0;
    B.expect_src = g_fb;
    moy_flush_kick(g_fb, PANEL_ROWS);
    h_block_us(50000);
    CHECK(moy_flush_drain());                      // fast path: the give stands
    CHECK_EQ(h_gil_exits(), 0);

    bd_clear_bands();
    B.begin_block_us = 1000000;                    // needs the 4th wait
    moy_flush_kick(g_fb, PANEL_ROWS);
    CHECK(moy_flush_drain());
    CHECK_EQ(moy_flush.block_us, 1000000);
    CHECK_EQ(moy_flush.flushes, 2);
}

static void sc_frame_busy_clears_before_the_give(void) {
    // The feeder clears frame_busy LAST and THEN gives done_sem. The two run
    // on different cores, so the VM really can be resumed between them: here
    // the give hands the CPU straight to the waiting drain.
    bd_start(&OPS2);
    h_switch_on_give(moy_flush.done_sem);
    B.expect_src = g_fb;
    moy_flush_kick(g_fb, PANEL_ROWS);
    CHECK(moy_flush_drain());
    CHECK_EQ(moy_flush.frame_busy, false);
    // One wait, not two: a drain that woke to frame_busy still set would spend
    // another full 300 ms tick before it believed the frame was handed back.
    if (moy_flush.block_us >= 300000) {
        h_fail("drain blocked %u us -- it woke before the handoff was complete",
               moy_flush.block_us);
    }
}

// The second waiter: a store op's gate on its own task (moy_lcd's sd_gate on
// the T-Deck) waiting out the frame the console's loop waits out too.
static struct {
    bool done, clean;
    int64_t at;
} g_second;

static void second_waiter(void *arg) {
    (void)arg;
    g_second.clean = moy_flush_kdrain();
    g_second.at = h_now();
    g_second.done = true;
    vTaskDelete(NULL);
}

static void sc_two_waiters_both_wake_with_the_frame(void) {
    // THE BATON: the feeder gives done_sem once and a binary semaphore wakes
    // one waiter. The waiter that took it gives it on, so the other wakes with
    // the frame too -- not at the end of its 300 ms wait, which on the T-Deck
    // held a card save, and the store's lock it held, and so every frame
    // behind it.
    bd_start(&OPS2);
    B.expect_src = g_fb;
    moy_flush_kick(g_fb, PANEL_ROWS);
    TaskHandle_t t = NULL;
    CHECK_EQ(xTaskCreatePinnedToCore(second_waiter, "saver", 4096, NULL, 12, &t, 0), pdPASS);
    h_yield();                                     // the saver parks on the frame first
    CHECK(!g_second.done);
    CHECK(moy_flush_drain());
    int64_t vm_at = h_now();
    while (!g_second.done) {
        h_block_us(1000);
    }
    CHECK(g_second.clean);
    if (g_second.at - vm_at > H_TICK_US) {
        h_fail("the second waiter woke %lld us after the frame was handed back",
               (long long)(g_second.at - vm_at));
    }
    // ...and the credit the last waiter leaves is the next kick's to clear.
    bd_clear_bands();
    moy_flush_kick(g_fb, PANEL_ROWS);
    CHECK_EQ(moy_flush.frame_busy, true);
    CHECK(moy_flush_drain());
    CHECK_EQ(moy_flush.flushes, 2);
}

// ---------------------------------------------------------------------------
// Errors
// ---------------------------------------------------------------------------

static void sc_kick_marks_busy_before_the_give(void) {
    // The other end of the same handoff: kick sets frame_busy BEFORE it gives
    // kick_sem. The feeder is on the other core at a higher priority, so a
    // give it answers immediately can carry a whole frame -- and a frame_busy
    // stored after that has nothing left to clear it. Here the give hands the
    // CPU straight over, and the frame needs no waiting at all to finish.
    bd_start(&OPS2);
    h_switch_on_give(moy_flush.kick_sem);
    B.synth_us = 0;
    B.tx_inline = true;                            // nothing left to wait for
    B.expect_src = g_fb;
    moy_flush_kick(g_fb, PANEL_ROWS);
    CHECK_EQ(B.nbands, FULL_BANDS);                // it really did all fit
    CHECK_EQ(moy_flush.frame_busy, false);         // ...and was handed back
    CHECK(moy_flush_drain());
    CHECK_EQ(moy_flush.block_us, 0);               // the fast path, not a wait
    CHECK_EQ(moy_flush.flushes, 1);
}

static void sc_frame_begin_failure(void) {
    bd_start(&OPS2);
    B.begin_err = ESP_ERR_INVALID_STATE;
    CHECK(!run_frame(PANEL_ROWS));
    CHECK_EQ(B.nbands, 0);
    CHECK_EQ(moy_flush.tx_errs, 1);
    CHECK_EQ(moy_flush.timeouts, 0);               // a refused arm is not a hang
    CHECK_EQ(moy_flush.flushes, 0);
    // frame_end runs on EVERY handoff, including a failed arm -- both boards
    // guard their own resources inside it.
    CHECK_EQ(B.end_calls, 1);
    CHECK_EQ(B.end_ok[0], false);
    CHECK_EQ(moy_flush.frame_busy, false);
    CHECK_EQ(moy_flush_take_err(), ESP_ERR_INVALID_STATE);
    CHECK_EQ(moy_flush_take_err(), ESP_OK);        // read AND clear
}

static void sc_queue_error_stops_the_feed(void) {
    bd_start(&OPS2);
    B.queue_err = ESP_FAIL;
    B.queue_err_at = 3;
    CHECK(!run_frame(PANEL_ROWS));
    CHECK_EQ(B.nbands, 4);                         // 0,1,2 queued; 3 refused
    CHECK_EQ(moy_flush.bnc_next, 0);               // handed back with the frame
    CHECK_EQ(moy_flush.tx_errs, 1);
    CHECK_EQ(moy_flush.timeouts, 0);
    CHECK_EQ(moy_flush.flushes, 0);
    CHECK_EQ(moy_flush.frame_clean, false);
    // THE FRAME IS NOT HANDED BACK UNTIL THE BUS IS QUIET, on this path as
    // much as any other (fixed 2026-08-28; the tail wait's condition used to
    // carry `tx_err == ESP_OK` and skipped itself here). Bands 0-2 were
    // accepted by the transport and every one of them has completed.
    CHECK_EQ(h_pending_events(), 0);
    CHECK_EQ(moy_flush.done, 3);
    CHECK_EQ(moy_flush.done, moy_flush.target);
    // frame_end still gets ok=true, and that is not the error being lost:
    // `ok` is the ARM-and-deadline verdict, the transport error travels in
    // tx_err and frame_clean, and both boards' frame_end ignores the argument
    // (moy_lcd `(void)ok`, moy_axs releases its bus either way).
    CHECK_EQ(B.end_calls, 1);
    CHECK_EQ(B.end_ok[0], true);
    CHECK_EQ(moy_flush_take_err(), ESP_FAIL);
}

static void sc_queue_error_still_bounds_the_tail_wait(void) {
    // The other half of the same fix: waiting for the bands the transport DID
    // take must not become a way to hang the feeder. A transport that refused
    // one band and then stopped completing the rest gives up at the frame's
    // own deadline -- the same absolute fence the feed loop uses -- and counts
    // itself, so `errs` and `timeouts` both name what happened.
    bd_start(&OPS2);
    B.tx_us = -1;                                  // nothing it took completes
    B.queue_err = ESP_FAIL;
    B.queue_err_at = 1;
    int64_t t0 = h_now();
    CHECK(!run_frame(PANEL_ROWS));
    CHECK_EQ(B.nbands, 2);                         // band 0 taken, band 1 refused
    CHECK_EQ(moy_flush.target, 1);
    CHECK_EQ(moy_flush.done, 0);
    CHECK_EQ(moy_flush.tx_errs, 1);
    CHECK_EQ(moy_flush.timeouts, 1);
    CHECK_EQ(moy_flush.flushes, 0);
    CHECK_EQ(B.end_ok[0], false);
    if (h_now() - t0 < MOY_FLUSH_TIMEOUT_US) {
        h_fail("the tail wait gave up after %lld us on an error frame",
               (long long)(h_now() - t0));
    }
    if (h_now() - t0 > 2 * MOY_FLUSH_TIMEOUT_US) {
        h_fail("the error frame cost %lld us -- the two waits must share ONE "
               "absolute deadline", (long long)(h_now() - t0));
    }
}

static void sc_stop_after_a_queue_error_finds_a_quiet_bus(void) {
    // The hazard itself, in the shape a board meets it. Both deinits are
    // drain-then-stop, and stop() frees the bounce slots; a frame handed back
    // with a band still shipping means that free lands under a live DMA. On
    // the T-Deck the same window is moy_lcd_sd_guard(on), which drains and
    // then opens an sdspi session on the shared SPI host -- the documented
    // hang, which has no panic and no message.
    // Deliberately NO "is the bus quiet" assertion before the stop: this
    // scenario is here to be caught by the MECHANISM. Under the old tail wait
    // it fails inside bd_complete -- "band 2's DMA completed out of a bounce
    // slot that had already been freed" -- which is the bug, not a number
    // about the bug.
    bd_start(&OPS2);
    B.queue_err = ESP_FAIL;
    B.queue_err_at = 3;
    // The band has to still be shipping when stop() frees the slots, so it
    // must outlast stop's own handshake -- an idle feeder acknowledges inside
    // one millisecond. At the default 500 us the last band lands DURING that
    // handshake and the hazard hides, which is exactly how a race this shape
    // stays invisible on a bench.
    B.tx_us = 20000;
    CHECK(!run_frame(PANEL_ROWS));

    CHECK(moy_flush_stop());
    CHECK_EQ(h_live_allocs(), 0);
    h_block_us(50000);                             // anything still owed lands
    CHECK_EQ(moy_flush.done, moy_flush.target);
}

static void sc_kick_clears_the_latched_error(void) {
    // The latched error has done its jobs by the next kick (it disarmed the
    // pump, it stopped the feed, it was counted, the caller raised it). Left
    // set it would keep the pump disarmed -- i.e. every later frame feeds
    // nothing, silently.
    bd_start(&OPS2);
    B.queue_err = ESP_FAIL;
    B.queue_err_at = 3;
    CHECK(!run_frame(PANEL_ROWS));
    // No settling sleep here, deliberately, and no "is the bus quiet" assert
    // either: the error frame already waited its own bands out, so the very
    // next kick reuses bounce slot 0 immediately and the MECHANISM is what
    // must catch a regression. Under the old tail wait this fails inside
    // bd_queue_band -- "band 0 overwrote bounce slot 0 while band 2 was still
    // reading it". The scenario used to sleep 50 ms first, which was the bug
    // wearing a workaround.
    bd_clear_bands();
    B.queue_err = ESP_OK;
    B.queue_err_at = -1;
    // Deliberately WITHOUT moy_flush_take_err() first: the clear under test is
    // kick's own.
    CHECK(run_frame(PANEL_ROWS));
    CHECK_EQ(B.nbands, FULL_BANDS);
    CHECK_EQ(moy_flush.flushes, 1);
    CHECK_EQ(moy_flush.tx_errs, 1);
}

// ---------------------------------------------------------------------------
// The meters
// ---------------------------------------------------------------------------

static void sc_idle_gap_accounting(void) {
    // The pacing number. A gap is charged when the pump is about to feed band
    // k>0 and everything already queued has ALREADY completed -- i.e. the
    // transport has been sitting starved since that last completion.
    bd_start(&OPS2);
    B.synth_us = 0;
    B.tx_us = 100;
    h_set_isr_latency(1000);                       // the feeder is woken late
    CHECK(run_frame(PANEL_ROWS));
    int64_t t0 = B.t_after_begin;
    CHECK_EQ(B.nbands, FULL_BANDS);
    // Three times the feeder arrived 900 us after the transport had gone
    // quiet: two bands complete (100 us apart) while it is asleep, and it is
    // resumed 1000 us after the FIRST of them.
    CHECK_EQ(moy_flush.idle_n, 3);
    CHECK_EQ(moy_flush.idle_us, 2700);
    CHECK_EQ(moy_flush.feed_us, 3300);
    // kick -> LAST COMPLETION, from the ISR's own stamp: the 1000 us of
    // scheduling latency after it is not transfer time and must not be billed
    // (the frame's last band completes at 3500 and the feeder sees it at 4400).
    CHECK_EQ(moy_flush.last_flush_us, 3500);
    CHECK_EQ(moy_flush.kick_us, (uint32_t)t0);

    // A SECOND frame, identical -- and the reason it is here is band 0. Band 0
    // follows a drained bus BY DESIGN and must never be charged a gap; the
    // only reason it looks like one is that done_us still holds the PREVIOUS
    // frame's last completion, a few hundred microseconds ago. Without the
    // `k > 0` guard this frame charges four gaps instead of three.
    bd_clear_bands();
    B.begin_calls = 1;
    CHECK(run_frame(PANEL_ROWS));
    CHECK_EQ(B.nbands, FULL_BANDS);
    CHECK_EQ(moy_flush.idle_n, 3);
    CHECK_EQ(moy_flush.idle_us, 2700);
    CHECK_EQ(moy_flush.feed_us, 3300);
    CHECK_EQ(moy_flush.last_flush_us, 3500);

    // NOT covered, and it cannot be from here: the probe's other half, the
    // `gap < 1000000u` ceiling on a torn or absurd read. With the `k > 0`
    // guard in place every gap this file can produce is bounded by the frame's
    // own 500 ms deadline, and the harness's clock is a plain int64 that never
    // tears. Deleting that ceiling is therefore an EQUIVALENT MUTANT here --
    // it is the second guard of a pair whose first guard is pinned above.
}

static void sc_last_flush_us_is_the_isr_stamp(void) {
    bd_start(&OPS2);
    B.synth_us = 0;
    B.tx_us = 500;
    h_set_isr_latency(5000);
    CHECK(run_frame(BAND_ROWS));                   // one band
    CHECK_EQ(B.nbands, 1);
    CHECK_EQ(moy_flush.last_flush_us, 500);
}

static void sc_last_flush_us_survives_a_32bit_wrap(void) {
    // done_us is deliberately the LOW 32 bits of the timer (a 64-bit store
    // would tear against a reader), and its only use is a wrap-safe uint32
    // subtraction. Two crossings: the sign bit, and the wrap itself.
    bd_start(&OPS2);
    B.synth_us = 0;
    B.tx_us = 500;

    // 2^31: the stamp's top bit goes up. Anything that treats these
    // microseconds as SIGNED loses the frame here and nowhere else.
    h_set_clock(0x80000000LL - 200);
    CHECK(run_frame(BAND_ROWS));
    CHECK(moy_flush.done_us >= 0x80000000u);
    CHECK_EQ(moy_flush.last_flush_us, 500);

    // 2^32: the stamp wraps to a value SMALLER than the frame's own start.
    bd_clear_bands();
    h_set_clock(0x100000000LL - 200);
    CHECK(run_frame(BAND_ROWS));
    CHECK(moy_flush.done_us < 500);
    CHECK_EQ(moy_flush.last_flush_us, 500);
}

static void sc_pump_and_feed_meters(void) {
    bd_start(&OPS2);
    B.synth_us = 250;
    CHECK(run_frame(PANEL_ROWS));
    // pump_us is the feeder's CPU inside the band feed, accumulated ACROSS the
    // frame's several pump calls -- not just the last one.
    CHECK_EQ(moy_flush.pump_us, FULL_BANDS * 250);
    // feed_us is frame start -> LAST BAND QUEUED.
    CHECK_EQ(moy_flush.feed_us,
             (int32_t)(B.bands[FULL_BANDS - 1].t_out - B.t_after_begin));
    CHECK(moy_flush.feed_us > 0);
    // Its `feed_us < 0` write-once guard is an EQUIVALENT MUTANT: the pump
    // returns at its top once `bnc_next >= bnc_total`, so the branch that
    // stamps feed_us cannot be reached twice inside one frame, and kick puts
    // it back to -1 before the next.
}

static void sc_meters_latch_at_the_next_kick(void) {
    bd_start(&OPS2);
    B.synth_us = 50;
    B.tx_us = 100;
    h_set_isr_latency(1000);                       // starve it, so idle/gaps
    CHECK(run_frame(PANEL_ROWS));                  // are not zero like pump

    // Nothing is latched until the next kick: pump_stats reports the last
    // FULLY-SHIPPED frame, and this one has only just landed.
    mp_obj_t t = moy_flush_pump_stats_tuple(42);
    CHECK_EQ(h_tuple_len(t), 9);
    CHECK_EQ(h_tuple_int(t, 0), 0);
    CHECK_EQ(h_tuple_int(t, 3), -1);
    // feed is the one signed entry: -1 means "this frame has not fed its last
    // band yet", and mp_obj_new_int_from_uint would report 4294967295.
    CHECK_EQ(h_tuple_is_unsigned(t, 3), false);

    uint32_t pump = moy_flush.pump_us;
    uint32_t idle = moy_flush.idle_us;
    uint32_t gaps = moy_flush.idle_n;
    int32_t feed = moy_flush.feed_us;
    uint32_t blocked = moy_flush.block_us;
    // The layout check below only has power if the six values differ.
    long long v[6] = { pump, idle, gaps, feed, 42, blocked };
    for (int i = 0; i < 6; i++) {
        for (int j = i + 1; j < 6; j++) {
            if (v[i] == v[j]) {
                h_fail("meters %d and %d are both %lld -- this scenario cannot "
                       "tell the tuple's entries apart", i, j, v[i]);
            }
        }
    }

    bd_clear_bands();
    moy_flush_kick(g_fb, PANEL_ROWS);
    CHECK(moy_flush_drain());

    t = moy_flush_pump_stats_tuple(42);
    CHECK_EQ(h_tuple_len(t), 9);
    CHECK_EQ(h_tuple_int(t, 0), pump);             // pump
    CHECK_EQ(h_tuple_int(t, 1), idle);             // idle
    CHECK_EQ(h_tuple_int(t, 2), gaps);             // gaps
    CHECK_EQ(h_tuple_int(t, 3), feed);             // feed
    CHECK_EQ(h_tuple_int(t, 4), 42);               // bands, the caller's own
    CHECK_EQ(h_tuple_int(t, 5), blocked);          // blocked
    // ...and the live counters restarted at the same kick.
    CHECK_EQ(moy_flush.pump_us, FULL_BANDS * 50);

    mp_obj_t s = moy_flush_stats_tuple();
    CHECK_EQ(h_tuple_len(s), 2);
    CHECK_EQ(h_tuple_int(s, 0), 2);                // flushes
    CHECK_EQ(h_tuple_int(s, 1), moy_flush.last_flush_us);
}

static void sc_failure_counters_are_positional(void) {
    // timeouts / errs / stopfails must all stay 0 on a healthy board, so the
    // only thing that can tell entry 6 from entry 8 is three DIFFERENT
    // non-zero values.
    bd_start(&OPS2);

    B.queue_err = ESP_FAIL;                        // errs = 2
    B.queue_err_at = 0;
    CHECK(!run_frame(PANEL_ROWS));
    bd_clear_bands();
    CHECK(!run_frame(PANEL_ROWS));
    h_block_us(50000);

    bd_clear_bands();
    B.queue_err = ESP_OK;
    B.queue_err_at = -1;
    B.tx_us = -1;                                  // timeouts = 1
    CHECK(!run_frame(PANEL_ROWS));

    bd_clear_bands();
    B.tx_us = 500;
    B.begin_block_us = 5000000;                    // stopfails = 3
    B.expect_src = g_fb;
    moy_flush_kick(g_fb, PANEL_ROWS);
    h_yield();                                     // the feeder takes the frame
    for (int i = 0; i < 3; i++) { CHECK(!moy_flush_stop()); }

    mp_obj_t t = moy_flush_pump_stats_tuple(42);
    CHECK_EQ(h_tuple_int(t, 6), 1);                // timeouts
    CHECK_EQ(h_tuple_int(t, 7), 2);                // errs
    CHECK_EQ(h_tuple_int(t, 8), 3);                // stopfails
}

// ---------------------------------------------------------------------------
// Lifecycle
// ---------------------------------------------------------------------------

static void sc_start_validation(void) {
    bd_defaults(&OPS2);
    CHECK(!moy_flush_start(NULL));
    moy_flush_ops_t bad = OPS2;
    bad.bounce_slots = 0;
    CHECK(!moy_flush_start(&bad));
    bad.bounce_slots = MOY_FLUSH_MAX_SLOTS + 1;
    CHECK(!moy_flush_start(&bad));
    CHECK_EQ(h_live_allocs(), 0);
    CHECK_EQ(h_task_creates(), 0);
    CHECK(moy_flush.task == NULL);
}

static void sc_start_out_of_memory(void) {
    // Whatever it had already taken is handed back -- the caller must tear its
    // whole init down, because there is no feederless flush path to fall to.
    bd_defaults(&OPS2);
    h_fail_malloc_at(1);
    CHECK(!moy_flush_start(&OPS2));
    CHECK(moy_flush.bounce[0] == NULL);
    CHECK(moy_flush.bounce[1] == NULL);
    CHECK_EQ(h_live_allocs(), 0);
    CHECK_EQ(h_task_creates(), 0);
    CHECK(moy_flush.task == NULL);
}

static void sc_start_semaphore_failure(void) {
    bd_defaults(&OPS2);
    h_fail_sem_at(0);
    CHECK(!moy_flush_start(&OPS2));
    CHECK_EQ(h_live_allocs(), 0);
    CHECK_EQ(h_task_creates(), 0);
}

static void sc_start_task_failure(void) {
    bd_defaults(&OPS2);
    h_fail_task_create(true);
    CHECK(!moy_flush_start(&OPS2));
    CHECK_EQ(h_live_allocs(), 0);
    CHECK(moy_flush.task == NULL);
    CHECK(moy_flush.kick_sem != NULL);             // the semaphores are kept
    CHECK(moy_flush.done_sem != NULL);
}

static void sc_start_is_idempotent(void) {
    bd_start(&OPS2);
    uint8_t *b0 = moy_flush.bounce[0];
    uint8_t *b1 = moy_flush.bounce[1];
    TaskHandle_t task = (TaskHandle_t)moy_flush.task;
    CHECK(moy_flush_start(&OPS2));
    CHECK(moy_flush.bounce[0] == b0);
    CHECK(moy_flush.bounce[1] == b1);
    CHECK((TaskHandle_t)moy_flush.task == task);
    CHECK_EQ(h_task_creates(), 1);
    CHECK_EQ(h_live_allocs(), 2);
    // The slots are the board's band_bytes of DMA-capable INTERNAL memory --
    // the panel DMA never reads PSRAM, which is why the bands exist at all.
    CHECK_EQ(h_alloc_size(b0), BAND_BYTES);
    CHECK_EQ(h_alloc_caps(b0), MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
    CHECK(run_frame(PANEL_ROWS));
}

static void sc_stop_success(void) {
    bd_start(&OPS2);
    CHECK(run_frame(PANEL_ROWS));
    SemaphoreHandle_t kick_sem = moy_flush.kick_sem;
    SemaphoreHandle_t done_sem = moy_flush.done_sem;

    CHECK(moy_flush_stop());
    CHECK(moy_flush.task == NULL);
    CHECK(moy_flush.bounce[0] == NULL);
    CHECK(moy_flush.bounce[1] == NULL);
    CHECK_EQ(h_live_allocs(), 0);
    CHECK_EQ(moy_flush.stop_fails, 0);
    CHECK_EQ(moy_flush.bnc_total, 0);
    CHECK_EQ(moy_flush.frame_busy, false);
    // The semaphores are kept, as they are across a soft reset.
    CHECK(moy_flush.kick_sem == kick_sem);
    CHECK(moy_flush.done_sem == done_sem);

    bd_clear_bands();
    CHECK(moy_flush_start(&OPS2));
    CHECK_EQ(h_task_creates(), 2);
    CHECK(moy_flush.bounce[0] != NULL);
    CHECK(run_frame(PANEL_ROWS));
    CHECK_EQ(B.nbands, FULL_BANDS);
}

static void sc_stop_failure_keeps_the_bounce(void) {
    // GIVING UP FREES NOTHING. The feeder that did not acknowledge still
    // writes the bounce slots and its done-ISR still notifies its handle, so
    // handing either back is the one thing a failed stop may not do.
    bd_start(&OPS2);
    B.begin_block_us = 5000000;
    B.expect_src = g_fb;
    moy_flush_kick(g_fb, PANEL_ROWS);
    // Let the feeder actually TAKE the frame first. On the boards it is
    // already running by now (core 0, priority 12); here the handoff is only
    // a semaphore give, and a stop that beat the feeder to its own loop top
    // would be testing a clean stop, not a failed one.
    h_yield();
    CHECK_EQ(B.begin_calls, 1);

    int64_t t0 = h_now();
    CHECK(!moy_flush_stop());
    CHECK_EQ(h_now() - t0, MOY_FLUSH_STOP_TIMEOUT_MS * 1000);
    CHECK_EQ(moy_flush.stop_fails, 1);
    CHECK(moy_flush.bounce[0] != NULL);
    CHECK(moy_flush.bounce[1] != NULL);
    CHECK(!h_is_freed(moy_flush.bounce[0]));
    CHECK(!h_is_freed(moy_flush.bounce[1]));
    CHECK_EQ(h_live_allocs(), 2);
    CHECK(moy_flush.task != NULL);
    CHECK_EQ(moy_flush.task_exit, true);           // the latch stays ARMED
    CHECK_EQ(moy_flush.frame_busy, true);          // and the bookkeeping stands
    CHECK_EQ(moy_flush.bnc_total, FULL_BANDS);

    // start() refuses to re-arm over a zombie: publishing s_ops under a
    // running frame and then handing it the next kick would have it exit.
    CHECK(!moy_flush_start(&OPS2));

    // The task leaves at whatever loop iteration it reaches. Everything it
    // does on the way -- including synthesizing all eight bands into the
    // slots stop() did not free -- must still land in live memory.
    h_block_us(6000000);
    CHECK(moy_flush.task == NULL);
    CHECK_EQ(B.nbands, FULL_BANDS);

    CHECK(moy_flush_stop());                       // now it frees
    CHECK_EQ(h_live_allocs(), 0);
    CHECK_EQ(moy_flush.stop_fails, 1);
    CHECK(moy_flush_start(&OPS2));                 // and start re-arms again
}

// THE LEND: while the boot animation holds the engine, the VM's kick is the
// frame owed to the glass and touches nothing, its drain answers clean, its
// reset and stop do nothing; the owner's frames ship as ever, lend_back hands
// the owed frame back until none is owed and then ends the lend, after which
// the VM's kick ships again.
static void sc_lend_keeps_the_vm_frame(void) {
    static int boot, vm;
    static uint8_t vm_fb[PANEL_ROWS * BAND_W * 2];
    bd_start(&OPS2);
    h_be_task(&boot);
    moy_flush_lend();
    CHECK(run_frame(PANEL_ROWS));                 // the owner's frame
    CHECK_EQ(B.nbands, FULL_BANDS);
    bd_clear_bands();
    h_be_task(&vm);
    moy_flush_kick(vm_fb, PANEL_ROWS);
    CHECK(!moy_flush.frame_busy);
    CHECK(moy_flush_drain());
    CHECK(moy_flush_kdrain());
    moy_flush.tx_err = ESP_FAIL;                  // the owner's to take
    CHECK_EQ(moy_flush_take_err(), ESP_OK);
    moy_flush.tx_err = ESP_OK;
    moy_flush.bnc_total = 5;
    moy_flush_reset();
    CHECK_EQ(moy_flush.bnc_total, 5);
    moy_flush.bnc_total = 0;
    CHECK(!moy_flush_stop());
    CHECK_EQ(B.nbands, 0);
    h_be_task(&boot);
    int rows = 0;
    CHECK(moy_flush_lend_back(&rows) == vm_fb);
    CHECK_EQ(rows, PANEL_ROWS);
    h_be_task(&vm);
    moy_flush_kick(g_fb, PANEL_ROWS - BAND_ROWS); // owed again while it ships
    CHECK_EQ(B.nbands, 0);
    h_be_task(&boot);
    CHECK(moy_flush_lend_back(&rows) == g_fb);
    CHECK_EQ(rows, PANEL_ROWS - BAND_ROWS);
    CHECK(moy_flush_lend_back(&rows) == NULL);    // none owed: the lend ends
    h_be_task(&vm);
    CHECK(run_frame(PANEL_ROWS));
    CHECK_EQ(B.nbands, FULL_BANDS);
}

static void sc_reset_leaves_frame_clean(void) {
    bd_start(&OPS2);
    CHECK(run_frame(PANEL_ROWS));
    CHECK_EQ(moy_flush.frame_clean, true);
    moy_flush.bnc_total = 5;
    moy_flush.bnc_next = 2;
    moy_flush.bnc_src = g_fb;
    moy_flush.frame_rows = 7;
    moy_flush.done = 3;
    moy_flush.target = 4;
    moy_flush.tx_err = ESP_FAIL;
    moy_flush.frame_busy = true;

    moy_flush_reset();

    CHECK_EQ(moy_flush.bnc_total, 0);
    CHECK_EQ(moy_flush.bnc_next, 0);
    CHECK(moy_flush.bnc_src == NULL);
    CHECK_EQ(moy_flush.frame_rows, 0);
    CHECK_EQ(moy_flush.done, 0);
    CHECK_EQ(moy_flush.target, 0);
    CHECK_EQ(moy_flush.tx_err, ESP_OK);
    CHECK_EQ(moy_flush.frame_busy, false);
    // Both boards' init calls reset() and THEN sets frame_clean itself; the
    // verdict of the last frame is not this function's to touch.
    CHECK_EQ(moy_flush.frame_clean, true);
}

static void sc_isr_without_a_feeder(void) {
    // ONE read of the handle: the feeder NULLs it as it leaves, so a
    // test-then-use would notify whatever the second read saw.
    bd_start(&OPS2);
    CHECK(run_frame(PANEL_ROWS));
    CHECK(moy_flush_stop());
    CHECK(moy_flush.task == NULL);
    uint32_t before = moy_flush.done;
    moy_flush_band_done_from_isr();
    CHECK_EQ(moy_flush.done, before + 1);
    CHECK_EQ(moy_flush.done_us, (uint32_t)h_now());
}


// ---------------------------------------------------------------------------
// The GAME FOLD (native/moy_flush/moy_fold.c)
//
// The band synthesis is the half of this program that CAN be checked against
// an oracle without a panel: a folded band must reassemble, byte for byte,
// into the composite it replaced -- which is `moy_fold_composite`, the same
// function the disarm path performs. So every geometry below is checked both
// ways round, and a fold that is merely plausible fails.
//
// The rotated form gets one more layer, because its oracle is a rotation the
// PANEL owns: the reference here is `ref_rotate`, written from the mapping
// moy_fold.h states, and moy_axs's on-device `fold_test` is what pins that
// mapping against the shipped root-copy gather on real glass. Off a board this
// proves the fold agrees with the composite THROUGH the rotation; on a board
// fold_test proves the rotation itself.
// ---------------------------------------------------------------------------

#define FOLD_W       320                  // the T-Deck's logical frame
#define FOLD_H       240
#define FOLD_LW      480                  // the Guition's LOGICAL landscape frame
#define FOLD_LH      320
#define FOLD_PW      320                  // ...and its PHYSICAL portrait panel
#define FOLD_PH      480
#define FOLD_GMAX    (320 * 240)         // the largest game rect any case arms

// The live rasters and the scratch are 64-aligned like `moy_alloc`'s buffers,
// so the engine takes them; a scenario that wants a decline misaligns the
// OFFSET or the LENGTH, which is how a real cart geometry would.
static uint16_t f_game[FOLD_GMAX] __attribute__((aligned(64)));
static uint16_t f_scr[FOLD_GMAX] __attribute__((aligned(64)));
static uint16_t f_ref[FOLD_LW * FOLD_LH];      // the composite, logical space
static uint16_t f_got[FOLD_LW * FOLD_LH];      // bands, reassembled
static uint16_t f_rot[FOLD_PW * FOLD_PH];      // the composite, rotated
static uint16_t f_slot[FOLD_LW * MOY_FOLD_MAX_BAND_ROWS];

// A source with no repeats worth speaking of: a wrong row, a wrong column and
// an off-by-one scale all show up as a mismatch rather than as luck.
static void fold_fill_game(int vw, int vh) {
    for (int y = 0; y < vh; y++) {
        for (int x = 0; x < vw; x++) {
            f_game[y * vw + x] = (uint16_t)(0x1000u + (unsigned)(y * 61 + x * 7)
                                            + ((unsigned)(x ^ y) << 5));
        }
    }
}

static void fold_arm_or_fail(int vw, int vh, int ox, int oy, int scale,
                             int fb_w, int fb_h) {
    fold_fill_game(vw, vh);
    if (!moy_fold_arm((const uint8_t *)f_game, sizeof f_game, vw, vh, ox, oy,
                      scale, fb_w, fb_h)) {
        h_fail("arm refused %dx%d @(%d,%d) x%d in %dx%d", vw, vh, ox, oy,
               scale, fb_w, fb_h);
    }
}

// The SNAPSHOT arm: the live raster is `stride` x `gh`, the rectangle `vw` x
// `vh` at (sx, sy) inside it. Returns what the arm said about the copy --
// true = a DMA in flight, false = it landed as a memcpy.
static bool fold_snap_or_fail(int stride, int gh, int sx, int sy, int vw,
                              int vh, int ox, int oy, int scale, int fb_w,
                              int fb_h) {
    fold_fill_game(stride, gh);
    bool async = false;
    if (!moy_fold_arm_snap((const uint8_t *)f_game, sizeof f_game,
                           (size_t)sy * (size_t)stride * 2u,
                           (uint8_t *)f_scr, sizeof f_scr, vw, vh, sx, stride,
                           ox, oy, scale, fb_w, fb_h, &async)) {
        h_fail("snap refused %dx%d @(%d,%d) of a %d-stride raster -> (%d,%d) "
               "x%d in %dx%d", vw, vh, sx, sy, stride, ox, oy, scale, fb_w,
               fb_h);
    }
    return async;
}

// The composite written from the LIVE raster and the geometry alone -- the
// snapshot's oracle. Independent of `moy_fold_composite` on purpose: that
// reads the scratch, so it would agree with a copy that landed wrong.
static void ref_composite_raster(uint16_t *fb, int fb_w, int fb_h,
                                 const uint16_t *raster, int stride, int sx,
                                 int sy, int vw, int vh, int ox, int oy,
                                 int scale) {
    memset(fb, 0, (size_t)fb_w * (size_t)fb_h * 2u);
    for (int y = 0; y < vh * scale; y++) {
        for (int x = 0; x < vw * scale; x++) {
            fb[(size_t)(oy + y) * (size_t)fb_w + (size_t)(ox + x)] =
                raster[(size_t)(sy + y / scale) * (size_t)stride
                       + (size_t)(sx + x / scale)];
        }
    }
}

// P[py][px] = L[px][PH-1-py] (rot 0) / L[PW-1-px][py] (rot 1) -- moy_fold.h.
static void ref_rotate(uint16_t *dst, const uint16_t *lg, int panel_w,
                       int panel_h, int rot) {
    for (int py = 0; py < panel_h; py++) {
        for (int px = 0; px < panel_w; px++) {
            int ly = (rot == 0) ? px : (panel_w - 1 - px);
            int lx = (rot == 0) ? (panel_h - 1 - py) : py;
            dst[(size_t)py * panel_w + px] = lg[(size_t)ly * panel_h + lx];
        }
    }
}

// The engine-fed path (bd_queue_band with B.fold_synth): each synthesized
// band is copied out of its bounce slot into f_got at the frame's stride.
static void fold_capture(const uint8_t *slot, int y, int rows) {
    memcpy(f_got + (size_t)y * BAND_W, slot, (size_t)rows * BAND_W * 2u);
}

static void fold_gather_linear(int fb_w, int fb_h, int band_rows) {
    memset(f_got, 0xC7, sizeof f_got);          // poison: an unwritten band shows
    for (int y = 0; y < fb_h; y += band_rows) {
        int rows = (y + band_rows <= fb_h) ? band_rows : (fb_h - y);
        memset(f_slot, 0x3B, sizeof f_slot);
        moy_fold_band((uint8_t *)f_slot, fb_w, y, rows);
        memcpy(f_got + (size_t)y * fb_w, f_slot, (size_t)rows * fb_w * 2);
    }
}

static void fold_expect(const char *what, int fb_w, int fb_h) {
    for (int i = 0; i < fb_w * fb_h; i++) {
        if (f_got[i] != f_ref[i]) {
            h_fail("%s: pixel %d (%d,%d) is %04x, the composite has %04x",
                   what, i, i % fb_w, i / fb_w, f_got[i], f_ref[i]);
        }
    }
}

static void fold_check_linear(int vw, int vh, int ox, int oy, int scale,
                              int band_rows) {
    fold_arm_or_fail(vw, vh, ox, oy, scale, FOLD_W, FOLD_H);
    moy_fold_composite((uint8_t *)f_ref, FOLD_W, FOLD_H);
    fold_gather_linear(FOLD_W, FOLD_H, band_rows);
    char what[96];
    snprintf(what, sizeof what, "linear fold %dx%d @(%d,%d) x%d bands=%d",
             vw, vh, ox, oy, scale, band_rows);
    fold_expect(what, FOLD_W, FOLD_H);
}

static void fold_gather_rot_and_expect(const char *what, int rot, int win_x,
                                       int win_y, int win_w, int win_h) {
    ref_rotate(f_rot, f_ref, FOLD_PW, FOLD_PH, rot);
    const moy_fold_rot_t geom = { FOLD_PW, FOLD_PH, rot, win_x, win_y, win_w };
    const int band_rows = 32;
    for (int y = 0; y < win_h; y += band_rows) {
        int rows = (y + band_rows <= win_h) ? band_rows : (win_h - y);
        memset(f_slot, 0x3B, sizeof f_slot);
        moy_fold_band_rot((uint8_t *)f_slot, &geom, win_y + y, rows);
        for (int r = 0; r < rows; r++) {
            for (int c = 0; c < win_w; c++) {
                uint16_t got = f_slot[r * win_w + c];
                uint16_t want = f_rot[(size_t)(win_y + y + r) * FOLD_PW
                                      + win_x + c];
                if (got != want) {
                    h_fail("%s win(%d,%d %dx%d): panel (%d,%d) is %04x, the "
                           "rotated composite has %04x", what, win_x, win_y,
                           win_w, win_h, win_x + c, win_y + y + r, got, want);
                }
            }
        }
    }
}

static void fold_check_rot(int vw, int vh, int ox, int oy, int scale, int rot,
                           int win_x, int win_y, int win_w, int win_h) {
    fold_arm_or_fail(vw, vh, ox, oy, scale, FOLD_LW, FOLD_LH);
    moy_fold_composite((uint8_t *)f_ref, FOLD_LW, FOLD_LH);
    char what[96];
    snprintf(what, sizeof what, "rot%d fold %dx%d @(%d,%d) x%d", rot, vw, vh,
             ox, oy, scale);
    fold_gather_rot_and_expect(what, rot, win_x, win_y, win_w, win_h);
}

// The snapshot forms of the two checks: the copy is a DMA in flight when the
// bands are asked for, so the synthesis has to wait for it -- and the oracle
// is the RASTER, never the scratch.
static void fold_check_snap_linear(int stride, int gh, int sx, int sy, int vw,
                                   int vh, int ox, int oy, int scale,
                                   int band_rows) {
    memset(f_scr, 0x11, sizeof f_scr);
    if (!fold_snap_or_fail(stride, gh, sx, sy, vw, vh, ox, oy, scale, FOLD_W,
                           FOLD_H)) {
        h_fail("the engine declined a shape it must take: stride %d rows %d "
               "at (%d,%d)", stride, vh, sx, sy);
    }
    ref_composite_raster(f_ref, FOLD_W, FOLD_H, f_game, stride, sx, sy, vw,
                         vh, ox, oy, scale);
    fold_gather_linear(FOLD_W, FOLD_H, band_rows);
    char what[96];
    snprintf(what, sizeof what, "snap linear %dx%d @(%d,%d)/%d -> (%d,%d) x%d",
             vw, vh, sx, sy, stride, ox, oy, scale);
    fold_expect(what, FOLD_W, FOLD_H);
    CHECK_EQ(moy_fold.copying, false);
    CHECK(moy_fold_disarm());
}

static void fold_check_snap_rot(int stride, int gh, int sx, int sy, int vw,
                                int vh, int ox, int oy, int scale, int rot,
                                int win_x, int win_y, int win_w, int win_h) {
    memset(f_scr, 0x11, sizeof f_scr);
    if (!fold_snap_or_fail(stride, gh, sx, sy, vw, vh, ox, oy, scale, FOLD_LW,
                           FOLD_LH)) {
        h_fail("the engine declined a shape it must take: stride %d rows %d "
               "at (%d,%d)", stride, vh, sx, sy);
    }
    ref_composite_raster(f_ref, FOLD_LW, FOLD_LH, f_game, stride, sx, sy, vw,
                         vh, ox, oy, scale);
    char what[96];
    snprintf(what, sizeof what, "snap rot%d %dx%d @(%d,%d)/%d -> (%d,%d) x%d",
             rot, vw, vh, sx, sy, stride, ox, oy, scale);
    fold_gather_rot_and_expect(what, rot, win_x, win_y, win_w, win_h);
    CHECK_EQ(moy_fold.copying, false);
    CHECK(moy_fold_disarm());
}

static void sc_fold_arm_geometry(void) {
    fold_fill_game(128, 128);
    const uint8_t *g = (const uint8_t *)f_game;
    // Accepted: the two shapes that ship, and the degenerate no-bezel one.
    CHECK(moy_fold_arm(g, sizeof f_game, 128, 128, 96, 56, 1, 320, 240));
    CHECK(moy_fold_arm(g, sizeof f_game, 128, 128, 112, 32, 2, 480, 320));
    CHECK(moy_fold_arm(g, sizeof f_game, 160, 120, 0, 0, 2, 320, 240));
    // Refused, and each one is an out-of-bounds READ ON THE FEEDER if it is
    // not caught here -- there is no MP context down there to raise from.
    CHECK(!moy_fold_arm(NULL, sizeof f_game, 128, 128, 0, 0, 1, 320, 240));
    CHECK(!moy_fold_arm(g, sizeof f_game, 0, 128, 0, 0, 1, 320, 240));
    CHECK(!moy_fold_arm(g, sizeof f_game, 128, 0, 0, 0, 1, 320, 240));
    CHECK(!moy_fold_arm(g, sizeof f_game, 128, 128, -1, 0, 1, 320, 240));
    CHECK(!moy_fold_arm(g, sizeof f_game, 128, 128, 0, -1, 1, 320, 240));
    CHECK(!moy_fold_arm(g, sizeof f_game, 128, 128, 0, 0, 0, 320, 240));
    CHECK(!moy_fold_arm(g, sizeof f_game, 128, 128, 0, 0,
                        MOY_FOLD_MAX_SCALE + 1, 320, 240));
    CHECK(!moy_fold_arm(g, sizeof f_game, 128, 128, 200, 0, 1, 320, 240));
    CHECK(!moy_fold_arm(g, sizeof f_game, 128, 128, 0, 150, 1, 320, 240));
    CHECK(!moy_fold_arm(g, sizeof f_game, 128, 128, 96, 56, 2, 320, 240));
    // ...and a buffer SHORTER than the geometry it claims (the scratch was
    // resized under a stale arm).
    CHECK(!moy_fold_arm(g, (size_t)128 * 128 * 2 - 2, 128, 128, 0, 0, 1,
                        320, 240));
    // A REFUSAL LATCHES NOTHING. The caller composites instead, and a live arm
    // from a previous call must survive intact -- the geometry the bands are
    // about to read is still the one that was accepted.
    CHECK(moy_fold_arm(g, sizeof f_game, 128, 128, 96, 56, 1, 320, 240));
    CHECK(!moy_fold_arm(g, sizeof f_game, 128, 128, 0, 0, 99, 320, 240));
    CHECK_EQ(moy_fold.armed, true);
    CHECK_EQ(moy_fold.scale, 1);
    CHECK_EQ(moy_fold.ox, 96);
}

static void sc_fold_latch_is_one_shot(void) {
    fold_arm_or_fail(128, 128, 96, 56, 1, FOLD_W, FOLD_H);
    CHECK_EQ(moy_fold.frames, 0);
    CHECK(moy_fold_consume());
    CHECK_EQ(moy_fold.armed, false);
    CHECK_EQ(moy_fold.inflight, true);
    CHECK_EQ(moy_fold.frames, 1);
    // The next frame is NOT folded unless it is armed again: a latch that
    // stuck would synthesize a stale snapshot over a chrome frame.
    CHECK(!moy_fold_consume());
    CHECK_EQ(moy_fold.inflight, false);
    CHECK_EQ(moy_fold.frames, 1);
    // ...and the counter only counts folds, which is the whole of what the
    // PUMP line's fold= claims.
    fold_arm_or_fail(128, 128, 96, 56, 1, FOLD_W, FOLD_H);
    CHECK(moy_fold_consume());
    CHECK_EQ(moy_fold.frames, 2);
    moy_fold_end();
    CHECK_EQ(moy_fold.inflight, false);
}

static void sc_fold_disarm_performs_the_composite(void) {
    fold_arm_or_fail(128, 120, 32, 0, 2, FOLD_W, FOLD_H);
    moy_fold_composite((uint8_t *)f_ref, FOLD_W, FOLD_H);
    memset(f_got, 0x5A, sizeof f_got);
    CHECK(moy_fold_disarm());
    moy_fold_composite((uint8_t *)f_got, FOLD_W, FOLD_H);
    CHECK_EQ(memcmp(f_got, f_ref, (size_t)FOLD_W * FOLD_H * 2), 0);
    // Once. A second disarm in the same frame (cursor after toast) must not
    // repaint over the overlay that has already landed.
    CHECK(!moy_fold_disarm());
    CHECK_EQ(moy_fold.armed, false);
    // A disarmed frame is not folded and is not counted.
    CHECK(!moy_fold_consume());
    CHECK_EQ(moy_fold.frames, 0);
}

static void sc_fold_bands_match_the_composite(void) {
    // Scale 1, all four bezels -- moss moss on the T-Deck (128x128 @ 96,56).
    fold_check_linear(128, 128, 96, 56, 1, 32);
    // Scale 2, pillarbox only -- celeste's 128x120 view at 2x.
    fold_check_linear(128, 120, 32, 0, 2, 32);
    // Scale 2, no bezel at all: the fold must not assume there is one.
    fold_check_linear(160, 120, 0, 0, 2, 32);
    // An ODD offset at scale 2: the viewport's first row is a REPEAT row of
    // the game's row 0, so a fold that mapped dy -> gy by anything but a
    // floor-divide lands a row off here and nowhere else.
    fold_check_linear(64, 64, 95, 55, 2, 32);
    // A band size that does not divide the frame (short final band), and one
    // SMALLER than the scale's row run, which is the case the row-repeat
    // shortcut inside the synthesis has to get right across a band boundary.
    fold_check_linear(128, 120, 32, 0, 2, 36);
    fold_check_linear(128, 120, 32, 0, 2, 1);
}

// THE GAME WINDOW on the straight-through panel (moy_lcd): the window is the
// game's rect exactly, and its bands are the composite's pixels there.
static void fold_check_game(int vw, int vh, int ox, int oy, int scale,
                            int band_rows) {
    fold_arm_or_fail(vw, vh, ox, oy, scale, FOLD_W, FOLD_H);
    moy_fold_composite((uint8_t *)f_ref, FOLD_W, FOLD_H);
    const moy_fold_rot_t geom = { FOLD_W, FOLD_H, MOY_FOLD_STRAIGHT, 0, 0, 0 };
    int win[4];
    moy_fold_window_rect(&geom, 1, win);
    CHECK_EQ(win[0], ox);
    CHECK_EQ(win[1], oy);
    CHECK_EQ(win[2], vw * scale);
    CHECK_EQ(win[3], vh * scale);
    for (int y = 0; y < win[3]; y += band_rows) {
        int rows = (y + band_rows <= win[3]) ? band_rows : (win[3] - y);
        memset(f_slot, 0x3B, sizeof f_slot);
        moy_fold_band_game((uint8_t *)f_slot, win[1] + y, rows);
        for (int r = 0; r < rows; r++) {
            for (int c = 0; c < win[2]; c++) {
                uint16_t got = f_slot[r * win[2] + c];
                uint16_t want = f_ref[(size_t)(win[1] + y + r) * FOLD_W + win[0] + c];
                if (got != want) {
                    h_fail("game window %dx%d @(%d,%d) x%d bands=%d: (%d,%d) is "
                           "%04x, the composite has %04x", vw, vh, ox, oy, scale,
                           band_rows, win[0] + c, win[1] + y + r, got, want);
                }
            }
        }
    }
}

static void sc_fold_game_bands_match_the_composite(void) {
    // A p8 import's 128x120 at 2x on the 320x240 panels, at band sizes that
    // do and do not divide it, and one smaller than the row repeat.
    fold_check_game(128, 120, 32, 0, 2, 32);
    fold_check_game(128, 120, 32, 0, 2, 36);
    fold_check_game(128, 120, 32, 0, 2, 1);
    // Scale 1 with all four bezels outside the window, and an odd offset.
    fold_check_game(128, 128, 96, 56, 1, 32);
    fold_check_game(64, 64, 95, 55, 2, 32);
    // The straight panel's window, as moy_lcd decides it: the first fold of
    // a geometry lays the bezels, the next ships the game's rect alone.
    moy_fold_glass_t glass = { 0 };
    const moy_fold_rot_t geom = { FOLD_W, FOLD_H, MOY_FOLD_STRAIGHT, 0, 0, 0 };
    int win[4];
    fold_arm_or_fail(128, 120, 32, 0, 2, FOLD_W, FOLD_H);
    CHECK(!moy_fold_window(&glass, moy_fold_consume(), &geom, 1, win));
    moy_fold_end();
    fold_arm_or_fail(128, 120, 32, 0, 2, FOLD_W, FOLD_H);
    CHECK(moy_fold_window(&glass, moy_fold_consume(), &geom, 1, win));
    moy_fold_end();
    CHECK(win[0] == 32 && win[1] == 0 && win[2] == 256 && win[3] == 240);
}

// THE STICK: what moy_tpad.c answers on a board.
static moy_ring_t s_stick;
static bool s_stick_on;

bool moy_tpad_ring(moy_ring_t *o) {
    *o = s_stick;
    return s_stick_on;
}

static void stick_at(int x, int y, int kx, int ky) {
    s_stick = (moy_ring_t){
        .parts = 1 << MOY_RING_RING | 1 << MOY_RING_KNOB,
        .x = (int16_t)x, .y = (int16_t)y, .kx = (int16_t)kx, .ky = (int16_t)ky,
        .r = 40, .k = 16, .w = 3, .light = 0x7BDE, .dark = 0x1234, .hot = 0x4321,
    };
    s_stick_on = true;
}

// ...and A, B, X, Y and pause with it on a `w` x `h` glass; A held.
static void marks_on(int w, int h) {
    s_stick.parts = (1 << MOY_RING_PARTS) - 1;
    s_stick.lit = 1 << MOY_RING_A;
    s_stick.br = 28;
    s_stick.ax = s_stick.bx = (int16_t)(w - 36);
    s_stick.ay = (int16_t)(h - 36);
    s_stick.by = (int16_t)(h - 100);
    s_stick.xx = s_stick.yx = (int16_t)(w - 104);
    s_stick.xy = (int16_t)(h - 100);
    s_stick.yy = (int16_t)(h - 36);
    s_stick.names = 0xCB9A;             // each a shape
    s_stick.px = (int16_t)(w - 20);
    s_stick.py = 40;
    s_stick.pw = 16;
    s_stick.ph = 18;
}

static bool in_mark(int part, int x, int y) {
    int b[4];
    moy_ring_part(&s_stick, part, b);
    return x >= b[0] && y >= b[1] && x < b[0] + b[2] && y < b[1] + b[3];
}

static uint16_t f_plain[FOLD_LW * FOLD_LH];

// The composite with the stick is the one without it and two outlines: each
// pixel that differs lies on a circle's band, and the four ends of each are drawn.
static void stick_composite(int fb_w, int fb_h) {
    const moy_ring_t g = s_stick;
    moy_fold.ringed = false;
    moy_fold_composite((uint8_t *)f_plain, fb_w, fb_h);
    moy_fold.ringed = true;
    moy_fold_composite((uint8_t *)f_ref, fb_w, fb_h);
    for (int y = 0; y < fb_h; y++) {
        for (int x = 0; x < fb_w; x++) {
            uint16_t v = f_ref[(size_t)y * (size_t)fb_w + (size_t)x];
            int dx = x - g.x, dy = y - g.y, ex = dx - g.kx, ey = dy - g.ky;
            int d = dx * dx + dy * dy, e = ex * ex + ey * ey;
            int in = g.r - g.w - 3, kn = g.k - g.w - 3;
            bool ring = d > in * in && d <= g.r * g.r + g.r;
            bool knob = e > kn * kn && e <= g.k * g.k + g.k;
            bool end = (dx == 0 && (dy == g.r || dy == -g.r)) || (dy == 0 && (dx == g.r || dx == -g.r));
            bool mark = in_mark(MOY_RING_A, x, y) || in_mark(MOY_RING_B, x, y)
                        || in_mark(MOY_RING_X, x, y) || in_mark(MOY_RING_Y, x, y)
                        || in_mark(MOY_RING_PAUSE, x, y);
            if (mark && x == g.ax && y == g.ay - g.br + 2 && v != g.hot) {
                h_fail("a held A's line is %04x", v);
            }
            if (v != f_plain[(size_t)y * (size_t)fb_w + (size_t)x] && !ring && !knob && !mark) {
                h_fail("the stick drew (%d,%d), off its outlines", x, y);
            }
            if (end && !knob && !mark && v != g.dark) {
                h_fail("the ring's end (%d,%d) is %04x", x, y, v);
            }
        }
    }
}

// Every gather draws the outlines the composite has, wherever it reaches: inside
// the game, over its edge, cut by the glass's.
static void sc_fold_stick_in_every_gather(void) {
    static const int at[][4] = {{160, 120, 20, -9}, {100, 90, -24, 0}, {36, 200, 0, 24},
                                {10, 10, 0, 0}, {318, 238, 24, 0}};
    for (int i = 0; i < 10; i++) {
        stick_at(at[i % 5][0], at[i % 5][1], at[i % 5][2], at[i % 5][3]);
        if (i >= 5) {
            marks_on(FOLD_W, FOLD_H);
        }
        fold_arm_or_fail(128, 120, 32, 0, 2, FOLD_W, FOLD_H);
        stick_composite(FOLD_W, FOLD_H);
        fold_check_linear(128, 120, 32, 0, 2, 32);
        fold_check_linear(128, 120, 32, 0, 2, 1);
        fold_check_game(128, 120, 32, 0, 2, 36);
        fold_check_game(64, 64, 95, 55, 2, 32);
        fold_check_rot(320, 240, 80, 40, 1, 0, 0, 0, FOLD_PW, FOLD_PH);
        fold_check_rot(320, 240, 80, 40, 1, 1, 0, 0, FOLD_PW, FOLD_PH);
        fold_check_rot(128, 128, 112, 32, 2, 1, 32, 128, 256, 256);
    }
    s_stick_on = false;
}

static void sc_fold_rot_bands_match_the_composite(void) {
    // The Guition's stock viewport, scale 1 (320x240 in a 480x320 frame).
    fold_check_rot(320, 240, 80, 40, 1, 0, 0, 0, FOLD_PW, FOLD_PH);
    fold_check_rot(320, 240, 80, 40, 1, 1, 0, 0, FOLD_PW, FOLD_PH);
    // Scale 2 -- the case this port exists for: 128x128 -> 256x256 @(112,32).
    fold_check_rot(128, 128, 112, 32, 2, 0, 0, 0, FOLD_PW, FOLD_PH);
    fold_check_rot(128, 128, 112, 32, 2, 1, 0, 0, FOLD_PW, FOLD_PH);
    // ...and WINDOWED, which is where a scaled fold could plausibly be right
    // full-screen and wrong on the sub-rect: the game's physical rect, 8-
    // aligned outward the way moy_axs arms CASET/RASET.
    fold_check_rot(128, 128, 112, 32, 2, 0, 32, 96, 256, 256);
    fold_check_rot(128, 128, 112, 32, 2, 1, 32, 128, 256, 256);
    // A window whose height is not a whole number of bands.
    fold_check_rot(128, 128, 112, 32, 2, 0, 32, 96, 256, 200);
}

// KEPT GLASS (moy_fold_keep): the console's touch pad stands in the glass
// around a game the kernel's front plays, so the bands take every pixel
// outside the game from the frame the panel shows -- never the bezel -- through
// both gathers, the composite agreeing; and only for the arm it was given.
static uint16_t f_keep[FOLD_LW * FOLD_LH];
static uint16_t f_want[FOLD_LW * FOLD_LH];

static void fold_kept_want(int fb_w, int fb_h, int vw, int vh, int ox, int oy,
                           int scale) {
    memcpy(f_want, f_keep, (size_t)fb_w * (size_t)fb_h * 2u);
    for (int y = 0; y < vh * scale; y++) {
        for (int x = 0; x < vw * scale; x++) {
            f_want[(size_t)(oy + y) * (size_t)fb_w + (size_t)(ox + x)] =
                f_game[(size_t)(y / scale) * (size_t)vw + (size_t)(x / scale)];
        }
    }
}

static void fold_kept_expect(const char *what, const uint16_t *got, int n) {
    for (int i = 0; i < n; i++) {
        if (got[i] != f_want[i]) {
            h_fail("%s: pixel %d is %04x, the kept glass with the game has %04x",
                   what, i, got[i], f_want[i]);
        }
    }
}

static void fold_kept_linear(int vw, int vh, int ox, int oy, int scale) {
    fold_arm_or_fail(vw, vh, ox, oy, scale, FOLD_W, FOLD_H);
    CHECK(moy_fold_keep(f_keep, FOLD_W, false));
    fold_kept_want(FOLD_W, FOLD_H, vw, vh, ox, oy, scale);
    moy_fold_composite((uint8_t *)f_ref, FOLD_W, FOLD_H);
    fold_kept_expect("kept composite", f_ref, FOLD_W * FOLD_H);
    fold_gather_linear(FOLD_W, FOLD_H, 32);
    fold_kept_expect("kept linear bands", f_got, FOLD_W * FOLD_H);
}

static void fold_kept_rot(int vw, int vh, int ox, int oy, int scale, int rot,
                          int win_x, int win_y, int win_w, int win_h) {
    fold_arm_or_fail(vw, vh, ox, oy, scale, FOLD_LW, FOLD_LH);
    CHECK(moy_fold_keep(f_keep, FOLD_LW, false));
    fold_kept_want(FOLD_LW, FOLD_LH, vw, vh, ox, oy, scale);
    moy_fold_composite((uint8_t *)f_ref, FOLD_LW, FOLD_LH);
    fold_kept_expect("kept composite", f_ref, FOLD_LW * FOLD_LH);
    fold_gather_rot_and_expect("kept", rot, win_x, win_y, win_w, win_h);
}

// A flush the fold does not take: its window decided, each band the frame's
// rows as they are with the outlines over them, and the frame itself clean.
static void sc_fold_marks_over_a_whole_frame(void) {
    moy_fold_glass_t glass = { 0 };
    const moy_fold_rot_t geom = { FOLD_W, FOLD_H, MOY_FOLD_STRAIGHT, 0, 0, 0 };
    int win[4];
    fold_arm_or_fail(320, 240, 0, 0, 1, FOLD_W, FOLD_H);
    stick_at(70, 170, 10, 0);
    marks_on(FOLD_W, FOLD_H);
    moy_fold_composite((uint8_t *)f_plain, FOLD_W, FOLD_H);     // armed before the thumb: none
    CHECK(!moy_fold_window(&glass, moy_fold_consume() && false, &geom, 1, win));
    moy_fold_composite((uint8_t *)f_ref, FOLD_W, FOLD_H);
    CHECK(memcmp(f_plain, f_ref, sizeof(uint16_t) * FOLD_W * FOLD_H) != 0);
    for (int y = 0; y < FOLD_H; y += 32) {
        int rows = y + 32 <= FOLD_H ? 32 : FOLD_H - y;
        size_t n = (size_t)rows * FOLD_W * 2u;
        memcpy(f_slot, f_plain + (size_t)y * FOLD_W, n);
        moy_fold_over((uint8_t *)f_slot, FOLD_W, y, rows);
        if (memcmp(f_slot, f_ref + (size_t)y * FOLD_W, n) != 0) {
            h_fail("the band at %d is not the frame with the outlines", y);
        }
    }
    s_stick_on = false;
    CHECK(!moy_fold_window(&glass, false, &geom, 1, win));
    memcpy(f_slot, f_plain, FOLD_W * 64u);
    moy_fold_over((uint8_t *)f_slot, FOLD_W, 0, 32);
    CHECK(memcmp(f_slot, f_plain, FOLD_W * 64u) == 0);
    moy_fold_end();
}

static uint16_t f_panel[FOLD_LW * FOLD_LH];

// moy_fold_last_into: the last flush out of its buffer `fb` (W x H), whole and
// a part of it, is `shown`, what the glass shows of it, and `fb` stays as it was.
static void last_into_check(const uint16_t *fb, const uint16_t *shown, int W, int H) {
    static uint16_t pic[FOLD_LW * FOLD_LH], was[FOLD_LW * FOLD_LH];
    const int blocks[2][6] = { { 0, 0, 0, 0, W, H }, { 3, 5, 71, 33, 190, H - 60 } };
    memcpy(was, fb, (size_t)W * (size_t)H * 2u);
    for (int k = 0; k < 2; k++) {
        const int *b = blocks[k], stride = k ? 200 : W;
        for (int r = 0; r < b[5]; r++) {
            memcpy(pic + (size_t)(b[1] + r) * (size_t)stride + b[0],
                   fb + (size_t)(b[3] + r) * (size_t)W + b[2], (size_t)b[4] * 2u);
        }
        moy_fold_last_into(pic, stride, fb, W, b, true);
        for (int r = 0; r < b[5]; r++) {
            CHECK(memcmp(pic + (size_t)(b[1] + r) * (size_t)stride + b[0],
                         shown + (size_t)(b[3] + r) * (size_t)W + b[2], (size_t)b[4] * 2u) == 0);
        }
    }
    CHECK(memcmp(was, fb, (size_t)W * (size_t)H * 2u) == 0);
}

// THE FOOT: one flush of `f_ref` with `foot` under it from row `y` (NULL: none)
// onto a panel that keeps its pixels, which then shows both. The rows shipped.
static int foot_flush(moy_fold_glass_t *glass, const uint16_t *foot, int y, bool changed) {
    const moy_fold_rot_t geom = { FOLD_W, FOLD_H, MOY_FOLD_STRAIGHT, 0, 0, 0 };
    int win[4] = {0, 0, FOLD_W, FOLD_H};
    if (foot != NULL) {
        moy_fold_foot(foot, y, changed);
    }
    bool part = moy_fold_window(glass, moy_fold_consume(), &geom, 1, win);
    CHECK(win[0] == 0 && win[1] == 0 && win[2] == FOLD_W && part == (win[3] < FOLD_H));
    for (int at = 0; at < win[3]; at += 32) {
        int rows = at + 32 <= win[3] ? 32 : win[3] - at;
        memcpy(f_slot, f_ref + (size_t)at * FOLD_W, (size_t)rows * FOLD_W * 2u);
        moy_fold_over((uint8_t *)f_slot, FOLD_W, at, rows);
        memcpy(f_panel + (size_t)at * FOLD_W, f_slot, (size_t)rows * FOLD_W * 2u);
    }
    if (!moy_fold.ringed) {
        int cut = foot != NULL ? y : FOLD_H;
        CHECK(memcmp(f_panel, f_ref, (size_t)cut * FOLD_W * 2u) == 0);
        CHECK(foot == NULL || memcmp(f_panel + (size_t)cut * FOLD_W, foot,
                                     (size_t)(FOLD_H - cut) * FOLD_W * 2u) == 0);
    }
    last_into_check(f_ref, f_panel, FOLD_W, FOLD_H);
    for (int i = 0; i < FOLD_W * FOLD_H; i++) {
        f_ref[i] = (uint16_t)(f_ref[i] * 31u + 7u);         // the game's next frame
    }
    return win[3];
}

static void sc_fold_foot_stands_under_a_whole_frame(void) {
    moy_fold_glass_t glass = { 0 };
    static uint16_t foot[2][FOLD_W * FOLD_H];
    for (int i = 0; i < FOLD_W * FOLD_H; i++) {
        f_ref[i] = (uint16_t)(i * 7);
        foot[0][i] = (uint16_t)(i ^ 0x5a5a);
        foot[1][i] = (uint16_t)(i + 99);
    }
    CHECK(foot_flush(&glass, NULL, 0, false) == FOLD_H);
    CHECK(foot_flush(&glass, foot[0], 146, false) == FOLD_H);   // the glass lacks it
    CHECK(foot_flush(&glass, foot[0], 146, false) == 146);
    foot[0][11] ^= 1u;                                          // a key repainted
    CHECK(foot_flush(&glass, foot[0], 146, true) == FOLD_H);
    CHECK(foot_flush(&glass, foot[0], 146, false) == 146);
    CHECK(foot_flush(&glass, foot[0], 128, false) == FOLD_H);   // another row
    CHECK(foot_flush(&glass, foot[1], 128, false) == FOLD_H);   // other pixels
    CHECK(foot_flush(&glass, foot[1], 128, false) == 128);
    stick_at(70, 170, 10, 0);                                   // the stick over it, and gone
    CHECK(foot_flush(&glass, foot[1], 128, false) == FOLD_H);
    s_stick_on = false;
    CHECK(foot_flush(&glass, foot[1], 128, false) == FOLD_H);
    CHECK(foot_flush(&glass, foot[1], 128, false) == 128);
    // a frame shown between two that were armed for it: the change is not lost
    moy_fold_foot(foot[1], 128, true);
    CHECK(foot_flush(&glass, foot[1], 128, false) == FOLD_H);
    CHECK(foot_flush(&glass, NULL, 0, false) == FOLD_H);
    CHECK(foot_flush(&glass, foot[1], 128, false) == FOLD_H);
    moy_fold_footless();
    CHECK(moy_fold.foot == NULL);
    moy_fold_end();
}
static int s_shipped;                   // the pixels the last stick_flush sent

// One play frame onto a panel that keeps its pixels: the window's bands
// alone are written, and the panel then shows the whole composite.
static bool stick_flush(moy_fold_glass_t *glass, int rot, bool changed, const char *what) {
    const bool straight = rot == MOY_FOLD_STRAIGHT;
    const int pw = straight ? FOLD_LW : FOLD_PW, ph = straight ? FOLD_LH : FOLD_PH;
    moy_fold_rot_t geom = { pw, ph, rot, 0, 0, 0 };
    fold_arm_or_fail(320, 240, 80, 40, 1, FOLD_LW, FOLD_LH);
    CHECK(moy_fold_keep(f_keep, FOLD_LW, changed));
    moy_fold_composite((uint8_t *)f_ref, FOLD_LW, FOLD_LH);
    int win[4];
    bool windowed = moy_fold_window(glass, moy_fold_consume(), &geom, 8, win);
    if (!windowed) {
        win[0] = win[1] = 0;
        win[2] = pw;
        win[3] = ph;
    }
    s_shipped = win[2] * win[3];
    geom.win_x = win[0];
    geom.win_y = win[1];
    geom.win_w = win[2];
    for (int y = 0; y < win[3]; y += 32) {
        int rows = y + 32 <= win[3] ? 32 : win[3] - y;
        if (!straight) {
            moy_fold_band_rot((uint8_t *)f_slot, &geom, win[1] + y, rows);
        } else if (windowed) {
            moy_fold_band_game((uint8_t *)f_slot, win[1] + y, rows);
        } else {
            moy_fold_band((uint8_t *)f_slot, pw, y, rows);
        }
        for (int r = 0; r < rows; r++) {
            memcpy(f_panel + (size_t)(win[1] + y + r) * (size_t)pw + win[0],
                   f_slot + (size_t)r * (size_t)win[2], (size_t)win[2] * 2u);
        }
    }
    moy_fold_end();
    last_into_check(f_keep, f_ref, FOLD_LW, FOLD_LH);
    const uint16_t *want = f_ref;
    if (!straight) {
        ref_rotate(f_rot, f_ref, pw, ph, rot);
        want = f_rot;
    }
    for (int i = 0; i < pw * ph; i++) {
        if (f_panel[i] != want[i]) {
            h_fail("%s, rot%d: the panel's (%d,%d) is %04x, the frame has %04x", what, rot,
                   i % pw, i / pw, f_panel[i], want[i]);
        }
    }
    return windowed;
}

// A stick held past the game's edge ships in the window, and so does its last
// place the flush after: nothing of it stays on the panel. While it stands
// still the game's rect goes alone.
static void sc_fold_stick_leaves_no_trail(void) {
    for (int i = 0; i < FOLD_LW * FOLD_LH; i++) {
        f_keep[i] = (uint16_t)(i * 31 + 7);
    }
    for (int rot = 0; rot <= MOY_FOLD_STRAIGHT; rot++) {
        const bool turned = rot != MOY_FOLD_STRAIGHT;
        moy_fold_glass_t glass = { 0 };
        memset(f_panel, 0x5C, sizeof f_panel);
        s_stick_on = false;
        CHECK(!stick_flush(&glass, rot, true, "the first frame"));
        CHECK(stick_flush(&glass, rot, false, "at rest"));
        stick_at(200, 160, 0, 0);
        CHECK(stick_flush(&glass, rot, false, "inside the game"));
        stick_at(72, 160, 24, 0);
        CHECK_EQ(stick_flush(&glass, rot, false, "over the edge"), turned);
        stick_at(60, 290, 0, 24);
        CHECK_EQ(stick_flush(&glass, rot, false, "moved, cut by the glass"), turned);
        for (int i = 0; i < 3; i++) {
            CHECK(stick_flush(&glass, rot, false, "held still"));
            CHECK(s_shipped == 320 * 240);
        }
        s_stick.lit ^= 1 << MOY_RING_KNOB;
        CHECK_EQ(stick_flush(&glass, rot, false, "lit"), turned);
        CHECK(stick_flush(&glass, rot, false, "lit, still"));
        CHECK(s_shipped == 320 * 240);
        // something else drew on the panel: what stands there is sent again
        moy_fold_glass_lost(&glass);
        memset(f_panel, 0x5C, sizeof f_panel);
        CHECK(!stick_flush(&glass, rot, true, "lost"));
        moy_fold_glass_lost(&glass);
        CHECK_EQ(stick_flush(&glass, rot, false, "unknown"), turned);
        s_stick_on = false;
        CHECK_EQ(stick_flush(&glass, rot, false, "let go"), turned);
        CHECK(stick_flush(&glass, rot, false, "after"));
    }
}

// THE GAME WINDOW (moy_fold_window): the rect a flush ships on a panel larger
// than the game. Its oracle is the rotated mapping moy_fold.h states, walked
// over the game rect's corners, rounded outward to the alignment and clamped.
static void window_want(const moy_fold_rot_t *geom, int align, int want[4]) {
    const int lw = moy_fold.vw * moy_fold.scale, lh = moy_fold.vh * moy_fold.scale;
    int x0 = 1 << 30, y0 = 1 << 30, x1 = -1, y1 = -1;
    for (int c = 0; c < 4; c++) {
        int lx = moy_fold.ox + ((c & 1) ? lw - 1 : 0);
        int ly = moy_fold.oy + ((c & 2) ? lh - 1 : 0);
        int px = geom->rot == 0 ? ly : geom->panel_w - 1 - ly;
        int py = geom->rot == 0 ? geom->panel_h - 1 - lx : lx;
        x0 = px < x0 ? px : x0;
        y0 = py < y0 ? py : y0;
        x1 = px > x1 ? px : x1;
        y1 = py > y1 ? py : y1;
    }
    x0 -= x0 % align;
    y0 -= y0 % align;
    x1 = (x1 + align) / align * align;
    y1 = (y1 + align) / align * align;
    x1 = x1 > geom->panel_w ? geom->panel_w : x1;
    y1 = y1 > geom->panel_h ? geom->panel_h : y1;
    want[0] = x0;
    want[1] = y0;
    want[2] = x1 - x0;
    want[3] = y1 - y0;
}

static bool window_of(moy_fold_glass_t *glass, bool fold, int rot, int win[4]) {
    const moy_fold_rot_t geom = { FOLD_PW, FOLD_PH, rot, 0, 0, 0 };
    win[0] = win[1] = win[2] = win[3] = -1;
    bool w = moy_fold_window(glass, fold && moy_fold_consume(), &geom, 8, win);
    if (w) {
        int want[4];
        window_want(&geom, 8, want);
        for (int i = 0; i < 4; i++) {
            if (win[i] != want[i]) {
                h_fail("rot%d window (%d,%d %dx%d), the game rect turns to (%d,%d %dx%d)",
                       rot, win[0], win[1], win[2], win[3],
                       want[0], want[1], want[2], want[3]);
            }
        }
    }
    moy_fold_end();
    return w;
}

static void sc_fold_window_ships_the_game_once_the_glass_holds_it(void) {
    moy_fold_glass_t glass = { 0 };
    static uint16_t around[1];
    int win[4];
    for (int rot = 0; rot < 2; rot++) {
        glass.valid = false;
        // The Guition's game at 1x: the first fold lays the bezels, the next
        // ships the game's rect alone.
        fold_arm_or_fail(320, 240, 80, 40, 1, FOLD_LW, FOLD_LH);
        CHECK(!window_of(&glass, true, rot, win));
        CHECK(glass.valid);
        fold_arm_or_fail(320, 240, 80, 40, 1, FOLD_LW, FOLD_LH);
        CHECK(window_of(&glass, true, rot, win));
        // A flush the fold did not take shows something else outside the game.
        CHECK(!window_of(&glass, false, rot, win));
        CHECK(!glass.valid);
        fold_arm_or_fail(320, 240, 80, 40, 1, FOLD_LW, FOLD_LH);
        CHECK(!window_of(&glass, true, rot, win));
        // A new geometry lays its own bezels; an unaligned one rounds outward.
        fold_arm_or_fail(120, 120, 117, 37, 2, FOLD_LW, FOLD_LH);
        CHECK(!window_of(&glass, true, rot, win));
        fold_arm_or_fail(120, 120, 117, 37, 2, FOLD_LW, FOLD_LH);
        CHECK(window_of(&glass, true, rot, win));
        CHECK(win[0] % 8 == 0 && win[1] % 8 == 0 && win[2] % 8 == 0 && win[3] % 8 == 0);
        // KEPT GLASS: the game's rect from the first kept flush, the whole
        // panel when the frame around it changed, and no bezels left behind.
        fold_arm_or_fail(320, 240, 80, 40, 1, FOLD_LW, FOLD_LH);
        CHECK(moy_fold_keep(around, FOLD_LW, false));
        CHECK(window_of(&glass, true, rot, win));
        CHECK(!glass.valid);
        fold_arm_or_fail(320, 240, 80, 40, 1, FOLD_LW, FOLD_LH);
        CHECK(moy_fold_keep(around, FOLD_LW, true));
        CHECK(!window_of(&glass, true, rot, win));
        fold_arm_or_fail(320, 240, 80, 40, 1, FOLD_LW, FOLD_LH);
        CHECK(!window_of(&glass, true, rot, win));
        // The other rotation's bezels are not this one's.
        fold_arm_or_fail(320, 240, 80, 40, 1, FOLD_LW, FOLD_LH);
        CHECK(!window_of(&glass, true, 1 - rot, win));
    }
    // The clamp: a panel whose edge is not on the alignment.
    const moy_fold_rot_t odd = { 316, 476, 1, 0, 0, 0 };
    fold_arm_or_fail(320, 240, 0, 0, 1, FOLD_LW, FOLD_LH);
    moy_fold_window_rect(&odd, 8, win);
    int want[4];
    window_want(&odd, 8, want);
    for (int i = 0; i < 4; i++) {
        CHECK_EQ(win[i], want[i]);
    }
    CHECK_EQ(win[1] + win[3], 320);
}

static void sc_fold_kept_glass_stands_around_the_game(void) {
    for (size_t i = 0; i < (size_t)FOLD_LW * FOLD_LH; i++) {
        f_keep[i] = (uint16_t)(0x8000u | ((i * 40503u) >> 3));
    }
    // No arm, or a frame narrower than the game's rect: nothing is kept.
    moy_fold_reset();
    CHECK(!moy_fold_keep(f_keep, FOLD_W, false));
    fold_arm_or_fail(128, 128, 96, 56, 1, FOLD_W, FOLD_H);
    CHECK(!moy_fold_keep(f_keep, 200, false));
    CHECK(!moy_fold_keep(NULL, FOLD_W, false));
    // The T-Deck's straight gather: four bezels, and scale 2 beside them.
    fold_kept_linear(128, 128, 96, 56, 1);
    fold_kept_linear(64, 64, 95, 55, 2);
    fold_kept_linear(128, 120, 32, 0, 2);
    // The Guition's rotated gather: both ways up, the whole panel and the
    // game's 8-aligned window, whose edge columns are glass.
    fold_kept_rot(128, 128, 112, 32, 2, 0, 0, 0, FOLD_PW, FOLD_PH);
    fold_kept_rot(128, 128, 112, 32, 2, 1, 0, 0, FOLD_PW, FOLD_PH);
    fold_kept_rot(120, 120, 117, 37, 2, 0, 32, 96, 256, 256);
    fold_kept_rot(320, 240, 80, 40, 1, 1, 0, 0, FOLD_PW, FOLD_PH);
    // A kept frame that changed outside the game says so, for its arm.
    fold_arm_or_fail(128, 128, 96, 56, 1, FOLD_W, FOLD_H);
    CHECK(moy_fold_keep(f_keep, FOLD_W, true));
    CHECK_EQ(moy_fold.around_changed, true);
    // The next arm draws the bezel around the game again.
    fold_arm_or_fail(128, 128, 96, 56, 1, FOLD_W, FOLD_H);
    CHECK(moy_fold.around == NULL && !moy_fold.around_changed);
    moy_fold_composite((uint8_t *)f_ref, FOLD_W, FOLD_H);
    CHECK_EQ(f_ref[0], 0);
    CHECK_EQ(f_ref[FOLD_W * FOLD_H - 1], 0);
    moy_fold_reset();
}

// THE BEZEL (moy_fold_bezel): the glass outside the game is the theme's
// desktop colour the console names, as the composite every other tier draws
// -- never black unless the theme's is. Both gathers and the composite agree
// on it, across odd offsets (the fill's half-word ends), and a geometry's laid
// bezels are re-laid when the colour moves.
static void sc_fold_bezel_is_the_consoles(void) {
    const uint16_t BZ = 0x5AA9;
    moy_fold_bezel(BZ);
    fold_arm_or_fail(128, 128, 96, 56, 1, FOLD_W, FOLD_H);
    moy_fold_composite((uint8_t *)f_ref, FOLD_W, FOLD_H);
    CHECK_EQ(f_ref[0], BZ);                                  // the glass corner
    CHECK_EQ(f_ref[FOLD_W * FOLD_H - 1], BZ);
    CHECK_EQ(f_ref[56 * FOLD_W + 95], BZ);                   // left of the game
    CHECK_EQ(f_ref[56 * FOLD_W + 96], f_game[0]);
    CHECK_EQ(f_ref[56 * FOLD_W + 224], BZ);                  // right of it
    fold_gather_linear(FOLD_W, FOLD_H, 32);
    fold_expect("bezel linear bands", FOLD_W, FOLD_H);
    CHECK_EQ(f_got[0], BZ);
    fold_check_linear(64, 64, 95, 55, 2, 32);
    fold_check_linear(127, 120, 33, 0, 2, 7);
    fold_check_rot(128, 128, 112, 32, 2, 0, 0, 0, FOLD_PW, FOLD_PH);
    fold_check_rot(120, 120, 117, 37, 2, 1, 32, 128, 256, 256);
    CHECK_EQ(f_ref[0], BZ);
    // A colour whose bytes are one takes the memset.
    moy_fold_bezel(0xFFFF);
    fold_check_linear(128, 120, 33, 0, 2, 32);
    CHECK_EQ(f_ref[0], 0xFFFF);
    // The glass holds this geometry's bezels until the colour moves.
    moy_fold_glass_t glass = { 0 };
    const moy_fold_rot_t geom = { FOLD_PW, FOLD_PH, 0, 0, 0, 0 };
    int win[4];
    fold_arm_or_fail(320, 240, 80, 40, 1, FOLD_LW, FOLD_LH);
    CHECK(!moy_fold_window(&glass, moy_fold_consume(), &geom, 8, win));
    moy_fold_end();
    fold_arm_or_fail(320, 240, 80, 40, 1, FOLD_LW, FOLD_LH);
    CHECK(moy_fold_window(&glass, moy_fold_consume(), &geom, 8, win));
    moy_fold_end();
    moy_fold_bezel(BZ);
    fold_arm_or_fail(320, 240, 80, 40, 1, FOLD_LW, FOLD_LH);
    CHECK(!moy_fold_window(&glass, moy_fold_consume(), &geom, 8, win));
    moy_fold_end();
    CHECK_EQ(glass.bezel, BZ);
    // It holds across a reset: a setting, not a latch.
    moy_fold_reset();
    CHECK_EQ(moy_fold.bezel, BZ);
}

// The kernel's band (moy_axs_kband, the boot animation): a packed logical
// window turned onto the portrait panel lands, pixel for pixel, where the
// rotated frame has it -- whole bands, a run trimmed out of one, the corners.
static void sc_fold_turn_is_the_rotated_frame(void) {
    static uint16_t win[FOLD_LW * 16], out[FOLD_LW * 16];
    for (size_t i = 0; i < (size_t)FOLD_LW * FOLD_LH; i++) {
        f_ref[i] = (uint16_t)((i * 2654435761u) >> 13);
    }
    static const int WINS[][4] = {
        { 0, 0, FOLD_LW, 16 }, { 32, 16, 64, 16 }, { 448, 304, 32, 16 },
        { 96, 48, 160, 8 }, { 0, 304, 32, 16 }, { 448, 0, 32, 16 },
    };
    for (int rot = 0; rot < 2; rot++) {
        ref_rotate(f_rot, f_ref, FOLD_PW, FOLD_PH, rot);
        const moy_fold_rot_t geom = { FOLD_PW, FOLD_PH, rot, 0, 0, 0 };
        for (size_t k = 0; k < sizeof WINS / sizeof WINS[0]; k++) {
            int x = WINS[k][0], y = WINS[k][1], w = WINS[k][2], rows = WINS[k][3];
            for (int r = 0; r < rows; r++) {
                memcpy(win + (size_t)r * w, f_ref + (size_t)(y + r) * FOLD_LW + x,
                       (size_t)w * 2u);
            }
            memset(out, 0x3B, sizeof out);
            int rect[4];
            moy_fold_turn(out, win, x, y, w, rows, &geom, rect);
            CHECK(rect[0] >= 0 && rect[1] >= 0);
            CHECK(rect[0] + rect[2] <= FOLD_PW && rect[1] + rect[3] <= FOLD_PH);
            CHECK_EQ(rect[2] * rect[3], w * rows);
            for (int py = 0; py < rect[3]; py++) {
                for (int px = 0; px < rect[2]; px++) {
                    uint16_t got = out[py * rect[2] + px];
                    uint16_t want = f_rot[(size_t)(rect[1] + py) * FOLD_PW + rect[0] + px];
                    if (got != want) {
                        h_fail("rot%d window (%d,%d %dx%d): panel (%d,%d) is %04x, "
                               "the rotated frame has %04x", rot, x, y, w, rows,
                               rect[0] + px, rect[1] + py, got, want);
                    }
                }
            }
        }
    }
}

// A straight-through panel's kernel band (a portrait console on the S3) is
// the window itself, landing where it stands in the frame.
static void sc_fold_turn_straight_is_a_copy(void) {
    static uint16_t win[64 * 16], out[64 * 16];
    for (size_t i = 0; i < sizeof win / sizeof win[0]; i++) {
        win[i] = (uint16_t)((i * 2654435761u) >> 13);
    }
    const moy_fold_rot_t geom = { FOLD_PW, FOLD_PH, MOY_FOLD_STRAIGHT, 0, 0, 0 };
    int rect[4];
    moy_fold_turn(out, win, 32, 48, 64, 16, &geom, rect);
    CHECK_EQ(rect[0], 32);
    CHECK_EQ(rect[1], 48);
    CHECK_EQ(rect[2], 64);
    CHECK_EQ(rect[3], 16);
    CHECK(memcmp(out, win, sizeof win) == 0);
}

static void sc_fold_fence_waits_for_the_feed(void) {
    bd_start(&OPS2);
    B.synth_us = 0;
    B.tx_us = 2000;                        // the wire paces the feed
    fold_arm_or_fail(128, 128, 96, 56, 1, FOLD_W, FOLD_H);
    CHECK(moy_fold_consume());
    B.expect_src = g_fb;
    moy_flush_kick(g_fb, PANEL_ROWS);
    // The snapshot is read during SYNTHESIS only, so the fence returns once
    // every band has been FED -- earlier than the drain it replaced, and the
    // frame is still busy when it does.
    moy_fold_fence();
    CHECK_EQ(moy_flush.bnc_next, moy_flush.bnc_total);
    CHECK((int)moy_flush.done < moy_flush.bnc_total);
    CHECK_EQ(moy_flush.frame_busy, true);
    CHECK_EQ(h_gil_depth(), 0);
    CHECK(h_gil_exits() > 0);
    CHECK(moy_flush_drain());
    CHECK_EQ(moy_fold.inflight, false);    // frame_end cleared it
    // Not in flight -> two compares and out, whatever the engine is doing.
    int exits = h_gil_exits();
    moy_fold_fence();
    CHECK_EQ(h_gil_exits(), exits);
}

static void sc_fold_reset_keeps_the_meter(void) {
    fold_arm_or_fail(128, 128, 96, 56, 1, FOLD_W, FOLD_H);
    CHECK(moy_fold_consume());
    CHECK_EQ(moy_fold.frames, 1);
    // A soft reset / free-all drops the latches -- `src` points into a
    // framebuffer that is about to be handed back to the heap -- but `frames`
    // is a since-boot meter and outlives it, exactly like moy_flush's.
    moy_fold_reset();
    CHECK_EQ(moy_fold.armed, false);
    CHECK_EQ(moy_fold.inflight, false);
    CHECK(moy_fold.src == NULL);
    CHECK_EQ(moy_fold.frames, 1);
    CHECK(!moy_fold_consume());
}

// THE SNAPSHOT (moy_fold_arm_snap and the `copying` latch). The two shipped
// shapes are the Guition's native 320x240 (the 153,600 B copy that was the
// whole of `cmp`) and the p8 128x128; both S3 boards take the same C.

#define SNAP_NATIVE(as) \
    fold_snap_or_fail(320, 240, 0, 0, 320, 240, 80, 40, 1, FOLD_LW, FOLD_LH)
#define SNAP_P8() \
    fold_snap_or_fail(128, 128, 0, 0, 128, 128, 96, 56, 1, FOLD_W, FOLD_H)

static void sc_fold_snap_arm_geometry(void) {
    fold_fill_game(320, 240);
    const uint8_t *g = (const uint8_t *)f_game;
    uint8_t *s = (uint8_t *)f_scr;
    bool as = false;
    // The shipped shapes are taken: the native frame, and celeste's 128x120
    // view of a 128x128 canvas (four rows in, full width).
    CHECK(moy_fold_arm_snap(g, sizeof f_game, 0, s, sizeof f_scr, 320, 240, 0,
                            320, 80, 40, 1, FOLD_LW, FOLD_LH, &as));
    CHECK(moy_fold_arm_snap(g, sizeof f_game, 4 * 128 * 2, s, sizeof f_scr,
                            128, 120, 0, 128, 32, 0, 2, FOLD_W, FOLD_H, &as));
    CHECK(moy_fold_disarm());
    CHECK_EQ(moy_fold.copying, false);
    int submits = h_dma_submits();
    // Refused, and NOTHING latched or copied: no buffers, a rect that does
    // not fit its rows, rows past the live buffer, a scratch too small, and
    // the frame geometry moy_fold_arm already refuses.
    CHECK(!moy_fold_arm_snap(NULL, sizeof f_game, 0, s, sizeof f_scr, 128, 128,
                             0, 128, 96, 56, 1, FOLD_W, FOLD_H, &as));
    CHECK(!moy_fold_arm_snap(g, sizeof f_game, 0, NULL, sizeof f_scr, 128, 128,
                             0, 128, 96, 56, 1, FOLD_W, FOLD_H, &as));
    CHECK(!moy_fold_arm_snap(g, sizeof f_game, 0, s, sizeof f_scr, 128, 128,
                             8, 128, 96, 56, 1, FOLD_W, FOLD_H, &as));
    CHECK(!moy_fold_arm_snap(g, sizeof f_game, 0, s, sizeof f_scr, 128, 128,
                             -1, 128, 96, 56, 1, FOLD_W, FOLD_H, &as));
    CHECK(!moy_fold_arm_snap(g, sizeof f_game, sizeof f_game, s, sizeof f_scr,
                             128, 128, 0, 128, 96, 56, 1, FOLD_W, FOLD_H, &as));
    CHECK(!moy_fold_arm_snap(g, 100, 0, s, sizeof f_scr, 128, 128, 0, 128, 96,
                             56, 1, FOLD_W, FOLD_H, &as));
    CHECK(!moy_fold_arm_snap(g, sizeof f_game, 0, s, 100, 128, 128, 0, 128, 96,
                             56, 1, FOLD_W, FOLD_H, &as));
    CHECK(!moy_fold_arm_snap(g, sizeof f_game, 0, s, sizeof f_scr, 128, 128,
                             0, 128, 200, 56, 1, FOLD_W, FOLD_H, &as));
    CHECK(!moy_fold_arm_snap(g, sizeof f_game, 0, s, sizeof f_scr, 128, 128,
                             0, 128, 96, 56, 0, FOLD_W, FOLD_H, &as));
    CHECK_EQ(moy_fold.armed, false);
    CHECK_EQ(moy_fold.copying, false);
    CHECK_EQ(as, false);
    CHECK_EQ(h_dma_submits(), submits);
    CHECK_EQ(moy_fold.snaps, 2);
    CHECK_EQ(moy_fold.snaps_sync, 0);
}

static void sc_fold_snap_lands_by_dma(void) {
    memset(f_scr, 0x11, sizeof f_scr);
    int64_t t0 = h_now();
    bool as = SNAP_NATIVE();
    CHECK(as);
    CHECK_EQ(moy_fold.copying, true);
    CHECK_EQ(moy_fold.armed, true);
    CHECK(moy_fold.src == (const uint8_t *)f_scr);
    CHECK_EQ(moy_fold.sstride, 320);
    CHECK_EQ(moy_fold.snaps, 1);
    CHECK_EQ(h_dma_installs(), 1);
    CHECK_EQ(h_dma_submits(), 1);
    // The bytes are NOT there yet: an arm is a submit, not a copy.
    CHECK_EQ(f_scr[0], 0x1111);
    CHECK_EQ(h_now(), t0);
    // The VM-side fence waits it out with the GIL released, meters the wait,
    // and is two compares afterwards.
    moy_fold_snap_fence();
    CHECK_EQ(moy_fold.copying, false);
    CHECK(h_now() >= h_dma_lands_at());
    CHECK(h_gil_exits() > 0);
    CHECK_EQ(h_gil_depth(), 0);
    CHECK(moy_fold.snap_wait_us > 0);
    CHECK((int64_t)moy_fold.snap_wait_us <= h_dma_lands_at() - t0 + 100);
    CHECK_EQ(f_scr[0], f_game[0]);
    int exits = h_gil_exits();
    moy_fold_snap_fence();
    CHECK_EQ(h_gil_exits(), exits);
    // ...and what landed composites exactly as the raster says.
    ref_composite_raster(f_ref, FOLD_LW, FOLD_LH, f_game, 320, 0, 0, 320, 240,
                         80, 40, 1);
    moy_fold_composite((uint8_t *)f_got, FOLD_LW, FOLD_LH);
    CHECK_EQ(memcmp(f_got, f_ref, (size_t)FOLD_LW * FOLD_LH * 2), 0);
    // The second shape re-uses the installed engine.
    CHECK(SNAP_P8());
    CHECK_EQ(h_dma_installs(), 1);
    CHECK_EQ(moy_fold.snaps, 2);
    moy_fold_snap_fence();
}

static void sc_fold_snap_the_feeder_waits(void) {
    // Through the ENGINE, the way a board runs it: the copy is still in
    // flight when the feeder reaches band 0. Every band must reassemble into
    // the NEW frame -- the scratch holds poison until the copy lands, so a
    // feeder that read early ships it, and the pixel check says so.
    bd_start(&OPS2);
    B.synth_us = 0;
    B.tx_us = 2000;
    B.fold_synth = true;
    memset(f_scr, 0x11, sizeof f_scr);
    CHECK(SNAP_NATIVE());
    ref_composite_raster(f_ref, FOLD_LW, FOLD_LH, f_game, 320, 0, 0, 320, 240,
                         80, 40, 1);
    int64_t lands = h_dma_lands_at();
    CHECK(moy_fold_consume());
    B.expect_src = g_fb;
    moy_flush_kick(g_fb, PANEL_ROWS);
    CHECK(moy_flush_drain());
    CHECK_EQ(B.nbands, FULL_BANDS);
    // The feeder ARRIVED before the copy landed and LEFT after it: the wait
    // was real, and it was band 0's.
    CHECK(B.bands[0].t_in < lands);
    CHECK(B.bands[0].t_out >= lands);
    CHECK(B.bands[1].t_out - B.bands[1].t_in < 1000);
    fold_expect("engine-fed snapshot", FOLD_LW, FOLD_LH);
    CHECK_EQ(moy_fold.inflight, false);
    CHECK_EQ(moy_fold.copying, false);
    CHECK_EQ(moy_flush.timeouts, 0);
}

static void sc_fold_snap_declines_to_a_memcpy(void) {
    // A row offset the engine cannot take (100-px rows are 200 B, so row 1
    // starts 200 B in): the copy is a memcpy, synchronous, and the engine is
    // never asked -- its refusal would be an error log per frame.
    int64_t t0 = h_now();
    bool as = fold_snap_or_fail(100, 60, 0, 1, 100, 50, 110, 70, 1, FOLD_W,
                                FOLD_H);
    CHECK(!as);
    CHECK_EQ(moy_fold.copying, false);
    CHECK_EQ(moy_fold.snaps_sync, 1);
    CHECK_EQ(moy_fold.snaps, 0);
    CHECK_EQ(h_dma_submits(), 0);
    CHECK_EQ(h_now(), t0);
    ref_composite_raster(f_ref, FOLD_W, FOLD_H, f_game, 100, 0, 1, 100, 50,
                         110, 70, 1);
    moy_fold_composite((uint8_t *)f_got, FOLD_W, FOLD_H);
    CHECK_EQ(memcmp(f_got, f_ref, (size_t)FOLD_W * FOLD_H * 2), 0);
    // An aligned offset with a length that is not: 80-px rows are 160 B.
    as = fold_snap_or_fail(80, 4, 0, 0, 80, 1, 0, 0, 1, FOLD_W, FOLD_H);
    CHECK(!as);
    CHECK_EQ(moy_fold.snaps_sync, 2);
    CHECK_EQ(h_dma_submits(), 0);
    // The engine cannot be installed: asked ONCE, then never again.
    h_dma_fail_install(true);
    as = SNAP_NATIVE();
    CHECK(!as);
    CHECK_EQ(h_dma_installs(), 1);
    CHECK_EQ(moy_fold.snaps_sync, 3);
    h_dma_fail_install(false);
    as = SNAP_NATIVE();
    CHECK(!as);
    CHECK_EQ(h_dma_installs(), 1);
    CHECK_EQ(h_dma_submits(), 0);
    CHECK_EQ(moy_fold.snaps, 0);
}

static void sc_fold_snap_a_full_queue_is_one_memcpy(void) {
    // A transient refusal (the queue is full) costs this frame a memcpy and
    // nothing else; an ARGUMENT refusal means the pre-check missed a rule,
    // and the engine is retired so it stops logging.
    h_dma_refuse(ESP_FAIL);
    CHECK(!SNAP_NATIVE());
    CHECK_EQ(h_dma_submits(), 1);
    CHECK_EQ(moy_fold.snaps_sync, 1);
    h_dma_refuse(0);
    CHECK(SNAP_NATIVE());
    CHECK_EQ(h_dma_submits(), 2);
    CHECK_EQ(moy_fold.snaps, 1);
    moy_fold_snap_fence();
    h_dma_refuse(ESP_ERR_INVALID_ARG);
    CHECK(!SNAP_NATIVE());
    CHECK_EQ(h_dma_submits(), 3);
    h_dma_refuse(0);
    CHECK(!SNAP_NATIVE());
    CHECK_EQ(h_dma_submits(), 3);
    CHECK_EQ(moy_fold.snaps_sync, 3);
}

static void sc_fold_snap_disarm_fence_and_reset_wait(void) {
    // disarm: the overlay's composite must read a LANDED snapshot.
    memset(f_scr, 0x11, sizeof f_scr);
    CHECK(SNAP_P8());
    int64_t lands = h_dma_lands_at();
    CHECK(moy_fold_disarm());
    CHECK(h_now() >= lands);
    CHECK_EQ(moy_fold.copying, false);
    ref_composite_raster(f_ref, FOLD_W, FOLD_H, f_game, 128, 0, 0, 128, 128,
                         96, 56, 1);
    moy_fold_composite((uint8_t *)f_got, FOLD_W, FOLD_H);
    CHECK_EQ(memcmp(f_got, f_ref, (size_t)FOLD_W * FOLD_H * 2), 0);
    // A snapshot the flush never consumed (a disarmed frame) is still landing
    // in the scratch: the next frame's fence waits for it before the scratch
    // is written again, with no flush in flight at all.
    CHECK(SNAP_P8());
    lands = h_dma_lands_at();
    CHECK_EQ(moy_flush.frame_busy, false);
    moy_fold_fence();
    CHECK(h_now() >= lands);
    CHECK_EQ(moy_fold.copying, false);
    // reset waits too: the buffers are about to be handed back.
    CHECK(SNAP_P8());
    lands = h_dma_lands_at();
    moy_fold_reset();
    CHECK(h_now() >= lands);
    CHECK_EQ(moy_fold.copying, false);
    CHECK(moy_fold.src == NULL);
    CHECK_EQ(moy_fold.armed, false);
    CHECK_EQ(moy_fold.snaps, 3);            // the meters survive a reset
    CHECK_EQ(h_gil_depth(), 0);
}

static void sc_fold_snap_fence_polls_until_the_copy_lands(void) {
    // The VM's snapshot fence polls the copy's latch instead of parking on
    // its landing (moy_fold.c: a parked VM let the copy land a tick late):
    // its delay loop runs, it never parks, and it returns when the DMA lands.
    CHECK(SNAP_NATIVE());
    CHECK_EQ(moy_fold.copying, true);
    int64_t lands = h_dma_lands_at();
    int delays = h_rom_delays;
    moy_fold_snap_fence();
    CHECK_EQ(moy_fold.copying, false);
    CHECK(h_rom_delays > delays);
    CHECK(h_now() >= lands);
    CHECK_EQ(moy_fold.snap_timeouts, 0);
    CHECK_EQ(h_gil_depth(), 0);
}

static void sc_fold_snap_timeout_retires_the_engine(void) {
    // A copy that never signals trips the deadline ONCE: counted, the latch
    // cleared, and every later snapshot a memcpy the engine is never asked
    // for.
    h_dma_stall(true);
    int64_t t0 = h_now();
    CHECK(SNAP_NATIVE());
    CHECK_EQ(moy_fold.copying, true);
    moy_fold_snap_fence();
    CHECK_EQ(moy_fold.copying, false);
    CHECK_EQ(moy_fold.snap_timeouts, 1);
    CHECK(h_now() - t0 >= MOY_FLUSH_TIMEOUT_US);
    CHECK(h_now() - t0 < MOY_FLUSH_TIMEOUT_US + 1000);
    CHECK_EQ(h_gil_depth(), 0);
    h_dma_stall(false);
    int submits = h_dma_submits();
    CHECK(!SNAP_NATIVE());
    CHECK_EQ(moy_fold.snaps_sync, 1);
    CHECK_EQ(h_dma_submits(), submits);
    ref_composite_raster(f_ref, FOLD_LW, FOLD_LH, f_game, 320, 0, 0, 320, 240,
                         80, 40, 1);
    moy_fold_composite((uint8_t *)f_got, FOLD_LW, FOLD_LH);
    CHECK_EQ(memcmp(f_got, f_ref, (size_t)FOLD_LW * FOLD_LH * 2), 0);
}

static void sc_fold_snap_release_gives_the_engine_back(void) {
    // A run's end: the copy in flight waited out, then the engine
    // uninstalled; the next snapshot installs it again and lands as before.
    // With no engine it is a no-op.
    moy_fold_snap_release();
    CHECK_EQ(h_dma_uninstalls(), 0);
    CHECK(SNAP_NATIVE());
    CHECK_EQ(moy_fold.copying, true);
    moy_fold_snap_release();
    CHECK_EQ(moy_fold.copying, false);
    CHECK(h_now() >= h_dma_lands_at());
    CHECK_EQ(f_scr[0], f_game[0]);
    CHECK_EQ(h_dma_uninstalls(), 1);
    CHECK(!h_dma_installed());
    CHECK_EQ(h_gil_depth(), 0);
    memset(f_scr, 0x11, sizeof f_scr);
    CHECK(SNAP_NATIVE());
    CHECK_EQ(h_dma_installs(), 2);
    CHECK(h_dma_installed());
    moy_fold_snap_fence();
    CHECK_EQ(f_scr[0], f_game[0]);
    moy_fold_snap_release();
    CHECK_EQ(h_dma_uninstalls(), 2);
    // A copy that never lands keeps its engine: the fence's deadline retires
    // it, and the driver refuses an uninstall while the copy is queued.
    h_dma_stall(true);
    CHECK(SNAP_NATIVE());
    moy_fold_snap_release();
    CHECK_EQ(moy_fold.snap_timeouts, 1);
    CHECK_EQ(h_dma_uninstalls(), 2);
    CHECK(h_dma_installed());
}

static void sc_fold_snap_timeout_on_the_feeder_is_bounded(void) {
    // The same bug fence from the FEEDER's side: band 0 gives up at the
    // deadline instead of holding the transport forever, the frame is the
    // engine's timeout (never a hang), and the frame after it is clean.
    h_dma_stall(true);
    bd_start(&OPS2);
    B.synth_us = 0;
    B.tx_us = 2000;
    B.fold_synth = true;
    CHECK(SNAP_NATIVE());
    CHECK(moy_fold_consume());
    B.expect_src = g_fb;
    moy_flush_kick(g_fb, PANEL_ROWS);
    CHECK(!moy_flush_drain());
    CHECK_EQ(moy_flush.timeouts, 1);
    CHECK_EQ(moy_fold.snap_timeouts, 1);
    CHECK_EQ(moy_fold.copying, false);
    CHECK_EQ(moy_fold.inflight, false);
    h_dma_stall(false);
    // Let the timed-out frame's bands clear the wire (the boards' frame_begin
    // recycles them; here the fixture is simply given the time), then the
    // next frame: a memcpy snapshot, a clean flush.
    h_advance(20000);
    B.nbands = 0;
    memset(B.slot_busy, 0, sizeof B.slot_busy);
    CHECK(!SNAP_NATIVE());
    ref_composite_raster(f_ref, FOLD_LW, FOLD_LH, f_game, 320, 0, 0, 320, 240,
                         80, 40, 1);
    CHECK(moy_fold_consume());
    moy_flush_kick(g_fb, PANEL_ROWS);
    CHECK(moy_flush_drain());
    CHECK_EQ(moy_flush.timeouts, 1);
    fold_expect("the frame after a feeder timeout", FOLD_LW, FOLD_LH);
}

static void sc_fold_snap_crop_bands_match_the_raster(void) {
    // The snapshot is a ROW RANGE at the raster's stride, and the rectangle
    // sits at (sx, sy) inside it: a narrow view in a wider raster, celeste's
    // row crop, the p8 full canvas, the Guition's native frame, and a window.
    fold_check_snap_linear(128, 128, 16, 14, 96, 100, 64, 20, 2, 32);
    fold_check_snap_linear(128, 128, 0, 4, 128, 120, 32, 0, 2, 32);
    fold_check_snap_linear(128, 128, 0, 0, 128, 128, 96, 56, 1, 40);
    fold_check_snap_linear(320, 240, 0, 0, 320, 240, 0, 0, 1, 36);
    fold_check_snap_rot(320, 240, 0, 0, 320, 240, 80, 40, 1, 0, 0, 0, FOLD_PW,
                        FOLD_PH);
    fold_check_snap_rot(128, 128, 0, 0, 128, 128, 112, 32, 2, 1, 0, 0, FOLD_PW,
                        FOLD_PH);
    fold_check_snap_rot(128, 128, 0, 4, 128, 120, 112, 40, 2, 0, 32, 96, 256,
                        256);
    fold_check_snap_rot(320, 240, 16, 0, 96, 240, 192, 40, 1, 1, 0, 0, FOLD_PW,
                        FOLD_PH);
    CHECK_EQ(moy_fold.snaps, 8);
    CHECK_EQ(moy_fold.snaps_sync, 0);
}

// A COMPILED CART'S FRAME (moy_fold_arm_frame): the frame as the cart left it
// in its linear memory -- blit's index bytes with 256 colours, or blit565's
// little-endian RGB565 -- snapshotted whole and resolved as each band is
// synthesized. The frame sits wherever the cart's allocator put it, so it is
// placed `skew` bytes past a 64-byte boundary. The oracle is written from the cart's bytes
// and the palette alone, never from the scratch.

#define FRAME_MAX (320 * 240 * 2)
static uint8_t f_lin[64 + FRAME_MAX + 64] __attribute__((aligned(64)));
static uint8_t f_fscr[FRAME_MAX + 128 + MOY_FOLD_LUT_BYTES + MOY_FOLD_PATCH_BYTES]
    __attribute__((aligned(64)));
static uint16_t f_canvas[320 * 240];            // the game canvas patches come from
static int16_t f_rects[4 * (MOY_FOLD_MAX_PATCHES + 1)];
static int f_nrects;
static uint16_t f_lut[256];

static size_t frame_bytes(int fmt, int gw, int gh) {
    return (size_t)gw * (size_t)gh * (fmt == MOY_FOLD_IDX8 ? 1u : 2u);
}

static uint8_t *frame_fill(int fmt, int gw, int gh, int skew) {
    uint8_t *fr = f_lin + 64 + skew;
    memset(f_lin, 0xEE, sizeof f_lin);
    memset(f_fscr, 0x11, sizeof f_fscr);
    for (int i = 0; i < 256; i++) {
        f_lut[i] = (uint16_t)(0x2000u + (unsigned)i * 157u);
    }
    for (int y = 0; y < gh; y++) {
        for (int x = 0; x < gw; x++) {
            size_t i = (size_t)y * (size_t)gw + (size_t)x;
            if (fmt == MOY_FOLD_IDX8) {
                fr[i] = (uint8_t)(x * 7 + y * 13 + (x ^ y));
            } else {
                uint16_t v = (uint16_t)(0x1000u + (unsigned)(y * 61 + x * 7)
                                        + ((unsigned)(x ^ y) << 5));
                fr[2 * i] = (uint8_t)(v & 0xFFu);
                fr[2 * i + 1] = (uint8_t)(v >> 8);
            }
        }
    }
    return fr;
}

static uint16_t frame_wire(int fmt, const uint8_t *fr, int gw, int x, int y) {
    size_t i = (size_t)y * (size_t)gw + (size_t)x;
    if (fmt == MOY_FOLD_IDX8) {
        return f_lut[fr[i]];
    }
    return (uint16_t)((fr[2 * i] << 8) | fr[2 * i + 1]);
}

// A frame pixel in wire order, or the game canvas's where a patch covers it.
static uint16_t frame_or_patch(int fmt, const uint8_t *fr, int gw, int x,
                               int y) {
    for (int i = 0; i < f_nrects; i++) {
        int rx = f_rects[4 * i], ry = f_rects[4 * i + 1];
        int rw = f_rects[4 * i + 2], rh = f_rects[4 * i + 3];
        if (x >= rx && x < rx + rw && y >= ry && y < ry + rh) {
            return f_canvas[(size_t)y * (size_t)gw + (size_t)x];
        }
    }
    return frame_wire(fmt, fr, gw, x, y);
}

static void ref_composite_frame(uint16_t *fb, int fb_w, int fb_h, int fmt,
                                const uint8_t *fr, int gw, int sx, int sy,
                                int vw, int vh, int ox, int oy, int scale) {
    memset(fb, 0, (size_t)fb_w * (size_t)fb_h * 2u);
    for (int y = 0; y < vh * scale; y++) {
        for (int x = 0; x < vw * scale; x++) {
            fb[(size_t)(oy + y) * (size_t)fb_w + (size_t)(ox + x)] =
                frame_or_patch(fmt, fr, gw, sx + x / scale, sy + y / scale);
        }
    }
}

// Arm over a frame; returns whether the copy is a DMA in flight.
static bool frame_arm_or_fail(int fmt, const uint8_t *fr, int gw, int gh,
                              int sx, int sy, int vw, int vh, int ox, int oy,
                              int scale, int fb_w, int fb_h, size_t *kept) {
    bool as = false;
    if (!moy_fold_arm_frame(fr, frame_bytes(fmt, gw, gh), fmt, f_lut, f_fscr,
                            sizeof f_fscr, gw, gh, sx, sy, vw, vh, ox, oy,
                            scale, fb_w, fb_h, f_rects, f_nrects,
                            (const uint8_t *)f_canvas, sizeof f_canvas, kept,
                            &as)) {
        h_fail("frame arm refused fmt %d %dx%d, %dx%d at (%d,%d) -> (%d,%d) "
               "x%d in %dx%d", fmt, gw, gh, vw, vh, sx, sy, ox, oy, scale,
               fb_w, fb_h);
    }
    return as;
}

// Both gathers against the frame's own composite, then again after the
// cart's memory has been spoiled: a band reads the snapshot, never the cart.
static void frame_check(int fmt, int skew, int gw, int gh, int sx, int sy,
                        int vw, int vh, int ox, int oy, int scale, int rot,
                        int band_rows) {
    const int fb_w = (rot < 0) ? FOLD_W : FOLD_LW;
    const int fb_h = (rot < 0) ? FOLD_H : FOLD_LH;
    uint8_t *fr = frame_fill(fmt, gw, gh, skew);
    size_t kept = 99;
    CHECK(frame_arm_or_fail(fmt, fr, gw, gh, sx, sy, vw, vh, ox, oy, scale,
                            fb_w, fb_h, &kept));
    CHECK_EQ(kept, (size_t)skew);
    // The engine's bytes are the frame's own: a line it shares with what lies
    // beside it is the CPU's to copy (moy_fold_arm_frame).
    const void *read;
    size_t bytes;
    h_dma_last(&read, &bytes);
    CHECK((const uint8_t *)read >= fr && (const uint8_t *)read + bytes <= fr + frame_bytes(fmt, gw, gh));
    ref_composite_frame(f_ref, fb_w, fb_h, fmt, fr, gw, sx, sy, vw, vh, ox,
                        oy, scale);
    char what[120];
    for (int pass = 0; pass < 2; pass++) {
        snprintf(what, sizeof what, "frame fmt %d skew %d %dx%d@(%d,%d)/%d -> "
                 "(%d,%d) x%d rot %d pass %d", fmt, skew, vw, vh, sx, sy, gw,
                 ox, oy, scale, rot, pass);
        if (rot < 0) {
            fold_gather_linear(fb_w, fb_h, band_rows);
            fold_expect(what, fb_w, fb_h);
        } else {
            fold_gather_rot_and_expect(what, rot, 0, 0, FOLD_PW, FOLD_PH);
        }
        CHECK_EQ(moy_fold.copying, false);
        memset(f_lin, 0x77, sizeof f_lin);
    }
    // The skipped composite -- the disarm's -- resolves the frame the same.
    moy_fold_composite((uint8_t *)f_got, fb_w, fb_h);
    snprintf(what, sizeof what, "frame fmt %d skew %d composite", fmt, skew);
    fold_expect(what, fb_w, fb_h);
    CHECK(moy_fold_disarm());
}

static void sc_fold_frame_arm_geometry(void) {
    size_t kept = 0;
    bool as = false;
    uint8_t *fr = frame_fill(MOY_FOLD_IDX8, 320, 240, 13);
    const size_t n8 = frame_bytes(MOY_FOLD_IDX8, 320, 240);
    // Taken: blit's frame 13 bytes past a boundary. It lands 13 bytes into the
    // scratch, the rectangle starts there, and the palette rides the tail.
    CHECK(moy_fold_arm_frame(fr, n8, MOY_FOLD_IDX8, f_lut, f_fscr,
                             sizeof f_fscr, 320, 240, 0, 0, 320, 240, 0, 0, 1,
                             FOLD_W, FOLD_H, NULL, 0, NULL, 0, &kept, &as));
    CHECK(as);
    CHECK_EQ(kept, 13);
    CHECK_EQ(moy_fold.armed, true);
    CHECK_EQ(moy_fold.fmt, MOY_FOLD_IDX8);
    CHECK(moy_fold.src == f_fscr + 13);
    CHECK(moy_fold.lut == (const uint16_t *)(f_fscr + ((13 + n8 + 63) & ~(size_t)63)));
    CHECK_EQ(moy_fold.npatch, 0);
    CHECK_EQ(memcmp(moy_fold.lut, f_lut, MOY_FOLD_LUT_BYTES), 0);
    CHECK_EQ(moy_fold.sstride, 320);
    CHECK_EQ(moy_fold.frame_arms, 1);
    moy_fold_snap_fence();
    CHECK_EQ(memcmp(f_fscr + 13, fr, n8), 0);
    CHECK(moy_fold_disarm());
    // blit565's frame, cropped: the whole frame is copied, the rectangle
    // starts at its row and column.
    fr = frame_fill(MOY_FOLD_LE565, 320, 240, 2);
    const size_t n16 = frame_bytes(MOY_FOLD_LE565, 320, 240);
    CHECK(moy_fold_arm_frame(fr, n16, MOY_FOLD_LE565, NULL, f_fscr,
                             sizeof f_fscr, 320, 240, 16, 8, 288, 224, 16, 8,
                             1, FOLD_W, FOLD_H, NULL, 0, NULL, 0, &kept, &as));
    CHECK_EQ(kept, 2);
    CHECK(moy_fold.src == f_fscr + 2 + 8 * 320 * 2);
    CHECK_EQ(moy_fold.sx, 16);
    CHECK(moy_fold.lut == NULL);
    moy_fold_snap_fence();
    CHECK_EQ(memcmp(f_fscr + 2, fr, n16), 0);
    CHECK(moy_fold_disarm());
    CHECK_EQ(moy_fold.frame_arms, 2);
    int submits = h_dma_submits();
    uint32_t snaps = moy_fold.snaps, sync = moy_fold.snaps_sync;
    // Refused, with nothing copied or latched: no frame, no scratch, a layout
    // that is not a frame's, a palette frame without its palette, a frame
    // shorter than its size, a scratch without room for the span and the
    // palette (or of odd length), a rectangle outside the frame, and the
    // geometry the other arms refuse.
    CHECK(!moy_fold_arm_frame(NULL, n8, MOY_FOLD_IDX8, f_lut, f_fscr,
                              sizeof f_fscr, 320, 240, 0, 0, 320, 240, 0, 0, 1,
                              FOLD_W, FOLD_H, NULL, 0, NULL, 0, &kept, &as));
    CHECK(!moy_fold_arm_frame(fr, n8, MOY_FOLD_IDX8, f_lut, NULL,
                              sizeof f_fscr, 320, 240, 0, 0, 320, 240, 0, 0, 1,
                              FOLD_W, FOLD_H, NULL, 0, NULL, 0, &kept, &as));
    CHECK(!moy_fold_arm_frame(fr, n16, MOY_FOLD_WIRE, NULL, f_fscr,
                              sizeof f_fscr, 320, 240, 0, 0, 320, 240, 0, 0, 1,
                              FOLD_W, FOLD_H, NULL, 0, NULL, 0, &kept, &as));
    CHECK(!moy_fold_arm_frame(fr, n8, MOY_FOLD_IDX8, NULL, f_fscr,
                              sizeof f_fscr, 320, 240, 0, 0, 320, 240, 0, 0, 1,
                              FOLD_W, FOLD_H, NULL, 0, NULL, 0, &kept, &as));
    CHECK(!moy_fold_arm_frame(fr, n16 - 1, MOY_FOLD_LE565, NULL, f_fscr,
                              sizeof f_fscr, 320, 240, 0, 0, 320, 240, 0, 0, 1,
                              FOLD_W, FOLD_H, NULL, 0, NULL, 0, &kept, &as));
    CHECK(!moy_fold_arm_frame(fr, n16, MOY_FOLD_LE565, NULL, f_fscr,
                              n16 + MOY_FOLD_LUT_BYTES, 320, 240, 0, 0, 320,
                              240, 0, 0, 1, FOLD_W, FOLD_H, NULL, 0, NULL, 0,
                              &kept, &as));
    // Patches: more rects than the fold holds, more bytes than it copies,
    // rects with no canvas to take them from, and a canvas smaller than the
    // frame.
    int16_t five[20] = { 0, 0, 4, 4, 8, 0, 4, 4, 16, 0, 4, 4, 24, 0, 4, 4,
                         32, 0, 4, 4 };
    int16_t big[4] = { 0, 0, 320, 20 };
    CHECK(!moy_fold_arm_frame(fr, n16, MOY_FOLD_LE565, NULL, f_fscr,
                              sizeof f_fscr, 320, 240, 0, 0, 320, 240, 0, 0,
                              1, FOLD_W, FOLD_H, five, 5,
                              (const uint8_t *)f_canvas, sizeof f_canvas,
                              &kept, &as));
    CHECK(!moy_fold_arm_frame(fr, n16, MOY_FOLD_LE565, NULL, f_fscr,
                              sizeof f_fscr, 320, 240, 0, 0, 320, 240, 0, 0,
                              1, FOLD_W, FOLD_H, big, 1,
                              (const uint8_t *)f_canvas, sizeof f_canvas,
                              &kept, &as));
    CHECK(!moy_fold_arm_frame(fr, n16, MOY_FOLD_LE565, NULL, f_fscr,
                              sizeof f_fscr, 320, 240, 0, 0, 320, 240, 0, 0,
                              1, FOLD_W, FOLD_H, five, 1, NULL, 0, &kept,
                              &as));
    CHECK(!moy_fold_arm_frame(fr, n16, MOY_FOLD_LE565, NULL, f_fscr,
                              sizeof f_fscr, 320, 240, 0, 0, 320, 240, 0, 0,
                              1, FOLD_W, FOLD_H, five, 1,
                              (const uint8_t *)f_canvas, 100, &kept, &as));
    CHECK(!moy_fold_arm_frame(fr, n16, MOY_FOLD_LE565, NULL, f_fscr,
                              sizeof f_fscr - 1, 320, 240, 0, 0, 320, 240, 0,
                              0, 1, FOLD_W, FOLD_H, NULL, 0, NULL, 0, &kept, &as));
    CHECK(!moy_fold_arm_frame(fr, n16, MOY_FOLD_LE565, NULL, f_fscr,
                              sizeof f_fscr, 320, 240, 8, 0, 320, 240, 0, 0, 1,
                              FOLD_W, FOLD_H, NULL, 0, NULL, 0, &kept, &as));
    CHECK(!moy_fold_arm_frame(fr, n16, MOY_FOLD_LE565, NULL, f_fscr,
                              sizeof f_fscr, 320, 240, 0, 1, 320, 240, 0, 0, 1,
                              FOLD_W, FOLD_H, NULL, 0, NULL, 0, &kept, &as));
    CHECK(!moy_fold_arm_frame(fr, n16, MOY_FOLD_LE565, NULL, f_fscr,
                              sizeof f_fscr, 320, 240, 0, 0, 320, 240, 8, 0, 1,
                              FOLD_W, FOLD_H, NULL, 0, NULL, 0, &kept, &as));
    CHECK(!moy_fold_arm_frame(fr, n16, MOY_FOLD_LE565, NULL, f_fscr,
                              sizeof f_fscr, 320, 240, 0, 0, 320, 240, 0, 0, 0,
                              FOLD_W, FOLD_H, NULL, 0, NULL, 0, &kept, &as));
    CHECK_EQ(moy_fold.armed, false);
    CHECK_EQ(moy_fold.copying, false);
    CHECK_EQ(h_dma_submits(), submits);
    CHECK_EQ(moy_fold.snaps, snaps);
    CHECK_EQ(moy_fold.snaps_sync, sync);
    CHECK_EQ(moy_fold.frame_arms, 2);
}

static void sc_fold_frame_idx_bands_match_the_frame(void) {
    // The T-Deck's whole screen, at every alignment a cart's frame can have;
    // a declared small canvas cropped and scaled; the Guition's game window
    // both ways up.
    for (int skew = 0; skew < 64; skew += 13) {
        frame_check(MOY_FOLD_IDX8, skew, 320, 240, 0, 0, 320, 240, 0, 0, 1,
                    -1, 32);
    }
    frame_check(MOY_FOLD_IDX8, 7, 160, 120, 8, 4, 144, 112, 16, 8, 2, -1, 36);
    frame_check(MOY_FOLD_IDX8, 40, 320, 240, 0, 0, 320, 240, 80, 40, 1, 0, 32);
    frame_check(MOY_FOLD_IDX8, 1, 320, 240, 0, 0, 320, 240, 80, 40, 1, 1, 32);
    CHECK_EQ(moy_fold.snaps_sync, 0);
}

static void sc_fold_frame_565_bands_match_the_frame(void) {
    // Word-aligned (two pixels a word), half-word aligned and odd (a byte at a
    // time): the same pixels either way.
    frame_check(MOY_FOLD_LE565, 0, 320, 240, 0, 0, 320, 240, 0, 0, 1, -1, 32);
    frame_check(MOY_FOLD_LE565, 2, 320, 240, 0, 0, 320, 240, 0, 0, 1, -1, 32);
    frame_check(MOY_FOLD_LE565, 33, 320, 240, 0, 0, 320, 240, 0, 0, 1, -1, 32);
    frame_check(MOY_FOLD_LE565, 4, 160, 120, 8, 4, 144, 112, 16, 8, 2, -1, 36);
    frame_check(MOY_FOLD_LE565, 8, 320, 240, 0, 0, 320, 240, 80, 40, 1, 0, 32);
    frame_check(MOY_FOLD_LE565, 3, 320, 240, 16, 0, 288, 240, 96, 40, 1, 1, 32);
    CHECK_EQ(moy_fold.snaps_sync, 0);
}

static void sc_fold_frame_patches_come_from_the_canvas(void) {
    // What the console draws over a frame: the FPS chip in the corner, the
    // perf HUD line over it, a rect half off the frame and one wholly off it.
    for (int i = 0; i < 320 * 240; i++) {
        f_canvas[i] = (uint16_t)(0x8000u | (unsigned)(i * 11));
    }
    const int16_t rects[16] = { 293, 229, 27, 10,  230, 219, 90, 10,
                                -6, 100, 20, 8,   400, 10, 8, 8 };
    memcpy(f_rects, rects, sizeof rects);
    f_nrects = 4;
    for (int fmt = MOY_FOLD_LE565; fmt <= MOY_FOLD_IDX8; fmt++) {
        frame_check(fmt, 5, 320, 240, 0, 0, 320, 240, 0, 0, 1, -1, 32);
        CHECK_EQ(moy_fold.npatch, 3);            // the one off the frame is none
        frame_check(fmt, 9, 320, 240, 0, 0, 320, 240, 80, 40, 1, 0, 32);
        frame_check(fmt, 2, 320, 240, 0, 0, 320, 240, 80, 40, 1, 1, 32);
        frame_check(fmt, 0, 320, 240, 16, 8, 288, 224, 16, 8, 1, -1, 36);
    }
    // The patches were copied at the arm: the canvas is the console's to
    // draw on again the moment the arm returns.
    uint8_t *fr = frame_fill(MOY_FOLD_IDX8, 320, 240, 3);
    size_t kept = 0;
    frame_arm_or_fail(MOY_FOLD_IDX8, fr, 320, 240, 0, 0, 320, 240, 0, 0, 1,
                      FOLD_W, FOLD_H, &kept);
    ref_composite_frame(f_ref, FOLD_W, FOLD_H, MOY_FOLD_IDX8, fr, 320, 0, 0,
                        320, 240, 0, 0, 1);
    for (int i = 0; i < 320 * 240; i++) {
        f_canvas[i] = 0x1234;
    }
    fold_gather_linear(FOLD_W, FOLD_H, 32);
    fold_expect("patches copied at the arm", FOLD_W, FOLD_H);
    CHECK(moy_fold_disarm());
    f_nrects = 0;
}

static void sc_fold_frame_shown_again_from_the_scratch(void) {
    // The last frame shown, handed over again from the copy the scratch keeps
    // (the cart drew no new one): it is where the arm would copy it, so it is
    // armed in place -- no copy, no DMA -- and its bands are its composite.
    uint8_t *fr = frame_fill(MOY_FOLD_IDX8, 320, 240, 29);
    size_t kept = 0;
    frame_arm_or_fail(MOY_FOLD_IDX8, fr, 320, 240, 0, 0, 320, 240, 0, 0, 1,
                      FOLD_W, FOLD_H, &kept);
    ref_composite_frame(f_ref, FOLD_W, FOLD_H, MOY_FOLD_IDX8, fr, 320, 0, 0,
                        320, 240, 0, 0, 1);
    moy_fold_snap_fence();
    CHECK(moy_fold_disarm());
    memset(f_lin, 0x77, sizeof f_lin);            // the cart's memory moved on
    int submits = h_dma_submits();
    uint32_t snaps = moy_fold.snaps, sync = moy_fold.snaps_sync;
    size_t again = 0;
    frame_arm_or_fail(MOY_FOLD_IDX8, f_fscr + kept, 320, 240, 0, 0, 320, 240,
                      0, 0, 1, FOLD_W, FOLD_H, &again);
    CHECK_EQ(again, kept);
    CHECK_EQ(h_dma_submits(), submits);
    CHECK_EQ(moy_fold.snaps, snaps);
    CHECK_EQ(moy_fold.snaps_sync, sync);
    CHECK_EQ(moy_fold.copying, false);
    fold_gather_linear(FOLD_W, FOLD_H, 32);
    fold_expect("the kept frame, shown again", FOLD_W, FOLD_H);
    CHECK(moy_fold_disarm());
}

static void sc_fold_frame_through_the_engine(void) {
    // A board's flush of a frame whose snapshot is still in flight when the
    // feeder reaches band 0: every band is the frame's -- the scratch holds
    // poison until the copy lands -- and the cart's memory can be spoiled
    // the moment the snapshot fence lets it go.
    bd_start(&OPS2);
    B.synth_us = 0;
    B.tx_us = 2000;
    B.fold_synth = true;
    uint8_t *fr = frame_fill(MOY_FOLD_IDX8, 320, 240, 21);
    size_t kept = 0;
    CHECK(frame_arm_or_fail(MOY_FOLD_IDX8, fr, 320, 240, 0, 0, 320, 240, 80,
                            40, 1, FOLD_LW, FOLD_LH, &kept));
    ref_composite_frame(f_ref, FOLD_LW, FOLD_LH, MOY_FOLD_IDX8, fr, 320, 0, 0,
                        320, 240, 80, 40, 1);
    int64_t lands = h_dma_lands_at();
    CHECK(moy_fold_consume());
    B.expect_src = g_fb;
    moy_flush_kick(g_fb, PANEL_ROWS);
    CHECK(moy_flush_drain());
    CHECK_EQ(B.nbands, FULL_BANDS);
    CHECK(B.bands[0].t_in < lands);
    CHECK(B.bands[0].t_out >= lands);
    fold_expect("engine-fed frame", FOLD_LW, FOLD_LH);
    CHECK_EQ(moy_fold.inflight, false);
    // The next frame, blit565 this time, over the same scratch: the caller's
    // fence, then the arm; and once the snapshot fence has let the cart's
    // memory go, the cart spoils it before the flush even starts.
    moy_fold_fence();
    B.nbands = 0;
    fr = frame_fill(MOY_FOLD_LE565, 320, 240, 6);
    ref_composite_frame(f_ref, FOLD_LW, FOLD_LH, MOY_FOLD_LE565, fr, 320, 0,
                        0, 320, 240, 80, 40, 1);
    CHECK(frame_arm_or_fail(MOY_FOLD_LE565, fr, 320, 240, 0, 0, 320, 240, 80,
                            40, 1, FOLD_LW, FOLD_LH, &kept));
    moy_fold_snap_fence();
    memset(f_lin, 0x77, sizeof f_lin);
    CHECK(moy_fold_consume());
    moy_flush_kick(g_fb, PANEL_ROWS);
    CHECK(moy_flush_drain());
    fold_expect("engine-fed blit565 frame", FOLD_LW, FOLD_LH);
    CHECK_EQ(moy_fold.frame_arms, 2);
    CHECK_EQ(moy_flush.timeouts, 0);
}

// A HELD FRAME: armed where it lies.
static void held_arm_or_fail(int fmt, const uint8_t *fr, int gw, int gh, int sy, int vh,
                             int ox, int oy, int scale, int fb_w, int fb_h) {
    if (!moy_fold_arm_held(fr, frame_bytes(fmt, gw, gh), fmt, f_lut, f_fscr, sizeof f_fscr,
                           gw, gh, sy, vh, ox, oy, scale, fb_w, fb_h)) {
        h_fail("held arm refused fmt %d %dx%d rows %d+%d", fmt, gw, gh, sy, vh);
    }
}

static void sc_fold_held_bands_read_the_frame(void) {
    // Both layouts, at every alignment, whole and cropped, through both
    // gathers: the frame's own composite, with no copy made of it; and a band
    // reads the frame as it is then, which is why its game leaves it alone.
    for (int fmt = MOY_FOLD_LE565; fmt <= MOY_FOLD_IDX8; fmt++) {
        for (int skew = 0; skew < 8; skew += 3) {
            uint8_t *fr = frame_fill(fmt, 320, 240, skew);
            held_arm_or_fail(fmt, fr, 320, 240, 0, 240, 80, 40, 1, FOLD_LW, FOLD_LH);
            CHECK(moy_fold.src == fr);
            ref_composite_frame(f_ref, FOLD_LW, FOLD_LH, fmt, fr, 320, 0, 0, 320, 240, 80, 40, 1);
            fold_gather_rot_and_expect("held, turned", 0, 0, 0, FOLD_PW, FOLD_PH);
            CHECK(moy_fold_disarm());
            held_arm_or_fail(fmt, fr, 320, 240, 8, 224, 0, 8, 1, FOLD_W, FOLD_H);
            ref_composite_frame(f_ref, FOLD_W, FOLD_H, fmt, fr, 320, 0, 8, 320, 224, 0, 8, 1);
            fold_gather_linear(FOLD_W, FOLD_H, 32);
            fold_expect("held, cropped", FOLD_W, FOLD_H);
            // Let go: what is read from here on is the scratch.
            moy_fold_let_go();
            CHECK(moy_fold.src >= f_fscr && moy_fold.src < f_fscr + sizeof f_fscr);
            CHECK(moy_fold_disarm());
        }
    }
    CHECK_EQ(h_dma_submits(), 0);
    CHECK_EQ(moy_fold.snaps_sync, 0);
    // Refused, nothing latched: a wire frame, no palette, no room for the
    // frame and the palette, a view past the frame, a frame too short.
    uint8_t *fr = frame_fill(MOY_FOLD_IDX8, 320, 240, 0);
    const size_t n = frame_bytes(MOY_FOLD_IDX8, 320, 240);
    CHECK(!moy_fold_arm_held(fr, 2 * n, MOY_FOLD_WIRE, NULL, f_fscr, sizeof f_fscr, 320, 240,
                             0, 240, 0, 0, 1, FOLD_W, FOLD_H));
    CHECK(!moy_fold_arm_held(fr, n, MOY_FOLD_IDX8, NULL, f_fscr, sizeof f_fscr, 320, 240, 0,
                             240, 0, 0, 1, FOLD_W, FOLD_H));
    CHECK(!moy_fold_arm_held(fr, n, MOY_FOLD_IDX8, f_lut, f_fscr, n + MOY_FOLD_LUT_BYTES - 1,
                             320, 240, 0, 240, 0, 0, 1, FOLD_W, FOLD_H));
    CHECK(!moy_fold_arm_held(fr, n, MOY_FOLD_IDX8, f_lut, f_fscr, sizeof f_fscr, 320, 240, 1,
                             240, 0, 0, 1, FOLD_W, FOLD_H));
    CHECK(!moy_fold_arm_held(fr, n - 1, MOY_FOLD_IDX8, f_lut, f_fscr, sizeof f_fscr, 320, 240,
                             0, 240, 0, 0, 1, FOLD_W, FOLD_H));
    CHECK_EQ(moy_fold.armed, false);
}

static void sc_fold_held_let_go_waits_for_the_feed(void) {
    // The game's memory goes the moment moy_fold_let_go returns: every band
    // of it has been read by then, the frame still on the wire.
    bd_start(&OPS2);
    B.synth_us = 0;
    B.tx_us = 2000;
    B.fold_synth = true;
    uint8_t *fr = frame_fill(MOY_FOLD_IDX8, 320, 240, 5);
    held_arm_or_fail(MOY_FOLD_IDX8, fr, 320, 240, 0, 240, 80, 40, 1, FOLD_LW, FOLD_LH);
    ref_composite_frame(f_ref, FOLD_LW, FOLD_LH, MOY_FOLD_IDX8, fr, 320, 0, 0, 320, 240, 80,
                        40, 1);
    CHECK(moy_fold_consume());
    B.expect_src = g_fb;
    moy_flush_kick(g_fb, PANEL_ROWS);
    moy_fold_let_go();
    CHECK_EQ(moy_flush.bnc_next, moy_flush.bnc_total);
    CHECK_EQ(moy_flush.frame_busy, true);
    memset(f_lin, 0x77, sizeof f_lin);
    CHECK(moy_flush_drain());
    fold_expect("held, let go under way", FOLD_LW, FOLD_LH);
    int64_t t0 = h_now();
    moy_fold_let_go();                      // nothing held: nothing waited for
    CHECK_EQ(h_now(), t0);
}

static void sc_fold_held_let_go_is_bounded(void) {
    // A panel that takes nothing: the wait ends, and a band fed after it reads
    // the scratch, never the memory the game had.
    bd_start(&OPS2);
    B.tx_us = -1;
    uint8_t *fr = frame_fill(MOY_FOLD_IDX8, 320, 240, 0);
    held_arm_or_fail(MOY_FOLD_IDX8, fr, 320, 240, 0, 240, 80, 40, 1, FOLD_LW, FOLD_LH);
    CHECK(moy_fold_consume());
    B.expect_src = g_fb;
    moy_flush_kick(g_fb, PANEL_ROWS);
    int64_t t0 = h_now();
    moy_fold_let_go();
    CHECK(h_now() - t0 <= MOY_FLUSH_TIMEOUT_US + 1000);
    CHECK(moy_fold.src == f_fscr);
    moy_flush_drain();
}

// ---------------------------------------------------------------------------

typedef struct {
    const char *name;
    void (*fn)(void);
} scenario_t;

static const scenario_t SCENARIOS[] = {
    { "normal_frame", sc_normal_frame },
    { "gate_runs_in_a_band_gap", sc_gate_runs_in_a_band_gap },
    { "gate_opened_mid_frame_waits_it_out", sc_gate_opened_mid_frame_waits_it_out },
    { "partial_last_band", sc_partial_last_band },
    { "band_count_rounds_up", sc_band_count_rounds_up },
    { "slot_pacing_two_slots", sc_slot_pacing_two_slots },
    { "slot_pacing_one_slot", sc_slot_pacing_one_slot },
    { "reset_order", sc_reset_order },
    { "stale_completions_at_the_arm", sc_stale_completions_at_the_arm },
    { "feed_timeout", sc_feed_timeout },
    { "tail_timeout", sc_tail_timeout },
    { "drain_fast_path", sc_drain_fast_path },
    { "drain_bounded_wait", sc_drain_bounded_wait },
    { "drain_reports_busy_during_frame_end",
      sc_drain_reports_busy_during_frame_end },
    { "kick_clears_a_stale_done_credit", sc_kick_clears_a_stale_done_credit },
    { "frame_busy_clears_before_the_give", sc_frame_busy_clears_before_the_give },
    { "two_waiters_both_wake_with_the_frame", sc_two_waiters_both_wake_with_the_frame },
    { "kick_marks_busy_before_the_give", sc_kick_marks_busy_before_the_give },
    { "frame_begin_failure", sc_frame_begin_failure },
    { "queue_error_stops_the_feed", sc_queue_error_stops_the_feed },
    { "queue_error_still_bounds_the_tail_wait",
      sc_queue_error_still_bounds_the_tail_wait },
    { "stop_after_a_queue_error_finds_a_quiet_bus",
      sc_stop_after_a_queue_error_finds_a_quiet_bus },
    { "kick_clears_the_latched_error", sc_kick_clears_the_latched_error },
    { "idle_gap_accounting", sc_idle_gap_accounting },
    { "last_flush_us_is_the_isr_stamp", sc_last_flush_us_is_the_isr_stamp },
    { "last_flush_us_survives_a_32bit_wrap",
      sc_last_flush_us_survives_a_32bit_wrap },
    { "pump_and_feed_meters", sc_pump_and_feed_meters },
    { "meters_latch_at_the_next_kick", sc_meters_latch_at_the_next_kick },
    { "failure_counters_are_positional", sc_failure_counters_are_positional },
    { "start_validation", sc_start_validation },
    { "start_out_of_memory", sc_start_out_of_memory },
    { "start_semaphore_failure", sc_start_semaphore_failure },
    { "start_task_failure", sc_start_task_failure },
    { "start_is_idempotent", sc_start_is_idempotent },
    { "stop_success", sc_stop_success },
    { "stop_failure_keeps_the_bounce", sc_stop_failure_keeps_the_bounce },
    { "reset_leaves_frame_clean", sc_reset_leaves_frame_clean },
    { "lend_keeps_the_vm_frame", sc_lend_keeps_the_vm_frame },
    { "isr_without_a_feeder", sc_isr_without_a_feeder },
    // The GAME FOLD (moy_fold.c). The `fold_` prefix is load-bearing:
    // tests/test_flush_fold.py owns these and tests/test_moy_flush_c.py
    // excludes them, so a failure names the subject that broke.
    { "fold_arm_geometry", sc_fold_arm_geometry },
    { "fold_latch_is_one_shot", sc_fold_latch_is_one_shot },
    { "fold_disarm_performs_the_composite",
      sc_fold_disarm_performs_the_composite },
    { "fold_bands_match_the_composite", sc_fold_bands_match_the_composite },
    { "fold_turn_is_the_rotated_frame", sc_fold_turn_is_the_rotated_frame },
    { "fold_turn_straight_is_a_copy", sc_fold_turn_straight_is_a_copy },
    { "fold_bezel_is_the_consoles", sc_fold_bezel_is_the_consoles },
    { "fold_kept_glass_stands_around_the_game",
      sc_fold_kept_glass_stands_around_the_game },
    { "fold_window_ships_the_game_once_the_glass_holds_it",
      sc_fold_window_ships_the_game_once_the_glass_holds_it },
    { "fold_rot_bands_match_the_composite",
      sc_fold_rot_bands_match_the_composite },
    { "fold_stick_in_every_gather", sc_fold_stick_in_every_gather },
    { "fold_marks_over_a_whole_frame", sc_fold_marks_over_a_whole_frame },
    { "fold_foot_stands_under_a_whole_frame", sc_fold_foot_stands_under_a_whole_frame },
    { "fold_stick_leaves_no_trail", sc_fold_stick_leaves_no_trail },
    { "fold_game_bands_match_the_composite",
      sc_fold_game_bands_match_the_composite },
    { "fold_fence_waits_for_the_feed", sc_fold_fence_waits_for_the_feed },
    { "fold_reset_keeps_the_meter", sc_fold_reset_keeps_the_meter },
    { "fold_snap_arm_geometry", sc_fold_snap_arm_geometry },
    { "fold_snap_lands_by_dma", sc_fold_snap_lands_by_dma },
    { "fold_snap_the_feeder_waits", sc_fold_snap_the_feeder_waits },
    { "fold_snap_declines_to_a_memcpy", sc_fold_snap_declines_to_a_memcpy },
    { "fold_snap_a_full_queue_is_one_memcpy",
      sc_fold_snap_a_full_queue_is_one_memcpy },
    { "fold_snap_disarm_fence_and_reset_wait",
      sc_fold_snap_disarm_fence_and_reset_wait },
    { "fold_snap_fence_polls_until_the_copy_lands",
      sc_fold_snap_fence_polls_until_the_copy_lands },
    { "fold_snap_timeout_retires_the_engine",
      sc_fold_snap_timeout_retires_the_engine },
    { "fold_snap_release_gives_the_engine_back",
      sc_fold_snap_release_gives_the_engine_back },
    { "fold_snap_timeout_on_the_feeder_is_bounded",
      sc_fold_snap_timeout_on_the_feeder_is_bounded },
    { "fold_snap_crop_bands_match_the_raster",
      sc_fold_snap_crop_bands_match_the_raster },
    { "fold_frame_arm_geometry", sc_fold_frame_arm_geometry },
    { "fold_frame_idx_bands_match_the_frame",
      sc_fold_frame_idx_bands_match_the_frame },
    { "fold_frame_565_bands_match_the_frame",
      sc_fold_frame_565_bands_match_the_frame },
    { "fold_frame_patches_come_from_the_canvas",
      sc_fold_frame_patches_come_from_the_canvas },
    { "fold_frame_shown_again_from_the_scratch",
      sc_fold_frame_shown_again_from_the_scratch },
    { "fold_frame_through_the_engine", sc_fold_frame_through_the_engine },
    { "fold_held_bands_read_the_frame", sc_fold_held_bands_read_the_frame },
    { "fold_held_let_go_waits_for_the_feed", sc_fold_held_let_go_waits_for_the_feed },
    { "fold_held_let_go_is_bounded", sc_fold_held_let_go_is_bounded },
};

#define N_SCENARIOS ((int)(sizeof SCENARIOS / sizeof SCENARIOS[0]))

int main(int argc, char **argv) {
    if (argc == 2 && strcmp(argv[1], "--list") == 0) {
        for (int i = 0; i < N_SCENARIOS; i++) { printf("%s\n", SCENARIOS[i].name); }
        return 0;
    }
    if (argc != 2) {
        fprintf(stderr, "usage: %s <scenario>|--list\n", argv[0]);
        return 2;
    }
    for (int i = 0; i < N_SCENARIOS; i++) {
        if (strcmp(argv[1], SCENARIOS[i].name) != 0) { continue; }
        h_harness_init(SCENARIOS[i].name);
        SCENARIOS[i].fn();
        CHECK_EQ(h_gil_depth(), 0);
        printf("PASS %s\n", SCENARIOS[i].name);
        return 0;
    }
    fprintf(stderr, "unknown scenario: %s\n", argv[1]);
    return 2;
}
