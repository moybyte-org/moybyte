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
#include "gen_pages.h"
#include "gen_psg.h"
#include "moy_rg.h"
#include "moy_wait.h"

#define W 320
#define H 240
#define SND_RATE 22050
#define SND_RING 4096
#define ROM_MAX (8u << 20)
#define PAGES_LEAST ((768u << 10) / GEN_PAGE)   // of a cartridge in pages, those held at the least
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
// second thread's is the time it did not sleep; a write to video memory that
// waits for the lines before it is the wait's. A line of the log every
// PROF_FRAMES frames gives each a frame, and what the timer itself took.
enum { P_REST, P_68K, P_Z80, P_VDP, P_FM, P_PSG, P_MIX, P_WAIT, P_N };
#ifdef GEN_PROF
#define PROF_FRAMES 300
static int g_part;
static uint32_t g_part_from, g_part_core, g_part_calls;
static uint64_t g_part_ticks[P_N];

static int64_t prof_now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000000 + t.tv_nsec / 1000;
}

// The parts are timed in ticks: the core's cycle counter where a module may
// read one, since a part changes thousands of times a frame and an S3's
// clock call takes over 2 us. PROF_TICKS to the microsecond. Each core has its
// own, so a part the thread changed cores in counts none of its time.
#ifdef __XTENSA__
#define PROF_TICKS 240
static inline uint32_t prof_tick(void) {
    uint32_t c;
    __asm__ volatile("rsr.ccount %0" : "=a"(c));
    return c;
}
static inline uint32_t prof_core(void) {
    uint32_t c;
    __asm__ volatile("rsr.prid %0" : "=a"(c));
    return c;
}
#else
#define PROF_TICKS 1
static inline uint32_t prof_tick(void) {
    return (uint32_t)prof_now();
}
static inline uint32_t prof_core(void) {
    return 0;
}
#endif
static void prof_from(void) {
    g_part_core = prof_core();
    g_part_from = prof_tick();
}

// The parts timed, a bit each (build.py --prof PART,...): a P4 module may
// read no cycle counter and its clock call takes 4 us, so there a few are
// timed at a time, and the rest is the part's they run inside.
#ifndef GEN_PROF_ONLY
#define GEN_PROF_ONLY 0xFF
#endif

