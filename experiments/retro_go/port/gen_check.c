// check_gen.py's program: the Mega Drive module's frontend (gen.c) and its
// core over stand-ins for the cart's verbs, with no console. It runs UPDATES
// updates and prints after each a hash of the machine (the two CPUs' memory,
// the video memory, the palette and the scroll memory), one of the picture
// shown and what the FM chip would answer a game, and at the end one of all
// the sound.
//
//     gen_check ROM UPDATES [FROM-TO:BUTTON ...]
//
// GEN_FRAMES=N makes an update N frames long, which draws one frame in N.
// GEN_LAG=N holds the second thread's work up by 0 to N microseconds a piece,
// so it trails the emulator as a busy core makes it.
// GEN_MATCH=1 has the update run its frames itself, as in a match; without
// it the emulator's thread runs them while the last picture is shown, which
// must stand meanwhile.
// GEN_QUIET=1 prints none of them, GEN_RAM=N the first N words of the 68000's
// RAM at the end, and GEN_PPM=FILE writes the last picture.
#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

// The frontend's memory with 64 KB of a mark past its end, which a read past
// the cartridge's end would find.
static void *marked(size_t n, size_t size) {
    uint8_t *p = malloc(n * size + 65536);
    memset(p, 0, n * size);
    memset(p + n * size, 0xA5, 65536);
    return p;
}
#define calloc marked
#include "gen.c"

#define FNV 1469598103934665603ull
#define FNV_PRIME 1099511628211ull

static const char *g_file;
static int g_update;
static struct {
    int from, to, btn;
} g_press[64];
static int g_presses;
static uint64_t g_sound = FNV;
static unsigned g_samples;
static const uint16_t *g_picture;
static int g_picture_w, g_picture_h;

void moy_cls(int32_t c) {
    (void)c;
}

void moy_print(const char *s, int32_t len, int32_t x, int32_t y, int32_t c) {
    (void)x, (void)y, (void)c;
    fprintf(stderr, "%.*s\n", (int)len, s);
}

int32_t moy_btn(int32_t b, int32_t player) {
    for (int i = 0; player == 0 && i < g_presses; i++) {
        if (g_press[i].btn == b && g_update >= g_press[i].from && g_update < g_press[i].to) {
            return 1;
        }
    }
    return 0;
}

int32_t moy_cart_players(void) {
    return 2;                           // a match's update, which never waits for a frame's time
}

int32_t moy_pmem(int32_t cell, int32_t value, int32_t set) {
    (void)cell, (void)value, (void)set;
    return 0;
}

int moy_lobby(void) {
    return 0;
}

void moy_blit565(const uint16_t *frame) {
    (void)frame;
}

