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

int main(void) {
    static const char *const names[] = {"-", "cb", "ed", "dd", "fd", "ddcb", "fdcb"};
    static const uint8_t before[][2] = {{0, 0}, {0xcb, 0}, {0xed, 0}, {0xdd, 0}, {0xfd, 0}, {0xdd, 0xcb}, {0xfd, 0xcb}};
    ClownZ80_ReadAndWriteCallbacks bus = {their_read, their_write, their_log, NULL};
    ClownZ80_State s;
    ClownZ80_Constant_Initialise();
    ClownZ80_State_Initialise(&s);
    gen_z80_ram = mine;
    gen_z80_init();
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
