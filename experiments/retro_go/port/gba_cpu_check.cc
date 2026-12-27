// SPDX-License-Identifier: GPL-2.0-or-later
//
// check_gba_cpu.py's program: one random instruction at a time on gpSP's own
// interpreter (.gpsp/cpu.cc, whose one-instruction form the JITs fall back
// on) and on port/gba_cpu.cc, from the same random registers, flags, modes,
// memory and wait states. Everything either may change must be the same after.
//
//     gba_cpu_check COUNT SEED [loops [ROM]]
//
// With `loops`, the loops the port runs many turns of at once, from random
// places in them and for random cycles: the BIOS's divide, copy and fill, and
// the sound library's mixer as ROM has it, where one is named.
#include "cpu.cc"

extern "C" s32 old_one(s32 cycles) { return (s32)execute_arm_internal<true>((u32)cycles, false); }

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

extern "C" {
extern u8 *gamepak_buffers[32];
extern s16 gamepak_slot_page[], gamepak_page_slot[];
extern timer_type timer[4];
extern u32 eeprom_mode, eeprom_address, eeprom_counter;
}

extern "C" u32 stop(s32) { return 0x80000000; }
#define GBA_CPU_ONE
#define GBA_CPU_EVENT stop
#include "gba_cpu.cc"

static u64 g_x;
static u32 rnd(void) {
    g_x ^= g_x << 13, g_x ^= g_x >> 7, g_x ^= g_x << 17;
    return (u32)(g_x >> 16);
}

struct State {
    u32 reg_[REG_MAX], spsr_[6], mode[7][7], bus;
    u16 io[512], oam[512], pal[512];
    u8 ram[0x8000], ewram_[0x40000], vram_[0x18000], seq[16][2], nseq[16][2];
    u8 save[sizeof gamepak_backup];
    dma_transfer_type dma_[4];
    timer_type timer_[4];
    u32 eeprom[3];
    s32 cycles;
};
static void take(State *s, s32 cycles) {
    memset(s, 0, sizeof *s);
    memcpy(s->reg_, reg, 20 * 4);
    s->reg_[OAM_UPDATED] = reg[OAM_UPDATED], s->reg_[REG_SLEEP_CYCLES] = reg[REG_SLEEP_CYCLES];
    memcpy(s->spsr_, spsr, sizeof s->spsr_), memcpy(s->mode, reg_mode, sizeof s->mode);
    memcpy(s->io, io_registers, sizeof s->io), memcpy(s->oam, oam_ram, sizeof s->oam);
    memcpy(s->pal, palette_ram, sizeof s->pal), memcpy(s->ram, iwram + 0x8000, 0x8000);
    memcpy(s->ewram_, ewram, 0x40000), memcpy(s->vram_, vram, 0x18000);
    memcpy(s->seq, ws_cyc_seq, sizeof s->seq), memcpy(s->nseq, ws_cyc_nseq, sizeof s->nseq);
    memcpy(s->save, gamepak_backup, sizeof s->save);
    memcpy(s->dma_, dma, sizeof s->dma_), memcpy(s->timer_, timer, sizeof s->timer_);
    s->eeprom[0] = eeprom_mode, s->eeprom[1] = eeprom_address, s->eeprom[2] = eeprom_counter;
    s->cycles = cycles;
}
static void put(const State *s) {
    memcpy(reg, s->reg_, 20 * 4);
    reg[OAM_UPDATED] = s->reg_[OAM_UPDATED], reg[REG_SLEEP_CYCLES] = s->reg_[REG_SLEEP_CYCLES];
    memcpy(spsr, s->spsr_, sizeof s->spsr_), memcpy(reg_mode, s->mode, sizeof s->mode);
    memcpy(io_registers, s->io, sizeof s->io), memcpy(oam_ram, s->oam, sizeof s->oam);
    memcpy(palette_ram, s->pal, sizeof s->pal), memcpy(iwram + 0x8000, s->ram, 0x8000);
    memcpy(ewram, s->ewram_, 0x40000), memcpy(vram, s->vram_, 0x18000);
    memcpy(ws_cyc_seq, s->seq, sizeof s->seq), memcpy(ws_cyc_nseq, s->nseq, sizeof s->nseq);
    memcpy(gamepak_backup, s->save, sizeof s->save);
    memcpy(dma, s->dma_, sizeof s->dma_), memcpy(timer, s->timer_, sizeof s->timer_);
    eeprom_mode = s->eeprom[0], eeprom_address = s->eeprom[1], eeprom_counter = s->eeprom[2];
    irq_entry_cycles = 0;
}

