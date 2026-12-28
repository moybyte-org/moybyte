"""Check the Mega Drive module's fast ways against its core's own.

    python3 experiments/retro_go/check_gen.py [ROM [--updates N] [--press FROM-TO:BUTTON ...]]

Builds port/gen_check.c with port/gen.c and the core (.clownmdemu/ and
.musashi/, fetch.sh) for this machine, with no console: once plain, the core
as it is and one thread, and once for each fast way build.py has (GEN_FAST),
with that one alone and with them all. Each plays the same game over the same
presses, the last again with its second thread held up by up to --lag
microseconds a piece of work, so it trails the emulator, and again as in a
match, where the update runs the frames and not the emulator's thread. The machine's memory,
what its FM chip would answer, every picture and the sound must be the same.

The Z80 is the one part that plays another game than the core's own: MAME's
has the instructions the core leaves out, and the right times where the
core's are wrong (gen_z80_check.py, instruction by instruction). So the core
as it is, is held to every fast way over its own Z80, and the core with
MAME's Z80 to every fast way over that; and it says how far the two games are
the same picture and sound.

With no ROM it plays Dragon's Castle, and cartridges it writes itself.

One does in turn what a direct way to memory could get wrong: it writes
video memory and reads it back; switches the cartridge's banks, under data,
under the code that switches them and under the Z80's window; reads past the
cartridge's end; maps save RAM over the cartridge, writes it, and maps it out
and in again; takes the Z80's bus and gives it back; starts a DMA, from work
RAM just written and from a bank just switched, which stops the 68000 while it
runs; and plays the FM chip a note, reads its timer, and resets it. Another
mostly waits (waits()), which is where the 68000's fast way skips. A third takes an
interrupt every line in the middle of long instructions, and must miss none of
the pictures' (interrupts()). Each leaves what it read in work RAM, and the plain core's
answers are held to what the console does, so a test that stopped testing
fails too.

The FM chip is also given random notes, levels, envelopes and modes with no
cartridge, and its samples and all it holds compared after each few.

The others draw random pictures: tiles, maps, sprites and scrolls at random
under random registers, with more changed while the beam is on its way.
Shadow and highlight, the window, scrolling by the line and by the column,
sprites past the line's limit and ones that hide the rest, interlace, the
narrow screen, and the modes the core itself must draw, each must have come up.
"""

import argparse
import os
import random
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402

DRAGON = os.path.join(build.TREES, "roms", "dragons-castle.md")
PRESSES = ["400-410:run", "500-510:run", "600-1200:right", "800-820:b", "1000-1020:a"]

BANK = 0x80000
RESULTS = 0xFF0000
VDP_DATA, VDP_CTRL, HV = 0xC00000, 0xC00004, 0xC00008
Z80_RAM, Z80_BUS, Z80_RESET = 0xA00000, 0xA11100, 0xA11200


class Program:
    """A 68000 program, a word at a time, and the results it leaves: each
    `keep` stores a word at the next place in RESULTS and names it."""

    def __init__(self, at):
        self.at, self.words, self.names = at, [], []

    def pc(self):
        return self.at + 2 * len(self.words)

    def put(self, *words):
        self.words += words

    def to(self, op, value, address):               # move #value,(address).l
        value = [value] if op != 0x23FC else [value >> 16, value & 0xFFFF]
        self.put(op, *value, address >> 16, address & 0xFFFF)

    def byte(self, value, address):
        self.to(0x13FC, value, address)

    def word(self, value, address):
        self.to(0x33FC, value, address)

    def long(self, value, address):
        self.to(0x23FC, value, address)

    def copy(self, op, source, address):            # move (source).l,(address).l
        self.put(op, source >> 16, source & 0xFFFF, address >> 16, address & 0xFFFF)

    def place(self, name):
        self.names.append(name)
        return RESULTS + 2 * (len(self.names) - 1)

    def keep(self, name, source):
        self.copy(0x33F9, source, self.place(name))

    def keep_byte(self, name, source):
        at = self.place(name)
        self.word(0, at)
        self.copy(0x13F9, source, at + 1)

    def call(self, address):                        # jsr (address).l
        self.put(0x4EB9, address >> 16, address & 0xFFFF)

    def wait(self, count):                          # move.w #count,d0; dbra d0,self
        self.put(0x303C, count, 0x51C8, 0xFFFE)

    def z80_bus(self, take):
        self.word(0x0100 if take else 0, Z80_BUS)
        if take:                                    # btst #0,(Z80_BUS).l; bne back
            self.put(0x0839, 0, Z80_BUS >> 16, Z80_BUS & 0xFFFF, 0x66F6)

    def dma(self, source, words, to):
        """`words` words at `source` to video memory at `to`, and the
        beam's place just before and just after."""
        for v in (0x9300 | words & 0xFF, 0x9400 | words >> 8, 0x9500 | source >> 1 & 0xFF,
                  0x9600 | source >> 9 & 0xFF, 0x9700 | source >> 17 & 0x7F):
            self.word(v, VDP_CTRL)
        self.word(0x4000 | to & 0x3FFF, VDP_CTRL)
        self.keep("dma from", HV)
        self.word(0x0080 | to >> 14, VDP_CTRL)
        self.keep("dma to", HV)

    def vram_read(self, name, at):
        self.long((at & 0x3FFF) << 16 | at >> 14, VDP_CTRL)
        self.keep(name, VDP_DATA)


