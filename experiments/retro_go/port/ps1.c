// The PlayStation module: PCSX ReARMed as midworld/pcsx-esp32 carries it,
// over the cart's hooks. The core is a libretro core, so this file is its
// frontend, as port/gba.c is gpSP's: the environment it asks (the HLE BIOS,
// so no BIOS file), the picture it hands over, the samples it makes and the
// pad it reads, each the cart's. A disc is read from the Roms grant a
// sector at a time through the port's file layer (moy_files.c on a chip,
// moy_wasi.c in wasm), never whole into memory.
//
// The step is the one the cart's other modules take (README.md, The step).
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "libretro.h"
#include "moybyte/cart.h"
#include "psxmem_map.h"

#define W 320
#define H 240
#define SND_RATE 22050
#define SND_RING 8192
#define RATE 60
#define BATCH_MAX 4

static uint16_t g_screen[W * H];
static char g_disc[64] = "rom.cue";
static int g_ready;
static uint32_t g_pad;
static const struct retro_core_option_v2_definition *g_options;

// -- the core's memory: zeroed blocks of the heap ------------------------------

static void *map(unsigned long addr, size_t size, enum psxMapTag tag, int *can_retry_addr) {
    (void)addr, (void)tag;
    *can_retry_addr = 0;
    void *p = calloc(1, size);
    return p != NULL ? p : (void *)-1;
}

static void unmap(void *ptr, size_t size, enum psxMapTag tag) {
    (void)size, (void)tag;
    free(ptr);
}

// -- the recompiler's code: one code mapping (moy_umode.h, THE CODE) ----------
#ifdef RV32REC
#include <strings.h>
#include <sys/mman.h>
#include <time.h>

#include "moybyte/os.h"

static void *g_code_map;
static size_t g_code_len;

