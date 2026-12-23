// The Mega Drive module: clownmdemu's core (Clownacy's, AGPL-3.0-or-later;
// .clownmdemu/, fetch.sh) over the cart's hooks. The core is a library with
// no frontend of its own, so this file is one: the cartridge it is handed,
// the picture it gives a line at a time, the two sound chips' samples and
// the pads it asks for, each the cart's. No Retro-Go code is in the module.
//
// The step is the one Retro-Go's modules take (README.md, The step): the
// cart is paced free, and an update runs the frames its time is worth, on
// a thread beside the cart's (THE FRAMES OF AN UPDATE), drawing the last of
// them alone (THE BATCH).
#ifndef __wasm__
#include <pthread.h>
#endif
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "clownmdemu.h"
#include "bus-common.h"
#include "moybyte/cart.h"
#ifdef __wasm__
#include "moybyte/app.h"                // the console's Multiplayer screen: moybyte_lobby
#define open_lobby moybyte_lobby
#else
#include "moybyte/os.h"                 // ...a native module's: moy_lobby, the OS table's row
#define open_lobby moy_lobby
#endif
#include "gen_beside.h"
#include "gen_psg.h"
#include "moy_rg.h"

#define W 320
#define H 240
#define SND_RATE 22050
#define SND_RING 4096
#define BATCH_MAX 4
#define PART 1000000                    // an update's time, in millionths of a frame
#define ROM_MAX (8u << 20)
#ifndef STATS_FRAMES
#define STATS_FRAMES 3600
#endif

// -- a --prof build: where a frame's time goes -----------------------------------
//
// The time between two calls of gen_prof is the part's that was running:
// the 68000 with the bus it drives, the Z80, the lines' drawing, the FM
// chip's samples, the PSG's, both brought to the stream's rate, and the rest
// (the core between them, and this file), on the emulator's thread: a line's
// or the FM chip's part is what it did there, its waits with it, and the
// second thread's is the time it did not sleep. A line of the log every
// PROF_FRAMES frames gives each a frame, and what the timer itself took.
enum { P_REST, P_68K, P_Z80, P_VDP, P_FM, P_PSG, P_MIX, P_N };
#ifdef GEN_PROF
#define PROF_FRAMES 300
static int64_t g_end_us[2];             // a batch's end: the lines', the FM chip's
static int g_part;
static uint32_t g_part_from, g_part_calls;
static uint64_t g_part_ticks[P_N];

static int64_t prof_now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000000 + t.tv_nsec / 1000;
}

// The parts are timed in ticks: the core's cycle counter where a module may
// read one, since a part changes thousands of times a frame and an S3's
// clock call takes over 2 us. PROF_TICKS to the microsecond.
#ifdef __XTENSA__
#define PROF_TICKS 240
static inline uint32_t prof_tick(void) {
    uint32_t c;
    __asm__ volatile("rsr.ccount %0" : "=a"(c));
    return c;
}
#else
#define PROF_TICKS 1
static inline uint32_t prof_tick(void) {
    return (uint32_t)prof_now();
}
#endif

// The parts timed, a bit each (build.py --prof PART,...): a P4 module may
// read no cycle counter and its clock call takes 4 us, so there a few are
// timed at a time, and the rest is the part's they run inside.
#ifndef GEN_PROF_ONLY
#define GEN_PROF_ONLY 0x7F
#endif

int gen_prof(int part) {
    if (part == g_part || !(GEN_PROF_ONLY >> part & 1)) {
        return g_part;
    }
    uint32_t now = prof_tick();
    int was = g_part;
    g_part_ticks[was] += now - g_part_from;
    g_part_from = now;
    g_part = part;
    g_part_calls++;
    return was;
}

#ifdef GEN_PLAIN_Z80
void gen_z80_sync(ClownMDEmu *clownmdemu, SyncCPUState *sync, cc_u32f target_cycle, cc_bool cpu_not_running,
                  SyncCPUCommonCallback callback, const void *user_data) {
    int was = gen_prof(P_Z80);
    SyncCPUCommon(clownmdemu, sync, target_cycle, cpu_not_running, callback, user_data);
    gen_prof(was);
}
#endif
#else
#define gen_prof(part) (part)
#endif

static ClownMDEmu *g_emu;
static char g_rom[64] = "rom.md";
static int g_ready;                     // a game loaded
static const char *g_why = "This ROM did not load.";
static int g_rate = 60;                 // the console's frames a second: 50 for a PAL game

// -- the cartridge -------------------------------------------------------------
//
// The core reads a cartridge as the 68000's words, in this machine's byte
// order. A file is the ROM as it is (.md, .gen, .bin), or a copier's (.smd):
// a 512-byte header, then 16 KB blocks, each the block's odd bytes and then
// its even ones.

#define SMD_HEAD 512
#define SMD_BLOCK 16384

static cc_u16l *g_words;
static uint32_t g_word_n;

