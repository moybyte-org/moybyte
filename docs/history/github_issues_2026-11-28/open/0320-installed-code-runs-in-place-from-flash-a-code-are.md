# #320 — Installed code runs in place from flash: a code area on every board, and how native code reaches a Zero

- **State:** OPEN
- **Labels:** maturity:spec, area:hardware
- **Author:** nikola-j
- **Created:** 2026-11-25
- **Updated:** 2026-11-25
- **URL:** https://github.com/moybyte-org/moybyte/issues/320

## Description

**Owner, 2026-11-25:** split out of #278, which keeps one image per chip family, the board as a profile and drivers as packages. This issue is how installed code runs: in place from flash, on every board, and the way native code reaches a Zero (the C3 has no PSRAM to load a module into).

**Relates to:** #278 (drivers as packages ride on this), #276 (the C3's internal RAM: a module's code must not take it), #261 (native modules and trust), #267 (the dev loop keeps PSRAM loading), #158 (WAMR XIP AOT).

The sections below are #278's comments of 2026-11-24, moved here as they were.

## Code packages run in place from flash

**Code packages run in place from flash (2026-11-24).** `moy_elf` relocates a module into PSRAM today (`native/moy_elf/modmoy_elf.c`), which a C3 doesn't have. On install, a package's code is written into a flash partition for modules and mapped onto the instruction bus through the MMU, the way the firmware and frozen bytecode run. Only its data and stack take RAM. The S3 and the C3 both map flash for execution. That makes a downloaded driver or service about as cheap as a frozen one, and it's how code packages reach the C3 (#276). On a Zero the OS's apps run in the browser (the console pack), so the board itself never downloads Python.

## Running from flash is the default on every board, not only the C3

Flash and PSRAM sit behind the same cache, so speed is about the same, and a module's code then stops taking PSRAM, which games, framebuffers and the Python heap compete for. A module whose hot loop needs the P4's faster PSRAM may still ask for PSRAM. What it takes:
- relocation once at install, against the module slot's fixed mapped address;
- 64 KB MMU pages, so small modules installed together share one;
- a short system-wide pause while an install writes flash (the cache is off, and ISRs already live in IRAM);
- a running module is stopped and unmapped before it's replaced.

PSRAM loading stays for the development loop (#267), which must not write flash on every build.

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

## On a Zero

- The Zeros deny `moy_elf` today ("this board runs no app"). The loader's flash cost, and on the C3 a module's data and stack in internal RAM, are measured on the C3 before code packages reach it (#276).
- What it would bring a Zero first: services and drivers (LoRa, a sensor, Moy Mesh as a base station, #256) installed from the store instead of built into the image, with only their data in RAM.
