// SPDX-License-Identifier: GPL-2.0-or-later
//
// THE TWO CORES of an S3. The cart's first thread is core 0's; its others have
// no core (native/moy_elf/README.md), but ESP-IDF pins a task to the core it
// first uses the FPU or the vector unit on, for good. An emulator's thread
// that computes in float for the first time on core 0 shares that core with
// the pictures' drawing for the whole run, and core 1 idles. So the thread
// waits to run on core 1 and uses its FPU there (cores_take), while the first
// thread keeps core 0 busy (cores_hold), or CORES_US is over and it stays
// where it is.
#ifndef MOY_CORES_H
#define MOY_CORES_H
#ifdef __XTENSA__
#include <stdint.h>
#include <time.h>

#define CORES_US 200000
static volatile int g_cores_taken;

static int64_t cores_now(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000000 + ts.tv_nsec / 1000;
}

// Read again at each look: the thread moves under it.
static int cores_on_1(void) {
    unsigned id;
    __asm__ volatile("rsr.prid %0" : "=r"(id));
    return (id >> 13) & 1;
}

static void cores_take(void) {
    int64_t end = cores_now() + CORES_US;
    while (!cores_on_1() && cores_now() < end) {
    }
    volatile float f = 1.0f;            // the FPU's first use: this core from here
    f = f + f;
    g_cores_taken = 1;
}

// The thread that draws, before a line: core 0 is its own from the first one
// it draws there, for beside the emulator it would take that one's time.
static void cores_stay(void) {
    static int on_0;
    if (!on_0 && !cores_on_1()) {
        volatile float f = 1.0f;
        f = f + f;
        on_0 = 1;
    }
}

static void cores_hold(void) {
    int64_t end = cores_now() + CORES_US;
    while (!g_cores_taken && cores_now() < end) {
    }
}
#else
static void cores_take(void) {
}

static void cores_hold(void) {
}

static void cores_stay(void) {
}
#endif
#endif
