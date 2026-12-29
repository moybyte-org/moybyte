// SPDX-License-Identifier: GPL-2.0-or-later
//
// One thread's sleep and another's wake: a mutex held empty, whose unlock is
// the wake (the SDK has no condition variable, and its mutex any thread may
// give). A sleep said is woken once and always slept, so a mutex is never
// unlocked twice; what was missed is found by the look after it was said:
//
//     bell_say(&b); if (nothing to do) bell_sleep(&b);
//
// A word has one writer, so an atomic load or store is all either side needs:
// an ESP32-S3's compare-and-set is not atomic between its cores in PSRAM.
#ifndef MOY_BELL_H
#define MOY_BELL_H
#ifndef __wasm__
#include <pthread.h>
#include <stdint.h>

typedef struct {
    pthread_mutex_t m;
    uint32_t said;          // the sleeper's: how often it said it sleeps
    uint32_t rung;          // the waker's
    int open;               // the sleeper's: said, and not slept
} bell_t;

static inline void bell_init(bell_t *b) {
    pthread_mutex_init(&b->m, NULL);
    pthread_mutex_lock(&b->m);
}
static inline void bell_ring(bell_t *b) {
    if (__atomic_load_n(&b->said, __ATOMIC_SEQ_CST) == b->rung) return;
    b->rung++;
    pthread_mutex_unlock(&b->m);
}
static inline void bell_say(bell_t *b) {
    if (b->open) return;
    b->open = 1;
    __atomic_store_n(&b->said, b->said + 1, __ATOMIC_SEQ_CST);
}
static inline void bell_sleep(bell_t *b) {
    pthread_mutex_lock(&b->m);
    b->open = 0;
}
// Until count() is another than `seen`; who changes it rings after.
static inline void bell_await(bell_t *b, uint32_t (*count)(void), uint32_t seen) {
    while (count() == seen) {
        bell_say(b);
        if (count() == seen) bell_sleep(b);
    }
}
#endif
#endif
