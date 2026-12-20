// The part of SDL2 Retro-Go's desktop target (RG_TARGET_SDL2) calls, over a
// Moybyte compiled cart (port/moy_sdl.c): threads and mutexes are pthreads,
// the window is the cart's 320x240 RGB565 frame and the keyboard is the
// console's buttons. Its audio is no SDL here but a Retro-Go audio driver of
// the port's own (moy_sdl.c). Retro-Go compiles against it unmodified.
#ifndef MOY_SDL_H
#define MOY_SDL_H

#include <stddef.h>
#include <stdint.h>

#define SDL_INIT_VIDEO 0x20u
#define SDL_INIT_AUDIO 0x10u
#define SDL_WINDOWPOS_CENTERED 0
#define SDL_PIXELFORMAT_RGB565 0x15151002u

typedef uint32_t Uint32;
typedef uint64_t Uint64;
typedef uint8_t Uint8;
typedef unsigned long SDL_threadID;

typedef struct SDL_Thread SDL_Thread;
typedef struct SDL_mutex SDL_mutex;
typedef struct SDL_Window SDL_Window;

typedef struct {
    int BytesPerPixel;
} SDL_PixelFormat;

typedef struct {
    SDL_PixelFormat *format;
    int w, h, pitch;
    void *pixels;
} SDL_Surface;

// The scancodes Retro-Go's SDL2 target maps (targets/sdl2/config.h).
enum {
    SDL_SCANCODE_A = 4, SDL_SCANCODE_Q = 20, SDL_SCANCODE_S = 22, SDL_SCANCODE_W = 26,
    SDL_SCANCODE_X = 27, SDL_SCANCODE_Z = 29, SDL_SCANCODE_0 = 39, SDL_SCANCODE_ESCAPE = 41,
    SDL_SCANCODE_TAB = 43, SDL_SCANCODE_SPACE = 44, SDL_SCANCODE_RIGHT = 79,
    SDL_SCANCODE_LEFT = 80, SDL_SCANCODE_DOWN = 81, SDL_SCANCODE_UP = 82,
    SDL_NUM_SCANCODES = 512,
};

typedef int (*SDL_ThreadFunction)(void *data);

int SDL_Init(Uint32 flags);
void SDL_SetMainReady(void);
const char *SDL_GetError(void);
void SDL_PumpEvents(void);
void SDL_Delay(Uint32 ms);
Uint64 SDL_GetPerformanceCounter(void);
Uint64 SDL_GetPerformanceFrequency(void);
const Uint8 *SDL_GetKeyboardState(int *numkeys);

SDL_Thread *SDL_CreateThread(SDL_ThreadFunction fn, const char *name, void *data);
void SDL_DetachThread(SDL_Thread *thread);
SDL_threadID SDL_ThreadID(void);
SDL_mutex *SDL_CreateMutex(void);
void SDL_DestroyMutex(SDL_mutex *mutex);
int SDL_LockMutex(SDL_mutex *mutex);
int SDL_UnlockMutex(SDL_mutex *mutex);

SDL_Window *SDL_CreateWindow(const char *title, int x, int y, int w, int h, Uint32 flags);
SDL_Surface *SDL_GetWindowSurface(SDL_Window *window);
SDL_Surface *SDL_CreateRGBSurfaceWithFormat(Uint32 flags, int w, int h, int depth, Uint32 format);
int SDL_BlitSurface(SDL_Surface *src, const void *srcrect, SDL_Surface *dst, void *dstrect);
int SDL_UpdateWindowSurface(SDL_Window *window);


#endif
