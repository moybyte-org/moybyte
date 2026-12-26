// Lane Core: where a game's lane is when it first computes in float
// (native/moy_elf/moy_umode.h, THE LANE THAT COMPUTES). Two lanes with no
// float in them keep both cores busy, one of them made anew each round; an
// update then lets the new one compute, on whichever core it runs at that
// moment, and holds it HOLD updates for the test to read its core
// (moy_elf.info). The game's first thread has just taken core 0 from one of
// the two, so about every other round it is the one that is to compute.
// pmem 0 is how many rounds are done, -1 when no lane was to be had.
#include <stdint.h>

#include "moybyte/cart.h"

#define ROUNDS 16
#define HOLD 24

#if !defined(__wasm__)
#include <pthread.h>
#include <time.h>

static volatile int g_go;               // the round whose lane may compute
static volatile int g_off;              // the round whose lane is to end
static volatile int g_over;
static volatile float g_sum;

static void *spinner(void *arg) {
    while (!g_over) {
    }
    return arg;
}

static void *lane(void *arg) {
    int round = (int)(uintptr_t)arg;
    while (g_go < round) {
    }
    g_sum = g_sum + 0.5f;
    while (g_off < round) {
        struct timespec rest = {0, 5000000};
        nanosleep(&rest, NULL);
    }
    return NULL;
}

static int g_round, g_at;
static pthread_t g_lane;

static void lane_make(void) {
    g_round++;
    g_at = 0;
    if (pthread_create(&g_lane, NULL, lane, (void *)(uintptr_t)g_round) != 0) {
        moy_pmem(0, -1, 1);
        g_round = ROUNDS + 1;
    }
}

static void step(void) {
    static pthread_t spin;
    if (g_round > ROUNDS) {
        return;
    }
    if (g_round == 0) {
        if (pthread_create(&spin, NULL, spinner, NULL) == 0) {
            lane_make();
        }
        return;
    }
    g_at++;
    if (g_at == HOLD / 2 + g_round % 5) {       // not always at the same tick of a frame
        g_go = g_round;
    } else if (g_at == HOLD * 2) {
        g_off = g_round;
        pthread_join(g_lane, NULL);
        moy_pmem(0, g_round, 1);
        if (g_round == ROUNDS) {
            g_over = 1;
            g_round++;
        } else {
            lane_make();
        }
    }
}
#else
static void step(void) {
}
#endif

void init(void) {
    moy_pmem(0, 0, 1);
}

void update(float dt) {
    (void)dt;
    step();
}

void draw(void) {
    moy_cls(3);
}
