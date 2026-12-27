"""The Mega Drive module's Z80, MAME's, against the one clownmdemu has.

    python3 experiments/retro_go/gen_z80_check.py

Builds port/gen_z80_check.cpp for this machine and runs every opcode of every
prefix on both, 400 times each from random registers and memory, with
interrupts on and off and the interrupt line up and down: registers, flags,
program counter, memory and T-states must agree but where KNOWN says they do
not. A difference that is not in it fails, and so does one of its that is gone.

Then random loops run turn by turn and with the turns of those that only wait
gone over (port/gen_z80.cpp): the same registers, memory and time after.

In each of them MAME's is the one the Z80's papers support. "The manual" is
Zilog's Z80 CPU User Manual (UM0080), whose tables have every time below;
"ZEXALL" is the exerciser z80_check.py plays through this same MAME core,
whose sums are a real Z80's and cover flags and results, but no times.
"""

import collections
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402

BLOCK = {"registers", "flags"}
ALL = range(256)
IXD = [o for o in ALL if o & 0xC0 != 0x40]              # of a DD CB or FD CB: all but BIT
IXD_M = [o for o in IXD if o & 7 == 6]                  # with no register taking the result too

# The name: whose side the papers take and where, then the prefixes, the
# opcodes, what differs, and how many T-states MAME's takes over clownmdemu's.
KNOWN = {
    "HALT waits for the interrupt": (
        "MAME's: the manual, HALT; clownmdemu goes on to the next instruction",
        ("-", "dd", "fd"), [0x76], {"pc"}, 0),
    "IN A,(n) reads the port": (
        "MAME's: the manual, IN A,(n), 11 T-states; clownmdemu leaves A",
        ("-", "dd", "fd"), [0xDB], {"registers"}, 4),
    "OUT (n),A takes its time": (
        "MAME's: the manual, OUT (n),A, 11 T-states", ("-", "dd", "fd"), [0xD3], set(), 4),
    "IN r,(C) reads the port": (
        "MAME's: the manual, IN r,(C), 12 T-states and the flags by what was read",
        ("ed",), [o for o in range(0x40, 0x80, 8) if o != 0x70], {"registers", "flags"}, 4),
    "IN (C) sets the flags": (
        "MAME's: ED 70 as IN r,(C) without the register", ("ed",), [0x70], {"flags"}, 4),
    "OUT (C),r takes its time": (
        "MAME's: the manual, OUT (C),r, 12 T-states", ("ed",), range(0x41, 0x80, 8), set(), 4),
    "INI, IND": (
        "MAME's: the manual, 16 T-states; clownmdemu does nothing",
        ("ed",), [0xA2, 0xAA], BLOCK | {"memory"}, 8),
    "OUTI, OUTD": (
        "MAME's: the manual, 16 T-states; clownmdemu does nothing", ("ed",), [0xA3, 0xAB], BLOCK, 8),
    "INIR, INDR, OTIR, OTDR": (
        "MAME's: the manual, 21 T-states and again; clownmdemu does nothing",
        ("ed",), [0xB2, 0xB3, 0xBA, 0xBB], BLOCK | {"memory", "pc"}, 13),
    "CPI, CPD, CPIR, CPDR take 16, or 21 to go again": (
        "MAME's: the manual; clownmdemu's are 3 short", ("ed",), [0xA1, 0xA9, 0xB1, 0xB9], set(), 3),
    "LD A,I and LD A,R give the interrupt flag in P/V": (
        "MAME's: the manual, both; clownmdemu has it as not done", ("ed",), [0x57, 0x5F], {"flags"}, 0),
    "BIT b,(IX+d) and (IY+d) take 20": (
        "MAME's: the manual; clownmdemu's 19 for the opcodes beside the documented one, which run the same",
        ("ddcb", "fdcb"), [o for o in range(0x40, 0x80) if o & 7 != 6], set(), 1),
    "rotates, RES and SET on (IX+d) and (IY+d) with a register take 23": (
        "MAME's: undocumented opcodes, of the time the manual gives the documented ones",
        ("ddcb", "fdcb"), [o for o in IXD if o & 7 != 6], set(), 1),
    "rotates, RES and SET on (IX+d) take 23": (
        # The one difference known to be heard: sound drivers that use these
        # play their notes by about a millisecond elsewhere.
        "MAME's: the manual; clownmdemu has the time right for (IY+d) and 26 for (IX+d)",
        ("ddcb",), IXD_M, set(), -3),
}


def compile_check(out_dir):
    inc = ["-I" + d for d in (os.path.join(build.PORT, "mame"), build.PORT, build.MAME, build.CLOWN)]
    own = os.path.join(out_dir, "clownz80.o")
    exe = os.path.join(out_dir, "gen_z80_check")
    subprocess.check_call([os.environ.get("CC", "cc"), "-c", "-O1", "-w", *inc,
                           os.path.join(build.CLOWN, build.CLOWN_Z80), "-o", own])
    subprocess.check_call([os.environ.get("CXX", "c++"), "-O1", "-w", *inc,
                           os.path.join(build.PORT, "gen_z80_check.cpp"), own, "-o", exe])
    return exe


def main():
    if not all(os.path.isdir(d) for d in (build.CLOWN, build.MAME)):
        sys.exit("experiments/retro_go/.clownmdemu or .mame is missing: run fetch.sh")
    expect = {(p, o): name for name, row in KNOWN.items() for p in row[1] for o in row[2]}
    with tempfile.TemporaryDirectory(prefix="gen_z80_") as tmp:
        exe = compile_check(tmp)
        rows = subprocess.check_output([exe], text=True).splitlines()
        waits = subprocess.run([exe, "waits"], stdout=subprocess.PIPE, text=True)
        print(waits.stdout.strip())
        if waits.returncode != 0:
            sys.exit("a loop that only waits ends otherwise with its turns gone over")
    bad, seen, quiet, same = [], collections.Counter(), 0, 0
    for row in rows:
        prefix, op, *n = row.split()
        regs, flags, pc, mem, extra, clown, mame = map(int, n)
        got = ({w for w, k in (("registers", regs), ("flags", flags), ("pc", pc), ("memory", mem)) if k},
               mame - clown)
        name = expect.get((prefix, int(op, 16)))
        want = (set(KNOWN[name][3]), KNOWN[name][4]) if name else (set(), 0)
        if got != want:
            bad.append("%s %s: %s, %+d T-states%s" % (
                prefix, op, ", ".join(sorted(got[0])) or "the same", got[1],
                " and not as %r says" % name if name else ", which is not a known difference"))
        seen[name] += 1
        quiet += extra != 0
        same += name is None
    if bad:
        sys.exit("\n".join(bad))
    print("%d opcodes: %d the same, but %d leave bits 3 and 5 of the flags as a real Z80 does (ZEXALL) and "
          "clownmdemu's leaves them 0" % (len(rows), same, quiet))
    for name, row in KNOWN.items():
        print("%3d  %s. %s" % (seen[name], name, row[0]))


if __name__ == "__main__":
    main()
