// The Mega Drive module's second thread: a drawn frame's lines, and the FM
// chip's sound, on the core the emulator is not on.
//
// WHAT A GAME CAN READ STAYS. The emulator owns every state a game sees. A
// line is a record of the video registers its hblank found, and is drawn
// from it and the drawer's own video memory, to which each byte the emulator
// writes to its own comes in a list (gen_vram_write): a line has the count
// of those before it, so it is the same whenever it is drawn. The FM chip is
// two: the emulator's has every write and runs its timers and its busy flag
// at the emulated time, which is all a game reads of it, and a second one,
// here, takes the same writes in the same order with the samples between
// them counted, and makes the sound. So neither the game nor the sound
// knows which thread did what, or when, and a match stays in step.
//
// ONE AT A TIME, IN ORDER. A line's sprites leave a word for the next line's
// and an FM sample is made of the last, so each of the two is done by one
// thread at once, under its lock, and a thread that must wait for work does
// it itself where the other is not at it. With the thread kept off its core
// by the console's tasks, or with none, the emulator does it all.
//
// NO WORD HAS TWO WRITERS. A module's data on an S3 is in PSRAM, where the
// chip's compare-and-set, which every atomic exchange and add there is made
// of, is not atomic between its cores: an unlock beside a failed try was
// lost, and the emulator waited for ever on a lock nobody held. So a lock is
// a flag of each thread's own, and a count of what is left two counts, one
// each thread's (GCC is told below to refuse the rest).
//
// The thread sleeps with nothing to do, and is woken for WAKE_LINES lines or
// WAKE_SAMPLES samples, so the core it runs on is the console's whenever it
// is idle.
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "gen_beside.h"
#ifndef __wasm__
#include <pthread.h>

#include "bell.h"
#endif

#pragma GCC poison __atomic_exchange_n __atomic_compare_exchange_n __atomic_test_and_set
#pragma GCC poison __atomic_add_fetch __atomic_sub_fetch __atomic_fetch_add __atomic_fetch_sub

#ifdef GEN_PROF
#define P_WAIT 7
int gen_prof(int part);                 // gen.c: a --prof build's timer
#else
#define gen_prof(part) 0
#endif

static int g_thread;                    // there is a second thread

enum { EMULATOR, BESIDE };              // who asks
typedef struct {
    uint32_t in[2];
} lock_t;

// Each says it is in before it looks for the other, so never both are; both
// may be refused, and each comes back.
static int try_lock(lock_t *lock, int me) {
    __atomic_store_n(&lock->in[me], 1, __ATOMIC_SEQ_CST);
    if (__atomic_load_n(&lock->in[!me], __ATOMIC_SEQ_CST)) {
        __atomic_store_n(&lock->in[me], 0, __ATOMIC_RELEASE);
        return 0;
    }
    return 1;
}

static void unlock(lock_t *lock, int me) {
    __atomic_store_n(&lock->in[me], 0, __ATOMIC_RELEASE);
}

// -- the thread's sleep: a mutex held empty, whose unlock is its wake (the
// SDK has no condition variable, and its mutex any thread may give) --------
#ifndef __wasm__
static uint32_t g_sleeps, g_wakes;      // the sleeps the thread has said, and the emulator's wakes
static pthread_mutex_t g_wake = PTHREAD_MUTEX_INITIALIZER;

static void wake(void) {
    if (g_thread && __atomic_load_n(&g_sleeps, __ATOMIC_SEQ_CST) != g_wakes) {
        g_wakes++;
        pthread_mutex_unlock(&g_wake);
    }
}
#else
static void wake(void) {
}
#endif

// -- the lines ----------------------------------------------------------------
#define LINES 256                       // over a frame's 240
#define WAKE_LINES 8
static gen_line_t *g_line;
static gen_regs_t *g_regs;              // LINES + 1, so one is written again once no line behind has it
uint32_t g_gen_lines_given, g_gen_lines_drawn;     // the emulator's count, and the drawer's under the lock
static lock_t g_drawing;
static VDP *g_drawer;                   // the drawer's chip, under the lock: its memory and its sprites
#define WRITES 16384                    // over what a frame's blank can write
#define WAKE_WRITES 2048
#define TABLE 0x10000u                  // a place past the memory's: the chip's own copy of the sprite table
static uint32_t *g_write;               // a place << 8 | its byte
static uint32_t g_writes, g_writes_look;    // the emulator's: a count, and the one to look at the drawer's at
static uint32_t g_writes_out, g_written;    // the count as others may know it, and the drawer's under the lock
static uint32_t g_pictures;             // those whose lines are drawn, under the lock
#ifndef __wasm__
static bell_t g_picture;                // rung under the lock, so by one at a time
#endif

