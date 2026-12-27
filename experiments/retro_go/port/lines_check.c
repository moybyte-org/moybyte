// check_lines.py's program: the GBA module's frontend (gba.c) and its core
// over stand-ins for the cart's verbs, with no console. It runs UPDATES
// updates of one frame each and prints a hash of every picture and of the
// sound.
//
//     lines_check ROM UPDATES [FROM-TO:BUTTON ...]
//
// LINES_INLINE=1 refuses the frontend its thread, so the emulator draws each
// line in place, the core's own way. LINES_LAG=N holds every draw of the
// thread up by 0 to N microseconds, so it trails the emulator as a busy core
// makes it. LINES_WIDE=1 hashes a picture as the canvas has it, 320x240, which
// a build with GBA_AHEAD makes itself.
#include <errno.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "moybyte/cart.h"
#include "video_line.h"

#define FNV 1469598103934665603ull
#define FNV_PRIME 1099511628211ull

static const char *g_rom;
static int g_update;
static struct {
    int from, to, btn;
} g_press[64];
static int g_presses;
static uint64_t g_sound = FNV;
static const uint16_t *g_picture;
static pthread_t g_emulator;
static unsigned g_lag, g_seed = 12345;

void moy_cls(int32_t c) {
    (void)c;
}

void moy_print(const char *s, int32_t len, int32_t x, int32_t y, int32_t c) {
    (void)x, (void)y, (void)c;
    fprintf(stderr, "%.*s\n", (int)len, s);
}

int32_t moy_btn(int32_t b, int32_t player) {
    (void)player;
    for (int i = 0; i < g_presses; i++) {
        if (g_press[i].btn == b && g_update >= g_press[i].from && g_update < g_press[i].to) {
            return 1;
        }
    }
    return 0;
}

int32_t moy_cart_players(void) {
    return 2;                           // a match's run, which keeps no save (check_none.c)
}

static const uint16_t *g_wide;
void moy_blit565(const uint16_t *frame) {
    g_wide = frame;
}

void moy_cart_blit_hold(int on) {
    (void)on;
}

// 240x160 by nearest in the canvas's width, black above it and below.
static const uint16_t *widened(const uint16_t *from) {
    static uint16_t to[320 * 240];
    for (int y = 0; y < 213; y++) {
        for (int x = 0; x < 320; x++) {
            to[(13 + y) * 320 + x] = from[y * 160 / 213 * 240 + x * 3 / 4];
        }
    }
    return to;
}

int32_t moy_read(const char *name, int32_t name_len, int32_t offset, void *dst, int32_t n) {
    (void)name, (void)name_len;
    FILE *f = fopen(g_rom, "rb");
    if (f == NULL) {
        return -1;
    }
    fseek(f, 0, SEEK_END);
    int32_t got = (int32_t)ftell(f);
    if (dst != NULL) {
        fseek(f, offset, SEEK_SET);
        got = (int32_t)fread(dst, 1, (size_t)n, f);
    }
    fclose(f);
    return got;
}

int32_t moy_snd(const int16_t *pcm, int32_t n) {
    for (int32_t i = 0; i < n; i++) {
        g_sound = (g_sound ^ (uint16_t)pcm[i]) * FNV_PRIME;
    }
    return n;
}

// The opened file's name: the ROM's path, which the core then opens.
int32_t moy_list(const char *prefix, int32_t prefix_len, int32_t index, char *dst, int32_t n) {
    (void)prefix, (void)prefix_len, (void)index;
    int32_t len = (int32_t)strlen(g_rom);
    if (len > n) {
        return 0;
    }
    memcpy(dst, g_rom, (size_t)len);
    return len;
}

int moy_cart_blit565_sized(const uint16_t *frame, int w, int h, int x, int y, int rw, int rh) {
    (void)w, (void)h, (void)x, (void)y, (void)rw, (void)rh;
    g_picture = frame;
    return 1;
}

int __real_pthread_create(pthread_t *t, const pthread_attr_t *a, void *(*f)(void *), void *arg);
int __wrap_pthread_create(pthread_t *t, const pthread_attr_t *a, void *(*f)(void *), void *arg) {
    return getenv("LINES_INLINE") != NULL ? EAGAIN : __real_pthread_create(t, a, f, arg);
}

void __real_video_line_draw(const video_line *line);
void __wrap_video_line_draw(const video_line *line) {
    if (g_lag != 0 && !pthread_equal(pthread_self(), g_emulator)) {
        g_seed = g_seed * 1103515245u + 12345u;
        usleep((g_seed >> 8) % g_lag);
    }
    __real_video_line_draw(line);
}

__attribute__((weak)) void jit_opened(void);     // check_jit.py's

int main(int argc, char **argv) {
    static const char *const NAMES[] = {"left", "right", "up",     "down",  "a", "b", "run",
                                        "x",    "y",     "l",      "r",     "select", "start"};
    if (argc < 3) {
        return 2;
    }
    g_rom = argv[1];
    int updates = atoi(argv[2]);
    for (int i = 3; i < argc && g_presses < 64; i++) {
        int from, to;
        char name[16];
        if (sscanf(argv[i], "%d-%d:%15s", &from, &to, name) != 3) {
            return 2;
        }
        for (int b = 0; b < 13; b++) {
            if (strcmp(name, NAMES[b]) == 0) {
                g_press[g_presses].from = from;
                g_press[g_presses].to = to;
                g_press[g_presses++].btn = b;
            }
        }
    }
    g_lag = getenv("LINES_LAG") != NULL ? (unsigned)atoi(getenv("LINES_LAG")) : 0;
    int frames = getenv("LINES_FRAMES") != NULL ? atoi(getenv("LINES_FRAMES")) : 1;
    g_emulator = pthread_self();
    init();
    if (jit_opened != NULL) {
        jit_opened();
    }
    for (g_update = 0; g_update < updates; g_update++) {
        g_picture = g_wide = NULL;
        update((float)frames * 1.001f / 60.0f);
        draw();
        int dots = 240 * 160;
        if (g_wide != NULL || (g_picture != NULL && getenv("LINES_WIDE") != NULL)) {
            g_picture = g_wide != NULL ? g_wide : widened(g_picture);
            dots = 320 * 240;
        }
        if (g_picture != NULL) {
            uint64_t hash = FNV;
            for (int i = 0; i < dots; i++) {
                hash = (hash ^ g_picture[i]) * FNV_PRIME;
            }
            printf("%d %016llx\n", g_update, (unsigned long long)hash);
        }
    }
    printf("sound %016llx\n", (unsigned long long)g_sound);
    return 0;
}
