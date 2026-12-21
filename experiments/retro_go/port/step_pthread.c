// The step on a chip (moy_rg.h): Retro-Go's threads are pthreads, and the
// emulator's thread runs one frame an update. Every SDL_PumpEvents it makes
// (rg_input_read_gamepad at the top of each core's loop, and its delays)
// waits for the next update, so the console paces the emulator and a paused
// cart pauses it; update() waits for the frame, and the console waits on the
// game's frame only to its own deadline.
#include <pthread.h>
#include <stdlib.h>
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

// The step's state is under g_lock. The SDK has no condition variables; its
// mutex is a binary semaphore any thread may give (moycart.c's par lanes), so
// g_go, held empty, is the emulator's wait for its next frame, and g_done,
// held empty, the update's wait for the emulator to finish one. Both block:
// a board's sleep is whole scheduler ticks (moy_os.c's moy_os_doze), so a
// poll cost a frame milliseconds, and the console waits on a game's frame
// only to its own deadline.
static pthread_mutex_t g_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_mutex_t g_go = PTHREAD_MUTEX_INITIALIZER;
static pthread_mutex_t g_done = PTHREAD_MUTEX_INITIALIZER;
static pthread_t g_emu;
static int g_emu_up;
static int g_emu_waiting;               // the emulator waits on g_go

void step_lock(void) {
    pthread_mutex_lock(&g_lock);
}

void step_unlock(void) {
    pthread_mutex_unlock(&g_lock);
}

// The emulator thread's frame boundary: the frame it ran is done, and the
// next waits for an update. Another thread's call returns at once.
void SDL_PumpEvents(void) {
    if (!g_emu_up || pthread_self() != g_emu) {
        return;
    }
    pthread_mutex_lock(&g_lock);
    g_emu_waiting = 1;
    pthread_mutex_unlock(&g_lock);
    pthread_mutex_unlock(&g_done);
    pthread_mutex_lock(&g_go);
}

static void *emu_main(void *arg) {
    (void)arg;
    moy_rg_main();
    return NULL;
}

void step_start(void) {
    pthread_mutex_lock(&g_go);
    pthread_mutex_lock(&g_done);
    pthread_mutex_lock(&g_lock);
    g_emu_up = pthread_create(&g_emu, NULL, emu_main, NULL) == 0;
    pthread_mutex_unlock(&g_lock);
}

// One emulated frame: the emulator let go if it waits (the first update's
// finds it still starting, and waits for that), then waited for until it
// parks again.
void step_frame(void) {
    if (!g_emu_up) {
        return;
    }
    pthread_mutex_lock(&g_lock);
    int give = g_emu_waiting;
    g_emu_waiting = 0;
    pthread_mutex_unlock(&g_lock);
    if (give) {
        pthread_mutex_unlock(&g_go);
    }
    pthread_mutex_lock(&g_done);
}
