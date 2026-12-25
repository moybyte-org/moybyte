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
#include "moy_wait.h"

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

// The emulator's clock: the frames it has run, at 60 a second, so nothing
// it decides by the time a frame took (Retro-Go's frameskip) differs
// between two consoles.
static uint32_t g_emu_frames;

static void sound_frame(void);

void moy_rg_frame(void) {
    g_emu_frames++;
    sound_frame();
    moy_rg_save_frame();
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
    moy_rg_stand();
}

// -- the window: the cart's frame --------------------------------------------

struct SDL_Window {
    SDL_Surface surface;
};

static SDL_PixelFormat g_fmt565 = {2};
static SDL_Window g_window;

// The window's surface, which Retro-Go's own menus draw and nothing shows,
// and the canvas draw() scales a picture into (moy_rg_display.c): two in turn,
// for the console reads the one it shows until the next frame's call.
static uint16_t g_window_px[W * H];
static uint16_t g_canvas[2][W * H];
static int g_on;                        // the canvas shown
static int g_fresh;                     // a picture taken since it was drawn
#ifndef STATS_FRAMES
#define STATS_FRAMES 3600
#endif
static uint32_t g_emulated, g_shown;    // frames run, and pictures draw() was given
static float g_secs;                    // and over how long

SDL_Window *SDL_CreateWindow(const char *title, int x, int y, int w, int h, Uint32 flags) {
    (void)title, (void)x, (void)y, (void)w, (void)h, (void)flags;
    g_window.surface = (SDL_Surface){&g_fmt565, W, H, W * 2, g_window_px};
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
// one only queues: stereo S16 in, mono at the stream's rate out, the nearest
// source frame for each.
//
// A frame of the game's is a sixtieth of a second here, so the samples a core
// submits in one become a sixtieth of the stream's rate, however many they
// are: a core rounds that number (the Game Boy's 532 of 32000 / 60), and a
// stream fed at the rate the core names runs dry by it, a few hundred samples
// in a quarter of a minute. A number further off than SND_OFF is no
// sixtieth's (a 50 Hz game's) and goes at its rate.
//
// The stream starts SND_LEAD samples of silence ahead, which a console that
// comes round unevenly eats before it runs dry. The first time it is empty
// again it is given them once more: a browser's page takes its whole depth
// the moment a sound begins.

#define SND_OFF 32                      // a part in so many
#define SND_LEAD (SND_RATE / 20)

static int16_t g_snd[SND_RING];
static uint32_t g_snd_head, g_snd_tail; // written by the emulator, read by update()
static uint32_t g_snd_phase;            // the resampler's position, 16.16 of a source frame
static uint32_t g_snd_rate;
static int16_t g_in[2048];              // the frame's samples so far, the emulator's alone
static uint32_t g_in_n;

static bool audio_init(int device, int rate) {
    (void)device;
    g_snd_rate = (uint32_t)rate;
    return true;
}

static bool audio_deinit(void) {
    return true;
}

static void sound_put(int16_t s) {
    if (g_snd_head - g_snd_tail < SND_RING) {
        g_snd[g_snd_head++ % SND_RING] = s;
    }
}

// What the core submitted since the last call, to the stream: a frame's end,
// or a full buffer.
static void sound_frame(void) {
    static uint32_t part;               // of an output sample, in sixtieths
    uint32_t in = g_in_n, whole = g_snd_rate / 60u;
    if (in == 0) {
        return;
    }
    step_lock();
    if (in + whole / SND_OFF >= whole && in <= whole + whole / SND_OFF) {
        uint32_t n = (part + SND_RATE) / 60u;
        part = (part + SND_RATE) % 60u;
        for (uint32_t i = 0; i < n; i++) {
            sound_put(g_in[i * in / n]);
        }
    } else {
        uint32_t step = (uint32_t)(((uint64_t)g_snd_rate << 16) / SND_RATE);
        for (; (g_snd_phase >> 16) < in; g_snd_phase += step) {
            sound_put(g_in[g_snd_phase >> 16]);
        }
        g_snd_phase -= in << 16;
    }
    step_unlock();
    g_in_n = 0;
}

static bool audio_submit(const rg_audio_frame_t *frames, size_t count) {
    if (g_snd_rate == 0) {
        return true;
    }
    for (size_t i = 0; i < count; i++) {
        if (g_in_n == sizeof g_in / sizeof g_in[0]) {
            sound_frame();
        }
        g_in[g_in_n++] = (int16_t)(((int32_t)frames[i].left + frames[i].right) / 2);
    }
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
    static int16_t out[SND_LEAD + SND_RING];
    static int32_t whole;               // the stream's room when it is empty
    static int leads = 2;
    step_lock();
    uint32_t n = 0;
    if (leads > 0 && g_snd_tail != g_snd_head) {
        int32_t room = moy_snd(out, 0);
        whole = whole == 0 ? room : whole;
        if (room == whole) {
            leads--;
            n = SND_LEAD;
            memset(out, 0, SND_LEAD * sizeof out[0]);
        }
    }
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
    g_match = moy_rg_match();
    step_start();
}

// An update runs the frames its time is worth (moy_wait.h, THE PACE), as
// Doom's port runs the tics due, and the core draws only the last of them
// (moy_rg_draws), the one this frame shows: a board that draws 30 a second
// emulates 60 and renders 30.
void update(float dt) {
    static int asked;
    moy_rg_update();
    if (!asked) {
        // A ROM the library opened to host a match with (LOBBY_CELL): the
        // console's Multiplayer screen over the game this run booted.
        asked = 1;
        if (!g_match && moy_pmem(LOBBY_CELL, 0, 0)) {
            moy_pmem(LOBBY_CELL, 0, 1);
            open_lobby();
        }
    }
    int n = moy_rg_frames(dt, 60);
    if (n > 0) {
        step_frames(n);
    }
    // Emulated against drawn, a line a minute of full-speed play (`dmesg`).
    g_emulated += (uint32_t)n;
    g_secs += dt;
    if (g_emulated >= STATS_FRAMES) {
        fprintf(stderr, MOY_RG_CORE ": %u frames, %u drawn in %u ms\n", (unsigned)g_emulated, (unsigned)g_shown,
                (unsigned)(g_secs * 1000.0f));
        g_emulated = g_shown = 0;
        g_secs = 0;
    }
    drain_sound();
}

// Retro-Go's end (its exit, a panic's included), where the module has no
// log a person can read: the emulator's thread parks for good, and the
// screen shows the end of what it wrote (moy_wasi.c's moy_rg_log).
#ifdef __wasm__
const char *moy_rg_log(uint32_t *n);
static int32_t g_halted = -1;
static const char *g_refusal;           // the file is none the core plays

_Noreturn void moy_rg_halt(int32_t code) {
    g_halted = code;
    for (;;) {
        SDL_Delay(1000);
    }
}

_Noreturn void moy_rg_refuse(const char *why) {
    g_refusal = why;
    moy_rg_halt(1);
}

static int draw_halt(void) {
    if (g_halted < 0) {
        return 0;
    }
    if (g_refusal != NULL) {
        moy_cls(0);
        moy_print(g_refusal, (int32_t)strlen(g_refusal), 4, 4, 8);
        return 1;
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

// Called with the emulator parked: on a chip where the batch before ended
// (step_pthread.c), so an update shows the last frame of the frames it was
// given on two consoles alike; in wasm by draw(), the update's frames run.
void moy_rg_show(void) {
    g_fresh |= moy_rg_take();
}

void draw(void) {
    if (draw_halt() || moy_rg_room_draw()) {
        return;
    }
#ifdef __wasm__
    moy_rg_show();
#endif
    if (g_fresh) {
        g_fresh = 0;
        g_shown++;
        g_on ^= 1;
        moy_rg_scale(g_canvas[g_on]);
    }
    moy_blit565(g_canvas[g_on]);
    moy_rg_save_draw();
}

// Retro-Go's SDL2 target sends its log to stdout.txt and stderr.txt in the
// working folder (rg_system.c's platform_init); a game has no such folder,
// so the streams stay the module's own (build.py names freopen this).
FILE *moy_rg_freopen(const char *path, const char *mode, FILE *stream) {
    (void)path, (void)mode;
    return stream;
}
