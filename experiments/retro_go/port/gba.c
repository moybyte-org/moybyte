// The Game Boy Advance module: midworld/gpsp's core (libretro's gpSP, with
// an RV32 JIT on the P4s) over the cart's hooks. The core is a libretro
// core, so this file is its frontend: the environment it asks, the picture
// it hands over, the samples it makes and the pad it reads, each the
// cart's. On a P4 the JIT's code is the console's code mappings
// (native/moy_elf/README.md, Code a module makes); everywhere else the core
// is its interpreter.
//
// The step is the one Retro-Go's modules take (README.md, The step): the
// cart is paced free, and an update runs the frames its time is worth, on
// the cart's own thread. The module's one thread of its own draws the
// picture's lines (THE LINES).
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "gpsp_config.h"
#include "gpsp_memory.h"
#include "libretro.h"
#include "moybyte/cart.h"
#include "moy_rg.h"
#include "moy_wait.h"

size_t gpsp_backup_size(void);          // gpSP's gba_memory.c: the backup chip's bytes, 0 unknown

#define GW 240
#define GH 160
#define W 320
#define H 240
#define SH (GH * W / GW)                // the picture scaled to the canvas's width: 213
#define TOP ((H - SH) / 2)
#define SND_RATE 22050
#define SND_RING 8192
#define BATCH_MAX 4
#ifndef STATS_FRAMES
#define STATS_FRAMES 3600
#endif

#ifndef GBA_AHEAD
static uint16_t g_screen[W * H];
#endif
static char g_rom[64] = "rom.gba";
static int g_ready;                     // a game loaded
static const char *g_why = "This ROM did not load.";    // or what else there is to say
static uint32_t g_pad;                  // the buttons this frame, RETRO_DEVICE_ID_JOYPAD_* bits

// -- the JIT's code: one code mapping, carved into the core's chunks ---------
#if defined(GPSP_RV32_JIT)
#include <sys/mman.h>

#include "gpsp_rv32_platform.h"
#include "moybyte/os.h"

// The core grows its two code caches a chunk at a time, up to their sizes;
// they are carved from ONE mapping, made at the first chunk, so the
// process's code is one PMP window and each publish and store turns one
// extent (moy_umode.h, THE CODE).
#define CODE_BYTES ((size_t)1024 * (GPSP_RV32_ROM_CACHE_KIB + GPSP_RV32_RAM_CACHE_KIB))
#define CHUNK ((size_t)1024 * GPSP_RV32_CODE_CHUNK_KIB)
#define CHUNKS (CODE_BYTES / CHUNK)
#define CODE_ALIGN ((size_t)64)         // what the core asks a chunk aligned to

// The code is one mapping where the console has such a piece free, else the
// largest pieces there are, no smaller than a PART: the core's chunks may lie
// anywhere (rv32_code_arena.h). A piece is kept once it is had, since the
// console keeps what a running game unmaps (native/moy_elf/moy_os.c's u_free).
#define PARTS 4
#define PART (CODE_BYTES / PARTS)

static uint8_t *g_part[PARTS];          // each part's code, CODE_ALIGN-aligned
static void *g_map[PARTS];              // the mapping it starts, NULL for one within another's
static size_t g_map_n[PARTS];
static size_t g_parts;                  // the parts mapped
static uint8_t g_used[CHUNKS];

static uint8_t *chunk_at(size_t i) {
    return g_part[i * CHUNK / PART] + i * CHUNK % PART;
}

// Mapped before the core takes its ROM's blocks (start), which it asks for
// until there is no more, as the JIT's tables are taken: the interpreter that
// would stand in for the JIT is no speed to play at.
static int code_map(void) {
    for (size_t n = PARTS; g_parts < PARTS;) {
        size_t len = n * PART + CODE_ALIGN;
        void *m = n <= PARTS - g_parts
            ? mmap(NULL, len, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0) : MAP_FAILED;
        if (m != MAP_FAILED) {
            g_map[g_parts] = m;
            g_map_n[g_parts] = len;
            uint8_t *at = (uint8_t *)(((uintptr_t)m + CODE_ALIGN - 1) & ~(uintptr_t)(CODE_ALIGN - 1));
            for (size_t i = 0; i < n; i++) {
                g_part[g_parts++] = at + i * PART;
            }
        } else if (n > 1) {
            n /= 2;
        } else {
            moy_rg_room_short(len);
            return 0;
        }
    }
    return 1;
}

