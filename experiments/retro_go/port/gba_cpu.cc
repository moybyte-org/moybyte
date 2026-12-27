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

INLINE_ bool Same(const u32 *a, const u32 *b, u32 n) {
    for (; n >= 4; a += 4, b += 4, n -= 4)
        if ((a[0] ^ b[0]) | (a[1] ^ b[1]) | (a[2] ^ b[2]) | (a[3] ^ b[3])) return false;
    for (; n != 0; a++, b++, n--)
        if (*a != *b) return false;
    return true;
}

// The last branch back again, and nothing written since: the turns that
// cannot differ, once two have been the same.
__attribute__((noinline)) void Wait(const u32 *r, Run *c) {
    u32 sum = c->n ^ c->z;
#pragma GCC unroll 15
    for (u32 i = 0; i < 15; i++) sum = sum * 2 + r[i];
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
    } else if (turn > 0 && Same(c->was, r, 15) && Same(c->was + 15, flags, 4)) {
        c->cycles -= (c->cycles - 1) / turn * turn;
        c->then = c->cycles;
    } else {
        c->same = 0;
    }
}
// DIVISION. The BIOS divides a bit a turn (port/gba_bios's divide.s), in two
// loops that take a third of a game that divides much: one shifts the divisor
// (r1) and its bit (r3) up while it is no more than the number (r0), one
// subtracts it and shifts it down again. The turns that go round again and
// that the cycles have room for are run here, the flags as the last of them
// leaves them, and the loop's end is the interpreter's.
const u32 DIVIDE = 0x194, UP_ENDS = DIVIDE + 12, DOWN_ENDS = DIVIDE + 36;
const u32 DIVIDE_IS[] = {
    0xe1510000, 0x91a01081, 0x91a03083, 0x9afffffb,     // cmp r1, r0; movls r1, r1, lsl #1; movls r3, r3, lsl #1; bls
    // cmp r0, r1; subcs r0, r0, r1; orrcs r2, r2, r3; movs r3, r3, lsr #1; movcc r1, r1, lsr #1; bcc
    0xe1500001, 0x20400001, 0x21822003, 0xe1b030a3, 0x31a010a1, 0x3afffff9,
};
u32 divides;                            // 1 where the BIOS is the one that has them, 2 where it is not

INLINE_ u32 Sub(Run *c, u32 a, u32 b, u32 carry);
INLINE_ u32 Add(Run *c, u32 a, u32 b, u32 carry);
__attribute__((noinline)) void Divide(u32 *r, Run *c, u32 at) {
    if (divides == 0) divides = memcmp(bios_rom + DIVIDE, DIVIDE_IS, sizeof DIVIDE_IS) ? 2 : 1;
    if (divides != 1) return;
    const s32 turn = (at == UP_ENDS ? 4 : 6) * c->cost + ws_cyc_nseq[0][1];
    s32 cycles = c->cycles;
    if (at == UP_ENDS) {
        for (; cycles > turn && r[1] <= r[0]; cycles -= turn) {
            Sub(c, r[1], r[0], 1);
            r[1] <<= 1, r[3] <<= 1;
        }
    } else {
        for (; cycles > turn && !(r[3] & 1); cycles -= turn) {
            Sub(c, r[0], r[1], 1);
            if (r[0] >= r[1]) r[0] -= r[1], r[2] |= r[3];
            r[3] >>= 1, r[1] >>= 1;
            c->n = c->z = r[3], c->c = 0;
        }
    }
    c->cycles = cycles;
}

// THE BIOS'S COPY AND FILL OF 32 BYTES A ROUND (CpuFastSet), the same way: a
// turn is a word, and a round's last has the round's own instructions behind
// it. A word that is not plain memory, or an end of a page inside a round, is
// the interpreter's.
const u32 COPY = 0x2A8, COPY_ENDS = 0x2C8, FILL = 0x308, FILL_ENDS = 0x314;
const u32 COPY_IS[] = {
    0xe24c3020, 0xe353040f, 0x21a0000e, 0x35930000, // sub r3, ip, #32; cmp r3, #0xF000000; movcs r0, lr; ldrcc r0, [r3]
    0xe0831002, 0xe2833004, 0xe153000c, 0xe5810020, // add r1, r3, r2; add r3, r3, #4; cmp r3, ip; str r0, [r1, #32]
    0x1afffff7, 0xe28cc020, 0xe15c0004, 0x1afffff3, // bne; add ip, ip, #32; cmp ip, r4; bne
};
const u32 FILL_IS[] = {
    0xe2423020, 0xe4831004, 0xe1530002, 0x1afffffc, // sub r3, r2, #32; str r1, [r3], #4; cmp r3, r2; bne
    0xe2822020, 0xe1520000, 0x1afffff8,             // add r2, r2, #32; cmp r2, r0; bne
};
u32 copies;                             // as `divides`

