"""Check that no ROM file makes a module read or write outside its memory.

    python3 experiments/retro_go/check_bad.py [gbc nes sms pce gba gen snes ps1 ...]
        [--only NAME] [--updates N] [--seed WORD] [--keep DIR]

Builds each system's module for this machine with no console (port/bad_check.c)
under the address sanitizer and opens the files people have in a Roms folder:
cut short, too long, all zeros, noise, a good header over noise, a header that
says more than the file holds. It makes every one of them itself, from
save_roms.py's ROMs and a seed, the same one but for `--seed`. A file must play
or be refused with a line on the screen: a read or a write outside the module's
memory, a crash, an abort or a frame that never ends fails the check.
"""

import argparse
import os
import random
import re
import struct
import subprocess
import sys
import tempfile
import zlib
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402
import save_roms  # noqa: E402

SYSTEMS = ("gbc", "nes", "sms", "pce", "gba", "gen", "snes", "ps1", "snes-paged", "gba-paged")
PAGED = {"snes-paged": "-DFAUST_PAGED", "gba-paged": "-DROM_BUFFER_SIZE=1"}     # as an ESP32-S3 holds a cartridge
JOBS = 4
SANITIZE = ["-fsanitize=address,bounds", "-fno-sanitize-recover=bounds", "-fno-omit-frame-pointer"]
WRAP = "-Wl,--wrap=open,--wrap=read,--wrap=lseek,--wrap=close,--wrap=time,--wrap=malloc,--wrap=calloc"
KB = 1024


def parts(system):
    """The files a system's module compiles, and their flags."""
    if system in PAGED:
        sources, flags = parts(system.split("-")[0])
        return sources, [*flags, PAGED[system]]
    if system == "gba":
        return build.gba_sources("host"), build.gba_flags("host")
    if system == "gen":
        return build.gen_sources("host"), build.gen_flags("host")
    if system == "snes":
        return build.snes_sources("host"), build.snes_flags("host")
    if system == "ps1":
        return build.ps1_sources("host"), build.ps1_flags("host")
    return build.sources(system, "host"), build.flags(system)


def compile_all(system, out):
    """The program at out/<system>."""
    sources, flags = parts(system)
    # The Super Nintendo's C++ runtime (port/faust/rt.c) is this machine's here.
    sources = [s for s in sources if os.path.basename(s) != "rt.c"]
    folder = os.path.join(out, system + ".o")
    os.makedirs(folder)
    cc, cxx = os.environ.get("CC", "cc"), os.environ.get("CXX", "c++")

    def one(job):
        i, src = job
        obj = os.path.join(folder, "%d.o" % i)
        own = src.endswith("bad_check.c")
        cmd = [cxx] if src.endswith((".cc", ".cpp")) else [cc]
        cmd += [] if own else flags
        cmd += ["-O1", "-g1", *SANITIZE, "-I" + os.path.join(build.ROOT, "sdk", "include"), "-c", src, "-o", obj]
        return subprocess.call(cmd), obj

    with ThreadPoolExecutor(JOBS) as pool:
        done = list(pool.map(one, enumerate([*sources, os.path.join(build.PORT, "bad_check.c")])))
    if any(code for code, _ in done):
        sys.exit("check_bad.py: the %s module did not compile" % system)
    exe = os.path.join(out, system)
    wrap = "-Wl,--wrap=malloc,--wrap=calloc" if system == "gen" else WRAP
    subprocess.check_call([cxx, *SANITIZE, "-o", exe, *(obj for _, obj in done), "-pthread", wrap, "-lm"])
    return exe


def noise(rng, n):
    return rng.randbytes(n)


def pce():
    """A PC Engine cartridge of one bank, whose program puts every bank there
    is at $4000 in turn and reads its first and last byte."""
    rom = bytearray(8 * KB)
    code = bytes([0x78, 0xD4, 0xD8, 0xA2, 0xFF, 0x9A,           # sei; csh; cld; ldx #$FF; txs
                  0xA9, 0xFF, 0x53, 0x01, 0xA9, 0xF8, 0x53, 0x02,   # lda #$FF; tam #1; lda #$F8; tam #2
                  0x8A, 0x53, 0x04,                             # txa; tam #4
                  0xAD, 0x00, 0x40, 0xAD, 0xFF, 0x5F,           # lda $4000; lda $5FFF
                  0xE8, 0x80, 0xF4, 0x40])                      # inx; bra -12; rti
    rom[:len(code)] = code
    rom[0x1FF6:0x2000] = struct.pack("<5H", *[0xE000 + len(code) - 1] * 4, 0xE000)
    return bytes(rom)


