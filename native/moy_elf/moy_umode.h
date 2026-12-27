// moy_umode: a native module's code in RISC-V U-mode on the ESP32-P4, confined
// by PMP to its process's memory, reaching the kernel only through the OS
// table (docs/os_2026-11/tiers.md section 1, native/moy_elf/README.md,
// "Isolation"). P4 boards only: MOY_OS_UMODE is defined where this is built.
//
// THE PMP. Boot replaces ESP-IDF's layout (moy_umode.c's moy_u_layout on
// each core; the boards build with CONFIG_BOOTLOADER_REGION_PROTECTION_ENABLE
// =n, so neither the bootloader nor the app writes IDF's): IDF's PMA table as
// it is, the ROM locked RX in entry 15 and nothing else, so M-mode keeps what IDF's layout
// gave it (MicroPython's sdkconfig.base turns the IRAM/DRAM split off) and
// U-mode may touch nothing but what entries 0..14 open. Those are reloaded
// for the thread about to enter U-mode, on every way in (moy_u_return):
//
//   0..2   the module's block, a TOR chain: [lo, rx) RX, [rx, hi) RW
//   3..4   the thread's own U stack, RW
//   5..14  five slots for the process's other memory (its mappings, its
//          other threads' stacks), loaded when an access faults in one and
//          taken round robin; four, and 13..14 its text [tlo, thi) RX, for
//          a module that runs in place
//
// IN PLACE (moy_xip.h): a module whose text and rodata stay where they lie,
// in the code area's flash or its file's copy in PSRAM, has a block of the
// gate RX and [GOT | data | bss] RW, its text a window of its own, and s11
// set on every way in (moy_u_run): its code reaches its data through it.
//
// A core keeps a thread's windows until another thread enters U-mode there or
// the process lets an extent go (its `gen`). Every window is 128-aligned and a
// multiple of 128 long, the PMP's granularity, so none shows a neighbour.
//
// THE CODE (native/moy_exec, the boards that take it). A mapping its process
// publishes (moy_code_publish) is code from then on: MOY_U_CODE in its
// extent's perm, and RX or RW, never both, on either core. A publish makes
// the bytes written visible to instruction fetch and turns the mapping RX; a
// store into it faults and turns it RW again, executing nothing until the
// next publish, so a JIT patches its code in place and publishes the patch.
// A fetch from it while it is RW ends the process as any fetch outside the
// process's code. Each turn bumps the process's gen, and when the other core
// is in U-mode in the process with the mapping in a slot (WHO IS IN U-MODE) it
// is interrupted (an IPC) before the turn's call or store goes on: every way
// back into U-mode reloads the windows of a moved gen, so neither core keeps
// the old permission past the turn. The turning core sets the one window
// itself, and keeps its others.
//
// THE TRAPS are moy_umode.S's: an interrupt in U-mode reaches ESP-IDF's
// handler as one of M-mode code on the thread's kernel stack (its FreeRTOS
// stack), so a context switch never sees U-mode; an ecall is a table row,
// checked against the process's memory by the row's own argument rule
// (moy_os_check.c, generated from os_table.json) before it runs; an FPU or
// vector instruction reaches IDF's lazy enable; any other fault ends the
// process with a fault record (moy_os.c).

#ifndef MOY_UMODE_H
#define MOY_UMODE_H

#include <stddef.h>
#include <stdint.h>

#define MOY_U_R 1
#define MOY_U_W 2
#define MOY_U_X 4
#define MOY_U_CODE 8            // a published mapping's extent (THE CODE)
#define MOY_U_ALIGN 128u
#define MOY_U_EXTENTS 48u       // a process's stacks and mappings at once

#define MOY_U_UP(n) (((uint32_t)(n) + MOY_U_ALIGN - 1u) & ~(MOY_U_ALIGN - 1u))
#define MOY_U_DOWN(n) ((uint32_t)(n) & ~(MOY_U_ALIGN - 1u))

