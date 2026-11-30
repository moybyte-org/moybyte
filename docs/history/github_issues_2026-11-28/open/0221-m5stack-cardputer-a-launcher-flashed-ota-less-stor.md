# #221 — M5Stack Cardputer: a launcher-flashed, OTA-less store companion with a face — and why it is not a console board

- **State:** OPEN
- **Labels:** maturity:idea, area:hardware, status:pending-decision, area:webview, build:device
- **Author:** nikola-j
- **Created:** 2026-09-06
- **Updated:** 2026-09-06
- **URL:** https://github.com/moybyte-org/moybyte/issues/221

## Description

**Status:** OPEN — idea + a decisions record. Owner has the hardware on hand (2026-09-06).
**Relates to:** #41 (the headless Zero, whose job this shares), #202 (the port kit), #188 (cart-declared canvas), #213 (hardware tiers)

## One line

The Cardputer cannot be a console board and should not be a zero-tier board either. What it *can* be is **the Zero's job with a face**: a launcher-flashed, OTA-less image that serves the browser console, keeps the store on its SD card, and puts the WiFi/IP/pairing pin on its own 240×135 screen.

## Settled: it is not a console board

Already recorded in `moybyte_console_plan_2026-07.md:145` — *"**Native 320×240 is the requirement.** … This is what disqualifies smaller-screen S3 handhelds (e.g. a 240×135 Cardputer)."* Still true in code, not just prose:

- `runtime/layout_base.py` freezes `BASE_W, BASE_H = 320, 240` as the baseline every responsive layout reproduces verbatim.
- The app tier declares `MIN_W = 310` (`artwork.py:295`, `files_app.py:49`, `appearance_app.py:38`). 240 px is under the floor for the shell's own apps.

**What does NOT rescue it, and is worth stating so it isn't re-proposed as if it did:** #188 shipped cart-declared canvases, so a `128x128` cart genuinely plays 1:1 inside 240×135 (128 ≤ 135) with the WM's existing composite machinery. That makes a *cart player* conceivable on this glass and makes the *shell* no more possible. A shell at 240×135 is a new UI tier — the work the 2026-07 plan declined.

## Settled: it is not a zero-tier board either

`tier = "headless"` (`firmware/seeed_xiao_esp32s3_zero/board.toml:42`) is load-bearing, not a size label: *"No glass at all: the browser is the display, the store is the product."* It is the one board whose `[modules.shared]` is an **allowlist**, because `runtime/` *is* the console and this board isn't one. Putting a board with a screen and 56 keys into that tier switches off the only two things it has.

It would also be a *worse* XIAO on the two facts that matter:

- **No PSRAM.** The Cardputer's StampS3 is an ESP32-S3FN8 (8 MB flash, no PSRAM); the Zero is an S3**R8** and its `mpconfigboard.cmake` pulls `sdkconfig.spiram_sx` + `spiram_oct` for it. Most of `native/` allocates `MALLOC_CAP_SPIRAM` by default (`moy_alloc/modmoy_alloc.c:96`). **Verify on the actual unit before designing around this** — `esptool flash_id` prints embedded PSRAM in its features line, and an ADV revision may differ.
- **8 MB flash cannot hold the console twice.** The Zero's table gives two `0x2C0000` (2,883,584 B) slots; the Guition console image measured 3,668,096 B. Per the Zero README, a table the bootloader rejects is not a build error — it is a boot loop with no console at all.

## The proposal (owner call, 2026-09-06)

Publish a **single-app image to M5Launcher** (the Cardputer's bin manager) rather than porting a board in the normal shape. Dropping OTA is precisely what makes the flash arithmetic work.

- **No OTA.** `moy_ota.py` is a per-board staged module (`seeed_xiao_esp32s3_zero/board.toml:188`); a board that does not allowlist it has no updater and no Settings row. **The consequence belongs in its `tier_why`:** the launcher becomes the only update path, so this board sits outside the dev→beta / master→stable channel model entirely, and the version label must be visible on the status screen because there is no update screen to carry it.
- **Store on the SD card, not a `vfs` partition.** The Cardputer has a slot; `device/moybyte_sd.py` + `native/moy_sd` already exist. Root `/moy/carts` (stage-4 rule: never shadow a frozen module name). This is what removes any need to control the partition table for storage.
- **Screen is status only, no shell.** A 240×135 ST7789 over SPI is the checklist's cheap panel case — "`moy_lcd` on pin numbers" plus `native/moy_flush`. `MIN_W` never applies because no app tier runs.

## The first question, and it blocks the rest

**What does M5Launcher actually flash — an app partition inside its own table, or a full image at `0x0`?**

- Full image at `0x0` → we own the table and this is straightforward.
- App partition only → our image must fit whatever that table gives. Reference points: the Zero image is **2,194,112 B** bare and **2,399,232 B** with the packed seed roster. Typical M5 OTA tables hand out ~1.9–3 MB app slots, so a 3 MB slot fits and a 2 MB slot does not.

Read the table off the device before designing around it: `esptool read_flash 0x8000 0xc00 ptable.bin`, then `gen_esp32part.py`.

## The second question: no PSRAM at runtime

Unmeasured. The gc heap would be internal SRAM only, after WiFi.

- **In its favour:** the serving path is already heap-frugal by construction — `device/moy_webserver.py` streams at `CHUNK = 1024`/`4096` off a *reused* buffer, with `WS_MAX_BUFFER = 16384`.
- **Against:** the sync RPC's JSON parse, and seeding. `unpack_seed`'s docstring records a **680 KB heap floor** for the roster even in its streaming form (measured under desktop MicroPython). So: seed from SD, or ship no baked roster at all and let the store fill from the browser.

## Stage-6 exit criterion

`docs/board_ports_2026-08.md` says a headless port must state its own, since "the desktop on glass" has no meaning there. Proposed for this board: **it serves its endpoints over the network, and the status screen shows SSID / IP / pairing pin / version after a cold boot with no cable attached.**

## Not in scope

Running carts on this glass, and any 240×135 shell work. See the settled section above.
