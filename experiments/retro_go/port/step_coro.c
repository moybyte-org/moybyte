// The step in wasm (moy_rg.h): a cart's module has one thread (moy-spec's
// profile has none to make), so Retro-Go's threads are coroutines, switched
// inside the module by Binaryen's Asyncify (build.py runs wasm-opt --asyncify,
// which answers the module's own asyncify.* imports). Each runs on a C stack
// of its own; a yield unwinds it to the scheduler and a resume rewinds it.
//
// A thread yields where a thread would wait: SDL_Delay, a mutex another holds,
// SDL_PumpEvents; the emulator's frame boundary (step_boundary) parks it
// until the next update. step_frame() runs rounds of every
// thread until the emulator parks again, then two more so Retro-Go's other
// tasks (its display's menus, its monitor) have their turns.
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "SDL2/SDL.h"
#include "moy_rg.h"

#define IMPORT(n) __attribute__((import_module("asyncify"), import_name(#n)))
IMPORT(start_unwind) void asyncify_start_unwind(void *data);
IMPORT(stop_unwind) void asyncify_stop_unwind(void);
IMPORT(start_rewind) void asyncify_start_rewind(void *data);
IMPORT(stop_rewind) void asyncify_stop_rewind(void);

uint32_t moy_rg_get_sp(void);           // port/sp.s: the C stack pointer
void moy_rg_set_sp(uint32_t sp);

#define THREADS 8
#define EMU 0                           // the emulator's thread, made by step_start
#define EMU_STACK (128u * 1024u)
#define STACK (32u * 1024u)
#define SAVE (16u * 1024u)              // Asyncify's record of a yielded thread's calls
#define ROUNDS 256                      // a frame's bound, in rounds of every thread
#define AFTER 2                         // rounds after the emulator parks

typedef struct {
    uint32_t cur, end;                  // Asyncify's data: its next byte and its end
} save_t;

struct SDL_Thread {
    SDL_ThreadFunction fn;
    void *data;
    uint8_t *stack, *save_buf;
    save_t save;
    uint32_t sp;
    int used, started, done;
};

struct SDL_mutex {
    int held;
};

static struct SDL_Thread g_th[THREADS];
static int g_cur = -1;                  // the running thread, -1 the cart's hooks
static int g_unwinding, g_rewinding;
static uint32_t g_tick, g_parked;       // updates given; the tick the emulator parked at
static int g_emu_up;

// Out of line: Asyncify leaves the function that calls start_unwind as it is
// (the runtime's bottom), so a loop around a yield inlined into it would spin.
__attribute__((noinline)) static void yield(void) {
    if (g_rewinding) {
        asyncify_stop_rewind();
        g_rewinding = 0;
        return;
    }
    g_unwinding = 1;
    asyncify_start_unwind(&g_th[g_cur].save);
}

static void entry(void) {
    struct SDL_Thread *t = &g_th[g_cur];
    t->fn(t->data);
}

// The scheduler is never instrumented (build.py's asyncify-removelist): an
// unwind stops here, where it was resumed.
__attribute__((noinline)) void moy_rg_resume(int i) {
    struct SDL_Thread *t = &g_th[i];
    uint32_t hooks_sp = moy_rg_get_sp();
    g_cur = i;
    moy_rg_set_sp(t->sp);
    if (t->started) {
        g_rewinding = 1;
        asyncify_start_rewind(&t->save);
    }
    t->started = 1;
    entry();
    if (g_unwinding) {
        asyncify_stop_unwind();
        g_unwinding = 0;
        t->sp = moy_rg_get_sp();
    } else {
        t->done = 1;
    }
    moy_rg_set_sp(hooks_sp);
    g_cur = -1;
}

