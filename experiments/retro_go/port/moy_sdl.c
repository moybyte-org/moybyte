// Retro-Go on a Moybyte compiled cart: SDL2's window, keyboard and audio
// (port/SDL2/SDL.h) over the cart, and the cart's hooks. update() runs one
// emulated frame through the step (moy_rg.h); draw() shows the last frame
// Retro-Go's display task finished (SDL_UpdateWindowSurface), and the sound
// the frame queued goes to the cart's stream, mixed to mono and resampled to
// the stream's 22050 Hz.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "SDL2/SDL.h"
#include "moybyte/cart.h"
#ifdef __wasm__
#include "moybyte/app.h"                // the console's Multiplayer screen: moybyte_lobby
#define open_lobby moybyte_lobby
#else
#include "moybyte/os.h"                 // ...a native module's: moy_lobby, the OS table's row
#define open_lobby moy_lobby
#endif
#include "rg_system.h"
#include "rg_audio.h"
#include "moy_rg.h"

#define W 320
#define H 240
#define SND_RATE 22050
#define SND_RING 8192                   // mono frames between two updates' drains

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

// -- the keyboard: the console's buttons ------------------------------------

static Uint8 g_keys[SDL_NUM_SCANCODES];

const Uint8 *SDL_GetKeyboardState(int *numkeys) {
    if (numkeys != NULL) {
        *numkeys = SDL_NUM_SCANCODES;
    }
    return g_keys;
}

// THE MATCH (moy_rg.h): a run that started with two players.
static int g_match;

int moy_rg_match(void) {
    return g_match;
}

// The emulator's clock: the frames it has run, at 60 a second, so nothing
// it decides by the time a frame took (Retro-Go's frameskip) differs
// between two consoles.
static uint32_t g_emu_frames;

void moy_rg_frame(void) {
    g_emu_frames++;
}

int64_t moy_rg_clock(void) {
    return (int64_t)g_emu_frames * 1000000 / 60;
}

static int g_pad2;                      // player 2's buttons, as the update took them

static int read_pad2(void);

// The update's buttons, taken where the emulator waits (step_frames): a
// button counts for Retro-Go only once it has been seen up since the core
// started, so the library's A that opened the ROM, still held, is not taken
// as the call for Retro-Go's recovery menu (any button held while it starts).
void moy_rg_sample(void) {
    static uint8_t stale[SDL_NUM_SCANCODES];
    static int armed;
    if (!armed) {
        memset(stale, 1, sizeof(stale));
        armed = 1;
    }
    static const struct {
        int btn, code;
    } map[] = {
        {MOY_UP, SDL_SCANCODE_UP},     {MOY_DOWN, SDL_SCANCODE_DOWN},
        {MOY_LEFT, SDL_SCANCODE_LEFT}, {MOY_RIGHT, SDL_SCANCODE_RIGHT},
        {MOY_A, SDL_SCANCODE_X},       {MOY_B, SDL_SCANCODE_Z},
        {MOY_RUN, SDL_SCANCODE_SPACE},    {MOY_START, SDL_SCANCODE_SPACE},
        {MOY_SELECT, SDL_SCANCODE_0},
    };
    uint8_t down[SDL_NUM_SCANCODES] = {0};
    for (size_t i = 0; i < sizeof(map) / sizeof(map[0]); ++i) {
        down[map[i].code] |= (uint8_t)(moy_btn(map[i].btn, 0) != 0);
    }
    for (int c = 0; c < SDL_NUM_SCANCODES; c++) {
        stale[c] &= down[c];
        g_keys[c] = (Uint8)(down[c] && !stale[c]);
    }
    g_pad2 = read_pad2();
#ifdef MOY_RG_STATE
    static int32_t ticks;
    // The tick last: a reader that sees it finds its hash there.
    moy_pmem(STATE_HASH, (int32_t)moy_rg_state(), 1);
    moy_pmem(STATE_TICK, ++ticks, 1);
#endif
}

// -- the window: the cart's frame --------------------------------------------

struct SDL_Window {
    SDL_Surface surface;
};

static SDL_PixelFormat g_fmt565 = {2};
static SDL_Window g_window;

// Three frames that change hands by pointer under the step's lock, so no
// thread waits on another's copy: Retro-Go draws the window surface (back),
// SDL_UpdateWindowSurface hands it over as the newest finished frame
// (ready), and moy_rg_show takes that to show (shown), which draw() hands
// the console. On a chip the step takes it where the batch before ended
// (step_pthread.c), so an update shows the last frame of the frames it was
// given, whatever the batch running ahead has finished since, on two
// consoles alike; in wasm draw() takes it, the update's frames all run.
static uint16_t g_frames[3][W * H];
static uint16_t *g_ready = g_frames[1], *g_shown = g_frames[2];
static int g_fresh;                     // g_ready is newer than g_shown

SDL_Window *SDL_CreateWindow(const char *title, int x, int y, int w, int h, Uint32 flags) {
    (void)title, (void)x, (void)y, (void)w, (void)h, (void)flags;
    g_window.surface = (SDL_Surface){&g_fmt565, W, H, W * 2, g_frames[0]};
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
    step_lock();
    uint16_t *done = window->surface.pixels;
    window->surface.pixels = g_ready;
    g_ready = done;
    g_fresh = 1;
    step_unlock();
    return 0;
}