// An address as a game has them: work RAM most, near a page's ends at times.
static u32 address(void) {
    static const u32 AT[] = {0x03000000, 0x03007F00, 0x02000000, 0x02007FE0, 0x03007FE0, 0x08000000, 0x08007FF0,
                             0x06000000, 0x05000000, 0x07000000, 0x00000100, 0x04000130, 0x04000000, 0x04000200,
                             0x0E000000, 0x01000000, 0x10000000, 0xFFFFFFF0, 0x0000A000, 0x04000400};
    const u32 k = rnd() % 40;
    const u32 at = AT[k < 20 ? k : k % 5] + rnd() % (k & 1 ? 32 : 0x400);
    return rnd() % 4 ? at & ~3u : at;
}

// A loop's code, where it lies, and its registers so that it goes round.
static const u32 MIXER_AT = 0x03000400;
static u32 g_mixer[2][27];              // of each kind, as the cartridge has it
static bool g_has[2];

static void find_mixers(const char *name) {
    FILE *f = fopen(name, "rb");
    if (f == NULL) return;
    static const struct { u32 before, words, sum; } M[] = {{1, 22, 0x0111bd1a}, {2, 27, 0x2e21d401}};
    u32 *const w = (u32 *)malloc(32u << 20);
    const size_t n = fread(w, 4, 8u << 20, f);
    fclose(f);
    for (size_t i = 2; i + 27 < n; i++) {
        if (w[i] != 0xe009019e) continue;
        for (u32 k = 0; k < 2; k++) {
            u32 sum = 2166136261u;
            for (u32 j = 0; j < M[k].words; j++) sum = (sum ^ w[i - M[k].before + j]) * 16777619u;
            if (sum == M[k].sum) memcpy(g_mixer[k], w + i - M[k].before, M[k].words * 4), g_has[k] = true;
        }
    }
    free(w);
}

static u32 plain(u32 len) {             // memory a loop may go over, a page's end in it at times
    static const u32 AT[] = {0x03001000, 0x02000000, 0x03005000, 0x02010000, 0x08001000, 0x0300E000};
    return AT[rnd() % 6] + (rnd() % 3 ? rnd() % 0x800 : 0x1000 - rnd() % (len + 1));
}

// Where a loop goes when it is over: an instruction that goes to itself.
static void land(u32 a) { *(u32 *)(memory_map_read[a >> 15] + (a & 0x7FFF)) = 0xEAFFFFFE; }

