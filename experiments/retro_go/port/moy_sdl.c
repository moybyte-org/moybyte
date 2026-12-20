// Retro-Go on a Moybyte compiled cart: SDL2 (port/SDL2/SDL.h) over the
// cart's hooks, and the hooks themselves.
//
// The emulator runs Retro-Go's own loop on a thread of its own. The cart's
// update() lets it run one frame: every SDL_PumpEvents the emulator thread
// makes (rg_input_read_gamepad at the top of each core's loop, and its
// delays) waits for the next update, so the console paces the emulator and
// a paused cart pauses it. update() waits for the frame, bounded, so the
// console never waits on a stuck emulator. draw() shows the last frame
// Retro-Go's display task finished (SDL_UpdateWindowSurface), and the sound
// the frame queued goes to the cart's stream, mixed to mono and resampled
// to the stream's 22050 Hz.
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "SDL2/SDL.h"
#include "moybyte/cart.h"
#include "rg_system.h"
#include "rg_audio.h"

#define W 320
#define H 240
#define STEP_WAIT_US 100000u           // update()'s bound on one emulated frame
#define STEP_POLL_US 200u
#define SND_RATE 22050
#define SND_RING 8192                   // mono frames between two updates' drains

void moy_rg_main(void);                 // the core's entry (port/main_<core>.c)

// -- threads and mutexes ----------------------------------------------------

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

// -- time, and the step ------------------------------------------------------

// The step's state is under g_lock. The SDK has no condition variables; its
// mutex is a binary semaphore any thread may give (moycart.c's par lanes), so
// g_go, held empty, is the emulator's wait for its next frame.
static pthread_mutex_t g_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_mutex_t g_go = PTHREAD_MUTEX_INITIALIZER;
static pthread_t g_emu;
static int g_emu_up;
static int g_emu_waiting;               // the emulator waits on g_go
static uint32_t g_tick;                 // updates given
static uint32_t g_done;                 // the tick the emulator last finished

int SDL_Init(Uint32 flags) {
    (void)flags;
    return 0;
}

void SDL_SetMainReady(void) {
}

const char *SDL_GetError(void) {
    return "";
}

// Microseconds since the first call: Retro-Go's rg_system_timer takes this
// through a float, which a count since the machine's boot outgrows.
Uint64 SDL_GetPerformanceCounter(void) {
    static Uint64 start;
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    Uint64 now = (Uint64)ts.tv_sec * 1000000u + (Uint64)ts.tv_nsec / 1000u;
    if (start == 0) {
        start = now - 1u;
    }
    return now - start;
}

Uint64 SDL_GetPerformanceFrequency(void) {
    return 1000000u;
}

void SDL_Delay(Uint32 ms) {
    usleep(ms * 1000u);
}

// The emulator thread's frame boundary: the frame it ran is done, and the
// next waits for an update. Another thread's call returns at once.
void SDL_PumpEvents(void) {
    if (!g_emu_up || pthread_self() != g_emu) {
        return;
    }
    pthread_mutex_lock(&g_lock);
    g_done = g_tick;
    g_emu_waiting = 1;
    pthread_mutex_unlock(&g_lock);
    pthread_mutex_lock(&g_go);
}

// -- the keyboard: the console's buttons ------------------------------------

static Uint8 g_keys[SDL_NUM_SCANCODES];

const Uint8 *SDL_GetKeyboardState(int *numkeys) {
    if (numkeys != NULL) {
        *numkeys = SDL_NUM_SCANCODES;
    }
    return g_keys;
}

// The Game Boy's Select has no console button: it is a typed key.
#define KEY_SELECT '\t'

static void read_buttons(void) {
    static const struct {
        int btn, code;
    } map[] = {
        {MOY_UP, SDL_SCANCODE_UP},     {MOY_DOWN, SDL_SCANCODE_DOWN},
        {MOY_LEFT, SDL_SCANCODE_LEFT}, {MOY_RIGHT, SDL_SCANCODE_RIGHT},
        {MOY_A, SDL_SCANCODE_X},       {MOY_B, SDL_SCANCODE_Z},
        {MOY_RUN, SDL_SCANCODE_SPACE},
    };
    for (size_t i = 0; i < sizeof(map) / sizeof(map[0]); ++i) {
        g_keys[map[i].code] = (Uint8)(moy_btn(map[i].btn, 0) != 0);
    }
    g_keys[SDL_SCANCODE_0] = (Uint8)(moy_key(KEY_SELECT) != 0);
}

// -- the window: the cart's frame --------------------------------------------

struct SDL_Window {
    SDL_Surface surface;
};

static SDL_PixelFormat g_fmt565 = {2};
static SDL_Window g_window;
static uint16_t g_back[W * H];          // the window surface Retro-Go draws
static uint16_t g_front[W * H];         // the last frame it finished
static pthread_mutex_t g_front_lock = PTHREAD_MUTEX_INITIALIZER;

SDL_Window *SDL_CreateWindow(const char *title, int x, int y, int w, int h, Uint32 flags) {
    (void)title, (void)x, (void)y, (void)w, (void)h, (void)flags;
    g_window.surface = (SDL_Surface){&g_fmt565, W, H, W * 2, g_back};
    return &g_window;
}

SDL_Surface *SDL_GetWindowSurface(SDL_Window *window) {
    return &window->surface;
}

SDL_Surface *SDL_CreateRGBSurfaceWithFormat(Uint32 flags, int w, int h, int depth, Uint32 format) {
    (void)flags, (void)depth, (void)format;
    SDL_Surface *s = calloc(1, sizeof(*s) + (size_t)w * (size_t)h * 2u);
    if (s != NULL) {
        *s = (SDL_Surface){&g_fmt565, w, h, w * 2, s + 1};
    }
    return s;
}