// The recompiler's one code cache, 256-aligned for its cache-line work.
void *rv32rec_exec_alloc(size_t size) {
    g_code_len = size + 256u;
    void *m = mmap(NULL, g_code_len, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (m == MAP_FAILED) {
        return NULL;
    }
    g_code_map = m;
    return (void *)(((uintptr_t)m + 255u) & ~(uintptr_t)255u);
}

void rv32rec_exec_free(void *code) {
    (void)code;
    if (g_code_map != NULL) {
        munmap(g_code_map, g_code_len);
        g_code_map = NULL;
    }
}

int rv32rec_exec_publish(void *code, size_t size) {
    return moy_code_publish(code, size) == 0;
}

// The core looks game names up with strcasestr, which the chip's libc lacks
// (build.py names it this on the P4).
char *ps1_strcasestr(const char *hay, const char *needle) {
    size_t n = strlen(needle);
    for (; *hay; hay++) {
        if (strncasecmp(hay, needle, n) == 0) {
            return (char *)hay;
        }
    }
    return n == 0 ? (char *)hay : NULL;
}

// libgcc's own takes a table by an absolute address, which a module (a
// shared object) cannot hold; Zbb's clz makes it two instructions.
__attribute__((used)) int __clrsbsi2(int a) {
    unsigned u = (unsigned)(a < 0 ? ~a : a);
    return u == 0 ? 31 : __builtin_clz(u) - 1;
}

int64_t rv32rec_now_us(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000000 + ts.tv_nsec / 1000;
}
#endif

// -- the core's environment ----------------------------------------------------

static void core_log(enum retro_log_level level, const char *fmt, ...) {
    if (level < RETRO_LOG_WARN) {
        return;
    }
    va_list ap;
    va_start(ap, fmt);
    vfprintf(stderr, fmt, ap);
    va_end(ap);
}

// The answers a frontend's settings would give: the HLE BIOS, RGB565, and
// each other option's default.
static const char *option(const char *key) {
    static const struct {
        const char *key, *value;
    } OPTIONS[] = {
        {"pcsx_rearmed_bios", "HLE"},
        {"pcsx_rearmed_rgb32_output", "disabled"},
        {"pcsx_rearmed_frameskip_type", "disabled"},
        {"pcsx_rearmed_show_bios_bootlogo", "disabled"},
    };
    for (size_t i = 0; i < sizeof OPTIONS / sizeof OPTIONS[0]; i++) {
        if (strcmp(key, OPTIONS[i].key) == 0) {
            return OPTIONS[i].value;
        }
    }
    for (const struct retro_core_option_v2_definition *o = g_options; o && o->key; o++) {
        if (strcmp(key, o->key) == 0) {
            return o->default_value;
        }
    }
    return NULL;
}

static bool environment(unsigned cmd, void *data) {
    switch (cmd) {
    case RETRO_ENVIRONMENT_GET_LOG_INTERFACE:
        ((struct retro_log_callback *)data)->log = core_log;
        return true;
    case RETRO_ENVIRONMENT_GET_CORE_OPTIONS_VERSION:
        *(unsigned *)data = 2;
        return true;
    case RETRO_ENVIRONMENT_SET_CORE_OPTIONS_V2:
        g_options = ((const struct retro_core_options_v2 *)data)->definitions;
        return true;
    case RETRO_ENVIRONMENT_GET_VARIABLE: {
        struct retro_variable *v = data;
        v->value = option(v->key);
        return v->value != NULL;
    }
    case RETRO_ENVIRONMENT_GET_VARIABLE_UPDATE:
        *(bool *)data = false;
        return true;
    case RETRO_ENVIRONMENT_SET_PIXEL_FORMAT:
        return *(const enum retro_pixel_format *)data == RETRO_PIXEL_FORMAT_RGB565;
    case RETRO_ENVIRONMENT_GET_LANGUAGE:
        *(unsigned *)data = RETRO_LANGUAGE_ENGLISH;
        return true;
    default:
        return false;
    }
}

// -- the picture: the frame stretched to the canvas, nearest -------------------

static void video(const void *data, unsigned w, unsigned h, size_t pitch) {
    if (data == NULL || w == 0 || h == 0) {
        return;
    }
    for (int y = 0; y < H; y++) {
        const uint16_t *src = (const uint16_t *)((const uint8_t *)data + (size_t)(y * h / H) * pitch);
        uint16_t *dst = g_screen + (size_t)y * W;
        for (int x = 0; x < W; x++) {
            dst[x] = src[x * w / W];
        }
    }
}

// -- the sound: stereo at the core's rate in, mono at the stream's out ---------

static int16_t g_snd[SND_RING];
static uint32_t g_snd_n;
static uint32_t g_snd_phase;            // 16.16 of a source frame
static uint32_t g_snd_rate = 44100;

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

// -- the pad: a digital controller -------------------------------------------------

static void read_pad(void) {
    static const struct {
        int btn, id;
    } MAP[] = {
        {MOY_UP, RETRO_DEVICE_ID_JOYPAD_UP},       {MOY_DOWN, RETRO_DEVICE_ID_JOYPAD_DOWN},
        {MOY_LEFT, RETRO_DEVICE_ID_JOYPAD_LEFT},   {MOY_RIGHT, RETRO_DEVICE_ID_JOYPAD_RIGHT},
        {MOY_A, RETRO_DEVICE_ID_JOYPAD_A},         {MOY_B, RETRO_DEVICE_ID_JOYPAD_B},
        {MOY_X, RETRO_DEVICE_ID_JOYPAD_X},         {MOY_Y, RETRO_DEVICE_ID_JOYPAD_Y},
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
    if (port != 0 || (device & RETRO_DEVICE_MASK) != RETRO_DEVICE_JOYPAD || id > 15) {
        return 0;
    }
    return (int16_t)((g_pad >> id) & 1u);
}

// -- the cart's hooks ---------------------------------------------------------------

#ifdef __wasm__
_Noreturn void moy_rg_halt(int32_t code) {
    fprintf(stderr, "ps1: the core ended (%d)\n", (int)code);
    __builtin_trap();
}
#endif

void init(void) {
    // The file the console opened the cart with, `open.<ext>`
    // (runtime/system/cart_modules.py); the cart's own `rom.<ext>` where
    // none (a run of the module as the cart's main).
    int32_t n = moy_list("open.", 5, 0, g_disc, sizeof(g_disc) - 1);
    if (n <= 0 || n >= (int32_t)sizeof(g_disc)) {
        n = moy_list("rom.", 4, 0, g_disc, sizeof(g_disc) - 1);
    }
    g_disc[n > 0 && n < (int32_t)sizeof(g_disc) ? n : (int32_t)strlen(g_disc)] = 0;
    psxMapHook = map;
    psxUnmapHook = unmap;
    retro_set_environment(environment);
    retro_set_video_refresh(video);
    retro_set_audio_sample(audio_sample);
    retro_set_audio_sample_batch(audio_batch);
    retro_set_input_poll(input_poll);
    retro_set_input_state(input_state);
    retro_init();
    struct retro_game_info game = {g_disc, NULL, 0, NULL};
    g_ready = retro_load_game(&game);
    if (!g_ready) {
        fprintf(stderr, "ps1: %s did not load\n", g_disc);
        return;
    }
    retro_set_controller_port_device(0, RETRO_DEVICE_JOYPAD);
    struct retro_system_av_info av;
    retro_get_system_av_info(&av);
    g_snd_rate = (uint32_t)av.timing.sample_rate;
}

void update(float dt) {
    static float due;
    if (!g_ready) {
        return;
    }
    read_pad();
    due += dt * RATE;
    int n = (int)due;
    n = n > BATCH_MAX ? BATCH_MAX : n;
    due = n == BATCH_MAX ? 0 : due - (float)n;
    for (int i = 0; i < n; i++) {
        retro_run();
    }
    if (g_snd_n > 0) {
        moy_snd(g_snd, (int32_t)g_snd_n);
        g_snd_n = 0;
    }
}

void draw(void) {
    if (!g_ready) {
        moy_cls(0);
        moy_print("This disc did not load.", 23, 4, 4, 8);
        return;
    }
    moy_blit565(g_screen);
}