int32_t moy_read(const char *name, int32_t name_len, int32_t offset, void *dst, int32_t n) {
    (void)name, (void)name_len;
    FILE *f = fopen(g_file, "rb");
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

int32_t moy_list(const char *prefix, int32_t prefix_len, int32_t index, char *dst, int32_t n) {
    (void)prefix, (void)prefix_len, (void)index, (void)dst, (void)n;
    return 0;
}

int32_t moy_snd(const int16_t *pcm, int32_t n) {
    g_samples += (unsigned)n;
    for (int32_t i = 0; i < n; i++) {
        g_sound = (g_sound ^ (uint16_t)pcm[i]) * FNV_PRIME;
    }
    return n;
}

int moy_cart_blit565_sized(const uint16_t *frame, int w, int h, int x, int y, int rw, int rh) {
    (void)x, (void)y, (void)rw, (void)rh;
    g_picture = frame;
    g_picture_w = w;
    g_picture_h = h;
    return 1;
}

static uint64_t hash(uint64_t h, const void *data, size_t n) {
    const uint8_t *p = data;
    for (size_t i = 0; i < n; i++) {
        h = (h ^ p[i]) * FNV_PRIME;
    }
    return h;
}

// The two things the second thread does (gen_beside.c), held up there.
static pthread_t g_emulator;
static unsigned g_lag;

static void lag(void) {
    static _Thread_local unsigned seed = 12345;
    if (g_lag != 0 && !pthread_equal(pthread_self(), g_emulator)) {
        seed = seed * 1103515245u + 12345u;
        usleep((seed >> 8) % g_lag);
    }
}

// What the lines drawn the fast way had in them, and how many the core drew,
// so a cartridge that stopped asking for a thing is seen (check_gen.py).
static struct {
    unsigned lines, shaded, windowed, columns, scrolled, interlaced, narrow, pixels, masked, core;
} g_had;

static void had(const VDP *vdp, const gen_line_t *line) {
    const VDP_State *r = (const VDP_State *)(const void *)line->head.regs;
    const VDP_SpriteRowCacheRow *row = &vdp->state.sprite_row_cache.rows[line->y];
    unsigned table = r->sprite_table_address & (~0x1FFu << r->h40_enabled), wide = 0, hides = 0;
    for (unsigned i = 0; i < row->total; i++) {
        const uint8_t *x = &vdp->state.vram[(table + row->sprites[i].table_index * 8u + 6u) & 0xFFFFu];
        wide += row->sprites[i].width * 8u;
        hides += i > 0 && ((x[0] & 1u) << 8 | x[1]) == 0;
    }
    g_had.lines++;
    g_had.shaded += r->shadow_highlight_enabled;
    g_had.windowed += r->window.horizontal_boundary != 0 || r->window.aligned_right;
    g_had.columns += r->vscroll_mode == VDP_VSCROLL_MODE_2CELL;
    g_had.scrolled += r->hscroll_mask == 0xFF;
    g_had.interlaced += r->double_resolution_enabled;
    g_had.narrow += !r->h40_enabled;
    g_had.pixels += wide > VDP_GetScreenWidthInPixels(r);
    g_had.masked += hides != 0;
}

void __real_gen_line_draw(VDP *vdp, const gen_line_t *line);
void __wrap_gen_line_draw(VDP *vdp, const gen_line_t *line) {
    lag();
    had(vdp, line);
    __real_gen_line_draw(vdp, line);
}

int __real_gen_line_can(const VDP *vdp);
int __wrap_gen_line_can(const VDP *vdp) {
    int can = __real_gen_line_can(vdp);
    g_had.core += !can;
    return can;
}

void __real_gen_fm_made(const cc_s16l *samples, uint32_t n);
void __wrap_gen_fm_made(const cc_s16l *samples, uint32_t n) {
    lag();
    __real_gen_fm_made(samples, n);
}

static uint64_t picture(void) {
    return g_picture == NULL ? 0 : hash(FNV, g_picture, (size_t)g_picture_w * (size_t)g_picture_h * 2);
}

int main(int argc, char **argv) {
    static const char *const NAMES[] = {"left", "right", "up",     "down",  "a", "b", "run",
                                        "x",    "y",     "l",      "r",     "select", "start"};
    if (argc < 3) {
        return 2;
    }
    g_file = argv[1];
    int updates = atoi(argv[2]);
    int quiet = getenv("GEN_QUIET") != NULL;
    float dt = (float)(getenv("GEN_FRAMES") != NULL ? atoi(getenv("GEN_FRAMES")) : 1) * 1.001f / 60.0f;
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
    g_lag = getenv("GEN_LAG") != NULL ? (unsigned)atoi(getenv("GEN_LAG")) : 0;
    g_emulator = pthread_self();
    init();
    if (g_ready && getenv("GEN_MATCH") == NULL) {
        ahead_start();
    }
    uint64_t shown = 0;
    for (g_update = 0; g_ready && g_update < updates; g_update++) {
        g_picture = NULL;
        update(dt);
        draw();
        if (g_ahead) {
            uint64_t before = picture();
            batch_take();
            if (before != shown || picture() != shown) {
                fprintf(stderr, "update %d: the picture shown moved under the console\n", g_update);
                return 3;
            }
            g_picture = NULL;
            draw();
            shown = picture();
        }
        if (!quiet) {
            uint64_t m = hash(FNV, g_emu->state.m68k.ram, sizeof g_emu->state.m68k.ram);
            m = hash(m, g_emu->state.z80.ram, sizeof g_emu->state.z80.ram);
            m = hash(m, g_emu->vdp.state.vram, sizeof g_emu->vdp.state.vram);
            m = hash(m, g_emu->vdp.state.cram, sizeof g_emu->vdp.state.cram);
            m = hash(m, g_emu->vdp.state.vsram, sizeof g_emu->vdp.state.vsram);
            printf("%d %016llx %016llx %02x\n", g_update, (unsigned long long)m,
                   (unsigned long long)picture(), (unsigned)g_emu->fm.state.status);
        }
    }
#ifndef GEN_PLAIN_FM
    gen_fm_flush(1);
#endif
    sound_out();
    fprintf(stderr, "had lines %u shaded %u windowed %u columns %u scrolled %u interlaced %u narrow %u "
            "pixels %u masked %u core %u\n", g_had.lines, g_had.shaded, g_had.windowed, g_had.columns,
            g_had.scrolled, g_had.interlaced, g_had.narrow, g_had.pixels, g_had.masked, g_had.core);
    printf("sound %u %016llx\n", g_samples, (unsigned long long)g_sound);
    for (int i = 0; g_ready && getenv("GEN_RAM") != NULL && i < atoi(getenv("GEN_RAM")); i++) {
        printf("ram %d %04x\n", i, (unsigned)g_emu->state.m68k.ram[i]);
    }
    const char *ppm = getenv("GEN_PPM");
    if (ppm != NULL && g_picture != NULL) {
        FILE *f = fopen(ppm, "wb");
        fprintf(f, "P6 %d %d 255\n", g_picture_w, g_picture_h);
        for (int i = 0; i < g_picture_w * g_picture_h; i++) {
            unsigned c = g_picture[i];
            fputc((int)(c >> 11 << 3), f), fputc((int)(c >> 5 & 63) << 2, f), fputc((int)(c & 31) << 3, f);
        }
        fclose(f);
    }
    return g_ready ? 0 : 1;
}
