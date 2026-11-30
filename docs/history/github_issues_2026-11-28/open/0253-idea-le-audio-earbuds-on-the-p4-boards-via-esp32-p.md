# #253 — Idea: LE Audio earbuds on the P4 boards (via esp32-p4-c6-le-audio)

- **State:** OPEN
- **Labels:** maturity:idea, area:audio, area:p4, build:device
- **Author:** nikola-j
- **Created:** 2026-11-07
- **Updated:** 2026-11-07
- **URL:** https://github.com/moybyte-org/moybyte/issues/253

## Description

## The idea

Stereo audio to off-the-shelf LE Audio earbuds from the Waveshare P4 and the Guition P4, both ESP32-P4 + ESP32-C6 over SDIO. Neither chip has Classic Bluetooth, so there is no A2DP. Today the only output is the ES8311 speaker path, and our Guition unit has no speaker fitted.

Reference: https://github.com/ernimen7/esp32-p4-c6-le-audio (MIT; third-party parts Apache-2.0)
- **C6:** a CIS link layer hooked into Espressif's stock `libble_app.a`, plus `fw_guard`, a self-rollback guard.
- **P4:** `p4_le_audio`, a BAP unicast client with CSIP and two liblc3 encoders. It sends 48 kHz stereo, one CIS per earbud.
- **Transport:** ESP-Hosted 1.4.0 with 10 patches, including a raw HCI channel that carries ISO packets (0x05).
- Tested only on an M5Stack Tab5 with Galaxy Buds3 Pro. The second earbud's CIS sometimes drops (reason 0x08), per its README.

## Why it isn't a drop-in (read from the source, not built here)

1. **One BLE host per controller.** Our HOGP keyboard and `moybyte.ble` run on NimBLE over ESP-Hosted VHCI. Their host needs `CONFIG_BT_ENABLED` off, and VHCI drops ISO packets. We would have to either port BAP/CSIP onto NimBLE, or pass ISO packets through alongside NimBLE. This is the main cost.
2. **ESP-Hosted versions differ.** We run the 2.12.12 host; their patches target 1.4.0. The ISO HCI channel and the BLE-only bring-up would have to be ported forward.
3. **The C6 image is ours.** `firmware/esp32_p4_wifi6_touch_lcd_7b/c6_slave/` carries the ESP-NOW shim that netplay needs, so the CIS layer would be merged into it rather than replacing it. The Guition's C6 (2.3.2) refuses OTA, so it can only be reached over CN5 UART.
4. **Audio rate and CPU.** `moy_aud_out.c` mixes at 22050 Hz and LC3 needs 48 kHz, so a resampler is needed. Their stream thread pins the CPU at full speed and blocks light sleep while it plays. The cost needs measuring against #66's frame budgets.

## Takeable on their own

- [ ] **`fw_guard`'s pattern for our C6 OTA (`tools/board.py <board> c6 URL`).** An installed image runs on trial and confirms itself after 60 s of healthy SDIO, BLE and host traffic. It rolls back after 3 crashes, 10 boots, or 600 s without confirmation.
- [ ] **Check 2.12.12 for their ESP-Hosted fixes:** patch 2 (a late RPC response was delivered to the wrong waiter) and patch 9 (a double free of the TX buffer when a send failed before the transport was up). Patch 4 (the shared SDMMC lock) likely doesn't apply, because SD slot 0 comes up once and is never torn down.

## A first spike, if picked up

On the Waveshare P4:
- build their C6 firmware and `p4_le_audio/test/compile_check` against our IDF and ESP-Hosted;
- find out whether ISO packets can travel next to NimBLE;
- measure two LC3 encoders' cost per frame.
