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
// Built with GEN_AHEAD, the emulator's thread runs an update's frames, and
// those and their lines are waited for here, so that an update's machine, and
// the picture it brought (0 where none), are the ones of a build with no
// thread that draws the same frames; the picture shown must stand while the
// next is drawn. GEN_MATCH=1 has the update run them itself, as in a match, and
// GEN_EVERY=N the same, one frame of an update drawn and that N after the last
// at the soonest: with 1 the thread's own, which is never late here.
// GEN_QUIET=1 prints none of them, GEN_RAM=N the first N words of the 68000's
// RAM at the end, GEN_PPM=FILE writes the last picture, and GEN_PCM=FILE the
// sound, as the console was given it.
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
static unsigned g_numbers;              // the pictures that came as colour numbers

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
    static FILE *out;
    // A stream found empty once, whose silence is no sound of the game's.
    static int asked;
    if (n == 0) {
        return 5000 - (asked != 0 ? 1 : (asked = 1, 0));
    }
    if (asked == 1) {
        asked = 2;
        return n;
    }
    if (out == NULL && getenv("GEN_PCM") != NULL) {
        out = fopen(getenv("GEN_PCM"), "wb");
    }
    if (out != NULL) {
        fwrite(pcm, sizeof *pcm, (size_t)n, out);
    }
    g_samples += (unsigned)n;
    for (int32_t i = 0; i < n; i++) {
        g_sound = (g_sound ^ (uint16_t)pcm[i]) * FNV_PRIME;
    }
    return n;
}

void moy_cart_blit_hold(int on) {
    (void)on;
}

int moy_cart_blit565_sized(const uint16_t *frame, int w, int h, int x, int y, int rw, int rh) {
    (void)x, (void)y, (void)rw, (void)rh;
    g_picture = frame;
    g_picture_w = w;
    g_picture_h = h;
    return 1;
}

// A picture that is the canvas (gen.c, GEN_CENTRED): the game's part of it, as
// the other builds hand theirs over, and black around it.
static void centred(const uint16_t *words, const uint8_t *numbers, const uint8_t *pal) {
    static uint16_t px[W * H];
    int above = rows_above(g_ow, g_oh);
    for (int i = 0; i < W * H; i++) {
        const uint8_t *c = numbers != NULL ? pal + 3 * numbers[i] : NULL;
        px[i] = c != NULL ? (uint16_t)(c[0] >> 3 << 11 | c[1] >> 2 << 5 | c[2] >> 3) : words[i];
        if ((i < above * W || i >= (above + g_oh) * W) && px[i] != 0) {
            fprintf(stderr, "update %d: the canvas is not black beside the picture\n", g_update);
            exit(4);
        }
    }
    g_numbers += numbers != NULL;
    g_picture = px + above * W;
    g_picture_w = g_ow;
    g_picture_h = g_oh;
}

void moy_blit565(const uint16_t *frame) {
    centred(frame, NULL, NULL);
}

