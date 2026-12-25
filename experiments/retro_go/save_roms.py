"""Make the ROMs save_check.py plays: one for each system that keeps a
battery save, a few instructions each, written here byte by byte (no
assembler, nobody else's code or logo).

    python3 experiments/retro_go/save_roms.py [DIR]      (roms/ by default)

Each does the same with its cartridge's save memory: adds one to byte 0 as
it boots and again at every press of the console's A, and adds one to byte 1
for as long as B is held, so a run can make a save that rests and one that
never does. Nothing is drawn.

    save.gb          Game Boy, MBC1 with 8 KB of RAM and a battery
    save-clock.gb    the same on an MBC3 with its clock, whose seconds and
                     minutes as the game starts go to bytes 2 and 3
    save.nes         NES, mapper 0 with its battery bit set, RAM at $6000
    save.sfc         Super Nintendo, a LoROM cartridge with 8 KB of RAM and a battery
    save.sms         Master System, the Sega mapper's RAM at $8000
    save.gba         Game Boy Advance, SRAM (the ROM names SRAM_V113)
    save-flash.gba   the same on 128 KB flash (FLASH1M_V103): the largest save
    save.md          Mega Drive, a cartridge RAM of 16 KB on the whole bus
    save.iso         PlayStation, a disc whose program counts in sector CARD_SECTOR
                     of memory card 1, by the BIOS's calls
"""

import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def rel(at, to):
    """A relative jump's byte, from the instruction ending at `at` to `to`."""
    d = to - at
    assert -128 <= d <= 127
    return d & 0xFF


def gb(clock=False):
    rom = bytearray(0x8000)
    rom[0x100:0x104] = bytes([0x00, 0xC3, 0x50, 0x01])         # nop; jp $0150
    rom[0x134:0x13B] = b"MOYSAVE"
    # MBC1+RAM+BATTERY, or MBC3+TIMER+RAM+BATTERY; 32 KB of ROM, 8 KB of RAM
    rom[0x147], rom[0x148], rom[0x149] = 0x10 if clock else 0x03, 0x00, 0x02
    rom[0x14D] = (-sum(b + 1 for b in rom[0x134:0x14D])) & 0xFF
    c = bytearray([0x3E, 0x0A, 0xEA, 0x00, 0x00])              # ld a,$0A; ld ($0000),a    the RAM on
    if clock:
        c += bytes([
            0xAF, 0xEA, 0x00, 0x60, 0x3C, 0xEA, 0x00, 0x60,     # 0 then 1 to $6000: the clock latched
            0x3E, 0x08, 0xEA, 0x00, 0x40, 0xFA, 0x00, 0xA0, 0x47,   # its seconds to b
            0x3E, 0x09, 0xEA, 0x00, 0x40, 0xFA, 0x00, 0xA0, 0x4F,   # its minutes to c
            0xAF, 0xEA, 0x00, 0x40,                             # RAM bank 0 again
            0x78, 0xEA, 0x02, 0xA0, 0x79, 0xEA, 0x03, 0xA0,     # b to $A002, c to $A003
        ])
    c += bytes([0x21, 0x00, 0xA0, 0x34])                        # ld hl,$A000; inc (hl)
    loop = len(c)
    c += bytes([0x3E, 0x10, 0xE0, 0x00,     # ld a,$10; ldh ($00),a     the buttons' row
                0xF0, 0x00, 0xF0, 0x00,     # ldh a,($00) twice
                0xCB, 0x4F, 0x20, 0x03,     # bit 1,a; jr nz,+3         B up
                0x2C, 0x34, 0x2D,           # inc l; inc (hl); dec l
                0xCB, 0x47, 0x20, 0x00])    # bit 0,a; jr nz,loop       A up
    c[-1] = rel(len(c), loop)
    c += bytes([0x34])                      # inc (hl)
    held = len(c)
    c += bytes([0xF0, 0x00, 0xCB, 0x47, 0x28, 0x00])           # ldh a,($00); bit 0,a; jr z,held
    c[-1] = rel(len(c), held)
    c += bytes([0x18, 0x00])                # jr loop
    c[-1] = rel(len(c), loop)
    rom[0x150:0x150 + len(c)] = c
    return bytes(rom)