// One of them set up: its place, or 0 where there is none of it.
static u32 loop(u32 kind) {
    const u32 LAND = 0x02030100;
    land(LAND);
    reg[13] = 0x02030000, reg[14] = LAND;
    ((u32 *)(ewram + 0x30000))[0] = rnd(), ((u32 *)(ewram + 0x30000))[1] = LAND;
    if (kind <= 1) {                    // a divide
        reg[0] = rnd() >> rnd() % 32, reg[1] = (rnd() >> rnd() % 32) | 1, reg[2] = 0;
        reg[3] = kind ? 1u << rnd() % 32 : 1;
        if (kind) reg[1] = reg[0] >> rnd() % 8;
        return kind ? 0x1A4 : 0x194;
    }
    if (kind == 2) {                    // the copy
        const u32 from = plain(64) & ~3u, rounds = 1 + rnd() % 12;
        static const u32 TO[] = {0x02020000, 0x03004000, 0x06000000, 0x06013FC0, 0x05000000, 0x07000000};
        reg[3] = rnd() % 8 ? from : address(), reg[12] = from + 32, reg[4] = from + 32 + 32 * rounds;
        reg[2] = (rnd() % 8 ? TO[rnd() % 6] + rnd() % 0x100 * 4 : address()) - 32 - from;
        return 0x2AC;
    }
    if (kind == 3) {                    // the fill
        const u32 to = rnd() % 8 ? 0x02020000 + (rnd() & 0x5000F80) : address() & ~3u;
        reg[3] = to, reg[2] = to + 32, reg[0] = to + 32 + 32 * (rnd() % 12);
        return 0x30C;
    }
    const u32 k = kind & 1;
    if (!g_has[k]) return 0;
    memcpy(iwram + 0x8000 + (MIXER_AT & 0x7FFF), g_mixer[k], k ? 27 * 4 : 22 * 4);
    land(MIXER_AT + (k ? 27 * 4 : 22 * 4)), land(MIXER_AT - (k ? 0x84 : 0x7C));
    reg[3] = plain(200), reg[0] = (u32)(s32)(s8)rnd(), reg[1] = rnd() % 511 - 255;
    reg[14] = rnd() & 0x7FFFFF, reg[4] = rnd() % 6 ? rnd() >> (rnd() % 8 + 7) : rnd();
    reg[2] = rnd() % 4 ? rnd() % 2000 : rnd() % 8, reg[10] = rnd() & 0xFF00FF, reg[11] = rnd() & 0xFF00FF;
    reg[5] = (rnd() % 6 ? 0x03002000 + rnd() % 0x400 * 4 : rnd() % 2 ? MIXER_AT + (k ? 27 * 4 : 22 * 4) + 4 : MIXER_AT - 0x780 - rnd() % 64 * 4) | rnd() << 30;
    reg[8] = 4 + rnd() % 60 * 4, reg[6] = rnd(), reg[7] = rnd();
    return MIXER_AT + (k ? 8 : 4);
}

static int loops(u32 count) {
    static State was, one, two;
    u32 bad = 0, ran = 0;
    for (u32 n = 0; n < count && bad < 25; n++) {
        for (u32 i = 0; i < 15; i++) reg[i] = rnd();
        reg[CPU_MODE] = MODE_SYSTEM, reg[REG_CPSR] = (rnd() & 0xF0000000) | 0x1F;
        reg[CPU_HALT_STATE] = CPU_ACTIVE, reg[REG_BUS_VALUE] = rnd(), reg[OAM_UPDATED] = 0, reg[REG_SLEEP_CYCLES] = 0;
        for (u32 i = 0; i < 512; i++) io_registers[i] = 0;
        for (u32 i = 0; i < 16; i++) {
            ws_cyc_seq[i][0] = (u8)(1 + rnd() % 5), ws_cyc_seq[i][1] = (u8)(1 + rnd() % 9);
            ws_cyc_nseq[i][0] = (u8)(1 + rnd() % 5), ws_cyc_nseq[i][1] = (u8)(1 + rnd() % 9);
        }
        const u32 kind = rnd() % 6, pc = loop(kind);
        if (pc == 0) continue;
        ran++;
        reg[REG_PC] = pc, idle_loop_target_pc = 0xFFFFFFFF;
        const s32 cycles = 1 + rnd() % (rnd() % 2 ? 300 : 6000);
        take(&was, 0);
        s32 left = cycles;
        while (left > 0) left = old_one(left);
        take(&one, left);
        put(&was);
        gba_cpu_run((u32)cycles);
        take(&two, run.cycles);
        if (memcmp(&one, &two, sizeof one) != 0) {
            printf("loop %u, %d cycles:", kind, cycles);
            for (u32 i = 0; i < REG_MAX; i++)
                if (one.reg_[i] != two.reg_[i]) printf(" r%u %08x/%08x (was %08x)", i, one.reg_[i], two.reg_[i], was.reg_[i]);
            if (one.cycles != two.cycles) printf(" cycles %d/%d", one.cycles, two.cycles);
            printf("%s\n", memcmp(one.ram, two.ram, sizeof one.ram) || memcmp(one.ewram_, two.ewram_, sizeof one.ewram_) ||
                   memcmp(one.vram_, two.vram_, sizeof one.vram_) ? " memory" : "");
            bad++;
        }
        put(&was);
    }
    printf("%u loops, %u differ\n", ran, bad);
    return bad != 0;
}