# In every bank but the first: a mark, code that says which bank it is in, and
# code that switches the window it runs in and goes on.
MARK, SAY, SWITCH = 0x100, 0x200, 0x300
WINDOW = 0x080000                                   # the second window, bank 1's at first
BANKS = 9
CUT = 0x1000                                        # what the last bank is short of


def cartridge(banks=BANKS):
    """(the cartridge, its results' names)"""
    rom = bytearray(BANK * banks)

    def put(at, words):
        for i, w in enumerate(words):
            rom[at + 2 * i:at + 2 * i + 2] = bytes((w >> 8, w & 0xFF))

    p = Program(0x400)
    p.put(0x46FC, 0x2700)                           # move #$2700,sr
    said, went = p.place("bank 1 says"), p.place("bank 5 goes on as")
    for v in (0x8004, 0x8154, 0x8230, 0x8407, 0x8578, 0x8700, 0x8B00, 0x8C81, 0x8D3F, 0x8F02, 0x9001):
        p.word(v, VDP_CTRL)
    # Video memory, a write and a read.
    p.long(0x40000000, VDP_CTRL)
    p.word(0x1234, VDP_DATA)
    p.word(0x5678, VDP_DATA)
    p.vram_read("vram 0", 0)
    p.vram_read("vram 2", 2)
    # The banks: the data, the code, and the code that runs in the window.
    p.keep("window, bank 1", WINDOW + MARK)
    p.call(WINDOW + SAY)
    p.byte(5, 0xA130F3)
    p.keep("window, bank 5", WINDOW + MARK)
    p.call(WINDOW + SWITCH)
    p.keep("window, bank 7", WINDOW + MARK)
    p.byte(8, 0xA130FF)
    p.keep("last window, bank 8", 0x380000 + MARK)
    p.keep("past the cartridge's end", 0x380000 + BANK - CUT + 0x10)
    # Save RAM over the cartridge's second half.
    save = 0x200000
    p.keep("the cartridge at the save RAM", save + MARK)
    p.byte(1, 0xA130F1)
    p.byte(0x5A, save + MARK + 1)
    p.keep_byte("save RAM", save + MARK + 1)
    p.byte(0, 0xA130F1)
    p.keep("the cartridge again", save + MARK)
    p.byte(1, 0xA130F1)
    p.keep_byte("save RAM again", save + MARK + 1)
    p.byte(0, 0xA130F1)
    # The Z80: its memory with its bus and without, and a program that reads
    # the bank in the window through its own, and counts.
    p.word(0x0100, Z80_RESET)
    p.z80_bus(True)
    window = WINDOW >> 15
    z80 = [0xF3, 0x31, 0x00, 0x1F]                  # di; ld sp,$1F00
    for bit in range(9):                            # ld a,bit; ld ($6000),a
        z80 += [0x3E, window >> bit & 1, 0x32, 0x00, 0x60]
    z80 += [0x3A, MARK + 1 & 0xFF, 0x80 | MARK >> 8, 0x32, 0x00, 0x1E]     # ld a,(mark); ld ($1E00),a
    loop = len(z80)
    z80 += [0x21, 0x01, 0x1E, 0x34, 0xC3, loop & 0xFF, loop >> 8]          # ld hl,$1E01; inc (hl); jp loop
    for i, b in enumerate(z80):
        p.byte(b, Z80_RAM + i)
    p.byte(0, Z80_RAM + 0x1E00)
    p.keep_byte("Z80 memory with the bus", Z80_RAM + 1)
    p.word(0, Z80_RESET)
    p.wait(50)
    p.z80_bus(False)
    p.word(0x0100, Z80_RESET)
    p.keep_byte("Z80 memory without the bus", Z80_RAM + 1)
    p.wait(3000)
    p.z80_bus(True)
    p.keep_byte("the Z80's window, bank 7", Z80_RAM + 0x1E00)
    p.keep_byte("the Z80's count", Z80_RAM + 0x1E01)
    p.z80_bus(False)
    # A DMA from work RAM the 68000 has just written, and one from a bank it
    # has just switched.
    p.word(0xCAFE, 0xFF8000)
    p.byte(0x42, 0xFF8003)
    p.dma(0xFF8000, 0x800, 0x2000)
    p.vram_read("DMA from RAM", 0x2000)
    p.byte(3, 0xA130F3)
    p.dma(WINDOW + MARK, 0x800, 0x4000)
    p.vram_read("DMA from bank 3", 0x4000)
    # The FM chip: a timer that ends and is read, a note, and the Z80's reset,
    # which is the chip's too and ends the note.
    p.z80_bus(True)
    fm = Z80_RAM + 0x4000
    note = [(0x24, 0xFF), (0x25, 0), (0x27, 5), (0xB0, 7), (0xB4, 0xC0), (0xA4, 0x22), (0xA0, 0x69)]
    for op in range(0, 16, 4):
        note += [(0x30 + op, 1), (0x40 + op, 0x10), (0x50 + op, 0x1F), (0x60 + op, 0), (0x70 + op, 0),
                 (0x80 + op, 0x0F)]
    for register, value in note + [(0x28, 0xF0)]:
        p.byte(register, fm)
        p.wait(20)
        p.byte(value, fm + 1)
        p.wait(20)
    p.wait(20000)
    p.keep_byte("the FM chip's timer", fm)
    p.word(0, Z80_RESET)
    p.wait(50)
    p.word(0x0100, Z80_RESET)
    p.keep_byte("the FM chip after its reset", fm)
    p.z80_bus(False)
    # Then a count in RAM for as long as it plays.
    p.put(0x5279, 0x00FF, 0x4000, 0x60F8)           # addq.w #1,($FF4000).l; bra back
    # A fault's handler: every vector's but the reset's.
    fault = p.pc()
    p.word(0xDEAD, RESULTS)
    p.put(0x60FE)

    put(0, [0x00FF, 0xFE00, 0, 0x400] + [fault >> 16, fault & 0xFFFF] * 62)
    rom[0x100:0x110] = b"SEGA MEGA DRIVE "
    put(0x1B0, [0x5241, 0xF820, 0x0020, 0x0001, 0x0020, 0xFFFF])            # save RAM, on odd bytes
    rom[0x1F0] = ord("U")
    put(0x400, p.words)
    for bank in range(1, banks):
        at = bank * BANK
        put(at + MARK, [0xB000 | bank])
        say = Program(0)
        say.word(0xA000 | bank, said)
        say.put(0x4E75)                             # rts
        put(at + SAY, say.words)
        go = Program(0)
        go.byte(7, 0xA130F3)
        go.word(0xC000 | bank, went)
        go.put(0x4E75)
        put(at + SWITCH, go.words)
    return bytes(rom[:-CUT]), p.names