static int32_t rom_read(uint32_t at, uint8_t *dst, uint32_t n) {
    int32_t got = moy_read(g_rom, (int32_t)strlen(g_rom), (int32_t)at, dst, (int32_t)n);
    return got < 0 ? 0 : got;
}

static int rom_load(void) {
    int32_t size = moy_read(g_rom, (int32_t)strlen(g_rom), 0, NULL, 0);
    uint8_t head[SMD_HEAD];
    if (size < 0x200 || (uint32_t)size > ROM_MAX || rom_read(0, head, sizeof head) != sizeof head) {
        g_why = "This is not a Mega Drive ROM.";
        return 0;
    }
    int smd = size % SMD_BLOCK == SMD_HEAD && head[8] == 0xAA && head[9] == 0xBB;
    uint32_t bytes = smd ? (uint32_t)size - SMD_HEAD : (uint32_t)size;
    g_word_n = (bytes + 1) / 2;
    g_words = calloc(g_word_n, sizeof *g_words);
    uint8_t *block = malloc(SMD_BLOCK);
    if (g_words == NULL || block == NULL) {
        g_why = "No memory for this ROM.";
        return 0;
    }
    for (uint32_t at = 0; at < bytes; at += SMD_BLOCK) {
        uint32_t n = (uint32_t)rom_read(at + (smd ? SMD_HEAD : 0), block, SMD_BLOCK);
        cc_u16l *out = g_words + at / 2;
        for (uint32_t i = 0; i < SMD_BLOCK / 2 && at / 2 + i < g_word_n; i++) {
            unsigned hi = smd ? block[SMD_BLOCK / 2 + i] : block[2 * i];
            unsigned lo = smd ? block[i] : block[2 * i + 1];
            out[i] = (cc_u16l)(2 * i < n ? hi << 8 | lo : 0);
        }
    }
    free(block);
    // A cartridge's header says "SEGA" where the console's lock looks for it.
    if ((g_words[0x100 / 2] != 0x5345 || g_words[0x102 / 2] != 0x4741) &&
        (g_words[0x100 / 2] != 0x2053 || g_words[0x102 / 2] != 0x4547)) {
        g_why = "This is not a Mega Drive ROM.";
        return 0;
    }
    return 1;
}

// The consoles a cartridge says it plays on, at its header's 0x1F0: the
// letters J, U and E, or one hex digit of the same three (1, 4 and 8). The
// console here is the Americas' where the game takes it, then Europe's (50
// frames a second), then Japan's.
static void region(ClownMDEmu_Configuration *c) {
    unsigned at = 0;
    for (int i = 0; i < 3; i++) {
        unsigned ch = (g_words[(0x1F0 + i) / 2] >> (i & 1 ? 0 : 8)) & 0xFFu;
        at |= ch == 'J' ? 1u : ch == 'U' ? 4u : ch == 'E' ? 8u : 0u;
    }
    if (at == 0) {
        unsigned ch = g_words[0x1F0 / 2] >> 8;
        at = ch >= '0' && ch <= '9' ? ch - '0' : ch >= 'A' && ch <= 'F' ? ch - 'A' + 10u : 0u;
    }
    c->region = CLOWNMDEMU_REGION_OVERSEAS;
    c->tv_standard = CLOWNMDEMU_TV_STANDARD_NTSC;
    if ((at & 4u) == 0 && (at & 8u) != 0) {
        c->tv_standard = CLOWNMDEMU_TV_STANDARD_PAL;
        g_rate = 50;
    } else if ((at & 4u) == 0 && (at & 1u) != 0) {
        c->region = CLOWNMDEMU_REGION_DOMESTIC;
    }
}

// -- the picture ---------------------------------------------------------------
//
// The core draws a line at a time, in the console's colour indices, at the
// width the game set: 256 or 320, by 224 lines, or 240 on a PAL console. A
// line is turned to RGB565 as it comes, with the palette as it stands at
// that line, into a picture of the game's own size, which the console
// scales to the canvas's width (cart.h's blit565_sized) or, where it takes
// none, scale() does. A drawn frame has a picture to itself of three in
// turn: the one draw() holds, the one before, which the console may still be
// showing, and the one the emulator draws into. An interlaced
// frame's two fields are 448 lines: the even ones make the picture.
//
// THE BATCH. An update runs the frames its time is worth and shows the last:
// the core draws the lines of that frame alone (its call to draw one comes
// here first, gen_core.c, and drawing moves nothing a game can read), so a
// console too slow to draw sixty a second still runs sixty.

static uint16_t g_pal[VDP_TOTAL_COLOURS];
static int g_pal_moved;                 // a colour changed since a line last kept them
#define PICS 3
static uint16_t g_pic[PICS][W * H];
static uint16_t g_screen[W * H];
static int g_cur;                       // the picture the emulator draws into
static int g_pw, g_ph;                  // its size, the frame's first line's
static const uint16_t *g_own;           // the last picture drawn, for draw(), g_ow by g_oh
static int g_ow, g_oh;
static int g_drawn;                     // the frame the emulator runs is one that is shown
static int g_sized = 1;                 // the console scales a picture of another size
static uint32_t g_emulated, g_shown;
static float g_secs;