static void *exec_alloc(size_t alignment, size_t size) {
    if (size != CHUNK || alignment > CODE_ALIGN || !code_map()) {
        return NULL;
    }
    for (size_t i = 0; i < CHUNKS; i++) {
        if (!g_used[i]) {
            g_used[i] = 1;
            return chunk_at(i);
        }
    }
    return NULL;
}

static void exec_free(void *code) {
    size_t left = 0;
    for (size_t i = 0; i < CHUNKS; i++) {
        if (g_parts == PARTS && chunk_at(i) == (uint8_t *)code) {
            g_used[i] = 0;
        }
        left += g_used[i];
    }
    for (size_t k = 0; left == 0 && k < PARTS; k++) {
        if (g_map[k] != NULL) {
            munmap(g_map[k], g_map_n[k]);
            g_map[k] = NULL;
        }
        g_parts = 0;
    }
}

static bool exec_publish(void *code, size_t size) {
    return moy_code_publish(code, size) == 0;
}

static void exec_log(gpsp_rv32_log_level level, const char *tag, const char *format,
                     va_list args) {
    if (level < GPSP_RV32_LOG_WARN) {
        return;                         // its once-a-second counts stay out of the console's log
    }
    fprintf(stderr, "%s: ", tag);
    vfprintf(stderr, format, args);
    fputc('\n', stderr);
}

static const struct gpsp_rv32_platform_ops g_exec = {
    exec_alloc, exec_free, exec_publish, exec_log,
};

bool rv32_tables_reserve(void);         // gpSP's cpu_threaded.c: the JIT's tables, whole
#endif

// -- the core's environment --------------------------------------------------

// THE BATCH. An update runs the frames its time is worth and shows the last.
// The core's frameskip is libretro's: it skips a frame's picture when the
// frontend says its sound is about to run out, which here is every frame of
// a batch but the last, so a game too heavy to draw sixty times a second
// still runs sixty, each update drawing once.
static retro_audio_buffer_status_callback_t g_behind;
static uint32_t g_emulated, g_shown;    // frames run, and pictures the core drew
static float g_secs;                    // and over how long

// The core's options, as a frontend's settings would answer them: the JIT
// where there is one, the core's own BIOS (no BIOS file), the sound at
// 32768 Hz (the nearer of its two rates to the stream's), and its frameskip
// the frontend's to ask for (THE BATCH).
static const char *option(const char *key) {
    static const struct {
        const char *key, *value;
    } OPTIONS[] = {
#if defined(GPSP_RV32_JIT)
        {"gpsp_drc", "enabled"},
#else
        {"gpsp_drc", "disabled"},
#endif
        {"gpsp_bios", "builtin"},      {"gpsp_boot_mode", "game"},
        {"gpsp_sound_rate", "32768"},  {"gpsp_frameskip", "auto"},
        {"gpsp_rtc", "auto"},          {"gpsp_rumble", "disabled"},
        {"gpsp_serial", "disabled"},   {"gpsp_color_correction", "disabled"},
        {"gpsp_frame_mixing", "disabled"},
    };
    for (size_t i = 0; i < sizeof OPTIONS / sizeof OPTIONS[0]; i++) {
        if (strcmp(key, OPTIONS[i].key) == 0) {
            return OPTIONS[i].value;
        }
    }
    return NULL;
}

static bool environment(unsigned cmd, void *data) {
    switch (cmd) {
    case RETRO_ENVIRONMENT_GET_VARIABLE: {
        struct retro_variable *v = data;
        v->value = option(v->key);
        return v->value != NULL;
    }
    case RETRO_ENVIRONMENT_SET_PIXEL_FORMAT:
        return *(const enum retro_pixel_format *)data == RETRO_PIXEL_FORMAT_RGB565;
    case RETRO_ENVIRONMENT_GET_VARIABLE_UPDATE:
        *(bool *)data = false;
        return true;
    case RETRO_ENVIRONMENT_SET_AUDIO_BUFFER_STATUS_CALLBACK:
        g_behind = data != NULL ? ((const struct retro_audio_buffer_status_callback *)data)->callback : NULL;
        return true;
    case RETRO_ENVIRONMENT_SET_MINIMUM_AUDIO_LATENCY:
        return true;
    default:
        return false;
    }
}

