// THE PACE of a native module on a console that comes round faster than 60
// times a second: an update that comes before a frame is due waits for the
// frame, and the wait is part of the next update's time, so the game keeps
// its speed and each of its sixty pictures is shown once, none of them twice
// in the place of the next. The wait is under a frame and holds no lock. A
// wasm module has one thread, the page's, and does not wait.
#ifndef MOY_WAIT_H
#define MOY_WAIT_H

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

#endif