static void colour(void *user, cc_u16f index, cc_u16f c) {
    (void)user;
    unsigned r = c & 0xFu, g = (c >> 4) & 0xFu, b = (c >> 8) & 0xFu;
    g_pal_moved = 1;
    g_pal[index] = (uint16_t)((r << 12 | r >> 3 << 11) | (g << 7 | g >> 2 << 5) | (b << 1 | b >> 3));
}

// Line `y` of the picture is of `w` pixels: a line narrower than the first,
// or a frame of fewer lines than it began with, is black where the core
// draws nothing, not what an older picture had there.
static int g_rows;                      // the lines the picture has so far

static uint16_t *line_at(int y, int w) {
    uint16_t *dst = g_pic[g_cur] + (size_t)y * (size_t)g_pw;
    if (w < g_pw) {
        memset(dst + w, 0, (size_t)(g_pw - w) * sizeof *dst);
    }
    g_rows = y + 1;
    return dst;
}

static void picture_end(void) {
    if (g_pw > 0 && g_rows < g_ph) {
        memset(g_pic[g_cur] + (size_t)g_rows * (size_t)g_pw, 0,
               (size_t)(g_ph - g_rows) * (size_t)g_pw * sizeof g_pic[0][0]);
    }
}

// A piece of a line: its pixels from `left` to `right` (the window plane's
// part, then the scrolling plane's).
static void line(void *user, cc_u16f y, const cc_u8l *px, cc_u16f left, cc_u16f right, cc_u16f w,
                 cc_u16f h) {
    (void)user;
    if (h > H) {
        if (y & 1u) {
            return;
        }
        y >>= 1;
        h >>= 1;
    }
    if (y == 0 || g_pw == 0) {
        g_pw = w > W ? W : (int)w;
        g_ph = (int)h;
    }
    if ((int)y >= g_ph) {
        return;
    }
    uint16_t *dst = line_at((int)y, (int)w);
    unsigned end = right > (unsigned)g_pw ? (unsigned)g_pw : right;
    for (unsigned x = left; x < end; x++) {
        dst[x] = g_pal[px[x]];
    }
}

#ifndef GEN_PLAIN_VDP
// The colours each line taken has: a copy a line shares with the last until
// one changes, of PALS in turn.
#define PALS 16
static uint16_t g_pals[PALS][VDP_TOTAL_COLOURS];
static uint32_t g_pal_at, g_pals_used;

static const uint16_t *line_pal(void) {
    if (g_pal_moved) {
        if (__atomic_load_n(&g_gen_lines_behind, __ATOMIC_ACQUIRE) == 0) {
            g_pals_used = 0;
        } else if (++g_pals_used == PALS) {
            gen_lines_settle();         // the next copy is one a line may still want
            g_pals_used = 0;
        }
        g_pal_at = (g_pal_at + 1) % PALS;
        memcpy(g_pals[g_pal_at], g_pal, sizeof g_pal);
        g_pal_moved = 0;
    }
    return g_pals[g_pal_at];
}

// Where line `y` of a picture w by h goes, as line() has it.
static uint16_t *line_place(unsigned y, unsigned w, unsigned h) {
    if (h > H) {
        if (y & 1u) {
            return NULL;
        }
        y >>= 1;
        h >>= 1;
    }
    if (y == 0 || g_pw == 0) {
        g_pw = w > W ? W : (int)w;
        g_ph = (int)h;
    }
    return (int)y < g_ph ? line_at((int)y, (int)w) : NULL;
}

static void line_post(VDP *vdp, unsigned y) {
    const VDP_State *s = &vdp->state;
    unsigned w = VDP_GetScreenWidthInPixels(s);
    gen_line_t *l = gen_line_next();
    gen_line_take(vdp, l, y, gen_lines_settle);
    l->dst = line_place(y, w, (VDP_GetScreenHeightInTiles(s) * 8u) << s->double_resolution_enabled);
    l->room = (uint16_t)g_pw;
    l->pal = line_pal();
    gen_line_give();
}
#endif

// The core's call to draw a line (gen_core.c).
void gen_vdp_end_scanline(VDP *vdp, cc_u16f scanline, VDP_ScanlineRenderedCallback done, const void *user) {
    if (!g_drawn) {
        return;
    }
    int was = gen_prof(P_VDP);
#ifndef GEN_PLAIN_VDP
    if (gen_line_can(vdp)) {
        line_post(vdp, (unsigned)scanline);
        gen_prof(was);
        return;
    }
    gen_lines_settle();
#endif
    VDP_EndScanline(vdp, scanline, done, user);
    gen_prof(was);
}

