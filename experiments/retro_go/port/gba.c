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

static uint16_t g_screen[W * H];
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
#ifndef __wasm__
#include <pthread.h>

#include "video_line.h"

#define LINES 256                       // a ring over a frame's 160
#define WAKE_AT 8
static video_line g_line[LINES];
static uint32_t g_taken;                // lines the emulator took
static uint32_t g_first, g_end;         // the lines nobody draws yet, g_claim's
static uint32_t g_claim;                // 1 while one of the two takes a line to draw
static uint32_t g_asleep;               // the thread sleeps, or is about to
// The thread's sleep: held empty, the emulator's unlock its wake (the SDK
// has no condition variable; its mutex is a binary semaphore any thread may
// give).
static pthread_mutex_t g_wake = PTHREAD_MUTEX_INITIALIZER;

static void claim_lock(void) {
    while (__atomic_exchange_n(&g_claim, 1, __ATOMIC_ACQUIRE)) {
    }
}

static void claim_unlock(void) {
    __atomic_store_n(&g_claim, 0, __ATOMIC_RELEASE);
}

// A line nobody draws yet, the first of them or the last, or NULL.
static const video_line *line_claim(int last) {
    const video_line *line = NULL;
    claim_lock();
    if (g_first != g_end) {
        line = &g_line[(last ? --g_end : g_first++) % LINES];
    }
    claim_unlock();
    return line;
}

// The emulator's wait for every line taken to be drawn.
static void lines_settle(void) {
    while (__atomic_load_n(&video_lines_behind, __ATOMIC_SEQ_CST) != 0) {
        const video_line *line = line_claim(1);
        if (line != NULL) {
            video_line_draw2(line);
            __atomic_sub_fetch(&video_lines_behind, 1, __ATOMIC_SEQ_CST);
        }
    }
    claim_lock();
    g_first = g_end = g_taken;          // past the lines it drew from the end
    claim_unlock();
}

// A wake is given once for each time the thread says it sleeps, and always
// taken, so the mutex is never unlocked twice (which ends a host's program).
// One missed (the thread saw no line as the emulator saw it awake) is the
// next line's.
static void *lines_thread(void *arg) {
    (void)arg;
    for (;;) {
        for (const video_line *line; (line = line_claim(0)) != NULL;) {
            video_line_draw(line);
            __atomic_sub_fetch(&video_lines_behind, 1, __ATOMIC_SEQ_CST);
        }
        __atomic_store_n(&g_asleep, 1, __ATOMIC_SEQ_CST);
        if (__atomic_load_n(&video_lines_behind, __ATOMIC_SEQ_CST) == 0 ||
            !__atomic_exchange_n(&g_asleep, 0, __ATOMIC_SEQ_CST)) {
            pthread_mutex_lock(&g_wake);        // asleep, or to take the wake that is on its way
        }
    }
    return NULL;
}

// The emulator at a visible line's hblank, the frame one that is drawn.
static void line_post(void) {
    if (__atomic_load_n(&video_lines_behind, __ATOMIC_SEQ_CST) >= LINES) {
        lines_settle();
    }
    video_line_take(&g_line[g_taken % LINES]);
    uint32_t behind = __atomic_add_fetch(&video_lines_behind, 1, __ATOMIC_SEQ_CST);
    claim_lock();
    g_end = ++g_taken;
    claim_unlock();
    if (behind >= WAKE_AT && __atomic_load_n(&g_asleep, __ATOMIC_SEQ_CST) &&
        __atomic_exchange_n(&g_asleep, 0, __ATOMIC_SEQ_CST)) {
        pthread_mutex_unlock(&g_wake);
    }
}

// With no thread to be had the emulator draws each line as it comes, the
// core's own way.
static void lines_start(void) {
    pthread_t thread;
    pthread_mutex_lock(&g_wake);
    if (pthread_create(&thread, NULL, lines_thread, NULL) != 0) {
        return;
    }
    pthread_detach(thread);
    video_line_settle = lines_settle;
    video_line_post = line_post;
}
#endif

// -- the picture: 240x160 scaled to the canvas's width, nearest --------------
//
// The core hands over each frame it drew; the one an update ends with is
// scaled, once, after its batch. Three pixels make four and three rows make
// four, the first of each doubled.

static const uint16_t *g_frame;         // the core's last picture, its own buffer
static size_t g_pitch;
#ifndef __wasm__
// The core's picture as the console's to scale (cart.h's blit565_sized),
// while the console takes it: 240x160 in the rows the CPU's scale fills.
static const uint16_t *g_own;
static int g_sized = 1;
#endif

static void video(const void *data, unsigned w, unsigned h, size_t pitch) {
    if (data == NULL || w != GW || h != GH) {
        return;                         // a frame the core skipped: the last stays
    }
#ifndef __wasm__
    lines_settle();                     // THE LINES: the picture is whole
#endif
    g_frame = data;
    g_pitch = pitch;
    g_shown++;
}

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
#define ROM_BLOCK (1024u * 1024u)
#define ROM_MIB_MAX (ROM_BUFFER_SIZE < 8 ? ROM_BUFFER_SIZE : 8)
extern uint32_t gamepak_buffer_count;   // gba_memory.c: the blocks it got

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
#if defined(GPSP_RV32_JIT)
    if (!code_map() || !rv32_tables_reserve()) {
        return;                         // said on the screen (moy_rg_room.c)
    }
#endif
    moy_rg_room_spare(ROM_BLOCK);
    retro_init();
    if (gamepak_buffer_count == 0) {
        moy_rg_room_short(ROM_BLOCK);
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
}

void init(void) {
    if (!moy_rg_start(start)) {
        g_ready = 0;
    }
}

void update(float dt) {
    moy_rg_update();
    if (!g_ready) {
        return;
    }
    read_pad();
    moy_rg_stand();
    int n = moy_rg_frames(dt, 60);
    for (int i = 0; i < n; i++) {
        if (g_behind != NULL) {
            g_behind(true, 50, i + 1 < n);
        }
        retro_run();
        moy_rg_save_size((uint32_t)gpsp_backup_size());
        moy_rg_save_frame();
    }
#ifndef __wasm__
    if (g_frame != NULL && g_sized && g_pitch == GW * sizeof *g_frame) {
        g_own = g_frame;
        g_frame = NULL;
    }
#endif
    if (g_frame != NULL) {
        scale();
    }
    // Emulated against drawn, a line a minute of full-speed play (`dmesg`).
    g_emulated += (uint32_t)n;
    g_secs += dt;
    if (g_emulated >= STATS_FRAMES) {
        fprintf(stderr, "gba: %u frames, %u drawn in %u ms\n", (unsigned)g_emulated, (unsigned)g_shown,
                (unsigned)(g_secs * 1000.0f));
        g_emulated = g_shown = 0;
        g_secs = 0;
    }
    if (g_snd_n > 0) {
        moy_snd(g_snd, (int32_t)g_snd_n);
        g_snd_n = 0;
    }
}

void draw(void) {
    if (moy_rg_room_draw()) {
        return;
    }
    if (!g_ready) {
        moy_cls(0);
        moy_print(g_why, (int32_t)strlen(g_why), 4, 4, 8);
        return;
    }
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
        g_own = NULL;
    }
#endif
    moy_blit565(g_screen);
    moy_rg_save_draw();
}
