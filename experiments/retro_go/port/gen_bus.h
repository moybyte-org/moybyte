// The Mega Drive's cartridge and work RAM as the two CPUs read them with no
// call into the core's bus (gen_m68k.c, gen_core.c): most of what a game
// reads, where the bus's own answer has no effect but the word.
//
// A cartridge held in pages (gen_pages.h) has its blocks' pointers as they are
// asked for. Each half megabyte of the cartridge's four is a window onto one bank of
// the ROM. A window is direct while the core would read the ROM through it:
// a cartridge in, no save RAM mapped over it, inside the ROM's end. What
// says so is the core's own state, which only a call into the bus can
// change, so it is compared after every such call and at the top of every
// slice (gen_bus_map). Everything else is the core's bus: the video chip,
// the pads, the Z80's memory and its bus request, the bank registers, save
// RAM, and what a write to any of them starts.
#ifndef GEN_BUS_H
#define GEN_BUS_H

#include <string.h>

#include "clownmdemu.h"
#include "gen_pages.h"

#define GEN_WINDOW 0x80000u
#define GEN_BLOCK GEN_PAGE

typedef struct {
    const cc_u16l *block[0x1000000u / GEN_BLOCK];   // the bus has no say in: the cartridge's whole ones and the RAM's
    const cc_u16l *words[8];            // NULL too where the cartridge is in pages
    cc_u32l bytes[8];                   // what the window holds of the ROM: 0 is the bus's
    cc_u16l *ram;                       // the 68000's 64 KB
    cc_u8l banks[8];                    // the state the windows were made from
    cc_u8l save, in;
} gen_bus_t;

extern gen_bus_t g_gen_bus;

void gen_bus_remap(const ClownMDEmu *emu);

static inline void gen_bus_map(const ClownMDEmu *emu) {
#if defined GEN_PLAIN_68K && defined GEN_PLAIN_Z80
    (void)emu;                          // nothing takes the direct path
#else
    if (memcmp(g_gen_bus.banks, emu->state.cartridge_bankswitch, sizeof g_gen_bus.banks) != 0 ||
        g_gen_bus.save != emu->state.external_ram.mapped_in ||
        g_gen_bus.in != emu->state.cartridge_inserted || g_gen_bus.ram == NULL) {
        gen_bus_remap(emu);
    }
#endif
}

// A block of a cartridge in pages, whose window has it.
const cc_u16l *gen_bus_page(unsigned int address);

// The word at `address` (24 bits), or NULL where the bus answers it.
static inline const cc_u16l *gen_bus_word(unsigned int address) {
    if (address < 0x400000u) {
        unsigned int w = address / GEN_WINDOW, at = address % GEN_WINDOW;
        if (at >= g_gen_bus.bytes[w]) {
            return NULL;
        }
        if (gen_paged) {
            const cc_u16l *block = g_gen_bus.block[address / GEN_BLOCK];
            return (block != NULL ? block : gen_bus_page(address)) + address % GEN_BLOCK / 2;
        }
        return g_gen_bus.words[w] + at / 2;
    }
    return address >= 0xE00000u ? g_gen_bus.ram + (address / 2 & 0x7FFFu) : NULL;
}

#endif
