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
    save.sms         Master System, the Sega mapper's RAM at $8000
    save.gba         Game Boy Advance, SRAM (the ROM names SRAM_V113)
    save-flash.gba   the same on 128 KB flash (FLASH1M_V103): the largest save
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


ROMS = {"save.gb": gb, "save-clock.gb": lambda: gb(True), "save.nes": nes, "save.sms": sms,
        "save.gba": lambda: gba(False), "save-flash.gba": lambda: gba(True)}


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "roms")
    os.makedirs(out, exist_ok=True)
    for name, make in ROMS.items():
        with open(os.path.join(out, name), "wb") as f:
            f.write(make())


if __name__ == "__main__":
    main()
