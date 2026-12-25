// The Mega Drive's Z80 (gen_z80.cpp), as port/gen_core.c runs it. Times are
// the console's master cycles from the frame's start, 15 to a T-state.
#ifndef GEN_Z80_H
#define GEN_Z80_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

extern uint8_t *gen_z80_ram;            // its 8 KB, at 0 and again at 0x2000; the rest is asked for
extern uint32_t gen_z80_at;             // when the instruction that runs began
extern int gen_z80_stop;                // set by a read or a write: the run ends after it
uint8_t gen_z80_read(uint16_t a);       // port/gen_core.c's
void gen_z80_write(uint16_t a, uint8_t v);

void gen_z80_init(void);
void gen_z80_reset(void);               // the reset line: the registers stay
void gen_z80_interrupt(int on);         // the line, taken after an instruction with interrupts on
// Runs every instruction that begins by `target`, the next at `next`: when the one after begins.
uint32_t gen_z80_run(uint32_t next, uint32_t target);

#ifdef __cplusplus
}
#endif
#endif
