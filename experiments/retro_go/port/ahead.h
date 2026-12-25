// SPDX-License-Identifier: GPL-2.0-or-later
//
// THE EMULATOR'S THREAD, for a frontend on a chip whose console and game
// together take more than a frame. An update says how many frames are due and
// goes on to show the newest picture; the thread runs them, so neither the
// console's frame nor its wait for the glass stops a game. Every second frame
// has a picture: the drawing and the show of one take the other core and the
// memory from both, and a game's speed and sound come first. So a frame that
// is late has none either, up to every fourth.
//
// A match's update waits for its frames: each is of that tick's buttons.
//
// The file that takes it has, before it: play(shown), which runs a frame, its
// sound and its save, and may_ask(), whether there is a place for a picture.
#ifndef MOY_AHEAD_H
#define MOY_AHEAD_H
#include <pthread.h>
#include <stdlib.h>

#include "bell.h"
#include "moy_wait.h"

enum { AHEAD_EVERY = 2, AHEAD_LATE = 4, AHEAD_LEAD = 1 };
static uint32_t g_due, g_ran;           // the update's count, and the thread's
static bell_t g_go, g_done;
static int g_ahead;                     // the thread runs

static uint32_t ran(void) { return __atomic_load_n(&g_ran, __ATOMIC_SEQ_CST); }

static void *ahead_thread(void *arg) {
    (void)arg;
    for (;;) {
        while (__atomic_load_n(&g_due, __ATOMIC_SEQ_CST) != g_ran) {
            static uint32_t since;
            const int late = __atomic_load_n(&g_due, __ATOMIC_SEQ_CST) - g_ran > 1 + AHEAD_LEAD;
            const int shown = ++since >= (late ? AHEAD_LATE : AHEAD_EVERY) && may_ask();
            if (shown) since = 0;
            play(shown);
            __atomic_store_n(&g_ran, g_ran + 1, __ATOMIC_SEQ_CST);
        }
        bell_ring(&g_done);
        bell_say(&g_go);
        if (__atomic_load_n(&g_due, __ATOMIC_SEQ_CST) == g_ran) bell_sleep(&g_go);
    }
    return NULL;
}

// Also as the module ends, before its save is looked at a last time.
static void ahead_settle(void) {
    while (ran() != g_due) {
        bell_say(&g_done);
        if (ran() != g_due) bell_sleep(&g_done);
    }
}

static void ahead_start(void) {
    pthread_t t;
    bell_init(&g_go);
    bell_init(&g_done);
    if (pthread_create(&t, NULL, ahead_thread, NULL) != 0) return;
    pthread_detach(t);
    g_ahead = 1;
    atexit(ahead_settle);
}

// The frames `dt` is worth: no more are owed than MOY_RG_BATCH, and a console
// too slow for that plays slower. Updates come at the glass's pace, not the
// game's, so the thread is a frame ahead of them and has one to run while the
// next update is late.
static int ahead_due(float dt, int rate) {
    static float owed = AHEAD_LEAD;
    owed += dt * (float)rate;
    int n = (int)owed, room = MOY_RG_BATCH - (int)(g_due - ran());
    owed -= (float)n;
    return n < room ? n : room > 0 ? room : 0;
}

// An update's part: how many frames it asked for.
static int ahead_run(float dt, int rate) {
    const int match = moy_rg_match(), n = match ? moy_rg_frames(dt, rate) : ahead_due(dt, rate);
    __atomic_store_n(&g_due, g_due + (uint32_t)n, __ATOMIC_SEQ_CST);
    bell_ring(&g_go);
    if (match) ahead_settle();
    return n;
}
#endif