// A fault's cause beyond the standard's mcause codes (0..15): the P4's own for
// an instruction of the vector unit's opcodes that it does not have, and the
// kernel's.
#define MOY_U_BAD_VEC 31u
#define MOY_U_BAD_ROW 0x100u     // an ecall with no such row
#define MOY_U_BAD_ARG 0x200u     // a row's pointer outside the process (| the row)

typedef struct {
    uint32_t lo, hi;
    uint32_t perm;
} moy_u_ext_t;

// A process's memory: the module's block and every extent it holds.
typedef struct {
    uint32_t lo, rx, hi;        // the block: [lo, rx) RX, [rx, hi) RW
    uint32_t tlo, thi;          // in place: its text RX (0: the block holds it)
    uint32_t s11;               // in place: its data's register
    uint32_t vbase;             // the address of the module's vaddr 0
    volatile uint32_t gen;      // bumped when an extent goes or turns
    uint32_t turns[3];          // THE CODE's turns since it started: to RX, to RW,
                                // and those that waited on the other core
    uint32_t n;
    moy_u_ext_t ext[MOY_U_EXTENTS];
} moy_u_proc_t;

// A thread's: its process, its U stack and what moy_os knows it by.
typedef struct {
    moy_u_proc_t *proc;
    uint32_t id;                // unique for the boot: what a core's windows are keyed by
    uint32_t slo, shi;
    volatile uint8_t *ending;   // its process is ending: it stops at its next way into U-mode
    void *thr;                  // NULL: a call on the loading task (BIND)
    uint32_t fault;             // a call no thread owns: its fault's cause + 1
} moy_u_space_t;

// THE LAZY COPROCESSORS. ESP-IDF turns the FPU off (mstatus.FS = Off) and the
// vector unit off (PIE, CSR 0x7F2) on every interrupt and every context switch,
// and turns one back on in _panic_handler when its next instruction traps
// (vectors.S's coprocessor path, which also takes fflags/frm/fcsr CSR
// accesses): the last owner's registers go to its own kernel stack, this
// task's come back, zeroed at its first use
// (patches/p4_fpu_zeroed_at_first_use.patch, p4_pie_state_kept_whole.patch). An interrupt can land
// between that enable and the instruction's retry, so the same instruction
// traps again with its unit off; only a trap taken with the unit ON is an
// illegal instruction.
//
// THE VECTOR UNIT. Each of its memory instructions goes through the PMP as a
// scalar one does, at a window's edge and misaligned too (tests/glass,
// elf_vectors, on a v1.3 P4). One that faults on a window not loaded yet is
// run again whole, which 49 of the 175 do not survive: the multiply-accumulates
// that also load or store (esp.v[cs]mulas.*.qacc|xacc.*.ld|st|ldbc.*) have
// added to their accumulator before the trap and add again, and
// esp.fft.ams.s16.st.incp stores another value. A module with one of those in
// its text does not load (moy_elf_check.c, HALF_DONE). What a module writes at
// run time and publishes is not looked at: one of them there gives a wrong
// result, in the module's own memory alone, whenever the kernel loads a window
// under it. A call on the VM's task (BIND) has no vector unit.
//
// A v3.x P4 has other encodings (native/p4/v3.md): 193 of 212 v1.x words read
// there as some other vector instruction, so one that ran would compute
// something else in silence. A module has no vector unit there
// (MOY_U_VECTORS 0, its _moy_cfg names no `vectors`): the first such word ends
// its process, one written at run time too.
#if CONFIG_ESP32P4_SELECTS_REV_LESS_V3
#define MOY_U_VECTORS 1
#else
#define MOY_U_VECTORS 0
#endif
#define MOY_U_MSTATUS_FS (3u << 13)
#define MOY_U_CSR_PIE 0x7f2         // bits 1:0: off, initial, clean, dirty
#define MOY_U_CSR_ILL 0x7f0         // EXT_ILL, why an instruction was illegal
#define MOY_U_ILL_PIE 4u            // EXT_ILL: an instruction of the vector unit

