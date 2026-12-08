# The installer and the one-slot consoles (2026-12)

The owner's decisions are #111's: the 16 MB consoles keep ONE app slot
(`ota_0`) and an installer in the `factory` partition, which copies a new OS
into the slot. This doc is its design: the installer and its two sources, the
boot ladder and the tables. Its measurements (sizes, times, the failure runs)
are #111's comments, not this doc's.

## 1. The installer

A plain ESP-IDF app (`native/moy_installer/`, whose README is its authority),
built by each board's build from the board's own files: its profile (the
card's bus, the panel's pins), its sdkconfig fragments and its screen's
geometry. It is flashed at the cable install and never written by an OS
update (the OS may update it over the air, verified before any reboot into
it: #111 decision 3). It judges a manifest with `native/moy_net/moy_ota.c`
under the baked keys, exactly as the OS does, and shows its progress on the
kernel's boot splash (`native/moy_gfx`'s `moy_splash`).

Its sources, in order:

1. **The card**: `update/new.bin` and its manifest `update/new.json`, written
   by the OS after it downloaded and verified them, on the board's own card
   bus (`native/moy_sd`), FAT or exFAT as the OS reads cards. An installed
   image is renamed `update/old.bin`; the installer never writes it back by
   itself.
2. **The network**, when no card holds an update: the OS asked for an
   install (section 2) and the installer joins the saved network and fetches
   the image itself.

**The order of operations is the invariant** (`native/moy_installer/moy_install.h`,
held by `tests/test_moy_installer.py` with the run cut after every operation):

1. The manifest judged (board, signature), its size inside the slot, the
   battery not low where a board has a gauge; from a card, the staged image's
   SHA-256 the manifest's, before anything is erased.
2. The next boot points at `factory` (`esp_ota_set_boot_partition`, which
   for the factory partition erases `otadata`), and is checked to.
3. Erase the image's span of `ota_0`, write it (from the network as it
   streams), read it back through the flash and hash it against the
   manifest, then `esp_image_verify` the slot.
4. Only then the next boot points at `ota_0`; the source is consumed;
   restart.

A cut anywhere before step 4 boots the installer again (otadata is erased),
which finds its source again and starts over. A cut after step 4 boots the new
OS, which deletes a staged `update/new.bin` whose SHA-256 is its own image's.
A card's image is whole before the erase, so a bad one is refused with the
slot untouched. A streamed image cannot be: a download that breaks or bytes
that are not the manifest's are found after the erase, and the boot stays the
installer's until a download verifies. That is why the OS asks for a network
install only after it has fetched and judged the manifest itself: a bad offer
never erases anything.

With nothing to install, the installer looks at `ota_0`: an image that
verifies and was not `ABORTED` or `INVALID` gets the boot back, an `ABORTED`
one that verifies gets one more boot (section 3), and anything else waits,
saying what it needs (a card or a cable) and polling the card.

## 2. The network install

The OS fetches and judges the board's manifest, then records the request
where a power cut keeps it (the installer's NVS namespace, `moy_inst`: the
manifest's text), points the boot at `factory` and restarts. The installer,
finding no update on a card and a request:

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
is back. With no saved network, a wrong password or no network in reach, the
screen says so and what else installs an OS: a card or a cable.

### The PSRAM hand-off (decided against, owner, 2026-12-08)

The first card-less design handed a verified image from the OS to the
installer in PSRAM across a software restart. The spike built and measured it
(`283697815`, `9f87aed5c`; the retention runs are #111's): every reset short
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
  the card's `update/`, or with no card the request of section 2, and
  activation points the boot at `factory`. `device/moy_ota.py` and `device/moy_ota_health.py` stop
  naming `ota_1`, and the card's `update/` folder, where `moy_ota.py` takes
  the biggest `*.bin` as a copied image today, holds the installer's
  `new.bin`, `new.json` and `old.bin` instead.
- The build's slot guard and `tools/image_ledger.py`: the slot is `ota_0`
  (8 MiB or 8.5 MiB).
- The release: the installer built and published per board beside the OS
  image, with its own signed manifest; the website's install
  (`site/flash.js`) writes the merged image that carries it.