# The waits' work RAM: the byte the Z80 counts, the ones the two interrupts
# count, what a loop turns over, where the beam was as each wait ended, and code run from there.
BY_Z80, BY_VINT, BY_HINT, COUNT, ENDED, RAM_CODE = 0xFF9000, 0xFF9010, 0xFF9020, 0xFF9030, 0xFFA000, 0xFFB000


def waits():
    """(a cartridge whose 68000 mostly waits, its results' names): in loops of
    a few instructions, and one longer than a slice, on a byte the Z80 changes
    through its window or one of the two interrupts does; on the beam and the
    video chip's status, which the bus answers; on the Z80's bus; in delays on
    themselves and round others; round a subroutine that opens and closes the
    interrupts' mask, and round writes of what is there already; in one whose
    turns differ by a flag; from the cartridge and from work RAM; and over
    DMAs. Some leave how many turns they took, in work RAM or in the video
    chip's place. As each ends it notes the beam's place, so one that ends a
    turn early or late leaves another memory."""
    p = Program(0x400)
    p.put(0x46FC, 0x2700)
    # Display and both interrupts on, one of them every 24 lines.
    for v in (0x8014, 0x8174, 0x8230, 0x8407, 0x8578, 0x8700, 0x8A17, 0x8B00, 0x8C81, 0x8D3F, 0x8F02, 0x9001):
        p.word(v, VDP_CTRL)
    for at in (BY_Z80, BY_VINT, BY_HINT):
        p.word(0, at)
    p.long(0x40000000, VDP_CTRL)                    # every word of video memory its own
    p.put(0x303C, 0x7FFF, 0x33C0, VDP_DATA >> 16, VDP_DATA & 0xFFFF, 0x51C8, 0xFFF8)
    p.word(0x0100, Z80_RESET)
    p.z80_bus(True)
    to = 0x80 | BY_Z80 >> 8 & 0x7F                  # in a window on the RAM's upper half
    z80 = [0xF3, 0x3E, 0x01]                        # di; ld a,1
    z80 += [0x32, 0x00, 0x60] * 9                   # ld ($6000),a: every bit of the window's place
    loop = len(z80)
    z80 += [0x79, 0x32, BY_Z80 & 0xFF, to, 0x0C, 0x41, 0x10, 0xFE, 0x10, 0xFE,     # ld a,c; ld (nn),a; inc c; ld b,c;
            0xC3, loop & 0xFF, loop >> 8]           # djnz itself, twice; jp loop
    for i, b in enumerate(z80):
        p.byte(b, Z80_RAM + i)
    p.word(0, Z80_RESET)
    p.wait(50)
    p.z80_bus(False)
    p.word(0x0100, Z80_RESET)

    def ended():                                    # move.w (HV).l,(a0)+
        p.put(0x30F9, HV >> 16, HV & 0xFFFF)

    def changes(at, op):
        """Waits for the byte at `at` to change, in the loop `op` names."""
        high, low = at >> 16, at & 0xFFFF
        p.put(0x1239, high, low)                    # move.b (at).l,d1
        if op == "cmp":                             # cmp.b (at).l,d1; beq back
            p.put(0xB239, high, low, 0x67F8)
        elif op == "word":                          # the same, the branch a word
            p.put(0xB239, high, low, 0x6700, 0xFFF8)
        elif op == "long":                          # and 70 nops, so a turn is longer than a slice
            p.put(*[0x4E71] * 70, 0xB239, high, low, 0x6700, -(2 * 70 + 8) & 0xFFFF)
        else:                                       # move.b (at).l,d2; andi.b #255,d2; cmp.b d1,d2; beq back
            p.put(0x1439, high, low, 0x0202, 0x00FF, 0xB401, 0x67F2)
        ended()

    ram = [0x4A39, BY_VINT >> 16, BY_VINT & 0xFFFF, 0x67F8, 0x4E75]     # tst.b (BY_VINT).l; beq back; rts
    for i, w in enumerate(ram):
        p.word(w, RAM_CODE + 2 * i)
    masks = RAM_CODE + 2 * len(ram)                 # a subroutine that takes interrupts in one place alone
    for i, w in enumerate((0x46FC, 0x2300, 0x46FC, 0x2700, 0x4E75)):
        p.word(w, masks + 2 * i)
    p.put(0x46FC, 0x2300)                           # both interrupts taken
    again = p.pc()
    p.put(0x41F9, ENDED >> 16, ENDED & 0xFFFF)      # lea (ENDED).l,a0
    for op in ("cmp", "word", "long", "three"):
        for at in (BY_Z80, BY_HINT, BY_Z80, BY_VINT):
            changes(at, op)
    p.byte(0, BY_VINT)
    p.call(RAM_CODE)
    ended()
    # Loops that write what is there already: a subroutine's way back, round one
    # that lets the interrupts in; the same byte again, and the same word; and,
    # each turn, one value and then another.
    for at in (BY_VINT, BY_HINT, BY_Z80):
        p.put(0x1239, at >> 16, at & 0xFFFF)        # move.b (at).l,d1
        turn = p.pc()
        p.call(masks)
        p.put(0xB239, at >> 16, at & 0xFFFF)        # cmp.b (at).l,d1; beq turn
        p.put(0x6700, turn - (p.pc() + 2) & 0xFFFF)
        ended()
    p.put(0x46FC, 0x2300)
    for op, values in ((0x13FC, (5,)), (0x33FC, (0x1234,)), (0x13FC, (1, 2)), (0x33FC, (1, 2))):
        p.byte(0, BY_VINT)
        turn = p.pc()
        for v in values:
            p.to(op, v, COUNT)
        p.put(0x4A39, BY_VINT >> 16, BY_VINT & 0xFFFF)      # tst.b (BY_VINT).l; beq turn
        p.put(0x6700, turn - (p.pc() + 2) & 0xFFFF)
        ended()
    # One whose turns differ by a flag alone, which it leaves, over an odd
    # number of turns and an even one.
    for count in (1, 4, 8, 12, 17):
        p.byte(0, BY_VINT)
        p.wait(count)
        p.put(0x0A3C, 0x0010, 0x4A39, BY_VINT >> 16, BY_VINT & 0xFFFF, 0x67F4)  # eori #$10,ccr; tst.b (BY_VINT).l; beq
        p.put(0x40D8)                               # move sr,(a0)+
    for count in (1, 2, 7, 40, 900, 5000):          # a delay, over interrupts too
        p.wait(count)
        ended()
    p.put(0x303C, 700, 0x4E71, 0x4E71, 0x51C8, 0xFFFA)      # one round two nops
    ended()
    p.put(0x3639, HV >> 16, HV & 0xFFFF, 0x0C43, 0x6000, 0x65F4)    # move.w (HV).l,d3; cmpi.w #$6000,d3; bcs back
    ended()
    p.put(0x46FC, 0x2700)                           # with no interrupt, for the frame's end by the chip's status:
    p.put(0x3639, VDP_CTRL >> 16, VDP_CTRL & 0xFFFF, 0x0243, 0x0008, 0x67F4)    # move.w; andi.w #8,d3; beq back
    ended()
    p.put(0x46FC, 0x2300)
    # Until the frame's interrupt, with nothing to tell the turns apart but
    # what each turns over in RAM, or where the video chip reads next.
    p.long(0x00000000, VDP_CTRL)
    for op, at in ((0x4639, COUNT), (0x4679, COUNT + 2), (0x4A79, VDP_DATA)):
        p.byte(0, BY_VINT)                          # not.b, not.w or tst.w; tst.b (BY_VINT).l; beq back
        p.put(op, at >> 16, at & 0xFFFF, 0x4A39, BY_VINT >> 16, BY_VINT & 0xFFFF, 0x67F2)
        p.put(0x30F9, at >> 16, at & 0xFFFF)        # move.w (at).l,(a0)+
    p.z80_bus(True)
    ended()
    p.wait(300)
    p.z80_bus(False)
    changes(BY_Z80, "cmp")
    p.word(0x8154, VDP_CTRL)
    p.dma(0xFF8000, 0x800, 0x2000)
    changes(BY_HINT, "cmp")
    p.word(0x8174, VDP_CTRL)
    changes(BY_Z80, "three")
    ended()
    p.put(0x6000, again - (p.pc() + 2) & 0xFFFF)    # bra again
    count = {}
    for at in (BY_VINT, BY_HINT):                   # addq.b #1,(at).l; rte
        count[at] = p.pc()
        p.put(0x5239, at >> 16, at & 0xFFFF, 0x4E73)
    fault = p.pc()
    p.word(0xDEAD, RESULTS)
    p.put(0x60FE)

    return one_bank(p, fault, count[BY_HINT], count[BY_VINT]), p.names


