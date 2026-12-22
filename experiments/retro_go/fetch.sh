#!/bin/sh
# Retro-Go at its pin, with the moybyte target's patch applied, and the
# homebrew ROMs the spike plays, into .src/ and roms/ (both ignored).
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