INLINE_ u8 *At(u32 a);
__attribute__((noinline)) void Copy(u32 *r, Run *c, u32 at) {
    if (copies == 0) {
        copies = memcmp(bios_rom + COPY, COPY_IS, sizeof COPY_IS) || memcmp(bios_rom + FILL, FILL_IS, sizeof FILL_IS) ? 2 : 1;
    }
    if (copies != 1) return;
    const bool copy = at == COPY_ENDS;
    u32 &end = r[copy ? 12 : 2], last = r[copy ? 4 : 0], from = r[3], a = 0, b = 0;
    const s32 cost = c->cost, back = ws_cyc_nseq[0][1];
    s32 cycles = c->cycles - cost - back;       // once the branch here is made
    while (cycles > 0) {
        const u32 left = (end - from) >> 2, to = copy ? from + r[2] + 32 : from, region = to >> 24;
        if (left - 1 >= 8 || ((from | end | to) & 3) || region < 2 || region == 4 || region > 7) break;
        if ((to & 0x7FFF) + left * 4 > 0x8000) break;
        const u32 *src = &r[1];
        s32 turn = (copy ? 8 : 3) * cost + back + ws_cyc_nseq[region][1];
        if (copy) {
            if (from >= 0x0E000000 || !(from >> 24 & 0xB) || (from & (GAMEPAK_PAGE_SIZE - 1)) + left * 4 > GAMEPAK_PAGE_SIZE) break;
            src = (const u32 *)At(from);
            if (src == NULL) break;
            turn += ws_cyc_nseq[from >> 24][1];
        }
        const s32 round = (s32)left * turn + 4 * cost;  // its last branch back is the round's, not the word's
        const bool whole = end + 32 != last && cycles > round;
        const u32 fits = (u32)(cycles - 1) / (u32)turn, n = whole ? left : fits < left - 1 ? fits : left - 1;
        if (n == 0) break;
        c->wrote = 1;
        if (region <= 3) {
            u32 *const dst = (u32 *)(memory_map_read[to >> 15] + (to & 0x7FFF));
            for (u32 i = 0; i < n; i++) dst[i] = src[copy ? i : 0];
            if (copy) r[0] = src[n - 1];
        } else {
            for (u32 i = 0; i < n; i++) {
                const u32 v = src[copy ? i : 0];
                write_memory32(to + 4 * i, v);
                if (copy) r[0] = v;
            }
        }
        from += 4 * n;
        if (copy) r[1] = from - 4 + r[2];
        if (whole) end += 32;
        cycles -= whole ? round : (s32)n * turn;
        a = whole ? end : from, b = whole ? last : end;
        if (!whole) break;
    }
    if (from == r[3]) return;
    r[3] = from;
    Sub(c, a, b, 1);
    c->cycles = cycles + cost + back;
}

// THE MIXER. Most cartridges carry the same sound library, whose mixer is the
// first or the second instruction set's hottest loop of nearly all of them, up
// to three quarters of what a game runs: a voice's samples, stretched to its
// note between two neighbours, scaled and added to four samples a word, in a
// buffer or in one for each side. The loop is known by a sum of its words, and
// the turns the cycles have room for are run here, but for the one that ends
// the voice or its sample. On the way in: r3 the sample, r0 there and r1 the
// step to the next, r14 how far between them in 23 bits, r4 the note's step,
// r2 the samples left, r10 and r11 the volumes, r5 the buffer with the turns
// of its word in the top bits, r6 and r7 the words, r8 the samples to make.
const u32 MIX_IS = 0xe009019e;          // its first: mul r9, r14, r1
enum { MIX_SIDE = 0x630, MIX_MOST = 27 };
struct Mixer {
    u32 before, words, ends, sum;       // the words before the first and in all, the branch back's place
};
const Mixer MIXERS[] = {{1, 22, 17, 0x0111bd1a}, {2, 27, 20, 0x2e21d401}};
u32 mix_is[MIX_MOST], mix_words;        // the last one seen

