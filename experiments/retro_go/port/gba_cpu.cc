// SPDX-License-Identifier: GPL-2.0-or-later
//
// The ARM7TDMI of the Game Boy Advance module where the core has no JIT:
// gpSP's interpreter (.gpsp/cpu.cc, Copyright (C) 2006 Exophase) with a small
// function for each form of an instruction, in place of execute_arm. Its
// registers, its cycles and its corners are cpu.cc's to the bit, unhandled
// encodings with them; check_gba_cpu.py holds it to that.
//
// WHAT AN INSTRUCTION COSTS. A handler is found by the bits that name the
// instruction's form, so what the form decides is decided when it is compiled.
// The flags are kept as the values they are of (Run's n, z, v) and packed into
// CPSR where somebody reads it. The code is read by a pointer that holds over
// a page, and so are the page's wait states: Point() finds both where the PC
// leaves the page. A page is the cartridge's (gba_memory.h), 4 KB, and
// gamepak_code_page keeps the one under the pointer. The PC is what a handler returns; reg[15] is set for
// the forms that read it, and before every call out of here.
//
// LEAVING. A loop ends when its cycles do. What ends it sooner (an interrupt
// or a halt a store asked for, a change to the other instruction set) takes
// OWED cycles from it and says why in Run's leave; Execute puts them back.
//
// WAITING. A game that waits for an interrupt often reads one word over and
// over. A loop that wrote nothing in a turn, read nothing whose reading does
// something, and came round with every register as it was comes round the
// same until the cycles end, since nothing else runs before that: the turns
// there is room for are taken off the cycles at once, and the last is run.
// Wrote says so where a store, a mode's change or such a read is made.
//
// A cheat's hook is not looked for: port/gba.c gives the core no cheats.
extern "C" {
#include "common.h"
}

extern "C" u32 idle_loop_target_pc;

