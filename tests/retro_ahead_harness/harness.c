// The emulator's thread (experiments/retro_go/port/ahead.h) under a frontend
// that only counts: a frame takes FRAME_US, its picture is drawn by the
// thread itself or, as the Super Nintendo's is, by a drawer after it, and a
// console whose frame beside the update takes CONSOLE_US takes what is drawn
// and waits WAIT_US more for an update that brought nothing.
//
//     harness FRAME_US CONSOLE_US DRAWER UPDATES
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

enum { WAIT_US = 33000 };
int moy_rg_match(void) { return 0; }
static uint32_t g_asked, g_finished, g_newest;
static int g_frame_us, g_drawer;

static int may_ask(void) { return g_asked == __atomic_load_n(&g_newest, __ATOMIC_SEQ_CST); }
static void play(int shown);
#include "ahead.h"

static bell_t g_work, g_pic;
static uint32_t finished(void) { return __atomic_load_n(&g_finished, __ATOMIC_SEQ_CST); }

static void *drawer(void *arg) {
    for (;;) {
        while (finished() != __atomic_load_n(&g_asked, __ATOMIC_SEQ_CST)) {
            usleep((useconds_t)g_frame_us / 2);
            __atomic_store_n(&g_finished, g_finished + 1, __ATOMIC_SEQ_CST);
            bell_ring(&g_pic);
        }
        bell_say(&g_work);
        if (finished() == __atomic_load_n(&g_asked, __ATOMIC_SEQ_CST)) bell_sleep(&g_work);
    }
    return arg;
}

static void play(int shown) {
    usleep((useconds_t)g_frame_us);
    if (!shown) return;
    __atomic_store_n(&g_asked, g_asked + 1, __ATOMIC_SEQ_CST);
    if (g_drawer) {
        bell_ring(&g_work);
    } else {
        __atomic_store_n(&g_finished, g_asked, __ATOMIC_SEQ_CST);
        bell_ring(&g_pic);
    }
}

static double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec + (double)t.tv_nsec * 1e-9;
}

int main(int argc, char **argv) {
    if (argc != 5) return 2;
    g_frame_us = atoi(argv[1]);
    const int console = atoi(argv[2]), updates = atoi(argv[4]);
    g_drawer = atoi(argv[3]);
    bell_init(&g_work);
    bell_init(&g_pic);
    pthread_t t;
    if (g_drawer) pthread_create(&t, NULL, drawer, NULL);
    ahead_start();
    double last = now();
    int with = 0, n = 0, told = 0;
    for (int i = 0; i < updates; i++) {
        usleep((useconds_t)console);
        double at = now();
        n += ahead_run((float)(at - last), 60);
        last = at;
        const int coming = ahead_picture(g_newest);
        told += coming;
        if (coming) {
            while (finished() == g_newest) {
                bell_say(&g_pic);
                if (finished() == g_newest) bell_sleep(&g_pic);
            }
        }
        const uint32_t got = finished();
        if (got - g_newest > 1) return puts("a picture drawn was never taken"), 1;
        with += got != g_newest;
        if (got == g_newest) usleep(WAIT_US);
        __atomic_store_n(&g_newest, got, __ATOMIC_SEQ_CST);
    }
    ahead_settle();
    printf("%d %d %u %d %d\n", updates, n, (unsigned)ran(), told, with);
    return 0;
}
