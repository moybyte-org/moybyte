# #58 — Port firmware to ESP32-P4 (WIFI6-Touch-LCD-7B) — a second device backend, not a replacement

- **State:** OPEN
- **Labels:** tracker, area:p4, maturity:device, build:device
- **Author:** nikola-j
- **Created:** 2026-06-30
- **Updated:** 2026-11-19
- **URL:** https://github.com/moybyte-org/moybyte/issues/58

## Description

## Status (2026-07-08): hardware in hand, bring-up + FIRST LIGHT done

Board arrived and both bring-up sessions are complete (see the 2026-07-08 comments below for full detail). Working on it lives in `firmware/esp32_p4_wifi6_touch_lcd_7b/` (build.sh + `boards/MOYBYTE_P4` + `native/moy_dsi`); the dir's README records the hardware-learned constraints (LDO4 SD power, SDMMC slot 1 = C6, PSRAM @ 200MHz for the DSI scan-out).

- ✅ Toolchain/build path: mainline MicroPython v1.28.0 + `USER_C_MODULES`, out-of-tree board def — builds, flashes (0x2000), REPL solid.
- ✅ Display: `moy_dsi` (vendored EK79007) lights the panel; DPI scan-out from PSRAM = **no per-frame flush exists**. Native framebuf full-screen redraw ~29ms.
- ✅ GT911 touch (live swipe verified), ✅ SD (with the LDO4 power fix), ✅ WiFi via C6 (scan OK, factory C6 firmware — **no C6 flash needed**), ✅ backlight.
- ⬜ Next: stage the console (`runtime/` + P4 `DeviceCanvas` + `moy_gfx` re-home + GT911/LDO4 board-init) → launcher boots → `WindowedWM` on real glass. Then USB-HID keyboard, audio (ES8311), OTA/web-view wiring, fps ledger.

## UI frame budget (2026-07-27, on glass; tools/p4_alloc.py + p4_attrib.py + p4_surface_sweep.py)

> **⚠ PRE-L2 NUMBERS.** Everything below this heading was measured before the #159 L2-cache 128→256KB flag (2026-07-27). The full re-sweep on the new baseline — game roster all at the 60 cap, surface medians −4–20ms, the editor-tab ⚠ bisect moot, clicks unchanged — is in the 2026-07-27 re-sweep comment below; trust that table, and re-derive the bandwidth arithmetic in 'Open levers' before acting on it.

Settings and the picker, after this session's fixes. Median/p90/p99/worst are
painted frames across 5 recorded drag gestures; a 60fps budget is 16.7ms.

| surface | median | p90 | p99 | worst | gc collects |
|---|---|---|---|---|---|
| Settings scroll | 24ms | 24ms | 40ms | **42ms** (was 117) | **0** (was 10 per 155 frames) |
| Picker drag, warm | 48ms | 60ms | 88ms | **89ms** (was 577) | 0 |

Both surfaces are now free of STALLS; what remains on both is steady-state
throughput. Fixed here:

- **Bar strip cache thrashing** (`83d33d9`). `bar_layer` cached one strip per
  `where` plus the canvas it was built for. The windowed WM alternates
  destinations for the same bar — root canvas via a viewport on a quiet frame
  (`_direct_render`), window buffer otherwise — so every switch read as a canvas
  swap and rebuilt. 72ms of an 86ms Settings frame, twice per gesture (press edge
  + release edge). Now cached per destination canvas, MRU, capped at 2.
- **`new_layer`'s pre-collect charged to a 36KB UI layer** (`83d33d9`). The
  COMPACT-FIRST collect exists for a cart's ~384KB world; its comment reasoned
  "cart-start only, so the ~10ms collect is invisible" and both halves were wrong
  — the bar strip reaches it too, and a collect on the P4 desk is **~55ms** (mark
  scales with the live set: 488KB live → 55ms, 958KB with the picker open → 113ms).
  Now gated on layer size. **This was the sole source of GC pauses during a
  gesture** — exactly 2 per gesture, at the press and release edges.
- **Cover blob reads landing on drag frames** (`c534c84`). A cover's read+parse is
  ~108ms and SIZE-INDEPENDENT (the per-size decode+crop is ~2ms). Charged lazily
  it lands on whichever frame first needs the card = a drag frame. Now prefetched
  one cart per IDLE frame. A drag does zero flash I/O.
- **`_settings_rows` rebuilt ~15x per frame** (`9401060`), once per row plus the
  pointer paths — 2.3KB of the 4.5KB a Settings frame allocated. Memoized. (Real,
  but it did NOT change the collect count; see below.)

Flash economics, since they drive the cover pipeline (29-cart store):
covers present 12 @ **58.4ms** to read, absent 17 @ **22.4ms** each of pure waste,
`listdir(images/)` **23.5ms** — i.e. any per-cart filesystem touch is ~22ms and
there is no cheaper existence test. Parse is ~50ms; native decode 0.89ms, native
crop 0.76ms.

### Open levers (both are "moving bytes", not draw calls)

- **Picker median 48ms is bandwidth-bound.** `draw_shift` 26.8ms/frame, of which a
  single `scroll_rect` is 15.2ms moving the band (~99MB/s of cache traffic — the
  drag shifts ~26px so src and dst share cache lines; there is no separate
  write-allocate read, and the PSRAM ceiling itself was never measured). The plain
  full redraw is 31.3ms. **The "scroll-as-blit saves only 4.5ms" reading is
  CONFOUNDED** and should not be quoted: the A/B's full-redraw arm set
  `RETAINED_FRAMES = 0`, which also trips `_try_drag_partial`'s first gate, so it
  varied shift-vs-repaint *and* band-vs-whole-surface. The controlled third arm
  (band repaint, no shift) has not been run. Cards cover 420 of 429 band rows, so
  there is no empty backdrop to stop shifting. (The 874x429 band is the fullscreen
  Library, not the windowed picker, which is 764x372.)
- **~13-17ms of every frame is non-content** on both surfaces (Settings: 11ms
  content inside a 24ms frame). Same question as above.
- Next real lever for both: **overlap the byte-moving with the repaint via async
  DMA** — they touch disjoint rects, so ~27ms could become ~17ms. Known hazard:
  the IDF PPA driver invalidates the whole out buffer at submit.

### Editor tabs (2026-07-27) — the slow family, and they are DISPATCH-bound

Attributed with `tools/p4_attrib.py` (exclusive wall + native gate calls + kernel
µs per draw phase). Per painted frame during a drag, with real content:

| phase | wall | native fills | in kernel | dispatch |
|---|---|---|---|---|
| `map_ui._draw_map` (Brick Siege) | 74.4ms | 960 | 31.7 (43%) | 42.4 (57%) |
| `block_ui._draw_blocks` (Coin Quest) | 86.9ms | 409 | 20.7 (24%) | **65.2 (75%)** |
| `paint_layer.draw` | 51.8ms | 543 | 24.1 (46%) | 27.4 (53%) |

The kernel never exceeds half the wall, and the dispatch share RISES as the fill
count falls — blocks issues 409 fills to map's 960 and still spends more absolute
time in Python. **These surfaces need to remove CALLS, not regions**, which is why
a native span-batch verb (the generalisation of `spr_batch` #43 / `spr_gate` #63)
ranks ahead of a damage model. The blocks tab's dominant phase is the SCENE pane
it hosts (47.9ms) — the scene renderer is the most expensive single phase on the
device and two tabs pay for it.

Whole-frame medians after the two shared-chrome memos in `c422a12` (the glyph
span cache and the workspace-split cache — both were shared chrome, not tab code):
**sprites 64 → 52ms, blocks 80 → 76, map 80 → 76.** Details, traps and the
withdrawn "cost is chrome, not content" claim: the 2026-07-27 comment below and
`docs/ui_damage_model_v1.md` §0.05–0.07.

### Measurement notes (four models this session DISPROVED — do not re-derive)

Recorded at length in `tools/p4_alloc.py`'s header. In short: the collect cadence
is NOT every-15-frames (that was 3 short gestures back to back — one continuous
200-frame gesture collects exactly twice, at its two edges); halving per-frame
allocation changed the collect count by zero; the heap is not too small (2MB with
1.4MB free, and `gc.mem_free()` misleads because it adds `max_new_split`);
and no big allocation is involved (under `gc.disable()` the largest allocation
anywhere in the loop is 5.7KB — and the collects still happen, because an explicit
`gc.collect()` ignores the auto-collect flag). Layer buffers come from `moy_alloc`,
OFF the gc heap, which is why a 1.2MB layer reads as ~0 bytes to an allocation
tool. Two probe traps cost real time: a hook that retains per-frame data changes
the cadence it measures, and wrapping `DeviceCanvas.new_layer` misses
`P4SystemCanvas`'s **override** (that false negative hid the root cause for an
hour — verify probe installation).

## Goal
Add a **second device backend** for the **ESP32-P4-WIFI6-Touch-LCD-7B** (7″ 1024×600 IPS, GT911 touch, ESP32-C6 Wi-Fi6, 32MB PSRAM, USB-OTG-HS, SDIO 3.0 SD, battery). The v0.4 architecture is host==device with a swappable backend, so this is a **port of the backend layer, not a fork of the console** — and it's a *second* target alongside the LilyGO T-Deck, not a replacement (see "Strategy" below).

## Why P4 (it removes the T-Deck's three biggest walls)
- **Flush ceiling gone.** The T-Deck caps ~50fps because a 153KB frame goes over ~40MHz SPI (ST7789). The P4 panel is **MIPI-DSI** — far faster — so the draw-vs-flush ceiling we hit on the bar-cache/scroll-engine work evaporates.
- **The whole #56 SD↔display saga gone.** SD is on **SDIO 3.0**, display on **DSI** — *separate buses*. The shared-SPI handoff that caused the boot hangs (and forced the with_sd_live / no-prefetch fix) doesn't exist here. SDIO is also much faster (helps the #53 OTA download too).
- **#38/#40 RAM squeeze eases.** 32MB PSRAM ⇒ Wi-Fi buffers and the framebuffer aren't fighting over scarce internal RAM.

## What carries over (the shared core — free)
- `runtime/console.py` / `editors.py` / `kid_carts.py` / the cart format / the **indexed 320×240 KID64 canvas contract**.
- The native `kc_gfx` blitter — it just fills an RGB565 buffer, board-agnostic.
- **GT911 touch** — same chip as the T-Deck, so the touch driver largely ports over.