static struct SDL_Thread *make(SDL_ThreadFunction fn, void *data, uint32_t stack) {
    for (int i = 0; i < THREADS; i++) {
        struct SDL_Thread *t = &g_th[i];
        if (t->used) {
            continue;
        }
        t->stack = malloc(stack);
        t->save_buf = malloc(SAVE);
        if (t->stack == NULL || t->save_buf == NULL) {
            free(t->stack);
            free(t->save_buf);
            return NULL;
        }
        t->fn = fn;
        t->data = data;
        t->save = (save_t){(uint32_t)(uintptr_t)t->save_buf,
                           (uint32_t)(uintptr_t)(t->save_buf + SAVE)};
        t->sp = (uint32_t)(uintptr_t)(t->stack + stack) & ~15u;
        t->used = 1;
        t->started = t->done = 0;
        return t;
    }
    return NULL;
}

SDL_Thread *SDL_CreateThread(SDL_ThreadFunction fn, const char *name, void *data) {
    (void)name;
    return make(fn, data, STACK);
}

void SDL_DetachThread(SDL_Thread *thread) {
    (void)thread;
}

SDL_threadID SDL_ThreadID(void) {
    return (SDL_threadID)(g_cur + 1);
}

SDL_mutex *SDL_CreateMutex(void) {
    return calloc(1, sizeof(SDL_mutex));
}

void SDL_DestroyMutex(SDL_mutex *mutex) {
    free(mutex);
}

int SDL_LockMutex(SDL_mutex *mutex) {
    while (mutex->held && g_cur >= 0) {
        yield();
    }
    mutex->held = 1;
    return 0;
}

int SDL_UnlockMutex(SDL_mutex *mutex) {
    mutex->held = 0;
    return 0;
}

// A delay yields until the console's clock has passed it, at least once.
// The emulator's thread yields once and goes on: the console paces it, and
// a wait on the cart's clock would make the frames an update runs depend on
// that clock (moy_rg.h). Another thread waits the delay out.
void SDL_Delay(Uint32 ms) {
    if (g_cur < 0) {
        return;
    }
    if (g_cur == EMU) {
        yield();
        return;
    }
    Uint64 until = SDL_GetPerformanceCounter() + (Uint64)ms * 1000u;
    do {
        yield();
    } while (SDL_GetPerformanceCounter() < until);
}

// Retro-Go's yields, on any thread: the others' turns.
void SDL_PumpEvents(void) {
    if (g_cur >= 0) {
        yield();
    }
}

// The emulator's frame boundary: parked until the next update.
void step_boundary(void) {
    if (g_cur != EMU) {
        return;
    }
    moy_rg_frame();
    g_parked = g_tick;
    while (g_parked == g_tick) {
        yield();
    }
}

void step_lock(void) {
}

void step_unlock(void) {
}

static int emu_main(void *arg) {
    (void)arg;
    moy_rg_main();
    return 0;
}

__attribute__((noinline)) static void step_frame(void);

// The emulator booted to its first frame boundary here, as a chip's thread
// boots beside the console, so an update's `n` frames are `n` emulated ones
// on every target.
void step_start(void) {
    g_parked = g_tick = 1;
    g_emu_up = make(emu_main, NULL, EMU_STACK) == &g_th[EMU];
    step_frame();
}

__attribute__((noinline)) static void step_frame(void) {
    if (!g_emu_up) {
        return;
    }
    g_tick++;
    int after = -1;
    for (int round = 0; round < ROUNDS && after < AFTER; round++) {
        for (int i = 0; i < THREADS; i++) {
            struct SDL_Thread *t = &g_th[i];
            if (t->used && !t->done && !(i == EMU && t->started && g_parked == g_tick)) {
                moy_rg_resume(i);
            }
        }
        if (after >= 0 || (g_parked == g_tick && g_th[EMU].started)) {
            after++;
        }
    }
}

static int g_left;                      // frames of the update after this one

int moy_rg_draws(void) {
    return g_left == 0;
}

void step_frames(int n) {
    if (g_emu_up && n > 0) {
        moy_rg_sample();
    }
    for (int i = 0; i < n; i++) {
        g_left = n - 1 - i;
        step_frame();
    }
}