// The picture at the canvas's width, centred in its height: 256 columns
// make 320, four pixels five, the first doubled.
static void scale(void) {
    int top = (H - g_oh) / 2;
    memset(g_screen, 0, sizeof g_screen);
    for (int y = 0; y < g_oh; y++) {
        const uint16_t *src = g_own + (size_t)y * (size_t)g_ow;
        uint16_t *dst = g_screen + (size_t)(top + y) * W;
        if (g_ow == W) {
            memcpy(dst, src, W * sizeof *dst);
            continue;
        }
        for (int x = 0; x + 4 <= g_ow && x / 4 * 5 + 5 <= W; x += 4, dst += 5) {
            dst[0] = src[x];
            dst[1] = src[x];
            dst[2] = src[x + 1];
            dst[3] = src[x + 2];
            dst[4] = src[x + 3];
        }
    }
}

// -- the sound: each chip at its own rate in, mono at the stream's out ---------
//
// The core asks for the samples a chip owes before each write to it, the
// YM2612's in stereo at 53 kHz and the SN76489's at 224 kHz. Each is
// averaged down to the stream's rate, the mean of the samples an output one
// spans, and the two are mixed at the levels the core names.

typedef struct {
    uint32_t rate, phase;               // the chip's samples a second
    int32_t sum, n;
    int16_t out[SND_RING];              // a ring: the FM chip's is made on another thread
    uint32_t put, got;                  // counts, the maker's and the stream's
} voice_t;

static voice_t g_fm, g_psg;

static void voice_put(voice_t *v, int32_t s) {
    v->sum += s;
    v->n++;
    v->phase += SND_RATE;
    if (v->phase >= v->rate) {
        v->phase -= v->rate;
        if (v->put - __atomic_load_n(&v->got, __ATOMIC_ACQUIRE) < SND_RING) {
            v->out[v->put % SND_RING] = (int16_t)(v->sum / v->n);
            __atomic_store_n(&v->put, v->put + 1, __ATOMIC_RELEASE);
        }
        v->sum = v->n = 0;
    }
}

#ifndef GEN_PLAIN_PSG
// The same of a sample that stands for `n` of the chip's.
static void voice_hold(voice_t *v, int32_t s, uint32_t n) {
    while (n > 0) {
        uint32_t left = (v->rate - v->phase - 1) / SND_RATE;    // before the one that ends an output one
        if (left >= n) {
            v->sum += s * (int32_t)n;
            v->n += (int32_t)n;
            v->phase += n * SND_RATE;
            return;
        }
        v->sum += s * (int32_t)left;
        v->n += (int32_t)left;
        v->phase += left * SND_RATE;
        voice_put(v, s);
        n -= left + 1;
    }
}

static void psg_level(int32_t s, uint32_t n) {
    voice_hold(&g_psg, s / CLOWNMDEMU_PSG_VOLUME_DIVISOR, n);
}
#endif

#define CHUNK 256

void gen_fm_made(const cc_s16l *s, uint32_t n) {
    for (uint32_t i = 0; i < n; i++) {
        voice_put(&g_fm, (s[2 * i] + s[2 * i + 1]) / (2 * CLOWNMDEMU_FM_VOLUME_DIVISOR));
    }
}

static void fm_due(void *user, ClownMDEmu *emu, size_t frames,
                   void (*make)(ClownMDEmu *emu, cc_s16l *out, size_t frames)) {
    (void)user;
    int was = gen_prof(P_FM);
#ifndef GEN_PLAIN_FM
    (void)make;
    gen_fm_run(&emu->fm, (uint32_t)frames);
#else
    cc_s16l buf[CHUNK * CLOWNMDEMU_FM_CHANNEL_COUNT];
    while (frames > 0) {
        size_t n = frames < CHUNK ? frames : CHUNK;
        memset(buf, 0, sizeof buf);
        make(emu, buf, n);
        int chip = gen_prof(P_MIX);
        gen_fm_made(buf, (uint32_t)n);
        gen_prof(chip);
        frames -= n;
    }
#endif
    gen_prof(was);
}

static void psg_due(void *user, ClownMDEmu *emu, size_t frames,
                    void (*make)(ClownMDEmu *emu, cc_s16l *out, size_t frames)) {
    (void)user;
    int was = gen_prof(P_PSG);
#ifndef GEN_PLAIN_PSG
    (void)make;
    gen_psg_run(&emu->psg, (uint32_t)frames, psg_level);
#else
    cc_s16l buf[CHUNK];
    while (frames > 0) {
        size_t n = frames < CHUNK ? frames : CHUNK;
        memset(buf, 0, sizeof buf);
        make(emu, buf, n);
        int chip = gen_prof(P_MIX);
        for (size_t i = 0; i < n; i++) {
            voice_put(&g_psg, buf[i] / CLOWNMDEMU_PSG_VOLUME_DIVISOR);
        }
        gen_prof(chip);
        frames -= n;
    }
#endif
    gen_prof(was);
}

#ifdef GEN_PROOF
static void proof_sound(const int16_t *pcm, uint32_t n);
#endif

