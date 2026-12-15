#!/usr/bin/env python3
# Map (grep -n a name to jump there):
#   XipError          why a module cannot run in place
#   Elf               the sections, symbols and relocations of a linked module
#   writes_s11        the instructions that write s11 (a function borrowing it)
#   calls             the functions a function calls, for the pure-function check
#   pure              whether a function that writes s11 may keep it
#   dynamic_relas     the module's dynamic relocations
#   analyse           a RISC-V module's plan: the auipcs rewritten, the GOT's slots
#   analyse_xtensa    an S3 module's plan: its literal pool's words
#   section           the plan as `.moy.xip`'s bytes
#   make              rewrite a linked module in place (elf_cart's call)
#   plain             a module make refuses, left for a P4 to relocate
#   report            the census, printed
#   main              the census and make commands
"""A module made to run in place from flash (native/moy_elf/moy_xip.h): its
text and rodata stay where the code area wrote them, and its data and bss are
RAM the console allocates at its start. A RISC-V module's code reaches that
RAM through one register, s11, and a table of addresses in RAM (the GOT)
filled at start; an Xtensa (S3) module's through its literal pool, which the
start fills in a page of RAM mapped below its text (AN S3 MODULE below).

    python3 tools/elf_xip.py census linked.elf        # what its text refers to
    python3 tools/elf_xip.py make linked.elf          # rewrite it in place (elf_cart does)

The toolchain cannot make this module by itself: riscv32 GCC has no PIC base
register (no FDPIC, no -msingle-pic-base), and its -fPIC code reaches every
datum and the GOT itself PC-relatively, from the text, which assumes the data
sit at a fixed distance from the code. So the module is compiled -fPIC with
s11 kept from the compiler (-ffixed-s11) and linked with its relocations kept
(-Wl,-q), and this pass rewrites each `auipc rX, %pcrel_hi(T)` whose target T
is not code:

  * T in the writable segment, within 2 KB of its start: `addi rX, s11, d`,
    s11 being that segment's address in RAM;
  * T anywhere else outside the code (rodata, far data, a GOT entry):
    `lw rX, -4(k+1)(s11)`, slot k of the GOT below s11, which the start fills
    with a base B where it lies now: B is T rounded to the nearest 4 KB, and
    each user of the auipc (its %pcrel_lo) gets T - B as its low part, so
    every reference into one 4 KB window shares a slot (Doom's P4 module
    needed 3278 slots, one an auipc's own value, and needs a few hundred).

Each is one 32-bit instruction for one. A reference to code keeps its auipc, which runs at the instruction
bus's address. Rodata goes through the GOT on a C3, at its data-bus address;
a P4 reads its flash at the address it executes it, so there a reference to
rodata keeps its auipc too (`ro_pcrel`, tools/elf_cart.py's CHIPS), which
leaves the GOT's slots to far data: Jet Teapot's module needed 549 slots with
its rodata in the GOT and 312 without. (The C3's I-bus answers byte, halfword
and word loads, read on glass 2026-12-09, so a C3 could spare its slots the
same way.)

What the module carries for its start is `.moy.xip` (moy_xip.h has the
layout): the code's range, the GOT's slots and the writable segment's
pointers, each with the segment its target lies in.

REFUSED (the module then cannot run in place, and elf_cart says which): an
absolute relocation in the code (an object built without -fPIC: the
toolchain's own libm), a TLS one, a dynamic relocation into the code or of
any type but RELATIVE, and a 32-bit one or a PLT slot whose symbol the
module defines (or a 32-bit one of an undefined weak symbol, whose word the
file already holds as its addend), an
instruction that writes s11 (an object built
without -ffixed-s11: the toolchain's qsort, which calls the module's
comparator with s11 its own), more than MAX_SLOTS slots, and an `auipc` the
relocation does not point at.

A PURE FUNCTION MAY BORROW s11. A function that writes s11 is kept when
neither it nor any function it calls, directly and on down, refers to data
(none of their instructions is one this pass rewrites) or calls through a
register: the calling convention makes it give s11 back before it returns,
and nothing between reads it (a trap saves and restores it). The toolchain's
soft double-precision helpers (libgcc's __muldf3 on the P4, which calls
__clzsi2) are such functions.

AN S3 MODULE (Xtensa). Xtensa code reaches every address it does not branch
to through a literal pool: an `l32r` loads a word at most 256 KB below it.
tools/elf_cart.py links an S3 module meant for this pass with every literal
(the PLT's words among them) in one run below its text (its `.lit` output
section, elf_cart.XIP_LD), and its text starting PAYLOAD bytes short of a
4 KB boundary, so the code area can put that start on a 64 KB flash page
(native/moy_store/moy_code.h's MOY_CODE_PAYLOAD). The start maps one 64 KB
page of PSRAM just below the text's first page and fills it with the pool,
each word that names an address moved to where its target lies now (code at
the instruction bus's address, rodata at the data bus's, data in the block);
the text and rodata are never written, so they run from flash as they lie.
Nothing is rewritten: this pass checks that every dynamic relocation is a
literal's or the data's, that the pool lies inside the page below the text,
and that the module has one constructor at most (the toolchain runs `.ctors`
last to first), and writes `.moy.xip` version 2: the pool's range and its
words to move, where version 1 has the GOT's slots. REFUSED: a dynamic
relocation anywhere else in the code segment, or of an undefined symbol; a
pool past LIT_PAGE below the text; a reference into the module's headers,
which the page covers; more constructors.
"""

