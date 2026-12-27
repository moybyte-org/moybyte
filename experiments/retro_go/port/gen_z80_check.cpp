// The Mega Drive's two Z80s, an instruction at a time, for gen_z80_check.py:
// MAME's as the module runs it (gen_z80.cpp, included whole) and clownmdemu's
// own. Every opcode of each prefix is run RUNS times from the same random
// registers and memory, and what the two leave different is a line of its
// own: the prefix, the opcode, then for the registers, the flags, the program
// counter and the memory how many runs differed, how many had MAME's set the
// flags no manual documents (bits 3 and 5), which clownmdemu's leaves 0, and the T-states clownmdemu's and MAME's took, of a
// run where they differ if any does. Half the runs have interrupts on, and
// half the interrupt line up.
#include <stdio.h>
#include <stdlib.h>

#include "libraries/clowncommon/clowncommon.h"  // the headers it takes, first and with C++'s names
extern "C" {
#include "libraries/clownz80/source/interpreter.h"
}

#include "gen_z80.cpp"
#undef A
#undef B
#undef C
#undef F
#undef SP
#undef PC

enum { RUNS = 400, UNDOCUMENTED = 0x28 };

static uint8_t mine[65536], theirs[65536];

uint8_t gen_z80_read(uint16_t a) {
    return mine[a];
}

void gen_z80_write(uint16_t a, uint8_t v) {
    mine[a] = v;
}

// The Z80's own 8 KB, at 0 and again at 0x2000, as gen_z80.cpp has it.
static unsigned place(cc_u16f a) {
    return a < 0x4000 ? a & 0x1fff : a & 0xffff;
}

static cc_u16f their_read(void *, cc_u16f a) {
    return theirs[place(a)];
}

static void their_write(void *, cc_u16f a, cc_u16f v) {
    theirs[place(a)] = (uint8_t)v;
}

static void their_log(void *, const char *, ...) {
}

static uint32_t draw(void) {
    static uint32_t x = 2463534242u;
    x ^= x << 13;
    x ^= x >> 17;
    return x ^= x << 5;
}