// What both chips have made, mixed, to the stream. The FM chip's may trail
// the frame it is of (gen_beside.c), and the other's waits for it.
static void sound_out(void) {
    static int16_t mix[SND_RING];
    uint32_t fm = __atomic_load_n(&g_fm.put, __ATOMIC_ACQUIRE) - g_fm.got, psg = g_psg.put - g_psg.got;
    uint32_t n = fm < psg ? fm : psg;
    if (n == 0) {
        return;
    }
    for (uint32_t i = 0; i < n; i++) {
        int32_t s = g_fm.out[(g_fm.got + i) % SND_RING] + g_psg.out[(g_psg.got + i) % SND_RING];
        mix[i] = (int16_t)(s > 32767 ? 32767 : s < -32768 ? -32768 : s);
    }
    __atomic_store_n(&g_fm.got, g_fm.got + n, __ATOMIC_RELEASE);
    g_psg.got += n;
#ifdef GEN_PROOF
    proof_sound(mix, n);
#endif
    moy_snd(mix, (int32_t)n);
}

// -- the pads ----------------------------------------------------------------------
//
// A six-button pad in each port, which the core's pad always is. The
// console's B is the pad's B and its A the pad's C, the two a game is played
// with, side by side as they are on the pad; Y, beside B, is the pad's A.
// The pad's upper row is L, X and R for X, Y and Z, and Select is its Mode.
// A game reads the buttons its update took, whenever in the frame it asks.

static uint32_t g_pad[2];

static void read_pads(void) {
    static const struct {
        int btn, id;
    } MAP[] = {
        {MOY_UP, CLOWNMDEMU_BUTTON_UP},       {MOY_DOWN, CLOWNMDEMU_BUTTON_DOWN},
        {MOY_LEFT, CLOWNMDEMU_BUTTON_LEFT},   {MOY_RIGHT, CLOWNMDEMU_BUTTON_RIGHT},
        {MOY_Y, CLOWNMDEMU_BUTTON_A},         {MOY_B, CLOWNMDEMU_BUTTON_B},
        {MOY_A, CLOWNMDEMU_BUTTON_C},         {MOY_L, CLOWNMDEMU_BUTTON_X},
        {MOY_X, CLOWNMDEMU_BUTTON_Y},         {MOY_R, CLOWNMDEMU_BUTTON_Z},
        {MOY_START, CLOWNMDEMU_BUTTON_START}, {MOY_RUN, CLOWNMDEMU_BUTTON_START},
        {MOY_SELECT, CLOWNMDEMU_BUTTON_MODE},
    };
    for (int p = 0; p < 2; p++) {
        uint32_t pad = 0;
        for (size_t i = 0; i < sizeof MAP / sizeof MAP[0]; i++) {
            if (moy_btn(MAP[i].btn, p)) {
                pad |= 1u << MAP[i].id;
            }
        }
        g_pad[p] = pad;
    }
}

static cc_bool pad(void *user, cc_u8f player, ClownMDEmu_Button button) {
    (void)user;
    return player < 2 && (g_pad[player] >> button & 1u) != 0;
}

// -- what a cartridge alone never asks for: a Mega CD's disc and its saves ---------

static void cd_seeked(void *user, cc_u32f sector) {
    (void)user, (void)sector;
}

static void cd_sector(void *user, cc_u16l *out) {
    (void)user, (void)out;
}

static cc_bool cd_track(void *user, cc_u16f track, ClownMDEmu_CDDAMode mode) {
    (void)user, (void)track, (void)mode;
    return cc_false;
}

static size_t cd_audio(void *user, cc_s16l *out, size_t frames) {
    (void)user, (void)out, (void)frames;
    return 0;
}

static void cd_due(void *user, ClownMDEmu *emu, size_t frames,
                   void (*make)(ClownMDEmu *emu, cc_s16l *out, size_t frames)) {
    (void)user, (void)emu, (void)frames, (void)make;
}

static cc_bool file_named(void *user, const char *name) {
    (void)user, (void)name;
    return cc_false;
}

static cc_s16f file_read(void *user) {
    (void)user;
    return -1;
}

static void file_written(void *user, cc_u8f byte) {
    (void)user, (void)byte;
}

static void file_closed(void *user) {
    (void)user;
}

static cc_bool file_size(void *user, const char *name, size_t *size) {
    (void)user, (void)name, (void)size;
    return cc_false;
}

static const ClownMDEmu_Callbacks CALLBACKS = {
    .colour_updated = colour,
    .scanline_rendered = line,
    .input_requested = pad,
    .fm_audio_to_be_generated = fm_due,
    .psg_audio_to_be_generated = psg_due,
    .pcm_audio_to_be_generated = cd_due,
    .cdda_audio_to_be_generated = cd_due,
    .cd_seeked = cd_seeked,
    .cd_sector_read = cd_sector,
    .cd_track_seeked = cd_track,
    .cd_audio_read = cd_audio,
    .save_file_opened_for_reading = file_named,
    .save_file_read = file_read,
    .save_file_opened_for_writing = file_named,
    .save_file_written = file_written,
    .save_file_closed = file_closed,
    .save_file_removed = file_named,
    .save_file_size_obtained = file_size,
};

