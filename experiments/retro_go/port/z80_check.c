// SMS Plus with a Z80 and no console, for z80_check.py: a ROM played frame by
// frame over buttons drawn from a seed, or the Z80 alone over random code.
//
//     z80_check play ROM FRAMES SEED     a line a frame: the picture, the
//                                        sound and the CPU, hashed
//     z80_check text ROM LAST            the text the ROM wrote to its SRAM, up
//                                        to LAST
//     z80_check fuzz EXECUTES SEED       a line a thousand executes: every
//                                        register, access and T-state, hashed
#include <stdbool.h>
#include <stdint.h>

#include "shared.h"

static uint64_t hash_of(uint64_t h, const void *p, size_t n) {      // FNV-1a, from h
    for (const uint8_t *b = p; n--; b++)
        h = (h ^ *b ^ 0x100) * 0x100000001b3ull;
    return h;
}

static uint64_t seed;
static uint32_t draw(void) {            // splitmix64
    uint64_t z = seed += 0x9e3779b97f4a7c15ull;
    z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ull;
    return (uint32_t)((z ^ (z >> 27)) >> 32);
}

// Each register as a save state has it (state.c).
static uint64_t hash_cpu(uint64_t h) {
    PAIR *pairs[] = {&Z80.pc, &Z80.sp, &Z80.af, &Z80.bc, &Z80.de, &Z80.hl, &Z80.ix, &Z80.iy,
                     &Z80.wz, &Z80.af2, &Z80.bc2, &Z80.de2, &Z80.hl2};
    for (unsigned i = 0; i < sizeof pairs / sizeof *pairs; i++)
        h = hash_of(h, pairs[i], 4);
    uint8_t bytes[] = {Z80.r, Z80.r2, Z80.iff1, Z80.iff2, Z80.halt, Z80.im, Z80.i,
                       Z80.nmi_state, Z80.nmi_pending, Z80.irq_state, Z80.after_ei};
    h = hash_of(h, bytes, sizeof bytes);
    int cycles = z80_get_elapsed_cycles();
    return hash_of(h, &cycles, sizeof cycles);
}

static uint8_t picture[256 * 240];

static void power_on(const char *rom) {
    system_reset_config();
    option.sndrate = 32000;
    if (!load_rom_file(rom)) {
        fprintf(stderr, "%s: not loaded\n", rom);
        exit(1);
    }
    bitmap.width = bitmap.pitch = 256;
    bitmap.height = 240;
    bitmap.data = picture;
    system_poweron();
}

static void play(const char *rom, long frames) {
    power_on(rom);
    uint8_t held = 0, start = 0;
    uint64_t sound = 0;
    for (long n = 0; n < frames; n++) {
        if (draw() % 10 == 0)
            held = draw() & draw() & 0x3f;
        start = draw() % 200 == 0 ? 3 : 0;      // the pause button, an NMI, or a Game Gear's start
        input.pad[0] = held;
        input.pad[1] = 0;
        input.system = start;
        system_frame(0);
        uint16_t palette[256] = {0};
        render_copy_palette(palette);
        uint64_t p = hash_of(hash_of(0, picture, sizeof picture), palette, sizeof palette);
        for (int c = 0; c < 2; c++)
            sound = hash_of(sound, snd.stream[c], snd.sample_count * sizeof *snd.stream[c]);
        printf("frame %ld %016llx %016llx %016llx\n", n, (unsigned long long)p,
               (unsigned long long)sound, (unsigned long long)hash_cpu(0));
    }
}

static void text(const char *rom, const char *last) {
    power_on(rom);
    const char *sram = (const char *)cart.sram;
    size_t n = strlen(last);
    bool done = false;
    // It ends once it wrote `last`, or after ten hours of play.
    for (long s = 0; s < 10 * 60 * 60 && !done; s++) {
        for (int f = 0; f < 60; f++)
            system_frame(1);
        for (int i = 0; i + n <= 0x4000 && !done; i++)
            done = !memcmp(sram + i, last, n);
    }
    for (int i = 0; i < 0x4000; i++)
        putchar(sram[i] == '\n' || (sram[i] >= ' ' && sram[i] < 127) ? sram[i] : ' ');
    putchar('\n');
}

// The Z80 alone: 64 KB of random bytes, every write and port access hashed,
// ports that answer random bytes, and interrupts at random times.
static uint8_t space[0x10000];
static uint64_t seen;
static void note(int kind, uint16_t at, uint8_t v) {
    uint8_t b[] = {(uint8_t)kind, (uint8_t)at, (uint8_t)(at >> 8), v};
    seen = hash_of(seen, b, sizeof b);
    int cycles = z80_get_elapsed_cycles();      // what the beam's position is read from
    seen = hash_of(seen, &cycles, sizeof cycles);
}
static void fuzz_write(UINT16 at, UINT8 v) {
    note(1, at, v);
    space[at] = v;
}
static void fuzz_out(UINT16 port, UINT8 v) { note(2, port, v); }
static UINT8 fuzz_in(UINT16 port) {
    note(3, port, 0);
    return (UINT8)(seen >> 24);
}
static int fuzz_vector(int line) {
    (void)line;
    return ((int)(seen >> 40) & 0xff) | 1;
}

static void fuzz(long executes) {
    z80_init(0, 0, 0, fuzz_vector);
    z80_reset();
    z80_reset_cycle_count();
    Z80.mem_write = fuzz_write;
    Z80.port_write = fuzz_out;
    Z80.port_read = fuzz_in;
    for (int i = 0; i < 64; i++)
        cpu_readmap[i] = cpu_writemap[i] = &space[i * 0x400];
    seen = hash_cpu(0);
    for (long n = 0; n < executes; n++) {
        if (n % 1000 == 0) {
            // Fresh code, the prefixes made common: a byte in four is one.
            static const uint8_t prefix[] = {0xcb, 0xdd, 0xed, 0xfd};
            for (int i = 0; i < 0x10000; i++) {
                uint32_t r = draw();
                space[i] = (r >> 8) % 4 ? (uint8_t)r : prefix[(r >> 16) % 4];
            }
            Z80.pc.d = draw() & 0xffff;
            Z80.sp.d = draw() & 0xffff;
            Z80.halt = 0;
            z80_reset_cycle_count();
        }
        uint32_t r = draw();
        if (r % 16 == 0)
            z80_set_irq_line(0, r & 0x100 ? ASSERT_LINE : CLEAR_LINE);
        if (r % 64 == 1)
            z80_set_irq_line(INPUT_LINE_NMI, r & 0x100 ? ASSERT_LINE : CLEAR_LINE);
        int asked = r & 0x200 ? 1 : (int)((r >> 12) % 300) - 5, ran = z80_execute(asked);
        seen = hash_cpu(hash_of(seen, &ran, sizeof ran));
        if (n % 1000 == 999)
            printf("frame %ld %016llx\n", n, (unsigned long long)seen);
    }
}

int main(int argc, char **argv) {
    const char *mode = argc > 2 ? argv[1] : "";
    seed = argc > 1 ? strtoull(argv[argc - 1], NULL, 0) : 0;
    if (!strcmp(mode, "play") && argc == 5)
        play(argv[2], atol(argv[3]));
    else if (!strcmp(mode, "text") && argc == 4)
        text(argv[2], argv[3]);
    else if (!strcmp(mode, "fuzz") && argc == 4)
        fuzz(atol(argv[2]));
    else
        return 2;
    return 0;
}