def gb_big():
    """Not a save's: a Game Boy cartridge of 4 MB (MBC5), whose program reads
    each of its 256 banks, over and over, and greys the white screen once all
    of them answered with their own number (room_check.py)."""
    rom = bytearray(0x4000 * 256)
    rom[0x100:0x104] = bytes([0x00, 0xC3, 0x50, 0x01])         # nop; jp $0150
    rom[0x134:0x13A] = b"MOYBIG"
    rom[0x147], rom[0x148] = 0x19, 0x07                         # MBC5; 4 MB
    rom[0x14D] = (-sum(b + 1 for b in rom[0x134:0x14D])) & 0xFF
    for bank in range(1, 256):
        rom[bank * 0x4000] = bank
    rom[0x150:0x150 + 23] = bytes([
        0xAF, 0xE0, 0x47, 0x47,                 # xor a; ldh ($47),a; ld b,a    all white, bank 0
        0x78, 0xEA, 0x00, 0x20,                 # ld a,b; ld ($2000),a
        0xFA, 0x00, 0x40, 0xB8, 0x20, 0x09,     # ld a,($4000); cp b; jr nz,+9   another bank's: stop
        0x04, 0x20, 0xF3,                       # inc b; jr nz,-13
        0x3E, 0x55, 0xE0, 0x47, 0x18, 0xED])    # ld a,$55; ldh ($47),a; jr -19
    rom[0x167:0x169] = bytes([0x18, 0xFE])      # jr itself
    return bytes(rom)


def nes():
    org = 0xC000
    c = bytearray([0x78, 0xD8, 0xA2, 0xFF, 0x9A,               # sei; cld; ldx #$FF; txs
                   0xEE, 0x00, 0x60])                           # inc $6000
    strobe = bytes([0xA9, 0x01, 0x8D, 0x16, 0x40,              # lda #1; sta $4016
                    0xA9, 0x00, 0x8D, 0x16, 0x40])             # lda #0; sta $4016
    read = bytes([0xAD, 0x16, 0x40, 0x29, 0x01])               # lda $4016; and #1
    loop = len(c)
    c += strobe + read + bytes([0xAA])      # A's bit; tax
    c += read + bytes([0xF0, 0x03,          # B's bit; beq +3
                       0xEE, 0x01, 0x60,    # inc $6001
                       0x8A, 0xF0, 0x00])   # txa; beq loop
    c[-1] = rel(len(c), loop)
    c += bytes([0xEE, 0x00, 0x60])          # inc $6000
    held = len(c)
    c += strobe + read + bytes([0xD0, 0x00])                   # bne held
    c[-1] = rel(len(c), held)
    c += bytes([0x4C]) + struct.pack("<H", org + loop)         # jmp loop
    rti = org + len(c)
    c += bytes([0x40])
    prg = bytearray(0x4000)
    prg[:len(c)] = c
    prg[0x3FFA:0x4000] = struct.pack("<HHH", rti, org, rti)
    head = b"NES\x1a" + bytes([1, 0, 0x02, 0]) + bytes(8)      # one PRG bank, CHR RAM, a battery
    return head + bytes(prg)