## Port work (the new board-specific backend)
1. **De-risk first: toolchain + lvgl_micropython on P4.** Verify the current `lvgl_micropython` build path supports ESP32-P4 (RISC-V); if not, evaluate bare MicroPython-for-P4 or the ESP-IDF C path. This gates everything.
2. **Display (DSI):** a MIPI-DSI 1024×600 panel driver replacing `tdeck_display` + the `kc_compositor` SPI-flush path. **Resolution decision:** carts stay **320×240 indexed** (portable), and the compositor **upscales** to 1024×600 (integer-scale + letterbox, or scale-to-fill). The DSI flush becomes the new (much higher) perf ceiling.
3. **Wi-Fi (C6 over SDIO):** reimplement the `DeviceWifi` backend on the **ESP32-C6-MINI** companion (esp_hosted / the P4+C6 stack) — different from the S3's native radio. OTA (#53) + web view (#41) ride on top once this works.
4. **SD (SDIO):** re-do `kidcode_sd` for the SDIO 3.0 slot. Because it's a separate bus from DSI, drop all the shared-bus `with_sd_live`/sync gymnastics (#56) — big simplification.
5. **Input:** GT911 touch ports over; **no physical keyboard** → lean on the on-screen keyboard + the browser web-editor (#22/#41) for typing. The trackball is T-Deck-only.
6. **Audio:** check the board's audio out (amp/speaker?) and port the I2S path (or no-op if absent).
7. **Power:** MX1.25 battery + RTC cell wiring.
8. **Build/flash/OTA:** P4 partition layout + dual-OTA (#53) + the build.sh staging for the P4 target.

## "Desktop look" (separate design decision)
The 7″ screen invites a more **workstation** UI than the 320×240 handheld. Cleanest split (the TIC-80 model): **carts stay 320×240** (portable, upscaled), while the **shell/chrome** can optionally render at a higher native resolution for a real desktop feel (bigger/multi-panel editors). That's a follow-up, not part of the base port — track separately once the panel is lit.

## Strategy: second target, not a replacement
Keep the **LilyGO T-Deck** as the **pocket handheld with a physical keyboard** (the on-device-typing device); the **P4-7B** becomes the **desktop/high-perf workstation**. The shared console means a cart runs identically on both, so supporting two backends costs only the per-board backend (display/input/SD/Wi-Fi), not the UI. Port + validate P4 first; only revisit the T-Deck's status once P4 is proven.

## Acceptance (base port)
- [ ] Boots to the launcher on the P4-7B (320×240 upscaled to 1024×600). *(panel + input + storage all proven; console staging is what's left)*
- [ ] Runs a cart with GT911 touch input. *(touch itself verified — live swipe, native 1024×600 coords)*
- [ ] Loads carts from the SDIO SD; on-device writes work. *(raw FS mount/read/write verified incl. LDO4 power fix; cart store not staged yet)*
- [x] Wi-Fi via C6 connects; OTA (#53) + web view (#41) reachable. *(scan verified on factory C6 fw; connect/OTA/web-view pending)*
- [ ] FPS headroom measured (expect the SPI-flush ceiling gone). *(confirmed structurally: DPI scan-out has NO flush transfer; naive native framebuf ~29ms/full screen — ledger entry once the console runs)*

Refs: the flush-ceiling analysis (#43), #56 (SD↔display), #38/#40 (Wi-Fi RAM), #53 (OTA), #41 (web view). Board: ESP32-P4-WIFI6-Touch-LCD-7B (malina314 / Waveshare).

## Comments (67)

### nikola-j — 2026-06-30

**Update — keyboard plan (supersedes the "touch-only" line in the Input section above).**

The P4-7B is meant to be used **with a keyboard**, not touch-only:
- **Now:** an external **USB keyboard via the USB-OTG-HS host port** (the "USB host is viable on P4" point). So the port needs a **USB-HID keyboard host driver** feeding the same `InputState`/`last_key` path the T-Deck keyboard uses.
- **Future:** an **integrated keyboard** on a custom P4 build.

Nice side effect: a standard USB-HID keyboard sends real **make/break (down/up)** events, so **hold-to-move works natively** — none of the T-Deck's ESP32-C3 raw-matrix vs ASCII mode-flipping hack (the keyboard quirk documented in CLAUDE.md). So the P4 keyboard path is actually *simpler* than the T-Deck's, and the code editor gets clean ASCII for free.

**Revised strategy:** once the P4 has a keyboard (USB now → integrated later), its main remaining gap vs the T-Deck (typing) closes, and the P4 can become the **primary** target. Near-term they still differ — T-Deck = integrated-keyboard pocket handheld; P4 = desk workstation with a plugged-in keyboard — so keep both for now and revisit the T-Deck's status once the P4 gets its integrated keyboard.

New port task: **USB-HID keyboard host driver** (P4 USB-OTG-HS) → `InputState`, replacing the "lean on the on-screen keyboard" note in step 5.

### nikola-j — 2026-06-30

## De-risk task #1 answered: toolchain + display

**lvgl_micropython (our current build path) does NOT support ESP32-P4 or MIPI-DSI.** Its display buses are SPI / I80 / RGB only; P4 is not a build target. There's an open request ([lvgl-micropython#518](https://github.com/lvgl-micropython/lvgl_micropython/issues/518)) but it's unimplemented. So our current path is a dead end for P4.

**Mainline MicroPython DOES.** `ESP32_GENERIC_P4` is an official, released download — **v1.28.0 (2026-04-06)** — with **standard / C5_WIFI / C6_WIFI** variants. The **C6_WIFI** variant is exactly our board (P4 + ESP32-C6-MINI): WiFi/BLE runs over the C6 via **ESP-Hosted-MCU over SDIO**, transparent to `network.WLAN`. Requires ≥16 MiB flash — our board has 32 MB. ✅

**DSI display is the one genuinely new piece.** Neither path ships a MIPI-DSI panel driver; we'd write a **native C module over ESP-IDF `esp_lcd` MIPI-DSI (DPI mode)** — reference code exists (Espressif EV-board + Waveshare LVGL demos).

### Revised build strategy (this changes the port plan)
- **Drop lvgl_micropython for the P4 build; move to mainline MicroPython v1.28 `ESP32_GENERIC_P4` (C6_WIFI).** Low-loss: the KidCode console doesn't actually use LVGL — it draws indexed pixels via our native `kc_gfx` → RGB565, and the native-takeover already stops the LVGL task. lvgl_micropython only gave us the build + the lcd_bus SPI plumbing, both of which we replace anyway on DSI.
- **Re-home the native modules** (`kc_gfx`/`kc_sd`/`kc_alloc`) from lvgl_micropython's `ext_mod` tree to mainline's `USER_C_MODULES`. Mechanical.
- **The flush bottleneck essentially disappears.** P4 MIPI-DSI runs DPI mode: a PSRAM framebuffer the DSI peripheral **continuously scans out** — no per-frame 153 KB bus push. `kc_gfx` draws straight into that framebuffer (double-buffer for tear-free), so "flush" becomes a buffer swap (~0) instead of ~28 ms. The entire draw-vs-flush ceiling analysis (#43) becomes moot on P4.

### Risk notes
- MicroPython P4 support is **young** (v1.27 Dec 2025 → v1.28 Apr 2026) — needs peripheral-maturity validation on the actual board.
- The DSI panel C module is the real work; ESP-IDF reference exists but it's a new driver.
- Our `build.sh` esp-idf patches (e.g. `spi_master_psram_tx_dma.patch`) are SPI/lvgl_micropython-specific — likely N/A on the DSI/mainline path.

**Bottom line: the P4 port is viable, but it's a build-path migration (lvgl_micropython → mainline MicroPython v1.28) + a new DSI panel driver, not a reuse of the current build.** Net it removes more than it adds (flush ceiling gone, SD-bus war gone, RAM squeeze eased, cleaner USB-HID keyboard).

Sources: [lvgl_micropython](https://github.com/lvgl-micropython/lvgl_micropython) · [lvgl_micropython#518 (P4 request)](https://github.com/lvgl-micropython/lvgl_micropython/issues/518) · [MicroPython ESP32_GENERIC_P4 download (v1.28, C6_WIFI)](https://micropython.org/download/ESP32_GENERIC_P4/) · [MicroPython v1.27 adds ESP32-P4 (CNX)](https://www.cnx-software.com/2025/12/16/micropython-v1-27-adds-support-for-esp32-c5-esp32-p4-and-stm32u5-microcontrollers/)

### nikola-j — 2026-07-06

The "desktop look" follow-up is now specified (`docs/shell_ux_v1.md` §3): the P4 is the **windowed WM presentation** of the same apps (launcher / editor / settings) the S3 shows one-at-a-time fullscreen — same functionality, the WM adapts to the big screen. Not a separate desktop-OS build; the base port + the everything-is-a-process model (already built by the layers refactor) is the prerequisite.

### nikola-j — 2026-07-08

**"Desktop look" follow-up is built ahead of the port (2026-07-08, working tree):** the windowed WM presentation (#73) now runs host-side and over the web console at 1024×600 — windows/taskbar/themes/focus model, with all six Editor tabs responsive (#39 complete) so apps genuinely reflow to window sizes. When the base port lands, the P4 gets this tier by constructing `WindowedWM` instead of `FullscreenStackWM` (plus staging `runtime/wm_windowed.py` into the P4 build) — the presentation is no longer a blocker, the port work is purely the backend list above (DSI / C6 WiFi / SDIO / USB-HID keyboard / build path). Hardware is in hand as of today.

### nikola-j — 2026-07-08

## Bring-up session 1 (2026-07-08): board alive, MicroPython v1.28 running, WiFi works with NO C6 flash

Hardware arrived and the base bring-up is done — everything except the display panel works from the stock MicroPython binary.

**Flashed:** mainline MicroPython **v1.28.0 `ESP32_GENERIC_P4` C6_WIFI** (offset 0x2000), per the de-risk plan above. Chip is ESP32-P4 **rev v1.3**, 32MB flash (GigaDevice), CH343 UART bridge on `/dev/ttyACM0`. Factory firmware (xiaozhi-esp32, SKU `waveshare-p4-wifi6-touch-lcd-7b`) was **fully backed up first** (local `dist/p4/factory_full_32MB_backup.bin`, 32MB) and its boot log captured — it doubles as a hardware map.

**Validated on hardware:**
- **REPL** over the CH343 — mpremote works, `machine.freq()` = 360MHz.
- **RAM/FS:** `gc.mem_free()` ≈ **33MB** (whole PSRAM in the heap), internal VFS **31.5MB** — carts fit on internal flash; SD is optional on this board.
- **WiFi via the C6 — works out of the box.** `network.WLAN(STA_IF).scan()` found the house networks. The factory ESP-Hosted slave fw on the C6 is protocol-compatible with v1.28's hosted host, and Waveshare wired the C6 exactly like the Espressif Function EV board (SDIO CLK 18 / CMD 19 / D0-D3 14-17 / reset 54), which is what the stock binary expects. **No C6 flash needed.**
- **GT911 touch** at I2C0 **SDA=7 / SCL=8**, addr 0x5D — product ID reads "911", config reports **1024×600**, fw 0x1060. Register path fully working (live finger test still pending — chip is initialized and polling works).
- **Backlight** = GPIO32, **active-low** (panel glows with no DSI signal — wiring confirmed).
- **Audio codecs present:** ES8311 (0x18) + ES7210 quad-mic (0x40) on the same I2C bus.

**Board facts for the port (from the factory boot log + Waveshare/xiaozhi sources):**
- Panel controller is **EK79007** — MIPI-DSI **2-lane @ 900Mbps**, 1024×600, LCD reset GPIO33, **panel mounted 180° rotated**, DSI PHY LDO chan 3 @ 2500mV, 16bpp.
- **SD slot = SDMMC slot 0**, GPIO-matrix pins **CLK 43 / CMD 44 / D0-D3 39-42** (Waveshare 04_sdmmc example defaults). Probe timed out — likely just no card inserted; retest with a card. **Slot 1 is the C6's hosted transport — constructing `machine.SDCard(slot=1)` on it panics the board** (clean reboot). SD↔display bus war from the T-Deck (#56) confirmed structurally gone: SD is SDMMC, panel is DSI, WiFi is the *other* SDMMC slot.
- Audio I2S: MCLK 13 / WS 10 / BCLK 12 / DIN 11 / DOUT 9, PA enable GPIO53. Boot button GPIO35. No camera fitted (CSI socket empty).

**Next:** the one genuinely new piece — the **EK79007 DSI panel driver** as a native C module on the mainline `USER_C_MODULES` build path (reference init code exists in Waveshare's `07_color_panel` example + xiaozhi's `lcd_init_cmds.h`), then re-home `moy_gfx`/`moy_alloc`, then touch live-test + SD-with-card + USB-HID keyboard.

### nikola-j — 2026-07-08

## Bring-up session 1 addendum: SD + touch confirmed working — base-port acceptance now only lacks the panel

**SD works — but the slot is powered by the P4's internal LDO channel 4, which stock MicroPython never enables.** That was the real cause of the earlier `ESP_ERR_TIMEOUT` (not a missing card). The 7B follows the IDF reference design (`SD_PWR_CTRL_LDO_INTERNAL_IO=y`, `LDO_IO_ID=4`); `sd_pwr_ctrl_by_on_chip_ldo` does it in the factory fw, and mainline `machine_sdcard.c` has no pwr_ctrl handling at all. Pure-Python workaround, verified on hardware (64GB card: mount + write + read + delete OK, `SDCard(slot=0, width=4, sck=43, cmd=44, data=(39,40,41,42))`):

```python
from machine import mem32
REG = 0x501151D8            # PMU_EXT_LDO_P1_0P2A == LDO channel 4 (VO4), unit 3
v = mem32[REG]
v |= (1 << 7)               # force_tieh_sel: software-owned
v &= ~(7 << 9)              # tieh_sel = 0
v |= (1 << 14)              # tieh: tie output to the 3.3V rail
mem32[REG] = v
mem32[REG] = v | (1 << 8)   # xpd: power on
```

(Derived from ESP-IDF `hal/esp32p4/ldo_ll.h` + `pmu_reg.h`; reg went `0x40200000 → 0x40204180` and the card enumerated immediately.) **The port's board-init must enable LDO4 before SD** — either this poke in the boot script or properly in the native SD/board module; upstreaming pwr_ctrl support to `machine_sdcard.c` is also worth considering.

**GT911 touch live-confirmed:** a finger swipe produced 947 coordinate samples via plain I2C polling (SDA7/SCL8 @ 0x5D, status reg 0x814E + clear), coordinates in native 1024×600 space. No INT/RST wiring needed, matching the xiaozhi config (both NC).

Base-port acceptance status: launcher/panel ⬜ (needs the EK79007 DSI driver — the one remaining piece), cart+touch input ✅ (touch path proven), SD load/write ✅, WiFi via C6 ✅ (no C6 flash needed; OTA/web view unblocked), fps headroom ⬜ (needs the panel).

### nikola-j — 2026-07-08

## Bring-up session 2 (2026-07-08): FIRST LIGHT — the EK79007 DSI panel works on our own build

The one "genuinely new piece" is done: pixels on the glass from a self-built mainline MicroPython firmware, confirmed visually (color swatches + text).

**What was built** (working tree, `firmware/esp32_p4_wifi6_touch_lcd_7b/`):
- **`native/moy_dsi/`** — the DSI panel native module: vendored `esp_lcd_ek79007` v2.0.2 (Apache-2.0, from the ESP component registry) + `modmoy_dsi.c` exposing `init()/fb()/flush()/set_pattern()/deinit()` + `WIDTH/HEIGHT`. DPI mode: the DSI peripheral continuously scans a PSRAM framebuffer — **there is no per-frame flush transfer at all** (`flush()` is only a cache msync). The T-Deck's ~28ms tx_color ceiling is structurally gone, as predicted.
- **`boards/MOYBYTE_P4/`** — out-of-tree board def (via `make BOARD_DIR=...`): the C6_WIFI variant baked in + `sdkconfig.board` with the underrun fix + 32MB flash.
- **`build.sh`** — mainline MicroPython v1.28.0 + `USER_C_MODULES`; reuses the T-Deck's ESP-IDF v5.5.1 checkout (clones its own if absent). Output: `dist/p4/moybyte_p4.bin`, flash at 0x2000.

**Two build-path landmines found + fixed:**
1. **USER_C_MODULES cannot add IDF components.** The usermod cmake is skipped during idf.py's early-expansion phase — exactly when component `REQUIRES` are collected — so `list(APPEND IDF_COMPONENTS esp_lcd)` in the module cmake silently does nothing. build.sh patches `esp32_common.cmake`'s list instead (T-Deck patch-at-stage pattern).
2. **DSI underruns at MicroPython's default PSRAM speed.** 1024×600@60 RGB565 scan-out streams ~104MB/s from PSRAM; the generic P4 board config starves it ("can't fetch data from external memory fast enough" spam, hardware-confirmed). Fix = `CONFIG_SPIRAM_SPEED_200M=y` + `CONFIG_IDF_EXPERIMENTAL_FEATURES=y` (what Waveshare's demos ship). Zero underruns after.

**First perf numbers (uncapped, hardware):**
- Native `framebuf.FrameBuffer` over the DPI buffer: **full-screen fill + 8 rects + text + cache msync = 29ms** (~34fps naive full-screen redraws, before any moy_gfx-style optimization, and scan-out itself is free).
- MicroPython memoryview byte-slice writes: 9.8s/screen — the usual interpreted-per-element tax, same reason the T-Deck grew `moy_gfx`; irrelevant to the real pipeline.

**Base-port acceptance now:** panel ✅ / touch ✅ / SD ✅ (LDO4) / WiFi-via-C6 ✅ / launcher ⬜ / fps ledger ⬜.

**Next:** the console itself — stage `runtime/` (console/editors/moy_carts/wm + `WindowedWM`), a P4 `DeviceCanvas` (indexed 320×240 → RGB565 upscale into the DPI framebuffer, `moy_gfx` re-homed to `USER_C_MODULES`), GT911 + LDO4 board-init, frozen manifest. Then the #58 "desktop look" tier lights up on real glass.

### nikola-j — 2026-07-08

## Console staging session (2026-07-08, part 2): the launcher BOOTS on the P4 under WindowedWM

The #58 "next step" is done — the shared console is staged onto the P4 and boots from a self-built image. Serial-verified tonight; **awaiting eyes-on-glass confirmation** (the board ran headless-ish on the desk: boot log clean, frame loop error-free, but nobody has looked at the panel yet).

```
Moybyte P4 boot
Moybyte P4 shell starting
Moybyte P4 display up (1024x600, gfx=native)
Moybyte P4 loaded 15 carts from flash
Moybyte P4 desktop running (Ctrl-C for REPL)
```

**What was built** (working tree):
- **`moy_gfx` + `moy_alloc` re-homed** to the mainline `USER_C_MODULES` build — staged from the T-Deck tree at build time (`native/.staged/`, single source of truth), compile unchanged on RISC-V (the S3-only pieces were already include-guarded). `moy_gfx` grew **`blit565_scale`** — the one-call integer-upscale RGB565 composite the windowed presentation needs (game→window viewport, wallpaper cover-crop backdrop).
- **P4 device backend** (`modules/`): `P4Compositor` (compositor shim over `moy_dsi`: flush = cache msync, single buffer), GT911 polling driver, and `moy_runtime.run_desktop` constructing the shared `Workstation` with a **distinct 1024×600 system canvas** (`P4SystemCanvas` = `DeviceCanvas` over the DSI framebuffer + font_scale text + the `blit_game`/`blit_cover` native hooks) + the fixed 320×240 off-screen game canvas + **`WindowedWM`** — the #39 two-domain seam and the #73 windowed tier on real hardware for the first time.
- **`make_api` extracted** to `device_api.py` (T-Deck `moy_runtime` re-imports it) so both device targets stage the identical kid API instead of duplicating it. `device_canvas`/`device_wifi`/`device_util`/`moybyte.input` proved board-agnostic and stage verbatim.
- **Shared-code deltas** (host-tested, 964 tests green): `wm_windowed` imports NAMES from `chrome` (device-safe), window buffers come from the root canvas's own `new_layer()` (one code path for host/web/device), and `_blit_game`/`_backdrop_blit` probe for the native device hooks.
- **Build**: `build.sh` now stages the whole console + freezes it (manifest + md5 fingerprint), generates `carts_data.py`, and ships a **custom partition table** — OTA-shaped 2×4MB app slots + auto-vfs tail (~24MB), so the eventual P4 OTA won't need the layout-migration reflash the T-Deck ate. App is 2.22MB (45% slot headroom).

**Carts live on the internal flash VFS** (`/moy/carts`) — no SD needed; seeding + scan + `can_manage` all on the plain direct-call path (no `with_sd` gymnastics, as predicted).

**Two landmines for the record:**
1. The mainline default partition table (`partitions-4MiBplus.csv`) caps the app at ~1.94MB — the frozen console overflows it. Hence the custom CSV.
2. **A root-level VFS dir that matches a frozen module name shadows it** (`''` precedes `.frozen` on `sys.path`): the first boot seeded `/moybyte/carts`, and the *next* boot died with `ImportError: no module named 'moybyte.input'`. Store root renamed to `/moy/carts`; comment in the source records it.

**Serial-verified:** boot→desktop cold and after `machine.reset()`; 15 carts seeded; zero frame errors over sustained running; **Ctrl-C drops to the REPL cleanly** (no native-takeover starvation — the P4 dev loop is exactly as pleasant as hoped); `gc.mem_free()` ≈ 31.7MB with the desktop up.

**Needs eyes-on-glass next:** launcher visuals/wallpaper/taskbar at 1024×600, touch orientation (the 180° panel mount may need `p4_input.FLIP_X/FLIP_Y`), opening a cart + playing in a window, the editor tabs reflowing in windows. Then: USB-HID keyboard, fps ledger entry, audio (ES8311), OTA/web-view wiring.

### nikola-j — 2026-07-09

## On-glass session (2026-07-09): colors / flicker / touch / popup fixed; games 7fps → 35fps

First real eyes-on-glass pass (owner) surfaced five defects; all fixed + hardware-verified tonight:

1. **Colors all wrong** → the canvas wrote the T-Deck's byte-swapped LUT into the directly-scanned DPI framebuffer. `device_canvas` now selects the wire order per board (`PAL565_WIRE`: canonical when `moy_dsi` imports, byte-swapped otherwise). Parity tests unchanged.
2. **Every tap visibly repainted the screen** → we were drawing into the buffer the DSI scan-out was reading. `moy_dsi` now allocates **2 framebuffers** (`num_fbs=2`), `show(n)` switches scan-out zero-copy at flush; `P4Compositor` ping-pongs and `DeviceCanvas.sync_back()` re-points per frame (the #40 machinery, reused). Tear/flash gone.
3. **Touch mirrored** → `run_touch_calibrate()` (new REPL-invokable mode: corner targets + serial dump of raw/mapped samples; knobs are live module globals) decoded a clean 180°: `FLIP_X = FLIP_Y = True` baked in. Also new: the desktop loop takes **remote taps over serial** (`tap <x> <y>` / `tap sysmenu`) — the P4's alive REPL makes scripted UI driving possible.
4. **≡ dropdown rows overlapped** ("weird text-box spacing") → `Popup`/`SystemMenuUI`/About drew fs-scaled text on UNSCALED 12px-row geometry. All popup geometry now scales with the effective font scale (fs=1 byte-identical). Plus launcher polish: label pills may borrow the column gap before truncating ("Star Catcher" fits whole), and the icon grid vertically centers in its band.
5. **Wallpaper bottom cut off** → `wallpaper.draw`'s status-strip safe-area camera shift used SYSTEM-layout units (36px at fs2) on the 240px GAME canvas. Safe area now zero on split-canvas tiers (the cover-crop + bar-over-backdrop make it moot).

**Performance (the real event):** a running game measured **7fps** — cart logic 2ms + render 5ms, but **~124ms/frame repainting the entire 1024×600 desktop** (wallpaper cart + cover-crop + grid + bar + window chrome) around it. Fixes, all in `wm_windowed` (windowed tier only):
- **Quiet-frame partial repaint**: `WindowedWM.draw_stack()` returns a one-layer stack (just the player window + the FPS chip) when nothing else changed — the back buffer's other pixels are already identical. A one-frame **full-paint debt** after any change keeps both ping-pong buffers coherent.
- The quiet path also skips the static letterbox bezel + window strip chrome (present in both buffers from the debt frames).

**Battle City in a window: 7fps → 21fps → 35fps** (busy 28ms: logic 2 / render 6 / composite 18 / flush ~0) — above the T-Deck's 25-33. Idle desktop still draws 0 frames (redraw gate). Serial `PERF` sampler now prints fps/draw/flush/logic/render/chrome every 2s on the P4 (perf_capture wired).

**Known remaining:** window DRAGS are full-repaint frames (~40-65ms → ~15-25fps rubber-banding) — the next lever is a retained desktop-backdrop layer (wallpaper+grid composite cached; drag frames blit it instead of re-rendering). Also: bar clock freezes during quiet-frame play (repaints on the next interaction); GT911 may drop sub-frame taps (polling, INT not wired). 964 host tests green throughout.

### nikola-j — 2026-07-09

## Drag/pan perf: retained backdrop cache (8→14fps), and the write-bound wall → the PPA

Implemented the "retained desktop-backdrop layer" the previous comment flagged. Panning a window re-rendered the whole 1024×600 desktop every frame — the wallpaper cover-crop (×4 `blit_cover`) + launcher grid is ~94ms/frame of otherwise-static backdrop. During a drag/resize that backdrop is invariant (only the dragged window's position changes), so `_BackdropLayer` now captures the launcher composite on the first drag frame and **blits it** on every later one, restoring the clean backdrop under the moving window. Own off-screen buffer, double-buffer-safe (re-blitted into whichever ping-pong buffer the frame targets). Plus: the focused app window's **content render is frozen while it's the one being dragged** (the buffer can't change under a drag).

**Measured on glass** (Settings window, sustained scripted drag; A/B via a new remote `cache` knob):

| | fps | chrome/frame |
|---|---|---|
| cache **ON** | ~14 | ~66ms |
| cache **OFF** | ~8 | ~120ms |

So the cache halves per-drag-frame cost (the live launcher render is ~94ms; the cache blit ~40ms). Game quiet-path play **unaffected — Battle City still 35fps**; dragging a *running* game window ~12fps (cache active + live game tick).

**The wall:** the remaining ~40ms is the full-screen framebuffer **write**. The DSI scans that same PSRAM continuously (~73MB/s), and the CPU's word-by-word `moy_gfx` writes get the leftover bandwidth. Both the launcher re-render *and* the cache blit pay it. No amount of caching removes a full-screen CPU write.

**Next lever → the P4 PPA (Pixel-Processing Accelerator).** We currently composite entirely on the CPU (`blit565`/`blit565_scale`/`fill`) — the P4's dedicated 2D DMA engine is unused. ESP-IDF 5.5.1 ships `esp_driver_ppa`, and it maps ~1:1:

- `ppa_do_scale_rotate_mirror` (float scale, RGB565 `byte_swap`) ← `blit565_scale` (game→window composite, cover-crop), and the backdrop copy at scale 1.0
- `ppa_do_blend` (built-in **color-keying**) ← `spr`
- `ppa_do_fill` ← `cls`/`rectfill`

It's PSRAM→PSRAM DMA, off-CPU, so the CPU blit (well below the PSRAM floor) has real headroom. Caveats: new native module `moy_ppa` (wire `esp_driver_ppa` into REQUIRES via the `moy_dsi` `IDF_COMPONENTS` pattern), cache-aligned buffers + `esp_cache_msync` per op, async completion synced before scan-out. Plan: a smoke that SRM-scales the game canvas once and times it vs `blit565_scale`; if it wins, rewire `blit_game`/`blit_cover`/`fill`.

**Also shipped:** P4 serial dev affordances (REPL-alive board) — `run <name>` (launch a cart by title), `open settings|picker`, `drag [frames]` (oscillate the top window's strip to measure drag fps), `cache 0|1` (A/B the backdrop cache). 2 new host tests (cache engages/reuses/invalidates; cached drag frame pixel-identical to a live re-render). 966 host tests green.

### nikola-j — 2026-07-09

## PPA wired: game play 35 → 51fps. And the sharp edge: it only helps UPSCALES, not full-screen copies.

Built `moy_ppa` (ESP-IDF `esp_driver_ppa`, SRM client) and wired it into the game→window composite. Colors verified pixel-identical to the CPU blit via a framebuffer readback (RGB565 `byte_swap=false` correct).

**Battle City play: 35 → 51fps** (busy 28→19ms; the system-canvas composite 18→9ms). `blit_game` now runs on the PPA when the scaled block fits the output picture, CPU (clipping) otherwise.

**Two bugs found + fixed along the way:**
1. First cut *demoted the PPA globally* on its first use, so it silently stayed on CPU (still 35fps). Cause: `blit_cover` (the wallpaper cover-crop) routes through `blit_game` with a **negative offset + oversized block** (scale-4, 1280×960 into 1024×600) — the CPU clips it, the PPA errors `scale does not fit in the out pic`, and my error handler treated that as a hardware failure. Fix: bounds-guard the PPA path (a non-fit is a normal per-call condition, not a failure), and keep `blit_cover` on the CPU.

**The load-bearing finding — the PPA only wins on upscales:**

| full-screen op (1024×600) | CPU | PPA |
|---|---|---|
| game composite (320×240 → 640×480 upscale) | 12.95ms | **4.98ms** (2.6×) |
| 1:1 copy (backdrop-cache restore) | 27.7ms | **26.0ms** (~wash) |

A 1:1 copy reads *and* writes the whole 1.2MB, and that's PSRAM-bandwidth-bound against the continuous DSI scan-out — no accelerator beats it. The game composite wins because it reads a tiny 320×240 source and does the scale in hardware. So I did **not** wire the PPA into the backdrop-cache restore (it's a wash); drags stay ~15fps, bandwidth-bound on the full-screen write. The cache still earns its keep by skipping the wallpaper cover + grid *render*, not the copy.

**Follow-up lever for drags:** a PPA *cover-crop* each drag frame (small source read, write-bound only, input-side crop) instead of the 1:1 cache copy — ~12ms vs ~26ms, could take app-window drags ~15→~20fps. Needs an input-crop variant of `moy_ppa.blit_scale`. Noted, not done.

Net this session: colors/flicker/touch/popup/wallpaper fixed, retained backdrop cache (app-drag 8→14fps), and the PPA game composite (play 35→51fps). All CPU-fallback-safe. Board is on the desk running it.

### nikola-j — 2026-07-09

## Async-composite overlap (budget lever, increment 1): +2–5fps, most carts ~60

Third play-perf lever on top of the quiet-frame partial repaint and the PPA composite. A quiet game frame (where the game→window composite is the frame's LAST framebuffer write) now runs the composite via `moy_ppa.blit_async` and DEFERS the scan-out switch to the next loop's `P4Compositor.present_pending()` — fenced by `moy_ppa.sync()` (a done-ISR counter) — so the PPA DMA overlaps the loop tail + the next frame's input poll. Full-paint frames (drags) stay blocking (`blit_game(defer=not full)`) so the chrome drawn after the composite never races the DMA. 2 framebuffers, single game canvas (the composite is fenced before the next render, so nothing is corrupted).

Measured on glass (diag off):

| Cart | blocking | async overlap |
|---|---|---|
| Sky Run | 62 | 62 ✅ |
| Hop Quest | 57 | **62** ✅ |
| Battle City | 54 | **56** |
| Letter Blitz | 49 | **53** |

Battle City this session end-to-end: **35 → 51** (PPA composite) **→ 54** (diag off) **→ 56** (overlap). Framebuffer readback confirms coherent frames (no gross corruption); no hang; 966 host tests pass. Temporal tearing during motion isn't machine-verifiable — needs eyes on glass, but it's coherent by construction (composite fenced before show, full paints synchronous).

## The "60 on all carts" picture

Most of the roster is now at or just above 60. The two heaviest — **Battle City 56, Letter Blitz 53** — are still short. Closing that needs the RENDER overlap (increment 2: double the game canvas via `_buf` swap + triple framebuffer, so the next frame renders while the PPA composites the last one), a bigger/riskier change.

## PPA is scale-only — two dead ends measured & closed

Recorded so nobody re-explores:
- **Sprites:** a single 16×16 PPA blit is 8× slower than `moy_gfx.blit565`; never crosses over (1.2× even at 256×256). Batching doesn't rescue it — 64× 16×16 queued non-blocking = **4.57ms** vs **0.70ms** for 64 CPU blits (~10× vs `spr_batch`'s one C call). Per-op submit (~0.07ms: DMA descriptor + input cache-sync) dwarfs a tiny memcpy-blit. So there's no NES-PPU-style hardware sprite path on this chip; the batched software blitter IS the fast path.
- **1:1 copies** (the drag backdrop restore): ~26ms both ways, PSRAM-bandwidth-bound vs the DSI scan-out. No accelerator helps.
- **Upscale composite** (game→window): the one PPA win, 2.6×. Wired + shipping.

Reframe of the "fast default API" concern: hardware sprites aren't available, so it comes down to (1) giving kids budget by cutting the fixed composite tax — the async overlap above, render-overlap next — and (2) the #67 Lua tier for VM/dispatch cost. `spr_batch` stays the sprite path.

### nikola-j — 2026-07-10

Window-feel work landed (a67b36e): **dirty-union gesture restore** (backdrop re-stamped only over the moving window's recent footprint — the full-screen 1.2MB restore was the drag path's whole cost) + **live-body resize** (frame/title/grip track the grip, retained content crops/reveals, reflow on release; game window keeps the outline). Host-verified pixel-identical to the full restore (moving-drag parity test). Serial `union 0|1` A/B knob added. **Pending on-glass: drag/resize fps re-measure** (was ~15fps with full restore; union is window-sized so expect ~40-50, then the async-copy overlap is the next stack if we want 60).

### nikola-j — 2026-07-10

**The drag/resize "real OS feel" work is on glass and owner-verified** (commits a67b36e → this batch):

| drag frames | before | after |
|---|---|---|
| full-restore baseline | 14fps | — |
| + dirty-union restore | 16 | (window ≈ 60% of screen — union alone ≈ nothing) |
| + body-subtract (restore only the exposed trail) | 22 | restore 26ms → 3-4ms |
| + stamp-defer (content stamp → async PPA, kicked by flush after the whole frame) | **30 locked** (23-28 at violent ±300px) | the ~24ms stamp DMA overlaps the next loop |

Resize is **live-body** (frame+content track the grip, reflow on release) and owner-verified clean; the grip touch target grew to 48px+overhang.

Two hardware lessons recorded in the README constraints:
- **The PPA driver invalidates the whole out-picture buffer at submit** — unflushed CPU frame writes are silently discarded (was the speed-scaled desktop-droppings bug). `srm_blit` now C2M-writebacks dst before every submit.
- An async PPA op must be the frame's **last** framebuffer write — the WM registers the stamp, `P4Compositor.flush` kicks it after bar/chips/cursor.

Remaining lever to reach 45-60 drags AND lock 60 on the heaviest carts: the **triple-framebuffer render overlap** (present_pending still blocks ~15ms on the DMA fence; a third DPI buffer lets the next frame render through it). PERF now carries `wmr/wmw/wms` (restore / windows-pass / stamp ms) for future drag forensics; `drag [frames] [step]` reproduces fast drags synthetically.

### nikola-j — 2026-07-12

Housekeeping (2026-07-13): split the non-perf tail of this ledger into standalone issues so it stops hiding in the port status — #82 (ES8311 audio), #83 (USB-HID host), #84 (OTA + device web-view wiring). This issue stays the port/perf ledger; the open perf levers (triple-framebuffer render overlap, PPA drag cover-crop) remain tracked here.

### nikola-j — 2026-07-22

**Two #113 changes ride the next flash (both boards, neither glass-verified yet):**

1. **`moy_gfx.scroll_rect`** (+ `DeviceCanvas.scroll_rect`, + layers now pin `RETAINED_FRAMES = 1`): the UI scroll-as-blit primitive — shelf/picker drag+fling frames shift retained pixels and repaint only the exposed band instead of re-issuing every card's draws (the P4's dispatch-bound slice). The ring math handles the root ping-pong (delta vs two paints back); the failure signature to watch on-glass is one-frame-stale shimmer on slow 1–3px drags.
2. **The make-window drag freeze actually engages now**: gesture checks compared the window REGISTRY key ("make") to `win.kind` (the CONTENT kind, "picker"/"menu") and never matched, so picker/Editor window drags re-ran the full tab layout every drag frame — the exact waste the freeze was built to avoid. The stamp-defer had the same dead check. **Re-measure make-window drag fps after flashing** — the 30fps-locked number included this waste, so there may be free headroom. Same fix corrects the resize damage extent (the body-subtract used the wrong size for make-window resizes — watch for stale trails being gone).

Kinetic fling also lands with this (shared `ui.ScrollRegion`, dt-injected physics — constants are per-ms so they should transfer; tune `FRICTION`/`MIN_FLING` on glass if the coast feels off). Details/numbers in #113.

### nikola-j — 2026-07-25

## On-glass session 2026-07-25 (post-holiday flash: themes/voice/crash-to-code/#113 tree)

Rebuilt + flashed the current master (`1e26683`). Driven over serial (`diag 1` measurement mode); owner eyes-on still pending for the visual items.

**Verified:**
- **Boot clean** ×4 (cold reset + soft reboot): desk world boots, PPA enabled, 29 carts from flash, Lua runtime ON. No frame errors across ~10 min of driving.
- **`moy_gfx.scroll_rect` (#113, written blind) is byte-correct on hardware**: 12-case raw-REPL test vs an as-if-buffered reference — all pass (clamped rects, ± both axes, overlap, no-op dx/dy, over-shift). First run's "2 failures" were a bug in my *reference* (in-place smear on dx>0); the kernel's per-row memmove semantics are right.
- **Fullscreen Battle City: 51–55fps sustained** (`run battle` from the desk presents fullscreen post-#105) — the async-overlap composite survived the recent shell churn. busy≈18ms, render≈5ms.
- **Make-window drag (isolated): 23–26fps** with the #113 identity fix engaged — content freeze works (`wmw`≈13ms, `wmr`≈3ms during drag). Not past the 30fps lock: the make window is 896×540 (~80% of the desktop), so the DMA fence + stamp still bound it — the triple-framebuffer render overlap stays the next lever. Settings-window drag: ~29fps (matches the prior 30-locked number).

**New finding — first-open cover pop-in churn:** the FIRST picker open at a new window size runs **~15–20s at ~4fps** (draw 250–290ms/frame, `wmw` spiking to 900ms): every cover-finish bumps `_cover_gen` → dirties the shell → **full ~250ms make-window repaint per landed cover** × 29 carts, while the budgeted decode builds the `thumbs/*.mct` sidecars. Self-heals and is one-time per size — **second open settles in ~2 frames** (~150ms), post-drag settle instant, so the #86 sidecars work on the flash VFS. Cheap-fix candidates: repaint only the landed card (a #113-granularity partial repaint) instead of the whole shell per cover-finish, or a desktop-tier variant of `prebuild_covers` gated on sidecars-present.

**Contamination note for anyone rerunning the serial bench:** a `drag 240` at ~25fps takes ~10s (at 10fps, 24s) — wait for `REMOTE drag done` before the next command, or the next measurement runs with the drag script still feeding the pointer (my first Battle City read was 7fps garbage for exactly this reason).

Still needs eyes-on (owner): #113 slow-drag shimmer check on the shelf/picker (1–3px drags — the ping-pong stale-frame signature), Library fling feel, make-window resize stale-trail (should be gone), the #105 two-worlds visuals, and the light/dark theme variants (`df0a81a`, never yet seen on glass). Board left booted to the desk.

### nikola-j — 2026-07-25

## On-glass session 2 (2026-07-25): owner's eyes-on findings fixed + verified

Owner verdict on the earlier flash: **#113 slow-drag shimmer is fine, and the make-window resize stale-trail is gone** — both open checklist items from this morning's comment close clean. Three defects reported alongside, all now fixed and re-verified on glass:

**1. Appearance wouldn't open.** Root cause is a host↔device naming split: `moy_carts.seed_builtins` names a seeded folder from the cart's TITLE SLUG (`appearance.moy`), while the host store copies the SOURCE folder (`theme_picker.moy`) — and `AppearanceAppLayer.is_app` only knew the host name. On device the cart went unclaimed, so `open_app` returned False and Settings → APPEARANCE silently did nothing. `is_app` now accepts both, and `tests/test_device_seed_parity.py` grew an app-identity parity test that re-paths EVERY registered system app to its device-seeded folder name — so the whole class is pinned, not just Appearance.

**2. Settings rows wouldn't scroll, and a release threw the list back to the start.** `handle_input` called the keep-selection-visible clamp (`_clamp_scroll`) EVERY frame. The selection never moves during a touch drag, so each drag frame yanked `set_top` back to row 0: the rows never visibly moved and the release re-snapped. The clamp now fires only when the d-pad actually moves the selection (plus a range-only safety clamp for a shrinking row set), and a drag carries the selection along with the view so the next d-pad press doesn't jump. Pinned by four new tests in `tests/test_settings_scroll.py` (fullscreen + windowed tiers), all of which fail on the old code.

**3. WiFi "connects, shows an IP, then says NOT CONNECTED".** Two bugs, both fixed:
   - The panel's known-network reconnect calls `connect(ssid, "")` — it has no credential access and expects the SERVICE to resolve the stored password. Both backends took the `""` literally: they associated with an empty password AND `remember_wifi`'d it, **wiping the saved password**. Confirmed on the board — the remembered net had an empty password stored. `DeviceWifi.connect` (and host `FakeWifi`) now resolve the stored password first, and a failed reconnect to a locked known net re-opens the password prompt instead of stranding it.
   - `DeviceWifi.status()` answered the LINK question and the DETAIL reads (`ifconfig`/`essid`) inside one try block, so a port where either detail raises reported the whole link DOWN. Split: `isconnected()` decides connected; a detail that can't be read degrades to the remembered ssid / a null IP.

   ⚠️ **Residual verification, owner:** the password-wipe is confirmed and fixed, but a full end-to-end (type password → connect → exit → row still reads connected) needs the real network password once, since the saved one was destroyed by the old bug. Type it into Settings → WIFI once and the harness can verify the rest.

## And the tab-switch stall (owner: "slow switching between project tabs")

Profiled with the new `py` serial probe. A tab switch was **99% persistence**: `save_current()` hard-committed the outgoing tab unconditionally — even when the kid had merely LOOKED at it. Measured `set_tab` before: map **1633ms**, music 1391ms, cards 1326ms, blocks 1041ms, scene 878ms, paint 497ms, code 447ms (the redraw is only 32–247ms of that).

Fixed with a clean-tab guard in `EditorApp.save_current` (conservative: only tabs whose cleanliness is provable; scene/music have no dirty flag and still commit). **After, on glass: cards 1ms, code 0ms, paint 1ms, map 2ms, scene 1ms.** A real edit still persists — verified on glass by writing a pixel and reading it back out of `/moy/carts/.../sprites.moygfx`.

One trap worth recording: `CodeEditor.set_text` is the LOADER (it clears `dirty`) and `op_history.TextEditCodec` replays undo/redo through it, so a `dirty`-based guard would silently drop an undone edit. The code tab compares content against the persisted source instead; paint/map/blocks keep the flag because their undo codecs re-set it.

Follow-ups filed: **#154** (persistence still costs ~1.2s when there IS something to save — the owner's "cache and flush when idle" idea, plus the `_write_atomic` 5-metadata-op cost), **#155** (UI draw cost: picker 79ms/frame, Map tab 249ms, cover pop-in churn), **#156** (the on-glass harness itself).

### nikola-j — 2026-07-26

## Changelog: UI frame budget section added to the body (2026-07-26, on glass)

Settings scroll worst frame **117ms → 42ms**; picker drag worst **577ms → 89ms**; both surfaces now take **zero gc collects** during a gesture. Body has the table, the four fixes, the flash economics and the two open levers.

Commits: `9401060` (harness + `_settings_rows` memo), `83d33d9` (bar strip cache per destination canvas + `new_layer` size gate — this is the one that killed the press/release hitch AND all the GC pauses), `c534c84` (idle cover prefetch), `90fdd6f` (records that #113 scroll-as-blit saves only 4.5ms at desktop size).

New tool: `tools/p4_alloc.py` — per-phase allocation attribution, GC cadence, and a heap-size A/B, all over the #156 serial harness. Its header records four disproved models so they are not re-derived; that is the most reusable thing to come out of the session.

### nikola-j — 2026-07-26

## Editor tabs attributed (2026-07-27): every surface is DISPATCH-bound, not fill-bound

The UI frame budget above covers Settings and the picker. This is the other family
— the Editor tabs, which are the slowest surfaces on the device — attributed for
the first time rather than just measured.

New instrument: **`tools/p4_attrib.py`**, the time twin of `p4_alloc.py`. Wrap a
draw phase, get back EXCLUSIVE wall time (children subtracted, stack-based like
the byte attribution), the number of native draw-gate calls it issued, and how
much of that wall was spent *inside* the kernels. The remainder is MicroPython:
loop overhead, attribute lookups, and the per-call MP→C transition.

### The numbers (per painted frame during a drag, 1024x600, real content)

| phase | wall | native fills | in kernel | dispatch |
|---|---|---|---|---|
| `map_ui._draw_map` (Battle City) | 74.4ms | 960 | 31.7 (43%) | 42.4 (57%) |
| `map_ui._draw_map` (empty map) | 65.0ms | 960 | 32.4 (50%) | 32.2 (50%) |
| `block_ui._draw_blocks` (Coin Quest) | 86.9ms | 409 | 20.7 (24%) | **65.2 (75%)** |
| `paint_layer.draw` | 51.8ms | 543 | 24.1 (46%) | 27.4 (53%) |

Three things fell out that a whole-frame sweep could not have shown:

- **The blocks tab is not a blocks tab.** Its dominant phase is
  `scene_ui._draw_scene` at **47.9ms** — the interactive scene pane it hosts on a
  wide canvas (#93/#85). The outline itself is 13.3ms over 16 rows, the tab's own
  chrome 10.6ms. The scene renderer is now the single most expensive phase on the
  device, and two tabs pay for it.
- **The two biggest phases found belonged to neither surface.** They were shared
  chrome (fixed, below).
- **The dispatch share RISES as the fill count falls.** Blocks issues 409 native
  fills to map's 960 and still spends *more* absolute time in Python (65 vs 42ms),
  because `spr` isn't gate-counted and per-call overhead doesn't care how few
  pixels a call moves. Across all three surfaces the kernel never exceeds half the
  wall.

**That is the strategic finding.** A damage/invalidation model removes *regions*;
these surfaces need to remove *calls*. It generalises the map-grid conclusion
(#58 / `docs/ui_damage_model_v1.md` §0.05) to the whole editor family.

### Shipped from it (`c422a12`, on glass)

| surface | before | after |
|---|---|---|
| editor:sprites | 64ms | **52ms** |
| editor:blocks | 80ms | **76ms** |
| editor:map | 80ms | **76ms** |

- **`chrome._blit_glyph` — 48µs a call, 19 calls a frame on Paint = 13.1ms.** It
  walked the 12x12 icon mask bit by bit on *every* call: ~35µs of Python
  bit-testing 144 cells behind ~1.5µs of pixels (0.4ms of kernel across 267
  rects). `_GLYPHS` is a module constant, so the spans are now computed once per
  (kind, scale) and kept. 13.1 → 4.0ms.
- **`block_ui._layout_workspace` — 4.3 calls per PAINTED frame, 5.5ms.** The draw
  plus every pointer event in the gesture, each rebuilding both pane layouts. Now
  memoised on the pane geometry. 5.5 → 3.4ms.

Pixels are unchanged: the glyph test drives every kind at every scale through the
old bit walk as an oracle and compares the rect sequence, so the #39
byte-identical baselines still hold.

### Two traps worth recording

- **An identity-guarded memo missed 100% of the time.** The first cut of the
  workspace cache checked `memo.layout is self.block_layout` and bought exactly
  nothing (5.9 → 5.8ms). `wm_windowed._LayoutCtx.install` restores the layouts it
  *captured* around every dispatch, so objects built inside a dispatch never
  survive to the next call. Keying on geometry alone and RE-ASSIGNING on a hit is
  both faster and more correct: whatever stale layout a context put back, a hit
  overwrites it with the one that pane's geometry implies.
- **The DRAW2 µs timers are armed per canvas.** `_gate_state[_ST_PROF]` is synced
  once per frame by the ROOT canvas from `cv._prof`; a *window* canvas is never
  synced, so arming `ws.sys_canvas._prof` before the window exists leaves
  `fill_us` at zero and the frame reads as 100% dispatch. `ws.sys_canvas` is not
  one object on this tier — read it inside the probe, never cache it.

### Method correction: measure content, not the first cart on the shelf

The sweep's "the Editor tabs' cost is CHROME, NOT CONTENT" claim is **withdrawn**.
The experiment had no power — these draw loops iterate the *viewport*, so an empty
map still issues its 960 cell fills and the comparison could not have come out any
other way. It isn't even exactly invariant: a populated map is 74.4ms vs an empty
map's 65.0, because tiles are drawn *on top of* the grid.

Three runs in this campaign measured an empty screen and drew a conclusion from it
(the Writer/Sheets file-grid rows, the blocks outline, and Paint's sprite 0 —
blank on most carts; Coin Quest's art starts at index 1). `p4_attrib` now prints
what is actually on the surface — block rows / scene actors / map dims / lit
pixels in the open sprite — above every table, and picks a non-blank sprite.

### Next levers, in the order the numbers argue for

1. A **native span-batch verb** (`fill_rects` over a packed array): the
   generalisation of the map grid kernel, and the same shape this codebase already
   beat twice with `spr_batch` (#43) and `spr_gate` (#63). It also serves the glyph
   spans, Paint's palette/tool row and the scene tile palette.
2. The **scene renderer** — the most expensive single phase on the device, paid by
   two tabs.

Full write-up and the superseded reasoning: `docs/ui_damage_model_v1.md` §0.05–0.07.

### nikola-j — 2026-07-26

## "Move more of the GUI to C?" — measured, and the answer is no (2026-07-27)

Follow-up to the attribution comment above. The obvious reading of "50–75% dispatch" is *put the GUI in C*. On glass it is wrong on both halves.

**The MP→C transition is not the cost.** A gated `cv.rect` with constant args costs **1.2µs** (empty MicroPython loop iteration 1.27µs; loop + call 2.5µs). Arg arithmetic adds ~0.9µs, a layout attribute read ~0.8µs, an unhoisted `cv.rect` lookup ~0.6µs. There is no 40µs call anywhere.

**The kernel time is memory, not code.** The same 914KB (960 map cells of 28x17) written four ways:

| how the bytes are written | cost |
|---|---|
| one 896x510 fill | 13.4ms (= 68MB/s, the PSRAM write ceiling) |
| 510 full-width rows | 14.3ms |
| 960 grid cells, row-major | 22.4ms |
| 960 cells, cache-hot (same spot) | 4.6ms |

So the map grid's ~22ms is a **13.4ms irreducible byte floor** plus ~8ms of penalty for writing 28px-wide strips across a 2048-byte stride. Deleting *all* the Python from that tab would leave ~32ms against a 16.7ms budget.

**Caveat on the "dispatch" column** in the attribution above: it is wall minus *gated* kernel time, and only rect/rectb/print/pix are gated. `spr`/`line`/`circ` are native work booked as dispatch. Read it as "everything that is not a counted fill", not "Python".

### Tried and reverted: a lookup-free `spr` preamble

A microbenchmark put `cv.spr` for a cached 8x8 tile at 92µs against a 19µs C blit — apparently 73µs of preamble (five `getattr(img, name, default)` guards ≈24µs, an empty `flush_batch()` call ≈11µs, plus int()s and nine attribute reads). Replacing the guards with direct attribute reads behind `try/except AttributeError` (plus class-level defaults on `Image`) made the map tab **10ms SLOWER**: 70.7 → 81.4ms, repeatable to ±1ms. The editors blit image objects that are not all `Image` instances, so the AttributeError *fires*, and a raised MicroPython exception costs far more than the five getattrs it replaced. Reverted.

Two lessons worth keeping: **try/except is a fast-path guard only when the exception never fires**; and **that microbenchmark did not reproduce** — a second run reported 43µs for the same unchanged `flush_batch` that first measured 11.5µs, while the 62-frame `p4_attrib` numbers repeat to ±1ms. In-situ frame measurements or nothing.

### What it leaves as the levers

1. **Fewer and WIDER spans** — the native grid kernel, wanted for contiguity as much as for call count (est. 22 → 14ms on the map grid).
2. **Retained widget surfaces** — Paint's tool row, the palette, the bar strip are static across frames; caching *pixels* removes the dispatch and the bytes. The bar strip cache already proves the mechanism.
3. Not redrawing at all: the redraw gate exists, the editor tabs just don't use it at tab granularity.

The pattern this codebase has won with five times (`spr_batch` #43, `spr_gate` #63, `blit_map`, `decode_runs`, `blit565`) is not "move code to C" — it is **raise the verb's level so one call does what N did**, which keeps the Python description portable. Rewriting layers in C would fork `runtime/`, and host == device is the invariant the console rests on.

Full write-up: `docs/ui_damage_model_v1.md` §0.065.

### nikola-j — 2026-07-27

**Focused-window content freeze shipped (`53a4e5a`)** — the §5.0 damage-model first slice (`wm_windowed._content_static`): a painted frame that provably didn't change the focused window's content (not dirty, no pointer down/click this frame or last, buffer not stale, not a self-animating surface) skips the content re-render and stamps the retained `win.buf`.

On glass:
- Settings over a live-wallpaper desk: **123.1 → 109.2 ms/frame** (the settings content draw replaced by its ~7ms stamp; the rest is the wallpaper's own desk repaint).
- Game-beside-focused-editor: **no change (32.2 vs 32.4 ms/frame)** — correctly, `draw_stack`'s quiet partial stack already bypasses all window draws there.
- `p4_clicks.py` transitions unchanged within noise (all dirty-armed, as designed); `test_p4_on_glass.py` 15/15.

Two facts found on the way: an open **editor freezes a live wallpaper** today (`top_kind()` is `"menu"`, not in `_animating`'s wallpaper list — may or may not be intended), and the drag-driven handlers (paint strokes, map pans, ScrollRegion) mutate content **without marking dirty** — they rely on pointer-state arming, which is why the gate refuses any down/click frame. Next widening: waive the down-guard when a WM drag/resize of a *different* window has captured the pointer.

### nikola-j — 2026-07-27

**The two ~1s desktop clicks fixed (`1928a3d`)** — the cover pipeline's cold-cache problem, first measured by `tools/p4_clicks.py`:

| click | cold | boot prefetch | +20ms slice |
|---|---|---|---|
| back_to_desk | 1108ms (6 frames) | 536 | **408 (2 frames)** |
| open_picker | 824ms (5 frames) | 376 | **312 (2 frames)** |
| controls (tab_map / open_settings) | 224 / 72 | — | 220 / 72 |

Two halves: (1) the idle **prefetch is armed from boot** — `_cover_seen` was only ever set by `_cover_for`, so sitting on the desk or in Settings never warmed anything and every cover was cold at the moment of the click; (2) **`_COVER_SLICE_MS` 8 → 20** so a transition's visible set of ~2ms warm native builds lands on the first painted frame or two instead of spreading over 2–3 full ~190ms repaints. The cold path is unshaped (the first build of a frame always proceeded; after a ~50ms load the 20ms ceiling still refuses a second), and a running game never reaches the idle branch. Accepted trade: the first input after an idle pause can land behind one in-flight flash read, at most once per cart per session.

The remaining ~200ms/frame is the desk/picker **repaint itself** (launcher 67 + wallpaper 37 + windows/chrome) — that's the damage-model track, not covers. Full history + methodology in `tools/p4_clicks.py`'s docstring.

### nikola-j — 2026-07-27

**Cover warm-up phase 2 (`daa58ef`) — the clicks are now one frame.** The wrap-hook attribution of the remaining 2×~200ms found ~10ms *per card* still charged to the transition: the first cover build at each grid's card size plus the device spr's first-blit RGB bake. `_cover_prefetch_tick` now continues past runs exhaustion into an image **prebuild** — one cover per idle frame from the grids' `cover_specs` (the same geometry helper the web /assets prebuild uses), capped at 12/grid so the LRU pixel cap can't evict the head cards. Idle builds save/restore `_covers_deferred` so they never re-arm a paint.

Full day's arc on glass (p4_clicks, sum ms):

| click | cold | boot prefetch | +20ms slice | +prebuild |
|---|---|---|---|---|
| back_to_desk | 1108 (6 fr) | 536 | 408 | **180 (1 fr)** |
| open_picker | 824 (5 fr) | 376 | 312 | **144 (1 fr)** |

Editor-tab clicks unchanged (their cost is their own content build — tab_blocks 252 / tab_map ~230). The remaining single ~150-180ms frame is the Library/picker **repaint itself** (shelf panel ~27 + wallpaper stamp ~38 + pseudo card ~23 + bar ~10) — damage-model territory. Methodology + history in `tools/p4_clicks.py`.

### nikola-j — 2026-07-27

**Retained home-frame stamp (`3fcd707`) — a repeat home visit is one 52ms blit.** The last transition frame standing was the Library repaint itself (~180ms of mostly honest pixels: wallpaper 38 + panel 27 + cards + pseudo 23 + bar 10). Now the last full home paint is captured at the end of the live draw and re-presented as ONE stamp whenever `_retained_key` (chrome statics + sel + scroll + cover gen + hover + titles + favorites + the bar's own pixel key) is unchanged.

On glass (`p4_clicks`, new `home_revisit` scenario):
- **home revisit: 52ms, 1 frame** (was the full ~180ms live paint, and ~1108ms this morning pre-cover-fix)
- back_to_desk first visit: 208ms (180 + the one-time ~29ms capture copy; the capture *layer* is minted on an idle frame — `new_layer` pre-collects, which read as a 371ms first visit before that)

Three traps found and recorded in the code:
1. **Idle capture is unsound on the P4** — after present, the ping-pong root's current buffer holds the frame *before* last; a "free" idle capture can cache the previous screen under this frame's key.
2. **Recording canvases can't be captured from** — a framebuffer copy is not a recordable op; excluded via `begin_surface` + the `RETAINED_FRAMES` contract (`web_view.TeeCanvas` declares 0 for exactly this class of reason). Caught by the web crosscheck test.
3. **A latent ping-pong hazard in both grids**: `_full_streak` persisted across screen visits, so after re-entry the drag partial trusted a second buffer holding the *previous screen's* pixels — masked while transitions painted 5-6 frames, unmasked once they became single paints. Fixed with a paint-continuity guard in both layers.

Day's ledger: back_to_desk 1108→208 first / **52 repeat**; open_picker 824→144; all under one frame's budget of the old cold path.

### nikola-j — 2026-07-27

**Triple framebuffer shipped (`b2d287c` + `6b045e3`) — the DMA fence leaves the drag path: window drags 30 → 42.8fps on glass** (33 → 23.4ms/loop, reproducible; the ~10ms recovered is the `moy_ppa.sync` remainder after the input-poll overlap).

Two commits, per the plan:
1. **`b2d287c` — the stale-by-N refactor.** Every partial-paint mechanism hard-coded the ping-pong's 2 (window-stamp/chrome/chip/desk streaks, both grids' drag partials, the full-paint debt, the gesture damage trail, the scroll ring's cap). All now derive from `RETAINED_FRAMES`, floored at 2 — verified behavior-identical at N=2 on host (full suite + goldens) and on glass (suite 15/15, click table byte-identical).
2. **`6b045e3` — the flip.** `moy_dsi` owns 3 DPI framebuffers (scan / DMA-pending / paint, +1.2MB PSRAM); `P4Compositor`'s n≥3 rotation always advances the back buffer at flush, and `present_pending` shows deferred frames when their DMA lands — non-blocking via the new `moy_ppa.done()` probe for **stamp** pendings (source `win.buf` frozen during the gesture), still blocking for **game** pendings (the composite reads the game canvas the cart's next `_draw` overwrites). Ordering hazards handled: a full opaque paint obsoletes queued shows (dropped — never flash an older frame after a newer) while `_busy3` keeps the reuse fence armed; a double-defer drains with one fence.

Verified: Battle City 56–59fps (baseline 56 — its fence deliberately kept), zero DSI underruns under drag+game load, clicks unchanged, root `RETAINED_FRAMES=3` live.

**Remaining half of the lever:** the double game canvas (copy-on-swap, ~2.2ms per swap vs the ~15ms fence it retires — the copy preserves the no-`cls` cart retention semantics) to take the heaviest carts to a locked 60. The compositor's `"game"` tag is the seam it slots into.

### nikola-j — 2026-07-27

**Double game canvas: built, measured, REVERTED (`4b35801`).** The render-overlap second half turned out to have backwards arithmetic on glass:

- The blocking `"game"` fence it was meant to retire is **~free at the windowed composite's size** — the DMA finishes inside the input poll (old loop = busy + ~1ms). The "~15ms fence" that motivated the lever belongs to the *drag stamp* (~24ms DMA), which the `6b045e3` stamp tag already made non-blocking.
- The scheme's costs were real and per-frame: the ~150KB retention memcpy (4–5ms every quiet frame, needed so no-`cls`/`background()` carts keep last frame's pixels) plus `_drain_pending` collision stalls when the fence-free show backlogged (the DMA doesn't reliably finish within one loop, so every other frame paid a full sync).
- Measured: windowed Battle City **56 → 36** (first cut — a sync-after-submit bug that re-serialized every frame) **→ 41** (fixed) **→ reverted → 56–59 restored**, chrome/draw splits byte-identical to baseline.

A NOTE at the `blit_game` defer site records the verdict so it isn't re-attempted without new arithmetic; the full design (`_LayerComp.swap` copy-on-swap + the `_composite_safe` tag) lives in git history. Kept from the render-overlap work: the triple framebuffer + stamp tag (**drags 30 → 42.8fps**, re-verified post-revert), the stale-by-N machinery, `moy_ppa.done()`. Also verified this session: the scroll-as-blit ring at k=3 (host byte-exact tests at k=1/2/3 + 93 shift frames engaged on the live shelf, zero underruns).

**Verdict for the #66/#77 lever ledger: the render-overlap lever is now EXHAUSTED for the game path at this composite size** — BC's remaining gap to 60 is not the fence; it's the ~17ms busy (draw 11 + logic + chrome 5). Remaining fps levers are per-cart render diets and the #67 Lua tier, as the ledger already ranks.

### nikola-j — 2026-07-27

**Per-surface drag-scroll medians (2026-07-28, `4b35801` build, `p4_surface_sweep` + wall-clock):** steady-state content-drag painted-frame cost, real pointer feed:

| surface | median ms | p90 | worst | note |
|---|---|---|---|---|
| map tab | 92 | 96 | 149 | ⚠ was 76 at last record |
| blocks tab | 88 | 88 | 169 | ⚠ was 76 |
| picker (project grid) | 68 | 72 | 161 | covers warm |
| sprites tab | 64 | 68 | 127 | ⚠ was 52 |
| code tab | 56 | 64 | 152 | |
| settings rows | 36 | 36 | 82 | |
| writer / files / storybook | 32 | 32 | 77–110 | |
| sheets | 28 | 28 | 76 | |
| **Library shelf** (scroll-as-blit) | **46.7ms/loop, 21.4fps** | — | — | speed-dependent: the exposed band ≈ scroll velocity |
| **window drag** (chrome, stamp-defer) | **23.4ms/loop, 42.8fps** | — | — | the triple-fb path |

⚠ **Unexplained +12–16ms on the three heavy editor tabs vs the last recorded medians (76/76/52)** — stable across two runs today, so not noise. Candidate causes to A/B next session: run conditions (cart content / window size at record time) vs a real tax from an intervening change. Worth bisecting against the pre-content-freeze build before trusting either number in the ledger.

### nikola-j — 2026-07-27

**L2 cache 128 → 256KB shipped (#159, A/B'd on glass 2026-07-27).** One sdkconfig flag: Battle City busy 15.5 → **8.0ms** and Letter Blitz 57 → **60fps** — both heaviest carts now sit at the 60 cap with real headroom; settings-window drag busy 13.3 → **8.0ms**, make-window drag 36 → **39fps** (27 → 22ms/loop); the Lua table bench −12.6%. Cost is exactly the 128KB internal-heap carve; underruns 0; bin size unchanged. The 512KB step **does not boot** (`main_task` internal/DMA pool reservation fails, 0x101 abort loop) — 256KB is the max viable on this port. The `moy_lua` `-O3` lever was also measured and **reverted**: the VM's dispatch loop gets 2–5% *slower* (full numbers + method in #159).

⚠ Ledger hygiene: every surface median recorded before this flag — including the pending +12–16ms editor-tab bisect and this issue's "Open levers" bandwidth arithmetic (scroll_rect 15.2ms, ~67MB/s effective write) — predates a 2× L2. Re-sweep before optimizing against those numbers; the bisect baseline question may now be moot.

### nikola-j — 2026-07-27

## Full re-sweep on the L2-256 build (2026-07-27) — where the P4 stands now

The #159 flag changed the baseline, so everything was re-measured with the standing instruments: the full game roster (PERF diag-0, reset per cart, `run` by exact title with an echo-equality guard), `tools/p4_surface_sweep.py`, and `tools/p4_clicks.py`.

### Games: the ENTIRE roster is at the 60 cap

Every run-grid cart, fullscreen, ~16s of settled samples. `busy` = work ms/loop against the 16.7ms budget — read it as inverse headroom:

| cart | fps | busy | | cart | fps | busy |
|---|---|---|---|---|---|---|
| Bullet Storm | 58.8 | **16.4ms** | | Coin Quest | 61.8 | 8.2 |
| Letter Blitz | 59.5 | **16.1** | | Bubble Trouble | 61.9 | 6.7 |
| Sakura Lua | 62.0 | 14.5 | | Star Catcher | 61.9 | 6.5 |
| Hop Quest | 61.2 | 13.8 | | Beeper | 61.9 | 6.1 |
| Sky Run | 61.7 | 11.1 | | Pixel Pet | 61.9 | 6.0 |
| Battle City | 61.0 | 8.4 | | Celeste Classic | 60.4 | **5.8** |
| Tiny Runner | 61.9 | 8.0 | | Tap Only Red | 61.7 | 7.6 |
| Tap Game | 56.2 | **5.0** | | | | |

(Tap Game's 56fps at 5ms busy is its own draw cadence, not a budget miss.)

**The game-fps chapter is closed.** Only Bullet Storm and Letter Blitz ride the budget edge (~16ms busy, dipping to 58–59); everything else has 2×+ headroom. Per-cart render diets are now a nice-to-have for two carts, not a roadmap item.

### Surfaces (drag-frame medians, `p4_surface_sweep`, same methodology as the 2026-07-28 table)

| surface | pre-L2 | **L2-256** | | surface | pre-L2 | **L2-256** |
|---|---|---|---|---|---|---|
| blocks tab | 88 | **72** | | settings | 36 | **32** |
| map tab | 92 | **72** | | writer | 32 | **28** |
| picker | 68 | **60** | | files | 32 | **28** |
| code tab | 56 | **52** | | storybook | 32 | **28** |
| sprites tab | 64 | **44** | | sheets | 28 | **24** |

gc = 0 everywhere (one stray collect on sprites). **The ⚠ "unexplained +12–16ms on map/blocks/sprites" flagged in the 2026-07-28 comment is moot**: the new medians (72/72/44) are below even the OLDER records (76/76/52), so there is nothing left to bisect against — the ledger's trustworthy numbers are this table.

### Clicks (`p4_clicks`, sum ms) — unchanged, as expected

| click | prior | now | | click | prior | now |
|---|---|---|---|---|---|---|
| tab_blocks | 252 | 252 | | tab_code | 96 | 92 |
| tab_map | 236 | 240 | | open_settings | 80 | 76 |
| open_project | 212 | 200 | | home_revisit | 52 | 56 |
| back_to_desk | 180 | 184 | | open_picker | 144 | **132** |
| tab_sprites | 128 | 136 | | | | |

Transitions are first-paint content builds (dispatch + flash I/O), which a bigger L2 doesn't reach — confirming they're the damage-model/content-build track, not a bandwidth one.

### Where that leaves the lever ranking

1. **Editor-tab drag frames (72ms = ~14fps) are now the worst steady-state numbers on the device.** The dispatch-bound attribution stands post-L2 (L2 helped the *memory* half; the call half remains). The **native span-batch verb** (`fill_rects` over a packed array) stays lever #1, the **scene renderer** #2.
2. **Transitions**: tab_blocks/tab_map ~240–250ms and open_project 200ms are the worst kid-felt latencies — content-build territory, same span-batch + damage-model track.
3. The body's "Open levers" **bandwidth arithmetic is pre-L2** (scroll_rect 15.2ms, ~67MB/s effective write, the 27→17ms async-DMA overlap estimate) — re-derive those primitives before acting on them; the copies got cheaper.
4. Games: done. Revisit only if Bullet Storm / Letter Blitz regress.

### nikola-j — 2026-07-27

**Play-quality: the celeste stutter metronome is fixed (2026-07-27, `43609a9`).** The ~6s rhythm of 160–200ms hitches in lua-cart play was gc-arena exhaustion from the moy_lua upcall marshaller boxing every integer arg (~64B mpz per coordinate — 11KB/frame in celeste). Small-int + qstr fast paths cut churn to 1.6KB/frame; a 60s on-glass soak shows one collect where there were ten. Root-cause narrative, per-verb census and the probe traps are in #107. Roster fps unchanged (the fix removes spikes, not draw cost).

### nikola-j — 2026-08-01

### Boot is legible now — and the first-boot cost is measured (2026-08-01)

Owner reported a black screen after a full-erase flash, on a board that was working: serial silent after its last boot line, no way to tell a slow boot from a dead one. The panel is dark until the first frame composes (#45), which is right — an uninitialised framebuffer is worse than black — but it makes those two states identical.

**Measured, full-erase boot, line by line:**

```
 1.51s  display up            <- splash lights here now
 1.71s  loading cartridges
19.19s  loaded 32 carts       <- 17.5s, the whole wait
19.19s  building the desktop
25.22s  desktop running
25.22s  first frame in 80ms   <- never the problem
```

The first frame composes in **80ms** even on a wiped board. My working theory (rebuilding wallpaper previews and cover caches) was simply wrong — it is **seeding the 32 built-in cartridges**, ~550ms each, and that is also the only stage with a countable unit of work.

**Shipped** (`1eb7f53`, `ee99a62`, `0da3afb`, `140f8ea`):

- The shipped boot logo (`console.draw_splash`, extracted from `Workstation._draw_splash` to a free function over a canvas) is drawn from 1.5s, with a progress bar and status under it. `seed_builtins` grew an optional `progress(done, total, title)`; every 8th also goes to serial, so the wire is no longer silent either.
- `arm_splash()` is **skipped** when the boot splash already lit the panel — that same picture had been on the glass for the whole boot, so the 1.5s hold was a replay. Desktop lands at 14.4s warm instead of ~15.7s.
- Same treatment on the T-Deck (`140f8ea`), which has the identical gate and seeds to SD rather than internal flash.

**Three bugs, all only visible on glass**, and all of a class the splash's own `except` swallows into the black screen it exists to prevent: `rectfill` does not exist on the device canvas (TIC-80 naming — `rect` is filled, `rectb` is the outline); `NAMES["dark_gray"]` is spelled `dark_grey`; and the canvas caches its framebuffer pointer while `flush()` rotates the back buffer, so without `sync_back()` the splash repainted one buffer while the panel showed the other two — two frames in three were stale, which read as a strobe.

`first frame in Nms` now prints on both boards, so the next slow boot names its own stage instead of going quiet.

### nikola-j — 2026-08-02

## Carried over from #168 (closed): the P4 has no app-image size guard

#168 closed on the T-Deck's 5MB slots being confirmed on glass. Two halves of it are **P4-shaped and did not ship here**:

- `boards/MOYBYTE_P4/partitions-moybyte-p4.csv` is still **2 x 4MB** (`0x400000` at `0x10000` / `0x410000`).
- The P4 `build.sh` has **no headroom print or warn** — #168 item 3 (`App image: <n> bytes of a <slot>-byte slot -- <n> bytes headroom`, warn under 200KB, `MOYBYTE_APP_SLOT_BYTES` overridable) landed in the T-Deck build only.

No urgency on the table itself: the P4 image measured ~3.09MB during the 2026-08-02 OTA run, so there's ~1.1MB free — genuinely different from the T-Deck's position when #168 was filed. But that is exactly the state the T-Deck was in when #67 wrote "~156KB under the slot, **watch it**", and the watching is what didn't happen: 228KB of headroom went in two weeks and the first anyone knew was a hard build failure.

**The cheap half is worth porting now** — the size print + warn is a dozen lines of shell against a known slot constant, and it converts "nobody noticed" into "every build says so." Growing the P4 table is the expensive half (it costs every deployed board a full-erase flash) and should wait until a number justifies it.

### nikola-j — 2026-08-05

## P4 rows: the #167 3D verbs went native (dev `c93d625`, 2026-08-05, kid mode, Bench via serial)

Shape B landed — `moy_gfx.tri/sspr/tline`, geometry line-for-line libmoy's (what the moy-spec goldens pin), RGB565 writes at draw time. Bench v3 rows on glass:

| verb | reps | best_ms | per-op | was (2026-08-04) |
|---|---|---|---|---|
| tri | k=200 | 25 | **125µs** | 2.9ms (Python span walk) — 23× |
| sspr | k=200 | 33 | **165µs** | 12.8ms (per-pixel Python) — 78× |
| tline | k=200 | 33 | **165µs** / full-width textured scanline | new verb (SPEC.md 6.1, the Mode 7 one) |

Game phases unchanged at the 62.5fps cap; no regressions in the standard rows.

**Conformance on glass**: all 10 moy-spec scenes via `tools/p4_conformance.py` — the 8 core scenes plus `provisional` and the new `provisional_tline` — pixel-identical against the goldens. That makes four independent implementations agreeing on every tline pixel (moycore, libmoy trace-replay, libmoy Lua-cart, this board).

Methodology note that cost a run: **`/moy/carts` survives reflashes and seeding does not overwrite**, so the first Bench run silently measured the previous image's cart (no tline row, no error). Cross-build Bench comparisons need a pushed cart or a wiped cart dir, same family as the "same-shape sessions" rule.

S3 rows still owed (board not attached this session); the same staged sources build for it.

### nikola-j — 2026-08-09

## Play-world fullscreen composite is a ~6ms BLOCKING PPA op (2026-08-09)

Found while attributing chrome on the P4, running a 2x celeste port fullscreen.
Live instrumentation via the serial `py` command (no flash), wrapping the frame
steps and reading the totals back:

| step | calls/frame | ms/frame |
|---|---|---|
| **`_composite_game`** | 1.04 | **8.153** |
| `_reset_canvas_state` | 1.04 | 0.349 |
| `_flush_batches` | 1.04 | 0.268 |
| `comp.flush` | 1.04 | 0.227 |
| `wm.draw_stack` | 1.04 | 0.164 |
| `_ptr_state` | 1.04 | 0.104 |

That is essentially all of `chrome=10ms` on the PERF line.

The native path IS being taken (`sys_canvas.blit_game` present, play world, viewport
`(256, 60, 2)` with `game_view (32, 0, 256, 240)`). Timing the kernel directly:

```
native blit_game blocking:  6237 us
native blit_game deferred: 10517 us   (back-to-back in a tight loop -- each op
                                       fences the previous, so this number is
                                       not what deferring costs in a real frame)
```

So the fullscreen play-world composite pays the PPA DMA **synchronously**.
`WindowedWM.composite_game` calls `self._blit_game(sc, gc, ox, oy, scale, src=src)`
with no `defer`, while the desk world already has the async-overlap machinery
(`blit_game(defer=not full)` + `P4Compositor.present_pending()` fenced by
`moy_ppa.sync`) that took Brick Siege 51 → 56fps.

**Not attempted here**, because the constraint recorded in the P4 README applies:
an async PPA op must be the frame's LAST write, and in the play world the loop
still draws the perf overlay and cursor after `composite_game`. Doing this properly
means the same registration/kick the drag path uses — the WM registers the pending
blit and `P4Compositor.flush` kicks it after the chrome — not simply passing
`defer=True`. Left for someone who can measure it on the glass.

Context: full celeste decomposition in #66 (that cart is 57% Lua interpreter time
on the S3, so this is a P4-side finding, not the cause of the T-Deck's 20fps).

### nikola-j — 2026-08-15

**On-glass session 2026-08-15** (`/dev/ttyACM1`), firmware built and flashed from `ef03b78` — this session landed the canvas flip (`9b0663e`), the sheet spec shape (`7c5d7ed`), the shared `blit_game` letterbox flag (`c6ab67a`), `board.toml` staging (`c52b795`) and the shared boot spine (`ef03b78`).

**On-glass suite 22/22**, twice — once before the boot spine and once after.

New on this board:

- **Cart-wallpaper previews render on hardware for the first time** (#31). They have always been a black rectangle here: the preview's tier ladder tried `runtime.host_canvas` then `web_canvas`, and on a board neither imports. `_ensure_preview` now asks `ws.make_game_canvas`, the backend attach point every head already injects, so no tier is named at all. Witnesses: `_render_static(152,114)` → `(17328, 8)` — 152×114 bytes across 8 distinct indices, where it previously returned nothing; `_static_preview` → `(152, 114, 8)`; and `thumbs/wp152x114.mct` now exists. No `wp*.mct` had ever been written on a board.
- **Sheet spec shape** (#44) on device: default `(16, 32, 512)`, a non-spec construction raises, the shared clipboard sheet is now 16×32 (it was 16×16 — which is why Paint's PUT reported "CAN'T PUT" for every tile past id 255), `IconSheet` untouched at `(8, 4, TILE=16)`.
- **Boot spine** (#161 Phases 4/5): boot serial byte-identical to the recorded sequence, `boot.lit`/`boot.done` True, `pump.frame_ms` 16, `updater.confirmed` True, pace ladder `[16, 11, 0, 0]`. `_pace_debt` now runs here too — inert at rest, drains to 0 after a drag.
- The `letterbox_composite` flag is present on `DeviceCanvas` and `P4SystemCanvas`, both True, which is correct: `P4SystemCanvas.blit_game` overrides outright for the PPA path and never reaches the base fills. The bug it fixes was the browser's, not this board's.

Perf is unmoved (details in #66): Brick Siege 61/61, Brick Siege Lua 60/60, Celeste Classic 61/61, idle desk holding at one painted frame. One open measurement — app-window drag reads 38fps against the 42.8 on record; the new pacing debt is ruled out by A/B and it is not a leak, but I have no pre-session baseline to call it a regression.

Also fixed in the harness (`0ae7e5c`): `tests/test_p4_on_glass.py`'s OTA-marker test was silently depending on a board having taken an OTA before — `/moy/update` does not exist otherwise — and the mkdir that fixes it must be its own short `cmd`, because a real flash write inside a chunked `pyexec` lets a streaming `diag 1` line into the exchange and the fragment is then parsed as a serial command (`PY ERR SyntaxError: invalid syntax for integer with base 10`, which names nothing that is wrong).

### nikola-j — 2026-08-17

REPR_C on this board is an OPEN question, now recorded at the decision site (build.sh's patch ladder, beside the native-code-free patch): the T-Deck ships unboxed 30-bit floats (#66's 130-175ms hitch fix) and the P4 build has never tried or measured it. #67 recorded 19-24ms GC spikes under Python carts here, so there is a plausible win and a plausible null -- it wants one on-glass A/B (flash a REPR_C build, run the roster + GC-spike capture). Until then the absence is deliberate-unmeasured, not a verdict.

### nikola-j — 2026-08-20

## The UI refactor's perf record (2026-08-19, `bc2586a…3b22d5a` on dev)

The 2026-08 UI refactor landed in ten commits on `dev` — one widget vocabulary,
apps declared as data, `AppContext`, style-as-data, user apps. Its plan
(`docs/ui_refactor_2026-08.md` §7) set the gate BEFORE the work started, and the
integrator's commit (`d8dd71e`) says the numbers belong in this issue. This is
that comment.

**The gate.** Two consecutive `tools/p4_bench.py` runs on the flashed pre-refactor
`dev` build agreed to **≤1 ms on every median and p90**, so on that tool ≥2 ms is
signal and ≥3 ms is a regression to explain. Every `* idle` scenario captured
**zero** frames on both runs — itself a check, because an idle scenario that
starts capturing frames means the step began dirtying the shell every frame.
**Both arms were built, flashed and measured on the same board.**

### Steady state: unmoved

| instrument | result |
|---|---|
| `p4_bench` medians, every scenario | inside the ±1 ms noise floor |
| `* idle` scenarios | still **zero** painted frames |

### Two one-shot transitions cost +4 ms, and only those two

`tools/p4_clicks.py`, sum ms, each figure repeating exactly on both arms:

| click | before | after | Δ |
|---|---|---|---|
| `tab_code` | 112 | 116 | **+4** |
| `open_project` | 216 | 220–224 | **+4 … +8** |

Read the **delta**, not the level: the 2026-07-27 L2-256 sweep in this thread put
`tab_code` at 92 and `open_project` at 200, on a different build — these two arms
are internally comparable and not comparable to that table.

**Attribution:** the symbol palette's **17 extra Python-level calls per code-tab
draw**, on a surface this issue has called dispatch-bound since 2026-07-27. That
is the recorded price of the unification, paid on the transition and not on the
frame. **#163** (the native span-batch verb, `fill_rects` over a packed array) is
the lever if it ever needs recovering — it was already lever #1 for this surface.

**Image cost: +28 KB** (against 462 KB of P4 app-slot headroom as of `ade2eae`).

### Two supporting measurements from the same arc

- **Role access, why there are no `property` forwards.** A plain hop is **+0.5 µs**
  where a `property` forward is **+5.1 µs**; at Settings' 137 per-frame role
  accesses that is +69 µs versus +700 µs. `runtime/app_context.py` therefore has
  zero property forwards, live state reads through a method, and a descriptor
  scan of the built classes ratchets it (`15bc03f`).
- **Style-as-data is free at the widget.** A `_CountingCanvas` budget asserts the
  default skin adds **zero** extra canvas dispatches versus no-skin (`939da2f`),
  and the per-widget path is cheaper than what it replaced — two subscripts
  returning a shared tuple, against 2–3 dict `.get`s plus a per-call allocation.

### Not a regression, checked on the other arm

The OTA-verifier on-glass failures (`test_the_shipped_verifier_runs_on_micropython`
plus the two that cascade from it) **reproduce on the PRE-refactor build**. That is
the intermittent chunked-`pyexec` upload this issue already records (2026-08-15
comment: a real flash write inside a chunked upload lets a streaming diag line
into the exchange), not something the refactor did.

### nikola-j — 2026-08-20

**The on-glass harness was uploading at a size this board drops silently (2026-08-20).**

`tools/p4_autotest.py` chunked every `py` upload at 768. The P4's `board.toml` has declared **256** since 2026-08-19, with the measurement beside it — a 44 KB cart push failed five times at 768 with a *different* bad hash each attempt and succeeded first try at 256, because this UART's stdin is a ~256-byte ring with **no flow control**, so an over-long line is dropped as noise with no error. The harness comment predates that by twelve days and still argued 768 from a 5/5 run, which is exactly what a silent, load-dependent drop looks like.

**How it presented.** `tools/p4_conformance.py` failed **8 of 8 core scenes, three runs in a row**, and the device errors named nothing that was wrong:

```
PY ERR SyntaxError: invalid syntax          <- a corrupted chunk of a py upload
PY ERR ValueError: incorrect padding        <- a corrupted base64 chunk of a cart file
```

It only misbehaves once the frame loop is slow enough that the ring fills between drains — a cart running, PERF diag streaming. A quiet freshly-booted desk always passed, which is why hand-testing never reproduced it. Fixed in `6ab201e`: the size is now **read from the board being driven** (`declared_chunk(board_dir)`) rather than kept as a second copy of the number, because per-board is the point — the two S3 boards' USB-Serial/JTAG backpressures and keeps 768, so their suites pass their own.

**With that, the spec suite passes on this board: all ten scenes, 8 of 8 core pixel-identical, ~5 minutes** (the recorded `--serve` pace). Worth stating plainly because it is the only lane that reaches the real C kernel on real glass, and the libmoy vendor had touched the raster.

---

**The three OTA-verifier failures are state-dependent, not intermittent.** Across three runs of `tests/test_p4_on_glass.py` this session: 22/25, then **24/25** after the chunk fix, then 22/25. But driven by hand on a quiet freshly-booted desk the verifier uploads clean and every tampered case refuses correctly — all four junk signatures (`""`, `"zz"`, `"00"`, `"ff"*256`) return `False`, and a 519-char single-line `pyval` survives 5/5 *with diag streaming*. So the trigger is accumulated console state by the time those tests run in file order, not luck. Still not a regression (they reproduce on the pre-refactor build), but "intermittent" is the wrong word for it and sends the next person hunting the wrong thing.

Unrelated, worth knowing: this board arrived with **PERF DIAG persisted ON**. The serial `diag` command is explicitly non-persisting (`set_diag_live(..., persist=False)`), so it came from Settings at some point — and it slows frames enough to aggravate everything above. Cleared.

### nikola-j — 2026-08-21

## The async-overlap lever has meters now, and two defects it was hiding are fixed (2026-08-22)

`p4_display.py` had **zero references anywhere in the tree** — no test, no tool, not even a source grep. That is why both of the following were invisible. It now has `tests/test_p4_display.py` (16 tests, loaded by path against stubbed `moy_dsi`/`moy_ppa`/`machine`, so it works on a fresh checkout with an empty staging dir).

### `P4Compositor.sync()` was `pass`, and it had a live caller

Correct when written; not once a deferred composite or drag stamp leaves DMA in flight (`_busy3`). The caller is `device_boot.py`'s **backlight gate**, which binds `getattr(self.comp, "sync", None)` to a local before invoking — which is why a grep for `comp.sync()` finds nothing and an earlier survey concluded "nothing calls it".

Both arms matter: `_busy3` non-empty with `_pend3` empty is the obsolete-drop state, and the 2-buffer lane keeps its pending in `_pending`, which a `_busy3`-only fence would miss.

### A fence-kind downgrade on the most perf-tuned path

A frame carrying **both** a deferred game composite and a registered drag/scroll stamp filed its queued entry as `"stamp"`, so `present_pending` took the non-blocking `done()`-gated path for what was really a game composite — whose source canvas the cart's next `_draw` overwrites. Reachable whenever a non-topmost game window composites while the topmost is dragged (`wm_windowed.py` gates the stamp on topmost only).

The kind is now decided by whether a composite is pending, which can only ever **upgrade** a fence, never downgrade one. **Owner-verified on glass: window drag behaves.**

### `overlap_stats()` — measured on glass

`(deferred, obsolete, fences, fence_us, game_n, game_us, timeouts)`, on the PERF line and in the dev channel's `state` (no PUMP line was invented — this board stages no `device_diag`).

| state | reading |
|---|---|
| idle desk | `[0, 0, 0, 0, 0, 0, 0]` |
| Brick Siege running | `[364, 0, 0, 0, 363, 73914, 0]` |
| + 6 s | `[951, 0, 0, 0, 950, 182628, 0]` |

Three things that were previously unknowable:

- **`fences=0`** — the blocking reuse fence in `flush()` never fires, so the triple framebuffer is genuinely doing its job. Nothing could say that before.
- **`game_us / game_n` ≈ 192 µs** per blocking game fence. It runs inside `FrameLoop.present()`, which is untimed, so it had been landing in `busy=` unattributed — and the 15 ms figure in the source was a comment, not a reading. That also makes the fence-kind fix above nearly free.
- **`obsolete=0`, `timeouts=0`** — no frame composited-then-dropped, and the new bounded `moy_ppa` waits never fire.

### `moy_ppa`'s five unbounded spins are bounded

`while (s_done != s_submitted) {}` × 5 (one of them inside shipped `blit_crisp`) hung the VM core with the GIL held if a completion ISR was ever missed. All five now go through one 500 ms fence, compared **signed**: a completion landing after a fence gives up pushes `s_done` past `s_submitted`, and an unsigned compare then reads billions in flight and wedges every later fence permanently. `moy_ppa.stats() -> (submitted, done, timeouts)`, and `timeouts` rides `overlap_stats()` out to where it can be read.

On-glass suite after all of this: **25/25**.

### nikola-j — 2026-08-24

**WiFi: the buffer set had silently never applied — fixed and measured (d13c6c2, 2026-08-24).**

`esp_wifi_remote` redefines every `CONFIG_ESP_WIFI_*` as a promptless mirror of `CONFIG_WIFI_RMT_*`, so upstream's `sdkconfig.p4_wifi_common` asked with a dead name since bring-up: it asks 16/64/64/32/32, the generated config carried **10/32/32/6/6**. With `TCP_WND` already 65534 that is exactly the half-set state 0890249 measured 20× slower than stock on the S3 (big window vs reorder window 6) — and it is consistent with this board's one recorded wifi number, the 2026-08-02 OTA at ~55 KB/s vs the T-Deck's ~137.

`boards/MOYBYTE_P4/sdkconfig.board` now states the set in the RMT namespace; the guard picks it up. Measured on glass (AP `Jovicic_RPT`, single AP for both boards):

- **RX, raw socket host→board, 4 MB:** 1.51 MB/s cold, then **3.18 / 3.24 MB/s** — ~1.5× the S3's post-fix 2121 KB/s. New-arm only; the old arm was not reflashed for an A/B (the fix restores upstream's own intent, so the claim rests on the generated config + these absolutes).
- **TX, webhost serving the 541 KB wasm bundle:** 390–626 KB/s, vs the T-Deck's 1.1–1.3 MB/s *on the same AP*. That gap is not the radio — it smells like `moy_webserver`'s frame-tail blocking-budget sends. **Open question**, unranked.

Board→host `connect()` fails `EHOSTUNREACH` on this AP (repeater; host→board works fine) — a bench gotcha, not a board bug: measure RX with the board listening.

### nikola-j — 2026-08-24

**Roster re-sweep needed before trusting the post-#159 table (flagged 2026-08-24).**

During the REPR_C A/B (the espnow lockstep fix, `98419ff`) both arms measured ~4fps under this issue's post-#159 roster table on the same board — Sky Run 58.0/56.5 vs the table's 61.7, Sakura ~51 (python cart; table lists the Lua twin at 62). The delta is NOT REPR_C (it shows on both arms) — candidates are this week's stack changes (esp_hosted 2.7.0→2.12.12, `ESP_HOSTED_MEMPOOL_PREFER_SPIRAM=y`, `MICROPY_PY_ESPNOW` + moy_c6 baked in) or measurement conditions (my 8–12s windows via `tools/p4_perf.py` vs the table's 16s settled, reset-per-cart procedure). Re-run under this issue's own procedure before optimizing against either set of numbers. REPR_C itself measured ~1.5fps on one cart, noise on the other, paired same-tree/same-flash — and it ships regardless: float width is part of the lockstep contract (`docs/espnow_p4_2026-08.md` Phase E).

### nikola-j — 2026-08-24

2026-08-25, espnow stall/latency session (commit b633c31; docs/espnow_p4_2026-08.md Phase F). P4-specific ledger:

- `esp_now_send` was a synchronous hosted RPC (`rpc_slaveif_custom_rpc` waits for the slave's response): **10.2ms median blocked on the VM core per send** (min 6.8, p99 11.3), ~45 sends/s in a match = ~10ms of every linked frame. Now a 12-deep TX queue + sender task in modmoy_c6: **20us median**; queue-full answers ESP_ERR_ESPNOW_NO_MEM; `moy_c6.stats()` grew tx_qfull/tx_rpc_err (8-tuple).
- Busy-poll RTT through the shim: 7.3-8.1ms med vs the S3 pair's 1.3ms — the RPC legs, not the air.
- In-match RX loss (~34% of the T-Deck's packets, phases 2b/2c/2f) was NOT the shim: the BLE keyboard's 100%-duty background scan on the shared C6 radio (see #7). With the scan at 10% duty: idle-desk RX 29.5/s of 32.5 offered.
- Diagnostic shape worth keeping: the Guition passively sniffing the same air heard the T-Deck's full 49/s while the P4 heard 35/s (air exonerated, RX path convicted); and every blocking bench measured clean because a stalled frame loop stops re-arming the scan.
- Match verdict: P4<->T-Deck **1.3-2.4% stalled ticks @ 29.6-29.7 ticks/s at DELAY=2** (Phase E: 5.7-6.9% @ 28.6). DELAY=1 on this pair stays 25-30%: emit-to-air (queue + ~10ms RPC) and event-to-drain plus tick quantization consume the whole one-tick budget (arrival-margin medians 0-7ms). The adaptive delay (starts 1, raise-only) escalates this side to 2 by ~6s. Open transport levers if 33ms is ever wanted here: ride the hosted DATA path instead of the RPC seam, and gate resends so a tick's emit never queues behind one.

### nikola-j — 2026-08-25

2026-08-25, the C6 ships to a person (commit 607ba35; docs/espnow_p4_2026-08.md Phase G is the record). Owner call implemented: CI publishes the C6 artifact and Settings -> UPGRADE C6 RADIO does the download/check/flash.

- CI's p4 job builds the slave from the same managed-component checkout as the host image; `latest-p4.json` now carries a `c6` block (version read from MOYC6_SHIM_VERSION in the proto header — bump it for ANY slave change) under its OWN signature `c6_sig` (the app `sig` covers only app fields; without a second signature the radio's firmware would be the one unsigned thing in a signed manifest). Verified live on firmware-beta: c6 v2, 1.2MB, both signatures present.
- Device side: `device/moy_c6_update.py` behind the P4-gated Settings row. Version gate is SELF-REPORTED (new MOYC6_V_VERSION verb; stock slave and v1 shim answer nothing = older than everything, which IS the "espnow not available" case). Download rides OtaUpdater's streaming verbatim; flash is the hosted slave OTA at 1500B/chunk; the flow ends in a full console reboot (no live re-verify — the D-tail npl minefield).
- On-glass end to end via a LAN card-manifest: offer -> ~35s download -> ~105s flash (one chunk per painted frame; batching like install's max_blocks=8 is the obvious future trim) -> self-reboot -> shim_version()==2 -> live P4<->T-Deck match on the new slave -> second run answers UP TO DATE.
- Two real bugs found by the flow: the update screen's redraw gate only whitelisted firmware phases (a pumped-from-draw flow freezes when the gate closes — c6 phases listed now), and modmoy_c6's `s_ack_err` was NEVER WRITTEN — every handshake returned 0, so PING "worked" by 0==ESP_OK, slave INIT failures read as success, and the version readback said None while the slave answered correctly. The ACK's err travels now.
- Desk C6 now runs shim v2 via the shipped flow itself.

### nikola-j — 2026-09-02

## 2026-09-02 — the P4 rebooted on every tool attach, and the push is raw now

- **Every open of the CH343 port power-cycled the board** (three opens, three `rst:0x1 (POWERON)`, a 60 s desktop boot each): the kernel raises DTR and RTS on open and pyserial lowers DTR before RTS, and RTS-high-DTR-low is the auto-reset circuit's EN pulse. `P4Board` opens with DTR raised, lets RTS drop, then DTR (`1725d40`); `push_cart` no longer resets a board that answers (`26137b6`). Consequence for this issue's older numbers: any P4 figure taken right after a tool attach was measured about a minute after a cold boot with the launcher still building covers.
- **Cart push**: one raw `recv` command, 4 KB windows on this UART — a 124 KB main.lua in 15 s, which is exactly 115200 baud. `MICROPY_HW_UART_REPL_BAUD` is the only lever left (the CH343 does 6 Mbaud; the 260-byte RX ring becomes 0.4 ms of slack there).
- **Current PICO-8 port numbers on a warm desk** (title · play): petal quest 63 · 63, moss moss 30 · 28, dank tomb 35 · 35, pico off road 62 · 30. Open: moss moss read 35–39 in the post-boot rounds and 28–30 warm; not understood.
- The `view(128,120)` zoom hint is not honored here on purpose: the full 128x128 fits at 4x, and the 5x the crop bought cost a fifth of the frame through the crisp composite (`9c526ac`).

### nikola-j — 2026-09-08

## Lever 4b: `srm_blit` scopes its out picture and its writeback to the block's rows

`b0c9d08` on a worktree branch (not pushed). Both A/B halves flashed from the
same worktree off dev's tip `f58d55b` — this board had been running an older
build, so the before column is a fresh flash of the tip, not what was on it.

**What changed.** `blit_scale`/`blit_async` (the game composite and the drag
stamp) still handed the driver the WHOLE framebuffer as the out picture and
wrote back all of it per submit. They now scope both to the rows the block
lands on, exactly as `rotate`/`rotate_scale` already do. The whole buffer is
kept when the row stride is not a whole number of cache lines, because the
driver rejects an out buffer whose address or size is unaligned. The crisp path
already scoped per band and is untouched.

**Why it is safe.** The IDF driver's own out-window sync is already row-scoped
— `ppa_srm.c` writes back the in window and invalidates `pic_w * block_h` from
`block_offset_y`, not the buffer — so rows outside the block are never
invalidated and keep their dirty CPU lines, and `moy_dsi.show()` msyncs the
whole framebuffer before the scan-out switch. The writeback was covering rows
the driver was never going to touch.

### Submit cost, measured on glass

`blit_async` only enqueues, so timing 10 of them with the fence taken
separately isolates the CPU-side submit from the DMA. The CPU fill that dirties
the framebuffer is setup, outside the clock.

| block | destination | before | after | delta |
|---|---|---|---|---|
| game, 640×480 @ 0,0 | CPU-painted fb | 1510 us | **583 us** | −61% |
| stamp, 320×240 @ 350,180 | CPU-painted fb | 1528 us | **501 us** | −67% |
| game, 640×480 @ 0,0 | clean fb | 122 us | 98 us | −20% |
| stamp, 320×240 @ 350,180 | clean fb | 111 us | 105 us | — |

Note the before column does not vary with block size — that is the whole-buffer
walk, and it is what the change removes.

### Shipping fps (diag off, `--secs 12`)

| cart | before | after |
|---|---|---|
| Star Catcher | 62.0 | 62.5 |
| Sky Run | 54.0 | 55.0 |
| Hop Quest | 54.5 | 54.5 |
| Brick Siege | 62.0 | 61.5 |

### `--diag` (fps, draw/flush/logic/render/chrome ms)

| cart | before | after |
|---|---|---|
| Star Catcher | 62.0 — 11/0/0/3/8 | 62.0 — 12/0/0/3/8 |
| Sky Run | 49.0 — 15/0/0/6/8 | 49.0 — 15/0/0/6/8 |
| Hop Quest | 48.5 — 16/0/1/6/8 | 48.5 — 16/0/1/6/9 |
| Brick Siege | 56.0 — 13/0/1/4/8 | 55.0 — 13/0/1/4/8 |

`flush` is 0 ms on this board and stays 0 — the DSI scans, so the composite
lands in `draw`, not in a flush.

### Verdict

**Nearly a millisecond off the submit, and cart fps does not move — and those
two facts are consistent, not contradictory.** A quiet game frame composites
over a framebuffer nothing else CPU-drew that frame (the module's own comment
says so), and that case was already ~122 us. The ~1 ms lands on the frames
where the framebuffer IS painted — the drag stamp, which is exactly the case
the writeback exists for and the case the `--secs 12` cart runs never enter.

So: **shipped for the drag frame, a measured null on cart fps.** Anyone chasing
the cart number should not count this one.

On-glass suite after the flash: **26/26 passed** (an earlier run against the
same before-image showed 3 `_verify_manifest` NameErrors that did not reproduce
— a settling artifact right after the flash, not a real failure). `moy_ppa`
timeouts 0, scan-out underruns 0.

### nikola-j — 2026-09-09

## 2026-09-09 — the P4 engine's read side, and a shared `moy_ppa` change (dev `98b18ba`)

Measured on the Guition P4 and relevant to both P4 boards' `native/p4/moy_ppa`: the SRM engine reads PSRAM at ~40 MB/s but internal SRAM at ~4× that, and writes PSRAM at ~140 MB/s; the AXI GDMA reads PSRAM into SRAM at ~130 MB/s for ≥40 KB spans (~80 µs setup per transfer, so never per row); a 1:1 PPA copy from PSRAM is barely faster than a rotate. The rotated compositor now bounces big blocks through SRAM off the CPU (`rotate_bounce`, a worker on core 1) — details and the three traps in #220. Two things every `moy_ppa` caller inherits: every SRM submit goes through one module lock, and a rotated output block narrower than ~8 px never completes in the engine (a silent hang, not an error). The Waveshare's compositor does not call the bounce; its build was rebuilt with the module and nothing else changed for it.

### nikola-j — 2026-09-30

## SD cards for the P4 boards (owner, 2026-09-30)

The owner is getting microSD cards for both P4s. When a card is in, it becomes the cart store, as on the Guition S3; the internal flash store stays the fallback when there is no card. That settles the wasm plan's open question about requiring SD on the P4s: use a card when it's there, never require one.

What that needs, once the cards are in the boards:
- **Power and mount at boot.** Both boards' slots are SDMMC slot 0, 4-bit (CLK 43, CMD 44, D0–D3 39–42), powered from the P4's internal LDO channel 4. Stock MicroPython never turns that channel on, and slot 1 is the C6's WiFi transport, so it must not be touched. The Waveshare README has the verified power-on and mount.
- **Carts on the card.** `ws.carts_root` becomes `/sd/carts` when a card is present, seeded on the first boot with a card, as the Guition S3 does (stage 4 in its README).
- **Tests.** The on-glass suites run with a card in, and the flash store is still covered with none.

This lets Doom fit on the Guition P4, and compiled modules stop costing internal flash.

### nikola-j — 2026-10-13

**Shell layout step 1 (console mode as WM state) — the Waveshare P4's off-heap census and image cost** (2026-10-13; branch `console` 5c146998 on dev bfbe3a60)

`tools/mem_census.py p4 offheap`, dev bfbe3a60 image, fresh boot, on the desk with nothing open:

| reading | value |
|---|---|
| PSRAM free / largest block | 25,620,080 B / 25,165,824 B |
| moy_glass kernel bytes, canvases | 2,684,928 B, 5 (peak 4 rows) |
| pixel pool | bound 2,097,152 B, 0 B used, 0 evictions |
| moy_alloc owners | 20 buffers, 229,874 B: five 32 KB cover pixmaps, `covers._buf` 38,912 B, 14 cover sources (0.4–7.5 KB) |
| unowned | none |

So with the desk at rest the off-heap PSRAM is almost all free in one block. Parked windows keep their stamps (each app window's `win.buf` is a root-canvas layer at the window's content size); when a compiled cart's fit check fails, those stamps are released oldest-first, then the home's retained frame.

Image headroom (build print): Waveshare P4 **1634 KB** on the branch against 1637 KB at dev bfbe3a60; T-Deck 870 KB on the branch.

### nikola-j — 2026-10-13

**Shell layout step 2 (worktree commit `e1049acc`, not yet on dev), Guition P4.** The rotated compositor's one boot-time strip (`strip_h`, 1280x18 set in `desktop_spine.py`) is now a rect list (`set_strips`/`strip_moved`/`strips()`/`strip_stats()`, `MOY_ROT_STRIPS` = 4 coalesced, `MOY_ROT_RECTS` = 8 = game + 3 damage + 4 strips). On glass it publishes one strip, `(0, 0, 1280, 36)` (the fs-2 bar), and a still bar is rotated on no play frame. Quiet-play cost and the home drag numbers are in #66's comment for this step. Image: `App image: 4646112 bytes of a 6291456-byte ota_0 slot -- 1645344 bytes headroom (1606 KB)`. The on-glass suite, run without the GSL3680 pointer test (the touch chip is down until a power cycle): 77 passed, 1 skipped; the first run failed `test_the_wasm_engine_costs_the_idle_desk_at_most_a_constant` (181427 free vs a 184897 baseline) after an hour of benches and A/B runs on the same boot; it passed on a fresh boot.

### nikola-j — 2026-10-14

**Shell layout step 5 on the P4s** (commit 4f1ade6a, branch `bars`, not merged; 2026-10-14).

- Board passes on the 4f1ade6a images: Waveshare P4 89 passed / 1 skipped / 0 failed, headroom 1606 KB; Guition P4 `-k "not gsl3680"` 78 / 1 / 0, headroom 1581 KB (touch rows not run: the GSL3680 touch chip is down, needs a power cycle). T-Deck 78 / 1 / 0, 843 KB.
- **Guition P4 side-bar wedge check** (the §14/§18 B gate): a left bar 20 rows (40 px) wide under a top bar, its strip published to `moy_rot_set_strips` beside the top one ((0,0,1280,36), (0,36,40,764)). Desk phase: every strip re-rendered and rotated every frame, 272 frames in 8.3 s; play phase: Brick Siege in its desk window with the 40-px strip handed to the compositor as moved on EVERY frame, 939 frames in 15.3 s (61 fps). No wedge, the board answered `state` throughout and after; the layout was unpicked after. Side edges are therefore open on the Guition P4 as on every WM. On-glass screenshot of the left bar: /tmp/theming_gallery/step55/glass_guition_p4_leftbar.png.
- Guition P4 roster fps, before/after/two-bar layout, and the Waveshare desk-drag rows under two bars and a side bar: #66's comment of the same date.

### nikola-j — 2026-10-14

**Shell layout step 6 on the P4s** (da0457f8; numbers in #66's comment of the same day, https://github.com/moybyte-org/moybyte/issues/66#issuecomment-6159221933).

- A popover change (open, a row moved, close) on the desk is drawn as its rect alone, owed to each REAL buffer of the root: the Waveshare's triple buffer takes three frames, the Guition P4's persistent paint buffer one. The first popover change after a full frame still pays the windowed WM's full-paint debt on the Waveshare (two full frames, ~88 ms each over three windows); every change after that is 3–9 ms.
- Memory: two snapshot layers (the pixels under the popover, up to 324×316×2 at cs2/fs1) and one face layer (only while a popover overlaps a playtest), off-heap layers grown to the largest popover and kept; the Player's fit check releases them once no popover is live, after the parked stamps.
- The system menu over a bottom bar drew its rows at the top of the glass (the C painter's fixed top edge) — fixed; and closing the menu over the desk on 4f1ade6a left its pixels on screen (the desk and settled windows skipped, nothing repainted under it) — the snapshot restore fixes it.
- Board passes on da0457f8: p4 90 passed / 0 failed, 1594 KB headroom; guition_p4 79 / 0 with `-k "not gsl3680"` (touch chip down), 1569 KB.

### nikola-j — 2026-10-15

**Theming phase 6 end gate on the P4s** (`bc073f04`, 2026-10-15; the full tables are in #66: https://github.com/moybyte-org/moybyte/issues/66#issuecomment-6184992850).

- Board pass: Waveshare P4 92 passed / 1 skipped / 0 failed, headroom 1501 KB (1577 at the phase-5 gate fixes, `841f83b3`). Guition P4 81 / 1 / 1, headroom 1476 KB (1552). The one failure is `test_the_pointer_is_the_gsl3680`: the touch chip is down until a power cycle.
- No regression on either P4. Guition P4 against the phase-5 gate: PLAY 174 → 160 ms, home drag 59/69 → 55/58, live wallpaper 97 → 92, Appearance app drag 115 → 73. Every idle row paints zero. The Waveshare's edit-thrash +5 ms against step 7 was bisected to no step: the step-7 image reads the same 187 ms.

### nikola-j — 2026-10-16

**The 2026-10 look, step 8: the P4 port's rows (2026-10-16).** The full step-8 tables for all four boards are in #66's comment of the same day (https://github.com/moybyte-org/moybyte/issues/66#issuecomment-6208850041). Image `64572552` (dev tip: look steps 3–7). Base `d1b251b6` was built and flashed on the Waveshare this session. Painted frames only, PERF DIAG off, median / p90 ms; an empty row paints zero frames.

| board | headroom (floor) | passed | skipped | failed | failing |
|---|---|---|---|---|---|
| p4 | **1106 KB (1024)** | 94 | 1 | 0 | |
| guition_p4 | **1081 KB (1024)** | 83 | 1 | 1 | `test_the_pointer_is_the_gsl3680` (the touch chip is down) |

Headroom against base: Waveshare 1502 → 1106 KB, Guition P4 1477 → 1081 KB. Step 3's font set took 298 KB and steps 4–7 another 98 KB. `tools/p4_conformance.py --shapes` matches the host on all 16 cases on both P4s, and `glyph_lane_matches_host` passes on both.

**Window drag (`--shadows`, Calc over Files, 409×360 each, 12 px apart):**

| | Waveshare | Guition P4 |
|---|---|---|
| night (no depth), any drag shadow | 23–24 / 30 | 39 / 40 |
| Moy Day: full / **small** (default) / none | 35 / 32 / 29 | 51 / 48 / 46 |
| Moy Night: full / small / none | 37 / 34 / 32 | 53 / 50 / 48 |
| desk idle after every drag | 0 painted | 0 painted |
| home glide / fling, night · Day · Night | 41/39 · 41/40 · 41/39 | 55/56 · 56/55 · 56/56 |

On the Waveshare, Moy Day's desk layer per frame (night → full / small / none): the cache restore takes 2.6 → 4.3 / 4.2 / 3.9 ms, and the shadows and fringes take 0.04 → 8.6 / 5.3 / 3.4 ms. Clipping the shadows to the restored strips alone moved nothing (35/32/29 → 35/31/29), so that change was not landed.

**Backdrop (Waveshare):** the home raster is 231 ms, run once at a theme load (a 121 ms first frame) and at each mode switch (113 / 103). Over the backdrop the home drags at 39, flings at 41 and glides at 42 with 0 rasters, and its idle paints zero.

**Painter (Waveshare, µs per call):** frame (depth) 378; frame_under full / small / none 2252 / 798 / 228; cast card 96×96 1161; rrect 230×140 511; shadow 230×140 blur 16 2105. The button is 95 / 189 and the frame 113 / 293, against step 9's 87 / 185 and 111 / 288.

**Home (`--home`) on the Waveshare, base → now:** drag 42 → 37, fling 41 → 43, flicks 47 → 47, glide 41 → 41, tab 112 → 112, live wallpaper 58 / 58 → 59 / 60. Nothing moves 3 ms. The phase-6 gate's 37s for these rows came from other conditions.

**Text over a backdrop (Waveshare), default fonts → 4 bpp Inter:** home drag 41 → 42 (701 glyph reads), Settings repaint 30 → 31, Files 24 → 26. Idle paints zero.

**Verdict:** the soft shadow is affordable while a window moves on both P4s, and the **small drag shadow stays the default**. Over none it costs +3 ms on the Waveshare and +2 ms on the Guition P4; the full shadow costs +6 / +5. The P4s' image headroom, under 100 KB above the floor, is what binds next.

### nikola-j — 2026-10-18

**Shadows stay (2026-10-18, branch `shadows-stay`, `c75833d4`): the P4 rows.** The full tables, the T-Deck's included, are #66's comment of the same day (https://github.com/moybyte-org/moybyte/issues/66#issuecomment-6253027187). Owner decision: a shadow must not pop, so a dragged window casts the theme's full shadow (the `ws.wm.drag_shadow` knob is gone) and the desk home's shelf cards cast while the shelf moves. `tools/p4_bench.py --shadows`, painted frames, PERF DIAG off, median ms.

| | Waveshare | Guition P4 |
|---|---|---|
| window drag, Moy Day: full / small / none (image at start) | 50 / 46 / 45 | 54 / 51 / 50 |
| window drag, Moy Night: full / small / none (image at start) | 52 / 49 / 49 | 56 / 53 / 52 |
| window drag, this branch (full), Day · Night | 49 · 51 (small patched back: 45 · 48) | 54 · 56 (own image, knob at full) |
| shelf held-key glide, Day · Night: at rest only → moving too | 66 · 66 → 71 · 70 | 90 · 90 → 97 · 96 |
| shelf fling, Day · Night: at rest only → moving too | 37 · 37 → 42 · 41 | 45 · 45 → 50 · 50 |
| desk idle, home idle after each | 0 painted | 0 painted |

**Verdict:** the full drag shadow costs +3–4 ms (Waveshare) and +3 ms (Guition P4) over the small one, as at step 8; the shelf's casts in motion cost +4–5 and +5–7 ms. Both applied, per the ruling. Two things these runs show that were not chased: every drag reads ~15 ms dearer than step 8's on both boards, under every shadow size, and the desk's held-key glide (66 / 90 ms) is far over step 8's 41 / 55. Waveshare headroom with this branch: 2945 KB (floor 1024).

### nikola-j — 2026-10-20

**Waveshare P4 drag flicker: fixed in e2af53f0 (2026-10-20).**

Cause: the DSI triple-buffer round robin (since efcf5d11, 2026-07-27) could hand a drag frame the buffer the panel was scanning, when two queued shows were still waiting on PPA DMA. That frame's backdrop restore reached the glass before its stamp, so the window vanished for one refresh. Fix: `moy_dsi_show_landed()` at flush start, plus `claim_back()` (fence and wait for refresh, at most 40 ms) in `present_pending`.

On glass, Settings window, six drags, 273 frames (259 stamp frames), PERF diag on:

| image | stamp frames drawn into the scanned buffer | fps | fence_ms/s |
|---|---|---|---|
| 721aa9fc | 84 / 259 | 24–28 | 84–108 |
| e2af53f0 | 0 / 259 | 27–29 | 47–58 |

wmr 10–11, wmw 8, wms 7, chrome 21–31 unchanged. PROJECTS window (896 px, crosses the screen edge so `blit_strip_async` declines → CPU stamp): 13–17 fps, wmw ~44, wms ~28, 0 scanned-buffer frames. Board pass p4: 94/1/0.

### nikola-j — 2026-10-20

**GSL3680 (Guition P4 touch) fixed in 784560e6 (2026-10-21).** The "needs a power cycle" failures recorded here since 2026-10-05 were the start-up sequence: it wrote to the chip before resetting it and cleared 0x88. The firmware upload succeeded (4587 records) but 0xB0 never read 0x5A5A5A5A. It now pulses RST first, clears 0x80 (as Linux silead.c and the Android gslX680 driver do) and retries the start-up once (MOY_GSL_TRIES 2). The board's I2C sleep also had a floor bug (5 ms waits were 0 ticks at 100 Hz). Diagnostics: `touch.gsl_sig`, `gsl_tries`, `gsl_werr`, `gsl_ms`. Board pass guition_p4: 84/1/0.

### nikola-j — 2026-10-21

## Baseline before the 2026-10 app/editor restyle (dev 784560e6)

All four boards on one image built from dev `784560e6` in a worktree and flashed with `tools/board.py pass`; every on-glass suite green (tdeck 87 passed / 1 skipped, guition_s3 81 / 1, p4 94 / 1, guition_p4 84 / 1, 0 failed). One run per number, no repeats, WiFi off, boards measured one at a time, each rebooted before its shell run so "after boot" memory is a fresh desk. Nothing was changed for the measurement.

How to read the tables:
- **Shell rows** are `tools/p4_bench.py`'s end-to-end painted-frame meter (the `Bench` class: one sample is a `ws.frame()` that painted; the redraw gate makes an idle frame a no-op, so an idle row reads `0` painted frames, which is the pass, not a miss). `fps@median` is 1000 / median ms of the painted frames. The home, Library and console-mode rows are `p4_bench.py --home` and its default run; the app, Editor, Paint, Notes, system-menu and window-drag rows are the same `Bench` driven over `ws.open_app` / `ws.open_in_editor` / `ws.editor_app.set_tab` and the dev channel's `swipe` and `drag`.
- **PERF diag column**: the gesture repeated for about 5.5 s under `diag 1`, median of the PERF samples (`loop` is frames looped a second; draw and chrome are the console's EMAs of the last painted frame, so at idle they are stale). `wmr/wmw/wms` and `fence/gfence` exist only on the windowed P4 tier; `None` is a field the board's line does not carry, never 0.
- **Notes typing**: the focused editor handle fed one key every 4 frames through a frame wrapper (about 15 keys a second at 60 loop fps); the dev channel has no key injection.
- **Carts**: `tools/p4_perf.py --board B` (shipping fps, diag off) and `--diag` (phases), the default roster.
- **Memory**: `heapcaps` (total, free, largest, low-water) and the python heap after a collect, after boot on the desk and with the Editor open on Star Catcher.

### Waveshare P4 (`p4`)

Image `784560e6`, build headroom 2598 KiB.

**Shell** (painted-frame ms from `tools/p4_bench.py`'s meter; fps@median = 1000/median; 0 painted frames = idle paints zero. PERF diag column = median of PERF samples under `diag 1` while the same gesture repeats for about 5.5 s; `None` = the board has no such field.)

| scenario | painted frames | median ms | p90 ms | max ms | fps@median | top layers (median ms) | PERF diag |
|---|---|---|---|---|---|---|---|
| home / desk idle | 0 | - | - | - | - |  | loop 62.5 fps, busy 1, draw 34, chrome 34, wmr/wmw/wms 27/2/None, fence/gfence 0/0 |
| home: home drag-scroll (slow) | 41 | 39 | 43 | 120 | 25 | launcher 37ms, cursor 0ms | |
| home: fling: frames until idle | 0 | - | - | - | - |  | |
| home: idle after the fling | 0 | - | - | - | - |  | |
| home: five short flicks | 100 | 41 | 43 | 118 | 24 | launcher 39ms, cursor 0ms | |
| home: held-key glide (12 presses right) | 22 | 90 | 125 | 127 | 11 | launcher 88ms, cursor 0ms | |
| home: idle after the glide | 0 | - | - | - | - |  | |
| home: tab switch (x4) | 4 | 126 | 130 | 130 | 7 | launcher 124ms, cursor 0ms | |
| home: home idle, live wallpaper moybyte.ocean_desktop | 34 | 81 | 82 | 256 | 12 | launcher 79ms, cursor 0ms | |
| home: home drag, live wallpaper moybyte.ocean_desktop | 74 | 76 | 79 | 85 | 13 | launcher 74ms, cursor 0ms | |
| Library / console mode: library idle | 0 | - | - | - | - |  | |
| Library / console mode: library drag-scroll  [reference] | 47 | 39 | 46 | 128 | 25 | launcher 37ms, cursor 0ms | |
| Library / console mode: PLAY, three windows parked | 2 | 186 | 186 | 186 | 5 | launcher 184ms, windows 108ms, cursor 0ms | |
| Library / console mode: X, three windows back | 2 | 249 | 249 | 249 | 4 | launcher 138ms, windows 109ms, cursor 1ms | |
| Library / console mode: X, one stamp released | 2 | 250 | 250 | 250 | 4 | launcher 139ms, windows 108ms, cursor 1ms | |
| Library / console mode: library idle, live wallpaper moybyte.ocean_desktop (desk parked) | 37 | 79 | 80 | 81 | 12 | launcher 77ms, cursor 0ms | |
| system menu open | 3 | 152 | 152 | 152 | 6 | launcher 32ms, windows 2ms, cursor 0ms |  |
| system menu idle | 0 | - | - | - | - |  | loop 63 fps, busy 1, draw 51, chrome 51, wmr/wmw/wms 28/2/None, fence/gfence 0/0 |
| app open: Calc | 1 | 134 | 134 | 134 | 7 | launcher 86ms, windows 46ms, cursor 1ms |  |
| app idle: Calc | 0 | - | - | - | - |  | loop 62 fps, busy 3, draw 55, chrome 55, wmr/wmw/wms 32/42/7, fence/gfence 0/0 |
| app drag: Calc | 21 | 27 | 36 | 75 | 37 | windows 23ms, launcher 2ms, cursor 0ms | loop 54.5 fps, busy 7.5, draw 27, chrome 27, wmr/wmw/wms None/24/6, fence/gfence 0/0 |
| window drag: Calc | 61 | 18 | 19 | 76 | 55 | windows 9ms, launcher 7ms, cursor 0ms | loop 44 fps, busy 17, draw 26, chrome 26, wmr/wmw/wms 5/9/7, fence/gfence 229.6/0 |
| app open: Settings | 1 | 125 | 125 | 125 | 8 | launcher 81ms, windows 41ms, cursor 0ms |  |
| app idle: Settings | 0 | - | - | - | - |  | loop 63 fps, busy 2, draw 33, chrome 33, wmr/wmw/wms 29/40/7, fence/gfence 0/0 |
| app drag: Settings | 28 | 26 | 41 | 87 | 38 | windows 22ms, launcher 2ms, cursor 0ms | loop 49 fps, busy 12, draw 29, chrome 29, wmr/wmw/wms None/32/7, fence/gfence 0/0 |
| window drag: Settings | 61 | 18 | 19 | 83 | 55 | windows 9ms, launcher 7ms, cursor 0ms | loop 45 fps, busy 15, draw 17, chrome 17, wmr/wmw/wms 5/10/7, fence/gfence 181.8/0 |
| app open: Files | 2 | 181 | 181 | 181 | 5 | windows 93ms, launcher 85ms, cursor 1ms |  |
| app idle: Files | 0 | - | - | - | - |  | loop 63 fps, busy 3, draw 45, chrome 45, wmr/wmw/wms 32/71/12, fence/gfence 0/0 |
| app drag: Files | 28 | 52 | 67 | 118 | 19 | windows 48ms, launcher 2ms, cursor 0ms | loop 33 fps, busy 21, draw 64, chrome 64, wmr/wmw/wms None/65/12, fence/gfence 0/0 |
| window drag: Files | 61 | 21 | 22 | 108 | 47 | windows 10ms, launcher 9ms, cursor 0ms | loop 43 fps, busy 15, draw 20, chrome 20, wmr/wmw/wms 6/10/12, fence/gfence 83.5/0 |
| app open: Appearance | 1 | 247 | 247 | 247 | 4 | windows 159ms, launcher 86ms, cursor 0ms |  |
| app idle: Appearance | 0 | - | - | - | - |  | loop 62 fps, busy 3, draw 57, chrome 57, wmr/wmw/wms 29/158/19, fence/gfence 0/0 |
| app drag: Appearance | 28 | 129 | 195 | 198 | 7 | windows 125ms, launcher 2ms, cursor 0ms | loop 24 fps, busy 31, draw 139, chrome 139, wmr/wmw/wms None/134/19, fence/gfence 0/0 |
| window drag: Appearance | 61 | 25 | 47 | 187 | 40 | windows 13ms, launcher 9ms, cursor 0ms | loop 23.5 fps, busy 40.5, draw 54.5, chrome 54.5, wmr/wmw/wms 17/93/17, fence/gfence 0/0 |
| app open: Storybook | 1 | 140 | 140 | 140 | 7 | launcher 86ms, windows 52ms, cursor 0ms |  |
| app idle: Storybook | 0 | - | - | - | - |  | loop 62 fps, busy 3.5, draw 67, chrome 67, wmr/wmw/wms 31/51/19, fence/gfence 0/0 |
| app drag: Storybook | 26 | 14 | 43 | 85 | 71 | windows 10ms, launcher 2ms, cursor 0ms | loop 59 fps, busy 7, draw 18, chrome 18, wmr/wmw/wms None/39/19, fence/gfence 0/0 |
| window drag: Storybook | 61 | 25 | 47 | 150 | 40 | windows 13ms, launcher 9ms, cursor 0ms | loop 29.5 fps, busy 28, draw 46, chrome 46, wmr/wmw/wms 16.5/40.5/17, fence/gfence 0/0 |
| app open: Get Carts | 1 | 6318 | 6318 | 6318 | 0 | windows 6226ms, launcher 90ms, cursor 0ms |  |
| app idle: Get Carts | 0 | - | - | - | - |  | loop 63 fps, busy 2, draw 47, chrome 47, wmr/wmw/wms None/33/7, fence/gfence 0/0 |
| app drag: Get Carts | 26 | 17 | 18 | 29 | 58 | windows 14ms, launcher 2ms, cursor 0ms | loop 57 fps, busy 7.5, draw 19, chrome 19, wmr/wmw/wms None/14/6, fence/gfence 0/0 |
| window drag: Get Carts | 61 | 18 | 18 | 69 | 55 | windows 9ms, launcher 7ms, cursor 0ms | loop 43.5 fps, busy 17.5, draw 18.5, chrome 18.5, wmr/wmw/wms 5/9/7, fence/gfence 319.4/0 |
| app open: Paint | 1 | 162 | 162 | 162 | 6 | launcher 86ms, windows 74ms, cursor 0ms |  |
| Paint idle | 0 | - | - | - | - |  | loop 62 fps, busy 3.5, draw 37, chrome 37, wmr/wmw/wms 30/75/20, fence/gfence 0/0 |
| Paint stroke | 41 | 49 | 50 | 119 | 20 | windows 45ms, launcher 2ms, cursor 0ms | loop 36.5 fps, busy 22.5, draw 48.5, chrome 48.5, wmr/wmw/wms None/53/19, fence/gfence 0/0 |
| window drag: PROJECTS | 61 | 25 | 47 | 120 | 40 | windows 13ms, launcher 9ms, cursor 0ms | loop 28.5 fps, busy 32, draw 48.5, chrome 48.5, wmr/wmw/wms 17/58/17.5, fence/gfence 0/0 |
| default desk run: projects window open+settle | 0 | - | - | - | - |  | |
| default desk run: projects window drag-scroll | 31 | 49 | 117 | 126 | 20 | windows 44ms, launcher 2ms, cursor 0ms | |
| default desk run: projects window tap card (opens Editor) | 2 | 76 | 76 | 76 | 13 | windows 72ms, launcher 3ms, cursor 0ms | |
| default desk run: settings idle | 0 | - | - | - | - |  | |
| default desk run: settings scroll drag | 28 | 27 | 109 | 110 | 37 | windows 23ms, launcher 2ms, cursor 0ms | |
| default desk run: settings tap row | 4 | 36 | 37 | 37 | 27 | windows 32ms, launcher 3ms, cursor 0ms | |
| default desk run: window drag (settings) | 61 | 52 | 52 | 135 | 19 | windows 42ms, launcher 7ms, cursor 0ms | |
| editor open | 1 | 159 | 159 | 159 | 6 | launcher 93ms, windows 64ms, cursor 0ms |  |
| editor tab switch: Config | 1 | 97 | 97 | 97 | 10 | windows 63ms, launcher 33ms, cursor 0ms |  |
| editor tab idle: Config | 0 | - | - | - | - |  | loop 60 fps, busy 5, draw 60, chrome 60, wmr/wmw/wms 30/63/19, fence/gfence 0/0 |
| editor tab switch: Blocks | 2 | 125 | 125 | 125 | 8 | windows 120ms, launcher 3ms, cursor 0ms |  |
| editor tab idle: Blocks | 0 | - | - | - | - |  | loop 61 fps, busy 4, draw 64, chrome 64, wmr/wmw/wms None/84/19, fence/gfence 0/0 |
| editor tab switch: Code | 2 | 105 | 105 | 105 | 9 | windows 101ms, launcher 2ms, cursor 0ms |  |
| editor tab idle: Code | 0 | - | - | - | - |  | loop 62 fps, busy 3, draw 66, chrome 66, wmr/wmw/wms None/73/19, fence/gfence 0/0 |
| editor tab switch: Sprites | 2 | 375 | 375 | 375 | 2 | windows 368ms, launcher 4ms, cursor 0ms |  |
| editor tab idle: Sprites | 0 | - | - | - | - |  | loop 62 fps, busy 3, draw 73, chrome 73, wmr/wmw/wms None/112/19, fence/gfence 0/0 |
| editor tab switch: Map | 2 | 2085 | 2085 | 2085 | 0 | windows 2080ms, launcher 3ms, cursor 0ms |  |
| editor tab idle: Map | 0 | - | - | - | - |  | loop 62 fps, busy 3, draw 76, chrome 76, wmr/wmw/wms None/86/20, fence/gfence 0/0 |
| editor tab switch: Scene | 2 | 93 | 93 | 93 | 10 | windows 88ms, launcher 3ms, cursor 0ms |  |
| editor tab idle: Scene | 0 | - | - | - | - |  | loop 62 fps, busy 3, draw 76, chrome 76, wmr/wmw/wms None/72/19, fence/gfence 0/0 |
| editor tab switch: Music | 2 | 67 | 67 | 67 | 14 | windows 63ms, launcher 3ms, cursor 0ms |  |
| editor tab idle: Music | 0 | - | - | - | - |  | loop 62 fps, busy 3, draw 72, chrome 72, wmr/wmw/wms None/47/20, fence/gfence 0/0 |
| window drag: Editor | 61 | 27 | 49 | 90 | 37 | windows 14ms, launcher 9ms, cursor 0ms | loop 28 fps, busy 35, draw 45.5, chrome 45.5, wmr/wmw/wms 5/37.5/17.5, fence/gfence 0/0 |
| Notes typing (1 key / 4 frames) | 199 | 14 | 14 | 15 | 71 |  | loop 50 fps, busy 20, draw 14, chrome 5, wmr/wmw/wms None/31/None, fence/gfence 0/188.9 |
| Notes idle (editor open) | 151 | 14 | 14 | 261 | 71 |  | loop 53 fps, busy 18, draw 14, chrome 5, wmr/wmw/wms None/32/None, fence/gfence 0/197.9 |

**Memory**

- after boot (desk): psram 32768K total, 23417K free (largest 23040K, low-water 23413K); sram 437K total, 271K free (largest 184K, low-water 271K); dma 404K total, 239K free (largest 184K, low-water 239K); gc heap holds 1023K, live 608K, 5 areas; python heap after collect: live 608K free 390K
- editor open: psram 32768K total, 19032K free (largest 18432K, low-water 18901K); sram 437K total, 253K free (largest 168K, low-water 242K); dma 404K total, 221K free (largest 168K, low-water 210K); gc heap holds 4092K, live 1989K, 7 areas; python heap after collect: live 1989K free 2008K

**Carts** (`tools/p4_perf.py --board p4`, WiFi off, median drawn fps over 4 windows of 2 s after a 4 s settle; diag column is the same run with `--diag`; phases are draw/flush/logic/render/chrome ms, `-` = no value for a Lua cart)

| cart | fps (diag off) | worst window | fps (diag on) | phase ms (diag on) |
|---|---|---|---|---|
| Brick Siege | 62.5 | 62.5 | 63.0 | 8/0/1/4/3 |
| Brick Siege Lua | 66.3 | 66.1 | 66.5 | -/-/-/-/- |
| Sakura | 30.1 | 29.7 | 30.0 | -/-/-/-/- |
| Sakura Lua | 30.1 | 29.7 | 30.0 | -/-/-/-/- |
| Hop Quest | 59.9 | 59.9 | 60.0 | 11/0/1/6/4 |
| Sky Run | 59.9 | 59.8 | 60.0 | 10/0/0/6/4 |
| Letter Blitz | 54.0 | 53.7 | 52.0 | 14/0/1/9/4 |
| Star Catcher | 62.5 | 62.5 | 63.0 | 7/0/0/3/3 |


The cart ledger and the other three boards are on #66, with the list of odd readings.

### nikola-j — 2026-10-22

## Candidate P4 levers from gpSP-esp32 (2026-10-22, unmeasured)

Source: midworld's GBA emulator on a P4-NANO (400 MHz, 32 MB PSRAM @ 200 MHz), [gpsp](https://github.com/midworld/gpsp) + [gpsp-esp32](https://github.com/midworld/gpsp-esp32), both GPL-3.0, so ideas only, no code. His frames (240×160 to a 320×240 SPI ST7789) are not comparable to our DSI desks; what transfers is how code and data sit in the cache.

**Already ours:** PSRAM 200 MHz, L2 256 KB (#159; he measured ~30% from 128→256 too), `-O2`, RVC in the firmware (`-march=rv32imafc_zicsr_zifencei_xesppie`) and in wamrc (`+m,+a,+f,+c`), C tasks pinned off the VM core, the MicroPython RV32 native emitter auto-applied to cart defs (`runtime/player.py`).

**To try, in order:**

1. **L1 DCache autoload over PSRAM.** Three register writes at boot (his `boards/p4_nano/p4_nano_cache.c`): `CACHE_L1_DCACHE_AUTOLOAD_SCT0_ADDR_REG` = `SOC_DRAM_PSRAM_ADDRESS_LOW`, `..._SCT0_SIZE_REG` = `esp_psram_get_size()`, `..._CTRL_REG` = `ENA | SCT0_ENA | (2 << TRIGGER_MODE_S)` (trigger 2 = prefetch on miss AND hit). He reports L1 ICache autoload and L2 miss-hit autoload crashed, so only L1 D. Helps CPU-sequential PSRAM walks: MicroPython heap, layer buffers, Lua tables, wasm linear memory; not PPA/GDMA. A/B on both P4s with the perf meters.
2. **Zcb (and the firmware `-march`) if our chips are rev 3.x.** He got ~7% on Doom from compressed code fitting the cache better. Check the chip revision in the boot log; if v3, try `+zcb` in wamrc's `--cpu-features` (#158) and a rev-3 `-march` for the image. He found Zba/Zbb/Zbs worth ~1% in all, and rev-3 Zcmt buggy in silicon: skip those.
3. **Two independent reads per loop step** in scattered-read C loops (palette/tile/map lookups): on the in-order core the two load chains overlap. Plain C, every board.
4. **PIE (#63's open item) only where there is no gather.** His one PIE win is vectorized *address generation* for affine backgrounds, reads kept scalar; PIE has no gather. So: fills, blends, 565 conversion, affine/scale address generation — not palette lookups.

**Logic-bound p8 titles are real (owner, 2026-10-22).** #66 already says so: celeste's render is 57% Lua interpreter, dank tomb is compute-bound on the T-Deck, and the remaining ceiling after the dispatch work is VM logic (#67). The interpreter's cheap levers are taken (jump-table dispatch, `MOY_HOT` placement in `lvm.c`/`ldo.c`/`ltable.c`), so for those carts the levers above are the interpreter's too: 1 for table/heap reads in PSRAM, 2 for the dispatch loop's cache footprint.

**Not on the list, and why:** a Lua JIT — LuaJIT has no RV32 backend, and a tracing JIT for dynamic Lua is a bigger project than gpSP's (ARM's instructions have fixed meaning; Lua's ops do not) — and an optimizing Python compiler beyond the native emitter. If logic-bound p8 titles become the wall after levers 1–2, the question to measure first is how much of their interpreter time is dispatch versus table/call work, since only the dispatch share is what a JIT removes.

### nikola-j — 2026-10-22

## After the 2026-10 app/editor restyle: the phase gate's perf pass (dev dc01101c), beside the baseline (784560e6)

The same measurements as the baseline comment, on today's dev, row by row. Each board was flashed once with `tools/board.py BOARD flash` from a worktree at dev `dc01101c` (the gate's board pass had already run; no suite was run for this). One run per number, no repeats, WiFi off on every board (`state` wifi down, no holder), boards measured one at a time, each rebooted and settled 20 s before its shell run. Themes as the gate's pass left them (T-Deck `custom` dark, Guition S3 `moy` light, Waveshare P4 `blocks` light, Guition P4 `custom` light); the baseline did not record its theme. Nothing was changed for the measurement.

The run is a tool now: `tools/shell_bench.py --board B --out DIR --gate` (the baseline's scratch driver and chain, plus the phase gate's new scenarios), and these tables are its `--report --against` the baseline's raw files.

How to read: as the baseline's ("How to read the tables" there), with each cell `before → after` (one value where they agree, one value alone on a new row) and:
- **Δ median**: after − before, ms; `new` = no baseline row.
- **flag**: median up more than 10% and 2 ms; `N→M frames at 60 Hz` where the median crossed a 16.7 ms boundary; `paints at idle` where an idle row that painted 0 now paints; `loop -N%` where PERF's looped rate fell more than 10%.
- **PERF diag** adds `gc n/total max`: the collector's stops summed over the ~5.5 s window (PERF's `gc=` field, new since the baseline).
- New rows: the Editor's Code scroll, the sprite pickers' open, the desk Editor's five workspaces and its docked playtest, My Art, the system menu's move, Paint's window drag and 27 s of strokes for the collector, the `tests/fixtures/ui_page` carts idle and with an arrow held, the pause menu over Star Catcher and the frames after Resume, memory after the home's carousel, and `p4_bench.py` `--painter`, `--repaint` (each app and `editor:code`), `--popovers` and (desk) `--desk-scale`.

Deviations from one clean chain: the T-Deck's `--home` and the memory after it were re-taken after a reboot (the first pass ran over a cart the shell run had left up); the Guition S3's shell run was re-taken after a reboot, after its other steps (a tool error stopped the first); `--painter` answered nothing on every board's first run (its snippet no longer found `ui_draw`; fixed in the tool) and was re-run on the T-Deck alone after its roster, on the others in order.

### Regressions, ranked by cost (measured, not fixed here)

1. **Notes on the Guition P4 is a collector storm.** With Notes merely open (fresh boot, no typing) PERF reads `fps=0/5`, busy ~190 ms, and `gc=11/980ms/89ms` every 2 s sample: about half of every second is spent collecting; in the shell run, typing and idle both read loop 3 fps, 0 painted frames, `gc 12/3000ms max 250ms` in 5.5 s. The Waveshare P4 paints but at 14 → 58 ms a frame (loop 50 → 13 fps), the window-stack pass `wmw` 31 → 92 ms; Guition S3 +7 ms (+30%, loop 35 → 29), T-Deck +3/+4 ms (+14-17%, loop 40 → 33). The surface is Notes on the public UI API (`f7c42799`).
2. **The desk Editor (step 30) costs 2-4× on the P4s.** Window drag of the Editor 27 → 125 ms (Waveshare, loop 28 → 12) and 80 → 163 ms (Guition P4), `wmw` 37 → 121 / 59 → 157: the window's content is re-stamped every drag frame. Tab switches +60 to +174 ms (Waveshare Blocks 125 → 284, Music 67 → 168; Guition P4 Blocks 159 → 333, Sprites 544 → 740, Music 94 → 212); a workspace switch is 129-187 ms (Waveshare) and 208-255 ms (Guition P4); a Code scroll paints 137 / 175 ms a frame at 17 / 5 loop fps; `--repaint editor:code` 165 ms (Waveshare).
3. **Guition P4 PSRAM with the Editor open: 5131K → 1080K free** (largest block 880K, low-water 1080K); the python heap holds 8184K in both runs, live 2342K → 2677K, so ~4 MB more is held outside it. The `--repaint editor:code` step then could not open the Editor (a device error, no frames). The Waveshare P4's python heap with the Editor open grows 4092K → 8183K (PSRAM free 19032K → 12539K), and after the home's carousel it holds 16365K (PSRAM free 5130K, largest 2944K).
4. **The menu popover over a running playtest repaints the desk under it every playtest frame** (`--popovers`, no baseline row): 306 ms a frame on the Waveshare P4 (sysmenu 117, launcher 94, windows 93 ms), 1161 ms on the Guition P4 (launcher 874 ms), for as long as the menu is open, idle included. The clock and battery popovers are 12-25 ms.
5. **Get Carts' drag**: Waveshare 17 → 51 ms (+200%, loop 57 → 33, `wmw` 14 → 47), Guition P4 22 → 55 (+150%), T-Deck 18 → 25 (+39%, loop -10%); its window drag Waveshare 18 → 26, Guition P4 24 → 54 (+125%). Get Carts opens at its designed (larger) desk size since `3e047d98`; its open frame on the Guition P4 is 8.4 → 10.3 s.
6. **Storybook's drag**: Waveshare 14 → 30 ms (+114%, loop 59 → 47.5, draw 18 → 35), Guition P4 31 → 38, T-Deck 10 → 14 (+40%); its open +3 to +12 ms everywhere.
7. **Image headroom down 356-392 KiB on every board**: T-Deck 942 → 586, Guition S3 979 → 623, Waveshare P4 2598 → 2207, Guition P4 2061 → 1669 KiB (all above their floors). 55 KB of it is the outline faces' table (`native/moy_gfx/moy_path_faces.h`); the rest is not split here (runtime/ is +10.8k net lines since the baseline: Paint, Storybook's stories, the desk Editor, Get Carts).
8. **T-Deck memory**: the python heap holds 2046K right after boot (was 1023K, 6 areas against 5; live 628K → 660K), PSRAM free 6002K → 4975K; with the Editor open PSRAM free 4870K → 3112K and the internal-SRAM low-water 60K → 25K, DMA-capable 53K → 17K.
9. **Paint's open** +19 to +25 ms on every board (T-Deck 28 → 48, Guition S3 37 → 56, Waveshare 162 → 187).
10. **Handheld Editor tabs**: T-Deck Map 130 → 203, Music 31 → 59, Blocks 33 → 44, Config 18 → 25, open 44 → 59; Guition S3 Sprites 662 → 808, Music 36 → 62, Blocks 38 → 49.
11. **Appearance's drag under PERF**: loop 24 → 6 (Waveshare) and 19 → 6 (Guition P4), busy 31 → 154 / 85 → 169, with 8 collections (558 ms) in the Waveshare window; its Bench median moved +12 / +13 ms. Its open +19 to +30 ms (Guition S3 161 → 191).
12. **Guition P4 window drags** +15-30 ms in the default run (settings 79 → 94, files 108 → 128); PROJECTS loop 19 → 12.
13. Smaller: edit thrash +14 to +30 ms; Letter Blitz on the T-Deck 55.4 → 53.3 fps (the only roster row that moved more than a fps; every other cart within ±1).

### New rows worth reading
- **Paint's collector**: one stop of 287 ms in 29 s of strokes on the T-Deck, 247 ms in 28 s on the Guition S3. On the P4s the 5.5 s stroke row carries one stop each, 156 ms (Waveshare) and 168 ms (Guition P4); the 27 s run, taken later with the Editor's 8 MB heap, saw none on the Waveshare and one of 325 ms on the Guition P4. How often it comes follows the heap's size at the time.
- **The `ui_page` fixture paints every frame at idle**, Python and Lua alike (172-189 frames in 3 s, 11-19 ms each, loop 41-58), where step 11a's perf expects a settled page to paint zero. A held arrow is the same cost.
- **Pause menu**: open 47 / 91 / 165 / 289 ms and each row moved 45 / 88 / 166 / 274 ms (T-Deck / Guition S3 / Waveshare / Guition P4); Resume's first frames are 15 / 9 ms on the S3s and 118 / 161 ms on the P4s (the launcher layer redraws, 86 / 143 ms). System menu move: 45 / 78 / 155 / 253 ms a row.
- **Better than the baseline**: Paint stroke 23 → 12 (T-Deck), 49 → 9 (Waveshare), 70 → 15 ms (Guition P4); Appearance drag loop 14 → 37 fps (T-Deck); T-Deck Sprites tab 568 → 480; "switch to a seed" 238 → 84 (T-Deck); the home's fling now paints its frames on the Guition S3 and both P4s (it painted zero in the baseline).
- The Guition P4's `--desk-scale` ran both passes at 1x (the 2x package did not take); its rows are named so.

### Waveshare P4 (`p4`)

Image `dc01101c`, build headroom 2207 KiB (was 2598, -391).

**Shell**

| scenario | frames | median ms | Δ median | p90 ms | max ms | top layers (median ms) | PERF diag | flag |
|---|---|---|---|---|---|---|---|---|
| home/desk idle | 0 | - |  | - | - |  | loop 62.5 → 63, busy 1, draw 34 → 36, wmw 2 → 3, fence 0, gc 0/0ms max 0ms |  |
| system menu open | 3 | 152 | +0 | 152 → 154 | 152 → 154 | launcher 33ms, windows 2ms, cursor 0ms |  |  |
| system menu idle | 0 | - |  | - | - |  | loop 63 → 62, busy 1, draw 51 → 53, wmw 2 → 3, fence 0, gc 1/65ms max 65ms |  |
| app open: Calc | 1 | 134 → 138 | +4 | 134 → 138 | 134 → 138 | launcher 90ms, windows 46ms, cursor 1ms |  |  |
| app idle: Calc | 0 | - |  | - | - |  | loop 62, busy 3 → 4, draw 55 → 57, wmw 42 → 43, fence 0, gc 1/66ms max 66ms |  |
| app drag: Calc | 21 | 27 → 28 | +1 | 36 → 37 | 75 → 101 | windows 24ms, launcher 2ms, cursor 0ms | loop 54.5 → 52, busy 7.5 → 10, draw 27 → 29, wmw 24 → 33, fence 0, gc 1/66ms max 66ms |  |
| window drag: Calc | 61 | 18 → 19 | +1 | 19 → 20 | 76 → 91 | windows 10ms, launcher 7ms, cursor 0ms | loop 44, busy 17 → 16, draw 26 → 18, wmw 9 → 10, fence 229.6 → 134.1, gc 2/134ms max 67ms |  |
| app open: Settings | 1 | 125 → 127 | +2 | 125 → 127 | 125 → 127 | launcher 82ms, windows 43ms, cursor 0ms |  |  |
| app idle: Settings | 0 | - |  | - | - |  | loop 63, busy 2, draw 33 → 40, wmw 40 → 41, fence 0, gc 0/0ms max 0ms |  |
| app drag: Settings | 28 | 26 → 27 | +1 | 41 → 36 | 87 → 75 | windows 23ms, launcher 2ms, cursor 0ms | loop 49 → 46, busy 12 → 13, draw 29 → 30, wmw 32 → 33, fence 0, gc 1/69ms max 69ms |  |
| window drag: Settings | 61 | 18 | +0 | 19 → 20 | 83 → 88 | windows 9ms, launcher 7ms, cursor 0ms | loop 45, busy 15, draw 17 → 18, wmw 10, fence 181.8 → 147.9, gc 1/69ms max 69ms |  |
| app open: Files | 2 | 181 → 184 | +3 | 181 → 184 | 181 → 184 | windows 96ms, launcher 86ms, cursor 0ms |  | 11→12 frames at 60 Hz |
| app idle: Files | 0 | - |  | - | - |  | loop 63 → 62, busy 3, draw 45 → 39, wmw 71 → 73, fence 0, gc 0/0ms max 0ms |  |
| app drag: Files | 28 | 52 → 53 | +1 | 67 → 68 | 118 → 133 | windows 50ms, launcher 2ms, cursor 0ms | loop 33 → 37, busy 21 → 17, draw 64 → 63, wmw 65 → 64, fence 0, gc 4/283ms max 71ms |  |
| window drag: Files | 61 | 21 → 22 | +1 | 22 → 23 | 108 → 111 | windows 11ms, launcher 9ms, cursor 0ms | loop 43 → 41, busy 15 → 19, draw 20 → 32, wmw 10 → 13, fence 83.5 → 54, gc 1/70ms max 70ms |  |
| app open: Appearance | 1 | 247 → 254 | +7 | 247 → 254 | 247 → 254 | windows 166ms, launcher 85ms, cursor 0ms |  | 15→16 frames at 60 Hz |
| app idle: Appearance | 0 | - |  | - | - |  | loop 62 → 61, busy 3 → 4, draw 57 → 60, wmw 158 → 167, fence 0, gc 1/70ms max 70ms |  |
| app drag: Appearance | 28 | 129 → 141 | +12 | 195 → 216 | 198 → 279 | windows 136ms, launcher 2ms, cursor 0ms | loop 24 → 6, busy 31 → 154, draw 139 → 138, wmw 134 → 122, fence 0, gc 8/558ms max 70ms | 8→9 frames at 60 Hz; loop -75% |
| window drag: Appearance | 61 | 25 → 26 | +1 | 47 → 48 | 187 → 223 | windows 13ms, launcher 9ms, cursor 0ms | loop 23.5 → 25, busy 40.5 → 37.5, draw 54.5 → 53, wmw 93 → 36.5, fence 0, gc 3/208ms max 70ms |  |
| app open: Storybook | 1 | 140 → 152 | +12 | 140 → 152 | 140 → 152 | launcher 90ms, windows 59ms, cursor 0ms |  | 9→10 frames at 60 Hz |
| app idle: Storybook | 0 | - |  | - | - |  | loop 62 → 63, busy 3.5 → 3, draw 67 → 70, wmw 51 → 58, fence 0, gc 0/0ms max 0ms |  |
| app drag: Storybook | 26 → 28 | 14 → 30 | +16 | 43 → 51 | 85 → 94 | windows 27ms, launcher 2ms, cursor 0ms | loop 59 → 47.5, busy 7 → 11.5, draw 18 → 35, wmw 39 → 36, fence 0, gc 2/141ms max 70ms | +114%; 1→2 frames at 60 Hz; loop -19% |
| window drag: Storybook | 61 | 25 → 26 | +1 | 47 → 48 | 150 → 99 | windows 14ms, launcher 9ms, cursor 0ms | loop 29.5 → 26.5, busy 28 → 34, draw 46 → 48.5, wmw 40.5 → 44.5, fence 0, gc 2/141ms max 71ms | loop -10% |
| app open: Get Carts | 1 | 6318 → 6107 | -211 | 6318 → 6107 | 6318 → 6107 | windows 6014ms, launcher 90ms, cursor 1ms |  |  |
| app idle: Get Carts | 0 | - |  | - | - |  | loop 63 → 62, busy 2 → 3, draw 47 → 55, wmw 33 → 76, fence 0, gc 0/0ms max 0ms |  |
| app drag: Get Carts | 26 → 28 | 17 → 51 | +34 | 18 → 70 | 29 → 76 | windows 47ms, launcher 2ms, cursor 0ms | loop 57 → 33, busy 7.5 → 22, draw 19 → 53, wmw 14 → 47, fence 0, gc 0/0ms max 0ms | +200%; 2→4 frames at 60 Hz; loop -42% |
| window drag: Get Carts | 61 | 18 → 26 | +8 | 18 → 48 | 69 → 113 | windows 13ms, launcher 9ms, cursor 0ms | loop 43.5 → 27, busy 17.5 → 35, draw 18.5 → 47.5, wmw 9 → 37, fence 319.4 → 0, gc 0/0ms max 0ms | +44%; loop -38% |
| app open: Paint | 1 | 162 → 187 | +25 | 162 → 187 | 162 → 187 | windows 98ms, launcher 87ms, cursor 0ms |  | +15%; 10→12 frames at 60 Hz |
| Paint idle | 0 | - |  | - | - |  | loop 62, busy 3.5 → 3, draw 37 → 56, wmw 75 → 41, fence 0, gc 0/0ms max 0ms |  |
| Paint stroke | 41 | 49 → 9 | -40 | 50 → 68 | 119 → 133 | windows 6ms, launcher 2ms, cursor 0ms | loop 36.5 → 57.5, busy 22.5 → 9, draw 48.5 → 32.5, wmw 53 → 64.5, fence 0, gc 1/156ms max 156ms |  |
| window drag: PROJECTS | 61 | 25 → 26 | +1 | 47 | 120 → 119 | windows 13ms, launcher 9ms, cursor 0ms | loop 28.5 → 28, busy 32 → 34.5, draw 48.5 → 44.5, wmw 58 → 35.5, fence 0, gc 0/0ms max 0ms |  |
| Notes typing (1 key / 4 frames) | 199 → 48 | 14 → 58 | +44 | 14 → 60 | 15 → 61 |  | loop 50 → 13, busy 20 → 78, draw 14 → 59, wmw 31 → 92, fence 0, gc 0/0ms max 0ms | +314%; 1→4 frames at 60 Hz; loop -74% |
| Notes idle (editor open) | 151 → 39 | 14 → 59 | +45 | 14 → 60 | 261 → 60 |  | loop 53 → 13, busy 18 → 79, draw 14 → 59, wmw 32 → 93, fence 0, gc 0/0ms max 0ms | +321%; 1→4 frames at 60 Hz; loop -75% |
| editor open | 1 | 159 → 119 | -40 | 159 → 119 | 159 → 119 | windows 115ms, launcher 1ms, cursor 0ms |  |  |
| editor tab switch: Config | 1 | 97 → 120 | +23 | 97 → 120 | 97 → 120 | windows 116ms, launcher 0ms, cursor 0ms |  | +24%; 6→8 frames at 60 Hz |
| editor tab idle: Config | 0 | - |  | - | - |  | loop 60 → 61, busy 5, draw 60 → 68, wmw 63 → 117, fence 0, gc 0/0ms max 0ms |  |
| editor tab switch: Blocks | 2 | 125 → 284 | +159 | 125 → 284 | 125 → 284 | windows 281ms, launcher 2ms, cursor 0ms |  | +127%; 8→18 frames at 60 Hz |
| editor tab idle: Blocks | 0 | - |  | - | - |  | loop 61, busy 4 → 7, draw 64 → 82, wmw 84 → 161, fence 0, gc 1/266ms max 266ms |  |
| editor tab switch: Code | 2 → 1 | 105 → 166 | +61 | 105 → 166 | 105 → 166 | windows 164ms, launcher 0ms, cursor 0ms |  | +58%; 7→10 frames at 60 Hz |
| editor tab idle: Code | 0 | - |  | - | - |  | loop 62 → 59, busy 3 → 7, draw 66 → 95, wmw 73 → 163, fence 0, gc 1/266ms max 266ms |  |
| editor tab switch: Sprites | 2 | 375 → 427 | +52 | 375 → 427 | 375 → 427 | windows 421ms, launcher 3ms, cursor 0ms |  | +14%; 23→26 frames at 60 Hz |
| editor tab idle: Sprites | 0 | - |  | - | - |  | loop 62, busy 3 → 5, draw 73 → 106, wmw 112 → 167, fence 0, gc 0/0ms max 0ms |  |
| editor tab switch: Map | 2 | 2085 → 182 | -1903 | 2085 → 182 | 2085 → 182 | windows 179ms, launcher 0ms, cursor 0ms |  |  |
| editor tab idle: Map | 0 | - |  | - | - |  | loop 62, busy 3 → 5, draw 76 → 116, wmw 86 → 169, fence 0, gc 0/0ms max 0ms |  |
| editor tab switch: Scene | 2 | 93 → 153 | +60 | 93 → 153 | 93 → 153 | windows 151ms, launcher 1ms, cursor 0ms |  | +65%; 6→10 frames at 60 Hz |
| editor tab idle: Scene | 0 | - |  | - | - |  | loop 62 → 59, busy 3 → 6, draw 76 → 118, wmw 72 → 133, fence 0, gc 1/275ms max 275ms |  |
| editor tab switch: Music | 2 | 67 → 168 | +101 | 67 → 168 | 67 → 168 | windows 165ms, launcher 1ms, cursor 0ms |  | +151%; 5→11 frames at 60 Hz |
| editor tab idle: Music | 0 | - |  | - | - |  | loop 62, busy 3 → 4, draw 72 → 123, wmw 47 → 150, fence 0, gc 0/0ms max 0ms |  |
| window drag: Editor | 61 → 47 | 27 → 125 | +98 | 49 → 128 | 90 → 152 | windows 122ms, launcher 0ms, cursor 0ms | loop 28 → 12, busy 35 → 80, draw 45.5 → 123, wmw 37.5 → 121, fence 0, gc 0/0ms max 0ms | +363%; 2→8 frames at 60 Hz; loop -57% |
| editor Code scroll | 26 | 137 | new | 140 | 163 | windows 134ms, launcher 1ms, cursor 0ms | loop 17, busy 53, draw 135, wmw 134, fence 0, gc 1/271ms max 271ms |  |
| editor sprite pickers open | 3 | 254 | new | 468 | 468 | windows 251ms, launcher 1ms, cursor 0ms |  |  |
| editor sprite pickers idle | 0 | - | new | - | - |  | loop 62.5, busy 8.5, draw 156, wmw 258, fence 0, gc 1/291ms max 291ms |  |
| editor workspace: settings | 1 | 129 | new | 129 | 129 | windows 126ms, launcher 0ms, cursor 0ms |  |  |
| editor workspace idle: settings | 0 | - | new | - | - |  | loop 63, busy 8, draw 151, wmw 117, fence 0, gc 0/0ms max 0ms |  |
| editor workspace: code | 1 | 170 | new | 170 | 170 | windows 167ms, launcher 1ms, cursor 0ms |  |  |
| editor workspace idle: code | 0 | - | new | - | - |  | loop 58, busy 11, draw 153, wmw 161, fence 0, gc 1/294ms max 294ms |  |
| editor workspace: art | 1 | 187 | new | 187 | 187 | windows 182ms, launcher 2ms, cursor 1ms |  |  |
| editor workspace idle: art | 0 | - | new | - | - |  | loop 63, busy 8, draw 155, wmw 169, fence 0, gc 0/0ms max 0ms |  |
| editor workspace: world | 1 | 146 | new | 146 | 146 | windows 144ms, launcher 0ms, cursor 0ms |  |  |
| editor workspace idle: world | 0 | - | new | - | - |  | loop 63, busy 8, draw 152, wmw 134, fence 0, gc 0/0ms max 0ms |  |
| editor workspace: sound | 1 | 162 | new | 162 | 162 | windows 158ms, launcher 1ms, cursor 0ms |  |  |
| editor workspace idle: sound | 0 | - | new | - | - |  | loop 63, busy 7, draw 152, wmw 150, fence 0, gc 0/0ms max 0ms |  |
| editor workspace: settings | 1 | 129 | new | 129 | 129 | windows 126ms, launcher 0ms, cursor 0ms |  |  |
| editor workspace idle: settings | 0 | - | new | - | - |  | loop 63, busy 7.5, draw 147, wmw 117, fence 0, gc 0/0ms max 0ms |  |
| editor Play (the playtest docks) | 284 | 7 | new | 7 | 325 | windows 116ms, launcher 1ms, cursor 0ms |  |  |
| editor playtest running beside the Editor | 189 | 7 | new | 7 | 8 |  | loop 59, busy 11, draw 7, wmw 47, fence 0.6, gc 1/296ms max 296ms |  |
| app open: My Art | 1 | 202 | new | 202 | 202 | windows 107ms, launcher 93ms, cursor 0ms |  |  |
| app idle: My Art | 0 | - | new | - | - |  | loop 63, busy 3, draw 26, wmw 101, fence 0, gc 0/0ms max 0ms |  |
| app drag: My Art | 28 | 79 | new | 90 | 423 | windows 75ms, launcher 2ms, cursor 0ms | loop 33, busy 20.5, draw 75, wmw 84, fence 0, gc 0/0ms max 0ms |  |
| window drag: My Art | 61 | 26 | new | 49 | 130 | windows 14ms, launcher 9ms, cursor 0ms | loop 26.5, busy 32.5, draw 50.5, wmw 64, fence 0, gc 0/0ms max 0ms |  |
| system menu move (6 rows) | 6 | 155 | new | 157 | 157 | sysmenu 115ms, launcher 37ms, windows 2ms | loop 44, busy 11, draw 140, wmw 2, fence 0, gc 1/336ms max 336ms |  |
| window drag: Paint | 61 | 27 | new | 51 | 130 | windows 14ms, launcher 9ms, cursor 0ms | loop 26, busy 34, draw 53, wmw 66.5, fence 0, gc 0/0ms max 0ms |  |
| Paint strokes, 27 s (the collector's stops) | 607 | 32 | new | 90 | 429 | windows 27ms, launcher 2ms, cursor 0ms | loop 26, busy 38, draw 35, wmw 30, fence 0, gc 0/0ms max 0ms |  |
| ui page idle: UI Page Py | 186 | 11 | new | 12 | 18 |  | loop 57.5, busy 17, draw 12, wmw 30, fence 0, gc 0/0ms max 0ms |  |
| ui page held arrow: UI Page Py | 226 | 11 | new | 12 | 15 |  | loop 58, busy 17, draw 12, wmw 30, fence 0, gc 0/0ms max 0ms |  |
| ui page idle: UI Page Lua | 189 | 11 | new | 12 | 13 |  | loop 58, busy 17, draw 12, wmw 29, fence 0, gc 0/0ms max 0ms |  |
| ui page held arrow: UI Page Lua | 229 | 11 | new | 12 | 16 |  | loop 58, busy 17, draw 12, wmw 31, fence 0, gc 0/0ms max 0ms |  |
| pause menu open (over Star Catcher) | 4 | 165 | new | 167 | 167 | launcher 34ms, windows 17ms, cursor 0ms |  |  |
| pause menu idle | 0 | - | new | - | - |  | loop 63, busy 1, draw 35, wmw 18, fence 0, gc 0/0ms max 0ms |  |
| pause menu move (6 rows) | 6 | 166 | new | 167 | 167 | pause 112ms, launcher 34ms, windows 18ms | loop 44, busy 11, draw 143, wmw 18, fence 0, gc 0/0ms max 0ms |  |
| Resume: the cart's frames after it | 84 | 7 | new | 7 | 118 | launcher 86ms, windows 25ms, cursor 0ms first frames [118, 110, 114] ms |  |  |
| home: home idle | 0 | - |  | - | - |  |  |  |
| home: home drag-scroll (slow) | 41 → 55 | 39 → 40 | +1 | 43 → 42 | 120 → 125 | launcher 38ms, cursor 0ms |  |  |
| home: fling: frames until idle | 0 → 7 | - → 39 | was 0 frames | - → 119 | - → 119 | launcher 37ms, cursor 0ms |  | paints at idle (7 frames) |
| home: idle after the fling | 0 | - |  | - | - |  |  |  |
| home: five short flicks | 100 → 124 | 41 → 40 | -1 | 43 → 41 | 118 → 122 | launcher 38ms, cursor 0ms |  |  |
| home: held-key glide (12 presses right) | 22 → 33 | 90 → 94 | +4 | 125 → 97 | 127 → 129 | launcher 91ms, cursor 0ms |  |  |
| home: idle after the glide | 0 | - |  | - | - |  |  |  |
| home: tab switch (x4) | 4 | 126 | +0 | 130 → 131 | 130 → 131 | launcher 124ms, cursor 0ms |  |  |
| home: home idle, live wallpaper moybyte.ocean_desktop | 34 → 35 | 81 → 82 | +1 | 82 → 83 | 256 → 84 | launcher 80ms, cursor 0ms |  |  |
| home: home drag, live wallpaper moybyte.ocean_desktop | 74 → 72 | 76 → 78 | +2 | 79 → 80 | 85 → 83 | launcher 76ms, cursor 0ms |  |  |
| default run: edit thrash (held, 6 changes) | 7 | 509 → 523 | +14 | 728 → 732 | 728 → 732 | windows 268ms, launcher 135ms, cursor 0ms |  | 31→32 frames at 60 Hz |
| default run: switch from store | 1 | 79 → 82 | +3 | 79 → 82 | 79 → 82 | launcher 77ms, windows 3ms, cursor 0ms |  |  |
| default run: switch to a seed | 1 | 152 | +0 | 152 | 152 | launcher 148ms, windows 4ms, cursor 0ms |  |  |
| default run: cold switch from store | 1 | 69 → 67 | -2 | 69 → 67 | 69 → 67 | launcher 62ms, windows 4ms, cursor 0ms |  |  |
| default run: cold switch to a seed | 1 | 152 | +0 | 152 | 152 | launcher 147ms, windows 3ms, cursor 0ms |  |  |
| default run: projects window drag-scroll | 31 | 49 → 48 | -1 | 117 → 118 | 126 → 135 | windows 44ms, launcher 2ms, cursor 0ms |  |  |
| default run: projects window tap card (opens Editor) | 2 | 76 | +0 | 76 | 76 | windows 71ms, launcher 3ms, cursor 0ms |  |  |
| default run: settings scroll drag | 28 | 27 → 28 | +1 | 109 → 110 | 110 → 112 | windows 24ms, launcher 2ms, cursor 0ms |  |  |
| default run: settings tap row | 4 | 36 → 37 | +1 | 37 | 37 | windows 33ms, launcher 3ms, cursor 0ms |  |  |
| default run: window drag (settings) | 61 | 52 | +0 | 52 → 53 | 135 → 143 | windows 43ms, launcher 7ms, cursor 0ms |  |  |
| default run: app drag: files | 23 | 50 → 51 | +1 | 154 → 68 | 160 → 165 | windows 47ms, launcher 2ms, cursor 0ms |  | 3→4 frames at 60 Hz |
| default run: window drag: files | 61 | 75 → 76 | +1 | 76 → 77 | 166 → 163 | windows 64ms, launcher 9ms, cursor 0ms |  |  |
| default run: window drag: artwork | 61 | 25 → 27 | +2 | 46 → 50 | 109 → 130 | windows 14ms, launcher 9ms, cursor 0ms |  |  |
| default run: app drag: calc | 21 | 27 → 28 | +1 | 75 → 76 | 78 → 80 | windows 25ms, launcher 2ms, cursor 0ms |  |  |
| default run: window drag: calc | 61 | 18 → 19 | +1 | 19 → 20 | 78 → 77 | windows 10ms, launcher 7ms, cursor 0ms |  |  |
| default run: app drag: storybook | 21 → 23 | 14 → 31 | +17 | 84 → 93 | 87 → 94 | windows 27ms, launcher 2ms, cursor 0ms |  | +121%; 1→2 frames at 60 Hz |
| default run: window drag: storybook | 61 | 25 → 26 | +1 | 46 → 49 | 83 → 91 | windows 13ms, launcher 9ms, cursor 0ms |  |  |
| default run: app drag: appearance | 23 | 141 → 144 | +3 | 203 → 207 | 208 → 325 | windows 140ms, launcher 3ms, cursor 0ms |  |  |
| default run: window drag: appearance | 61 | 25 | +0 | 47 | 199 → 205 | windows 13ms, launcher 9ms, cursor 0ms |  |  |
| default run: library drag-scroll  [reference] | 47 | 39 | +0 | 46 | 128 → 123 | launcher 37ms, cursor 0ms |  |  |
| default run: PLAY, three windows parked | 2 | 186 → 182 | -4 | 186 → 182 | 186 → 182 | launcher 179ms, windows 111ms, cursor 0ms |  |  |
| default run: X, three windows back | 2 | 249 → 253 | +4 | 249 → 253 | 249 → 253 | launcher 140ms, windows 111ms, cursor 0ms |  | 15→16 frames at 60 Hz |
| default run: X, one stamp released | 2 | 250 → 252 | +2 | 250 → 252 | 250 → 252 | launcher 140ms, windows 110ms, cursor 0ms |  | 15→16 frames at 60 Hz |
| default run: library idle, live wallpaper moybyte.ocean_desktop (desk parked) | 37 | 79 | +0 | 80 | 81 → 80 | launcher 77ms, cursor 0ms |  |  |
| repaint run: repaint: settings | 137 | 36 | new | 37 | 217 | windows 32ms, launcher 2ms, cursor 0ms |  |  |
| repaint run: repaint: files | 79 | 66 | new | 67 | 253 | windows 62ms, launcher 3ms, cursor 0ms |  |  |
| repaint run: repaint: calc | 140 | 37 | new | 38 | 79 | windows 33ms, launcher 3ms, cursor 0ms |  |  |
| repaint run: repaint: appearance | 34 | 159 | new | 201 | 354 | windows 154ms, launcher 3ms, cursor 0ms |  |  |
| repaint run: repaint: storybook | 104 | 51 | new | 52 | 95 | windows 46ms, launcher 3ms, cursor 0ms |  |  |
| repaint run: repaint: getcarts | 79 | 71 | new | 73 | 79 | windows 67ms, launcher 2ms, cursor 0ms |  |  |
| repaint run: repaint: artwork | 156 | 32 | new | 33 | 76 | windows 28ms, launcher 3ms, cursor 0ms |  |  |
| repaint run: repaint: myart | 61 | 92 | new | 94 | 134 | windows 87ms, launcher 3ms, cursor 0ms |  |  |
| repaint run: repaint: editor:code | 35 | 165 | new | 168 | 173 | windows 162ms, launcher 1ms, cursor 0ms |  |  |
| popovers: desk idle, three windows | 0 | - | new | - | - |  |  |  |
| popovers: popover open: menu, over windows | 3 | 267 | new | 267 | 267 | windows 111ms, launcher 40ms, cursor 1ms |  |  |
| popovers: popover navigate x4: menu, over windows | 11 | 10 | new | 216 | 217 | sysmenu 113ms, windows 64ms, launcher 39ms |  |  |
| popovers: popover idle: menu, over windows | 0 | - | new | - | - |  |  |  |
| popovers: popover close: menu, over windows | 3 | 149 | new | 152 | 152 | windows 110ms, launcher 39ms, cursor 0ms |  |  |
| popovers: popover open: clock, over windows | 3 | 11 | new | 26 | 26 |  |  |  |
| popovers: popover navigate x4: clock, over windows | 12 | 10 | new | 11 | 11 |  |  |  |
| popovers: popover idle: clock, over windows | 0 | - | new | - | - |  |  |  |
| popovers: popover close: clock, over windows | 3 | 6 | new | 6 | 6 |  |  |  |
| popovers: popover open: battery, over windows | 3 | 6 | new | 10 | 10 |  |  |  |
| popovers: popover navigate x4: battery, over windows | 3 | 5 | new | 6 | 6 |  |  |  |
| popovers: popover idle: battery, over windows | 0 | - | new | - | - |  |  |  |
| popovers: popover close: battery, over windows | 3 | 4 | new | 4 | 4 |  |  |  |
| popovers: window drag (files)  [reference] | 61 | 61 | new | 63 | 149 | windows 49ms, launcher 10ms, cursor 0ms |  |  |
| popovers: playtest alone  [reference] | 189 | 7 | new | 7 | 8 |  |  |  |
| popovers: popover open: menu, over playtest | 8 | 306 | new | 308 | 308 | sysmenu 117ms, launcher 94ms, windows 93ms |  |  |
| popovers: popover navigate x4: menu, over playtest | 12 | 307 | new | 308 | 309 | sysmenu 117ms, launcher 94ms, windows 93ms |  |  |
| popovers: popover idle: menu, over playtest | 10 | 308 | new | 404 | 404 | sysmenu 118ms, launcher 94ms, windows 94ms |  |  |
| popovers: popover close: menu, over playtest | 65 | 7 | new | 8 | 306 | sysmenu 118ms, launcher 94ms, windows 94ms |  |  |
| popovers: popover open: clock, over playtest | 98 | 15 | new | 16 | 37 |  |  |  |
| popovers: popover navigate x4: clock, over playtest | 140 | 15 | new | 17 | 26 |  |  |  |
| popovers: popover idle: clock, over playtest | 163 | 15 | new | 16 | 17 |  |  |  |
| popovers: popover close: clock, over playtest | 116 | 7 | new | 7 | 15 |  |  |  |
| popovers: popover open: battery, over playtest | 114 | 12 | new | 13 | 22 |  |  |  |
| popovers: popover navigate x4: battery, over playtest | 168 | 12 | new | 13 | 18 |  |  |  |
| popovers: popover idle: battery, over playtest | 185 | 12 | new | 13 | 14 |  |  |  |
| popovers: popover close: battery, over playtest | 116 | 7 | new | 8 | 13 |  |  |  |
| popovers: dirty frame, same minute | 1 | 152 | new | 152 | 152 | windows 113ms, launcher 37ms, cursor 0ms |  |  |
| popovers: minute boundary frame | 1 | 152 | new | 152 | 152 | windows 114ms, launcher 37ms, cursor 0ms |  |  |
| desk scale: desk idle, three windows, 1x | 0 | - | new | - | - |  |  |  |
| desk scale: window drag (settings), 1x | 61 | 67 | new | 68 | 129 | windows 56ms, launcher 8ms, cursor 0ms |  |  |
| desk scale: files scroll, 1x | 26 | 5 | new | 104 | 202 | launcher 2ms, windows 2ms, cursor 0ms |  |  |
| desk scale: desk idle, three windows, 2x | 0 | - | new | - | - |  |  |  |
| desk scale: window drag (settings), 2x | 61 | 69 | new | 77 | 168 | windows 31ms, launcher 8ms, cursor 0ms |  |  |
| desk scale: files scroll, 2x | 28 | 62 | new | 100 | 140 | windows 29ms, launcher 3ms, cursor 0ms |  |  |

**Memory**

- after boot (desk): psram free 23417K → 23409K (-8K), largest 23040K, low-water 23404K; sram free 271K → 270K (-1K), largest 184K, low-water 270K; dma free 239K → 238K (-1K), largest 184K, low-water 238K; gc heap holds 1023K, live 608K → 653K, 5 areas; python heap after collect: live 608K → 653K free 390K → 345K
- editor open: psram free 19032K → 12539K (-6493K), largest 11520K, low-water 12539K; sram free 253K (+0K), largest 168K, low-water 247K; dma free 221K (+0K), largest 168K, low-water 215K; gc heap holds 4092K → 8183K, live 1989K → 2603K, 7 → 8 areas; python heap after collect: live 1989K → 2603K free 2008K → 5391K
- after the home's carousel: psram free - → 5130K, largest 2944K, low-water 3450K; sram free - → 253K, largest 168K, low-water 234K; dma free - → 221K, largest 168K, low-water 202K; gc heap holds - → 16365K, live - → 3713K, - → 9 areas; python heap after collect: live - → 3713K free - → 12275K

**--painter** (us a call)

| part | surface us/call | sprite us/call |
|---|---|---|
| button 96x32 (9-slice) | 98 | 178 |
| window frame 230x110 (9-slice + 3 title buttons) | 1101 | 1081 |

| shape (Moy Day) | us/call |
|---|---|
| cast card 96x96 | 1183 |
| frame (depth) | 509 |
| frame_under full | 2315 |
| frame_under none | 250 |
| frame_under small | 807 |
| rrect 230x140 r12 | 523 |
| rrect ring 230x140 r12 | 563 |
| rrect smooth paint 230x140 | 645 |
| shadow 230x140 blur16 | 2150 |

**Carts**

| cart | fps (diag off) | worst window | fps (diag on) | phase ms (diag on) |
|---|---|---|---|---|
| Brick Siege | 62.5 | 62.5 → 62.4 | 63.0 | 8/0/1/4/3 → 9/0/2/4/4 |
| Brick Siege Lua | 66.3 → 66.5 | 66.1 → 65.8 | 66.5 → 67.0 | -/-/-/-/- |
| Sakura | 30.1 | 29.7 | 30.0 | -/-/-/-/- |
| Sakura Lua | 30.1 | 29.7 | 30.0 | -/-/-/-/- |
| Hop Quest | 59.9 → 60.0 | 59.9 → 59.8 | 60.0 | 11/0/1/6/4 |
| Sky Run | 59.9 | 59.8 → 59.9 | 60.0 | 10/0/0/6/4 |
| Letter Blitz | 54.0 → 53.5 | 53.7 → 53.4 | 52.0 → 51.0 | 14/0/1/9/4 |
| Star Catcher | 62.5 | 62.5 | 63.0 | 7/0/0/3/3 → 7/0/1/3/3 |



The four boards' tables are on #66.

### nikola-j — 2026-10-31

**SHIFT_COST A/B on the P4s, 2026-10-31.** The cost of copying a text view against drawing its rows, measured with the canvas's cost set to None or 900 on the same boot. This is what sets `LAYER_SHIFT_COST = 900` in bd42fea1.

The A/B runs on one boot through `input_bench`. Each cost was set on the Notes run canvas, and every `shift_last` call was timed.

**Waveshare P4, Notes (the run canvas, a layer moved in place by the CPU through PSRAM):**

| measure | shift (None) | rows (900) |
|---|---|---|
| copy of the Notes text view, per frame | ~11.6 ms | — |
| drawing every row of the view | — | ~13 ms |
| content of a frame that moves the view inside the page | 25–31 ms | 18–23 ms |
| key_steps gate p90 | 44.7 | 39.0 |
| key_steps gate p90, second pair | 38.2 / 28.6 | 28.9 / 28.2 |
| type gate p90 | 26.3 / 24.3 | 24.7 / 24.2 |
| drag gate p90 | 17.1 / 33.9 | 34.1 / 34.2 |
| fling gate p90 | 35.5 / 34.5 | 33.1 / 33.3 |

The 17.1 drag run with the cost unset barely moved the note.

**Waveshare P4, Code full screen:** no change. Its canvas is the root, and the 2D-DMA copy costs about 0.3 ms of CPU per shift. type_fast 32.0/29.5 → 29.9/29.5, key_steps 27.0 → 27.1–27.3, drag 37.1 → 36.7–37.0, fling 37.6 → 38.4–38.5.

**Guition P4, Notes:**

| measure | shift (None) | rows (900) |
|---|---|---|
| content of a frame that moves the view inside the page | 41–44 ms | 31–34 ms |
| key_steps gate p90 | 59.1 / 59.5 | 49.8 / 49.0 |
| type gate p90 | 34.9 / 34.8 | 35.3 / 35.3 |
| type_line gate p90 | 34.5 / 37.5 | 37.8 / 37.6 |

**Gate at bd42fea1 against dev 4d0483d3** (p90 ms):
- **p4 Notes:** type 58.3 (dev's runs 58.4/26.8/58.3) → 25.6, key_steps 44.2 → 38.4, key_held 40.4 → 32.9, fling 39.7 → 33.6, type_line 28.9 → 24.2, drag 32.5 → 33.9.
- **p4 Code full screen:** type_fast 28.4 → 29.5.
- **guition_p4 Notes:** key_steps 58.9 → 49.2, key_held 59.7 → 49.4, fling 59.6 → 52.2, type 41.1 → 37.1.

Every other row of both surfaces passed or was within the near band.

### nikola-j — 2026-10-31

**A layer's in-place shift moved onto the 2D-DMA (`moy_ppa.shift_in`, perf-p4 cb6c6e0a), 2026-10-31.**

**The copy alone**, timed on the board as `shift_in` against the CPU's `scroll_rect`. Both give the same bytes on a 563×380 and a 1024×600 picture, on the Waveshare and the Guition P4.

| block | move | CPU | 2D-DMA |
|---|---|---|---|
| 500×360 | up 3 or 20 | 9.3–9.8 ms | 2.9–3.2 ms |
| 500×360 | down 3 | 8.6–9.9 ms | 5.8–7.3 ms (two transfers per 64-row band) |
| 500×360 | down 37 | 8.1–9.4 ms | 5.1–5.7 ms |
| 1024×600 | up 1 | 31.6 ms | 8.3 ms |
| 1024×600 | down 5 | 30.3 ms | 19.7 ms |

`shift_in` refuses a move whose last cache line would run past its picture.

**Guition P4:** the previous frame's rotate holds the DMA2D when a frame's shift comes. `shift_in_stats` read 17 moves against 126 refused over a Notes bench. Notes drag and fling come out the same with the engine on or off (drag 54.1/53.7 against 31.8\*/54.0, fling 53.9/53.1 against 52.7/53.3). \*That 31.8 run barely moved the note. A Notes drag frame on the Guition spends about 24 ms in `shift_last`, still on the CPU.

**Waveshare P4, Notes, with the engine on**, gate p90 ms:

| input | cost None | cost 500 | cost 900 |
|---|---|---|---|
| fling | 22.0–22.6 | 22.1–22.5 | 29.6–29.7 |
| key_steps | 28.9–29.4 | 28.8–29.2 | 29.0–29.9 |
| drag | 25.8 | 26.1 | 26.1 |
| type | 24.9–27.9 | 25.0–26.8 | 25.0–28.6 |

At 900 a fling's in-page moves draw rows, which the DMA now moves for less. The Waveshare's `LAYER_SHIFT_COST` is 500 (its `moy_runtime`); the Guition keeps 900.

**Gate, Waveshare, against dev 4d0483d3 on a fresh baseline**, p90 ms:

| surface | input | dev | perf-p4 | verdict |
|---|---|---|---|---|
| Notes | drag | 32.6 | 25.4 | pass |
| Notes | key_steps | 44.9 | 33.4 | pass |
| Notes | key_held | 41.0 | 27.3 | pass |
| Notes | fling | 39.8 | 31.0 | pass |
| Notes | type_line | 28.9 | 24.8 | pass |
| Notes | type_fast | 22.8 | 22.2 | pass |
| Notes | type | 26.4 | 27.5 | fail: one DMA-shifted reveal frame (18 ms content + 3.7 ms stamp) |
| Code full screen | fling | 54.9 | 49.2 | pass |
| Code full screen | drag | 38.3 | 36.8 | pass |
| Code full screen | key_steps | 36.9 | 34.5 | pass |
| Code full screen | type_fast | 28.8 | 30.3 | fail; perf-p4 runs 35.1/30.3/29.6, unstable |

**Gate, Guition P4, stored baseline**, p90 ms. Notes drag and Code type_fast have the same cause as at bd42fea1: the note now shifts by pixels on every drag frame, and the editor desk's window pass is about 1 ms slower.

| surface | input | dev | perf-p4 | verdict |
|---|---|---|---|---|
| Notes | key_steps | 58.9 | 49.5 | pass |
| Notes | key_held | 59.7 | 49.2 | pass |
| Notes | fling | 59.6 | 52.6 | pass |
| Notes | type | 41.1 | 37.3 | pass |
| Notes | type_line | 41.5 | 37.0 | pass |
| Notes | drag | 53.2 | 54.7 | fail |
| Code full screen | type_fast | 54.1 | 54.9 | near |

### nikola-j — 2026-11-10

**The web console's cost on the Waveshare P4, with the desk live (2026-11-10, dev 57dfc2d20).** Served unparked with `ws.web.unpark()`, Brick Siege uncapped.

**Memory:**

| state | internal SRAM change | PSRAM change |
|---|---|---|
| serving, no browser | −0.3 KB | 0 |
| browser connected, idle | −3.3 KB | 0 |
| a browser pairing and loading | about −66 KB while it lasts (largest block 164 → 94 KB) | 0 |

The webhost's buffers, about 82 KB of PSRAM, stay resident from the first start. The `web` radio lease costs about 0.7 KB internal, since WiFi runs on the C6.

**Frames:**

| state | fps (shipping) | tail mean / max | worst frame |
|---|---|---|---|
| off | 62.1 / 61.7 | 1.25 / 25.1 ms | none over 80 ms |
| serving, idle | 61.1 / 61.9 | 1.73 / 25.9 ms | none over 80 ms |
| small GETs at about 2 req/s | 59.8 / 60.0 | 2.0 / 28.7 ms | none over 80 ms |
| whole-bundle load | | | **997 ms** |
| browser pairing and pulling the store | | | **1,119 ms and 1,805 ms** |
| a client that connects and sends nothing | | | **420 ms** |
| a request trickled one byte per 300 ms | | | **6,002 ms** |

**Cause:** `moy_webhost.c`'s `serve()` runs inside the frame's service upcall. It does a blocking accept, recv (`MOY_HTTP_RECV_MS` 400 ms per recv), route and send (whole assets, `no-store`), for up to 4 connections per frame. Serving with the glass live needs request serving off the frame first.

Logs: the session's scratchpad `wcperf/`.

### nikola-j — 2026-11-15

**The desk's numbers now live in a generated ledger (2026-11-15, owner).** Each board pass ends with a perf stage (`tools/perf_pass.py`). It measures the desk at rest (drawn fps, loop ms, the collector's stops), the heap there, and on a windowed tier the window drag. These are recorded per board. The **desk section** of [`docs/perf/ledger.md`](https://github.com/moybyte-org/moybyte/blob/dev/docs/perf/ledger.md#the-desk-58) is written from those records by `tools/perf_ledger.py`. It sets each board's latest run beside a chosen baseline and is never edited by hand. Read the desk numbers there. A story behind one (a bisect, an A/B) stays a comment here. This body is unchanged.

### nikola-j — 2026-11-16

## Window drag frame, split by stage (2026-11-16, image cb68e7a7 + 293ebad25 on branch `dragsplit`)

**Method.** Settings was the dragged window, driven by the dev channel's `drag N 6`, fresh after flash.
- The kernel's `LOOP` and `PERF` lines, with PERF DIAG on.
- `ticks_us` timing wrappers on the router, `ws.frame`, the layers and the WM paint calls (n = 210 frames on `p4`, 172 on `guition_p4`). The wrappers did not move the frame time.
- `moy_prof` at 1 kHz with a new per-sample phase tag: 12,000 samples per board. Each phase agreed with its wrapper time within 0.1–0.4 ms.

**Result: the drag is CPU-bound, not bandwidth-bound.** A drag never makes a full-screen copy. The restore copies only the strips the window uncovers: 92 KB on `p4` and 111 KB on `guition_p4`.

| | frame | VM (Python) | C draw and blit | compositor, present, flush |
|---|---|---|---|---|
| `p4` | 28.6 ms (35 fps) | 13.8 ms (48%) | 9.9 ms (34.5%) | about 15%, mostly a 3.3 ms spin in `claim_back` |
| `guition_p4` | 34.8 ms (29 fps) | 15.9 ms (45.7%) | 15.3 ms (44%) | about 5% |

| stage | `p4` ms | `guition_p4` ms |
|---|---|---|
| input upcall (`handle_input` of the focused app, called every frame with no key pressed) | 2.5 | 2.75 |
| pointer upcall | 0.9 | 1.0 |
| backdrop restore (`memcpy` bound by PSRAM speed) | 4.1 (3.0 C) | 7.1 (5.7 C) |
| shadows (`draw_unders`: `moy_shape_shadow` per pixel) | 5.7 (4.9 C) | 7.6 (6.6 C) |
| app window chrome | 4.0 | 5.6 |
| the rest of `_draw_windows` (about 0.4 ms of runtime qstr interning) | 2.6 | 3.5 |
| the rest of the console frame, including the flush | 3.0 | 4.4 |
| present spin (`claim_back` waits for the refresh, 68 of 70 frames) | 3.3 | 0.0 |

**Garbage collection.** Both boards run one collect of 100–110 ms every 4–6 s of dragging. It shows as a 133–146 ms hitch frame.

**Projected levers:**
- Shadow coverage computed once per gesture and blended into the restore: 3–5 ms.
- Present the frame when its PPA stamp completes (`p4` only): up to about 3 ms.
- Call the focused app's `handle_input` only when there is input: 1.5–2 ms.
- WM Python cleanup: about 1–2 ms.

Moving the WM paint path to C wholesale would save at most 6.9 ms (`p4`) or 8.9 ms (`guition_p4`), for about 190 KB of rewritten Python. The four levers above project a similar or larger gain.

### nikola-j — 2026-11-17

The window drag after #249's levers (dev 576d9090a..a763f5824; four-board pass green, after-suite perf): `p4` 28.5 → 22.1 ms (35 → 45 fps), `guition_p4` 34.8 → 29.9 ms (29 → 33 fps).
- The restore and the first shadow are drawn in one pass, with identical pixels.
- The Waveshare P4 shows a landed stamp before the console draws. The `claim_back` waits fell from 68 of 70 frames to 6–9 of 80.
- `KEYS_IDLE`: Settings gets no idle `handle_input`.
- The chip rects are cached, and the back-stack's kind qstrs are looked up once.

The new split (ms per frame, `p4` / `guition_p4`): the VM takes 10.8 (50%) / 13.4 (42%); the fused shadows and restore take 7.7 / 12.0. What remains is on #249.

### nikola-j — 2026-11-19

Ticked Wi-Fi via the C6: on 2026-11-19 the Waveshare P4 joined its AP, answered ping, fetched over HTTP and took six C6 OTAs over it (tools/board.py p4 c6 URL), on C6 shims 3 and 4; the console's own OTA rides the same path.
