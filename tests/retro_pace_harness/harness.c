// port/moy_sdl.c's console and its step, for tests/test_retro_pace.py: the
// step counts the frames an update asks for, and each of them has a picture
// and its sound. The clock is the test's: a sleep moves it on, whole
// milliseconds as a board's scheduler wakes, and so does each look at it.
#include <time.h>
#include <unistd.h>

#include "SDL2/SDL.h"
#include "moybyte/cart.h"
#include "moybyte/os.h"
#include "rg_audio.h"
#include "moy_rg.h"

// Every start has its room.
int moy_rg_room_draw(void) {
    return 0;
}

extern const rg_audio_driver_t rg_audio_driver_sdl2;
int h_frames, h_match;
int64_t h_snd;
int h_samples = 533;                    // a frame's, at 32000 a second
int64_t h_now;                          // microseconds
int h_locked, h_waits, h_waits_locked;
static int g_new;

int h_usleep(useconds_t us) {
    h_waits++;
    h_waits_locked += h_locked != 0;
    h_now += ((int64_t)us + 999) / 1000 * 1000;
    return 0;
}

int h_clock_gettime(clockid_t id, struct timespec *ts) {
    (void)id;
    h_now += 5;
    ts->tv_sec = h_now / 1000000;
    ts->tv_nsec = h_now % 1000000 * 1000;
    return 0;
}

int32_t moy_btn(int32_t b, int32_t p) { return (void)b, (void)p, 0; }
int32_t moy_pmem(int32_t c, int32_t v, int32_t s) { return (void)c, (void)v, (void)s, 0; }
// The stream: `h_held` is what a test leaves in it, 2048 its whole.
int h_held;
int32_t moy_snd(const int16_t *s, int32_t n) {
    (void)s;
    h_snd += n;
    h_held += n;
    return n ? n : h_held > 2048 ? 0 : 2048 - h_held;
}
void moy_blit565(const uint16_t *px) { (void)px; }
int32_t moy_lobby(void) { return 0; }
int moy_rg_match(void) { return h_match; }
void moy_rg_update(void) {}
void moy_rg_stand(void) {}
void moy_rg_save_frame(void) {}
void moy_rg_save_draw(void) {}
int moy_rg_take(void) { int n = g_new; g_new = 0; return n; }
void moy_rg_scale(uint16_t *out) { (void)out; }
void step_lock(void) { h_locked++; }
void step_unlock(void) { h_locked--; }
void step_start(void) { rg_audio_driver_sdl2.init(0, 32000); }
void step_frames(int n) {
    static rg_audio_frame_t s[534];
    moy_rg_show();
    moy_rg_sample();
    for (int i = 0; i < n; i++) {
        moy_rg_frame();
        // as gnuboy does, whose buffer is short of a frame: in two pieces
        rg_audio_driver_sdl2.submit(s, 320);
        rg_audio_driver_sdl2.submit(s, (size_t)h_samples - 320);
    }
    h_frames += n;
    g_new = 1;
}
