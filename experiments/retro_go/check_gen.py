"""Check the Mega Drive module's fast ways against its core's own.

    python3 experiments/retro_go/check_gen.py [ROM [--updates N] [--press FROM-TO:BUTTON ...]]

Builds port/gen_check.c with port/gen.c and the core (.clownmdemu/ and
.musashi/, fetch.sh) for this machine, with no console: once plain, every CPU
access the core's own bus, and once for each fast way build.py has
(GEN_FAST), with that one alone and with them all. Each plays the same game
over the same presses, and the machine's memory, every picture and the sound
must be the same update by update.

With no ROM it plays Dragon's Castle, and a cartridge it writes itself, whose
program does in turn what a direct way to memory could get wrong: it writes
video memory and reads it back; switches the cartridge's banks, under data,
under the code that switches them and under the Z80's window; reads past the
cartridge's end; maps save RAM
over the cartridge, writes it, and maps it out and in again; takes the Z80's
bus and gives it back; and starts a DMA, from work RAM just written and from
a bank just switched, which stops the 68000 while it runs. Each leaves what
it read in work RAM, and the plain core's answers are held to what the
console does, so a test that stopped testing fails too.
"""

import argparse
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402

DRAGON = os.path.join(HERE, "roms", "dragons-castle.md")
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


ANSWERS = {
    "bank 1 says": 0xA001, "bank 5 goes on as": 0xC007, "vram 0": 0x1234, "vram 2": 0x5678,
    "window, bank 1": 0xB001, "window, bank 5": 0xB005, "window, bank 7": 0xB007,
    "last window, bank 8": 0xB008, "past the cartridge's end": 0, "the cartridge at the save RAM": 0xB004, "save RAM": 0x5A,
    "the cartridge again": 0xB004, "save RAM again": 0x5A, "Z80 memory with the bus": 0x31,
    "Z80 memory without the bus": 0, "the Z80's window, bank 7": 7, "DMA from RAM": 0xCAFE,
    "DMA from bank 3": 0xB003,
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


def compile_all(out_dir, plain):
    """gen_check in out_dir, built with the `plain` parts the core's own."""
    os.makedirs(out_dir)
    build.PLAIN[:] = plain
    flags = build.gen_flags("host") + ["-O2", "-I" + os.path.join(build.ROOT, "sdk", "include")]
    sources = [s for s in build.gen_sources("host") if os.path.basename(s) != "gen.c"]
    sources.append(os.path.join(build.PORT, "gen_check.c"))
    jobs, objects = [], []
    for i, src in enumerate(sources):
        obj = os.path.join(out_dir, "%d.o" % i)
        jobs.append(subprocess.Popen([os.environ.get("CC", "cc")] + flags + ["-c", src, "-o", obj]))
        objects.append(obj)
    if any([j.wait() for j in jobs]):
        sys.exit("gen_check did not compile")
    exe = os.path.join(out_dir, "gen_check")
    subprocess.check_call([os.environ.get("CC", "cc"), "-o", exe, *objects, "-lm"])
    return exe


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rom", nargs="?")
    ap.add_argument("--updates", type=int, default=1800)
    ap.add_argument("--press", action="append")
    args = ap.parse_args()
    if not os.path.isdir(build.CLOWN) or not os.path.isdir(build.MUSASHI):
        sys.exit("experiments/retro_go/.clownmdemu or .musashi is missing: run fetch.sh")
    parts = sorted(build.GEN_FAST)
    with tempfile.TemporaryDirectory(prefix="check_gen_") as tmp:
        builds = {"plain": parts, "fast": []}
        builds.update({"fast " + p: [q for q in parts if q != p] for p in parts})
        exes = {n: compile_all(os.path.join(tmp, n.replace(" ", "_")), plain)
                for n, plain in builds.items()}

        def play(rom, updates, presses, ram=0):
            """Every build over the game; the plain one's lines."""
            runs = {n: subprocess.Popen([exe, rom, str(updates)] + presses, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, text=True,
                                        env=dict(os.environ, GEN_RAM=str(ram)))
                    for n, exe in exes.items()}
            out = {n: r.communicate()[0].splitlines() for n, r in runs.items()}
            for n, r in runs.items():
                if r.returncode != 0:
                    sys.exit("%s: the %s build ended with %d" % (os.path.basename(rom), n, r.returncode))
                differ = [a.split()[0] for a, b in zip(out["plain"], out[n]) if a != b]
                if differ or len(out[n]) != len(out["plain"]):
                    sys.exit("%s: the %s build leaves the core's own at update %s, on %d of %d" % (
                        os.path.basename(rom), n, (differ or ["?"])[0], len(differ), updates))
            print("%s: %d updates the same in %s" % (os.path.basename(rom), updates, ", ".join(exes)))
            return out["plain"]

        if args.rom:
            play(args.rom, args.updates, args.press or [])
            return
        # At nine banks, then at two, where save RAM is over the cartridge
        # from the start and most banks are past its end.
        for banks in (BANKS, 2):
            rom, names = cartridge(banks)
            path = os.path.join(tmp, "written-%d.md" % banks)
            with open(path, "wb") as f:
                f.write(rom)
            lines = play(path, 60, [], len(names))
            if banks == BANKS:
                bad = wrong(names, [int(ln.split()[2], 16) for ln in lines if ln.startswith("ram ")])
                if bad:
                    sys.exit("the written cartridge's own answers are not the console's: " + "; ".join(bad))
                print("the written cartridge: %d answers, each the console's" % len(names))
        play(DRAGON, args.updates, args.press or PRESSES)


if __name__ == "__main__":
    main()
