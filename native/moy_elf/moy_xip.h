// A C module that runs in place from flash (native/moy_store/code_area.md
// section 5, #320): its text and rodata stay where the code area's one writer
// put the module file, its data and bss are RAM taken at its start, and its
// code reaches that RAM through one register and a table in RAM (its GOT)
// filled at the start: the C3, which has no PSRAM to relocate a module into,
// and the P4s, which run it in U-mode (README.md, In place on the P4s). An
// S3's big module runs in place too (README.md, In place on the S3s), its
// literal pool in the place of the GOT: THE POOL below.
//
// THE REGISTER. A module is compiled -fPIC with s11 kept from the compiler
// (-ffixed-s11, tools/elf_cart.py), and tools/elf_xip.py rewrites every
// `auipc` of its code whose target is not code: a target in the writable
// segment within 2 KB of its start becomes `addi rX, s11, d`, any other (its
// rodata, far data, a GOT entry) `lw rX, -4(k+1)(s11)`, slot k of the table
// below s11. s11 is callee-saved, so the kernel a module calls and every
// interrupt keep it; whatever calls INTO the module sets it first
// (moy_xip_call on a C3, moy_u_run on a P4): its entry, its constructors,
// its threads' starts.
//
// THE BLOCK a start takes, internal RAM on a C3 (PSRAM on a P4, after the
// U-mode gate):
//
//     [ GOT: nslots words ][ data (the file's bytes) | bss (zeros) ]
//                          ^ s11
//
// A slot holds the address its auipc would have made had its target lain
// where it lies now: its link-time value plus the distance its segment moved
// (code: to the instruction bus's address of the module's bytes, rodata: to
// their data bus's address, data: to the block). The data's pointers (the
// link's RELATIVE relocations) are moved the same way.
//
// THE POOL (version 2, Xtensa). An S3 module's code reaches every address
// through `l32r`, a load of a word at most 256 KB below it, and its link
// put every such word in one run below its text (tools/elf_xip.py, AN S3
// MODULE). The start copies that run, its words moved as a GOT's slots are,
// into RAM at the same distance below the text: a 64 KB page of PSRAM mapped
// below the text's first flash page (MOY_XIP_LIT_PAGE), or the file's copy
// in PSRAM, whose own bytes it overwrites. Its block is the data alone.
//
// THE SECTION .moy.xip, which the module carries and its signature covers,
// is little-endian words:
//
//     "MOYX", version 1, text_lo, text_hi, align, nslots, nfix, ninit
//     nslots x (value, segment)
//     nfix   x (offset in the data, value, segment)
//     ninit ? (the constructors' table's offset in the data)
//
// and version 2's:
//
//     "MOYX", version 2, text_lo, text_hi, align, nlit, nfix, ninit, lit_lo, lit_n
//     nlit   x (offset in the pool, value, segment)
//     nfix   x (offset in the data, value, segment)
//     ninit ? (the constructors' table's offset in the data)
//
// WHAT THE PATH TRUSTS. Nothing is written into an extent or run that the
// native tier's admission did not pass (moy_code_admit_elf: a signature that
// verifies under the image's keys, with no consent, the loader's verdict, and
// this table, parsed and bounded); the start admits it again where it lies.
// The board checks the table's shape: every slot, pointer and constructor
// inside the module's own segments, its code laid at its address in the file.
// That the code reaches RAM only through s11, and writes s11 nowhere, is the
// signer's build (tools/elf_xip.py refuses a module whose relocations or
// instructions say otherwise); a C module runs at the kernel's trust on a C3
// and an S3, so a signed module that broke it would harm nothing its
// signature did not already let it harm, and in U-mode on a P4, its text a
// window U-mode reads and executes and never writes, so one that broke it
// would harm only its own process.

#ifndef MOY_XIP_H
#define MOY_XIP_H

#include <stddef.h>
#include <stdint.h>

#define MOY_XIP_MAGIC "MOYX"
#define MOY_XIP_VERSION 1u
#define MOY_XIP_VERSION_LIT 2u
#define MOY_XIP_LIT_PAGE 0x10000u           // the pool's page: one MMU page
enum { MOY_XIP_TEXT = 0, MOY_XIP_RO = 1, MOY_XIP_RW = 2 };