// Whether a U-mode illegal-instruction trap of `insn` (mtval), with `ill` the
// EXT_ILL reason and `mstatus` and `pie` (CSR 0x7F2) read at the trap, goes to
// IDF's lazy enable: an instruction of a unit that was off. A hardware-loop
// instruction IDF aborts on.
static inline int moy_u_lazy(uint32_t insn, uint32_t ill, uint32_t mstatus, uint32_t pie) {
    if ((insn & 0x7fu) == 0x2bu) {
        return 0;
    }
    if (ill & MOY_U_ILL_PIE) {
        return (pie & 3u) == 0u;
    }
    if ((mstatus & MOY_U_MSTATUS_FS) != 0u) {
        return 0;
    }
    if ((ill & 1u) || (insn & 0x5fu) == 0x07u || (insn & 0x6001u) == 0x6000u) {
        return 1;
    }
    return (insn & 0x7fu) == 0x73u && (insn >> 20) >= 1u && (insn >> 20) <= 3u;
}

// THE LANE THAT COMPUTES. ESP-IDF pins a task that has no core to the core it
// first uses the FPU or the vector unit on (vPortTaskPinToCore), for good. A
// game's lane has none (moy_os.h, moy_os_caps_t), so one that came to that
// instruction on the core of the game's first thread shared it with that
// thread for the whole run: a PlayStation game showed 7.5 pictures a second
// where it shows 18.4. So the first lane to compute is moved, before the pin.
// A later one is pinned where it runs: two that are busy have a core each.
//
// The core a thread at such a trap on core `at` goes to first, or -1 to be
// pinned where it is. `home` is the core of the game's first thread, `lane`
// whether the thread is a lane with no core yet, `first` whether no other lane
// of the game computes.
static inline int moy_u_lane_to(int lane, int first, int home, int at) {
    return lane && first && home >= 0 && at == home ? !home : -1;
}

// THE HARDWARE LOOPS. A loop's start, end and count are registers of the core,
// and ESP-IDF turns the unit on (CSR 0x7F1) at every context switch without
// zeroing them, so a module could leave a loop armed over the addresses the
// next process's code is loaded at. Every way into U-mode turns the unit off:
// its instructions are illegal there. The kernel has none of its own.
#define MOY_U_CSR_HWLP 0x7f1

// THE CODE's two turns, over the extent table alone (moy_umode.c holds its
// lock around them). Extent `lo` turned code, RX when `rx`, else RW: 0, or
// -1 when the process has no extent there. An extent that stands that way
// already is no turn: a JIT publishes each range it wrote, and all but the
// first find the mapping published, with every window on it current.
static inline int moy_u_code_set(moy_u_proc_t *p, uint32_t lo, int rx) {
    for (uint32_t i = 0; i < p->n; i++) {
        if (p->ext[i].lo == lo) {
            uint32_t perm = MOY_U_CODE | MOY_U_R | (rx ? MOY_U_X : MOY_U_W);
            if (p->ext[i].perm == perm) {
                return 0;
            }
            p->ext[i].perm = perm;
            p->turns[rx ? 0 : 1]++;
            p->gen++;
            return 0;
        }
    }
    return -1;
}

// WHO IS IN U-MODE. A core's mark names the process it runs in U-mode: set on
// the way in (moy_u_in_mark), cleared by every trap and interrupt out
// (moy_umode.S's save_u). A turn reads the other core's in the hold of the
// lock that turns the extent, and waits for that core only if it is there.
// The way in has its interrupts off and takes no lock. THE PAIR, each side's
// full fence between its write and its read:
//   the way in   mark = p     (moy_u_in_mark)   fence   reads gen  (moy_u_behind)
//   a turn       gen++        (moy_u_code_set)  fence   reads mark (moy_u_in_read)
// so not both read the old word: the core is seen marked and waited for, or it
// sees the turn and reloads. Both words are in internal SRAM (moy_u_in, and the
// process's record: moy_os_proc.c).
static inline void moy_u_in_mark(const moy_u_proc_t **mark, const moy_u_proc_t *p) {
    __atomic_store_n(mark, p, __ATOMIC_RELAXED);
    __atomic_thread_fence(__ATOMIC_SEQ_CST);
}

