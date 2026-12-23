// THE PACE: the frames an update runs. The cart is paced free, so an update
// comes once a drawn frame, and its time is worth some frames of the game's
// `rate`, MOY_RG_BATCH at the most (a console too slow for more drops the
// time, and plays slower).
//
// A match's ticks are its frames: each is one or two sixtieths of a second,
// which a native module is told in whole milliseconds (16, 17, 17) and a
// wasm module as the fraction, so the tick is rounded to sixtieths, and a
// console on either runs the same frames of the same tick. The time is
// counted in whole millionths of a frame, for a 50 Hz game in a match too.
//
// Out of a match a native module's update that comes before a frame is due
// waits for the frame, and the wait is part of the next update's time, so a
// console that comes round faster than 60 times a second keeps the game's
// speed and shows each of its pictures once, none of them twice in the place
// of the next. The wait is under a frame and holds no lock. A wasm module
// has one thread, the page's, and does not wait.
#ifndef MOY_WAIT_H
#define MOY_WAIT_H

#include <stdint.h>

#include "moy_rg.h"

#define MOY_RG_BATCH 4
#define MOY_RG_WHOLE 1000000            // a frame's millionths

#ifndef __wasm__
#include <time.h>
#include <unistd.h>

// Waits `s` seconds: asleep for all but its end (a board's sleep ends on a
// scheduler tick), then on the clock.
static inline void moy_rg_wait(float s) {
    struct timespec from, now;
    clock_gettime(CLOCK_MONOTONIC, &from);
    if (s > 0.003f) {
        usleep((useconds_t)((s - 0.003f) * 1e6f));
    }
    do {
        clock_gettime(CLOCK_MONOTONIC, &now);
    } while ((float)(now.tv_sec - from.tv_sec) + (float)(now.tv_nsec - from.tv_nsec) * 1e-9f < s);
}
#endif

static inline int moy_rg_frames(float dt, int rate) {
    static int64_t due;
    if (moy_rg_match()) {
        due += (int64_t)(dt * 60.0f + 0.5f) * rate * MOY_RG_WHOLE / 60;
    } else if (dt > 0.0f) {
        due += (int64_t)(dt * (float)(rate * MOY_RG_WHOLE));
    }
    int n = (int)(due / MOY_RG_WHOLE);
#ifndef __wasm__
    if (n == 0 && !moy_rg_match()) {
        moy_rg_wait((float)(MOY_RG_WHOLE - due) / (float)(rate * MOY_RG_WHOLE));
        n = 1;
    }
#endif
    n = n > MOY_RG_BATCH ? MOY_RG_BATCH : n;
    due = n == MOY_RG_BATCH ? 0 : due - (int64_t)n * MOY_RG_WHOLE;
    return n;
}

#endif