// The console's player 2 as the NES's second controller (main_nes.c, the
// patch): NES_PAD_* of nofrendo's input.h, A 1 to RIGHT 0x80, as the
// update took it.
int moy_nes_pad2(void) {
    return g_pad2;
}

static int read_pad2(void) {
    static const int32_t BTN[8] = {MOY_A, MOY_B, MOY_SELECT, MOY_START,
                                   MOY_UP, MOY_DOWN, MOY_LEFT, MOY_RIGHT};
    int pad = 0;
    for (int i = 0; i < 8; i++) {
        pad |= (moy_btn(BTN[i], 1) != 0) << i;
    }
    if (moy_btn(MOY_RUN, 1)) {
        pad |= 0x08;
    }
    return pad;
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
    step_lock();
    while ((g_snd_phase >> 16) < count) {
        const rg_audio_frame_t *f = &frames[g_snd_phase >> 16];
        if (g_snd_head - g_snd_tail < SND_RING) {
            g_snd[g_snd_head++ % SND_RING] = (int16_t)(((int32_t)f->left + f->right) / 2);
        }
        g_snd_phase += step;
    }
    g_snd_phase -= (uint32_t)count << 16;
    step_unlock();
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
    step_lock();
    uint32_t n = 0;
    while (g_snd_tail != g_snd_head) {
        out[n++] = g_snd[g_snd_tail++ % SND_RING];
    }
    step_unlock();
    if (n > 0) {
        moy_snd(out, (int32_t)n);
    }
}

// -- the cart's hooks ----------------------------------------------------------

void init(void) {
    g_match = moy_players() > 1;
    step_start();
}

// The cart is paced free (manifest.json's "fps"), so an update comes once a
// drawn frame with the time since the last: the emulator runs the frames that
// time is worth, as Doom's port runs the tics due, and Retro-Go's frameskip
// renders only the last of them, the one this frame shows. A board that
// draws 30 a second emulates 60 and renders 30. The time is counted in
// whole millionths of a frame, so a match's ticks (dt exactly 1/60 or 1/30)
// are one or two frames each on every console: one multiply and a cut,
// nothing a compiler may fuse or round otherwise.
#define RATE 60
#define BATCH_MAX 4
#define PART 1000000

void update(float dt) {
    static int64_t due;
    static int asked;
    if (!asked) {
        // A ROM the library opened to host a match with (LOBBY_CELL): the
        // console's Multiplayer screen over the game this run booted.
        asked = 1;
        if (!g_match && moy_pmem(LOBBY_CELL, 0, 0)) {
            moy_pmem(LOBBY_CELL, 0, 1);
            open_lobby();
        }
    }
    float parts = dt * (float)(RATE * PART);
    due += parts > 0.0f ? (int64_t)parts : 0;
    int n = (int)(due / PART);
    n = n > BATCH_MAX ? BATCH_MAX : n;
    due = n == BATCH_MAX ? 0 : due - (int64_t)n * PART;
    if (n > 0) {
        rg_system_get_app()->frameskip = n - 1;
        step_frames(n);
    }
    drain_sound();
}

// Retro-Go's end (its exit, a panic's included), where the module has no
// log a person can read: the emulator's thread parks for good, and the
// screen shows the end of what it wrote (moy_wasi.c's moy_rg_log).
#ifdef __wasm__
const char *moy_rg_log(uint32_t *n);
static int32_t g_halted = -1;

_Noreturn void moy_rg_halt(int32_t code) {
    g_halted = code;
    for (;;) {
        SDL_Delay(1000);
    }
}

static int draw_halt(void) {
    if (g_halted < 0) {
        return 0;
    }
    uint32_t n;
    const char *log = moy_rg_log(&n);
    moy_cls(0);
    char line[54];
    int y = 232, len = 0;
    for (int32_t i = (int32_t)n - 1; i >= -1 && y >= 0; i--) {
        if (i < 0 || log[i] == '\n') {
            if (len > 0) {
                char out[54];
                for (int k = 0; k < len; k++) {
                    out[k] = line[len - 1 - k];
                }
                moy_print(out, len, 2, y, 7);
                y -= 8;
            }
            len = 0;
        } else if (len < 53 && log[i] >= 32 && log[i] < 127) {
            line[len++] = log[i];
        }
    }
    return 1;
}
#else
static int draw_halt(void) {
    return 0;
}
#endif

void moy_rg_show(void) {
    step_lock();
    if (g_fresh) {
        uint16_t *t = g_shown;
        g_shown = g_ready;
        g_ready = t;
        g_fresh = 0;
    }
    step_unlock();
}

void draw(void) {
    if (draw_halt()) {
        return;
    }
#ifdef __wasm__
    moy_rg_show();
#endif
    moy_blit565(g_shown);
}

// Retro-Go's SDL2 target sends its log to stdout.txt and stderr.txt in the
// working folder (rg_system.c's platform_init); a game has no such folder,
// so the streams stay the module's own (build.py names freopen this).
FILE *moy_rg_freopen(const char *path, const char *mode, FILE *stream) {
    (void)path, (void)mode;
    return stream;
}
