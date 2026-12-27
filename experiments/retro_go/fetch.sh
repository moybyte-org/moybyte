#!/bin/sh
# Retro-Go at its pin, with the moybyte target's patch applied, midworld's
# gpSP and pcsx-esp32, clownmdemu, Musashi, Supafaust, MAME's Z80
# and Nestopia's games at theirs, and the homebrew ROMs the spike plays, into
# .src/, .gpsp/, .pcsx/, .clownmdemu/, .musashi/, .faust/, .mame/,
# .nestopia/ and roms/ (all ignored). No copy is edited: a fix to Retro-Go is
# moybyte.patch, one to gpSP gpsp.patch, one to pcsx-esp32 pcsx.patch, one to
# clownmdemu clownmdemu.patch, one to Musashi musashi.patch, one to Supafaust
# faust.patch, one to MAME's Z80 mame.patch. With --sources, no ROM: what a module is built of alone.
set -eu
cd "$(dirname "$0")"
# What the GPL asks of a changed file: that it says so, and when.
changed() {     # the tree, what changed it
    for f in $(git -C "$1" diff --ignore-submodules --diff-filter=d --name-only); do
        printf '\n/* Changed for Moybyte by %s, December 2026. */\n' "$2" >> "$1/$f"
    done
}
# A tree is fetched once, so one made with another patch than today's would
# build what nobody means: it is said, and the tree left to whoever edits it.
patched() {     # the tree, its patch
    sum=$(sha256sum < "$2")
    if [ -d "$1" ] && [ "$(cat "$1/.git/patched" 2>/dev/null)" != "$sum" ]; then
        echo "fetch.sh: $1 was made with another $2: delete it and run this again" >&2
        exit 1
    fi
}
made() {
    sha256sum < "$2" > "$1/.git/patched"
}
PIN=4ced120669750ca7228fd0414211430c1d923166
patched .src moybyte.patch
if [ ! -d .src ]; then
    git init -q .src
    git -C .src fetch -q --depth 1 https://github.com/ducalex/retro-go.git "$PIN"
    git -C .src checkout -q FETCH_HEAD
    git -C .src apply ../moybyte.patch
    # smsplus carries the ColecoVision's BIOS, which is not its to license:
    # the cart plays no ColecoVision, so it goes.
    echo 'const unsigned char ColecoVision_BIOS[1];' \
        > .src/retro-core/components/smsplus/coleco_bios.h
    # Its fonts, whose terms do not let them be sold by themselves: the
    # modules' text is in the console's own (port/console_font.c).
    rm .src/components/retro-go/fonts/*.c
    # nofrendo is under the GNU Library GPL, version 2, whose section 3 lets a
    # copy be taken under the GPL's version 2 once its notices say that one.
    grep -rlZ "Library General" .src/retro-core/components/nofrendo | xargs -0 \
        sed -i 's/GNU Library General/GNU General/; s/^\*\* Library General Public/** General Public/'
    changed .src "moybyte.patch and fetch.sh"
    made .src moybyte.patch
fi
# The NES module's table of games, made from Nestopia UE's database
# (GPL-2.0-or-later) in the place of Mesen's, a GPL-3.0 program's, which the
# GPL-2.0 alone of Retro-Go does not go with (nes_database.py).
NESTOPIA_PIN=7b5c87d8dc3c817211545449683d1fcd897324ca
if [ ! -f .nestopia/NstDatabase.xml ]; then
    mkdir -p .nestopia
    curl -fsSL -o .nestopia/NstDatabase.xml.new \
        "https://raw.githubusercontent.com/0ldsk00l/nestopia/$NESTOPIA_PIN/NstDatabase.xml"
    mv .nestopia/NstDatabase.xml.new .nestopia/NstDatabase.xml
fi
python3 nes_database.py .nestopia/NstDatabase.xml \
    > .src/retro-core/components/nofrendo/database.h
# SMS PLUS'S Z80. The one it came with (cpu/) is Juergen Buchmueller's as
# freeware "for non-commercial purposes", which no GPL program may take in:
# it goes. In its place the same author's Z80 as MAME gives it, BSD-3-Clause:
# the file as it is in MAME 0.172, the first release under these terms
# ("This license does not apply to prior versions of MAME", its LICENSE.md),
# which port/moy_z80.cpp fits to SMS Plus. mame.patch changes nothing until
# port/gen_z80.cpp sets its define.
rm -rf .src/retro-core/components/smsplus/cpu
MAME_PIN=f67cb62dbcd3f6158e3c9187b1bd8719c8c5a955
patched .mame mame.patch
if [ ! -f .mame/z80.cpp ]; then
    mkdir -p .mame/.git
    curl -fsSL -o .mame/z80.cpp.new \
        "https://raw.githubusercontent.com/mamedev/mame/$MAME_PIN/src/devices/cpu/z80/z80.cpp"
    echo "a51ba7359adabf39fc75de06126800a09633ed4a7d699a6bc80059f406e4d487  .mame/z80.cpp.new" \
        | sha256sum -c --quiet
    patch -s .mame/z80.cpp.new mame.patch
    printf '\n/* Changed for Moybyte by mame.patch, December 2026. */\n' >> .mame/z80.cpp.new
    mv .mame/z80.cpp.new .mame/z80.cpp
    made .mame mame.patch
