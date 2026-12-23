// THE PACE BEHIND A RUN IN FRONT (moy_play.h): the loop's sleep while the
// kernel drives a run and the console's Python has no frame. What the VM's
// scheduler holds (a machine.Timer's callback, micropython.schedule's) runs
// here, between two frames, where no run is half way through one: at the
// frame's end, and as soon as its interrupt wakes the sleep. Nothing wakes it
// at a rate: a sleep nobody ends is one wait, for the pace.
//
// The caller's four calls, so a host test drives the body (tests/
// test_front_wait.py).
#ifndef MOY_FRONT_WAIT_H
#define MOY_FRONT_WAIT_H

#include <stdbool.h>
#include <stdint.h>

typedef struct {
    uint32_t (*now)(void);              // ms
    bool (*due)(void);                  // the scheduler holds a callback
    void (*run)(void);                  // run what it holds
    bool (*wait)(uint32_t ms);          // up to `ms`; true: woken before
} moy_front_wait_t;

// `ms` 0, a frame with no time left: what is due still runs, once.
static inline void moy_front_wait(uint32_t ms, const moy_front_wait_t *o) {
    uint32_t t0 = o->now();
    for (;;) {
        if (o->due()) {
            o->run();
        }
        uint32_t gone = o->now() - t0;
        if (gone >= ms || !o->wait(ms - gone)) {
            return;
        }
    }
}

#endif