static void writes_do(uint32_t to) {
    VDP_State *s = &g_drawer->state;
    uint32_t at = g_written;
    for (; at != to; at++) {
        uint32_t w = g_write[at % WRITES], where = w >> 8;
        if (where < TABLE) {
            s->vram[where] = (uint8_t)w;
        } else {
            s->sprite_table_cache[(where - TABLE) / 8u][where & 3u] = (uint8_t)w;
        }
    }
    __atomic_store_n(&g_written, at, __ATOMIC_SEQ_CST);
}

static void line_do(const gen_line_t *line) {
    if (!line->end) {
        writes_do(line->writes);
        gen_line_sprites(g_drawer, line);
        gen_line_draw(g_drawer, line);
        return;
    }
    __atomic_store_n(&g_pictures, g_pictures + 1, __ATOMIC_SEQ_CST);
#ifndef __wasm__
    bell_ring(&g_picture);
#endif
}

// Draws the first line nobody has, where there is one and nobody is at it.
static int line_draw(int me) {
    int did = 0;
    if (gen_lines_behind() != 0 && try_lock(&g_drawing, me)) {
        if (gen_lines_behind() != 0) {
            line_do(&g_line[g_gen_lines_drawn % LINES]);
            __atomic_store_n(&g_gen_lines_drawn, g_gen_lines_drawn + 1, __ATOMIC_SEQ_CST);
            did = 1;
        }
        unlock(&g_drawing, me);
    }
    return did;
}

// Where no line waits, the writes made so far, which a line given meanwhile
// has before it too: a stretch with none drawn would fill the list.
static int writes_catch_up(int me, int32_t least) {
    uint32_t to = __atomic_load_n(&g_writes_out, __ATOMIC_SEQ_CST);
    int did = 0;
    if ((int32_t)(to - __atomic_load_n(&g_written, __ATOMIC_SEQ_CST)) >= least && gen_lines_behind() == 0 &&
        try_lock(&g_drawing, me)) {
        if (gen_lines_behind() == 0 && (int32_t)(to - g_written) > 0) {
            writes_do(to);
            did = 1;
        }
        unlock(&g_drawing, me);
    }
    return did;
}

VDP *gen_lines_settle(void) {
    while (gen_lines_behind() != 0) {
        line_draw(EMULATOR);
    }
    return g_drawer;
}

gen_line_t *gen_line_next(void) {
    while (gen_lines_behind() >= LINES) {
        line_draw(EMULATOR);
    }
    gen_line_t *line = &g_line[g_gen_lines_given % LINES];
    line->end = 0;
    line->writes = g_writes;
    return line;
}

gen_regs_t *gen_regs_next(void) {
    static unsigned at;
    at = at < LINES ? at + 1 : 0;
    return &g_regs[at];
}

void gen_line_give(void) {
    __atomic_store_n(&g_gen_lines_given, g_gen_lines_given + 1, __ATOMIC_SEQ_CST);
    if (!g_thread) {
        gen_lines_settle();
    } else if (gen_lines_behind() >= WAKE_LINES) {
        wake();
    }
}

void gen_picture_end(void) {
    gen_line_next()->end = 1;
    gen_line_give();
    wake();
}

uint32_t gen_pictures(void) {
    return __atomic_load_n(&g_pictures, __ATOMIC_SEQ_CST);
}

void gen_picture_await(uint32_t seen) {
#ifndef __wasm__
    while (gen_pictures() == seen) {
        bell_say(&g_picture);
        if (gen_pictures() == seen) {
            bell_sleep(&g_picture);
        }
    }
#else
    (void)seen;                         // drawn as they are given
#endif
}

// The core's, at each byte it writes to video memory or to its copy of the
// sprite table (clownmdemu.patch). The emulator looks at how far the drawer
// is once in WAKE_WRITES, and waits for it where the list has no more room.
static void writes_look(void) {
    __atomic_store_n(&g_writes_out, g_writes, __ATOMIC_SEQ_CST);
    if (g_thread) {
        wake();
    } else {
        writes_catch_up(EMULATOR, 1);
    }
    if (g_writes - __atomic_load_n(&g_written, __ATOMIC_SEQ_CST) > WRITES - WAKE_WRITES) {
        int was = gen_prof(P_WAIT);
        while (g_writes - __atomic_load_n(&g_written, __ATOMIC_SEQ_CST) > WRITES - WAKE_WRITES) {
            if (!line_draw(EMULATOR)) {
                writes_catch_up(EMULATOR, 1);
            }
        }
        (void)gen_prof(was);
    }
    g_writes_look = g_writes + WAKE_WRITES;
}