// -- the cart's hooks ----------------------------------------------------------------

#ifdef __wasm__
// The core's exit or abort (moy_wasi.c): a trap, which the console shows as
// the cart's error, its log line before it.
_Noreturn void moy_rg_halt(int32_t code) {
    fprintf(stderr, "gen: the core ended (%d)\n", (int)code);
    __builtin_trap();
}
#endif

// A match's emulator reads its ROM and nothing else (moy_rg.h).
int moy_rg_readable(const char *name) {
    return !moy_rg_match() || strcmp(name, g_rom) == 0;
}

#ifdef MOY_RG_STATE
// The machine's memory as one number (moy_rg.h): the 68000's RAM, the
// Z80's, and the video memory.
static void state_put(void) {
    uint32_t h = 2166136261u;
    for (size_t i = 0; i < sizeof g_emu->state.m68k.ram / sizeof g_emu->state.m68k.ram[0]; i++) {
        h = (h ^ g_emu->state.m68k.ram[i]) * 16777619u;
    }
    for (size_t i = 0; i < sizeof g_emu->state.z80.ram; i++) {
        h = (h ^ g_emu->state.z80.ram[i]) * 16777619u;
    }
    for (size_t i = 0; i < sizeof g_emu->vdp.state.vram; i++) {
        h = (h ^ g_emu->vdp.state.vram[i]) * 16777619u;
    }
    moy_rg_state_put(h);
}
#endif

#ifdef GEN_PROOF
// A --proof build (build.py) says what it played, so a board's log is held to
// this machine's: every PROOF_FRAMES frames the machine's memory and the
// frame's picture, which is always drawn, and every PROOF_SAMPLES samples all
// the sound so far. With no button pressed both play the same.
#define PROOF_FRAMES 200
#define PROOF_SAMPLES 80000
static uint32_t g_proof_frame;

static uint32_t proof_hash(uint32_t h, const void *p, size_t n) {
    const uint8_t *b = p;
    for (size_t i = 0; i < n; i++) {
        h = (h ^ b[i]) * 16777619u;
    }
    return h;
}

static void proof_picture(const uint16_t *pic, int w, int h) {
    uint32_t m = proof_hash(2166136261u, g_emu->state.m68k.ram, sizeof g_emu->state.m68k.ram);
    m = proof_hash(m, g_emu->state.z80.ram, sizeof g_emu->state.z80.ram);
    m = proof_hash(m, g_emu->vdp.state.vram, sizeof g_emu->vdp.state.vram);
    fprintf(stderr, "gen proof: frame %u memory %08x picture %dx%d %08x\n", (unsigned)g_proof_frame, (unsigned)m, w, h,
            (unsigned)proof_hash(2166136261u, pic, (size_t)(w * h) * sizeof *pic));
}

static void proof_sound(const int16_t *pcm, uint32_t n) {
    static uint32_t h = 2166136261u, had;
    for (uint32_t i = 0; i < n; i++) {
        h = proof_hash(h, &pcm[i], sizeof pcm[i]);
        if (++had % PROOF_SAMPLES == 0) {
            fprintf(stderr, "gen proof: sound %u %08x\n", (unsigned)had, (unsigned)h);
        }
    }
}
#endif

#ifdef GEN_PROF
static void prof_batch(int n, int64_t from) {
    static uint32_t frames, drawn;
    static int64_t idle, left, awake;
    idle += left != 0 ? from - left : 0;
    awake = left != 0 ? awake : gen_beside_awake(from);
    left = prof_now();
    frames += (uint32_t)n;
    drawn++;
    if (frames < PROF_FRAMES) {
        return;
    }
    // Each part's microseconds an emulated frame, the drawing's a drawn one,
    // the batch's end, and the time the emulator stood between two.
    int64_t t = prof_now();
    for (int i = 0; i < 1000; i++) {
        gen_prof(P_REST);
    }
    uint32_t ns = (uint32_t)(prof_now() - t), switches = g_part_calls - 1000;
#define EACH(p) (unsigned)(g_part_ticks[p] / PROF_TICKS / frames)
    fprintf(stderr, "gen prof: %u frames %u drawn; us a frame: 68k %u z80 %u fm %u psg %u mix %u rest %u; "
            "vdp %u a drawn frame; an update: lines %u fm %u, stood %u; beside %u a frame; timer %u x %u ns\n",
            (unsigned)frames, (unsigned)drawn, EACH(P_68K), EACH(P_Z80), EACH(P_FM), EACH(P_PSG), EACH(P_MIX),
            EACH(P_REST), (unsigned)(g_part_ticks[P_VDP] / PROF_TICKS / drawn), (unsigned)(g_end_us[0] / drawn),
            (unsigned)(g_end_us[1] / drawn), (unsigned)(idle / drawn),
            (unsigned)((uint32_t)(gen_beside_awake(t) - awake) / frames), (unsigned)(switches / frames), (unsigned)ns);
    awake = gen_beside_awake(t);
    g_part_calls = 0;
    memset(g_part_ticks, 0, sizeof g_part_ticks);
    memset(g_end_us, 0, sizeof g_end_us);
    frames = drawn = 0;
    idle = 0;
    left = prof_now();
}
#endif

