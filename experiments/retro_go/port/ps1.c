// SPDX-License-Identifier: GPL-3.0-or-later
// Its memory hooks and parts of its environment are from pcsx-esp32's
// main/pcsx_map.c and main/pcsx_frontend.c, Copyright (C) 2026 Midworld Kim.
//
// The PlayStation module: PCSX ReARMed as midworld/pcsx-esp32 carries it,
// over the cart's hooks. The core is a libretro core, so this file is its
// frontend, as port/gba.c is gpSP's: the environment it asks (the HLE BIOS,
// so no BIOS file), the picture it hands over, the samples it makes and the
// pad it reads, each the cart's. A disc is read from the Roms grant a
// sector at a time through the port's file layer (moy_files.c on a chip,
// moy_wasi.c in wasm), never whole into memory.
//
// The step is the one the cart's other modules take (README.md, The step).
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

#include "libretro.h"
#include "moybyte/cart.h"
#include "moy_rg.h"
#include "moy_wait.h"
#include "psxmem_map.h"

#ifdef PS1_SCRIPT                       // a check or measuring build (ps1_script.c)
void ps1_script_run(void);
int32_t ps1_script_btn(int32_t b, int32_t player);
int64_t ps1_now(void);
void ps1_waited(int64_t since);
void ps1_script_took(void);
#undef moy_btn
#define moy_btn ps1_script_btn
#define retro_run ps1_script_run
#endif

#define W 320
#define H 240
#define SND_RATE 22050
#define SND_RING 8192
#ifndef STATS_FRAMES
#define STATS_FRAMES 3600
#endif

// A picture's words start and end on a cache line of a game's start on a P4,
// whose chip can then make them (moy_rows_convert).
#define LINE 128u
#define LINED(n) (((n) + LINE / 2u - 1u) & ~(size_t)(LINE / 2u - 1u))
static uint16_t g_first[W * H + LINE / 2u];
static uint16_t *g_screen = g_first;    // the picture draw() shows
static char g_disc[160] = "rom.cue";
static int g_ready;
static uint32_t g_pad;
static const struct retro_core_option_v2_definition *g_options;

// -- the core's memory: zeroed blocks of the heap ------------------------------

// The core asks for its RAM at the PlayStation's own address first, and lets
// go of what it was given anywhere else to ask again: no such address is a
// module's, and a console keeps what a running game unmaps until it ends
// (native/moy_elf/moy_os.c's u_free), so that first ask is given nothing.
#define RAM_AT 0x80000000ul


// Each starts on a multiple of PHASE, not a few bytes past one as the heap has
// it: what the game and the GPU keep in one cache line is then in one of a
// P4's, and the same lines meet in its L2 on every start. The heap's own
// address is kept in the word before it.
#define PHASE 65536u

static void *map(unsigned long addr, size_t size, enum psxMapTag tag, int *can_retry_addr) {
    (void)tag;
    *can_retry_addr = 0;
    if (addr == RAM_AT) {
        return (void *)-1;
    }
    char *b = calloc(1, size + PHASE);
    if (b == NULL) {
        return (void *)-1;
    }
    void **p = (void **)(((uintptr_t)b + PHASE) & ~(uintptr_t)(PHASE - 1));
    p[-1] = b;
    return p;
}

static void unmap(void *ptr, size_t size, enum psxMapTag tag) {
    (void)size, (void)tag;
    free(((void **)ptr)[-1]);
}

#ifndef __wasm__
#include "moybyte/os.h"
// What the console could give beyond what the manifest states this module takes
// (runtime/system/cart_modules.py's `heap`), in bytes; 0 where it does not say.
static size_t beyond(void) {
    char s[12];
    int32_t n = moy_cfg("room_kib", 8, s, sizeof s - 1);
    s[n > 0 && n < (int32_t)sizeof s ? n : 0] = 0;
    return (size_t)atoi(s) * 1024u;
}
#endif

// -- the recompiler's code: one code mapping (moy_umode.h, THE CODE) ----------
#ifdef RV32REC
#include <strings.h>
#include <sys/mman.h>
#include <time.h>

static void *g_code_map;
static size_t g_code_len;

// Whether the console keeps the vector unit for this module's threads
// (runtime/run/elf_run.py): the recompiler then makes the GTE's RTPS and RTPT
// with it.
int rv32rec_vectors(void) {
    char s[2];
    return moy_cfg("vectors", 7, s, sizeof s) == 1 && s[0] == '1';
}

