// The Mega Drive's Z80: MAME's (.mame/z80.cpp, fetch.sh; BSD-3-Clause,
// Juergen Buchmueller), as MAME has it, between port/mame/ and
// port/gen_core.c, which stands it where clownmdemu runs its own. Its
// interrupts and prefixes are timed as clownmdemu times them; the
// instructions the two do not agree on, gen_z80_check.py names.
//
// AN INSTRUCTION AT A TIME, each knowing when it began (gen_z80_at), since a
// read or a write outside the Z80's own memory brings the sound chips to that
// moment, and may end the run. A DD or an FD is an instruction of its own.
// The interrupt is looked at after an instruction, but not after a prefix or
// an EI, and goes to 0x38, as mode 1 has it, the only one a game can use
// with nothing on the console's bus to answer.
#include <string.h>

#include "cpu/z80.h"
#undef Z80

#include "gen_z80.h"

uint8_t *gen_z80_ram;
uint32_t gen_z80_at;
int gen_z80_stop;

namespace {
inline UINT8 bus_read(UINT16 a) { return a < 0x4000 ? gen_z80_ram[a & 0x1fff] : gen_z80_read(a); }
inline void bus_write(UINT16 a, UINT8 v) {
    if (a < 0x4000)
        gen_z80_ram[a & 0x1fff] = v;
    else
        gen_z80_write(a, v);
}
// The console has nothing on the Z80's ports.
inline UINT8 port_read(UINT16) { return 0xff; }
inline void port_write(UINT16, UINT8) {}
inline int irq_vector(int) { return 0xff; }
#include "z80.cpp"

z80_device cpu(machine_config(), "", nullptr, 0);
bool pending;                   // the interrupt line, until it is taken
unsigned prefix;                // the DD or FD the next instruction is under, or 0

enum { OPCODE_EI = 0xfb, INTERRUPT_STATES = 13 };

inline void z80_device::run_op(unsigned o) { EXEC(op, o); }
void z80_device::run_dd(unsigned o) { EXEC(dd, o); }
void z80_device::run_fd(unsigned o) { EXEC(fd, o); }

// One instruction and the interrupt after it: its T-states.
inline int z80_device::step() {
    m_icount = 0;
    unsigned was = prefix, o = rop();
    m_r++;
    if (o == 0xdd || o == 0xfd) {
        prefix = o;
        return 4;
    }
    if (__builtin_expect(was != 0, 0)) {
        prefix = 0;
        m_icount += 4;          // the prefix's own, which MAME counts in here
        if (was == 0xdd)
            run_dd(o);
        else
            run_fd(o);
    } else {
        run_op(o);
    }
    if (__builtin_expect(pending, 0) && m_iff1 && o != OPCODE_EI) {
        pending = false;
        m_iff1 = m_iff2 = 0;
        leave_halt();
        push(m_pc);
        m_pc.d = 0x38;
        m_icount -= INTERRUPT_STATES;
    }
    return -m_icount;
}
}

void gen_z80_init(void) {
    cpu.device_start();
    memset(&cpu.m_regs, 0, sizeof cpu.m_regs);
    gen_z80_reset();
}

void gen_z80_reset(void) {
    cpu.m_pc.d = 0;
    cpu.m_iff1 = cpu.m_iff2 = cpu.m_halt = 0;
    pending = false;
    prefix = 0;
}

void gen_z80_interrupt(int on) {
    pending = on;
}

uint32_t gen_z80_run(uint32_t next, uint32_t target) {
    gen_z80_stop = 0;
    while (next <= target) {
        gen_z80_at = next;
        next += 15u * (uint32_t)cpu.step();
        if (__builtin_expect(gen_z80_stop, 0)) {
            return target + (next - gen_z80_at);
        }
    }
    return next;
}
