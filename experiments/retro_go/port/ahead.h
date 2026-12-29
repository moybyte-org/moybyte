// SPDX-License-Identifier: GPL-2.0-or-later
//
// THE EMULATOR'S THREAD, for a frontend on a chip whose console and game
// together take more than a frame. An update says how many frames are due and
// goes on to show the newest picture; the thread runs them, so neither the
// console's frame nor its wait for the glass stops a game. A frame has a
// picture once the console has the last one, however soon that is. The drawing
// and the show of one take the other core and the memory from both, and a
// game's speed and sound come first: every third at the most while the thread
// is late, which is to owe a frame of an update before the last (one brings as
// many as the console's own frame took, so how many are owed says nothing).
//
// An update may wait for the picture being made (ahead_picture): one that shows
// nothing holds the console for the whole of its wait for a game, and the
// picture that was ready a moment later is a console's frame late.
//
// A match's update waits for its frames: each is of that tick's buttons.
//
// With no frame due the thread may do other work of the module's a piece at a
// time (AHEAD_IDLE, what does one and says whether there was any).
//
// The file that takes it has, before it: play(shown), which runs a frame, its
// sound and its save, and may_ask(), whether the console has every picture asked
// for. So two places do: the console is done with the last one's before the
// update that takes the next.
#ifndef MOY_AHEAD_H
#define MOY_AHEAD_H
#include <pthread.h>
#include <unistd.h>
#include <stdlib.h>

#include "bell.h"
#include "cores.h"
#include "moy_wait.h"

enum { AHEAD_LATE = 3, AHEAD_LEAD = 1, AHEAD_OWED = 6 };
static uint32_t g_due, g_ran;           // the update's count, and the thread's
static uint32_t g_before;               // the update's as it was before the last
static bell_t g_go, g_done, g_begun;
static uint32_t g_pics_begun;           // the thread's: the pictures it is to draw
static int g_ahead;                     // the thread runs
static int g_over;                      // the frames end: the console's did, where they are the thread's; 2, the
                                        // emulator's thread has

static uint32_t ran(void) { return __atomic_load_n(&g_ran, __ATOMIC_SEQ_CST); }

static void ahead_frames(void) {
    for (;;) {
        while (__atomic_load_n(&g_due, __ATOMIC_SEQ_CST) != g_ran && !__atomic_load_n(&g_over, __ATOMIC_SEQ_CST)) {
            static uint32_t since;
            const int late = (int32_t)(__atomic_load_n(&g_before, __ATOMIC_SEQ_CST) - g_ran) > 0;
            const int shown = ++since >= (late ? AHEAD_LATE : 1) && may_ask();
            if (shown) {
                since = 0;
                __atomic_store_n(&g_pics_begun, g_pics_begun + 1, __ATOMIC_SEQ_CST);
                bell_ring(&g_begun);
            }
            play(shown);
            __atomic_store_n(&g_ran, g_ran + 1, __ATOMIC_SEQ_CST);
        }
        bell_ring(&g_done);
        bell_ring(&g_begun);
        if (__atomic_load_n(&g_over, __ATOMIC_SEQ_CST)) return;
#ifdef AHEAD_IDLE
        while (__atomic_load_n(&g_due, __ATOMIC_SEQ_CST) == g_ran && !__atomic_load_n(&g_over, __ATOMIC_SEQ_CST) &&
               AHEAD_IDLE()) {
        }
#endif
        bell_say(&g_go);
        if (__atomic_load_n(&g_due, __ATOMIC_SEQ_CST) == g_ran && !__atomic_load_n(&g_over, __ATOMIC_SEQ_CST)) {
            bell_sleep(&g_go);
        }
    }
}

static void *ahead_thread(void *arg) {
    (void)arg;
    cores_take();
    ahead_frames();
    __atomic_store_n(&g_over, 2, __ATOMIC_SEQ_CST);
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
    bell_init(&g_begun);
    if (pthread_create(&t, NULL, ahead_thread, NULL) != 0) return;
    pthread_detach(t);
    cores_hold();
    g_ahead = 1;
    atexit(ahead_settle);
}

// The other way round, from init(), where a chip gives a game's first thread a
// core before its others (a P4): the console's frames, which are update() and
// draw(), are the thread's, and the emulator runs here until they end. With no
// thread to be had, as without it.
#ifdef AHEAD_HERE
void moy_cart_frames_(void);            // sdk/src/moycart.c

static void *ahead_console(void *arg) {
    (void)arg;
    moy_cart_frames_();
    __atomic_store_n(&g_over, 1, __ATOMIC_SEQ_CST);
    bell_ring(&g_go);
    return NULL;
}

static void ahead_here(void) {
    pthread_t t;
    bell_init(&g_go);
    bell_init(&g_done);
    bell_init(&g_begun);
    g_ahead = 1;
    if (pthread_create(&t, NULL, ahead_console, NULL) != 0) {
        g_ahead = 0;
        return;
    }
    ahead_frames();
    pthread_join(t, NULL);
}
#endif

// The frames `dt` is worth: no more are owed than AHEAD_OWED, and a console
// too slow for that plays slower. That is two of the console's own frames at
// their longest, so one long one is caught up and not lost. Updates come at
// the glass's pace, not the game's, so the thread is a frame ahead of them and
// has one to run while the next update is late.
static int ahead_due(float dt, int rate) {
    static float owed = AHEAD_LEAD;
    owed += dt * (float)rate;
    int n = (int)owed, room = AHEAD_OWED - (int)(g_due - ran());
    owed -= (float)n;
    return n < room ? n : room > 0 ? room : 0;
}

static int ahead_drawing(uint32_t taken) {
    return __atomic_load_n(&g_pics_begun, __ATOMIC_SEQ_CST) != taken;
}

// Whether the picture after the `taken` the console had is being made, for the
// update to wait for: it sleeps until the thread begins one or has run what it
// was asked for, but while the thread is late asks only for one begun. None in
// a match.
static int ahead_picture(uint32_t taken) {
    while (!moy_rg_match() && !ahead_drawing(taken)) {
        if (ran() == g_due || (int32_t)(g_before - ran()) > 0) return ahead_drawing(taken);
        bell_say(&g_begun);
        if (!ahead_drawing(taken) && ran() != g_due) bell_sleep(&g_begun);
    }
    return !moy_rg_match();
}

// An update's part: how many frames it asked for.
static int ahead_run(float dt, int rate) {
    const int match = moy_rg_match(), n = match ? moy_rg_frames(dt, rate) : ahead_due(dt, rate);
    __atomic_store_n(&g_before, g_due, __ATOMIC_SEQ_CST);
    __atomic_store_n(&g_due, g_due + (uint32_t)n, __ATOMIC_SEQ_CST);
    bell_ring(&g_go);
    if (match) ahead_settle();
    return n;
}

// The same, and back with the picture being made: await(taken) sleeps until
// there is another than `taken`, the last the console had.
static int ahead_update(float dt, int rate, uint32_t taken, void (*await)(uint32_t)) {
    const int n = ahead_run(dt, rate);
    if (ahead_picture(taken)) await(taken);
    return n;
}
#endif
