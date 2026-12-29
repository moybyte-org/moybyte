# native/moy_installer: the installer in the factory partition

The one-slot consoles (#385) run the OS from `ota_0` and keep this app in
`factory`: it copies a new OS into the slot, from a card the OS staged or
from the network, and boots it. This file is the design (the sources, the
order of operations, the boot ladder, the tables, the OS's side, what the
other consoles need; dated 2026-12) and the code's map. The owner's
decisions are #385's, and so are the measurements (sizes, times, the failure
runs). The Guition S3 and the Guition P4 run it (2026-12-08), the T-Deck,
the CoreS3 and the Waveshare P4 too (2026-12-09).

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
  (the screen: `screen_axs.c`, `screen_dsi.c`, and `screen_lcd.c` for the
  SPI handhelds, whose header says how the panel, the card and the T-Deck's
  radio share one bus), `installer_power.c` (the battery's floor). `tools/installer_screens.py OUT_DIR [BOARD ...]` builds
  `installer_screen.c`'s picture on the host at each board's geometry and
  writes every screen the installer shows as a PNG, failing one whose text
  reaches the glass's edge (`tests/test_installer_screens.py`).

## Taken, not copied

The installer links the OS's own bodies: `native/moy_net/moy_ota.c` and
`native/moy_spine/moy_json.c` judge the manifest under the baked keys;
`native/moy_sd` brings the card up on the bus the board's profile names
(`native/moy_kernel/moy_board.c` over the generated `moy_board.gen.h`);
`native/moy_gfx`'s `moy_splash` draws the kernel's boot splash with a status
line and a track. A panel's facts are the OS's: the Guition S3's AXS15231B
from `firmware/guition_jc3248w535/native/moy_axs/moy_axs_panel.h`, a P4's
DSI panel from `native/p4/moy_dsi/moy_dsi_panel.h`, the T-Deck's ST7789 and
the CoreS3's ILI9342C from `native/moy_lcd/moy_lcd_panel.h`; the CoreS3's
rails and its gauge are `firmware/m5stack_cores3_se/native/moy_cores3`'s
plain-C half (`moy_cores3.h`) over the kernel's I2C bus
(`native/moy_kernel/moy_bus.c`). Only the panel's bring-up and its present
are the installer's own, because the OS's drivers are MicroPython modules
with a flush engine the installer does not need.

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
(`axs15231b`, `dsi`, `st7789` or `ili9342`), its `net` (`native`: the chip's
own radio; `hosted`: a P4's C6 over ESP-Hosted; none reads the card alone),
`headroom_floor_kib`, the part of `factory` it keeps free
(`tools/installer_build.py place` fails the build under it), where the board
has a gauge `battery_floor_mv` (the board.toml says why its number), and
where its panel needs the board's own rails (`MOY_LCD_BOARD_HOOKS`)
`board_c`, the C that brings them up. A board without that table builds
none. The version string the build gives it
(`installer_build.speaks`, `moyinst1 card net hosted=2.12.12`) is what the OS
reads to know its sources and, over ESP-Hosted, the host it carries.

A `hosted` installer builds the OS build's own copies of `esp_hosted` and
`esp_wifi_remote` (the versions and patches the OS image carries), linked
into the installer's components (`installer_build.link_hosted`), with the
component manager off, and takes its SDIO and ESP-Hosted settings from the
OS's sdkconfig fragments like everything else.

## The console

Lines on every console the image has (the USB-Serial/JTAG, and the UART
where the board's console is one: the Waveshare P4's CH343), `MOYINST `
first: `boot`, `screen up` or
`screen none: <step>`, `card: <why>`, `joining <ssid>`, `joined <ssid>`,
`join <ssid>: <why>`, `network: <why>`, `http <status> at <offset>`,
`download stopped at <offset>`, `resume at <offset>: <why>`,
`resumed at <offset>`, `refused <source>: <why>`, `progress <stage>
<permille>`, `installed <source> <bytes> B in <ms> ms`, `failed <source>:
<why>`, `boot slot state=<n>` and `waiting: ...`. It answers two
lines: `state` (the slot's state, whether its image verifies, the boot count,
the screen) and `shot` (the framebuffer, every eighth pixel of every eighth
row, as hex: `MOYINST shot W H swap=S`, then H lines).

## 1. The installer

A plain ESP-IDF app (`native/moy_installer/`, whose README is its authority),
built by each board's build from the board's own files: its profile (the
card's bus, the panel's pins), its sdkconfig fragments and its screen's
geometry, and written into the cable image's `factory` by the build, whose
guard fails an installer that leaves less of the partition free than
board.toml's `[installer] headroom_floor_kib`. It is flashed at the cable
install and never written by an OS update. Its version string says what it
reads (`moyinst1 card net`), which the OS asks before it offers an install
(`moy_ota.h`, THE INSTALLER). It judges a manifest with `native/moy_net/moy_ota.c`
under the baked keys, exactly as the OS does, and shows its progress on the
kernel's boot splash (`native/moy_gfx`'s `moy_splash`).

Its sources, in order:

1. **The card**: `update/new.bin` and its manifest `update/new.json`, written
   by the OS after it downloaded and verified them, on the board's own card
   bus (`native/moy_sd`), FAT or exFAT as the OS reads cards. An installed
   pair becomes `update/cur.bin` and `cur.json`, and the pair installed
   before it `update/old.bin` and `old.json`: the previous image, which the
   installer writes back when the slot fails (below). A console that keeps
   Settings' Use SD card off (the kernel's NVS key, `moy_boot.h`) has its
   card left alone here too: no update, saved networks or previous image is
   read from it.