typedef struct {
    const uint8_t *file;                    // the module where it lies
    size_t n;                               // its bytes, the signature trailer off
    uint32_t rx_size;                       // the code segment: vaddr 0, file offset 0
    uint32_t rw_vaddr, rw_filesz, rw_memsz, rw_off;
    uint32_t text_lo, text_hi, align;
    uint32_t nslots, nfix, ninit, init_off;
    const uint8_t *slots, *fix;             // in the section, where it lies
    uint32_t entry;                         // the entry's vaddr
    uint32_t lit_lo, lit_n, nlit;           // version 2: the pool, and its words to move
    const uint8_t *lit;
} moy_xip_t;

// The module file `file..file+n` read for its in-place table into *x: 0, or
// -1 with the reason in err (a table that reaches outside the module's
// segments, a code segment not at its address in the file), MOY_XIP_NONE
// for a module that carries no .moy.xip (one a P4 relocates).
#define MOY_XIP_NONE (-2)
int moy_xip_parse(const uint8_t *file, size_t n, moy_xip_t *x, char *err, size_t errlen);

// What the native tier admits into the code area (moy_code_admit_elf) and
// starts in place: a module for `chip` (`machine`, moy_elf.h's MOY_ELF_EM_*)
// whose signature verifies under the image's keys, with no consent, that
// passes the loader's verdict and carries an in-place table its segments
// bound, *x read from it. NULL, or the refusal (err holds the verdict's and
// the table's).
const char *moy_xip_admit(const uint8_t *p, size_t n, const char *chip, uint16_t machine,
                          moy_xip_t *x, char *err, size_t errlen);

// The block's bytes (the GOT, the data, the bss) and where s11 points in it.
size_t moy_xip_block(const moy_xip_t *x, size_t *got);

// The block `block` (moy_xip_block's bytes, aligned to x->align) filled for
// the module whose first byte executes at `exec` and reads at `data`: the
// GOT's slots, the data copied from the file, the bss zeroed, the data's
// pointers moved. Returns s11's value.
uintptr_t moy_xip_fill(const moy_xip_t *x, uint8_t *block, uintptr_t exec, uintptr_t data);

// The constructors' addresses after a fill (`s11` its answer): `*n` of them.
const uint32_t *moy_xip_inits(const moy_xip_t *x, uintptr_t s11, uint32_t *n);

// A version 2 module's pool written at `pool` (where its first word,
// lit_lo, is written; it executes at exec + lit_lo): the file's words, each
// address moved for the module whose first byte executes at `exec` and reads
// at `data`, and whose block a fill answered `rw`.
void moy_xip_pool(const moy_xip_t *x, uint8_t *pool, uintptr_t exec, uintptr_t data, uintptr_t rw);

#if defined(__riscv)
// The module's code at `fn` with s11 set to `s11`, a0..a4 its arguments: the
// one way into a module that runs in place. The caller's s11 is kept.
static inline int moy_xip_call(uintptr_t s11, uintptr_t fn, uintptr_t a0, uintptr_t a1,
                               uintptr_t a2, uintptr_t a3, uintptr_t a4) {
    register uintptr_t r0 __asm__("a0") = a0;
    register uintptr_t r1 __asm__("a1") = a1;
    register uintptr_t r2 __asm__("a2") = a2;
    register uintptr_t r3 __asm__("a3") = a3;
    register uintptr_t r4 __asm__("a4") = a4;
    register uintptr_t base __asm__("s11") = s11;
    register uintptr_t to __asm__("t1") = fn;
    __asm__ volatile ("jalr ra, 0(t1)"
                      : "+r"(r0), "+r"(r1), "+r"(r2), "+r"(r3), "+r"(r4), "+r"(to)
                      : "r"(base)
                      : "ra", "t0", "t2", "t3", "t4", "t5", "t6", "a5", "a6", "a7", "memory");
    return (int)r0;
}
#endif

#endif // MOY_XIP_H