INLINE_ const Mixer *MixerAt(const Run *c, u32 pc, u32 to) {
    for (const Mixer &m : MIXERS) {
        if (pc - to != m.ends * 4) continue;
        const u32 from = to - m.before * 4;
        if ((from >> 24 & ~1u) != 2 || (from & 0x7FFF) + m.words * 4 > 0x8000) return NULL;
        const u32 *const is = (const u32 *)(c->code + from);
        if (mix_words == m.words && Same(is, mix_is, m.words)) return &m;
        u32 sum = 2166136261u;
        for (u32 i = 0; i < m.words; i++) sum = (sum ^ is[i]) * 16777619u;
        if (sum != m.sum) return NULL;
        memcpy(mix_is, is, m.words * 4);
        mix_words = m.words;
        return &m;
    }
    return NULL;
}

template <bool sides> INLINE_ void MixTurns(u32 *r, Run *c, const u8 *code, u32 words) {
    const s32 cost = c->cost, back = ws_cyc_nseq[r[REG_PC] >> 24 & 15][1];
    const s32 STAYS = (sides ? 13 : 10) * cost + 2 * back, MOVES = (sides ? 21 : 18) * cost + back;
    s32 cycles = c->cycles - cost - back;       // once the branch here is made
    u32 r0 = r[0], r1 = r[1], r2 = r[2], r3 = r[3], r5 = r[5], r6 = r[6], r7 = r[7], r8 = r[8], r9 = r[9], r12 = r[12];
    u32 r14 = r[14], page = ~0u;
    const u32 r4 = r[4], r10 = r[10], r11 = r[11];
    const s8 *samples = NULL;
    s32 load = 0;
    bool ran = false;
    for (;;) {
        const u32 next = r14 + r4, by = next >> 23;
        s32 turn = STAYS;
        const s8 *s = NULL;
        if (by != 0) {
            if ((s32)r2 <= (s32)by) break;
            // from the neighbour it has to the one `by` further on, and the one after
            const u32 at = r3 + by - 1;
            if (UNLIKELY(at >> 12 != page || (at & 0xFFF) == 0xFFF)) {
                if ((at & 0xFFF) == 0xFFF || at >= 0x0E000000 || !(at >> 24 & 0xB)) break;
                const u8 *const held = At(at & ~0xFFFu);
                if (held == NULL) break;
                page = at >> 12;
                samples = (const s8 *)held;
                load = ws_cyc_nseq[at >> 24][0];
            }
            s = samples + (at & 0xFFF);
            turn = MOVES + (by == 1 ? load : 2 * load);
        }
        u32 *put = NULL, *put7 = NULL;
        const bool full = r5 >> 30 == 3;    // the turn is its word's fourth
        if (full) {
            const u32 to = r5 & 0x3FFFFFFF, region = to >> 24, off = to & 0x7FFF;
            if ((s32)r8 <= 4 || (region & ~1u) != 2 || (to & 3) || off + 8 + (sides ? MIX_SIDE : 0) > 0x8000) break;
            put = (u32 *)(memory_map_read[to >> 15] + off);
            put7 = put + MIX_SIDE / 4;
            if ((uintptr_t)code - (uintptr_t)put < 8 + (sides ? MIX_SIDE : 0) || (uintptr_t)put - (uintptr_t)code < words * 4) break;
            turn += (sides ? 6 : 4) * cost + (sides ? 4 : 2) * ws_cyc_nseq[region][1];
        }
        if (cycles <= turn) break;
        cycles -= turn;
        ran = true;
        const u32 v = r0 + (u32)((s32)(r14 * r1) >> 23);
        r12 = (r10 * v) & ~0x00FF0000u;
        r6 = r12 + (r6 >> 8 | r6 << 24);
        if (sides) {
            r12 = (r11 * v) & ~0x00FF0000u;
            r7 = r12 + (r7 >> 8 | r7 << 24);
        }
        r14 = next, r9 = by;
        if (by != 0) {
            r14 &= ~0x3F800000u;
            r2 -= by;
            r9 = by - 1;
            r3 += by;
            r0 = by == 1 ? r0 + r1 : (u32)(s32)s[0];
            r1 = (u32)(s32)s[1] - r0;
        }
        r5 += 0x40000000;
        if (full) {
            if (sides) *put7 = r7, r7 = put7[1];
            *put = r6, r6 = put[1];
            r5 += 4;
            r8 -= 4;
        }
    }
    if (!ran) return;
    c->wrote = 1;
    r[0] = r0, r[1] = r1, r[2] = r2, r[3] = r3, r[5] = r5, r[6] = r6, r[7] = r7, r[8] = r8, r[9] = r9, r[12] = r12, r[14] = r14;
    // A word's end is a subtraction from r8, whose flags are these too.
    Add(c, r5 - 0x40000000, 0x40000000, 0);
    c->cycles = cycles + cost + back;
}
__attribute__((noinline)) void Mix(u32 *r, Run *c, u32 pc, u32 to) {
    const Mixer *const m = MixerAt(c, pc, to);
    if (m == NULL) return;
    const u8 *const code = c->code + (to - m->before * 4);
    if (m->before == 2) MixTurns<true>(r, c, code, m->words);
    else MixTurns<false>(r, c, code, m->words);
}

