// check_gen.py's program: the Mega Drive module's frontend (gen.c) and its
// core over stand-ins for the cart's verbs, with no console. It runs UPDATES
// updates and prints after each a hash of the machine (the two CPUs' memory,
// the video memory, the palette and the sprites' registers), one of the
// picture shown and one of the sound so far.
//
//     gen_check ROM UPDATES [FROM-TO:BUTTON ...]
//
// GEN_FRAMES=N makes an update N frames long, which draws one frame in N.
// GEN_QUIET=1 prints none of them, GEN_RAM=N the first N words of the 68000's
// RAM at the end, and GEN_PPM=FILE writes the last picture.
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
    init();
    for (g_update = 0; g_ready && g_update < updates; g_update++) {
        g_picture = NULL;
        update(dt);
        draw();
        if (!quiet) {
            uint64_t m = hash(FNV, g_emu->state.m68k.ram, sizeof g_emu->state.m68k.ram);
            m = hash(m, g_emu->state.z80.ram, sizeof g_emu->state.z80.ram);
            m = hash(m, g_emu->vdp.state.vram, sizeof g_emu->vdp.state.vram);
            m = hash(m, g_emu->vdp.state.cram, sizeof g_emu->vdp.state.cram);
            m = hash(m, g_emu->vdp.state.vsram, sizeof g_emu->vdp.state.vsram);
            printf("%d %016llx %016llx %016llx\n", g_update, (unsigned long long)m,
                   (unsigned long long)(g_picture == NULL ? 0 : hash(FNV, g_picture,
                       (size_t)g_picture_w * (size_t)g_picture_h * 2)), (unsigned long long)g_sound);
        }
    }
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