LINES_MAX = 226                                     # the lines a picture's interrupt comes after


def interrupts():
    """(a cartridge that takes an interrupt every line and one every picture
    in the middle of the 68000's longest instructions, so that the last line's
    is often taken late, right before the picture's, its results' names). The
    picture's counts the lines' since the one before it: one lost leaves two
    pictures' lines."""
    p = Program(0x400)
    p.put(0x46FC, 0x2700)
    most, least = p.place("most lines in a picture"), p.place("least lines in a picture")
    p.word(0, most)
    p.word(0xFFFF, least)
    p.put(0x3C3C, 0xFFFF)                           # move.w #-1,d6: no picture yet
    for v in (0x8014, 0x8174, 0x8230, 0x8407, 0x8578, 0x8700, 0x8A00, 0x8B00, 0x8C81, 0x8D3F, 0x8F02, 0x9001):
        p.word(v, VDP_CTRL)
    p.put(0x46FC, 0x2300)
    again = p.pc()
    p.put(0x203C, 0x0001, 0x2345, 0x80FC, 7)        # move.l #$12345,d0; divu.w #7,d0
    p.put(0x223C, 0xFFFF, 0x1234, 0x83FC, 0x7001)   # move.l #-60876,d1; divs.w #$7001,d1
    p.put(0xC0FC, 0x5555, 0x4E71)                   # mulu.w #$5555,d0; nop
    p.put(0x46FC, 0x2700, 0x80FC, 7, 0x46FC, 0x2300)        # one with both held off
    p.put(0x6000, again - (p.pc() + 2) & 0xFFFF)
    line = p.pc()
    p.put(0x5247, 0x4E73)                           # addq.w #1,d7; rte
    picture = p.pc()
    p.put(0x4A46, 0x661C)                           # tst.w d6; bne first
    for op, at in ((0x6506, most), (0x6206, least)):
        p.put(0xBE79, at >> 16, at & 0xFFFF, op, 0x33C7, at >> 16, at & 0xFFFF)     # cmp.w; bcs or bhi past; move.w d7
    p.put(0x4246, 0x4247, 0x4E73)                   # first: clr.w d6; clr.w d7; rte
    fault = p.pc()
    p.word(0xDEAD, RESULTS)
    p.put(0x60FE)
    return one_bank(p, fault, line, picture), p.names