void gen_vram_write(uint32_t where, uint32_t value) {
    if (g_drawer == NULL) {
        return;                         // the core's own start: the drawer's begins as it leaves it
    }
    if (g_writes == g_writes_look) {
        writes_look();
    }
    g_write[g_writes++ % WRITES] = where << 8 | (value & 0xFFu);
}

// -- the FM chip ----------------------------------------------------------------
//
// A ring of what the second chip is to do: a kind in the low two bits, then
// the samples to make, a WAKE_SAMPLES and an instruction's at the most, or the
// port and byte written.
enum { DO_RUN, DO_ADDRESS, DO_DATA, DO_RESET };
#define DOS 8192
#define WAKE_SAMPLES 128
#define TRAIL_MAX 1776                  // the samples an update may leave to make: two frames' worth
static uint16_t *g_do;
static uint32_t g_asked, g_done;        // counts: the emulator's, and the maker's
static lock_t g_making;
static uint32_t g_unasked;              // the samples run since the last asked for
static uint32_t g_since;                // and those asked for since a wake
static uint32_t g_wanted, g_made;       // samples: asked for, the emulator's count, and made, the maker's
static uint32_t g_left;                 // the maker's: what is left of the run it is in
static FM g_fm;                         // the second chip

static uint32_t owed(void) {
    return __atomic_load_n(&g_wanted, __ATOMIC_SEQ_CST) - __atomic_load_n(&g_made, __ATOMIC_SEQ_CST);
}

// Makes a run of samples, where nobody is at it and at least `least` are
// owed. A byte played through the chip's sixth channel, which a game's
// driver writes every few samples, is the one write that changes nothing
// else, so a run goes on over it, the bytes beside it.
static int fm_make(int me, uint32_t least) {
    if (owed() < least || !try_lock(&g_making, me)) {
        return 0;
    }
    static uint16_t dac[GEN_FM_RUN];
    static cc_s16l out[GEN_FM_RUN * 2];
    uint32_t done = __atomic_load_n(&g_done, __ATOMIC_RELAXED), asked = __atomic_load_n(&g_asked, __ATOMIC_ACQUIRE);
    uint32_t from = done, n = 0;
    while (done != asked && n < GEN_FM_RUN) {
        uint32_t what = g_do[done % DOS], value = what >> 2;
        if ((what & 3u) == DO_RUN) {
            g_left = g_left != 0 ? g_left : value;
            uint32_t some = g_left < GEN_FM_RUN - n ? g_left : GEN_FM_RUN - n;
            for (uint32_t i = 0; i < some; i++) {
                dac[n++] = (uint16_t)g_fm.state.dac_sample;
            }
            g_left -= some;
            if (g_left != 0) {
                break;
            }
        } else if ((what & 3u) == DO_ADDRESS) {
            FM_DoAddress(&g_fm, value >> 8, value & 0xFFu);
        } else if ((what & 3u) == DO_DATA && (n == 0 || (g_fm.state.port == 0 && g_fm.state.address == 0x2A))) {
            FM_DoData(&g_fm, (cc_u8f)value);
        } else if (n == 0) {
            FM_Initialise(&g_fm);
        } else {
            break;                      // what it does comes after these samples
        }
        done++;
    }
    if (n != 0) {
        memset(out, 0, n * 2 * sizeof out[0]);
        gen_fm_samples(&g_fm, out, n, dac);
        gen_fm_made(out, n);
        __atomic_store_n(&g_made, g_made + n, __ATOMIC_SEQ_CST);
    }
    int did = n != 0 || done != from;
    __atomic_store_n(&g_done, done, __ATOMIC_RELEASE);
    unlock(&g_making, me);
    return did;
}

static void ask(uint32_t what) {
    while (g_asked - __atomic_load_n(&g_done, __ATOMIC_ACQUIRE) >= DOS) {
        wake();
        fm_make(EMULATOR, 0);
    }
    g_do[g_asked % DOS] = (uint16_t)what;
    __atomic_store_n(&g_asked, g_asked + 1, __ATOMIC_RELEASE);
}

static void ask_run(void) {
    if (g_unasked != 0) {
        __atomic_store_n(&g_wanted, g_wanted + g_unasked, __ATOMIC_SEQ_CST);
        ask(g_unasked << 2 | DO_RUN);
        g_since += g_unasked;
        g_unasked = 0;
        if (g_since >= WAKE_SAMPLES) {
            g_since = 0;
            wake();
        }
    }
}

// What FM_OutputSamples does to the chip that a game can read: each timer
// counts a sample, and one that ends sets its flag and starts again.
void gen_fm_run(FM *fm, uint32_t n) {
    for (unsigned t = 0; t < CC_COUNT_OF(fm->state.timers); t++) {
        FM_Timer *timer = &fm->state.timers[t];
        uint32_t left = n;
        while (left >= timer->counter) {        // a counter is never 0: 1 at its shortest
            left -= timer->counter;
            fm->state.status |= timer->enabled ? 1u << t : 0;
            timer->counter = timer->value;
        }
        timer->counter -= left;
    }
    g_unasked += n;
    if (g_unasked >= WAKE_SAMPLES) {
        ask_run();
    }
}

