// check_snes.py's program: plays a ROM over a script of buttons with no console
// and prints a number for the picture and one for the sound every tenth frame.
// FAUST_LIBRARY is the core as a libretro library, linked to it; without it,
// the module's (faust.h), with one more number, of the whole machine, and a
// third argument for how it draws: every frame, every second one of those
// between (`skip`), or a thread of its own (`thread`). A FAUST_PAGED build's
// third is how many pages of the cartridge are held, and it says on stderr how
// many it fetched.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef unsigned long long sum_t;
static sum_t sum(sum_t h, const void *p, size_t n) {
    const uint8_t *b = p;
    while (n--) h = (h ^ *b++) * 1099511628211ull;
    return h;
}
enum { TOP = 8, LINES = 224 };
#define START 14695981039346656037ull

// Start, A and B in turn, then a run to the right: B Y Select Start Up Down
// Left Right A X L R.
static unsigned script(int n) {
    int at = n % 180;
    unsigned p = 0;
    if (n <= 200) return 0;
    if (at < 6 && n < 1500) p |= 1 << 3;
    if (at / 6 == 10) p |= 1 << 8;
    if (at / 6 == 15 || (n > 1500 && n / 40 % 3 == 0)) p |= 1;
    if (n > 1500) p |= 1 << 7 | (n / 25 % 4 == 0) << 1;
    return p;
}

#ifdef FAUST_LIBRARY
#include "libretro.h"
static int g_frame, g_made;
static int16_t g_sound[2 * 4096];
static uint16_t g_wide[512 * 512];
static unsigned g_w, g_h;

static bool environment(unsigned cmd, void *data) {
    if (cmd == RETRO_ENVIRONMENT_SET_PIXEL_FORMAT) return *(enum retro_pixel_format *)data == RETRO_PIXEL_FORMAT_RGB565;
    if (cmd != RETRO_ENVIRONMENT_GET_VARIABLE) return false;
    // The sound at its own rate, and every line 512 dots, one of 256 with each doubled.
    static const char *const SET[][2] = {
        {"supafaust_pixel_format", "rgb565"}, {"supafaust_correct_aspect", "disabled"}, {"supafaust_h_filter", "512"},
        {"supafaust_deinterlacer", "weave"}, {"supafaust_slstart", "0"}, {"supafaust_slend", "223"},
        {"supafaust_slstartp", "0"}, {"supafaust_slendp", "238"}, {"supafaust_region", "auto"},
        {"supafaust_frame_begin_vblank", "enabled"}, {"supafaust_run_ahead", "disabled"},
        {"supafaust_multitap", "disabled"}, {"supafaust_cx4_clock_rate", "100"},
        {"supafaust_superfx_clock_rate", "100"}, {"supafaust_superfx_icache", "disabled"},
        {"supafaust_audio_rate", "disabled"}, {"supafaust_thread_affinity_emu", "0x0"},
        {"supafaust_thread_affinity_ppu", "0x0"}, {"supafaust_renderer", "st"}};
    struct retro_variable *v = data;
    v->value = NULL;
    for (size_t i = 0; i < sizeof SET / sizeof SET[0]; i++) if (!strcmp(v->key, SET[i][0])) v->value = SET[i][1];
    return v->value != NULL;
}
static void video(const void *data, unsigned w, unsigned h, size_t pitch) {
    if (data == NULL || w > 512 || h > 512) return;
    for (unsigned y = 0; y < h; y++) memcpy(g_wide + y * 512, (const char *)data + y * pitch, w * 2);
    g_w = w; g_h = h;
}
static void audio(int16_t l, int16_t r) { (void)l; (void)r; }
static size_t audio_batch(const int16_t *data, size_t n) {
    if (g_made + n <= 4096) memcpy(g_sound + g_made * 2, data, n * 4);
    g_made += (int)n;
    return n;
}
static void input_poll(void) {}
static int16_t input_state(unsigned port, unsigned device, unsigned index, unsigned id) {
    (void)index;
    if (port || device != RETRO_DEVICE_JOYPAD) return 0;
    if (id == RETRO_DEVICE_ID_JOYPAD_MASK) return (int16_t)script(g_frame);
    return id > 15 ? 0 : script(g_frame) >> id & 1;
}
// The lines shown, from `row` on and `step` apart, two dots' mean a dot.
static sum_t picture(unsigned row, unsigned step) {
    static uint16_t line[256];
    sum_t h = START;
    for (unsigned y = 0; y < LINES; y++) {
        const uint16_t *in = g_wide + (row + y * step) * 512;
        for (unsigned x = 0; x < 256; x++) {
            uint32_t a = in[2 * x], b = in[2 * x + 1];
            line[x] = (uint16_t)(((a & 0xF7DE) >> 1) + ((b & 0xF7DE) >> 1) + (a & b & 0x0821));
        }
        h = sum(h, line, sizeof line);
    }
    return h;
}
#else
#include "faust.h"
static uint16_t g_pic[4][256 * 240];
#ifdef FAUST_PAGED
static const uint8_t *g_rom;
static size_t g_size;
static void fetch(uint32_t at, uint8_t *to, uint32_t n) {
    if (at + n > g_size) exit(3);
    memcpy(to, g_rom + at, n);
}
#endif
#endif