def one_bank(p, fault, line, picture):
    """The program as a cartridge, the two interrupts' handlers its own."""
    rom = bytearray(BANK)
    vectors = [0x00FFFE00, 0x400] + [fault] * 62
    vectors[28], vectors[30] = line, picture
    for i, v in enumerate(vectors):
        rom[4 * i:4 * i + 4] = v.to_bytes(4, "big")
    rom[0x100:0x110] = b"SEGA MEGA DRIVE "
    rom[0x1F0] = ord("U")
    for i, w in enumerate(p.words):
        rom[0x400 + 2 * i:0x402 + 2 * i] = w.to_bytes(2, "big")
    return bytes(rom)


# The second cartridge's program plays a list of words in pairs, a kind and a
# value, and starts the list again at its end.
TO_CTRL, TO_DATA, PAUSE, AGAIN = range(4)
LIST = 0x1000
PLANE_A, WINDOW_MAP, SPRITES, HSCROLL, PLANE_B = 0xC000, 0xB000, 0xD800, 0xDC00, 0xE000


def pictures(seed, scenes=150):
    """A cartridge that draws what the video chip can do: from random tiles,
    maps and sprites, a scene of two frames or so in random registers after
    another, each changed again a few times while the beam is on its way."""
    rnd = random.Random(seed)
    out = []

    def reg(r, v):
        out.append((TO_CTRL, 0x8000 | r << 8 | v))

    def at(address, code=0x40000000):               # video memory; 0xC0000000 colours, 0x40000010 scroll
        out.append((TO_CTRL, (code >> 16) | address & 0x3FFF))
        out.append((TO_CTRL, code & 0xFFFF | address >> 14))

    def data(*words):
        out.extend((TO_DATA, w) for w in words)

    def word():
        return rnd.getrandbits(16)

    def tile():
        """Half of them all clear, or clear in part, as a game's are."""
        kind = rnd.random()
        for _row in range(8):
            a, b = word(), word()
            if kind < 0.3 or rnd.random() < 0.2:
                a = b = 0
            elif kind < 0.7:
                a, b = a & word() & 0xF0F0, b & 0x0FFF
            data(a, b)

    def sprites(first, n):
        at(SPRITES + 8 * first)
        band = rnd.randrange(128, 330)
        for i in range(first, first + n):
            y = rnd.randrange(band, band + 24) if rnd.random() < 0.6 else word() & 0x3FF
            link = i + 1 if rnd.random() < 0.97 else rnd.randrange(128)
            x = 0 if rnd.random() < 0.06 else rnd.randrange(90, 460)
            data(y, rnd.randrange(16) << 8 | link, word(), x)

    def colours(first, n):
        at(first * 2, 0xC0000000)
        data(*(word() & 0xEEE for _ in range(n)))

    def scroll(first, n):
        at(first * 2, 0x40000010)
        data(*(word() & 0x7FF for _ in range(n)))

    def lines(first, n):
        at(HSCROLL + first * 4)
        data(*(word() & 0x3FF for _ in range(2 * n)))

    def pause(most):
        out.append((PAUSE, rnd.randrange(most)))

    def modes():
        wide, tall = rnd.random() < 0.7, rnd.random() < 0.15
        reg(0x01, 0x44 | 8 * tall | (0 if rnd.random() < 0.95 else 0x80))   # ...and its 128 KB mode
        reg(0x0C, (0x81 if wide else 0) | 8 * (rnd.random() < 0.4) | rnd.choice((0, 0, 0, 2, 6)))
        reg(0x0B, rnd.choice((0, 2, 3, 4, 6, 7)))
        reg(0x10, rnd.choice((0x00, 0x01, 0x10, 0x11, 0x03, 0x30)))
        edges()

    def edges():
        reg(0x11, rnd.choice((0, 0, 0x80, 0)) | rnd.choice((0, rnd.randrange(32))))
        reg(0x12, rnd.choice((0, 0, 0x80)) | rnd.choice((0, rnd.randrange(32))))

    for r, v in ((0x00, 4), (0x01, 4), (0x02, PLANE_A >> 10), (0x03, WINDOW_MAP >> 10), (0x04, PLANE_B >> 13),
                 (0x05, SPRITES >> 9), (0x06, 0), (0x07, 0), (0x0A, 0xFF), (0x0D, HSCROLL >> 10), (0x0F, 2)):
        reg(r, v)
    at(0)
    for _ in range(0xB000 // 32):
        tile()
    at(0xB000)
    data(*(word() & rnd.choice((0xFFFF, 0x7FFF, 0xF8FF)) for _ in range(0x5000 // 2)))
    colours(0, 64)
    scroll(0, 40)
    sprites(0, 80)
    changes = (lambda: colours(rnd.randrange(60), rnd.randrange(1, 5)), lambda: scroll(rnd.randrange(38), 2),
               lambda: lines(rnd.randrange(200), rnd.randrange(1, 30)), lambda: reg(0x07, word() & 0x3F), edges,
               lambda: sprites(rnd.randrange(60), 4), lambda: reg(0x0B, rnd.choice((0, 2, 3, 4, 6, 7))),
               lambda: (at(rnd.randrange(0x4000 // 32) * 32), tile()),
               lambda: (reg(0x01, 4), pause(300), reg(0x01, 0x44)),
               lambda: (at(PLANE_A + 2 * rnd.randrange(2000)), data(word(), word(), word())),
               lambda: reg(0x02, rnd.choice((PLANE_A, PLANE_A, PLANE_B)) >> 10),
               lambda: [(colours(rnd.randrange(64), 1), pause(50)) for _ in range(40)],
               lambda: reg(0x0C, rnd.choice((0x81, 0x89, 0x00, 0x08))))
    for _ in range(scenes):
        modes()
        for _ in range(rnd.randrange(3)):
            rnd.choice(changes)()
        sprites(0, 80)
        if rnd.random() < 0.3:
            lines(0, 240)
        for _ in range(rnd.randrange(4, 14)):
            pause(6000)
            rnd.choice(changes)()
    out.append((AGAIN, 0))

    p = Program(0x400)
    p.put(0x46FC, 0x2700)                           # move #$2700,sr
    p.put(0x43F9, 0x00C0, 0x0004, 0x45F9, 0x00C0, 0)                        # lea ($C00004).l,a1; lea ($C00000).l,a2
    start = p.pc()
    p.put(0x41F9, 0, LIST)                          # lea (LIST).l,a0
    top = p.pc()
    p.put(0x3018, 0x3218, 0x5340)                   # move.w (a0)+,d0; move.w (a0)+,d1; subq.w #1,d0
    p.put(0x6A04, 0x3281)                           # bpl on; move.w d1,(a1)
    p.put(0x6000 | top - (p.pc() + 2) & 0xFF)       # bra top
    p.put(0x6604, 0x3481)                           # bne on; move.w d1,(a2)
    p.put(0x6000 | top - (p.pc() + 2) & 0xFF)
    p.put(0x5340, 0x6606, 0x51C9, 0xFFFE)           # subq.w #1,d0; bne on; dbra d1,self
    p.put(0x6000 | top - (p.pc() + 2) & 0xFF)
    p.put(0x6000 | start - (p.pc() + 2) & 0xFF)     # the list again

    rom = bytearray(LIST + 4 * len(out))
    for a, words in ((0, [0x00FF, 0xFE00] + [0, 0x400] * 63), (0x400, p.words), (LIST, [w for c in out for w in c])):
        for i, w in enumerate(words):
            rom[a + 2 * i:a + 2 * i + 2] = bytes((w >> 8, w & 0xFF))
    rom[0x100:0x110] = b"SEGA MEGA DRIVE "
    rom[0x1F0] = ord("U")
    return bytes(rom)


ANSWERS = {
    "bank 1 says": 0xA001, "bank 5 goes on as": 0xC007, "vram 0": 0x1234, "vram 2": 0x5678,
    "window, bank 1": 0xB001, "window, bank 5": 0xB005, "window, bank 7": 0xB007,
    "last window, bank 8": 0xB008, "past the cartridge's end": 0, "the cartridge at the save RAM": 0xB004, "save RAM": 0x5A,
    "the cartridge again": 0xB004, "save RAM again": 0x5A, "Z80 memory with the bus": 0x31,
    "Z80 memory without the bus": 0, "the Z80's window, bank 7": 7, "DMA from RAM": 0xCAFE,
    "DMA from bank 3": 0xB003, "the FM chip's timer": 1, "the FM chip after its reset": 0,
}


def wrong(names, words):
    """What a run of the written cartridge got that the console does not."""
    got = list(zip(names, words))
    bad = ["%s: %04x" % (n, w) for n, w in got if n in ANSWERS and w != ANSWERS[n]]
    if not dict(got)["the Z80's count"]:
        bad.append("the Z80 never ran")
    lines = [w >> 8 for n, w in got if n.startswith("dma ")]
    for a, b in zip(lines[::2], lines[1::2]):
        if (b - a) % 262 < 8:                       # 4 KB takes a line for each 205 bytes at most
            bad.append("a DMA stopped the 68000 for %d lines" % ((b - a) % 262))
    return bad


def compile_all(out_dir, plain, ahead=False, centred=False):
    """gen_check in out_dir, built with the `plain` parts the core's own, or
    with the pictures an S3 has and its way of drawing them, its vector loops in
    C (`centred`)."""
    os.makedirs(out_dir)
    build.PLAIN[:] = plain
    build.AHEAD[:] = ["-DGEN_AHEAD"] if ahead else []
    flags = build.gen_flags("host") + (["-DGEN_CENTRED", "-DGEN_VECTOR_C"] if centred else [])
    flags += ["-O2", "-I" + os.path.join(build.ROOT, "sdk", "include")]
    sources = [s for s in build.gen_sources("host") if os.path.basename(s) != "gen.c"]
    sources += [os.path.join(build.PORT, f) for f in ("gen_check.c", "check_none.c")]
    jobs, objects = [], []
    for i, src in enumerate(sources):
        obj = os.path.join(out_dir, "%d.o" % i)
        jobs.append(subprocess.Popen([os.environ.get("CC", "cc")] + flags + ["-c", src, "-o", obj]))
        objects.append(obj)
    if any([j.wait() for j in jobs]):
        sys.exit("gen_check did not compile")
    exe = os.path.join(out_dir, "gen_check")
    subprocess.check_call([os.environ.get("CC", "cc"), "-o", exe, *objects, "-lm", "-pthread",
                           "-Wl,--wrap=gen_line_draw,--wrap=gen_line_can,--wrap=gen_fm_made,--wrap=malloc,--wrap=calloc"])
    return exe


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rom", nargs="?")
    ap.add_argument("--updates", type=int, default=1800)
    ap.add_argument("--press", action="append")
    ap.add_argument("--lag", type=int, default=60, help="microseconds the late run's thread is held up")
    ap.add_argument("--pictures", type=int, default=6, help="how many cartridges of random pictures")
    args = ap.parse_args()
    if not all(os.path.isdir(d) for d in (build.CLOWN, build.MUSASHI, build.MAME)):
        sys.exit("experiments/retro_go/.clownmdemu, .musashi or .mame is missing: run fetch.sh")
    parts = sorted(build.GEN_FAST)
    with tempfile.TemporaryDirectory(prefix="check_gen_") as tmp:
        slow = [p for p in parts if p != "z80"]
        builds = {"plain": parts, "fast, its own Z80": ["z80"], "MAME's Z80": slow, "fast": []}
        builds.update({"fast " + p: [q for q in slow if q != p] for p in slow})
        exes = {n: compile_all(os.path.join(tmp, n.replace(" ", "_")), plain)
                for n, plain in builds.items()}
        exes["fast ahead"] = compile_all(os.path.join(tmp, "fast_ahead"), [], ahead=True)
        exes["an S3's picture"] = compile_all(os.path.join(tmp, "s3"), [], ahead=True, centred=True)
        # Each sound chip alone: random writes, the samples and the chip the core's.
        for chip in ("fm", "psg"):
            if subprocess.call([exes["fast"], "--" + chip, "40000"]) != 0:
                sys.exit("the %s chip leaves the core's own" % chip.upper())

        # The second thread held up, so it trails, and the game's writes meet
        # lines not drawn yet.
        # In a match an update runs its frames itself, though it was built to run ahead.
        runs = [(n, exe, {}) for n, exe in exes.items()] + [
            ("fast and late", exes["fast"], {"GEN_LAG": str(args.lag)}),
            ("fast ahead and late", exes["fast ahead"], {"GEN_LAG": str(args.lag)}),
            ("an S3's picture, late", exes["an S3's picture"], {"GEN_LAG": str(args.lag)}),
            ("fast ahead in a match", exes["fast ahead"], {"GEN_MATCH": "1"}),
            # Of a cartridge larger than that, 96 KB at a time (gen_pages.h).
            ("fast, in pages", exes["fast"], {"OPENED_KIB": "96"}),
            ("an S3's picture, in pages", exes["an S3's picture"], {"OPENED_KIB": "96"}),
            ("every second frame", exes["MAME's Z80"], {"GEN_EVERY": "2"}),
            ("an update's first", exes["MAME's Z80"], {"GEN_EVERY": "1"})]

        def play(rom, updates, presses, ram=0, frames=1):
            """Every build over the game; the plain one's lines, and what the
            fast one's pictures had in them."""
            env = dict(os.environ, GEN_RAM=str(ram), GEN_FRAMES=str(frames))
            going = [(n, subprocess.Popen([exe, rom, str(updates)] + presses, stdout=subprocess.PIPE,
                                          stderr=open(os.path.join(tmp, "said"), "w") if n == "fast"
                                          else subprocess.DEVNULL, text=True, env=dict(env, **way)))
                     for n, exe, way in runs]
            out = {n: r.communicate()[0].splitlines() for n, r in going}
            half = [ln.split() for ln in out["every second frame"]]
            for i, ln in enumerate(half):       # its machine and its sound are every build's
                if ln[0].isdigit():
                    ln[2] = out["MAME's Z80"][i].split()[2]
            if [" ".join(ln) for ln in half] != out["MAME's Z80"]:
                sys.exit("%s: a frame not drawn changes what comes after it" % os.path.basename(rom))
            if sum(ln.split()[2] != "0" * 16 for ln in out["every second frame"] if ln[0].isdigit()) < updates // 4:
                sys.exit("%s: too few pictures of every second frame" % os.path.basename(rom))
            for n, r in going:
                if r.returncode != 0:
                    sys.exit("%s: the %s build ended with %d" % (os.path.basename(rom), n, r.returncode))
                if n in ("every second frame", "an update's first"):
                    continue
                own = "plain" if n in ("plain", "fast, its own Z80") else "MAME's Z80"
                # The emulator's own thread draws the first it can.
                own = "an update's first" if n in ("fast ahead", "fast ahead and late", "an S3's picture",
                                                   "an S3's picture, late", "an S3's picture, in pages") else own
                differ = [a.split()[0] for a, b in zip(out[own], out[n]) if a != b]
                if differ or len(out[n]) != len(out[own]):
                    sys.exit("%s: the %s build leaves the %s one at %s, on %d of %d updates" % (
                        os.path.basename(rom), n, own, (differ or ["?"])[0], len(differ), updates))
            both = [(a.split(), b.split()) for a, b in zip(out["plain"], out["MAME's Z80"])]
            print("%s: the two Z80s give %d of %d pictures and the sound %s" % (
                os.path.basename(rom), sum(a[2] == b[2] for a, b in both if a[0].isdigit()),
                sum(a[0].isdigit() for a, _b in both),
                "the same" if all(a == b for a, b in both if a[0] == "sound") else "not the same"))
            print("%s: %d updates of %d the same in %s" % (
                os.path.basename(rom), updates, frames, ", ".join(n for n, _exe, _way in runs)))
            with open(os.path.join(tmp, "said")) as f:
                had = next(ln.split()[1:] for ln in f if ln.startswith("had "))
            return out["MAME's Z80"], dict(zip(had[::2], map(int, had[1::2])))

        if args.rom:
            play(args.rom, args.updates, args.press or [])
            return
        for seed in range(args.pictures):
            path = os.path.join(tmp, "pictures-%d.md" % seed)
            with open(path, "wb") as f:
                f.write(pictures(seed))
            _lines, had = play(path, 600, [], frames=1 + seed % 3)
            if not all(had.values()):
                sys.exit("the pictures never had: " + ", ".join(k for k, v in had.items() if not v))
        # At nine banks, then at two, where save RAM is over the cartridge
        # from the start and most banks are past its end.
        for banks in (BANKS, 2):
            rom, names = cartridge(banks)
            path = os.path.join(tmp, "written-%d.md" % banks)
            with open(path, "wb") as f:
                f.write(rom)
            lines, _had = play(path, 60, [], len(names))
            if banks == BANKS:
                bad = wrong(names, [int(ln.split()[2], 16) for ln in lines if ln.startswith("ram ")])
                if bad:
                    sys.exit("the written cartridge's own answers are not the console's: " + "; ".join(bad))
                print("the written cartridge: %d answers, each the console's" % len(names))
        rom, names = waits()
        path = os.path.join(tmp, "waits.md")
        with open(path, "wb") as f:
            f.write(rom)
        lines, _had = play(path, 900, [], len(names))
        if len({ln.split()[1] for ln in lines if ln[0].isdigit()}) < 900 or any(
                ln.split()[2] == "dead" for ln in lines if ln.startswith("ram ")):
            sys.exit("the waits' cartridge does not get round its waits")
        rom, names = interrupts()
        path = os.path.join(tmp, "interrupts.md")
        with open(path, "wb") as f:
            f.write(rom)
        lines, _had = play(path, 900, [], len(names))
        most, least = (int(ln.split()[2], 16) for ln in lines if ln.startswith("ram "))
        if not 224 <= least <= most <= LINES_MAX:
            sys.exit("a picture's interrupt comes after %d to %d of the lines', not 224 to %d" % (least, most, LINES_MAX))
        print("the interrupts' cartridge: every picture's comes, after %d to %d of the lines'" % (least, most))
        play(DRAGON, args.updates, args.press or PRESSES)
        play(DRAGON, args.updates // 3, ["130-140:run", "166-172:run", "200-400:right"], frames=3)


if __name__ == "__main__":
    main()
