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
#endif

int gen_m68k_ack(int level);
#define M68K_EMULATE_INT_ACK 2
#define M68K_INT_ACK_CALLBACK(A) gen_m68k_ack(A)

#define M68K_TAS_HAS_CALLBACK 2
#define M68K_TAS_CALLBACK() 0

#include "m68kconf.h"                   // Musashi's own, for every other choice

#endif