// -- the lines: a drawn frame's picture, drawn beside its emulation -----------
//
// THE LINES. The core draws a line from its record (the core's video_line.h),
// so a frame's lines are drawn on a thread of their own, on a chip's other
// core, while the emulator runs on: at each visible line of a frame that is
// drawn the emulator takes the line's record and goes on, and the thread
// draws the lines from the records and the game's video memory. A frame
// that is skipped takes none.
//
// The emulator leaves no line behind where it would show: it waits for every
// line taken (lines_settle) before a write to video memory that such a line
// may read (the core's video_line_settle), so each line is drawn from the
// video memory its hblank found, as the emulator's own draw has it, and
// before it hands a picture over (video), so the picture is whole.
//
// With GPSP_VIDEO_OWN (an ESP32-S3) the lines are drawn from a copy of video
// memory that the core brings up to date as it takes a line, and a write
// waits for nothing. A frame's last lines are then drawn while the emulator
// runs the next, and the picture is handed over once they are (run).
//
// A wait draws. The core has its renderer twice, so the emulator draws the
// lines nobody draws yet from the last one back while the thread draws on
// from the first, and a wait takes half the time the lines left would. With
// the thread kept off its core by the console's tasks the emulator draws
// them all, as it does with no thread, and the game's sound and pad never
// wait on the thread's turn.
//
// The thread sleeps with nothing to draw and is woken with WAKE_AT lines
// waiting, so the core it runs on is the console's whenever it idles, and a
// game whose lines are cheap costs the emulator a wake every WAKE_AT lines.
//
// WHO DRAWS A LINE. Lines are counted from the start, and a line's record is
// its count's place in a ring. Each word below has one writer, since an
// ESP32-S3's exchange is not atomic between its cores in PSRAM. The thread
// draws from g_front up, the emulator's wait from g_back down, and each says
// the line it goes for before it looks at the other's word: so of two at one
// line at least one sees the other. The thread then steps back, and the
// emulator waits to see it drawn or left.
#ifndef __wasm__
#include <pthread.h>

#include "bell.h"
#ifdef GBA_AHEAD
#include "cores.h"
#endif
#include "video_line.h"

#define LINES 256                       // a ring over a frame's 160
#define WAKE_AT 8
#define SEE(word) __atomic_load_n(&(word), __ATOMIC_SEQ_CST)
#define SAY(word, v) __atomic_store_n(&(word), (v), __ATOMIC_SEQ_CST)
#define PAST(a, b) ((int32_t)((a) - (b)) > 0)
static video_line g_line[LINES];
static uint32_t g_taken;                // the emulator's: lines it took,
static uint32_t g_start;                // those drawn when it last waited,
static uint32_t g_back;                 // and where the lines it leaves the thread end
static uint32_t g_front, g_drawn;       // the thread's: the line it goes for, and those it drew
static bell_t g_bell;

#ifdef GBA_AHEAD
static bell_t g_whole;                  // a picture may be whole: the drawing thread rings it, or with none the emulator's
static int g_beside;                    // there is a drawing thread
// THE PICTURE (an ESP32-S3). Its console scales a picture on a CPU and copies
// the result once more, which is a quarter of a core at fifteen a second. So
// a line is widened to the canvas as it is drawn, out of the cache, into one
// of three pictures of the canvas's size, and the console shows each from
// where it lies (cart.h's moy_cart_blit_hold): the one it has, the one before,
// which it may still be reading until that one's present is over, and the one
// the emulator draws, one at a time (may_ask). A line's picture is noted as the line is taken, since a frame's last
// lines are drawn while the next one runs.
enum { PICS = 3 };
static uint16_t g_pics[PICS][W * H] __attribute__((aligned(16)));
static uint16_t *g_into = g_pics[0];    // the emulator's: the picture of the frame it runs
static uint16_t *g_line_into[LINES];

