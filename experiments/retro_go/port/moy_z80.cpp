// SPDX-License-Identifier: BSD-3-Clause
// The loop in z80_device::run is MAME's execute_run, Copyright Juergen
// Buchmueller, changed.
//
// SMS Plus's Z80: MAME's (.mame/z80.cpp, fetch.sh; BSD-3-Clause, Juergen
// Buchmueller), as MAME has it, between port/mame/, what it takes from MAME,
// and port/cpu/z80.h, what SMS Plus calls. In a namespace of its own, so what
// nothing here calls is dropped and what is called once is inlined.
//
// What SMS Plus counts on beside the instructions is here, written from what
// its files call and how they time a frame (z80_check.py plays it):
//   its loop. An execute takes an NMI that came between two of them, then
// runs an instruction at a time while T-states are left, any interrupt due
// before it. An interrupt that takes the last of them leaves its handler's
// first instruction to the next execute, a scan line on, where MAME's own
// loop (execute_run) runs it at once.
//   the T-states run, for the beam: whole executes in z80_cycle_count, and
// the one still running in z80_get_elapsed_cycles.
//   its power-on: the stack where the console's BIOS leaves it, which a cart
// started without a BIOS may count on, and no memory or ports until SMS Plus
// gives them.
//   its reset, which also wakes a halted CPU and puts the interrupt mode
// back, as the pin does.
#include <string.h>

#include "cpu/z80.h"
#undef Z80

unsigned char *cpu_readmap[64], *cpu_writemap[64];
int z80_cycle_count;

namespace {
// A read is its page's byte, a write the mapper's.
inline UINT8 bus_read(UINT16 a) { return cpu_readmap[a >> 10][a & 0x3ff]; }
inline void bus_write(UINT16 a, UINT8 v) { z80_regs->mem_write(a, v); }
inline UINT8 port_read(UINT16 a) { return z80_regs->port_read(a); }
inline void port_write(UINT16 a, UINT8 v) { z80_regs->port_write(a, v); }
inline int irq_vector(int line) { return z80_regs->irq_callback(line); }
#include "z80.cpp"

z80_device cpu(machine_config(), "", nullptr, 0);
int running;                    // the T-states of the execute running, 0 with none

void z80_device::run(int cycles) {
    m_icount = cycles;
    if (m_nmi_pending)
        take_nmi();
    while (m_icount > 0) {
        if (m_irq_state != CLEAR_LINE && m_iff1 && !m_after_ei) {
            take_interrupt();
            if (m_icount <= 0)
                break;
        }
        m_after_ei = FALSE;
        m_r++;
        EXEC(op, rop());
    }
}

UINT8 read_none(UINT16) { return 0; }
void write_none(UINT16, UINT8) {}
}

Z80_Regs *const z80_regs = &cpu.m_regs;

void z80_init(int, int, const void *, int (*irq_callback)(int)) {
    cpu.device_start();
    cpu.SP = 0xdff0;
    z80_regs->irq_callback = irq_callback;
    z80_regs->mem_read = z80_regs->port_read = read_none;
    z80_regs->mem_write = z80_regs->port_write = write_none;
}

void z80_reset(void) {
    cpu.device_reset();
    z80_regs->halt = z80_regs->im = 0;
}

int z80_execute(int cycles) {
    running = cycles;
    cpu.run(cycles);
    int ran = cycles - cpu.m_icount;
    running = 0;
    z80_cycle_count += ran;
    return ran;
}

void z80_set_irq_line(int line, int state) {
    cpu.execute_set_input(line, state);
}

void z80_reset_cycle_count(void) {
    z80_cycle_count = 0;
}

int z80_get_elapsed_cycles(void) {
    return z80_cycle_count + (running ? running - cpu.m_icount : 0);
}