import argparse
import struct
import sys

MAGIC = b"MOYX"
VERSION = 1                 # a RISC-V module's table: the GOT's slots
VERSION_LIT = 2             # an Xtensa module's: its literal pool's words
SEG_TEXT, SEG_RO, SEG_RW = 0, 1, 2
SEG_NAMES = ("text", "rodata", "data")
MAX_SLOTS = 512             # a 12-bit negative offset from s11
NEAR = 2048                 # an addi's reach from s11
S11 = 27

EM_RISCV = 243
EM_XTENSA = 94
LIT_PAGE = 0x10000          # the PSRAM page below an S3 module's text: one MMU page
PAYLOAD = 256               # a module file's offset in its code area extent (MOY_CODE_PAYLOAD)
PT_LOAD, PT_DYNAMIC = 1, 2
SHT_SYMTAB, SHT_RELA = 2, 4
DT_NULL, DT_RELA, DT_RELASZ, DT_INIT_ARRAY, DT_INIT_ARRAYSZ = 0, 7, 8, 25, 27

R = {
    0: "NONE", 1: "32", 3: "RELATIVE", 5: "JUMP_SLOT",
    6: "TLS_DTPMOD32", 8: "TLS_DTPREL32", 10: "TLS_TPREL32",
    16: "BRANCH", 17: "JAL", 18: "CALL", 19: "CALL_PLT", 20: "GOT_HI20",
    21: "TLS_GOT_HI20", 22: "TLS_GD_HI20", 23: "PCREL_HI20", 24: "PCREL_LO12_I",
    25: "PCREL_LO12_S", 26: "HI20", 27: "LO12_I", 28: "LO12_S", 29: "TPREL_HI20",
    30: "TPREL_LO12_I", 31: "TPREL_LO12_S", 32: "TPREL_ADD", 33: "ADD8", 34: "ADD16",
    35: "ADD32", 36: "ADD64", 37: "SUB8", 38: "SUB16", 39: "SUB32", 40: "SUB64",
    43: "ALIGN", 44: "RVC_BRANCH", 45: "RVC_JUMP", 51: "RELAX", 52: "SUB6",
    53: "SET6", 54: "SET8", 55: "SET16", 56: "SET32", 57: "32_PCREL",
}
# Relocations the code may keep: PC-relative to code, or the low parts and
# assembler bookkeeping that ride on a high part this pass handles.
KEEP = {"BRANCH", "JAL", "CALL", "CALL_PLT", "PCREL_LO12_I", "PCREL_LO12_S", "RELAX", "ALIGN",
        "RVC_BRANCH", "RVC_JUMP", "ADD8", "ADD16", "ADD32", "SUB6", "SUB8", "SUB16", "SUB32",
        "SET6", "SET8", "SET16", "SET32", "32_PCREL", "NONE"}
HI = {"PCREL_HI20", "GOT_HI20"}
PLT_HEAD, PLT_ENTRY = 32, 16       # RISC-V's PLT: the resolver's header, then a stub a symbol
LO = {"PCREL_LO12_I", "PCREL_LO12_S"}


class XipError(Exception):
    pass