// Three pixels make four, the first doubled, and the row twice where the 160
// make 213.
static void line_drawn(const video_line *line, const uint16_t *src) {
    const int y = line->io[6 / 2];
    uint16_t *const into = line >= g_line && line < g_line + LINES ? g_line_into[line - g_line] : g_into;
    const int from = (y * SH + GH - 1) / GH, to = ((y + 1) * SH + GH - 1) / GH;
    uint32_t *a = (uint32_t *)(void *)(into + (size_t)(TOP + from) * W);
    uint32_t *b = to - from > 1 ? a + W / 2 : a;
    for (int x = 0; x < GW; x += 3, src += 3, a += 2, b += 2) {
        const uint32_t p = src[0] | (uint32_t)src[0] << 16, q = src[1] | (uint32_t)src[2] << 16;
        a[0] = b[0] = p;
        a[1] = b[1] = q;
    }
}
#endif

// The emulator's wait for every line taken to be drawn.
static void lines_settle(void) {
    for (uint32_t i = g_taken; i != g_start && PAST(i, SEE(g_drawn));) {
        SAY(g_back, --i);
        while (PAST(SEE(g_front), i) && !PAST(SEE(g_drawn), i)) {
        }
        if (PAST(SEE(g_drawn), i)) {
            break;                      // the thread's, and every line before it
        }
        video_line_draw2(&g_line[i % LINES]);
    }
    SAY(g_start, g_taken);              // before g_back, which the thread reads first
    SAY(g_back, g_taken);
    video_lines_behind = 0;
}

static void *lines_thread(void *arg) {
    (void)arg;
    for (;;) {
        uint32_t start = SEE(g_start), i = PAST(start, g_front) ? start : g_front;
        SAY(g_front, i + 1);
        if (PAST(SEE(g_back), i) && !PAST(SEE(g_start), i)) {
#ifdef GBA_AHEAD
            cores_stay();
#endif
            video_line_draw(&g_line[i % LINES]);
            SAY(g_drawn, i + 1);
            continue;
        }
        SAY(g_front, i);
        bell_say(&g_bell);
#ifdef GBA_AHEAD
        bell_ring(&g_whole);            // after it said it sleeps: a picture that ends from here on wakes it
#endif
        start = SEE(g_start);
        if (!PAST(SEE(g_back), PAST(start, i) ? start : i)) {
            bell_sleep(&g_bell);
        }
    }
    return NULL;
}

// The emulator at a visible line's hblank, the frame one that is drawn.
static void line_post(void) {
    uint32_t drawn = SEE(g_drawn);
    if (g_taken - g_start >= LINES) {   // the ring is full, unless the thread drew on since the last wait
        if (PAST(drawn, g_start) && g_taken - drawn < LINES) {
            SAY(g_start, drawn);
        } else {
            lines_settle();
        }
    }
    if (!PAST(g_taken, drawn)) {
        video_lines_behind = 0;         // video_line_take forgets the pages they read
    }
#ifdef GBA_AHEAD
    g_line_into[g_taken % LINES] = g_into;
#endif
    video_line_take(&g_line[g_taken % LINES]);
    video_lines_behind++;
    SAY(g_back, ++g_taken);
    if (g_taken - (PAST(g_start, drawn) ? g_start : drawn) >= WAKE_AT) {
        bell_ring(&g_bell);
    }
}

// With no thread to be had the emulator draws each line as it comes, the
// core's own way.
static void lines_start(void) {
    pthread_t thread;
    bell_init(&g_bell);
#ifdef GBA_AHEAD
    bell_init(&g_whole);
    video_line_drawn = line_drawn;
#endif
    if (pthread_create(&thread, NULL, lines_thread, NULL) != 0) {
        return;
    }
    pthread_detach(thread);
#ifdef GBA_AHEAD
    g_beside = 1;
#endif
    video_line_settle = lines_settle;
    video_line_post = line_post;
}
#endif

// -- the picture: 240x160 scaled to the canvas's width, nearest --------------
//
// The core hands over each frame it drew; the one an update ends with is
// scaled, once, after its batch. Three pixels make four and three rows make
// four, the first of each doubled.

#ifdef GBA_AHEAD
static int g_ahead;                     // ahead.h's
static const uint16_t *g_own;           // the picture shown, one of g_pics
#else
static const uint16_t *g_frame;         // the core's last picture, its own buffer
static size_t g_pitch;
#ifndef __wasm__
// The core's picture as the console's to scale (cart.h's blit565_sized),
// while the console takes it: 240x160 in the rows the CPU's scale fills.
static const uint16_t *g_own;
static int g_sized = 1;
#endif
#endif

