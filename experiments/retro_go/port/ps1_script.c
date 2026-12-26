// A check or measuring build's half of the PlayStation module (build.py
// --script, --budget, --flips; check_ps1.py --flips). Linked in, it plays
// the presses of the cart's list (flips.ref) by the emulated frame, so two
// runs of one game are the same game whatever each frame took, and every
// SCRIPT_LINE frames it writes a line to the log: how long they took, how
// much of that inside the core, and what the pictures' conversions took.
//
// A --budget build's line goes on: of the core's time, the GPU's commands
// as the emulator hands them over, the sound, and the emulator's waits for
// the renderer's thread; and the drawing itself, on whichever thread draws
// (inside the GPU's commands with no thread). Its meters read the clock
// around each call, a cost of their own a --script build's rate is free of.
//
// In a --flips build, where the module runs a frame an update and draws
// every one (ps1.c, PS1_FLIPS), each picture the core hands over is hashed
// as it leaves video memory, on whichever thread hands it over. Without a
// list the hashes are kept, for check_ps1.py's program to write one
// (ps1_check.c); with one, each picture is held to the list's next and the
// line counts those that differ: on a console, the pictures the chip's two
// cores make between them against the ones a host made on one, by the
// interpreter.
//
// flips.ref, little-endian words: "PS1F", the presses' count and each
// press's first frame, the frame past its last and its button; the frames
// played; the pictures' count and each picture's hash.
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

#include "libretro.h"
#include "moybyte/cart.h"
#ifdef PS1_BUDGET
#include "plugins.h"
#endif
#include "../frontend/plugin_lib.h"
#include "ps1_vram.h"

#define MAGIC 0x46315350u               // "PS1F"
#define FLIPS_MAX 32768u
#define SCRIPT_LINE 600u
#define REF "flips.ref"

uint32_t ps1_flips_hash[FLIPS_MAX];     // no list: each picture's, in order
uint32_t ps1_flips_n;                   // pictures handed over

static const uint32_t *g_ref;           // the list's words, or NULL
static uint32_t g_presses, g_frames, g_pictures;
static uint32_t g_frame, g_differ, g_first;
static int64_t g_since;
// Microseconds since the last line: in the core, and in the pictures'
// conversions.
static uint32_t g_core, g_flips, g_shown;
static void (*g_flip)(const void *vram, int vram_offset, int bgr24, int x, int y, int w, int h, int dims_changed);

static int64_t now(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000000 + ts.tv_nsec / 1000;
}

#ifdef PS1_FLIPS
static void held(const void *vram, int vram_offset, int bgr24, int w, int h) {
    uint32_t hash = 2166136261u ^ (uint32_t)(w << 16 | h);
    if (vram != NULL) {
        int halves = (bgr24 ? w * 3 + 1 : w * 2) / 2;
        for (int row = 0; row < h; row++) {
            for (int i = 0; i < halves; i++) {
                hash = (hash ^ ps1_vram_at(vram, vram_offset, row, i)) * 16777619u;
            }
        }
    }
    uint32_t n = ps1_flips_n;
    if (g_ref == NULL) {
        if (n < FLIPS_MAX) {
            ps1_flips_hash[n] = hash;
        }
    } else if (n < g_pictures && g_ref[4 + 3 * g_presses + n] != hash && g_differ++ == 0) {
        g_first = n;
    }
}
#endif

static void flip(const void *vram, int vram_offset, int bgr24, int x, int y, int w, int h, int dims_changed) {
#ifdef PS1_FLIPS
    held(vram, vram_offset, bgr24, w, h);
#endif
    ps1_flips_n++;
    int64_t t = now();
    g_flip(vram, vram_offset, bgr24, x, y, w, h, dims_changed);
    __atomic_fetch_add(&g_flips, (uint32_t)(now() - t), __ATOMIC_RELAXED);
    __atomic_fetch_add(&g_shown, 1, __ATOMIC_RELAXED);
}

#ifdef PS1_BUDGET
static void meters(void);
#endif

static void start(void) {
    g_since = now();
    int32_t size = moy_read(REF, sizeof REF - 1, 0, NULL, 0);
    uint32_t *ref = size >= 16 ? malloc((size_t)size) : NULL;
    if (ref != NULL && moy_read(REF, sizeof REF - 1, 0, ref, size) == size && ref[0] == MAGIC &&
        (uint32_t)size >= 16u + 12u * ref[1] &&
        (uint32_t)size >= 16u + 12u * ref[1] + 4u * ref[3 + 3 * ref[1]]) {
        g_presses = ref[1];
        g_frames = ref[2 + 3 * g_presses];
        g_pictures = ref[3 + 3 * g_presses];
        g_ref = ref;
        fprintf(stderr, "ps1 run: a list of %u presses and %u pictures over %u frames\n", (unsigned)g_presses,
                (unsigned)g_pictures, (unsigned)g_frames);
    }
    g_flip = pl_rearmed_cbs.pl_vout_flip;
    pl_rearmed_cbs.pl_vout_flip = flip;
#ifdef PS1_BUDGET
    meters();
#endif
}

#ifdef PS1_BUDGET
// Of the core's time: the GPU's commands, the sound and the waits; and the
// drawing, the renderer's thread's where there is one.
static uint32_t g_gpu, g_spu, g_waits, g_draw;
static uintptr_t g_top;                 // the emulator's stack at a frame's start
#endif

