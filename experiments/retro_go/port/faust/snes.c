// The Super Nintendo module: Supafaust (.faust/, fetch.sh), Mednafen's SNES
// core, over the cart's hooks. The core plays a frame and logs what the picture
// needs; a thread of its own draws the picture from the log (drawer.h, lines.h).
//
// THE PACE. The cart is paced free, and an update runs the frames its time is
// worth. A picture is asked for with an update's last frame where the drawer is
// at most one behind, so a game that draws slower than sixty a second still
// runs sixty, its sound with it; draw() shows the newest finished one.
//
// A `--bench` build plays a script of buttons instead, as fast as it goes, and
// says what a frame takes.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "faust.h"
#include "moy_rg.h"
#include "moy_wait.h"
#include "moybyte/cart.h"
#ifdef __wasm__
#include "moybyte/app.h"                // the console's Multiplayer screen: moybyte_lobby
#define open_lobby moybyte_lobby
#else
#include "moybyte/os.h"                 // ...a native module's: moy_lobby, the OS table's row
#define open_lobby moy_lobby
#endif
#include "snes_chip.h"

enum { PW = 256, PH = 240, TOP = 8, LINES = 224, W = 320, H = 240, RATE = 22050 };

// One shown, one drawn, one asked for and one to spare: a picture's place is
// taken again four pictures later.
enum { PICS = 4 };
static uint16_t g_pics[PICS][PW * PH];
static uint16_t g_screen[W * H];        // a picture on a console that scales none
static const uint16_t *g_own;           // the newest finished one
static uint32_t g_newest;               // how many are finished
static int g_sized = 1;
static int g_ready, g_rate = 60;
static char g_rom[64] = "rom.sfc";
static const char *g_why = "This ROM did not load.";

#ifdef __wasm__
// The core's end (moy_wasi.c's proc_exit and abort): the run stops with it.
_Noreturn void moy_rg_halt(int32_t code) {
    fprintf(stderr, "snes: the core ended (%d)\n", (int)code);
    __builtin_trap();
}
#endif

#ifndef STATS_FRAMES
#define STATS_FRAMES 3600
#endif

int moy_rg_readable(const char *name) {
    return !moy_rg_match() || strcmp(name, g_rom) == 0;
}

// The console's work RAM and the sound CPU's, which everything it does comes
// through (moy_rg.h, WHAT THE CONSOLES COMPARE).
uint32_t moy_rg_state(void) {
    uint32_t work = 0, sound = 0;
    const uint8_t *ram = faust_ram(0, &work), *apu = faust_ram(1, &sound);
    return moy_rg_hash(moy_rg_ram(ram, work), apu, sound);
}

// The next frame, drawn or not.
static int frame(int shown, int16_t *sound) {
    return faust_frame(shown ? g_pics[faust_asked() % PICS] : NULL, sound);
}

static void newest(void) {
    g_newest = faust_drawn();
    if (g_newest != 0) {
        g_own = g_pics[(g_newest - 1) % PICS];
    }
}

// Whether a console could start `rom`: its reset, at the end of a 32 KB bank
// of the first two or of the fifth megabyte's first two, after a copier's 512
// bytes or not, goes to where a cartridge is in bank 0.
static int starts(const uint8_t *rom, uint32_t size) {
    static const uint32_t AT[] = { 0x7FFC, 0xFFFC, 0x407FFC, 0x40FFFC };
    for (int i = 0; i < 8; i++) {
        uint32_t at = AT[i / 2] + (i & 1 ? 512 : 0);
        unsigned pc = at + 1 < size ? rom[at] | rom[at + 1] << 8 : 0;
        if (pc >= 0x8000 && pc != 0xFFFF) return 1;
    }
    return 0;
}

static int rom_load(void) {
    int32_t len = (int32_t)strlen(g_rom), size = moy_read(g_rom, len, 0, NULL, 0);
    if (size < 0x8000 || size > (8 << 20) + 512) return 0;
#ifndef SNES_BENCH
    const char *why = snes_unplayed(g_rom);
    if (why != NULL) { g_why = why; return 0; }
#endif
    g_why = "No memory for this ROM.";
    uint8_t *rom = malloc(faust_room((uint32_t)size));
    if (rom == NULL) return 0;
    for (int32_t at = 0, got; at < size; at += got) {
        got = moy_read(g_rom, len, at, rom + at, size - at > 32768 ? 32768 : size - at);
        if (got <= 0) { free(rom); g_why = "This ROM did not load."; return 0; }
    }
    if (!starts(rom, (uint32_t)size)) { free(rom); g_why = "This is not a Super Nintendo ROM."; return 0; }
    g_rate = faust_load(rom, (uint32_t)size);
    return g_rate != 0;
}