#ifndef __wasm__
// Whether a picture's lines are waited for at its frame's end.
#if defined GBA_AHEAD && !defined GBA_LATE
static int picture_now(void) {
    return !g_ahead || moy_rg_match();
}
#elif defined GBA_LATE
#define picture_now() 0                 // check_lines.py's: run waits, frames later
#else
#define picture_now() 1
#endif
#endif

static void video(const void *data, unsigned w, unsigned h, size_t pitch) {
    if (data == NULL || w != GW || h != GH) {
        return;                         // a frame the core skipped: the last stays
    }
#ifndef __wasm__
    if (picture_now()) {
        lines_settle();                 // THE LINES: the picture is whole
    }
#endif
    g_shown++;
#ifndef GBA_AHEAD                       // whose g_finished says which of its own it is
    g_frame = data;
    g_pitch = pitch;
#endif
}

#ifndef GBA_AHEAD
static void scale(void) {
    const uint16_t *last = NULL;
    for (int y = 0; y < SH; y++) {
        const uint16_t *src = (const uint16_t *)((const uint8_t *)g_frame + (size_t)(y * GH / SH) * g_pitch);
        uint16_t *dst = g_screen + (size_t)(TOP + y) * W;
        if (src == last) {
            memcpy(dst, dst - W, W * sizeof *dst);
            continue;
        }
        last = src;
        for (int x = 0; x < GW; x += 3, dst += 4) {
            uint16_t a = src[x];
            dst[0] = a;
            dst[1] = a;
            dst[2] = src[x + 1];
            dst[3] = src[x + 2];
        }
    }
    g_frame = NULL;
}
#endif

// -- the sound: stereo at the core's rate in, mono at the stream's out -------

static int16_t g_snd[SND_RING];
static uint32_t g_snd_n;
static uint32_t g_snd_phase;            // 16.16 of a source frame
static uint32_t g_snd_rate = 32768;

static size_t audio_batch(const int16_t *data, size_t frames) {
    uint32_t step = (uint32_t)(((uint64_t)g_snd_rate << 16) / SND_RATE);
    while ((g_snd_phase >> 16) < frames) {
        const int16_t *f = data + 2u * (g_snd_phase >> 16);
        if (g_snd_n < SND_RING) {
            g_snd[g_snd_n++] = (int16_t)(((int32_t)f[0] + f[1]) / 2);
        }
        g_snd_phase += step;
    }
    g_snd_phase -= (uint32_t)frames << 16;
    return frames;
}

static void audio_sample(int16_t left, int16_t right) {
    int16_t f[2] = {left, right};
    audio_batch(f, 1);
}

// -- the pad -------------------------------------------------------------------

static void read_pad(void) {
    static const struct {
        int btn, id;
    } MAP[] = {
        {MOY_UP, RETRO_DEVICE_ID_JOYPAD_UP},       {MOY_DOWN, RETRO_DEVICE_ID_JOYPAD_DOWN},
        {MOY_LEFT, RETRO_DEVICE_ID_JOYPAD_LEFT},   {MOY_RIGHT, RETRO_DEVICE_ID_JOYPAD_RIGHT},
        {MOY_A, RETRO_DEVICE_ID_JOYPAD_A},         {MOY_B, RETRO_DEVICE_ID_JOYPAD_B},
        {MOY_L, RETRO_DEVICE_ID_JOYPAD_L},         {MOY_R, RETRO_DEVICE_ID_JOYPAD_R},
        {MOY_SELECT, RETRO_DEVICE_ID_JOYPAD_SELECT}, {MOY_START, RETRO_DEVICE_ID_JOYPAD_START},
        {MOY_RUN, RETRO_DEVICE_ID_JOYPAD_START},
    };
    uint32_t pad = 0;
    for (size_t i = 0; i < sizeof MAP / sizeof MAP[0]; i++) {
        if (moy_btn(MAP[i].btn, 0)) {
            pad |= 1u << MAP[i].id;
        }
    }
    g_pad = pad;
}

static void input_poll(void) {
}

