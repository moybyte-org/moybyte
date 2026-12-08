# The installer and the one-slot consoles (2026-12)

The owner's decisions are #111's: the 16 MB consoles keep ONE app slot
(`ota_0`) and an installer in the `factory` partition; the running OS
downloads and fully verifies an image, the installer copies it into the slot.
This doc is the design the spike of 2026-12-08 (`experiments/installer/`)
left: what the installer is, the PSRAM hand-off for a console with no card,
the boot ladder, and the tables. Its measurements (sizes, times, the
retention runs) are #111's comments, not this doc's.

## 1. The installer

A plain ESP-IDF app, built per board, flashed once at the cable install and
never written by an OS update (the OS may update it over the air, verified
before any reboot into it: #111 decision 3). What it links: ESP-IDF's
startup, `spi_flash`, `app_update`, `bootloader_support` (for
`esp_image_verify`), mbedTLS's SHA-256 (the chip's engine), and
`native/moy_net/moy_ota.c`'s pure half with `native/moy_spine/moy_json.c`:
the manifest is judged by `moy_ota_judge` under the baked keys, exactly as
the OS judges it. No Wi-Fi, no VM, no store.

Its sources, in order:

1. **The PSRAM hand-off** (section 2), on a console with no card.
2. **The card**: `update/new.bin` and its manifest `update/new.json`, on the
   board's own card bus (SPI3 on the Guition S3, SDMMC slot 0 behind LDO4 on
   the P4s), FAT or exFAT as the OS reads cards (ESP-IDF's FatFS built with
   exFAT on). An installed image is renamed `update/old.bin`.

**The order of operations is the invariant**, and the spike holds it in one
function (`install` in `experiments/installer/main/installer.c`):

1. The manifest judged (board, signature) and the staged image's SHA-256 the
   manifest's, before anything is erased.
2. The next boot points at `factory` (`esp_ota_set_boot_partition`, which
   for the factory partition erases `otadata`), and is checked to.
3. Erase the image's span of `ota_0`, write it, read it back through the
   flash and hash it again, then `esp_image_verify` the slot.
4. Only then the next boot points at `ota_0`; the staged copy is consumed;
   restart.

A cut anywhere before step 4 boots the installer again (otadata is erased),
which finds the staged image again on a card and starts over. A cut after
step 4 boots the new OS, which deletes a staged `update/new.bin` whose
SHA-256 is its own image's.

With nothing staged, or a stage refused before the erase, the installer looks
at `ota_0`: an image that verifies and was not `ABORTED` or `INVALID` gets
the boot back, an `ABORTED` one that verifies gets one more boot (section 3),
and anything else waits, saying so, polling the card.

**PSRAM is mapped and never in a heap** (`CONFIG_SPIRAM_USE_MEMMAP`), and its
memory test is off: its bytes are the OS's. A text screen, where an installer
has one, takes its framebuffer from a heap made of the TOP of physical PSRAM
(`heap_caps_add_region`), so the hand-off is staged below it.

## 2. The PSRAM hand-off

