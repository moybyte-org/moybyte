/* SPDX-License-Identifier: BSD-3-Clause
 * The sized types, PAIR and the register file's names are MAME's, Copyright
 * Juergen Buchmueller.
 *
 * The Z80 as SMS Plus calls it (its files include "cpu/z80.h"), over MAME's
 * core: port/moy_z80.cpp. The Z80 file SMS Plus came with, and its headers,
 * are not here (fetch.sh, SMS PLUS'S Z80): this is written from what SMS
 * Plus's own files name. */
#ifndef MOY_CPU_Z80_H
#define MOY_CPU_Z80_H

#include <stdint.h>

/* The names of MAME's sized types, which the sound chips use too. */
typedef uint8_t UINT8;
typedef uint16_t UINT16;
typedef uint32_t UINT32;
typedef int8_t INT8;
typedef int16_t INT16;
typedef int32_t INT32;

/* A register, by byte, by word and whole, little-endian as every target is. */
typedef union {
    struct { UINT8 l, h, h2, h3; } b;
    struct { UINT16 l, h; } w;
    UINT32 d;
} PAIR;

/* What a save state holds (state.c writes each field at its size), and the
 * console's memory and ports. */
typedef struct {
    PAIR pc, sp, af, bc, de, hl, ix, iy, wz, af2, bc2, de2, hl2;
    UINT8 r, r2, iff1, iff2, halt, im, i;
    UINT8 nmi_state, nmi_pending, irq_state, after_ei;
    int (*irq_callback)(int line);
    UINT8 (*mem_read)(UINT16 addr);
    void (*mem_write)(UINT16 addr, UINT8 value);
    void (*port_write)(UINT16 port, UINT8 value);
    UINT8 (*port_read)(UINT16 port);
} Z80_Regs;

enum { CLEAR_LINE, ASSERT_LINE };
#define INPUT_LINE_IRQ0 0
#define INPUT_LINE_NMI 32       /* any lower line is the interrupt */

#ifdef __cplusplus
extern "C" {
#endif

extern Z80_Regs *const z80_regs;
#define Z80 (*z80_regs)

/* The address space, 1 KB a page. */
extern unsigned char *cpu_readmap[64], *cpu_writemap[64];
/* The cycles run, but for those of a z80_execute still running. */
extern int z80_cycle_count;

void z80_init(int index, int clock, const void *config, int (*irq_callback)(int));
void z80_reset(void);
int z80_execute(int cycles);
void z80_set_irq_line(int line, int state);
void z80_reset_cycle_count(void);
int z80_get_elapsed_cycles(void);

#ifdef __cplusplus
}
#endif

#endif