def sfc():
    org = 0x8000
    c = bytearray([0x78, 0xD8, 0xA2, 0xFF, 0x9A,               # sei; cld; ldx #$FF; txs
                   0xA9, 0x01, 0x8D, 0x00, 0x42])               # lda #1; sta $4200     the pads read each frame

    def bump(at):                           # lda $70:at; inc a; sta $70:at
        return bytes([0xAF, at, 0x00, 0x70, 0x1A, 0x8F, at, 0x00, 0x70])

    # The vertical blank waited in and out of, past the pads' read.
    turn = bytes([0xAD, 0x12, 0x42, 0x10, 0xFB, 0xAD, 0x12, 0x42, 0x30, 0xFB])
    c += bump(0)
    loop = len(c)
    c += turn + bytes([0xAD, 0x19, 0x42, 0x10, 0x09]) + bump(1)     # lda $4219; bpl +9      B up
    c += bytes([0xAD, 0x18, 0x42, 0x10, 0x00])                      # lda $4218; bpl loop    A up
    c[-1] = rel(len(c), loop)
    c += bump(0)
    held = len(c)
    c += turn + bytes([0xAD, 0x18, 0x42, 0x30, 0x00])               # lda $4218; bmi held
    c[-1] = rel(len(c), held)
    c += bytes([0x4C]) + struct.pack("<H", org + loop)              # jmp loop
    rti = org + len(c)
    c += bytes([0x40])
    rom = bytearray(0x8000)
    rom[:len(c)] = c
    rom[0x7FC0:0x7FDA] = b"MOYSAVE".ljust(21) + bytes([0x20, 0x02, 0x05, 0x03, 0x01])   # 32 KB, 8 KB of RAM
    rom[0x7FE0:0x8000] = struct.pack("<16H", *[rti] * 14, org, rti)
    rom[0x7FDC:0x7FE0] = b"\xFF\xFF\0\0"
    n = sum(rom) & 0xFFFF
    rom[0x7FDC:0x7FE0] = struct.pack("<HH", n ^ 0xFFFF, n)
    return bytes(rom)