static int16_t input_state(unsigned port, unsigned device, unsigned index, unsigned id) {
    (void)index;
    if (port != 0 || device != RETRO_DEVICE_JOYPAD || id > 15) {
        return 0;
    }
    return (int16_t)((g_pad >> id) & 1u);
}

// The core takes its ROM's 1 MB blocks at retro_init, before it knows the
// ROM, up to its limit or until memory runs out: the limit is the ROM's own
// size, and past ROM_MIB_MAX the rest is paged in from the file, so the
// JIT's code and the console keep theirs.
#ifndef GAMEPAK_BLOCK_SIZE
#define GAMEPAK_BLOCK_SIZE (1024u * 1024u)
#endif
#define ROM_LEAST (512u * 1024u)        // of a ROM larger than it: with less every other call waits for the file
#define ROM_MIB_MAX (ROM_BUFFER_SIZE < 8 ? ROM_BUFFER_SIZE : 8)
extern uint32_t gamepak_buffer_count;   // gba_memory.c: the blocks it got

#ifndef __wasm__
extern void (*gamepak_fetch)(uint32_t at, uint8_t *to, uint32_t n);     // gba_memory.c

static void fetch(uint32_t at, uint8_t *to, uint32_t n) {
    moy_rg_fetch(g_rom, at, to, n);
}
#endif

static void rom_limit(void) {
    int32_t size = moy_read(g_rom, (int32_t)strlen(g_rom), 0, NULL, 0);
    unsigned mib = size > 0 ? ((unsigned)size + 0xFFFFFu) >> 20 : 1u;
    // What the console made room for (runtime/system/cart_modules.py's heap).
    int kib = moy_rg_opened_kib();
    if (kib >= 0 && kib * 1024ll < size) {
        mib = kib >= 1024 ? (unsigned)kib / 1024u : 1u;
    }
    gpsp_set_rom_buffer_limit(mib < ROM_MIB_MAX ? mib : ROM_MIB_MAX);
}

// A ROM starts with a branch, has the byte 0x96 at 0xB2 and a sum of its
// header at 0xBD; a file with none of the three is no ROM.
static int rom_has_header(void) {
    uint8_t head[192];
    int32_t n = moy_read(g_rom, (int32_t)strlen(g_rom), 0, head, sizeof head);
    if (n != sizeof head) {
        return 0;
    }
    uint8_t any = 0, sum = 0x19;
    for (int i = 0; i < n; i++) {
        any |= head[i];
    }
    if (any == 0) {
        g_why = "This ROM file is empty.";      // a failed copy's
    }
    for (int i = 0xA0; i <= 0xBD; i++) {
        sum += head[i];
    }
    return head[3] == 0xEA || head[0xB2] == 0x96 || sum == 0;
}

// -- the cart's hooks -------------------------------------------------------------

#ifdef __wasm__
// The core's exit or abort (moy_wasi.c): a trap, which the console shows as
// the cart's error, its log line before it.
_Noreturn void moy_rg_halt(int32_t code) {
    fprintf(stderr, "gba: the core ended (%d)\n", (int)code);
    __builtin_trap();
}
#endif

// A match's emulator reads its ROM and nothing else (moy_rg.h).
int moy_rg_readable(const char *name) {
    return !moy_rg_match() || strcmp(name, g_rom) == 0;
}

uint32_t moy_rg_state(void) {
    return moy_rg_ram(retro_get_memory_data(RETRO_MEMORY_SYSTEM_RAM),
                      retro_get_memory_size(RETRO_MEMORY_SYSTEM_RAM));
}

#ifdef GBA_AHEAD
static void ahead_start(void);
#endif

