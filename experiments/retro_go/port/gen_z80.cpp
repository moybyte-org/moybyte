// The Mega Drive's Z80: MAME's (.mame/z80.cpp, fetch.sh; BSD-3-Clause,
// Juergen Buchmueller), between port/mame/ and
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
//
// A LOOP THAT ONLY WAITS. A sound driver waits for the 68000 or for time, half
// its instructions and more. Nobody else touches its memory while it runs
// here, so a loop that comes back with every register as it was, having
// changed no byte and asked nothing of the bus, comes back so each time: the
// turns there is room for go at once, R and the time with them, and the last
// is run. So do those of a DJNZ on itself, B with them.
#include <string.h>

#define Z80_FLAGS_WORKED_OUT            // mame.patch: no 256 KB of tables
#include "cpu/z80.h"
#undef Z80

#include "gen_z80.h"

uint8_t *gen_z80_ram;
uint32_t gen_z80_at;
int gen_z80_stop;
static uint32_t touched, passed;       // counts: the bytes changed and what was asked of the bus, and the turns not run

namespace {
inline UINT8 bus_read(UINT16 a) {
    if (a < 0x4000)
        return gen_z80_ram[a & 0x1fff];
    touched++;
    return gen_z80_read(a);
}
inline void bus_write(UINT16 a, UINT8 v) {
    if (a < 0x4000) {
        touched += gen_z80_ram[a & 0x1fff] != v;
        gen_z80_ram[a & 0x1fff] = v;
    } else {
        touched++;
        gen_z80_write(a, v);
    }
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

namespace {
enum { DJNZ = 0x10, DJNZ_T = 13 };

// The last branch back: where to, the count of what was touched, and once it
// has come back with nothing touched (`held`), the time and R then and every
// register a turn may leave another way.
struct {
    uint32_t pc, touched, at;
    unsigned r;
    int rest;
    bool held;
    PAIR regs[12];
} turn;

inline bool same_registers() {
    const PAIR now[12] = {cpu.m_af, cpu.m_bc, cpu.m_hl, cpu.m_de, cpu.m_ix, cpu.m_iy, cpu.m_sp, cpu.m_wz,
                          cpu.m_af2, cpu.m_bc2, cpu.m_de2, cpu.m_hl2};
    const int rest = cpu.m_iff1 | cpu.m_iff2 << 1 | cpu.m_halt << 2 | pending << 3;
    bool same = turn.rest == rest;
    turn.rest = rest;
    for (int i = 0; i < 12; i++) {
        same &= turn.regs[i].d == now[i].d;
        turn.regs[i] = now[i];
    }
    return same;
}

// The same branch back with nothing touched since the last, the time now
// `next`: the time once the turns that fit before `target` are over.
__attribute__((noinline)) uint32_t waited(uint32_t next, uint32_t target) {
    const uint32_t was = turn.at;
    const unsigned r = cpu.m_r, before = turn.r;
    const bool back = turn.held;
    turn.held = true;
    turn.at = next;
    turn.r = r;
    if (same_registers() && back && target > next) {
        const uint32_t turns = (target - next) / (next - was);
        cpu.m_r += turns * (r - before);
        passed += turns;
        next += turns * (next - was);
        turn.pc = ~0u;                  // what is left of the time is less than a turn
    }
    return next;
}

// A DJNZ gone back to itself at `next`.
__attribute__((noinline)) uint32_t counted(uint32_t next, uint32_t target) {
    uint32_t turns = (cpu.m_bc.b.h - 1) & 0xff;
    const uint32_t room = target > next ? (target - next) / (15u * DJNZ_T) : 0;
    turns = turns < room ? turns : room;
    cpu.m_bc.b.h -= turns;
    cpu.m_r += turns;
    passed += turns;
    return next + turns * 15u * DJNZ_T;
}

inline __attribute__((always_inline)) uint32_t run(uint32_t next, uint32_t target, bool waits) {
    gen_z80_stop = 0;
    turn.pc = ~0u;                      // the 68000 may have written since
    while (next <= target) {
        const uint32_t pc = cpu.m_pc.d;
        gen_z80_at = next;
        next += 15u * (uint32_t)cpu.step();
        if (__builtin_expect(gen_z80_stop, 0)) {
            return target + (next - gen_z80_at);
        }
        const uint32_t to = cpu.m_pc.d;
        if (waits && to <= pc && prefix == 0) {
            if (to == turn.pc && touched == turn.touched) {
                next = waited(next, target);
            } else {
                turn.pc = to;
                turn.touched = touched;
                turn.held = false;
            }
            if (to == pc && to < 0x3fff && gen_z80_ram[to & 0x1fff] == DJNZ) {
                next = counted(next, target);
            }
        }
    }
    return next;
}
}

// A GEN_PLAIN_WAITS build runs every turn, the reference check_gen.py plays.
uint32_t gen_z80_run(uint32_t next, uint32_t target) {
#ifdef GEN_PLAIN_WAITS
    return run(next, target, false);
#else
    return run(next, target, true);
#endif
}
