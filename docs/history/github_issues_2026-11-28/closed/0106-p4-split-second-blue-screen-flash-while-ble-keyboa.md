# #106 — P4: split-second blue screen flash while BLE keyboard scans

- **State:** CLOSED
- **Labels:** maturity:idea, area:input, area:p4
- **Author:** nikola-j
- **Created:** 2026-07-14
- **Updated:** 2026-07-14
- **Closed:** 2026-07-14
- **URL:** https://github.com/moybyte-org/moybyte/issues/106

## Description

**Symptom (owner report, 2026-07-14, on-glass):** the P4 screen flashes BLUE for a split second, randomly, seemingly while the BLE keyboard support is **scanning for a device** (`Moybyte P4 BLE keyboard: scanning` lines in the serial log correlate with the reports).

**Context:**
- Build: the 2026-07-14 image (uncommitted BLE keyboard WIP on top of master `86c75a6` + the moy_lua/pmem/covers batch) — `moy_ble_hid` + `p4_ble_keyboard.py`, `BleHidKeyboard(auto_start=False)` started after boot; scan retries periodically while no keyboard is bonded.
- The desktop otherwise renders normally before/after the flash; no HITCH/panic in the captured serial from the same session.

**Smells / first suspects (undiagnosed):**
- A blue full-frame flash smells like the DSI scan-out briefly presenting a wrong/stale buffer — the P4's DPI ping-pong (`num_fbs=2`) is sensitive to anything that delays the present fence (`moy_ppa.sync`); a BLE/NimBLE task or SDIO (C6) burst stealing bandwidth/IRQ time mid-swap could expose a frame that was never composited (BLUE = the moy_night colorway clear? or an uninitialized fb region).
- Alternatively the scan path prints/logs from a callback context and trips a shared state (input poller vs frame loop).

**Repro:** boot with no bonded BLE keyboard nearby → wait through scan cycles → occasional single-frame blue flash. Frequency: random, "split second".

**Next probes:** log a frame-serial + timestamp at every `present_pending()` vs scan-state transitions; A/B with `auto_start` never fired; check whether the flash is one DSI frame (ping-pong buffer identity) by stamping the two fbs' corners in a debug build.

## Comments (2)

### nikola-j — 2026-07-14

Root cause identified in ESP-IDF 5.5.1 itself: `esp_lcd_panel_dpi.c` reports that a DSI DMA underrun makes the LCD blue. Moybyte was running every background keyboard discovery as a 5-second **active** BLE scan with `interval=30ms, window=30ms` (100% duty), repeated after a 5-second gap. The C6-hosted HCI/SDIO traffic can therefore starve the continuously PSRAM-backed 1024x600 DSI scan-out.\n\nFix prepared and flashed on the connected P4:\n- automatic reconnect: passive scan, 100ms interval / 10ms window (10% duty)\n- explicit Settings device picker: active scan, 100ms interval / 30ms window (30% duty, retains scan-response names)\n- regression tests pin both scan budgets\n- P4 hard-constraint docs record that 30ms/30ms active scanning must not return\n\nHardware stress: several auto scans, three picker scans, and one picker scan overlapped with a violent 120-frame window drag. No DSI underrun, panic, or other serial error. Full suite: 1106 passed. Leaving this open only for owner confirmation that the visible blue flash is gone.

### nikola-j — 2026-07-14

Resolved and hardware-confirmed. Correction to the earlier scan-duty hypothesis: reducing scan duty, lowering the DSI pixel clock, changing AXI QoS, and adding a VSYNC reuse fence did not eliminate the blue flashes. The DSI hardware test pattern stayed stable, and fingerprints of every presented framebuffer remained valid during visible flashes, which ruled out UI/framebuffer corruption. The actual failure was interrupt latency in ESP-IDF 5.5: the DPI driver re-arms its full-frame DW-GDMA transfer from a default low-priority completion callback, and ESP-Hosted SDIO bursts during BLE connection could delay that restart past vertical blank. The fix backports the dedicated DSI bridge ISR used by current ESP-IDF, raises only the DSI DMA restart interrupt to priority 3, and enables CONFIG_LCD_DSI_ISR_IRAM_SAFE. Normal 52 MHz/60 Hz timing and original BLE scan behavior are restored; the failed scan/QoS experiments were removed. The owner tested repeated connects with no visible flash, and the cleaned final firmware reconnected successfully with dsi_underruns=0.
