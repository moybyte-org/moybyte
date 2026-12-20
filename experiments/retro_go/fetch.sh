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