// Whether the windows loaded at `seen` are behind p's turns.
static inline int moy_u_behind(const moy_u_proc_t *p, uint32_t seen) {
    return __atomic_load_n(&p->gen, __ATOMIC_ACQUIRE) != seen;
}

// Whether a core is in p with extent `lo` in one of its slots, after a turn of
// it: a game's drawing thread never has its JIT's code. A slot is taken in a
// hold of the turn's lock, so it is seen here or was judged after the turn, and
// it is given back only once its window is shut.
static inline int moy_u_in_read(const moy_u_proc_t *const *mark, const moy_u_proc_t *p,
                                const uint32_t *slots, int n, uint32_t lo) {
    __atomic_thread_fence(__ATOMIC_SEQ_CST);
    if (__atomic_load_n(mark, __ATOMIC_RELAXED) != p) {
        return 0;
    }
    for (int k = 0; k < n; k++) {
        if (__atomic_load_n(&slots[k], __ATOMIC_RELAXED) == lo) {
            return 1;
        }
    }
    return 0;
}

// The code extent of p that holds [a, a+n): its place in the table, or -1.
static inline int moy_u_code_at(const moy_u_proc_t *p, uint32_t a, uint32_t n) {
    for (uint32_t i = 0; i < p->n; i++) {
        if ((p->ext[i].perm & MOY_U_CODE) && a >= p->ext[i].lo && a <= p->ext[i].hi
            && n <= p->ext[i].hi - a) {
            return (int)i;
        }
    }
    return -1;
}

// What a trapped access of `want` at `addr` is, decided whole in one hold of
// the lock against the extents as they stand now, not as they stood when the
// core trapped: the other core may have turned them between. `slots` are the
// extents this core has loaded (`slo` its stack's), at generation `seen`.
//   LOAD  allowed, and not loaded: *got goes in a slot.
//   RETRY allowed, and loaded before a turn: the way back reloads.
//   TURN  a store into published code, which is RW from now on (*got): the
//         other core is taken past it (with the lock let go) before the store
//         retries.
//   FAULT forbidden, or allowed by windows that are current (an access across
//         an extent's edge). So a RETRY always spends a turn of `gen`, and an
//         access no turn helps ends here, never in a loop.
enum { MOY_U_FAULT, MOY_U_LOAD, MOY_U_RETRY, MOY_U_TURN };
static inline __attribute__((always_inline)) int moy_u_access(moy_u_proc_t *p, uint32_t addr, uint32_t want,
                               const uint32_t *slots, int n, uint32_t slo, uint32_t seen,
                               moy_u_ext_t *got) {
    for (uint32_t i = 0; i < p->n; i++) {
        if (addr < p->ext[i].lo || addr >= p->ext[i].hi || (p->ext[i].perm & want) != want) {
            continue;
        }
        *got = p->ext[i];
        int loaded = got->lo == slo;
        for (int k = 0; k < n && !loaded; k++) {
            loaded = slots[k] == got->lo;
        }
        return !loaded ? MOY_U_LOAD : p->gen != seen ? MOY_U_RETRY : MOY_U_FAULT;
    }
    for (uint32_t i = 0; want == MOY_U_W && i < p->n; i++) {
        if (addr >= p->ext[i].lo && addr < p->ext[i].hi
            && (p->ext[i].perm & (MOY_U_CODE | MOY_U_X)) == (MOY_U_CODE | MOY_U_X)) {
            moy_u_code_set(p, p->ext[i].lo, 0);
            *got = p->ext[i];
            return MOY_U_TURN;
        }
    }
    return MOY_U_FAULT;
}