The OS writes, anywhere in PSRAM on a 16-byte boundary of PHYSICAL address,
physically contiguous: a 32-byte header (`MOYSTAGE`, version, the manifest's
length, the image's length: `experiments/installer/main/stage.h`), the signed
manifest after it, and the app image at +4096. It writes the data cache back
over that range (`esp_cache_msync`, direction C2M), points the next boot at
`factory` and restarts by software. The installer scans the physical PSRAM
(`esp_mmu_paddr_to_vaddr`) for the magic and trusts nothing it finds: the
manifest is judged again and the image hashed before anything is erased.

What the spike found, every byte of PSRAM checked after each reset (#111 has
the runs):

- **Every reset short of the RTC domain keeps PSRAM**: `esp_restart`, a panic, the
  interrupt watchdog, a timer-group watchdog's system reset, the RTC
  watchdog's system reset, and the cable's reset through the
  USB-Serial/JTAG. A watchdog that fires while the CPU is writing PSRAM
  loses the word in flight and nothing else.
- **An RTC-domain reset does not**: the RTC watchdog's RTC reset loses all of
  PSRAM on the P4 every time, and on the S3 keeps it when it lands on an idle
  bus and loses most of it when it lands during PSRAM or flash traffic. Deep
  sleep loses all of it on both; a power cycle is expected to.
- **What the installer's own boot writes**: the MSPI timing tuning's test
  pattern at the bottom of PSRAM (the first 64 bytes on the S3, bytes 0x80 to
  0xFF on the P4) and 8 bytes at 0 on the P4. Nothing else: the bootloader,
  the PSRAM init and the S3's 120 MHz profile leave every other byte. The OS
  stages nothing in the first 4 KiB of physical PSRAM.
- **The write-back is the OS's job.** `esp_restart` does not write the data
  cache back on the S3 and writes back only the L1 on the P4; without an
  explicit write-back the last lines written are lost.
- **The magic is not enough.** The scan meets `MOYSTAGE` in the OS's own
  memory (the code that wrote it) and abandoned stagings survive in freed
  memory across boots. The installer passes over every header whose manifest
  does not judge, and clears the one it installed; the header carries a
  checksum of itself in the product, so the scan judges only real ones.
- **Capacity decides it per board.** The Guition P4's OS staged its whole
  image from the running console and the installer installed it. The
  Guition S3 has 8 MB of PSRAM: its running console cannot hold the image (its Python heap would not
  give a staging buffer of one megabyte), and an image that
  grows towards its 8 MiB slot cannot be staged raw at all. On the S3 the
  hand-off needs the image deflated (`tinfl_decompress` is in both chips'
  ROM) and staged from C, outside the Python heap, with the VM stopped, or
  it is not offered.

The flash write takes the staged bytes through an internal buffer: written
straight from PSRAM, `esp_partition_write` goes through the flash driver's
small bounce buffer and the copy takes several times longer.

A power cut during an install from PSRAM loses the staged image and leaves
`ota_0` half written: the installer then has nothing to install and waits for
a card or a cable. That is the hand-off's one weakness against the card.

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
  one more boot (a count of its own, kept where a power cut keeps it) before
  it waits for a card or a cable.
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

Proposed, not applied (#111 decisions 4, 5 and 7). Every board's `otadata`
sits at `0x1D000` and its installer at `0x20000`.

The S3 consoles (tdeck, guition_s3, cores3), table at `0x8000`:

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

The 16 MB P4s (guition_p4, elecrow_p4), table at `0x10000`
(`CONFIG_PARTITION_TABLE_OFFSET`), the store the unlisted tail from
`0xA20000` as today:

```
nvs,      data, nvs,      0x11000,  0xC000,
otadata,  data, ota,      0x1D000,  0x2000,
phy_init, data, phy,      0x1F000,  0x1000,
factory,  app,  factory,  0x20000,  0x140000,
ota_0,    app,  ota_0,    0x160000, 0x880000,
coredump, data, coredump, 0x9E0000, 0x20000,
pmem,     data, 0x40,     0xA00000, 0x20000,
```

The Waveshare p4 (32 MB), table at `0x10000`: the P4s' rows, then its code
area as a partition inside the 16 MB the cache maps, and the store after it
(`native/moy_store/code_area.md` names what its area needs):

```
code,     data, 0x41,     0xA20000, 0x180000,
vfs,      data, fat,      0xBA0000, 0x1460000,
```

`code_kib` grows to 1536 on the S3 consoles (a quarter of a 6.375 MiB store,
rounded to 256 KiB) and on the 16 MB P4s (a quarter of 5.875 MiB, rounded);
the Waveshare's area is its `code` partition whole.

## 5. What changes with them

- Each board's partition CSV and, on the P4s, `CONFIG_PARTITION_TABLE_OFFSET`
  and its `[flash] otadata_offset` (`0x1d000` everywhere).
- `tools/board_flash.py`: its table read at `PT_OFFSET`, one constant today,
  becomes the board's; the merged image carries the installer at `0x20000`.
- `tools/store_image.py` (`TABLE_AT`) and `tools/coredump.py` (through
  `board_flash.PT_OFFSET`): the same table offset.
- `tools/ota_layout.py` and the manifest's `layout`: a new id per board,
  which makes every console's next offer a cable install (`MOY_OTA_FRESH`).
- The OS's updater (`native/moy_net/moy_ota.c`, `moy_net_port.c`'s slot):
  with one slot there is no inactive slot to stream into; the sink becomes
  the card's `update/` or the PSRAM hand-off, and activation points the boot
  at `factory`. `device/moy_ota.py` and `device/moy_ota_health.py` stop
  naming `ota_1`, and the card's `update/` folder, where `moy_ota.py` takes
  the biggest `*.bin` as a copied image today, holds the installer's
  `new.bin`, `new.json` and `old.bin` instead.
- The build's slot guard and `tools/image_ledger.py`: the slot is `ota_0`
  (8 MiB or 8.5 MiB).
- The release: the installer built and published per board beside the OS
  image, with its own signed manifest; the website's install
  (`site/flash.js`) writes the merged image that carries it.
