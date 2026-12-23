// Musashi as the Mega Drive module's 68000 (port/gen_m68k.c): a 68000 alone,
// its interrupts acknowledged to the console's bus, and a TAS that writes
// nothing back, which is how the console's bus answers one.
#ifndef GEN_M68KCONF_H
#define GEN_M68KCONF_H

#define M68K_EMULATE_010 0
#define M68K_EMULATE_EC020 0
#define M68K_EMULATE_020 0
#define M68K_EMULATE_030 0
#define M68K_EMULATE_040 0
#define M68K_EMULATE_PMMU 0
#define M68K_CYCLE_TYPES 1              // the 68000's cycles alone (musashi.patch)

#ifndef GEN_PLAIN_68K
#define M68K_SEPARATE_READS 1           // an instruction's own words apart from its data

// What musashi.patch does once these are set. An instruction's words come
// from the window it runs in, the cartridge's or the work RAM's (gen_bus.h),
// with a call only where it leaves it; the jump table holds each handler
// beside its cycles; and a loop that only waits runs its whole turns at once.
// The count is of the writes to work RAM, the Z80's too, and of the bus's
// answers, so such a loop never passes over one.
extern const unsigned short *g_gen_code;
extern unsigned int g_gen_code_at, g_gen_code_bytes, g_gen_touched;
unsigned int gen_fetch(unsigned int address);
static inline unsigned int gen_fetch_16(unsigned int address) {
    unsigned int at = address - g_gen_code_at;
    return at < g_gen_code_bytes ? g_gen_code[at / 2] : gen_fetch(address);
}
#define M68K_FETCH_16(address) gen_fetch_16(address)
#define M68K_PACKED_TABLE
#define M68K_TOUCHED g_gen_touched
#define M68K_LOOP_LEFT 32               // cycles a skip leaves: over the branch's own, not yet counted
#endif

int gen_m68k_ack(int level);
#define M68K_EMULATE_INT_ACK 2
#define M68K_INT_ACK_CALLBACK(A) gen_m68k_ack(A)

#define M68K_TAS_HAS_CALLBACK 2
#define M68K_TAS_CALLBACK() 0

#include "m68kconf.h"                   // Musashi's own, for every other choice

#endif