static void start(void) {
    // The file the console opened the cart with, `open.<ext>`
    // (runtime/system/cart_modules.py); `rom.gba` where none (run_host.py).
    int32_t n = moy_list("open.", 5, 0, g_rom, sizeof(g_rom) - 1);
    g_rom[n > 0 && n < (int32_t)sizeof(g_rom) ? n : (int32_t)strlen(g_rom)] = 0;
#if defined(GPSP_RV32_JIT)
    gpsp_rv32_set_platform(&g_exec);
#endif
    retro_set_environment(environment);
    retro_set_video_refresh(video);
    retro_set_audio_sample(audio_sample);
    retro_set_audio_sample_batch(audio_batch);
    retro_set_input_poll(input_poll);
    retro_set_input_state(input_state);
    g_why = "This is not a GBA ROM.";
    if (!rom_has_header()) {
        fprintf(stderr, "gba: %s has no header\n", g_rom);
        return;
    }
    rom_limit();
#ifndef __wasm__
    gamepak_fetch = fetch;
#endif
#if defined(GPSP_RV32_JIT)
    if (!code_map() || !rv32_tables_reserve()) {
        return;                         // said on the screen (moy_rg_room.c)
    }
#endif
    moy_rg_room_spare(GAMEPAK_BLOCK_SIZE);
    retro_init();
    int32_t size = moy_read(g_rom, (int32_t)strlen(g_rom), 0, NULL, 0);
    uint32_t least = size > 0 && (uint32_t)size < ROM_LEAST ? (uint32_t)size : ROM_LEAST;
    if (gamepak_buffer_count * GAMEPAK_BLOCK_SIZE < least) {
        moy_rg_room_short(GAMEPAK_BLOCK_SIZE);
        return;
    }
    struct retro_game_info game = {g_rom, NULL, 0, NULL};
    g_ready = retro_load_game(&game);
    if (!g_ready) {
        fprintf(stderr, "gba: %s did not load\n", g_rom);
        return;
    }
    // The cartridge's backup memory (moy_rg.h, THE SAVE), as libretro hands
    // it: 128 KB, of which the core's backup type says how much is the save.
    moy_rg_save_t save = {retro_get_memory_data(RETRO_MEMORY_SAVE_RAM),
                          (uint32_t)retro_get_memory_size(RETRO_MEMORY_SAVE_RAM), NULL, 0, NULL};
    moy_rg_save_open(g_rom, &save);
    struct retro_system_av_info av;
    retro_get_system_av_info(&av);
    g_snd_rate = (uint32_t)av.timing.sample_rate;
#ifndef __wasm__
    lines_start();
#endif
#ifdef GBA_AHEAD
    ahead_start();
#endif
}

void init(void) {
    if (!moy_rg_start(start)) {
        g_ready = 0;
    }
}

// A frame of the game, its picture drawn or not, and its save.
static void frame(int shown) {
    if (g_behind != NULL) {
        g_behind(true, 50, !shown);
    }
    if (!moy_rg_play(retro_run)) {
        return;
    }
    moy_rg_save_size((uint32_t)gpsp_backup_size());
    moy_rg_save_frame();
}

#ifdef GBA_AHEAD
// THE EMULATOR'S THREAD (ahead.h).
static uint32_t g_asked;                // the thread's: the pictures it began,
static uint32_t g_finished;             // those it ran to their end,
static uint32_t g_end;                  // and the lines taken by the last one's
static uint32_t g_newest;               // the update's: of them, the one it shows
static uint32_t g_given;                // and how many updates took one: what reached the glass

// A frame's samples. The stream takes 60 frames for a second and the game's
// are a little shorter, so it is told so many more. A stream found empty takes
// two frames' silence first, since the console's frames and the game's come
// unevenly; one that holds more than four is given a two hundredth less.
static void sound(void) {
    static const int16_t quiet[2 * SND_RATE / 60];
    static int32_t depth;
    int32_t room = moy_snd(g_snd, 0);
    if (depth == 0) {
        depth = room;
    }
    if (room == depth) {
        moy_snd(quiet, 2 * SND_RATE / 60);
    }
    moy_snd(g_snd, (int32_t)g_snd_n);
    g_snd_n = 0;
    g_snd_rate = depth - room > 4 * SND_RATE / 60 ? 33083 : 32918;     // 32768 x 60 / 59.73
}

static void play(int shown) {
    if (shown) {
        g_into = g_pics[g_asked++ % PICS];
    }
    uint32_t drawn = g_shown;
    frame(shown);
    if (shown) {
        if (g_shown == drawn) {         // a frame that ended early has none: the last one again, for who waits for it
            memcpy(g_into, g_pics[(g_asked + PICS - 2) % PICS], sizeof g_pics[0]);
        }
        SAY(g_end, g_taken);
        SAY(g_finished, g_asked);
        bell_ring(g_beside ? &g_bell : &g_whole);   // for the last lines, too few to wake it
    }
    sound();
}