// THE FRAMES OF AN UPDATE. An update runs its frames itself, then shows the
// last of them. With GEN_AHEAD (`build.py --ahead`) the emulator has a thread
// of its own on a chip: an update takes the frames the one before asked for,
// their picture and their sound, and asks for its own, which run while the
// console draws and shows the ones taken, so what a button does is seen an
// update later, as with the cart's other cores (step_pthread.c); in a match,
// or with no thread to be had, an update runs them itself there too. The
// frames are the same either way, each with its own update's buttons.
static int g_asked;                     // the frames the emulator is to run
static int g_ran;                       // and those it has, that no update took

static void batch_run(void) {
#ifdef GEN_PROF
    int64_t from = prof_now();
    g_part_from = prof_tick();
#endif
    for (int i = 0; i < g_asked; i++) {
        g_drawn = i + 1 == g_asked;
        g_pw = g_drawn ? 0 : g_pw;
        ClownMDEmu_Iterate(g_emu);
        moy_rg_save_frame();
    }
#ifdef GEN_PROF
    gen_prof(P_REST);
    int64_t lines = prof_now();
#endif
    gen_lines_settle();                 // the picture is whole
    picture_end();
#ifdef GEN_PROF
    int64_t fm = prof_now();
#endif
    gen_fm_flush(0);
#ifdef GEN_PROF
    g_end_us[0] += fm - lines;
    g_end_us[1] += prof_now() - fm;
    prof_batch(g_asked, from);
#endif
#ifdef GEN_PROOF
    if (g_proof_frame % PROOF_FRAMES == 0) {
        proof_picture(g_pic[g_cur], g_pw, g_pw > 0 ? g_ph : 0);
    }
#endif
    g_ran = g_asked;
}

static int g_ahead;                     // the emulator has its thread
#if defined GEN_AHEAD && !defined __wasm__
// Held empty, an unlock the wake (step_pthread.c): the emulator's for frames
// to run, and the update's for them to have run.
static pthread_mutex_t g_go = PTHREAD_MUTEX_INITIALIZER, g_done = PTHREAD_MUTEX_INITIALIZER;
static int g_out;                       // frames asked for and not waited for

static void *emulator(void *arg) {
    (void)arg;
    for (;;) {
        pthread_mutex_lock(&g_go);
        batch_run();
        pthread_mutex_unlock(&g_done);
    }
    return NULL;
}

static void batch_start(void) {
    g_out = 1;
    pthread_mutex_unlock(&g_go);
}

// Also as the module ends, before its save is looked at a last time.
static void batch_wait(void) {
    if (g_out) {
        pthread_mutex_lock(&g_done);
        g_out = 0;
    }
}

static void ahead_start(void) {
    pthread_t thread;
    pthread_mutex_lock(&g_go);
    pthread_mutex_lock(&g_done);
    if (pthread_create(&thread, NULL, emulator, NULL) == 0) {
        pthread_detach(thread);
        g_ahead = 1;
        atexit(batch_wait);
    }
}
#else
static void batch_start(void) {
}

static void batch_wait(void) {
}

static void ahead_start(void) {
}
#endif

// The frames that ran, for draw() and the stream.
static void batch_take(void) {
    batch_wait();
    if (g_ran == 0) {
        return;
    }
    if (g_pw > 0) {
        g_own = g_pic[g_cur];
        g_ow = g_pw;
        g_oh = g_ph;
        g_cur = (g_cur + 1) % PICS;
        g_shown++;
    }
    g_emulated += (uint32_t)g_ran;
    g_ran = 0;
    sound_out();
}

// The cartridge's battery memory (moy_rg.h, THE SAVE), where its header says
// it has one: the core's own, as the 68000 addresses it, so a RAM on one half
// of the bus keeps the other half's bytes 0. The core has no EEPROM, and a
// game that saves to one keeps nothing.
static void save_open(void) {
    if (!g_emu->state.external_ram.non_volatile || g_emu->state.external_ram.data_size == 1 ||
        g_emu->state.external_ram.device_type == 2) {
        return;
    }
    moy_rg_save_t save = {g_emu->state.external_ram.buffer, g_emu->state.external_ram.size, NULL, 0, NULL};
    moy_rg_save_open(g_rom, &save);
}