int SDL_BlitSurface(SDL_Surface *src, const void *srcrect, SDL_Surface *dst, void *dstrect) {
    (void)srcrect, (void)dstrect;
    int w = src->w < dst->w ? src->w : dst->w;
    int h = src->h < dst->h ? src->h : dst->h;
    for (int y = 0; y < h; ++y) {
        memcpy((uint8_t *)dst->pixels + (size_t)y * (size_t)dst->pitch,
               (const uint8_t *)src->pixels + (size_t)y * (size_t)src->pitch, (size_t)w * 2u);
    }
    return 0;
}

int SDL_UpdateWindowSurface(SDL_Window *window) {
    (void)window;
    pthread_mutex_lock(&g_front_lock);
    memcpy(g_front, g_back, sizeof(g_front));
    pthread_mutex_unlock(&g_front_lock);
    return 0;
}

// -- the audio driver: the cart's stream --------------------------------------
//
// Retro-Go's own SDL2 driver (drivers/audio/sdl2.c, which build.py leaves out)
// paces the emulator by the wall clock; here the console paces it, so this
// one only queues: stereo S16 at the app's rate in, mono at the stream's out
// (nearest source frame; a spike's resampler).

static int16_t g_snd[SND_RING];
static uint32_t g_snd_head, g_snd_tail; // written by the emulator, read by update()
static uint32_t g_snd_phase;            // the resampler's position, 16.16 of a source frame
static uint32_t g_snd_rate;

static bool audio_init(int device, int rate) {
    (void)device;
    g_snd_rate = (uint32_t)rate;
    return true;
}

static bool audio_deinit(void) {
    return true;
}

static bool audio_submit(const rg_audio_frame_t *frames, size_t count) {
    if (g_snd_rate == 0) {
        return true;
    }
    uint32_t step = (uint32_t)(((uint64_t)g_snd_rate << 16) / SND_RATE);
    pthread_mutex_lock(&g_lock);
    while ((g_snd_phase >> 16) < count) {
        const rg_audio_frame_t *f = &frames[g_snd_phase >> 16];
        if (g_snd_head - g_snd_tail < SND_RING) {
            g_snd[g_snd_head++ % SND_RING] = (int16_t)(((int32_t)f->left + f->right) / 2);
        }
        g_snd_phase += step;
    }
    g_snd_phase -= (uint32_t)count << 16;
    pthread_mutex_unlock(&g_lock);
    return true;
}

static bool audio_set_mute(bool mute) {
    (void)mute;
    return true;
}

static bool audio_set_volume(int volume) {
    (void)volume;
    return true;
}

static bool audio_set_sample_rate(int rate) {
    g_snd_rate = (uint32_t)rate;
    return true;
}

static const char *audio_get_error(void) {
    return "";
}

const rg_audio_driver_t rg_audio_driver_sdl2 = {
    .name = "moybyte",
    .init = audio_init,
    .deinit = audio_deinit,
    .submit = audio_submit,
    .set_mute = audio_set_mute,
    .set_volume = audio_set_volume,
    .set_sample_rate = audio_set_sample_rate,
    .get_error = audio_get_error,
};

static void drain_sound(void) {
    static int16_t out[SND_RING];
    pthread_mutex_lock(&g_lock);
    uint32_t n = 0;
    while (g_snd_tail != g_snd_head) {
        out[n++] = g_snd[g_snd_tail++ % SND_RING];
    }
    pthread_mutex_unlock(&g_lock);
    if (n > 0) {
        moy_snd(out, (int32_t)n);
    }
}

// -- the cart's hooks ----------------------------------------------------------

static void *emu_main(void *arg) {
    (void)arg;
    moy_rg_main();
    return NULL;
}

void init(void) {
    pthread_mutex_lock(&g_go);
    pthread_mutex_lock(&g_lock);
    g_emu_up = pthread_create(&g_emu, NULL, emu_main, NULL) == 0;
    pthread_mutex_unlock(&g_lock);
}

// One emulated frame: the emulator let go if it waits (one still busy with
// the last keeps running, and takes this tick as its own), then waited for,
// polled, up to STEP_WAIT_US.
void update(float dt) {
    (void)dt;
    read_buttons();
    if (!g_emu_up) {
        return;
    }
    pthread_mutex_lock(&g_lock);
    uint32_t want = ++g_tick;
    int give = g_emu_waiting;
    g_emu_waiting = 0;
    pthread_mutex_unlock(&g_lock);
    if (give) {
        pthread_mutex_unlock(&g_go);
    }
    for (uint32_t waited = 0; waited < STEP_WAIT_US; waited += STEP_POLL_US) {
        pthread_mutex_lock(&g_lock);
        int done = g_done == want;
        pthread_mutex_unlock(&g_lock);
        if (done) {
            break;
        }
        usleep(STEP_POLL_US);
    }
    drain_sound();
}

void draw(void) {
    static uint16_t shown[W * H];       // held by the console until draw returns
    pthread_mutex_lock(&g_front_lock);
    memcpy(shown, g_front, sizeof(shown));
    pthread_mutex_unlock(&g_front_lock);
    moy_blit565(shown);
}

// Retro-Go's SDL2 target sends its log to stdout.txt and stderr.txt in the
// working folder (rg_system.c's platform_init); a game has no such folder,
// so the streams stay the module's own (build.py names freopen this).
FILE *moy_rg_freopen(const char *path, const char *mode, FILE *stream) {
    (void)path, (void)mode;
    return stream;
}