2. **The network**, when no card holds an update and the board's
   `[installer] net` names one (the S3 consoles' own radio, a P4's C6):
   the OS asked
   for an install (section 2) and the installer joins the saved network and
   fetches the image itself; or the slot cannot boot and the channel offers
   another image (below).

**The order of operations is the invariant** (`native/moy_installer/moy_install.h`,
held by `tests/test_moy_installer.py` with the run cut after every operation):

1. The manifest judged (board, signature), its size inside the slot, the
   battery not low where a board has a gauge; from a card, the staged image's
   SHA-256 the manifest's, before anything is erased. A low battery
   (`MOY_INST_LOW`) refuses nothing: the screen asks for a charger, the
   slot is not booted back, and the same source is taken up at the next poll
   once the cell reads above the floor.
2. The next boot points at `factory` (`esp_ota_set_boot_partition`, which
   for the factory partition erases `otadata`), and is checked to.
3. Erase the image's span of `ota_0`, write it (from the network as it
   streams), read it back through the flash and hash it against the
   manifest, then `esp_image_verify` the slot.
4. Only then the next boot points at `ota_0`; the source is consumed (the
   card's `cur.*` renamed `old.*` and its `new.*` renamed `cur.*`, the network
   request forgotten); restart.

A cut anywhere before step 4 boots the installer again (otadata is erased),
which finds its source again and starts over. A cut between the boot's move
and the source's consumption boots the new OS with the source still there:
the OS forgets a network request once it confirms itself, and a card's
manifest is taken off before the OS stages the next image.
A card's image is whole before the erase, so a bad one is refused with the
slot untouched. A streamed image cannot be: a download that breaks or bytes
that are not the manifest's are found after the erase, and the boot stays the
installer's until a download verifies. That is why the OS asks for a network
install only after it has fetched and judged the manifest itself: a bad offer
never erases anything.
Bytes that are the manifest's but no app the slot boots (`esp_image_verify`
refuses them, `MOY_INST_BAD`) are not taken up again: the card's pair is
passed over as refused and a network request forgotten, where a FAILED card
source was once written again every poll.