// Loops of a few random instructions, run to a random time turn by turn and
// with those that only wait gone over: the registers, R with them, the
// memory and the time after must be the same.
static bool waits_same(unsigned loops) {
    static const uint8_t body[] = {0x00, 0x7e, 0xb7, 0xa7, 0x3a, 0xe6, 0xfe, 0x47, 0x78, 0xd9, 0x08, 0x3c, 0x05, 0x04, 0x0b,
                                   0x23, 0x2b, 0x77, 0x32, 0x07, 0x0f, 0xcb, 0xdd, 0xfd, 0xed, 0xf3, 0xfb, 0x76, 0xc5, 0xc1};
    static const uint8_t back[] = {0x18, 0x20, 0x28, 0x30, 0x38, 0x10, 0xc3, 0xc2, 0xca, 0xf2, 0xfa};
    static uint8_t start[65536];
    unsigned waited_for = 0, went = 0;
    for (unsigned k = 0; k < loops; k++) {
        for (unsigned i = 0; i < 0x2000; i++) {
            mine[i] = (uint8_t)(draw() & (draw() & 1 ? 0xff : 0));
        }
        unsigned at = 0x100 + draw() % 0x1c00, top = at, n = draw() % 6;
        for (unsigned i = 0; i < n; i++) {
            uint8_t op = body[draw() % sizeof body];
            mine[at++] = op;
            if (op == 0x3a || op == 0x32) {             // an address, one in sixteen of the bus's
                mine[at++] = (uint8_t)draw();
                mine[at++] = (uint8_t)(draw() % 16 == 0 ? 0x60 : draw() % 0x20);
            } else if (op == 0xe6 || op == 0xfe) {
                mine[at++] = (uint8_t)draw();
            } else if (op == 0xcb || op == 0xed) {
                mine[at++] = (uint8_t)(op == 0xcb ? draw() : 0x44);
            }
        }
        uint8_t op = back[draw() % sizeof back];
        mine[at++] = op;
        if (op >= 0xc0) {
            mine[at++] = (uint8_t)top;
            mine[at++] = (uint8_t)(top >> 8);
        } else {
            mine[at] = (uint8_t)(top - at - 1);
            at++;
        }
        memset(&cpu.m_regs, 0, sizeof cpu.m_regs);
        for (PAIR *w : {&cpu.m_af, &cpu.m_bc, &cpu.m_de, &cpu.m_hl, &cpu.m_ix, &cpu.m_iy, &cpu.m_af2, &cpu.m_bc2}) {
            w->d = draw() & 0xffff;
        }
        cpu.m_hl.d &= draw() % 16 ? 0x1fff : 0xffff;
        cpu.m_sp.d = 0x1ff0;
        cpu.m_pc.d = top;
        cpu.m_iff1 = cpu.m_iff2 = draw() & 1;
        pending = draw() % 8 == 0;
        const bool line = pending;
        const Z80_Regs from = cpu.m_regs;
        const uint32_t target = draw() % 60000;
        memcpy(start, mine, sizeof start);
        Z80_Regs end[2];
        uint32_t next[2];
        for (int waits = 0; waits < 2; waits++) {
            memcpy(waits ? mine : theirs, start, sizeof mine);
            cpu.m_regs = from;
            pending = line;
            prefix = 0;
            passed = 0;
            next[waits] = run(0, target / 2, waits);
            next[waits] = run(next[waits], target, waits);
            end[waits] = cpu.m_regs;
            end[waits].r &= 0x7f;
            if (!waits) {
                memcpy(theirs, mine, sizeof theirs);
            }
        }
        waited_for += passed != 0;
        went += passed;
        if (next[0] != next[1] || memcmp(&end[0], &end[1], sizeof end[0]) != 0 || memcmp(mine, theirs, sizeof mine) != 0) {
            printf("waits: loop %u, %02x %02x %02x %02x to %u: another end, %u and %u\n", k, start[top], start[top + 1],
                   start[top + 2], start[top + 3], target, next[0], next[1]);
            return false;
        }
    }
    printf("waits: %u loops the same, %u of them gone over, by %u turns\n", loops, waited_for, went);
    return true;
}

