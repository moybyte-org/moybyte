// The step on a chip (moy_rg.h): Retro-Go's threads are pthreads, and the
// emulator's thread runs an update's frames a batch ahead: every frame
// boundary it reaches (step_boundary) ends a frame, the batch's last
// waiting for the next update, and an update takes the batch that ended and
// lets the next run. So the console
// paces the emulator and a paused cart pauses it, and the next frame is
// emulated (on a lane, the other core) while the console draws and flushes
// this one, where a lockstep had the console wait out each frame.
#include <pthread.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>

#include "SDL2/SDL.h"
#include "moy_rg.h"


struct SDL_Thread {
    pthread_t t;
};

struct SDL_mutex {
    pthread_mutex_t m;
};

typedef struct {
    SDL_ThreadFunction fn;
    void *data;
} start_t;

static void *thread_start(void *arg) {
    start_t s = *(start_t *)arg;
    free(arg);
    s.fn(s.data);
    return NULL;
}

SDL_Thread *SDL_CreateThread(SDL_ThreadFunction fn, const char *name, void *data) {
    (void)name;
    SDL_Thread *t = malloc(sizeof(*t));
    start_t *s = malloc(sizeof(*s));
    if (t == NULL || s == NULL) {
        free(t);
        free(s);
        return NULL;
    }
    *s = (start_t){fn, data};
    if (pthread_create(&t->t, NULL, thread_start, s) != 0) {
        free(t);
        free(s);
        return NULL;
    }
    return t;
}

void SDL_DetachThread(SDL_Thread *thread) {
    if (thread != NULL) {
        pthread_detach(thread->t);
        free(thread);
    }
}

SDL_threadID SDL_ThreadID(void) {
    return (SDL_threadID)pthread_self();
}

SDL_mutex *SDL_CreateMutex(void) {
    SDL_mutex *m = malloc(sizeof(*m));
    if (m != NULL) {
        pthread_mutex_init(&m->m, NULL);
    }
    return m;
}

void SDL_DestroyMutex(SDL_mutex *mutex) {
    if (mutex != NULL) {
        pthread_mutex_destroy(&mutex->m);
        free(mutex);
    }
}

int SDL_LockMutex(SDL_mutex *mutex) {
    return pthread_mutex_lock(&mutex->m);
}

int SDL_UnlockMutex(SDL_mutex *mutex) {
    return pthread_mutex_unlock(&mutex->m);
}

void SDL_Delay(Uint32 ms) {
    usleep(ms * 1000u);
}

// The SDK has no condition variables; its mutex is a binary semaphore any
// thread may give (moycart.c's par lanes), so g_go, held empty, is the
// emulator's wait for its next frame, and g_done, held empty, the update's
// wait for the frame before to end. Both block: a board's sleep is whole
// scheduler ticks (moy_os.c's moy_os_doze). g_lock guards what the frame
// hands the cart's hooks (moy_sdl.c).
static pthread_mutex_t g_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_mutex_t g_go = PTHREAD_MUTEX_INITIALIZER;
static pthread_mutex_t g_done = PTHREAD_MUTEX_INITIALIZER;
static pthread_t g_emu;
static int g_emu_up;
static int g_batch;                     // frames the emulator runs before it waits again

void step_lock(void) {
    pthread_mutex_lock(&g_lock);
}

void step_unlock(void) {
    pthread_mutex_unlock(&g_lock);
}

// Retro-Go's yield, which its loops call until another thread has done its
// part (rg_input_init waits so for the input task's first poll). A sleep: a
// board's scheduler lets a spinning thread starve the one it waits for, and
// a sleep of 0 returns at once (moy_os.c's moy_os_doze). It ends no frame.
void SDL_PumpEvents(void) {
    usleep(1000);
}

void step_boundary(void) {
    if (!g_emu_up || pthread_self() != g_emu) {
        return;
    }
    moy_rg_frame();
    pthread_mutex_lock(&g_lock);
    int more = --g_batch > 0;
    pthread_mutex_unlock(&g_lock);
    if (more) {
        return;
    }
    pthread_mutex_unlock(&g_done);
    pthread_mutex_lock(&g_go);
}

int moy_rg_draws(void) {
    pthread_mutex_lock(&g_lock);
    int last = g_batch <= 1;
    pthread_mutex_unlock(&g_lock);
    return last;
}

// THE TWO CORES of an S3. The cart's first thread is core 0's; its others
// have no core (native/moy_elf/README.md), but ESP-IDF pins a task to the core
// it first uses the FPU on, and the emulator's boot computes in float: started
// on core 0, it would share that core with the scaling draw() does beside it
// (moy_rg_display.c) for the whole run. So the first thread keeps core 0 busy
// until the emulator's has run on core 1 and used its FPU there, or PLACE_US
// is over and it stays where it is.
#ifdef __XTENSA__
#define PLACE_US 200000
static volatile int g_placed;

static int64_t now_us(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000000 + ts.tv_nsec / 1000;
}

static int on_core_1(void) {
    unsigned id;
    __asm__("rsr.prid %0" : "=r"(id));
    return (id >> 13) & 1;
}

static void place(void) {
    int64_t end = now_us() + PLACE_US;
    while (!on_core_1() && now_us() < end) {
    }
    volatile float f = 1.0f;            // the FPU's first use: this core from here
    f = f + f;
    g_placed = 1;
}

static void hold_core_0(void) {
    int64_t end = now_us() + PLACE_US;
    while (!g_placed && now_us() < end) {
    }
}
#else
static void place(void) {
}

static void hold_core_0(void) {
}
#endif

// The start had no room (moy_rg_room.c): the update waiting for the boot is
// let go, no frame is asked for again, and the thread stands until the
// process ends.
static void start_over(void) {
    g_emu_up = 0;
    pthread_mutex_unlock(&g_done);
    for (;;) {
        usleep(1000000);
    }
}

static void *emu_main(void *arg) {
    (void)arg;
    place();
    moy_rg_starting(start_over);
    moy_rg_main();
    return NULL;
}

void step_start(void) {
    pthread_mutex_lock(&g_go);
    pthread_mutex_lock(&g_done);
    g_emu_up = pthread_create(&g_emu, NULL, emu_main, NULL) == 0;
    if (g_emu_up) {
        hold_core_0();
    }
}

// The batch before waited for (the first update's waits for the emulator to
// start), the update's buttons taken while it waits, then the next `n`
// frames let go.
void step_frames(int n) {
    if (!g_emu_up || n < 1) {
        return;
    }
    pthread_mutex_lock(&g_done);
    moy_rg_show();
    moy_rg_sample();
    pthread_mutex_lock(&g_lock);
    g_batch = n;
    pthread_mutex_unlock(&g_lock);
    pthread_mutex_unlock(&g_go);
}