GOOD = {"gbc": ("gb", save_roms.gb), "nes": ("nes", save_roms.nes), "sms": ("sms", save_roms.sms),
        "pce": ("pce", pce), "gba": ("gba", lambda: save_roms.gba(False)), "gen": ("md", save_roms.md),
        "snes": ("sfc", save_roms.sfc), "ps1": ("iso", save_roms.ps1)}
# Where the header is, and the most a cartridge of the system holds.
HEAD = {"gbc": (0x100, 0x150), "nes": (0, 16), "sms": (0x7FF0, 0x8000), "pce": (0x1FF6, 0x2000), "gba": (0, 0xC0),
        "gen": (0x100, 0x200), "snes": (0x7FC0, 0x8000), "ps1": (16 * 2048, 18 * 2048 + 256)}
MOST = {"gbc": 8192 * KB, "nes": 2048 * KB, "sms": 4096 * KB, "pce": 8192 * KB, "gba": 32768 * KB,
        "gen": 8192 * KB, "snes": 8192 * KB, "ps1": 64 * KB}


def files(system, seed="moybyte"):
    """(what it is, its extension, its bytes) of every file the system is given."""
    ext, make = GOOD[system]
    good, rng = make(), random.Random(seed + " " + system)
    a, b = HEAD[system]
    yield "good", ext, good
    yield "empty", ext, b""
    for n in (1, 15, 16, 100, 511, 512, 513, a, b, len(good) // 2, len(good) - 1):
        yield "cut to %d" % n, ext, good[:n]
    for n in (1, 512, 1000):
        yield "%d more" % n, ext, good + noise(rng, n)
        yield "%d before" % n, ext, noise(rng, n) + good
    for times in (3, 5, 11, 31):
        yield "%d times over" % times, ext, good * times
    yield "over and over", ext, (good * (MOST[system] // len(good) + 2))[:MOST[system] + 512]
    for n in (100, 8 * KB, 16 * KB, 33 * KB, 128 * KB, 1000 * KB, 1024 * KB + 512):
        yield "%d zeros" % n, ext, bytes(n)
        yield "%d of $FF" % n, ext, b"\xff" * n
        yield "%d of noise" % n, ext, noise(rng, n)
    for i, n in enumerate((len(good), 40 * KB, 100 * KB, 384 * KB, 600 * KB, 1024 * KB)):
        # A header that holds, over a body that does not.
        body = bytearray(noise(rng, max(n, b)))
        body[a:b] = good[a:b]
        yield "noise under a good header %d" % i, ext, bytes(body)
    for i in range(24):
        # ...and one that says what is not so.
        rom = bytearray(good)
        for _ in range(rng.choice((1, 2, 4, b - a))):
            rom[rng.randrange(a, min(b, len(rom)))] = rng.randrange(256)
        yield "a wrong header %d" % i, ext, bytes(rom)
    for i in range(8):
        poke = POKE[system](rng)
        yield "poker %d" % i, ext, b"NES\x1a" + bytes([2, 1]) + bytes(10) + poke * 5 if system == "nes" else \
            poke * (1 if system == "ps1" else rng.choice((1, 3, 8, 24)))
    yield from OWN.get(system, lambda good, rng: ())(good, rng)


def own_nes(good, rng):
    body = noise(rng, 8 * 16 * KB) + noise(rng, 8 * 8 * KB)
    for prg, chr_ in ((0, 0), (0, 1), (255, 0), (1, 255), (255, 255), (3, 5), (8, 8)):
        yield "%d and %d banks said" % (prg, chr_), "nes", b"NES\x1a" + bytes([prg, chr_]) + bytes(10) + body
    poke = poke_nes(rng)
    for mapper in range(256):
        for prg, chr_ in ((8, 8), (3, 0), (1, 3)):
            yield "mapper %d, %d and %d banks" % (mapper, prg, chr_), "nes", \
                b"NES\x1a" + bytes([prg, chr_, mapper << 4 & 0xF0 | rng.randrange(16), mapper & 0xF0]) + bytes(8) \
                + poke * 2 * prg + body[:8 * KB * chr_]
    for magic in (b"FDS\x1a", b"\x01*NINTENDO-HVC*", b"NESM\x1a\x01", b"UNIF"):
        for n in (16, 128, 0x80 + 100, 65500, 65516, 131000):
            yield "%r and %d of noise" % (magic, n), "nes", magic + noise(rng, n)


def own_gbc(good, rng):
    for kind in range(256):
        rom = bytearray(poke_gbc(rng) * rng.choice((2, 4, 7, 32)))
        rom[0x143] = rng.choice((0, 0x80, 0xC0))
        rom[0x147:0x14A] = bytes([kind, rng.randrange(10), rng.randrange(8)])
        yield "cartridge %02X" % kind, "gb", bytes(rom)


def own_sms(good, rng):
    for name, ext, rom in list(files_of("sms", good, rng)):
        yield name, "gg", rom


def files_of(system, good, rng):
    for n in (0, 100, 16 * KB, 33 * KB, 128 * KB, 520 * KB):
        yield "GG: %d of noise" % n, "gg", noise(rng, n)
        yield "GG: %d zeros" % n, "gg", bytes(n)
    yield "GG: good", "gg", good
    for i in range(4):
        yield "GG: poker %d" % i, "gg", poke_sms(rng) * rng.choice((1, 3, 8, 24))


def own_pce(good, rng):
    for banks in (*range(2, 12), 24, 47, 48, 49, 65, 97, 127, 129, 191, 192, 193, 300, 513):
        for head in (b"", bytes(512)):
            yield "%d banks%s" % (banks, " and a header" if head else ""), "pce", head + good * banks


# THE POKERS. A cartridge of noise mostly stops at its first bad instruction.
# These do not: each is a program that goes on for ever, taking bytes of a
# noise beside it and writing them all over the console's memory and its
# chips, the cartridge's own among them, and reading there. No game does that,
# and any bad file may.

class Code:
    """A program put together a few bytes at a time, its jumps by name."""

    def __init__(self, org):
        self.org, self.out, self.at, self.jumps = org, bytearray(), {}, []

    def __call__(self, *what):
        """Bytes; and a name, its address's two; or a name after "-", the byte
        that goes there from the next."""
        for w in what:
            if isinstance(w, str):
                self.jumps.append((len(self.out), w))
                self.out += bytes(1 if w[0] == "-" else 2)
            else:
                self.out.append(w)
        return self

    def here(self, name):
        self.at[name] = len(self.out)

    def done(self):
        for at, name in self.jumps:
            if name[0] == "-":
                self.out[at] = save_roms.rel(at + 1, self.at[name[1:]])
            else:
                self.out[at:at + 2] = struct.pack("<H", self.org + self.at[name])
        return bytes(self.out)


def next_6502(c, first, end):
    """The next byte of the noise in A, X and Y spent: its pointer at 0."""
    c.here("next")
    c(0xA0, 0, 0xB1, 0, 0xE6, 0, 0xD0, "-end", 0xE6, 1)         # ldy #0; lda (0),y; inc 0; bne end; inc 1
    c(0xA6, 1, 0xE0, end, 0xD0, "-end", 0xA2, first, 0x86, 1)   # ldx 1; cpx #end; bne end; ldx #first; stx 1
    c.here("end")
    c(0x60)


def poke_pce(rng):
    c = Code(0xFC00)
    c(0x78, 0xD4, 0xD8, 0xA2, 0xFF, 0x9A)                       # sei; csh; cld; ldx #$FF; txs
    c(0xA9, 0xFF, 0x53, 1, 0xA9, 0xF8, 0x53, 2)                 # lda #$FF; tam #1; lda #$F8; tam #2
    c(0xA9, 0, 0x85, 0, 0xA9, 0xE0, 0x85, 1)                    # the noise's pointer
    c.here("loop")
    c(0x20, "next", 0x85, 4, 0x20, "next", 0x85, 5, 0x29, 0xE0, 0xC9, 0x20, 0xF0, "-ram")
    c(0x20, "next", 0x91, 4, 0xB1, 4)                           # sta (4),y; lda (4),y
    c.here("ram")
    for page in (0x04, 0x08, 0x10, 0x20, 0x40):
        c(0x20, "next", 0x53, page)                             # tam #page
    for at in (0, 2, 3, *range(0x402, 0x406), *range(0x800, 0x80A), 0xC00, 0xC01, 0x1000, 0x1402):
        c(0x20, "next", 0x8D, at & 0xFF, at >> 8)               # sta at
    c(0x20, "next", 0x85, 6, 0xA5, 6, 0x4C, "loop")
    next_6502(c, 0xE0, 0xFC)
    c.here("rti")
    c(0x40)
    bank = bytearray(noise(rng, 8 * KB))
    code = c.done()
    bank[0x1C00:0x1C00 + len(code)] = code
    bank[0x1FF6:] = struct.pack("<5H", *[c.org + c.at["rti"]] * 4, c.org)
    return bytes(bank)


def poke_nes(rng):
    """8 KB that go wherever a mapper puts them."""
    c = Code(0xFC00)
    c(0x78, 0xD8, 0xA2, 0xFF, 0x9A)                             # sei; cld; ldx #$FF; txs
    c(0xA9, 0, 0x85, 0, 0xA9, 0xE0, 0x85, 1)
    c.here("loop")
    for low in (0x20, 0x60, 0x80, 0x80):                        # an address of $2000, $6000 or $8000 up
        c(0x20, "next", 0x85, 4, 0x20, "next", 0x09, low, 0x85, 5)
        c(0x20, "next", 0x91, 4, 0xB1, 4)                       # sta (4),y; lda (4),y
    c(0x20, "next", 0x29, 0x7F, 0x8D, 0, 0x20)                  # sta $2000: no NMI
    c(0xA9, 0x1E, 0x8D, 1, 0x20, 0x4C, "loop")                  # lda #$1E; sta $2001: the picture on
    next_6502(c, 0xE0, 0xFC)
    c.here("rti")
    c(0x40)
    bank = bytearray(noise(rng, 8 * KB))
    code = c.done()
    bank[0x1C00:0x1C00 + len(code)] = code
    bank[0x1FFA:] = struct.pack("<3H", c.org + c.at["rti"], c.org, c.org + c.at["rti"])
    return bytes(bank)


def next_z80(c):
    c.here("next")                              # ld a,(de); inc de; bit 6,d; ret z; ld d,$10; ret
    c(0x1A, 0x13, 0xCB, 0x72, 0xC8, 0x16, 0x10, 0xC9)


def poke_gbc(rng):
    c = Code(0x150)
    c(0xF3, 0x31, 0xFE, 0xFF, 0x11, 0, 0x10)                    # di; ld sp,$FFFE; ld de,$1000
    c.here("loop")
    c(0xCD, "next", 0x6F, 0xCD, "next", 0x67)                   # call next; ld l,a; call next; ld h,a
    c(0x3C, 0x20, "-poke", 0xCB, 0xBD)                          # inc a; jr nz,poke; res 7,l: not the stack
    c.here("poke")
    c(0xCD, "next", 0x77, 0x7E)                                 # call next; ld (hl),a; ld a,(hl)
    c(0xCD, "next", 0x6F, 0xCD, "next", 0xE6, 0x7F, 0x67, 0xCD, "next", 0x77)   # and one to the cartridge
    c(0xCD, "next", 0xF6, 0x80, 0xE0, 0x40, 0x18, "-loop")      # the screen on; jr loop
    next_z80(c)
    rom = bytearray(noise(rng, 16 * KB))
    rom[0:0x150] = save_roms.gb()[0:0x150]
    code = c.done()
    rom[0x150:0x150 + len(code)] = code
    return bytes(rom)


def poke_sms(rng):
    """16 KB that go wherever a mapper puts them."""
    c = Code(0)
    c(0xF3, 0xED, 0x56, 0x31, 0, 0xD0, 0x11, 0, 0x10)           # di; im 1; ld sp,$D000; ld de,$1000
    c.here("loop")
    c(0xCD, "next", 0x6F, 0xCD, "next", 0x67, 0xFE, 0xC0, 0x38, "-poke")    # hl; cp $C0; jr c,poke
    c(0x26, 0xFF, 0x7D, 0xF6, 0xF8, 0x6F)                       # ld h,$FF; ld a,l; or $F8; ld l,a: the mapper's
    c.here("poke")
    c(0xCD, "next", 0x77, 0x7E)
    c(0xCD, "next", 0x4F, 0xCD, "next", 0xED, 0x79, 0xED, 0x78)     # ld c,a; call next; out (c),a; in a,(c)
    c(0xCD, "next", 0xD3, 0xBF, 0xCD, "next", 0xE6, 0x0F, 0xF6, 0x80, 0xD3, 0xBF)   # a register of the VDP's
    c(0x3E, 0x60, 0xD3, 0xBF, 0x3E, 0x81, 0xD3, 0xBF)           # the picture on
    c(0xCD, "next", 0xD3, 0xBE, 0xC3, "loop")
    next_z80(c)
    rom = bytearray(noise(rng, 16 * KB))
    code = c.done()
    rom[:len(code)] = code
    return bytes(rom)


def poke_gba(rng):
    base = 0x08000000
    code = [0xE59F0000 | 0, 0xEA000000, base + 0x1000]          # ldr r0,[pc]; b +0; the noise
    code += [0xE1A06000, 0xE2807A0F, 0xE3A08301, 0xE321F0DF]    # r6 its start, r7 its end; r8 #$04000000; no interrupt
    loop = len(code)
    for bits in (0xFD, 0xFE, 0xFD, 0xFE):                       # a half word to the chips, but none to $300: halt
        code += [0xE4901004, 0xE1A02821, 0xE3C11C00 | bits, 0xE3C11001, 0xE1A01B01, 0xE0881B21, 0xE1C120B0]
    for poke in (0xE5812000, 0xE1C120B0, 0xE5C12000, 0xE5912000):   # str, strh, strb, ldr r2,[r1]
        code += [0xE4901004, 0xE4902004, 0xE3C1120F, poke]      # ldr r1 and r2,[r0],#4; bic r1,#$F0000000
    code += [0xE1500007, 0x21A00006]                            # cmp r0,r7; movhs r0,r6
    code.append(0xEA000000 | (loop - len(code) - 2) & 0xFFFFFF)
    rom = bytearray(noise(rng, 0x11000))
    rom[0:0x400] = save_roms.gba(False)
    rom[0xC0:0xC0 + 4 * len(code)] = struct.pack("<%dI" % len(code), *code)
    return bytes(rom)


def poke_gen(rng):
    code = [0x46FC, 0x2700, 0x43F9, 0, 0x1000]                  # move #$2700,sr; lea $1000.l,a1
    loop = len(code)
    code += [0x2019, 0x0280, 0x00FF, 0xFFFE, 0x2040, 0x3099, 0x3210]    # d0: an address; a0; move.w (a1)+,(a0); (a0),d1
    code += [0x2019, 0x0280, 0, 0x1F, 0x0680, 0x00A1, 0x1100, 0x0200, 0x00FE, 0x2040, 0x3099]   # the Z80's bus
    code += [0x3019, 0x0240, 0x1FFF, 0x0040, 0x8000, 0x33C0, 0x00C0, 0x0004]    # a register of the VDP's
    code += [0x33FC, 0x8174, 0x00C0, 0x0004]                    # the picture and DMA on
    code += [0x23D9, 0x00C0, 0x0004, 0x33D9, 0x00C0, 0]         # a command of its; a word of data
    code += [0xB3FC, 0, 0xF000, 0x6500, 0]                      # cmpa.l #$F000,a1; bcs.w loop
    code[-1] = 2 * (loop - len(code) + 1) & 0xFFFF
    code += [0x43F9, 0, 0x1000, 0x6000, 0]                      # lea $1000.l,a1; bra.w loop
    code[-1] = 2 * (loop - len(code) + 1) & 0xFFFF
    rom = bytearray(noise(rng, 64 * KB))
    rom[0:0x200] = save_roms.md()[0:0x200]
    rom[0x200:0x200 + 2 * len(code)] = struct.pack(">%dH" % len(code), *code)
    return bytes(rom)


def poke_snes(rng):
    c = Code(0x8000)
    c(0x78, 0x18, 0xFB, 0xC2, 0x30, 0xA2, 0, 0)                 # sei; clc; xce; rep #$30; ldx #0
    c.here("loop")

    def word():
        c(0xBD, 0, 0x90, 0xE8, 0xE8)                            # lda $9000,x; inx; inx
    for at in (0x10, 0x11):
        word()
        c(0x85, at)                                             # sta at: a long address
    word()
    c(0x87, 0x10, 0xA7, 0x10)                                   # sta [$10]; lda [$10]
    for page, mask in ((0x21, 0xFF), (0x21, 0x3F), (0x42, 0x1FF), (0x43, 0x7F)):
        word()
        c(0x29, mask & 0xFF, mask >> 8, 0xA8)                   # and #mask; tay
        word()
        c(0x99, 0, page)                                        # sta page*256,y
    c(0xE2, 0x20, 0xA9, 0x0F, 0x8D, 0, 0x21, 0xC2, 0x20)        # the screen on: sta $2100
    c(0xE0, 0, 0x60, 0x90, "-more", 0xA2, 0, 0)                 # cpx #$6000; bcc more; ldx #0
    c.here("more")
    c(0x4C, "loop")
    rom = bytearray(noise(rng, 32 * KB))
    code = c.done()
    rom[:len(code)] = code
    rom[0xFF0] = 0x40                                           # rti
    rom[0x7FC0:0x8000] = save_roms.sfc()[0x7FC0:0x8000]
    rom[0x7FE0:0x7FFC] = struct.pack("<14H", *[0x8FF0] * 14)
    rom[0x7FFC:0x8000] = struct.pack("<2H", 0x8000, 0x8FF0)
    return bytes(rom)


def poke_ps1(rng):
    code = [0x3C080001 | rng.randrange(0xFFFF), 0x3C0941C6, 0x35294E6D]     # t0 the noise, t1 what makes more
    loop = len(code)

    def word(rd):
        code.extend([0x01090019, 0x00004012, 0x25083039, 0x00080000 | rd << 11 | 0x02 | 8 << 6])
        #           multu t0,t1; mflo t0; addiu t0,12345; srl rd,t0,8
    for mask, base in ((0xFFC, 0x1F80), (0xFFC, 0x1F80), (0xF0, 0x1F80), (None, 0x8002)):
        word(10)
        word(11)
        code.append(0x314A0000 | mask if mask else 0x3C0C001F)  # andi t2,t2,mask; or lui t4,$1F
        if mask is None:
            code += [0x358CFFFC, 0x014C5024]                    # ori t4,$FFFC; and t2,t2,t4
        code += [0x3C0C0000 | base] + ([0x358C1000] if mask else [])        # lui t4,base; ori t4,$1000
        code += [0x018A5025, 0xAD4B0000, 0x8D4C0000]            # or t2,t4,t2; sw t3,(t2); lw t4,(t2)
    for at in (0x1810, 0x1814, 0x1810, 0x1810):
        word(11)
        code += [0x000B5A00, 0x3C0C1F80, 0xAD8B0000 | at]       # sll t3,8; lui t4,$1F80; sw t3,at(t4)
    code += [0x1000FFFF & 0xFFFF0000 | (loop - len(code) - 1) & 0xFFFF, 0]
    disc = bytearray(save_roms.ps1())
    disc[22 * 2048:22 * 2048 + 4 * len(code)] = struct.pack("<%dI" % len(code), *code)
    return bytes(disc)


POKE = {"gbc": poke_gbc, "nes": poke_nes, "sms": poke_sms, "pce": poke_pce, "gba": poke_gba, "gen": poke_gen,
        "snes": poke_snes, "ps1": poke_ps1}


def own_ps1(good, rng):
    # A disc as raw sectors, under the sheet that names it, and the sheets
    # people have: another disc's, none's, one cut short, one of noise.
    raw = b"".join(b"\0" + b"\xff" * 10 + b"\0" + bytes((i // 4500 % 60, 2 + i // 75 % 60, i % 75, 2)) + bytes(8)
                   + good[at:at + 2048] + bytes(280) for i, at in enumerate(range(0, len(good), 2048)))
    sheet = b'FILE "t.bin" BINARY\r\n  TRACK 01 MODE2/2352\r\n    INDEX 01 00:00:00\r\n'
    more = b"".join(b"  TRACK %02d AUDIO\r\n    INDEX 00 %02d:99:99\r\n    INDEX 01 99:99:%02d\r\n" % (i % 100, i % 100, i % 75)
                    for i in range(2, 130))
    toc = b'CD_ROM_XA\nTRACK\nTRACK MODE2_RAW\nDATAFILE "t.bin"\nZERO\nZERO AUDIO\nDATAFILE\nFILE\nSTART\n' \
        + b'TRACK AUDIO\nSILENCE 00:02:00\nSTART 00:02:00\nFILE "t.bin" #99 99:99:99 1\n' * 130
    for name, cue in (("its own", sheet), ("no file", b"TRACK 01 MODE2/2352\r\nINDEX 01 00:00:00\r\n"),
                      ("a file with no name", b"FILE\r\nFILE \r\nFILE \"\r\n" + sheet), ("130 tracks", sheet + more),
                      ("sectors of 1", sheet.replace(b"2352", b"1")), ("sectors of 99999", sheet.replace(b"2352", b"99999")),
                      ("indexes first", b"INDEX 01 00:00:00\r\nPREGAP 1\r\nPOSTGAP :\r\nINDEX 01 :\r\n" + sheet),
                      ("cut", sheet[:30]), ("long lines", sheet.replace(b"t.bin", b"t" * 3000)),
                      ("another disc", sheet.replace(b"t.bin", b"u.bin")), ("noise", noise(rng, 3000)),
                      ("a cdrdao one", toc)):
        for what, data in (("a disc", raw), ("nothing", b""), ("half a disc", raw[:len(raw) // 2 + 100]),
                           ("noise", noise(rng, 100000))):
            yield "sheet: %s over %s" % (name, what), "cue", cue, {"t.bin": data}
    # The other programs' sheets, which the core looks for beside a disc.
    ccd = b"".join(b"[TRACK %d]\nMODE=2\nINDEX 1=%d\n" % (i, i * 999) for i in range(130))
    mds = b"MEDIA DESCRIPTOR".ljust(0x50, b"\0") + struct.pack("<I", 0x58)
    for other, text in (("toc", toc), ("ccd", ccd), ("mds", mds.ljust(0x66, b"\0") + b"\xff" * 500),
                        ("mds", mds.ljust(0x66, b"\0") + b"\5\0" + noise(rng, 900)), ("sub", noise(rng, 5000)),
                        ("sbi", b"SBI\0" + bytes(4) + noise(rng, 5000)), ("toc", noise(rng, 900)), ("mds", noise(rng, 900))):
        yield "beside a disc: %s, %d bytes" % (other, len(text)), "cue", b'FILE "t.bin"\n', {
            "t.bin": raw, "t." + other: text}

    # An EBOOT: its header, the image's table of contents and its index.
    def pbp(tracks, index, body, magic=b"PSISOIMG0000"):
        toc = bytes(10) + bytes([0, 0, 0, 0, 0, 0, 0, tracks, 0, 0]) + bytes([0, 0, 0, 0, 0, 0, 0, 0, 0x20, 0]) \
            + bytes([0x41, 0, 1, 0, 0, 0, 0, 0, 2, 0])
        out = b"\0PBP" + bytes(32) + struct.pack("<I", 0x100)
        out = out.ljust(0x100, b"\0") + magic
        out = (out.ljust(0x100 + 0x800, b"\0") + toc + noise(rng, 1700)).ljust(0x100 + 0x4000, b"\0") + index
        return out.ljust(0x100 + 0x100000, b"\0") + body

    entry = struct.Struct("<II24x")
    blocks, plain = b"", b""
    for at in range(0, len(raw), 16 * 2352):
        deflate = zlib.compressobj(wbits=-15)
        block = deflate.compress(raw[at:at + 16 * 2352]) + deflate.flush()
        plain += entry.pack(len(blocks), len(block))
        blocks += block
    for name, eboot in (
            ("whole", pbp(1, plain, blocks)), ("no tracks", pbp(0, plain, blocks)), ("99 tracks", pbp(0x99, plain, blocks)),
            ("165 tracks", pbp(0xFF, plain, blocks)), ("an index of noise", pbp(1, noise(rng, 0xFC000), blocks)),
            ("a body of noise", pbp(1, b"".join(entry.pack(i * 9000, 9000) for i in range(4)), noise(rng, 36000))),
            ("blocks too long", pbp(1, b"".join(entry.pack(0, 1 << 20 + i) for i in range(9)), blocks)),
            ("several discs", pbp(1, plain, blocks, b"PSTITLEIMG00")), ("no image", pbp(1, plain, blocks, bytes(12))),
            ("cut", pbp(1, plain, blocks)[:0x5000]), ("a header alone", pbp(1, plain, blocks)[:40]), ("noise", noise(rng, 99999))):
        yield "eboot: %s" % name, "pbp", eboot


OWN = {"ps1": own_ps1, "nes": own_nes, "gbc": own_gbc, "sms": own_sms, "pce": own_pce}


def play(exe, updates, keep, name, ext, rom, roms={}):
    """What was wrong with one file's run, `roms` in its Roms folder beside
    it, or None; and what the run said."""
    with tempfile.TemporaryDirectory() as folder:
        os.mkdir(os.path.join(folder, "Roms"))
        for path, data in roms.items():
            with open(os.path.join(folder, "Roms", path), "wb") as f:
                f.write(data)
        with open(os.path.join(folder, "open." + ext), "wb") as f:
            f.write(rom)
        env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0:abort_on_error=0:allocator_may_return_null=1",
                   UBSAN_OPTIONS="print_stacktrace=1")
        try:
            run = subprocess.run([exe, "open." + ext, str(updates)], cwd=folder, env=env, capture_output=True,
                                 timeout=60)
            code, out, err = run.returncode, run.stdout, run.stderr
        except subprocess.TimeoutExpired as e:
            code, out, err = "no end", e.stdout or b"", e.stderr or b""
    out, err = (re.sub(r"\x1b\[\d*m", "", s.decode("latin-1")).strip() for s in (out, err))
    out = out.split("\n")
    if code == 0 and ("played" in out or "one picture" in out or any(s.startswith("says") for s in out)):
        return None, out
    if keep:
        with open(os.path.join(keep, name.replace("/", "_") + "." + ext), "wb") as f:
            f.write(rom)
    what = re.search(r"AddressSanitizer:? .*|(?<=runtime error: )index .*", err)
    at = re.findall(r"#\d+ 0x\w+ in (\S+) \S*?([^/\s]+:\d+)", err)
    said = err.split("\n") + out if what is None else [
        re.sub(r" (on|at|in|\() .*| 0x.*|(?<=index )-?\d+", "", what.group(0))] + ["%s %s" % f for f in at[:5]]
    return "%s, %s" % (code, " < ".join(s.strip() for s in said[-6:])), out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("systems", nargs="*", metavar="SYSTEM", help="of %s" % " ".join(SYSTEMS))
    ap.add_argument("--only", help="the files whose names have this")
    ap.add_argument("--seed", default="moybyte", help="another word makes other noise")
    ap.add_argument("--updates", type=int, default=240)
    ap.add_argument("--keep", metavar="DIR", help="where the files that fail are left")
    ap.add_argument("--built", metavar="DIR", help="the programs' folder, one there played as it is")
    ap.add_argument("--said", action="store_true", help="what each run showed")
    args = ap.parse_args()
    failed = 0
    if args.keep:
        os.makedirs(args.keep, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        out = args.built or tmp
        for system in args.systems or SYSTEMS:
            exe = os.path.join(out, system)
            if not os.path.exists(exe):
                exe = compile_all(system, out)
            todo = [f for f in files(system.split("-")[0], args.seed) if not args.only or args.only in f[0]]
            with ThreadPoolExecutor(JOBS) as pool:
                ran = list(pool.map(lambda f: play(exe, args.updates, args.keep, *f), todo))
            bad = {}
            for f, r in zip(todo, ran):
                if r[0]:
                    bad.setdefault(r[0], []).append(f[0])
            for f, r in zip(todo, ran):
                if args.said and not r[0]:
                    print("    %-32s %s" % (f[0], " | ".join(r[1][-3:])))
            for what, names in bad.items():
                print("  %d, as %s: %s" % (len(names), "; ".join(names[:3]), what))
            n = sum(map(len, bad.values()))
            print("%s: %d of %d files play or are refused" % (system, len(todo) - n, len(todo)), flush=True)
            failed += n
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