int gen_prof(int part) {
    if (part == g_part || !(GEN_PROF_ONLY >> part & 1)) {
        return g_part;
    }
    uint32_t now = prof_tick(), core = prof_core();
    int was = g_part;
    g_part_ticks[was] += core == g_part_core ? now - g_part_from : 0;
    g_part_from = now;
    g_part_core = core;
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

static cc_u16l *g_words;                // NULL where it is in pages (gen_pages.h)
static uint32_t g_word_n;
static int g_smd;

static int32_t rom_read(uint32_t at, uint8_t *dst, uint32_t n) {
    int32_t got = moy_read(g_rom, (int32_t)strlen(g_rom), (int32_t)at, dst, (int32_t)n);
    return got < 0 ? 0 : got;
}

static cc_u16f rom_word(uint32_t at) {
    return g_words != NULL ? g_words[at / 2] : gen_page(at / GEN_PAGE)[at % GEN_PAGE / 2];
}

// `n` bytes of the file, from a whole block of a copier's on, made the
// cartridge's words where they are. `block`, a copier's file's only, is
// SMD_BLOCK bytes.
static void rom_words(cc_u16l *to, uint32_t n, uint8_t *block) {
    for (uint32_t b = 0; g_smd && b < n; b += SMD_BLOCK) {
        memcpy(block, (uint8_t *)to + b, SMD_BLOCK);
        for (uint32_t i = 0; i < SMD_BLOCK / 2; i++) {
            to[b / 2 + i] = (cc_u16l)(block[SMD_BLOCK / 2 + i] << 8 | block[i]);
        }
    }
    for (uint32_t i = 0; !g_smd && i < (n + 1) / 2; i++) {
        const uint8_t *at = (const uint8_t *)&to[i];
        to[i] = (cc_u16l)(at[0] << 8 | at[1]);
    }
}

static uint8_t *g_block[2];             // the emulator's, and the reader's (gen_pages.c)
#ifndef __wasm__
static int page_read(uint32_t from, cc_u16l *to, uint32_t n) {
    if (rom_read(from + (g_smd ? SMD_HEAD : 0), (uint8_t *)to, n) != (int32_t)n) {
        return 0;
    }
    rom_words(to, n, g_block[1]);
    return 1;
}

static void page_must(uint32_t from, cc_u16l *to, uint32_t n) {
    moy_rg_fetch(g_rom, from + (g_smd ? SMD_HEAD : 0), to, n);
    rom_words(to, n, g_block[0]);
}
#else
#define page_read NULL
#define page_must NULL
#endif

static int rom_load(void) {
    int32_t size = moy_read(g_rom, (int32_t)strlen(g_rom), 0, NULL, 0);
    uint8_t head[SMD_HEAD];
    if (size < 0x200 || (uint32_t)size > ROM_MAX || rom_read(0, head, sizeof head) != sizeof head) {
        g_why = "This is not a Mega Drive ROM.";
        return 0;
    }
    g_smd = size % SMD_BLOCK == SMD_HEAD && head[8] == 0xAA && head[9] == 0xBB;
    uint32_t bytes = g_smd ? (uint32_t)size - SMD_HEAD : (uint32_t)size;
    g_word_n = (bytes + 1) / 2;
    for (int i = 0; g_smd && i < 2; i++) {
        if ((g_block[i] = malloc(SMD_BLOCK)) == NULL) {
            return 0;
        }
    }
    // All of it in one block, or, where the console made room for less, or no
    // block is that long, in pages.
    const int kib = moy_rg_opened_kib();
    if (kib < 0 || (uint32_t)kib * 1024u >= bytes) {
        if (kib >= 0) {
            moy_rg_room_spare(g_word_n * sizeof *g_words);
        }
        g_words = calloc(g_word_n, sizeof *g_words);
        moy_rg_room_spare(0);
    }
    if (g_words != NULL) {
        for (uint32_t at = 0; at < bytes; at += SMD_BLOCK) {
            uint32_t n = bytes - at < SMD_BLOCK ? bytes - at : SMD_BLOCK;
            rom_read(at + (g_smd ? SMD_HEAD : 0), (uint8_t *)g_words + at, n);
            rom_words(g_words + at / 2, n, g_block[0]);
        }
    } else {
        static const gen_pages_file_t FILE_OF = {page_read, page_must};
        const uint32_t slots = kib < 0 ? 0 : (uint32_t)kib * 1024u / GEN_PAGE;
        if (!gen_pages_open(&FILE_OF, bytes, slots, slots < PAGES_LEAST ? slots : PAGES_LEAST)) {
            return 0;
        }
    }
    // A cartridge's header says "SEGA" where the console's lock looks for it.
    if ((rom_word(0x100) != 0x5345 || rom_word(0x102) != 0x4741) &&
        (rom_word(0x100) != 0x2053 || rom_word(0x102) != 0x4547)) {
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
        unsigned ch = (rom_word(0x1F0 + (uint32_t)i) >> (i & 1 ? 0 : 8)) & 0xFFu;
        at |= ch == 'J' ? 1u : ch == 'U' ? 4u : ch == 'E' ? 8u : 0u;
    }
    if (at == 0) {
        unsigned ch = rom_word(0x1F0) >> 8;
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
// console too slow to draw sixty a second still runs sixty. The emulator's
// own thread draws as many as the console takes (THE FRAMES OF AN UPDATE).

static uint16_t g_pal[VDP_TOTAL_COLOURS];
static int g_pal_moved;                 // a colour changed since a line last kept them
#define PICS 3
static uint16_t g_pic[PICS][W * H] __attribute__((aligned(16)));
// A PICTURE THAT IS THE CANVAS. An S3's console scales none of its own: it
// would copy the picture into its screen first. There a picture of the
// canvas's width lies centred in one of the canvas's size, the rows around
// it black, and is shown from where it lies.
//
// It is of colour numbers, a byte a pixel, half of what a small memory's bus
// has to take at each step to the glass. Its 256 colours (g_lut) are the
// game's, 64 as they stood at a line, or the 192 of one with the chip's
// shadows: three times 64 a picture, and black. A picture whose colours move
// more often than that, or with a line the core draws, is of RGB565 words
// from there on, what it had of numbers turned to them, and so are the next
// WORDS_FOR.
#if (defined __XTENSA__ && !defined GEN_PROOF) || defined GEN_CENTRED
#define GEN_HELD                        // hold()
enum { CENTRED = 1 };
#else
enum { CENTRED = 0 };
#endif
enum { BANK = 64, BANKS = 3, BLACK = 255, WORDS_FOR = 120 };
static uint8_t g_lut[PICS][256][3];     // RGB
static int g_num[PICS];                 // the picture is of numbers
static int g_banks;                     // the 64s its colours take so far
static int g_words_for;
static int g_cur;                       // the picture the emulator draws into
static int g_pw, g_ph;                  // its size, the frame's first line's
static const void *g_own;               // the last picture drawn, for draw(), g_ow by g_oh
static int g_own_at;                    // which it is
static int g_ow, g_oh;
static int g_drawn;                     // the frame the emulator runs is one that is shown
static int g_sized = 1;                 // the console scales a picture of another size
static uint32_t g_emulated, g_shown;
static float g_secs;

static void colour(void *user, cc_u16f index, cc_u16f c) {
    (void)user;
    unsigned r = c & 0xFu, g = (c >> 4) & 0xFu, b = (c >> 8) & 0xFu;
    uint16_t to = (uint16_t)((r << 12 | r >> 3 << 11) | (g << 7 | g >> 2 << 5) | (b << 1 | b >> 3));
    g_pal_moved |= g_pal[index] != to;
    g_pal[index] = to;
}

// Line `y` of the picture is of `w` pixels: a line narrower than the first,
// or a frame of fewer lines than it began with, is black where the core
// draws nothing, not what an older picture had there.
static int g_rows;                      // the lines the picture has so far

// The rows above a picture of this size in its buffer.
static int rows_above(int w, int h) {
    return CENTRED && w == W ? (H - h) / 2 : 0;
}

// `n` pixels of the picture's buffer from the `at`th on, made black.
static void blacken(int at, int n) {
    if (g_num[g_cur]) {
        memset((uint8_t *)g_pic[g_cur] + at, BLACK, (size_t)n);
    } else {
        memset(g_pic[g_cur] + at, 0, (size_t)n * sizeof g_pic[0][0]);
    }
}

static void *line_at(int y, int w) {
    int at = (rows_above(g_pw, g_ph) + y) * g_pw;
    if (w < g_pw) {
        blacken(at + w, g_pw - w);
    }
    g_rows = y + 1;
    return g_num[g_cur] ? (void *)((uint8_t *)g_pic[g_cur] + at) : g_pic[g_cur] + at;
}

// A picture's first line, which says its size.
static void picture_begin(int w, int h) {
    g_pw = w > W ? W : w;
    g_ph = h;
    g_rows = 0;
    g_num[g_cur] = CENTRED && g_pw == W && g_words_for == 0;
    g_words_for -= g_words_for > 0;
    g_banks = 0;
}

static void picture_end(void) {
    if (g_pw > 0 && g_rows < g_ph) {
        blacken((rows_above(g_pw, g_ph) + g_rows) * g_pw, (g_ph - g_rows) * g_pw);
    }
}

// The rows around it, where this buffer's last picture was of another kind.
static int g_around[PICS][3];           // that kind: its size, and whether of numbers

static void picture_around(void) {
    int above = rows_above(g_pw, g_ph), *was = g_around[g_cur];
    if (above > 0 && (was[0] != g_pw || was[1] != g_ph || was[2] != g_num[g_cur])) {
        blacken(0, above * W);
        blacken((above + g_ph) * W, (H - above - g_ph) * W);
    }
    was[0] = g_pw;
    was[1] = g_ph;
    was[2] = g_num[g_cur];
}

// The picture's lines so far, of numbers, as words where they lie: the last
// pixel first, so none is written over before it is read.
static void words_instead(void) {
    int at = rows_above(g_pw, g_ph) * W;
    uint16_t *to = g_pic[g_cur];
    const uint8_t *from = (const uint8_t *)to;
    gen_lines_settle();
    for (int i = at + g_rows * W; i-- > at;) {
        const uint8_t *c = g_lut[g_cur][from[i]];
        to[i] = (uint16_t)(c[0] >> 3 << 11 | c[1] >> 2 << 5 | c[2] >> 3);
    }
    g_num[g_cur] = 0;
    g_around[g_cur][0] = 0;             // the numbers lay over the words' rows around it
    g_pal_moved = 1;                    // line_pal() has seen none of its colours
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
        picture_begin((int)w, (int)h);
    }
    if ((int)y >= g_ph) {
        return;
    }
    if (g_num[g_cur]) {
        words_instead();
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
#define PALS 32
static uint16_t g_pals[PALS][VDP_TOTAL_COLOURS];
static uint32_t g_pal_at, g_pals_used;

static const uint16_t *line_pal(unsigned background) {
    static unsigned had;
    if (g_pal_moved || background != had) {
        if (gen_lines_behind() == 0) {
            g_pals_used = 0;
        } else if (++g_pals_used == PALS) {
            gen_lines_settle();         // the next copy is one a line may still want
            g_pals_used = 0;
        }
        g_pal_at = (g_pal_at + 1) % PALS;
        memcpy(g_pals[g_pal_at], g_pal, sizeof g_pal);
        for (unsigned i = 0; i < VDP_TOTAL_COLOURS; i += VDP_PALETTE_LINE_LENGTH) {
            g_pals[g_pal_at][i] = g_pal[i / 64u * 64u + background];
        }
        had = background;
        g_pal_moved = 0;
    }
    return g_pals[g_pal_at];
}

// Where in the picture's colours a line's begin, made if they moved since the
// last: under 0 where there is no more room.
static int bank_of(unsigned background, int shade) {
    static unsigned had;
    static int base, took;
    const int want = shade ? 3 : 1;
    if (g_banks != 0 && !g_pal_moved && background == had && want <= took) {
        return base;
    }
    if (g_banks + want > BANKS) {
        return -1;
    }
    uint8_t (*to)[3] = &g_lut[g_cur][g_banks * BANK];
    for (int i = 0; i < want * BANK; i++) {
        unsigned c = g_pal[i % VDP_PALETTE_LINE_LENGTH == 0 ? i / BANK * BANK + (int)background : i];
        to[i][0] = (uint8_t)(c >> 11 << 3);
        to[i][1] = (uint8_t)(c >> 5 << 2);
        to[i][2] = (uint8_t)(c << 3);
    }
    base = g_banks * BANK;
    took = want;
    g_banks += want;
    had = background;
    g_pal_moved = 0;
    return base;
}

// Where line `y` of a picture w by h goes, as line() has it.
static void *line_place(unsigned y, unsigned w, unsigned h) {
    if (h > H) {
        if (y & 1u) {
            return NULL;
        }
        y >>= 1;
        h >>= 1;
    }
    if (y == 0 || g_pw == 0) {
        picture_begin((int)w, (int)h);
    }
    return (int)y < g_ph ? line_at((int)y, (int)w) : NULL;
}

static void line_post(VDP *vdp, unsigned y) {
    const VDP_State *s = &vdp->state;
    unsigned w = VDP_GetScreenWidthInPixels(s);
    gen_line_t *l = gen_line_next();
    gen_line_take(vdp, l, y);
    l->dst = line_place(y, w, (VDP_GetScreenHeightInTiles(s) * 8u) << s->double_resolution_enabled);
    l->room = (uint16_t)g_pw;
    l->base = -1;
    if (l->dst != NULL && g_num[g_cur]) {
        l->base = bank_of(s->background_colour, s->shadow_highlight_enabled && s->display_enabled);
        if (l->base < 0) {
            words_instead();
            g_words_for = WORDS_FOR;
            l->dst = line_at(g_rows - 1, (int)w);
        }
    }
    l->pal = l->base < 0 ? line_pal(s->background_colour) : NULL;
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
    gen_line_core(vdp, gen_lines_settle(), scanline, done, user);
#else
    VDP_EndScanline(vdp, scanline, done, user);
#endif
    gen_prof(was);
}

// The picture at the canvas's width, centred in its height: 256 columns
// make 320, four pixels five, the first doubled. NULL with no memory for it.
static const uint16_t *scale(void) {
    static uint16_t *screen;
    int top = (H - g_oh) / 2;
    if (screen == NULL && (screen = malloc(W * H * sizeof *screen)) == NULL) {
        return NULL;
    }
    memset(screen, 0, W * H * sizeof *screen);
    for (int y = 0; y < g_oh; y++) {
        const uint16_t *src = (const uint16_t *)g_own + (size_t)y * (size_t)g_ow;
        uint16_t *dst = screen + (size_t)(top + y) * W;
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
    return screen;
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

// The emulator's thread and the console's frames come unevenly, so a stream
// found empty takes two frames' silence first; and a game's second is a little
// longer than 60 of its frames, so one that holds more than four, which is
// only delay, loses one sample of 200 to the one before it.
static int g_even;                      // the emulator has its thread
static uint32_t sound_even(int16_t *pcm, uint32_t n) {
    static const int16_t quiet[4 * SND_RATE / 60];
    const int lead = gen_paged ? 4 : 2;     // the frames of sound kept: more where one may wait for the card
    static int32_t depth;
    static uint32_t at;
    int32_t room = moy_snd(pcm, 0);
    depth = depth == 0 ? room : depth;
    if (room == depth) {
        moy_snd(quiet, lead * SND_RATE / 60);
    }
    if (depth - room <= (lead + 2) * SND_RATE / 60) {
        return n;
    }
    uint32_t kept = 0;
    for (uint32_t i = 0; i < n; i++) {
        if (++at >= 200 && kept > 0) {
            at = 0;
            pcm[kept - 1] = (int16_t)((pcm[kept - 1] + pcm[i]) / 2);
        } else {
            pcm[kept++] = pcm[i];
        }
    }
    return kept;
}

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
    moy_snd(mix, (int32_t)(g_even ? sound_even(mix, n) : n));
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

// The 68000's RAM, the Z80's, and the video memory.
uint32_t moy_rg_state(void) {
    uint32_t h = moy_rg_hash(MOY_RG_HASH, g_emu->state.m68k.ram, sizeof g_emu->state.m68k.ram);
    h = moy_rg_hash(h, g_emu->state.z80.ram, sizeof g_emu->state.z80.ram);
    return moy_rg_hash(h, g_emu->vdp.state.vram, sizeof g_emu->vdp.state.vram);
}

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
static void prof_frame(void) {
    static uint32_t frames, drawn;
    static int64_t awake;
    drawn += (uint32_t)g_drawn;
    if (++frames < PROF_FRAMES) {
        return;
    }
    // Each part's microseconds an emulated frame, the drawing's a drawn one.
    int64_t t = prof_now();
    for (int i = 0; i < 1000; i++) {
        gen_prof(P_REST);
    }
    uint32_t ns = (uint32_t)(prof_now() - t), switches = g_part_calls - 1000;
#define EACH(p) (unsigned)(g_part_ticks[p] / PROF_TICKS / frames)
    fprintf(stderr, "gen prof: %u frames %u drawn; us a frame: 68k %u z80 %u fm %u psg %u mix %u rest %u wait %u; "
            "vdp %u a drawn frame; beside %u a frame; timer %u x %u ns\n",
            (unsigned)frames, (unsigned)drawn, EACH(P_68K), EACH(P_Z80), EACH(P_FM), EACH(P_PSG), EACH(P_MIX),
            EACH(P_REST), EACH(P_WAIT), (unsigned)(g_part_ticks[P_VDP] / PROF_TICKS / (drawn ? drawn : 1)),
            (unsigned)((uint32_t)(gen_beside_awake(t) - awake) / frames), (unsigned)(switches / frames), (unsigned)ns);
    awake = gen_beside_awake(t);
    g_part_calls = 0;
    memset(g_part_ticks, 0, sizeof g_part_ticks);
    frames = drawn = 0;
    gen_prof(P_REST);
    prof_from();
}
#endif

// THE FRAMES OF AN UPDATE. An update runs its frames itself, then shows the
// last of them. With GEN_AHEAD (`build.py --ahead`) the emulator has a thread
// of its own on a chip (ahead.h), out of a match: an update says how many
// frames are due and shows the newest picture. A frame that has a picture is
// followed at once by the next, its last lines still being drawn: the picture
// is done when they are (gen_picture_end).
static uint32_t g_begun_pics;           // the emulator's: the pictures it began
static uint32_t g_newest;               // the update's: of them, the one it shows
static int g_size[PICS][2];             // each one's width and height

// Of a cartridge in pages, a line of the log: how the reading kept up.
static void say_pages(void) {
    if (gen_paged) {
        const gen_pages_said_t p = gen_pages_said();
        fprintf(stderr, "gen: pages: waited %u times, %u us, %u the longest; %u read ahead\n", (unsigned)p.missed,
                (unsigned)p.waited, (unsigned)p.longest, (unsigned)p.ahead);
    }
}

static void iterate(void) {
    ClownMDEmu_Iterate(g_emu);
}

static void play(int shown) {
#ifdef GEN_PROF
    prof_from();
#endif
    g_drawn = shown;
    if (shown) {
        g_cur = (int)(g_begun_pics % PICS);
        g_pw = 0;
    }
    // A frame whose cartridge can't be read any more ends there (moy_rg.h).
    if (!moy_rg_play(iterate)) {
        g_ready = 0;
        return;
    }
    moy_rg_save_frame();
    if (shown) {
        picture_end();
        picture_around();
        g_size[g_cur][0] = g_pw;
        g_size[g_cur][1] = g_pw > 0 ? g_ph : 0;
        g_begun_pics++;
        gen_picture_end();
    }
    gen_fm_flush(0);
    sound_out();
#ifdef GEN_PROF
    gen_prof(P_REST);
    prof_frame();
#endif
}

// The newest picture done, for draw().
static void newest(void) {
    uint32_t done = gen_pictures();
    int at = (int)((done - 1) % PICS);
    if (done != g_newest && g_size[at][0] > 0) {
        g_ow = g_size[at][0];
        g_oh = g_size[at][1];
        g_own_at = at;
        at = rows_above(g_ow, g_oh) * W;
        g_own = g_num[g_own_at] ? (const void *)((const uint8_t *)g_pic[g_own_at] + at) : g_pic[g_own_at] + at;
        g_shown++;
    }
    __atomic_store_n(&g_newest, done, __ATOMIC_SEQ_CST);
}

#if defined GEN_AHEAD && !defined __wasm__
static int may_ask(void) {
    return g_begun_pics == __atomic_load_n(&g_newest, __ATOMIC_SEQ_CST);
}
#define AHEAD_IDLE gen_beside_help
#include "ahead.h"
#else
enum { g_ahead = 0 };
#endif

static int run(float dt) {
#if defined GEN_AHEAD && !defined __wasm__
    if (g_ahead) {
        int n = ahead_run(dt, g_rate);
        if (ahead_picture(g_newest)) {
            gen_picture_await(g_newest);
        }
        newest();
        return n;
    }
#endif
    int n = moy_rg_frames(dt, g_rate);
#ifdef GEN_PROOF
    uint32_t to = PROOF_FRAMES - g_proof_frame % PROOF_FRAMES;
    n = (uint32_t)n > to ? (int)to : n;
    g_proof_frame += (uint32_t)n;
#endif
    for (int i = 0; i < n; i++) {
        play(i + 1 == n);
    }
    gen_lines_settle();                 // the picture is whole
    newest();
#ifdef GEN_PROOF
    if (n > 0 && g_proof_frame % PROOF_FRAMES == 0) {
        proof_picture(g_pic[g_cur], g_size[g_cur][0], g_size[g_cur][1]);
    }
#endif
    return n;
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

static void start(void) {
    // The file the console opened the cart with, `open.<ext>`
    // (runtime/system/cart_modules.py); `rom.md` where none (run_host.py).
    int32_t n = moy_list("open.", 5, 0, g_rom, sizeof(g_rom) - 1);
    g_rom[n > 0 && n < (int32_t)sizeof(g_rom) ? n : (int32_t)strlen(g_rom)] = 0;
    (void)moy_rg_match();               // as the run started
    g_emu = calloc(1, sizeof *g_emu);
    if (g_emu == NULL) {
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
        return;
    }
    save_open();
#if defined GEN_AHEAD && !defined __wasm__
    if (!moy_rg_match()) {
        ahead_start();
        g_even = g_ahead;
    }
#endif
    g_ready = 1;
}

void init(void) {
    if (!moy_rg_start(start)) {
        g_ready = 0;
    }
}

void update(float dt) {
    static int asked;
    moy_rg_update();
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
    read_pads();
    moy_rg_stand();
    g_emulated += (uint32_t)run(dt);
    // Emulated against drawn, a line a minute of full-speed play (`dmesg`).
    g_secs += dt;
    if (g_emulated >= STATS_FRAMES) {
        fprintf(stderr, "gen: %u frames, %u drawn in %u ms\n", (unsigned)g_emulated, (unsigned)g_shown,
                (unsigned)(g_secs * 1000.0f));
        say_pages();
        g_emulated = g_shown = 0;
        g_secs = 0;
    }
}

// Whether what draw() blits next stands until the next one is shown: a picture
// of the ring does, drawn into again two pictures on, and the one scale() has
// is drawn into at once. Said on an S3 alone, whose console shows a held one
// from where it lies; elsewhere the module runs on a console without the row.
static void hold(int on) {
#ifdef GEN_HELD
    moy_cart_blit_hold(on);
#else
    (void)on;
#endif
}

void draw(void) {
    hold(0);
    if (moy_rg_room_draw()) {
        return;
    }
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
#if defined GEN_AHEAD && !defined __wasm__
    // The picture on the glass stays: shown again it would take the copy and
    // the flush of a new one.
    static uint32_t on_glass;
    if (g_ahead && on_glass == g_newest && !moy_rg_save_said()) {
        return;
    }
    on_glass = g_newest;
#endif
    if (CENTRED && g_ow == W) {
        hold(1);
        if (g_num[g_own_at]) {
            moy_blit((const uint8_t *)g_pic[g_own_at], g_lut[g_own_at][0]);
        } else {
            moy_blit565(g_pic[g_own_at]);
        }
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
    const uint16_t *screen = scale();
    if (screen == NULL) {
        moy_cls(0);
    } else {
        moy_blit565(screen);
    }
    moy_rg_save_draw();
}