With nothing to install, the installer looks at `ota_0`: an image that
verifies and was not `ABORTED` or `INVALID` gets the boot back, an `ABORTED`
one that verifies gets more boots (section 3), anything else has the card's
previous image written back once (**owner, 2026-12-09**, closing #385's open
point: `update/old.bin`, judged by `old.json` and hashed before the erase as
any card install, after the network's request had its tries; the tag of the
one written back is kept in NVS, `moy_inst`/`restored`, so an image that
fails after its restore waits, never a loop between two bad images, and a
staged install clears it; the screen says "Putting the previous version
back"). **An image that failed is never the one to go back to**: the image
written back is `update/cur.*` from then on and the failed one is dropped
(`moy_install_restored`; a power cut before that is made good at the
installer's next start, `names_right`), and where there was none to write back, a `cur.*`
that is the failed image loses its manifest (`cur_failed`). An installer built
before that renames nothing there, and the OS that is back names its own copy
`cur` at its start (`device/moy_ota_card.py`). An install drops a name only
when what takes it is there (`moy_install_consume`), so a power cut in the
renaming costs no image. Where none is written back and the installer speaks the network,
it fetches its channel's manifest itself (`moy_install.h`, THE CHANNEL'S
IMAGE; 2026-12-18): the url the store's `update/ota.json` names for the
channel the installer was built for, as the OS reads it, else the release's
(`moy_ota_release_url`, the kernel's recovery floor's too). An image that
judges, fits this partition table and is not the slot's own is installed as
a requested one is; the slot's own is not written again ("This version does
not start"), since it would only fail again. Three tries a boot that do not
reach it, then it waits too. Otherwise it waits,
saying what it needs (a card or a cable) and polling the card.

**An image on trial** (`native/moy_kernel/moy_trial.h`,
`device/moy_ota_trial.py`; owner, 2026-12-26) leans on this ladder and adds
nothing to the installer. `update try` over SSH stages the card's pair and
writes a record beside the installer's keys (`moy_inst`/`trial`); the image
that boots does not confirm itself, and ten minutes after its start marks
itself `INVALID`, unless `update keep` came first, so the ladder writes
`update/old.bin` back. An image that crashes, hangs or loses its power spends
the ladder's count instead. The restore renames nothing, so the OS that is
back makes `update/old.*` `update/cur.*` again itself; and the OS on trial
finishes a renaming the power cut stopped. The one thing a cut can cost is in
that renaming: `pair_move` drops a target before it knows its source is there,
so an image that never starts, installed again over half-renamed pairs, loses
the previous image, and the channel's is fetched. `tests/test_ota_trial.py`
runs this C with the trial's and cuts the power after every write.

## 2. The network install

The OS fetches and judges the board's manifest, then, at "Restart to
install", records the request where a power cut keeps it (the installer's
NVS namespace, `moy_inst`, key `want`: the manifest's text), checks the
installer whole and points the boot at `factory`, and restarts. The
installer, finding no update on a card and a request:

- judges the manifest again;
- joins the network the OS saved (`wifi.json` beside the store, read-only:
  on the card where the store is the card's, else on the internal LittleFS);
- streams the manifest's `url` through the OS's own client
  (`moy_httpc`, the signed-payload trust of `MOY_HTTPC_SIGNED`: TLS without a
  certificate check, the RSA-signed manifest and the image's SHA-256 doing
  the work) into the slot, in the order above. A connection that drops
  resumes from the last written byte (a range request); one that cannot is
  a failed install, and the next poll starts over;
- forgets the request only after the boot points at the new image.

A reset at any moment before that boots the installer again with the request
still there, so a console with no card recovers by itself once the network
is back: the installer asks again every 30 seconds. With no saved network, a
wrong password or no network in reach, the screen says so and what else
installs an OS: a card or a cable. When the slot is untouched and still
verifies, three failed tries give the boot back to it, the request is
forgotten by the OS that boots, and the update screen says the old version
was kept.

**The C6 on a P4.** A P4's radio is its C6, reached over ESP-Hosted, and the
OS updates the C6's slave image over the air. A P4's installer carries an
ESP-Hosted host of its own, so a slave the OS moved to a protocol
that host does not speak would leave the installer without a network. Its
version string names the host's version (`hosted=`), the OS reads its major
(`moy_ota.h`'s `MOY_INSTALLER_HOSTED`), and the C6 updater offers a radio
image only where its manifest's `hosted` has that major
(`device/moy_ota_c6.py`'s `installer_skew`): ESP-Hosted's host and slave
agree within a major (the 2.12 host runs the Guition's factory 2.3.2 slave
and the Waveshare's `c6_slave/`, the OS's own).
A radio image of another major is offered only where the manifest's
installer block speaks it, and that installer is written first (section 5),
then the radio's image; the block's `hosted` is under the c6 block's own
signature (`c6_sig2`). A C6 just
brought up over ESP-Hosted lost its first association on glass, so a join
the network does not answer is made twice.

### The PSRAM hand-off (decided against, owner, 2026-12-08)

The first card-less design handed a verified image from the OS to the
installer in PSRAM across a software restart. The spike built and measured it
(`283697815`, `9f87aed5c`; the retention runs are #385's): every reset short
of the RTC domain keeps PSRAM but for the MSPI timing tuning's few bytes at
its bottom, an RTC-domain reset or deep sleep loses it, the OS must write its
data cache back itself, and a magic alone is not a record (the scan meets it
in the OS's own memory). The Guition P4 staged and installed its whole image;
the Guition S3's 8 MB could not hold its image beside a running console. It
was not taken: a power cut mid-write loses the staged image with the slot
half written, leaving the console needing a card or a cable, and the owner
spends the installer's room on Wi-Fi instead, whose request survives a power
cut.

## 3. The boot ladder

Stock ESP-IDF v5.5.6, with `CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE` (every
console's today) and one OTA slot beside `factory`:

- The installer points the boot at `ota_0` with `esp_ota_set_boot_partition`,
  which marks it `NEW`; the bootloader boots it as `PENDING_VERIFY`; the OS
  confirms itself from the frame loop as it does today
  (`native/moy_kernel/moy_loop_board.c`'s `b_healthy`).
- An image that resets before confirming is marked `ABORTED` by the
  bootloader on the next boot, which then boots `factory`: the installer. ANY
  reset counts, a person's reset button or a power cut during the new OS's
  first boot included, so a good image can arrive at the installer
  `ABORTED`. The installer therefore gives an `ABORTED` image that verifies
  more boots (a count of its own in NVS, `moy_inst`/`given`, started again by
  any boot of a slot that was not `ABORTED`) before it waits for a source,
  and the reset that brought it up says what each boot costs: one the image
  made (a panic, a watchdog, a brownout, its own restart) a third of the
  budget, `MOY_INST_RETRIES` such boots; one from outside (power-on, the
  reset pin a cable's line or a tool pulses, USB, JTAG) a ninth, so a good
  image survives a bench's resets and one that hangs unseen by any watchdog
  still reaches the wait through power cycles (`moy_install.h`'s THE BOOT
  LADDER). The cable
  flash (`tools/board.py BOARD flash`) never resets a board that is still
  printing its boot; it resets only one that is silent or sits in its ROM
  loader.
- An image that has not confirmed itself and whose console does not start, or
  that crashed three times, comes up in the kernel's recovery floor, which
  makes no reset of its own. So that floor counts down in its hint and
  restarts (`native/moy_kernel/moy_recovery.h`, GOING BACK), unless somebody
  touches it, types or sends it a character first: after 15 s where the
  installer noted beside its count that the card has the previous image
  (`moy_inst`/`back`), never where it noted that there is none, and after five
  minutes where an installer from before the note left nothing and the card
  does not say that there is none. An update over the air writes the
  installer it comes with first (section 5), so it finds the note.
- An image that fails `esp_image_verify` in the bootloader is skipped for
  `factory` on any boot the bootloader validates. With
  `CONFIG_BOOTLOADER_SKIP_VALIDATE_ON_POWER_ON` (every console's) a power-on
  boot jumps into it unvalidated; if it then crashes, the reset after is not
  a power-on and the bootloader validates.
- An image that confirmed itself and goes wrong LATER (a store it cannot
  read, a driver that panics on one board's hardware) boot-loops in `ota_0`:
  the bootloader has no reason to leave it. The kernel's own crash count
  (`native/moy_kernel/moy_crash.h`) catches what crashes after the kernel
  starts and lands on the recovery floor, which runs on the same image. What
  crashes before it (ESP-IDF's startup, a driver's init) loops. A boot-fail
  counter that only the settled OS clears covers that: ESP-IDF's bootloader
  already counts boots in its RTC retain memory
  (`CONFIG_BOOTLOADER_CUSTOM_RESERVE_RTC`, `reboot_counter`), and a
  bootloader hook (`bootloader_components/`, `bootloader_after_init`) that
  picks `factory` past a limit is the stock way to act on it.

## 4. The tables

Every one-slot board's `otadata` sits at `0x1D000` and its installer at
`0x20000`; the board's partition CSV is the authority and says why.

The S3 consoles, table at `0x8000`:

```
nvs,      data, nvs,      0x9000,   0x14000,
otadata,  data, ota,      0x1D000,  0x2000,
phy_init, data, phy,      0x1F000,  0x1000,
factory,  app,  factory,  0x20000,  0x140000,
ota_0,    app,  ota_0,    0x160000, 0x800000,
coredump, data, coredump, 0x960000, 0x20000,
pmem,     data, 0x40,     0x980000, 0x20000,
vfs,      data, fat,      0x9A0000, 0x660000,
```

The 16 MB P4s, table at `0x10000` (`CONFIG_PARTITION_TABLE_OFFSET`), the
store the unlisted tail from `0xA20000`:

```
nvs,      data, nvs,      0x11000,  0xC000,
otadata,  data, ota,      0x1D000,  0x2000,
phy_init, data, phy,      0x1F000,  0x1000,
factory,  app,  factory,  0x20000,  0x140000,
ota_0,    app,  ota_0,    0x160000, 0x880000,
coredump, data, coredump, 0x9E0000, 0x20000,
pmem,     data, 0x40,     0xA00000, 0x20000,
```

The Waveshare P4 (32 MB), table at `0x10000`: the 16 MB P4s' rows, and the
store the unlisted tail after them, from `0xA20000` to 32 MB.

On every one-slot board the code area is the store's tail, what LittleFS
leaves free above the floor (`native/moy_store/code_area.md`, section 1).

## 5. The OS's side

- The updater (`native/moy_net/moy_ota.c`): on a one-slot board
  `moy_slot_exists` is false (ESP-IDF's next slot wraps to the running one)
  and `moy_installer_speaks` says what the factory app reads, so an offer is
  an over-the-air install where the installer takes it. The download's sink
  is the card's `update/new.bin` (`MOY_OTA_SINK_FILE`, `moy_ota_dl_file`:
  removed if it fails, kept once verified), its manifest written after it
  (`device/moy_ota.py`); with no card, and an installer that speaks the
  network, nothing is downloaded and `finish()` hands the installer the
  manifest (`moy_installer_boot`). The confirm reads "Restart to install"
  (`runtime/system/update_ui.py`). The recovery floor's `update install`
  hands the manifest to the installer the same way.
- `device/moy_ota_health.py`: the pending marker's slot is `installer`, and
  the boot after it says the update took when the version moved, or that the
  old one was kept.
- The kernel's confirm (`native/moy_kernel/moy_loop_board.c`'s `b_healthy`)
  forgets the installer's request.
- The tools read the table where the board's image puts it
  (`tools/board_flash.py`'s `table_offset` and `PT_OFFSETS`,
  `tools/store_image.py`, `tools/coredump.py`); the merged image puts the OS
  in `ota_0` (`tools/patch_makeimg_slot.py`) and the installer in `factory`
  (`tools/installer_build.py place`); `tools/ota_layout.py`'s id follows the
  table, so a console on another table is offered a cable install.
- The installer's own update (#385 decision 3; `moy_ota.h`, THE
  INSTALLER'S UPDATE): a release's manifest carries the board's installer as
  an `installer` block under its own signature (`installer_sig`,
  `tools/ota_sign.py`'s `canonical_installer`; the publisher reads its
  version string out of the image, `tools/installer_build.py`'s `block`).
  Where `factory` does not hold that image, the updater writes it before the
  update it rides with (`device/moy_ota.py`'s `installer_offer`), while the
  OS runs from `ota_0` (`MOY_OTA_SINK_INSTALLER`). The image is held whole in
  PSRAM first (`moy_inst_hold`), its digest, header and version string
  checked there, so a download that breaks costs no installer; only where
  the memory does not hold it is it written as it comes. The first sector is
  erased first and written last, then `esp_image_verify` and the version
  string compared; the update is then staged for the new installer. This
  write has nothing beneath it: the bootloader's only fallback is `factory`.
  A cut in the middle of it leaves the first sector erased, so the partition
  speaks nothing and the OS never restarts into it. The OS itself, in
  `ota_0`, boots as before, and the next update's check mends the partition:
  the manifest's installer is written first (`OtaUpdater.mends`). Until then
  an `ota_0` that fails has no installer to land in.
- Not built: deflated payloads, and the bootloader hook of section 3.

## 6. The other consoles

Each takes the tables above and an `[installer]` in its board.toml, and:

- **The Elecrow P4** (converted 2026-12-11, when its two 6.5 MiB slots
  could no longer hold the image): the Guition P4's installer and its rules
  (the 16 MB P4 table, the installer's own update of section 5) on its own
  panel reset pin and its 1-bit SDMMC card (a `sdmmc0` row with no `d1`),
  with `net = "hosted"` since 2026-12-17: its C6 speaks ESP-Hosted major 2
  (Elecrow's factory slave is 2.12.3, and the Waveshare's `c6_slave/` image
  runs there), the installer's host's, so a console with Use SD card off
  updates over the air.

What every board takes from the ones that run it:

- **Its installer's update over the air**, with nothing to add: the
  publisher stages any `moybyte_<board>_installer.bin` its build leaves in
  `dist/` as the manifest's installer block (section 5).
- **Its screens checked on the host**: `tools/installer_screens.py` renders
  every status at the board's geometry once its `[installer]` names a screen.

- **Its store at the first one-slot cable install.** The table moves the
  internal store (`vfs`), and a one-slot board's cable flash makes a store
  without the code area new (`tools/board_flash.py`'s `arealess`, keyed on
  `[installer]`), so the first one-slot flash formats the internal store:
  its files go, card or none (with no card in, every cart and the saved
  networks); a card's store is untouched.
- **Its card's room.** A card install keeps three images on the card (the
  staged one, `cur` and `old`), about three times the image.
- **A crash-at-boot test image** is built for the board's chip revision (a
  P4 image needs `CONFIG_ESP32P4_SELECTS_REV_LESS_V3` as the OS's
  fragments set it, or it is `MOY_INST_BAD` on every Guition P4).
- **A card-less console recovers only over the network**: every S3
  console takes `net = "native"`, its saved networks read from the card's
  store or, with none, the internal LittleFS, which the installer finds as
  the OS does.