// The recompiler's one code cache, 256-aligned for its cache-line work. It is
// asked for at its full size first (build.py's PCSX_CODE_KB), which is given
// where the console has that much beyond what the manifest states; else at its
// least, which the manifest counts and without which there is no game.
void *rv32rec_exec_alloc(size_t size) {
    int least = size <= RV32REC_CODE_LEAST_KB * 1024u;
    if (!least && beyond() < size - RV32REC_CODE_LEAST_KB * 1024u) {
        return NULL;
    }
    g_code_len = size + 256u;
    void *m = mmap(NULL, g_code_len, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (m == MAP_FAILED) {
        if (least) {
            moy_rg_room_short(g_code_len);
        }
        return NULL;
    }
    g_code_map = m;
    return (void *)(((uintptr_t)m + 255u) & ~(uintptr_t)255u);
}

void rv32rec_exec_free(void *code) {
    (void)code;
    if (g_code_map != NULL) {
        munmap(g_code_map, g_code_len);
        g_code_map = NULL;
    }
}

int rv32rec_exec_publish(void *code, size_t size) {
    return moy_code_publish(code, size) == 0;
}


// The core looks game names up with strcasestr, which the chip's libc lacks
// (build.py names it this on the P4).
char *ps1_strcasestr(const char *hay, const char *needle) {
    size_t n = strlen(needle);
    for (; *hay; hay++) {
        if (strncasecmp(hay, needle, n) == 0) {
            return (char *)hay;
        }
    }
    return n == 0 ? (char *)hay : NULL;
}

// libgcc's own takes a table by an absolute address, which a module (a
// shared object) cannot hold; __builtin_clz is the SDK's.
__attribute__((used)) int __clrsbsi2(int a) {
    unsigned u = (unsigned)(a < 0 ? ~a : a);
    return u == 0 ? 31 : __builtin_clz(u) - 1;
}

int64_t rv32rec_now_us(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000000 + ts.tv_nsec / 1000;
}
#endif

// -- the core's environment ----------------------------------------------------

static void core_log(enum retro_log_level level, const char *fmt, ...) {
    if (level < RETRO_LOG_WARN) {
        return;
    }
    va_list ap;
    va_start(ap, fmt);
    vfprintf(stderr, fmt, ap);
    va_end(ap);
}

// THE BATCH, as port/gba.c has it, where an update runs the frames (in the
// browser, or with no thread to be had): the core's frameskip is libretro's,
// asked for before every frame of a batch but the last, never two in a row, or
// in the browser, which draws in the emulator's own thread, three at most.
#ifdef __wasm__
#define SKIPS "3"
#else
#define SKIPS "1"
#endif
static retro_audio_buffer_status_callback_t g_behind;
static uint32_t g_emulated, g_shown;    // frames run, and pictures the core handed over
static float g_secs;                    // and over how long

// The answers a frontend's settings would give: the HLE BIOS, RGB565, the
// frameskip the batch asks for, and each other option's default.
static const char *option(const char *key) {
    static const struct {
        const char *key, *value;
    } OPTIONS[] = {
        {"pcsx_rearmed_bios", "HLE"},
        {"pcsx_rearmed_rgb32_output", "disabled"},
        {"pcsx_rearmed_frameskip_type", "auto"},
        {"pcsx_rearmed_frameskip_interval", SKIPS},
        {"pcsx_rearmed_show_bios_bootlogo", "disabled"},
#ifdef PS1_INLINE                       // a check build's, the emulator drawing
        {"pcsx_rearmed_gpu_thread_rendering", "disabled"},
#else
        {"pcsx_rearmed_gpu_thread_rendering", "enabled"},
#endif
        {"pcsx_rearmed_spu_thread", "disabled"},    // the drawing's core has no time for it
    };
    for (size_t i = 0; i < sizeof OPTIONS / sizeof OPTIONS[0]; i++) {
        if (strcmp(key, OPTIONS[i].key) == 0) {
            return OPTIONS[i].value;
        }
    }
    for (const struct retro_core_option_v2_definition *o = g_options; o && o->key; o++) {
        if (strcmp(key, o->key) == 0) {
            return o->default_value;
        }
    }
    return NULL;
}

static bool environment(unsigned cmd, void *data) {
    switch (cmd) {
    case RETRO_ENVIRONMENT_GET_LOG_INTERFACE:
        ((struct retro_log_callback *)data)->log = core_log;
        return true;
    case RETRO_ENVIRONMENT_GET_CORE_OPTIONS_VERSION:
        *(unsigned *)data = 2;
        return true;
    case RETRO_ENVIRONMENT_SET_CORE_OPTIONS_V2:
        g_options = ((const struct retro_core_options_v2 *)data)->definitions;
        return true;
    case RETRO_ENVIRONMENT_GET_VARIABLE: {
        struct retro_variable *v = data;
        v->value = option(v->key);
        return v->value != NULL;
    }
    case RETRO_ENVIRONMENT_GET_VARIABLE_UPDATE:
        *(bool *)data = false;
        return true;
    case RETRO_ENVIRONMENT_SET_PIXEL_FORMAT:
        return *(const enum retro_pixel_format *)data == RETRO_PIXEL_FORMAT_RGB565;
    case RETRO_ENVIRONMENT_SET_AUDIO_BUFFER_STATUS_CALLBACK:
        g_behind = data != NULL ? ((const struct retro_audio_buffer_status_callback *)data)->callback : NULL;
        return true;
    case RETRO_ENVIRONMENT_SET_MINIMUM_AUDIO_LATENCY:
        return true;
    case RETRO_ENVIRONMENT_GET_LANGUAGE:
        *(unsigned *)data = RETRO_LANGUAGE_ENGLISH;
        return true;
    default:
        return false;
    }
}

// -- the picture: the frame stretched to the canvas, nearest -------------------
//
// The core hands over a picture a frame; the one an update ends with is
// stretched, once, after its batch: each canvas column's source column from
// a table made when the game changes its width, a row that repeats copied.

static const uint8_t *g_frame;          // the core's last picture, its own buffer
static unsigned g_fw, g_fh;
static size_t g_pitch;

static int video_threaded(const void *data);

static void video(const void *data, unsigned w, unsigned h, size_t pitch) {
    if (data == NULL || w == 0 || h == 0 || video_threaded(data)) {
        return;
    }
    g_frame = data;
    g_fw = w;
    g_fh = h;
    g_pitch = pitch;
    g_shown++;
}

static void stretch(uint16_t *screen) {
    static uint16_t xs[W];
    static unsigned xs_w;
    if (xs_w != g_fw) {
        for (unsigned x = 0; x < W; x++) {
            xs[x] = (uint16_t)(x * g_fw / W);
        }
        xs_w = g_fw;
    }
    const uint16_t *last = NULL;
    for (unsigned y = 0; y < H; y++) {
        const uint16_t *src = (const uint16_t *)(g_frame + (size_t)(y * g_fh / H) * g_pitch);
        uint16_t *dst = screen + (size_t)y * W;
        if (src == last) {
            memcpy(dst, dst - W, W * sizeof *dst);
        } else if (g_fw == W) {
            memcpy(dst, src, W * sizeof *dst);
        } else {
            for (unsigned x = 0; x < W; x++) {
                dst[x] = src[xs[x]];
            }
        }
        last = src;
    }
    g_frame = NULL;
}

// -- the renderer: the PlayStation's GPU drawn beside its CPU ---------------------
//
// THE RENDERER. The core queues the GPU's commands and a thread of its own
// draws them (gpulib's gpu_async.c), on a chip's other core, while the
// emulator runs on: a frame's picture is a command in that queue too (the
// core's pl_vout_async), so the thread converts it out of video memory in
// its place among the drawing, in one pass (picture). The emulator waits for
// the thread only where the core does: a read of video memory, a full queue,
// a third picture asked for with two still to draw.
//
// The thread writes one of three pictures and gives it whole; an update takes
// the next for the one draw() shows, so a picture is shown when it is drawn,
// an update or two after its frame was emulated. A picture given to the
// console is its to read until the present returns, before the next update:
// the thread writes another, over the older of two no update took if need be,
// and never waits for the console. An update with none to take waits for the
// one the thread has to make (picture_wait).
//
// The core's waits are condition variables, which the SDK has none of: each
// is a mutex held empty that the one signal for the one waiter gives (its
// mutex is a binary semaphore any thread may give). With no thread to be
// had the emulator draws, as it does in wasm.
#ifndef __wasm__
#include <pthread.h>

#include "../frontend/plugin_lib.h"
#include "../frontend/pcsxr-threads.h"
#include "../plugins/gpulib/gpu.h"
#include "../plugins/gpulib/gpu_async.h"
#include "../frontend/cspace.h"

static int g_threaded;                  // the pictures come from the thread

struct sthread {
    pthread_t thread;
    void (*run)(void *);
};

struct slock {
    pthread_mutex_t mutex;
};

struct scond {
    pthread_mutex_t given;              // held but while a signal is owed its waiter
    int waiting;                        // under the waiter's lock
};

int pcsxr_sthread_core_count = 2;

static void *thread_run(void *arg) {
    ((struct sthread *)arg)->run(NULL);
    return NULL;
}

struct sthread *pcsxr_sthread_create(void (*run)(void *), enum pcsxr_thread_type type) {
    struct sthread *t = type == PCSXRT_GPU || type == PCSXRT_SPU ? malloc(sizeof *t) : NULL;
    if (t == NULL) {
        return NULL;
    }
    t->run = run;
    if (pthread_create(&t->thread, NULL, thread_run, t) != 0) {
        free(t);
        return NULL;
    }
    g_threaded |= type == PCSXRT_GPU;
    return t;
}

void sthread_join(struct sthread *t) {
    if (t != NULL) {
        pthread_join(t->thread, NULL);
        free(t);
    }
}

struct slock *slock_new(void) {
    struct slock *l = malloc(sizeof *l);
    if (l != NULL) {
        pthread_mutex_init(&l->mutex, NULL);
    }
    return l;
}

void slock_free(struct slock *l) {
    if (l != NULL) {
        pthread_mutex_destroy(&l->mutex);
        free(l);
    }
}

void slock_lock(struct slock *l) {
    pthread_mutex_lock(&l->mutex);
}

void slock_unlock(struct slock *l) {
    pthread_mutex_unlock(&l->mutex);
}

struct scond *scond_new(void) {
    struct scond *c = malloc(sizeof *c);
    if (c != NULL) {
        pthread_mutex_init(&c->given, NULL);
        pthread_mutex_lock(&c->given);
        c->waiting = 0;
    }
    return c;
}

void scond_free(struct scond *c) {
    if (c != NULL) {
        pthread_mutex_unlock(&c->given);
        pthread_mutex_destroy(&c->given);
        free(c);
    }
}

// The core waits and signals under `l`, one waiter a condition, and takes a
// wake for its signal: none comes without one.
void scond_wait(struct scond *c, struct slock *l) {
    c->waiting = 1;
#ifdef PS1_BUDGET
    int64_t since = ps1_now();
#endif
    pthread_mutex_unlock(&l->mutex);
    pthread_mutex_lock(&c->given);
    pthread_mutex_lock(&l->mutex);
#ifdef PS1_BUDGET
    ps1_waited(since);
#endif
}

void scond_signal(struct scond *c) {
    if (c->waiting) {
        c->waiting = 0;
        pthread_mutex_unlock(&c->given);
    }
}

// THE GAME'S OWN SIZE. Where the console scales a frame larger than the
// screen onto the glass by itself (`wide_frames`, runtime/run/elf_run.py), a
// picture keeps the size the game gave it, up to WIDE_W x WIDE_H, and is
// scaled once; its memory, room the console has beyond what the manifest
// states, is taken as the first of its size comes. The screen's own size is
// made of it only under a save's notice, or where the console turns out to
// take none.
#define WIDE_W 640
#define WIDE_H 256

#define SHOTS 3
static uint16_t g_second[W * H + LINE / 2u], g_third[W * H + LINE / 2u];
static struct shot {
    uint16_t *px, *screen;              // the picture's words, and W x H of its own
    int w, h;
    void *own;                          // px's block where it is larger than the screen
    size_t room;                        // ...and its words
} g_shot[SHOTS] = {{g_first, g_first, W, H, NULL, W * H}, {g_second, g_second, W, H, NULL, W * H},
                     {g_third, g_third, W, H, NULL, W * H}};
static struct shot *g_work = g_shot;    // the thread's, and g_busy says whether it writes it
static pthread_mutex_t g_fresh_lock = PTHREAD_MUTEX_INITIALIZER;
static struct shot *g_busy, *g_fresh, *g_lent;  // under it: written, whole and not taken, the console's
static struct shot *g_next;             // ...and whole and newer than g_fresh
static struct shot *g_show = g_shot;    // the last one taken
static int g_wide;
static int g_stands;                    // the glass has g_show, with nothing drawn over it
static const uint8_t *g_vout;           // the core's buffer, once video() was given it
static void (*g_set_mode)(int w, int h, int raw_w, int raw_h, int bpp);
static void (*g_core_flip)(const void *vram, int vram_offset, int bgr24, int x, int y, int w, int h, int dims_changed);
static const struct pl_vout_frame *g_asked;     // the picture the thread is at

typedef uint32_t __attribute__((may_alias)) pair_t;     // two pixels

static uint16_t *lined(void *p) {
    return (uint16_t *)(((uintptr_t)p + LINE - 1u) & ~(uintptr_t)(LINE - 1u));
}

// Whether `s` holds `n` words, taken now where it does not. With no memory
// for them every picture from here on is the screen's size.
static int shot_room(struct shot *s, size_t n) {
    if (n <= s->room) {
        return 1;
    }
    free(s->own);
    s->px = s->screen;
    s->room = W * H;
    s->own = calloc(LINED(n) + LINE / 2u, sizeof *s->px);
    if (s->own == NULL) {
        __atomic_store_n(&g_wide, 0, __ATOMIC_RELAXED);
        return 0;
    }
    s->px = lined(s->own);
    s->room = LINED(n);
    return 1;
}

// A 15-bit picture out of video memory into g_work, at its own size or the
// screen's: the pixels the core's conversion and stretch() give, each read
// and written once, and a row the screen does not show never read. 0, and
// nothing written: a picture that goes on past video memory's right edge, or
// is of another kind.
static int picture(const struct pl_vout_frame *f, const uint8_t *vram, int offset, int bgr24, int x, int y, int w,
                   int h) {
    static uint16_t at[W];              // a column's halfword in the picture's row
    static int of[3], from, to;         // the width, x and w `at` is of; the columns it has
    const int row = VRAM_STRIDE * 2, fw = f->out_w, fh = f->out_h;
    if (vram == NULL || bgr24 || f->downscale || fw < 1 || fh < 1 || x < 0 || y < 0 || w < 1 || x + w > fw
            || offset % row + w * 2 > 2048) {
        return 0;
    }
    int step = row;
    if (h >= fh * 3 / 2) {              // the core's: an interlaced one's every other row
        step = 2 * row;
        h /= 2;
    }
    int tw = W, th = H;
    if (__atomic_load_n(&g_wide, __ATOMIC_RELAXED) && fw <= WIDE_W && fh <= WIDE_H
            && shot_room(g_work, (size_t)fw * (size_t)fh)) {
        tw = fw, th = fh;
        from = x, to = x + w;
        of[0] = 0;
    } else if (of[0] != fw || of[1] != x || of[2] != w) {
        from = to = 0;
        for (int c = 0; c < W; c++) {
            int s = c * fw / W - x;
            from += s < 0;
            to += s < w;
            at[c] = (uint16_t)(s < 0 ? 0 : s);
        }
        of[0] = fw, of[1] = x, of[2] = w;
    }
    uint16_t *const screen = g_work->px;
    // A whole picture of its own size, by the chip.
    if (fw == tw && fh == th && x == 0 && w == fw && y == 0 && h >= fh && offset + (fh - 1) * step + w * 2 <= 512 * row
            && moy_rows_convert(MOY_ROWS_555_565, screen, LINED((size_t)tw * (size_t)th) * sizeof *screen, vram + offset,
                                (size_t)(fh - 1) * (size_t)step + (size_t)w * 2u, step, w) == fh) {
        g_work->w = tw;
        g_work->h = th;
        return 1;
    }
    int last = -1;
    for (int line = 0; line < th; line++) {
        uint16_t *dst = screen + (size_t)line * (size_t)tw;
        int from_row = line * fh / th;
        if (from_row == last) {
            memcpy(dst, dst - W, W * sizeof *dst);
            continue;
        }
        last = from_row;
        from_row -= y;
        if (from_row < 0 || from_row >= h) {
            memset(dst, 0, (size_t)tw * sizeof *dst);
            continue;
        }
        const uint16_t *src = (const uint16_t *)(vram + (offset + from_row * step) % (512 * row));
        memset(dst, 0, (size_t)from * sizeof *dst);
        memset(dst + to, 0, (size_t)(tw - to) * sizeof *dst);
        if (fw == tw) {
            bgr555_to_rgb565(dst + from, src, to - from);
            continue;
        }
        int c = from;
        for (; c < to && (c & 1); c++) {
            bgr555_to_rgb565(dst + c, src + at[c], 1);
        }
        for (; c + 1 < to; c += 2) {
            uint32_t p = src[at[c]] | (uint32_t)src[at[c + 1]] << 16;
            *(pair_t *)(dst + c) = (p & 0x001f001fu) << 11 | (p & 0x03e003e0u) << 1 | (p >> 10 & 0x001f001fu);
        }
        if (c < to) {
            bgr555_to_rgb565(dst + c, src + at[c], 1);
        }
    }
    g_work->w = tw;
    g_work->h = th;
    return 1;
}

// The core's pl_vout_flip for the picture asked for: into g_work by
// picture(), or by the core's conversion into its own buffer, whose edges it
// blackens only as a picture's place changes, and the stretch.
static void vout_flip(const void *vram, int offset, int bgr24, int x, int y, int w, int h, int dims_changed) {
    static int stale;                   // the core's buffer missed a picture
    if (g_asked == NULL) {
        g_core_flip(vram, offset, bgr24, x, y, w, h, dims_changed);
        return;
    }
    if (picture(g_asked, vram, offset, bgr24, x, y, w, h)) {
        stale = 1;
        return;
    }
    g_core_flip(vram, offset, bgr24, x, y, w, h, dims_changed || stale);
    stale = 0;
    g_frame = __atomic_load_n(&g_vout, __ATOMIC_ACQUIRE);
    g_fw = (unsigned)g_asked->out_w;
    g_fh = (unsigned)g_asked->out_h;
    g_pitch = (size_t)g_fw * sizeof(uint16_t);
    if (g_frame != NULL && g_fw != 0 && g_fh != 0) {
        stretch(g_work->px);
        g_work->w = W;
        g_work->h = H;
    }
}

// An update with no new picture waits for the one the renderer has to make,
// where it has one, so the console has the core once a picture and not as
// often as it can ask.
#include "bell.h"
static bell_t g_made;                   // the renderer's: a picture is whole
static uint32_t g_made_n;               // ...how many were

static int coming(void) {
    pthread_mutex_lock(&g_fresh_lock);
    int fresh = g_fresh != NULL;
    pthread_mutex_unlock(&g_fresh_lock);
    return !fresh && (int32_t)(gpu_async_flips_added(&gpu) - __atomic_load_n(&g_made_n, __ATOMIC_SEQ_CST)) > 0;
}

static void picture_wait(void) {
    while (!moy_rg_match() && coming()) {
        bell_say(&g_made);
        if (coming()) {
            bell_sleep(&g_made);
        }
    }
}

// The thread at a frame's place in its queue.
static int flip(const struct pl_vout_frame *f) {
    pthread_mutex_lock(&g_fresh_lock);
    if (g_next != NULL) {               // the console is two behind: the older goes
        g_work = g_fresh;
        g_fresh = g_next;
        g_next = NULL;
    } else {
        const struct shot *has = g_lent != NULL ? g_lent : g_show;
        g_work = g_shot;
        while (g_work == has || g_work == g_fresh) {
            g_work++;
        }
    }
    g_busy = g_work;
    pthread_mutex_unlock(&g_fresh_lock);
    g_asked = f;
    pl_rearmed_cbs.pl_vout_flip(f->vram, f->vram_offset, f->bgr24, f->x, f->y, f->w, f->h, f->dims_changed);
    g_asked = NULL;
    pthread_mutex_lock(&g_fresh_lock);
    g_busy = NULL;
    *(g_fresh != NULL ? &g_next : &g_fresh) = g_work;
    pthread_mutex_unlock(&g_fresh_lock);
    __atomic_store_n(&g_made_n, g_made_n + 1, __ATOMIC_SEQ_CST);
    bell_ring(&g_made);
    return 0;
}

static int video_threaded(const void *data) {
    if (g_threaded) {
        __atomic_store_n(&g_vout, data, __ATOMIC_RELEASE);
    }
    return g_threaded;
}

static const struct pl_vout_async FLIPS = {flip, NULL, NULL};

// The conversion reads the picture's size as the core last set it, so a
// new size waits for the pictures asked for at the old one.
static void set_mode(int w, int h, int raw_w, int raw_h, int bpp) {
    gpu_async_sync_flips(&gpu);
    g_set_mode(w, h, raw_w, raw_h, bpp);
}

static int skip_next(void);

static void renderer_start(void) {
    char s[2];
    g_wide = moy_cfg("wide_frames", 11, s, sizeof s) == 1 && s[0] == '1'
             && beyond() >= (unsigned)SHOTS * WIDE_W * WIDE_H * sizeof(uint16_t)
#ifdef RV32REC                          // which may take its share of the same room
                                + (RV32REC_CODE_KB - RV32REC_CODE_LEAST_KB) * 1024u
#endif
        ;
    for (int i = 0; i < SHOTS; i++) {
        g_shot[i].px = g_shot[i].screen = lined(g_shot[i].screen);
    }
    g_screen = g_shot[0].screen;
    bell_init(&g_made);
    g_set_mode = pl_rearmed_cbs.pl_vout_set_mode;
    pl_rearmed_cbs.pl_vout_set_mode = set_mode;
    g_core_flip = pl_rearmed_cbs.pl_vout_flip;
    pl_rearmed_cbs.pl_vout_flip = vout_flip;
    pl_rearmed_cbs.pl_vout_async = &FLIPS;
    pl_rearmed_cbs.fskip_next = skip_next;
}

// An update starts: the last present has returned, so the console reads none
// of the pictures. One with a notice over it stays, to be drawn again.
static void renderer_let_go(void) {
    pthread_mutex_lock(&g_fresh_lock);
    if (g_stands) {
        g_lent = NULL;
    }
    pthread_mutex_unlock(&g_fresh_lock);
}

// The newest whole picture becomes the one draw() shows.
static void renderer_take(void) {
    pthread_mutex_lock(&g_fresh_lock);
    if (g_fresh != NULL) {
        g_show = g_lent = g_fresh;
        g_fresh = g_next;
        g_next = NULL;
        g_stands = 0;
        g_shown++;
#ifdef PS1_SCRIPT
        ps1_script_took();
#endif
    }
    pthread_mutex_unlock(&g_fresh_lock);
}

// The picture to show is the console's: the one it has already, which stays
// where a draw gives none (moycart.c's present), or given to it at its own
// size. 0 where it is the screen's size, or is to be, and g_screen has it.
static int renderer_show(void) {
    if (!g_threaded) {
        return 0;
    }
    int said = moy_rg_save_said();
    if (g_stands && !said) {
        return 1;
    }
    pthread_mutex_lock(&g_fresh_lock);
    if (g_lent == NULL && g_busy != g_show) {
        g_lent = g_show;                // a notice over a picture let go and not yet written over
    }
    int ours = g_lent != NULL;
    pthread_mutex_unlock(&g_fresh_lock);
    if (!ours) {
        return 1;                       // the next picture has it
    }
    g_stands = !said;
    g_screen = g_show->px;
    if (g_show->w == W && g_show->h == H) {
        return 0;
    }
    if (!said) {
        if (moy_cart_blit565_sized(g_show->px, g_show->w, g_show->h, 0, 0, W, H)) {
            return 1;
        }
        __atomic_store_n(&g_wide, 0, __ATOMIC_RELAXED);
    }
    g_screen = g_show->screen;
    for (int y = 0; y < H; y++) {
        const uint16_t *src = g_show->px + (size_t)(y * g_show->h / H) * (size_t)g_show->w;
        for (int x = 0; x < W; x++) {
            g_screen[y * W + x] = src[x * g_show->w / W];
        }
    }
    return 0;
}
#else
static int video_threaded(const void *data) {
    (void)data;
    return 0;
}
#endif

// -- the sound: stereo at the core's rate in, mono at the stream's out ---------

#ifndef __wasm__
#include "longer.h"
#endif

static int16_t g_snd[SND_RING];
static uint32_t g_snd_n;
static uint32_t g_snd_phase;            // 16.16 of a source frame
static uint32_t g_snd_rate = 44100;

static size_t audio_batch(const int16_t *data, size_t frames) {
    uint32_t step = (uint32_t)(((uint64_t)g_snd_rate << 16) / SND_RATE);
    while ((g_snd_phase >> 16) < frames) {
        const int16_t *f = data + 2u * (g_snd_phase >> 16);
        if (g_snd_n < SND_RING) {
            g_snd[g_snd_n++] = (int16_t)(((int32_t)f[0] + f[1]) / 2);
        }
        g_snd_phase += step;
    }
    g_snd_phase -= (uint32_t)frames << 16;
    return frames;
}

static void audio_sample(int16_t left, int16_t right) {
    int16_t f[2] = {left, right};
    audio_batch(f, 1);
}

// -- the pad: a digital controller -------------------------------------------------

static void read_pad(void) {
    static const struct {
        int btn, id;
    } MAP[] = {
        {MOY_UP, RETRO_DEVICE_ID_JOYPAD_UP},       {MOY_DOWN, RETRO_DEVICE_ID_JOYPAD_DOWN},
        {MOY_LEFT, RETRO_DEVICE_ID_JOYPAD_LEFT},   {MOY_RIGHT, RETRO_DEVICE_ID_JOYPAD_RIGHT},
        {MOY_A, RETRO_DEVICE_ID_JOYPAD_A},         {MOY_B, RETRO_DEVICE_ID_JOYPAD_B},
        {MOY_X, RETRO_DEVICE_ID_JOYPAD_X},         {MOY_Y, RETRO_DEVICE_ID_JOYPAD_Y},
        {MOY_L, RETRO_DEVICE_ID_JOYPAD_L},         {MOY_R, RETRO_DEVICE_ID_JOYPAD_R},
        {MOY_SELECT, RETRO_DEVICE_ID_JOYPAD_SELECT}, {MOY_START, RETRO_DEVICE_ID_JOYPAD_START},
        {MOY_RUN, RETRO_DEVICE_ID_JOYPAD_START},
    };
    uint32_t pad = 0;
    for (size_t i = 0; i < sizeof MAP / sizeof MAP[0]; i++) {
        if (moy_btn(MAP[i].btn, 0)) {
            pad |= 1u << MAP[i].id;
        }
    }
    g_pad = pad;
}

static void input_poll(void) {
}

static int16_t input_state(unsigned port, unsigned device, unsigned index, unsigned id) {
    (void)index;
    if (port != 0 || (device & RETRO_DEVICE_MASK) != RETRO_DEVICE_JOYPAD || id > 15) {
        return 0;
    }
    return (int16_t)((g_pad >> id) & 1u);
}

// -- a disc's sheet: the opened .cue names its tracks' files, which the run
// reads from the Roms folder (the cart's `files:roms` grant, `Roms/`) --------

static int ends_with(const char *s, const char *ext) {
    size_t n = strlen(s), k = strlen(ext);
    return n >= k && strcasecmp(s + n - k, ext) == 0;
}

// The sheet's first FILE: its name, quoted or not, without its folder.
static int cue_first_file(const char *cue, char *out, size_t cap) {
    static char text[2048];
    int32_t got = moy_read(cue, (int32_t)strlen(cue), 0, text, sizeof text - 1);
    if (got <= 0) {
        return 0;
    }
    text[got] = 0;
    for (char *line = text; line && *line; line = strchr(line, '\n') ? strchr(line, '\n') + 1 : NULL) {
        while (*line == ' ' || *line == '\t') {
            line++;
        }
        if (strncasecmp(line, "FILE", 4) != 0) {
            continue;
        }
        char *a = line + 4, *b;
        while (*a == ' ') {
            a++;
        }
        if (*a == '"') {
            b = strchr(++a, '"');
        } else {
            for (b = a; *b && *b != ' ' && *b != '\r' && *b != '\n'; b++) {
            }
        }
        if (b == NULL || b == a) {
            return 0;
        }
        for (char *c = b; c > a; c--) {
            if (c[-1] == '/' || c[-1] == '\\') {
                a = c;
                break;
            }
        }
        size_t n = (size_t)(b - a);
        if (n >= cap) {
            return 0;
        }
        memcpy(out, a, n);
        out[n] = 0;
        return 1;
    }
    return 0;
}

// A .cue opened as `open.cue` names its track files by their names beside
// it, which the run does not hold: the disc goes in as its first track's
// file found anywhere under Roms/, from which the core takes the sheet of
// the same name beside it and the rest of its tracks.
static void cue_to_track(void) {
    char want[96], path[sizeof g_disc];
    if (!ends_with(g_disc, ".cue") || !cue_first_file(g_disc, want, sizeof want)) {
        return;
    }
    for (int32_t i = 0;; i++) {
        int32_t n = moy_list("Roms/", 5, i, path, sizeof path - 1);
        if (n <= 0) {
            return;
        }
        if (n >= (int32_t)sizeof path) {
            continue;
        }
        path[n] = 0;
        const char *base = strrchr(path, '/') + 1;
        if (strcasecmp(base, want) == 0) {
            memcpy(g_disc, path, (size_t)n + 1);
            return;
        }
    }
}

// -- the core's stack ----------------------------------------------------------------
//
// A game's thread has less stack than the core's disc loading takes, so on
// the P4 the core runs on one of the module's own data, which its block's
// window holds (moy_umode.h). Its low end is checked after every call: run
// past, the module's data below it is no longer to be trusted.
#ifdef RV32REC
#define STACK_WORDS (64u * 1024u / 4u)
#define STACK_FENCE 64u
#define STACK_FILL 0x5AC35AC3u
static uint32_t g_stack[STACK_WORDS] __attribute__((aligned(16)));

__attribute__((naked, __noinline__)) static void run_on(void (*fn)(void), void *top) {
    __asm__ volatile("addi sp, sp, -16\n sw ra, 12(sp)\n sw s0, 8(sp)\n mv s0, sp\n"
                     "mv sp, a1\n jalr a0\n"
                     "mv sp, s0\n lw s0, 8(sp)\n lw ra, 12(sp)\n addi sp, sp, 16\n ret");
}

static void core_call(void (*fn)(void)) {
    if (g_stack[0] != STACK_FILL) {
        for (size_t i = 0; i < STACK_WORDS; i++) {
            g_stack[i] = STACK_FILL;
        }
    }
    run_on(fn, g_stack + STACK_WORDS);
    for (size_t i = 0; i < STACK_FENCE; i++) {
        if (g_stack[i] != STACK_FILL) {
            fprintf(stderr, "ps1: the core ran past its stack\n");
            abort();
        }
    }
}
#else
static void core_call(void (*fn)(void)) {
    fn();
}
#endif

// -- the cart's hooks ---------------------------------------------------------------

#ifdef __wasm__
_Noreturn void moy_rg_halt(int32_t code) {
    fprintf(stderr, "ps1: the core ended (%d)\n", (int)code);
    __builtin_trap();
}
#endif

// A disc is several files (a sheet and its tracks), all a match reads too;
// its memory card is not one of them (moy_rg_save.c opens none in a match).
int moy_rg_readable(const char *name) {
    (void)name;
    return 1;
}

static void start(void) {
    // The file the console opened the cart with, `open.<ext>`
    // (runtime/system/cart_modules.py); the cart's own `rom.<ext>` where
    // none (a run of the module as the cart's main).
    int32_t n = moy_list("open.", 5, 0, g_disc, sizeof(g_disc) - 1);
    if (n <= 0 || n >= (int32_t)sizeof(g_disc)) {
        n = moy_list("rom.", 4, 0, g_disc, sizeof(g_disc) - 1);
    }
    g_disc[n > 0 && n < (int32_t)sizeof(g_disc) ? n : (int32_t)strlen(g_disc)] = 0;
    cue_to_track();
#ifdef MOY_RG_WINDOW
    size_t more = (RV32REC_CODE_KB - RV32REC_CODE_LEAST_KB) * 1024u;
    moy_rg_window(PS1_WINDOW_KB * 1024u, RV32REC_CODE_LEAST_KB * 1024u + (beyond() < more ? 0 : more) + 256u);
#endif
    psxMapHook = map;
    psxUnmapHook = unmap;
    retro_set_environment(environment);
    retro_set_video_refresh(video);
    retro_set_audio_sample(audio_sample);
    retro_set_audio_sample_batch(audio_batch);
    retro_set_input_poll(input_poll);
    retro_set_input_state(input_state);
    retro_init();
#ifndef __wasm__
    renderer_start();
#endif
    struct retro_game_info game = {g_disc, NULL, 0, NULL};
    g_ready = retro_load_game(&game);
    if (!g_ready) {
        fprintf(stderr, "ps1: %s did not load\n", g_disc);
        return;
    }
    // Memory card 1 (moy_rg.h, THE SAVE), which the core leaves to its
    // frontend: one card a disc.
    moy_rg_save_t save = {retro_get_memory_data(RETRO_MEMORY_SAVE_RAM),
                          (uint32_t)retro_get_memory_size(RETRO_MEMORY_SAVE_RAM), NULL, 0, NULL};
    moy_rg_save_open(g_disc, &save);
    retro_set_controller_port_device(0, RETRO_DEVICE_JOYPAD);
    struct retro_system_av_info av;
    retro_get_system_av_info(&av);
    g_snd_rate = (uint32_t)av.timing.sample_rate;
}

uint32_t moy_rg_state(void) {
    return moy_rg_ram(retro_get_memory_data(RETRO_MEMORY_SYSTEM_RAM),
                      retro_get_memory_size(RETRO_MEMORY_SYSTEM_RAM));
}

#ifndef __wasm__
static void ahead_here(void);
#endif

static void start_in_room(void) {
    if (!moy_rg_start(start)) {
        g_ready = 0;
    }
}

void init(void) {
    core_call(start_in_room);
#if !defined __wasm__ && !defined PS1_FLIPS
    if (g_ready && g_threaded) {
        ahead_here();
    }
#endif
}

// Emulated against shown, a line a minute of full-speed play (`dmesg`).
static void run_line(int n, float dt) {
    g_emulated += (uint32_t)n;
    g_secs += dt;
    if (g_emulated >= STATS_FRAMES) {
        fprintf(stderr, "ps1: %u frames, %u drawn in %u ms\n", (unsigned)g_emulated, (unsigned)g_shown,
                (unsigned)(g_secs * 1000.0f));
        g_emulated = g_shown = 0;
        g_secs = 0;
    }
}

static int g_batch;                     // the frames this update runs, with no thread

static void frames(void) {
    for (int i = 0; i < g_batch; i++) {
        if (g_behind != NULL) {
            g_behind(true, 50, i + 1 < g_batch);
        }
        retro_run();
        moy_rg_save_frame();
    }
}

static void sound(void) {
    if (g_snd_n > 0) {
        moy_snd(g_snd, (int32_t)g_snd_n);
        g_snd_n = 0;
    }
}

#ifndef __wasm__
// THE EMULATOR AND THE CONSOLE (ahead.h). The console's frames have a thread
// of their own, which asks for the game's and does not wait for them, so each
// picture is shown as the renderer's has drawn it and the emulator waits for
// neither.
static int may_ask(void) { return 1; }  // the renderer keeps its own count (skip_next)
static void sound_kept_up(void);

static void play(int shown) {
    (void)shown;                        // a frame's; the core's is the picture's (skip_next)
#ifdef PS1_SCRIPT
    read_pad();                         // of this frame's presses
#endif
    g_batch = 1;
    core_call(frames);
    sound_kept_up();
}

#define AHEAD_HERE
#include "ahead.h"

// The emulator is late: it owes the most it may but for one.
static int late(void) {
    return g_due - g_ran >= AHEAD_OWED - 1;
}

// A frame's sound, made longer (longer.h) while a late emulator leaves the
// console's stream under STREAM_KEPT samples.
#define STREAM_KEPT (SND_RATE * 40 / 1000)
static void sound_kept_up(void) {
    static int32_t depth;
    int32_t room = moy_snd(g_snd, 0);
    depth = depth > room ? depth : room;
    static int16_t out[SND_RING + LONGER_MOST];
    g_snd_n = (uint32_t)longer(out, g_snd, (int)g_snd_n, late() && depth - room < STREAM_KEPT);
    if (g_snd_n > 0) {
        moy_snd(out, (int32_t)g_snd_n);
        g_snd_n = 0;
    }
}

// The core asks as a game starts a picture whether to skip it: where the
// renderer has two to draw, which the emulator would wait for, and a frame is
// owed beyond the one that runs. How many are owed says no more than that: a
// console's update brings as many as it took, and those past AHEAD_OWED are
// lost. Never two in a row, so a game moves in steps of a picture or two.
static int skip_next(void) {
    static int skipped;
    if (!g_ahead) {
        return pl_rearmed_cbs.fskip_force;
    }
    skipped = !skipped && g_due - g_ran > 1 && gpu_async_flips_owed(&gpu) > 1;
    return skipped;
}
#endif

void update(float dt) {
    moy_rg_update();
    if (!g_ready) {
        return;
    }
#ifndef __wasm__
#ifdef PS1_SCRIPT
    if (!g_ahead)                       // else as each frame starts (play)
#endif
#endif
    read_pad();
    moy_rg_stand();
#ifndef __wasm__
    if (g_ahead) {
        renderer_let_go();
        run_line(ahead_run(dt, 60), dt);
        picture_wait();
        renderer_take();
        return;
    }
#endif
    int n = moy_rg_frames(dt, 60);
#ifdef PS1_FLIPS                        // a check build (ps1_script.c):
    n = 1;                              // a frame an update, every one drawn
#endif
    g_batch = n;
#ifndef __wasm__
    renderer_let_go();
#endif
    core_call(frames);
#ifndef __wasm__
    if (g_threaded) {
        renderer_take();
    } else
#endif
    if (g_frame != NULL) {
        stretch(g_screen);
    }
    run_line(n, dt);
    sound();
}

void draw(void) {
    if (moy_rg_room_draw()) {
        return;
    }
    if (!g_ready) {
        moy_cls(0);
        moy_print("This disc did not load.", 23, 4, 4, 8);
        return;
    }
#ifndef __wasm__
    if (renderer_show()) {
        return;
    }
#endif
    moy_blit565(g_screen);
    moy_rg_save_draw();
}