namespace {

enum { NO = 0, ALERT, TURN, IRQ };              // Run's leave
enum : s32 { OWED = 0x40000000 };

struct Run {
    const u8 *code;                             // the page's host address less its guest one
    u32 page;                                   // the PC's
    s32 cost;                                   // an instruction's fetch on it
    s32 cycles;
    u32 n, z, c, v;                             // N and V in bit 31, Z where z is 0, C 0 or 1
    u32 leave, thumb;
    // the last branch back: where, the cycles there, a sum of the registers,
    // how often it came round the same, and whether anything was written since
    u32 at, sum, same, wrote;
    s32 then;
    u32 was[19];                        // the registers and the flags, once the sum was the same
};
Run run;

typedef u32 Form(u32 *r, Run *c, u32 op, u32 pc);       // the next PC

#define INLINE_ static inline __attribute__((always_inline))
#define LIKELY(x) __builtin_expect(!!(x), 1)
#define UNLIKELY(x) __builtin_expect(!!(x), 0)

INLINE_ u32 Ror(u32 v, u32 by) { return (v >> (by & 31)) | (v << (-by & 31)); }

INLINE_ void Pack(u32 *r, const Run *c) {
    r[REG_CPSR] = (c->n & 0x80000000u) | (u32)(c->z == 0) << 30 | c->c << 29 | c->v >> 31 << 28 |
                  (r[REG_CPSR] & 0xFF);
}
INLINE_ void Unpack(const u32 *r, Run *c) {
    const u32 f = r[REG_CPSR];
    c->n = f;
    c->z = ~f & 1u << 30;
    c->c = f >> 29 & 1;
    c->v = f << 3;
}

INLINE_ void Leave(Run *c, u32 why) {
    c->wrote = 1;
    if (c->leave == NO) {
        c->leave = why;
        c->cycles -= OWED;
    }
}

// The last branch back again, and nothing written since: the turns that
// cannot differ, once two have been the same.
__attribute__((noinline)) void Wait(const u32 *r, Run *c) {
    u32 sum = c->n ^ c->z;
    for (u32 i = 0; i < 15; i++) sum = (sum << 1 | sum >> 31) + r[i];
    const s32 turn = c->then - c->cycles;
    c->then = c->cycles;
    if (sum != c->sum) {
        c->sum = sum;
        c->same = 0;
        return;
    }
    const u32 flags[4] = {c->n, c->z, c->c, c->v};
    if (c->same++ == 0) {
        memcpy(c->was, r, 15 * 4);
        memcpy(c->was + 15, flags, sizeof flags);
    } else if (turn > 0 && !memcmp(c->was, r, 15 * 4) && !memcmp(c->was + 15, flags, sizeof flags)) {
        c->cycles -= (c->cycles - 1) / turn * turn;
        c->then = c->cycles;
    } else {
        c->same = 0;
    }
}
enum { NEAR = 32 };                     // the instructions of a loop that may be one
INLINE_ void Back(const u32 *r, Run *c, u32 pc, u32 to, u32 size) {
    if (to >= pc || pc - to >= NEAR * size) return;
    if (c->at == pc && !c->wrote) {
        Wait(r, c);
        return;
    }
    c->at = pc;
    c->wrote = c->same = 0;
}

__attribute__((noinline)) void Point(Run *c, u32 pc) {
    const u32 region = pc >> 24;
    const u8 *at = region < 8 && region != 4 ? memory_map_read[pc >> 15] : NULL;
    if (at != NULL) {
        gamepak_code_page = ~0u;
        c->code = (const u8 *)((uintptr_t)at - (uintptr_t)(pc & ~0x7FFFu));
    } else {                            // the cartridge, or nothing, which reads as it
        const u32 page = gamepak_page_of(pc);
        at = region - 8 < 6 ? gamepak_mapped(pc) : NULL;
        gamepak_code_page = page;
        if (at == NULL) at = load_gamepak_page(page);
        c->code = (const u8 *)((uintptr_t)at - (uintptr_t)(pc & ~(GAMEPAK_PAGE_SIZE - 1)));
    }
    c->page = pc >> GAMEPAK_PAGE_SHIFT;
    c->cost = ws_cyc_seq[pc >> 24 & 15][c->thumb ? 0 : 1];
}

// -- memory ----------------------------------------------------------------------

enum Kind { U8, S8, U16, S16, U32 };
INLINE_ u32 Bytes(Kind k) { return k <= S8 ? 1 : k <= S16 ? 2 : 4; }

INLINE_ u32 Take(const u8 *at, Kind k) {
    switch (k) {
        case U8: return *at;
        case S8: return (u32)(s32)*(const s8 *)at;
        case U16: return *(const u16 *)at;
        case S16: return (u32)(s32)*(const s16 *)at;
        default: return *(const u32 *)at;
    }
}

// Where a guest's address below 0x10000000 is, or NULL.
INLINE_ u8 *At(u32 a) {
    if (a & 0x08000000) {
        if ((a >> 24) > 0x0D) return NULL;
        u8 *const page = gamepak_mapped(a);
        return page != NULL ? page + (a & (GAMEPAK_PAGE_SIZE - 1)) : NULL;
    }
    u8 *const page = memory_map_read[a >> 15];
    return page != NULL ? page + (a & 0x7FFF) : NULL;
}

// A load that is no plain one, reg[15] the next PC: the BIOS, the registers,
// an address the size does not divide, a page of the cartridge not held.
template <Kind k> __attribute__((noinline)) void LoadOther(u32 *r, Run *c, u32 a, u32 rd) {
    const u32 region = a >> 24;
    const bool io = region == 4 && io_read_requires_handler(a);
    const u8 *map = NULL;
    if (a < 0x10000000) {
        c->cycles -= ws_cyc_nseq[region][k == U32];
        if ((region != 0 || r[REG_PC] < 0x4000) && !(a & (Bytes(k) - 1)) && !io) map = At(a);
    }
    if (map != NULL) {
        r[rd] = Take(map, k);
        return;
    }
    c->wrote = 1;
    const u32 pc = r[REG_PC];
    if (io) r[REG_PC] = pc - (c->thumb ? 2 : 4);
    u32 v;
    switch (k) {
        case U8: v = (u8)read_memory8(a); break;
        case S8: v = (u32)(s32)(s8)read_memory8(a); break;
        case U16: v = (u16)read_memory16(a); break;
        case S16: v = (u32)(s32)(s16)read_memory16_signed(a); break;
        default: v = read_memory32(a);
    }
    r[rd] = v;
    if (io) r[REG_PC] = pc;             // a register loaded into the PC is lost, as in cpu.cc
}

template <Kind k> INLINE_ void Load(u32 *r, Run *c, u32 a, u32 rd) {
    if (LIKELY(!(a & (0xF0000000u | (Bytes(k) - 1))))) {
        const u32 region = a >> 24;
        const u8 *map;
        if (LIKELY(region & 0xB) && LIKELY((map = At(a)) != NULL)) {
            c->cycles -= ws_cyc_nseq[region][k == U32];
            r[rd] = Take(map, k);
            return;
        }
    }
    LoadOther<k>(r, c, a, rd);
}

template <Kind k> __attribute__((noinline)) void StoreOther(Run *c, u32 a, u32 v) {
    if (a < 0x10000000) c->cycles -= ws_cyc_nseq[a >> 24][k == U32];
    const cpu_alert_type said = k == U8 ? write_memory8(a, (u8)v) : k == U16 ? write_memory16(a, (u16)v) : write_memory32(a, v);
    if (said & (CPU_ALERT_HALT | CPU_ALERT_IRQ)) Leave(c, ALERT);
    if ((a >> 24) == 4) c->page = ~0u;  // the wait states may have changed: Point() again
}

// The two work RAMs, which nobody waits for; reg[15] is the next PC.
template <Kind k> INLINE_ void Store(Run *c, u32 a, u32 v) {
    c->wrote = 1;
    a &= ~(Bytes(k) - 1);
    const u32 region = a >> 24;
    if (LIKELY((region & ~1u) == 2)) {
        c->cycles -= ws_cyc_nseq[region][k == U32];
        u8 *const at = memory_map_read[a >> 15] + (a & 0x7FFF);
        if (k == U8) *at = (u8)v;
        else if (k == U16) *(u16 *)at = (u16)v;
        else *(u32 *)at = v;
        return;
    }
    StoreOther<k>(c, a, v);
}

// One word of a block's transfer: the same, a sequential access each.
__attribute__((noinline)) u32 BlockLoad(u32 *r, Run *c, u32 a) {
    const u32 region = a >> 24;
    const bool io = region == 4 && io_read_requires_handler(a);
    if (a < 0x10000000) {
        c->cycles -= ws_cyc_seq[region][1];
        const u8 *const map = io ? NULL : At(a);
        if (map != NULL) return *(const u32 *)map;
    }
    c->wrote = 1;
    const u32 pc = r[REG_PC];
    if (io) r[REG_PC] = pc - (c->thumb ? 2 : 4);
    const u32 v = read_memory32(a);
    r[REG_PC] = pc;
    return v;
}
__attribute__((noinline)) void BlockStore(Run *c, u32 a, u32 v) {
    c->wrote = 1;
    if (a < 0x10000000) c->cycles -= ws_cyc_seq[a >> 24][1];
    if (write_memory32(a, v) & (CPU_ALERT_HALT | CPU_ALERT_IRQ)) Leave(c, ALERT);
    if ((a >> 24) == 4) c->page = ~0u;
}

// The host's address of `n` words at `a` that lie on one page as they are, or
// NULL: work RAM, and for a load the cartridge and video memory.
INLINE_ u8 *Whole(Run *c, u32 a, u32 n, bool store) {
    const u32 region = a >> 24;
    if (store) c->wrote = 1;
    if (region > 15 || (store ? (region & ~1u) != 2 : !(region & 0xB))) return NULL;
    const u32 page = region & 8 ? GAMEPAK_PAGE_SIZE : 0x8000;
    if ((a & (page - 1)) + n * 4 > page) return NULL;
    u8 *const at = At(a);
    if (at != NULL) c->cycles -= (s32)n * ws_cyc_seq[region][1];
    return at;
}

// -- ARM ---------------------------------------------------------------------------

// The second operand, by bits 4-6 or an immediate. `S` is where C is its carry.
enum { IMM = 8 };
template <unsigned how, bool S> INLINE_ u32 Operand(u32 *r, Run *c, u32 op) {
    if (how == IMM) {
        const u32 by = op >> 7 & 30, v = Ror(op & 0xFF, by);
        if (S && by) c->c = v >> 31;
        return v;
    }
    const u32 rm = op & 15;
    u32 v = r[rm];
    if (how & 1) {                      // by a register
        const u32 by = r[op >> 8 & 15] & 0xFF;
        if (rm == 15) v += 4;
        if (by == 0) return v;
        switch (how >> 1) {
            case 0:
                if (S) c->c = by < 32 ? v >> (32 - by) & 1 : by == 32 ? v & 1 : 0;
                return by < 32 ? v << by : 0;
            case 1:
                if (S) c->c = by < 32 ? v >> (by - 1) & 1 : by == 32 ? v >> 31 : 0;
                return by < 32 ? v >> by : 0;
            case 2:
                if (S) c->c = by < 32 ? v >> (by - 1) & 1 : v >> 31;
                return (u32)((s32)v >> (by < 32 ? by : 31));
            default:
                if (S) c->c = v >> ((by - 1) & 31) & 1;
                return Ror(v, by);
        }
    }
    const u32 by = op >> 7 & 31;
    switch (how >> 1) {
        case 0:
            if (by == 0) return v;
            if (S) c->c = v >> (32 - by) & 1;
            return v << by;
        case 1:
            if (by == 0) {
                if (S) c->c = v >> 31;
                return 0;
            }
            if (S) c->c = v >> (by - 1) & 1;
            return v >> by;
        case 2:
            if (by == 0) {
                if (S) c->c = v >> 31;
                return (u32)((s32)v >> 31);
            }
            if (S) c->c = v >> (by - 1) & 1;
            return (u32)((s32)v >> by);
        default:
            if (by == 0) {
                const u32 x = v >> 1 | c->c << 31;
                if (S) c->c = v & 1;
                return x;
            }
            if (S) c->c = v >> (by - 1) & 1;
            return Ror(v, by);
    }
}

INLINE_ void Nz(Run *c, u32 v) { c->n = c->z = v; }
INLINE_ u32 Add(Run *c, u32 a, u32 b, u32 carry) {
    u32 d = a + b, out = d < b;
    d += carry;
    out |= d < carry;
    c->c = out;
    c->v = ~(a ^ b) & (a ^ d);
    Nz(c, d);
    return d;
}
INLINE_ u32 Sub(Run *c, u32 a, u32 b, u32 carry) {
    const u32 d = a + ~b + carry;
    c->c = carry ? b <= a : b < a;
    c->v = (a ^ b) & (~b ^ d);
    Nz(c, d);
    return d;
}

// After SPSR or a register is made CPSR: an interrupt it lets in is taken now.
u32 LetIn(u32 *r, Run *c) {
    if (check_and_raise_interrupts()) {
        c->cycles -= (s32)take_irq_entry_cycles();
        c->thumb = 0;
        Leave(c, IRQ);
        return r[REG_PC];
    }
    return 1;
}
// The PC was the target of an instruction that returns from an exception.
__attribute__((noinline)) u32 Return(u32 *r, Run *c) {
    if (r[CPU_MODE] != MODE_USER && r[CPU_MODE] != MODE_SYSTEM) {
        Pack(r, c);
        r[REG_CPSR] = REG_SPSR(r[CPU_MODE]);
        Unpack(r, c);
        set_cpu_mode(cpu_modes[r[REG_CPSR] & 15]);
        const u32 pc = LetIn(r, c);
        if (c->leave != NO) return pc;
    }
    if (r[REG_CPSR] & 0x20) {
        c->thumb = 1;
        Leave(c, TURN);
    }
    return r[REG_PC];
}

enum { AND, EOR, SUB, RSB, ADD, ADC, SBC, RSC, TST, TEQ, CMP, CMN, ORR, MOV, BIC, MVN };

template <unsigned what, unsigned how, bool S> u32 Alu(u32 *r, Run *c, u32 op, u32 pc) {
    const bool logic = what <= EOR || (what >= TST && what <= TEQ) || what >= ORR, test = what >= TST && what <= CMN;
    const u32 carry = c->c;             // before the shifter's
    const u32 b = Operand<how, S && logic>(r, c, op), a = what == MOV || what == MVN ? 0 : r[op >> 16 & 15];
    u32 d;
    switch (what) {
        case AND: case TST: d = a & b; break;
        case EOR: case TEQ: d = a ^ b; break;
        case SUB: case CMP: d = S ? Sub(c, a, b, 1) : a - b; break;
        case RSB: d = S ? Sub(c, b, a, 1) : b - a; break;
        case ADD: case CMN: d = S ? Add(c, a, b, 0) : a + b; break;
        case ADC: d = S ? Add(c, a, b, carry) : a + b + carry; break;
        case SBC: d = S ? Sub(c, a, b, carry) : a - b + carry - 1; break;
        case RSC: d = S ? Sub(c, b, a, carry) : b - a + carry - 1; break;
        case ORR: d = a | b; break;
        case MOV: d = b; break;
        case BIC: d = a & ~b; break;
        default: d = ~b;
    }
    if (S && logic) Nz(c, d);
    if (test) return pc + 4;
    const u32 rd = op >> 12 & 15;
    r[rd] = d;
    if (UNLIKELY(rd == 15)) return S ? Return(r, c) : d;
    return pc + 4;
}

template <bool plus, bool S> u32 Mul(u32 *r, Run *c, u32 op, u32 pc) {
    r[REG_PC] = pc;
    u32 d = r[op & 15] * r[op >> 8 & 15];
    if (plus) d += r[op >> 12 & 15];
    if (S) Nz(c, d);
    r[op >> 16 & 15] = d;
    return r[REG_PC] + 4;
}

template <bool sign, bool plus, bool S> u32 MulLong(u32 *r, Run *c, u32 op, u32 pc) {
    r[REG_PC] = pc;
    const u32 hi = op >> 16 & 15, lo = op >> 12 & 15, a = r[op & 15], b = r[op >> 8 & 15];
    u64 d = sign ? (u64)((s64)(s32)a * (s32)b) : (u64)a * b;
    if (plus) d += (u64)r[hi] << 32 | r[lo];
    if (S) {
        c->z = (u32)d | (u32)(d >> 32);
        c->n = (u32)(d >> 32);
    }
    r[lo] = (u32)d;
    r[hi] = (u32)(d >> 32);
    return r[REG_PC] + 4;
}

template <Kind k> u32 Swap(u32 *r, Run *c, u32 op, u32 pc) {
    r[REG_PC] = pc;
    Load<k>(r, c, r[op >> 16 & 15], REG_SAVE);  // held in the JITs' own word till the store is made
    const u32 v = r[REG_SAVE];
    Store<k>(c, r[op >> 16 & 15], r[op & 15]);
    c->cycles--;
    r[op >> 12 & 15] = v;
    return r[REG_PC] + 4;
}

template <bool spsr_> u32 Mrs(u32 *r, Run *c, u32 op, u32 pc) {
    r[REG_PC] = pc + 4;
    Pack(r, c);
    r[op >> 12 & 15] = spsr_ ? REG_SPSR(r[CPU_MODE]) : r[REG_CPSR];
    return r[REG_PC];
}

template <bool spsr_, bool imm> u32 Msr(u32 *r, Run *c, u32 op, u32 pc) {
    const u32 field = (op >> 16 & 1) | (op >> 18 & 2);
    c->wrote = 1;
    r[REG_PC] = pc + 4;
    const u32 v = imm ? Ror(op & 0xFF, op >> 7 & 30) : r[op & 15];
    if (spsr_) {
        u32 &to = REG_SPSR(r[CPU_MODE]);
        to = (v & spsr_masks[field]) | (to & ~spsr_masks[field]);
        return pc + 4;
    }
    const u32 mask = cpsr_masks[field][PRIVMODE(r[CPU_MODE])];
    Pack(r, c);
    r[REG_CPSR] = (v & mask) | (r[REG_CPSR] & ~mask);
    Unpack(r, c);
    if (mask & 0xFF) {
        set_cpu_mode(cpu_modes[r[REG_CPSR] & 15]);
        const u32 at = LetIn(r, c);
        if (c->leave != NO) return at;
    }
    return pc + 4;
}

u32 Bx(u32 *r, Run *c, u32 op, u32) {
    const u32 to = r[op & 15];
    if (to & 1) {
        r[REG_CPSR] |= 0x20;
        c->thumb = 1;
        Leave(c, TURN);
        return to - 1;
    }
    c->cycles -= ws_cyc_nseq[to >> 24 & 15][1];
    return to;
}

template <bool link> u32 Branch(u32 *r, Run *c, u32 op, u32 pc) {
    if (link) r[REG_LR] = pc + 4;
    const u32 to = pc + (u32)((s32)(op << 8) >> 6) + 8;
    if (!link) Back(r, c, pc, to, 4);
    pc = to;
    c->cycles -= ws_cyc_nseq[pc >> 24 & 15][1];
    return pc;
}

u32 Swi(u32 *r, Run *c, u32, u32 pc) {
    c->wrote = 1;
    Pack(r, c);
    r[REG_BUS_VALUE] = 0xe3a02004;      // what a read of the BIOS finds after one
    REG_MODE(MODE_SUPERVISOR)[6] = pc + 4;
    REG_SPSR(MODE_SUPERVISOR) = r[REG_CPSR];
    r[REG_CPSR] = (r[REG_CPSR] & ~0x3Fu) | 0x13 | 0x80;
    set_cpu_mode(MODE_SUPERVISOR);
    return 8;
}

u32 Stay(u32 *, Run *, u32, u32 pc) { return pc; }      // cpu.cc has no such instruction, and does not pass it

// A single transfer. `how`: IMM, or the offset register's shift.
enum When { BEFORE, BEFORE_KEPT, AFTER };       // the offset's; KEPT is written back
template <bool load, Kind k, When when, bool up, unsigned how> u32 One(u32 *r, Run *c, u32 op, u32 pc) {
    const u32 rn = op >> 16 & 15, rd = op >> 12 & 15;
    const u32 by = how == IMM ? (k == U32 || k == U8 ? op & 0xFFF : 0) : Operand<how, false>(r, c, op);
    u32 a = r[rn];
    if (when != AFTER) a += up ? by : -by;
    const u32 v = load ? 0 : r[rd] + (rd == 15 ? 4 : 0);
    r[REG_PC] = pc + 4;
    if (when == BEFORE_KEPT) r[rn] = a;
    if (when == AFTER) r[rn] = a + (up ? by : -by);
    if (load) Load<k>(r, c, a, rd);
    else Store<k>(c, a, v);
    return r[REG_PC];
}
// The halfwords' and signed bytes': the offset a register or two nibbles.
template <bool load, Kind k, When when, bool up, bool imm> u32 Half(u32 *r, Run *c, u32 op, u32 pc) {
    const u32 rn = op >> 16 & 15, rd = op >> 12 & 15;
    const u32 rm = op & 15;
    u32 by = imm ? (op >> 4 & 0xF0) | rm : r[rm];
    u32 a = r[rn];
    if (when != AFTER) a += up ? by : -by;
    const u32 v = load ? 0 : r[rd] + (rd == 15 ? 4 : 0);
    r[REG_PC] = pc + 4;
    if (when == BEFORE_KEPT) r[rn] = a;
    if (when == AFTER) {
        if (!imm) by = r[rm];           // cpu.cc reads it after the PC is moved on
        r[rn] = a + (up ? by : -by);
    }
    if (load) Load<k>(r, c, a, rd);
    else Store<k>(c, a, v);
    return r[REG_PC];
}

// Another mode's register, for the ^ forms.
INLINE_ u32 &Banked(u32 *r, u32 i, bool user) {
    if (user && ((i >= 8 && i <= 12 && r[CPU_MODE] == MODE_FIQ) ||
                 (i >= REG_SP && i <= REG_LR && r[CPU_MODE] != MODE_USER && r[CPU_MODE] != MODE_SYSTEM)))
        return REG_MODE(MODE_USER)[i - 8];
    return r[i];
}

template <bool load, bool kept, bool hat, bool before, bool up> u32 Block(u32 *r, Run *c, u32 op, u32 pc) {
    const u32 rn = op >> 16 & 15, list = op & 0xFFFF, n = (u32)__builtin_popcount(list);
    r[REG_PC] = pc;
    const u32 base = r[rn], end = up ? base + 4 * n : base - 4 * n;
    u32 a = (up ? (before ? base + 4 : base) : (before ? end : end + 4)) & ~3u;
    const bool user = hat && (!load || !(list & 1u << REG_PC));
    // a base stored first in its own list is stored as it was
    const bool first = load || !((list >> rn & 1) && !(list & ((1u << rn) - 1)));
    if (kept && first) r[rn] = end;
    r[REG_PC] += 4;
    u8 *at = hat ? NULL : Whole(c, a, n, !load);
    if (at != NULL) {
        const u32 stored = r[REG_PC] + 8;
        u32 left = list;
        for (u32 *to = r; left; to++, left >>= 1) {
            if (!(left & 1)) continue;
            if (load) *to = *(const u32 *)at;
            else *(u32 *)at = to == r + REG_PC ? stored : *to;
            at += 4;
        }
    } else {
        for (u32 i = 0; i < 16; i++) {
            if (!(list >> i & 1)) continue;
            if (load) Banked(r, i, user) = BlockLoad(r, c, a);
            else BlockStore(c, a, i == REG_PC ? r[REG_PC] + 8 : Banked(r, i, user));
            a += 4;
        }
    }
    if (kept && !first) r[rn] = end;
    if (load && hat && (list & 1u << REG_PC)) return Return(r, c);
    return r[REG_PC];
}

// The forms by the bits 27-20 and 7-4 of an instruction.
Form *arm[4096];

template <unsigned what> void AluForms() {
    const u32 at = what << 5;
#define SHIFTS(S, how) \
    arm[(at | (u32)(S) << 4) | how] = Alu<what, how, S>; \
    if (!(how & 1)) arm[(at | (u32)(S) << 4) | how | 8] = Alu<what, how, S>;
#define FORMS(S) SHIFTS(S, 0) SHIFTS(S, 1) SHIFTS(S, 2) SHIFTS(S, 3) SHIFTS(S, 4) SHIFTS(S, 5) SHIFTS(S, 6) SHIFTS(S, 7) \
    for (u32 low = 0; low < 16; low++) arm[0x200 | at | (u32)(S) << 4 | low] = Alu<what, IMM, S>;
    FORMS(true)
    if (what >= TST && what <= CMN) return;
    FORMS(false)
#undef FORMS
#undef SHIFTS
}

template <bool load, Kind k, When when, bool up> void OneForms(u32 at) {
    for (u32 low = 0; low < 16; low++) {
        static Form *const BY[4] = {One<load, k, when, up, 0>, One<load, k, when, up, 2>, One<load, k, when, up, 4>,
                                    One<load, k, when, up, 6>};
        arm[at | low] = One<load, k, when, up, IMM>;
        arm[at | 0x200 | low] = BY[low >> 1 & 3];
    }
}
template <When when, bool up> void OneOf(u32 at) {
    const u32 kept = when == BEFORE ? 0 : 0x20;
    OneForms<false, U32, when, up>(at | kept);
    OneForms<true, U32, when, up>(at | kept | 0x10);
    OneForms<false, U8, when, up>(at | kept | 0x40);
    OneForms<true, U8, when, up>(at | kept | 0x50);
    if (when == AFTER) {                // the W bit asks for user mode's access, which here is the same
        OneForms<false, U32, when, up>(at);
        OneForms<true, U32, when, up>(at | 0x10);
        OneForms<false, U8, when, up>(at | 0x40);
        OneForms<true, U8, when, up>(at | 0x50);
    }
}
template <When when, bool up, bool imm> void HalfOf(u32 at) {
    for (u32 w = when == BEFORE ? 0 : 0x20;; w = 0) {
        for (u32 low = 9; low < 16; low += 2)
            if ((low & 2) || when == BEFORE_KEPT || (when == BEFORE && (up || imm))
                || (when == AFTER && imm && !up)) arm[at | w | low] = Half<false, U16, when, up, imm>;
        arm[at | w | 0x1B] = Half<true, U16, when, up, imm>;
        arm[at | w | 0x1D] = Half<true, S8, when, up, imm>;
        arm[at | w | 0x1F] = Half<true, S16, when, up, imm>;
        if (when != AFTER || w == 0) break;
    }
}
template <bool load, bool kept, bool hat> void BlockOf() {
    const u32 at = 0x800 | (u32)hat << 6 | (u32)kept << 5 | (u32)load << 4;
    for (u32 low = 0; low < 16; low++) {
        arm[at | low] = Block<load, kept, hat, false, false>;
        arm[at | 0x080 | low] = Block<load, kept, hat, false, true>;
        arm[at | 0x100 | low] = Block<load, kept, hat, true, false>;
        arm[at | 0x180 | low] = Block<load, kept, hat, true, true>;
    }
}

template <bool sign, bool plus> void LongOf(u32 at) {
    arm[at | 0x09] = arm[at | 0x0D] = MulLong<sign, plus, false>;
    arm[at | 0x19] = MulLong<sign, plus, true>;
}

void ArmForms() {
    for (u32 i = 0; i < 4096; i++) arm[i] = Stay;
    AluForms<0>(), AluForms<1>(), AluForms<2>(), AluForms<3>(), AluForms<4>(), AluForms<5>();
    AluForms<6>(), AluForms<7>(), AluForms<8>(), AluForms<9>(), AluForms<10>(), AluForms<11>();
    AluForms<12>(), AluForms<13>(), AluForms<14>(), AluForms<15>();
    // what cpu.cc takes a test without its S bit for: the test, with an
    // immediate, or one of the PSRs' moves
    for (u32 low = 0; low < 16; low++) {
        arm[0x300 | low] = Alu<TST, IMM, true>;
        arm[0x340 | low] = Alu<CMP, IMM, true>;
        arm[0x320 | low] = Msr<false, true>;
        arm[0x360 | low] = Msr<true, true>;
        if ((low & 9) == 9) continue;
        arm[0x100 | low] = Mrs<false>;
        arm[0x140 | low] = Mrs<true>;
        arm[0x120 | low] = low & 1 ? Bx : Msr<false, false>;
        arm[0x160 | low] = Msr<true, false>;
    }
    for (u32 low = 9; low < 16; low += 2)       // no form of the ALU's
        for (u32 at = 0; at < 0x200; at += 0x10) arm[at | low] = Stay;
    HalfOf<AFTER, false, false>(0x000), HalfOf<AFTER, false, true>(0x040);
    HalfOf<AFTER, true, false>(0x080), HalfOf<AFTER, true, true>(0x0C0);
    HalfOf<BEFORE, false, false>(0x100), HalfOf<BEFORE, false, true>(0x140);
    HalfOf<BEFORE, true, false>(0x180), HalfOf<BEFORE, true, true>(0x1C0);
    HalfOf<BEFORE_KEPT, false, false>(0x100), HalfOf<BEFORE_KEPT, false, true>(0x140);
    HalfOf<BEFORE_KEPT, true, false>(0x180), HalfOf<BEFORE_KEPT, true, true>(0x1C0);
    arm[0x009] = arm[0x00D] = Mul<false, false>, arm[0x019] = Mul<false, true>;
    arm[0x029] = arm[0x02D] = Mul<true, false>, arm[0x039] = Mul<true, true>;
    LongOf<false, false>(0x080), LongOf<false, true>(0x0A0), LongOf<true, false>(0x0C0), LongOf<true, true>(0x0E0);
    arm[0x109] = arm[0x10D] = Swap<U32>, arm[0x149] = arm[0x14D] = Swap<U8>;
    OneOf<AFTER, false>(0x400), OneOf<AFTER, true>(0x480), OneOf<BEFORE, false>(0x500), OneOf<BEFORE, true>(0x580);
    OneOf<BEFORE_KEPT, false>(0x500), OneOf<BEFORE_KEPT, true>(0x580);
    BlockOf<false, false, false>(), BlockOf<false, false, true>(), BlockOf<false, true, false>(), BlockOf<false, true, true>();
    BlockOf<true, false, false>(), BlockOf<true, false, true>(), BlockOf<true, true, false>(), BlockOf<true, true, true>();
    for (u32 i = 0; i < 256; i++) arm[0xA00 | i] = Branch<false>, arm[0xB00 | i] = Branch<true>, arm[0xF00 | i] = Swi;
}

// -- Thumb -------------------------------------------------------------------------

template <unsigned how> u32 TShift(u32 *r, Run *c, u32 op, u32 pc) {    // by an immediate
    const u32 by = op >> 6 & 31;
    u32 v = r[op >> 3 & 7];
    if (how == 0) {
        if (by) {
            c->c = v >> (32 - by) & 1;
            v <<= by;
        }
    } else {
        c->c = v >> ((by - 1) & 31) & 1;        // by 0 is by 32
        v = how == 1 ? (by ? v >> by : 0) : (u32)((s32)v >> (by ? by : 31));
    }
    Nz(c, v);
    r[op & 7] = v;
    return pc + 2;
}
template <bool minus, bool imm> u32 TAdd3(u32 *r, Run *c, u32 op, u32 pc) {
    const u32 a = r[op >> 3 & 7], b = imm ? op >> 6 & 7 : r[op >> 6 & 7];
    r[op & 7] = minus ? Sub(c, a, b, 1) : Add(c, a, b, 0);
    return pc + 2;
}
template <unsigned what> u32 TImm(u32 *r, Run *c, u32 op, u32 pc) {     // MOV CMP ADD SUB
    u32 *const d = &r[op >> 8 & 7];
    const u32 b = op & 0xFF;
    if (what == 0) {
        Nz(c, b);
        *d = b;
    } else if (what == 1) Sub(c, *d, b, 1);
    else *d = what == 2 ? Add(c, *d, b, 0) : Sub(c, *d, b, 1);
    return pc + 2;
}
template <unsigned what> u32 TAlu(u32 *r, Run *c, u32 op, u32 pc) {
    u32 *const to = &r[op & 7];
    const u32 a = *to, b = r[op >> 3 & 7];
    u32 d;
    switch (what) {
        case 0: d = a & b; break;
        case 1: d = a ^ b; break;
        case 2: case 3: case 4: case 7: {
            const u32 by = b & 0xFF;
            d = a;
            if (by == 0) break;
            if (what == 2) c->c = by < 32 ? a >> (32 - by) & 1 : by == 32 ? a & 1 : 0, d = by < 32 ? a << by : 0;
            else if (what == 3) c->c = by < 32 ? a >> (by - 1) & 1 : by == 32 ? a >> 31 : 0, d = by < 32 ? a >> by : 0;
            else if (what == 4) c->c = by < 32 ? a >> (by - 1) & 1 : a >> 31, d = (u32)((s32)a >> (by < 32 ? by : 31));
            else c->c = a >> ((by - 1) & 31) & 1, d = Ror(a, by);
            break;
        }
        case 5: *to = Add(c, a, b, c->c); return pc + 2;
        case 6: *to = Sub(c, a, b, c->c); return pc + 2;
        case 8: Nz(c, a & b); return pc + 2;
        case 9: *to = Sub(c, 0, b, 1); return pc + 2;
        case 10: Sub(c, a, b, 1); return pc + 2;
        case 11: Add(c, a, b, 0); return pc + 2;
        case 12: d = a | b; break;
        case 13: d = a * b; break;
        case 14: d = a & ~b; break;
        default: d = ~b;
    }
    Nz(c, d);
    *to = d;
    return pc + 2;
}
template <unsigned what> u32 THigh(u32 *r, Run *c, u32 op, u32 pc) {    // ADD CMP MOV BX over all sixteen
    const u32 rd = (op >> 4 & 8) | (op & 7);
    r[REG_PC] = pc + 4;
    const u32 b = r[op >> 3 & 15];
    if (what == 3) {
        if (b & 1) return b - 1;
        r[REG_CPSR] &= ~0x20u;
        c->thumb = 0;
        Leave(c, TURN);
        return b;
    }
    if (what == 1) {
        Sub(c, r[rd], b, 1);
        return pc + 2;
    }
    const u32 d = what == 0 ? r[rd] + b : b;
    if (UNLIKELY(rd == 15)) return d & ~1u;
    r[rd] = d;
    return pc + 2;
}
// The transfers. `at`: the PC, a register's, an immediate's scale, the SP.
template <bool load, Kind k> INLINE_ u32 TMove(u32 *r, Run *c, u32 a, u32 rd, u32 pc) {
    r[REG_PC] = pc + 2;
    if (load) Load<k>(r, c, a, rd);
    else Store<k>(c, a, r[rd]);
    return pc + 2;
}
u32 TLoadPc(u32 *r, Run *c, u32 op, u32 pc) {
    return TMove<true, U32>(r, c, (pc & ~2u) + 4 + (op & 0xFF) * 4, op >> 8 & 7, pc);
}
template <bool load, Kind k> u32 TReg(u32 *r, Run *c, u32 op, u32 pc) {
    return TMove<load, k>(r, c, r[op >> 3 & 7] + r[op >> 6 & 7], op & 7, pc);
}
template <bool load, Kind k> u32 TOff(u32 *r, Run *c, u32 op, u32 pc) {
    return TMove<load, k>(r, c, r[op >> 3 & 7] + (op >> 6 & 31) * Bytes(k), op & 7, pc);
}
template <bool load> u32 TSp(u32 *r, Run *c, u32 op, u32 pc) {
    return TMove<load, U32>(r, c, r[REG_SP] + (op & 0xFF) * 4, op >> 8 & 7, pc);
}
template <bool sp> u32 TAddress(u32 *r, Run *, u32 op, u32 pc) {
    r[op >> 8 & 7] = (sp ? r[REG_SP] : (pc & ~2u) + 4) + (op & 0xFF) * 4;
    return pc + 2;
}
u32 TAddSp(u32 *r, Run *, u32 op, u32 pc) {
    const u32 by = (op & 0x7F) * 4;
    r[REG_SP] += op & 0x80 ? -by : by;
    return pc + 2;
}
// PUSH, POP and the two over a low register; `more` is LR's or the PC's place.
template <bool load, bool stack, bool more> u32 TBlock(u32 *r, Run *c, u32 op, u32 pc) {
    const u32 rn = stack ? REG_SP : op >> 8 & 7, list = op & 0xFF, n = (u32)__builtin_popcount(list) + more;
    const bool down = stack && !load;
    const u32 base = r[rn], end = down ? base - 4 * n : base + 4 * n;
    u32 a = (down ? end : base) & ~3u;
    const bool first = load || stack || !((list >> rn & 1) && !(list & ((1u << rn) - 1)));
    if (first) r[rn] = end;
    r[REG_PC] = pc + 2;
    u8 *at = Whole(c, a, n, !load);
    u32 left = list;
    if (at != NULL) {
        for (u32 *to = r; left; to++, left >>= 1) {
            if (!(left & 1)) continue;
            if (load) *to = *(const u32 *)at;
            else *(u32 *)at = *to;
            at += 4;
        }
        if (more && load) r[REG_PC] = *(const u32 *)at & ~1u;
        else if (more) *(u32 *)at = r[REG_LR];
    } else {
        for (u32 *to = r; left; to++, left >>= 1) {
            if (!(left & 1)) continue;
            if (load) *to = BlockLoad(r, c, a);
            else BlockStore(c, a, *to);
            a += 4;
        }
        if (more && load) {
            const u32 to = BlockLoad(r, c, a);
            if ((a >> 24) != 4 || !io_read_requires_handler(a)) r[REG_PC] = to & ~1u;   // else lost, as Load's
        } else if (more) BlockStore(c, a, r[REG_LR]);
    }
    if (!first) r[rn] = end;
    return r[REG_PC];
}

INLINE_ bool Holds(const Run *c, u32 cond) {
    switch (cond) {
        case 0: return c->z == 0;
        case 1: return c->z != 0;
        case 2: return c->c;
        case 3: return !c->c;
        case 4: return c->n >> 31;
        case 5: return !(c->n >> 31);
        case 6: return c->v >> 31;
        case 7: return !(c->v >> 31);
        case 8: return c->c && c->z != 0;
        case 9: return !c->c || c->z == 0;
        case 10: return (s32)(c->n ^ c->v) >= 0;
        case 11: return (s32)(c->n ^ c->v) < 0;
        case 12: return c->z != 0 && (s32)(c->n ^ c->v) >= 0;
        case 13: return c->z == 0 || (s32)(c->n ^ c->v) < 0;
        case 14: return true;
        default: return false;
    }
}
template <unsigned cond> u32 TIf(u32 *r, Run *c, u32 op, u32 pc) {
    if (Holds(c, cond)) {
        const u32 to = pc + (u32)((s32)(s8)op * 2) + 4;
        Back(r, c, pc, to, 2);
        pc = to;
    } else {
        pc += 2;
    }
    c->cycles -= ws_cyc_nseq[pc >> 24 & 15][0];
    return pc;
}
u32 TBranch(u32 *r, Run *c, u32 op, u32 pc) {
    const u32 to = pc + (u32)((s32)(op << 21) >> 20) + 4;
    Back(r, c, pc, to, 2);
    pc = to;
    c->cycles -= ws_cyc_nseq[pc >> 24 & 15][0];
    return pc;
}
u32 TLinkHigh(u32 *r, Run *, u32 op, u32 pc) {
    r[REG_LR] = pc + 4 + (u32)((s32)(op << 21) >> 9);
    return pc + 2;
}
u32 TLinkLow(u32 *r, Run *c, u32 op, u32 pc) {
    const u32 to = r[REG_LR] + (op & 0x7FF) * 2;
    r[REG_LR] = (pc + 2) | 1;
    c->cycles -= ws_cyc_nseq[to >> 24 & 15][0];
    return to;
}
u32 TSwi(u32 *r, Run *c, u32, u32 pc) {
    Swi(r, c, 0, pc - 2);
    c->thumb = 0;
    Leave(c, TURN);
    return 8;
}

Form *thumb[1024];                      // by the bits 15-6

void ThumbFill(u32 from, u32 to, Form *f) {     // of the bits 15-8, `to` with it
    for (u32 i = from << 2; i <= (to << 2 | 3); i++) thumb[i] = f;
}
void ThumbForms() {
    static Form *const ALU[16] = {TAlu<0>, TAlu<1>, TAlu<2>, TAlu<3>, TAlu<4>, TAlu<5>, TAlu<6>, TAlu<7>,
                                  TAlu<8>, TAlu<9>, TAlu<10>, TAlu<11>, TAlu<12>, TAlu<13>, TAlu<14>, TAlu<15>};
    static Form *const IF[14] = {TIf<0>, TIf<1>, TIf<2>, TIf<3>, TIf<4>, TIf<5>, TIf<6>, TIf<7>, TIf<8>, TIf<9>,
                                 TIf<10>, TIf<11>, TIf<12>, TIf<13>};
    ThumbFill(0x00, 0xFF, Stay);
    ThumbFill(0x00, 0x07, TShift<0>), ThumbFill(0x08, 0x0F, TShift<1>), ThumbFill(0x10, 0x17, TShift<2>);
    ThumbFill(0x18, 0x19, TAdd3<false, false>), ThumbFill(0x1A, 0x1B, TAdd3<true, false>);
    ThumbFill(0x1C, 0x1D, TAdd3<false, true>), ThumbFill(0x1E, 0x1F, TAdd3<true, true>);
    ThumbFill(0x20, 0x27, TImm<0>), ThumbFill(0x28, 0x2F, TImm<1>), ThumbFill(0x30, 0x37, TImm<2>), ThumbFill(0x38, 0x3F, TImm<3>);
    for (u32 i = 0; i < 16; i++) thumb[0x40 << 2 | i] = ALU[i];
    ThumbFill(0x44, 0x44, THigh<0>), ThumbFill(0x45, 0x45, THigh<1>), ThumbFill(0x46, 0x46, THigh<2>), ThumbFill(0x47, 0x47, THigh<3>);
    ThumbFill(0x48, 0x4F, TLoadPc);
    ThumbFill(0x50, 0x51, TReg<false, U32>), ThumbFill(0x52, 0x53, TReg<false, U16>), ThumbFill(0x54, 0x55, TReg<false, U8>);
    ThumbFill(0x56, 0x57, TReg<true, S8>), ThumbFill(0x58, 0x59, TReg<true, U32>), ThumbFill(0x5A, 0x5B, TReg<true, U16>);
    ThumbFill(0x5C, 0x5D, TReg<true, U8>), ThumbFill(0x5E, 0x5F, TReg<true, S16>);
    ThumbFill(0x60, 0x67, TOff<false, U32>), ThumbFill(0x68, 0x6F, TOff<true, U32>), ThumbFill(0x70, 0x77, TOff<false, U8>);
    ThumbFill(0x78, 0x7F, TOff<true, U8>), ThumbFill(0x80, 0x87, TOff<false, U16>), ThumbFill(0x88, 0x8F, TOff<true, U16>);
    ThumbFill(0x90, 0x97, TSp<false>), ThumbFill(0x98, 0x9F, TSp<true>);
    ThumbFill(0xA0, 0xA7, TAddress<false>), ThumbFill(0xA8, 0xAF, TAddress<true>), ThumbFill(0xB0, 0xB3, TAddSp);
    ThumbFill(0xB4, 0xB4, TBlock<false, true, false>), ThumbFill(0xB5, 0xB5, TBlock<false, true, true>);
    ThumbFill(0xBC, 0xBC, TBlock<true, true, false>), ThumbFill(0xBD, 0xBD, TBlock<true, true, true>);
    ThumbFill(0xC0, 0xC7, TBlock<false, false, false>), ThumbFill(0xC8, 0xCF, TBlock<true, false, false>);
    for (u32 i = 0; i < 14; i++) ThumbFill(0xD0 + i, 0xD0 + i, IF[i]);
    ThumbFill(0xDF, 0xDF, TSwi), ThumbFill(0xE0, 0xE7, TBranch);
    ThumbFill(0xF0, 0xF7, TLinkHigh), ThumbFill(0xF8, 0xFF, TLinkLow);
}

// -- the loops -----------------------------------------------------------------------

// One of the two instruction sets, until the cycles end. `idle`: this game
// has a loop that waits, whose address ends the cycles at once.
template <bool T, bool idle> u32 Loop(u32 *r, Run *c, u32 pc) {
    const u32 waits = idle_loop_target_pc;
    Point(c, pc);
    for (;;) {
        if (T) {
            pc &= ~1u;
            const u32 op = *(const u16 *)(c->code + pc);
            pc = thumb[op >> 6](r, c, op, pc);
        } else {
            pc &= ~3u;
            const u32 op = *(const u32 *)(c->code + pc), cond = op >> 28;
            r[REG_PC] = pc + 8;
            if (UNLIKELY(cond != 14) && !Holds(c, cond)) pc += 4;
            else pc = arm[(op >> 16 & 0xFF0) | (op >> 4 & 15)](r, c, op, pc);
        }
        if (UNLIKELY(pc >> GAMEPAK_PAGE_SHIFT != c->page)) Point(c, pc);
        s32 left = c->cycles - c->cost;
        if (idle && pc == waits && left > 0) left = 0;
        c->cycles = left;
        if (left <= 0) return pc;
    }
}

}  // namespace

