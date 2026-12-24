#!/usr/bin/env python3
"""Build the GBA module's BIOS, port/gba_bios/bios.bin, from its source.

    python3 experiments/retro_go/gba_bios.py            build it
    python3 experiments/retro_go/gba_bios.py --check    ...and hold the one here to it

It is gpSP's open BIOS (Normmatt's, after the VBA and VBA-M teams';
GPL-2.0-or-later), .gpsp/bios/source, less its logo, with port/gba_bios/ in
the place of libtonc and the logo. gpSP brings it built, by a toolchain it
does not name; fetch.sh leaves that one out. The compiler is the GNU Arm
Embedded Toolchain 9-2020-q2-update (gcc 9.3.1), which
developer.arm.com still gives: the bytes here are that one's, and another's
are a BIOS too. The file is kept in the repository because no other part of
Retro needs an Arm compiler.
"""

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, ".gpsp", "bios", "source")
OURS = os.path.join(HERE, "port", "gba_bios")
OUT = os.path.join(OURS, "bios.bin")
FILES = ("core.s", "divide.s", "helper.arm.c", "reset.s", "softwareinterrupts.c")
VERSION = "9.3.1 20200408"
PLACES = ("/opt/gcc-arm-none-eabi-9-2020-q2-update/bin",)
# The source's own flags (its Makefile's), and nothing of a C library's.
FLAGS = ["-O2", "-mcpu=arm7tdmi", "-mtune=arm7tdmi", "-mthumb-interwork", "-fomit-frame-pointer",
         "-ffast-math", "-std=c99", "-ffreestanding", "-w"]


def compiler():
    """The toolchain's gcc, or None."""
    for at in (shutil.which("arm-none-eabi-gcc"),) + tuple(p + "/arm-none-eabi-gcc" for p in PLACES):
        if at and os.path.isfile(at):
            said = subprocess.run([at, "--version"], capture_output=True, text=True).stdout
            if VERSION in said.split("\n", 1)[0]:
                return at
    return None


def build(gcc):
    with tempfile.TemporaryDirectory(prefix="gba_bios_") as tmp:
        objs = []
        for path in [os.path.join(SOURCE, f) for f in FILES] + [os.path.join(OURS, "start.c")]:
            objs.append(os.path.join(tmp, os.path.basename(path) + ".o"))
            flags = ["-mthumb-interwork", "-Wa,--no-warn"] if path.endswith(".s") else FLAGS + ["-I" + OURS]
            subprocess.check_call([gcc, *flags, "-c", path, "-o", objs[-1]])
        elf, out = os.path.join(tmp, "bios.elf"), os.path.join(tmp, "bios.bin")
        subprocess.check_call([gcc, "-nostdlib", "-T", os.path.join(OURS, "bios.ld"), *objs, "-o", elf])
        subprocess.check_call([gcc[:-len("gcc")] + "objcopy", "-O", "binary", elf, out])
        with open(out, "rb") as f:
            return f.read()


def main():
    gcc = compiler()
    if gcc is None:
        sys.exit("gba_bios.py: no arm-none-eabi-gcc %s here" % VERSION)
    data = build(gcc)
    if "--check" in sys.argv[1:]:
        with open(OUT, "rb") as f:
            if f.read() != data:
                sys.exit("gba_bios.py: port/gba_bios/bios.bin is not what its source builds")
    else:
        with open(OUT, "wb") as f:
            f.write(data)
    print("port/gba_bios/bios.bin: %d bytes" % len(data))


if __name__ == "__main__":
    main()