void moy_blit(const uint8_t *frame, const uint8_t *pal) {
    centred(NULL, frame, pal);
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
    const VDP_State *r = (const VDP_State *)(const void *)line->is->head.regs;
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

#define ANY(n) ((seed = seed * 1103515245u + 12345u) >> 12 & 0x7FFFFu) % (n)

#ifndef GEN_PLAIN_FM
// Two FM chips given the same random writes, one's samples the core's and
// the other's gen_fm.c's: the samples and the chips after them. 0 when a
// thing differed. A write is as often a note's or a level's as a game's is,
// and every register comes.
static int fm_same(unsigned runs) {
    static FM a, b;
    static cc_s16l out[2][2 * 800];
    unsigned seed = 1, sounded = 0, modes[8] = {0};
    FM_Initialise(&a);
    b = a;
    for (unsigned r = 0; r < runs; r++) {
        if (r % 4000 == 0) {
            FM_Initialise(&a);
            FM_Initialise(&b);
        }
        for (unsigned w = ANY(r % 4000 == 0 ? 400 : 6); w > 0; w--) {
            unsigned port = ANY(2), kind = ANY(20), reg = 0x30 + ANY(0x88), data = ANY(256);
            if (kind < 5) {
                port = 0, reg = 0x28;                   // keys
            } else if (kind < 8) {
                reg = 0x40 + ANY(16), data = ANY(40);   // loud
            } else if (kind == 8) {
                port = 0, reg = 0x22 + ANY(11);         // the oscillator, the timers, the DAC, the tests
                data = reg == 0x27 && ANY(4) != 0 ? data & 0x7F : reg == 0x2C ? data & 0xDF : data;
            } else if (reg >= 0x90 && reg < 0xA0 && ANY(3) != 0) {
                data &= 7;                              // no SSG envelope
            }
            FM_DoAddress(&a, port, reg), FM_DoAddress(&b, port, reg);
            FM_DoData(&a, data), FM_DoData(&b, data);
        }
        unsigned n = 1 + ANY(r % 7 == 0 ? 800 : 60);
        memset(out, 0, sizeof out);
        FM_OutputSamples(&a, out[0], n);
        gen_fm_samples(&b, out[1], n, NULL);
        for (unsigned i = 0; i < 2 * n; i++) {
            sounded += out[0][i] > 200 || out[0][i] < -200;
            if (out[0][i] != out[1][i]) {
                fprintf(stderr, "fm: run %u, sample %u of %u: %d, the core's %d\n", r, i / 2, n, out[1][i], out[0][i]);
                return 0;
            }
        }
        for (unsigned c = 0; c < 6; c++) {
            for (unsigned o = 0; o < 4; o++) {
                const FM_Operator *x = &a.state.channels[c].state.operators[o];
                const FM_Operator *y = &b.state.channels[c].state.operators[o];
                modes[x->envelope_mode]++, modes[4] += x->ssgeg.enabled, modes[5] += x->amplitude_modulation_on;
                if (memcmp(x, y, sizeof *x) != 0) {
                    fprintf(stderr, "fm: run %u, channel %u operator %u is not the core's\n", r, c, o);
                    return 0;
                }
            }
        }
        modes[6] += a.state.channel_3_metadata.csm_mode_enabled, modes[7] += a.state.lfo.enabled;
        if (memcmp(&a, &b, sizeof a) != 0) {
            fprintf(stderr, "fm: run %u, the chip is not the core's\n", r);
            return 0;
        }
    }
    printf("fm %u runs the same: %u samples loud, attack %u decay %u sustain %u release %u ssg %u am %u csm %u lfo %u\n",
           runs, sounded, modes[0], modes[1], modes[2], modes[3], modes[4], modes[5], modes[6], modes[7]);
    return 1;
}
#endif

#ifndef GEN_PLAIN_PSG
static cc_s16l g_level[2][4096];
static uint32_t g_levels;
static void level(int32_t v, uint32_t n) {
    while (n-- > 0) {
        g_level[1][g_levels++] = (cc_s16l)v;
    }
}

// Two PSGs given the same random writes, one's samples the core's and the
// other's gen_psg.c's, as fm_same.
static int psg_same(unsigned runs) {
    static PSG a, b;
    unsigned seed = 1, moves = 0, modes[4] = {0}, silent = 0;
    PSG_Initialise(&a);
    b = a;
    for (unsigned r = 0; r < runs; r++) {
        for (unsigned w = ANY(5); w > 0; w--) {
            unsigned c = ANY(4), kind = ANY(8), byte = ANY(256);
            if (kind < 4) {                             // a tone, its period of ten bits or few
                unsigned period = ANY(4) == 0 ? ANY(6) : ANY(ANY(2) ? 1024 : 200);
                PSG_DoCommand(&a, 0x80 | c << 5 | (period & 15)), PSG_DoCommand(&b, 0x80 | c << 5 | (period & 15));
                byte = period >> 4;
            } else if (kind < 7) {
                byte = 0x90 | c << 5 | (ANY(3) == 0 ? 15 : ANY(16));
            }
            PSG_DoCommand(&a, byte), PSG_DoCommand(&b, byte);
        }
        uint32_t n = ANY(r % 9 == 0 ? 4096 : 300);
        memset(g_level, 0, sizeof g_level);
        g_levels = 0;
        PSG_Update(&a, g_level[0], n);
        gen_psg_run(&b, n, level);
        modes[a.state.noise.frequency_mode]++, silent += a.state.noise.attenuation == 15;
        for (unsigned i = 1; i < n; i++) {
            moves += g_level[0][i] != g_level[0][i - 1];
        }
        if (g_levels != n || memcmp(g_level[0], g_level[1], sizeof g_level[0]) != 0 || memcmp(&a, &b, sizeof a) != 0) {
            fprintf(stderr, "psg: run %u of %u samples is not the core's\n", r, (unsigned)n);
            return 0;
        }
    }
    printf("psg %u runs the same: the level moved %u times, noise modes %u %u %u %u, silent %u\n", runs, moves,
           modes[0], modes[1], modes[2], modes[3], silent);
    return 1;
}
#endif

#ifdef GEN_AHEAD
static uint64_t own(void) {
    return g_own == NULL ? 0 : hash(FNV, g_own, (size_t)g_ow * (size_t)g_oh * (g_num[g_own_at] ? 1 : 2));
}
#endif

static uint64_t picture(void) {
    return g_picture == NULL ? 0 : hash(FNV, g_picture, (size_t)g_picture_w * (size_t)g_picture_h * 2);
}

// An update with no thread that draws the frames the emulator's own would:
// a line's sprites leave a word for the next, so a picture is of the frames
// that were drawn before it too.
static void every_update(int n, unsigned every) {
    static unsigned since;
    read_pads();
    for (int one = 0; n-- > 0;) {       // and one an update, which takes no more
        int shown = ++since >= every && !one;
        since = shown ? 0 : since;
        one |= shown;
        play(shown);
    }
    gen_lines_settle();
    newest();
}

int main(int argc, char **argv) {
    static const char *const NAMES[] = {"left", "right", "up",     "down",  "a", "b", "run",
                                        "x",    "y",     "l",      "r",     "select", "start"};
    if (argc < 3) {
        return 2;
    }
    g_file = argv[1];
    int updates = atoi(argv[2]);
#ifndef GEN_PLAIN_PSG
    if (argc == 3 && strcmp(argv[1], "--psg") == 0) {
        return psg_same((unsigned)atoi(argv[2])) ? 0 : 1;
    }
#endif
#ifndef GEN_PLAIN_FM
    if (argc == 3 && strcmp(argv[1], "--fm") == 0) {
        return fm_same((unsigned)atoi(argv[2])) ? 0 : 1;
    }
#endif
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
#ifdef GEN_AHEAD
    if (g_ready && getenv("GEN_MATCH") == NULL) {
        ahead_start();
        g_even = g_ahead;
    }
#endif
    unsigned every = getenv("GEN_EVERY") != NULL ? (unsigned)atoi(getenv("GEN_EVERY")) : 0;
    for (g_update = 0; g_ready && g_update < updates; g_update++) {
        uint32_t had = g_newest;
        g_picture = NULL;
        if (every) {
            every_update(moy_rg_frames(dt, g_rate), every);
        } else {
            update(dt);
        }
#ifdef GEN_AHEAD
        if (g_ahead) {
            uint64_t held = own();
            ahead_settle();
            while (gen_lines_behind() != 0) {
                usleep(20);
            }
            if (own() != held) {
                fprintf(stderr, "update %d: the picture shown moved under the console\n", g_update);
                return 3;
            }
            newest();
        }
#endif
        if ((!g_ahead && !every) || g_newest != had) {
            draw();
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
#ifdef GEN_AHEAD
    if (g_ahead) {                      // its thread ends, whose part of the work the flush is
        __atomic_store_n(&g_over, 1, __ATOMIC_SEQ_CST);
        bell_ring(&g_go);
        while (__atomic_load_n(&g_over, __ATOMIC_SEQ_CST) != 2) {
            usleep(20);
        }
    }
#endif
#ifndef GEN_PLAIN_FM
    gen_fm_flush(1);
#endif
    sound_out();
    fprintf(stderr, "numbers %u\n", g_numbers);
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
