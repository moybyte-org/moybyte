# #40 — Device: internal-RAM / LCD-DMA budget — T-Deck flush failures (NO_MEM + strip race)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-26
- **Updated:** 2026-06-26
- **Closed:** 2026-06-26
- **URL:** https://github.com/moybyte-org/moybyte/issues/40

## Description

## Device: internal-RAM / LCD-DMA budget — flush failures on the T-Deck (S3)

**Surfaced on the first real on-device run of the v0.4 feature wave** (everything was host-only until now). The desktop wouldn't render correctly; serial showed `kc_compositor.flush` → `lcd_panel_io_tx_color` → `OSError 257` (`ESP_ERR_NO_MEM`). Three distinct problems, found + fixed iteratively at the bench:

### 1. WiFi brought up at boot starved the LCD DMA — FIXED (a9372b5)
`DeviceWifi.__init__` did `network.WLAN(STA_IF).active(True)` at boot (via `make_wifi` + autoconnect). The WiFi stack reserves a big chunk of *internal* RAM that the LCD DMA also needs → first flush NO_MEM, froze the (then-unguarded) loop.
- Fix: `DeviceWifi` is lazy (`_ensure_wlan`, radio only on scan/connect), no boot autoconnect, `gc.collect()` after boot, and `run_desktop` now **guards each frame** (a bad flush prints + gc's + continues, never bricks).

### 2. Full-frame flush can't get a 153 KB contiguous DMA bounce — FIXED (52dd329 → 5381526)
`flush()` did ONE `tx_color` of the whole 320×240 frame (153 KB). The S3's internal SRAM, after boot, has no contiguous 153 KB DMA-capable block (free is fragmented; `gc_free` is the *PSRAM* heap = ~7.7 MB and irrelevant here) → transfers the top, NO_MEMs on the rest.

### 3. The strip workaround raced the async DMA — FIXED (5381526)
First mitigation forced the dirty-rect strip path, which packs every band into ONE shared internal buffer (`self._strip`) and fires them through esp_lcd's **async** DMA (`trans_queue_depth=10`, per `esp32_src/spi_bus.c`). Band N+1 overwrote the buffer while band N's DMA was still reading → **one-band vertical offset + duplicated bottom band**.
- Fix: `flush()` now copies the frame once into the dedicated `_frame` PSRAM buffer and sends it in `strip_h`-row bands that are **distinct, stable slices of `_frame`** (no reuse → no race) and small enough that each band's DMA bounce fits. Window armed once; `RAMWR`→`RAMWRC`.

### Status
Awaiting on-device confirmation that the banded-`_frame` build (17:39) renders the full screen cleanly (being flashed). If clean → unblocks the Hop Quest FPS reading + the rest of the device test queue.

### Still open
- **Confirm the banded flush on hardware** (clean, no NO_MEM, no offset, no seams).
- **Proper long-term flush:** configure the LCD bus for explicit PSRAM-DMA + a sized internal bounce (the ESP-FAQ / LVGL-forum bounce-buffer pattern) so the seamless single transfer works; re-enable it once there's headroom.
- **Internal-RAM readout is broken:** my boot diagnostic used `esp32.HEAP_INTERNAL` which doesn't exist — fix it to print the real internal largest-free-block so the headroom is measurable.
- **WiFi ⇄ display coexistence (#38):** the WiFi-manager cart bringing the radio up may re-trigger NO_MEM — same budget.
- **Audit resident internal-RAM consumers:** SD (`with_sd_live` keeps the card mounted), I2S audio buffers, the growing frozen console.

### Why it matters
Every feature (desktop #28, seam #39, blocks #29, achievements #21) adds footprint → less internal RAM. The 320×240 indexed console is genuinely *tight* on the S3. Strong data point for hardware direction: the **ESP32-P4 (#12)** has far more RAM and sidesteps this whole class.

Related: #38 (WiFi), #12 (P4), #28/#39 (desktop/seam grew the footprint), #33 (SPI clock — the *other* flush ceiling), #16 (audio buffers). Sources: lvgl_micropython#20, ESP-FAQ LCD, LVGL-forum PSRAM threads.

## Comments (2)

### nikola-j — 2026-06-26

**Confirmed on hardware:** the banded-`_frame` flush (5851526 + 43c7e49) renders the full screen cleanly — no NO_MEM, no offset, Battle City playable at ~12 fps. Boot heap readout (`esp32.HEAP_DATA`) shows the largest contiguous internal block is **~136 KB** — the full-frame single `tx_color` needed **153 KB** contiguous, i.e. ~17 KB over → exactly why it NO_MEM'd. The strip-race + the contiguous-bounce theory both confirmed. Remaining: revisit a single seamless transfer only if internal headroom grows; otherwise the banded path stays.

### nikola-j — 2026-06-26

✅ **Verified on hardware.** The banded-`_frame` flush fix holds — every game renders cleanly, no NO_MEM / offset / freeze. The only remaining boot artifact (a brief full-screen "CRT" flash *before* the desktop appears) is cosmetic and split out to **#45**. Closing the RAM/DMA flush work.