static void start(void) {
    int32_t n = moy_list("open.", 5, 0, g_rom, sizeof g_rom - 1);
    if (n > 0 && n < (int32_t)sizeof g_rom) g_rom[n] = 0;
    else strcpy(g_rom, "rom.sfc");
    if (!rom_load()) { fprintf(stderr, "snes: %s: %s\n", g_rom, g_why); return; }
    // The cartridge's battery memory (moy_rg.h, THE SAVE).
    uint32_t ram = 0;
    uint8_t *mem = faust_save(&ram);
#ifndef SNES_BENCH
    if (mem != NULL) {
        moy_rg_save_t save = {mem, ram, NULL, 0, NULL};
        moy_rg_save_open(g_rom, &save);
    }
#endif
#if !defined SNES_BENCH && !defined __wasm__        // wasm has one thread
    if (!faust_drawer()) fprintf(stderr, "snes: no drawer's thread\n");
#endif
    g_ready = 1;
}

void init(void) {
    if (!moy_rg_start(start)) g_ready = 0;
}

#ifdef SNES_BENCH
#include <time.h>
// The host's script of buttons: the same frames, so the same scenes.
static unsigned script(int f) {
    unsigned p = 0;
    int s = f % 180;
    if (f <= 200) return 0;
    if (s < 6) p |= 1 << 3;
    if (s >= 60 && s < 66) p |= 1 << 8;
    if (s >= 90 && s < 96) p |= 1 << 0;
    if (f > 1500) {
        p = (p & ~(1u << 3)) | 1 << 7;
        if ((f / 40) % 3 == 0) p |= 1 << 0;
        if ((f / 25) % 4 == 0) p |= 1 << 1;
    }
    return p;
}

static int64_t now_us(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000000 + t.tv_nsec / 1000;
}

// Blocks of 120 frames as fast as they go: undrawn and drawn with no drawer,
// whose difference is what the drawing takes; then with it, an update EVERY
// frames with a picture asked for, each shown by the console, and one block of
// none; `away` is the time from an update to the next. `warm.txt`, a number, is
// the frame it starts at.
static void bench(void) {
    static int at, in, block, warm = -1;
    static int64_t from, busy, left, away;
    static int updates;
    static uint32_t drawn;
    static int16_t snd[2 * 1024];
    if (warm < 0) {
        char w[16] = {0};
        warm = moy_read("warm.txt", 8, 0, w, 15) > 0 ? atoi(w) : 1000;
    }
    int ready = at >= warm, every = !ready ? 10 : block < 2 ? block : (block - 1) % 5;
    if (ready && block == 2 && in == 0) faust_drawer();
    if (ready && in == 0) { from = now_us(); drawn = faust_drawn(); busy = away = updates = 0; }
    else if (ready) { away += now_us() - left; updates++; }
    for (int i = 0, n = every ? every : 10; i < n; i++, at++, in += ready) {
        int shown = every && i == n - 1;
        faust_pad(0, script(at));
        while (shown && faust_asked() - faust_drawn() > 1) moy_rg_wait(0.0f);
        int64_t t = now_us();
        frame(shown, snd);
        busy += now_us() - t;
    }
    newest();
    left = now_us();
    if (in < 120) return;
    int ms = (int)((now_us() - from) / 1000);
    uint64_t s = faust_state();
    fprintf(stderr, "bench: %d %s 1 in %d: %d us a frame; %d pictures in %d ms; %d us away; state %08x%08x\n", at,
            block < 2 ? "alone" : "beside", every, (int)(busy / 120), (int)(faust_drawn() - drawn), ms,
            updates ? (int)(away / updates) : 0,
            (unsigned)(s >> 32), (unsigned)s);
    in = 0;
    block++;
}
#else
// The core's stereo sound as the console's stream takes it: one voice, at its
// rate, each sample the mean of what it stands for. An update runs 60 (50)
// frames for a second, and the console's own frames are a little shorter, so
// its 32040 samples a second are this many of theirs: told 32000, the stream
// would run dry.
//
// A stream found empty (the start, the pause card, a late frame) takes two
// frames' silence first: the console's frames and an update's come unevenly,
// and with nothing between the two every late one is a gap. One that holds
// more than four frames, which is only delay, is given a two hundredth less.
static void sound(const int16_t *pcm, int n) {
    int32_t core = g_rate == 60 ? 31990 : 32036;
    static int16_t out[1024];
    static int32_t sum, have, phase, depth;
    int32_t room = moy_snd(out, 0);
    if (depth == 0) depth = room;
    if (room == depth) {
        static const int16_t quiet[2 * RATE / 60];
        moy_snd(quiet, 2 * RATE / 60);
    }
    if (depth - room > 4 * RATE / 60) core += core / 200;
    int made = 0;
    for (int i = 0; i < n; i++) {
        sum += pcm[2 * i] + pcm[2 * i + 1];
        have += 2;
        phase += RATE;
        if (phase >= core) {
            phase -= core;
            out[made++] = (int16_t)(sum / have);
            sum = have = 0;
        }
    }
    moy_snd(out, made);
}