#ifndef GBA_CPU_EVENT                   // check_gba_cpu.py's one instruction ends in place of it
#define GBA_CPU_EVENT update_gba
#endif

extern "C" void gba_cpu_run(u32 cycles) {
    u32 *const r = reg;
    Run *const c = &run;
    if (arm[0] == NULL) {
        ArmForms();
        ThumbForms();
    }
    c->cycles = (s32)cycles;
    for (;;) {
        while (r[CPU_HALT_STATE] != CPU_ACTIVE || c->cycles <= 0) {
            const u32 next = GBA_CPU_EVENT(c->cycles);
            if (completed_frame(next)) return;
            c->cycles = (s32)cycles_to_run(next);
        }
        c->leave = NO;
        c->at = 0;                      // an event came between, which may have written
        Unpack(r, c);
        c->thumb = r[REG_CPSR] & 0x20;
        const bool idle = idle_loop_target_pc != 0xFFFFFFFF;
        for (;;) {
            const u32 pc = c->thumb ? (idle ? Loop<true, true> : Loop<true, false>)(r, c, r[REG_PC])
                                    : (idle ? Loop<false, true> : Loop<false, false>)(r, c, r[REG_PC]);
            const u32 why = c->leave;
            r[REG_PC] = pc;
            c->leave = NO;
            if (why == NO) {
                Pack(r, c);
                const u32 next = GBA_CPU_EVENT(c->cycles);
                if (completed_frame(next)) return;
                c->cycles = (s32)cycles_to_run(next);
                break;
            }
            c->cycles += OWED;
            if (why == ALERT) {
                if (pc == idle_loop_target_pc && c->cycles > 0) c->cycles = 0;
                Pack(r, c);
                break;
            }
            // A turn to the other set, or an interrupt let in, is no
            // instruction's end: its fetch is not counted.
            c->cycles += c->cost;
#ifdef GBA_CPU_ONE
            if (why == TURN) {
                Pack(r, c);
                return;
            }
#endif
            if (why == IRQ && c->cycles <= 0) {
                Pack(r, c);
                break;
            }
        }
    }
}