enum { NEAR = 32 };                     // the instructions of a loop that may be one
INLINE_ void Back(u32 *r, Run *c, u32 pc, u32 to, u32 size) {
    if (to >= pc || pc - to >= NEAR * size) return;
#ifndef GBA_CPU_PLAIN                   // check_gba_cpu.py's loops, a turn at a time
    if (size == 4) {
        if (UNLIKELY(pc < 0x4000)) {
            if (pc == UP_ENDS || pc == DOWN_ENDS) {
                Divide(r, c, pc);
                return;
            }
            if (pc == COPY_ENDS || pc == FILL_ENDS) {
                Copy(r, c, pc);
                return;
            }
        } else if (pc >> 25 == 1 && (pc ^ to) >> 15 == 0 && UNLIKELY(*(const u32 *)(c->code + to) == MIX_IS)) {
            Mix(r, c, pc, to);
            return;
        }
    }
#endif
    if (c->at == pc && !c->wrote) {
        Wait(r, c);
        return;
    }
    c->at = pc;
    c->wrote = c->same = 0;
}

__attribute__((noinline)) void Point(Run *c, u32 pc) {
    const u32 region = pc >> 24;
    const u8 *at;
    if (region < 8 && region != 4 && (at = memory_map_read[pc >> 15]) != NULL) {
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

template <unsigned what, unsigned how, bool S> INLINE_ u32 Alu(u32 *r, Run *c, u32 op, u32 pc) {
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

template <bool plus, bool S> INLINE_ u32 Mul(u32 *r, Run *c, u32 op, u32 pc) {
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

template <bool link> INLINE_ u32 Branch(u32 *r, Run *c, u32 op, u32 pc) {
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
template <bool load, Kind k, When when, bool up, unsigned how> INLINE_ u32 One(u32 *r, Run *c, u32 op, u32 pc) {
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
template <bool load, Kind k, When when, bool up, bool imm> INLINE_ u32 Half(u32 *r, Run *c, u32 op, u32 pc) {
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

template <unsigned how> INLINE_ u32 TShift(u32 *r, Run *c, u32 op, u32 pc) {    // by an immediate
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
template <bool minus, bool imm> INLINE_ u32 TAdd3(u32 *r, Run *c, u32 op, u32 pc) {
    const u32 a = r[op >> 3 & 7], b = imm ? op >> 6 & 7 : r[op >> 6 & 7];
    r[op & 7] = minus ? Sub(c, a, b, 1) : Add(c, a, b, 0);
    return pc + 2;
}
template <unsigned what> INLINE_ u32 TImm(u32 *r, Run *c, u32 op, u32 pc) {     // MOV CMP ADD SUB
    u32 *const d = &r[op >> 8 & 7];
    const u32 b = op & 0xFF;
    if (what == 0) {
        Nz(c, b);
        *d = b;
    } else if (what == 1) Sub(c, *d, b, 1);
    else *d = what == 2 ? Add(c, *d, b, 0) : Sub(c, *d, b, 1);
    return pc + 2;
}
template <unsigned what> INLINE_ u32 TAlu(u32 *r, Run *c, u32 op, u32 pc) {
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
template <unsigned what> INLINE_ u32 THigh(u32 *r, Run *c, u32 op, u32 pc) {    // ADD CMP MOV BX over all sixteen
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
INLINE_ u32 TLoadPc(u32 *r, Run *c, u32 op, u32 pc) {
    return TMove<true, U32>(r, c, (pc & ~2u) + 4 + (op & 0xFF) * 4, op >> 8 & 7, pc);
}
template <bool load, Kind k> INLINE_ u32 TReg(u32 *r, Run *c, u32 op, u32 pc) {
    return TMove<load, k>(r, c, r[op >> 3 & 7] + r[op >> 6 & 7], op & 7, pc);
}
template <bool load, Kind k> INLINE_ u32 TOff(u32 *r, Run *c, u32 op, u32 pc) {
    return TMove<load, k>(r, c, r[op >> 3 & 7] + (op >> 6 & 31) * Bytes(k), op & 7, pc);
}
template <bool load> INLINE_ u32 TSp(u32 *r, Run *c, u32 op, u32 pc) {
    return TMove<load, U32>(r, c, r[REG_SP] + (op & 0xFF) * 4, op >> 8 & 7, pc);
}
template <bool sp> INLINE_ u32 TAddress(u32 *r, Run *, u32 op, u32 pc) {
    r[op >> 8 & 7] = (sp ? r[REG_SP] : (pc & ~2u) + 4) + (op & 0xFF) * 4;
    return pc + 2;
}
INLINE_ u32 TAddSp(u32 *r, Run *, u32 op, u32 pc) {
    const u32 by = (op & 0x7F) * 4;
    r[REG_SP] += op & 0x80 ? -by : by;
    return pc + 2;
}
// PUSH, POP and the two over a low register; `more` is LR's or the PC's place.
template <bool load, bool stack, bool more> INLINE_ u32 TBlock(u32 *r, Run *c, u32 op, u32 pc) {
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
template <unsigned cond> INLINE_ u32 TIf(u32 *r, Run *c, u32 op, u32 pc) {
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
INLINE_ u32 TBranch(u32 *r, Run *c, u32 op, u32 pc) {
    const u32 to = pc + (u32)((s32)(op << 21) >> 20) + 4;
    Back(r, c, pc, to, 2);
    pc = to;
    c->cycles -= ws_cyc_nseq[pc >> 24 & 15][0];
    return pc;
}
INLINE_ u32 TLinkHigh(u32 *r, Run *, u32 op, u32 pc) {
    r[REG_LR] = pc + 4 + (u32)((s32)(op << 21) >> 9);
    return pc + 2;
}
INLINE_ u32 TLinkLow(u32 *r, Run *c, u32 op, u32 pc) {
    const u32 to = r[REG_LR] + (op & 0x7FF) * 2;
    r[REG_LR] = (pc + 2) | 1;
    c->cycles -= ws_cyc_nseq[to >> 24 & 15][0];
    return to;
}
INLINE_ u32 TSwi(u32 *r, Run *c, u32, u32 pc) {
    Swi(r, c, 0, pc - 2);
    c->thumb = 0;
    Leave(c, TURN);
    return 8;
}

// The forms: a name for the table below, and the function. A Q is one that
// takes the registers alone, leads to the next instruction and costs no more
// than its fetch.
#define THUMB_FORMS(X, Q) \
    X(T_NONE, Stay) Q(T_LSLI, TShift<0>) Q(T_LSRI, TShift<1>) Q(T_ASRI, TShift<2>) \
    Q(T_ADDR, TAdd3<false, false>) Q(T_SUBR, TAdd3<true, false>) Q(T_ADD3, TAdd3<false, true>) \
    Q(T_SUB3, TAdd3<true, true>) Q(T_MOVI, TImm<0>) Q(T_CMPI, TImm<1>) Q(T_ADDI, TImm<2>) Q(T_SUBI, TImm<3>) \
    Q(T_AND, TAlu<0>) Q(T_EOR, TAlu<1>) Q(T_LSL, TAlu<2>) Q(T_LSR, TAlu<3>) Q(T_ASR, TAlu<4>) \
    Q(T_ADC, TAlu<5>) Q(T_SBC, TAlu<6>) Q(T_ROR, TAlu<7>) Q(T_TST, TAlu<8>) Q(T_NEG, TAlu<9>) \
    Q(T_CMP, TAlu<10>) Q(T_CMN, TAlu<11>) Q(T_ORR, TAlu<12>) Q(T_MUL, TAlu<13>) Q(T_BIC, TAlu<14>) \
    Q(T_MVN, TAlu<15>) X(T_ADDH, THigh<0>) X(T_CMPH, THigh<1>) X(T_MOVH, THigh<2>) X(T_BX, THigh<3>) \
    X(T_LDRPC, TLoadPc) X(T_STR, TReg<false, U32>) X(T_STRH, TReg<false, U16>) X(T_STRB, TReg<false, U8>) \
    X(T_LDRSB, TReg<true, S8>) X(T_LDR, TReg<true, U32>) X(T_LDRH, TReg<true, U16>) \
    X(T_LDRB, TReg<true, U8>) X(T_LDRSH, TReg<true, S16>) X(T_STRI, TOff<false, U32>) \
    X(T_LDRI, TOff<true, U32>) X(T_STRBI, TOff<false, U8>) X(T_LDRBI, TOff<true, U8>) \
    X(T_STRHI, TOff<false, U16>) X(T_LDRHI, TOff<true, U16>) X(T_STRSP, TSp<false>) X(T_LDRSP, TSp<true>) \
    Q(T_ADR, TAddress<false>) Q(T_ADDRSP, TAddress<true>) Q(T_ADDSP, TAddSp) \
    X(T_PUSH, TBlock<false, true, false>) X(T_PUSHLR, TBlock<false, true, true>) \
    X(T_POP, TBlock<true, true, false>) X(T_POPPC, TBlock<true, true, true>) \
    X(T_STM, TBlock<false, false, false>) X(T_LDM, TBlock<true, false, false>) X(T_BEQ, TIf<0>) \
    X(T_BNE, TIf<1>) X(T_BCS, TIf<2>) X(T_BCC, TIf<3>) X(T_BMI, TIf<4>) X(T_BPL, TIf<5>) X(T_BVS, TIf<6>) \
    X(T_BVC, TIf<7>) X(T_BHI, TIf<8>) X(T_BLS, TIf<9>) X(T_BGE, TIf<10>) X(T_BLT, TIf<11>) X(T_BGT, TIf<12>) \
    X(T_BLE, TIf<13>) X(T_SWI, TSwi) X(T_B, TBranch) Q(T_BLH, TLinkHigh) X(T_BL, TLinkLow)
enum {
#define NAME(name, ...) name,
    THUMB_FORMS(NAME, NAME)
#undef NAME
};

u8 thumb[1024];                         // by the bits 15-6

void ThumbFill(u32 from, u32 to, u8 f) {        // of the bits 15-8, `to` with it
    for (u32 i = from << 2; i <= (to << 2 | 3); i++) thumb[i] = f;
}
void ThumbForms() {
    ThumbFill(0x00, 0x07, T_LSLI), ThumbFill(0x08, 0x0F, T_LSRI), ThumbFill(0x10, 0x17, T_ASRI);
    ThumbFill(0x18, 0x19, T_ADDR), ThumbFill(0x1A, 0x1B, T_SUBR), ThumbFill(0x1C, 0x1D, T_ADD3), ThumbFill(0x1E, 0x1F, T_SUB3);
    ThumbFill(0x20, 0x27, T_MOVI), ThumbFill(0x28, 0x2F, T_CMPI), ThumbFill(0x30, 0x37, T_ADDI), ThumbFill(0x38, 0x3F, T_SUBI);
    for (u32 i = 0; i < 16; i++) thumb[0x40 << 2 | i] = (u8)(T_AND + i);
    ThumbFill(0x44, 0x44, T_ADDH), ThumbFill(0x45, 0x45, T_CMPH), ThumbFill(0x46, 0x46, T_MOVH), ThumbFill(0x47, 0x47, T_BX);
    ThumbFill(0x48, 0x4F, T_LDRPC);
    ThumbFill(0x50, 0x51, T_STR), ThumbFill(0x52, 0x53, T_STRH), ThumbFill(0x54, 0x55, T_STRB), ThumbFill(0x56, 0x57, T_LDRSB);
    ThumbFill(0x58, 0x59, T_LDR), ThumbFill(0x5A, 0x5B, T_LDRH), ThumbFill(0x5C, 0x5D, T_LDRB), ThumbFill(0x5E, 0x5F, T_LDRSH);
    ThumbFill(0x60, 0x67, T_STRI), ThumbFill(0x68, 0x6F, T_LDRI), ThumbFill(0x70, 0x77, T_STRBI), ThumbFill(0x78, 0x7F, T_LDRBI);
    ThumbFill(0x80, 0x87, T_STRHI), ThumbFill(0x88, 0x8F, T_LDRHI), ThumbFill(0x90, 0x97, T_STRSP), ThumbFill(0x98, 0x9F, T_LDRSP);
    ThumbFill(0xA0, 0xA7, T_ADR), ThumbFill(0xA8, 0xAF, T_ADDRSP), ThumbFill(0xB0, 0xB3, T_ADDSP);
    ThumbFill(0xB4, 0xB4, T_PUSH), ThumbFill(0xB5, 0xB5, T_PUSHLR), ThumbFill(0xBC, 0xBC, T_POP), ThumbFill(0xBD, 0xBD, T_POPPC);
    ThumbFill(0xC0, 0xC7, T_STM), ThumbFill(0xC8, 0xCF, T_LDM);
    for (u32 i = 0; i < 14; i++) ThumbFill(0xD0 + i, 0xD0 + i, (u8)(T_BEQ + i));
    ThumbFill(0xDF, 0xDF, T_SWI), ThumbFill(0xE0, 0xE7, T_B), ThumbFill(0xF0, 0xF7, T_BLH), ThumbFill(0xF8, 0xFF, T_BL);
}

// -- the loops -----------------------------------------------------------------------

// Each of the two instruction sets, until the cycles end: one function, in
// which a form jumps to the next instruction's, with the cycles, the code and
// its cost at hand. `idle`: this game has a loop that waits, whose address
// ends the cycles at once.
// Their tables of places, of whichever of the two a game runs.
const void *arm_at[4096], *thumb_at[1024];
u32 arm_of, thumb_of;                   // 1 and `idle`
#define SPEND \
    cycles -= cost; \
    if (idle && pc == waits && cycles > 0) cycles = 0; \
    if (UNLIKELY(cycles <= 0)) goto out;
#define TURN_PAGE \
    Point(c, pc); \
    cost = c->cost; \
    code = c->code;
// after a form that went to another place, or may have
#define AFTER_ANY \
    if (UNLIKELY(pc >> GAMEPAK_PAGE_SHIFT != c->page)) { \
        TURN_PAGE \
    } \
    cycles = c->cycles; \
    SPEND
// and after one that takes the registers alone and leads to the next
#define AFTER_QUIET \
    if (UNLIKELY((pc & (GAMEPAK_PAGE_SIZE - 1)) == 0)) { \
        TURN_PAGE \
    } \
    SPEND

// The ARM forms that have a place in the loop, the others being called: the
// ALU's without a shift by a register, and what a game's inner loops are made
// of besides, by the bits their table finds them by.
#define ALU_SHIFTS(X, what, S) X(what, 0, S) X(what, 2, S) X(what, 4, S) X(what, 6, S) X(what, 8, S)
#define ALU_TESTS(X) ALU_SHIFTS(X, 8, 1) ALU_SHIFTS(X, 9, 1) ALU_SHIFTS(X, 10, 1) ALU_SHIFTS(X, 11, 1)
#define ALU_BOTH(X, what) ALU_SHIFTS(X, what, 0) ALU_SHIFTS(X, what, 1)
#define ALU_SETS(X) ALU_BOTH(X, 0) ALU_BOTH(X, 1) ALU_BOTH(X, 2) ALU_BOTH(X, 3) ALU_BOTH(X, 4) ALU_BOTH(X, 5) \
    ALU_BOTH(X, 6) ALU_BOTH(X, 7) ALU_BOTH(X, 12) ALU_BOTH(X, 13) ALU_BOTH(X, 14) ALU_BOTH(X, 15)
#define ARM_MORE(X) \
    X(A_B, Branch<false>) X(A_MUL, Mul<false, false>) X(A_MLA, Mul<true, false>) \
    X(A_LDR, One<true, U32, BEFORE, true, IMM>) X(A_LDRD, One<true, U32, BEFORE, false, IMM>) \
    X(A_LDRP, One<true, U32, AFTER, true, IMM>) X(A_LDRR, One<true, U32, BEFORE, true, 0>) \
    X(A_STR, One<false, U32, BEFORE, true, IMM>) X(A_STRD, One<false, U32, BEFORE, false, IMM>) \
    X(A_STRP, One<false, U32, AFTER, true, IMM>) X(A_LDRB, One<true, U8, BEFORE, true, IMM>) \
    X(A_LDRBP, One<true, U8, AFTER, true, IMM>) X(A_LDRBR, One<true, U8, BEFORE, true, 0>) \
    X(A_STRB, One<false, U8, BEFORE, true, IMM>) X(A_STRBP, One<false, U8, AFTER, true, IMM>) \
    X(A_LDRH, Half<true, U16, BEFORE, true, true>) X(A_LDRHP, Half<true, U16, AFTER, true, true>) \
    X(A_STRH, Half<false, U16, BEFORE, true, true>) X(A_STRHP, Half<false, U16, AFTER, true, true>) \
    X(A_LDSB, Half<true, S8, BEFORE, true, true>) X(A_LDSBK, Half<true, S8, BEFORE_KEPT, true, true>) \
    X(A_LDSBP, Half<true, S8, AFTER, true, true>) X(A_LDSH, Half<true, S16, BEFORE, true, true>) \
    X(A_LDSHP, Half<true, S16, AFTER, true, true>)

template <bool idle> __attribute__((optimize("no-gcse", "no-crossjumping"))) u32 ArmLoop(u32 *r, Run *c, u32 pc) {
    const void **const at = arm_at;
    if (UNLIKELY(arm_of != 1 + idle)) {
        arm_of = 1 + idle;
        for (u32 i = 0; i < 4096; i++) at[i] = &&at_other;
#define PLACE_ALU(what, how, S) \
        for (u32 i = 0; i < (how == IMM ? 16 : 2); i++) \
            at[(how == IMM ? 0x200 : 0) | what << 5 | S << 4 | (how == IMM ? i : how | i << 3)] = &&at_##what##_##how##_##S;
#define PLACE(name, ...) \
        for (u32 i = 0; i < 4096; i++) if (arm[i] == (Form *)__VA_ARGS__) at[i] = &&at_##name;
        ALU_TESTS(PLACE_ALU)
        ALU_SETS(PLACE_ALU)
        ARM_MORE(PLACE)
#undef PLACE
#undef PLACE_ALU
    }
    const u32 waits = idle_loop_target_pc;
    Point(c, pc);
    s32 cycles = c->cycles, cost = c->cost;
    const u8 *code = c->code;
    u32 op;
    pc &= ~3u;
#define FORM (op >> 16 & 0xFF0) | (op >> 4 & 15)
#define NEXT \
    op = *(const u32 *)(code + pc); \
    r[REG_PC] = pc + 8; \
    if (UNLIKELY(op >> 28 != 14)) goto at_if; \
    goto *at[FORM];
    NEXT
at_if:
    if (Holds(c, op >> 28)) goto *at[FORM];
    pc += 4;
    AFTER_QUIET
    NEXT
at_other:
    c->cycles = cycles;
    pc = arm[FORM](r, c, op, pc);
    AFTER_ANY
    pc &= ~3u;
    NEXT
#define DO(name, ...) \
    at_##name: \
    c->cycles = cycles; \
    pc = __VA_ARGS__(r, c, op, pc); \
    AFTER_ANY \
    pc &= ~3u; \
    NEXT
#define DO_TEST(what, how, S) \
    at_##what##_##how##_##S: \
    pc = Alu<what, how, S>(r, c, op, pc); \
    AFTER_QUIET \
    NEXT
#define DO_ALU(what, how, S) \
    at_##what##_##how##_##S: \
    if (UNLIKELY((op >> 12 & 15) == 15)) goto at_other;         /* the PC */ \
    pc = Alu<what, how, S>(r, c, op, pc); \
    AFTER_QUIET \
    NEXT
    ALU_TESTS(DO_TEST)
    ALU_SETS(DO_ALU)
    ARM_MORE(DO)
#undef DO_ALU
#undef DO_TEST
#undef DO
#undef NEXT
#undef FORM
out:
    c->cycles = cycles;
    return pc;
}

template <bool idle> __attribute__((optimize("no-gcse", "no-crossjumping"))) u32 ThumbLoop(u32 *r, Run *c, u32 pc) {
    static const void *const AT[] = {
#define PLACE(name, ...) &&at_##name,
        THUMB_FORMS(PLACE, PLACE)
#undef PLACE
    };
    const void **const at = thumb_at;
    if (UNLIKELY(thumb_of != 1 + idle)) {
        thumb_of = 1 + idle;
        for (u32 i = 0; i < 1024; i++) at[i] = AT[thumb[i]];
    }
    const u32 waits = idle_loop_target_pc;
    Point(c, pc);
    s32 cycles = c->cycles, cost = c->cost;
    const u8 *code = c->code;
    u32 op;
    pc &= ~1u;
#define NEXT \
    op = *(const u16 *)(code + pc); \
    goto *at[op >> 6];
    NEXT
#define DO(name, ...) \
    at_##name: \
    c->cycles = cycles; \
    pc = __VA_ARGS__(r, c, op, pc); \
    AFTER_ANY \
    pc &= ~1u; \
    NEXT
#define DO_QUIET(name, ...) \
    at_##name: \
    pc = __VA_ARGS__(r, c, op, pc); \
    AFTER_QUIET \
    NEXT
    THUMB_FORMS(DO, DO_QUIET)
#undef DO_QUIET
#undef DO
#undef NEXT
out:
    c->cycles = cycles;
    return pc;
}
#undef AFTER_QUIET
#undef AFTER_ANY
#undef TURN_PAGE
#undef SPEND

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
            const u32 pc = c->thumb ? (idle ? ThumbLoop<true> : ThumbLoop<false>)(r, c, r[REG_PC])
                                    : (idle ? ArmLoop<true> : ArmLoop<false>)(r, c, r[REG_PC]);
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
