// Frame Edge: a game whose second thread works in the words either side of
// the frame its first thread shows. The console's copy of a frame
// (native/moy_flush/moy_fold.c) reads the frame alone: a word the thread wrote
// is the word it reads back, whatever is copied beside it.
//
// It shows FRAMES frames that lie on whole cache lines, so no word of the
// thread's shares one with them, then FRAMES that begin SKEW bytes into a
// line, whose first line and last hold words of the thread's. The thread does
// the same in both: it writes every word and reads it back, at once and a
// round later. Nothing else writes them, and a frame's bytes are 0xC0 to 0xFF.
//
// pmem 0 is 1 when both halves are shown (2: no thread was to be had), 1 the
// frames shown, 2 and 3 the words that read back wrong in the first half and
// in the second, 4 the thread's rounds in thousands, 5 the wrong words that
// were pixels of the frame. Each of the first wrong ones is on stderr: its half, its frame, where it is (under 0 before the
// frame, else past its end), what was written, what was read and what a
// second read gave.
#include <stdint.h>

#include "moybyte/cart.h"

#define W 320
#define H 240
#define FRAMES 600
#define SKEW 20

#ifndef __wasm__
#include <pthread.h>
#include <stdio.h>
#include <unistd.h>

#define LINE 64
#define BEFORE (SKEW / 4)               // the words from the line's start to the frame
#define AFTER ((LINE - SKEW) / 4)       // and from its end to the line's
#define SAID 12

static uint8_t g_room[LINE + LINE + W * H + 2 * LINE];
static uint8_t *g_frame[2];
static int g_half, g_shown, g_told;     // the first thread's
static uint32_t g_ask, g_at;            // the half the thread is to work in, and is in
static uint32_t g_wrong[2], g_rounds;
static struct { int half, shown, at; uint32_t wrote, read, again; } g_said[SAID];
static uint32_t g_nsaid, g_pixels;

// A word of a frame's bytes: the thread writes none so high.
static int of_pixels(uint32_t word) {
    return (word & 0xC0C0C0C0u) == 0xC0C0C0C0u;
}

static void wrong(int half, int at, uint32_t wrote, uint32_t read, volatile uint32_t *p) {
    uint32_t n = g_nsaid;
    g_pixels += of_pixels(read);
    if (n < SAID / 2 || (n < SAID && of_pixels(read))) {
        g_said[n].half = half;
        g_said[n].shown = g_shown;
        g_said[n].at = at;
        g_said[n].wrote = wrote;
        g_said[n].read = read;
        g_said[n].again = *p;
        __atomic_store_n(&g_nsaid, n + 1, __ATOMIC_RELEASE);
    }
    g_wrong[half]++;
}

static void *worker(void *arg) {
    uint32_t held[BEFORE + AFTER] = {0}, v = 0;
    int now = -1;
    (void)arg;
    for (;;) {
        int half = (int)__atomic_load_n(&g_ask, __ATOMIC_ACQUIRE);
        volatile uint32_t *before = (volatile uint32_t *)(void *)g_frame[half] - BEFORE;
        volatile uint32_t *after = (volatile uint32_t *)(void *)(g_frame[half] + W * H);
        if (half != now) {
            for (int i = 0; i < BEFORE + AFTER; i++) {
                *(i < BEFORE ? before + i : after + i - BEFORE) = held[i] = 0;
            }
            now = half;
            __atomic_store_n(&g_at, (uint32_t)half, __ATOMIC_RELEASE);
        }
        for (int i = 0; i < BEFORE + AFTER; i++) {
            volatile uint32_t *p = i < BEFORE ? before + i : after + i - BEFORE;
            int at = (i - BEFORE) * 4;
            uint32_t got = *p;
            if (got != held[i]) {
                wrong(half, at, held[i], got, p);
            }
            held[i] = v = (v + 1) & 0x3FFFFFFFu;
            *p = v;
            got = *p;
            if (got != v) {
                wrong(half, at, v, got, p);
            }
        }
        g_rounds++;
    }
    return NULL;
}

static void begin(void) {
    uint8_t *line = (uint8_t *)(((uintptr_t)g_room + 2 * LINE - 1) & ~(uintptr_t)(LINE - 1));
    pthread_t t;
    g_frame[0] = line;
    g_frame[1] = line + SKEW;
    if (pthread_create(&t, NULL, worker, NULL) != 0) {
        moy_pmem(0, 2, 1);
        g_half = 2;
        return;
    }
    pthread_detach(t);
}

static void step(void) {
    for (; g_told < (int)__atomic_load_n(&g_nsaid, __ATOMIC_ACQUIRE); g_told++) {
        fprintf(stderr, "frame edge: half %d frame %d at %d: wrote %08x read %08x then %08x\n", g_said[g_told].half,
                g_said[g_told].shown, g_said[g_told].at, (unsigned)g_said[g_told].wrote,
                (unsigned)g_said[g_told].read, (unsigned)g_said[g_told].again);
    }
    if (g_half < 2 && g_shown == (g_half + 1) * FRAMES) {
        g_half++;
        if (g_half == 1) {              // the thread leaves the first half's words before the frame has them
            __atomic_store_n(&g_ask, 1, __ATOMIC_RELEASE);
            while (__atomic_load_n(&g_at, __ATOMIC_ACQUIRE) != 1) {
                usleep(100);
            }
        }
    }
    moy_pmem(1, g_shown, 1);
    moy_pmem(2, (int32_t)g_wrong[0], 1);
    moy_pmem(3, (int32_t)g_wrong[1], 1);
    moy_pmem(4, (int32_t)(g_rounds / 1000), 1);
    moy_pmem(5, (int32_t)g_pixels, 1);
    if (g_half == 2 && g_shown == 2 * FRAMES) {
        moy_pmem(0, 1, 1);
    }
}

static void show(void) {
    static uint8_t pal[256 * 3];
    if (g_half == 2) {
        moy_cls(g_wrong[0] + g_wrong[1] ? 8 : 11);
        return;
    }
    for (int i = 0; i < 256; i++) {
        pal[3 * i] = pal[3 * i + 1] = pal[3 * i + 2] = (uint8_t)(i << 2);
    }
    for (int i = 0; i < W * H; i++) {
        g_frame[g_half][i] = (uint8_t)(0xC0 | ((i + g_shown) & 0x3F));
    }
    moy_blit(g_frame[g_half], pal);
    g_shown++;
}
#else
static void begin(void) {
}
static void step(void) {
}
static void show(void) {
    moy_cls(1);
}
#endif

void init(void) {
    for (int i = 0; i < 6; i++) {       // the run before left its answer in the save
        moy_pmem(i, 0, 1);
    }
    begin();
}

void update(float dt) {
    (void)dt;
    step();
}

void draw(void) {
    show();
}
