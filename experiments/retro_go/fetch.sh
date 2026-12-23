#!/bin/sh
# Retro-Go at its pin, with the moybyte target's patch applied, midworld's
# gpSP at its pin, and the homebrew ROMs the spike plays, into .src/,
# .gpsp/, .pcsx/ and roms/ (all ignored). No copy is edited: a fix to
# Retro-Go is moybyte.patch, one to gpSP gpsp.patch, one to pcsx-esp32
# pcsx.patch.
set -eu
cd "$(dirname "$0")"
PIN=4ced120669750ca7228fd0414211430c1d923166
if [ ! -d .src ]; then
    git init -q .src
    git -C .src fetch -q --depth 1 https://github.com/ducalex/retro-go.git "$PIN"
    git -C .src checkout -q FETCH_HEAD
    git -C .src apply ../moybyte.patch
    # smsplus carries the ColecoVision's BIOS, which is not its to license:
    # the cart plays no ColecoVision, so it goes.
    echo 'const unsigned char ColecoVision_BIOS[1];' \
        > .src/retro-core/components/smsplus/coleco_bios.h
fi
# midworld/gpsp: libretro's gpSP with the RV32 JIT (GPL-2.0-or-later, its
# RV32 headers GPL-3.0-or-later), the GBA module's core (port/gba.c).
GPSP_PIN=3f112aec2417bc0bf9656f265b29e62516b42fac
if [ ! -d .gpsp ]; then
    git init -q .gpsp
    git -C .gpsp fetch -q --depth 1 https://github.com/midworld/gpsp.git "$GPSP_PIN"
    git -C .gpsp checkout -q FETCH_HEAD
    git -C .gpsp apply ../gpsp.patch
fi
# midworld/pcsx-esp32: PCSX ReARMed for the P4 (GPL-3.0; its core
# GPL-2.0-or-later) with its RV32 recompiler, the PlayStation module's core
# (port/ps1.c), and the two of its submodules the core builds with.
PCSX_PIN=dd84609b375ce9064125cc8558df673862d76758
if [ ! -d .pcsx ]; then
    git init -q .pcsx
    git -C .pcsx fetch -q --depth 1 https://github.com/midworld/pcsx-esp32.git "$PCSX_PIN"
    git -C .pcsx checkout -q FETCH_HEAD
    git -C .pcsx submodule -q update --init \
        components/pcsx/core/deps/libretro-common components/pcsx/core/deps/libchdr
    git -C .pcsx apply ../pcsx.patch
fi
mkdir -p roms
[ -f roms/cgb-acid2.gbc ] || curl -sSL -o roms/cgb-acid2.gbc \
    https://github.com/mattcurrie/cgb-acid2/releases/download/v1.1/cgb-acid2.gbc
[ -f roms/cgb-acid2.png ] || curl -sSL -o roms/cgb-acid2.png \
    https://raw.githubusercontent.com/mattcurrie/cgb-acid2/master/img/reference.png
[ -f roms/ucity.gbc ] || curl -sSL -o roms/ucity.gbc \
    https://github.com/AntonioND/ucity/releases/download/v1.3/ucity.gbc
# Thwaite (GPL-3.0), a homebrew NES game, for the NES core.
[ -f roms/thwaite.nes ] || curl -sSL -o roms/thwaite.nes \
    https://github.com/pinobatch/thwaite-nes/releases/download/v0.04/thwaite.nes
# 2048 (BSD-3-Clause), a homebrew Master System game, for the SMS core.
[ -f roms/2048.sms ] || curl -sSL -o roms/2048.sms \
    https://raw.githubusercontent.com/grz0zrg/2048-sms/master/2048.sms
# PCE Mouse Test (MIT), a homebrew PC Engine program, for the PC Engine core.
[ -f roms/pce_mouse.pce ] || curl -sSL -o roms/pce_mouse.pce \
    https://raw.githubusercontent.com/dshadoff/PCE_Mouse_Test/main/src/pce_mouse.pce
# jsmolka's GBA test ROMs (MIT): the CPU's ARM and Thumb instructions and the
# memory, each drawing the number of the first test that failed, or none.
GBA_TESTS=a7113b67e63f83a9b321696ddd7042ccfad6c881
for t in arm thumb memory; do
    [ -f roms/$t.gba ] || curl -sSL -o roms/$t.gba \
        https://raw.githubusercontent.com/jsmolka/gba-tests/$GBA_TESTS/$t/$t.gba
done
# uCity Advance (its code GPL-3.0-only, its music the Mod Archive's
# distribution licence), a homebrew GBA game, for the GBA module.
[ -f roms/ucity-advance.gba ] || curl -sSL -o roms/ucity-advance.gba \
    https://github.com/AntonioND/ucity-advance/releases/download/v1.0.3/ucity-advance-v1.0.3.gba
# JaCzekanski's PS1 tests (MIT), each on a disc of its own (an ISO with a
# SYSTEM.CNF), booted by the core's HLE BIOS: animated-triangle, the
# PlayStation module's homebrew disc; cop, gte-fuzz and the GTE's test-all,
# which the recompiler is held to (check_ps1.py --rec); and the GPU's
# benchmark, for the renderer's thread (check_ps1.py).
PS1_TESTS="triangle:gpu/animated-triangle/animated-triangle cop:cpu/cop/cop
    gte-fuzz:gte-fuzz/gte-fuzz gte:gte/test-all/test-all benchmark:gpu/benchmark/benchmark"
t=
for d in $PS1_TESTS; do
    [ -f "roms/ps1-${d%%:*}.iso" ] && continue
    if [ -z "$t" ]; then
        t=$(mktemp -d)
        curl -sSL -o "$t/tests.zip" \
            https://github.com/JaCzekanski/ps1-tests/releases/download/build-158/tests.zip
    fi
    unzip -q -o "$t/tests.zip" "${d#*:}.exe" -d "$t"
    rm -rf "$t/disc"
    mkdir "$t/disc"
    cp "$t/${d#*:}.exe" "$t/disc/PSX.EXE"
    printf 'BOOT = cdrom:\\PSX.EXE;1\r\nTCB = 4\r\nEVENT = 10\r\nSTACK = 801FFFF0\r\n' \
        > "$t/disc/SYSTEM.CNF"
    genisoimage -quiet -V "$(echo "${d%%:*}" | tr a-z- A-Z_)" -o "roms/ps1-${d%%:*}.iso" "$t/disc"
done
[ -z "$t" ] || rm -rf "$t"
