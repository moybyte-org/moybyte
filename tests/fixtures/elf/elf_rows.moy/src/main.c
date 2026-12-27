// rows: moy_rows_convert against the same pictures made in C: every colour,
// the widths and places a PlayStation's pictures have, each twice (a P4's chip
// makes its lists, then keeps them), what a chip does not take (an odd width,
// more rows, a place inside a line), what is refused, and how long each way
// takes (the row, by hand).
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "moybyte/os.h"

#define PITCH 1056                      // halfwords
#define ROWS 512
#define N (PITCH * ROWS)
#define MOST (640 * 300)

static uint16_t *lined(size_t halves) {
    uint8_t *p = calloc(halves * 2 + 128, 1);
    return p == NULL ? NULL : (uint16_t *)(((uintptr_t)p + 127u) & ~(uintptr_t)127u);
}

static unsigned now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (unsigned)(t.tv_sec * 1000000 + t.tv_nsec / 1000);
}

static void by_hand(uint16_t *d, const uint16_t *src, int pitch, int w, int h) {
    for (int y = 0; y < h; y++, src += pitch) {
        for (int x = 0; x < w; x++) {
            uint16_t c = src[x];
            *d++ = (uint16_t)((c & 31u) << 11 | (c & 0x3e0u) << 1 | (c >> 10 & 31u));
        }
    }
}

int main(void) {
    static const struct { int at, pitch, w, h, to; } SHAPE[] = {
        {0, PITCH, 320, 240}, {PITCH * 240 + 1, PITCH, 512, 240}, {PITCH * 8 + 6, 2 * PITCH, 640, 240},
        {3, PITCH, 368, 256}, {PITCH * 511, PITCH, 1024, 1}, {17, PITCH, 2, 7}, {PITCH * 256, PITCH, 256, 224},
        {5, PITCH, 319, 240}, {0, PITCH, 320, 300}, {0, PITCH, 320, 240, 3},
    };
    uint16_t *src = lined(N), *got = lined(MOST), *want = lined(MOST);
    if (src == NULL || got == NULL || want == NULL) {
        puts("rows no memory");
        return 1;
    }
    for (unsigned i = 0; i < N; i++) {
        src[i] = (uint16_t)(i < 65536 ? i : i * 2654435761u >> 13);
    }
    int bad = 0;
    for (int turn = 0; turn < 2; turn++) {
        for (unsigned i = 0; i < sizeof SHAPE / sizeof SHAPE[0]; i++) {
            int w = SHAPE[i].w, h = SHAPE[i].h, pitch = SHAPE[i].pitch;
            const uint16_t *from = src + SHAPE[i].at;
            uint16_t *to = got + SHAPE[i].to;
            size_t bytes = (size_t)(w * h) * 2, room = (bytes + 127u) & ~(size_t)127u;
            for (int k = 0; k < h; k++) {       // what the CPU has only just drawn is what is read
                src[SHAPE[i].at + k * pitch + (k + turn) % w] ^= 0x7fffu;
            }
            memset(got, 0xa5, MOST * 2);        // and what it had there is written over
            unsigned a = now();
            by_hand(want, from, pitch, w, h);
            unsigned b = now();
            int r = moy_rows_convert(MOY_ROWS_555_565, to, room, from, (size_t)((h - 1) * pitch + w) * 2, pitch * 2, w);
            unsigned c = now();
            int same = r == h && memcmp(to, want, bytes) == 0;
            for (size_t k = room / 2 + (size_t)SHAPE[i].to; same && k < MOST; k++) {
                same = got[k] == 0xa5a5u;
            }
            bad += !same;
            printf("rows %dx%d %s %d %u %u us\n", w, h, same ? "same" : "OTHER", r, c - b, b - a);
        }
    }
    const size_t all = 320 * 240 * 2, n = (239 * PITCH + 320) * 2;
#define REFUSED(how, dst, room, from, n, pitch, w) \
    bad += !(moy_rows_convert(how, dst, room, from, n, pitch, w) == -1 && errno == EINVAL)
    REFUSED(1, got, all, src, n, PITCH * 2, 320);
    REFUSED(MOY_ROWS_555_565, (uint8_t *)got + 1, all, src, n, PITCH * 2, 320);
    REFUSED(MOY_ROWS_555_565, got, all - 128, src, n, PITCH * 2, 320);
    REFUSED(MOY_ROWS_555_565, got, all, src, 638, PITCH * 2, 320);
    REFUSED(MOY_ROWS_555_565, got, all, src, n, 638, 320);
    REFUSED(MOY_ROWS_555_565, got, all, src, n, -PITCH * 2, 320);
    REFUSED(MOY_ROWS_555_565, got, all, src, n, PITCH * 2, 0);
    REFUSED(MOY_ROWS_555_565, src + 64, all, src, n, PITCH * 2, 320);
    printf("rows %s\n", bad ? "WRONG" : "right");
    return bad != 0;
}