int main(int argc, char **argv) {
    FILE *f = argc > 2 ? fopen(argv[1], "rb") : NULL;
    if (f == NULL) return 2;
    uint8_t *rom = malloc(8 << 20 | 512);
    size_t size = fread(rom, 1, 8 << 20 | 512, f);
    int frames = atoi(argv[2]);
#ifdef FAUST_LIBRARY
    retro_set_environment(environment);
    retro_set_video_refresh(video);
    retro_set_audio_sample(audio);
    retro_set_audio_sample_batch(audio_batch);
    retro_set_input_poll(input_poll);
    retro_set_input_state(input_state);
    retro_init();
    struct retro_game_info game = {argv[1], rom, size, NULL};
    if (!retro_load_game(&game)) return 2;
    for (; g_frame < frames; g_frame++) {
        g_made = 0;
        retro_run();
        if (g_frame % 10 != 9) continue;
        // A frame of two fields is one of 448 lines: the module's is either.
        int two = g_h > 300;
        unsigned top = g_h > (two ? 460 : 230) ? TOP : 0;
        printf("%d %016llx %d", g_frame, sum(START, g_sound, (size_t)g_made * 4), g_made);
        for (int i = 0; i <= two; i++) printf(" %016llx", picture((top << two) + i, 1 + two));
        printf("\n");
    }
#else
    const char *how = argc > 3 ? argv[3] : "";
    int skip = !strcmp(how, "skip"), thread = !strcmp(how, "thread");
    static int16_t sound[2 * 1024];
#ifdef FAUST_PAGED
    static uint8_t *blocks[128];
    unsigned slots = (unsigned)atoi(how);
    for (unsigned i = 0; i * 8 < slots; i++) blocks[i] = malloc(65536);
    g_rom = rom;
    g_size = size;
    const faust_pages_t pages = {blocks, slots, fetch};
    if (!faust_load_pages(&pages, (uint32_t)size)) return 2;
#else
    if (!faust_load(rom, (uint32_t)size) || (thread && !faust_drawer())) return 2;
#endif
    for (int n = 0; n < frames; n++) {
        faust_pad(0, script(n));
        while (faust_asked() - faust_drawn() > 2) { }
        uint16_t *pic = g_pic[faust_asked() % 4];
        int made = faust_frame(skip && n % 2 == 0 ? NULL : pic, sound);
        if (n % 10 != 9) continue;
        while (faust_asked() != faust_drawn()) { }
        printf("%d %016llx %d %016llx %016llx\n", n, sum(START, sound, (size_t)made * 4), made,
               sum(START, pic + TOP * 256, LINES * 512), (sum_t)faust_state());
    }
#ifdef FAUST_PAGED
    fprintf(stderr, "fetched %u\n", (unsigned)faust_fetched());
#endif
#endif
    return 0;
}