static void pads(void) {
    static const uint8_t MAP[12] = {    // the core's B Y Select Start Up Down Left Right A X L R
        MOY_B, MOY_Y, MOY_SELECT, MOY_START, MOY_UP, MOY_DOWN, MOY_LEFT, MOY_RIGHT, MOY_A, MOY_X, MOY_L, MOY_R};
    for (int p = 0; p < 2; p++) {
        unsigned pad = 0;
        for (int b = 0; b < 12; b++) pad |= (unsigned)(moy_btn(MAP[b], p) != 0) << b;
        faust_pad(p, pad);
    }
}

static void run(int n) {
    static int16_t pcm[2 * 1024];
    for (int i = 0; i < n; i++) {
        sound(pcm, frame(i == n - 1 && faust_asked() - faust_drawn() <= 1, pcm));
        moy_rg_save_frame();
    }
    newest();
}
#endif

void update(float dt) {
    moy_rg_update();
    if (!g_ready) return;
#ifdef SNES_BENCH
    (void)dt;
    bench();
#else
    static int asked;
    if (!asked) {
        // A ROM the library opened to host a match with (LOBBY_CELL): the
        // console's Multiplayer screen over the game this run booted.
        asked = 1;
        if (!moy_rg_match() && moy_pmem(LOBBY_CELL, 0, 0)) {
            moy_pmem(LOBBY_CELL, 0, 1);
            open_lobby();
        }
    }
    pads();
    moy_rg_stand();
    int n = moy_rg_frames(dt, g_rate);
    run(n);
    static uint32_t emulated, drawn;    // a line a minute of full-speed play (`dmesg`)
    static float secs;
    emulated += (uint32_t)n;
    secs += dt;
    if (emulated >= STATS_FRAMES) {
        fprintf(stderr, "snes: %u frames, %u drawn in %u ms\n", (unsigned)emulated,
                (unsigned)(faust_drawn() - drawn), (unsigned)(secs * 1000.0f));
        emulated = 0;
        secs = 0;
        drawn = faust_drawn();
    }
#endif
}

void draw(void) {
    if (moy_rg_room_draw()) return;
    if (g_own == NULL) {
        moy_cls(0);
        if (!g_ready) moy_print(g_why, (int32_t)strlen(g_why), 4, 4, 8);
        return;
    }
    const uint16_t *pic = g_own + TOP * PW;
    static uint32_t shown;
#ifndef __wasm__
    // The console's dots are 8:7 wide. A save's notice is drawn over a frame of
    // the canvas's size: nothing draws over one the console scales.
    int said = moy_rg_save_said();
    if (g_sized && !said) {
        // The picture on the glass stays: a present waits for the console.
        if (shown == g_newest) return;
        shown = g_newest;
        if (moy_cart_blit565_sized(pic, PW, LINES, 14, TOP, 292, LINES)) return;
        g_sized = 0;
    }
    shown = 0;
#endif
    for (int y = 0; y < LINES; y++) memcpy(g_screen + (y + TOP) * W + (W - PW) / 2, pic + y * PW, PW * 2);
    moy_blit565(g_screen);
    moy_rg_save_draw();
}
