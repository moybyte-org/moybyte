// moy_rg_save.c's console, for tests/test_retro_save.py: each cart verb is a
// function the test hands over, the run's players are the test's word, and
// the module's end (its atexit) runs when the test says.
#include <stddef.h>
#include <stdint.h>

#include <pthread.h>

#include "moybyte/cart.h"
#include "moybyte/os.h"
#include "moy_rg.h"

typedef struct {
    int32_t (*read)(const char *, int32_t, int32_t, void *, int32_t);
    int32_t (*write)(const char *, int32_t, const void *, int32_t);
    int32_t (*list)(const char *, int32_t, int32_t, char *, int32_t);
    int32_t (*cfg)(const char *, int32_t, char *, int32_t);
    void (*print)(const char *, int32_t);
    void (*fill)(void);
    void (*notify)(const char *, const char *);
    int32_t players;
} harness_t;

static harness_t g_h;
static void (*g_end)(void);

void harness_set(const harness_t *h) {
    g_h = *h;
}

int32_t moy_read(const char *name, int32_t n, int32_t offset, void *dst, int32_t len) {
    return g_h.read(name, n, offset, dst, len);
}

int32_t moy_write(const char *path, int32_t n, const void *data, int32_t len) {
    return g_h.write(path, n, data, len);
}

int32_t moy_list(const char *prefix, int32_t n, int32_t index, char *dst, int32_t len) {
    return g_h.list(prefix, n, index, dst, len);
}

int32_t moy_cfg(const char *key, int32_t n, char *dst, int32_t len) {
    return g_h.cfg(key, n, dst, len);
}

void moy_rect(int32_t x, int32_t y, int32_t w, int32_t h, int32_t c) {
    (void)x, (void)y, (void)w, (void)h, (void)c;
}

void moy_print(const char *s, int32_t len, int32_t x, int32_t y, int32_t c) {
    (void)x, (void)y, (void)c;
    g_h.print(s, len);
}

int32_t moy_notify(const char *summary, const char *body) {
    g_h.notify(summary, body);
    return 1;
}

int moy_rg_match(void) {
    return g_h.players > 1;
}

int harness_atexit(void (*fn)(void)) {
    g_end = fn;
    return 0;
}

void harness_end(void) {
    if (g_end != NULL) {
        g_end();
    }
}

#undef usleep
static volatile int g_stop;

int harness_usleep(useconds_t us) {
    if (g_stop == 1) {
        g_stop = 2;
        pthread_exit(NULL);
    }
    return usleep(us);
}

// The writer's thread ended, before what it reads goes.
void harness_stop(void) {
    g_stop = 1;
    while (g_stop != 2) {
        usleep(1000);
    }
}

int32_t harness_open(const char *rom, void *mem, uint32_t cap, void *tail, uint32_t tail_n) {
    moy_rg_save_t s = {mem, cap, tail, tail_n, tail_n > 0 ? g_h.fill : NULL};
    return moy_rg_save_open(rom, &s);
}