static int may_ask(void) {
    return g_asked == SEE(g_newest);
}
#include "ahead.h"
#endif

// The frames an update is worth.
#ifdef GBA_AHEAD
// The update's: the pictures that are whole, the last one once its last lines
// are drawn too, by the thread or a wait since.
static uint32_t pictures(void) {
    const uint32_t finished = SEE(g_finished), end = SEE(g_end);
    return PAST(end, SEE(g_drawn)) && PAST(end, SEE(g_start)) ? g_newest : finished;
}

static void picture_await(uint32_t taken) {
    bell_await(&g_whole, pictures, taken);
}

static int run(float dt) {
    int n = g_ahead ? ahead_update(dt, 60, g_newest, picture_await) : moy_rg_frames(dt, 60);
    for (int i = 0; i < n && !g_ahead; i++) {
        play(i + 1 == n);               // no thread was to be had
    }
#ifdef GBA_LATE
    lines_settle();
#endif
    const uint32_t whole = pictures();
    if (whole != 0) {
        g_own = g_pics[(whole - 1) % PICS];
    }
    g_given += whole != g_newest;
    SAY(g_newest, whole);
    return n;
}
#else
static int run(float dt) {
    int n = moy_rg_frames(dt, 60);
#ifdef GBA_LATE
    for (int i = 0; i < n; i++) {
        frame(i == 0);
    }
    lines_settle();
#else
    for (int i = 0; i < n; i++) {
        frame(i + 1 == n);
    }
#endif
    if (g_snd_n > 0) {
        moy_snd(g_snd, (int32_t)g_snd_n);
        g_snd_n = 0;
    }
    return n;
}
#endif

void update(float dt) {
    moy_rg_update();
    if (!g_ready) {
        return;
    }
    read_pad();
    moy_rg_stand();
    int n = run(dt);
#ifndef GBA_AHEAD
#ifndef __wasm__
    if (g_frame != NULL && g_sized && g_pitch == GW * sizeof *g_frame) {
        g_own = g_frame;
        g_frame = NULL;
    }
#endif
    if (g_frame != NULL) {
        scale();
    }
#endif
    // Emulated against drawn, a line a minute of full-speed play (`dmesg`).
    g_emulated += (uint32_t)n;
    g_secs += dt;
    if (g_emulated >= STATS_FRAMES) {
        static uint32_t told;
        uint32_t shown = g_shown;
#ifdef GBA_AHEAD
        shown = g_given;
#endif
        fprintf(stderr, "gba: %u frames, %u drawn in %u ms\n", (unsigned)g_emulated, (unsigned)(shown - told),
                (unsigned)(g_secs * 1000.0f));
        told = shown;
        g_emulated = 0;
        g_secs = 0;
    }
}

void draw(void) {
#ifdef GBA_AHEAD
    moy_cart_blit_hold(0);
#endif
    if (moy_rg_room_draw()) {
        return;
    }
    if (!g_ready) {
        moy_cls(0);
        moy_print(g_why, (int32_t)strlen(g_why), 4, 4, 8);
        return;
    }
#ifdef GBA_AHEAD
    static uint32_t seen;
    if (seen == g_newest && !moy_rg_save_said()) {
        return;                         // the picture on the glass stays: shown again it would be flushed again
    }
    seen = g_newest;
    if (g_own == NULL) {
        moy_cls(0);
    } else {
        moy_cart_blit_hold(1);          // it stands until the next one is shown (THE PICTURE)
        moy_blit565(g_own);
    }
#else
#ifndef __wasm__
    // A save's notice is drawn over a frame of the canvas's size: nothing
    // draws over one the console scales.
    int said = moy_rg_save_said();
    if (g_own != NULL && !said && moy_cart_blit565_sized(g_own, GW, GH, 0, TOP, W, SH)) {
        return;
    }
    if (g_own != NULL) {
        if (!said) {
            g_sized = 0;                // this console scales none: the CPU's from here
        }
        g_frame = g_own;
        g_pitch = GW * sizeof *g_own;
        scale();
        g_own = g_frame = NULL;
    }
#endif
    moy_blit565(g_screen);
#endif
    moy_rg_save_draw();
}