fi
# midworld/gpsp: libretro's gpSP with the RV32 JIT (GPL-2.0-or-later, its
# RV32 headers GPL-3.0-or-later), the GBA module's core (port/gba.c).
GPSP_PIN=3f112aec2417bc0bf9656f265b29e62516b42fac
patched .gpsp gpsp.patch
if [ ! -d .gpsp ]; then
    git init -q .gpsp
    git -C .gpsp fetch -q --depth 1 https://github.com/midworld/gpsp.git "$GPSP_PIN"
    git -C .gpsp checkout -q FETCH_HEAD
    git -C .gpsp apply ../gpsp.patch
    changed .gpsp gpsp.patch
    # Its open BIOS as it comes is built already, by a compiler it does not
    # name, and draws a logo: gba_bios.py builds the source without that.
    (cd .gpsp && rm bios/open_gba_bios.bin bios/source/logo* bios/Makefile bios_data.S)
    made .gpsp gpsp.patch
fi
# midworld/pcsx-esp32: PCSX ReARMed for the P4 (GPL-3.0; its core
# GPL-2.0-or-later) with its RV32 recompiler, the PlayStation module's core
# (port/ps1.c), and the two of its submodules the core builds with.
PCSX_PIN=dd84609b375ce9064125cc8558df673862d76758
patched .pcsx pcsx.patch
if [ ! -d .pcsx ]; then
    git init -q .pcsx
    git -C .pcsx fetch -q --depth 1 https://github.com/midworld/pcsx-esp32.git "$PCSX_PIN"
    git -C .pcsx checkout -q FETCH_HEAD
    git -C .pcsx submodule -q update --init \
        components/pcsx/core/deps/libretro-common components/pcsx/core/deps/libchdr
    git -C .pcsx apply ../pcsx.patch
    changed .pcsx pcsx.patch
    made .pcsx pcsx.patch
fi
# clownmdemu, Clownacy's Mega Drive emulator (AGPL-3.0-or-later), the Mega
# Drive module's core (port/gen.c), with its submodules: clown68000 and
# clownz80, his and under the same licence, and clowncommon, 0BSD. The Mega
# CD boot ROM it carries goes: a built program whose source is not in it,
# which the core reads only with a Mega CD, and the cart plays none.
# clownmdemu.patch changes nothing until its two defines are set (build.py).
CLOWN_PIN=f6af78d392f0068f4fb5ac066a7df0c1fb081e48
patched .clownmdemu clownmdemu.patch
if [ ! -d .clownmdemu ]; then
    git init -q .clownmdemu
    git -C .clownmdemu fetch -q --depth 1 https://github.com/Clownacy/clownmdemu-core.git "$CLOWN_PIN"
    git -C .clownmdemu checkout -q FETCH_HEAD
    git -C .clownmdemu submodule -q update --init --recursive --depth 1
    git -C .clownmdemu apply ../clownmdemu.patch
    changed .clownmdemu clownmdemu.patch
    printf '0\n\n/* Changed for Moybyte by fetch.sh, December 2026. */\n' \
        > .clownmdemu/source/mega-cd-boot-rom.c
    made .clownmdemu clownmdemu.patch