// [a, a+n) of s's process published (moy_u_code_set's RX), the other core past
// it: 0, or -1 when no extent of its code holds it. `lo`, where not 0, is an
// extent that holds it and is code from now on. A row's, interrupts on, on
// s's own task.
int moy_u_publish(const moy_u_space_t *s, uint32_t a, uint32_t n, uint32_t lo);

// 0 once the vectors are this module's on both cores; -1 when ESP-IDF's
// table is not the one the stubs were written for (no module runs).
int moy_u_ready(void);

// A fresh id for a space.
uint32_t moy_u_new_id(void);

// The module's code at `entry` in U-mode on this task, with a0..a4 = a, sp
// = `sp` and s11 its process's, until it returns to `ret` (the gate's
// return): its a0.
int moy_u_run(moy_u_space_t *s, uint32_t entry, uint32_t ret, uint32_t sp, const uint32_t a[5]);
// As moy_u_run, for a call on the VM's own task (BIND): the FPU zeroed for the
// module, and the VM's registers back after it.
int moy_u_run_vm(moy_u_space_t *s, uint32_t entry, uint32_t ret, uint32_t sp, const uint32_t a[5]);

// The process's extents: an add answers 0, or -1 when it has MOY_U_EXTENTS.
int moy_u_add(moy_u_proc_t *p, uint32_t lo, uint32_t hi, uint32_t perm);
void moy_u_drop(moy_u_proc_t *p, uint32_t lo);

// The rows' checks: [p, p+n) inside the thread's process with `perm`; a
// NUL-terminated string inside it.
int moy_u_ok(const moy_u_space_t *s, const void *p, size_t n, uint32_t perm);
int moy_u_str(const moy_u_space_t *s, const char *p);
// The bytes readable from p to the end of its region of the process (0:
// outside it): what a row reading a text in place may read at most.
size_t moy_u_room(const moy_u_space_t *s, const void *p);

// The row check for `row` over its argument registers (moy_os_check.c).
int moy_os_check(const moy_u_space_t *s, uint32_t row, const uint32_t *a);

// moy_os.c's side: a row from the frame's registers (a0..a7, the ordinal in
// t0), its result written back; a thread killed where it stands (never
// returns); a thread of an ending process parked.
// A process's memory, 128-aligned, and its free, zeroed first (moy_os.c).
void *moy_os_u_take(size_t len);
void moy_os_u_scrub_free(void *mem);
void moy_os_u_row(moy_u_space_t *s, uint32_t *frame);
void moy_os_u_fault(moy_u_space_t *s, uint32_t *frame, uint32_t cause, uint32_t pc,
                    uint32_t addr) __attribute__((noreturn));
void moy_os_u_park(moy_u_space_t *s) __attribute__((noreturn));
// The core the thread of `s`, trapped on core `at` at an instruction of a unit
// that is off, goes to before it (THE LANE THAT COMPUTES), or -1; and the move.
int moy_os_u_lane_to(moy_u_space_t *s, int at);
void moy_os_u_move(int core);

// The gate a module's block starts with: the U-mode table its stubs call
// through (the S3's table layout, each row a stub that makes the ecall) and
// the return stub a hook comes back through.
#define MOY_U_GATE_STUB 12u
#define MOY_U_GATE(rows) MOY_U_UP(8u + 4u * (rows) + MOY_U_GATE_STUB * (rows) + 8u)
// Writes the gate at `at` (MOY_U_GATE(rows) bytes): the table's address is
// `at`, the return stub's *ret.
void moy_u_gate(uint32_t at, uint32_t version, uint32_t rows, uint32_t *ret);

// A game's interrupts enter as if this were running (moy_umode.S).
extern void u_resume(void);

#endif