int main(int argc, char **argv) {
    setvbuf(stdout, NULL, _IOLBF, 0);   // a crash keeps what was found before it
    const u32 count = argc > 1 ? (u32)atoi(argv[1]) : 1000000;
    g_x = 0x9E3779B97F4A7C15ull ^ (argc > 2 ? (u64)atoi(argv[2]) * 0x2545F4914F6CDD1Dull : 0);
    static State was, one, two;
    static u8 rom[0x8000 * 3];
    for (u32 i = 0; i < sizeof rom; i++) rom[i] = (u8)rnd();
    static u8 apart[sizeof rom + GAMEPAK_PAGE_SIZE];   // its pages, none beside the one before it
    const auto held = [&](u32 page) { return apart + GAMEPAK_PAGE_SIZE * (page * 7 % (3 * 8)); };
    for (u32 i = 0; i < 3 * 8; i++) memcpy(held(i), rom + GAMEPAK_PAGE_SIZE * i, GAMEPAK_PAGE_SIZE);
    for (u32 i = 0; i < 512; i++) memory_map_read[(0x02000000 >> 15) + i] = ewram + 0x8000 * (i % 8);
    for (u32 i = 0; i < 512; i++) memory_map_read[(0x03000000 >> 15) + i] = iwram + 0x8000;
    memory_map_read[0] = bios_rom, memory_map_read[0x04000000 >> 15] = (u8 *)io_registers;
    for (u32 i = 0; i < 3; i++) memory_map_read[(0x06000000 >> 15) + i] = vram + 0x8000 * i;
    // the cartridge for each of them: cpu.cc's 32 KB pages, gba_cpu.cc's 4 KB ones
    for (u32 i = 0; i < 5 * 512; i++) memory_map_read[(0x08000000 >> 15) + i] = rom + 0x8000 * ((i & 0x3FF) % 3);
    for (u32 i = 0; i < GAMEPAK_PAGES; i++) gamepak_map[i] = held(i % (3 * 8));
    const bool whole = argc > 3;
    if (whole) memcpy(bios_rom, open_gba_bios_rom, sizeof bios_rom);
    if (argc > 4) find_mixers(argv[4]);
    for (u32 i = 0; i < sizeof bios_rom && !whole; i++) bios_rom[i] = (u8)rnd();
    for (u32 i = 0; i < 0x8000; i++) iwram[0x8000 + i] = (u8)rnd(), ewram[i] = (u8)rnd();
    gamepak_size = sizeof rom;
    init_main();                        // the timers and the sound as a game finds them
    init_sound();
    // and its pages held, for a read the map has not
    gamepak_buffers[0] = rom, gamepak_buffer_count = 1;
    for (s16 i = 0; i < 3 * 8; i++) gamepak_page_slot[i] = gamepak_slot_page[i] = i;
    if (whole) return loops(count);
    for (u32 n = 0, bad = 0; n < count; n++) {
        static const u32 MODES[] = {MODE_USER, MODE_SYSTEM, MODE_IRQ, MODE_FIQ, MODE_SUPERVISOR, MODE_ABORT, MODE_UNDEFINED};
        static const u32 BITS[] = {0x10, 0x1F, 0x12, 0x11, 0x13, 0x17, 0x1B};
        const bool t = rnd() & 1;
        const u32 m = rnd() % 7;
        for (u32 i = 0; i < 15; i++) reg[i] = rnd() % 3 ? address() : rnd() % 3 ? rnd() : rnd() % 40;
        for (u32 i = 0; i < 6; i++) spsr[i] = (rnd() & 0xF00000E0) | BITS[rnd() % 7];
        for (u32 i = 0; i < 49; i++) reg_mode[0][i] = rnd();
        reg[CPU_MODE] = MODES[m];
        reg[REG_CPSR] = (rnd() & 0xF00000C0) | BITS[m] | (t ? 0x20 : 0);
        reg[CPU_HALT_STATE] = CPU_ACTIVE, reg[REG_BUS_VALUE] = rnd();
        reg[OAM_UPDATED] = 0, reg[REG_SLEEP_CYCLES] = 0;
        for (u32 i = 0; i < 512; i++) io_registers[i] = 0;
        write_ioreg(REG_IME, rnd() & 1), write_ioreg(REG_IE, rnd() & 0x3FFF), write_ioreg(REG_IF, rnd() % 3 ? 0 : rnd() & 0x3FFF);
        for (u32 i = 0; i < 16; i++) {
            ws_cyc_seq[i][0] = (u8)(1 + rnd() % 5), ws_cyc_seq[i][1] = (u8)(1 + rnd() % 9);
            ws_cyc_nseq[i][0] = (u8)(1 + rnd() % 5), ws_cyc_nseq[i][1] = (u8)(1 + rnd() % 9);
        }
        // the instruction, in work RAM, the last of its page at times, or in the cartridge
        static const u32 PCS[] = {0x03000400, 0x03007FFC, 0x02000400, 0x02007FFC, 0x08000400, 0x08007FFC};
        const u32 pc = PCS[rnd() % 6];
        u8 *const at = memory_map_read[pc >> 15] + (pc & 0x7FFF);
        u32 op = rnd();
        if (!t && rnd() % 4) op = (op & 0x0FFFFFFF) | 0xE0000000;
        if (!t && rnd() % 3 == 0) op &= ~(rnd() % 3 ? 0x0C000000u : 0x0E000000u);
        if (!t && rnd() % 8 == 0) op = (op & ~0x0F0000F0u) | 0x90;
        memcpy(at, &op, 4);
        if (pc >> 24 == 8) memcpy(held((pc & 0x7FFF) / GAMEPAK_PAGE_SIZE) + pc % GAMEPAK_PAGE_SIZE, &op, 4);
        reg[REG_PC] = t && !(pc & 2) && rnd() % 2 ? pc + 2 : pc;
        idle_loop_target_pc = rnd() % 3 ? 0xFFFFFFFF : reg[REG_PC] + (t ? 2 : 4);
        take(&was, 0);
        const s32 left = old_one(1);
        take(&one, left);
        put(&was);
        gba_cpu_run(1);
        take(&two, run.cycles);
        if (memcmp(&one, &two, sizeof one) != 0) {
            printf("%s %08x at %08x, mode %x:", t ? "thumb" : "arm", t ? (was.reg_[REG_PC] & 2 ? op >> 16 : op & 0xFFFF) : op,
                   was.reg_[REG_PC], was.reg_[CPU_MODE]);
            for (u32 i = 0; i < REG_MAX; i++)
                if (one.reg_[i] != two.reg_[i]) printf(" r%u %08x/%08x (was %08x)", i, one.reg_[i], two.reg_[i], was.reg_[i]);
            if (one.cycles != two.cycles) printf(" cycles %d/%d", one.cycles, two.cycles);
            if (memcmp(one.ram, two.ram, sizeof one.ram)) printf(" iwram");
            if (memcmp(one.ewram_, two.ewram_, sizeof one.ewram_)) printf(" ewram");
            if (memcmp(one.vram_, two.vram_, sizeof one.vram_)) printf(" vram");
            if (memcmp(one.eeprom, two.eeprom, sizeof one.eeprom) || memcmp(one.save, two.save, sizeof one.save)) printf(" save");
            if (memcmp(one.io, two.io, sizeof one.io)) printf(" io");
            if (memcmp(one.mode, two.mode, sizeof one.mode) || memcmp(one.spsr_, two.spsr_, sizeof one.spsr_)) printf(" banks");
            const u32 rn = t ? (was.reg_[REG_PC] & 2 ? op >> 16 : op) >> 8 & 7 : op >> 16 & 15;
            printf(" | base r%u %08x\n", rn, was.reg_[rn]);
            if (++bad == 25) return 1;
        }
        put(&was);
        if (n + 1 == count) {
            printf("%u instructions, %u differ\n", count, bad);
            return bad != 0;
        }
    }
    return 0;
}
