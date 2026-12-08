# native/moy_installer: the installer in the factory partition

The one-slot consoles (#111) run the OS from `ota_0` and keep this app in
`factory`: it copies a new OS into the slot, from a card the OS staged or
from the network, and boots it. `docs/installer_2026-12.md` is the
design (the sources, the boot ladder, the tables); this file is the code's
map.

## What is here

- `moy_install.h` / `moy_install.c`: the decisions in pure C over a port's
  operations: the manifest's judge, the install's order of operations (THE
  ORDER IS THE INVARIANT in the header) and the boot ladder.
  `tests/test_moy_installer.py` compiles them on the host and runs the order
  as a state machine, cut and failed at every operation, for a card's source
  and a streamed one.
- `app/`: the ESP-IDF project, the port. `installer_main.c` (the slot, the
  boot, the boot count, the console, the loop), `installer_card.c` (the
  card), `installer_net.c` (the network: the OS's request in NVS, its saved
  networks read from the card or its internal LittleFS, the station, the
  stream with its resume), `installer_screen.c` over a panel's `screen_*.c`
  (the screen).

## Taken, not copied

The installer links the OS's own bodies: `native/moy_net/moy_ota.c` and
`native/moy_spine/moy_json.c` judge the manifest under the baked keys;
`native/moy_sd` brings the card up on the bus the board's profile names
(`native/moy_kernel/moy_board.c` over the generated `moy_board.gen.h`);
`native/moy_gfx`'s `moy_splash` draws the kernel's boot splash with a status
line and a track. A panel's facts are the OS's: the Guition S3's AXS15231B
from `firmware/guition_jc3248w535/native/moy_axs/moy_axs_panel.h`, a P4's
DSI panel from `native/p4/moy_dsi/moy_dsi_panel.h`. Only the panel's
bring-up and its present are the installer's own, because the OS's drivers
are MicroPython modules with a flush engine the installer does not need.

## The build

`tools/esp32_build_lib.sh`'s `moybyte_build_installer`, from a board's
`build.sh` after the OS image, into `<board>/.build/installer`, out to
`dist/<board>/moybyte_<board>_installer.bin`. `tools/installer_build.py
config` writes its inputs from the board's files: the profile, the hardware
defines that choose the card's bus, the screen's geometry
(`MOY_KERNEL_PANEL_*` from mpconfigboard.h), a DSI panel's name, and the
sdkconfig fragments in order (the OS's own list from mpconfigboard.cmake,
the board's partition table, then `app/sdkconfig.installer`, the
installer's last word). ESP-IDF's FatFS has no exFAT option, so the build
takes a copy of the component with `FF_FS_EXFAT` on.

A board gains an installer by board.toml's `[installer]`: its `screen`
(`axs15231b` or `dsi`), its `net` (`native`: the chip's own radio; none
reads the card alone) and `headroom_floor_kib`, the part of `factory` it
keeps free (`tools/installer_build.py place` fails the build under it). A
board without that table builds none. The version string the build gives it
(`installer_build.speaks`) is what the OS reads to know its sources.

## The console

Lines on the USB-Serial/JTAG, `MOYINST ` first: `boot`, `screen up` or
`screen none: <step>`, `card: <why>`, `joining <ssid>`, `joined <ssid>`,
`join <ssid>: <why>`, `network: <why>`, `http <status> at <offset>`,
`download stopped at <offset>`, `resume at <offset>: <why>`,
`resumed at <offset>`, `refused <source>: <why>`, `progress <stage>
<permille>`, `installed <source> <bytes> B in <ms> ms`, `failed <source>:
<why>`, `boot slot state=<n>` and `waiting: ...`. It answers two
lines: `state` (the slot's state, whether its image verifies, the boot count,
the screen) and `shot` (the framebuffer, every eighth pixel of every eighth
row, as hex: `MOYINST shot W H swap=S`, then H lines).