// The pictures an update took to show, which are fewer than the thread's where
// an update runs several frames, and how evenly they came: the mean and the
// root mean square of the times between them.
static uint32_t g_took;
static int64_t g_took_at;
static double g_gaps, g_gaps2;

void ps1_script_took(void) {
    int64_t t = now();
    double ms = (double)(t - g_took_at) / 1000.0;
    g_took_at = t;
    g_took++;
    g_gaps += ms;
    g_gaps2 += ms * ms;
}

static void line(void) {
    int64_t t = now();
    fprintf(stderr, "ps1 run: frame %u: %u ms, core %u us, %u pictures %u us", (unsigned)g_frame,
            (unsigned)((t - g_since) / 1000), (unsigned)g_core,
            (unsigned)__atomic_exchange_n(&g_shown, 0, __ATOMIC_RELAXED),
            (unsigned)__atomic_exchange_n(&g_flips, 0, __ATOMIC_RELAXED));
    if (g_took != 0) {
        fprintf(stderr, ", %u shown %u us apart, %u rms", (unsigned)g_took, (unsigned)(g_gaps * 1000.0 / g_took),
                (unsigned)(sqrt(g_gaps2 / g_took) * 1000.0));
        g_took = 0;
        g_gaps = g_gaps2 = 0;
    }
#ifdef PS1_BUDGET
    fprintf(stderr, ", gpu %u, spu %u, waits %u, draw %u", (unsigned)g_gpu, (unsigned)g_spu, (unsigned)g_waits,
            (unsigned)__atomic_exchange_n(&g_draw, 0, __ATOMIC_RELAXED));
    g_gpu = g_spu = g_waits = 0;
#endif
#ifdef PS1_FLIPS
    if (g_ref != NULL) {
        fprintf(stderr, "; %u of %u pictures differ", (unsigned)g_differ, (unsigned)ps1_flips_n);
        if (g_differ != 0) {
            fprintf(stderr, " (the first, picture %u)", (unsigned)g_first);
        }
    }
#endif
    fprintf(stderr, "%s\n", g_ref != NULL && g_frame == g_frames ? ": the list's end" : "");
    g_core = 0;
    g_since = t;
}

// An emulated frame, the pad's presses those of frame g_frame.
void ps1_script_run(void) {
    if (g_flip == NULL) {
        start();
    }
    int64_t t = now();
#ifdef PS1_BUDGET
    g_top = (uintptr_t)&t;
#endif
    retro_run();
    g_core += (uint32_t)(now() - t);
    g_frame++;
    if (g_frame % SCRIPT_LINE == 0 || (g_ref != NULL && g_frame == g_frames)) {
        line();
    }
}

int32_t ps1_script_btn(int32_t b, int32_t player) {
    if (g_ref == NULL) {
        return moy_btn(b, player);
    }
    for (uint32_t i = 0; i < g_presses; i++) {
        const uint32_t *p = g_ref + 2 + 3 * i;
        if (p[2] == (uint32_t)b && g_frame >= p[0] && g_frame < p[1]) {
            return player == 0;
        }
    }
    return 0;
}

// -- where a frame's time goes ---------------------------------------------------
//
// The GPU's commands and the sound at the core's own hooks for them, the
// drawing by the name its callers have for it (build.py's pcsx_prefix.h),
// and ps1.c says when the emulator waits: a module's own code is linked as
// one (LTO), where a linker's --wrap reaches nothing.

#ifdef PS1_BUDGET
static GPUdmaChain g_chain;
static GPUwriteDataMem g_write;
static SPUasync g_async;

static long chain(uint32_t *rambase, uint32_t start_addr, uint32_t *progress, int32_t *cycles) {
    int64_t t = now();
    long r = g_chain(rambase, start_addr, progress, cycles);
    g_gpu += (uint32_t)(now() - t);
    return r;
}

static void write_mem(uint32_t *mem, int count) {
    int64_t t = now();
    g_write(mem, count);
    g_gpu += (uint32_t)(now() - t);
}

static void async(unsigned int cycle, unsigned int flags) {
    int64_t t = now();
    g_async(cycle, flags);
    g_spu += (uint32_t)(now() - t);
}

static void meters(void) {
    g_chain = GPU_dmaChain;
    GPU_dmaChain = chain;
    g_write = GPU_writeDataMem;
    GPU_writeDataMem = write_mem;
    g_async = SPU_async;
    SPU_async = async;
}

#undef renderer_do_cmd_list
int renderer_do_cmd_list(uint32_t *list, int count, uint32_t *ex_regs, int *cycles_sum, int *cycles_last,
                         int *last_cmd);
int ps1_timed_draw(uint32_t *list, int count, uint32_t *ex_regs, int *cycles_sum, int *cycles_last, int *last_cmd) {
    int64_t t = now();
    int r = renderer_do_cmd_list(list, count, ex_regs, cycles_sum, cycles_last, last_cmd);
    __atomic_fetch_add(&g_draw, (uint32_t)(now() - t), __ATOMIC_RELAXED);
    return r;
}

// A wait since `since` that ended now: the emulator's, whose stack (ps1.c's,
// 64 KB) the frame began on. The renderer's thread waits too, for work.
void ps1_waited(int64_t since) {
    if (g_top - (uintptr_t)&since < 65536u) {
        g_waits += (uint32_t)(now() - since);
    }
}

int64_t ps1_now(void) {
    return now();
}
#endif