int main(int argc, char **) {
    static const char *const names[] = {"-", "cb", "ed", "dd", "fd", "ddcb", "fdcb"};
    static const uint8_t before[][2] = {{0, 0}, {0xcb, 0}, {0xed, 0}, {0xdd, 0}, {0xfd, 0}, {0xdd, 0xcb}, {0xfd, 0xcb}};
    ClownZ80_ReadAndWriteCallbacks bus = {their_read, their_write, their_log, NULL};
    ClownZ80_State s;
    ClownZ80_Constant_Initialise();
    ClownZ80_State_Initialise(&s);
    gen_z80_ram = mine;
    gen_z80_init();
    if (argc > 1) {
        return !waits_same(200000);
    }
    Z80_Regs &r = cpu.m_regs;
    for (int p = 0; p < 7; p++) {
        for (int op = 0; op < 256; op++) {
            if (p != 1 && p != 2 && p < 5 && (op == 0xcb || op == 0xed || op == 0xdd || op == 0xfd)) {
                continue;               // a prefix, with rows of its own or none
            }
            int regs = 0, flags = 0, quiet = 0, pcs = 0, mem = 0;
            unsigned took = 0, takes = 0;
            for (int run = 0; run < RUNS; run++) {
                PAIR w[6];
                for (int i = 0; i < 6; i++) {
                    w[i].d = draw() & 0xffff;
                }
                uint16_t pc = (uint16_t)draw(), n = pc;
                for (int i = 0; i < 6; i++) {           // what the pointers reach
                    for (int d = -130; d < 130; d++) {
                        unsigned a = place((uint16_t)(w[i].d + d));
                        mine[a] = theirs[a] = (uint8_t)draw();
                    }
                }
                uint8_t code[8];
                int c = 0;
                for (int i = 0; i < 2; i++) {
                    if (before[p][i] != 0) {
                        code[c++] = before[p][i];
                    }
                }
                if (p >= 5) {
                    code[c++] = (uint8_t)draw();
                }
                code[c++] = (uint8_t)op;
                for (int i = c; i < 8; i++) {
                    code[i] = (uint8_t)draw();
                }
                for (int i = 0; i < 8; i++, n++) {
                    mine[place(n)] = theirs[place(n)] = code[i];
                }
                bool on = draw() & 1, irq = draw() & 1;
                uint8_t a = (uint8_t)draw(), f = (uint8_t)(draw() & ~UNDOCUMENTED), a2 = (uint8_t)draw();
                memset(&s, 0, sizeof s);
                s.program_counter = pc;
                s.a = a, s.f = f, s.a_ = a2, s.f_ = 0x41;
                s.b = w[0].b.h, s.c = w[0].b.l, s.d = w[1].b.h, s.e = w[1].b.l, s.h = w[2].b.h, s.l = w[2].b.l;
                s.ixh = w[3].b.h, s.ixl = w[3].b.l, s.iyh = w[4].b.h, s.iyl = w[4].b.l;
                s.stack_pointer = w[5].w.l;
                s.interrupts_enabled = on, s.interrupt_pending = irq, s.i = 0x12, s.r = 0x34;
                s.b_ = 1, s.c_ = 2, s.d_ = 3, s.e_ = 4, s.h_ = 5, s.l_ = 6;
                memset(&r, 0, sizeof r);
                r.pc.d = pc;
                r.af.d = a << 8 | f, r.af2.d = a2 << 8 | 0x41;
                r.bc = w[0], r.de = w[1], r.hl = w[2], r.ix = w[3], r.iy = w[4], r.sp = w[5];
                r.iff1 = r.iff2 = on, pending = irq, r.i = 0x12, r.r = 0x34;
                r.bc2.d = 0x102, r.de2.d = 0x304, r.hl2.d = 0x506;
                unsigned t = 0, m = 0;
                do {
                    t += (unsigned)ClownZ80_DoInstruction(&s, &bus);
                } while (s.register_mode != 0);
                do {
                    m += (unsigned)cpu.step();
                } while (prefix != 0);
                if (t != m || took == takes) {
                    took = t, takes = m;        // two that differ, where any do
                }
                regs += s.a != r.af.b.h || (s.b << 8 | s.c) != r.bc.w.l || (s.d << 8 | s.e) != r.de.w.l ||
                        (s.h << 8 | s.l) != r.hl.w.l || (s.ixh << 8 | s.ixl) != r.ix.w.l ||
                        (s.iyh << 8 | s.iyl) != r.iy.w.l || s.stack_pointer != r.sp.w.l || s.a_ != r.af2.b.h ||
                        (s.b_ << 8 | s.c_) != r.bc2.w.l || (s.d_ << 8 | s.e_) != r.de2.w.l ||
                        (s.h_ << 8 | s.l_) != r.hl2.w.l || (s.interrupts_enabled != 0) != (r.iff1 != 0) || (s.interrupt_pending != 0) != pending;
                unsigned off = s.f ^ r.af.b.l, extra = off & UNDOCUMENTED;
                extra = (s.f & UNDOCUMENTED) == 0 ? extra : 0;
                flags += off != extra || s.f_ != r.af2.b.l;
                quiet += extra != 0;
                pcs += s.program_counter != r.pc.w.l;
                if (memcmp(mine, theirs, sizeof mine) != 0) {
                    mem++;
                    memcpy(theirs, mine, sizeof mine);
                }
            }
            printf("%s %02x %d %d %d %d %d %u %u\n", names[p], op, regs, flags, pcs, mem, quiet, took, takes);
        }
    }
    return 0;
}