void init(void) {
    // The file the console opened the cart with, `open.<ext>`
    // (runtime/system/cart_modules.py); `rom.md` where none (run_host.py).
    int32_t n = moy_list("open.", 5, 0, g_rom, sizeof(g_rom) - 1);
    g_rom[n > 0 && n < (int32_t)sizeof(g_rom) ? n : (int32_t)strlen(g_rom)] = 0;
    (void)moy_rg_match();               // as the run started
    g_emu = calloc(1, sizeof *g_emu);
    if (g_emu == NULL) {
        g_why = "No memory for the console.";
        return;
    }
    if (!rom_load()) {
        fprintf(stderr, "gen: %s: %s\n", g_rom, g_why);
        return;
    }
    static ClownMDEmu_InitialConfiguration config;
    region(&config.general);
    config.general.low_pass_filter_disabled = cc_true;      // voice_put's mean is the filter
    g_fm.rate = g_rate == 50 ? CLOWNMDEMU_FM_SAMPLE_RATE_PAL : CLOWNMDEMU_FM_SAMPLE_RATE_NTSC;
    g_psg.rate = g_rate == 50 ? CLOWNMDEMU_PSG_SAMPLE_RATE_PAL : CLOWNMDEMU_PSG_SAMPLE_RATE_NTSC;
    ClownMDEmu_Constant_Initialise();
    ClownMDEmu_Initialise(g_emu, &config, &CALLBACKS);
    ClownMDEmu_SetCartridge(g_emu, g_words, g_word_n);
    ClownMDEmu_HardReset(g_emu, cc_true, cc_false);
    if (!gen_beside_start(g_emu)) {
        g_why = "No memory for the console.";
        return;
    }
    save_open();
    if (!moy_rg_match()) {
        ahead_start();
    }
    g_ready = 1;
}

#ifndef __wasm__
// Waits `us` microseconds: asleep for all but its end (a board's sleep ends
// on a scheduler tick), then on the clock.
static void wait_for(int64_t us) {
    struct timespec from, now;
    clock_gettime(CLOCK_MONOTONIC, &from);
    if (us > 3000) {
        usleep((useconds_t)(us - 3000));
    }
    do {
        clock_gettime(CLOCK_MONOTONIC, &now);
    } while ((int64_t)(now.tv_sec - from.tv_sec) * 1000000 + (now.tv_nsec - from.tv_nsec) / 1000 < us);
}
#endif

// The time is counted in whole millionths of a frame, so a match's ticks
// are the same frames on every console: one multiply and a cut, nothing a
// compiler may fuse or round otherwise (moy_sdl.c's update).
void update(float dt) {
    static int64_t due;
    static int asked;
    moy_rg_rows();
    if (!g_ready) {
        return;
    }
    if (!asked) {
        // A ROM the library opened to host a match with (LOBBY_CELL): the
        // console's Multiplayer screen over the game this run booted.
        asked = 1;
        if (!moy_rg_match() && moy_pmem(LOBBY_CELL, 0, 0)) {
            moy_pmem(LOBBY_CELL, 0, 1);
            open_lobby();
        }
    }
    batch_take();
    read_pads();
#ifdef MOY_RG_STATE
    state_put();
#endif
    float parts = dt * (float)(g_rate * PART);
    due += parts > 0.0f ? (int64_t)parts : 0;
    int n = (int)(due / PART);
#ifndef __wasm__
    // An update that comes before a frame is due waits for the frame, and
    // the wait is part of the next update's time: a console faster than the
    // game shows each of its pictures once. A match's update never waits:
    // its ticks are its frames.
    if (n == 0 && !moy_rg_match()) {
        wait_for((PART - due) / g_rate);
        n = 1;
    }
#endif
    n = n > BATCH_MAX ? BATCH_MAX : n;
    due = n == BATCH_MAX ? 0 : due - (int64_t)n * PART;
#ifdef GEN_PROOF
    uint32_t to = PROOF_FRAMES - g_proof_frame % PROOF_FRAMES;
    n = (uint32_t)n > to ? (int)to : n;
    g_proof_frame += (uint32_t)n;
#endif
    if (n > 0) {
        g_asked = n;
        if (g_ahead) {
            batch_start();
        } else {
            batch_run();
            batch_take();
        }
    }
    // Emulated against drawn, a line a minute of full-speed play (`dmesg`).
    g_secs += dt;
    if (g_emulated >= STATS_FRAMES) {
        fprintf(stderr, "gen: %u frames, %u drawn in %u ms\n", (unsigned)g_emulated, (unsigned)g_shown,
                (unsigned)(g_secs * 1000.0f));
        g_emulated = g_shown = 0;
        g_secs = 0;
    }
}

void draw(void) {
    if (!g_ready) {
        moy_cls(0);
        moy_print(g_why, (int32_t)strlen(g_why), 4, 4, 8);
        return;
    }
    if (g_own == NULL) {
        moy_cls(0);
        moy_rg_save_draw();
        return;
    }
#ifndef __wasm__
    // A save's notice is drawn over a frame of the canvas's size: nothing
    // draws over one the console scales.
    if (!moy_rg_save_said()) {
        if (g_sized && moy_cart_blit565_sized(g_own, g_ow, g_oh, 0, (H - g_oh) / 2, W, g_oh)) {
            return;
        }
        g_sized = 0;                    // this console scales none: the CPU's from here
    }
#endif
    scale();
    moy_blit565(g_screen);
    moy_rg_save_draw();
}