void gen_fm_flush(int all) {
    ask_run();
    wake();
    uint32_t most = all || !g_thread ? 0 : TRAIL_MAX;
    while (owed() > most) {
        fm_make(EMULATOR, 1);
    }
}

// The core's writes to its chip (gen_core.c), which the second chip owes.
void gen_fm_address(FM *fm, cc_u8f port, cc_u8f address) {
    ask_run();
    ask((uint32_t)(port << 8 | (address & 0xFFu)) << 2 | DO_ADDRESS);
    FM_DoAddress(fm, port, address);
}

void gen_fm_data(FM *fm, cc_u8f data) {
    ask_run();
    ask((uint32_t)(data & 0xFFu) << 2 | DO_DATA);
    FM_DoData(fm, data);
}

void gen_fm_reset(FM *fm) {
    if (g_do != NULL) {                 // not the console's own start, which is before ours
        ask_run();
        ask(DO_RESET);
    }
    FM_Initialise(fm);
}

// -- the thread -------------------------------------------------------------------
#ifdef GEN_PROF
#include <time.h>
static int64_t g_slept, g_slept_from;   // microseconds; since when, or 0

static int64_t clock_us(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000000 + t.tv_nsec / 1000;
}

int64_t gen_beside_awake(int64_t now) {
    return g_thread ? now - g_slept - (g_slept_from != 0 ? now - g_slept_from : 0) : 0;
}
#define SLEEP_FROM() (g_slept_from = clock_us())
#define SLEEP_TO() (g_slept += clock_us() - g_slept_from, g_slept_from = 0)
#else
#define SLEEP_FROM() ((void)0)
#define SLEEP_TO() ((void)0)
#endif

#ifndef __wasm__
// Work nobody is at: what the emulator does itself is not waited for here,
// where that would be a spin on the console's core.
static int there_is_work(void) {
    uint32_t writes = __atomic_load_n(&g_writes_out, __ATOMIC_SEQ_CST) - __atomic_load_n(&g_written, __ATOMIC_SEQ_CST);
    return ((gen_lines_behind() != 0 || (int32_t)writes >= WAKE_WRITES) &&
            !__atomic_load_n(&g_drawing.in[EMULATOR], __ATOMIC_SEQ_CST)) ||
           (owed() >= GEN_FM_RUN && !__atomic_load_n(&g_making.in[EMULATOR], __ATOMIC_SEQ_CST));
}

// The lines first, the emulator waiting on them. A wake is given once for
// each sleep the thread says, and taken before it says another, so the mutex
// is never unlocked twice; one that finds work after all does it with its
// sleep said, and a wake given meanwhile ends that sleep as it begins. One
// missed (the thread saw no work as the emulator saw it awake) is the next
// one's.
static void *beside(void *arg) {
    (void)arg;
    int said = 0;
    for (;;) {
        while (line_draw(BESIDE) || writes_catch_up(BESIDE, WAKE_WRITES) || fm_make(BESIDE, GEN_FM_RUN)) {
        }
        if (!said) {
            said = 1;
            __atomic_store_n(&g_sleeps, g_sleeps + 1, __ATOMIC_SEQ_CST);
        }
        if (!there_is_work()) {
            SLEEP_FROM();
            pthread_mutex_lock(&g_wake);
            SLEEP_TO();
            said = 0;
        }
    }
    return NULL;
}
#endif

int gen_beside_help(void) {
    return line_draw(EMULATOR) || fm_make(EMULATOR, GEN_FM_RUN);
}

int gen_beside_start(ClownMDEmu *emu) {
    g_line = calloc(LINES, sizeof *g_line);
    g_regs = calloc(LINES + 1, sizeof *g_regs);
    g_do = calloc(DOS, sizeof *g_do);
    g_write = calloc(WRITES, sizeof *g_write);
    VDP *drawer = malloc(sizeof *drawer);
    if (g_line == NULL || g_regs == NULL || g_do == NULL || g_write == NULL || drawer == NULL) {
        return 0;
    }
    *drawer = emu->vdp;
    g_drawer = drawer;
    g_fm = emu->fm;
#if !defined __wasm__ && !defined GEN_PLAIN_BESIDE
    pthread_t thread;
    bell_init(&g_picture);
    pthread_mutex_lock(&g_wake);
    if (pthread_create(&thread, NULL, beside, NULL) == 0) {
        pthread_detach(thread);
        g_thread = 1;
    }
#endif
    return 1;
}
