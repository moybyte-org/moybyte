# #278 — Any S3 or C3 board: one image per chip family, the board as a profile, drivers as packages

- **State:** OPEN
- **Labels:** maturity:spec, area:hardware
- **Author:** nikola-j
- **Created:** 2026-11-24
- **Updated:** 2026-11-25
- **URL:** https://github.com/moybyte-org/moybyte/issues/278

## Description

**Owner, 2026-11-24.** Moybyte should run on whatever ESP32-S3 or ESP32-C3 board someone has, not only the ones we built an image for. The board's hardware comes from a profile, and its drivers come from the store as packages. The online console's flasher and setup (#41, `docs/web_console_online_2026-11.md`) are where it shows.

**Relates to:** #41 (the Zeros), #256 (the live socket; app services on a Zero, Moy Mesh as a base station), #261 (native modules and trust), #276 (the C3's memory and image).

## 1. One image per chip family, picked by the flasher

Only two things matter for a headless board: the PSRAM type and the flash size. Pins, screens and buttons do not.

- **PSRAM:** ESP-IDF cannot drive octal and quad PSRAM from one build. So the S3 gets two app images, **octal** (R8, as on the XIAO) and **quad** (R2, most N4/N8 modules). Both are built with `CONFIG_SPIRAM_IGNORE_NOTFOUND`, so a board without PSRAM boots too. The C3 has no PSRAM and needs one image.
- **Flash size:** the app binary is the same for every size, and only the partition table differs. There is one table each for 4, 8 and 16 MB. The firmware slot is the same size in all of them; the store takes what is left. A 4 MB board has one slot and no OTA, like the C3 today. 8 MB and up have two slots.
- **The flasher picks:** it reads the chip at connect (eFuses: embedded PSRAM size and voltage; flash ID: size) and writes the matching image and table. There is one entry, "ESP32-S3 (any board)", and one for the C3.
- First found: an ESP32-S3FH4R2 board (4 MB flash, 2 MB quad PSRAM) cannot run the XIAO image (8 MB, octal).

## 2. The board's hardware is a profile, added in setup or Settings

- **A profile is the board.toml rows as data:** pin rows (`os`, `class`, `lease`, `never`, `unused`) and device rows (`lora`, a display, a button, an LED). It lives in the store, and the board reads it at boot. A missing row means the device is absent (`None`), as everywhere.
- **A generic board needs no choice at flash time.** It boots with the chip's own pin table: the flash, PSRAM and USB pins are `never`, and every other pin is free.
- **Adding a device** happens in setup or Settings → Hardware → **Add a device**:
  - Pick its kind (LoRa SX1262, SPI display, I2C sensor, …), then its pins.
  - The pin picker offers only free pins, and only the ones that can do the job (an SPI-capable pin, an input that can interrupt).
  - **Test** probes the device before saving: the SX1262 answers a register read, an I2C bus scan finds the address, and a display shows a test pattern.
  - Then the row is saved and its driver package fetched (§3).
- **Known boards and kits are presets:** a profile with the rows already filled in, such as "XIAO ESP32-S3 + Wio-SX1262", "Heltec LoRa 32 V3" or "LilyGO T-Beam". The flasher can offer them when the chip matches, and setup can too. Adding a board is a PR of a few lines of data. The XIAO stops being a firmware and becomes a preset.

## 3. Drivers are packages, of two kinds

- **Data packages, where the C is shared and only the data differs.** Most SPI panels (ST7789, ILI9341, GC9A01, …) differ only in their init commands, size, offsets and colour order. So a display "driver" is a data package over the one panel layer (`native/moy_lcd`, `native/moy_flush`): no new code, and no new trust. Keyboard maps and touch calibrations are the same.
- **Code packages, signed native modules from the store** (`native/moy_elf`, built per chip). A module reaches pins, SPI, I2C and UART through the kernel's handle table (`native/moy_kernel/moy_dev.h`) with the profile's pins. LoRa (`moy_lora.c`, the T-Deck's driver) and sensors with real code fall in this kind.
  - There is one implementation. A console whose own hardware it is keeps the driver built in; another board loads the same source as a module.
  - On the S3 and C3 a module runs with the kernel's privileges (only the P4 confines one). So drivers come signed from our store, and an unsigned one needs "Full access" (#261).

## 4. A display makes a headless board a console

Adding a display is more than a driver. The board then has a screen, so it runs the console tier instead of the Zero's serving loop:

- **The tier comes from the effective workspace** (the panel's size divided by the font scale). That is the same rule that puts a too-small desk on the console layout.
- **Memory decides what fits.** With PSRAM, any panel the S3 boards drive today. Without PSRAM (the C3), only small panels, through the banded flush with no full framebuffer. The profile's display row is refused, with its reason, when the board cannot hold it.
- **The flush stays the panel layer's C.** It is the hot path, and its rules (DMA from internal SRAM, one command per first band) do not move into a package.

## What has to be true first

- **Pins at boot, not at build.** Today the `lora` row and the panel are staged from board.toml at build time. They must come from the profile instead. This is the main piece of work.
- **A GPIO interrupt as an event in `moy_dev`.** The SX1262's DIO1 needs it. Check whether `moy_dev` gives a module one today.
- **The Zeros deny `moy_elf` today** ("this board runs no app"). The loader costs flash, and on the C3 a module's code and data go into internal RAM. Both are measured on the C3 before code packages reach it (#276).
- **The store builds and signs per chip** (#122–#124).

## Order

1. One image per chip family, with the flasher picking the image and the table (§1). This needs no profiles yet: a generic board serves the console as the Zeros do today.
2. Profiles, with pins at boot and the XIAO as a preset (§2).
3. Data packages for displays (§3), and a display making a board a console (§4).
4. Code packages, LoRa first (§3), and then Moy Mesh on a Zero through #256's service model.

## Comments (7)

### nikola-j — 2026-11-24

**Later, as a package (owner, 2026-11-24):** crisp Large and Larger text. Today a smooth face at text size 2 or 3 is the Normal face pixel-doubled (`runtime/toolkit/fontset.role_face` picks by role and tier, not by text size). The crisp way is bigger pre-rendered faces, roughly 150–250 KB per size step, which is too much to carry in every P4 image. So they'd come as a data package (§3) that a board fetches when its owner picks Large. Not planned now.

### nikola-j — 2026-11-24

**The base and the packages (owner, 2026-11-24).** A screenless board downloads its OS's face: the browser console is already a digest-checked pack the loader fetches (from os.moybyte.com, or from the board's own store). Apps, games and themes are already carts. Drivers and fonts become packages (§3 and the comment above).

- **The base image is what a board needs to fetch packages and to recover from a bad one, so none of it is ever a download:** the kernel, the store, Wi-Fi and the network, the webhost with sign-in, the package installer and its signature checks, OTA, and the recovery shell.
- **The console tier is a package only when a screen is added** (§4). Console boards keep their runtime frozen in the image, because frozen code runs from flash at almost no RAM cost. A headless board that gains a display downloads the console tier into its store and loads it, into PSRAM on an S3. A board that never gets a screen never fetches it.

### nikola-j — 2026-11-24

**Code packages run in place from flash (2026-11-24).** `moy_elf` relocates a module into PSRAM today (`native/moy_elf/modmoy_elf.c`), which a C3 doesn't have. On install, a package's code is written into a flash partition for modules and mapped onto the instruction bus through the MMU, the way the firmware and frozen bytecode run. Only its data and stack take RAM. The S3 and the C3 both map flash for execution. That makes a downloaded driver or service about as cheap as a frozen one, and it's how code packages reach the C3 (#276). On a Zero the OS's apps run in the browser (the console pack), so the board itself never downloads Python.

### nikola-j — 2026-11-24

**Running from flash is the default on every board, not only the C3 (owner, 2026-11-24).** Flash and PSRAM sit behind the same cache, so speed is about the same, and a module's code then stops taking PSRAM, which games, framebuffers and the Python heap compete for. A module whose hot loop needs the P4's faster PSRAM may still ask for PSRAM. What it takes:
- relocation once at install, against the module slot's fixed mapped address;
- 64 KB MMU pages, so small modules installed together share one;
- a short system-wide pause while an install writes flash (the cache is off, and ISRs already live in IRAM);
- a running module is stopped and unmapped before it's replaced.

PSRAM loading stays for the development loop (#267), which must not write flash on every build.

### nikola-j — 2026-11-24

## Where things live, and how apps share it (owner, 2026-11-24)

The user never manages memory. The OS places things by one policy, apps declare what they need, and the user sees at most one plain sentence.

### Placement, which the OS applies

| tier | holds |
|---|---|
| SRAM (internal) | the kernel's hot code (`MOY_HOT`), interrupt handlers, DMA buffers, hot task stacks |
| PSRAM | live data: the Python heap, framebuffers, big buffers, apps' running data, dev-loop modules |
| flash | code: the firmware, frozen Python, the installed code area (run in place); small changing data in LittleFS (settings, saves, files) |
| SD card | bulk data: the cart library, media, backups. Not mappable, so an SD app's code is copied into the code area to run, or into PSRAM when that is full |
| NVS, RTC memory, eFuses | keys and Wi-Fi; what survives deep sleep; factory facts |

Rules:
1. Code runs from flash. It goes to SRAM if it is hot or an interrupt handler, and to PSRAM only in development.
2. Live data goes to PSRAM, or to SRAM where it needs DMA, an interrupt or speed. On the C3, everything is SRAM.
3. Small persistent data goes to LittleFS. Big persistent data goes to the SD card when one is present.

**The code area** (research, 2026-11-24): the internal store is LittleFS directly on raw flash, with no wear-levelling layer. A LittleFS file can never run in place, so code lives beside it, not inside it.
- **Boards with 16 MB of flash or less:** one partition. LittleFS starts small at the front and only grows (`lfs2_fs_grow`), while code fills from the back in 64 KB-aligned extents through a small allocator of our own. They meet in the middle, and LittleFS never shrinks.
- **The Waveshare P4 (32 MB):** the cache reaches only the first 16 MB of flash, so its code area is a fixed region inside that window, before LittleFS.
- Running from flash is the default on every board: C modules, WAMR XIP AOT, and MicroPython ROMFS bytecode. PSRAM loading stays for the dev loop.

### Needs and wishes, which apps declare
- **`needs`:** hard requirements: the RAM it must have, PSRAM, a device (LoRa, mic, a screen), a chip. If one is unmet, the app does not install, and the store says why in one line.
- **`prefers`:** wishes the OS honours when it can: more cache, fast RAM, data on the SD card.
- **The tools write the measured values** (code size, RAM high-water mark) through `moy app check` and `moy app build`. The author adds only what can't be measured.

### Sharing at runtime
- **THE SHARES guarantee every app's floor** (`docs/os_2026-11.md`): its needs are always met, and music or a service can never eat the game's floor.
- **Memory above the floor is borrowed.** The OS tells an app when more room arrives and when it is needed back: one event, `on("memory", budget)`. It is used live, with no restart: Python and Lua heaps, wasm `memory.grow` up to the manifest's maximum, and a module's arenas. Moving code into faster memory waits for the next launch.
- **Borrowed memory holds only what can be thrown away:** caches, pre-loaded assets, decoded images. Never state. So taking it back never breaks anything.
- **Priority:** the app in front, then what the user can see or hear (music playing, Moy Mesh), then invisible services, then caches. Under pressure the OS drops caches first, then pauses invisible services. It never stops something the user would notice for a wish.

### What the user sees
| situation | shown |
|---|---|
| installing, a need missing | "Needs LoRa · this board has none"; Install is off |
| installing, no space | "Not enough room · 1.2 MB more needed" with Free up space, the largest items by last use |
| launching, the floor can't be met (rare) | one prompt naming something visible: "Brick Siege needs more memory. Pause the music?" |
| playing beside a service | nothing; the pause card shows a quiet line, "Runs faster with Moy Mesh paused · Pause" |
| a service stops or starts mid-game | nothing; the game grows or drops its caches |
| first launch of an SD app | "Preparing Doom…" while its code is copied in |
| card removed while an SD app runs | "Insert the card with Doom" |
| code area full | nothing; unused SD apps' code copies are dropped and copied again later |
| saving with storage full | "Not enough room to save · Free up space"; the save is kept in memory, never lost |

The principles: a wish never prompts; a prompt only names something the user can see or hear; caches may vanish, data never does.

### nikola-j — 2026-11-24

## Other projects' board code: what we take (owner, 2026-11-24)

- **BSP glue: we don't take it.** That means `esp-bsp`'s per-board bring-up, and LVGL with `esp_lvgl_port`. It is compiled per board, it grabs pins outside our leases, and it duplicates our display, touch and input paths (`moy_lcd` with the banded flush and the P4 compositors, `moy_touch.c`). Apache-2.0 would allow it; it does not fit how we run.
- **Chip drivers: we take them, through one adapter per Espressif interface, written once:**
  - `esp_lcd_panel`: any panel driver's init, reset, orientation, offsets and colour order, with the pixels going through our own banded flush;
  - `esp_lcd_touch`: any touch chip into `moy_touch.c`'s contract;
  - `esp_codec_dev`: any codec into our audio output.

  Each driver is vendored unchanged, with its licence and NOTICE, and shipped as a code package (§3). Its pins come from the profile through leases.
- **Manual work stays only for chips with no common interface:** most sensors and LoRa radios (our SX1262 driver). Each gets a small wrapper.
- **Board data is converted, not copied:** Zephyr devicetrees and `esp-bsp` headers are machine-readable, so a converter turns their pins and panel init sequences into a profile or preset. Each new chip or board is checked on glass before its package or preset is marked tested.

**What this does to porting a board.** A new S3, C3 or P4 board becomes, in most cases:
1. Convert its BSP or devicetree into a preset, or pick its pins in Settings → Hardware.
2. The flasher writes the image for its chip family.
3. The profile names its chips, and their driver packages come from the store.
4. Check it on glass, and send the preset as a PR of a few lines.

There is no new firmware, no build and no C. Only a chip outside the three adapter families, or a new chip family (a new ESP32 variant), needs code. `docs/board_ports_2026-08.md` describes today's port (a board dir, board.toml, its patch ladder). That remains the path for a console board's own built-in hardware, and it is corrected in place once profiles exist.

### nikola-j — 2026-11-25

**Split (owner, 2026-11-25):** how installed code runs in place from flash (the code area, placement policy, needs and wishes, what the user sees) moved to #320, with this issue's three comments of 2026-11-24 on it. This issue keeps one image per chip family (§1), the board as a profile (§2), drivers as packages (§3) and a display making a headless board a console (§4); code packages (§3) ride on #320.