def sfc_big():
    """Not a save's: a Super Nintendo cartridge of 4 MB, whose program reads
    each of its 512 pages of 8 KB, over and over, greys the screen once all of
    them answered with their own number and blacks it once one does not
    (room_check.py)."""
    rom = bytearray(sfc() + bytes(0x8000 * 127))
    code = bytes([
        0x78, 0xD8, 0xA2, 0xFF, 0x9A, 0x64, 0x14,               # sei; cld; ldx #$FF; txs; stz $14
        0xA9, 0x80, 0x8D, 0x00, 0x21, 0x9C, 0x2C, 0x21,         # lda #$80; sta $2100; stz $212C   no layers
        0xA9, 0xF0, 0x85, 0x10,                                 # lda #$F0; sta $10
        # each bank, $80 up
        0xA9, 0x80, 0x85, 0x12,                                 # lda #$80; sta $12
        0xA9, 0x8F, 0x85, 0x11, 0xA5, 0x12, 0x29, 0x7F, 0x85, 0x13,     # lda #$8F; sta $11; lda $12; and #$7F; sta $13
        # each of its four pages: at $8FF0, $AFF0, $CFF0, $EFF0
        0xA7, 0x10, 0xC5, 0x13, 0xD0, 0x2E,                     # lda [$10]; cmp $13; bne bad
        0xA5, 0x13, 0x18, 0x69, 0x40, 0x85, 0x13,               # lda $13; clc; adc #$40; sta $13
        0xA5, 0x11, 0x18, 0x69, 0x20, 0x85, 0x11, 0x90, 0xEA,   # lda $11; clc; adc #$20; sta $11; bcc the page
        0xE6, 0x12, 0xD0, 0xDC,                                 # inc $12; bne the bank
        0xA5, 0x14, 0xD0, 0xD4, 0xE6, 0x14,                     # lda $14; bne all again; inc $14
        0x9C, 0x21, 0x21, 0xA9, 0x10, 0x8D, 0x22, 0x21,         # stz $2121; lda #$10; sta $2122
        0xA9, 0x42, 0x8D, 0x22, 0x21,                           # lda #$42; sta $2122
        0xA9, 0x0F, 0x8D, 0x00, 0x21, 0x80, 0xBE,               # lda #$0F; sta $2100; bra all again
        0xA9, 0x80, 0x8D, 0x00, 0x21, 0x80, 0xFE])              # bad: lda #$80; sta $2100; bra itself
    rom[:0x200] = code.ljust(0x200, b"\0")
    for page in range(512):
        rom[page * 0x2000 + 0xFF0] = (page // 4 + page % 4 * 0x40) & 0xFF
    rom[0x7FD7] = 0x0C                                          # 4 MB
    rom[0x7FDC:0x7FE0] = b"\xFF\xFF\0\0"
    n = sum(rom) & 0xFFFF
    rom[0x7FDC:0x7FE0] = struct.pack("<HH", n ^ 0xFFFF, n)
    return bytes(rom)


def sms():
    rom = bytearray(0x8000)
    c = bytearray([0xF3, 0xED, 0x56, 0x31, 0xF0, 0xDF,         # di; im 1; ld sp,$DFF0
                   0x3E, 0x08, 0x32, 0xFC, 0xFF,                # ld a,8; ld ($FFFC),a   the RAM in
                   0x21, 0x00, 0x80, 0x34])                     # ld hl,$8000; inc (hl)
    loop = len(c)
    c += bytes([0xDB, 0xDC,                 # in a,($DC)
                0xCB, 0x6F, 0x20, 0x03,     # bit 5,a; jr nz,+3          button 2 up
                0x2C, 0x34, 0x2D,           # inc l; inc (hl); dec l
                0xCB, 0x67, 0x20, 0x00])    # bit 4,a; jr nz,loop        button 1 up
    c[-1] = rel(len(c), loop)
    c += bytes([0x34])
    held = len(c)
    c += bytes([0xDB, 0xDC, 0xCB, 0x67, 0x28, 0x00])           # in a,($DC); bit 4,a; jr z,held
    c[-1] = rel(len(c), held)
    c += bytes([0x18, 0x00])
    c[-1] = rel(len(c), loop)
    assert len(c) <= 0x38
    rom[:len(c)] = c
    rom[0x38:0x3A] = bytes([0xED, 0x4D])    # reti
    rom[0x66:0x68] = bytes([0xED, 0x45])    # retn
    return bytes(rom)


def gba(flash):
    code = []

    def op(word):
        code.append(word)
        return len(code) - 1

    def branch(cond, at, to):
        return cond << 28 | 0x0A000000 | ((to - at - 2) & 0xFFFFFF)

    def bump(offset, cond=0xE):
        """Byte `offset` of the save plus one, r0 its base."""
        c = cond << 28
        op(c | 0x05D04000 | offset)         # ldrb r4,[r0,#offset]
        op(c | 0x02844001)                  # add r4,r4,#1
        if flash:
            # The chip's program command: AA to 5555, 55 to 2AAA, A0 to 5555.
            op(c | 0x05C56555)              # strb r6,[r5,#0x555]
            op(c | 0x05C87AAA)              # strb r7,[r8,#0xAAA]
            op(c | 0x05C59555)              # strb r9,[r5,#0x555]
        op(c | 0x05C04000 | offset)         # strb r4,[r0,#offset]

    op(0xE3A0040E)                          # mov r0,#0x0E000000
    op(0xE3A02301)                          # mov r2,#0x04000000
    op(0xE2805A05)                          # add r5,r0,#0x5000
    op(0xE2808A02)                          # add r8,r0,#0x2000
    op(0xE3A060AA)                          # mov r6,#0xAA
    op(0xE3A07055)                          # mov r7,#0x55
    op(0xE3A090A0)                          # mov r9,#0xA0
    bump(0)
    loop = len(code)
    op(0xE5923130)                          # ldr r3,[r2,#0x130]    the keys, 0 a key down
    op(0xE3130002)                          # tst r3,#2             B
    bump(1, 0x0)
    op(0xE3130001)                          # tst r3,#1             A
    at = op(0)
    code[at] = branch(0x1, at, loop)        # bne loop
    bump(0)
    held = len(code)
    op(0xE5923130)
    op(0xE3130001)
    at = op(0)
    code[at] = branch(0x0, at, held)        # beq held
    at = op(0)
    code[at] = branch(0xE, at, loop)        # b loop
    rom = bytearray(0x400)
    start = 0xC0
    rom[0:4] = struct.pack("<I", branch(0xE, 0, start // 4))
    rom[0xA0:0xA7] = b"MOYSAVE"
    rom[0xAC:0xB0] = b"MOYF" if flash else b"MOYS"
    rom[0xB0:0xB2] = b"00"
    rom[0xB2] = 0x96
    rom[0xBD] = (-(sum(rom[0xA0:0xBD]) + 0x19)) & 0xFF
    rom[start:start + 4 * len(code)] = struct.pack("<%dI" % len(code), *code)
    rom[0x200:0x20C] = b"FLASH1M_V103" if flash else b"SRAM_V113\0\0\0"
    return bytes(rom)


def gba_big():
    """Not a save's: a GBA cartridge of 2 MB, whose program reads each of its
    512 pages of 4 KB, over and over, greys the screen once all of them
    answered with their own number and blacks it once one does not
    (room_check.py)."""
    code = [
        0xE3A00302, 0xE3A03405, 0xE3A05301, 0xE3A06000,     # mov r0,#8<<24; mov r3,#5<<24; mov r5,#4<<24; mov r6,#0
        0xE1C560B0, 0xE1C360B0, 0xE3A01000,                 # strh r6,[r5]; strh r6,[r3]; mov r1,#0
        0xE0802601, 0xE5924FF0, 0xE1540001, 0x1A000007,     # add r2,r0,r1,lsl #12; ldr r4,[r2,#0xFF0]; cmp r4,r1; bne bad
        0xE2811001, 0xE3510C02, 0xBAFFFFF8,                 # add r1,r1,#1; cmp r1,#512; blt -8
        0xE3A06C42, 0xE3866010, 0xE1C360B0, 0xE3A01000,     # mov r6,#0x4200; orr r6,r6,#0x10; strh r6,[r3]; mov r1,#0
        0xEAFFFFF3,                                         # b -13
        0xE3A06000, 0xE1C360B0, 0xEAFFFFFE]                 # bad: mov r6,#0; strh r6,[r3]; b itself
    rom = bytearray(0x1000 * 512)
    rom[:0x100] = gba(False)[:0x100]
    rom[0xC0:0xC0 + 4 * len(code)] = struct.pack("<%dI" % len(code), *code)
    for page in range(512):
        rom[page * 0x1000 + 0xFF0:page * 0x1000 + 0xFF4] = struct.pack("<I", page)
    return bytes(rom)


def md():
    code = [0x41F9, 0x0020, 0x0000,         # lea ($200000).l,a0        the cartridge's RAM
            0x43F9, 0x00A1, 0x0003,         # lea ($A10003).l,a1        the first pad
            0x137C, 0x0040, 0x0006,         # move.b #$40,6(a1)         its TH an output...
            0x12BC, 0x0040,                 # move.b #$40,(a1)          ...and high: B and C read
            0x5210]                         # addq.b #1,(a0)

    def branch(op, to):
        code.append(op | (2 * (to - len(code) - 1) & 0xFF))

    loop = len(code)
    code += [0x1011, 0x0800, 0x0004, 0x6604,    # move.b (a1),d0; btst #4,d0; bne.s +4     B up
             0x5228, 0x0001,                    # addq.b #1,1(a0)
             0x0800, 0x0005]                    # btst #5,d0
    branch(0x6600, loop)                        # bne.s loop                               C up
    code += [0x5210]
    held = len(code)
    code += [0x1011, 0x0800, 0x0005]
    branch(0x6700, held)                        # beq.s held
    branch(0x6000, loop)                        # bra.s loop
    rom = bytearray(0x400)
    rom[0:256] = struct.pack(">64I", 0x00FFFE00, *[0x200] * 63)
    rom[0x100:0x110] = b"SEGA MEGA DRIVE "
    rom[0x1B0:0x1BC] = b"RA" + struct.pack(">HII", 0xE020, 0x200000, 0x203FFF)
    rom[0x1F0:0x1F3] = b"JUE"
    rom[0x200:0x200 + 2 * len(code)] = struct.pack(">%dH" % len(code), *code)
    return bytes(rom)


CARD_SECTOR = 64                        # 128 bytes each: past the card's directory


def ps1():
    text, data, pads = 0x80010000, 0x80012000, 0x80012100
    v0, a0, a1, a2, a3, t0, t1, t2, s0, s1, s2 = 2, 4, 5, 6, 7, 8, 9, 10, 16, 17, 18
    code = []

    def imm(op, rs, rt, n):
        code.append(op << 26 | rs << 21 | rt << 16 | n & 0xFFFF)

    def load(rt, n):
        imm(0x0F, 0, rt, n >> 16)               # lui
        imm(0x0D, rt, rt, n)                    # ori

    def branch(op, rs, rt, to):
        imm(op, rs, rt, 0 if to is None else to - len(code) - 1)
        code.append(0)                          # the delay slot
        return len(code) - 2

    def here(at):
        code[at] |= (len(code) - at - 1) & 0xFFFF

    def bios(fn):                               # B(fn), its arguments in a0 to a3
        imm(0x09, 0, t2, 0xB0)
        code.append(t2 << 21 | 31 << 11 | 0x09)     # jalr t2
        imm(0x09, 0, t1, fn)

    def card(fn):                               # _card_write or _card_read (port 0, the sector, data)
        imm(0x09, 0, a0, 0)
        imm(0x09, 0, a1, CARD_SECTOR)
        imm(0x09, s0, a2, 0)
        bios(fn)

    def bump(offset):
        imm(0x24, s0, t0, offset)               # lbu
        code.append(0)
        imm(0x09, t0, t0, 1)
        imm(0x28, s0, t0, offset)               # sb
        card(0x4E)

    def pad():
        imm(0x24, s1, s2, 3)                    # the pad's second byte of buttons, 0 a button down
        code.append(0)

    load(s0, data)
    load(s1, pads)
    imm(0x09, s1, a0, 0)
    imm(0x09, 0, a1, 34)
    imm(0x09, s1, a2, 34)
    imm(0x09, 0, a3, 34)
    bios(0x12)                                  # InitPAD
    bios(0x13)                                  # StartPAD
    card(0x4F)
    bump(0)
    loop = len(code)
    pad()
    branch(0x04, s2, 0, loop)                   # beq: no pad read yet
    imm(0x0C, s2, t0, 0x40)                     # andi: cross, the console's B
    up = branch(0x05, t0, 0, None)
    bump(1)
    here(up)
    imm(0x0C, s2, t0, 0x20)                     # circle, its A
    branch(0x05, t0, 0, loop)
    bump(0)
    held = len(code)
    pad()
    imm(0x0C, s2, t0, 0x20)
    branch(0x04, t0, 0, held)
    branch(0x04, 0, 0, loop)
    body = struct.pack("<%dI" % len(code), *code).ljust(2048, b"\0")
    exe = bytearray(2048)
    exe[0:8] = b"PS-X EXE"
    exe[0x10:0x20] = struct.pack("<4I", text, 0, text, len(body))
    exe[0x30:0x34] = struct.pack("<I", 0x801FFF00)

    def both(n):
        return struct.pack("<I", n) + struct.pack(">I", n)

    def record(name, at, size, folder=False):
        r = bytes([0, 0]) + both(at) + both(size) + bytes(7) + bytes([2 if folder else 0, 0, 0]) \
            + struct.pack("<H", 1) + struct.pack(">H", 1) + bytes([len(name)]) + name
        r += bytes(len(r) & 1)
        return bytes([len(r)]) + r[1:]

    cnf = b"BOOT = cdrom:\\PSX.EXE;1\r\nTCB = 4\r\nEVENT = 10\r\nSTACK = 801FFF00\r\n"
    root = record(b"\0", 18, 2048, True)
    disc = bytearray(64 * 2048)
    volume = b"\x01CD001\x01\0" + b"PLAYSTATION".ljust(32) + b"MOYSAVE".ljust(32) + bytes(8) + both(64)
    volume = volume.ljust(120, b"\0") + struct.pack("<HHHH", 1, 0x100, 1, 0x100) + struct.pack("<HH", 2048, 8)
    volume = volume.ljust(156, b"\0") + root
    for at, what in ((16, volume), (17, b"\xFFCD001\x01"),
                     (18, root + record(b"\1", 18, 2048, True) + record(b"PSX.EXE;1", 21, 4096)
                      + record(b"SYSTEM.CNF;1", 20, len(cnf))),
                     (20, cnf), (21, exe), (22, body)):
        disc[at * 2048:at * 2048 + len(what)] = what
    return bytes(disc)


ROMS = {"save.gb": gb, "save-clock.gb": lambda: gb(True), "save.nes": nes, "save.sfc": sfc, "save.sms": sms,
        "save.gba": lambda: gba(False), "save-flash.gba": lambda: gba(True), "save.md": md, "save.iso": ps1}


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "roms")
    os.makedirs(out, exist_ok=True)
    for name, make in ROMS.items():
        with open(os.path.join(out, name), "wb") as f:
            f.write(make())


if __name__ == "__main__":
    main()