class Elf:
    """Just enough of an ELF32 little-endian file: its program headers,
    sections, symbols and relocations."""

    def __init__(self, data):
        self.b = bytearray(data)
        if self.b[:4] != b"\x7fELF" or self.b[4] != 1 or self.b[5] != 1:
            raise XipError("not a 32-bit little-endian ELF")
        (self.type, self.machine, _v, self.entry, phoff, shoff, _fl, _eh, phsz, phn, shsz, shn,
         shstrndx) = struct.unpack_from("<HHIIIIIHHHHHH", self.b, 16)
        self.ph = [struct.unpack_from("<IIIIIIII", self.b, phoff + i * phsz) for i in range(phn)]
        self.sh = [struct.unpack_from("<IIIIIIIIII", self.b, shoff + i * shsz) for i in range(shn)]
        names = self.sh[shstrndx]
        self.names = [self._str(names[4], s[0]) for s in self.sh]

    def _str(self, off, at):
        end = self.b.index(b"\0", off + at)
        return self.b[off + at:end].decode()

    def section(self, name):
        for i, n in enumerate(self.names):
            if n == name:
                return self.sh[i]
        return None

    def loads(self):
        return [p for p in self.ph if p[0] == PT_LOAD]

    def symbols(self, idx, sizes=False):
        """(name, value, section index or, with `sizes`, size, type) of each
        symbol of the table at section `idx`."""
        s = self.sh[idx]
        strs = self.sh[s[6]]
        out = []
        for i in range(s[5] // 16):
            name, value, size, info, other, shndx = struct.unpack_from("<IIIBBH", self.b, s[4] + i * 16)
            out.append((self._str(strs[4], name) if name else "", value,
                        size if sizes else shndx, info & 0xF))
        return out

    def function_at(self, addr):
        """(name, start, end) of the function `addr` lies in, from the symbol
        table; ("a function", 0, 0) when none holds it."""
        best = ("a function", 0, 0)
        for i, s in enumerate(self.sh):
            if s[1] == SHT_SYMTAB:
                for name, value, size, typ in self.symbols(i, sizes=True):
                    if typ == 2 and value <= addr < value + size and value >= best[1]:
                        best = (name, value, value + size)
        return best

    def relas(self):
        """(section the relocations apply to, [(offset, type, sym, addend)], symbols)"""
        for i, s in enumerate(self.sh):
            if s[1] != SHT_RELA or self.names[i] == ".rela.dyn":
                continue
            syms = self.symbols(s[6])
            rel = [struct.unpack_from("<IIi", self.b, s[4] + k * 12) for k in range(s[5] // 12)]
            yield self.sh[s[7]], self.names[s[7]], [(o, i_ & 0xFF, i_ >> 8, a) for o, i_, a in rel], syms

    def dynamic(self):
        dyn = [p for p in self.ph if p[0] == PT_DYNAMIC]
        out = {}
        if dyn:
            off, n = dyn[0][1], dyn[0][4]
            for k in range(n // 8):
                tag, val = struct.unpack_from("<iI", self.b, off + k * 8)
                if tag == DT_NULL:
                    break
                out[tag] = val
        return out

    def offset_of(self, vaddr):
        for p in self.loads():
            if p[2] <= vaddr < p[2] + p[4]:
                return p[1] + vaddr - p[2]
        raise XipError("vaddr %#x lies in no segment's file bytes" % vaddr)

    def word(self, vaddr):
        return struct.unpack_from("<I", self.b, self.offset_of(vaddr))[0]


def _sext(v, bits):
    return v - (1 << bits) if v & (1 << (bits - 1)) else v


def lo_imm(w, typ):
    """The 12-bit immediate of a %pcrel_lo user `w` (an I- or S-type)."""
    if typ == "PCREL_LO12_S":
        return ((w >> 25) << 5) | ((w >> 7) & 0x1F)
    return w >> 20


def with_lo_imm(w, typ, imm):
    """`w`, a %pcrel_lo user, with its immediate `imm`."""
    imm &= 0xFFF
    if typ == "PCREL_LO12_S":
        return (w & 0x01FFF07F) | ((imm >> 5) << 25) | ((imm & 0x1F) << 7)
    return (w & 0x000FFFFF) | (imm << 20)


def writes_s11(text, base):
    """The addresses in the code `text` (its first byte at `base`) of the
    instructions that write s11, which the module's own code never does."""
    out = []
    i = 0
    while i + 2 <= len(text):
        h = text[i] | text[i + 1] << 8
        if h & 3 != 3:
            q, f3, rd = h & 3, h >> 13, (h >> 7) & 31
            rs2 = (h >> 2) & 31
            w = (q == 1 and f3 in (0, 2, 3)) or (q == 2 and f3 in (0, 2)) or (
                q == 2 and f3 == 4 and rs2 != 0)
            if w and rd == S11:
                out.append(base + i)
            i += 2
            continue
        if i + 4 > len(text):
            break
        w = struct.unpack_from("<I", text, i)[0]
        op, rd, f3 = w & 0x7F, (w >> 7) & 31, (w >> 12) & 7
        # OP-FP writes an integer register only as a compare, a conversion
        # to an integer or a move out of the FPU; a float load never does
        fp_int = op == 0x53 and (w >> 27) in (0x14, 0x18, 0x1C)
        if rd == S11 and (op in (0x37, 0x17, 0x6F, 0x67, 0x03, 0x13, 0x33, 0x2F) or fp_int
                          or (op == 0x73 and f3 != 0)):
            out.append(base + i)
        i += 4
    return out


def calls(text, base, lo, hi):
    """The calls the code `text` (its first byte at `base`) makes between
    `lo` and `hi`: the target of each jal or c.jal that links, None for a
    jalr or c.jalr (a call through a register)."""
    out = []
    i = lo - base
    while i + 2 <= hi - base and i + 2 <= len(text):
        h = text[i] | text[i + 1] << 8
        if h & 3 != 3:
            if h & 3 == 1 and h >> 13 == 1:                 # c.jal
                imm = (((h >> 12) & 1) << 11 | ((h >> 11) & 1) << 4 | ((h >> 9) & 3) << 8
                       | ((h >> 8) & 1) << 10 | ((h >> 7) & 1) << 6 | ((h >> 6) & 1) << 7
                       | ((h >> 3) & 7) << 1 | ((h >> 2) & 1) << 5)
                out.append(base + i + _sext(imm, 12))
            elif (h & 3 == 2 and h >> 13 == 4 and (h >> 12) & 1 and (h >> 2) & 31 == 0
                    and (h >> 7) & 31 != 0):                # c.jalr
                out.append(None)
            i += 2
            continue
        if i + 4 > len(text):
            break
        w = struct.unpack_from("<I", text, i)[0]
        if w & 0x7F == 0x6F and (w >> 7) & 31 in (1, 5):
            imm = ((w >> 31) << 20 | ((w >> 12) & 0xFF) << 12 | ((w >> 20) & 1) << 11
                   | ((w >> 21) & 0x3FF) << 1)
            out.append(base + i + _sext(imm, 21))
        elif w & 0x7F == 0x67 and (w >> 7) & 31 in (1, 5):
            out.append(None)
        i += 4
    return out


def pure(e, text, base, rewritten, at):
    """Whether the function holding `at`, and every function it calls on
    down, refers to no data and calls through no register."""
    seen, todo = set(), [at]
    while todo:
        _name, lo, hi = e.function_at(todo.pop())
        if hi <= lo or any(lo <= o < hi for o in rewritten):
            return False
        if lo in seen:
            continue
        seen.add(lo)
        for to in calls(text, base, lo, hi):
            if to is None:
                return False
            todo.append(to)
    return True


def dynamic_relas(e):
    """[(offset, type, (symbol name, value, section index), addend)] of the
    module's dynamic relocations, .rela.dyn's and .rela.plt's."""
    syms = []
    for i, n in enumerate(e.names):
        if n == ".dynsym":
            syms = [(name, v, shndx) for name, v, shndx, _t in e.symbols(i)]
    out = []
    for name in (".rela.dyn", ".rela.plt"):
        s = e.section(name)
        for k in range((s[5] if s is not None else 0) // 12):
            o, info, a = struct.unpack_from("<IIi", e.b, s[4] + k * 12)
            si = info >> 8
            out.append((o, info & 0xFF, syms[si] if si < len(syms) else ("", 0, 0), a))
    return out


def analyse(data, ro_pcrel=False):
    """The census and the plan for the linked RISC-V module `data` (bytes,
    linked with -Wl,-q): a dict with the counts per relocation type and
    target, the refusals, the rewrites, the slots and the writable segment's
    pointers. `ro_pcrel`: a reference to rodata keeps its auipc (a P4's)."""
    e = Elf(data)
    if e.machine == EM_XTENSA:
        return analyse_xtensa(data)
    if e.machine != EM_RISCV:
        raise XipError("not a RISC-V or Xtensa module")
    loads = e.loads()
    if len(loads) != 2 or loads[0][6] & 2 or not loads[1][6] & 2:
        raise XipError("not one code segment and one writable one (%d loads)" % len(loads))
    rx, rw = loads
    if rx[1] != rx[2] or rx[4] != rx[5]:
        raise XipError("its code segment is not laid at its address in the file")
    text = e.section(".text")
    if text is None:
        raise XipError("no .text")
    t_lo, t_hi = text[3], text[3] + text[5]
    rw_lo, rw_hi = rw[2], rw[2] + rw[5]

    def seg(v):
        if t_lo <= v < t_hi:
            return SEG_TEXT
        if rw_lo <= v <= rw_hi:
            return SEG_RW
        if rx[2] <= v <= rx[2] + rx[5]:
            return SEG_RO
        raise XipError("a reference to %#x, outside the module" % v)

    census, refused = {}, []
    rewrites, slots = [], {}
    users = {}                      # an auipc's address: its %pcrel_lo users' (offset, type)
    for _sec, name, rels, syms in e.relas():
        in_text = name == ".text"
        for off, typ, si, add in rels:
            tname = R.get(typ, str(typ))
            if not in_text:
                # code-to-code differences in .eh_frame and the like; the
                # loaded data's own pointers are the dynamic relocations
                continue
            if tname in HI:
                sym = syms[si]
                if sym[2] == 0 and tname == "PCREL_HI20":
                    # an undefined weak reference PC-relative (a weak one
                    # through the GOT is a GOT load): the link made it an
                    # absolute 0, never an auipc
                    census[(tname, "undef")] = census.get((tname, "undef"), 0) + 1
                    if e.word(off) & 0x7F == 0x17:
                        refused.append("an auipc to the undefined %s at %#x" % (sym[0], off))
                    continue
                target = (sym[1] + add) if tname == "PCREL_HI20" else None
                where = seg(target) if target is not None else SEG_RW
                census[(tname, SEG_NAMES[where])] = census.get((tname, SEG_NAMES[where]), 0) + 1
                if where != SEG_TEXT and not (ro_pcrel and where == SEG_RO):
                    rewrites.append((off, where))
                continue
            census[(tname, "")] = census.get((tname, ""), 0) + 1
            if tname in LO:
                users.setdefault((syms[si][1] + add) & 0xFFFFFFFF, []).append((off, tname))
            if tname not in KEEP:
                refused.append("%s at %#x (%s)" % (tname, off, syms[si][0] or "a section"))

    # THE PLT: a call to a symbol the module defines but may not bind (C++'s
    # operator new) goes through a 16-byte stub the link writes with no
    # relocation, `auipc t3; lw t3, lo(t3)` reading its .got.plt word in the
    # data: each auipc is one more reference into the data, its lw its user.
    # The stubs' header, the lazy resolver's, never runs: every .got.plt word
    # is a data pointer the start fills (JUMP_SLOT, below).
    plt = e.section(".plt")
    if plt is not None:
        for a in range(plt[3] + PLT_HEAD, plt[3] + plt[5], PLT_ENTRY):
            w0, w1 = e.word(a), e.word(a + 4)
            if (w0 & 0xFFF) != 0xE17 or (w1 & 0xFFFFF) != 0xE2E03:
                refused.append("a PLT entry at %#x that is not auipc t3; lw t3" % a)
                continue
            target = (a + (w0 & 0xFFFFF000) + _sext(w1 >> 20, 12)) & 0xFFFFFFFF
            if seg(target) != SEG_RW:
                refused.append("a PLT entry at %#x reading outside the data" % a)
                continue
            census[("PLT", "data")] = census.get(("PLT", "data"), 0) + 1
            rewrites.append((a, SEG_RW))
            users[a] = [(a + 4, "PCREL_LO12_I")]

    dyn = e.dynamic()
    fixups = []
    for o, typ, sym, a in dynamic_relas(e):
        tname = R.get(typ, str(typ))
        census[("dynamic " + tname, "")] = census.get(("dynamic " + tname, ""), 0) + 1
        if tname not in ("RELATIVE", "32", "JUMP_SLOT"):
            refused.append("a dynamic %s relocation at %#x" % (tname, o))
        elif not (rw_lo <= o and o + 4 <= rw_lo + rw[4]):
            refused.append("a relocation in its code at %#x (not position-independent)" % o)
        elif tname != "RELATIVE" and sym[2] == 0 and tname == "32":
            # an undefined weak symbol (a vtable's __cxa_pure_virtual): the
            # relocated module's word is its addend, which the file holds
            if e.word(o) != a & 0xFFFFFFFF:
                refused.append("a 32-bit relocation of the undefined %s at %#x" % (sym[0], o))
        elif tname == "JUMP_SLOT" and sym[2] == 0:
            refused.append("a call through the PLT to the undefined %s" % sym[0])
        else:
            v = (a + (sym[1] if tname != "RELATIVE" else 0)) & 0xFFFFFFFF
            fixups.append((o - rw_lo, v, seg(v)))

    code = bytes(e.b[text[4]:text[4] + text[5]])
    rewritten = [off for off, _w in rewrites]
    borrows = {}
    for at in writes_s11(code, t_lo):
        name, lo, _hi = e.function_at(at)
        if lo not in borrows:
            borrows[lo] = pure(e, code, t_lo, rewritten, at)
        if not borrows[lo]:
            refused.append("%s writes s11 at %#x (built without -ffixed-s11)" % (name, at))

    patched, far = [], []
    for off, where in rewrites:
        w = e.word(off)
        if w & 0x7F != 0x17:
            refused.append("no auipc at %#x where its relocation points" % off)
            continue
        rd = (w >> 7) & 31
        value = (off + (w & 0xFFFFF000)) & 0xFFFFFFFF
        d = _sext((value - rw_lo) & 0xFFFFFFFF, 32)
        if where == SEG_RW and -NEAR <= d < NEAR:
            new = ((d & 0xFFF) << 20) | (S11 << 15) | (0 << 12) | (rd << 7) | 0x13
            patched.append((off, new))
            continue
        # THE WINDOWS: the slot holds a base B, 4 KB-rounded near the target
        # T, and each %pcrel_lo user's low part becomes T - B, so every
        # reference into one 4 KB window of the module shares one slot
        mine = users.get(off, [])
        targets = {(value + _sext(lo_imm(e.word(u), t), 12)) & 0xFFFFFFFF for u, t in mine}
        if len(targets) != 1:
            refused.append("an auipc at %#x whose %%pcrel_lo users name %d targets"
                           % (off, len(targets)))
            continue
        target = targets.pop()
        base = (target + 0x800) & ~0xFFF & 0xFFFFFFFF
        k = slots.setdefault((base, where), len(slots))
        new = (((-4 * (k + 1)) & 0xFFF) << 20) | (S11 << 15) | (2 << 12) | (rd << 7) | 0x03
        patched.append((off, new))
        for u, t in mine:
            patched.append((u, with_lo_imm(e.word(u), t, target - base)))
        far.append((off, [u for u, _t in mine], target, where))
    if len(slots) > MAX_SLOTS:
        refused.append("%d GOT slots, past %d" % (len(slots), MAX_SLOTS))

    inits = (dyn.get(DT_INIT_ARRAY, 0), dyn.get(DT_INIT_ARRAYSZ, 0) // 4)
    if inits[1] and not (rw_lo <= inits[0] and inits[0] + 4 * inits[1] <= rw_hi):
        refused.append("its constructors' table lies outside its data")
    align = max([s[8] for s in e.sh if rw_lo <= s[3] < rw_hi and s[2] & 2] + [4])
    return {"elf": e, "census": census, "refused": refused, "patched": patched, "far": far,
            "slots": sorted(slots, key=slots.get), "fixups": fixups, "text": (t_lo, t_hi),
            "rx": (rx[2], rx[5]), "rw": (rw_lo, rw[4], rw[5], rw[1]), "inits": inits,
            "align": min(align, 16), "entry": e.entry, "near": len(rewrites) - len(far)}


# Xtensa's dynamic relocations (binutils' elf32-xtensa.c).
XT_R = {0: "NONE", 1: "32", 2: "RTLD", 3: "GLOB_DAT", 4: "JMP_SLOT", 5: "RELATIVE", 6: "PLT"}


def analyse_xtensa(data):
    """The plan for the linked S3 module `data` (AN S3 MODULE): its literal
    pool's range and the words of it to move, the writable segment's
    pointers, its constructors and the refusals."""
    e = Elf(data)
    loads = e.loads()
    if len(loads) != 2 or loads[0][6] & 2 or not loads[1][6] & 2:
        raise XipError("not one code segment and one writable one (%d loads)" % len(loads))
    rx, rw = loads
    if rx[1] != 0 or rx[2] != 0 or rx[4] != rx[5]:
        raise XipError("its code segment is not laid at its address in the file")
    text, lit = e.section(".text"), e.section(".lit")
    if text is None or lit is None:
        raise XipError("not linked to run in place (no .lit below its .text)")
    t_lo, t_hi = text[3], text[3] + text[5]
    l_lo, l_hi = lit[3], lit[3] + lit[5]
    rw_lo, rw_hi = rw[2], rw[2] + rw[5]
    refused = []
    if l_hi > t_lo or t_lo - l_lo > LIT_PAGE:
        refused.append("its literal pool %#x..%#x is not inside the page below its text at %#x"
                       % (l_lo, l_hi, t_lo))
    if (t_lo + PAYLOAD) % 0x1000:
        refused.append("its text at %#x does not start %d bytes short of a 4 KB boundary"
                       % (t_lo, PAYLOAD))

    def seg(v):
        if t_lo <= v <= t_hi:
            return SEG_TEXT
        if rw_lo <= v <= rw_hi:
            return SEG_RW
        if t_hi < v <= rx[5]:
            return SEG_RO
        raise XipError("a reference to %#x, outside its text, rodata and data" % v)

    census, lits, fixups = {}, [], []
    for o, typ, sym, a in dynamic_relas(e):
        tname = XT_R.get(typ, str(typ))
        census[("dynamic " + tname, "")] = census.get(("dynamic " + tname, ""), 0) + 1
        in_lit = l_lo <= o and o + 4 <= l_hi
        in_rw = rw_lo <= o and o + 4 <= rw_lo + rw[4]
        if tname in ("NONE", "RTLD") and (in_lit or in_rw or typ == 0):
            continue                        # the dynamic linker's own words, never read
        if not (in_lit or in_rw):
            refused.append("a dynamic %s relocation at %#x, outside its literals and data"
                           % (tname, o))
            continue
        if tname == "RELATIVE":
            v = (e.word(o) + a) & 0xFFFFFFFF
        elif tname in ("GLOB_DAT", "JMP_SLOT", "32") and sym[2] != 0:
            v = (sym[1] + a) & 0xFFFFFFFF
        else:
            refused.append("a dynamic %s relocation of %s at %#x" % (tname, sym[0] or "nothing", o))
            continue
        (lits if in_lit else fixups).append((o - (l_lo if in_lit else rw_lo), v, seg(v)))
    dyn = e.dynamic()
    inits = (dyn.get(DT_INIT_ARRAY, 0), dyn.get(DT_INIT_ARRAYSZ, 0) // 4)
    ctors = e.section(".ctors")
    if not inits[1] and ctors is not None and ctors[5]:
        inits = (ctors[3], ctors[5] // 4)
        if inits[1] > 1:
            refused.append("%d constructors in .ctors, which run last to first" % inits[1])
    if inits[1] and not (rw_lo <= inits[0] and inits[0] + 4 * inits[1] <= rw_hi):
        refused.append("its constructors' table lies outside its data")
    if not t_lo <= e.entry < t_hi:
        refused.append("its entry %#x lies outside its text" % e.entry)
    align = max([s[8] for s in e.sh if rw_lo <= s[3] < rw_hi and s[2] & 2] + [4])
    return {"elf": e, "version": VERSION_LIT, "census": census, "refused": refused,
            "patched": [], "slots": [], "lit": (l_lo, l_hi - l_lo), "lits": sorted(lits),
            "fixups": sorted(fixups), "text": (t_lo, t_hi), "rx": (rx[2], rx[5]),
            "rw": (rw_lo, rw[4], rw[5], rw[1]), "inits": inits, "align": min(align, 16),
            "entry": e.entry, "near": 0}


def section(plan):
    """`.moy.xip`'s bytes for `plan` (moy_xip.h, THE SECTION)."""
    t_lo, t_hi = plan["text"]
    if plan.get("version") == VERSION_LIT:
        head = MAGIC + struct.pack("<IIIIIIIII", VERSION_LIT, t_lo, t_hi, plan["align"],
                                   len(plan["lits"]), len(plan["fixups"]), plan["inits"][1],
                                   plan["lit"][0], plan["lit"][1])
        body = b"".join(struct.pack("<III", o, v, s) for o, v, s in plan["lits"])
        body += b"".join(struct.pack("<III", o, v, s) for o, v, s in plan["fixups"])
        if plan["inits"][1]:
            body += struct.pack("<I", plan["inits"][0] - plan["rw"][0])
        return head + body
    head = MAGIC + struct.pack("<IIIIIII", VERSION, t_lo, t_hi, plan["align"], len(plan["slots"]),
                               len(plan["fixups"]), plan["inits"][1])
    body = b"".join(struct.pack("<II", v, s) for v, s in plan["slots"])
    body += b"".join(struct.pack("<III", o, v, s) for o, v, s in plan["fixups"])
    if plan["inits"][1]:
        body += struct.pack("<I", plan["inits"][0] - plan["rw"][0])
    return head + body


def make(path, objcopy, ro_pcrel=False):
    """Rewrite the linked module at `path` to run in place, and add its
    `.moy.xip`. Returns the plan; raises XipError naming every refusal.
    `ro_pcrel` is analyse()'s."""
    import os
    import subprocess
    import tempfile
    with open(path, "rb") as f:
        plan = analyse(f.read(), ro_pcrel=ro_pcrel)
    if plan["refused"]:
        raise XipError("cannot run in place: " + "; ".join(plan["refused"][:6]))
    e = plan["elf"]
    for off, new in plan["patched"]:
        struct.pack_into("<I", e.b, e.offset_of(off), new)
    with open(path, "wb") as f:
        f.write(e.b)
    fd, blob = tempfile.mkstemp(suffix=".xip")
    with os.fdopen(fd, "wb") as f:
        f.write(section(plan))
    try:
        # the link's kept relocations were this pass's alone
        kept = sorted({name for _s, name, _r, _y in e.relas()})
        p = subprocess.run([objcopy, "--add-section", ".moy.xip=" + blob,
                            "--set-section-flags", ".moy.xip=readonly"]
                           + ["--remove-relocations=" + n for n in kept] + [path],
                           capture_output=True, text=True)
        if p.returncode != 0:
            raise XipError(p.stderr.strip())
    finally:
        os.unlink(blob)
    return plan


def plain(path, objcopy):
    """The linked module at `path` left as an ordinary one, which a P4
    relocates (its link's kept relocations dropped, nothing rewritten): what
    elf_cart makes of a module `make` refuses, where the chip runs both."""
    import subprocess
    with open(path, "rb") as f:
        e = Elf(f.read())
    kept = sorted({name for _s, name, _r, _y in e.relas()})
    if kept:
        p = subprocess.run([objcopy] + ["--remove-relocations=" + n for n in kept] + [path],
                           capture_output=True, text=True)
        if p.returncode != 0:
            raise XipError(p.stderr.strip())


def report(plan):
    lines = ["relocation census of the code (type -> target: count):"]
    for (t, where), n in sorted(plan["census"].items()):
        lines.append("  %-22s %-7s %d" % (t, where, n))
    if plan.get("version") == VERSION_LIT:
        lo, n = plan["rx"]
        _rw, filesz, memsz, _off = plan["rw"]
        lines.append("literal pool: %d B at %#x, %d words moved; %d data pointers"
                     % (plan["lit"][1], plan["lit"][0], len(plan["lits"]), len(plan["fixups"])))
        lines.append("in flash: %d B of code and rodata; in RAM: a %d B page + %d B data + %d B bss"
                     % (n - plan["text"][0], LIT_PAGE, filesz, memsz - filesz))
        lines.extend("REFUSED: " + r for r in plan["refused"])
        return "\n".join(lines)
    lines.append("rewritten: %d auipc (%d to addi s11, %d through %d GOT slots); %d data pointers"
                 % (plan["near"] + len(plan["far"]), plan["near"], len(plan["far"]),
                    len(plan["slots"]), len(plan["fixups"])))
    lo, n = plan["rx"]
    _rw, filesz, memsz, _off = plan["rw"]
    lines.append("in flash: %d B of code and rodata; in RAM: %d B GOT + %d B data + %d B bss"
                 % (n, 4 * len(plan["slots"]), filesz, memsz - filesz))
    for r in plan["refused"]:
        lines.append("REFUSED: " + r)
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("verb", choices=("census", "make"))
    ap.add_argument("elf")
    ap.add_argument("--objcopy", default="riscv32-esp-elf-objcopy")
    a = ap.parse_args(argv)
    try:
        if a.verb == "census":
            with open(a.elf, "rb") as f:
                print(report(analyse(f.read())))
        else:
            print(report(make(a.elf, a.objcopy)))
    except XipError as ex:
        print("elf_xip: %s" % ex, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