fi
# Musashi, Karl Stenerud's 68000 (MIT), the Mega Drive module's CPU
# (port/gen_m68k.c), with musashi.patch applied, whose quicker ways change
# nothing until gen_m68kconf.h sets their defines. Its FPU and MMU go with the
# SoftFloat they are made of, whose terms are its own: a 68000 has neither.
MUSASHI_PIN=313ebf1bd9f4d0d93341eb5ce21fd8a119e9dbdd
patched .musashi musashi.patch
if [ ! -d .musashi ]; then
    git init -q .musashi
    git -C .musashi fetch -q --depth 1 https://github.com/kstenerud/Musashi.git "$MUSASHI_PIN"
    git -C .musashi checkout -q FETCH_HEAD
    git -C .musashi apply ../musashi.patch
    changed .musashi musashi.patch
    made .musashi musashi.patch
fi
rm -rf .musashi/softfloat .musashi/m68kfpu.c .musashi/m68kmmu.h
# libretro/supafaust: Mednafen's snes_faust core (GPL-2.0-or-later; the files
# of it that say nothing GPL-2.0, its COPYING), the Super Nintendo module's
# (port/faust/).
FAUST_PIN=642d1d1b6684aa7e306a02a89885f3f5456a5157
patched .faust faust.patch
if [ ! -d .faust ]; then
    git init -q .faust
    git -C .faust fetch -q --depth 1 https://github.com/libretro/supafaust.git "$FAUST_PIN"
    git -C .faust checkout -q FETCH_HEAD
    git -C .faust apply ../faust.patch
    changed .faust faust.patch
    made .faust faust.patch
fi
[ "${1:-}" != "--sources" ] || exit 0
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
# ZEXALL for the Master System (GPL-2.0-or-later), which tries the Z80's
# instructions and their flags, for z80_check.py.
if [ ! -f roms/zexall.sms ]; then
    t=$(mktemp -d)
    curl -fsSL -o "$t/zexall.zip" \
        https://github.com/maxim-zhao/zexall-sms/releases/download/v0.21/ZEXALL-SMS-0.21.zip
    echo "704e39402516fba832b923395c7579b617896e1f00d2f036696342ab4b5fde7c  $t/zexall.zip" \
        | sha256sum -c --quiet
    unzip -q "$t/zexall.zip" zexall.sms -d roms
    rm -rf "$t"
fi
# inidisp_hammer_0f of undisbeliever's SNES test ROMs (MIT): a background and
# sprites, for the Super Nintendo's core.
if [ ! -f roms/snes_hammer.sfc ]; then
    t=$(mktemp -d)
    curl -fsSL -o "$t/tests.zip" \
        https://github.com/undisbeliever/snes-test-roms/releases/download/v20210217/snes-test-roms-20210217.zip
    echo "00945927bee494317663accaeb21d854b6cdfef674813e6c119877a8eeacb1c4  $t/tests.zip" \
        | sha256sum -c --quiet
    unzip -q -p "$t/tests.zip" snes-test-roms/inidisp_hammer_0f.sfc > roms/snes_hammer.sfc
    rm -rf "$t"
fi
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
# Dragon's Castle (zlib), Javier Degirolmo's homebrew Mega Drive platformer,
# its sound driver his Echo (zlib), for the Mega Drive module.
DRAGON=72ef51b648ee1e5bd1a7e9c6731b95f16cce7f28
if [ ! -f roms/dragons-castle.md ]; then
    curl -fsSL -o roms/dragons-castle.md.new \
        "https://raw.githubusercontent.com/sikthehedgehog/dragon/$DRAGON/witch.bin"
    echo "c44c1d349ac7835b9a410ef3f58e9800897726c72be646208cf62dc9c8e0b975  roms/dragons-castle.md.new" \
        | sha256sum -c --quiet
    mv roms/dragons-castle.md.new roms/dragons-castle.md
fi
